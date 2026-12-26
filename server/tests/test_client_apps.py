"""Fetching the packages of the apps (spec: client-apps, Source of the packages): the job
``client_apps.fetch`` against a fake release, both folders and their clean-up."""

import asyncio
import logging
import os
import shutil
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select, update

from anthology import __version__
from anthology.client_apps import service as apps_service
from anthology.client_apps.models import AppPackage
from anthology.client_apps.service import RETRY_DELAYS, part_name
from anthology.core.config import Settings
from anthology.db.types import utcnow
from anthology.jobs import service as jobs
from anthology.jobs.models import Job, JobItem, JobStatus
from tests import client_apps_helpers
from tests.client_apps_helpers import FakeRelease, apps_app, client_for, settle, slow_stream
from tests.users_helpers import Account, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")

VERSION = __version__
PACKAGE = "linux-deb"
NAME = client_apps_helpers.name(PACKAGE, VERSION)


@dataclass
class Setup:
    app: FastAPI
    client: AsyncClient
    fake: FakeRelease
    admin: Account
    folder: Path

    @property
    def cache(self) -> Path:
        return self.folder / "data/cache/apps" / VERSION

    @property
    def manual(self) -> Path:
        return self.folder / "data/apps"

    async def states(self) -> dict[str, dict]:
        response = await self.client.get("/api/v1/apps", headers=self.admin.headers)
        assert response.status_code == 200, response.text
        return {package["id"]: package for package in response.json()["packages"]}

    async def state(self, package: str = PACKAGE) -> dict:
        return (await self.states())[package]

    async def fetch(self, package: str = PACKAGE) -> httpx.Response:
        return await self.client.post(f"/api/v1/apps/{package}/fetch", headers=self.admin.headers)

    async def fetched(self, package: str = PACKAGE) -> dict:
        response = await self.fetch(package)
        assert response.status_code == 200, response.text
        await settle(self.app)
        return await self.state(package)

    async def jobs(self) -> list[Job]:
        async with self.app.state.sessionmaker() as session:
            return list(await session.scalars(select(Job).order_by(Job.created_at)))

    async def retry_now(self) -> None:
        async with self.app.state.sessionmaker() as session, session.begin():
            await session.execute(
                update(AppPackage).values(next_attempt_at=utcnow() - timedelta(seconds=1))
            )

    def leftovers(self) -> list[Path]:
        return list(self.cache.glob(".*"))


@pytest.fixture
def fake() -> FakeRelease:
    return FakeRelease(VERSION)


@pytest.fixture
async def setup(settings: Settings, tmp_path: Path, fake: FakeRelease) -> AsyncIterator[Setup]:
    async with apps_app(settings, tmp_path, fake) as app, client_for(app) as client:
        yield Setup(app, client, fake, await setup_admin(client), tmp_path)


def files(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {
        path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in sorted(folder.iterdir())
    }


@pytest.mark.scenario("client-apps > Source of the packages > First request")
async def test_the_first_request_fetches_the_package_with_progress(setup: Setup) -> None:
    content = setup.fake.files[NAME] = b"x" * (3 * 1024 * 1024)
    setup.fake.sign()
    halfway, go_on = asyncio.Event(), asyncio.Event()

    async def body():
        yield content[: 2 * 1024 * 1024]
        halfway.set()
        await go_on.wait()
        yield content[2 * 1024 * 1024 :]

    async def answer(_request):
        return httpx.Response(200, content=body())

    setup.fake.answers[NAME] = answer
    before = await setup.state()

    asked = (await setup.fetch()).json()
    running = asyncio.create_task(settle(setup.app))
    await asyncio.wait_for(halfway.wait(), 10)
    async with setup.app.state.sessionmaker() as session:
        progress = await session.scalar(
            select(JobItem.progress).where(JobItem.job_id == uuid.UUID(asked["job_id"]))
        )
    during = await setup.state()
    go_on.set()
    await running
    after = await setup.state()

    assert (before["state"], before["can_fetch"], before["url"]) == ("not_fetched", True, None)
    assert (asked["state"], during["state"]) == ("fetching", "fetching")
    assert during["job_id"] == asked["job_id"]
    assert 0 < progress < 1
    assert (after["state"], after["name"], after["size"]) == ("available", NAME, len(content))
    download = await setup.client.get(after["url"])
    assert download.content == content
    assert download.headers["content-disposition"] == f'attachment; filename="{NAME}"'
    assert setup.leftovers() == []


async def test_the_request_names_nothing_but_the_version(setup: Setup) -> None:
    await setup.fetched()

    asked = [str(request.url) for request in setup.fake.requests]
    base = f"https://github.com/anthology-music/anthology/releases/download/v{VERSION}"
    assets = "https://release-assets.githubusercontent.com"
    names = ["packages.json", "packages.json.sig", NAME]
    assert asked == [url for name in names for url in (f"{base}/{name}", f"{assets}/{name}?se=1")]
    for request in setup.fake.requests:
        assert request.method == "GET"
        assert "cookie" not in request.headers
        assert "authorization" not in request.headers
        assert request.headers["user-agent"] == "anthology"
        assert set(request.headers) <= {
            "host",
            "user-agent",
            "accept",
            "accept-encoding",
            "connection",
        }


async def test_a_fetched_package_is_kept(setup: Setup) -> None:
    await setup.fetched()
    requests, created = len(setup.fake.requests), len(await setup.jobs())

    again = await setup.fetched()

    assert again["state"] == "available"
    assert (len(setup.fake.requests), len(await setup.jobs())) == (requests, created)


async def test_nothing_is_fetched_without_a_users_request(
    settings: Settings, tmp_path: Path, fake: FakeRelease
) -> None:
    async with (
        apps_app(settings, tmp_path, fake, background_tasks=True) as app,
        client_for(app) as client,
    ):
        admin = await setup_admin(client)
        await client.get("/api/v1/apps", headers=admin.headers)
        await client.get(
            "/api/v1/apps/update/windows-nsis",
            params={"version": "0.0.1", "origin": "https://music.example.org"},
            headers=admin.headers,
        )
        async with app.state.sessionmaker() as session:
            created = await session.scalar(
                select(func.count()).select_from(Job).where(Job.type == apps_service.JOB_TYPE)
            )

    assert fake.requests == []
    assert created == 0


async def broken(_request) -> httpx.Response:
    async def body():
        yield b"half"
        raise httpx.ReadError("connection lost")

    return httpx.Response(200, content=body())


async def test_a_broken_connection(setup: Setup) -> None:
    setup.fake.answers[NAME] = broken

    state = await setup.fetched()

    assert (state["state"], state["reason"], state["can_fetch"]) == ("failed", "unreachable", False)
    assert state["retry_at"] is not None
    assert not (setup.cache / NAME).exists()
    assert setup.leftovers() == []


@pytest.mark.parametrize("lacking", ["packages.json", "packages.json.sig", NAME])
async def test_a_release_that_lacks_its_files(setup: Setup, lacking: str) -> None:
    setup.fake.missing.add(lacking)

    state = await setup.fetched()

    assert (state["state"], state["reason"]) == ("failed", "not_available_yet")


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example",
        "http://release-assets.githubusercontent.com",
        "https://release-assets.githubusercontent.com:444",
        "https://user@release-assets.githubusercontent.com",
        "https://github.com.evil.example",
        "https://evilgithubusercontent.com",
    ],
)
async def test_a_redirect_to_a_foreign_host_is_not_followed(setup: Setup, target: str) -> None:
    setup.fake.redirect_to = target

    state = await setup.fetched()

    assert (state["state"], state["reason"]) == ("failed", "redirect_refused")
    assert [request.url.host for request in setup.fake.requests] == ["github.com"]


async def test_every_hop_of_a_redirect_is_checked(setup: Setup) -> None:
    async def onwards(_request):
        return httpx.Response(302, headers={"Location": "https://evil.example/file"})

    setup.fake.answers[NAME] = onwards

    state = await setup.fetched()

    assert state["reason"] == "redirect_refused"
    assert "evil.example" not in {request.url.host for request in setup.fake.requests}


@pytest.mark.parametrize("file", ["packages.json", "packages.json.sig", NAME])
async def test_more_than_announced_is_not_read(setup: Setup, file: str) -> None:
    setup.fake.files[file] += b"x" * (70 * 1024)

    state = await setup.fetched()

    assert (state["state"], state["reason"]) == ("failed", "too_large")
    assert not (setup.cache / NAME).exists()
    assert not setup.cache.exists() or setup.leftovers() == []


@pytest.mark.scenario("client-apps > Signed packages > Changed file")
async def test_a_changed_file_in_the_release_is_not_offered(setup: Setup) -> None:
    setup.fake.files[NAME] = b"y" * len(setup.fake.files[NAME])

    state = await setup.fetched()

    assert (state["state"], state["reason"], state["url"]) == ("failed", "check_failed", None)
    assert not (setup.cache / NAME).exists()
    assert setup.leftovers() == []


async def test_a_release_signed_with_another_key(setup: Setup) -> None:
    other = FakeRelease(VERSION)
    setup.fake.files = other.files

    state = await setup.fetched()

    assert (state["state"], state["reason"]) == ("failed", "check_failed")
    assert [request.url.path.rsplit("/", 1)[-1] for request in setup.fake.requests[::2]] == [
        "packages.json",
        "packages.json.sig",
    ]


async def test_a_package_the_list_lacks(setup: Setup) -> None:
    listed = setup.fake.listed
    listed["packages"] = [entry for entry in listed["packages"] if entry["id"] != PACKAGE]
    setup.fake.sign(listed)

    state = await setup.fetched()

    assert (state["state"], state["reason"]) == ("failed", "not_listed")


async def test_no_space(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = shutil.disk_usage(setup.folder)
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage._replace(free=1024))

    state = await setup.fetched()

    assert (state["state"], state["reason"]) == ("failed", "no_space")
    assert NAME not in {request.url.path.rsplit("/", 1)[-1] for request in setup.fake.requests}


async def test_after_a_failure_the_next_attempt_waits(setup: Setup) -> None:
    setup.fake.missing.add(NAME)
    waits = []
    for _ in range(3):
        started = utcnow()
        await setup.fetched()
        async with setup.app.state.sessionmaker() as session:
            row = await session.get(AppPackage, (PACKAGE, VERSION))
        waits.append((row.next_attempt_at - started).total_seconds())
        created = len(await setup.jobs())

        refused = (await setup.fetch()).json()

        assert (refused["state"], refused["can_fetch"]) == ("failed", False)
        assert len(await setup.jobs()) == created
        await setup.retry_now()

    assert waits == pytest.approx(RETRY_DELAYS[:3], abs=10)
    setup.fake.missing.clear()
    assert (await setup.state())["can_fetch"] is True
    assert (await setup.fetched())["state"] == "available"
    async with setup.app.state.sessionmaker() as session:
        row = await session.get(AppPackage, (PACKAGE, VERSION))
    assert (row.failures, row.last_error, row.next_attempt_at) == (0, None, None)


async def test_fetching_switched_off(settings: Settings, tmp_path: Path, fake: FakeRelease) -> None:
    async with (
        apps_app(settings, tmp_path, fake, apps_download=False) as app,
        client_for(app) as client,
    ):
        setup = Setup(app, client, fake, await setup_admin(client), tmp_path)

        asked = await setup.fetch()
        state = await setup.state()
        by_hand = fake.write(setup.manual)
        offered = await setup.state()

        assert (asked.status_code, asked.json()["detail"]) == (409, "switched_off")
        assert (state["state"], state["reason"], state["can_fetch"]) == (
            "unavailable",
            "switched_off",
            False,
        )
        assert offered["state"] == "available"
        assert await setup.jobs() == []
        assert fake.requests == []
        assert by_hand.is_dir()


async def test_a_queued_job_does_not_fetch_once_switched_off(
    settings: Settings, tmp_path: Path, fake: FakeRelease
) -> None:
    async with apps_app(settings, tmp_path, fake) as app, client_for(app) as client:
        setup = Setup(app, client, fake, await setup_admin(client), tmp_path)
        await setup.fetch()
    async with (
        apps_app(settings, tmp_path, fake, apps_download=False) as app,
        client_for(app),
    ):
        await settle(app)
        async with app.state.sessionmaker() as session:
            job = await session.scalar(select(Job))

    assert job.status == JobStatus.DONE
    assert fake.requests == []


@pytest.mark.scenario("client-apps > Source of the packages > Server without internet access")
async def test_files_by_hand_are_offered_without_contacting_anyone(setup: Setup) -> None:
    setup.fake.write(setup.manual)

    states = await setup.states()

    assert {state["state"] for state in states.values()} == {"available"}
    for state in states.values():
        download = await setup.client.get(state["url"])
        assert download.content == setup.fake.files[state["name"]]
    assert (await setup.fetch()).json()["state"] == "available"
    assert await setup.jobs() == []
    assert setup.fake.requests == []


async def test_the_operators_folder_is_never_written_to(setup: Setup) -> None:
    setup.fake.write(setup.manual)
    (setup.manual / NAME).unlink()
    (setup.manual / ".left.part").write_bytes(b"the operator's")
    (setup.manual / "0.0.1").mkdir()
    before = files_of(setup.manual)

    await setup.fetched()
    await setup.app.state.client_apps.cleanup()

    assert files_of(setup.manual) == before
    assert (setup.cache / NAME).exists()


def files_of(folder: Path) -> dict:
    return {
        str(path.relative_to(folder)): (path.stat().st_mtime_ns, path.is_dir())
        for path in sorted(folder.rglob("*"))
    }


@pytest.mark.scenario("client-apps > Signed packages > Changed file")
@pytest.mark.parametrize("folder", ["manual", "cache"])
async def test_a_file_changed_after_its_check_is_not_offered(setup: Setup, folder: str) -> None:
    if folder == "manual":
        setup.fake.write(setup.manual)
    else:
        await setup.fetched()
    path = getattr(setup, folder) / NAME
    offered = await setup.state()
    before = path.stat()
    path.write_bytes(b"z" * before.st_size)
    # As a careful intruder would: the same size and time of modification.
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

    state = await setup.state()

    assert offered["state"] == "available"
    assert (state["state"], state["reason"], state["url"]) == ("failed", "check_failed", None)
    assert (await setup.client.get(offered["url"])).status_code == 404
    # A file fetched anew replaces it (in the operator's case: from the cache).
    assert (await setup.fetched())["state"] == "available"


@pytest.mark.scenario("client-apps > Signed packages > Changed file")
async def test_a_provided_file_of_another_size_is_not_offered(setup: Setup) -> None:
    setup.fake.write(setup.manual)
    (setup.manual / NAME).write_bytes(b"short")

    state = await setup.state()

    assert (state["state"], state["reason"], state["url"]) == ("failed", "check_failed", None)


@pytest.mark.parametrize("downloads", [True, False])
async def test_an_outdated_folder_of_the_operator(
    settings: Settings, tmp_path: Path, downloads: bool
) -> None:
    old = FakeRelease("0.0.1")
    fake = FakeRelease(VERSION, key=old.key)
    async with (
        apps_app(settings, tmp_path, fake, apps_download=downloads) as app,
        client_for(app) as client,
    ):
        setup = Setup(app, client, fake, await setup_admin(client), tmp_path)
        old.write(setup.manual)

        state = await setup.state()

    if downloads:
        assert (state["state"], state["reason"]) == ("not_fetched", None)
    else:
        assert (state["state"], state["reason"]) == ("unavailable", "other_version")


async def test_a_folder_without_signature(setup: Setup) -> None:
    setup.fake.write(setup.manual)
    (setup.manual / "packages.json.sig").unlink()

    state = await setup.state()

    assert (state["state"], state["reason"]) == ("failed", "check_failed")


@pytest.mark.parametrize("asked_before", [False, True])
async def test_two_requests_at_once_share_one_job(
    settings: Settings,
    tmp_path: Path,
    fake: FakeRelease,
    monkeypatch: pytest.MonkeyPatch,
    asked_before: bool,
) -> None:
    """Two server processes on one database (spec: several processes on PostgreSQL)."""
    create_job = jobs.create_job

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.3)  # the other request arrives meanwhile
        return await create_job(*args, **kwargs)

    monkeypatch.setattr(jobs, "create_job", slow)
    async with (
        apps_app(settings, tmp_path, fake) as first,
        apps_app(settings, tmp_path, fake) as second,
        client_for(first) as client,
    ):
        admin = await setup_admin(client)
        user = uuid.UUID(admin.user["id"])
        if asked_before:  # the row exists already: only its lock keeps the two apart
            async with first.state.sessionmaker() as session, session.begin():
                session.add(AppPackage(package=PACKAGE, version=VERSION, failures=0))

        states = await asyncio.gather(
            first.state.client_apps.request(PACKAGE, user),
            second.state.client_apps.request(PACKAGE, user),
        )
        async with first.state.sessionmaker() as session:
            created = list(await session.scalars(select(Job)))

    assert len(created) == 1
    assert [state.job_id for state in states] == [created[0].id] * 2


async def test_a_paused_job_is_replaced(setup: Setup) -> None:
    first = (await setup.fetch()).json()
    await setup.client.post(f"/api/v1/jobs/{first['job_id']}/pause", headers=setup.admin.headers)
    paused = await setup.state()

    second = (await setup.fetch()).json()
    await settle(setup.app)

    assert (paused["state"], paused["can_fetch"]) == ("not_fetched", True)
    assert second["job_id"] != first["job_id"]
    assert [job.status for job in await setup.jobs()] == [JobStatus.CANCELLED, JobStatus.DONE]
    assert (await setup.state())["state"] == "available"


async def test_a_cancelled_job_keeps_nothing(setup: Setup) -> None:
    content = setup.fake.files[NAME] = b"x" * (8 * 1024 * 1024)
    setup.fake.sign()
    started = asyncio.Event()

    async def answer(_request):
        started.set()
        return slow_stream(content, pieces=8, delay=0.3)

    setup.fake.answers[NAME] = answer
    asked = (await setup.fetch()).json()
    running = asyncio.create_task(settle(setup.app))
    await asyncio.wait_for(started.wait(), 10)

    cancelled = await setup.client.post(
        f"/api/v1/jobs/{asked['job_id']}/cancel", headers=setup.admin.headers
    )
    await running

    assert cancelled.status_code == 200, cancelled.text
    state = await setup.state()
    assert (state["state"], state["reason"], state["can_fetch"]) == ("not_fetched", None, True)
    assert not (setup.cache / NAME).exists()
    assert setup.leftovers() == []
    del setup.fake.answers[NAME]
    assert (await setup.fetched())["state"] == "available"


async def test_an_emptied_cache(setup: Setup) -> None:
    await setup.fetched()
    shutil.rmtree(setup.cache.parent)

    emptied = await setup.state()
    again = await setup.fetched()

    assert (emptied["state"], emptied["can_fetch"]) == ("not_fetched", True)
    assert again["state"] == "available"
    assert len(await setup.jobs()) == 2


async def test_a_job_of_an_older_version_ends_without_fetching(
    settings: Settings, tmp_path: Path
) -> None:
    old = FakeRelease("0.0.1")
    new = FakeRelease("0.0.2", key=old.key)
    async with apps_app(settings, tmp_path, old) as app, client_for(app) as client:
        admin = await setup_admin(client)
        await client.post(f"/api/v1/apps/{PACKAGE}/fetch", headers=admin.headers)

    async with apps_app(settings, tmp_path, new) as app, client_for(app):
        await settle(app)
        async with app.state.sessionmaker() as session:
            job = await session.scalar(select(Job))

    assert job.status == JobStatus.DONE
    assert old.requests == new.requests == []


async def test_what_other_versions_left_is_removed(settings: Settings, tmp_path: Path) -> None:
    """At the start and after a successful fetch; temporary files only if their job ended."""
    fake = FakeRelease(VERSION)
    root = tmp_path / "data/cache/apps"
    async with apps_app(settings, tmp_path, fake) as app, client_for(app) as client:
        setup = Setup(app, client, fake, await setup_admin(client), tmp_path)
        running = uuid.UUID((await setup.fetch("linux-rpm")).json()["job_id"])
        for folder in ("0.0.1", "0.0.2", VERSION):
            (root / folder).mkdir(parents=True, exist_ok=True)
            (root / folder / "old.deb").write_bytes(b"old")
        kept = root / "0.0.2" / part_name(running)
        ended = root / VERSION / part_name(uuid.uuid4())
        nameless = root / VERSION / ".nameless.part"
        for part in (kept, ended, nameless):
            part.write_bytes(b"half")
        async with app.state.sessionmaker() as session, session.begin():
            session.add(AppPackage(package=PACKAGE, version="0.0.1", failures=1))

    async with apps_app(settings, tmp_path, fake, background_tasks=False) as app:
        await app.state.client_apps.cleanup()
        async with app.state.sessionmaker() as session:
            versions = set(await session.scalars(select(AppPackage.version)))

    assert sorted(path.name for path in root.iterdir()) == ["0.0.2", VERSION]
    assert kept.exists()
    assert not ended.exists()
    assert not nameless.exists()
    assert (root / VERSION / "old.deb").exists()
    assert versions == {VERSION}


async def test_the_server_cleans_up_at_its_start(settings: Settings, tmp_path: Path) -> None:
    old = tmp_path / "data/cache/apps/0.0.1"
    old.mkdir(parents=True)

    async with apps_app(settings, tmp_path, FakeRelease(VERSION), background_tasks=True):
        assert not old.exists()


async def test_nothing_of_the_release_is_logged_as_an_address(
    setup: Setup, caplog: pytest.LogCaptureFixture
) -> None:
    setup.fake.answers[NAME] = broken

    with caplog.at_level(logging.INFO):
        await setup.fetched()

    assert "se=1" not in caplog.text
