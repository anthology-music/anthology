"""``PublisherClient``: the only way of an adapter to a publisher's site (spec: publishers, Fair
use of publisher sites; design of change publisher-registry), or to the products of its imported
catalogue file (spec: publishers, Catalogue file). A client has one of the two: with
``reads_catalogue`` it refuses every request, without it the catalogue. Only a client of an
adapter that ``uses_model`` gives its pages to the language model (``ModelUse``).

Every outcome of an address is stored, not only pages: a job item that waited for a request
slot starts again from the beginning and must not request anything twice. A request follows,
in order: the origin of the website, a stored outcome, robots.txt, the request slot shared by
all server processes, and the request itself (``network.py``).
"""

import asyncio
import hashlib
import json
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl

import httpx
from protego import Protego
from sqlalchemy import and_, delete, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from anthology.core.language_model import Busy, LanguageModel, LanguageModelError, Unusable
from anthology.core.language_model import LimitReached as ModelLimitReached
from anthology.core.request_slots import Clock, Schedule
from anthology.db.types import utcnow
from anthology.publishers import catalogue, extraction
from anthology.publishers.adapters import normalize
from anthology.publishers.adapters.base import Hit, Query
from anthology.publishers.adapters.pages import base_url, parse
from anthology.publishers.errors import (
    Failed,
    ModelFailed,
    ModelLimit,
    NotMetadata,
    Overloaded,
    PageNotRead,
    PublisherError,
    PublisherGone,
    Refused,
    RobotsDisallowed,
    TooLarge,
    Wait,
)
from anthology.publishers.models import PageOutcome, PublisherExtraction, PublisherPage
from anthology.publishers.network import (
    ROBOTS_AGENT,
    Answer,
    Network,
    Origin,
    content_type,
    host_of,
    on_website,
    parse_url,
)
from anthology.publishers.page import Page

PAGE_TTL = timedelta(days=30)
ERROR_TTL = timedelta(hours=1)
ROBOTS_TTL = timedelta(hours=24)
MAX_REDIRECTS = 3
ROBOTS_MAX_REDIRECTS = 5
# Waiting for an overloaded publisher: its Retry-After, at most a day.
DEFAULT_PAUSE = 60.0
MAX_PAUSE = 24 * 60 * 60.0
CACHE_LIMIT_BYTES = 200 * 1024 * 1024
MASK = "…"
# Stored answers of the language model: unusable ones, and ones not used any more.
UNUSABLE_TTL = timedelta(days=1)
UNUSED_TTL = timedelta(days=365)
USED_STEP = timedelta(days=1)
# The pause after a request to the model, after which the item starts again.
MODEL_PAUSE = 1.0
_NOT_STORED = object()


def slot_target(publisher_id) -> str:
    return f"publisher:{publisher_id}"


def url_hash(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


def mask_url(url: str, term: str, term_parameters: frozenset[str] = frozenset()) -> str:
    """``url`` with the values of its query parameters replaced by ``…``, except the search
    term (also with the fixed text of the search URL template around it): a search URL may
    contain a key."""
    head, mark, query = url.partition("?")
    scheme, separator, rest = head.partition("://")
    authority, slash, path = rest.partition("/")
    head = f"{scheme}{separator}{authority.rpartition('@')[2]}{slash}{path}"
    if not mark:
        return head
    parts = []
    for part in query.partition("#")[0].split("&"):
        if not part:
            continue
        decoded = parse_qsl(part, keep_blank_values=True)
        name, value = decoded[0] if decoded else (part, "")
        keep = bool(term) and (value == term or (name in term_parameters and term in value))
        raw_name, equals, _ = part.partition("=")
        if keep:
            parts.append(part)
        else:
            parts.append(f"{raw_name}={MASK}" if equals else MASK)
    return f"{head}?{'&'.join(parts)}"


def term_parameters(template: str) -> frozenset[str]:
    """The query parameters of a search URL template that carry the search term."""
    query = template.partition("?")[2].partition("#")[0]
    return frozenset(
        name for name, value in parse_qsl(query, keep_blank_values=True) if "{query}" in value
    )


@dataclass(frozen=True)
class ModelUse:
    """How a client asks the language model. ``share``: of the daily limit. ``confirm``
    raises ``Outdated`` if nothing more may be sent; None in a test search."""

    model: LanguageModel
    share: float = 1.0
    confirm: Callable[[], Awaitable[None]] | None = None


@dataclass
class _Outcome:
    """One address's outcome, requested just now or stored."""

    url: str
    outcome: PageOutcome
    reason: str | None = None
    status: int | None = None
    redirect_url: str | None = None
    content_type: str | None = None
    body: bytes | None = None  # compressed
    robots: str | None = None
    fetched_at: datetime | None = None
    mining_reserved: bool = False


@dataclass
class _Rules:
    parser: Protego | None  # None: everything is allowed

    def allows(self, url: str) -> bool:
        return self.parser is None or self.parser.can_fetch(url, ROBOTS_AGENT)

    @property
    def delay(self) -> float:
        value = None if self.parser is None else self.parser.crawl_delay(ROBOTS_AGENT)
        return min(float(value or 0), MAX_PAUSE)


class PublisherClient:
    """The requests to one publisher. ``fresh_since``: stored outcomes from before are ignored
    (a test search), except robots.txt. ``lines`` collects what was asked, for the admin."""

    def __init__(
        self,
        *,
        sessionmaker: async_sessionmaker,
        slots: Schedule,
        network: Network,
        publisher_id,
        website: str | None,
        rate_limit_per_min: int,
        reads_catalogue: bool = False,
        clock: Clock = utcnow,
        fresh_since: datetime | None = None,
        mask: Callable[[str], str] = lambda url: mask_url(url, ""),
        on_request: Callable[[], Awaitable[None]] | None = None,
        model: ModelUse | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._slots = slots
        self._network = network
        self._publisher_id = publisher_id
        self._website_url = website
        self._website = Origin.of(parse_url(website)) if website else None
        self._reads_catalogue = reads_catalogue
        self._interval = 60.0 / rate_limit_per_min
        self._clock = clock
        self._fresh_since = fresh_since
        self._mask = mask
        self._on_request = on_request
        self._rules: dict[str, _Rules] = {}
        self.lines: list[dict] = []
        self.requested = 0
        # Requested address -> when its page was read (stored pages may be older).
        self.read: dict[str, datetime] = {}
        self._model = model
        # Requested address -> its page and whether the answer's header reserves it.
        self._pages: dict[str, tuple[Page, bool]] = {}
        self._tdm: dict[str, list[tuple[str, bool]]] = {}
        self._asked = False
        # The product pages the model answered for, and why one gave nothing to read.
        self.answered: set[str] = set()
        self.unread: str | None = None

    def on_website(self, url: str) -> bool:
        """Whether ``url`` leads to the publisher's website (its origin)."""
        if self._website is None:
            return False
        try:
            return on_website(parse_url(url), self._website)
        except Refused:
            return False

    async def get(self, url: str) -> Page:
        """The page at ``url``, following redirects; raises a ``PublisherError`` or ``Wait``."""
        if self._reads_catalogue or self._website is None:
            raise Refused("not_queried")
        target = parse_url(url)
        for _hop in range(MAX_REDIRECTS + 1):
            outcome = await self._outcome_of(target)
            if outcome.outcome == PageOutcome.REDIRECT:
                target = self._join(target, outcome.redirect_url)
                continue
            if outcome.outcome != PageOutcome.PAGE:
                raise self._error(outcome, target)
            self.read[str(parse_url(url))] = outcome.fetched_at
            mime, charset = content_type(httpx.Headers({"content-type": outcome.content_type}))
            page = Page(str(target), zlib.decompress(outcome.body), mime, charset)
            self._pages[str(parse_url(url))] = (page, outcome.mining_reserved)
            return page
        raise Failed("too_many_redirects")

    # --- the language model -------------------------------------------------------------------

    async def products_on(self, address: str) -> list[tuple[str, str]]:
        """Title and address of the products a page of results offers, read by the language
        model."""
        address, text, stored = await self._extract(extraction.RESULTS, address)
        if stored is None:
            return []
        return [(title, text.links[number]) for title, number in stored]

    async def product_on(self, address: str) -> Hit | None:
        """The product of a page, read by the language model; None if it names none.
        ``PageNotRead``: the page is reserved or the answer cannot be used."""
        try:
            address, _text, stored = await self._extract(extraction.PRODUCT, address)
        except PageNotRead as error:
            self.unread = error.code
            raise
        if stored is None:
            return None
        self.answered.add(address)
        return Hit(**stored, link=address, from_model=True) if stored else None

    def mark(self, hits: list[Hit]) -> None:
        """Mark the hits the model read, however the adapter put them together."""
        for hit in hits:
            unknown = hit.link not in self.read
            if hit.link in self.answered or (unknown and self.answered):
                hit.from_model = True

    async def _extract(self, kind: str, address: str):
        """The address as requested, the text of its page and the checked answer about it;
        None for the answer if the page is nothing to read. The model is asked once per
        client: ``Wait`` then lets the job item start again."""
        if self._model is None:
            raise Refused("no_model")
        address = str(parse_url(address))
        if address not in self._pages:
            await self.get(address)
        page, header = self._pages[address]
        if page.content_type not in extraction.HTML_TYPES:
            return address, None, None
        soup = await asyncio.to_thread(parse, page)
        if await self._reserved(page, header, soup):
            raise PageNotRead("mining_reserved")
        model = self._model.model
        base = base_url(soup, page)
        text = await asyncio.to_thread(
            extraction.page_text,
            soup,
            lambda href: normalize.link(href, base, self),
            model.text_chars,
        )
        if not text.marked:
            return address, text, None
        key = extraction.answer_key(model.api, model.host, model.name, kind, text.marked)
        stored = await self._load_answer(key)
        if stored is _NOT_STORED:
            await self._ask(kind, text, key)
        if stored is None:
            raise PageNotRead("model_unusable")
        return address, text, stored

    async def _ask(self, kind: str, text: "extraction.PageText", key: str) -> None:
        """One request to the model; always ends with an exception."""
        use = self._model
        if use.confirm is not None:
            await use.confirm()
        if self._asked:
            raise Wait(MODEL_PAUSE, asked=False)
        try:
            answer = await use.model.answer(
                extraction.INSTRUCTIONS[kind],
                text.marked,
                extraction.SCHEMAS[kind],
                share=use.share,
            )
            check = (
                extraction.check_results if kind == extraction.RESULTS else extraction.check_product
            )
            checked = await asyncio.to_thread(check, answer, text)
        except Busy:
            raise Wait(MODEL_PAUSE, asked=False) from None
        except (Unusable, extraction.BadAnswer):
            checked = None
        except ModelLimitReached:
            raise ModelLimit from None
        except LanguageModelError as error:
            raise ModelFailed(error.code) from None
        self._asked = True
        await self._store_answer(key, checked)
        raise Wait(MODEL_PAUSE, asked=False)

    async def _load_answer(self, key: str):
        now = self._clock()
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(PublisherExtraction, (self._publisher_id, key))
            if row is None:
                return _NOT_STORED
            if row.answer_json is None:
                return None if row.created_at + UNUSABLE_TTL > now else _NOT_STORED
            answer = json.loads(row.answer_json)
            if row.used_at + USED_STEP <= now:
                row.used_at = now
            return answer

    async def _store_answer(self, key: str, answer) -> None:
        now = self._clock()
        values = {
            "publisher_id": self._publisher_id,
            "key": key,
            "answer_json": None if answer is None else json.dumps(answer),
            "created_at": now,
            "used_at": now,
        }
        await self._upsert(PublisherExtraction, ("publisher_id", "key"), values)

    # --- reservations ---------------------------------------------------------------------------

    async def _reserved(self, page: Page, header: bool, soup) -> bool:
        """Whether the publisher reserves the page from text and data mining, in the answer's
        header, in the page or in its ``tdmrep.json``."""
        if header or extraction.meta_reserved(soup):
            return True
        url = parse_url(page.url)
        rules = await self._tdm_rules(url.join(extraction.TDMREP_PATH))
        return extraction.path_reserved(rules, url.path)

    async def _tdm_rules(self, start: httpx.URL) -> list[tuple[str, bool]]:
        """The rules of the origin's reservation file, read like robots.txt; none without one,
        ``mining_unreadable`` while it cannot be read."""
        if (known := self._tdm.get(str(start))) is not None:
            return known
        current = start
        for _hop in range(MAX_REDIRECTS + 1):
            if not on_website(current, self._website):
                break
            outcome = await self._load(str(current), fresh_since=None)
            if outcome is None:
                if not (await self._robots(current)).allows(str(current)):
                    break
                await self._reserve(self._interval)
                outcome = await self._request(current, robots=True)
                missing = outcome.status is not None and 400 <= outcome.status < 500
                readable = outcome.outcome in (PageOutcome.PAGE, PageOutcome.REDIRECT)
                await self._store(outcome, ROBOTS_TTL if readable or missing else ERROR_TTL)
                await self._done(outcome)
            else:
                self._line(outcome, stored=True)
            if outcome.outcome == PageOutcome.REDIRECT:
                try:
                    current = self._join(current, outcome.redirect_url)
                except Refused:
                    break
                continue
            rules = None
            if outcome.outcome == PageOutcome.PAGE:
                rules = extraction.tdm_rules(zlib.decompress(outcome.body))
            elif outcome.status is not None and 400 <= outcome.status < 500:
                rules = []
            if rules is None:
                break
            self._tdm[str(start)] = rules
            return rules
        raise ModelFailed("mining_unreadable")

    async def catalogue(self, query: Query, limit: int) -> list[Hit]:
        """The first ``limit`` products of the imported file for ``query``; links that do not
        lead to the website are left out. ``read`` gets the time of the import."""
        if not self._reads_catalogue:
            raise Refused("no_catalogue")
        async with self._sessionmaker() as session, session.begin():
            found = await catalogue.visible(session, self._publisher_id)
            if found is None:
                return []
            generation, imported_at = found
            hits = await catalogue.find(session, self._publisher_id, generation, query, limit)
        self.read["catalogue"] = imported_at
        for hit in hits:
            hit.link = normalize.link(hit.link, self._website_url or "", self)
        return hits

    @staticmethod
    def _join(base: httpx.URL, location: str) -> httpx.URL:
        try:
            joined = base.join(location)
        except (httpx.InvalidURL, ValueError, UnicodeError) as error:
            raise Refused("invalid_url") from error
        return parse_url(str(joined))

    @staticmethod
    def _error(outcome: _Outcome, url: httpx.URL) -> PublisherError:
        if outcome.outcome == PageOutcome.ROBOTS_DISALLOWED:
            return RobotsDisallowed("robots_disallowed")
        if outcome.outcome == PageOutcome.REFUSED:
            detail = (
                url.netloc.decode("ascii") if outcome.reason != "compressed" else None
            )  # the refused host
            return Refused(outcome.reason, detail)
        if outcome.outcome == PageOutcome.NOT_METADATA:
            return NotMetadata()
        if outcome.outcome == PageOutcome.TOO_LARGE:
            return TooLarge()
        detail = str(outcome.status) if outcome.reason == "http_error" else None
        return Failed(outcome.reason, detail)

    # --- one address ------------------------------------------------------------------------

    async def _outcome_of(self, url: httpx.URL) -> _Outcome:
        text = str(url)
        if not on_website(url, self._website):
            self._line(_Outcome(text, PageOutcome.REFUSED, reason="other_origin"))
            raise Refused("other_origin", host_of(url))
        if stored := await self._load(text, fresh_since=self._fresh_since):
            self._line(stored, stored=True)
            return stored
        rules = await self._robots(url)
        if not rules.allows(text):
            outcome = _Outcome(text, PageOutcome.ROBOTS_DISALLOWED, robots="disallowed")
            await self._store(outcome, ERROR_TTL)
            self._line(outcome)
            return outcome
        await self._reserve(max(self._interval, rules.delay))
        outcome = await self._request(url, robots=False)
        outcome.robots = "allowed"
        await self._store(
            outcome,
            PAGE_TTL if outcome.outcome in (PageOutcome.PAGE, PageOutcome.REDIRECT) else ERROR_TTL,
        )
        await self._done(outcome)
        return outcome

    async def _reserve(self, interval: float) -> None:
        wait = await self._slots.try_reserve(slot_target(self._publisher_id), interval)
        if wait > 0:
            raise Wait(wait, asked=wait > interval + 1)

    async def _request(self, url: httpx.URL, *, robots: bool) -> _Outcome:
        """One request. Overload is not an outcome: the moved slot keeps every process away."""
        text = str(url)
        self.requested += 1
        try:
            answer = await self._network.get(url, robots=robots)
        except Refused as error:
            return _Outcome(text, PageOutcome.REFUSED, reason=error.code)
        except NotMetadata:
            return _Outcome(text, PageOutcome.NOT_METADATA, status=200)
        except TooLarge:
            return _Outcome(text, PageOutcome.TOO_LARGE, status=200)
        except Failed as error:
            return _Outcome(text, PageOutcome.FAILED, reason=error.code)
        if answer.status in (429, 503):
            await self._overloaded(text, answer)
        if 300 <= answer.status < 400 and (location := answer.headers.get("location")):
            return _Outcome(text, PageOutcome.REDIRECT, status=answer.status, redirect_url=location)
        if answer.status != 200:
            return _Outcome(text, PageOutcome.FAILED, reason="http_error", status=answer.status)
        return _Outcome(
            text,
            PageOutcome.PAGE,
            status=200,
            content_type=answer.headers.get("content-type", "")[:255],
            body=zlib.compress(answer.body),
            mining_reserved=answer.headers.get("tdm-reservation", "").strip() == "1",
        )

    async def _overloaded(self, url: str, answer: Answer) -> None:
        seconds = self._pause(answer.headers.get("retry-after"))
        await self._slots.back_off(slot_target(self._publisher_id), seconds)
        line = self._as_line(_Outcome(url, PageOutcome.FAILED, "overloaded", answer.status))
        self.lines.append({**line, "retry": True})
        if self._on_request:
            await self._on_request()
        raise Overloaded(seconds)

    def _pause(self, retry_after: str | None) -> float:
        """Seconds of a ``Retry-After`` header (seconds or HTTP date)."""
        value = (retry_after or "").strip()
        if value.isascii() and value.isdigit():
            return min(float(value), MAX_PAUSE)
        try:
            until = parsedate_to_datetime(value)
            return min(max((until - self._clock()).total_seconds(), 0.0), MAX_PAUSE)
        except (TypeError, ValueError):
            return DEFAULT_PAUSE

    # --- robots.txt -------------------------------------------------------------------------

    async def _robots(self, url: httpx.URL) -> _Rules:
        """The rules of the origin of ``url`` (RFC 9309); ``RobotsDisallowed`` while they
        cannot be read."""
        start = url.join("/robots.txt")
        if known := self._rules.get(str(start)):
            return known
        current = start
        chain: list[_Outcome] = []
        for _hop in range(ROBOTS_MAX_REDIRECTS + 1):
            if not on_website(current, self._website):
                break  # a refused redirect forbids everything
            outcome = await self._load(str(current), fresh_since=None)
            fetched = outcome is None
            if outcome is None:
                await self._reserve(self._interval)
                outcome = await self._request(current, robots=True)
                await self._store(outcome, self._robots_ttl(outcome, current))
            self._line(outcome, stored=not fetched)
            if fetched and self._on_request:
                await self._on_request()
            if outcome.outcome == PageOutcome.REDIRECT:
                chain.append(outcome)
                try:
                    current = self._join(current, outcome.redirect_url)
                except Refused:
                    break
                continue
            if outcome.outcome == PageOutcome.PAGE:
                text = zlib.decompress(outcome.body).decode("utf-8", errors="replace")
                rules = _Rules(Protego.parse(text))
                if fetched and rules.delay > self._interval:
                    # The slot of this request was reserved before the delay was known.
                    await self._slots.back_off(slot_target(self._publisher_id), rules.delay)
            elif outcome.status is not None and 400 <= outcome.status < 500:
                rules = _Rules(None)  # there is no robots.txt
            elif outcome.reason == "refused_address" and not chain:
                raise Refused("refused_address", current.netloc.decode("ascii"))
            else:
                break
            self._rules[str(start)] = rules
            return rules
        else:
            # Too many redirects: unreadable for an hour, not for a day.
            for outcome in chain:
                await self._store(outcome, ERROR_TTL)
        raise RobotsDisallowed("robots_unreadable")

    def _robots_ttl(self, outcome: _Outcome, url: httpx.URL) -> timedelta:
        if outcome.outcome == PageOutcome.PAGE:
            return ROBOTS_TTL
        if outcome.outcome == PageOutcome.REDIRECT:
            try:
                followed = on_website(self._join(url, outcome.redirect_url), self._website)
            except Refused:
                followed = False
            return ROBOTS_TTL if followed else ERROR_TTL
        if outcome.status is not None and 400 <= outcome.status < 500:
            return ROBOTS_TTL
        return ERROR_TTL

    # --- the store --------------------------------------------------------------------------

    async def _load(self, url: str, *, fresh_since: datetime | None) -> _Outcome | None:
        async with self._sessionmaker() as session:
            row = await session.get(PublisherPage, (self._publisher_id, url_hash(url)))
        if row is None or row.expires_at <= self._clock():
            return None
        if fresh_since is not None and row.fetched_at < fresh_since:
            return None
        return _Outcome(
            url,
            row.outcome,
            row.reason,
            row.status,
            row.redirect_url,
            row.content_type,
            row.body,
            row.robots,
            row.fetched_at,
            row.mining_reserved,
        )

    async def _store(self, outcome: _Outcome, ttl: timedelta) -> None:
        now = self._clock()
        outcome.fetched_at = outcome.fetched_at or now
        values = {
            "publisher_id": self._publisher_id,
            "url_hash": url_hash(outcome.url),
            "url": outcome.url,
            "outcome": outcome.outcome,
            "reason": outcome.reason,
            "status": outcome.status,
            "redirect_url": outcome.redirect_url,
            "content_type": outcome.content_type,
            "body": outcome.body,
            "robots": outcome.robots,
            "fetched_at": outcome.fetched_at,
            "expires_at": outcome.fetched_at + ttl,
            "mining_reserved": outcome.mining_reserved,
        }
        await self._upsert(PublisherPage, ("publisher_id", "url_hash"), values)

    async def _upsert(self, table, key: tuple[str, ...], values: dict) -> None:
        try:
            async with self._sessionmaker() as session, session.begin():
                insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
                statement = insert(table).values(**values)
                await session.execute(
                    statement.on_conflict_do_update(
                        index_elements=list(key),
                        set_={name: statement.excluded[name] for name in values if name not in key},
                    )
                )
        except IntegrityError as error:
            raise PublisherGone from error

    # --- what was asked ---------------------------------------------------------------------

    def _as_line(self, outcome: _Outcome, *, stored: bool = False) -> dict:
        before = self._fresh_since is None or (
            outcome.fetched_at is not None and outcome.fetched_at < self._fresh_since
        )
        return {
            "key": url_hash(outcome.url),
            "url": self._mask(outcome.url),
            "status": outcome.status,
            "outcome": outcome.outcome.value,
            "reason": outcome.reason,
            "robots": outcome.robots,
            "cached": stored and before,
            "retry": False,
        }

    def _line(self, outcome: _Outcome, *, stored: bool = False) -> None:
        line = self._as_line(outcome, stored=stored)
        if not any(seen["key"] == line["key"] and not seen["retry"] for seen in self.lines):
            self.lines.append(line)

    async def _done(self, outcome: _Outcome) -> None:
        self._line(outcome)
        if self._on_request:
            await self._on_request()


async def cleanup(
    sessionmaker: async_sessionmaker,
    now: datetime | None = None,
    limit: int = CACHE_LIMIT_BYTES,
) -> None:
    """Remove expired outcomes, and the oldest ones while the stored pages exceed ``limit``;
    also stored answers of the language model that are not used any more."""
    now = now or utcnow()
    async with sessionmaker() as session, session.begin():
        await session.execute(delete(PublisherPage).where(PublisherPage.expires_at <= now))
        await session.execute(
            delete(PublisherExtraction).where(
                or_(
                    PublisherExtraction.used_at <= now - UNUSED_TTL,
                    and_(
                        PublisherExtraction.answer_json.is_(None),
                        PublisherExtraction.created_at <= now - UNUSABLE_TTL,
                    ),
                )
            )
        )
        size = func.coalesce(func.length(PublisherPage.body), 0)
        excess = (await session.scalar(select(func.sum(size))) or 0) - limit
        while excess > 0:
            rows = (
                await session.execute(
                    select(PublisherPage.publisher_id, PublisherPage.url_hash, size)
                    .where(PublisherPage.body.is_not(None))
                    .order_by(PublisherPage.fetched_at, PublisherPage.url_hash)
                    .limit(200)
                )
            ).all()
            if not rows:
                return
            oldest = []
            for publisher_id, digest, length in rows:
                oldest.append((publisher_id, digest))
                excess -= length
                if excess <= 0:
                    break
            await session.execute(
                delete(PublisherPage).where(
                    tuple_(PublisherPage.publisher_id, PublisherPage.url_hash).in_(oldest)
                )
            )
