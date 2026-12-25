"""Searching works at publishers by hand and daily, the streams of editions and searches and
their routes (spec: publishers; change publisher-editions 2.4 and 2.5)."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from anthology_fake_publisher.catalogue import PIECES
from sqlalchemy import select

from anthology.core.changes import ChangeLog
from anthology.core.config import Settings
from anthology.jobs.schedules import Scheduler
from anthology.publishers import searching
from anthology.publishers.models import Publisher, PublisherSearch
from tests.publisher_editions_helpers import Env, Site, environment
from tests.publisher_helpers import fake_publisher
from tests.ws_helpers import Ws, ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

TITLE = PIECES[0].title
DAY = 24 * 3600


@pytest.fixture
async def env(settings: Settings, engine) -> AsyncIterator[Env]:
    async with environment(settings) as env:
        yield env


@asynccontextmanager
async def other_site() -> AsyncIterator[Site]:
    async with fake_publisher() as (website, site):
        yield Site(website, site)


async def unreachable(env: Env, name: str = "Nowhere Press") -> Publisher:
    """A publisher whose site answers nothing (a closed port)."""
    return await env.publisher(name, site=Site("http://third.test:9", None), host="third.test")


async def start(env: Env, work: uuid.UUID, expect: int = 202, **values) -> str | dict:
    response = await env.request("POST", f"/works/{work}/publisher-search", expect, **values)
    return response.json()["job_id"] if expect == 202 else response.json()


async def set_active(env: Env, publisher: Publisher, active: bool) -> None:
    async with env.sessionmaker() as session, session.begin():
        row = await session.get_one(Publisher, publisher.id)
        row.active = active


async def rows(env: Env, account, stream: str, work: uuid.UUID) -> list[dict]:
    async with ws_connect(env.app) as ws:
        await ws.hello(account.access_token)
        meta = await ws.subscribe("s", stream, work_id=str(work))
        return await ws.rows("s", meta["data"]["total"])


async def outcomes(env: Env, work: uuid.UUID) -> dict[str, tuple]:
    return {
        row["publisher"]: (row["outcome"], row["code"])
        for row in await rows(env, env.editor, "publishers.searches", work)
    }


# --- by hand ----------------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Searching a work at publishers > Manual search")
async def test_a_work_is_searched_at_every_active_publisher(env: Env) -> None:
    await env.publisher()
    await env.publisher("Second Winds", host="other.test")
    work = await env.work()

    assert await env.search(work) == ["found", "found"]

    assert await outcomes(env, work) == {
        "Example Winds": ("found", None),
        "Second Winds": ("found", None),
    }


@pytest.mark.scenario("publishers > Searching a work at publishers > One publisher fails")
async def test_a_publisher_that_cannot_be_reached(env: Env) -> None:
    await env.publisher()
    await unreachable(env)
    work = await env.work()

    await env.search(work)

    found = await outcomes(env, work)
    assert found["Example Winds"] == ("found", None)
    assert found["Nowhere Press"][0] == "failed"
    assert found["Nowhere Press"][1] == "robots_unreadable"
    assert len(await env.entries(work)) == 1


@pytest.mark.scenario("publishers > Searching a work at publishers > One publisher overloaded")
async def test_a_publisher_that_asks_for_a_long_pause(env: Env) -> None:
    async with other_site() as busy:
        busy.answer("/search", status=429, headers={"Retry-After": "3600"})
        await env.publisher("Busy Brass", host="other.test", site=busy)
        await env.publisher()
        work = await env.work()

        await env.search(work)

        found = await outcomes(env, work)
    assert found["Busy Brass"] == ("failed", "overloaded")
    assert found["Example Winds"] == ("found", None)
    # Neither publisher was waited for longer than its rate limit asks.
    assert max(env.waits, default=0) < 600


async def test_pauses_beyond_ten_minutes_end_the_search_there(env: Env) -> None:
    env.fake.answer("/search", status=429, headers={"Retry-After": "400"})
    await env.publisher()
    work = await env.work()

    await env.search(work)

    assert await outcomes(env, work) == {"Example Winds": ("failed", "overloaded")}
    assert env.waits.count(400) == 1


@pytest.mark.scenario("publishers > Searching a work at publishers > Started twice")
async def test_a_second_search_is_not_started(env: Env) -> None:
    await env.publisher()
    work = await env.work()
    first = await start(env, work)

    assert await start(env, work) == first

    shown = await rows(env, env.editor, "publishers.searches", work)
    assert [row["job_id"] for row in shown] == [first]
    await env.run(first)
    env.clock.advance(1)
    assert await start(env, work) != first  # finished: a new one


@pytest.mark.scenario(
    "publishers > Searching a work at publishers > Publisher deactivated during a search"
)
async def test_a_publisher_deactivated_while_it_is_searched(env: Env) -> None:
    publisher = await env.publisher()
    work = await env.work()
    adapter = env.access.adapters["structured_data"]

    class Deactivating:
        def __getattr__(self, name):
            return getattr(adapter, name)

        async def search(self, client, config, query, limit):
            hits = await adapter.search(client, config, query, limit)
            await set_active(env, publisher, False)  # before anything is stored
            return hits

    env.access.adapters["structured_data"] = Deactivating()
    try:
        job = await start(env, work)
        assert await env.run(job) == ["deactivated"]
    finally:
        env.access.adapters["structured_data"] = adapter

    assert await env.publications() == []
    assert await env.entries(status=None) == []
    assert await env.searches(work) == {} or all(
        row.outcome is None for row in (await env.searches(work)).values()
    )


@pytest.mark.parametrize("change", ["changed", "deleted"])
async def test_a_publisher_changed_or_deleted_during_a_search(env: Env, change: str) -> None:
    publisher = await env.publisher()
    work = await env.work()
    job = await start(env, work)
    if change == "changed":
        async with env.sessionmaker() as session, session.begin():
            (await session.get_one(Publisher, publisher.id)).config_version = 2
    else:
        await env.request("DELETE", f"/publishers/{publisher.id}", 204, user=env.admin)

    assert await env.run(job) == [change]
    assert await env.publications() == []


async def test_deleting_the_work_during_a_search(env: Env) -> None:
    await env.publisher()
    work = await env.work()
    job = await start(env, work)
    await env.request("DELETE", f"/works/{work}", 204)

    assert await env.run(job) == ["work_deleted"]


async def test_without_an_active_publisher(env: Env) -> None:
    publisher = await env.publisher()
    await set_active(env, publisher, False)
    work = await env.work()

    assert await rows(env, env.editor, "publishers.searches", work) == []
    assert await start(env, work, 409) == {"detail": "no_active_publisher"}


async def test_listeners_have_no_search(env: Env) -> None:
    await env.publisher()
    work = await env.work()

    await env.request("POST", f"/works/{work}/publisher-search", 403, user=env.listener)
    async with ws_connect(env.app) as ws:
        await ws.hello(env.listener.access_token)
        await ws.send(
            "subscribe",
            "s",
            stream="publishers.searches",
            params={"work_id": str(work)},
            start=0,
            end=10,
        )
        error = await ws.recv_type("error", "s")
    assert error["data"]["code"] == "forbidden"


async def test_searching_an_unknown_work(env: Env) -> None:
    await env.publisher()
    await start(env, uuid.uuid4(), 404)


async def test_a_cancelled_search_leaves_the_work_due(env: Env) -> None:
    publisher = await env.publisher()
    work = await env.work()
    job = await start(env, work)
    async with env.sessionmaker() as session:
        before = len(
            list(
                await session.scalars(
                    select(ChangeLog).where(ChangeLog.entity_type == "publisher_search")
                )
            )
        )

    await env.request("POST", f"/jobs/{job}/cancel", 200)

    async with env.sessionmaker() as session:
        changes = list(
            await session.scalars(
                select(ChangeLog).where(ChangeLog.entity_type == "publisher_search")
            )
        )
        stored = await session.get_one(Publisher, publisher.id)
        assert await searching.due_works(session, stored, env.clock()) == [work]
    assert len(changes) == before + 1
    shown = await rows(env, env.editor, "publishers.searches", work)
    assert [(row["outcome"], row["job_id"]) for row in shown] == [(None, None)]


@pytest.mark.scenario("publishers > Matching products > Product page not readable")
async def test_a_product_page_that_cannot_be_read(env: Env) -> None:
    env.fake.answer(
        "/search",
        body='<script type="application/ld+json">{"@type": "ItemList", "itemListElement": '
        '[{"url": "/products/1", "name": "Harbor Lights"}]}</script>',
    )
    env.fake.answer("/products/1", status=500)
    await env.publisher()
    work = await env.work(type="original")

    await env.search(work)

    assert await env.entries(status=None) == []
    assert await env.publications() == []
    assert await outcomes(env, work) == {"Example Winds": ("failed", "page_unreadable")}
    searched = (await env.searches(work)).values()
    assert [row.next_at - row.searched_at for row in searched] == [searching.RETRY_AFTER]


async def test_a_second_query_without_the_person(env: Env) -> None:
    nothing = (
        '<script type="application/ld+json">{"@type": "ItemList", "itemListElement": []}</script>'
    )
    env.fake.answer("/search", body=nothing, times=1)  # nothing with the person's name
    await env.publisher()
    work = await env.work()

    assert await env.search(work) == ["found"]

    queries = [seen.query for seen in env.fake.site.requests if seen.path == "/search"]
    assert queries == ["q=Harbor%20Lights%20Example", "q=Harbor%20Lights"]


# --- daily ------------------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Automatic publisher search > New medley")
async def test_the_daily_search_takes_a_new_medley(env: Env) -> None:
    publisher = await env.publisher()
    work = await env.work("Harbor Lights Medley", type="medley")

    assert await env.daily() == {publisher.id: ["found"]}

    assert [e.subject_id for e in await env.entries()] == [str(work)]


@pytest.mark.scenario("publishers > Automatic publisher search > Plain original")
async def test_the_daily_search_leaves_plain_originals(env: Env) -> None:
    await env.publisher()
    work = await env.work(type="original")

    assert await env.daily() == {}

    assert await env.searches(work) == {}


async def test_an_original_with_an_arranger_is_searched_daily(env: Env) -> None:
    publisher = await env.publisher()
    await env.work(type="original", arranger="Ben Sample")

    assert await env.daily() == {publisher.id: ["found"]}


@pytest.mark.scenario("publishers > Automatic publisher search > Searched recently")
async def test_a_work_searched_recently_waits(env: Env) -> None:
    publisher = await env.publisher()
    work = await env.work()
    await env.daily()
    searched = (await env.searches(work))[publisher.id].searched_at
    env.clock.advance(9 * DAY)

    assert await env.daily() == {}

    assert (await env.searches(work))[publisher.id].searched_at == searched
    env.clock.advance(90 * DAY)
    assert await env.daily() == {publisher.id: ["found"]}


@pytest.mark.scenario("publishers > Automatic publisher search > New publisher")
async def test_a_new_publisher_gets_every_arrangement(env: Env) -> None:
    await env.publisher()
    works = [await env.work(), await env.work("Harbor Lights March", composer=None)]
    await env.daily()
    second = await env.publisher("Second Winds", host="other.test")

    assert await env.daily() == {second.id: ["found", "found"]}
    for work in works:
        assert second.id in await env.searches(work)


async def test_a_changed_publisher_searches_again(env: Env) -> None:
    publisher = await env.publisher()
    await env.work()
    await env.daily()
    async with env.sessionmaker() as session, session.begin():
        (await session.get_one(Publisher, publisher.id)).config_version = 2

    assert await env.daily() == {publisher.id: ["found"]}


@pytest.mark.scenario("publishers > Automatic publisher search > Publisher not reachable")
async def test_the_daily_search_stops_after_three_failures(env: Env) -> None:
    publisher = await unreachable(env)
    works = [await env.work() for _ in range(5)]

    messages = await env.daily()

    assert messages == {publisher.id: ["robots_unreadable"] * 3 + ["skipped"] * 2}
    searched = [work for work in works if await env.searches(work)]
    assert len(searched) == 3
    async with env.sessionmaker() as session:
        stored = await session.get_one(Publisher, publisher.id)
        env.clock.advance(DAY)
        assert await searching.due_works(session, stored, env.clock()) == [
            *[work for work in sorted(works) if work not in searched],
            *sorted(searched),
        ]


async def test_answers_that_find_nothing_do_not_stop_the_daily_search(env: Env) -> None:
    env.fake.answer("/search", status=404)
    publisher = await env.publisher()
    for _ in range(4):
        await env.work()

    assert await env.daily() == {publisher.id: ["http_error"] * 4}


async def test_server_errors_stop_the_daily_search(env: Env) -> None:
    env.fake.answer("/search", status=500)
    publisher = await env.publisher()
    for _ in range(4):
        await env.work()

    assert await env.daily() == {publisher.id: ["server_error"] * 3 + ["skipped"]}


async def test_a_publisher_that_answers_too_many_requests_for_ever(env: Env) -> None:
    env.fake.answer("/search", status=429, headers={"Retry-After": "600"})
    publisher = await env.publisher()
    for _ in range(5):
        await env.work()

    assert await env.daily() == {publisher.id: ["overloaded"] * 3 + ["skipped"] * 2}

    assert 600 in env.waits and max(env.waits) == 600


async def test_the_start_of_a_cancelled_search_does_not_count(env: Env) -> None:
    publisher = await env.publisher()
    work = await env.work()
    async with env.sessionmaker() as session, session.begin():
        session.add(
            PublisherSearch(
                publisher_id=publisher.id,
                work_id=work,
                started_at=env.clock() - timedelta(days=1),
            )
        )
    env.fake.answer("/search", status=429, headers={"Retry-After": "600"})

    assert await env.daily() == {publisher.id: ["overloaded"]}

    # It waited for the publisher instead of giving up at the first pause.
    assert 600 in env.waits


async def test_the_own_rate_limit_never_fails_the_daily_search(env: Env) -> None:
    publisher = await env.publisher()
    async with env.sessionmaker() as session, session.begin():
        (await session.get_one(Publisher, publisher.id)).rate_limit_per_min = 1
    works = [await env.work(), await env.work("Harbor Lights March", composer=None)]

    assert await env.daily() == {publisher.id: ["found", "found"]}
    assert sum(env.waits) > 0
    assert all([await env.searches(work) for work in works])


async def test_a_work_searched_or_deleted_meanwhile_is_skipped(env: Env) -> None:
    publisher = await env.publisher()
    first, second = await env.work(), await env.work()
    async with env.sessionmaker() as session, session.begin():
        job = await searching.start_catalogue(session, env.access, uuid.UUID(env.admin.user["id"]))
    order = json.loads((await env.job(job)).params_json)["work_ids"]
    await env.request("DELETE", f"/works/{order[0]}", 204)
    await env.search(uuid.UUID(order[1]))

    assert await env.run(job) == ["skipped", "skipped"]
    assert {str(first), str(second)} == set(order)
    assert publisher.id in await env.searches(uuid.UUID(order[1]))


async def test_two_processes_create_one_job_per_publisher(env: Env) -> None:
    await env.publisher()
    await env.publisher("Second Winds", host="other.test")
    await env.work()
    schedulers = [
        Scheduler(
            env.sessionmaker, env.app.state.schedules, env.app.state.settings.zone, clock=env.clock
        )
        for _ in range(2)
    ]
    await schedulers[0].run_once()
    env.clock.advance(DAY)

    await asyncio.gather(*(scheduler.run_once() for scheduler in schedulers))

    async with env.sessionmaker() as session:
        publishers = list(await session.scalars(select(Publisher)))
    assert all(publisher.catalogue_job_id for publisher in publishers)
    from anthology.jobs.models import Job

    async with env.sessionmaker() as session:
        jobs = list(await session.scalars(select(Job).where(Job.type == "publisher_catalogue")))
    assert len(jobs) == 2
    # Unfinished jobs: the next occurrence creates none.
    env.clock.advance(DAY)
    await schedulers[0].run_once()
    async with env.sessionmaker() as session:
        assert (
            len(list(await session.scalars(select(Job).where(Job.type == "publisher_catalogue"))))
            == 2
        )


# --- streams ----------------------------------------------------------------------------------


async def test_editions_are_listed_for_listeners(env: Env) -> None:
    await env.publisher()
    work = await env.work()
    await env.search(work)
    [entry] = await env.entries(work)
    await env.decide(entry)

    [edition] = await rows(env, env.listener, "publishers.editions", work)

    assert (edition["publisher"], edition["order_number"], edition["grade"]) == (
        "Example Winds",
        "FP-001",
        "3",
    )
    assert edition["link"].endswith("/products/1")
    assert edition["fetched_at"] and edition["title"] == TITLE


async def until(ws: Ws, sub: str, condition) -> dict:
    async with asyncio.timeout(30):
        while True:
            data = (await ws.recv_type("delta", sub, wait=30))["data"]
            if condition(data):
                return data


async def test_the_streams_follow_searches_links_and_publishers(settings: Settings, engine) -> None:
    async with environment(settings, background=True) as env:
        await env.publisher()
        work = await env.work()
        async with ws_connect(env.app) as ws:
            await ws.hello(env.editor.access_token)
            await ws.subscribe("s", "publishers.searches", work_id=str(work))
            await ws.rows("s", 1)
            await ws.subscribe("e", "publishers.editions", work_id=str(work))
            job = await start(env, work)

            done = await until(
                ws,
                "s",
                lambda data: (row := data.get("row")) and row["outcome"] and not row["job_id"],
            )
            assert done["row"]["outcome"] == "found"
            assert job

            [entry] = await env.entries(work)
            await env.decide(entry)
            added = await until(ws, "e", lambda data: data["op"] == "upsert")
            publication = added["row"]["id"]
            await env.request("DELETE", f"/works/{work}/editions/{publication}", 204)
            await until(ws, "e", lambda data: data["op"] == "remove")

            publisher = (await rows(env, env.editor, "publishers.searches", work))[0]["id"]
            await env.request("POST", f"/publishers/{publisher}/deactivate", 200, user=env.admin)
            await until(ws, "s", lambda data: data["op"] == "remove")
