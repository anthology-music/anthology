"""Publisher registry, activation gate and test search (spec: publishers; change
publisher-registry 3.2 and 3.3)."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
import pytest
from anthology_fake_publisher.app import Answer
from anthology_fake_publisher.app import Settings as FakeSettings
from anthology_fake_publisher.app import create_app as fake_app
from anthology_fake_publisher.catalogue import PIECES
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select

from anthology.api.app import create_app
from anthology.core.changes import AuditLog
from anthology.core.config import Settings
from anthology.core.request_slots import RequestSlot
from anthology.db import create_engine, create_sessionmaker
from anthology.jobs.handlers import ItemResult
from anthology.jobs.models import Job, JobItem, JobStatus, PriorityClass
from anthology.jobs.service import create_job
from anthology.publishers import service
from anthology.publishers.models import Publisher, PublisherPage, PublisherTest
from anthology.publishers.network import Network, PrivateHosts
from anthology.publishers.service import PublisherAccess
from tests.import_helpers import client_for, context
from tests.publisher_helpers import Clock, Resolver, fake_publisher, serve
from tests.users_helpers import Account, create_user, login, setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

API = "/api/v1/publishers"
FIRST = PIECES[0]


@dataclass
class Env:
    app: FastAPI
    client: AsyncClient
    clock: Clock
    resolver: Resolver
    admin: Account
    website: str
    site: object
    waits: list[float] = field(default_factory=list)

    @property
    def access(self) -> PublisherAccess:
        return self.app.state.publishers

    def other_host(self) -> str:
        return self.website.replace("fake.test", "other.test")

    def config(self, website: str | None = None, extra: str = "") -> dict:
        return {"search_url": f"{website or self.website}/search?q={{query}}{extra}"}

    async def request(self, method: str, path: str, expect: int, **body) -> Response:
        response = await self.client.request(
            method, API + path, headers=self.admin.headers, json=body or None
        )
        assert response.status_code == expect, response.text
        return response

    async def add(self, name: str = "Example Winds", **values) -> dict:
        body = {
            "name": name,
            "website": self.website,
            "adapter_type": "structured_data",
            "adapter_config": self.config(values.get("website")),
            "rate_limit_per_min": 60,
            **values,
        }
        return (await self.request("POST", "", 201, **body)).json()

    async def read(self, publisher: dict) -> dict:
        return (await self.request("GET", f"/{publisher['id']}", 200)).json()

    async def start(self, publisher: dict, title: str = "Harbor Lights", **values) -> dict:
        path = f"/{publisher['id']}/test"
        return (await self.request("POST", path, 202, title=title, **values)).json()

    async def result(self, publisher: dict) -> dict:
        return (await self.request("GET", f"/{publisher['id']}/test", 200)).json()

    async def step(self, job_id: str) -> ItemResult:
        """One run of the job's item, as the runner does it."""
        async with self.app.state.sessionmaker() as session:
            job = await session.get_one(Job, uuid.UUID(job_id))
        handler = self.app.state.job_handlers.get(job.type)
        return await handler.run_item(context(job.id, json.loads(job.params_json), 0))

    async def finish(self, job_id: str) -> ItemResult:
        """Run the item until it no longer waits, on the fake clock."""
        for _ in range(50):
            result = await self.step(job_id)
            if result.wait_seconds is None:
                return result
            self.waits.append(result.wait_seconds)
            self.clock.advance(result.wait_seconds)
        raise AssertionError("the test search does not end")

    async def tested(self, publisher: dict, **values) -> dict:
        """Run a whole test search and return its result."""
        test = await self.start(publisher, **values)
        await self.finish(test["job_id"])
        self.clock.advance(1)
        return await self.result(publisher)

    async def activate(self, publisher: dict, expect: int = 200, **body) -> dict:
        path = f"/{publisher['id']}/activate"
        body.setdefault("terms_confirmed", False)
        return (await self.request("POST", path, expect, **body)).json()

    async def rows(self) -> list[dict]:
        async with ws_connect(self.app) as ws:
            await ws.hello(self.admin.access_token)
            meta = await ws.subscribe("p", "publishers.list")
            return await ws.rows("p", meta["data"]["total"])

    async def count(self, model) -> int:
        async with self.app.state.sessionmaker() as session:
            return await session.scalar(select(func.count()).select_from(model))


@asynccontextmanager
async def environment(settings: Settings, *, background: bool = False) -> AsyncIterator[Env]:
    """An app whose publishers resolve ``fake.test`` and ``other.test`` to the fake site."""
    app = create_app_for(settings, background)
    async with app.router.lifespan_context(app), fake_publisher() as (website, site):
        clock, resolver = Clock(), Resolver()
        access = PublisherAccess(
            app.state.sessionmaker,
            settings,
            app.state.publisher_adapters,
            **({} if background else {"clock": clock}),
            network=Network(PrivateHosts.parse("fake.test,other.test"), resolver=resolver),
        )
        app.state.publishers = access
        app.state.job_handlers.get(service.JOB_TYPE).bind(access)
        async with client_for(app) as client:
            admin = await setup_admin(client)
            yield Env(app, client, clock, resolver, admin, website, site)
        await access.network.aclose()


def create_app_for(settings: Settings, background: bool) -> FastAPI:
    return create_app(
        settings.model_copy(update={"background_tasks": background, "jobs_interactive_slots": 1})
    )


@pytest.fixture
async def env(settings: Settings, engine) -> AsyncIterator[Env]:
    async with environment(settings) as env:
        yield env


# --- registry --------------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Publisher registry > Test search")
async def test_a_new_publisher_shows_what_a_test_search_finds(env: Env) -> None:
    publisher = await env.add(country="CH")
    assert (publisher["status"], publisher["active"]) == ("inactive", False)

    test = await env.tested(publisher)

    assert (test["state"], test["code"]) == ("ok", None)
    assert [hit["title"] for hit in test["hits"]] == [piece.title for piece in PIECES[:3]]
    hit = test["hits"][0]
    assert (hit["composers"], hit["arrangers"], hit["ismn"], hit["duration_sec"]) == (
        [FIRST.composer],
        [FIRST.arranger],
        FIRST.ismn,
        FIRST.seconds,
    )
    assert hit["excerpts"]["composers"]
    after = await env.read(publisher)
    assert after["active"] is False and after["last_queried_at"] is not None


async def test_the_adapters_and_their_fields(env: Env) -> None:
    adapters = (await env.request("GET", "/adapters", 200)).json()

    assert [(adapter["type"], adapter["reads_catalogue"]) for adapter in adapters] == [
        ("catalogue_file", True),
        ("html_selectors", False),
        ("structured_data", False),
    ]
    assert adapters[0]["fields"] == []
    assert adapters[2]["fields"] == [
        {"name": "search_url", "kind": "url_template", "required": True, "default": None},
        {"name": "result_link", "kind": "selector", "required": False, "default": None},
    ]


@pytest.mark.parametrize("role", ["editor", "listener"])
async def test_the_administration_is_for_admins_only(env: Env, role: str) -> None:
    publisher = await env.add()
    await create_user(env.client, env.admin, "other", role)
    other = await login(env.client, "other")
    path = f"{API}/{publisher['id']}"
    calls = [
        ("GET", f"{API}/adapters", None),
        ("POST", API, {"name": "X", "website": env.website, "adapter_type": "structured_data"}),
        ("GET", path, None),
        ("PATCH", path, {"name": "Y"}),
        ("DELETE", path, None),
        ("GET", f"{path}/test", None),
        ("POST", f"{path}/test", {"title": "x"}),
        ("POST", f"{path}/activate", {"terms_confirmed": True}),
        ("POST", f"{path}/deactivate", None),
        ("GET", f"{API}/plugins", None),
        ("POST", f"{API}/profiles/read", {"document": "{}"}),
        ("DELETE", f"{path}/profile", None),
        ("POST", f"{path}/profile/compare", {"document": "{}"}),
        ("POST", f"{path}/profile/update", {"document": "{}", "token": "t", "take": []}),
    ]

    for method, url, body in calls:
        response = await env.client.request(method, url, headers=other.headers, json=body)
        assert response.status_code == 403, (method, url)
        assert (await env.client.request(method, url, json=body)).status_code == 401
    async with ws_connect(env.app) as ws:
        await ws.hello(other.access_token)
        await ws.send("subscribe", "p", stream="publishers.list", params={}, start=0, end=10)
        assert (await ws.recv_type("error", "p"))["data"]["code"] == "forbidden"


async def test_names_are_unique_and_order_the_list(env: Env) -> None:
    await env.add("Zeta Verlag")
    await env.add("Ärger Musik")
    await env.add("日本の出版社")
    await env.add("楽譜の店")  # no latin letters: not the same name

    again = await env.request(
        "POST",
        "",
        409,
        name="aerger  MUSIK",
        website=env.website,
        adapter_type="structured_data",
        adapter_config=env.config(),
    )

    assert again.json()["detail"] == "duplicate_name"
    names = [row["name"] for row in await env.rows()]
    assert names[:2] == ["Ärger Musik", "Zeta Verlag"] and len(names) == 4
    other = await env.add("Other")
    await env.request("PATCH", f"/{other['id']}", 409, name="zeta verlag")


@pytest.mark.scenario("publishers > Generic adapters without code > Invalid configuration")
async def test_an_invalid_configuration_is_refused_with_field_and_reason(env: Env) -> None:
    expected = {"code": "invalid_config", "field": "search_url", "reason": "missing_placeholder"}
    bad = {"search_url": f"{env.website}/search"}

    created = await env.request(
        "POST",
        "",
        422,
        name="X",
        website=env.website,
        adapter_type="structured_data",
        adapter_config=bad,
    )
    publisher = await env.add()
    changed = await env.request("PATCH", f"/{publisher['id']}", 422, adapter_config=bad)

    assert created.json()["detail"] == changed.json()["detail"] == expected
    assert (await env.read(publisher))["adapter_config"] == env.config()
    assert await env.count(Publisher) == 1


@pytest.mark.parametrize(
    ("values", "field", "reason"),
    [
        ({"website": "ftp://fake.test"}, "website", "invalid_url"),
        ({"adapter_type": "nothing"}, "adapter_type", "unknown_adapter"),
        ({"name": "   "}, "name", "required"),
    ],
)
async def test_other_invalid_input(env: Env, values: dict, field: str, reason: str) -> None:
    body = {
        "name": "X",
        "website": env.website,
        "adapter_type": "structured_data",
        "adapter_config": env.config(),
    } | values

    response = await env.request("POST", "", 422, **body)

    assert response.json()["detail"] == {"code": "invalid_config", "field": field, "reason": reason}


@pytest.mark.parametrize("rate", [0, 61])
async def test_the_rate_limit_is_between_1_and_60(env: Env, rate: int) -> None:
    await env.request(
        "POST",
        "",
        422,
        name="X",
        website=env.website,
        adapter_type="structured_data",
        rate_limit_per_min=rate,
    )


@pytest.mark.scenario("publishers > Adapter types > Configurable adapter without code")
async def test_an_admin_configures_selectors_and_searches(env: Env) -> None:
    config = {
        "search_url": f"{env.website}/search?q={{query}}&kind=plain",
        "item": "li.result",
        "title": "a.title",
        "link": "a.title@href",
        "detail_arranger": ".arranger",
    }
    publisher = await env.add(adapter_type="html_selectors", adapter_config=config)

    test = await env.tested(publisher)

    assert test["state"] == "ok"
    assert [(hit["title"], hit["arrangers"]) for hit in test["hits"]] == [
        (piece.title, [piece.arranger]) for piece in PIECES[:3]
    ]


@pytest.mark.scenario("publishers > Publisher registry > Unavailable adapter")
async def test_a_publisher_whose_adapter_is_gone(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    await env.activate(publisher, terms_confirmed=True)
    requested = len(env.site.requests)
    del env.access.adapters["structured_data"]

    [row] = await env.rows()
    assert row["status"] == "unavailable"
    assert (await env.read(publisher))["status"] == "unavailable"
    path = f"/{publisher['id']}"
    refused = await env.request("POST", f"{path}/test", 409, title="Harbor")
    assert refused.json()["detail"] == "adapter_unavailable"
    assert (await env.activate(publisher, 409))["detail"] == "adapter_unavailable"
    assert len(env.site.requests) == requested
    # Name and rate limit can still be changed.
    await env.request("PATCH", path, 200, name="Renamed", adapter_config=env.config())


@pytest.mark.scenario("publishers > Publisher registry > Publisher deleted")
async def test_a_deleted_publisher_disappears_with_its_data(env: Env) -> None:
    publisher = await env.add()
    keep = await env.add("Keep")
    await env.tested(publisher)
    assert await env.count(PublisherTest) == 1 and await env.count(PublisherPage) > 0

    await env.request("DELETE", f"/{publisher['id']}", 204)

    assert [row["id"] for row in await env.rows()] == [keep["id"]]
    assert await env.count(PublisherTest) == 0
    assert await env.count(PublisherPage) == 0
    async with env.app.state.sessionmaker() as session:
        assert await session.get(RequestSlot, f"publisher:{publisher['id']}") is None
    await env.request("GET", f"/{publisher['id']}/test", 404)


async def test_changes_are_audited_without_configuration_values(env: Env) -> None:
    publisher = await env.add(adapter_config=env.config(extra="&key=s3cret"))
    await env.tested(publisher)
    await env.activate(publisher, terms_confirmed=True)
    path = f"/{publisher['id']}"
    await env.request("POST", f"{path}/deactivate", 200)
    await env.request("PATCH", path, 200, adapter_config=env.config(extra="&key=n3w"), name="New")
    await env.request("DELETE", path, 204)

    async with env.app.state.sessionmaker() as session:
        rows = list(
            await session.scalars(
                select(AuditLog)
                .where(AuditLog.entity_id == uuid.UUID(publisher["id"]))
                .order_by(AuditLog.at)
            )
        )
    assert [row.action for row in rows] == [
        "create",
        "test",
        "activate",
        "deactivate",
        "update",
        "delete",
    ]
    assert {str(row.user_id) for row in rows} == {env.admin.user["id"]}
    diffs = " ".join(row.diff_json for row in rows)
    assert "s3cret" not in diffs and "n3w" not in diffs
    update = json.loads(rows[4].diff_json)
    assert update["adapter_config"] == ["search_url"]
    assert update["name"] == ["Example Winds", "New"]


# --- activation gate -------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Activation gate > Activation without a successful test")
@pytest.mark.scenario("publishers > Test search > Nothing found")
async def test_activation_needs_a_successful_test_of_the_configuration(env: Env) -> None:
    publisher = await env.add()
    assert (await env.activate(publisher, 409, terms_confirmed=True))["detail"] == "test_required"

    nothing = await env.tested(publisher, title="Unknown piece")

    assert (nothing["state"], nothing["code"], nothing["hits"]) == ("nothing_found", None, [])
    assert (await env.activate(publisher, 409, terms_confirmed=True))["detail"] == "test_required"

    assert (await env.tested(publisher))["state"] == "ok"
    await env.request(
        "PATCH", f"/{publisher['id']}", 200, adapter_config=env.config(extra="&kind=microdata")
    )
    assert (await env.activate(publisher, 409, terms_confirmed=True))["detail"] == "test_required"
    assert (await env.read(publisher))["active"] is False


@pytest.mark.scenario("publishers > Activation gate > Terms not confirmed")
async def test_activation_needs_the_confirmation_of_the_terms(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)

    refused = await env.activate(publisher, 409)

    assert refused["detail"] == "terms_required"
    assert (await env.read(publisher))["active"] is False


@pytest.mark.scenario("publishers > Activation gate > Activated")
async def test_activation_stores_the_confirmation(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    now = env.clock()

    active = await env.activate(publisher, terms_confirmed=True)

    assert (active["active"], active["status"]) == (True, "active")
    async with env.app.state.sessionmaker() as session:
        row = await session.get_one(Publisher, uuid.UUID(publisher["id"]))
    assert str(row.terms_confirmed_by) == env.admin.user["id"]
    assert row.terms_confirmed_at == now


@pytest.mark.scenario("publishers > Activation gate > Deactivated and activated again")
async def test_activating_again_needs_nothing_new(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    first = await env.activate(publisher, terms_confirmed=True)
    env.clock.advance(3600)

    off = (await env.request("POST", f"/{publisher['id']}/deactivate", 200)).json()
    again = await env.activate(publisher)

    assert off["active"] is False and again["active"] is True
    assert again["terms_confirmed_at"] == first["terms_confirmed_at"]


@pytest.mark.scenario("publishers > Activation gate > Later test fails")
async def test_a_failing_later_test_keeps_the_publisher_active(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    await env.activate(publisher, terms_confirmed=True)
    env.site.answers["/search"] = Answer(500, "down")

    test = await env.tested(publisher)

    assert (test["state"], test["code"], test["detail"]) == ("failed", "http_error", "500")
    [row] = await env.rows()
    assert (row["status"], row["test_state"], row["test_code"]) == (
        "active",
        "failed",
        "http_error",
    )


async def test_name_country_and_rate_limit_keep_the_publisher_active(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    await env.activate(publisher, terms_confirmed=True)

    changed = (
        await env.request(
            "PATCH",
            f"/{publisher['id']}",
            200,
            name="Other",
            country="AT",
            rate_limit_per_min=3,
            website=env.website,
            adapter_type="structured_data",
            adapter_config=env.config() | {"result_link": ""},
        )
    ).json()

    assert changed["active"] is True and changed["config_version"] == 1
    assert (changed["name"], changed["country"], changed["rate_limit_per_min"]) == (
        "Other",
        "AT",
        3,
    )
    assert await env.count(PublisherPage) > 0


@pytest.mark.scenario("publishers > Activation gate > Configuration changed")
async def test_a_changed_search_url_deactivates(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    await env.activate(publisher, terms_confirmed=True)

    changed = (
        await env.request(
            "PATCH", f"/{publisher['id']}", 200, adapter_config=env.config(extra="&page=1")
        )
    ).json()

    assert changed["active"] is False and changed["config_version"] == 2
    assert changed["terms_confirmed_at"] is not None  # the same site
    assert await env.count(PublisherPage) == 0
    assert (await env.activate(publisher, 409))["detail"] == "test_required"
    assert (await env.tested(publisher))["state"] == "ok"
    assert (await env.activate(publisher))["active"] is True


@pytest.mark.scenario("publishers > Activation gate > Configuration changed during a test")
async def test_a_test_of_an_older_configuration_does_not_count(env: Env) -> None:
    publisher = await env.add()
    test = await env.start(publisher)
    assert (await env.step(test["job_id"])).wait_seconds  # waiting for the rate limit
    await env.request(
        "PATCH", f"/{publisher['id']}", 200, adapter_config=env.config(extra="&kind=microdata")
    )

    await env.finish(test["job_id"])

    result = await env.result(publisher)
    assert (result["state"], result["config_version"]) == ("ok", 1)
    assert not any("microdata" in seen.path for seen in env.site.requests)
    assert (await env.activate(publisher, 409, terms_confirmed=True))["detail"] == "test_required"


@pytest.mark.scenario("publishers > Activation gate > Other website")
async def test_another_website_needs_the_terms_again(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    await env.activate(publisher, terms_confirmed=True)
    other = env.other_host()

    changed = (
        await env.request(
            "PATCH",
            f"/{publisher['id']}",
            200,
            website=other,
            adapter_config=env.config(other),
        )
    ).json()

    assert (changed["active"], changed["terms_confirmed_at"], changed["terms_confirmed_by"]) == (
        False,
        None,
        None,
    )
    assert (await env.tested(publisher))["state"] == "ok"
    assert (await env.activate(publisher, 409))["detail"] == "terms_required"


async def test_a_website_change_needs_a_matching_search_url(env: Env) -> None:
    publisher = await env.add()

    refused = await env.request("PATCH", f"/{publisher['id']}", 422, website=env.other_host())

    assert refused.json()["detail"]["reason"] == "other_origin"


# --- test search -----------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Test search > Requests are listed")
async def test_the_requests_with_masked_values(env: Env) -> None:
    publisher = await env.add(adapter_config=env.config(extra="&key=s3cret"))

    test = await env.tested(publisher)

    requests = test["requests"]
    assert [(line["url"].removeprefix(env.website), line["status"]) for line in requests] == [
        ("/robots.txt", 200),
        ("/search?q=Harbor%20Lights&key=…", 200),
        ("/products/1", 200),
        ("/products/2", 200),
        ("/products/3", 200),
    ]
    assert [line["robots"] for line in requests] == [None] + ["allowed"] * 4
    assert not any(line["cached"] for line in requests)
    assert "s3cret" not in json.dumps(test)


async def test_a_person_belongs_to_the_search_term(env: Env) -> None:
    publisher = await env.add()

    test = await env.tested(publisher, person="Ada Example")

    assert env.site.requests[1].query == "q=Harbor%20Lights%20Ada%20Example"
    assert test["requests"][1]["url"].endswith("q=Harbor%20Lights%20Ada%20Example")
    assert (test["title"], test["person"]) == ("Harbor Lights", "Ada Example")


async def test_a_test_reads_afresh_but_keeps_robots_txt(env: Env) -> None:
    publisher = await env.add()
    await env.tested(publisher)
    env.clock.advance(60)
    before = len(env.site.requests)

    test = await env.tested(publisher)

    assert env.site.paths[before:] == ["/search", "/products/1", "/products/2", "/products/3"]
    assert [line["cached"] for line in test["requests"]] == [True, False, False, False, False]


@pytest.mark.scenario("publishers > Test search > Waiting for the rate limit")
async def test_other_jobs_run_while_a_test_search_waits(settings: Settings, engine) -> None:
    """With one interactive slot and the real clock: one request per second."""

    class Probe:
        type = "probe"
        parallel_items = 1

        async def run_item(self, ctx) -> ItemResult:
            return ItemResult()

    async with environment(settings, background=True) as env:
        env.app.state.job_handlers.register(Probe())
        publisher = await env.add()
        async with ws_connect(env.app) as ws:
            await ws.hello(env.admin.access_token)
            await ws.subscribe("p", "publishers.list")
            await ws.rows("p", 1)
            test = await env.start(publisher)
            async with env.app.state.sessionmaker() as session, session.begin():
                probe = await create_job(
                    session,
                    type_="probe",
                    title="Probe",
                    items=["probe"],
                    created_by=uuid.UUID(env.admin.user["id"]),
                    priority_class=PriorityClass.INTERACTIVE,
                )

            progress = 0.0
            async with asyncio.timeout(30):
                while True:
                    async with env.app.state.sessionmaker() as session:
                        other = await session.get_one(Job, probe.id)
                        progress = max(
                            progress,
                            await session.scalar(
                                select(JobItem.progress).where(
                                    JobItem.job_id == uuid.UUID(test["job_id"])
                                )
                            ),
                        )
                    if other.status == JobStatus.DONE:
                        break
                    await asyncio.sleep(0.05)
            assert (await env.result(publisher))["state"] == "running"

            states = []
            async with asyncio.timeout(30):
                while "ok" not in states:
                    delta = await ws.recv_type("delta", "p", wait=30)
                    # The publisher's creation may arrive late, still without a test.
                    if (delta["data"].get("row") or {}).get("test_state"):
                        states.append(delta["data"]["row"]["test_state"])

    assert states[0] == "running" and states[-1] == "ok"  # the start and the end, live
    assert progress > 0


@pytest.mark.scenario("publishers > Test search > Redirect while waiting")
async def test_a_redirect_is_requested_once(env: Env) -> None:
    env.site.settings.redirect_search = True
    publisher = await env.add()

    test = await env.tested(publisher)

    assert test["state"] == "ok" and len(test["hits"]) == 3
    assert len(env.waits) >= 4  # also between the redirect and its target
    assert env.site.paths == [
        "/robots.txt",
        "/search",
        "/catalogue/search",
        "/products/1",
        "/products/2",
        "/products/3",
    ]
    assert [line["status"] for line in test["requests"]] == [200, 302, 200, 200, 200, 200]


def record_reads(env: Env) -> set[str]:
    """The paths whose bodies are read from the site."""
    read: set[str] = set()
    transport = env.access.network.transport
    handle = transport.handle_async_request

    class Recorded(httpx.AsyncByteStream):
        def __init__(self, path: str, stream) -> None:
            self.path, self.stream = path, stream

        async def __aiter__(self):
            read.add(self.path)
            async for chunk in self.stream:
                yield chunk

        async def aclose(self) -> None:
            await self.stream.aclose()

    async def recording(request: httpx.Request) -> httpx.Response:
        response = await handle(request)
        response.stream = Recorded(request.url.path, response.stream)
        return response

    transport.handle_async_request = recording
    return read


@pytest.mark.scenario("publishers > Test search > Unusable page while waiting")
@pytest.mark.scenario("publishers > Fair use of publisher sites > Not metadata")
@pytest.mark.parametrize("content_type", ["application/pdf", "image/png"])
async def test_an_unusable_product_page(env: Env, content_type: str) -> None:
    # Read as a page, it would give a composer.
    env.site.answers["/products/2"] = Answer(
        body='<i class="composer">Not to be read</i>', content_type=content_type
    )
    read = record_reads(env)
    config = {
        "search_url": f"{env.website}/search?q={{query}}",
        "item": "li.result",
        "title": "a.title",
        "link": "a.title@href",
        "detail_composer": ".composer",
    }
    publisher = await env.add(adapter_type="html_selectors", adapter_config=config)

    test = await env.tested(publisher)

    assert "/products/2" not in read and "/products/3" in read
    assert test["state"] == "ok"
    assert [(hit["title"], hit["composers"]) for hit in test["hits"]] == [
        (PIECES[0].title, [PIECES[0].composer]),
        (PIECES[1].title, []),  # what the result list showed
        (PIECES[2].title, [PIECES[2].composer]),
    ]
    assert test["hits"][1]["link"] == f"{env.website}/products/2"
    assert env.site.paths.count("/products/2") == 1
    assert [line["outcome"] for line in test["requests"]][-2:] == ["not_metadata", "page"]
    async with env.app.state.sessionmaker() as session:
        body = await session.scalar(
            select(PublisherPage.body).where(PublisherPage.url.endswith("/products/2"))
        )
    assert body is None


async def test_a_short_overload_and_the_test_goes_on(env: Env) -> None:
    env.site.answers["/search"] = Answer(429, headers={"Retry-After": "30"}, times=1)
    publisher = await env.add()

    test = await env.tested(publisher)

    assert test["state"] == "ok" and len(test["hits"]) == 3
    assert 30 in env.waits
    assert [(line["status"], line["url"].rsplit("/", 1)[1][:6]) for line in test["requests"]][
        :3
    ] == [(200, "robots"), (429, "search"), (200, "search")]
    assert len(test["requests"]) == 6


@pytest.mark.scenario("publishers > Test search > Too slow")
async def test_a_long_pause_ends_the_test_at_once(env: Env) -> None:
    env.site.answers["/search"] = Answer(429, headers={"Retry-After": "1200"})
    publisher = await env.add()
    test = await env.start(publisher)
    env.clock.advance((await env.step(test["job_id"])).wait_seconds)  # after robots.txt

    result = await env.step(test["job_id"])

    assert (result.wait_seconds, result.message) == (None, "overloaded")
    ended = await env.result(publisher)
    assert (ended["state"], ended["code"]) == ("failed", "overloaded")
    assert [line["status"] for line in ended["requests"]] == [200, 429]
    # The next test meets the pause the publisher asked for.
    again = await env.tested(publisher)
    assert (again["state"], again["code"]) == ("failed", "overloaded")


async def test_a_crawl_delay_beyond_the_limit_is_too_slow(env: Env) -> None:
    env.site.answers["/robots.txt"] = Answer(
        body="User-agent: *\nCrawl-delay: 700\n", content_type="text/plain"
    )
    publisher = await env.add()

    test = await env.tested(publisher)

    assert (test["state"], test["code"]) == ("failed", "too_slow")
    assert env.waits == []


async def test_a_test_ends_after_ten_minutes(env: Env) -> None:
    publisher = await env.add()
    test = await env.start(publisher)
    env.clock.advance(601)

    result = await env.step(test["job_id"])

    assert result.message == "timeout" and env.site.requests == []


@pytest.mark.scenario("publishers > Test search > Interrupted")
@pytest.mark.parametrize("how", ["cancelled", "paused"])
async def test_an_interrupted_test(env: Env, how: str) -> None:
    publisher = await env.add()
    test = await env.start(publisher)
    assert (await env.step(test["job_id"])).wait_seconds
    job = f"/api/v1/jobs/{test['job_id']}"
    action = "cancel" if how == "cancelled" else "pause"
    response = await env.client.post(f"{job}/{action}", headers=env.admin.headers)
    assert response.status_code < 300, response.text
    if how == "paused":
        env.clock.advance(601)

    ended = await env.result(publisher)

    reason = "cancelled" if how == "cancelled" else "timeout"
    assert (ended["state"], ended["code"]) == ("failed", reason)
    async with env.app.state.sessionmaker() as session:
        status = await session.scalar(select(Job.status).where(Job.id == uuid.UUID(test["job_id"])))
    assert status == JobStatus.CANCELLED
    again = await env.start(publisher)
    assert again["state"] == "running" and again["job_id"] != test["job_id"]
    # A late result of the old job changes nothing.
    await env.step(test["job_id"])
    assert (await env.result(publisher))["state"] == "running"


async def test_starting_again_ends_an_overdue_test(env: Env) -> None:
    publisher = await env.add()
    test = await env.start(publisher)
    env.clock.advance(601)

    again = await env.start(publisher)

    assert again["job_id"] != test["job_id"]
    async with env.app.state.sessionmaker() as session:
        status = await session.scalar(select(Job.status).where(Job.id == uuid.UUID(test["job_id"])))
    assert status == JobStatus.CANCELLED
    assert (await env.result(publisher))["state"] == "running"


@pytest.mark.scenario("publishers > Test search > Started twice")
async def test_a_second_start_shows_the_running_test(env: Env) -> None:
    publisher = await env.add()
    first = await env.start(publisher)

    second = await env.start(publisher, title="Something else")

    assert (second["job_id"], second["title"]) == (first["job_id"], "Harbor Lights")
    assert await env.count(Job) == 1


async def test_two_processes_cannot_start_two_tests(env: Env, settings: Settings) -> None:
    publisher = await env.add()
    engine = create_engine(settings)
    other = PublisherAccess(
        create_sessionmaker(engine), settings, env.access.adapters, clock=env.clock
    )

    async def start(access: PublisherAccess) -> str:
        async with access.sessionmaker() as session, session.begin():
            test = await service.start_test(
                session,
                access,
                uuid.UUID(publisher["id"]),
                "Harbor",
                None,
                uuid.UUID(env.admin.user["id"]),
            )
            return str(test.job_id)

    jobs = await asyncio.gather(start(env.access), start(other))

    assert jobs[0] == jobs[1]
    assert await env.count(Job) == 1
    await other.aclose()
    await engine.dispose()


async def test_jobs_show_neither_addresses_nor_the_search_term(env: Env) -> None:
    publisher = await env.add(adapter_config=env.config(extra="&key=s3cret"))
    shown = []
    for title in ("Harbor Lights", "Secretterm"):
        test = await env.start(publisher, title=title)
        result = await env.finish(test["job_id"])
        env.clock.advance(60)
        shown.append(result.message)

    async with env.app.state.sessionmaker() as session:
        for job in await session.scalars(select(Job)):
            shown += [job.title, job.error or ""]
        for item in await session.scalars(select(JobItem)):
            shown += [item.title, item.message or ""]
    text = " ".join(shown)
    assert "Example Winds" in text and "nothing_found" in text
    for secret in ("Harbor", "Secretterm", "http", "fake.test", "s3cret"):
        assert secret not in text


async def test_an_unexpected_error_fails_the_test_without_its_text(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken(*_args):
        raise RuntimeError("http://fake.test/search?key=s3cret")

    monkeypatch.setattr(env.access.adapters["structured_data"], "search", broken)
    publisher = await env.add()

    with caplog.at_level(logging.INFO):
        test = await env.start(publisher)
        result = await env.step(test["job_id"])

    assert (result.failed, result.message) == (True, "error")
    ended = await env.result(publisher)
    assert (ended["state"], ended["code"]) == ("failed", "error")
    assert "s3cret" not in caplog.text


async def test_a_publisher_deleted_while_tested(env: Env) -> None:
    publisher = await env.add()
    test = await env.start(publisher)
    assert (await env.step(test["job_id"])).wait_seconds

    await env.request("DELETE", f"/{publisher['id']}", 204)
    result = await env.step(test["job_id"])

    assert result.message == "deleted"
    assert await env.count(PublisherTest) == 0 and await env.count(PublisherPage) == 0
    async with env.app.state.sessionmaker() as session:
        job = await session.get_one(Job, uuid.UUID(test["job_id"]))
        assert job.status == JobStatus.CANCELLED
        assert await session.get(RequestSlot, f"publisher:{publisher['id']}") is None


async def test_a_publisher_deleted_during_a_request(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = await env.add()
    test = await env.start(publisher)
    get = env.access.network.get

    async def delete_first(url, **options):
        await env.request("DELETE", f"/{publisher['id']}", 204)
        return await get(url, **options)

    monkeypatch.setattr(env.access.network, "get", delete_first)

    result = await env.step(test["job_id"])

    assert result.message == "deleted" and not result.failed
    async with env.app.state.sessionmaker() as session:
        assert await session.get(RequestSlot, f"publisher:{publisher['id']}") is None


# --- fair use and the internal network, as the test search reports them ----------------------


@pytest.mark.scenario("publishers > Fair use of publisher sites > Disallowed path")
async def test_a_disallowed_search_path_is_reported(env: Env) -> None:
    env.site.answers["/robots.txt"] = Answer(
        body="User-agent: *\nDisallow: /search\n", content_type="text/plain"
    )
    publisher = await env.add()

    test = await env.tested(publisher)

    assert (test["state"], test["code"]) == ("failed", "robots_disallowed")
    assert env.site.paths == ["/robots.txt"]
    assert [line["robots"] for line in test["requests"]] == [None, "disallowed"]


@pytest.mark.scenario("publishers > Fair use of publisher sites > robots.txt not readable")
async def test_an_unreadable_robots_txt_is_reported(env: Env) -> None:
    env.site.answers["/robots.txt"] = Answer(500, "broken")
    publisher = await env.add()

    test = await env.tested(publisher)

    assert (test["state"], test["code"]) == ("failed", "robots_unreadable")
    assert env.site.paths == ["/robots.txt"]
    assert [line["status"] for line in test["requests"]] == [500]


@pytest.mark.scenario("publishers > Protection of the internal network > Internal address")
@pytest.mark.parametrize(
    "address", ["127.0.0.1", "192.168.1.5", "::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1"]
)
async def test_an_internal_address_is_refused_and_reported(env: Env, address: str) -> None:
    website = env.website.replace("fake.test", "intern.test")
    env.resolver.answers["intern.test"] = [address]
    publisher = await env.add(website=website)

    test = await env.tested(publisher)

    assert (test["state"], test["code"]) == ("failed", "refused_address")
    assert test["detail"] == website.removeprefix("http://")
    assert env.site.requests == []


@pytest.mark.scenario(
    "publishers > Protection of the internal network > Host allowed by the operator"
)
async def test_the_operator_allows_a_host(settings: Settings, engine) -> None:
    """Through the server configuration, with the real resolver."""
    async with serve(fake_app(FakeSettings())) as port:
        configured = settings.model_copy(
            update={
                "background_tasks": False,
                "publishers_private_hosts": f"127.0.0.1:{port}",
            }
        )
        app = create_app_for(configured, False)
        async with app.router.lifespan_context(app), client_for(app) as client:
            clock = Clock()
            app.state.publishers.clock = clock
            app.state.publishers.slots = type(app.state.publishers.slots)(
                app.state.sessionmaker, clock
            )
            env = Env(
                app,
                client,
                clock,
                Resolver(),
                await setup_admin(client),
                f"http://127.0.0.1:{port}",
                None,
            )
            listed = await env.add("Listed")
            # The same server under a name the operator did not list.
            other = await env.add("Other", website=f"http://localhost:{port}")

            allowed = await env.tested(listed)
            refused = await env.tested(other)

    assert allowed["state"] == "ok" and allowed["hits"]
    assert (refused["state"], refused["code"]) == ("failed", "refused_address")
