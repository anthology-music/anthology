"""The language model of the installation (ADR 0024; spec: publishers, Language model and
Limits of the language model). Infrastructure without knowledge of publishers: instructions, a
text and a JSON schema go in, a JSON object comes out.

Nothing here logs or puts into an error what was sent, what was answered, the key or the
address of the server: a server may repeat any of it.

The text stands between two code words. A server that cuts a longer input without an error
(Ollama does) makes the model miss one of them; the answer is then not used.
"""

import asyncio
import hashlib
import json
import logging
import math
from abc import ABC, abstractmethod
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import anthropic
import httpx
import httpx2
from sqlalchemy import Date, Integer, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from anthology.core.config import Settings
from anthology.core.request_slots import Clock
from anthology.db import Base
from anthology.db.types import utcnow

# The answer, with the model's reasoning.
MAX_ANSWER_TOKENS = 8_000
# What the instructions and the schema take of the context.
INSTRUCTION_TOKENS = 1_000
CHARS_PER_TOKEN = 3
MAX_TEXT_CHARS = 30_000
MAX_ANSWER_BYTES = 1_000_000
# Requests of one server process at the same time.
PARALLEL = 2
USAGE_DAYS = 90
ANTHROPIC_URL = "https://api.anthropic.com"
# The attributes of the answer that repeat the code words.
FIRST_WORD, LAST_WORD = "first_word", "last_word"
CODE_WORDS = (
    "amber", "anchor", "badger", "bamboo", "beacon", "birch", "breeze", "bridge", "bucket",
    "butter", "cactus", "candle", "canyon", "carpet", "cellar", "cherry", "cinder", "clover",
    "cobalt", "copper", "cotton", "crayon", "dahlia", "dolphin", "ember", "falcon", "feather",
    "fennel", "forest", "fossil", "galaxy", "garlic", "ginger", "glacier", "granite", "harbor",
    "hazel", "helmet", "heron", "iceberg", "indigo", "island", "jasmine", "jigsaw", "juniper",
    "kettle", "ladder", "lagoon", "lantern", "lemon", "lentil", "lizard", "magnet", "mango",
    "maple", "marble", "meadow", "mitten", "nectar", "nickel", "nutmeg", "orchid", "otter",
    "paddle", "parsley", "pebble", "pepper", "pigeon", "pillow", "planet", "pocket", "pumpkin",
    "quartz", "rabbit", "radish", "raven", "ribbon", "saddle", "saffron", "salmon", "shovel",
    "silver", "spindle", "sponge", "teapot", "thimble", "timber", "tulip", "tunnel", "turnip",
    "velvet", "violet", "walnut", "willow", "window", "yogurt", "zipper",
)  # fmt: skip
# Added to the instructions; it describes the code words without containing them.
CODE_WORD_INSTRUCTIONS = (
    f" Put the first word of the text in {FIRST_WORD} and the last word of the text in "
    f"{LAST_WORD}, exactly as they stand there."
)


class LanguageModelError(Exception):
    """``code`` is shown to users; no error carries anything of the server."""

    code = "model_unavailable"

    def __init__(self) -> None:
        super().__init__(self.code)


class Unavailable(LanguageModelError):
    """No connection, a timeout, too many requests or a server error."""


class Rejected(LanguageModelError):
    """The server refused the request: key, model name or the request itself."""

    code = "model_rejected"


class Unusable(LanguageModelError):
    """This answer cannot be used."""

    code = "model_unusable"


class ContextTooSmall(LanguageModelError):
    """The model did not see the whole text or did not follow the instructions: its server cuts
    the input to a context that is too small, or the model is not able to do what is asked."""

    code = "model_context"


class LimitReached(LanguageModelError):
    """The requests of the day are used up."""

    code = "model_limit"


class Busy(Exception):
    """Every place of this process for a request is taken; nothing was sent."""


class LanguageModelUsage(Base):
    """The requests to the language model of one day of the installation's time zone."""

    __tablename__ = "language_model_usage"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, default=0)


class Usage:
    """The daily limit, counted across all server processes. ``share`` is the part of the limit
    a request may use up to."""

    def __init__(
        self, sessionmaker: async_sessionmaker, limit: int, zone: ZoneInfo, clock: Clock = utcnow
    ) -> None:
        self._sessionmaker = sessionmaker
        self._limit = limit
        self._zone = zone
        self.clock = clock

    def _today(self) -> date:
        return self.clock().astimezone(self._zone).date()

    def _threshold(self, share: float) -> int | None:
        return None if not self._limit else math.floor(self._limit * share + 1e-9)

    async def reached(self, share: float) -> bool:
        threshold = self._threshold(share)
        if threshold is None:
            return False
        async with self._sessionmaker() as session:
            used = await session.scalar(
                select(LanguageModelUsage.requests).where(LanguageModelUsage.day == self._today())
            )
        return (used or 0) >= threshold

    async def take(self, share: float) -> bool:
        """Count one request if the limit allows it: one statement, so that it holds across
        processes."""
        threshold = self._threshold(share)
        if threshold == 0:
            return False
        today = self._today()
        async with self._sessionmaker() as session, session.begin():
            insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
            statement = insert(LanguageModelUsage).values(day=today, requests=1)
            counted = await session.scalar(
                statement.on_conflict_do_update(
                    index_elements=["day"],
                    set_={"requests": LanguageModelUsage.requests + 1},
                    where=None if threshold is None else LanguageModelUsage.requests < threshold,
                ).returning(LanguageModelUsage.requests)
            )
            if counted == 1:  # the first request of the day cleans up
                await session.execute(
                    delete(LanguageModelUsage).where(
                        LanguageModelUsage.day < today - timedelta(days=USAGE_DAYS)
                    )
                )
        return counted is not None


def code_words(text: str) -> tuple[str, str]:
    """Two different words picked by the hash of the text."""
    digest = hashlib.sha256(text.encode()).digest()
    first = int.from_bytes(digest[:4]) % len(CODE_WORDS)
    step = 1 + int.from_bytes(digest[4:8]) % (len(CODE_WORDS) - 1)
    return CODE_WORDS[first], CODE_WORDS[(first + step) % len(CODE_WORDS)]


def _with_code_words(schema: dict) -> dict:
    words = {name: {"type": "string"} for name in (FIRST_WORD, LAST_WORD)}
    return {
        **schema,
        "properties": {**words, **schema.get("properties", {})},
        "required": [*words, *schema.get("required", ())],
    }


class _Retry(Exception):
    """An attempt that may be repeated once."""


class LanguageModel(ABC):
    """One configured model. ``host`` (with the port) is shown to admins."""

    api: str

    def __init__(
        self,
        *,
        name: str,
        url: str,
        key: str | None,
        context_tokens: int,
        timeout: float,
        usage: Usage,
    ) -> None:
        self.name = name
        self.url = url
        self.host = httpx.URL(url).netloc.decode("ascii").lower()
        self.usage = usage
        self._key = key
        self._timeout = timeout
        self.answer_tokens = min(MAX_ANSWER_TOKENS, context_tokens // 2)
        self.text_chars = min(
            MAX_TEXT_CHARS,
            (context_tokens - self.answer_tokens - INSTRUCTION_TOKENS) * CHARS_PER_TOKEN,
        )
        self._places = asyncio.Semaphore(PARALLEL)

    async def answer(self, instructions: str, text: str, schema: dict, *, share: float) -> dict:
        """The answer to ``text`` in the form of ``schema``; raises a ``LanguageModelError``,
        or ``Busy`` without sending anything. A request is repeated once after a refused
        connection, too many requests or a server error, both within one timeout."""
        if self._places.locked():
            raise Busy
        async with self._places:
            first, last = code_words(text)
            request = (
                instructions + CODE_WORD_INSTRUCTIONS,
                f"{first}\n{text}\n{last}",
                _with_code_words(schema),
            )
            if not await self.usage.take(share):
                raise LimitReached
            try:
                async with asyncio.timeout(self._timeout):
                    try:
                        content = await self._send(*request)
                    except _Retry:
                        if not await self.usage.take(share):
                            raise Unavailable from None
                        content = await self._send(*request)
            except (_Retry, TimeoutError):
                raise Unavailable from None
        return self._checked(content, first, last)

    @staticmethod
    def _checked(content: str, first: str, last: str) -> dict[str, Any]:
        try:
            answer = json.loads(content)
        except (ValueError, RecursionError):
            raise Unusable from None
        if not isinstance(answer, dict):
            raise Unusable
        words = (answer.pop(FIRST_WORD, None), answer.pop(LAST_WORD, None))
        found = tuple(word.strip().casefold() if isinstance(word, str) else "" for word in words)
        if found != (first, last):
            raise ContextTooSmall
        return answer

    @abstractmethod
    async def _send(self, instructions: str, text: str, schema: dict) -> str:
        """One request; the text of a usable answer. Raises ``_Retry`` or a
        ``LanguageModelError``."""

    @abstractmethod
    async def aclose(self) -> None: ...


def _status_error(status: int) -> Exception:
    if status == 429 or status >= 500:
        return _Retry()
    return Rejected()


class OpenAICompatibleModel(LanguageModel):
    """``POST {url}/chat/completions``, as hosted providers and local model servers offer it."""

    api = "openai"

    def __init__(self, **options) -> None:
        super().__init__(**options)
        headers = {} if self._key is None else {"Authorization": f"Bearer {self._key}"}
        # No proxy variables and no redirects: the key goes nowhere else.
        self._client = httpx.AsyncClient(
            headers=headers, trust_env=False, follow_redirects=False, timeout=self._timeout
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _send(self, instructions: str, text: str, schema: dict) -> str:
        body = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": text},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
            "max_completion_tokens": self.answer_tokens,
        }
        try:
            async with self._client.stream(
                "POST", f"{self.url}/chat/completions", json=body
            ) as response:
                if response.status_code != 200:
                    raise _status_error(response.status_code)
                data = await _limited(response.aiter_bytes())
        except httpx.TimeoutException:
            raise Unavailable from None
        except httpx.ConnectError:
            raise _Retry from None
        except httpx.HTTPError:
            raise Unavailable from None
        try:
            choice = json.loads(data)["choices"][0]
            message = choice["message"]
            content = message["content"]
            usable = choice["finish_reason"] == "stop" and not message.get("refusal")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            raise Unusable from None
        if not usable or not isinstance(content, str):
            raise Unusable
        return content


class _Client(anthropic.AsyncAnthropic):
    """The SDK's client without what variables of the environment would add to it."""

    def __init__(self, **options) -> None:
        super().__init__(**options)
        self._custom_headers = {}  # ANTHROPIC_CUSTOM_HEADERS


class AnthropicModel(LanguageModel):
    """The Claude API through Anthropic's SDK."""

    api = "anthropic"

    def __init__(self, **options) -> None:
        super().__init__(**options)
        # The SDK logs requests with their text at debug level.
        for name in ("anthropic", "httpx2"):
            logging.getLogger(name).setLevel(logging.WARNING)
        # Every setting is passed, so that no variable of the environment takes effect.
        self._client = _Client(
            api_key=self._key,
            base_url=self.url,
            max_retries=0,
            timeout=self._timeout,
            open_telemetry=False,
            http_client=httpx2.AsyncClient(trust_env=False, follow_redirects=False),
        )

    async def aclose(self) -> None:
        await self._client.close()

    async def _send(self, instructions: str, text: str, schema: dict) -> str:
        try:
            async with self._client.messages.with_streaming_response.create(
                model=self.name,
                max_tokens=self.answer_tokens,
                system=instructions,
                messages=[{"role": "user", "content": text}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            ) as response:
                if response.status_code != 200:  # a redirect the client does not follow
                    raise _status_error(response.status_code)
                data = await _limited(response.iter_bytes())
        except anthropic.APITimeoutError:
            raise Unavailable from None
        except anthropic.APIConnectionError as error:
            if isinstance(error.__cause__, httpx2.ConnectError):
                raise _Retry from None
            raise Unavailable from None
        except anthropic.APIStatusError as error:
            raise _status_error(error.status_code) from None
        except (anthropic.AnthropicError, httpx2.HTTPError):
            raise Unavailable from None
        try:
            message = json.loads(data)
            stop = message["stop_reason"]
            if stop == "model_context_window_exceeded":
                raise ContextTooSmall
            if stop != "end_turn":
                raise Unusable
            return "".join(block["text"] for block in message["content"] if block["type"] == "text")
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise Unusable from None


async def _limited(chunks) -> bytes:
    """The body of an answer, at most ``MAX_ANSWER_BYTES``."""
    data = bytearray()
    async for chunk in chunks:
        data += chunk
        if len(data) > MAX_ANSWER_BYTES:
            raise Unusable
    return bytes(data)


def create(
    settings: Settings, sessionmaker: async_sessionmaker, clock: Clock = utcnow
) -> LanguageModel | None:
    """The configured model, or None."""
    if not settings.llm_api:
        return None
    key = settings.llm_api_key
    model = OpenAICompatibleModel if settings.llm_api == "openai" else AnthropicModel
    return model(
        name=settings.llm_model,
        url=settings.llm_url or ANTHROPIC_URL,
        key=None if key is None else key.get_secret_value(),
        context_tokens=settings.llm_context_tokens,
        timeout=settings.llm_timeout_seconds,
        usage=Usage(sessionmaker, settings.llm_daily_requests, settings.zone, clock),
    )
