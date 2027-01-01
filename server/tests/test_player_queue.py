"""The app's copy of its queue, the version of a queue and what ``/playback/progress`` says about
files (spec: playback, Access of the app's player; change android-offline, decision 4)."""

import asyncio
import uuid
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, insert, select, update

from anthology.core.changes import ChangeOperation, ChangeScope, record_change
from anthology.core.media_urls import PLAYER_PATH
from anthology.library.models import Track
from anthology.playback import service
from anthology.playback.models import (
    GAP,
    OutputSystem,
    OutputZone,
    PlayQueue,
    PlayQueueEntry,
    SystemOrigin,
    SystemState,
)
from anthology.transcoding.models import TranscodeCacheEntry
from anthology.users.models import Device, UserDevice
from tests.offline_helpers import fake_ffmpeg
from tests.player_helpers import (
    API,
    PAGES,
    QUEUE,
    RETURN,
    entries,
    generated,
    header,
    pages,
    plays,
    progress,
    queue_of,
    start,
    ticket_of,
)
from tests.users_helpers import create_user, login, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")


async def _version(app: FastAPI, account) -> int:
    return (await queue_of(app, account)).version


async def _zone(app: FastAPI) -> uuid.UUID:
    async with app.state.sessionmaker() as session, session.begin():
        system = OutputSystem(
            adapter="raumfeld",
            address="host:1",
            origin=SystemOrigin.MANUAL,
            state=SystemState.ONLINE,
        )
        session.add(system)
        await session.flush()
        zone = OutputZone(system_id=system.id, external_id="z")
        session.add(zone)
        await session.flush()
        return zone.id


async def test_two_first_requests_of_a_device_share_its_queue(
    app: FastAPI, client: AsyncClient
) -> None:
    """After a break in the connection the interface and the player ask at the same time."""
    admin = await setup_admin(client)
    async with app.state.sessionmaker() as session:
        user_id, device_id = (
            await session.execute(select(UserDevice.user_id, UserDevice.device_id))
        ).one()
    missed = asyncio.Barrier(2)

    async def first() -> uuid.UUID:
        async with app.state.sessionmaker() as session, session.begin():
            find = session.scalar
            asked = 0

            async def scalar(*args, **kwargs):
                nonlocal asked
                found = await find(*args, **kwargs)
                asked += 1
                if asked == 1:
                    # Neither sees the queue of the other.
                    await missed.wait()
                return found

            session.scalar = scalar  # type: ignore[method-assign]
            return (await service.queue_of(session, user_id, device_id)).id

    one, other = await asyncio.gather(first(), first())

    assert one == other == (await queue_of(app, admin)).id


async def test_a_page_names_the_entries_with_their_tracks(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app)
    await start(client, admin, tracks)
    ids = await entries(app, admin)

    [page] = await pages(client, await ticket_of(client, admin))
    queue = await queue_of(app, admin)

    assert [entry["id"] for entry in page["entries"]] == ids
    assert page["entries"][0] == {
        "id": ids[0],
        "track_id": str(tracks[0].id),
        "recording_id": str(tracks[0].recording_id),
        "title": "Polarnacht 0",
        "artist": "Nordlicht",
        "album": "Polarnacht",
        "duration_ms": 180_001,
        "cover": None,
    }
    assert (page["generation"], page["queue_version"], page["current_entry_id"]) == (
        str(queue.generation),
        queue.version,
        ids[0],
    )
    assert page["ticket"]


async def test_ten_thousand_entries_are_read_in_pages(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app)
    await start(client, admin, tracks[:1])
    queue = await queue_of(app, admin)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(
            insert(PlayQueueEntry),
            [
                {"queue_id": queue.id, "track_id": tracks[n % 3].id, "position": (n + 2) * GAP}
                for n in range(9_999)
            ],
        )
    ids = await entries(app, admin)
    ticket = await ticket_of(client, admin)

    whole = await pages(client, ticket)
    from_there = await pages(client, ticket, **{"from": ids[9_000]})
    bad = await client.get(PAGES, headers=header(ticket), params={"limit": 501})
    unknown = await client.get(PAGES, headers=header(ticket), params={"from": "1"})
    cursor = await client.get(PAGES, headers=header(ticket), params={"after": "x"})

    assert len(ids) == 10_000
    assert [len(page["entries"]) for page in whole] == [500] * 20
    assert [entry["id"] for page in whole for entry in page["entries"]] == ids
    assert [entry["id"] for page in from_there for entry in page["entries"]] == ids[9_000:]
    assert (bad.status_code, unknown.status_code, cursor.status_code) == (422, 404, 422)


async def test_a_change_between_two_pages_shows_in_the_version(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app, 5)
    await start(client, admin, tracks)
    ids = await entries(app, admin)
    ticket = await ticket_of(client, admin)
    first = (await client.get(PAGES, headers=header(ticket), params={"limit": 2})).json()

    await client.delete(f"{QUEUE}/entries/{ids[4]}", headers=admin.headers)
    second = (
        await client.get(
            PAGES, headers=header(ticket), params={"limit": 2, "after": first["next_after"]}
        )
    ).json()

    assert second["queue_version"] > first["queue_version"]
    assert second["generation"] == first["generation"]


async def test_every_change_of_the_entries_raises_the_version(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app, 5)
    versions: list[int] = []

    async def changed() -> None:
        versions.append(await _version(app, admin))
        assert versions == sorted(set(versions)), versions

    await start(client, admin, tracks[:3])
    await changed()
    await start(client, admin, tracks[3:4], mode="append")
    await changed()
    await start(client, admin, tracks[4:], mode="next")
    await changed()
    ids = await entries(app, admin)
    await client.post(f"{QUEUE}/entries/{ids[3]}/move", headers=admin.headers, json={"after": None})
    await changed()
    await client.delete(f"{QUEUE}/entries/{ids[4]}", headers=admin.headers)
    await changed()
    # No room between two keys: the queue is numbered anew.
    async with app.state.sessionmaker() as session, session.begin():
        for number, entry_id in enumerate(await entries(app, admin), start=1):
            await session.execute(
                update(PlayQueueEntry)
                .where(PlayQueueEntry.id == int(entry_id))
                .values(position=number)
            )
    generation = (await queue_of(app, admin)).generation
    await start(client, admin, tracks[:1], mode="next")
    assert (await queue_of(app, admin)).generation != generation
    await changed()
    await client.post(
        f"{QUEUE}/takeover",
        headers=admin.headers,
        json={
            "track_ids": [str(tracks[0].id)],
            "current": 0,
            "position_ms": 0,
            "playing": False,
            "counted": False,
        },
    )
    await changed()
    await client.delete(QUEUE, headers=admin.headers)
    await changed()
    # Taken back from a zone: the zone's entries replace the device's.
    zone_id = await _zone(app)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(UserDevice).values(output_zone_id=zone_id))
        shared = await service.zone_queue(session, zone_id)
        shared_version = shared.version
    await client.put(f"{API}/playback/output", headers=admin.headers, json={"zone_id": None})
    await changed()
    assert shared_version == 0


async def test_a_skip_and_a_report_leave_the_version(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    await start(client, admin, await generated(app))
    ids = await entries(app, admin)
    ticket = await ticket_of(client, admin)
    before = await _version(app, admin)

    skipped = (await progress(client, ticket, ids[0], by=1)).json()
    reported = (await progress(client, ticket, ids[1], position_ms=5_000)).json()

    assert skipped["queue_version"] == reported["queue_version"] == before
    assert await _version(app, admin) == before


async def test_deleted_tracks_raise_the_version_of_every_queue_that_loses_them(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app)
    other = await login(client, "admin")
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    await start(client, admin, tracks)
    await start(client, other, tracks[1:2])
    await start(client, kid, tracks[:1])
    accounts = (admin, other, kid)
    before = [await _version(app, account) for account in accounts]

    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(delete(Track).where(Track.id == tracks[1].id))
        await record_change(
            session,
            entity_type="track",
            entity_id=tracks[1].id,
            operation=ChangeOperation.DELETE,
            scope=ChangeScope.SHARED,
        )
    after = [await _version(app, account) for account in accounts]

    assert [a > b for a, b in zip(after, before, strict=True)] == [True, True, False]


async def test_progress_names_the_track_and_the_file(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app)
    await start(client, admin, tracks)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(Device).values(supported_formats=["flac"]))
    ticket = await ticket_of(client, admin)

    answer = (await progress(client, ticket, None)).json()

    assert answer["current"]["track_id"] == str(tracks[0].id)
    assert answer["current"]["file_key"].endswith("-original")
    assert answer["next"]["file_key"] != answer["current"]["file_key"]


async def test_a_stored_file_with_the_same_key_starts_no_transcode(
    app: FastAPI, client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_ffmpeg(monkeypatch, tmp_path).finish()
    admin = await setup_admin(client)
    await start(client, admin, await generated(app))
    # A device that plays AAC only receives transcodes of the FLAC originals.
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(Device).values(supported_formats=["aac"]))
    ticket = await ticket_of(client, admin)
    first = (await progress(client, ticket, None)).json()
    current, following = first["current"], first["next"]

    async def transcodes() -> int:
        async with app.state.sessionmaker() as session:
            return len(list(await session.scalars(select(TranscodeCacheEntry.id))))

    both = ["current", "next"]
    equal = (
        await progress(
            client,
            ticket,
            None,
            addresses=both,
            stored={current["id"]: current["file_key"], following["id"]: following["file_key"]},
        )
    ).json()
    without = await transcodes()
    other = (
        await progress(
            client,
            ticket,
            None,
            addresses=both,
            stored={current["id"]: current["file_key"], following["id"]: "other-128"},
        )
    ).json()

    assert equal["current"]["address"] is None and equal["next"]["address"] is None
    assert equal["current"]["file_key"] == current["file_key"]
    assert without == 0
    assert other["current"]["address"] is None
    assert "/media/transcodes/" in other["next"]["address"]["url"]
    assert await transcodes() == 1


@pytest.mark.parametrize("app_first", [True, False])
@pytest.mark.scenario(
    "offline > Plays and favorites without a connection > Play counted before the loss"
)
async def test_a_play_with_an_id_is_one_play_in_either_order(
    app: FastAPI, client: AsyncClient, app_first: bool
) -> None:
    admin = await setup_admin(client)
    tracks = await generated(app)
    await start(client, admin, tracks)
    ids = await entries(app, admin)
    ticket = await ticket_of(client, admin)
    play_id = str(uuid.uuid4())
    play = {
        "id": play_id,
        "track_id": str(tracks[0].id),
        "recording_id": str(tracks[0].recording_id),
        "played_at": "2027-01-01T10:00:00Z",
    }

    async def by_app() -> None:
        response = await client.post(
            f"{API}/plays",
            headers=admin.headers,
            json={"now": "2027-01-01T10:05:00Z", "plays": [play]},
        )
        assert response.status_code == 204, response.text

    async def by_server() -> None:
        # The position that completes the play, and then the skip sent again.
        response = await progress(client, ticket, ids[0], position_ms=150_000, play_id=play_id)
        assert response.status_code == 200, response.text
        response = await progress(
            client, ticket, ids[0], by=1, position_ms=170_000, play_id=play_id
        )
        assert response.status_code == 200, response.text

    for send in (by_app, by_server) if app_first else (by_server, by_app):
        await send()

    [stored] = await plays(app)
    assert str(stored.client_id) == play_id


async def test_a_count_by_another_client_meets_no_old_id(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    await start(client, admin, await generated(app))
    ids = await entries(app, admin)
    ticket = await ticket_of(client, admin)
    await progress(client, ticket, ids[0], play_id=str(uuid.uuid4()))

    await client.put(
        f"{API}/playback/state",
        headers=admin.headers,
        json={"current_entry_id": ids[0], "position_ms": 150_000, "playing": True},
    )

    [stored] = await plays(app)
    assert stored.client_id is None


@pytest.mark.scenario("playback > Access of the app's player > Nothing but the own queue")
async def test_only_the_player_ticket_reads_the_queue_and_it_opens_nothing_else(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await start(client, admin, await generated(app))
    ticket = await ticket_of(client, admin)
    download = (await client.post(f"{API}/offline/ticket", headers=admin.headers)).json()["ticket"]
    body = {"now": "2027-01-01T10:00:00Z"}
    bearer = {"Authorization": f"Bearer {ticket}"}

    player = [
        (await client.get(PAGES, headers=header(ticket))).status_code,
        (await client.post(RETURN, headers=header(ticket), json=body)).status_code,
    ]
    refused = []
    for headers in (header(download), admin.headers, {}):
        refused.append((await client.get(PAGES, headers=headers)).status_code)
        refused.append((await client.post(RETURN, headers=headers, json=body)).status_code)
    for headers in (header(ticket), bearer, {"Anthology-Download-Ticket": ticket}):
        for path, sent in (("offline/downloads", {"track_ids": []}), ("offline/files", {})):
            response = await client.post(f"{API}/{path}", headers=headers, json=sent)
            refused.append(response.status_code)

    assert player == [200, 200]
    assert set(refused) == {401}, refused


async def test_why_a_ticket_is_refused(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    await start(client, kid, await generated(app))
    ticket = await ticket_of(client, kid)
    params = dict(parse_qsl(ticket))
    expired = urlencode(
        app.state.media_signer.sign(
            PLAYER_PATH, uuid.UUID(params["u"]), uuid.UUID(params["d"]), -10
        )
    )

    async def reason(value: str) -> list[str]:
        found = [
            (await client.get(PAGES, headers=header(value))).json(),
            (
                await client.post(
                    RETURN, headers=header(value), json={"now": "2027-01-01T10:00:00Z"}
                )
            ).json(),
            (await progress(client, value, None)).json(),
        ]
        return [body.get("detail", "ok") for body in found]

    assert await reason(expired) == ["invalid_ticket"] * 3
    # One rotation keeps the ticket; after a second one its signature means nothing.
    keys = app.state.media_signer._keys
    keys.rotate()
    assert await reason(ticket) == ["ok"] * 3
    keys.rotate()
    assert await reason(ticket) == ["invalid_ticket"] * 3
    fresh = await ticket_of(client, kid)
    await client.post(f"{API}/auth/logout", headers=kid.headers)
    assert await reason(fresh) == ["revoked"] * 3
    again = await login(client, "kid")
    fresh = await ticket_of(client, again)
    user_id = (await client.get(f"{API}/me", headers=again.headers)).json()["id"]
    await client.patch(f"{API}/users/{user_id}", headers=admin.headers, json={"active": False})
    assert await reason(fresh) == ["revoked"] * 3


async def test_the_queue_of_the_device_is_read_while_it_controls_a_zone(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await start(client, admin, await generated(app))
    ids = await entries(app, admin)
    zone_id = await _zone(app)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(UserDevice).values(output_zone_id=zone_id))

    [page] = await pages(client, await ticket_of(client, admin))

    assert [entry["id"] for entry in page["entries"]] == ids
    async with app.state.sessionmaker() as session:
        of_zone = select(PlayQueue).where(PlayQueue.output_zone_id == zone_id)
        assert await session.scalar(of_zone) is None
