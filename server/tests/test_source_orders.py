"""Download orders against the fake source service, through the library import into the
library (spec: sources, Download orders, Downloads enter the library;
effective-quality-duplicate-checks 3.1/3.2)."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from anthology_fake_source.app import Settings as FakeSettings
from anthology_fake_source.app import create_app as fake_app
from fastapi import FastAPI
from sqlalchemy import func, select, update

from anthology.core.changes import ChangeLog
from anthology.core.config import Settings
from anthology.jobs.models import ItemOutcome, Job, JobItem, JobStatus
from anthology.library.models import AudioFile, Recording
from anthology.library_import.models import ImportItem, ImportMode, ImportResult, LibraryImport
from anthology.library_import.models import ImportStatus as Status
from anthology.sources import orders
from anthology.sources.models import (
    DownloadOrder,
    DownloadOrderItem,
    OrderItemState,
    OrderStatus,
    Source,
    SourceService,
    WaitingReason,
)
from anthology.sources.service import SourceServices
from tests.db_helpers import unlocked
from tests.import_helpers import client_for, context, exists, import_app, make_dirs, settle
from tests.library_helpers import album
from tests.media_helpers import require_ffmpeg
from tests.test_sources import Swappable
from tests.users_helpers import setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

FAKE = "http://fake.test"


async def connect(app: FastAPI, **fake_settings) -> tuple[SourceServices, Swappable]:
    transport = Swappable(fake_app(FakeSettings(delay=0.01, **fake_settings)))
    configured = app.state.settings.model_copy(update={"source_services": FAKE})
    services = SourceServices(app.state.sessionmaker, configured, {FAKE: transport}.get)
    app.state.sources = services
    app.state.job_handlers.get(orders.JOB_TYPE).bind(
        app.state.sessionmaker, services, app.state.settings
    )
    await services.register()
    await services.check_all()
    return services, transport


async def service_id(app: FastAPI) -> str:
    async with app.state.sessionmaker() as session:
        return str(await session.scalar(select(SourceService.id)))


async def run_order(app: FastAPI, job_id: uuid.UUID) -> DownloadOrder:
    """Run the download job's items, then the import it starts."""
    async with app.state.sessionmaker() as session:
        job = await session.get_one(Job, job_id)
    handler = app.state.job_handlers.get(job.type)
    params = json.loads(job.params_json)
    for position in range(job.total_items):
        await handler.run_item(context(job.id, params, position))
    async with app.state.sessionmaker() as session:
        order = await session.scalar(select(DownloadOrder).where(DownloadOrder.job_id == job_id))
    if order.import_id is not None:
        await settle(app, order.import_id)
    async with app.state.sessionmaker() as session:
        return await session.get_one(DownloadOrder, order.id, populate_existing=True)


async def order_items(app: FastAPI, order_id: uuid.UUID) -> list[DownloadOrderItem]:
    async with app.state.sessionmaker() as session:
        return list(
            await session.scalars(
                select(DownloadOrderItem)
                .where(DownloadOrderItem.order_id == order_id)
                .order_by(DownloadOrderItem.position)
            )
        )


@pytest.mark.scenario("sources > Download orders > Album order with one present track")
@pytest.mark.scenario("sources > Downloads enter the library > New track")
@pytest.mark.scenario("sources > Downloads enter the library > Source shown")
async def test_an_album_order_enters_the_library(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_ffmpeg()
    monkeypatch.setattr(orders, "POLL_SECONDS", 0.02)
    async with import_app(settings, tmp_path / "imports", tmp_path / "library") as app:
        async with client_for(app) as client:
            admin = await setup_admin(client)
            async with app.state.sessionmaker() as session, session.begin():
                # "Eisfeld" is present in CD quality: it is not downloaded.
                _release, [eisfeld] = await album(session, "Nordlicht", "Polarnacht", ["Eisfeld"])
                await session.execute(
                    update(Recording)
                    .where(Recording.id == eisfeld.recording_id)
                    .values(isrc="DEA012400001")
                )
            services, _ = await connect(app)
            started = await client.post(
                "/api/v1/sources/orders",
                headers=admin.headers,
                json={
                    "service": await service_id(app),
                    "ref": "album:1",
                    "tracks": ["track:101", "track:102", "track:103"],
                },
            )
            order = await run_order(app, uuid.UUID(started.json()["job_id"]))
            items = await order_items(app, order.id)
            async with app.state.sessionmaker() as session:
                library_import = await session.get_one(LibraryImport, order.import_id)
                downloaded = list(
                    await session.execute(
                        select(Recording.title, Source.kind, Source.external_id, AudioFile.path)
                        .join(AudioFile, AudioFile.recording_id == Recording.id)
                        .join(Source, Source.id == AudioFile.source_id)
                        .order_by(Recording.title)
                    )
                )
                job_outcomes = list(
                    await session.scalars(
                        select(JobItem.outcome)
                        .where(JobItem.job_id == order.job_id)
                        .order_by(JobItem.position)
                    )
                )
            async with ws_connect(app) as ws:
                await ws.hello(admin.access_token)
                meta = await ws.subscribe("t", "library.tracks")
                rows = {row["title"]: row for row in await ws.rows("t", meta["data"]["total"])}
            await services.stop()

    # Spec: Source shown.
    assert rows["Treibeis"]["source"] == "Fake" and rows["Treibeis"]["source_short"] == "FK"
    assert rows["Treibeis"]["retrieved_at"] and rows["Eisfeld"]["source"] is None
    assert started.status_code == 202
    assert started.json()["items"] == 3 and started.json()["already_present"] == 1
    assert order.status == OrderStatus.DONE
    assert library_import.mode == ImportMode.MOVE and library_import.confirm_automatically
    assert library_import.status == Status.DONE
    assert [(item.title, item.state, item.outcome) for item in items] == [
        ("Eisfeld", OrderItemState.SKIPPED, ItemOutcome.ALREADY_PRESENT),
        ("Treibeis", OrderItemState.DONE, ItemOutcome.NEW),
        ("Driftlinie", OrderItemState.DONE, ItemOutcome.NEW),
    ]
    assert [(title, kind, ref) for title, kind, ref, _path in downloaded] == [
        ("Driftlinie", "fake", "track:103"),
        ("Treibeis", "fake", "track:102"),
    ]
    # Managed originals now; the download folder is empty and gone.
    assert all("/_originals/" in path for *_rest, path in downloaded)
    assert not exists(order.folder)
    assert job_outcomes == [None, ItemOutcome.NEW, ItemOutcome.NEW]


def write(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


async def _order_with_items(app: FastAPI, admin_id: uuid.UUID, folder: Path, states: list[str]):
    """An order whose items are downloaded files ``<n>.flac`` in ``folder``."""
    make_dirs(folder)
    async with app.state.sessionmaker() as session, session.begin():
        order = DownloadOrder(
            service_url=FAKE,
            service_name="Fake",
            source="fake",
            short="FK",
            title="Polarnacht",
            quality="best",
            status=OrderStatus.IMPORTING,
            folder=str(folder),
            created_by=admin_id,
        )
        session.add(order)
        await session.flush()
        for position, _state in enumerate(states):
            write(folder / f"{position}.flac", b"fLaC")
            session.add(
                DownloadOrderItem(
                    order_id=order.id,
                    position=position,
                    ref=f"track:{position}",
                    title=f"Titel {position}",
                    duplicate="new",
                    state=OrderItemState.DOWNLOADED,
                    progress=1.0,
                    file=f"{position}.flac",
                )
            )
        return order.id


async def test_import_results_become_item_outcomes(app: FastAPI, client, tmp_path: Path) -> None:
    admin = await setup_admin(client)
    results = [
        ImportResult.NEW,
        ImportResult.REPLACES_LOWER_QUALITY,
        ImportResult.ALREADY_PRESENT,
        ImportResult.SUSPICIOUS_QUALITY,
        ImportResult.BROKEN,
    ]
    folder = tmp_path / "anthology-downloads" / "order"
    order_id = await _order_with_items(
        app, uuid.UUID(admin.user["id"]), folder, [result.value for result in results]
    )
    async with app.state.sessionmaker() as session, session.begin():
        _release, tracks = await album(session, "Nordlicht", "Polarnacht", ["A", "B"])
        originals = list(
            await session.scalars(
                select(AudioFile.id).where(
                    AudioFile.recording_id.in_([track.recording_id for track in tracks])
                )
            )
        )
        library_import = LibraryImport(
            source_path=str(folder),
            root=str(tmp_path),
            mode=ImportMode.MOVE,
            status=Status.IMPORTING,
            created_by=uuid.UUID(admin.user["id"]),
            confirm_automatically=True,
        )
        session.add(library_import)
        await session.flush()
        for position, result in enumerate(results):
            session.add(
                ImportItem(
                    import_id=library_import.id,
                    path=str(folder / f"{position}.flac"),
                    size_bytes=4,
                    mtime_ns=0,
                    result=result,
                    audio_file_id=originals[position] if position < 2 else None,
                )
            )
        await session.execute(
            update(DownloadOrder)
            .where(DownloadOrder.id == order_id)
            .values(import_id=library_import.id)
        )
    async with app.state.sessionmaker() as session, session.begin():
        row = await session.get_one(LibraryImport, library_import.id)
        row.status = Status.DONE
        await orders.import_ended(session, row)
    items = await order_items(app, order_id)
    async with app.state.sessionmaker() as session:
        sources = list(
            await session.scalars(select(AudioFile.source_id).where(AudioFile.id.in_(originals)))
        )
        order = await session.get_one(DownloadOrder, order_id)

    assert [item.outcome for item in items] == [
        ItemOutcome.NEW,
        ItemOutcome.REPLACED,
        ItemOutcome.NOT_BETTER_THAN_EXISTING,
        ItemOutcome.NEEDS_REVIEW,
        ItemOutcome.FAILED,
    ]
    assert all(source is not None for source in sources)
    # Not better and broken files are removed; the file waiting for a review decision stays.
    assert names(folder) == ["0.flac", "1.flac", "3.flac"]
    assert order.status == OrderStatus.DONE and order.finished_at is not None


@pytest.mark.scenario("sources > Respect source limits > Rate limit reached")
@pytest.mark.scenario("sources > Download orders > Service rate-limited")
async def test_rate_limited_orders_wait_and_lost_tasks_are_requested_again(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_ffmpeg()
    monkeypatch.setattr(orders, "POLL_SECONDS", 0.02)
    async with import_app(settings, tmp_path / "imports", tmp_path / "library") as app:
        async with client_for(app) as client:
            admin = await setup_admin(client)
            services, transport = await connect(app)
            started = await client.post(
                "/api/v1/sources/orders",
                headers=admin.headers,
                json={
                    "service": await service_id(app),
                    "ref": "album:2",
                    "tracks": ["track:201", "track:202"],
                },
            )
            job_id = uuid.UUID(started.json()["job_id"])
            # The service forgets the task (a restart) and is rate-limited for a moment.
            async with app.state.sessionmaker() as session, session.begin():
                await session.execute(
                    update(DownloadOrder)
                    .where(DownloadOrder.job_id == job_id)
                    .values(task_id="lost")
                )
            await transport.handle_async_request(
                httpx.Request("POST", f"{FAKE}/test/rate-limit", json={"seconds": 0.3})
            )
            reports: list[str | None] = []
            reasons: list[WaitingReason | None] = []
            async with app.state.sessionmaker() as session:
                job = await session.get_one(Job, job_id)
            handler = app.state.job_handlers.get(job.type)
            params = json.loads(job.params_json)
            for position in range(job.total_items):
                ctx = context(job.id, params, position)

                async def report(progress, message, _reports=reports):
                    _reports.append(message)
                    async with app.state.sessionmaker() as session:
                        reasons.extend(
                            await session.scalars(select(DownloadOrderItem.waiting_reason))
                        )

                ctx._write_progress = report
                ctx._last_report = -1e9
                await handler.run_item(ctx)
            async with app.state.sessionmaker() as session:
                order = await session.scalar(
                    select(DownloadOrder).where(DownloadOrder.job_id == job_id)
                )
            await settle(app, order.import_id)
            items = await order_items(app, order.id)
            await services.stop()

    assert WaitingReason.RATE_LIMITED in reasons
    assert [item.waiting_reason for item in items] == [None, None]
    assert any(message and message.startswith("waiting until") for message in reports)
    assert order.task_id not in (None, "lost")
    assert [item.outcome for item in items] == [ItemOutcome.NEW, ItemOutcome.NEW]


async def test_orders_need_an_available_service_and_known_tracks(app: FastAPI, client) -> None:
    admin = await setup_admin(client)
    services, _ = await connect(app)
    sid = await service_id(app)

    unknown = await client.post(
        "/api/v1/sources/orders",
        headers=admin.headers,
        json={"service": sid, "ref": "album:1", "tracks": ["track:999"]},
    )
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(SourceService).values(available=False))
    unavailable = await client.post(
        "/api/v1/sources/orders",
        headers=admin.headers,
        json={"service": sid, "ref": "album:1", "tracks": ["track:101"]},
    )

    assert unknown.status_code == 422
    assert unavailable.status_code == 409
    await services.stop()


# --- orders that wait -------------------------------------------------------------------------

OTHER = "http://other.test"


@asynccontextmanager
async def waiting_app(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **fakes: dict
) -> AsyncIterator[tuple]:
    """An app whose download jobs run through the job runner, with a logged-in device service
    (and further services ``fakes``): app, client, admin, services, transports."""
    require_ffmpeg()
    monkeypatch.setattr(orders, "POLL_SECONDS", 0.02)
    monkeypatch.setattr(orders, "WAIT_SECONDS", 0.05)
    async with import_app(settings, tmp_path / "imports", tmp_path / "library") as app:
        async with client_for(app) as client:
            admin = await setup_admin(client)
            apps = {FAKE: fake_app(FakeSettings(delay=0.3, device_login=True))}
            if "other" in fakes:
                apps[OTHER] = fake_app(FakeSettings(delay=0.01, **fakes["other"]))
            transports = {url: Swappable(fake) for url, fake in apps.items()}
            configured = app.state.settings.model_copy(update={"source_services": ",".join(apps)})
            services = SourceServices(app.state.sessionmaker, configured, transports.get)
            app.state.sources = services
            app.state.job_handlers.get(orders.JOB_TYPE).bind(
                app.state.sessionmaker, services, app.state.settings
            )
            await services.register()
            await device_login(services, transports[FAKE])
            await services.check_all()
            try:
                yield app, client, admin, services, transports
            finally:
                await app.state.job_runner.stop()
                await services.stop()
                for fake in apps.values():  # nothing writes into the folders any more
                    downloads = list(fake.state.running.values())
                    for download in downloads:
                        download.cancel()
                    await asyncio.gather(*downloads, return_exceptions=True)


async def hold(transport: Swappable, after: int | None) -> None:
    """Let the service write only ``after`` tracks per task until it is released (None)."""
    await post(transport, "/test/hold", {"after": after})


async def post(transport: Swappable, path: str, body: dict | None = None) -> None:
    async with httpx.AsyncClient(transport=transport, base_url=FAKE) as service:
        await service.post(path, json=body)


async def device_login(services: SourceServices, transport: Swappable) -> None:
    await post(transport, "/v1/login/device")
    await post(transport, "/test/device-login", {"outcome": "done"})
    await services.check(FAKE)


async def place(app: FastAPI, client, admin, tracks: list[str], url: str = FAKE) -> DownloadOrder:
    async with app.state.sessionmaker() as session:
        service = await session.scalar(select(SourceService.id).where(SourceService.url == url))
    started = await client.post(
        "/api/v1/sources/orders",
        headers=admin.headers,
        json={"service": str(service), "ref": f"album:{tracks[0][6]}", "tracks": tracks},
    )
    assert started.status_code == 202, started.text
    async with app.state.sessionmaker() as session:
        return await session.get_one(DownloadOrder, uuid.UUID(started.json()["order_id"]))


async def current(app: FastAPI, order: DownloadOrder) -> tuple[DownloadOrder, Job, list]:
    async with app.state.sessionmaker() as session:
        row = await session.get_one(DownloadOrder, order.id)
        job = await session.get_one(Job, order.job_id)
    return row, job, await order_items(app, order.id)


async def work(app: FastAPI, until) -> None:
    """Run the job runner until ``until()`` is true."""
    async with asyncio.timeout(30):
        while not await until():
            await app.state.job_runner.run_once()
            await asyncio.sleep(0.02)


async def stop_runner(app: FastAPI) -> None:
    """Stop the job runner, maybe during a write, while the test goes on."""
    await app.state.job_runner.stop()
    await unlocked(app.state.engine)


def waits(app: FastAPI, order: DownloadOrder, reason: WaitingReason | None, count: int = 2):
    async def check() -> bool:
        _row, job, items = await current(app, order)
        return (
            job.status == JobStatus.QUEUED
            and job.lease_owner is None
            and job.lease_expires_at is not None
            and [(item.state, item.waiting_reason) for item in items][-count:]
            == [(OrderItemState.WAITING, reason)] * count
        )

    return check


async def finished(app: FastAPI, order: DownloadOrder) -> list[DownloadOrderItem]:
    async def importing() -> bool:
        return (await current(app, order))[0].import_id is not None

    await work(app, importing)
    row, _job, _items = await current(app, order)
    await settle(app, row.import_id)
    return await order_items(app, order.id)


async def item_changes(app: FastAPI) -> int:
    async with app.state.sessionmaker() as session:
        return await session.scalar(
            select(func.count())
            .select_from(ChangeLog)
            .where(ChangeLog.entity_type == orders.ORDER_ITEM)
        )


TRACKS = ["track:201", "track:202"]


@pytest.mark.scenario("sources > Download orders > Source logged out during an order")
async def test_an_order_of_a_logged_out_source_waits_for_the_login(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await post(transports[FAKE], "/test/revoke-session")
        await services.check(FAKE)
        transports[FAKE].calls.clear()

        await work(app, waits(app, order, WaitingReason.LOGIN_MISSING))
        before = await item_changes(app)
        _row, job, _items = await current(app, order)
        claimed = job.started_at
        for _ in range(3):  # retries write nothing for the items
            await asyncio.sleep(0.1)
            await work(app, waits(app, order, WaitingReason.LOGIN_MISSING))
        retried = await item_changes(app)
        no_download = list(transports[FAKE].calls)
        async with ws_connect(app) as ws:
            await ws.hello(admin.access_token)
            meta = await ws.subscribe("i", "sources.order.items", order_id=str(order.id))
            streamed = await ws.rows("i", meta["data"]["total"])

        await device_login(services, transports[FAKE])
        done = await finished(app, order)

    assert claimed is not None and before == retried and no_download == []
    assert [row["waiting_reason"] for row in streamed] == ["login_missing"] * 2
    assert [(item.outcome, item.waiting_reason) for item in done] == [(ItemOutcome.NEW, None)] * 2


@pytest.mark.parametrize("core_knows", [True, False])
@pytest.mark.scenario("sources > Download orders > Source logged out during an order")
@pytest.mark.scenario("sources > Download orders > Waiting for the login at the last track")
async def test_the_session_ends_during_a_task_at_the_last_track(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, core_knows: bool
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)

        await first_downloaded(app, order, transports[FAKE])
        task_id = (await current(app, order))[0].task_id
        await post(transports[FAKE], "/test/revoke-session")
        if core_knows:
            await services.check(FAKE)
        await work(app, waits(app, order, WaitingReason.LOGIN_MISSING, count=1))
        waiting, _job, items = await current(app, order)
        await hold(transports[FAKE], None)
        await device_login(services, transports[FAKE])
        done = await finished(app, order)

    # Nothing enters the library before the last track has.
    assert waiting.status == OrderStatus.DOWNLOADING and waiting.import_id is None
    assert items[0].state == OrderItemState.DOWNLOADED and waiting.task_id == task_id
    assert [item.outcome for item in done] == [ItemOutcome.NEW, ItemOutcome.NEW]


async def test_a_refused_download_waits_for_the_login(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, _services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await post(transports[FAKE], "/test/revoke-session")  # the core has not noticed

        await work(app, waits(app, order, WaitingReason.LOGIN_MISSING))


async def test_a_pause_during_the_last_track_does_not_end_the_order(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, _services, transports = context_
        order = await place(app, client, admin, ["track:201"])
        await hold(transports[FAKE], 0)

        async def running() -> bool:
            return (await current(app, order))[2][0].state == OrderItemState.RUNNING

        await work(app, running)
        await client.post(f"/api/v1/jobs/{order.job_id}/pause", headers=admin.headers)
        await hold(transports[FAKE], None)

        async with asyncio.timeout(10):
            await asyncio.gather(*(task for _, task in app.state.job_runner._running.values()))
        paused, _job, _items = await current(app, order)
        await client.post(f"/api/v1/jobs/{order.job_id}/resume", headers=admin.headers)
        done = await finished(app, order)

    assert paused.status == OrderStatus.DOWNLOADING and paused.import_id is None
    assert [item.outcome for item in done] == [ItemOutcome.NEW]


async def test_orders_waiting_for_an_unreachable_service_hold_no_slot(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch, other={"id": "other"}) as context_:
        app, client, admin, services, transports = context_
        stuck = [await place(app, client, admin, [f"track:{n}01"], FAKE) for n in (1, 2, 3)]
        transports[FAKE].down = True
        await services.check(FAKE)
        other = await place(app, client, admin, TRACKS, OTHER)

        done = await finished(app, other)
        for order in stuck:
            await work(app, waits(app, order, None, count=1))

    assert [item.outcome for item in done] == [ItemOutcome.NEW, ItemOutcome.NEW]


@pytest.mark.scenario("sources > Download orders > Other orders meanwhile")
async def test_other_sources_do_not_wait_for_a_login(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch, other={"id": "other"}) as context_:
        app, client, admin, services, transports = context_
        stuck = [await place(app, client, admin, [f"track:{n}01"], FAKE) for n in (1, 2, 3)]
        await post(transports[FAKE], "/test/revoke-session")
        await services.check(FAKE)
        for order in stuck:
            await work(app, waits(app, order, WaitingReason.LOGIN_MISSING, count=1))

        while_reachable = await finished(app, await place(app, client, admin, ["track:102"], OTHER))
        transports[FAKE].down = True
        await services.check(FAKE)
        while_down = await finished(app, await place(app, client, admin, ["track:103"], OTHER))
        still = [(await current(app, order))[1].status for order in stuck]

    assert [item.outcome for item in while_reachable + while_down] == [ItemOutcome.NEW] * 2
    assert not set(still) & {JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED}


@pytest.mark.scenario("sources > Duplicate check before download > Track already present")
async def test_a_present_track_is_not_downloaded(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, _services, transports = context_
        async with app.state.sessionmaker() as session, session.begin():
            # In the library as FLAC; the source offers AAC 256.
            _release, [present] = await album(session, "Öhler", "Bergwind", ["Abendrot"])
            await session.execute(
                update(Recording)
                .where(Recording.id == present.recording_id)
                .values(duration_ms=8_000)
            )
        order = await place(app, client, admin, ["track:201", "track:202"])
        items = await finished(app, order)
        requested = [
            entry["ref"]
            for task in transports[FAKE].app.state.fake.tasks.values()
            for entry in task.items
        ]
        async with app.state.sessionmaker() as session:
            outcomes = list(
                await session.scalars(
                    select(JobItem.outcome)
                    .where(JobItem.job_id == order.job_id)
                    .order_by(JobItem.position)
                )
            )

    assert [item.offered["format"] for item in items] == ["aac", "aac"]
    assert requested == ["track:202"]
    assert items[0].state == OrderItemState.SKIPPED
    assert outcomes[0] == ItemOutcome.ALREADY_PRESENT


@pytest.mark.scenario("sources > Initial sources > Tidal album order")
async def test_an_album_link_becomes_a_job_with_an_item_per_track(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fake stands for the Tidal service: the core knows only the interface."""
    require_ffmpeg()
    monkeypatch.setattr(orders, "POLL_SECONDS", 0.02)
    async with import_app(settings, tmp_path / "imports", tmp_path / "library") as app:
        async with client_for(app) as client:
            admin = await setup_admin(client)
            services, transport = await connect(app, id="streamrip", name="Tidal")
            await hold(transport, 1)
            resolved = await client.post(
                "/api/v1/sources/resolve",
                headers=admin.headers,
                json={"url": "https://fake.example/album/1"},
            )
            tracks = [track["ref"] for track in resolved.json()["tracks"]]
            order = await place(app, client, admin, tracks)

            async def second_running() -> bool:
                return (await current(app, order))[2][1].progress > 0

            await work(app, second_running)
            _row, job, during = await current(app, order)
            async with app.state.sessionmaker() as session:
                titles = list(
                    await session.scalars(
                        select(JobItem.title)
                        .where(JobItem.job_id == job.id)
                        .order_by(JobItem.position)
                    )
                )
            await hold(transport, None)
            done = await finished(app, order)
            await services.stop()

    assert job.title == "Tidal: Polarnacht"
    assert titles == ["Eisfeld", "Treibeis", "Driftlinie"]
    first, second, third = [item.progress for item in during]
    assert first == 1.0 and 0 < second < 1 and third == 0
    assert [item.progress for item in done] == [1.0] * 3


@pytest.mark.scenario("jobs > Background execution > Client closes during download")
async def test_a_download_continues_without_a_client(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, _client, admin, _services, transports = context_

        async def reopened(order: DownloadOrder) -> tuple[str, list[str]]:
            """What a client sees that is opened now: the job and the order's items."""
            async with ws_connect(app) as ws:
                await ws.hello(admin.access_token)
                meta = await ws.subscribe("j", "jobs")
                listed = await ws.rows("j", meta["data"]["total"])
                (job,) = [row for row in listed if row["id"] == str(order.job_id)]
                meta = await ws.subscribe("i", "sources.order.items", order_id=str(order.id))
                items = await ws.rows("i", meta["data"]["total"])
            return job["status"], [item["state"] for item in items]

        async with client_for(app) as closing, ws_connect(app) as ws:
            await ws.hello(admin.access_token)
            await ws.subscribe("j", "jobs")
            order = await place(app, closing, admin, TRACKS)
        await first_downloaded(app, order, transports[FAKE])
        during = await reopened(order)
        await hold(transports[FAKE], None)
        await finished(app, order)
        after = await reopened(order)

    assert during[0] == "running" and during[1][0] == "downloaded" and during[1][1] != "done"
    assert after == ("done", ["done", "done"])


async def first_downloaded(app: FastAPI, order: DownloadOrder, transport: Swappable) -> None:
    """Run the order until its first track is downloaded; the service holds the next one."""
    await hold(transport, 1)

    async def check() -> bool:
        return (await current(app, order))[2][0].state == OrderItemState.DOWNLOADED

    await work(app, check)


async def idle(app: FastAPI, services: SourceServices) -> None:
    """Wait for the jobs in progress and the clean-up after a cancel."""
    async with asyncio.timeout(10):
        await asyncio.gather(*(task for _, task in app.state.job_runner._running.values()))
        await asyncio.gather(*services._background)


async def cancel(app: FastAPI, client, admin, services, order: DownloadOrder) -> None:
    answer = await client.post(f"/api/v1/jobs/{order.job_id}/cancel", headers=admin.headers)
    assert answer.status_code == 200
    await idle(app, services)


def half_written(order: DownloadOrder) -> Path:
    path = Path(order.folder) / ".02 half.flac.part"
    path.write_bytes(b"fLaC")
    return path


async def only_first_imported(app: FastAPI, order: DownloadOrder) -> DownloadOrder:
    row, _job, _items = await current(app, order)
    assert row.status == OrderStatus.IMPORTING and row.folder == f"{order.folder}-cancelled"
    await settle(app, row.import_id)
    row, _job, items = await current(app, order)
    assert row.status == OrderStatus.DONE and row.message == "cancelled"
    assert [(item.state, item.outcome, item.waiting_reason) for item in items] == [
        (OrderItemState.DONE, ItemOutcome.NEW, None),
        (OrderItemState.FAILED, None, None),
    ]
    assert not exists(row.folder)  # everything in it is in the library
    return row


@pytest.mark.parametrize("case", ["downloading", "waiting"])
@pytest.mark.scenario("sources > Download orders > Downloaded tracks of a cancelled order")
@pytest.mark.scenario("sources > Download orders > Incomplete files of a cancelled order")
async def test_a_cancelled_order_imports_its_downloaded_tracks(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await first_downloaded(app, order, transports[FAKE])
        if case == "waiting":
            await post(transports[FAKE], "/test/revoke-session")
            await work(app, waits(app, order, WaitingReason.LOGIN_MISSING, count=1))
        task_id = (await current(app, order))[0].task_id
        half_written(order)
        transports[FAKE].calls.clear()

        await cancel(app, client, admin, services, order)
        calls = list(transports[FAKE].calls)
        row = await only_first_imported(app, order)
        await device_login(services, transports[FAKE])
        again = await place(app, client, admin, TRACKS)
        states = [item.state for item in await order_items(app, again.id)]

    assert f"DELETE /v1/tasks/{task_id}" in calls
    assert not exists(order.folder) and row.cleanup_pending is False
    assert states == [OrderItemState.SKIPPED, OrderItemState.QUEUED]


async def imported(app: FastAPI, order: DownloadOrder) -> list[DownloadOrderItem]:
    """Run the import the clean-up has started and return the items."""
    row, _job, _items = await current(app, order)
    assert row.status == OrderStatus.IMPORTING
    await settle(app, row.import_id)
    return await order_items(app, order.id)


def results(items: list[DownloadOrderItem]) -> list[tuple]:
    return [(item.state, item.outcome) for item in items]


BOTH_NEW = [(OrderItemState.DONE, ItemOutcome.NEW)] * 2


async def test_a_service_that_cannot_cancel_finishes_before_the_import(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await first_downloaded(app, order, transports[FAKE])
        task_id = (await current(app, order))[0].task_id
        partial_file = half_written(order)
        transports[FAKE].failing[f"DELETE /v1/tasks/{task_id}"] = (405, {})

        await cancel(app, client, admin, services, order)
        while_running = (await current(app, order))[0]
        kept = exists(partial_file)
        await hold(transports[FAKE], None)

        async def deleted() -> bool:
            await services.check(FAKE)
            return not (await current(app, order))[0].cleanup_pending

        await work(app, deleted)
        items = await imported(app, order)

    assert while_running.cleanup_pending is True and while_running.import_id is None and kept
    assert results(items) == BOTH_NEW  # also what it finished after the cancel
    assert not exists(order.folder)


async def until(condition) -> None:
    """Wait for something the service does on its own."""
    async with asyncio.timeout(10):
        while not await condition():  # noqa: ASYNC110  (the service has no event)
            await asyncio.sleep(0.05)


async def finished_in_the_service(
    app: FastAPI, services: SourceServices, order: DownloadOrder, transport: Swappable
) -> None:
    """The service finishes both tracks while the core has only seen the first."""
    await first_downloaded(app, order, transport)
    await stop_runner(app)
    row, _job, items = await current(app, order)
    assert items[1].state != OrderItemState.DOWNLOADED
    await hold(transport, None)

    async def all_done() -> bool:
        return (await services.client(FAKE).task(row.task_id))["state"] == "done"

    await until(all_done)


async def test_a_cancel_keeps_the_tracks_the_service_finished_ahead(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await finished_in_the_service(app, services, order, transports[FAKE])

        await cancel(app, client, admin, services, order)
        items = await imported(app, order)
        row = (await current(app, order))[0]

    assert results(items) == BOTH_NEW and row.message == "cancelled"
    assert row.cleanup_pending is False and not exists(order.folder)


async def test_tracks_finished_while_unreachable_are_imported_later(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await finished_in_the_service(app, services, order, transports[FAKE])
        transports[FAKE].down = True

        await cancel(app, client, admin, services, order)
        first = (await current(app, order))[0]
        transports[FAKE].down = False
        await services.check(FAKE)  # the first import is still running: the second waits
        waiting = (await current(app, order))[0]
        early = await imported(app, order)
        await services.check(FAKE)
        second = (await current(app, order))[0]
        items = await imported(app, order)
        row = (await current(app, order))[0]

    assert waiting.import_id == first.import_id and waiting.cleanup_pending is True
    assert results(early) == [(OrderItemState.DONE, ItemOutcome.NEW), (OrderItemState.FAILED, None)]
    assert second.import_id != first.import_id and second.folder == f"{order.folder}-cancelled-2"
    assert results(items) == BOTH_NEW
    assert row.status == OrderStatus.DONE and row.message == "cancelled"
    assert row.cleanup_pending is False
    assert not any(exists(f"{order.folder}{end}") for end in ("", "-cancelled", "-cancelled-2"))


async def test_a_failing_clean_up_affects_neither_others_nor_the_logout(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        broken = await place(app, client, admin, ["track:101"])
        other = await place(app, client, admin, ["track:201"])

        async def both_asked() -> bool:
            return all([(await current(app, order))[0].task_id for order in (broken, other)])

        await work(app, both_asked)
        await stop_runner(app)
        transports[FAKE].down = True
        for order in (broken, other):
            await cancel(app, client, admin, services, order)
        transports[FAKE].down = False
        delete = orders._delete_folder

        def fail_for_one(downloads: Path, order_id: uuid.UUID) -> bool:
            if order_id == broken.id:
                raise OSError("no")
            return delete(downloads, order_id)

        async def broken_hook(_url: str | None) -> None:
            raise OSError("no")

        monkeypatch.setattr(orders, "_delete_folder", fail_for_one)
        services.after_check.insert(0, broken_hook)

        logout = await client.delete(
            f"/api/v1/sources/services/{await service_id(app)}/login", headers=admin.headers
        )
        await services.check_all()
        states = [(await current(app, order))[0].cleanup_pending for order in (broken, other)]

    assert logout.status_code == 200 and states == [True, False]


@pytest.mark.parametrize("back", ["later", "never"])
@pytest.mark.scenario("sources > Download orders > Service unreachable during the cancel")
async def test_the_clean_up_waits_for_an_unreachable_service(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, back: str
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await first_downloaded(app, order, transports[FAKE])
        partial_file = half_written(order)
        transports[FAKE].down = True

        await cancel(app, client, admin, services, order)
        await services.check_all()
        pending = (await current(app, order))[0].cleanup_pending
        kept = exists(partial_file)
        await only_first_imported(app, order)
        if back == "later":
            transports[FAKE].down = False
            await services.check(FAKE)
        else:  # no longer configured
            services.urls.clear()
            await services.check_all()
        row = (await current(app, order))[0]

    assert pending is True and kept
    assert row.cleanup_pending is False and not exists(order.folder)


async def test_the_clean_up_imports_first_after_a_crash(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await first_downloaded(app, order, transports[FAKE])
        with monkeypatch.context() as patch:  # the files are moved, the import never starts

            async def crash(*_args) -> None:
                raise RuntimeError("crash")

            patch.setattr(orders, "_import_folder", crash)
            await cancel(app, client, admin, services, order)
        crashed = (await current(app, order))[0]
        await services.check(FAKE)
        await only_first_imported(app, order)

    assert crashed.import_id is None and crashed.cleanup_pending is True
    assert crashed.status == OrderStatus.FAILED


@pytest.mark.scenario("sources > Download orders > Waiting order cancelled")
async def test_a_cancelled_order_without_downloaded_tracks_ends(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with waiting_app(settings, tmp_path, monkeypatch) as context_:
        app, client, admin, services, transports = context_
        order = await place(app, client, admin, TRACKS)
        await post(transports[FAKE], "/test/revoke-session")
        await work(app, waits(app, order, WaitingReason.LOGIN_MISSING))
        make_dirs(Path(order.folder))
        half_written(order)

        await cancel(app, client, admin, services, order)
        row, job, items = await current(app, order)

    assert job.status == JobStatus.CANCELLED
    assert row.status == OrderStatus.FAILED and row.message == "cancelled"
    assert row.finished_at is not None and row.import_id is None
    assert row.cleanup_pending is False and not exists(order.folder)
    assert [(item.state, item.waiting_reason) for item in items] == [
        (OrderItemState.FAILED, None)
    ] * 2


def test_the_clean_up_never_follows_symbolic_links(tmp_path: Path) -> None:
    downloads, outside = tmp_path / "anthology-downloads", tmp_path / "outside"
    order_id, linked = uuid.uuid4(), uuid.uuid4()
    old = downloads / str(order_id)
    new = downloads / f"{order_id}-cancelled"
    make_dirs(old / "disc", outside)
    for path in (old / "disc" / "a.flac", outside / "keep.flac"):
        path.write_bytes(b"fLaC")
    (old / "link.flac").symlink_to(outside / "keep.flac")
    (old / "folder").symlink_to(outside)
    (downloads / str(linked)).symlink_to(outside)

    names_ = ["disc/a.flac", "../../outside/keep.flac", str(outside / "keep.flac"), "link.flac"]
    names_ += ["folder/keep.flac", "missing.flac", ""]
    moved = orders._move_files(old, new, names_)
    again = orders._move_files(old, new, ["disc/a.flac"])  # after a crash: already there
    from_linked = orders._move_files(downloads / str(linked), new, ["keep.flac"])
    deleted = [orders._delete_folder(downloads, one) for one in (order_id, linked, uuid.uuid4())]

    assert moved == again == {"disc/a.flac"} and from_linked == set()
    assert deleted == [True, True, True] and not exists(old)
    assert exists(new / "disc" / "a.flac") and exists(outside / "keep.flac")
