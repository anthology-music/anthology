"""Importing and updating publishers from profiles (spec: publishers; change publisher-profiles
1.4 and 1.6)."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator

import pytest
from anthology_fake_publisher.app import Answer
from sqlalchemy import select

from anthology.core.changes import AuditLog
from anthology.core.config import Settings
from anthology.publishers.models import Publisher, PublisherProfile
from tests.test_publishers import Env, environment

pytestmark = pytest.mark.usefixtures("clean_db")


@pytest.fixture
async def env(settings: Settings, engine) -> AsyncIterator[Env]:
    async with environment(settings) as env:
        yield env


def document(env: Env, version: int = 1, **values) -> str:
    profile = {
        "format": 1,
        "id": "example-music",
        "version": version,
        "name": "Example Music",
        "country": "CH",
        "website": env.website,
        "adapter_type": "structured_data",
        "adapter_config": env.config(values.get("website")),
        "rate_limit_per_min": 60,
        **values,
    }
    return json.dumps(profile)


async def read(env: Env, expect: int = 200, **body) -> dict:
    return (await env.request("POST", "/profiles/read", expect, **body)).json()


async def save(env: Env, text: str, url: str | None = None, **changes) -> dict:
    """Read a profile and save the publisher as the form would."""
    answer = await read(env, document=text)
    found = answer["profile"]
    fields = ("name", "country", "website", "adapter_type", "adapter_config")
    body = {name: found[name] for name in (*fields, "rate_limit_per_min")} | changes
    body["profile"] = {"document": text, "url": url}
    return (await env.request("POST", "", 201, **body)).json()


async def serve_profile(env: Env, text: str) -> str:
    """Put a profile on the fake site and return its address."""
    env.site.answers["/profile.json"] = Answer(body=text, content_type="application/json")
    return f"{env.website}/profile.json"


async def compare(env: Env, publisher: dict, expect: int = 200, **body) -> dict:
    path = f"/{publisher['id']}/profile/compare"
    return (await env.request("POST", path, expect, **body)).json()


async def update(env: Env, publisher: dict, comparison: dict, take=None, expect: int = 200):
    if take is None:
        take = [change["field"] for change in comparison["changes"] if change["take"]]
    path = f"/{publisher['id']}/profile/update"
    body = {"document": comparison["document"], "token": comparison["token"], "take": take}
    return (await env.request("POST", path, expect, **body)).json()


async def activated(env: Env, publisher: dict) -> dict:
    await env.tested(publisher)
    return await env.activate(publisher, terms_confirmed=True)


def fields(comparison: dict) -> list[str]:
    return [change["field"] for change in comparison["changes"]]


async def audits(env: Env) -> list[tuple[str, str]]:
    async with env.app.state.sessionmaker() as session:
        entries = await session.scalars(select(AuditLog).order_by(AuditLog.at))
        return [(entry.action, entry.diff_json) for entry in entries]


async def profile_rows(env: Env) -> int:
    return await env.count(PublisherProfile)


# --- importing --------------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Publisher profiles > Import a ready-made profile")
async def test_an_imported_profile_passes_the_gate_like_any_publisher(env: Env) -> None:
    text = document(env)
    answer = await read(env, document=text)
    assert (answer["document"], answer["url"]) == (text, None)
    assert (answer["same_profile"], answer["same_name"]) == ([], [])
    assert await env.count(Publisher) == 0  # reading stores nothing

    publisher = await save(env, text)

    assert (
        publisher["name"],
        publisher["country"],
        publisher["website"],
        publisher["adapter_type"],
        publisher["adapter_config"],
        publisher["rate_limit_per_min"],
    ) == ("Example Music", "CH", env.website, "structured_data", env.config(), 60)
    assert (publisher["profile_ref"], publisher["profile_url"]) == ("example-music@1", None)
    assert (publisher["active"], publisher["terms_confirmed_at"]) == (False, None)
    refused = await env.activate(publisher, expect=409, terms_confirmed=True)
    assert refused["detail"] == "test_required"
    await env.tested(publisher)
    assert (await env.activate(publisher, expect=409))["detail"] == "terms_required"
    assert (await env.activate(publisher, terms_confirmed=True))["active"] is True
    assert (await env.rows())[0]["profile_ref"] == "example-music@1"


@pytest.mark.scenario("publishers > Publisher profiles > Edited before saving")
async def test_a_value_edited_before_saving_is_kept(env: Env) -> None:
    publisher = await save(env, document(env), rate_limit_per_min=3)

    assert publisher["rate_limit_per_min"] == 3
    assert publisher["profile_ref"] == "example-music@1"
    async with env.app.state.sessionmaker() as session:
        row = await session.scalar(select(PublisherProfile))
    assert json.loads(row.base_json)["rate_limit_per_min"] == 60  # the profile's, not the form's


@pytest.mark.scenario("publishers > Publisher profiles > Invalid profile")
@pytest.mark.parametrize(
    ("text", "detail"),
    [
        ('{"some": "json"}', "not_a_profile"),
        (
            {"adapter_config": {"search_url": "https://example.com/"}},
            {"code": "invalid_profile", "field": "search_url", "reason": "missing_placeholder"},
        ),
    ],
)
async def test_an_invalid_profile_is_refused(env: Env, text, detail) -> None:
    text = text if isinstance(text, str) else document(env, **text)

    assert (await read(env, 422, document=text))["detail"] == detail
    body = {
        "name": "X",
        "website": env.website,
        "adapter_type": "structured_data",
        "adapter_config": env.config(),
        "profile": {"document": text},
    }
    assert (await env.request("POST", "", 422, **body)).json()["detail"] == detail
    assert (await env.count(Publisher), await profile_rows(env)) == (0, 0)


@pytest.mark.scenario("publishers > Publisher profiles > Adapter of the profile not installed")
async def test_a_missing_adapter_is_named(env: Env) -> None:
    text = document(env, adapter_type="shop_api", adapter_config={})

    refused = await read(env, 422, document=text)

    assert refused["detail"] == {"code": "adapter_missing", "adapter_type": "shop_api"}
    assert await env.count(Publisher) == 0


async def test_several_publishers_may_use_one_profile(env: Env) -> None:
    await save(env, document(env))

    again = await read(env, document=document(env, version=2))
    assert again["same_profile"] == ["Example Music"]
    assert again["same_name"] == ["Example Music"]
    other = await save(env, document(env), name="Example Music 2")

    assert other["profile_ref"] == "example-music@1"
    assert await profile_rows(env) == 2
    await env.request("DELETE", f"/{other['id']}", 204)
    assert await profile_rows(env) == 1


async def test_either_a_document_or_an_address(env: Env) -> None:
    await env.request("POST", "/profiles/read", 422, other=1)
    await env.request("POST", "/profiles/read", 422, document="{}", url=env.website)
    refused = await read(env, 422, url="nonsense")
    assert refused["detail"] == "invalid_url"


@pytest.mark.scenario("publishers > Publisher profiles > Profile removed")
async def test_a_removed_profile_leaves_the_publisher(env: Env) -> None:
    url = await serve_profile(env, document(env, 2))
    publisher = await activated(env, await save(env, document(env), url))
    before = await env.read(publisher)

    after = (await env.request("DELETE", f"/{publisher['id']}/profile", 200)).json()

    assert after == before | {"profile_ref": None, "profile_url": None}
    assert after["active"] is True
    assert await profile_rows(env) == 0
    assert (await compare(env, publisher, 409))["detail"] == "no_profile"
    assert (await compare(env, publisher, 409, document=document(env, 2)))["detail"] == (
        "no_profile"
    )
    again = await env.request("DELETE", f"/{publisher['id']}/profile", 409)
    assert again.json()["detail"] == "no_profile"
    assert (await audits(env))[-1][0] == "profile_remove"


async def test_an_address_is_stored_but_neither_logged_nor_audited(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    url = await serve_profile(env, document(env)) + "?token=s3cr3t"
    caplog.set_level(logging.INFO)

    found = await read(env, url=url)
    publisher = await save(env, found["document"], found["url"])
    env.site.answers["/profile.json"] = Answer(body=document(env, 2), content_type="text/plain")
    await update(env, publisher, await compare(env, publisher))

    assert (await env.read(publisher))["profile_url"] == url
    assert "s3cr3t" not in caplog.text
    assert not [diff for _action, diff in await audits(env) if "s3cr3t" in diff]


# --- updating ---------------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Profile updates > Newer version at the address")
async def test_a_newer_version_at_the_address_is_shown_first(env: Env) -> None:
    url = await serve_profile(env, document(env))
    publisher = await save(env, document(env), url)
    await serve_profile(env, document(env, 2, rate_limit_per_min=10, country="DE"))

    comparison = await compare(env, publisher)

    assert (comparison["version"], comparison["current_version"]) == (2, 1)
    assert comparison["changes"] == [
        {"field": "country", "current": "CH", "new": "DE", "conflict": False, "take": True},
        {
            "field": "rate_limit_per_min",
            "current": 60,
            "new": 10,
            "conflict": False,
            "take": True,
        },
    ]
    assert await env.read(publisher) == publisher
    applied = await update(env, publisher, comparison)
    assert (applied["country"], applied["rate_limit_per_min"]) == ("DE", 10)
    assert (applied["profile_ref"], applied["profile_url"]) == ("example-music@2", url)
    action, diff = (await audits(env))[-1]
    assert action == "profile_update"
    assert json.loads(diff) == {
        "from": 1,
        "to": 2,
        "taken": ["country", "rate_limit_per_min"],
    }


@pytest.mark.scenario("publishers > Profile updates > Newer file")
async def test_a_newer_file_is_compared_in_the_same_way(env: Env) -> None:
    publisher = await save(env, document(env))

    assert (await compare(env, publisher, 409))["detail"] == "no_address"
    comparison = await compare(env, publisher, document=document(env, 2, country="DE"))

    assert fields(comparison) == ["country"]
    assert comparison["document"] == document(env, 2, country="DE")
    assert await env.read(publisher) == publisher


@pytest.mark.scenario("publishers > Profile updates > No newer version")
@pytest.mark.parametrize("at_address", [False, True])
async def test_nothing_to_apply_without_a_newer_version(env: Env, at_address: bool) -> None:
    publisher = await save(env, document(env, 3), f"{env.website}/profile.json")

    for text, detail in (
        (document(env, 3, country="DE"), {"code": "not_newer", "version": 3}),
        (document(env, 2, country="DE"), {"code": "not_newer", "version": 2}),
        (document(env, 4, id="other"), "other_profile"),
    ):
        if at_address:
            await serve_profile(env, text)
            refused = await compare(env, publisher, 409)
        else:
            refused = await compare(env, publisher, 409, document=text)
        assert refused == {"detail": detail}  # no token: nothing can be applied

    assert await env.read(publisher) == publisher


@pytest.mark.scenario("publishers > Profile updates > Local change kept")
async def test_a_local_selector_stays_unless_chosen(env: Env) -> None:
    def config(**selectors) -> dict:
        return env.config() | {"item": "li", "title": "h2"} | selectors

    def text(version: int, **selectors) -> str:
        return document(
            env, version, adapter_type="html_selectors", adapter_config=config(**selectors)
        )

    publisher = await save(env, text(1))
    await env.request("PATCH", f"/{publisher['id']}", 200, adapter_config=config(title="h3.mine"))

    comparison = await compare(env, publisher, document=text(2, title="h4", composer=".c"))

    assert comparison["changes"] == [
        {
            "field": "adapter_config.composer",
            "current": None,
            "new": ".c",
            "conflict": False,
            "take": True,
        },
        {
            "field": "adapter_config.title",
            "current": "h3.mine",
            "new": "h4",
            "conflict": True,
            "take": False,
        },
    ]
    applied = await update(env, publisher, comparison)
    assert applied["adapter_config"] == config(title="h3.mine", composer=".c")
    # The declined value now counts as a local change.
    later = await compare(env, publisher, document=text(3, title="h5", composer=".c"))
    assert [(c["field"], c["conflict"]) for c in later["changes"]] == [
        ("adapter_config.title", True)
    ]


@pytest.mark.scenario("publishers > Profile updates > Updated configuration")
async def test_a_new_search_url_needs_a_new_test(env: Env) -> None:
    publisher = await activated(env, await save(env, document(env)))
    changed = env.config(extra="&lang=en")

    comparison = await compare(env, publisher, document=document(env, 2, adapter_config=changed))
    applied = await update(env, publisher, comparison)

    assert applied["adapter_config"] == changed
    assert (applied["active"], applied["status"]) == (False, "inactive")
    assert (await env.activate(publisher, expect=409))["detail"] == "test_required"
    await env.tested(publisher)
    assert (await env.activate(publisher))["active"] is True


@pytest.mark.scenario("publishers > Profile updates > Only the rate limit updated")
async def test_a_new_rate_limit_keeps_the_publisher_active(env: Env) -> None:
    publisher = await activated(env, await save(env, document(env)))

    comparison = await compare(env, publisher, document=document(env, 2, rate_limit_per_min=5))
    applied = await update(env, publisher, comparison)

    assert (applied["active"], applied["rate_limit_per_min"]) == (True, 5)


@pytest.mark.scenario("publishers > Profile updates > Invalid choice")
async def test_an_invalid_choice_applies_nothing(env: Env) -> None:
    publisher = await activated(env, await save(env, document(env)))
    before = await env.read(publisher)
    other = env.other_host()
    text = document(env, 2, website=other, country="DE", rate_limit_per_min=5)
    comparison = await compare(env, publisher, document=text)

    refused = await update(
        env,
        publisher,
        comparison,
        ["country", "rate_limit_per_min", "adapter_config.search_url"],
        expect=422,
    )

    assert refused["detail"] == {
        "code": "invalid_config",
        "field": "search_url",
        "reason": "other_origin",
    }
    assert await env.read(publisher) == before
    unknown = await update(env, publisher, comparison, ["name"], expect=422)
    assert unknown["detail"] == "unknown_choice"
    # The same choice with the website applies.
    applied = await update(env, publisher, comparison)
    assert applied["website"] == other
    assert applied["terms_confirmed_at"] is None


@pytest.mark.scenario("publishers > Profile updates > Invalid choice")
async def test_a_taken_name_applies_nothing(env: Env) -> None:
    await env.add("Taken")
    publisher = await save(env, document(env))
    comparison = await compare(
        env, publisher, document=document(env, 2, name="Taken", country="DE")
    )

    refused = await update(env, publisher, comparison, expect=422)

    assert refused["detail"] == {
        "code": "invalid_config",
        "field": "name",
        "reason": "duplicate_name",
    }
    assert await env.read(publisher) == publisher


@pytest.mark.scenario("publishers > Profile updates > Changed while the update was open")
@pytest.mark.parametrize(
    "change", [{"rate_limit_per_min": 30}, {"country": "AT"}, {"name": "Renamed"}]
)
async def test_a_publisher_changed_meanwhile_is_compared_again(env: Env, change: dict) -> None:
    publisher = await save(env, document(env))
    comparison = await compare(env, publisher, document=document(env, 2, country="DE"))
    changed = (await env.request("PATCH", f"/{publisher['id']}", 200, **change)).json()

    refused = await update(env, publisher, comparison, expect=409)

    assert refused["detail"] == "changed"
    assert await env.read(publisher) == changed


async def test_another_document_than_compared_is_not_applied(env: Env) -> None:
    publisher = await save(env, document(env))
    comparison = await compare(env, publisher, document=document(env, 2, country="DE"))
    comparison["document"] = document(env, 2, country="AT")

    assert (await update(env, publisher, comparison, expect=409))["detail"] == "changed"
    assert await env.read(publisher) == publisher


async def test_an_update_without_a_taken_value_is_the_new_base(env: Env) -> None:
    publisher = await save(env, document(env))
    comparison = await compare(env, publisher, document=document(env, 2, country="DE"))

    applied = await update(env, publisher, comparison, [])

    assert applied == publisher | {"profile_ref": "example-music@2"}
    assert (await audits(env))[-1][0] == "profile_update"
    same = await compare(env, publisher, 409, document=document(env, 2))
    assert same["detail"] == {"code": "not_newer", "version": 2}
    assert (await compare(env, publisher, document=document(env, 3, country="DE")))["changes"] == []


async def test_a_newer_version_that_cannot_be_used_is_not_offered(env: Env) -> None:
    publisher = await save(env, document(env))
    text = document(env, 2, adapter_type="shop_api", adapter_config={})

    refused = await compare(env, publisher, 422, document=text)

    assert refused["detail"] == {"code": "adapter_missing", "adapter_type": "shop_api"}
    broken = await compare(env, publisher, 422, document=document(env, 2, adapter_config={}))
    assert broken["detail"]["field"] == "search_url"


async def test_two_updates_at_the_same_time(env: Env, settings: Settings) -> None:
    if settings.is_sqlite:
        pytest.skip("row locks: PostgreSQL only")
    publisher = await save(env, document(env))
    comparison = await compare(env, publisher, document=document(env, 2, country="DE"))

    # Both wait for the publisher's lock, then run one after the other.
    async with env.app.state.sessionmaker() as session, session.begin():
        await session.execute(select(Publisher).with_for_update())
        path = f"/api/v1/publishers/{publisher['id']}/profile/update"
        body = {key: comparison[key] for key in ("document", "token")} | {"take": ["country"]}
        updates = [
            asyncio.create_task(env.client.post(path, headers=env.admin.headers, json=body))
            for _ in range(2)
        ]
        await asyncio.sleep(0.5)
        assert not any(task.done() for task in updates)

    responses = await asyncio.gather(*updates)

    assert sorted(response.status_code for response in responses) == [200, 409]
    refused = next(r for r in responses if r.status_code == 409)
    assert refused.json()["detail"] == "changed"
    assert [action for action, _diff in await audits(env)].count("profile_update") == 1
