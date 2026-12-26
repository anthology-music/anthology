"""Offline content (spec: offline; design of change offline-sync): the marks of an account on a
device, what they contain, and preparing the files.

Change entries ``offline_mark`` have the scope ``device`` with owner and device; the scope alone
only compares the device, so the stream reads by user device. Marks of a deleted album or
playlist, or of a playlist that is no longer shared with the user, are removed in the
transaction that causes it.
"""

import asyncio
import base64
import binascii
import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import and_, delete, event, exists, insert, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from anthology.core.changes import (
    ChangeLog,
    ChangeOperation,
    ChangeScope,
    add_change_listener,
    record_change,
)
from anthology.db.types import utcnow
from anthology.library import service as library
from anthology.library import streams as library_streams
from anthology.library.models import Release, Track
from anthology.library.schemas import LibraryTrackRow
from anthology.offline.models import MarkTarget, OfflineMark
from anthology.offline.schemas import OfflineFile, OfflineTrack, OfflineTracks
from anthology.personal_data import playlists
from anthology.personal_data.models import Playlist, Visibility
from anthology.playback import delivery
from anthology.transcoding import service as transcoding
from anthology.transcoding.models import CacheStatus
from anthology.users import service as users
from anthology.users.models import DeviceType, UserDevice
from anthology.users.service import SessionInfo

MARK = "offline_mark"


class UnknownTarget(LookupError):
    """No such album or playlist for this user (or no mark of it)."""


class NotAnApp(Exception):
    """A device of the type ``web`` (spec: offline, Installed apps only). The type comes from
    the client: this is a check of consistency, not a protection."""


class InvalidCursor(ValueError):
    pass


def mark_id(user_device_id: uuid.UUID, target_type: MarkTarget, target_id: uuid.UUID) -> uuid.UUID:
    """Change entries and rows name a mark by one UUID."""
    return uuid.uuid5(target_id, f"{user_device_id}:{target_type.value}")


async def require_app(session: AsyncSession, device_id: uuid.UUID) -> None:
    if await users.device_type(session, device_id) == DeviceType.WEB:
        raise NotAnApp(device_id)


async def target(
    session: AsyncSession,
    user_id: uuid.UUID,
    target_type: MarkTarget,
    target_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Release | Playlist:
    """The album or playlist, if the user may see it."""
    if target_type == MarkTarget.RELEASE:
        release = await library.get_release(session, target_id, lock=lock)
        if release is None:
            raise UnknownTarget(target_id)
        return release
    try:
        return await playlists.get(session, target_id, user_id, lock=lock)
    except playlists.NotFound as error:
        raise UnknownTarget(target_id) from error


async def find_mark(
    session: AsyncSession,
    user_device_id: uuid.UUID,
    target_type: MarkTarget,
    target_id: uuid.UUID,
) -> OfflineMark | None:
    return await session.get(
        OfflineMark, (user_device_id, target_type, target_id), populate_existing=True
    )


async def _changed(
    session: AsyncSession,
    current: SessionInfo,
    target_type: MarkTarget,
    target_id: uuid.UUID,
    operation: ChangeOperation,
) -> None:
    await record_change(
        session,
        entity_type=MARK,
        entity_id=mark_id(current.user_device_id, target_type, target_id),
        operation=operation,
        scope=ChangeScope.DEVICE,
        owner_user_id=current.user_id,
        device_id=current.device_id,
    )


async def mark(
    session: AsyncSession, current: SessionInfo, target_type: MarkTarget, target_id: uuid.UUID
) -> None:
    await require_app(session, current.device_id)
    # Locked, so that it cannot be deleted or become private at the same moment.
    await target(session, current.user_id, target_type, target_id, lock=True)
    upsert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    added = await session.execute(
        upsert(OfflineMark)
        .values(
            user_device_id=current.user_device_id,
            target_type=target_type,
            target_id=target_id,
            created_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["user_device_id", "target_type", "target_id"])
    )
    if added.rowcount:
        await _changed(session, current, target_type, target_id, ChangeOperation.INSERT)


async def unmark(
    session: AsyncSession, current: SessionInfo, target_type: MarkTarget, target_id: uuid.UUID
) -> None:
    await require_app(session, current.device_id)
    await target(session, current.user_id, target_type, target_id)
    removed = await session.execute(
        delete(OfflineMark).where(
            OfflineMark.user_device_id == current.user_device_id,
            OfflineMark.target_type == target_type,
            OfflineMark.target_id == target_id,
        )
    )
    if removed.rowcount:
        await _changed(session, current, target_type, target_id, ChangeOperation.DELETE)


# --- the tracks of a mark ---------------------------------------------------------------------


def _hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()[:32]


def _cursor(key: list) -> str:
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode()


def _read_cursor(target_type: MarkTarget, value: str) -> tuple:
    try:
        key = json.loads(base64.urlsafe_b64decode(value.encode()))
        if target_type == MarkTarget.RELEASE:
            disc, number, track_id = key
            return int(disc), int(number), uuid.UUID(track_id)
        position, entry_id = key
        return str(position), uuid.UUID(entry_id)
    except (ValueError, TypeError, AttributeError, binascii.Error) as error:
        raise InvalidCursor(value) from error


@dataclass(frozen=True)
class _Order:
    revision: str
    # (track, key of the position) of one page, plus one if there are more.
    entries: list[tuple[uuid.UUID, list]]


async def _order(
    session: AsyncSession,
    target_type: MarkTarget,
    found: Release | Playlist,
    after: tuple | None,
    limit: int,
) -> _Order:
    if target_type == MarkTarget.RELEASE:
        order = await library.release_track_order(session, found.id)
        page = await library.release_track_page(session, found.id, after, limit + 1)
        entries = [(track_id, [disc, number, str(track_id)]) for disc, number, track_id in page]
        return _Order(_hash(order), entries)
    # The count too: tracks that leave the library leave the playlist without a change of time.
    revision = _hash([found.generation, found.updated_at.isoformat(), found.entry_count])
    page = await playlists.track_page(session, found.id, after, limit + 1)
    entries = [(track_id, [position, str(entry_id)]) for track_id, position, entry_id in page]
    return _Order(revision, entries)


async def tracks(
    session: AsyncSession,
    current: SessionInfo,
    target_type: MarkTarget,
    target_id: uuid.UUID,
    *,
    after: str | None,
    limit: int,
    known: str | None,
) -> OfflineTracks:
    """One page of the tracks of a mark, with the file this device would store for each."""
    if await find_mark(session, current.user_device_id, target_type, target_id) is None:
        raise UnknownTarget(target_id)
    found = await target(session, current.user_id, target_type, target_id)
    start = _read_cursor(target_type, after) if after is not None else None
    order = await _order(session, target_type, found, start, limit)
    page = order.entries[:limit]
    rows = await _rows(session, current, page)
    next_after = _cursor(page[-1][1]) if len(order.entries) > limit else None
    version = _hash([row.model_dump(mode="json") for row in rows])
    return OfflineTracks(
        revision=order.revision,
        version=version,
        tracks=None if known == version else rows,
        next_after=next_after,
    )


async def _rows(
    session: AsyncSession, current: SessionInfo, page: list[tuple[uuid.UUID, list]]
) -> list[OfflineTrack]:
    ids = list({track_id for track_id, _key in page})
    if not ids:
        return []
    result = await session.execute(
        library_streams.TRACK_ROW.where(Track.id.in_(ids)).execution_options(populate_existing=True)
    )
    found = {
        row[0].id: LibraryTrackRow.model_validate(library_streams.track_row(row, ()).payload())
        for row in result
    }
    originals = await library.active_originals(
        session, {uuid.UUID(row.recording_id) for row in found.values()}
    )
    setting, reported = await users.offline_profile(
        session, current.user_device_id, current.device_id
    )
    formats = delivery.known_formats(reported)
    rows = []
    for track_id, key in page:
        row = found.get(track_id)
        if row is None:
            continue
        audio = originals.get(uuid.UUID(row.recording_id))
        choice = delivery.choose(audio, setting, formats) if audio is not None else None
        rows.append(
            OfflineTrack(
                **row.model_dump(exclude={"key"}),
                key=key,
                file_key=choice.file_key if choice else None,
                size_bytes=choice.size_bytes(row.duration_ms) if choice else None,
            )
        )
    return rows


# --- preparing files --------------------------------------------------------------------------


async def files(
    session: AsyncSession,
    current: SessionInfo,
    deliverer: delivery.Deliverer,
    track_ids: list[uuid.UUID],
) -> list[OfflineFile]:
    """What this device can download of ``track_ids`` now; transcodes they need are started."""
    recordings = await library.recordings_of(session, track_ids)
    originals = await library.active_originals(session, set(recordings.values()))
    setting, reported = await users.offline_profile(
        session, current.user_device_id, current.device_id
    )
    formats = delivery.known_formats(reported)
    result = []
    for track_id in track_ids:
        audio = originals.get(recordings.get(track_id))
        if audio is None:
            reason = "no_original" if track_id in recordings else "unknown_track"
            result.append(_unavailable(track_id, reason))
            continue
        choice = delivery.choose(audio, setting, formats)
        result.append(await _file(current, deliverer, track_id, choice))
    return result


def _unavailable(track_id: uuid.UUID, reason: str) -> OfflineFile:
    return OfflineFile(track_id=str(track_id), status="unavailable", reason=reason)


async def _file(
    current: SessionInfo,
    deliverer: delivery.Deliverer,
    track_id: uuid.UUID,
    choice: delivery.Choice,
) -> OfflineFile:
    if choice.variant is None:
        if not await asyncio.to_thread(os.path.isfile, choice.original_path):
            return _unavailable(track_id, "missing_file")
    else:
        transcoder = deliverer.transcoder
        try:
            # Listeners first: offline copies wait for their turn.
            entry = await deliverer.prepare(choice, background=True)
            ready = entry is not None and entry.status == CacheStatus.READY
            if ready and not await asyncio.to_thread(transcoder.file(entry).is_file):
                # Removed by hand: drop the entry and write it again.
                await transcoder.forget(entry)
                await deliverer.prepare(choice, background=True)
                ready = False
        except transcoding.TranscodeFailed:
            return _unavailable(track_id, "transcode_failed")
        if not ready:
            return OfflineFile(track_id=str(track_id), status="preparing")
    ttl = delivery.URL_TTL_SECONDS
    url = deliverer.url(
        deliverer.path(track_id, choice), current.user_id, current.user_device_id, ttl
    )
    return OfflineFile(
        track_id=str(track_id),
        status="ready",
        file_key=choice.file_key,
        url=url,
        expires_at=utcnow() + timedelta(seconds=ttl),
    )


# --- marks of deleted or hidden targets -------------------------------------------------------

_CHANGED = "offline.targets"
_TARGETS = {"release": MarkTarget.RELEASE, "playlist": MarkTarget.PLAYLIST}
_CHUNK = 500


def _collect(session: AsyncSession, entity_type: str, entity_ids: list[uuid.UUID]) -> None:
    if entity_type in _TARGETS:
        changed = session.info.setdefault(_CHANGED, {})
        changed.setdefault(_TARGETS[entity_type], set()).update(entity_ids)


def _lost(target_type: MarkTarget, ids: list[uuid.UUID]):
    """The condition of marks of ``ids`` whose target is gone or hidden from their user."""
    if target_type == MarkTarget.RELEASE:
        visible = exists().where(Release.id == OfflineMark.target_id)
    else:
        visible = exists().where(
            Playlist.id == OfflineMark.target_id,
            or_(Playlist.visibility == Visibility.SHARED, Playlist.owner_id == UserDevice.user_id),
        )
    return and_(OfflineMark.target_type == target_type, OfflineMark.target_id.in_(ids), ~visible)


def _remove_lost(session: Session) -> None:
    """Before the commit: marks of targets that no longer exist, or that their user may no
    longer see, are removed, with their change entries (synchronous: ``before_commit``)."""
    changed = session.info.pop(_CHANGED, None)
    if not changed:
        return
    now = utcnow()
    changes = []
    for target_type, ids in changed.items():
        ids = list(ids)
        for start in range(0, len(ids), _CHUNK):
            rows = session.execute(
                select(
                    OfflineMark.user_device_id,
                    OfflineMark.target_id,
                    UserDevice.user_id,
                    UserDevice.device_id,
                )
                .join(UserDevice, UserDevice.id == OfflineMark.user_device_id)
                .where(_lost(target_type, ids[start : start + _CHUNK]))
            ).all()
            for row in rows:
                session.execute(
                    delete(OfflineMark).where(
                        OfflineMark.user_device_id == row.user_device_id,
                        OfflineMark.target_type == target_type,
                        OfflineMark.target_id == row.target_id,
                    )
                )
                changes.append(
                    {
                        "entity_type": MARK,
                        "entity_id": mark_id(row.user_device_id, target_type, row.target_id),
                        "operation": ChangeOperation.DELETE,
                        "scope": ChangeScope.DEVICE,
                        "owner_user_id": row.user_id,
                        "device_id": row.device_id,
                        "changed_at": now,
                    }
                )
    if not changes:
        return
    session.execute(insert(ChangeLog), changes)
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_notify('anthology_changes', '')"))


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    _remove_lost(session)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_CHANGED, None)


add_change_listener(_collect)
