"""Offline content on the server: marks, their stream and tracks, and preparing files (spec:
offline)."""

import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import event, insert, select, update

from anthology.db.types import utcnow
from anthology.library import service as library_service
from anthology.library.models import AudioFile, AudioFormat, OriginalStatus
from anthology.offline.models import OfflineMark
from anthology.personal_data import keys
from anthology.personal_data.models import Playlist, PlaylistEntry
from anthology.playback.models import PlayQueueEntry
from anthology.transcoding.delivery import Variant
from anthology.transcoding.models import CacheStatus, TranscodeCacheEntry
from anthology.transcoding.service import Transcoder
from tests.library_helpers import album, audio
from tests.offline_helpers import (
    API,
    FILES,
    MARKS,
    bitrates,
    eventually,
    fake_ffmpeg,
    library,
    mark,
    mark_tracks,
    marks,
    playable,
    playlist,
    sign_in,
)
from tests.test_playback import _delta
from tests.users_helpers import Account, create_user, setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

ALL_FORMATS = ["aac", "flac", "mp3"]
AAC_256 = Variant(AudioFormat.AAC, 256)


async def _people(client: AsyncClient) -> tuple[Account, Account]:
    """An admin and the listener Lena, both with a desktop app."""
    admin = await setup_admin(client)
    await create_user(client, admin, "lena")
    return admin, await sign_in(client, "lena")


async def test_marks_are_listed_with_their_albums_and_playlists(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    admin, lena = await _people(client)
    data = await library(app, tmp_path)
    shared = await playlist(client, admin, "Abendprogramm", data["tracks"], "shared")

    await mark(client, lena, "release", data["polarnacht"].id)
    await mark(client, lena, "playlist", shared)
    await mark(client, lena, "release", data["polarnacht"].id)  # again: nothing changes

    first, second = await marks(app, lena)
    assert (first["target_type"], first["target_id"]) == ("release", str(data["polarnacht"].id))
    assert (first["title"], first["artist"], first["track_count"]) == ("Polarnacht", "Nordlicht", 3)
    assert (second["title"], second["owner"], second["track_count"]) == (
        "Abendprogramm",
        "Admin",
        3,
    )


@pytest.mark.scenario("offline > Marking for offline use > Two computers")
async def test_a_mark_stays_on_its_computer(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, lena = await _people(client)
    other = await sign_in(client, "lena")
    data = await library(app, tmp_path)

    async with ws_connect(app) as ws:
        await ws.hello(other.access_token)
        await ws.subscribe("m", "offline.marks")
        await mark(client, lena, "release", data["polarnacht"].id)
        await mark(client, other, "release", data["bergwind"].id)
        first_delta = await _delta(ws, "m")

    assert [row["title"] for row in await marks(app, lena)] == ["Polarnacht"]
    assert [row["title"] for row in await marks(app, other)] == ["Bergwind"]
    # The mark of the first computer never reached the second.
    assert first_delta["row"]["title"] == "Bergwind"


@pytest.mark.scenario("offline > Marking for offline use > Playlist of someone else")
async def test_private_playlists_and_unknown_albums_are_refused_alike(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    admin, lena = await _people(client)
    data = await library(app, tmp_path)
    private = await playlist(client, admin, "Nur meins", data["tracks"])

    foreign = await client.put(f"{MARKS}/playlist/{private}", headers=lena.headers)
    unknown = await client.put(f"{MARKS}/release/{uuid.uuid4()}", headers=lena.headers)
    missing = await client.put(f"{MARKS}/playlist/{uuid.uuid4()}", headers=lena.headers)

    for response in (foreign, unknown, missing):
        assert (response.status_code, response.json()) == (404, {"detail": "unknown_target"})
    assert await marks(app, lena) == []


async def test_the_web_client_cannot_mark(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, _lena = await _people(client)
    browser = await sign_in(client, "lena", "web")
    data = await library(app, tmp_path)
    url = f"{MARKS}/release/{data['polarnacht'].id}"

    added = await client.put(url, headers=browser.headers)
    removed = await client.delete(url, headers=browser.headers)

    assert (added.status_code, added.json()) == (403, {"detail": "not_an_app"})
    assert removed.status_code == 403
    assert await marks(app, browser) == []


async def test_marks_follow_changes_of_their_targets(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    admin, lena = await _people(client)
    data = await library(app, tmp_path)
    shared = await playlist(client, admin, "Abendprogramm", data["tracks"], "shared")
    for account in (admin, lena):
        await mark(client, account, "playlist", shared)
    await mark(client, lena, "release", data["polarnacht"].id)

    async with ws_connect(app) as ws:
        await ws.hello(lena.access_token)
        await ws.subscribe("m", "offline.marks")
        await ws.rows("m", 2)
        await client.patch(
            f"{API}/playlists/{shared}", headers=admin.headers, json={"name": "Konzert"}
        )
        renamed = await _delta(
            ws, "m", lambda d: d["op"] == "upsert" and d["row"]["title"] == "Konzert"
        )
        async with app.state.sessionmaker() as session, session.begin():
            release = await library_service.get_release(session, data["polarnacht"].id)
            await library_service.update_release(session, release, title="Polarlicht")
        retitled = await _delta(
            ws, "m", lambda d: d["op"] == "upsert" and d["row"]["title"] == "Polarlicht"
        )
        await client.patch(
            f"{API}/playlists/{shared}", headers=admin.headers, json={"visibility": "private"}
        )
        hidden = await _delta(ws, "m", lambda d: d["op"] == "remove")

    assert retitled["row"]["target_type"] == "release"
    assert hidden["id"] == renamed["id"] and hidden["total"] == 1
    # The owner keeps the mark of the playlist that is private now.
    assert [row["title"] for row in await marks(app, admin)] == ["Konzert"]


async def test_marks_of_deleted_albums_and_playlists_go_with_them(
    app: FastAPI, client: AsyncClient
) -> None:
    admin, lena = await _people(client)
    async with app.state.sessionmaker() as session, session.begin():
        artist = await library_service.get_or_create_artist(session, "Nordlicht")
        empty = await library_service.create_release(session, title="Leer", album_artist=artist)
        kept, _tracks = await album(session, "Öhler", "Bergwind", ["Abendrot"])
    listing = await playlist(client, admin, "Abendprogramm", [], "shared")
    await mark(client, lena, "release", empty.id)
    await mark(client, lena, "release", kept.id)
    await mark(client, lena, "playlist", listing)

    async with ws_connect(app) as ws:
        await ws.hello(lena.access_token)
        await ws.subscribe("m", "offline.marks")
        rows = await ws.rows("m", 3)
        async with app.state.sessionmaker() as session, session.begin():
            release = await library_service.get_release(session, empty.id)
            await library_service.remove_release(session, release)
        # A removal may be reported twice, for the mark and for the album: wait for the row's own.
        await _delta(ws, "m", lambda d: d["op"] == "remove" and d["id"] == rows[0]["id"])
        await client.delete(f"{API}/playlists/{listing}", headers=admin.headers)
        await _delta(ws, "m", lambda d: d["op"] == "remove" and d["id"] == rows[2]["id"])

    async with app.state.sessionmaker() as session:
        assert list(await session.scalars(select(OfflineMark.target_id))) == [kept.id]


async def test_removing_a_mark(app: FastAPI, client: AsyncClient, tmp_path: Path) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    url = f"{MARKS}/release/{data['polarnacht'].id}"
    await mark(client, lena, "release", data["polarnacht"].id)

    async with ws_connect(app) as ws:
        await ws.hello(lena.access_token)
        await ws.subscribe("m", "offline.marks")
        [row] = await ws.rows("m", 1)
        removed = await client.delete(url, headers=lena.headers)
        delta = await _delta(ws, "m", lambda d: d["op"] == "remove")
    again = await client.delete(url, headers=lena.headers)
    after = await client.get(f"{url}/tracks", headers=lena.headers)

    assert removed.status_code == again.status_code == 204
    assert delta["id"] == row["id"] and delta["total"] == 0
    assert after.status_code == 404


async def test_tracks_of_a_mark_in_pages(app: FastAPI, client: AsyncClient, tmp_path: Path) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    await playable(app, lena, ALL_FORMATS)
    release = data["polarnacht"].id
    await mark(client, lena, "release", release)

    first = await mark_tracks(client, lena, "release", release, limit=2)
    second = await mark_tracks(client, lena, "release", release, limit=2, after=first["next_after"])
    unchanged = await mark_tracks(client, lena, "release", release, limit=2, known=first["version"])
    invalid = await client.get(
        f"{MARKS}/release/{release}/tracks", headers=lena.headers, params={"after": "x"}
    )

    titles = [row["title"] for row in first["tracks"] + second["tracks"]]
    assert titles == ["Eisfeld", "Treibeis", "Driftlinie"] and second["next_after"] is None
    assert first["revision"] == second["revision"]
    for row, track in zip(first["tracks"], data["tracks"], strict=False):
        original = data["originals"][track.id]
        assert row["file_key"] == f"{original}-original"
        assert row["size_bytes"] == len(str(track.id))
    assert unchanged["tracks"] is None and unchanged["version"] == first["version"]
    assert unchanged["next_after"] == first["next_after"]
    assert (invalid.status_code, invalid.json()) == (422, {"detail": "invalid_cursor"})


async def test_a_change_between_two_pages_changes_the_revision(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    listing = await playlist(client, lena, "Üben", data["tracks"])
    await mark(client, lena, "playlist", listing)
    first = await mark_tracks(client, lena, "playlist", listing, limit=2)

    await client.post(
        f"{API}/playlists/{listing}/entries",
        headers=lena.headers,
        json={"ids": [str(data["others"][0].id)], "at_start": True},
    )
    second = await mark_tracks(
        client, lena, "playlist", listing, limit=2, after=first["next_after"]
    )
    again = await mark_tracks(client, lena, "playlist", listing)

    assert second["revision"] != first["revision"]
    assert [row["title"] for row in again["tracks"]] == [
        "Abendrot",
        "Eisfeld",
        "Treibeis",
        "Driftlinie",
    ]


async def test_the_version_follows_what_would_be_stored(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    await playable(app, lena, ALL_FORMATS)
    release = data["polarnacht"].id
    track = data["tracks"][0]
    await mark(client, lena, "release", release)
    seen: list[str] = []

    async def page() -> dict:
        known = {"known": seen[-1]} if seen else {}
        result = await mark_tracks(client, lena, "release", release, **known)
        assert result["tracks"] is not None, "the version did not change"
        seen.append(result["version"])
        return result["tracks"][0]

    stored = await page()
    async with app.state.sessionmaker() as session, session.begin():
        recording = await library_service.get_recording(session, track.recording_id)
        new, _old = await library_service.replace_original(session, recording, audio())
    replaced = await page()
    await bitrates(client, lena, "original", "256")
    smaller = await page()
    await bitrates(client, lena, "original", None)
    await playable(app, lena, ["aac", "mp3"])  # no FLAC: a compatibility transcode
    other_format = await page()
    async with app.state.sessionmaker() as session, session.begin():
        recording = await library_service.get_recording(session, track.recording_id)
        await library_service.update_recording(session, recording, title="Eisfläche")
    retitled = await page()

    assert stored["file_key"] == f"{data['originals'][track.id]}-original"
    assert replaced["file_key"] == f"{new.id}-original"
    assert smaller["file_key"] == f"{new.id}-aac-256"
    assert smaller["size_bytes"] == track_bytes(smaller["duration_ms"], 256)
    assert other_format["file_key"] == f"{new.id}-aac-320"
    assert retitled["title"] == "Eisfläche"
    assert retitled["file_key"] == other_format["file_key"]


def track_bytes(duration_ms: int, kbps: int) -> int:
    return duration_ms * kbps // 8


async def test_the_offline_bitrate_is_per_device(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, lena = await _people(client)
    other = await sign_in(client, "lena")
    data = await library(app, tmp_path)
    release = data["polarnacht"].id
    for account in (lena, other):
        await playable(app, account, ALL_FORMATS)
        await mark(client, account, "release", release)
    # Without an offline bitrate the streaming bitrate counts.
    await bitrates(client, lena, "128", None)
    await bitrates(client, other, "128", "320")

    first = await mark_tracks(client, lena, "release", release)
    second = await mark_tracks(client, other, "release", release)

    assert first["tracks"][0]["file_key"].endswith("-aac-128")
    assert second["tracks"][0]["file_key"].endswith("-aac-320")


@pytest.mark.scenario("users > Settings per user and device > Offline bitrate")
async def test_the_offline_bitrate_leaves_the_streaming_bitrate(
    client: AsyncClient,
) -> None:
    admin = await setup_admin(client)
    before = (await client.get(f"{API}/me/device-settings", headers=admin.headers)).json()

    await bitrates(client, admin, before["audio_bitrate"], "256")
    after = (await client.get(f"{API}/me/device-settings", headers=admin.headers)).json()

    assert after["offline_bitrate"] == "256"
    assert after["audio_bitrate"] == before["audio_bitrate"] == "original"


async def test_ten_thousand_entries_without_offset(app: FastAPI, client: AsyncClient) -> None:
    _admin, lena = await _people(client)
    async with app.state.sessionmaker() as session, session.begin():
        _release, tracks = await album(session, "Nordlicht", "Polarnacht", ["Eisfeld", "Treibeis"])
    listing = await playlist(client, lena, "Alles", [])
    positions = keys.spread(None, None, 10_000)
    entries = [uuid.uuid4() for _ in positions]
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(
            insert(PlaylistEntry),
            [
                {
                    "id": entry,
                    "playlist_id": uuid.UUID(listing),
                    "track_id": tracks[index % 2].id,
                    "position_key": key,
                    "added_at": utcnow(),
                }
                for index, (entry, key) in enumerate(zip(entries, positions, strict=True))
            ],
        )
        await session.execute(update(Playlist).values(entry_count=10_000))
    await mark(client, lena, "playlist", listing)
    offsets = []

    def watch(_connection, statement, *_args) -> None:
        if getattr(statement, "_offset_clause", None) is not None:
            offsets.append(statement)

    event.listen(app.state.engine.sync_engine, "before_execute", watch)
    try:
        rows: list[dict] = []
        after = None
        while True:
            params = {"after": after} if after else {}
            page = await mark_tracks(client, lena, "playlist", listing, **params)
            rows += page["tracks"]
            after = page["next_after"]
            if after is None:
                break
    finally:
        event.remove(app.state.engine.sync_engine, "before_execute", watch)

    assert [row["key"] for row in rows] == [
        [key, str(entry)] for key, entry in zip(positions, entries, strict=True)
    ]
    assert offsets == []


# --- preparing files --------------------------------------------------------------------------


def _media(url: str) -> tuple[str, dict[str, str]]:
    parts = urlsplit(url)
    return parts.path, dict(parse_qsl(parts.query))


async def _prepare(client: AsyncClient, account: Account, *tracks) -> list[dict]:
    response = await client.post(
        FILES, headers=account.headers, json={"track_ids": [str(track) for track in tracks]}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_originals_are_ready_with_a_signed_address(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    await playable(app, lena, ALL_FORMATS)
    eisfeld, treibeis, driftlinie = (track.id for track in data["tracks"])
    (tmp_path / f"{treibeis}.flac").unlink()
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(
            update(AudioFile)
            .where(AudioFile.id == data["originals"][driftlinie])
            .values(original_status=OriginalStatus.SUPERSEDED)
        )

    ready, gone, unoriginal = await _prepare(client, lena, eisfeld, treibeis, driftlinie)
    [unknown] = await _prepare(client, lena, uuid.uuid4())
    path, params = _media(ready["url"])
    downloaded = await client.get(path, params=params)
    four = await client.post(
        FILES, headers=lena.headers, json={"track_ids": [str(uuid.uuid4())] * 4}
    )

    assert ready["status"] == "ready" and ready["expires_at"]
    assert ready["file_key"] == f"{data['originals'][eisfeld]}-original"
    assert downloaded.content == str(eisfeld).encode()
    assert downloaded.headers["content-length"] == str(len(str(eisfeld)))
    assert (gone["status"], gone["reason"]) == ("unavailable", "missing_file")
    assert (unoriginal["status"], unoriginal["reason"]) == ("unavailable", "no_original")
    assert (unknown["status"], unknown["reason"]) == ("unavailable", "unknown_track")
    assert four.status_code == 422


@pytest.mark.scenario("offline > Offline quality > Different offline quality")
async def test_a_transcode_is_preparing_until_it_is_complete(
    app: FastAPI, client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    ffmpeg = fake_ffmpeg(monkeypatch, tmp_path)
    await playable(app, lena, ALL_FORMATS)
    await bitrates(client, lena, "original", "256")
    track = data["tracks"][0].id

    [waiting] = await _prepare(client, lena, track)
    await eventually(ffmpeg.started)
    [running] = await _prepare(client, lena, track)
    ffmpeg.finish()

    async with app.state.sessionmaker() as session:
        entry_id = await session.scalar(select(TranscodeCacheEntry.id))
    await app.state.transcoder.wait(entry_id)
    [ready] = await _prepare(client, lena, track)
    path, params = _media(ready["url"])
    downloaded = await client.get(path, params=params)

    assert waiting == running and waiting["status"] == "preparing" and waiting["url"] is None
    assert ready["status"] == "ready"
    assert ready["file_key"] == f"{data['originals'][track]}-aac-256"
    assert downloaded.headers["content-length"] == str(len(downloaded.content))
    assert len(ffmpeg.started()) == 1


async def test_a_failed_transcode_is_unavailable(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, lena = await _people(client)
    data = await library(app, tmp_path)
    await playable(app, lena, ALL_FORMATS)
    await bitrates(client, lena, "original", "256")
    track = data["tracks"][0].id
    async with app.state.sessionmaker() as session, session.begin():
        session.add(
            TranscodeCacheEntry(
                variant_key=f"transcode:{data['originals'][track]}:aac-256:-",
                kind="transcode",
                audio_file_id=data["originals"][track],
                format=AudioFormat.AAC.value,
                bitrate_kbps=256,
                status=CacheStatus.FAILED,
                path="00/failed.m4a",
                created_at=utcnow() - timedelta(seconds=5),
            )
        )

    [result] = await _prepare(client, lena, track)

    assert (result["status"], result["reason"]) == ("unavailable", "transcode_failed")


async def test_tracks_are_read_only_from_marks_of_this_device(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    admin, lena = await _people(client)
    data = await library(app, tmp_path)
    shared = await playlist(client, admin, "Abendprogramm", data["tracks"], "shared")
    other = await sign_in(client, "lena")
    await mark(client, other, "playlist", shared)

    response = await client.get(f"{MARKS}/playlist/{shared}/tracks", headers=lena.headers)

    assert (response.status_code, response.json()) == (404, {"detail": "unknown_target"})


# --- listeners first --------------------------------------------------------------------------


@pytest.mark.scenario("offline > Downloading in the background > Others are listening")
async def test_a_listener_does_not_wait_for_offline_transcodes(
    app: FastAPI, client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, lena = await _people(client)
    data = await library(app, tmp_path)
    ffmpeg = fake_ffmpeg(monkeypatch, tmp_path)
    for account in (admin, lena):
        await playable(app, account, ALL_FORMATS)
        await bitrates(client, account, "128", "256")
    # A list of five tracks is being prepared for Lena's computer (two transcodes at a time).
    listed = [track.id for track in [*data["tracks"], *data["others"]]]
    for start in (0, 3):
        answers = await _prepare(client, lena, *listed[start : start + 3])
        assert {answer["status"] for answer in answers} == {"preparing"}
    await eventually(ffmpeg.started)

    await client.post(
        f"{API}/playback/queue", headers=admin.headers, json={"ids": [str(listed[4])]}
    )
    async with app.state.sessionmaker() as session:
        entry = await session.scalar(select(PlayQueueEntry.id))
    signed = await client.post(
        f"{API}/playback/urls", headers=admin.headers, json={"entry_ids": [str(entry)]}
    )
    await eventually(lambda: len(ffmpeg.started()) == 2)
    async with app.state.sessionmaker() as session:
        rows = list(await session.scalars(select(TranscodeCacheEntry.bitrate_kbps)))

    assert signed.json()[0]["url"]
    # The listener's runs beside one of the offline ones; the others have not even a row.
    assert ffmpeg.sources()[1] == str(tmp_path / f"{listed[4]}.flac")
    assert sorted(rows) == [128, 256]
    ffmpeg.finish()


def _transcoders(app: FastAPI) -> tuple[Transcoder, Transcoder]:
    """Two server processes that share the database and the cache."""
    return tuple(
        Transcoder(app.state.sessionmaker, app.state.settings.model_copy()) for _ in range(2)
    )


async def test_a_listener_starts_a_waiting_transcode_at_once(
    app: FastAPI, tmp_path: Path, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = await library(app, tmp_path)
    ffmpeg = fake_ffmpeg(monkeypatch, tmp_path)
    first, second = (data["originals"][track.id] for track in data["tracks"][:2])
    offline, listener = _transcoders(app)
    try:
        assert await offline.ensure(first, AAC_256, background=True) is None
        await eventually(ffmpeg.started)
        assert await offline.ensure(second, AAC_256, background=True) is None
        assert await offline.ensure(second, AAC_256, background=True) is None

        started = await listener.ensure(second, AAC_256)
        await eventually(lambda: len(ffmpeg.started()) == 2)
        ffmpeg.finish()
        await listener.wait(started.id)
        for task in list(offline._queued.values()):
            await task
        ready = await offline.ensure(second, AAC_256, background=True)

        # The waiting request found the row at its turn and ran nothing.
        assert (offline.ffmpeg_runs, listener.ffmpeg_runs) == (1, 1)
        assert ready.id == started.id and ready.status == CacheStatus.READY
    finally:
        await offline.aclose()
        await listener.aclose()


async def test_one_slot_and_closing_leave_waiting_transcodes_without_a_row(
    app: FastAPI, tmp_path: Path, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = await library(app, tmp_path)
    ffmpeg = fake_ffmpeg(monkeypatch, tmp_path)
    settings = app.state.settings.model_copy(update={"transcode_parallel": 1})
    transcoder = Transcoder(app.state.sessionmaker, settings)
    for track in data["tracks"]:
        await transcoder.ensure(data["originals"][track.id], AAC_256, background=True)
    await eventually(ffmpeg.started)

    await transcoder.aclose()

    async with app.state.sessionmaker() as session:
        rows = list(await session.scalars(select(TranscodeCacheEntry.audio_file_id)))
    assert rows == [data["originals"][data["tracks"][0].id]]
    assert len(ffmpeg.started()) == 1
