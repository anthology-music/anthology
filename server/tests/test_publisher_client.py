"""Fair use of publisher sites (spec: publishers; change publisher-registry 2.2 and 2.3)."""

import asyncio
import itertools
import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from email.utils import format_datetime

import httpx
import pytest
from anthology_fake_publisher.app import Answer
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology.core.config import Settings
from anthology.db import create_engine, create_sessionmaker
from anthology.publishers.client import cleanup, mask_url, term_parameters
from anthology.publishers.errors import (
    Failed,
    Overloaded,
    Refused,
    RobotsDisallowed,
    TooLarge,
    Wait,
)
from anthology.publishers.models import PublisherPage
from tests.publisher_helpers import Clock, Rig, add_publisher, fake_publisher

pytestmark = pytest.mark.usefixtures("clean_db")

ROBOTS = "/robots.txt"


def robots(body: str, content_type: str = "text/plain", **options) -> Answer:
    return Answer(body=body, content_type=content_type, **options)


@pytest.fixture
async def site() -> AsyncIterator[tuple[str, object]]:
    async with fake_publisher() as fake:
        yield fake


@pytest.fixture
async def rig(engine: AsyncEngine) -> AsyncIterator[Rig]:
    rig = Rig(create_sessionmaker(engine), Clock())
    yield rig
    await rig.network.aclose()


async def client_of(rig: Rig, website: str, **options):
    return rig.client(await add_publisher(rig.sessionmaker, website), website, **options)


@pytest.mark.scenario("publishers > Fair use of publisher sites > Wildcard rule")
async def test_a_wildcard_rule_beats_the_shorter_allow(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = robots("User-agent: *\nAllow: /\nDisallow: /*?q=\n")
    client = await client_of(rig, website)

    with pytest.raises(RobotsDisallowed) as disallowed:
        await rig.get(client, f"{website}/search?q=Harbor")

    assert disallowed.value.code == "robots_disallowed"
    assert fake.paths == [ROBOTS]
    # A path the rule does not match is requested.
    await rig.get(client, f"{website}/products/1")
    assert fake.paths == [ROBOTS, "/products/1"]


async def test_the_group_for_anthology_counts(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = robots(
        "User-agent: *\nDisallow:\n\nUser-agent: Anthology\nDisallow: /products/\n"
    )
    client = await client_of(rig, website)

    with pytest.raises(RobotsDisallowed):
        await rig.get(client, f"{website}/products/1")


async def test_robots_txt_sent_as_a_page_is_read(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = robots("User-agent: *\nDisallow: /products/\n", "text/html")
    client = await client_of(rig, website)

    with pytest.raises(RobotsDisallowed):
        await rig.get(client, f"{website}/products/1")


async def test_only_the_first_500_kb_of_robots_txt_count(site, rig: Rig) -> None:
    website, fake = site
    early, late = "Disallow: /products/\n", "Disallow: /plain/\n"
    padding = "# " + "x" * 100 + "\n"
    fake.answers[ROBOTS] = robots("User-agent: *\n" + early + padding * 6000 + late)
    client = await client_of(rig, website)

    with pytest.raises(RobotsDisallowed):
        await rig.get(client, f"{website}/products/1")
    await rig.get(client, f"{website}/plain/1")


@pytest.mark.parametrize("status", [404, 403, 410])
async def test_without_robots_txt_everything_is_allowed(site, rig: Rig, status: int) -> None:
    website, fake = site
    fake.answers[ROBOTS] = Answer(status, "nothing here")
    client = await client_of(rig, website)

    page = await rig.get(client, f"{website}/products/1")

    assert b"Harbor Lights" in page.body and page.charset == "utf-8"


@pytest.mark.parametrize(
    "answer",
    [
        Answer(500, "broken"),
        Answer(301, headers={"Location": "http://elsewhere.test/robots.txt"}),
        Answer(body=b"x", content_type="text/plain", headers={"Content-Encoding": "gzip"}),
    ],
    ids=["server error", "refused redirect", "compressed"],
)
async def test_an_unreadable_robots_txt_forbids_everything_for_an_hour(
    site, rig: Rig, answer: Answer
) -> None:
    website, fake = site
    fake.answers[ROBOTS] = answer
    client = await client_of(rig, website)

    for path in ("/products/1", "/plain/1"):
        with pytest.raises(RobotsDisallowed) as unreadable:
            await rig.get(client, f"{website}{path}")
        assert unreadable.value.code == "robots_unreadable"
    assert fake.paths == [ROBOTS]

    rig.clock.advance(3601)
    del fake.answers[ROBOTS]
    await rig.get(client, f"{website}/products/1")
    assert fake.paths == [ROBOTS, ROBOTS, "/products/1"]


async def test_robots_txt_is_followed_through_five_redirects(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = Answer(301, headers={"Location": "/r1"})
    for number in range(1, 5):
        fake.answers[f"/r{number}"] = Answer(302, headers={"Location": f"/r{number + 1}"})
    fake.answers["/r5"] = robots("User-agent: *\nDisallow: /plain/\n")
    client = await client_of(rig, website)

    await rig.get(client, f"{website}/products/1")
    with pytest.raises(RobotsDisallowed):
        await rig.get(client, f"{website}/plain/1")

    assert fake.paths == [ROBOTS, "/r1", "/r2", "/r3", "/r4", "/r5", "/products/1"]


async def test_a_redirect_loop_of_robots_txt_forbids_for_an_hour(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = Answer(301, headers={"Location": ROBOTS})
    client = await client_of(rig, website)

    with pytest.raises(RobotsDisallowed):
        await rig.get(client, f"{website}/products/1")
    rig.clock.advance(3601)
    del fake.answers[ROBOTS]
    await rig.get(client, f"{website}/products/1")


async def test_robots_txt_answered_with_429_is_a_pause(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = Answer(429, headers={"Retry-After": "120"}, times=1)
    client = await client_of(rig, website)

    with pytest.raises(Overloaded) as overloaded:
        await client.get(f"{website}/products/1")
    assert overloaded.value.seconds == 120
    with pytest.raises(Wait) as wait:
        await client.get(f"{website}/products/1")
    assert wait.value.asked and wait.value.seconds == 120

    # Nothing was stored: the address is requested again after the pause.
    await rig.get(client, f"{website}/products/1")
    assert fake.paths == [ROBOTS, ROBOTS, "/products/1"]


async def test_robots_txt_counts_for_a_day(site, rig: Rig) -> None:
    website, fake = site
    client = await client_of(rig, website)
    publisher_id = client._publisher_id

    await rig.get(client, f"{website}/products/1")
    rig.clock.advance(23 * 3600)
    await rig.get(rig.client(publisher_id, website), f"{website}/products/2")
    rig.clock.advance(2 * 3600)
    await rig.get(rig.client(publisher_id, website), f"{website}/products/3")

    assert fake.paths.count(ROBOTS) == 2


async def test_each_origin_has_its_own_robots_txt(site, rig: Rig) -> None:
    website, fake = site
    client = await client_of(rig, website)
    www = website.replace("//", "//www.")

    await rig.get(client, f"{website}/products/1")
    await rig.get(client, f"{www}/products/1")

    assert fake.paths.count(ROBOTS) == 2
    assert [seen.headers["host"].split(":")[0] for seen in fake.requests][-2:] == [
        "www.fake.test",
        "www.fake.test",
    ]


async def test_a_slower_crawl_delay_counts(site, rig: Rig) -> None:
    website, fake = site
    fake.answers[ROBOTS] = robots("User-agent: *\nCrawl-delay: 30\n")
    client = await client_of(rig, website)

    with pytest.raises(Wait) as first:
        await client.get(f"{website}/products/1")
    assert first.value.seconds == 30  # also after the request for robots.txt
    await rig.get(client, f"{website}/products/1")
    with pytest.raises(Wait) as second:
        await client.get(f"{website}/products/2")
    assert second.value.seconds == 30 and not second.value.asked


async def test_a_retry_after_date_is_followed(site, rig: Rig) -> None:
    website, fake = site
    until = format_datetime(rig.clock() + timedelta(seconds=1 + 900), usegmt=True)
    fake.answers["/products/1"] = Answer(503, headers={"Retry-After": until}, times=1)
    client = await client_of(rig, website)

    with pytest.raises(Overloaded) as overloaded:
        await rig.get(client, f"{website}/products/1")

    assert overloaded.value.seconds == 900


@pytest.mark.parametrize(
    ("header", "seconds"),
    [({}, 60), ({"Retry-After": "soon"}, 60), ({"Retry-After": "999999"}, 86400)],
)
async def test_the_pause_without_a_usable_retry_after(
    site, rig: Rig, header: dict, seconds: int
) -> None:
    website, fake = site
    fake.answers["/products/1"] = Answer(429, headers=header)
    client = await client_of(rig, website)

    with pytest.raises(Overloaded) as overloaded:
        await rig.get(client, f"{website}/products/1")

    assert overloaded.value.seconds == seconds


@pytest.mark.scenario("publishers > Fair use of publisher sites > Publisher overloaded")
async def test_no_process_queries_an_overloaded_publisher(
    site, rig: Rig, settings: Settings
) -> None:
    website, fake = site
    other_engine = create_engine(settings)
    other = Rig(create_sessionmaker(other_engine), rig.clock)
    fake.answers["/products/1"] = Answer(429, headers={"Retry-After": "600"}, times=1)
    client = await client_of(rig, website)
    second = other.client(client._publisher_id, website)

    with pytest.raises(Overloaded):
        await rig.get(client, f"{website}/products/1")
    requested = len(fake.requests)
    for passed in (0, 1, 598):
        rig.clock.advance(passed)
        for process in (client, second):
            with pytest.raises(Wait):
                await process.get(f"{website}/products/2")
    assert len(fake.requests) == requested

    rig.clock.advance(1)  # ten minutes
    await second.get(f"{website}/products/2")
    assert fake.paths[-1] == "/products/2"
    await other.network.aclose()
    await other_engine.dispose()


@pytest.mark.scenario("publishers > Fair use of publisher sites > Rate limit across processes")
async def test_two_processes_together_stay_within_the_rate_limit(
    site, rig: Rig, settings: Settings
) -> None:
    website, fake = site
    other_engine = create_engine(settings)
    other = Rig(create_sessionmaker(other_engine), rig.clock)
    first = await client_of(rig, website, rate=6)  # one request in ten seconds
    second = other.client(first._publisher_id, website, rate=6)
    wanted = {first: ["/products/1", "/products/2"], second: ["/plain/1", "/plain/2"]}
    times: list[float] = []
    start = rig.clock()

    async def step(client) -> None:
        if wanted[client]:
            try:
                await client.get(website + wanted[client][0])
            except Wait:
                return
            wanted[client].pop(0)

    for _second in range(120):
        before = len(fake.requests)
        await asyncio.gather(step(first), step(second))
        times += [(rig.clock() - start).total_seconds()] * (len(fake.requests) - before)
        rig.clock.advance(1)

    assert not wanted[first] and not wanted[second]
    assert len(times) == 5  # robots.txt and four pages
    assert all(later - earlier >= 10 for earlier, later in itertools.pairwise(times))
    await other.network.aclose()
    await other_engine.dispose()


@pytest.mark.scenario("publishers > Fair use of publisher sites > Cached page")
async def test_a_page_is_stored_for_30_days(site, rig: Rig) -> None:
    website, fake = site
    client = await client_of(rig, website)
    publisher_id = client._publisher_id
    url = f"{website}/products/1"

    first = await rig.get(client, url)
    requested = len(fake.requests)
    rig.clock.advance(timedelta(days=29).total_seconds())
    again = await rig.client(publisher_id, website).get(url)  # no wait, no request

    assert again.body == first.body
    assert len(fake.requests) == requested
    rig.clock.advance(timedelta(days=2).total_seconds())
    await rig.get(rig.client(publisher_id, website), url)
    assert fake.paths[-1] == "/products/1" and len(fake.requests) > requested


async def test_outcomes_from_before_are_ignored_except_robots_txt(site, rig: Rig) -> None:
    website, fake = site
    client = await client_of(rig, website)
    await rig.get(client, f"{website}/products/1")
    rig.clock.advance(60)

    fresh = rig.client(client._publisher_id, website, fresh_since=rig.clock())
    await rig.get(fresh, f"{website}/products/1")

    assert fake.paths == [ROBOTS, "/products/1", "/products/1"]
    assert [(line["url"], line["cached"]) for line in fresh.lines] == [
        (f"{website}/robots.txt", True),
        (f"{website}/products/1", False),
    ]


@pytest.mark.parametrize(
    "answer",
    [
        Answer(404, "gone"),
        Answer(500, "broken"),
        Answer(body="%PDF", content_type="application/pdf"),
        Answer(body="x" * 1_000_001),
        Answer(302, headers={"Location": "http://elsewhere.test/"}),
    ],
    ids=["404", "500", "pdf", "too large", "redirect elsewhere"],
)
async def test_every_outcome_is_stored(site, rig: Rig, answer: Answer) -> None:
    website, fake = site
    fake.answers["/x"] = answer
    client = await client_of(rig, website)

    errors = []
    for _ in range(2):
        with pytest.raises(Exception) as raised:
            await rig.get(client, f"{website}/x")
        errors.append((type(raised.value), raised.value.code))

    assert errors[0] == errors[1]
    assert fake.paths.count("/x") == 1


class Endless(httpx.AsyncByteStream):
    """A body of 100 pieces of 100 KB; counts how many were read."""

    def __init__(self) -> None:
        self.read = 0

    async def __aiter__(self):
        for _ in range(100):
            self.read += 1
            yield b"x" * 100_000


@pytest.mark.scenario("publishers > Fair use of publisher sites > Page too large")
async def test_a_page_over_the_limit_is_not_used(engine: AsyncEngine) -> None:
    body = Endless()

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == ROBOTS:
            return httpx.Response(404)
        return httpx.Response(200, stream=body, headers={"Content-Type": "text/html"})

    rig = Rig(create_sessionmaker(engine), Clock(), transport=httpx.MockTransport(answer))
    website = "http://fake.test"
    client = await client_of(rig, website)

    with pytest.raises(TooLarge):
        await rig.get(client, f"{website}/big")

    assert body.read == 11  # reading stopped at the first piece over 1 MB
    async with rig.sessionmaker() as session:
        row = await session.scalar(
            select(PublisherPage).where(PublisherPage.url == f"{website}/big")
        )
    assert (row.outcome, row.body) == ("too_large", None)


async def test_redirects_are_followed_three_times(site, rig: Rig) -> None:
    website, fake = site
    for number in range(5):
        fake.answers[f"/m{number}"] = Answer(302, headers={"Location": f"/m{number + 1}"})
    client = await client_of(rig, website)

    with pytest.raises(Failed) as failed:
        await rig.get(client, f"{website}/m0")
    assert failed.value.code == "too_many_redirects"
    assert fake.paths == [ROBOTS, "/m0", "/m1", "/m2", "/m3"]
    fake.answers["/m3"] = Answer(302, headers={"Location": "/products/1"})
    fake.answers["/n0"] = Answer(302, headers={"Location": "/n1"})
    fake.answers["/n1"] = Answer(302, headers={"Location": "/products/1"})
    page = await rig.get(client, f"{website}/n0")
    assert page.url == f"{website}/products/1"


async def test_http_may_become_https_only_on_default_ports(site, rig: Rig) -> None:
    website, _fake = site
    client = await client_of(rig, website)

    with pytest.raises(Refused):
        await client.get(website.replace("http:", "https:") + "/products/1")


async def test_the_clean_up_removes_expired_and_then_the_oldest(site, rig: Rig) -> None:
    website, _fake = site
    client = await client_of(rig, website)
    for number in (1, 2, 3):
        await rig.get(client, f"{website}/products/{number}")
        rig.clock.advance(60)

    async def stored() -> list[str]:
        async with rig.sessionmaker() as session:
            return [
                url.rsplit("/", 1)[1]
                for url in await session.scalars(
                    select(PublisherPage.url).order_by(PublisherPage.fetched_at)
                )
            ]

    async with rig.sessionmaker() as session:
        newest = await session.scalar(
            select(func.length(PublisherPage.body)).where(
                PublisherPage.url == f"{website}/products/3"
            )
        )
    await cleanup(rig.sessionmaker, rig.clock(), limit=newest)
    assert await stored() == ["3"]

    rig.clock.advance(timedelta(days=31).total_seconds())
    await cleanup(rig.sessionmaker, rig.clock())
    assert await stored() == []


def test_values_of_query_parameters_are_masked() -> None:
    template = "https://a.test/s?key=abc&q=title:{query}&page=1"
    parameters = term_parameters(template)

    masked = mask_url(
        "https://a.test/s?key=abc&q=title%3AHarbor%20Lights&page=1", "Harbor Lights", parameters
    )

    assert masked == "https://a.test/s?key=…&q=title%3AHarbor%20Lights&page=…"
    assert mask_url("https://a.test/p?term=Harbor+Lights&t", "Harbor Lights") == (
        "https://a.test/p?term=Harbor+Lights&…"
    )
    assert mask_url("http://user:pw@a.test/x", "x") == "http://a.test/x"
    assert mask_url("http://a.test/x?token=s3cret#f", "") == "http://a.test/x?token=…"


async def test_the_server_does_not_log_the_addresses_of_outgoing_requests(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200))

    with caplog.at_level(logging.INFO):
        async with httpx.AsyncClient(transport=transport) as http:
            await http.get("http://outgoing.test/search?key=s3cret")

    assert logging.getLogger("httpx").level == logging.WARNING
    assert "s3cret" not in caplog.text and "outgoing.test" not in caplog.text
