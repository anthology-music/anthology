"""The API of the apps (spec: client-apps): who may ask, what a build that is no release says,
signed downloads and the answer to the app's updater."""

from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from httpx import AsyncClient

from anthology import __version__
from anthology.client_apps import api as apps_api
from anthology.client_apps.service import ReleaseSource
from anthology.core.config import Settings
from tests.client_apps_helpers import FakeRelease, apps_app, client_for, name, settle
from tests.users_helpers import Account, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")

VERSION = "0.2.0"
ORIGIN = "https://music.example.org:8443"


@pytest.fixture
def fake() -> FakeRelease:
    return FakeRelease(VERSION)


@pytest.fixture
async def server(
    settings: Settings, tmp_path: Path, fake: FakeRelease
) -> AsyncIterator[tuple[AsyncClient, Account, Path]]:
    async with apps_app(settings, tmp_path, fake) as app, client_for(app) as client:
        yield client, await setup_admin(client), tmp_path / "data/apps"


async def update(client: AsyncClient, admin: Account, package: str, version: str, origin=ORIGIN):
    return await client.get(
        f"/api/v1/apps/update/{package}",
        params={"version": version, "origin": origin},
        headers=admin.headers,
    )


@pytest.mark.scenario("client-apps > Getting the apps from the server > Not signed in")
async def test_without_a_sign_in_nothing_is_answered(server, fake: FakeRelease) -> None:
    client, _admin, manual = server
    fake.write(manual)
    params = {"version": "0.1.0", "origin": ORIGIN}

    answers = [
        await client.get("/api/v1/apps"),
        await client.post("/api/v1/apps/linux-deb/fetch"),
        await client.get("/api/v1/apps/update/windows-nsis", params=params),
        await client.get("/api/v1/apps/authority"),
    ]
    downloads = [
        await client.get("/api/v1/media/apps/linux-deb"),
        await client.get("/api/v1/media/authority"),
    ]

    assert [answer.status_code for answer in answers] == [401] * 4
    assert [answer.status_code for answer in downloads] == [403] * 2
    assert fake.requests == []


async def test_the_answer_of_a_release(server, fake: FakeRelease) -> None:
    client, admin, _manual = server

    answer = (await client.get("/api/v1/apps", headers=admin.headers)).json()

    assert (answer["version"], answer["reason"]) == (VERSION, None)
    assert answer["releases_url"] == "https://github.com/anthology-music/anthology/releases"
    assert [(p["id"], p["purposes"]) for p in answer["packages"]] == [
        ("linux-deb", ["install"]),
        ("linux-rpm", ["install"]),
        ("windows-nsis", ["install", "update"]),
        ("macos-dmg", ["install"]),
        ("macos-update", ["update"]),
        ("android-apk", ["install", "update"]),
    ]
    assert answer["packages"][0] == {
        "id": "linux-deb",
        "purposes": ["install"],
        "state": "not_fetched",
        "reason": None,
        "job_id": None,
        "name": None,
        "size": None,
        "url": None,
        "retry_at": None,
        "can_fetch": True,
    }
    assert fake.requests == []


@pytest.mark.parametrize(
    ("build", "version", "release"),
    [
        ("v0.2.0", "0.2.0", True),
        ("v0.2.0-rc.1", "0.2.0-rc.1", True),
        ("edge", __version__, False),
        ("", __version__, False),
        ("0.2.0", __version__, False),
    ],
)
async def test_health_says_which_release_runs(
    settings: Settings, build: str, version: str, release: bool
) -> None:
    async with (
        apps_app(
            settings, Path(settings.data_dir), FakeRelease("0.2.0"), build_version=build
        ) as app,
        client_for(app) as client,
    ):
        health = await client.get("/api/v1/health")

    assert health.json() == {
        "status": "ok",
        "version": version,
        "release": release,
        "features": ["offline", "offline-player"],
    }


async def test_a_candidate_is_fetched_from_its_release(settings: Settings, tmp_path: Path) -> None:
    fake = FakeRelease("0.2.0-rc.1")
    async with apps_app(settings, tmp_path, fake) as app, client_for(app) as client:
        admin = await setup_admin(client)

        await client.post("/api/v1/apps/linux-deb/fetch", headers=admin.headers)
        await settle(app)
        answer = (await client.get("/api/v1/apps", headers=admin.headers)).json()

    assert fake.requests[0].url.path.endswith("/download/v0.2.0-rc.1/packages.json")
    assert answer["packages"][0]["state"] == "available"


@pytest.mark.parametrize(
    ("build", "key", "reason"),
    [
        ("edge", None, "no_release"),
        ("v0.2.0", "", "no_release_key"),
        ("v0.2.0", "x", "no_release_key"),
    ],
)
async def test_a_server_without_packages_offers_nothing(
    settings: Settings, tmp_path: Path, fake: FakeRelease, build: str, key: str | None, reason: str
) -> None:
    fake.write(tmp_path / "data/apps")
    async with apps_app(settings, tmp_path, fake, build_version=build) as app:
        if key is not None:
            app.state.client_apps.source = ReleaseSource(public_key=key)
        async with client_for(app) as client:
            admin = await setup_admin(client)

            answer = (await client.get("/api/v1/apps", headers=admin.headers)).json()
            fetch = await client.post("/api/v1/apps/linux-deb/fetch", headers=admin.headers)
            offered = await update(client, admin, "windows-nsis", "0.1.0")

    assert (answer["reason"], answer["packages"]) == (reason, [])
    assert answer["releases_url"].endswith("/releases")
    assert (fetch.status_code, fetch.json()["detail"]) == (409, reason)
    assert (offered.status_code, offered.json()["detail"]) == (409, reason)
    assert fake.requests == []


async def test_the_key_of_the_code_is_used_unless_a_test_replaces_it() -> None:
    from anthology.client_apps.release_key import RELEASE_KEY

    assert ReleaseSource().public_key == RELEASE_KEY
    assert ReleaseSource().download_url == (
        "https://github.com/anthology-music/anthology/releases/download"
    )


async def test_unknown_packages(server) -> None:
    client, admin, _manual = server

    fetch = await client.post("/api/v1/apps/android/fetch", headers=admin.headers)
    install_only = await update(client, admin, "linux-deb", "0.1.0")

    assert (fetch.status_code, fetch.json()["detail"]) == (404, "unknown_package")
    assert install_only.status_code == 404


@pytest.mark.parametrize("installed", ["0.2.0", "0.2.1", "0.3.0-rc.1", "1.0.0", "0.2.0+build"])
async def test_nothing_newer(server, fake: FakeRelease, installed: str) -> None:
    client, admin, manual = server
    fake.write(manual)

    answer = await update(client, admin, "windows-nsis", installed)

    assert (answer.status_code, answer.content) == (204, b"")


@pytest.mark.parametrize("installed", ["0.1.9", "0.2.0-rc.1"])
async def test_the_update_lies_below_the_given_origin(
    server, fake: FakeRelease, installed: str
) -> None:
    client, admin, manual = server
    fake.write(manual)
    listed = {entry["id"]: entry for entry in fake.listed["packages"]}

    for package in ("windows-nsis", "macos-update"):
        answer = (await update(client, admin, package, installed)).json()
        parts = urlsplit(answer["url"])
        download = await client.get(f"{parts.path}?{parts.query}")

        assert (answer["version"], answer["signature"]) == (VERSION, listed[package]["signature"])
        assert answer["url"].startswith(f"{ORIGIN}/api/v1/media/apps/{package}?")
        assert download.content == fake.files[name(package, VERSION)]


async def test_an_update_that_is_not_there(server, fake: FakeRelease) -> None:
    client, admin, manual = server

    missing = await update(client, admin, "windows-nsis", "0.1.0")
    fake.write(manual)
    (manual / name("windows-nsis", VERSION)).write_bytes(b"changed")
    changed = await update(client, admin, "windows-nsis", "0.1.0")

    for answer in (missing, changed):
        assert (answer.status_code, answer.json()["detail"]) == (409, "not_available")
    assert fake.requests == []


@pytest.mark.parametrize(
    "origin",
    [
        "music.example.org",
        "ftp://music.example.org",
        "https://",
        "https://user@music.example.org",
        "https://music.example.org/path",
        "https://music.example.org?x=1",
        "https://music.example.org#x",
        "https://music.example.org:port",
        "https://music example.org",
    ],
)
async def test_only_an_origin_becomes_part_of_the_address(server, origin: str) -> None:
    client, admin, _manual = server

    answer = await update(client, admin, "windows-nsis", "0.1.0", origin)

    assert (answer.status_code, answer.json()["detail"]) == (422, "invalid_origin")


async def test_an_unreadable_version(server) -> None:
    client, admin, _manual = server

    answer = await update(client, admin, "windows-nsis", "latest")

    assert (answer.status_code, answer.json()["detail"]) == (422, "invalid_version")


def test_versions_sort_as_semantic_versions() -> None:
    ordered = [
        "0.1.9",
        "0.2.0-alpha",
        "0.2.0-rc.2",
        "0.2.0-rc.10",
        "0.2.0",
        "0.2.1",
        "0.10.0",
        "1.0.0",
    ]

    assert sorted(reversed(ordered), key=apps_api.semver) == ordered
    assert apps_api.plain_origin("http://[::1]:8400/") == "http://[::1]:8400"


@pytest.mark.parametrize(
    ("package", "media_type"),
    [
        ("android-apk", "application/vnd.android.package-archive"),
        ("linux-deb", "application/octet-stream"),
        ("windows-nsis", "application/octet-stream"),
    ],
)
async def test_the_media_type_of_a_package(
    server, fake: FakeRelease, package: str, media_type: str
) -> None:
    client, admin, manual = server
    fake.write(manual)
    listed = (await client.get("/api/v1/apps", headers=admin.headers)).json()["packages"]
    [url] = [entry["url"] for entry in listed if entry["id"] == package]

    download = await client.get(url)

    assert download.headers["content-type"] == media_type
    assert download.headers["content-disposition"] == (
        f'attachment; filename="{name(package, VERSION)}"'
    )


async def test_a_download_address_is_signed_for_the_device(server, fake: FakeRelease) -> None:
    client, admin, manual = server
    fake.write(manual)
    url = (await client.get("/api/v1/apps", headers=admin.headers)).json()["packages"][0]["url"]

    tampered = await client.get(url.replace("linux-deb", "linux-rpm"))
    ranged = await client.get(url, headers={"Range": "bytes=0-3"})
    await client.delete(f"/api/v1/me/devices/{admin.device_id}", headers=admin.headers)
    signed_out = await client.get(url)

    assert tampered.status_code == 403
    assert (ranged.status_code, ranged.content) == (206, fake.files[name("linux-deb", VERSION)][:4])
    assert signed_out.status_code == 403
