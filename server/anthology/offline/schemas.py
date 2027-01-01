"""Schemas of offline content: REST bodies and the rows of ``offline.marks``."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from anthology.covers.schemas import ImageGrant
from anthology.library.schemas import LibraryTrackRow
from anthology.offline.models import MarkTarget
from anthology.sync.messages import StreamRow

# Files one request may ask to prepare: a device downloads few at a time, and the server
# never has a long queue of transcodes of one device waiting.
MAX_FILES = 3
MAX_PAGE = 500


class OfflineMarkRow(StreamRow):
    """A mark of this account on this device (spec: offline, Marking for offline use)."""

    target_type: MarkTarget
    target_id: str
    title: str
    # Albums: the album artist. Playlists: the owner's name.
    artist: str | None = None
    owner: str | None = None
    cover: str | None = None
    track_count: int
    created_at: datetime


class OfflineTrack(LibraryTrackRow):
    """A track of a mark with what this device would store for it."""

    # None for a track without an original.
    file_key: str | None
    # An estimate: the original's size, or what the bitrate gives over the duration.
    size_bytes: int | None


class OfflineTracks(BaseModel):
    """One page of the tracks of a mark, in the order of the album or playlist."""

    # Stands for the order: if it changes between two pages, the app reads from the start.
    revision: str
    # A hash of the rows of this page; ``known`` with it answers without the rows.
    version: str
    tracks: list[OfflineTrack] | None
    next_after: str | None


class FilesIn(BaseModel):
    track_ids: list[str] = Field(min_length=1, max_length=MAX_FILES)


FileReason = Literal["unknown_track", "no_original", "missing_file", "transcode_failed"]


class DownloadTicket(BaseModel):
    """The access of the Android app's downloads, sent in ``Anthology-Download-Ticket``."""

    ticket: str


class DownloadsIn(BaseModel):
    # None: only a new ticket and a grant for the images.
    track_ids: list[str] = Field(max_length=MAX_FILES)


class OfflineFile(BaseModel):
    """``ready`` with the key and a signed address, ``preparing`` (ask again after a pause),
    or ``unavailable`` with a reason."""

    track_id: str
    status: Literal["ready", "preparing", "unavailable"]
    file_key: str | None = None
    url: str | None = None
    expires_at: datetime | None = None
    reason: FileReason | None = None


class DownloadsOut(BaseModel):
    files: list[OfflineFile]
    images: ImageGrant
    ticket: str
