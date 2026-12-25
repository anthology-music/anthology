"""Searching works at publishers (spec: publishers, Searching a work at publishers, Automatic
publisher search, After a catalogue import): one search of one work at one publisher, storing
what matches, the outcome, which works are due, and starting the searches of many works.

``search_work`` lets ``Wait`` and ``Overloaded`` through: the job item then waits and starts
again, and the stored pages make the repetition cheap.
"""

import logging
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Select, and_, func, or_, select, union_all, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.core.changes import ChangeOperation, ChangeScope, record_audit, record_changes
from anthology.jobs import service as jobs
from anthology.jobs.models import PriorityClass
from anthology.publishers import catalogue, editions, matching, review
from anthology.publishers.adapters.base import Hit, reads_catalogue
from anthology.publishers.client import PublisherClient
from anthology.publishers.errors import (
    Failed,
    Outdated,
    Overloaded,
    PublisherError,
    PublisherGone,
    Wait,
)
from anthology.publishers.matching import WorkFacts
from anthology.publishers.models import (
    LinkOrigin,
    LinkState,
    Publisher,
    PublisherSearch,
    SearchOutcome,
)
from anthology.publishers.service import PublisherAccess, config_of
from anthology.publishers.service import changed as publisher_changed
from anthology.review import service as review_list
from anthology.review.models import ReviewOrigin
from anthology.tagging.models import ProvenanceSource
from anthology.works import service as works

logger = logging.getLogger(__name__)

# Change entries of the searches of a work (stream publishers.searches), named by the work.
SEARCHES = "publisher_search"
# The job of a manual search, the job of the daily search of one publisher, and its schedule
# (another type: the scheduler skips an occurrence while a job of its type is unfinished).
SEARCH_JOB = "publisher_search"
CATALOGUE_JOB = "publisher_catalogue"
# The search of a whole catalogue file, and the works one of its items searches.
FILE_SEARCH_JOB = "publisher_file_search"
FILE_BATCH = 50
SCHEDULE_TYPE = "publisher_catalogue_daily"
# Works of one daily job.
DUE_LIMIT = 200
# Results read per query.
LIMIT = 5
AGAIN_AFTER = timedelta(days=90)
RETRY_AFTER = timedelta(days=1)
# Codes that are failures of the publisher, not of one search.
PUBLISHER_FAILURES = frozenset(
    {
        "unreachable",
        "server_error",
        "overloaded",
        "robots_disallowed",
        "robots_unreadable",
        "model_unavailable",
        "model_rejected",
        "model_context",
        "mining_unreadable",
    }
)
# Parts of the daily limit of the language model: a fifth is kept for people.
AUTOMATIC_SHARE = 0.8


class Stopped(Exception):
    """Nothing of this search is stored: ``deleted``, ``deactivated``, ``changed``,
    ``adapter_unavailable``, ``model_changed`` (the publisher) or ``work_deleted``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Outcome:
    outcome: SearchOutcome
    code: str | None = None
    matches: int = 0
    # The catalogue generation that was searched; None for a website.
    generation: uuid.UUID | None = None


async def search_changed(session: AsyncSession, work_ids: Sequence[uuid.UUID]) -> None:
    await record_changes(
        session,
        entity_type=SEARCHES,
        entity_ids=list(work_ids),
        operation=ChangeOperation.UPDATE,
        scope=ChangeScope.SHARED,
    )


def _check(publisher: Publisher | None, config_version: int) -> Publisher:
    if publisher is None:
        raise Stopped("deleted")
    if not publisher.active:
        raise Stopped("deactivated")
    if publisher.config_version != config_version:
        raise Stopped("changed")
    return publisher


async def _locked(
    session: AsyncSession, publisher_id: uuid.UUID, config_version: int, work_id: uuid.UUID
):
    """The publisher and the work, locked and read again (design: Lock order)."""
    publisher = _check(
        await session.get(Publisher, publisher_id, with_for_update=True, populate_existing=True),
        config_version,
    )
    await review_list.lock_subject(session, editions.SUBJECT, work_id)
    work = await works.lock_work(session, work_id)
    if work is None:
        raise Stopped("work_deleted")
    return publisher, work


async def _gone(access: PublisherAccess, work_id: uuid.UUID) -> Stopped:
    """Why a foreign key failed (SQLite has no row locks): the work or the publisher."""
    async with access.sessionmaker() as session:
        exists = await works.exists(session, work_id)
    return Stopped("deleted" if exists else "work_deleted")


async def _replaced(
    session: AsyncSession, publisher_id: uuid.UUID, generation: uuid.UUID | None
) -> bool:
    """Whether the searched catalogue was replaced meanwhile."""
    if generation is None:
        return False
    current = await catalogue.visible(session, publisher_id)
    return current is None or current[0] != generation


async def _repeated(session: AsyncSession, publisher_id: uuid.UUID, work_id: uuid.UUID) -> bool:
    return bool(
        await session.scalar(
            select(PublisherSearch.repeat).where(
                PublisherSearch.publisher_id == publisher_id, PublisherSearch.work_id == work_id
            )
        )
    )


async def store_match(
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    config_version: int,
    work_id: uuid.UUID,
    hit: Hit,
    fetched_at: datetime,
    generation: uuid.UUID | None = None,
) -> bool:
    """What follows one hit, in one transaction (design: After a match); returns whether it
    matched the work. A hit from a catalogue that was replaced meanwhile is not stored."""
    try:
        async with access.sessionmaker() as session, session.begin():
            publisher, work = await _locked(session, publisher_id, config_version, work_id)
            if await _replaced(session, publisher_id, generation):
                return False
            match = matching.match(await editions.facts(session, work), hit)
            if match is None:
                return False
            if hit.from_model and await editions.known_elsewhere(session, publisher, work.id, hit):
                return True
            stored = await editions.store(session, publisher, hit, fetched_at)
            if stored is None:
                return False
            publication, previous = stored
            # Linked: only the publication's data changed. Unlinked or rejected: nothing.
            link = await editions.link_of(session, publication.id, work.id)
            if link is not None:
                # After an import the additions of a confirmed product are suggested again.
                if (
                    link.state == LinkState.LINKED
                    and match.confirmed
                    and await _repeated(session, publisher_id, work_id)
                ):
                    await review.propose(
                        session, work, publisher, publication, hit, match, link=False
                    )
                return True
            if previous is not None:
                await review_list.close_suggestion(
                    session,
                    editions.TYPE,
                    editions.suppression(work.id, publisher.id, previous),
                    "source_changed",
                )
            if match.confirmed:
                # Its key would suppress the entry with the additions.
                await review_list.close_suggestion(
                    session,
                    editions.TYPE,
                    editions.suppression(work.id, publisher.id, publication.product_key),
                    "source_changed",
                )
                await editions.add_link(
                    session, publication.id, work.id, LinkOrigin.IDENTIFIER, user_id=None
                )
                await works.fill_empty(
                    session,
                    work.id,
                    review.values_of(hit),
                    user_id=None,
                    source=ProvenanceSource.PUBLISHER,
                )
            if not hit.from_model:
                # An undecided entry of a language model for this product is made again.
                await review_list.close_suggestion(
                    session,
                    editions.TYPE,
                    editions.suppression(work.id, publisher.id, publication.product_key),
                    "source_changed",
                    origin=ReviewOrigin.LLM,
                )
            await review.propose(
                session, work, publisher, publication, hit, match, link=not match.confirmed
            )
            return True
    except IntegrityError as error:  # deleted meanwhile
        raise await _gone(access, work_id) from error


def _client(access: PublisherAccess, publisher: Publisher, manual: bool) -> PublisherClient:
    return access.client(
        publisher.id,
        publisher.website,
        publisher.rate_limit_per_min,
        adapter_type=publisher.adapter_type,
        config_version=publisher.config_version,
        share=1.0 if manual else AUTOMATIC_SHARE,
    )


async def search_work(
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    config_version: int,
    work_id: uuid.UUID,
    *,
    manual: bool = False,
) -> Outcome:
    """Search one work at one publisher and store what matches. ``manual``: a person asked, so
    the whole daily limit of the language model may be used."""
    async with access.sessionmaker() as session:
        publisher = _check(await session.get(Publisher, publisher_id), config_version)
        if not await works.exists(session, work_id):
            raise Stopped("work_deleted")
        facts: WorkFacts = await editions.facts(session, await works.get_work(session, work_id))
    adapter = access.adapters.get(publisher.adapter_type)
    if adapter is None:
        raise Stopped("adapter_unavailable")
    client = _client(access, publisher, manual)
    config = config_of(publisher)
    queries = matching.queries(facts)
    generation = None
    if reads_catalogue(adapter):
        # The person only orders the products: without it nothing more would be found.
        queries = queries[:1]
        async with access.sessionmaker() as session:
            current = await catalogue.visible(session, publisher_id)
        generation = current[0] if current else None
    try:
        hits: list[Hit] = []
        for query in queries:
            hits = await adapter.search(client, config, query, LIMIT)
            if hits:
                break
        client.mark(hits)
        matched = 0
        for hit in hits:
            if not reads_catalogue(adapter):
                hit.key = None  # only the catalogue says what a product is recognised by
            if matching.match(facts, hit) is None:
                continue
            fetched_at = client.read.get(hit.link or "") or min(
                client.read.values(), default=access.clock()
            )
            matched += await store_match(
                access, publisher_id, config_version, work_id, hit, fetched_at, generation
            )
    except (Wait, Overloaded, Stopped):
        raise
    except Outdated as error:
        raise Stopped(error.reason) from None
    except PublisherGone as error:
        raise Stopped("deleted") from error
    except PublisherError as error:
        code = error.code
        if isinstance(error, Failed) and code == "http_error" and (error.detail or "") >= "500":
            code = "server_error"
        return Outcome(SearchOutcome.FAILED, code, generation=generation)
    except Exception as error:
        # Neither the message nor the log: the text of an error may contain an address.
        logger.warning("publisher search failed: %s", type(error).__name__)
        return Outcome(SearchOutcome.FAILED, "error", generation=generation)
    finally:
        if client.requested:
            await _queried(access, publisher_id)
    # A reserved page or an unusable answer says more than "unreadable" or "nothing found".
    if client.unread and not any(hit.complete for hit in hits):
        return Outcome(SearchOutcome.FAILED, client.unread, matched, generation)
    if any(matching.unreadable(facts, hit) for hit in hits):
        return Outcome(SearchOutcome.FAILED, "page_unreadable", matched, generation)
    state = SearchOutcome.FOUND if matched else SearchOutcome.NOTHING_FOUND
    return Outcome(state, None, matched, generation)


async def _queried(access: PublisherAccess, publisher_id: uuid.UUID) -> None:
    async with access.sessionmaker() as session, session.begin():
        await session.execute(
            update(Publisher)
            .where(Publisher.id == publisher_id)
            .values(last_queried_at=access.clock())
        )
        await publisher_changed(session, publisher_id)


async def _upsert(
    session: AsyncSession, publisher_id: uuid.UUID, work_id: uuid.UUID, values: dict
) -> None:
    insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    statement = insert(PublisherSearch).values(publisher_id=publisher_id, work_id=work_id, **values)
    await session.execute(
        statement.on_conflict_do_update(index_elements=["publisher_id", "work_id"], set_=values)
    )


async def record(
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    config_version: int,
    work_id: uuid.UUID,
    outcome: Outcome,
) -> None:
    """Store the outcome, unless the publisher or the work changed meanwhile. A search of a
    catalogue that was replaced meanwhile is due at once."""
    now = access.clock()
    failed = outcome.outcome == SearchOutcome.FAILED
    try:
        async with access.sessionmaker() as session, session.begin():
            await _locked(session, publisher_id, config_version, work_id)
            stale = await _replaced(session, publisher_id, outcome.generation)
            again = now + (RETRY_AFTER if failed else AGAIN_AFTER)
            values = {
                "searched_at": now,
                "config_version": config_version,
                "outcome": outcome.outcome,
                "code": outcome.code,
                "matches": outcome.matches,
                "next_at": now if stale else again,
                "started_at": None,
            }
            if not failed and not stale:
                values["repeat"] = False
            await _upsert(session, publisher_id, work_id, values)
            await search_changed(session, [work_id])
    except IntegrityError as error:
        raise await _gone(access, work_id) from error


async def started_at(
    access: PublisherAccess, publisher_id: uuid.UUID, work_id: uuid.UUID
) -> datetime:
    """When the running search first tried; now on its first attempt."""
    now = access.clock()
    try:
        async with access.sessionmaker() as session, session.begin():
            row = await session.get(PublisherSearch, (publisher_id, work_id))
            if row is not None and row.started_at is not None:
                return row.started_at
            await _upsert(session, publisher_id, work_id, {"started_at": now})
    except IntegrityError as error:  # the publisher or the work is gone
        raise await _gone(access, work_id) from error
    return now


# --- starting searches ------------------------------------------------------------------------


class SearchError(Exception):
    """``code``: ``not_found`` or ``no_active_publisher``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def active_publishers(
    session: AsyncSession, access: PublisherAccess, *, lock: bool = False
) -> list[Publisher]:
    """The publishers that are queried: active, with an installed adapter."""
    query = (
        select(Publisher)
        .where(Publisher.active.is_(True), Publisher.adapter_type.in_(list(access.adapters)))
        .order_by(Publisher.id)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    return list(await session.scalars(query))


async def start_search(
    session: AsyncSession, access: PublisherAccess, work_id: uuid.UUID, user_id: uuid.UUID
) -> uuid.UUID:
    """Search a work at all active publishers, or return the job that already does."""
    publishers = await active_publishers(session, access, lock=True)
    work = await works.lock_work(session, work_id)
    if work is None:
        raise SearchError("not_found")
    job_ids = await session.scalars(
        select(PublisherSearch.job_id)
        .where(PublisherSearch.work_id == work_id, PublisherSearch.job_id.is_not(None))
        .distinct()
    )
    for job_id in list(job_ids):
        if await jobs.is_unfinished(session, job_id):
            return job_id
    if not publishers:
        raise SearchError("no_active_publisher")
    publishers.sort(key=lambda publisher: publisher.sort_name)
    # A job starts its items again only when all that run together have ended, so a slow model
    # would delay every publisher of its job: each that uses one gets a job of its own.
    together = [p for p in publishers if not access.uses_model(p.adapter_type)]
    groups = [together] if together else []
    groups += [[p] for p in publishers if access.uses_model(p.adapter_type)]
    job_ids = []
    for group in groups:
        job = await jobs.create_job(
            session,
            type_=SEARCH_JOB,
            title=f"Publisher search: {work.title}"[:256],
            items=[publisher.name for publisher in group],
            created_by=user_id,
            params={
                "work_id": str(work_id),
                "publishers": [[str(p.id), p.config_version] for p in group],
            },
            priority_class=PriorityClass.INTERACTIVE,
            parallel_items=len(group),
        )
        for publisher in group:
            await _upsert(session, publisher.id, work_id, {"job_id": job.id, "started_at": None})
        job_ids.append(job.id)
    await record_audit(
        session,
        entity_type=editions.SUBJECT,
        entity_id=work_id,
        action="publisher_search",
        user_id=user_id,
    )
    await search_changed(session, [work_id])
    # The one of a publisher with a model runs longest.
    return job_ids[-1]


def _due_queries(publisher: Publisher, now: datetime) -> list[tuple[Select, list]]:
    """The due works of a publisher in three groups, each with its order: those never searched
    there with its current configuration, then those searched long ago, then failed ones. They
    are arranged works and those an imported catalogue file is to be searched for."""
    arranged = works.arranged_works()
    work_id = arranged.selected_columns[0]
    search = PublisherSearch
    own = search.publisher_id == publisher.id
    stale = or_(search.searched_at.is_(None), search.config_version < publisher.config_version)
    never = arranged.outerjoin(search, and_(search.work_id == work_id, own)).where(
        or_(search.work_id.is_(None), stale)
    )
    repeated = select(search.work_id).where(
        own, search.repeat, stale, search.work_id.not_in(arranged)
    )
    first = union_all(never, repeated).subquery()
    queries = [(select(first.c[0]), [first.c[0]])]
    for failed in (False, True):
        outcome = search.outcome == SearchOutcome.FAILED
        query = select(search.work_id).where(
            own,
            search.next_at <= now,
            search.searched_at.is_not(None),
            search.config_version == publisher.config_version,
            outcome if failed else ~outcome,
            or_(search.work_id.in_(arranged), search.repeat),
        )
        queries.append((query, [search.next_at, search.work_id]))
    return queries


async def due_works(
    session: AsyncSession, publisher: Publisher, now: datetime, limit: int = DUE_LIMIT
) -> list[uuid.UUID]:
    """The first ``limit`` works the automatic search asks this publisher about."""
    due: list[uuid.UUID] = []
    for query, order in _due_queries(publisher, now):
        if len(due) >= limit:
            break
        due.extend(await session.scalars(query.order_by(*order).limit(limit - len(due))))
    return due


async def due_count(session: AsyncSession, publisher: Publisher, now: datetime) -> int:
    total = 0
    for query, _order in _due_queries(publisher, now):
        total += await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return total


async def start_file_search(
    session: AsyncSession, access: PublisherAccess, publisher: Publisher, created_by: uuid.UUID
) -> uuid.UUID | None:
    """Search all due works in the publisher's catalogue file, without a daily limit; an
    unfinished search of this publisher is stopped. The caller holds the lock of the
    publisher. Each item takes the next due works, so the job carries no list of them."""
    if publisher.catalogue_job_id is not None:
        await jobs.stop_job(session, publisher.catalogue_job_id)
    count = await due_count(session, publisher, access.clock())
    if not count:
        return None
    job = await jobs.create_job(
        session,
        type_=FILE_SEARCH_JOB,
        title=f"Publisher catalogue file: {publisher.name}"[:256],
        items=[publisher.name] * math.ceil(count / FILE_BATCH),
        created_by=created_by,
        params={"publisher_id": str(publisher.id), "config_version": publisher.config_version},
    )
    publisher.catalogue_job_id = job.id
    await session.flush()
    return job.id


async def start_catalogue(
    session: AsyncSession, access: PublisherAccess, created_by: uuid.UUID
) -> uuid.UUID | None:
    """One job per active publisher with due works whose last one is finished; returns the
    last job created."""
    created = None
    now = access.clock()
    # The lock of the publisher: two processes cannot start two.
    for publisher in await active_publishers(session, access, lock=True):
        if publisher.catalogue_job_id is not None and await jobs.is_unfinished(
            session, publisher.catalogue_job_id
        ):
            continue
        if access.reads_catalogue(publisher.adapter_type):
            created = await start_file_search(session, access, publisher, created_by) or created
            continue
        due = await due_works(session, publisher, now)
        if not due:
            continue
        # A cancelled search leaves its start behind; the pause limit counts from the new one.
        await session.execute(
            update(PublisherSearch)
            .where(PublisherSearch.publisher_id == publisher.id, PublisherSearch.work_id.in_(due))
            .values(started_at=None)
        )
        titles = await works.titles(session, due)
        job = await jobs.create_job(
            session,
            type_=CATALOGUE_JOB,
            title=f"Publisher catalogue: {publisher.name}"[:256],
            items=[titles[work_id][:256] for work_id in due],
            created_by=created_by,
            params={
                "publisher_id": str(publisher.id),
                "config_version": publisher.config_version,
                "work_ids": [str(work_id) for work_id in due],
                "started": now.isoformat(),
            },
        )
        publisher.catalogue_job_id = created = job.id
    await session.flush()
    return created


async def failures_in_a_row(
    session: AsyncSession, publisher_id: uuid.UUID, work_ids: Sequence[uuid.UUID], since: datetime
) -> int:
    """How many of the job's last searched works failed because of the publisher."""
    rows = {
        row.work_id: row
        for row in await session.scalars(
            select(PublisherSearch).where(
                PublisherSearch.publisher_id == publisher_id,
                PublisherSearch.work_id.in_(work_ids),
                PublisherSearch.searched_at >= since,
            )
        )
    }
    count = 0
    for work_id in reversed(work_ids):
        if (row := rows.get(work_id)) is None:
            continue
        if row.outcome != SearchOutcome.FAILED or row.code not in PUBLISHER_FAILURES:
            break
        count += 1
    return count
