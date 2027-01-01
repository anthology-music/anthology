"""What the app's player hands back after it played without a connection (spec: offline, Return to
the server; change android-offline, decision 4)."""

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, select, update

from anthology.core.changes import ChangeOperation, ChangeScope, record_change
from anthology.db.types import utcnow
from anthology.library.models import Track
from anthology.playback.models import (
    OutputSystem,
    OutputZone,
    PlayQueue,
    PlayQueueEntry,
    SystemOrigin,
    SystemState,
)
from anthology.users.models import UserDevice
from tests.player_helpers import (
    API,
    QUEUE,
    RETURN,
    entries,
    generated,
    header,
    plays,
    progress,
    queue_of,
    start,
    ticket_of,
)
from tests.users_helpers import setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")


def _play(track: Track, at: datetime) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "track_id": str(track.id),
        "recording_id": str(track.recording_id),
        "played_at": at.isoformat(),
    }


async def _setup(app: FastAPI, client: AsyncClient, count: int = 3):
    admin = await setup_admin(client)
    tracks = await generated(app, count)
    await start(client, admin, tracks)
    return admin, tracks, await entries(app, admin), await ticket_of(client, admin)


async def _at(app: FastAPI, admin, entry_id: str, **values) -> dict:
    queue = await queue_of(app, admin)
    async with app.state.sessionmaker() as session:
        entry = await session.get(PlayQueueEntry, int(entry_id))
    return {
        "generation": str(queue.generation),
        "entry_id": entry_id,
        "track_id": str(entry.track_id),
        "position_ms": 42_000,
        "playing": True,
        **values,
    }


async def _return(client: AsyncClient, ticket: str, now: datetime | None = None, **body) -> dict:
    response = await client.post(
        RETURN, headers=header(ticket), json={"now": (now or utcnow()).isoformat(), **body}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _state(app: FastAPI, admin) -> tuple[str, int, bool]:
    queue = await queue_of(app, admin)
    return str(queue.current_entry_id), queue.position_ms, queue.playing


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
        await session.execute(update(UserDevice).values(output_zone_id=zone.id))
        return zone.id


async def _remove_track(app: FastAPI, track: Track) -> None:
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(delete(Track).where(Track.id == track.id))
        await record_change(
            session,
            entity_type="track",
            entity_id=track.id,
            operation=ChangeOperation.DELETE,
            scope=ChangeScope.SHARED,
        )


@pytest.mark.scenario("offline > Plays and favorites without a connection > Answer lost")
async def test_a_return_sent_twice_adds_each_play_once(app: FastAPI, client: AsyncClient) -> None:
    admin, tracks, ids, ticket = await _setup(app, client)
    sent = {
        "plays": [_play(track, utcnow() - timedelta(minutes=10)) for track in tracks],
        "at": await _at(app, admin, ids[2]),
    }

    first = await _return(client, ticket, **sent)
    second = await _return(client, ticket, **sent)

    assert len(await plays(app)) == 3
    for answer in (first, second):
        assert answer["current"]["id"] == ids[2] and answer["position_ms"] == 42_000
        assert answer["zone"] is False and answer["entry_gone"] is False and answer["ticket"]
    assert second["current"]["address"] is None
    assert await _state(app, admin) == (ids[2], 42_000, True)


@pytest.mark.scenario("offline > Plays and favorites without a connection > Listening on a train")
async def test_ten_plays_are_added_with_their_times(app: FastAPI, client: AsyncClient) -> None:
    admin, tracks, _ids, ticket = await _setup(app, client, 10)
    first = utcnow() - timedelta(hours=2)
    times = [first + timedelta(minutes=5 * number) for number in range(10)]

    await _return(client, ticket, plays=[_play(t, at) for t, at in zip(tracks, times, strict=True)])

    history = await plays(app)
    assert [play.track_id for play in history] == [track.id for track in tracks]
    for play, played in zip(history, times, strict=True):
        assert abs(play.played_at - played) < timedelta(seconds=30)
    assert await _state(app, admin) == ((await entries(app, admin))[0], 0, True)


async def test_a_wrong_clock_is_corrected(app: FastAPI, client: AsyncClient) -> None:
    _admin, tracks, _ids, ticket = await _setup(app, client)
    ahead = utcnow() + timedelta(hours=2)

    await _return(client, ticket, now=ahead, plays=[_play(tracks[0], ahead - timedelta(hours=1))])

    [play] = await plays(app)
    assert abs(play.played_at - (utcnow() - timedelta(hours=1))) < timedelta(seconds=30)
    assert play.played_at <= utcnow()


async def test_the_position_does_not_move_the_time_of_a_play_the_app_sends(
    app: FastAPI, client: AsyncClient
) -> None:
    """The plays go in first: the count from the position that comes along is the same play."""
    admin, tracks, ids, ticket = await _setup(app, client)
    at = utcnow() - timedelta(minutes=30)
    play = _play(tracks[1], at)

    await _return(
        client,
        ticket,
        plays=[play],
        at=await _at(app, admin, ids[1], position_ms=170_000, play_id=play["id"]),
    )

    [stored] = await plays(app)
    assert abs(stored.played_at - at) < timedelta(seconds=30)
    assert await _state(app, admin) == (ids[1], 170_000, True)


async def test_five_hundred_plays_at_once_and_one_more_is_refused(
    app: FastAPI, client: AsyncClient
) -> None:
    _admin, tracks, _ids, ticket = await _setup(app, client)
    now = utcnow()
    many = [_play(tracks[0], now - timedelta(minutes=number)) for number in range(501)]

    refused = await client.post(
        RETURN, headers=header(ticket), json={"now": now.isoformat(), "plays": many}
    )
    assert refused.status_code == 422
    assert await plays(app) == []
    await _return(client, ticket, plays=many[:500])

    assert len(await plays(app)) == 500


async def test_one_invalid_play_refuses_the_request_and_changes_nothing(
    app: FastAPI, client: AsyncClient
) -> None:
    admin, tracks, ids, ticket = await _setup(app, client)
    good = _play(tracks[0], utcnow())

    response = await client.post(
        RETURN,
        headers=header(ticket),
        json={
            "now": utcnow().isoformat(),
            "plays": [good, {**good, "id": "nothing"}],
            "at": await _at(app, admin, ids[2]),
        },
    )
    both = await client.post(
        RETURN,
        headers=header(ticket),
        json={
            "now": utcnow().isoformat(),
            "at": await _at(app, admin, ids[2]),
            "queue": {"track_ids": [], "current": None, "position_ms": 0, "playing": False},
        },
    )

    assert (response.status_code, both.status_code) == (422, 422)
    assert await plays(app) == []
    assert await _state(app, admin) == (ids[0], 0, True)


async def test_nothing_played_leaves_the_queue(app: FastAPI, client: AsyncClient) -> None:
    admin, _tracks, ids, ticket = await _setup(app, client)
    before = await queue_of(app, admin)

    answer = await _return(client, ticket)

    after = await queue_of(app, admin)
    assert answer["current"]["id"] == ids[0] and answer["queue_version"] == before.version
    assert (after.generation, after.updated_at) == (before.generation, before.updated_at)


async def test_an_entry_that_is_gone_is_told_and_the_queue_handed_over(
    app: FastAPI, client: AsyncClient
) -> None:
    admin, tracks, ids, ticket = await _setup(app, client)
    at = await _at(app, admin, ids[1])
    await _remove_track(app, tracks[1])

    gone = await _return(client, ticket, plays=[_play(tracks[1], utcnow())], at=at)
    left = await entries(app, admin)
    # The answer was lost and it comes again.
    again = await _return(client, ticket, at=at)
    taken = await _return(
        client,
        ticket,
        queue={
            "track_ids": [str(track.id) for track in tracks],
            "current": 1,
            "position_ms": 42_000,
            "playing": True,
        },
    )

    assert gone["entry_gone"] is True and again["entry_gone"] is True
    assert left == [ids[0], ids[2]]
    # The play of the deleted track stays with its recording.
    [play] = await plays(app)
    assert (play.track_id, play.recording_id) == (None, tracks[1].recording_id)
    current = taken["current"]
    assert current["track_id"] == str(tracks[2].id) and taken["position_ms"] == 0
    assert await entries(app, admin) != left


async def test_an_entry_that_the_user_removed_stays_removed(
    app: FastAPI, client: AsyncClient
) -> None:
    """The app's report of it may have been lost: the server's queue wins, the plays count."""
    admin, tracks, ids, ticket = await _setup(app, client)
    sent = {"plays": [_play(tracks[1], utcnow())], "at": await _at(app, admin, ids[1])}
    await client.delete(f"{QUEUE}/entries/{ids[1]}", headers=admin.headers)
    before = await _state(app, admin)

    # Sent twice, as after a lost answer.
    answers = [await _return(client, ticket, **sent) for _ in range(2)]

    assert [answer["entry_gone"] for answer in answers] == [False, False]
    assert await _state(app, admin) == before
    assert await entries(app, admin) == [ids[0], ids[2]]
    assert len(await plays(app)) == 1


async def test_a_queue_replaced_meanwhile_wins(app: FastAPI, client: AsyncClient) -> None:
    admin, tracks, ids, ticket = await _setup(app, client)
    at = await _at(app, admin, ids[2])
    await start(client, admin, tracks[1:])
    new = await entries(app, admin)

    answer = await _return(client, ticket, plays=[_play(tracks[2], utcnow())], at=at)

    assert answer["entry_gone"] is False and answer["current"]["id"] == new[0]
    assert await _state(app, admin) == (new[0], 0, True)
    assert len(await plays(app)) == 1


async def test_with_a_zone_chosen_the_plays_are_added_and_the_zone_named(
    app: FastAPI, client: AsyncClient
) -> None:
    admin, tracks, ids, ticket = await _setup(app, client)
    at = await _at(app, admin, ids[2])
    zone_id = await _zone(app)

    answer = await _return(client, ticket, plays=[_play(tracks[2], utcnow())], at=at)

    assert answer["zone"] is True and answer["current"] is None
    assert await _state(app, admin) == (ids[0], 0, True)
    assert len(await plays(app)) == 1
    async with app.state.sessionmaker() as session:
        assert await session.scalar(select(UserDevice.output_zone_id)) == zone_id


async def test_a_queue_handed_back_lets_go_of_the_zone(app: FastAPI, client: AsyncClient) -> None:
    _admin, tracks, _ids, ticket = await _setup(app, client)
    zone_id = await _zone(app)
    async with app.state.sessionmaker() as session, session.begin():
        session.add(PlayQueue(output_zone_id=zone_id, playing=True, position_ms=7))

    answer = await _return(
        client,
        ticket,
        queue={
            "track_ids": [str(tracks[2].id), str(tracks[1].id)],
            "current": 1,
            "position_ms": 9_000,
            "playing": True,
        },
    )

    assert answer["zone"] is False and answer["current"]["track_id"] == str(tracks[1].id)
    assert answer["position_ms"] == 9_000 and answer["next"] is None
    async with app.state.sessionmaker() as session:
        assert await session.scalar(select(UserDevice.output_zone_id)) is None
        zone = await session.scalar(select(PlayQueue).where(PlayQueue.output_zone_id == zone_id))
    assert (zone.playing, zone.position_ms) == (True, 7)


async def test_a_return_beside_other_requests_of_the_device(
    app: FastAPI, client: AsyncClient
) -> None:
    """All take the user device before the queue: none blocks another for good."""
    admin, tracks, ids, ticket = await _setup(app, client)
    body = {"plays": [_play(tracks[0], utcnow())], "at": await _at(app, admin, ids[0])}

    for _round in range(5):
        answers = await asyncio.gather(
            client.post(RETURN, headers=header(ticket), json={"now": utcnow().isoformat(), **body}),
            progress(client, ticket, ids[0], position_ms=1_000),
            client.put(f"{API}/playback/output", headers=admin.headers, json={"zone_id": None}),
            client.post(f"{API}/playback/skip", headers=admin.headers, json={"by": 1}),
        )
        assert all(response.status_code < 300 for response in answers), [
            (response.status_code, response.text) for response in answers
        ]

    assert len(await plays(app)) == 1
    async with app.state.sessionmaker() as session:
        assert len(list(await session.scalars(select(PlayQueueEntry)))) == 3
