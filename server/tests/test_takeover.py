"""Taking over the queue an app kept without a connection (spec: playback, Play queue; spec:
offline, Return to the server)."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from anthology.personal_data.models import PlayHistory
from anthology.playback import service
from anthology.playback.models import (
    OutputSystem,
    OutputZone,
    PlayQueue,
    PlayQueueEntry,
    SystemOrigin,
    SystemState,
)
from anthology.users.models import UserDevice
from tests.offline_helpers import API
from tests.test_playback import _library, _start, _titles
from tests.users_helpers import Account, setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

TAKEOVER = f"{API}/playback/queue/takeover"


async def _takeover(client: AsyncClient, account: Account, tracks: list, **body) -> dict:
    values = {"current": 0, "position_ms": 0, "playing": True, "counted": False} | body
    response = await client.post(
        TAKEOVER,
        headers=account.headers,
        json={"track_ids": [str(track) for track in tracks], **values},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _state(app: FastAPI, account: Account) -> dict:
    async with ws_connect(app) as ws:
        await ws.hello(account.access_token)
        await ws.subscribe("s", "playback.state")
        [state] = await ws.rows("s", 1)
        return state


async def _plays(app: FastAPI) -> int:
    async with app.state.sessionmaker() as session:
        return len(list(await session.scalars(select(PlayHistory))))


@pytest.mark.scenario("playback > Play queue > Queue taken over from an app")
async def test_the_second_of_two_equal_tracks_stays_current(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    data = await _library(app)
    eisfeld, treibeis = (track.id for track in data["tracks"][:2])
    await _start(client, admin, ids=[str(data["others"][0].id)])
    old = await _state(app, admin)

    answer = await _takeover(
        client, admin, [eisfeld, treibeis, eisfeld], current=2, position_ms=42_000
    )
    state = await _state(app, admin)

    assert await _titles(app, admin) == ["Eisfeld", "Treibeis", "*Eisfeld"]
    assert answer == {
        "generation": state["generation"],
        "current_entry_id": state["current_entry_id"],
    }
    assert state["generation"] != old["generation"]
    assert (state["position_ms"], state["playing"], state["entries"]) == (42_000, True, 3)


async def test_missing_tracks_are_dropped_and_the_next_one_starts(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    data = await _library(app)
    eisfeld, treibeis = (track.id for track in data["tracks"][:2])
    gone = uuid.uuid4()

    await _takeover(client, admin, [gone, eisfeld, gone, treibeis], current=2, position_ms=5_000)
    state = await _state(app, admin)

    assert await _titles(app, admin) == ["Eisfeld", "*Treibeis"]
    assert (state["position_ms"], state["playing"]) == (0, True)

    # Nothing left after the current one: no current entry, as when it is removed.
    ended = await _takeover(client, admin, [eisfeld, gone], current=1, position_ms=5_000)
    assert ended["current_entry_id"] is None
    assert (await _state(app, admin))["playing"] is False

    emptied = await _takeover(client, admin, [], current=None, playing=False)
    assert emptied["current_entry_id"] is None and await _titles(app, admin) == []


async def test_a_counted_play_is_not_counted_again(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    data = await _library(app)
    track = data["tracks"][0].id

    async def report(entry_id: str) -> None:
        response = await client.put(
            f"{API}/playback/state",
            headers=admin.headers,
            json={"current_entry_id": entry_id, "position_ms": 150_000, "playing": True},
        )
        assert response.status_code == 204

    # The takeover itself never counts, however far the track is.
    answer = await _takeover(client, admin, [track], position_ms=150_000, counted=True)
    assert await _plays(app) == 0
    await report(answer["current_entry_id"])
    assert await _plays(app) == 0

    answer = await _takeover(client, admin, [track], position_ms=150_000, counted=False)
    assert await _plays(app) == 0
    await report(answer["current_entry_id"])
    assert await _plays(app) == 1


async def test_a_zone_is_let_go_and_plays_on(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    data = await _library(app)
    async with app.state.sessionmaker() as session, session.begin():
        system = OutputSystem(
            adapter="raumfeld",
            address="192.0.2.1",
            origin=SystemOrigin.MANUAL,
            # Not online: the app's own zone player would try to play the track, which has no file.
            state=SystemState.UNREACHABLE,
        )
        session.add(system)
        await session.flush()
        zone = OutputZone(system_id=system.id, external_id="living", name="Living")
        session.add(zone)
        await session.flush()
        user_device = await session.scalar(select(UserDevice))
        user_device.output_zone_id = zone.id
        queue = await service.zone_queue(session, zone.id)
        await service.start(session, queue, mode="replace", ids=[data["others"][0].id])
        zone_id = zone.id

    await _takeover(client, admin, [data["tracks"][0].id])
    state = await _state(app, admin)

    assert state["output_zone_id"] is None and state["current"]["title"] == "Eisfeld"
    async with app.state.sessionmaker() as session:
        zone_queue = await session.scalar(
            select(PlayQueue).where(PlayQueue.output_zone_id == zone_id)
        )
        entries = list(
            await session.scalars(
                select(PlayQueueEntry.track_id).where(PlayQueueEntry.queue_id == zone_queue.id)
            )
        )
    assert zone_queue.playing is True and entries == [data["others"][0].id]


async def test_invalid_takeovers_are_refused(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    body = {"position_ms": 0, "playing": True, "counted": False}
    track = str(uuid.uuid4())

    for values in (
        {"track_ids": [track], "current": 1},
        {"track_ids": [track], "current": None},
        {"track_ids": [], "current": 0},
        {"track_ids": [track] * 10_001, "current": 0},
    ):
        response = await client.post(TAKEOVER, headers=admin.headers, json=body | values)
        assert response.status_code == 422, values
