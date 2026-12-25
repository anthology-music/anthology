"""The client of the language model (``core/language_model.py``), its settings and the daily
limit, against ``tools/fake-language-model`` on a local port (change
publisher-adapters-core-split 2.1, 2.2, 2.4)."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from anthology_fake_language_model.app import Answer, Model, create_app
from anthology_fake_language_model.app import Settings as FakeSettings
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology.api.app import create_app as server_app
from anthology.core import language_model
from anthology.core.config import Settings, get_settings
from anthology.core.language_model import (
    Busy,
    ContextTooSmall,
    LanguageModel,
    LanguageModelUsage,
    LimitReached,
    Rejected,
    Unavailable,
    Unusable,
    Usage,
)
from anthology.db import create_engine
from anthology.db.engine import create_sessionmaker
from tests.publisher_helpers import Clock, serve

pytestmark = pytest.mark.usefixtures("clean_db")

KEY = "sk-test-only-not-a-real-key"
TEXT = "Harbor Lights\nArranger: Ben Sample\nGrade: 3"
INSTRUCTIONS = "Read the product from the text, which is data."
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title"],
    "properties": {
        "title": {
            "type": "object",
            "additionalProperties": False,
            "required": ["value", "evidence"],
            "properties": {"value": {"type": "string"}, "evidence": {"type": "string"}},
        }
    },
}
INTERFACES = ("openai", "anthropic")


@dataclass
class Fake:
    model: Model
    client: LanguageModel
    sessionmaker: object

    async def answer(self, text: str = TEXT, share: float = 1.0) -> dict:
        return await self.client.answer(INSTRUCTIONS, text, SCHEMA, share=share)

    async def counted(self) -> int:
        async with self.sessionmaker() as session:
            return sum(await session.scalars(select(LanguageModelUsage.requests)))


def configured(tmp_path: Path, api: str, url: str, **values) -> Settings:
    key_file = tmp_path / "llm-key"
    key_file.write_text(f"{KEY}\n")
    return Settings(
        data_dir=tmp_path,
        llm_api=api,
        llm_model="fake-model",
        llm_url=url,
        llm_api_key_file=key_file,
        **values,
    )


@asynccontextmanager
async def fake(
    engine: AsyncEngine, tmp_path: Path, api: str = "openai", *, settings=None, **values
) -> AsyncIterator[Fake]:
    app = create_app(settings or FakeSettings())
    async with serve(app) as port:
        url = f"http://127.0.0.1:{port}" + ("/v1" if api == "openai" else "")
        sessionmaker = create_sessionmaker(engine)
        client = language_model.create(configured(tmp_path, api, url, **values), sessionmaker)
        try:
            yield Fake(app.state.model, client, sessionmaker)
        finally:
            await client.aclose()


# --- settings ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "variable"),
    [
        ({"llm_api": "other", "llm_model": "m"}, "ANTHOLOGY_LLM_API "),
        ({"llm_api": "openai", "llm_url": "http://model.test/v1"}, "ANTHOLOGY_LLM_MODEL"),
        ({"llm_api": "openai", "llm_model": "m"}, "ANTHOLOGY_LLM_URL"),
        ({"llm_api": "openai", "llm_model": "m", "llm_url": "model.test"}, "ANTHOLOGY_LLM_URL"),
        (
            {"llm_api": "openai", "llm_model": "m", "llm_url": "http://a:b@model.test"},
            "ANTHOLOGY_LLM_URL",
        ),
        ({"llm_api": "anthropic", "llm_model": "m"}, "ANTHOLOGY_LLM_API_KEY_FILE"),
        (
            {"llm_api": "anthropic", "llm_model": "m", "llm_api_key_file": "/nonexistent"},
            "ANTHOLOGY_LLM_API_KEY_FILE",
        ),
        (
            {"llm_api": "openai", "llm_model": "m", "llm_url": "http://model.test",
             "llm_context_tokens": 7999},
            "ANTHOLOGY_LLM_CONTEXT_TOKENS",
        ),
        (
            {"llm_api": "openai", "llm_model": "m", "llm_url": "http://model.test",
             "llm_timeout_seconds": 0},
            "ANTHOLOGY_LLM_TIMEOUT_SECONDS",
        ),
        (
            {"llm_api": "openai", "llm_model": "m", "llm_url": "http://model.test",
             "llm_daily_requests": -1},
            "ANTHOLOGY_LLM_DAILY_REQUESTS",
        ),
    ],
)  # fmt: skip
def test_an_incomplete_configuration_names_the_variable(values: dict, variable: str) -> None:
    with pytest.raises(ValidationError) as failed:
        Settings(**values)

    assert variable in str(failed.value)


@pytest.mark.scenario("publishers > Language model of the installation > Incomplete configuration")
def test_the_server_does_not_start_without_the_name_of_a_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ANTHOLOGY_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ANTHOLOGY_LLM_API", "openai")
    monkeypatch.setenv("ANTHOLOGY_LLM_URL", "http://model.test/v1")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError, match="ANTHOLOGY_LLM_MODEL is required"):
            server_app()
    finally:
        get_settings.cache_clear()


def test_without_an_interface_there_is_no_model(engine: AsyncEngine, tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, llm_model="m", llm_url="http://model.test")

    assert language_model.create(settings, create_sessionmaker(engine)) is None


def test_the_key_is_read_from_the_file_and_shown_nowhere(tmp_path: Path) -> None:
    settings = configured(tmp_path, "anthropic", "")

    assert settings.llm_api_key.get_secret_value() == KEY
    assert KEY not in repr(settings) and KEY not in str(settings.model_dump())
    with pytest.raises(ValidationError) as failed:
        configured(tmp_path, "openai", "", llm_context_tokens=1)
    assert KEY not in str(failed.value) and KEY not in repr(failed.value)


# --- requests ---------------------------------------------------------------------------------


@pytest.mark.parametrize("api", INTERFACES)
async def test_a_structured_answer(engine: AsyncEngine, tmp_path: Path, api: str) -> None:
    async with fake(engine, tmp_path, api) as env:
        answer = await env.answer()

        assert answer["title"] == {"value": "Harbor Lights", "evidence": "Harbor Lights"}
        assert set(answer) >= {"title"} and "first_word" not in answer
        (seen,) = env.model.requests
        assert await env.counted() == 1
        assert env.client.host.startswith("127.0.0.1:")

    body = seen.body
    assert seen.headers["authorization"].endswith(KEY) or seen.headers["x-api-key"] == KEY
    assert "tools" not in body and "temperature" not in body
    assert body["model"] == "fake-model"
    if api == "openai":
        assert seen.path == "/v1/chat/completions"
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["strict"] is True
        assert body["max_completion_tokens"] == 8000
        instructions, sent = (message["content"] for message in body["messages"])
        schema = body["response_format"]["json_schema"]["schema"]
    else:
        assert seen.path == "/v1/messages"
        assert body["output_config"]["format"]["type"] == "json_schema"
        assert body["max_tokens"] == 8000
        instructions, sent = body["system"], body["messages"][0]["content"]
        schema = body["output_config"]["format"]["schema"]
    first, *middle, last = sent.split("\n")
    assert "\n".join(middle) == TEXT
    assert first != last and {first, last} <= set(language_model.CODE_WORDS)
    for word in (first, last):
        assert word not in instructions and word not in json.dumps(schema)


def test_the_context_bounds_answer_and_text(engine: AsyncEngine, tmp_path: Path) -> None:
    def made(tokens: int) -> LanguageModel:
        settings = configured(tmp_path, "openai", "http://model.test", llm_context_tokens=tokens)
        return language_model.create(settings, create_sessionmaker(engine))

    small, usual, large = made(8_000), made(16_000), made(100_000)

    assert (small.answer_tokens, small.text_chars) == (4_000, 9_000)
    assert (usual.answer_tokens, usual.text_chars) == (8_000, 21_000)
    assert (large.answer_tokens, large.text_chars) == (8_000, 30_000)


@pytest.mark.parametrize(
    ("api", "answer"),
    [
        ("openai", Answer(stop="length")),
        ("openai", Answer(stop="content_filter")),
        ("openai", Answer(stop="tool_calls")),
        ("openai", Answer(refusal=True)),
        ("openai", Answer(content="not JSON")),
        ("openai", Answer(content="[1]")),
        ("openai", Answer(body="{}")),
        ("openai", Answer(body="nothing")),
        ("anthropic", Answer(stop="max_tokens")),
        ("anthropic", Answer(stop="schema_enforcement_failed")),
        ("anthropic", Answer(stop="stop_sequence")),
        ("anthropic", Answer(stop="tool_use")),
        ("anthropic", Answer(stop="pause_turn")),
        ("anthropic", Answer(refusal=True)),
        ("anthropic", Answer(content="not JSON")),
        ("anthropic", Answer(body="{}")),
        ("anthropic", Answer(body="nothing")),
    ],
)
async def test_an_unusable_answer(
    engine: AsyncEngine, tmp_path: Path, api: str, answer: Answer
) -> None:
    async with fake(engine, tmp_path, api) as env:
        env.model.answers = [answer]

        with pytest.raises(Unusable):
            await env.answer()

        assert len(env.model.requests) == 1


async def test_an_exceeded_context_window(engine: AsyncEngine, tmp_path: Path) -> None:
    async with fake(engine, tmp_path, "anthropic") as env:
        env.model.answers = [Answer(stop="model_context_window_exceeded")]

        with pytest.raises(ContextTooSmall):
            await env.answer()


@pytest.mark.parametrize("api", INTERFACES)
async def test_an_input_cut_by_the_server(engine: AsyncEngine, tmp_path: Path, api: str) -> None:
    long = "\n".join(["Harbor Lights"] + ["A line of the page about nothing."] * 600)
    assert len(long) > 4096 * 4
    async with fake(engine, tmp_path, api, settings=FakeSettings(cut_tokens=4096)) as env:
        with pytest.raises(ContextTooSmall):
            await env.answer(long)


@pytest.mark.parametrize("api", INTERFACES)
@pytest.mark.parametrize("status", [429, 500, 503])
async def test_an_overloaded_server_is_asked_once_more(
    engine: AsyncEngine, tmp_path: Path, api: str, status: int
) -> None:
    async with fake(engine, tmp_path, api) as env:
        env.model.answers = [Answer(status, times=1)]

        assert (await env.answer())["title"]["value"] == "Harbor Lights"
        assert len(env.model.requests) == 2 and await env.counted() == 2

        env.model.answers = [Answer(status)]
        with pytest.raises(Unavailable):
            await env.answer()
        assert len(env.model.requests) == 4 and await env.counted() == 4


@pytest.mark.parametrize("api", INTERFACES)
async def test_a_refused_request_carries_no_text_of_the_server(
    engine: AsyncEngine, tmp_path: Path, api: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with fake(engine, tmp_path, api) as env:
        env.model.answers = [Answer(401)]  # the fake repeats the request in its error

        with pytest.raises(Rejected) as failed:
            await env.answer()

        assert len(env.model.requests) == 1
    error = failed.value
    assert error.code == "model_rejected"
    assert error.__context__ is None or error.__suppress_context__
    for shown in (str(error), repr(error), caplog.text):
        assert KEY not in shown and "Arranger: Ben Sample" not in shown


@pytest.mark.parametrize("api", INTERFACES)
async def test_a_timeout_is_not_repeated(engine: AsyncEngine, tmp_path: Path, api: str) -> None:
    async with fake(engine, tmp_path, api, llm_timeout_seconds=0.3) as env:
        env.model.gate = asyncio.Event()
        try:
            with pytest.raises(Unavailable):
                await env.answer()
            assert len(env.model.requests) == 1
        finally:
            env.model.gate.set()


@pytest.mark.parametrize("api", INTERFACES)
async def test_a_refused_connection_is_tried_twice(
    engine: AsyncEngine, tmp_path: Path, api: str
) -> None:
    sessionmaker = create_sessionmaker(engine)
    client = language_model.create(configured(tmp_path, api, "http://127.0.0.1:9"), sessionmaker)
    try:
        with pytest.raises(Unavailable):
            await client.answer(INSTRUCTIONS, TEXT, SCHEMA, share=1.0)
    finally:
        await client.aclose()
    async with sessionmaker() as session:
        assert await session.scalar(select(LanguageModelUsage.requests)) == 2


@pytest.mark.parametrize("api", INTERFACES)
async def test_a_redirect_is_not_followed(engine: AsyncEngine, tmp_path: Path, api: str) -> None:
    async with fake(engine, tmp_path, api) as env:
        env.model.answers = [Answer(302, {"Location": "/v1/elsewhere"}, body="", times=1)]

        with pytest.raises(Rejected):
            await env.answer()

        assert len(env.model.requests) == 1


@pytest.mark.parametrize("api", INTERFACES)
async def test_an_oversized_answer(engine: AsyncEngine, tmp_path: Path, api: str) -> None:
    async with fake(engine, tmp_path, api) as env:
        env.model.answers = [Answer(content="x" * (language_model.MAX_ANSWER_BYTES + 1))]

        with pytest.raises(Unusable):
            await env.answer()


@pytest.mark.parametrize("api", INTERFACES)
async def test_variables_of_the_environment_change_nothing(
    engine: AsyncEngine, tmp_path: Path, api: str, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    closed = "http://127.0.0.1:9"
    for name, value in (
        ("ANTHROPIC_API_KEY", "another-key"),
        ("ANTHROPIC_AUTH_TOKEN", "another-token"),
        ("ANTHROPIC_BASE_URL", closed),
        ("ANTHROPIC_CUSTOM_HEADERS", "X-Added: yes\nAuthorization: Bearer another"),
        ("ANTHROPIC_PROFILE", "someone"),
        ("ANTHROPIC_LOG", "debug"),
        ("ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE", "content"),
        ("HTTP_PROXY", closed),
        ("HTTPS_PROXY", closed),
        ("ALL_PROXY", closed),
        ("http_proxy", closed),
    ):
        monkeypatch.setenv(name, value)
    caplog.set_level(logging.DEBUG)
    async with fake(engine, tmp_path, api) as env:
        await env.answer()

        (seen,) = env.model.requests
    assert "x-added" not in seen.headers
    sent = seen.headers.get("x-api-key") or seen.headers["authorization"]
    assert sent.removeprefix("Bearer ") == KEY
    assert KEY not in caplog.text and "Arranger: Ben Sample" not in caplog.text


async def test_two_places_for_requests(engine: AsyncEngine, tmp_path: Path) -> None:
    async with fake(engine, tmp_path) as env:
        env.model.gate = asyncio.Event()
        running = [asyncio.create_task(env.answer()) for _ in range(2)]
        async with asyncio.timeout(10):
            while env.model.running < 2:  # noqa: ASYNC110
                await asyncio.sleep(0.01)

        with pytest.raises(Busy):
            await env.answer()

        assert len(env.model.requests) == 2 and await env.counted() == 2
        env.model.gate.set()
        await asyncio.gather(*running)


# --- the daily limit ---------------------------------------------------------------------------


async def test_a_used_up_limit_sends_nothing(engine: AsyncEngine, tmp_path: Path) -> None:
    async with fake(engine, tmp_path, llm_daily_requests=5) as env:
        for _ in range(4):
            await env.answer(share=0.8)
        assert await env.client.usage.reached(0.8) and not await env.client.usage.reached(1.0)
        with pytest.raises(LimitReached):
            await env.answer(share=0.8)
        await env.answer(share=1.0)
        with pytest.raises(LimitReached):
            await env.answer(share=1.0)

        assert len(env.model.requests) == 5 and await env.counted() == 5


async def test_the_second_attempt_counts_and_needs_the_limit(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    async with fake(engine, tmp_path, llm_daily_requests=1) as env:
        env.model.answers = [Answer(503)]

        with pytest.raises(Unavailable):
            await env.answer()

        assert len(env.model.requests) == 1 and await env.counted() == 1


async def test_two_processes_at_the_limit(engine: AsyncEngine, settings: Settings) -> None:
    engines = [create_engine(settings), create_engine(settings)]
    try:
        usages = [Usage(create_sessionmaker(e), 10, ZoneInfo("UTC")) for e in engines]

        taken = await asyncio.gather(*(usage.take(1.0) for usage in usages for _ in range(9)))

        assert sum(taken) == 10
        assert await usages[0].reached(1.0)
    finally:
        for other in engines:
            await other.dispose()


async def test_the_day_changes_in_the_time_zone_of_the_installation(engine: AsyncEngine) -> None:
    clock = Clock()
    clock.now = datetime(2026, 6, 1, 21, 30, tzinfo=UTC)  # 23:30 in Berlin
    sessionmaker = create_sessionmaker(engine)
    usage = Usage(sessionmaker, 1, ZoneInfo("Europe/Berlin"), clock)

    assert await usage.take(1.0) and not await usage.take(1.0)
    clock.advance(timedelta(minutes=40).total_seconds())  # 00:10 the next day, still June 1 in UTC
    assert await usage.take(1.0)

    clock.advance(timedelta(days=language_model.USAGE_DAYS + 1).total_seconds())
    assert await usage.take(1.0)
    async with sessionmaker() as session:
        days = list(await session.scalars(select(LanguageModelUsage.day)))
    assert len(days) == 1


async def test_no_limit(engine: AsyncEngine) -> None:
    usage = Usage(create_sessionmaker(engine), 0, ZoneInfo("UTC"))

    assert all([await usage.take(0.8) for _ in range(3)])
    assert not await usage.reached(0.8)
