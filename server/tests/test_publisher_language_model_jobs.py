"""Searches that need the language model: the daily limit, outcomes, one request per run,
and the confirmation per host of the model (change publisher-adapters-core-split 3.5)."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
from sqlalchemy import select

from anthology.api.app import create_app
from anthology.core.config import Settings
from anthology.jobs.models import Job, JobStatus
from anthology.publishers import searching, service
from anthology.publishers.models import Publisher, SearchOutcome
from tests.publisher_model_helpers import (
    ModelEnv,
    model_environment,
    model_settings,
    product_page,
    results_page,
)

pytestmark = pytest.mark.usefixtures("clean_db")

LINES = {"Arranger": "Ben Sample", "Grade": "3"}


@pytest.fixture
async def shop(settings: Settings, engine) -> AsyncIterator[ModelEnv]:
    async with model_environment(settings) as found:
        yield found


async def publisher(shop: ModelEnv, name: str = "Plain Winds", products: int = 1, **values):
    """A publisher whose search page lists ``products`` products; only those are read."""
    env = shop.env
    links = (("Harbor Lights", f"/item/{n}") for n in range(1, products + 1))
    env.fake.answer("/find", body=results_page(*links, link_class="title"))
    for number in range(1, products + 1):
        lines = LINES | {"Order_number": f"FP-{number}"}
        env.fake.answer(f"/item/{number}", body=product_page("Harbor Lights", **lines))
    return await shop.publisher(name, result_link="a.title", **values)


async def work(shop: ModelEnv, title: str = "Harbor Lights") -> uuid.UUID:
    return await shop.env.work(title=title, composer=None, arranger="Ben Sample")


async def use_up(shop: ModelEnv, requests: int) -> None:
    usage = shop.env.access.language_model.usage
    for _ in range(requests):
        assert await usage.take(1.0)


async def row_of(shop: ModelEnv, work_id: uuid.UUID, publisher_id: uuid.UUID):
    return (await shop.env.searches(work_id)).get(publisher_id)


async def daily_jobs(shop: ModelEnv) -> list:
    """Start the daily search without running it."""
    scheduler = shop.env.app.state.scheduler
    await scheduler.run_once()
    shop.env.clock.advance(24 * 3600)
    await scheduler.run_once()
    async with shop.env.sessionmaker() as session:
        found = await session.scalars(select(Job).where(Job.type == "publisher_catalogue"))
        return [job.id for job in found]


# --- the daily limit --------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Limits of the language model > Limit reached")
async def test_a_manual_search_at_the_limit(settings: Settings, engine) -> None:
    async with model_environment(settings, llm_daily_requests=5) as shop:
        plain = await publisher(shop)
        website = shop.env.fake.website.replace("fake.test", "other.test")
        structured = await shop.env.publisher("Other Winds", host="other.test")
        assert website == structured.website
        await use_up(shop, 5)
        work_id = await work(shop)

        await shop.search(work_id)

        assert shop.model.requests == []
        row = await row_of(shop, work_id, plain.id)
        assert (row.outcome, row.code) == (SearchOutcome.FAILED, "model_limit")
        # A publisher that does not need the model is searched.
        assert (await row_of(shop, work_id, structured.id)).outcome == SearchOutcome.FOUND


@pytest.mark.scenario("publishers > Limits of the language model > Share for people")
async def test_the_daily_search_leaves_a_fifth_for_people(settings: Settings, engine) -> None:
    async with model_environment(settings, llm_daily_requests=5) as shop:
        plain = await publisher(shop)
        first = await work(shop)
        await shop.search(first)
        before = await row_of(shop, first, plain.id)
        assert before.outcome == SearchOutcome.FOUND
        second = await work(shop, "River Song")
        shop.env.clock.advance(40 * 24 * 3600)
        [job_id] = await daily_jobs(shop)
        await use_up(shop, 4)
        asked = len(shop.model.requests)

        messages = await shop.env.run(job_id)

        assert set(messages) == {"skipped"}
        assert len(shop.model.requests) == asked
        after = await row_of(shop, first, plain.id)
        assert (after.searched_at, after.outcome) == (before.searched_at, before.outcome)
        unsearched = await row_of(shop, second, plain.id)
        assert unsearched is None or unsearched.searched_at is None

        # Another page than before, so that no stored answer serves.
        shop.env.fake.answer("/item/1", body=product_page("River Song", **LINES))
        shop.env.clock.advance(1)
        await shop.search(await work(shop, "River Song"))
        assert len(shop.model.requests) == asked + 1


async def test_the_limit_reached_during_the_daily_search(settings: Settings, engine) -> None:
    async with model_environment(settings, llm_daily_requests=5) as shop:
        plain = await publisher(shop, products=3)
        works = [await work(shop), await work(shop, "Harbor Lights Suite")]
        [job_id] = await daily_jobs(shop)
        await use_up(shop, 3)

        messages = await shop.env.run(job_id)

        # One request was left of the automatic share; then the run ends for the publisher.
        assert messages == ["model_limit", "skipped"]
        assert len(shop.model.requests) == 1
        for work_id in works:
            row = await row_of(shop, work_id, plain.id)
            assert row is None or row.searched_at is None


@pytest.mark.scenario("publishers > Limits of the language model > Model not reachable")
async def test_three_failures_in_a_row_stop_the_daily_search(shop: ModelEnv) -> None:
    plain = await publisher(shop)
    works = [await work(shop, f"Harbor Lights {n}") for n in range(1, 5)]
    shop.answer(status=500)
    [job_id] = await daily_jobs(shop)

    messages = await shop.env.run(job_id)

    assert messages == ["model_unavailable"] * 3 + ["skipped"]
    rows = [await row_of(shop, work_id, plain.id) for work_id in works]
    searched = [row for row in rows if row is not None and row.searched_at is not None]
    assert [row.code for row in searched] == ["model_unavailable"] * 3
    # The fourth work was not searched and stays due.
    async with shop.env.sessionmaker() as session:
        found = await session.get_one(Publisher, plain.id)
        due = await searching.due_works(session, found, shop.env.clock())
    [unsearched] = [w for w, row in zip(works, rows, strict=True) if row not in searched]
    assert unsearched in due


@pytest.mark.scenario("publishers > Limits of the language model > Input cut")
async def test_an_input_the_server_cuts(shop: ModelEnv) -> None:
    plain = await publisher(shop)
    shop.model.settings.cut_tokens = 5
    work_id = await work(shop)

    await shop.search(work_id)

    row = await row_of(shop, work_id, plain.id)
    assert (row.outcome, row.code) == (SearchOutcome.FAILED, "model_context")
    assert await shop.env.publications() == []


# --- one request per run ----------------------------------------------------------------------


async def started(shop: ModelEnv, work_id: uuid.UUID) -> uuid.UUID:
    response = await shop.env.request("POST", f"/works/{work_id}/publisher-search", 202)
    job_id = uuid.UUID(response.json()["job_id"])
    await shop.env.claim(job_id)
    return job_id


async def until_asked(shop: ModelEnv, job_id: uuid.UUID, requests: int):
    """Run the item until the model has had this many requests."""
    while True:
        result = await shop.env.step(job_id, 0)
        if result.wait_seconds is None:
            return result
        shop.env.clock.advance(result.wait_seconds)
        if len(shop.model.requests) >= requests:
            return result


async def test_an_item_sends_one_request_per_run(shop: ModelEnv) -> None:
    await publisher(shop, products=3)
    job_id = await started(shop, await work(shop))
    counts = []
    while (result := await shop.env.step(job_id, 0)).wait_seconds is not None:
        counts.append(len(shop.model.requests))
        shop.env.clock.advance(result.wait_seconds)

    assert max(b - a for a, b in zip([0, *counts], counts, strict=False)) == 1
    assert len(shop.model.requests) == 3


async def test_a_deactivated_publisher_is_sent_nothing_more(shop: ModelEnv) -> None:
    plain = await publisher(shop, products=3)
    job_id = await started(shop, await work(shop))
    await until_asked(shop, job_id, 1)
    await shop.env.request("POST", f"/publishers/{plain.id}/deactivate", 200, user=shop.env.admin)

    result = await until_asked(shop, job_id, 2)

    assert result.message == "deactivated"
    assert len(shop.model.requests) == 1


@pytest.mark.scenario("publishers > Slow language models > Too slow")
async def test_ten_minutes_are_checked_between_two_requests(shop: ModelEnv) -> None:
    plain = await publisher(shop, products=3)
    work_id = await work(shop)
    job_id = await started(shop, work_id)
    await until_asked(shop, job_id, 1)
    shop.env.clock.advance(11 * 60)

    result = await shop.env.step(job_id, 0)

    assert (result.message, len(shop.model.requests)) == ("too_slow", 1)
    row = await row_of(shop, work_id, plain.id)
    assert (row.outcome, row.code) == (SearchOutcome.FAILED, "too_slow")
    shop.env.clock.advance(1)
    await shop.search(work_id)
    # The first answer is stored: only the two other pages are read.
    assert len(shop.model.requests) == 3
    assert (await row_of(shop, work_id, plain.id)).outcome == SearchOutcome.FOUND


# --- with the job runner ----------------------------------------------------------------------


async def eventually(check: Callable[[], Awaitable[bool]], seconds: float = 30) -> None:
    async with asyncio.timeout(seconds):
        while not await check():  # noqa: ASYNC110 - the database has no event
            await asyncio.sleep(0.05)


async def finished(shop: ModelEnv, job_id: str) -> bool:
    return (await shop.env.job(job_id)).status == JobStatus.DONE


async def asking(shop: ModelEnv, requests: int = 1) -> None:
    async def check() -> bool:
        return len(shop.model.requests) == requests and shop.model.running == 1

    await eventually(check)


@pytest.fixture
async def running(settings: Settings, engine) -> AsyncIterator[ModelEnv]:
    async with model_environment(settings, background=True) as found:
        found.model.gate = asyncio.Event()
        yield found
        found.model.gate.set()


@pytest.mark.scenario("publishers > Slow language models > Other jobs meanwhile")
async def test_another_job_starts_after_the_running_request(running: ModelEnv) -> None:
    shop = running
    await publisher(shop, products=3)
    work_id = await work(shop)
    response = await shop.env.request("POST", f"/works/{work_id}/publisher-search", 202)
    search_job = response.json()["job_id"]
    await asking(shop)
    # One slot: the test search of another publisher waits for it.
    other = await shop.env.publisher("Other Winds", host="other.test")
    path = f"/publishers/{other.id}/test"
    test = await shop.env.request("POST", path, 202, user=shop.env.admin, title="Harbor Lights")
    test_job = test.json()["job_id"]

    async def began() -> bool:
        [item] = await shop.env.items(test_job)
        return item.started_at is not None

    assert not await began()
    released, shop.model.gate = shop.model.gate, asyncio.Event()

    released.set()

    # The search has two pages left; the other job does not wait for them. (It may then wait
    # for its own rate limit while the search takes the slot again.)
    await eventually(began)
    assert not await finished(shop, search_job)
    assert len(shop.model.requests) <= 2


@pytest.mark.scenario("publishers > Slow language models > Other publishers meanwhile")
async def test_another_publisher_does_not_wait_for_the_model(running: ModelEnv) -> None:
    shop = running
    await publisher(shop)
    other = await shop.env.publisher("Other Winds", host="other.test")
    work_id = await work(shop)

    await shop.env.request("POST", f"/works/{work_id}/publisher-search", 202)

    async def searched() -> bool:
        row = await row_of(shop, work_id, other.id)
        return row is not None and row.outcome is not None

    await eventually(searched)
    await asking(shop)


@pytest.mark.scenario("publishers > Slow language models > Cancelled while a page is read")
async def test_a_cancelled_search_reads_no_further_page(running: ModelEnv) -> None:
    shop = running
    await publisher(shop, products=3)
    work_id = await work(shop)
    response = await shop.env.request("POST", f"/works/{work_id}/publisher-search", 202)
    job_id = response.json()["job_id"]
    await asking(shop)

    await shop.env.request("POST", f"/jobs/{job_id}/cancel", 200)
    shop.model.gate.set()
    await asyncio.sleep(2.5)  # longer than the pause between two requests

    assert len(shop.model.requests) == 1


# --- the confirmation per host ----------------------------------------------------------------


async def stored(shop: ModelEnv, publisher_id: uuid.UUID) -> Publisher:
    async with shop.env.sessionmaker() as session:
        return await session.get_one(Publisher, publisher_id)


async def restart(shop: ModelEnv, settings: Settings) -> None:
    """Start another server process with these settings."""
    app = create_app(settings.model_copy(update={"background_tasks": False}))
    async with app.router.lifespan_context(app):
        pass


@pytest.mark.scenario(
    "publishers > Terms of use for a language model > From a model at home to a provider"
)
async def test_another_host_deactivates_the_publisher(shop: ModelEnv, settings: Settings) -> None:
    plain = await publisher(shop)
    structured = await shop.env.publisher("Other Winds", host="other.test")

    await restart(shop, model_settings(settings, "provider.test"))

    after = await stored(shop, plain.id)
    assert (after.active, after.terms_confirmed_at, after.confirmed_model_host) == (
        False,
        None,
        None,
    )
    assert after.config_version == plain.config_version + 1
    assert (await stored(shop, structured.id)).active
    # Only a new test search and a new confirmation activate it.
    path = f"/publishers/{plain.id}/activate"
    refused = await shop.env.request("POST", path, 409, user=shop.env.admin, terms_confirmed=True)
    assert "test_required" in refused.text


@pytest.mark.scenario(
    "publishers > Terms of use for a language model > Another model at the same host"
)
async def test_another_model_at_the_same_host(shop: ModelEnv, settings: Settings) -> None:
    plain = await publisher(shop)

    await restart(shop, model_settings(settings, shop.host, llm_model="another"))

    after = await stored(shop, plain.id)
    assert after.active and after.terms_confirmed_at is not None
    assert after.config_version == plain.config_version


async def test_a_restart_without_a_model_changes_nothing(
    shop: ModelEnv, settings: Settings
) -> None:
    plain = await publisher(shop)

    await restart(shop, settings)

    assert (await stored(shop, plain.id)).active


async def test_processes_starting_together_deactivate_once(shop: ModelEnv) -> None:
    plain = await publisher(shop, confirmed="old.test")

    await asyncio.gather(
        *(service.confirm_model_host(shop.env.access) for _ in range(2)),
    )

    after = await stored(shop, plain.id)
    assert (after.active, after.config_version) == (False, plain.config_version + 1)


async def test_a_process_with_the_old_host_sends_nothing(shop: ModelEnv) -> None:
    # A newer process was confirmed for another host; this one still has the old one.
    plain = await publisher(shop, confirmed="new.test")
    work_id = await work(shop)

    messages = await shop.search(work_id)

    assert list(messages.values()) == [["model_changed"]]
    assert shop.model.requests == []
    row = await row_of(shop, work_id, plain.id)
    assert row.searched_at is None


@pytest.mark.scenario(
    "publishers > Terms of use for a language model > Confirmed for another adapter"
)
async def test_a_change_to_the_model_needs_a_new_confirmation(shop: ModelEnv) -> None:
    env = shop.env
    env.fake.answer("/find", body=results_page(("Harbor Lights", "/item/1")))
    env.fake.answer("/item/1", body=product_page("Harbor Lights", **LINES))
    structured = await env.publisher()
    async with env.sessionmaker() as session, session.begin():
        found = await session.get_one(Publisher, structured.id)
        found.active, found.terms_confirmed_at = False, env.clock()
    path = f"/publishers/{structured.id}"
    changed = await env.request(
        "PATCH",
        path,
        200,
        user=env.admin,
        adapter_type="language_model",
        adapter_config={"search_url": f"{env.fake.website}/find?q={{query}}"},
    )
    assert changed.json()["terms_confirmed_at"] is None
    test = await env.request("POST", f"{path}/test", 202, user=env.admin, title="Harbor Lights")
    await env.run(test.json()["job_id"])

    refused = await env.request(
        "POST", f"{path}/activate", 409, user=env.admin, terms_confirmed=False
    )

    assert "terms_required" in refused.text
    await env.request("POST", f"{path}/activate", 200, user=env.admin, terms_confirmed=True)
    assert (await stored(shop, structured.id)).confirmed_model_host == shop.host


async def test_the_jobs_of_a_manual_search(shop: ModelEnv) -> None:
    plain = await publisher(shop)
    other = await shop.env.publisher("Other Winds", host="other.test")
    work_id = await work(shop)

    await shop.env.request("POST", f"/works/{work_id}/publisher-search", 202)

    rows = await shop.env.searches(work_id)
    assert rows[plain.id].job_id != rows[other.id].job_id
    job = await shop.env.job(rows[plain.id].job_id)
    assert json.loads(job.params_json)["publishers"] == [[str(plain.id), plain.config_version]]
