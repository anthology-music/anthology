"""Favorites and play history (spec: personal-data, Favorites, Play history, Imported play
counts; spec: offline, Plays and favorites without a connection).

Favorites are personal (scope ``user``). Plays are counted by the server from the positions
its play queues receive (devices every few seconds, zone players while they play): once the
current entry reaches half its track or four minutes, the play is recorded once for that entry,
with ``PlayStats`` maintained in the same transaction.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import case, delete, event, exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from anthology.core.changes import (
    ChangeOperation,
    ChangeScope,
    add_change_listener,
    record_change,
)
from anthology.db.types import utcnow
from anthology.library.models import Artist, Recording, Release, Track
from anthology.personal_data.models import (
    Favorite,
    FavoriteState,
    FavoriteTarget,
    PlayHistory,
    PlayStats,
)
from anthology.personal_data.schemas import OfflineFavorite, OfflinePlay
from anthology.playback import service as playback
from anthology.playback.models import PlayQueue, PlayQueueEntry
from anthology.works.models import Work

FAVORITE = "favorite"
PLAY = "play"
# A play counts after half the track or four minutes, whichever comes first.
THRESHOLD_MS = 4 * 60 * 1000
TARGETS = {
    FavoriteTarget.RECORDING: Recording,
    FavoriteTarget.RELEASE: Release,
    FavoriteTarget.ARTIST: Artist,
    FavoriteTarget.WORK: Work,
}


class UnknownTarget(LookupError):
    pass


def _insert(session: AsyncSession):
    return pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert


def favorite_id(user_id: uuid.UUID, target_type: FavoriteTarget, target_id: uuid.UUID):
    """Change entries name a favorite by one UUID."""
    return uuid.uuid5(target_id, f"{user_id}:{target_type.value}")


async def set_favorite(
    session: AsyncSession,
    user_id: uuid.UUID,
    target_type: FavoriteTarget,
    target_id: uuid.UUID,
    favorite: bool,
    *,
    changed_at: datetime | None = None,
) -> bool:
    """Mark or unmark at ``changed_at`` (default: now), unless the user changed it later;
    returns whether anything changed."""
    if await session.get(TARGETS[target_type], target_id) is None:
        raise UnknownTarget(target_id)
    # The last change of the user, removals too. In one statement, so that two changes of the
    # same favorite cannot both think they are the later one.
    state = _insert(session)(FavoriteState).values(
        user_id=user_id,
        target_type=target_type,
        target_id=target_id,
        favorite=favorite,
        changed_at=changed_at or utcnow(),
    )
    latest = await session.execute(
        state.on_conflict_do_update(
            index_elements=["user_id", "target_type", "target_id"],
            set_={"favorite": state.excluded.favorite, "changed_at": state.excluded.changed_at},
            where=FavoriteState.changed_at <= state.excluded.changed_at,
        ).returning(FavoriteState.user_id)
    )
    if latest.first() is None:
        return False
    row = await session.get(Favorite, (user_id, target_type, target_id))
    if favorite == (row is not None):
        return False
    if favorite:
        session.add(
            Favorite(
                user_id=user_id,
                target_type=target_type,
                target_id=target_id,
                created_at=changed_at or utcnow(),
            )
        )
        operation = ChangeOperation.INSERT
    else:
        await session.delete(row)
        operation = ChangeOperation.DELETE
    await session.flush()
    await record_change(
        session,
        entity_type=FAVORITE,
        entity_id=favorite_id(user_id, target_type, target_id),
        operation=operation,
        scope=ChangeScope.USER,
        owner_user_id=user_id,
    )
    return True


# --- what happened without a connection -------------------------------------------------------


def server_time(at: datetime, client_now: datetime, now: datetime) -> datetime:
    """A time of the client's clock as a time of the server's, never in the future (design of
    change offline-sync, Clocks)."""
    try:
        return min(at + (now - client_now), now)
    except OverflowError:
        return now


async def add_offline_plays(
    session: AsyncSession,
    user_id: uuid.UUID,
    device_id: uuid.UUID,
    plays: Sequence[OfflinePlay],
    *,
    client_now: datetime,
) -> None:
    """Plays an app counted itself (spec: offline, Plays and favorites without a connection).
    Each is added once: by its ID, and not if the server counted it from the device's queue."""
    now = utcnow()
    counted = await playback.counted_entry(session, user_id, device_id)
    for play in plays:
        if counted is not None and play.entry_id == str(counted):
            continue
        track = await session.get(Track, play.track_id)
        if track is not None:
            recording_id = track.recording_id
        elif await session.get(Recording, play.recording_id) is not None:
            recording_id = play.recording_id
        else:
            continue
        await _add_play(
            session,
            user_id,
            track.id if track is not None else None,
            recording_id,
            server_time(play.played_at, client_now, now),
            device_id=device_id,
            client_id=play.id,
        )


async def change_favorites(
    session: AsyncSession,
    user_id: uuid.UUID,
    changes: Sequence[OfflineFavorite],
    *,
    client_now: datetime,
) -> None:
    """Favorite changes an app kept, each with its time; the later change wins."""
    now = utcnow()
    for change in changes:
        try:
            await set_favorite(
                session,
                user_id,
                change.target_type,
                change.target_id,
                change.favorite,
                changed_at=server_time(change.changed_at, client_now, now),
            )
        except UnknownTarget:
            continue  # deleted meanwhile


# --- plays ------------------------------------------------------------------------------------


def threshold(duration_ms: int) -> int:
    return min(duration_ms // 2, THRESHOLD_MS) if duration_ms > 0 else THRESHOLD_MS


async def record_play(
    session: AsyncSession,
    user_id: uuid.UUID,
    track_id: uuid.UUID,
    *,
    device_id: uuid.UUID | None = None,
    output_zone_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
) -> None:
    track = await session.get(Track, track_id)
    if track is None:
        return
    await _add_play(
        session,
        user_id,
        track.id,
        track.recording_id,
        utcnow(),
        device_id=device_id,
        output_zone_id=output_zone_id,
        client_id=client_id,
    )


async def _add_play(
    session: AsyncSession,
    user_id: uuid.UUID,
    track_id: uuid.UUID | None,
    recording_id: uuid.UUID,
    played_at: datetime,
    *,
    device_id: uuid.UUID | None,
    output_zone_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
) -> None:
    """History, statistics and change entry of one play; nothing for a ``client_id`` of the
    user that is in the history."""
    added = await session.execute(
        _insert(session)(PlayHistory)
        .values(
            user_id=user_id,
            device_id=device_id,
            output_zone_id=output_zone_id,
            track_id=track_id,
            recording_id=recording_id,
            played_at=played_at,
            client_id=client_id,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "client_id"])
        .returning(PlayHistory.id)
    )
    play_id = added.scalar_one_or_none()
    if play_id is None:
        return
    stats = _insert(session)(PlayStats).values(
        user_id=user_id,
        recording_id=recording_id,
        play_count=1,
        imported_count=0,
        last_played_at=played_at,
    )
    # An older play that arrives later does not move the last one back.
    latest = case(
        (PlayStats.last_played_at > stats.excluded.last_played_at, PlayStats.last_played_at),
        else_=stats.excluded.last_played_at,
    )
    await session.execute(
        stats.on_conflict_do_update(
            index_elements=["user_id", "recording_id"],
            set_={"play_count": PlayStats.play_count + 1, "last_played_at": latest},
        )
    )
    await record_change(
        session,
        entity_type=PLAY,
        entity_id=uuid.UUID(int=play_id),
        operation=ChangeOperation.INSERT,
        scope=ChangeScope.USER,
        owner_user_id=user_id,
    )


async def add_imported_count(
    session: AsyncSession, user_id: uuid.UUID, recording_id: uuid.UUID, count: int
) -> None:
    """Plays counted by another application: added to the count, no history (spec: Imported
    play counts)."""
    await session.execute(
        _insert(session)(PlayStats)
        .values(user_id=user_id, recording_id=recording_id, play_count=0, imported_count=count)
        .on_conflict_do_update(
            index_elements=["user_id", "recording_id"],
            set_={"imported_count": PlayStats.imported_count + count},
        )
    )


async def play_count(session: AsyncSession, user_id: uuid.UUID, recording_id: uuid.UUID) -> int:
    stats = await session.get(PlayStats, (user_id, recording_id))
    return stats.play_count + stats.imported_count if stats else 0


async def _position(session: AsyncSession, queue: PlayQueue, play_id: uuid.UUID | None) -> None:
    """Count the current entry's play once it passed the threshold (a queue listener). An app
    that may count it itself names the play, so that both count it as one (spec: offline, Plays
    and favorites without a connection)."""
    entry_id = queue.current_entry_id
    if entry_id is None or queue.counted_entry_id == entry_id:
        return
    user_id = queue.user_id or queue.controlled_by
    if user_id is None:
        return
    row = (
        await session.execute(
            select(PlayQueueEntry.track_id, Recording.duration_ms)
            .join(Track, Track.id == PlayQueueEntry.track_id)
            .join(Recording, Recording.id == Track.recording_id)
            .where(PlayQueueEntry.id == entry_id)
        )
    ).first()
    if row is None or queue.position_ms < threshold(row.duration_ms):
        return
    queue.counted_entry_id = entry_id
    await record_play(
        session,
        user_id,
        row.track_id,
        device_id=queue.device_id,
        output_zone_id=queue.output_zone_id,
        client_id=play_id,
    )


playback.on_position(_position)


# --- states of deleted targets ----------------------------------------------------------------

_CHANGED = "personal_data.favorite_targets"
_CHUNK = 500
_ENTITIES = {target.value: model for target, model in TARGETS.items()}


def _collect(session: AsyncSession, entity_type: str, entity_ids: list[uuid.UUID]) -> None:
    if entity_type in _ENTITIES:
        changed = session.info.setdefault(_CHANGED, {})
        changed.setdefault(FavoriteTarget(entity_type), set()).update(entity_ids)


def _remove_states(session: Session) -> None:
    """Before the commit: the last changes of favorites go with their deleted targets
    (synchronous: ``before_commit``)."""
    for target_type, ids in session.info.pop(_CHANGED, {}).items():
        model = TARGETS[target_type]
        ids = list(ids)
        for start in range(0, len(ids), _CHUNK):
            session.execute(
                delete(FavoriteState)
                .where(
                    FavoriteState.target_type == target_type,
                    FavoriteState.target_id.in_(ids[start : start + _CHUNK]),
                    ~exists().where(model.id == FavoriteState.target_id),
                )
                .execution_options(synchronize_session=False)
            )


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    _remove_states(session)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_CHANGED, None)


add_change_listener(_collect)
