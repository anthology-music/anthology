"""Schemas of playback: queue operations, media URLs and the queue's stream rows."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from anthology.library.models import AudioFormat
from anthology.library.schemas import LibraryTrackRow
from anthology.personal_data.schemas import MAX_OFFLINE, OfflinePlay
from anthology.playback.models import MAX_ENTRIES
from anthology.sync.messages import StreamRow
from anthology.tagging.edits import MAX_IDS, EditRule


class PlaylistRule(BaseModel):
    """The tracks of a playlist in its order (spec: personal-data)."""

    list: Literal["playlist"]
    playlist_id: str


class StartIn(BaseModel):
    """Tracks to play (``ids`` in their order, or the tracks of a list ``rule`` in the list's
    order): ``replace`` the queue and start at ``start``, insert them after the current entry
    (``next``) or at the end (``append``)."""

    mode: Literal["replace", "next", "append"] = "replace"
    ids: list[str] | None = Field(default=None, min_length=1, max_length=MAX_IDS)
    rule: EditRule | PlaylistRule | None = None
    start: str | None = None

    @model_validator(mode="after")
    def _one_selection(self) -> "StartIn":
        if (self.ids is None) == (self.rule is None):
            raise ValueError("give either ids or rule")
        return self


class StartOut(BaseModel):
    entries: int
    # The list was longer than the queue may be (spec: Long list).
    shortened: bool


class StateIn(BaseModel):
    current_entry_id: str | None
    position_ms: int = Field(ge=0)
    playing: bool
    # The app has counted the play of this entry itself, while the connection was gone (spec:
    # offline, Plays and favorites without a connection).
    counted: bool | None = None


class SkipIn(BaseModel):
    by: Literal[1, -1]
    # Whether to keep playing (false: the client only moves while paused).
    playing: bool = True
    # Where the current entry was left (it may complete a play, spec: personal-data).
    position_ms: int | None = Field(default=None, ge=0)
    # The entry the skip starts from: if another one is current by now, nothing is changed, so
    # that a skip may be sent again (spec: playback, Play queue).
    from_entry_id: str | None = None


class SkipOut(BaseModel):
    current_entry_id: str | None


def _check_current(track_ids: list[str], current: int | None) -> None:
    if (current is None) != (not track_ids) or (current is not None and current >= len(track_ids)):
        raise ValueError("current must be the index of a track")


class TakeoverIn(BaseModel):
    """The queue an app kept without a connection: its tracks in order, the index of the
    current one (null only for an empty queue), the position, whether it plays and whether the
    app has counted the play of the current one."""

    track_ids: list[str] = Field(max_length=MAX_ENTRIES)
    current: int | None = Field(ge=0)
    position_ms: int = Field(ge=0)
    playing: bool
    counted: bool

    @model_validator(mode="after")
    def _current_in_queue(self) -> "TakeoverIn":
        _check_current(self.track_ids, self.current)
        return self


class TakeoverOut(BaseModel):
    generation: str
    current_entry_id: str | None


class MoveIn(BaseModel):
    """The entry to move behind; None moves to the front."""

    after: str | None = None


class UrlsIn(BaseModel):
    entry_ids: list[str] = Field(min_length=1, max_length=50)


class MediaUrl(BaseModel):
    entry_id: str
    # None if the track has no original or its transcode failed.
    url: str | None
    expires_at: datetime | None
    # The delivered format (the original's, or AAC/ALAC for a transcode).
    format: AudioFormat | None
    transcoded: bool = False
    # Names the delivered audio, so that an app can tell whether it has stored it (spec:
    # playback, Playback on this device); None without a URL.
    file_key: str | None = None


class PlayerTicket(BaseModel):
    """The access of the Android app's player, sent in ``Anthology-Player-Ticket``."""

    ticket: str


class ProgressIn(BaseModel):
    """What the app's player says: the entry it is at (null only with ``by`` 0: what is
    current?), whether it skips (1, -1) or reports (0), where it is, whether the user wants
    sound, and of which entries of the answer it needs addresses."""

    entry_id: str | None
    by: Literal[-1, 0, 1]
    position_ms: int = Field(ge=0)
    playing: bool
    addresses: list[Literal["current", "next"]] = Field(max_length=2)
    # The ID of the play of ``entry_id``, with which the app counts it itself without a
    # connection.
    play_id: uuid.UUID | None = None
    # The files the app has of entries it asks addresses for: by entry ID the file key.
    stored: dict[str, str] = Field(default_factory=dict, max_length=2)

    @model_validator(mode="after")
    def _skip_from_an_entry(self) -> "ProgressIn":
        if self.entry_id is None and self.by != 0:
            raise ValueError("a skip names the entry it starts from")
        return self


class PlayerAddress(BaseModel):
    """A signed path below the server, valid for ``expires_in`` seconds from the answer."""

    url: str
    expires_in: int


class PlayerEntry(BaseModel):
    id: str
    title: str
    artist: str
    album: str
    duration_ms: int
    image: PlayerAddress | None
    track_id: str
    # Names what the device receives for the entry; None without an original.
    file_key: str | None
    # None if it was not asked for, if the app has stored the file of ``file_key``, or if the
    # entry cannot be delivered.
    address: PlayerAddress | None


class ProgressOut(BaseModel):
    current: PlayerEntry | None
    next: PlayerEntry | None
    position_ms: int
    # The device controls a zone: nothing was changed, and the player ends.
    zone: bool
    ticket: str
    # Raised by every change of the queue's entries.
    queue_version: int


class QueueEntry(BaseModel):
    """One entry of the app's copy of its queue."""

    id: str
    track_id: str
    recording_id: str
    title: str
    artist: str
    album: str
    duration_ms: int
    # The image ID of the cover.
    cover: str | None


class QueuePage(BaseModel):
    generation: str
    queue_version: int
    current_entry_id: str | None
    entries: list[QueueEntry]
    # ``after`` of the next page; None at the end of the queue.
    next_after: str | None
    ticket: str


class ReturnAt(BaseModel):
    """Where an app is in a queue it did not change."""

    generation: str
    entry_id: str
    track_id: str
    """Tells an entry the user removed from one whose track was deleted."""
    position_ms: int = Field(ge=0)
    playing: bool
    play_id: uuid.UUID | None = None


class ReturnQueue(BaseModel):
    """The queue an app started or changed without a connection (like ``TakeoverIn``)."""

    track_ids: list[str] = Field(max_length=MAX_ENTRIES)
    current: int | None = Field(ge=0)
    position_ms: int = Field(ge=0)
    playing: bool
    play_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _current_in_queue(self) -> "ReturnQueue":
        _check_current(self.track_ids, self.current)
        return self


class ReturnIn(BaseModel):
    """What the app's player hands back after it played without a connection: the plays, and
    either where it is (``at``) or its whole ``queue``, or neither."""

    # The client's time now: its clock may be wrong.
    now: AwareDatetime
    plays: list[OfflinePlay] = Field(default_factory=list, max_length=MAX_OFFLINE)
    at: ReturnAt | None = None
    queue: ReturnQueue | None = None

    @model_validator(mode="after")
    def _at_or_queue(self) -> "ReturnIn":
        if self.at is not None and self.queue is not None:
            raise ValueError("give at or queue, not both")
        return self


class ReturnOut(ProgressOut):
    # The entry of ``at`` is gone from the same queue: its track was deleted.
    entry_gone: bool = False


class PlayQueueEntryRow(StreamRow):
    """One entry of the queue with its track's library row."""

    position: int
    track: LibraryTrackRow


class PlayQueueStateRow(StreamRow):
    """The queue of this device, or of the zone it controls (``output_zone_id``; the client is
    then a remote control): its generation (the entries list to subscribe), the current entry
    with its track, the position and whether it plays."""

    output_zone_id: str | None = None
    generation: str
    current_entry_id: str | None
    current: LibraryTrackRow | None
    # The entry after the current one (the client prepares it).
    next_entry_id: str | None
    position_ms: int
    playing: bool
    entries: int
    shortened: bool
    updated_at: datetime


class PlaybackOutputRow(StreamRow):
    """One row of ``playback.outputs``: an output system, a zone or a room (``kind``). Fields
    of another kind are left out."""

    kind: Literal["system", "zone", "room"]
    name: str
    system_id: str
    # The zone itself, or the zone a room is in (None: unassigned); None for systems.
    zone_id: str | None
    # Systems.
    adapter: str | None = None
    address: str | None = None
    origin: Literal["discovered", "manual"] | None = None
    state: Literal["online", "unreachable"] | None = None
    # Why a system is unreachable.
    reason: str | None = None
    # Zones and rooms.
    online: bool | None = None
    volume: int | None = None
    muted: bool | None = None
    # Zones: audio formats the zone plays.
    formats: list[str] | None = None
