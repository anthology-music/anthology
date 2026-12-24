"""Source services against the fake service (spec: sources; external-source-services 3.1;
effective-quality-duplicate-checks 3.1)."""

import asyncio
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from anthology_fake_source.app import Settings as FakeSettings
from anthology_fake_source.app import create_app as fake_app
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from anthology.core.config import Settings
from anthology.db.types import utcnow
from anthology.library.models import AudioFile, QualityTier, Recording
from anthology.sources import api as sources_api
from anthology.sources import device
from anthology.sources import service as sources_service
from anthology.sources.models import SourceCredential, SourceService
from anthology.sources.service import SourceServices
from tests.library_helpers import album
from tests.users_helpers import create_user, login, setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

FAKE = "http://fake.test"
OTHER = "http://other.test"
OLD = "http://old.test"
CLOSED = "http://127.0.0.1:9"


class Pause:
    def __init__(self) -> None:
        self.reached, self.release = asyncio.Event(), asyncio.Event()


class Swappable(httpx.AsyncBaseTransport):
    """An in-process transport whose app can be replaced (a restarted service), slowed, cut
    off, made to fail a path or paused on its next request to a path (the service has then
    already answered)."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.delay = 0.0
        self.down = False
        self.failing: dict[str, tuple[int, dict]] = {}
        self.pauses: dict[str, Pause] = {}
        self.calls: list[str] = []

    def pause(self, call: str) -> Pause:
        self.pauses[call] = Pause()
        return self.pauses[call]

    def session_calls(self) -> list[str]:
        """The requests that change the service's session, in order."""
        return [c for c in self.calls if c.startswith(("POST /v1/log", "DELETE /v1/log"))]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(self.delay)
        if self.down:
            raise httpx.ConnectError("down", request=request)
        call = f"{request.method} {request.url.path}"
        self.calls.append(call)
        if call in self.failing:
            status, body = self.failing[call]
            response = httpx.Response(status, json=body)
        else:
            response = await httpx.ASGITransport(app=self.app).handle_async_request(request)
        if pause := self.pauses.pop(call, None):
            pause.reached.set()
            await pause.release.wait()
        return response


async def connect(
    app: FastAPI, settings: Settings, fakes: dict[str, FastAPI | None]
) -> tuple[SourceServices, dict[str, Swappable]]:
    """Source services for ``fakes`` (None: an unreachable URL), checked once."""
    transports = {url: Swappable(fake) for url, fake in fakes.items() if fake is not None}
    configured = settings.model_copy(update={"source_services": ",".join(fakes)})
    services = SourceServices(app.state.sessionmaker, configured, transports.get)
    app.state.sources = services
    await services.register()
    await services.check_all()
    return services, transports


def fake(**settings) -> FastAPI:
    return fake_app(FakeSettings(delay=0.01, **settings))


async def rows(app: FastAPI, token: str) -> list[dict]:
    async with ws_connect(app) as ws:
        await ws.hello(token)
        meta = await ws.subscribe("s", "sources.services")
        return await ws.rows("s", meta["data"]["total"])


@pytest.mark.scenario("sources > Source adapters > Adding a new source")
@pytest.mark.scenario("sources > Source status > Listener checks why Tidal is missing")
async def test_detection_and_status_for_every_user(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    services, _ = await connect(app, settings, {FAKE: fake(), OLD: fake(interface=2), CLOSED: None})

    seen = await rows(app, kid.access_token)

    assert [row["name"] for row in seen] == ["Fake", "Fake", CLOSED]
    available, old, closed = seen
    assert available["available"] is True and available["problem"] is None
    assert available["source"] == "fake" and available["short"] == "FK"
    assert available["qualities"] == ["best", "flac_hires", "flac_cd", "aac_256"]
    assert old["available"] is False and old["problem"] == "incompatible"
    assert closed["available"] is False and closed["problem"] == "unreachable"
    await services.stop()


@pytest.mark.scenario("sources > Credential protection > Client requests source settings")
@pytest.mark.scenario("sources > Source service login > Login entered")
@pytest.mark.scenario("sources > Source service login > Only the password changed")
@pytest.mark.scenario("sources > Source service login > Service restarted")
async def test_logins_are_encrypted_and_renewed(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    services, transports = await connect(app, settings, {FAKE: fake(login="anna:geheim")})
    async with app.state.sessionmaker() as session:
        row = await session.scalar(select(SourceService))
    path = f"/api/v1/sources/services/{row.id}/login"

    missing = row.problem
    shown = await client.get(path, headers=admin.headers)
    wrong = await client.put(
        path, headers=admin.headers, json={"fields": {"username": "anna", "password": "x"}}
    )
    right = await client.put(
        path, headers=admin.headers, json={"fields": {"username": "anna", "password": "geheim"}}
    )
    unknown = await client.put(path, headers=admin.headers, json={"fields": {"token": "x"}})
    kept_user = await client.put(
        path, headers=admin.headers, json={"fields": {"username": "", "password": "falsch"}}
    )
    relogin = await client.put(
        path, headers=admin.headers, json={"fields": {"username": "", "password": "geheim"}}
    )
    async with app.state.sessionmaker() as session:
        stored = await session.scalar(select(SourceCredential))
    # The service restarts and has forgotten its session: the core logs in again.
    transports[FAKE].app = fake(login="anna:geheim")
    again = await services.check(FAKE)

    assert missing == "login_missing"
    assert shown.json() == {
        "login_method": "fields",
        "fields": [
            {"name": "username", "label": "Benutzername", "secret": False},
            {"name": "password", "label": "Passwort", "secret": True},
        ],
        "stored": False,
        "stored_fields": [],
        "logged_in": False,
        "problem": "login_missing",
        "logout_pending": False,
    }
    assert wrong.json()["problem"] == "login_failed"
    assert right.json() == {
        **shown.json(),
        "stored": True,
        "stored_fields": ["password", "username"],
        "logged_in": True,
        "problem": None,
    }
    # A changed password alone: the stored user name stays.
    assert kept_user.json()["logged_in"] is False and kept_user.json()["stored_fields"] == [
        "password",
        "username",
    ]
    assert relogin.json()["logged_in"] is True
    assert unknown.status_code == 422
    assert b"geheim" not in stored.ciphertext and b"anna" not in stored.ciphertext
    assert again is True
    await services.stop()


@pytest.mark.scenario("sources > Device login > Login confirmed")
@pytest.mark.scenario("sources > Device login > Settings closed during the login")
@pytest.mark.scenario("sources > Device login session > Service restarted")
@pytest.mark.scenario("sources > Source service logout > Logged out")
async def test_device_login_until_logout(
    app: FastAPI, client: AsyncClient, settings: Settings, tmp_path: Path
) -> None:
    admin = await setup_admin(client)
    options = {"device_login": True, "session_file": tmp_path / "session"}
    services, transports = await connect(app, settings, {FAKE: fake(**options)})
    service = httpx.AsyncClient(transport=transports[FAKE], base_url=FAKE)
    (before,) = await rows(app, admin.access_token)
    path = f"/api/v1/sources/services/{before['id']}/login"

    shown = await client.get(path, headers=admin.headers)
    by_fields = await client.put(path, headers=admin.headers, json={"fields": {"username": "a"}})
    started = await client.post(f"{path}/device", headers=admin.headers)
    second_admin = await client.post(f"{path}/device", headers=admin.headers)
    await service.post("/test/device-login", json={"outcome": "done"})
    done = await client.get(f"{path}/device", headers=admin.headers)
    (after,) = await rows(app, admin.access_token)
    # A restarted service still has its session.
    transports[FAKE].app = fake(**options)
    restarted = await services.check(FAKE)
    await service.post("/test/revoke-session")
    revoked = await services.check(FAKE)
    (missing,) = await rows(app, admin.access_token)
    # Confirmed while nobody looks: the regular check finds the session.
    await client.post(f"{path}/device", headers=admin.headers)
    await service.post("/test/device-login", json={"outcome": "done"})
    unattended = await services.check(FAKE)
    logout = await client.delete(path, headers=admin.headers)
    (out,) = await rows(app, admin.access_token)

    assert before["login_required"] is True and before["login_method"] == "device"
    assert before["available"] is False and before["problem"] == "login_missing"
    assert shown.json()["login_method"] == "device" and shown.json()["fields"] == []
    assert by_fields.status_code == 422
    pending = started.json()
    assert pending["state"] == "pending" and pending["interval"] == 2
    assert pending["verification_url"] == "https://fake.example/link/FAKE-1"
    assert second_admin.json() == pending
    assert done.json() == {
        "state": "done",
        "verification_url": None,
        "user_code": None,
        "expires_at": None,
        "interval": None,
        "message": None,
    }
    assert after["available"] is True and after["logged_in"] is True
    assert restarted is True and revoked is False
    assert missing["problem"] == "login_missing"
    assert unattended is True
    assert logout.json() == {"session": "ended"}
    assert out["available"] is False and out["logged_in"] is False
    async with app.state.sessionmaker() as session:
        assert await session.scalar(select(SourceCredential)) is None
    await service.aclose()
    await services.stop()


@pytest.mark.scenario("sources > Device login > Not an admin")
async def test_device_login_ends_and_roles(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "edda", role="editor")
    editor = await login(client, "edda")
    services, transports = await connect(
        app, settings, {FAKE: fake(device_login=True), OTHER: fake(login="anna:geheim")}
    )
    service = httpx.AsyncClient(transport=transports[FAKE], base_url=FAKE)
    device, fields = await rows(app, admin.access_token)
    path = f"/api/v1/sources/services/{device['id']}/login/device"

    refused = [
        (await client.request(method, path, headers=editor.headers)).status_code
        for method in ("POST", "GET", "DELETE")
    ]
    states = []
    for outcome in ("expired", "denied"):
        await client.post(path, headers=admin.headers)
        await service.post("/test/device-login", json={"outcome": outcome})
        states.append((await client.get(path, headers=admin.headers)).json()["state"])
    await client.post(path, headers=admin.headers)
    cancelled = await client.delete(path, headers=admin.headers)
    none = await client.get(path, headers=admin.headers)
    other = await client.post(
        f"/api/v1/sources/services/{fields['id']}/login/device", headers=admin.headers
    )

    assert refused == [403, 403, 403]
    assert states == ["expired", "denied"]
    assert cancelled.status_code == 204 and none.json()["state"] == "none"
    assert other.status_code == 422 and other.json()["detail"] == "no_device_login"
    await service.aclose()
    await services.stop()


@pytest.mark.scenario("sources > Device login > Login cancelled")
async def test_a_cancelled_login_link_is_dead_for_every_admin(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "berta", role="admin")
    second = await login(client, "berta")
    services, transports = await connect(app, settings, {FAKE: fake(device_login=True)})
    (row,) = await rows(app, admin.access_token)
    path = f"/api/v1/sources/services/{row['id']}/login/device"

    first = await client.post(path, headers=admin.headers)
    await client.delete(path, headers=admin.headers)
    async with httpx.AsyncClient(transport=transports[FAKE], base_url=FAKE) as service:
        confirmed = await service.post("/test/device-login", json={"outcome": "done"})
    await services.check(FAKE)
    after_cancel = await state(app)
    seen = [(await client.get(path, headers=a.headers)).json() for a in (admin, second)]
    again = await client.post(path, headers=second.headers)
    await confirm(transports[FAKE])
    done = await client.get(path, headers=admin.headers)

    assert confirmed.status_code == 409  # nothing is left to confirm
    assert after_cancel.available is False and after_cancel.problem == "login_missing"
    assert [(answer["state"], answer["verification_url"]) for answer in seen] == [
        ("none", None)
    ] * 2
    assert again.json()["state"] == "pending"
    assert again.json()["verification_url"] != first.json()["verification_url"]
    assert done.json()["state"] == "done" and (await state(app)).available is True
    await services.stop()


@pytest.mark.scenario("sources > Credential protection > Device login completed")
async def test_a_completed_login_answers_with_its_state_only(
    app: FastAPI, client: AsyncClient, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, "device")
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        from_service = (await service.get("/v1/login/device")).json()
    from_api = (await client.get(f"{path}/device", headers=admin.headers)).json()
    # A service that breaks the contract: what it says too much goes no further.
    transport.failing["GET /v1/login/device"] = (
        200,
        {**from_service, "access_token": "geheim-1", "device_code": "geheim-2"},
    )
    talkative = (await client.get(f"{path}/device", headers=admin.headers)).json()
    row = await state(app)
    kept = [str(getattr(row, column.key)) for column in SourceService.__table__.columns]

    only_state = {
        "state": "done",
        "verification_url": None,
        "user_code": None,
        "expires_at": None,
        "interval": None,
        "message": None,
    }
    assert from_service == from_api == talkative == only_state
    assert await stored(app) is None
    assert "geheim" not in caplog.text and "geheim" not in " ".join(kept)
    await services.stop()


@pytest.mark.scenario("sources > Device login session > Session revoked")
async def test_a_revoked_session_takes_the_source_out(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin, services, transport, row_id, _path = await logged_in(app, client, settings, "device")
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        await service.post("/test/revoke-session")
    await services.check(FAKE)

    search = await client.post(
        "/api/v1/sources/search", headers=admin.headers, json={"query": "polar"}
    )
    link = await client.post(
        "/api/v1/sources/resolve",
        headers=admin.headers,
        json={"url": "https://fake.example/album/1"},
    )
    order = await client.post(
        "/api/v1/sources/orders",
        headers=admin.headers,
        json={"service": str(row_id), "ref": "album:1", "tracks": ["track:101"]},
    )
    (shown,) = await rows(app, kid.access_token)

    assert search.json() == []
    assert link.status_code == 422 and link.json()["detail"] == "no_source_for_link"
    assert order.status_code == 409
    assert shown["available"] is False and shown["problem"] == "login_missing"
    await services.stop()


@pytest.mark.scenario("sources > Optional source services > Tidal service not installed")
@pytest.mark.scenario("sources > Optional source services > Tidal service added later")
async def test_a_service_appears_with_the_configuration_alone(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    tidal = fake(id="streamrip", name="Tidal")

    async def start(fakes: dict[str, FastAPI]) -> tuple[list[str], list[int]]:
        """The sources after a start with ``fakes``, and the results each finds."""
        services, _ = await connect(app, settings, fakes)
        shown = [row["name"] for row in await rows(app, admin.access_token) if row["available"]]
        found = await client.post(
            "/api/v1/sources/search", headers=admin.headers, json={"query": "polar"}
        )
        await services.stop()
        return shown, [len(answer["results"]) for answer in found.json()]

    without = await start({FAKE: fake()})
    added = await start({FAKE: fake(), OTHER: tidal})
    removed = await start({FAKE: fake()})

    assert without == removed == (["Fake"], [4])
    assert added == (["Fake", "Tidal"], [4, 4])


@pytest.mark.parametrize(
    ("answer", "state"),
    [
        ({"state": "pending", "verification_url": "https://link.example/A"}, "pending"),
        ({"state": "pending", "verification_url": "http://link.example/A"}, "failed"),
        ({"state": "pending", "verification_url": "javascript:alert(1)"}, "failed"),
        ({"state": "pending", "verification_url": "https://"}, "failed"),
        ({"state": "pending", "verification_url": "https://[broken"}, "failed"),
        ({"state": "pending"}, "failed"),
        ({"state": "surprise"}, "failed"),
        ({"state": "done", "access_token": "geheim", "device_code": "geheim"}, "done"),
    ],
)
@pytest.mark.scenario("sources > Device login > Unsafe link")
def test_device_answers_are_checked(answer: dict, state: str) -> None:
    out = device.read_answer(answer)

    assert out.state == state
    assert (out.verification_url is not None) == (state == "pending")
    assert "geheim" not in out.model_dump_json()


def minimal_service(login: dict, *, logged_in: bool) -> FastAPI:
    """A service without logout, with the given ``login`` in its info."""
    service = FastAPI()
    service.state.logins = 0

    @service.get("/v1/info")
    async def info() -> dict:
        return {"id": "minimal", "name": "Minimal", "interface": 1, "login": login}

    @service.get("/v1/health")
    async def health() -> dict:
        return {"ok": True, "logged_in": logged_in}

    @service.post("/v1/login")
    async def log_in() -> dict:
        service.state.logins += 1
        return {"logged_in": True}

    return service


@pytest.mark.scenario("sources > Device login > Unknown login method")
async def test_unknown_login_method(app: FastAPI, client: AsyncClient, settings: Settings) -> None:
    admin = await setup_admin(client)
    unknown = minimal_service({"method": "carrier-pigeon"}, logged_in=False)
    services, _ = await connect(app, settings, {FAKE: unknown})

    (row,) = await rows(app, admin.access_token)

    assert row["login_required"] is True and row["login_method"] == "carrier-pigeon"
    assert row["problem"] == "login_missing" and unknown.state.logins == 0
    await services.stop()


@pytest.mark.scenario("sources > Source service logout > Logged out")
@pytest.mark.scenario("sources > Source service logout > Service unreachable")
async def test_logout_of_field_logins(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    fields = [{"name": "token", "label": "Token", "secret": True}]
    services, transports = await connect(
        app,
        settings,
        {
            FAKE: fake(login="anna:geheim"),
            OTHER: minimal_service({"fields": fields}, logged_in=True),
        },
    )
    supported, unsupported = await rows(app, admin.access_token)
    path = f"/api/v1/sources/services/{supported['id']}/login"
    values = {"fields": {"username": "anna", "password": "geheim"}}

    await client.put(path, headers=admin.headers, json=values)
    ended = await client.delete(path, headers=admin.headers)
    after = await client.get(path, headers=admin.headers)
    without = await client.delete(
        f"/api/v1/sources/services/{unsupported['id']}/login", headers=admin.headers
    )
    await client.put(path, headers=admin.headers, json=values)

    transports[FAKE].down = True
    unreachable = await client.delete(path, headers=admin.headers)
    async with app.state.sessionmaker() as session:
        stored = await session.scalar(select(SourceCredential))

    assert ended.json() == {"session": "ended"}
    assert after.json()["stored"] is False and after.json()["logged_in"] is False
    assert without.json() == {"session": "may_exist"}
    assert unreachable.json() == {"session": "pending"}
    assert stored is None
    await services.stop()


@pytest.mark.scenario("sources > Device login > Second admin")
@pytest.mark.scenario("sources > Device login > Unknown login method")
async def test_device_login_is_refused_where_it_cannot_work(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "boss", role="admin")
    boss = await login(client, "boss")
    fields = [{"name": "token", "label": "Token", "secret": True}]
    listing = minimal_service({"method": "device", "fields": fields}, logged_in=False)
    unknown = minimal_service({"method": "carrier-pigeon", "fields": fields}, logged_in=False)
    services, transports = await connect(
        app,
        settings,
        {FAKE: fake(device_login=True), OTHER: listing, OLD: unknown},
    )
    device, lists, other = await rows(app, admin.access_token)

    def path(row: dict) -> str:
        return f"/api/v1/sources/services/{row['id']}/login"

    values = {"fields": {"token": "x"}}
    by_fields = [
        await client.put(path(row), headers=admin.headers, json=values) for row in (lists, other)
    ]
    first = await client.post(f"{path(device)}/device", headers=admin.headers)
    second = await client.post(f"{path(device)}/device", headers=boss.headers)
    transports[FAKE].down = True
    unreachable = [
        await client.request(method, f"{path(device)}/device", headers=admin.headers)
        for method in ("POST", "GET", "DELETE")
    ]
    transports[FAKE].down = False
    transports[FAKE].app = fake(device_login=True, interface=2)
    await services.check(FAKE)
    incompatible = [
        await client.request(method, f"{path(device)}/device", headers=admin.headers)
        for method in ("POST", "GET", "DELETE")
    ]
    incompatible.append(await client.put(path(device), headers=admin.headers, json=values))

    assert [(r.status_code, r.json()["detail"]) for r in by_fields] == [(422, "no_field_login")] * 2
    assert listing.state.logins == 0 and unknown.state.logins == 0
    assert first.json() == second.json() and first.json()["state"] == "pending"
    assert [(r.status_code, r.json()["detail"]) for r in unreachable] == [(502, "unreachable")] * 3
    assert [(r.status_code, r.json()["detail"]) for r in incompatible] == [
        (409, "incompatible")
    ] * 4
    await services.stop()


ANNA = {"fields": {"username": "anna", "password": "geheim"}}


async def logged_in(
    app: FastAPI, client: AsyncClient, settings: Settings, method: str, **service
) -> tuple:
    """A logged-in fake service of ``method``: admin, services, transport, row id, login path."""
    admin = await setup_admin(client)
    options = {"device_login": True} if method == "device" else {"login": "anna:geheim"}
    services, transports = await connect(app, settings, {FAKE: fake(**options, **service)})
    (row,) = await rows(app, admin.access_token)
    path = f"/api/v1/sources/services/{row['id']}/login"
    if method == "device":
        await client.post(f"{path}/device", headers=admin.headers)
        await confirm(transports[FAKE])
        await services.check(FAKE)
    else:
        await client.put(path, headers=admin.headers, json=ANNA)
    assert (await state(app)).available is True
    transports[FAKE].calls.clear()
    return admin, services, transports[FAKE], uuid.UUID(row["id"]), path


async def confirm(transport: Swappable) -> None:
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        await service.post("/test/device-login", json={"outcome": "done"})


async def session_storage(transport: Swappable, *, writable: bool) -> None:
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        await service.post("/test/session-storage", json={"writable": writable})


async def session_of(transport: Swappable) -> bool:
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        return (await service.get("/v1/health")).json()["logged_in"]


async def state(app: FastAPI) -> SourceService:
    async with app.state.sessionmaker() as session:
        return await session.scalar(select(SourceService).order_by(SourceService.position))


async def stored(app: FastAPI) -> SourceCredential | None:
    async with app.state.sessionmaker() as session:
        return await session.scalar(select(SourceCredential))


async def missed_logout(client: AsyncClient, admin, transport: Swappable, path: str) -> dict:
    """Log out while the service cannot be reached; it keeps its session."""
    transport.down = True
    answer = await client.delete(path, headers=admin.headers)
    transport.down = False
    transport.calls.clear()
    return answer.json()


@pytest.mark.parametrize("method", ["fields", "device"])
@pytest.mark.scenario("sources > Source service logout > Service back after a logout")
async def test_a_missed_logout_is_repeated(
    app: FastAPI, client: AsyncClient, settings: Settings, method: str
) -> None:
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, method)

    transport.down = True
    answer = await client.delete(path, headers=admin.headers)
    while_down = await client.get(path, headers=admin.headers)
    unreachable = await state(app)
    transport.down = False
    transport.calls.clear()
    back = await services.check(FAKE)
    after = await client.get(path, headers=admin.headers)

    assert answer.json() == {"session": "pending"}
    assert while_down.json()["logout_pending"] is True
    assert unreachable.available is False and unreachable.problem == "unreachable"
    assert back is False and transport.session_calls() == ["POST /v1/logout"]
    assert after.json()["logout_pending"] is False and after.json()["logged_in"] is False
    assert after.json()["problem"] == "login_missing"
    assert await session_of(transport) is False and await stored(app) is None
    await services.stop()


@pytest.mark.parametrize("method", ["fields", "device"])
@pytest.mark.scenario("sources > Source service logout > New login while a logout is outstanding")
async def test_a_new_login_ends_the_old_session_first(
    app: FastAPI, client: AsyncClient, settings: Settings, method: str
) -> None:
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, method)
    await missed_logout(client, admin, transport, path)

    if method == "device":
        await client.post(f"{path}/device", headers=admin.headers)
        await confirm(transport)
        await client.get(f"{path}/device", headers=admin.headers)
        expected = ["POST /v1/logout", "POST /v1/login/device"]
    else:
        await client.put(path, headers=admin.headers, json=ANNA)
        expected = ["POST /v1/logout", "POST /v1/login"]
    row = await state(app)

    assert transport.session_calls()[:2] == expected
    assert "POST /v1/logout" not in transport.session_calls()[1:]
    assert row.available is True and row.logout_pending is False
    assert (await stored(app) is not None) == (method == "fields")
    await services.stop()


@pytest.mark.parametrize("method", ["fields", "device"])
@pytest.mark.scenario("sources > Source service logout > Old session cannot be ended")
async def test_a_login_is_refused_while_the_old_session_cannot_be_ended(
    app: FastAPI, client: AsyncClient, settings: Settings, method: str
) -> None:
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, method)
    transport.failing["POST /v1/logout"] = (502, {"error": "upstream_failed", "message": "no"})

    logout = await client.delete(path, headers=admin.headers)
    if method == "device":
        refused = await client.post(f"{path}/device", headers=admin.headers)
    else:
        refused = await client.put(path, headers=admin.headers, json=ANNA)
    await services.check(FAKE)
    marked = await state(app)

    assert logout.json() == {"session": "pending"}
    assert refused.status_code == 502 and refused.json()["detail"] == "upstream_failed"
    assert marked.logout_pending is True and marked.available is False
    assert marked.problem == "login_missing" and marked.logged_in is None
    assert await stored(app) is None
    assert not [c for c in transport.session_calls() if c.startswith("POST /v1/login")]

    # The session is gone by itself; a device service must also drop its pending login.
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        await service.post("/test/revoke-session")
    if method == "device":
        transport.failing["DELETE /v1/login/device"] = (502, {"error": "upstream_failed"})
        await services.check(FAKE)
        assert (await state(app)).logout_pending is True
        del transport.failing["DELETE /v1/login/device"]
    await services.check(FAKE)

    assert (await state(app)).logout_pending is False
    await services.stop()


@pytest.mark.parametrize("method", ["fields", "device"])
@pytest.mark.scenario("sources > Source service logout > Session cannot be deleted")
async def test_a_session_that_cannot_be_deleted(
    app: FastAPI, client: AsyncClient, settings: Settings, tmp_path: Path, method: str
) -> None:
    kept = {"session_file": tmp_path / "session"} if method == "device" else {}
    admin, services, transport, _row_id, path = await logged_in(
        app, client, settings, method, **kept
    )
    await session_storage(transport, writable=False)

    answer = await client.delete(path, headers=admin.headers)
    assert answer.json() == {"session": "pending"}
    assert await session_of(transport) is False

    if method == "device":  # the restarted service loads the session that is left
        transport.app = fake(device_login=True, **kept)
        await session_storage(transport, writable=False)
        assert await session_of(transport) is True
    for _check in range(2):
        transport.calls.clear()
        assert await services.check(FAKE) is False
        marked = await state(app)
        assert transport.session_calls() == ["POST /v1/logout"]
        assert marked.logout_pending is True and marked.available is False
        assert marked.problem == "login_missing"
    assert await session_of(transport) is False

    if method == "device":
        refused = await client.post(f"{path}/device", headers=admin.headers)
    else:
        refused = await client.put(path, headers=admin.headers, json=ANNA)
    shown = await client.get(path, headers=admin.headers)
    assert refused.status_code == 502 and refused.json()["detail"] == "logout_incomplete"
    assert shown.json()["logout_pending"] is True and await stored(app) is None

    await session_storage(transport, writable=True)
    transport.calls.clear()
    await services.check(FAKE)

    assert transport.session_calls() == ["POST /v1/logout"]
    assert (await state(app)).logout_pending is False
    if method == "device":
        assert not kept["session_file"].exists()
    await services.stop()


@pytest.mark.parametrize(
    ("status", "keeps_session", "session"),
    [
        (404, True, "may_exist"),
        (405, True, "may_exist"),
        (404, False, "ended"),
        (200, False, "ended"),
    ],
)
@pytest.mark.scenario("sources > Source service logout > Service without logout")
async def test_logout_answers(
    app: FastAPI,
    client: AsyncClient,
    settings: Settings,
    status: int,
    keeps_session: bool,
    session: str,
) -> None:
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, "fields")
    transport.failing["POST /v1/logout"] = (status, {"detail": "whatever"})
    if not keeps_session:
        async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
            await service.post("/test/revoke-session")

    answer = await client.delete(path, headers=admin.headers)

    assert answer.json() == {"session": session}
    assert (await state(app)).logout_pending is False and await stored(app) is None
    await services.stop()


@pytest.mark.scenario("sources > Source service logout > Logout by others")
async def test_logout_of_an_incompatible_service(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, "fields")
    await create_user(client, admin, "edda", role="editor")
    editor = await login(client, "edda")
    current = transport.app
    transport.app = fake(login="anna:geheim", interface=2)
    await services.check(FAKE)
    transport.calls.clear()

    refused = await client.delete(path, headers=editor.headers)
    answer = await client.delete(path, headers=admin.headers)
    old = await state(app)
    calls = list(transport.calls)
    transport.app = current
    await services.check(FAKE)

    assert refused.status_code == 403 and answer.json() == {"session": "pending"}
    assert old.logout_pending is True and old.problem == "incompatible"
    assert calls == ["GET /v1/info"] and await stored(app) is None
    assert (await state(app)).logout_pending is False
    assert await session_of(transport) is False
    await services.stop()


def other_process(app: FastAPI, services: SourceServices, transport: Swappable) -> SourceServices:
    """A second server process on the same database."""
    configured = app.state.settings.model_copy(update={"source_services": FAKE})
    second = SourceServices(app.state.sessionmaker, configured, {FAKE: transport}.get)
    second.credentials = services.credentials
    return second


@pytest.mark.scenario("sources > Source service logout > Check running during the logout")
async def test_a_check_during_a_logout(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    _admin, services, transport, row_id, _path = await logged_in(app, client, settings, "fields")
    second = other_process(app, services, transport)

    pause = transport.pause("POST /v1/logout")
    logout = asyncio.create_task(services.forget_login(row_id))
    await pause.reached.wait()
    during = await second.check(FAKE)
    pause.release.set()

    assert during is False and await logout == "ended"
    assert transport.session_calls() == ["POST /v1/logout"]
    assert (await state(app)).problem == "login_missing"
    await second.stop()
    await services.stop()


@pytest.mark.scenario("sources > Source service logout > Check running during the logout")
async def test_a_check_overtaken_by_a_logout_is_repeated(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    _admin, services, transport, row_id, _path = await logged_in(app, client, settings, "fields")
    second = other_process(app, services, transport)

    pause = transport.pause("GET /v1/health")  # answered "logged in", not yet received
    check = asyncio.create_task(second.check(FAKE))
    await pause.reached.wait()
    await services.forget_login(row_id)
    pause.release.set()

    assert await check is False
    row = await state(app)
    assert row.available is False and row.logged_in is False
    await second.stop()
    await services.stop()


async def test_a_new_login_waits_for_a_repeated_logout(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin, services, transport, row_id, path = await logged_in(app, client, settings, "fields")
    second = other_process(app, services, transport)
    await missed_logout(client, admin, transport, path)

    pause = transport.pause("POST /v1/logout")
    check = asyncio.create_task(second.check(FAKE))
    await pause.reached.wait()
    entered = asyncio.create_task(services.save_login(row_id, ANNA["fields"]))
    await asyncio.sleep(0.2)
    waiting = transport.session_calls()
    pause.release.set()
    await entered
    await check

    assert waiting == ["POST /v1/logout"]
    assert transport.session_calls() == ["POST /v1/logout", "POST /v1/login"]
    assert (await state(app)).available is True and await stored(app) is not None
    await second.stop()
    await services.stop()


async def test_two_admins_start_after_a_missed_logout(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin, services, transport, row_id, path = await logged_in(app, client, settings, "device")
    second = other_process(app, services, transport)
    await missed_logout(client, admin, transport, path)

    pause = transport.pause("POST /v1/logout")
    first = asyncio.create_task(services.start_device_login(row_id))
    await pause.reached.wait()
    other = asyncio.create_task(second.start_device_login(row_id))
    await asyncio.sleep(0.2)
    pause.release.set()
    one, two = await first, await other

    assert one == two and one.state == "pending"
    assert transport.session_calls().count("POST /v1/logout") == 1
    assert transport.session_calls()[0] == "POST /v1/logout"
    await second.stop()
    await services.stop()


@pytest.mark.scenario("sources > Source service logout > Check running during the logout")
async def test_a_repeated_login_overtaken_by_a_logout(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    _admin, services, transport, row_id, _path = await logged_in(app, client, settings, "fields")
    second = other_process(app, services, transport)
    transport.app = fake(login="anna:geheim")  # restarted: the check logs in again

    pause = transport.pause("POST /v1/login")
    check = asyncio.create_task(second.check(FAKE))
    await pause.reached.wait()
    logout = asyncio.create_task(services.forget_login(row_id))
    await asyncio.sleep(0.2)
    pause.release.set()

    assert await logout == "ended"
    assert await check is False
    assert transport.session_calls() == ["POST /v1/login", "POST /v1/logout"]
    assert await session_of(transport) is False and await stored(app) is None
    assert (await state(app)).available is False
    await second.stop()
    await services.stop()


async def test_a_taken_lease(
    app: FastAPI, client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, services, transport, _row_id, path = await logged_in(app, client, settings, "fields")
    monkeypatch.setattr(sources_service, "LEASE_WAIT", 0.1)

    async def lease(until: datetime) -> None:
        async with app.state.sessionmaker() as session, session.begin():
            await session.execute(update(SourceService).values(session_lease_until=until))

    await lease(utcnow() + timedelta(seconds=20))
    busy = await client.put(path, headers=admin.headers, json=ANNA)
    logout = await client.delete(path, headers=admin.headers)
    held = transport.session_calls()
    # The holder is gone: its lease runs out, and the next check logs out.
    await lease(utcnow() - timedelta(seconds=1))
    await services.check(FAKE)

    assert busy.status_code == 409 and busy.json()["detail"] == "busy"
    assert logout.json() == {"session": "pending"} and held == []
    assert transport.session_calls() == ["POST /v1/logout"]
    assert (await state(app)).logout_pending is False
    await services.stop()


async def test_search_across_services(
    app: FastAPI, client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    services, transports = await connect(app, settings, {FAKE: fake(), OTHER: fake()})
    async with app.state.sessionmaker() as session:
        first, second = await session.scalars(
            select(SourceService).order_by(SourceService.position)
        )
    monkeypatch.setattr(sources_api, "SEARCH_TIMEOUT", 0.2)

    both = await client.post(
        "/api/v1/sources/search", headers=admin.headers, json={"query": "polar"}
    )
    transports[OTHER].delay = 1.0
    one_slow = await client.post(
        "/api/v1/sources/search", headers=admin.headers, json={"query": "polar"}
    )
    only_first = await client.post(
        "/api/v1/sources/search",
        headers=admin.headers,
        json={"query": "polar", "service": str(first.id), "kinds": ["album"]},
    )
    forbidden = await client.post(
        "/api/v1/sources/search", headers=kid.headers, json={"query": "polar"}
    )

    assert [answer["service"] for answer in both.json()] == [str(first.id), str(second.id)]
    assert both.json()[0]["results"][0]["title"] == "Polarnacht"
    assert one_slow.json()[1] == {
        "service": str(second.id),
        "results": [],
        "next_page": None,
        "error": "timeout",
    }
    assert len(one_slow.json()[0]["results"]) == 4
    assert [result["kind"] for result in only_first.json()[0]["results"]] == ["album"]
    assert forbidden.status_code == 403
    await services.stop()


def statuses(answer: dict) -> list[tuple]:
    return [
        (track["title"], track["status"], track["existing_quality"]) for track in answer["tracks"]
    ]


@pytest.mark.scenario("sources > Search and links > Pasting a link")
@pytest.mark.scenario("sources > Search and links > Link of no available source")
async def test_links_show_the_duplicate_status(
    app: FastAPI, client: AsyncClient, settings: Settings
) -> None:
    admin = await setup_admin(client)
    async with app.state.sessionmaker() as session, session.begin():
        _release, tracks = await album(session, "Nordlicht", "Polarnacht", ["Eisfeld", "Treibeis"])
        # Eisfeld by ISRC (as FLAC: present), Treibeis by name (as lossy: a better offer).
        await session.execute(
            update(Recording)
            .where(Recording.id == tracks[0].recording_id)
            .values(isrc="DEA012400001", duration_ms=1_000)
        )
        await session.execute(
            update(Recording)
            .where(Recording.id == tracks[1].recording_id)
            .values(duration_ms=9_500)
        )
        await session.execute(
            update(AudioFile)
            .where(AudioFile.recording_id == tracks[1].recording_id)
            .values(declared_quality=QualityTier.LOSSY_HIGH)
        )
    services, _ = await connect(app, settings, {FAKE: fake()})
    async with app.state.sessionmaker() as session:
        row = await session.scalar(select(SourceService))

    by_link = await client.post(
        "/api/v1/sources/resolve",
        headers=admin.headers,
        json={"url": "https://fake.example/album/1"},
    )
    by_ref = await client.post(
        "/api/v1/sources/resolve",
        headers=admin.headers,
        json={"service": str(row.id), "ref": "track:103"},
    )
    foreign = await client.post(
        "/api/v1/sources/resolve", headers=admin.headers, json={"url": "https://elsewhere/1"}
    )

    assert by_link.status_code == 200 and by_link.json()["item"]["title"] == "Polarnacht"
    assert statuses(by_link.json()) == [
        ("Eisfeld", "present", "cd_lossless"),
        ("Treibeis", "better", "lossy_high"),
        ("Driftlinie", "new", None),
    ]
    assert by_link.json()["tracks"][0]["recording_id"] == str(tracks[0].recording_id)
    assert statuses(by_ref.json()) == [("Driftlinie", "new", None)]
    assert foreign.status_code == 422 and foreign.json()["detail"] == "no_source_for_link"
    await services.stop()
