"""The access of the Android app's player: its ticket and ``/playback/progress`` (spec:
playback, Access of the app's player; change android-app, decision 5)."""

import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.core.changes import ChangeOperation, ChangeScope, record_change
from anthology.core.config import Settings
from anthology.core.media_urls import PLAYER_PATH
from anthology.covers.models import Image
from anthology.db.types import utcnow
from anthology.library.models import AudioFile, OriginalStatus, Recording, Release, Track
from anthology.personal_data.models import PlayHistory
from anthology.playback.models import (
    OutputSystem,
    OutputZone,
    PlayQueue,
    PlayQueueEntry,
    SystemOrigin,
    SystemState,
)
from anthology.transcoding import service as transcoding
from anthology.transcoding.models import TranscodeCacheEntry
from anthology.users.models import Device, UserDevice
from tests.library_helpers import album
from tests.offline_helpers import fake_ffmpeg
from tests.users_helpers import Account, create_user, login, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")

API = "/api/v1"
PROGRESS = f"{API}/playback/progress"
TICKET = f"{API}/playback/player-ticket"


async def _start(app: FastAPI, client: AsyncClient, account: Account, tracks: int = 3) -> list:
    """A queue of ``tracks`` generated tracks; its entry IDs in order."""
    async with app.state.sessionmaker() as session, session.begin():
        _release, created = await album(
            session, "Nordlicht", "Polarnacht", ["Eisfeld", "Treibeis", "Driftlinie"]
        )
        ids = [str(track.id) for track in created[:tracks]]
    response = await client.post(
        f"{API}/playback/queue", headers=account.headers, json={"ids": ids}
    )
    assert response.status_code == 200, response.text
    return await _entries(app, account)


async def _track(session: AsyncSession, title: str) -> Track:
    return await session.scalar(
        select(Track)
        .join(Recording, Recording.id == Track.recording_id)
        .where(Recording.title == title)
    )


async def _queue(app: FastAPI, account: Account) -> PlayQueue:
    async with app.state.sessionmaker() as session:
        return await session.scalar(
            select(PlayQueue)
            .join(
                UserDevice,
                (UserDevice.user_id == PlayQueue.user_id)
                & (UserDevice.device_id == PlayQueue.device_id),
            )
            .where(UserDevice.device_id == uuid.UUID(account.device_id))
        )


async def _entries(app: FastAPI, account: Account) -> list[str]:
    queue = await _queue(app, account)
    async with app.state.sessionmaker() as session:
        return [
            str(entry_id)
            for entry_id in await session.scalars(
                select(PlayQueueEntry.id)
                .where(PlayQueueEntry.queue_id == queue.id)
                .order_by(PlayQueueEntry.position)
            )
        ]


async def _plays(app: FastAPI) -> int:
    async with app.state.sessionmaker() as session:
        return len(list(await session.scalars(select(PlayHistory))))


async def _ticket(client: AsyncClient, account: Account) -> str:
    response = await client.post(TICKET, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


async def _send(client: AsyncClient, ticket: str, entry_id: str | None, **body: Any) -> Response:
    request = {
        "entry_id": entry_id,
        "by": 0,
        "position_ms": 0,
        "playing": True,
        "addresses": [],
        **body,
    }
    return await client.post(PROGRESS, headers={"Anthology-Player-Ticket": ticket}, json=request)


async def _progress(client: AsyncClient, ticket: str, entry_id: str | None, **body: Any) -> dict:
    response = await _send(client, ticket, entry_id, **body)
    assert response.status_code == 200, response.text
    return response.json()


async def _state(app: FastAPI, account: Account) -> tuple[str, int, bool]:
    queue = await _queue(app, account)
    return (str(queue.current_entry_id), queue.position_ms, queue.playing)


async def test_the_player_learns_the_current_and_the_next_entry(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)

    answer = await _progress(client, ticket, None, addresses=["current", "next"])
    current, following = answer["current"], answer["next"]
    path = urlsplit(current["address"]["url"])
    fetched = await client.get(path.path, params=dict(parse_qsl(path.query)))

    assert (current["id"], following["id"]) == (entries[0], entries[1])
    assert (current["title"], current["artist"], current["album"]) == (
        "Eisfeld",
        "Nordlicht",
        "Polarnacht",
    )
    assert current["duration_ms"] == 180_001 and current["image"] is None
    assert current["address"]["expires_in"] == 3600 and following["address"] is not None
    # The signature was accepted (else 403). The generated library has no files: the answer is
    # 200 while the transcode still starts, and 404 once it has failed.
    assert fetched.status_code in (200, 404)
    assert answer["position_ms"] == 0 and answer["zone"] is False
    assert await _state(app, admin) == (entries[0], 0, True)


async def test_the_image_of_an_entry_is_an_address_signed_for_images(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await _start(app, client, admin)
    cover = uuid.uuid4()
    async with app.state.sessionmaker() as session, session.begin():
        session.add(
            Image(id=cover, sha256="0" * 64, mime="image/png", width=1, height=1, size_bytes=1)
        )
        await session.flush()
        await session.execute(update(Release).values(front_image_id=cover))

    image = (await _progress(client, await _ticket(client, admin), None))["current"]["image"]
    url = urlsplit(image["url"])
    app.state.media_signer.verify("/api/v1/media/images", dict(parse_qsl(url.query)))

    assert url.path == f"{API}/media/images/{cover}/600"
    assert dict(parse_qsl(url.query))["format"] == "jpeg" and image["expires_in"] == 3600


async def test_a_report_moves_the_position_of_the_current_entry_only(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)

    answer = await _progress(client, ticket, entries[0], position_ms=61_000, playing=False)

    assert answer["position_ms"] == 61_000 and answer["current"]["id"] == entries[0]
    assert await _state(app, admin) == (entries[0], 61_000, False)
    assert await _plays(app) == 0


@pytest.mark.scenario("playback > Access of the app's player > Report sent late")
async def test_a_late_report_changes_and_counts_nothing(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    await _progress(client, ticket, entries[0], by=1, position_ms=1_000)

    # Sent before the skip, arriving after it, with a position that would count a play.
    answer = await _progress(client, ticket, entries[0], position_ms=170_000, playing=False)

    assert answer["current"]["id"] == entries[1] and answer["position_ms"] == 0
    assert await _state(app, admin) == (entries[1], 0, True)
    assert await _plays(app) == 0


@pytest.mark.scenario("playback > Play queue > Skip sent twice")
async def test_a_skip_sent_twice_is_carried_out_and_counted_once(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)

    first = await _progress(client, ticket, entries[0], by=1, position_ms=170_000)
    second = await _progress(client, ticket, entries[0], by=1, position_ms=170_000)

    assert first["current"]["id"] == second["current"]["id"] == entries[1]
    assert first["position_ms"] == 0 and first["next"]["id"] == entries[2]
    assert await _state(app, admin) == (entries[1], 0, True)
    assert await _plays(app) == 1


async def test_previous_and_the_end_of_the_queue(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin, tracks=2)
    ticket = await _ticket(client, admin)

    forward = await _progress(client, ticket, entries[0], by=1)
    end = await _progress(client, ticket, entries[1], by=1, position_ms=5_000)
    ended = await _state(app, admin)
    back = await _progress(client, ticket, entries[1], by=-1)

    assert forward["next"] is None
    # The answer names the entry the skip was sent from; playback stops there.
    assert end["current"]["id"] == entries[1] and end["next"] is None
    assert ended == (entries[1], 5_000, False)
    assert back["current"]["id"] == entries[0]


async def test_without_an_entry_nothing_is_changed_and_a_skip_is_refused(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    await _progress(client, ticket, entries[0], by=1)
    await _progress(client, ticket, entries[1], position_ms=9_000, playing=False)

    asked = await _progress(client, ticket, None, position_ms=170_000, playing=True)
    skips = [await _send(client, ticket, None, by=by) for by in (1, -1)]

    assert asked["current"]["id"] == entries[1] and asked["position_ms"] == 9_000
    assert [response.status_code for response in skips] == [422, 422]
    assert await _state(app, admin) == (entries[1], 9_000, False)
    assert await _plays(app) == 0


async def test_an_entry_that_is_gone_and_a_queue_without_a_current_entry(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    await client.delete(f"{API}/playback/queue/entries/{entries[0]}", headers=admin.headers)

    gone = await _progress(client, ticket, entries[0], by=1, position_ms=170_000)
    invalid = await _send(client, ticket, "x")
    async with app.state.sessionmaker() as session, session.begin():
        track = await _track(session, "Treibeis")
        track = track.id
        await session.execute(delete(Track).where(Track.id == track))
        await record_change(
            session,
            entity_type="track",
            entity_id=track,
            operation=ChangeOperation.DELETE,
            scope=ChangeScope.SHARED,
        )
    nothing = await _progress(client, ticket, entries[1], position_ms=100)

    assert gone["current"]["id"] == entries[1] and await _plays(app) == 0
    assert invalid.status_code == 422
    assert nothing["current"] is None and nothing["next"] is None
    assert nothing["position_ms"] == 0 and nothing["zone"] is False


async def test_addresses_and_transcodes_only_for_what_is_asked(
    app: FastAPI, client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffmpeg = fake_ffmpeg(monkeypatch, tmp_path)
    ffmpeg.finish()
    admin = await setup_admin(client)
    await _start(app, client, admin)
    async with app.state.sessionmaker() as session, session.begin():
        # A device that plays AAC only receives a transcode of the FLAC originals.
        await session.execute(update(Device).values(supported_formats=["aac"]))
    ticket = await _ticket(client, admin)

    async def transcodes() -> int:
        async with app.state.sessionmaker() as session:
            return len(list(await session.scalars(select(TranscodeCacheEntry.id))))

    silent = await _progress(client, ticket, None)
    without = await transcodes()
    one = await _progress(client, ticket, None, addresses=["next"])
    with_next = await transcodes()

    assert silent["current"]["address"] is None and silent["next"]["address"] is None
    assert without == 0
    assert one["current"]["address"] is None
    assert "/media/transcodes/" in one["next"]["address"]["url"]
    assert with_next == 1


async def test_an_entry_that_cannot_be_delivered_has_no_address(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    async with app.state.sessionmaker() as session, session.begin():
        recording = (await _track(session, "Eisfeld")).recording_id
        await session.execute(
            update(AudioFile)
            .where(AudioFile.recording_id == recording)
            .values(original_status=OriginalStatus.SUPERSEDED)
        )

    no_original = await _progress(client, ticket, None, addresses=["current", "next"])

    async def failed(*_args: Any, **_kwargs: Any) -> None:
        raise transcoding.TranscodeFailed("generated")

    monkeypatch.setattr(app.state.transcoder, "ensure", failed)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(Device).values(supported_formats=["aac"]))
    broken = await _progress(client, ticket, None, addresses=["next"])

    assert no_original["current"]["id"] == entries[0]
    assert no_original["current"]["address"] is None
    assert no_original["next"]["address"] is not None
    assert broken["next"]["id"] == entries[1] and broken["next"]["address"] is None


@pytest.mark.scenario("playback > Access of the app's player > Zone chosen")
@pytest.mark.parametrize("by", [0, 1])
async def test_a_zone_that_the_device_controls_is_not_touched(
    app: FastAPI, client: AsyncClient, by: int
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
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
        zone_id = zone.id
        await session.execute(update(UserDevice).values(output_zone_id=zone_id))
        entry = await session.scalar(select(PlayQueueEntry))
        shared = PlayQueue(output_zone_id=zone_id, position_ms=7, playing=True)
        session.add(shared)
        await session.flush()
        copied = PlayQueueEntry(queue_id=shared.id, track_id=entry.track_id, position=1024)
        session.add(copied)
        await session.flush()
        shared.current_entry_id = copied.id
        zone_entry = str(copied.id)

    answers = [
        await _progress(client, ticket, entry_id, by=by, position_ms=170_000)
        for entry_id in (entries[0], zone_entry)
    ]

    for answer in answers:
        assert answer["zone"] is True and answer["ticket"]
        assert answer["current"] is None and answer["next"] is None
    async with app.state.sessionmaker() as session:
        shared = await session.scalar(select(PlayQueue).where(PlayQueue.output_zone_id == zone_id))
    assert (str(shared.current_entry_id), shared.position_ms, shared.playing) == (
        zone_entry,
        7,
        True,
    )
    assert await _state(app, admin) == (entries[0], 0, True)
    assert await _plays(app) == 0


@pytest.mark.scenario("playback > Access of the app's player > Nothing but the own queue")
async def test_the_ticket_opens_nothing_else(app: FastAPI, client: AsyncClient) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    original = urlsplit(
        (await _progress(client, ticket, None, addresses=["current"]))["current"]["address"]["url"]
    ).path
    header = {"Anthology-Player-Ticket": ticket}
    bearer = {"Authorization": f"Bearer {ticket}"}
    params = dict(parse_qsl(ticket))

    requests = [
        ("GET", f"{API}/me", None),
        ("POST", TICKET, None),
        ("POST", f"{API}/playback/urls", {"entry_ids": entries}),
        ("POST", f"{API}/playback/skip", {"by": 1}),
        (
            "PUT",
            f"{API}/playback/state",
            {"current_entry_id": None, "position_ms": 0, "playing": False},
        ),
        ("DELETE", f"{API}/playback/queue", None),
        ("POST", f"{API}/covers/grant", None),
        ("POST", f"{API}/auth/logout", None),
    ]
    refused = []
    for method, url, body in requests:
        for headers in (header, bearer):
            response = await client.request(method, url, headers=headers, json=body)
            refused.append(response.status_code)
    media = await client.get(original, params=params)
    image = await client.get(f"{API}/media/images/{uuid.uuid4()}/64", params=params)
    # And it is no other person's: it reaches only the queue of its own device.
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    theirs = await _progress(client, await _ticket(client, kid), entries[0], by=1)

    assert set(refused) == {401}
    assert media.status_code == 403 and image.status_code == 403
    assert theirs["current"] is None
    assert await _state(app, admin) == (entries[0], 0, True)


@pytest.mark.scenario(
    "playback > Access of the app's player > Address of a file instead of the access"
)
async def test_no_media_or_image_address_follows_the_queue(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    answer = await _progress(client, ticket, None, addresses=["current"])
    track = urlsplit(answer["current"]["address"]["url"]).query
    grant = (await client.post(f"{API}/covers/grant", headers=admin.headers)).json()

    refused = [
        await _send(client, query, entries[0], by=1)
        for query in (track, urlencode(grant["params"]))
    ]

    assert [response.status_code for response in refused] == [401, 401]
    assert await _state(app, admin) == (entries[0], 0, True)


async def test_the_ticket_of_another_device_of_the_user_reaches_only_its_queue(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    other = await login(client, "admin")

    theirs = await _progress(
        client, await _ticket(client, other), entries[0], by=1, position_ms=170_000
    )

    assert other.device_id != admin.device_id
    assert theirs["current"] is None
    assert await _state(app, admin) == (entries[0], 0, True)
    assert await _plays(app) == 0


@pytest.mark.scenario("playback > Access of the app's player > A day without the server")
async def test_a_ticket_expires_and_every_answer_renews_it(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    await _start(app, client, admin)
    ticket = await _ticket(client, admin)
    lifetime = int(dict(parse_qsl(ticket))["exp"]) - utcnow().timestamp()
    params = dict(parse_qsl(ticket))
    expired = app.state.media_signer.sign(
        PLAYER_PATH, uuid.UUID(params["u"]), uuid.UUID(params["d"]), -10
    )
    renewed = (await _progress(client, ticket, None))["ticket"]
    monkeypatch.setattr(app.state.settings, "media_key_overlap_seconds", 600)
    short = await _ticket(client, admin)
    refused = [
        await _send(client, value, None)
        for value in (urlencode(expired), "", "ticket", b"u=\xfc", "u=1&d=2&exp=9" * 30)
    ]
    missing = await client.post(
        PROGRESS,
        json={"entry_id": None, "by": 0, "position_ms": 0, "playing": True, "addresses": []},
    )

    assert 24 * 3600 - 10 < lifetime <= 24 * 3600
    assert renewed != "" and (await _send(client, renewed, None)).status_code == 200
    # Not longer than a rotated key still verifies.
    assert int(dict(parse_qsl(short))["exp"]) - utcnow().timestamp() <= 600
    assert [response.status_code for response in refused] == [401] * 5
    assert missing.status_code == 401


@pytest.mark.parametrize("revoke", ["logout", "device removed", "blocked"])
async def test_the_ticket_ends_with_the_sign_in(
    app: FastAPI, client: AsyncClient, revoke: str
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    await _start(app, client, kid)
    ticket = await _ticket(client, kid)
    before = await _send(client, ticket, None)

    if revoke == "logout":
        response = await client.post(f"{API}/auth/logout", headers=kid.headers)
    elif revoke == "device removed":
        response = await client.delete(f"{API}/me/devices/{kid.device_id}", headers=kid.headers)
    else:
        user_id = (await client.get(f"{API}/me", headers=kid.headers)).json()["id"]
        response = await client.patch(
            f"{API}/users/{user_id}", headers=admin.headers, json={"active": False}
        )
    after = await _send(client, ticket, None)

    assert response.status_code < 300, response.text
    assert before.status_code == 200 and after.status_code == 401


async def test_addresses_live_as_long_as_the_setting_says(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.state.settings, "media_url_client_ttl_seconds", 90)
    admin = await setup_admin(client)
    entries = await _start(app, client, admin)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(Device).values(supported_formats=["flac"]))

    answer = await _progress(client, await _ticket(client, admin), None, addresses=["current"])
    [signed] = (
        await client.post(
            f"{API}/playback/urls", headers=admin.headers, json={"entry_ids": entries[:1]}
        )
    ).json()

    assert answer["current"]["address"]["expires_in"] == 90
    for url in (signed["url"], answer["current"]["address"]["url"]):
        expires = int(dict(parse_qsl(urlsplit(url).query))["exp"])
        assert 80 < expires - utcnow().timestamp() <= 90


@pytest.mark.parametrize("seconds", [0, 3601])
def test_the_lifetime_of_addresses_is_limited(seconds: int) -> None:
    with pytest.raises(ValueError, match="media_url_client_ttl_seconds"):
        Settings(media_url_client_ttl_seconds=seconds)
