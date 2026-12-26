"""Plays and favorite changes an app kept without a connection (spec: offline, Plays and
favorites without a connection)."""

import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, select

from anthology.core.changes import ChangeLog
from anthology.db.types import utcnow
from anthology.library import service as library_service
from anthology.library.models import Track
from anthology.personal_data.models import FavoriteState, PlayHistory, PlayStats
from tests.library_helpers import album
from tests.offline_helpers import API, sign_in
from tests.users_helpers import Account, create_user, setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

PLAYS = f"{API}/plays"
CHANGES = f"{API}/favorites/changes"
TOLERANCE = timedelta(seconds=30)


async def _setup(app: FastAPI, client: AsyncClient) -> tuple[Account, list[Track], uuid.UUID]:
    """Lena with a desktop app, and an album of ten tracks."""
    admin = await setup_admin(client)
    await create_user(client, admin, "lena")
    lena = await sign_in(client, "lena")
    async with app.state.sessionmaker() as session, session.begin():
        release, tracks = await album(
            session, "Nordlicht", "Polarnacht", [f"Lied {number}" for number in range(10)]
        )
    return lena, tracks, release.id


def _play(track: Track, at: datetime, **more) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "track_id": str(track.id),
        "recording_id": str(track.recording_id),
        "played_at": at.isoformat(),
        **more,
    }


async def _send(client: AsyncClient, account: Account, plays: list, now: datetime | None = None):
    response = await client.post(
        PLAYS,
        headers=account.headers,
        json={"now": (now or utcnow()).isoformat(), "plays": plays},
    )
    assert response.status_code == 204, response.text


async def _history(app: FastAPI, account: Account) -> list[tuple[str, datetime]]:
    """The history stream: title and time, newest first."""
    async with ws_connect(app) as ws:
        await ws.hello(account.access_token)
        meta = await ws.subscribe("h", "personal.history")
        total = meta["data"]["total"]
        rows = await ws.rows("h", total) if total else []
    return [(row["track"]["title"], datetime.fromisoformat(row["played_at"])) for row in rows]


async def _stats(app: FastAPI) -> list[PlayStats]:
    async with app.state.sessionmaker() as session:
        return list(await session.scalars(select(PlayStats)))


@pytest.mark.scenario("offline > Plays and favorites without a connection > Listening on a train")
async def test_plays_are_added_with_their_times(app: FastAPI, client: AsyncClient) -> None:
    lena, tracks, _release = await _setup(app, client)
    start = utcnow() - timedelta(hours=3)
    times = [start + timedelta(minutes=5 * number) for number in range(10)]

    await _send(client, lena, [_play(t, at) for t, at in zip(tracks, times, strict=True)])
    history = await _history(app, lena)

    assert [title for title, _at in history] == [f"Lied {n}" for n in reversed(range(10))]
    for (_title, stored), played in zip(history, reversed(times), strict=True):
        assert abs(stored - played) < TOLERANCE


@pytest.mark.scenario("offline > Plays and favorites without a connection > Answer lost")
async def test_sending_plays_again_adds_nothing(app: FastAPI, client: AsyncClient) -> None:
    lena, tracks, _release = await _setup(app, client)
    plays = [_play(track, utcnow() - timedelta(minutes=10)) for track in tracks[:3]]

    await _send(client, lena, plays)
    await _send(client, lena, [*plays, plays[0]])

    assert len(await _history(app, lena)) == 3
    assert [stats.play_count for stats in await _stats(app)] == [1, 1, 1]


@pytest.mark.scenario(
    "offline > Plays and favorites without a connection > Play counted before the loss"
)
async def test_a_play_counted_by_the_queue_is_not_added_again(
    app: FastAPI, client: AsyncClient
) -> None:
    lena, tracks, _release = await _setup(app, client)
    await client.post(
        f"{API}/playback/queue", headers=lena.headers, json={"ids": [str(tracks[0].id)]}
    )
    async with ws_connect(app) as ws:
        await ws.hello(lena.access_token)
        await ws.subscribe("s", "playback.state")
        [state] = await ws.rows("s", 1)
    entry = state["current_entry_id"]
    # The server receives the position that completes the play; its answer is lost.
    await client.put(
        f"{API}/playback/state",
        headers=lena.headers,
        json={"current_entry_id": entry, "position_ms": 150_000, "playing": True},
    )

    await _send(client, lena, [_play(tracks[0], utcnow(), entry_id=entry)])

    assert len(await _history(app, lena)) == 1
    assert [stats.play_count for stats in await _stats(app)] == [1]


async def test_a_play_of_an_entry_the_server_did_not_count_is_added(
    app: FastAPI, client: AsyncClient
) -> None:
    lena, tracks, _release = await _setup(app, client)

    await _send(client, lena, [_play(tracks[0], utcnow(), entry_id="4711")])

    assert len(await _history(app, lena)) == 1


@pytest.mark.parametrize("entry_index", [0, 1], ids=["the same entry", "after a skip"])
async def test_a_play_counted_by_the_app_is_not_counted_from_its_report(
    app: FastAPI, client: AsyncClient, entry_index: int
) -> None:
    lena, tracks, _release = await _setup(app, client)
    ids = [str(track.id) for track in tracks[:2]]
    await client.post(f"{API}/playback/queue", headers=lena.headers, json={"ids": ids})
    async with ws_connect(app) as ws:
        await ws.hello(lena.access_token)
        await ws.subscribe("q", "playback.queue")
        entries = [row["id"] for row in await ws.rows("q", 2)]
    # A short loss: the app counted the entry it plays, sends that play and then its state.
    await _send(client, lena, [_play(tracks[entry_index], utcnow(), entry_id=entries[entry_index])])
    report = {
        "current_entry_id": entries[entry_index],
        "position_ms": 150_000,
        "playing": True,
        "counted": True,
    }
    for body in (report, {**report, "position_ms": 160_000, "counted": False}):
        answer = await client.put(f"{API}/playback/state", headers=lena.headers, json=body)
        assert answer.status_code == 204

    assert len(await _history(app, lena)) == 1


@pytest.mark.scenario(
    "offline > Plays and favorites without a connection > Track played across the return"
)
async def test_a_track_played_across_the_return_is_counted_once(
    app: FastAPI, client: AsyncClient
) -> None:
    lena, tracks, _release = await _setup(app, client)
    # Back in the middle of the track, which the app has not counted: it sends no play.
    taken = await client.post(
        f"{API}/playback/queue/takeover",
        headers=lena.headers,
        json={
            "track_ids": [str(tracks[0].id)],
            "current": 0,
            "position_ms": 60_000,
            "playing": True,
            "counted": False,
        },
    )
    assert taken.status_code == 200, taken.text
    entry = taken.json()["current_entry_id"]
    assert await _history(app, lena) == []

    for position_ms in (150_000, 170_000):
        answer = await client.put(
            f"{API}/playback/state",
            headers=lena.headers,
            json={"current_entry_id": entry, "position_ms": position_ms, "playing": True},
        )
        assert answer.status_code == 204

    assert len(await _history(app, lena)) == 1
    assert [stats.play_count for stats in await _stats(app)] == [1]


@pytest.mark.scenario("offline > Plays and favorites without a connection > Wrong clock")
async def test_a_wrong_clock_does_no_harm(app: FastAPI, client: AsyncClient) -> None:
    lena, tracks, _release = await _setup(app, client)
    ahead = timedelta(hours=2)
    now = utcnow()
    client_now = now + ahead

    await _send(
        client,
        lena,
        [
            _play(tracks[0], client_now - timedelta(minutes=30)),
            # Later than the client's "now": still never in the future.
            _play(tracks[1], client_now + timedelta(hours=1)),
        ],
        now=client_now,
    )
    [(_second, latest), (_first, earlier)] = await _history(app, lena)

    assert abs(earlier - (now - timedelta(minutes=30))) < TOLERANCE
    assert abs(latest - now) < TOLERANCE and latest <= utcnow()


async def test_deleted_tracks_count_for_their_recording(app: FastAPI, client: AsyncClient) -> None:
    lena, tracks, _release = await _setup(app, client)
    later = utcnow() - timedelta(minutes=5)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(delete(Track).where(Track.id == tracks[0].id))
    gone = _play(tracks[1], later)
    gone |= {"track_id": str(uuid.uuid4()), "recording_id": str(uuid.uuid4())}

    await _send(client, lena, [_play(tracks[0], later), gone])
    # An older play that arrives afterwards does not move the last one back.
    await _send(client, lena, [_play(tracks[0], later - timedelta(days=2))])

    async with app.state.sessionmaker() as session:
        history = list(await session.scalars(select(PlayHistory)))
    [stats] = await _stats(app)
    assert [(play.track_id, play.recording_id) for play in history] == [
        (None, tracks[0].recording_id)
    ] * 2
    assert stats.play_count == 2 and abs(stats.last_played_at - later) < TOLERANCE


async def test_plays_need_times_with_a_zone_and_at_most_500(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    play = {
        "id": str(uuid.uuid4()),
        "track_id": str(uuid.uuid4()),
        "recording_id": str(uuid.uuid4()),
        "played_at": "2026-12-01T10:00:00Z",
    }
    for body in (
        {"now": "2026-12-01T10:00:00", "plays": [play]},
        {"now": "2026-12-01T10:00:00Z", "plays": [play] * 501},
    ):
        response = await client.post(PLAYS, headers=admin.headers, json=body)
        assert response.status_code == 422


# --- favorites --------------------------------------------------------------------------------


async def _change(
    client: AsyncClient,
    account: Account,
    release: uuid.UUID,
    favorite: bool,
    at: datetime,
    now: datetime | None = None,
) -> None:
    response = await client.post(
        CHANGES,
        headers=account.headers,
        json={
            "now": (now or utcnow()).isoformat(),
            "changes": [
                {
                    "target_type": "release",
                    "target_id": str(release),
                    "favorite": favorite,
                    "changed_at": at.isoformat(),
                }
            ],
        },
    )
    assert response.status_code == 204, response.text


async def _favorites(app: FastAPI, account: Account) -> list[str]:
    async with ws_connect(app) as ws:
        await ws.hello(account.access_token)
        meta = await ws.subscribe("f", "personal.favorites")
        total = meta["data"]["total"]
        rows = await ws.rows("f", total) if total else []
    return [row["label"] for row in rows]


async def _phone(app: FastAPI, client: AsyncClient, release: uuid.UUID, favorite: bool) -> None:
    phone = await sign_in(client, "lena", "mobile")
    method = client.put if favorite else client.delete
    response = await method(f"{API}/favorites/release/{release}", headers=phone.headers)
    assert response.status_code == 204, response.text


@pytest.mark.scenario(
    "offline > Plays and favorites without a connection > Favorite changed elsewhere"
)
async def test_a_later_removal_on_the_phone_wins(app: FastAPI, client: AsyncClient) -> None:
    lena, _tracks, release = await _setup(app, client)
    marked = utcnow() - timedelta(hours=1)  # on the computer, without a connection

    await _phone(app, client, release, False)
    await _change(client, lena, release, True, marked)

    assert await _favorites(app, lena) == []


@pytest.mark.scenario(
    "offline > Plays and favorites without a connection > Two computers without a connection"
)
async def test_the_later_of_two_offline_changes_wins(app: FastAPI, client: AsyncClient) -> None:
    lena, _tracks, release = await _setup(app, client)
    second = await sign_in(client, "lena")
    await client.put(f"{API}/favorites/release/{release}", headers=lena.headers)
    ten = utcnow() + timedelta(seconds=1)
    twelve = ten + timedelta(hours=2)
    # Both connect in the afternoon; the first one last.
    afternoon = twelve + timedelta(hours=3)

    # Their clocks are right: seen from the server it is the afternoon now.
    async def connect(account: Account, favorite: bool, at: datetime) -> None:
        await _change(client, account, release, favorite, utcnow() - (afternoon - at), utcnow())

    await connect(second, True, twelve)
    await connect(lena, False, ten)

    assert await _favorites(app, lena) == ["Polarnacht"]


@pytest.mark.scenario("offline > Plays and favorites without a connection > Back after two weeks")
async def test_a_change_after_two_weeks_stays_behind(app: FastAPI, client: AsyncClient) -> None:
    lena, _tracks, release = await _setup(app, client)
    await client.put(f"{API}/favorites/release/{release}", headers=lena.headers)
    computer = utcnow() - timedelta(days=14)  # removed there, without a connection
    await _phone(app, client, release, True)
    # The change log forgot the phone's change long ago.
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(delete(ChangeLog))

    await _change(client, lena, release, False, computer)

    assert await _favorites(app, lena) == ["Polarnacht"]


async def test_changes_apply_once_and_unknown_targets_are_skipped(
    app: FastAPI, client: AsyncClient
) -> None:
    lena, _tracks, release = await _setup(app, client)
    at = utcnow()

    await _change(client, lena, uuid.uuid4(), True, at)
    for _attempt in range(2):
        await _change(client, lena, release, True, at - timedelta(minutes=1), now=at)

    assert await _favorites(app, lena) == ["Polarnacht"]
    async with app.state.sessionmaker() as session:
        [state] = list(await session.scalars(select(FavoriteState)))
    assert state.favorite is True and state.changed_at <= utcnow()


async def test_the_last_change_goes_with_a_deleted_target(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    async with app.state.sessionmaker() as session, session.begin():
        artist = await library_service.get_or_create_artist(session, "Nordlicht")
        empty = await library_service.create_release(session, title="Leer", album_artist=artist)
    await client.put(f"{API}/favorites/release/{empty.id}", headers=admin.headers)

    async with app.state.sessionmaker() as session, session.begin():
        release = await library_service.get_release(session, empty.id)
        await library_service.remove_release(session, release)

    async with app.state.sessionmaker() as session:
        assert list(await session.scalars(select(FavoriteState))) == []
