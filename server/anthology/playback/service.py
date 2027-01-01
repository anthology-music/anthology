"""Play queues (spec: playback, Play queue, Starting playback, Resume, Zone play queue).

One queue per user and device, and one per output zone, shared by everyone who controls the
zone (its change entries are shared; the streams show a queue only to who controls it).
Entries are ordered by an integer key: a new queue numbers them ``GAP`` apart, insertions take
the room between two entries, and when there is none the queue is renumbered. Rewriting the
queue as a whole (replace, renumber, clear) changes its ``generation``: clients subscribe to
the entries of one generation, so the rewrite needs one change entry instead of one per entry.
"""

import uuid
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import (
    ColumnElement,
    Select,
    case,
    delete,
    event,
    func,
    insert,
    literal,
    select,
    text,
    tuple_,
    update,
)
from sqlalchemy import Uuid as UuidType
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from anthology.core.changes import (
    ChangeLog,
    ChangeOperation,
    ChangeScope,
    add_change_listener,
    record_change,
    record_changes,
)
from anthology.db.types import utcnow
from anthology.library.models import AudioFile, OriginalStatus, Recording, Release, Track
from anthology.playback import delivery
from anthology.playback.models import (
    GAP,
    MAX_ENTRIES,
    OutputSystem,
    OutputZone,
    PlayQueue,
    PlayQueueEntry,
    SystemState,
)
from anthology.search import service as search
from anthology.users import service as users

QUEUE = "play_queue"
ENTRY = "play_queue_entry"

Mode = Literal["replace", "next", "append"]


class QueueError(ValueError):
    """An operation on an entry that is not in the device's queue."""


@dataclass(frozen=True)
class Started:
    entries: int
    shortened: bool


# --- queues and change entries ------------------------------------------------------------


async def queue_of(session: AsyncSession, user_id: uuid.UUID, device_id: uuid.UUID) -> PlayQueue:
    """The device's queue, created on first use, locked for this transaction."""
    query = (
        select(PlayQueue)
        .where(PlayQueue.user_id == user_id, PlayQueue.device_id == device_id)
        .with_for_update()
    )
    return await _found_or_created(session, query, PlayQueue(user_id=user_id, device_id=device_id))


async def zone_queue(session: AsyncSession, zone_id: uuid.UUID) -> PlayQueue:
    """The zone's queue, created on first use, locked for this transaction."""
    query = select(PlayQueue).where(PlayQueue.output_zone_id == zone_id).with_for_update()
    return await _found_or_created(session, query, PlayQueue(output_zone_id=zone_id))


async def _found_or_created(
    session: AsyncSession, query: Select[tuple[PlayQueue]], new: PlayQueue
) -> PlayQueue:
    queue = await session.scalar(query)
    if queue is not None:
        return queue
    try:
        async with session.begin_nested():
            session.add(new)
    except IntegrityError:
        # Created at the same time by another request.
        return (await session.scalars(query)).one()
    return new


async def find_queue(
    session: AsyncSession, user_id: uuid.UUID, device_id: uuid.UUID
) -> PlayQueue | None:
    return await session.scalar(
        select(PlayQueue).where(PlayQueue.user_id == user_id, PlayQueue.device_id == device_id)
    )


def _scope(user_id: uuid.UUID | None) -> ChangeScope:
    """Device queues are personal; zone queues (no user) are shared."""
    return ChangeScope.USER if user_id is not None else ChangeScope.SHARED


async def _queue_changed(session: AsyncSession, queue: PlayQueue) -> None:
    queue.updated_at = utcnow()
    await session.flush()
    await record_change(
        session,
        entity_type=QUEUE,
        entity_id=queue.id,
        operation=ChangeOperation.UPDATE,
        scope=_scope(queue.user_id),
        owner_user_id=queue.user_id,
    )


def entry_uuid(entry_id: int) -> uuid.UUID:
    """Change entries name entities by UUID; entries have integer IDs."""
    return uuid.UUID(int=entry_id)


async def _entries_changed(
    session: AsyncSession, queue: PlayQueue, ids: Iterable[int], operation: ChangeOperation
) -> None:
    queue.version += 1
    await record_changes(
        session,
        entity_type=ENTRY,
        entity_ids=[entry_uuid(entry_id) for entry_id in ids],
        operation=operation,
        scope=_scope(queue.user_id),
        owner_user_id=queue.user_id,
    )


def _rewritten(queue: PlayQueue) -> None:
    queue.generation = uuid.uuid4()
    queue.version += 1


# --- tracks of a selection in list order --------------------------------------------------

# Lists of other domains (e.g. playlists): the tracks of a rule (one column ``track_id``) and
# the list's order.
ListQuery = Callable[[dict[str, Any]], tuple[Select, list[ColumnElement]]]
_lists: dict[str, ListQuery] = {}


def register_list(name: str, query: ListQuery) -> None:
    _lists[name] = query


def _ordered(rule: dict[str, Any], postgresql: bool) -> tuple[Select, list[ColumnElement]]:
    """The tracks of a list rule (one column ``track_id``) and the list's order."""
    if rule["list"] in _lists:
        return _lists[rule["list"]](rule)
    match rule["list"]:
        case "release_tracks":
            query = select(Track.id.label("track_id")).where(
                Track.release_id == uuid.UUID(rule["release_id"])
            )
            return query, [Track.disc_number, Track.track_number, Track.id]
        case "artist_tracks":
            query = (
                select(Track.id.label("track_id"))
                .join(Recording, Recording.id == Track.recording_id)
                .join(Release, Release.id == Track.release_id)
                .where(Recording.artist_id == uuid.UUID(rule["artist_id"]))
            )
            return query, [
                Release.sort_title,
                Release.id,
                Track.disc_number,
                Track.track_number,
                Track.id,
            ]
        case "search":
            release_id, artist_id = rule.get("release_id"), rule.get("artist_id")
            return search.ordered(
                rule["q"],
                postgresql=postgresql,
                release_id=uuid.UUID(release_id) if release_id else None,
                artist_id=uuid.UUID(artist_id) if artist_id else None,
                work_id=uuid.UUID(rule["work_id"]) if rule.get("work_id") else None,
            )
    return select(Track.id.label("track_id")), [
        Track.sort_artist,
        Track.sort_title,
        Track.sort_album,
        Track.id,
    ]


def _ranked(rule: dict[str, Any], postgresql: bool):
    query, order = _ordered(rule, postgresql)
    track_id = query.selected_columns[0]
    return query.with_only_columns(
        track_id.label("track_id"), func.row_number().over(order_by=order).label("rn")
    ).subquery()


async def rule_tracks(session: AsyncSession, rule: dict[str, Any], limit: int) -> list[uuid.UUID]:
    """The first ``limit`` tracks of a list rule in the list's order."""
    ranked = _ranked(rule, search.postgresql(session))
    return list(
        await session.scalars(
            select(ranked.c.track_id).where(ranked.c.rn <= limit).order_by(ranked.c.rn)
        )
    )


async def _existing(session: AsyncSession, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """``ids`` that are tracks, in the given order without repeats."""
    found = set(await session.scalars(select(Track.id).where(Track.id.in_(ids))))
    return [track_id for track_id in dict.fromkeys(ids) if track_id in found]


# --- starting playback --------------------------------------------------------------------


async def start(
    session: AsyncSession,
    queue: PlayQueue,
    *,
    mode: Mode,
    ids: list[uuid.UUID] | None = None,
    rule: dict[str, Any] | None = None,
    start_track: uuid.UUID | None = None,
) -> Started:
    """Replace the queue with a list (from ``start_track``), or insert it after the current
    entry (``next``) or at the end (``append``)."""
    postgresql = search.postgresql(session)
    if mode == "replace":
        return await _replace(session, queue, ids, rule, start_track, postgresql)
    return await _insert(session, queue, mode, ids, rule, postgresql)


async def _replace(session, queue, ids, rule, start_track, postgresql) -> Started:
    await session.execute(delete(PlayQueueEntry).where(PlayQueueEntry.queue_id == queue.id))
    shortened = False
    current_position = GAP
    if ids is not None:
        tracks = await _existing(session, ids)
        first = tracks.index(start_track) if start_track in tracks else 0
        if len(tracks) > MAX_ENTRIES:
            tracks, first, shortened = tracks[first : first + MAX_ENTRIES], 0, True
        if tracks:
            await session.execute(
                insert(PlayQueueEntry),
                [
                    {"queue_id": queue.id, "track_id": track_id, "position": (index + 1) * GAP}
                    for index, track_id in enumerate(tracks)
                ],
            )
        current_position = (first + 1) * GAP
        count = len(tracks)
    else:
        ranked = _ranked(rule, postgresql)
        total = await session.scalar(select(func.count()).select_from(ranked)) or 0
        start_rn = 1
        if start_track is not None:
            start_rn = (
                await session.scalar(
                    select(func.min(ranked.c.rn)).where(ranked.c.track_id == start_track)
                )
                or 1
            )
        offset = 1
        if total > MAX_ENTRIES:
            offset, shortened = start_rn, True
        await session.execute(
            insert(PlayQueueEntry).from_select(
                ["queue_id", "track_id", "position"],
                select(
                    literal(queue.id, UuidType()),
                    ranked.c.track_id,
                    (ranked.c.rn - offset + 1) * GAP,
                ).where(ranked.c.rn >= offset, ranked.c.rn < offset + MAX_ENTRIES),
            )
        )
        current_position = (start_rn - offset + 1) * GAP
        count = min(total - offset + 1, MAX_ENTRIES)
    queue.current_entry_id = await session.scalar(
        select(PlayQueueEntry.id).where(
            PlayQueueEntry.queue_id == queue.id, PlayQueueEntry.position == current_position
        )
    )
    queue.position_ms = 0
    queue.playing = queue.current_entry_id is not None
    queue.shortened = shortened
    _rewritten(queue)
    await _queue_changed(session, queue)
    return Started(entries=max(count, 0), shortened=shortened)


async def _renumber(session: AsyncSession, queue: PlayQueue, hole_after: int, hole: int) -> None:
    """Number the entries ``GAP`` apart, leaving ``hole`` free keys after position
    ``hole_after`` (one statement; a new generation)."""
    ranked = (
        select(
            PlayQueueEntry.id.label("entry_id"),
            PlayQueueEntry.position.label("old"),
            func.row_number()
            .over(order_by=[PlayQueueEntry.position, PlayQueueEntry.id])
            .label("rn"),
        )
        .where(PlayQueueEntry.queue_id == queue.id)
        .subquery()
    )
    new_position = (ranked.c.rn + case((ranked.c.old > hole_after, hole), else_=0)) * GAP
    await session.execute(
        update(PlayQueueEntry)
        .where(PlayQueueEntry.id == ranked.c.entry_id)
        .values(position=new_position)
        .execution_options(synchronize_session=False)
    )
    _rewritten(queue)


async def _neighbours(
    session: AsyncSession, queue: PlayQueue, anchor: int | None
) -> tuple[int, int | None]:
    """The key of the anchor entry (0 before the first) and of its successor."""
    position = 0
    if anchor is not None:
        position = await session.scalar(
            select(PlayQueueEntry.position).where(PlayQueueEntry.id == anchor)
        )
    successor = await session.scalar(
        select(func.min(PlayQueueEntry.position)).where(
            PlayQueueEntry.queue_id == queue.id, PlayQueueEntry.position > position
        )
    )
    return position, successor


async def _room(
    session: AsyncSession, queue: PlayQueue, anchor: int | None, count: int
) -> tuple[int, int]:
    """First key and step for ``count`` entries after ``anchor``; renumbers if needed."""
    position, successor = await _neighbours(session, queue, anchor)
    if successor is None:
        return position + GAP, GAP
    if successor - position > count:
        step = (successor - position) // (count + 1)
        return position + step, step
    await _renumber(session, queue, position, count)
    position, _successor = await _neighbours(session, queue, anchor)
    return position + GAP, GAP


async def _insert(session, queue, mode, ids, rule, postgresql) -> Started:
    present = (
        await session.scalar(select(func.count()).where(PlayQueueEntry.queue_id == queue.id)) or 0
    )
    room = MAX_ENTRIES - present
    if ids is not None:
        tracks = await _existing(session, ids)
        requested = len(tracks)
        tracks = tracks[: max(room, 0)]
        count = len(tracks)
    else:
        ranked = _ranked(rule, postgresql)
        requested = await session.scalar(select(func.count()).select_from(ranked)) or 0
        count = min(requested, max(room, 0))
    if count == 0:
        return Started(entries=0, shortened=requested > 0)

    anchor = queue.current_entry_id if mode == "next" else None
    if mode == "append":
        anchor = await session.scalar(
            select(PlayQueueEntry.id)
            .where(PlayQueueEntry.queue_id == queue.id)
            .order_by(PlayQueueEntry.position.desc(), PlayQueueEntry.id.desc())
            .limit(1)
        )
    generation = queue.generation
    first, step = await _room(session, queue, anchor, count)
    if ids is not None:
        await session.execute(
            insert(PlayQueueEntry),
            [
                {"queue_id": queue.id, "track_id": track_id, "position": first + index * step}
                for index, track_id in enumerate(tracks)
            ],
        )
    else:
        await session.execute(
            insert(PlayQueueEntry).from_select(
                ["queue_id", "track_id", "position"],
                select(
                    literal(queue.id, UuidType()),
                    ranked.c.track_id,
                    first + (ranked.c.rn - 1) * step,
                ).where(ranked.c.rn <= count),
            )
        )
    inserted = list(
        await session.scalars(
            select(PlayQueueEntry.id)
            .where(
                PlayQueueEntry.queue_id == queue.id,
                PlayQueueEntry.position >= first,
                PlayQueueEntry.position <= first + (count - 1) * step,
            )
            .order_by(PlayQueueEntry.position)
        )
    )
    if queue.current_entry_id is None:
        queue.current_entry_id = inserted[0]
        queue.position_ms = 0
    queue.shortened = count < requested
    if queue.generation == generation:
        await _entries_changed(session, queue, inserted, ChangeOperation.INSERT)
    await _queue_changed(session, queue)
    return Started(entries=count, shortened=count < requested)


# --- state and entries --------------------------------------------------------------------


async def _entry(session: AsyncSession, queue: PlayQueue, entry_id: int) -> PlayQueueEntry:
    entry = await session.get(PlayQueueEntry, entry_id)
    if entry is None or entry.queue_id != queue.id:
        raise QueueError("not an entry of this queue")
    return entry


# Called with the queue whenever its current entry or position changed (e.g. play counts in
# personal-data), in the writing transaction. The ID is the one an app gave the play of the
# current entry, which it may also hand back by itself; it is not kept in the queue.
PositionListener = Callable[[AsyncSession, PlayQueue, uuid.UUID | None], Awaitable[None]]
_position_listeners: list[PositionListener] = []


def on_position(listener: PositionListener) -> None:
    if listener not in _position_listeners:
        _position_listeners.append(listener)


async def _positioned(
    session: AsyncSession, queue: PlayQueue, play_id: uuid.UUID | None = None
) -> None:
    for listener in _position_listeners:
        await listener(session, queue, play_id)


def _current(queue: PlayQueue, entry_id: int | None) -> None:
    if entry_id != queue.current_entry_id:
        queue.counted_entry_id = None
    queue.current_entry_id = entry_id


async def set_state(
    session: AsyncSession,
    queue: PlayQueue,
    *,
    current_entry_id: int | None,
    position_ms: int,
    playing: bool,
    counted: bool = False,
    play_id: uuid.UUID | None = None,
) -> None:
    """``counted`` says that the client has counted the play of this entry itself, ``play_id``
    is the ID it counts it with."""
    if current_entry_id is not None:
        await _entry(session, queue, current_entry_id)
    _current(queue, current_entry_id)
    if counted:
        queue.counted_entry_id = current_entry_id
    queue.position_ms = max(position_ms, 0)
    queue.playing = playing and current_entry_id is not None
    await _positioned(session, queue, play_id)
    await _queue_changed(session, queue)


async def _successor(session: AsyncSession, entry: PlayQueueEntry) -> int | None:
    return await session.scalar(
        select(PlayQueueEntry.id)
        .where(
            PlayQueueEntry.queue_id == entry.queue_id,
            PlayQueueEntry.position > entry.position,
        )
        .order_by(PlayQueueEntry.position, PlayQueueEntry.id)
        .limit(1)
    )


async def _predecessor(session: AsyncSession, entry: PlayQueueEntry) -> int | None:
    return await session.scalar(
        select(PlayQueueEntry.id)
        .where(
            PlayQueueEntry.queue_id == entry.queue_id,
            PlayQueueEntry.position < entry.position,
        )
        .order_by(PlayQueueEntry.position.desc(), PlayQueueEntry.id.desc())
        .limit(1)
    )


async def neighbour(session: AsyncSession, queue: PlayQueue, by: int) -> int | None:
    """The entry after (``by`` = 1) or before (-1) the current one."""
    if queue.current_entry_id is None:
        return None
    entry = await session.get(PlayQueueEntry, queue.current_entry_id)
    if entry is None:
        return None
    return await (_successor if by > 0 else _predecessor)(session, entry)


async def skip(
    session: AsyncSession,
    queue: PlayQueue,
    by: int,
    *,
    position_ms: int | None = None,
    playing: bool | None = None,
    from_entry_id: int | None = None,
    play_id: uuid.UUID | None = None,
) -> int | None:
    """Make the next (1) or previous (-1) entry current from its start; at the end of the
    queue playback stops on the last entry. ``position_ms`` is where the current entry was
    left (it may complete a play), ``playing`` whether to keep playing (None: as before).
    ``from_entry_id`` is the entry the skip starts from: if another one is current, nothing is
    changed or counted (the skip was sent twice or too late). ``play_id`` is the ID of the play
    of the entry that is left. The queue must be locked (``controlled_queue``, ``zone_queue``).
    Returns the current entry."""
    if from_entry_id is not None and from_entry_id != queue.current_entry_id:
        return queue.current_entry_id
    if playing is not None:
        queue.playing = playing
    if position_ms is not None and queue.current_entry_id is not None:
        queue.position_ms = max(position_ms, 0)
        await _positioned(session, queue, play_id)
    target = await neighbour(session, queue, by)
    if target is None:
        if by > 0:
            queue.playing = False
        await _queue_changed(session, queue)
        return queue.current_entry_id
    _current(queue, target)
    queue.position_ms = 0
    await _queue_changed(session, queue)
    return target


async def remove(session: AsyncSession, queue: PlayQueue, entry_id: int) -> None:
    """Remove an entry; removing the current one makes its successor current."""
    entry = await _entry(session, queue, entry_id)
    if queue.current_entry_id == entry.id:
        queue.current_entry_id = await _successor(session, entry)
        queue.position_ms = 0
        queue.playing = queue.playing and queue.current_entry_id is not None
    await session.delete(entry)
    await session.flush()
    await _entries_changed(session, queue, [entry_id], ChangeOperation.DELETE)
    await _queue_changed(session, queue)


async def move(session: AsyncSession, queue: PlayQueue, entry_id: int, after: int | None) -> None:
    """Move an entry behind ``after`` (None: to the front)."""
    entry = await _entry(session, queue, entry_id)
    if after is not None:
        await _entry(session, queue, after)
    if after == entry.id:
        return
    # Out of the way first, so that the room is computed without it.
    entry.position = -1
    await session.flush()
    generation = queue.generation
    first, _step = await _room(session, queue, after, 1)
    entry.position = first
    await session.flush()
    if queue.generation == generation:
        await _entries_changed(session, queue, [entry.id], ChangeOperation.UPDATE)
    await _queue_changed(session, queue)


async def clear(session: AsyncSession, queue: PlayQueue) -> None:
    await session.execute(delete(PlayQueueEntry).where(PlayQueueEntry.queue_id == queue.id))
    queue.current_entry_id = None
    queue.position_ms = 0
    queue.playing = False
    queue.shortened = False
    _rewritten(queue)
    await _queue_changed(session, queue)


async def copy(
    session: AsyncSession, source: PlayQueue, target: PlayQueue, *, playing: bool
) -> None:
    """Replace ``target`` with the entries, current entry and position of ``source`` (spec:
    Zone play queue, Handover; Output picker, Back to this device)."""
    await session.execute(delete(PlayQueueEntry).where(PlayQueueEntry.queue_id == target.id))
    await session.execute(
        insert(PlayQueueEntry).from_select(
            ["queue_id", "track_id", "position"],
            select(
                literal(target.id, UuidType()), PlayQueueEntry.track_id, PlayQueueEntry.position
            ).where(PlayQueueEntry.queue_id == source.id),
        )
    )
    current = None
    if source.current_entry_id is not None:
        position = await session.scalar(
            select(PlayQueueEntry.position).where(PlayQueueEntry.id == source.current_entry_id)
        )
        current = await session.scalar(
            select(PlayQueueEntry.id).where(
                PlayQueueEntry.queue_id == target.id, PlayQueueEntry.position == position
            )
        )
    target.current_entry_id = current
    target.position_ms = source.position_ms if current is not None else 0
    target.playing = playing and current is not None
    target.shortened = source.shortened
    _rewritten(target)
    await _queue_changed(session, target)


# --- taking over an app's queue ------------------------------------------------------------


async def takeover(
    session: AsyncSession,
    user_id: uuid.UUID,
    user_device_id: uuid.UUID,
    device_id: uuid.UUID,
    *,
    track_ids: list[uuid.UUID],
    current: int | None,
    position_ms: int,
    playing: bool,
    counted: bool,
) -> PlayQueue:
    """Replace the device's queue with the one an app kept without a connection (spec: playback,
    Play queue; spec: offline, Return to the server). The device lets go of a zone, which plays
    on. ``counted`` says that the app has counted the current play: nothing is counted here."""
    # The user device first: nobody hands the queue to a zone in between.
    if await users.output_zone(session, user_device_id, lock=True) is not None:
        await users.set_output_zone(session, user_device_id, None)
    queue = await queue_of(session, user_id, device_id)
    await session.execute(delete(PlayQueueEntry).where(PlayQueueEntry.queue_id == queue.id))
    found = set(await session.scalars(select(Track.id).where(Track.id.in_(set(track_ids)))))
    # Where each track that still exists was in the app's queue; repeated tracks stay.
    kept = [(index, track_id) for index, track_id in enumerate(track_ids) if track_id in found]
    if kept:
        await session.execute(
            insert(PlayQueueEntry),
            [
                {"queue_id": queue.id, "track_id": track_id, "position": (number + 1) * GAP}
                for number, (_index, track_id) in enumerate(kept)
            ],
        )
    entry_id, gone = None, False
    if current is not None:
        # The current track, or the next one that exists.
        number = next((n for n, (index, _id) in enumerate(kept) if index >= current), None)
        if number is not None:
            gone = kept[number][0] != current
            entry_id = await session.scalar(
                select(PlayQueueEntry.id).where(
                    PlayQueueEntry.queue_id == queue.id,
                    PlayQueueEntry.position == (number + 1) * GAP,
                )
            )
    queue.current_entry_id = entry_id
    queue.counted_entry_id = entry_id if counted and not gone else None
    queue.position_ms = 0 if gone or entry_id is None else position_ms
    queue.playing = playing and entry_id is not None
    queue.shortened = False
    _rewritten(queue)
    await _queue_changed(session, queue)
    return queue


async def counted_entry(
    session: AsyncSession, user_id: uuid.UUID, device_id: uuid.UUID
) -> int | None:
    """The entry of the device's own queue whose play was counted; the queue stays locked."""
    return await session.scalar(
        select(PlayQueue.counted_entry_id)
        .where(PlayQueue.user_id == user_id, PlayQueue.device_id == device_id)
        .with_for_update()
    )


# --- outputs ------------------------------------------------------------------------------


class OutputUnavailable(ValueError):
    """The zone does not exist or is offline."""


async def controlled_queue(
    session: AsyncSession, user_id: uuid.UUID, user_device_id: uuid.UUID, device_id: uuid.UUID
) -> PlayQueue:
    """The queue a device's commands act on: the zone's while it controls one (spec: Remote
    control), else its own; locked for this transaction."""
    zone_id = await users.output_zone(session, user_device_id)
    if zone_id is None:
        return await queue_of(session, user_id, device_id)
    queue = await zone_queue(session, zone_id)
    queue.controlled_by = user_id
    return queue


async def select_output(
    session: AsyncSession,
    user_id: uuid.UUID,
    user_device_id: uuid.UUID,
    device_id: uuid.UUID,
    zone_id: uuid.UUID | None,
) -> uuid.UUID | None:
    """Hand the device's queue to a zone, or take it back to the device (None); a zone that
    plays already keeps its queue and the device joins it. Returns the zone that has to stop
    (spec: Output picker, Zone play queue)."""
    current = await users.output_zone(session, user_device_id, lock=True)
    if current == zone_id:
        return None
    device_queue = await queue_of(session, user_id, device_id)
    if zone_id is None:
        source = await zone_queue(session, current)
        await copy(session, source, device_queue, playing=False)
        source.playing = False
        await _queue_changed(session, source)
        await users.set_output_zone(session, user_device_id, None)
        return current
    zone = await session.get(OutputZone, zone_id)
    system = await session.get(OutputSystem, zone.system_id) if zone is not None else None
    if zone is None or not zone.online or system.state != SystemState.ONLINE:
        raise OutputUnavailable(zone_id)
    source = await zone_queue(session, current) if current is not None else device_queue
    target = await zone_queue(session, zone_id)
    if target.playing:
        # The zone plays already: the device joins its queue (spec: Shared zone).
        if source.playing:
            source.playing = False
            await _queue_changed(session, source)
    else:
        await copy(session, source, target, playing=source.playing)
        target.controlled_by = user_id
        source.playing = False
        await _queue_changed(session, source)
    await users.set_output_zone(session, user_device_id, zone_id)
    return current


# --- what is delivered for entries ---------------------------------------------------------


@dataclass(frozen=True)
class Address:
    choice: delivery.Choice
    url: str


async def _choices(
    session: AsyncSession,
    queue_id: uuid.UUID,
    entry_ids: list[int],
    *,
    user_device_id: uuid.UUID,
    device_id: uuid.UUID,
) -> dict[int, tuple[uuid.UUID, delivery.Choice]]:
    """The track of entries of a queue and what the device receives for it, in the given order;
    an entry without an original is left out."""
    rows = await session.execute(
        select(PlayQueueEntry.id, Track.id, AudioFile)
        .join(Track, Track.id == PlayQueueEntry.track_id)
        .join(
            AudioFile,
            (AudioFile.recording_id == Track.recording_id)
            & (AudioFile.original_status == OriginalStatus.ACTIVE),
        )
        .where(PlayQueueEntry.queue_id == queue_id, PlayQueueEntry.id.in_(entry_ids))
    )
    originals = {entry_id: (track_id, audio) for entry_id, track_id, audio in rows}
    setting, reported = await users.delivery_profile(session, user_device_id, device_id)
    formats = delivery.known_formats(reported)
    result = {}
    for entry_id in entry_ids:
        if entry_id in originals:
            track_id, audio = originals[entry_id]
            result[entry_id] = (track_id, delivery.choose(audio, setting, formats))
    return result


async def addresses(
    session: AsyncSession,
    deliverer: delivery.Deliverer,
    queue_id: uuid.UUID,
    entry_ids: list[int],
    *,
    user_id: uuid.UUID,
    user_device_id: uuid.UUID,
    device_id: uuid.UUID,
) -> dict[int, Address]:
    """The signed addresses of what the device receives for entries of a queue, in the given
    order; an entry that cannot be delivered is left out."""
    choices = await _choices(
        session, queue_id, entry_ids, user_device_id=user_device_id, device_id=device_id
    )
    result = {}
    for entry_id, (track_id, choice) in choices.items():
        url = await deliverer.address(track_id, choice, user_id, user_device_id)
        if url is not None:
            result[entry_id] = Address(choice, url)
    return result


@dataclass(frozen=True)
class PlayerFile:
    """The file of an entry: its key and, if it was asked for and can be delivered, its
    address."""

    file_key: str
    url: str | None


async def player_files(
    session: AsyncSession,
    deliverer: delivery.Deliverer,
    queue_id: uuid.UUID,
    entry_ids: list[int],
    *,
    asked: list[int],
    stored: Mapping[int, str],
    user_id: uuid.UUID,
    user_device_id: uuid.UUID,
    device_id: uuid.UUID,
) -> dict[int, PlayerFile]:
    """The files of ``entry_ids`` with addresses for ``asked`` ones. No address is made, and so
    no transcode started, for an entry whose file the app has ``stored`` under the same key."""
    choices = await _choices(
        session, queue_id, entry_ids, user_device_id=user_device_id, device_id=device_id
    )
    result = {}
    for entry_id, (track_id, choice) in choices.items():
        url = None
        if entry_id in asked and stored.get(entry_id) != choice.file_key:
            url = await deliverer.address(track_id, choice, user_id, user_device_id)
        result[entry_id] = PlayerFile(choice.file_key, url)
    return result


# --- the Android app's player --------------------------------------------------------------


@dataclass(frozen=True)
class Progress:
    """The device's queue after a request of its player; nothing of it while it controls a
    zone (``zone``)."""

    zone: bool = False
    queue_id: uuid.UUID | None = None
    current_id: int | None = None
    next_id: int | None = None
    position_ms: int = 0
    queue_version: int = 0


async def progress(
    session: AsyncSession,
    user_id: uuid.UUID,
    user_device_id: uuid.UUID,
    device_id: uuid.UUID,
    *,
    entry_id: int | None,
    by: int,
    position_ms: int,
    playing: bool,
    play_id: uuid.UUID | None = None,
) -> Progress:
    """The player is at ``entry_id`` and skips (``by`` 1 or -1) or reports (0); None asks only
    what is current. Changes nothing if that entry is no longer the current one, so that a
    request sent twice or too late does no harm (spec: playback, Access of the app's player).
    Only the device's own queue is touched, never a zone's."""
    # The user device first, as in ``select_output`` and ``takeover``.
    if await users.output_zone(session, user_device_id, lock=True) is not None:
        return Progress(zone=True)
    queue = await queue_of(session, user_id, device_id)
    if entry_id is not None and by:
        await skip(
            session,
            queue,
            by,
            position_ms=position_ms,
            playing=playing,
            from_entry_id=entry_id,
            play_id=play_id,
        )
    elif entry_id is not None and entry_id == queue.current_entry_id:
        await set_state(
            session,
            queue,
            current_entry_id=entry_id,
            position_ms=position_ms,
            playing=playing,
            play_id=play_id,
        )
    return await player_state(session, queue)


async def player_state(session: AsyncSession, queue: PlayQueue) -> Progress:
    """The current and the next entry of a locked queue."""
    return Progress(
        queue_id=queue.id,
        current_id=queue.current_entry_id,
        next_id=await neighbour(session, queue, 1),
        position_ms=queue.position_ms,
        queue_version=queue.version,
    )


async def lock_player(
    session: AsyncSession, user_id: uuid.UUID, user_device_id: uuid.UUID, device_id: uuid.UUID
) -> tuple[uuid.UUID | None, PlayQueue]:
    """The zone the device controls and its own queue, both locked for this transaction in
    the order of ``select_output`` and ``takeover``."""
    zone_id = await users.output_zone(session, user_device_id, lock=True)
    return zone_id, await queue_of(session, user_id, device_id)


async def resume(
    session: AsyncSession,
    queue: PlayQueue,
    *,
    generation: str,
    entry_id: int,
    track_id: uuid.UUID,
    position_ms: int,
    playing: bool,
    play_id: uuid.UUID | None,
) -> bool:
    """The entry, position and state an app came to without a connection, in a queue it did not
    change (spec: offline, Return to the server). If the queue was replaced meanwhile
    (``generation``), it wins and nothing is changed. It also wins if the user removed the entry.
    True if the entry is gone from the same queue because its track was deleted."""
    if str(queue.generation) != generation:
        return False
    entry = await session.get(PlayQueueEntry, entry_id)
    if entry is None or entry.queue_id != queue.id:
        return await session.scalar(select(Track.id).where(Track.id == track_id)) is None
    await set_state(
        session,
        queue,
        current_entry_id=entry_id,
        position_ms=position_ms,
        playing=playing,
        play_id=play_id,
    )
    return False


# --- the app's copy of the queue -----------------------------------------------------------


async def entry_page(
    session: AsyncSession,
    queue: PlayQueue,
    *,
    after: tuple[int, int] | None,
    from_entry_id: int | None,
    limit: int,
) -> tuple[list[tuple[int, uuid.UUID]], tuple[int, int] | None]:
    """Entries and their tracks in queue order (keyset): from ``from_entry_id`` on or after the
    key ``after``, else from the start. The second value is the key to go on after."""
    query = select(PlayQueueEntry.id, PlayQueueEntry.track_id, PlayQueueEntry.position).where(
        PlayQueueEntry.queue_id == queue.id
    )
    key = tuple_(PlayQueueEntry.position, PlayQueueEntry.id)
    if after is not None:
        query = query.where(key > after)
    elif from_entry_id is not None:
        entry = await _entry(session, queue, from_entry_id)
        query = query.where(key >= (entry.position, entry.id))
    rows = (
        await session.execute(
            query.order_by(PlayQueueEntry.position, PlayQueueEntry.id).limit(limit + 1)
        )
    ).all()
    page = rows[:limit]
    following = (page[-1].position, page[-1].id) if len(rows) > limit else None
    return [(row.id, row.track_id) for row in page], following


async def entry_tracks(
    session: AsyncSession, queue_id: uuid.UUID, entry_ids: list[int]
) -> dict[int, uuid.UUID]:
    rows = await session.execute(
        select(PlayQueueEntry.id, PlayQueueEntry.track_id).where(
            PlayQueueEntry.queue_id == queue_id, PlayQueueEntry.id.in_(entry_ids)
        )
    )
    return {entry_id: track_id for entry_id, track_id in rows}


# --- entries of deleted tracks ------------------------------------------------------------

_DELETED = "playback.tracks"


def _collect(session: AsyncSession, entity_type: str, entity_ids: list[uuid.UUID]) -> None:
    if entity_type == "track":
        session.info.setdefault(_DELETED, set()).update(entity_ids)


def _remove_deleted(session: Session) -> None:
    """Before the commit: entries of tracks that no longer exist leave their queues, with the
    change entries a cascade could not write (synchronous: ``before_commit``)."""
    ids = session.info.pop(_DELETED, None)
    if not ids:
        return
    rows = session.execute(
        select(PlayQueueEntry.id, PlayQueueEntry.queue_id, PlayQueue.user_id)
        .join(PlayQueue, PlayQueue.id == PlayQueueEntry.queue_id)
        .where(
            PlayQueueEntry.track_id.in_(ids),
            ~select(Track.id).where(Track.id == PlayQueueEntry.track_id).exists(),
        )
    ).all()
    if not rows:
        return
    entry_ids = [row.id for row in rows]
    session.execute(delete(PlayQueueEntry).where(PlayQueueEntry.id.in_(entry_ids)))
    owners = {row.queue_id: row.user_id for row in rows}
    session.execute(
        update(PlayQueue)
        .where(PlayQueue.id.in_(owners))
        .values(version=PlayQueue.version + 1)
        .execution_options(synchronize_session=False)
    )
    affected = list(
        session.execute(
            select(PlayQueue.id).where(
                PlayQueue.id.in_(owners), PlayQueue.current_entry_id.in_(entry_ids)
            )
        ).scalars()
    )
    if affected:
        session.execute(
            update(PlayQueue)
            .where(PlayQueue.id.in_(affected))
            .values(current_entry_id=None, playing=False, position_ms=0)
            .execution_options(synchronize_session=False)
        )
    now = utcnow()
    changes = [
        {
            "entity_type": ENTRY,
            "entity_id": entry_uuid(row.id),
            "operation": ChangeOperation.DELETE,
            "scope": _scope(row.user_id),
            "owner_user_id": row.user_id,
            "changed_at": now,
        }
        for row in rows
    ] + [
        {
            "entity_type": QUEUE,
            "entity_id": queue_id,
            "operation": ChangeOperation.UPDATE,
            "scope": _scope(owners[queue_id]),
            "owner_user_id": owners[queue_id],
            "changed_at": now,
        }
        for queue_id in owners
    ]
    session.execute(insert(ChangeLog), changes)
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_notify('anthology_changes', '')"))


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    _remove_deleted(session)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_DELETED, None)


add_change_listener(_collect)
