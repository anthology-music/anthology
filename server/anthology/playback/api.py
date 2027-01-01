"""REST routes of playback (spec: playback): the queue of the requesting device (or of the zone
it controls, spec: Remote control), media URLs and the signed media endpoint for originals
(spec: sync-protocol, Signed media URLs)."""

import asyncio
import os
import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.api.deps import CurrentSession, MediaAccess, PlayerSession
from anthology.core.media_urls import PLAYER_PATH, ticket
from anthology.db import get_session
from anthology.db.types import utcnow
from anthology.library import service as library
from anthology.library.models import OriginalStatus, Track
from anthology.personal_data import playlists
from anthology.personal_data import service as personal
from anthology.playback import delivery, service, streams
from anthology.playback.media import MEDIA_TYPES
from anthology.playback.schemas import (
    MediaUrl,
    MoveIn,
    PlayerAddress,
    PlayerEntry,
    PlayerTicket,
    ProgressIn,
    ProgressOut,
    QueueEntry,
    QueuePage,
    ReturnIn,
    ReturnOut,
    SkipIn,
    SkipOut,
    StartIn,
    StartOut,
    StateIn,
    TakeoverIn,
    TakeoverOut,
    UrlsIn,
)
from anthology.transcoding import service as transcoding
from anthology.transcoding.delivery import Variant
from anthology.transcoding.models import CacheStatus
from anthology.users.service import SessionInfo

router = APIRouter(tags=["playback"])

Session = Annotated[AsyncSession, Depends(get_session)]

CACHE_HEADERS = {"Cache-Control": "private, max-age=3600"}
MAX_PAGE = 500


def _deliverer(request: Request) -> delivery.Deliverer:
    state = request.app.state
    return delivery.Deliverer(
        request.app.url_path_for,
        state.media_signer.sign,
        state.transcoder,
        state.settings.media_url_client_ttl_seconds,
    )


def _ticket(request: Request, session: CurrentSession) -> str:
    return ticket(
        request.app.state.media_signer,
        PLAYER_PATH,
        session.user_id,
        session.user_device_id,
        request.app.state.settings.media_key_overlap_seconds,
    )


def _invalid(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as error:
        raise _invalid("invalid_id") from error


def _entry_id(value: str) -> int:
    if not value.isdigit():
        raise _invalid("invalid_id")
    return int(value)


async def _queue(session: AsyncSession, current: CurrentSession):
    """The queue this device's commands act on (the zone's while it controls one)."""
    return await service.controlled_queue(
        session, current.user_id, current.user_device_id, current.device_id
    )


@router.post("/playback/queue")
async def start(session: Session, current: CurrentSession, body: StartIn) -> StartOut:
    """Play tracks (spec: playback, Starting playback)."""
    ids = [_uuid(value) for value in body.ids] if body.ids is not None else None
    rule = body.rule.model_dump() if body.rule is not None else None
    start_track = _uuid(body.start) if body.start else None
    if rule is not None:
        for name in ("release_id", "artist_id", "playlist_id"):
            if rule.get(name):
                _uuid(rule[name])
        if rule["list"] == "playlist":
            # Only a playlist the user may see (spec: personal-data, Private playlist).
            try:
                await playlists.get(session, _uuid(rule["playlist_id"]), current.user_id)
            except playlists.NotFound as error:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_playlist") from error
    queue = await _queue(session, current)
    started = await service.start(
        session, queue, mode=body.mode, ids=ids, rule=rule, start_track=start_track
    )
    await session.commit()
    return StartOut(entries=started.entries, shortened=started.shortened)


@router.post("/playback/queue/takeover")
async def takeover(session: Session, current: CurrentSession, body: TakeoverIn) -> TakeoverOut:
    """Replace this device's queue with the one its app kept without a connection (spec:
    offline, Return to the server)."""
    queue = await service.takeover(
        session,
        current.user_id,
        current.user_device_id,
        current.device_id,
        track_ids=[_uuid(value) for value in body.track_ids],
        current=body.current,
        position_ms=body.position_ms,
        playing=body.playing,
        counted=body.counted,
    )
    await session.commit()
    entry_id = queue.current_entry_id
    return TakeoverOut(
        generation=str(queue.generation),
        current_entry_id=str(entry_id) if entry_id is not None else None,
    )


@router.put("/playback/state", status_code=status.HTTP_204_NO_CONTENT)
async def set_state(session: Session, current: CurrentSession, body: StateIn) -> None:
    """The client's report of the current entry, its position and whether it plays."""
    entry_id = _entry_id(body.current_entry_id) if body.current_entry_id is not None else None
    queue = await _queue(session, current)
    try:
        await service.set_state(
            session,
            queue,
            current_entry_id=entry_id,
            position_ms=body.position_ms,
            playing=body.playing,
            counted=bool(body.counted),
        )
    except service.QueueError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_entry") from error
    await session.commit()


@router.post("/playback/skip")
async def skip(session: Session, current: CurrentSession, body: SkipIn) -> SkipOut:
    """Next (``by`` = 1) or previous (-1) entry of the queue, from its start. With
    ``from_entry_id``, only if that entry is still the current one."""
    from_id = _entry_id(body.from_entry_id) if body.from_entry_id is not None else None
    queue = await _queue(session, current)
    entry_id = await service.skip(
        session,
        queue,
        body.by,
        position_ms=body.position_ms,
        playing=body.playing,
        from_entry_id=from_id,
    )
    await session.commit()
    return SkipOut(current_entry_id=str(entry_id) if entry_id is not None else None)


@router.delete("/playback/queue/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(session: Session, current: CurrentSession, entry_id: str) -> None:
    queue = await _queue(session, current)
    try:
        await service.remove(session, queue, _entry_id(entry_id))
    except service.QueueError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_entry") from error
    await session.commit()


@router.post("/playback/queue/entries/{entry_id}/move", status_code=status.HTTP_204_NO_CONTENT)
async def move(session: Session, current: CurrentSession, entry_id: str, body: MoveIn) -> None:
    after = _entry_id(body.after) if body.after is not None else None
    queue = await _queue(session, current)
    try:
        await service.move(session, queue, _entry_id(entry_id), after)
    except service.QueueError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_entry") from error
    await session.commit()


@router.delete("/playback/queue", status_code=status.HTTP_204_NO_CONTENT)
async def clear(session: Session, current: CurrentSession) -> None:
    await service.clear(session, await _queue(session, current))
    await session.commit()


@router.post("/playback/urls")
async def urls(
    request: Request, session: Session, current: CurrentSession, body: UrlsIn
) -> list[MediaUrl]:
    """Signed URLs (valid for an hour at most) of what this device receives for queue entries:
    the original or a transcode (spec: transcoding). Transcodes are started here, so the next
    entry is ready before it plays (spec: Prepared next track)."""
    ids = [_entry_id(value) for value in body.entry_ids]
    missing = {i: MediaUrl(entry_id=str(i), url=None, expires_at=None, format=None) for i in ids}
    queue = await service.find_queue(session, current.user_id, current.device_id)
    if queue is None:
        return list(missing.values())
    deliverer = _deliverer(request)
    expires_at = utcnow() + timedelta(seconds=deliverer.client_ttl)
    found = await service.addresses(
        session,
        deliverer,
        queue.id,
        ids,
        user_id=current.user_id,
        user_device_id=current.user_device_id,
        device_id=current.device_id,
    )
    result = []
    for entry_id in ids:
        address = found.get(entry_id)
        if address is None:
            result.append(missing[entry_id])
            continue
        result.append(
            MediaUrl(
                entry_id=str(entry_id),
                url=address.url,
                expires_at=expires_at,
                format=address.choice.format,
                transcoded=address.choice.variant is not None,
                file_key=address.choice.file_key,
            )
        )
    return result


@router.post("/playback/player-ticket")
async def player_ticket(request: Request, current: CurrentSession) -> PlayerTicket:
    """The first access of the Android app's player (spec: playback, Access of the app's
    player)."""
    return PlayerTicket(ticket=_ticket(request, current))


@router.post(PLAYER_PATH.removeprefix("/api/v1"))
async def progress(
    request: Request, session: Session, player: PlayerSession, body: ProgressIn
) -> ProgressOut:
    """The one request of the Android app's player: it reports or skips, and learns the
    current and the next entry of its device's queue (spec: playback, Access of the app's
    player)."""
    entry_id = _entry_id(body.entry_id) if body.entry_id is not None else None
    stored = {_entry_id(key): value for key, value in body.stored.items()}
    found = await service.progress(
        session,
        player.user_id,
        player.user_device_id,
        player.device_id,
        entry_id=entry_id,
        by=body.by,
        position_ms=body.position_ms,
        playing=body.playing,
        play_id=body.play_id,
    )
    # Nothing is locked while the addresses are made: a transcode writes its own rows.
    await session.commit()
    return await _player_answer(request, session, player, found, body.addresses, stored)


async def _player_answer(
    request: Request,
    session: AsyncSession,
    player: SessionInfo,
    found: service.Progress,
    addresses: list[str],
    stored: dict[int, str],
) -> ProgressOut:
    wanted = {"current": found.current_id, "next": found.next_id}
    ids = [value for value in wanted.values() if value is not None]
    deliverer = _deliverer(request)
    tracks = await service.entry_tracks(session, found.queue_id, ids) if ids else {}
    rows = await streams.track_rows(session, list(tracks.values()))
    files = (
        await service.player_files(
            session,
            deliverer,
            found.queue_id,
            ids,
            asked=[wanted[name] for name in wanted if name in addresses and wanted[name]],
            stored=stored,
            user_id=player.user_id,
            user_device_id=player.user_device_id,
            device_id=player.device_id,
        )
        if ids
        else {}
    )

    def entry(entry_id: int | None) -> PlayerEntry | None:
        row = rows.get(tracks.get(entry_id))
        if row is None:
            return None
        track = streams.library_track(row)
        file = files.get(entry_id)
        return PlayerEntry(
            id=str(entry_id),
            track_id=str(tracks[entry_id]),
            file_key=file.file_key if file else None,
            title=track.title,
            artist=track.artist,
            album=track.album,
            duration_ms=track.duration_ms,
            image=PlayerAddress(
                url=deliverer.image_url(track.cover, player.user_id, player.user_device_id),
                expires_in=deliverer.client_ttl,
            )
            if track.cover
            else None,
            address=PlayerAddress(url=file.url, expires_in=deliverer.client_ttl)
            if file and file.url
            else None,
        )

    return ProgressOut(
        current=entry(found.current_id),
        next=entry(found.next_id),
        position_ms=found.position_ms,
        zone=found.zone,
        ticket=_ticket(request, player),
        queue_version=found.queue_version,
    )


def _cursor(value: str) -> tuple[int, int]:
    position, _, entry_id = value.partition(".")
    if not (position.isdigit() and entry_id.isdigit()):
        raise _invalid("invalid_cursor")
    return int(position), int(entry_id)


@router.get("/playback/player/queue")
async def player_queue(
    request: Request,
    session: Session,
    player: PlayerSession,
    after: str | None = None,
    from_entry_id: Annotated[str | None, Query(alias="from")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = MAX_PAGE,
) -> QueuePage:
    """One page of the device's own queue for the copy the app keeps: from the entry ``from``
    on, ``after`` the ``next_after`` of the page before, or from the start (spec: playback,
    Access of the app's player)."""
    # Locked, so that the version and the entries of a page belong together.
    queue = await service.queue_of(session, player.user_id, player.device_id)
    try:
        page, following = await service.entry_page(
            session,
            queue,
            after=_cursor(after) if after is not None else None,
            from_entry_id=_entry_id(from_entry_id) if from_entry_id is not None else None,
            limit=limit,
        )
    except service.QueueError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_entry") from error
    rows = await streams.track_rows(session, [track_id for _entry, track_id in page])
    entries = []
    for entry_id, track_id in page:
        if track_id not in rows:
            continue
        track = streams.library_track(rows[track_id])
        entries.append(
            QueueEntry(
                id=str(entry_id),
                track_id=str(track_id),
                recording_id=track.recording_id,
                title=track.title,
                artist=track.artist,
                album=track.album,
                duration_ms=track.duration_ms,
                cover=track.cover,
            )
        )
    current = queue.current_entry_id
    answer = QueuePage(
        generation=str(queue.generation),
        queue_version=queue.version,
        current_entry_id=str(current) if current is not None else None,
        entries=entries,
        next_after=f"{following[0]}.{following[1]}" if following else None,
        ticket=_ticket(request, player),
    )
    await session.commit()
    return answer


@router.post("/playback/player/return")
async def player_return(
    request: Request, session: Session, player: PlayerSession, body: ReturnIn
) -> ReturnOut:
    """What the app's player did without a connection: its plays, and where it is or its whole
    queue (spec: offline, Return to the server). Sending it again does no harm."""
    at = body.at
    entry_id = _entry_id(at.entry_id) if at is not None else None
    at_track = _uuid(at.track_id) if at is not None else None
    track_ids = [_uuid(value) for value in body.queue.track_ids] if body.queue else []
    zone_id, queue = await service.lock_player(
        session, player.user_id, player.user_device_id, player.device_id
    )
    # Before the queue is touched: the plays carry the times at which they happened.
    await personal.add_offline_plays(
        session, player.user_id, player.device_id, body.plays, client_now=body.now
    )
    gone = False
    if body.queue is not None:
        # The device lets go of a zone, which plays on.
        queue = await service.takeover(
            session,
            player.user_id,
            player.user_device_id,
            player.device_id,
            track_ids=track_ids,
            current=body.queue.current,
            position_ms=body.queue.position_ms,
            playing=body.queue.playing,
            counted=False,
        )
        zone_id = None
    elif at is not None and zone_id is None:
        gone = await service.resume(
            session,
            queue,
            generation=at.generation,
            entry_id=entry_id,
            track_id=at_track,
            position_ms=at.position_ms,
            playing=at.playing,
            play_id=at.play_id,
        )
    found = (
        service.Progress(zone=True)
        if zone_id is not None
        else await service.player_state(session, queue)
    )
    await session.commit()
    answer = await _player_answer(request, session, player, found, [], {})
    return ReturnOut(**answer.model_dump(), entry_gone=gone)


@router.get("/media/transcodes/{track_id}/{variant}", name="media_transcode", response_model=None)
async def media_transcode(
    request: Request, session: Session, _grant: MediaAccess, track_id: str, variant: str
) -> FileResponse | StreamingResponse:
    """A transcode of a track's original: complete with range requests, or streamed while
    FFmpeg writes it (spec: transcoding, Streaming while transcoding)."""
    wanted = Variant.parse(variant)
    track = await session.get(Track, _uuid(track_id))
    original = await library.active_original(session, track.recording_id) if track else None
    if wanted is None or original is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_transcode")
    transcoder = request.app.state.transcoder
    try:
        entry = await transcoder.ensure(original.id, wanted)
        if entry.status == CacheStatus.READY:
            # The copy with this track's context tags, if the tagger wrote it in time.
            copy = await transcoder.tagged(entry, track.id)
            if copy is not None and await asyncio.to_thread(transcoder.file(copy).is_file):
                return FileResponse(
                    transcoder.file(copy), media_type="audio/mp4", headers=CACHE_HEADERS
                )
            path = transcoder.file(entry)
            if await asyncio.to_thread(path.is_file):
                return FileResponse(path, media_type="audio/mp4", headers=CACHE_HEADERS)
            await transcoder.forget(entry)
            entry = await transcoder.ensure(original.id, wanted)
    except transcoding.TranscodeFailed as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="transcode_failed") from error
    return StreamingResponse(
        transcoder.follow(entry), media_type="audio/mp4", headers={"Cache-Control": "no-store"}
    )


@router.get("/media/originals/{audio_file_id}", name="media_original")
async def media_original(session: Session, _grant: MediaAccess, audio_file_id: str) -> FileResponse:
    """The bytes of an active original, with range requests (spec: playback, Playback on this
    device). Every signed-in user may play every library item; the grant is checked by
    ``MediaAccess`` (signature, expiry, revocation)."""
    audio_file = await library.get_audio_file(session, _uuid(audio_file_id))
    if audio_file is None or audio_file.original_status != OriginalStatus.ACTIVE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_original")
    if not await asyncio.to_thread(os.path.isfile, audio_file.path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="missing_file")
    return FileResponse(
        audio_file.path,
        media_type=MEDIA_TYPES.get(audio_file.format, "application/octet-stream"),
        headers={"Cache-Control": "private, max-age=3600"},
    )
