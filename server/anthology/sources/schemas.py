"""Schemas of the sources API and stream rows."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from anthology.jobs.models import ItemOutcome
from anthology.library.models import QualityTier
from anthology.sources.duplicates import DuplicateStatus
from anthology.sources.models import (
    OrderItemState,
    OrderStatus,
    SourceProblem,
    WaitingReason,
)
from anthology.sync.messages import StreamRow


class LoginField(BaseModel):
    name: str
    label: str
    secret: bool = False


class SourceServiceRow(StreamRow):
    """A configured source service; ``problem`` explains why it is unavailable (spec: Source
    status)."""

    name: str
    source: str | None
    short: str | None
    version: str | None
    available: bool
    problem: SourceProblem | None
    message: str | None
    video: bool
    search: bool
    qualities: list[str]
    link_patterns: list[str]
    login_required: bool
    login_method: str | None
    logged_in: bool | None
    rate_limited_until: datetime | None
    checked_at: datetime


class LoginOut(BaseModel):
    """The login of a service: field names only, never the stored values; ``stored_fields``
    lets the settings show stored fields masked (spec: Source service login)."""

    login_method: str | None
    fields: list[LoginField]
    stored: bool
    stored_fields: list[str]
    logged_in: bool | None
    problem: SourceProblem | None
    logout_pending: bool


class LogoutOut(BaseModel):
    """What happened to the session in the service: ``ended``; ``pending``, the logout is
    repeated until the service confirms it (it cannot be reached, refuses it or could not delete
    its stored session); ``may_exist``, the service offers no logout."""

    session: Literal["ended", "pending", "may_exist"]


class DeviceLoginOut(BaseModel):
    """A device login as the service reports it (spec: Device login): the page to confirm it
    on while it is pending, never a token or the internal device code."""

    state: Literal["none", "pending", "done", "expired", "denied", "failed"]
    verification_url: str | None = None
    user_code: str | None = None
    expires_at: datetime | None = None
    # Seconds until the client may ask again.
    interval: int | None = None
    message: str | None = None


class LoginIn(BaseModel):
    fields: dict[str, str] = Field(max_length=16)


class Offered(BaseModel):
    format: str | None = None
    lossless: bool = False
    bitrate_kbps: int | None = None
    sample_rate_hz: int | None = None
    bit_depth: int | None = None


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    service: str | None = None
    kinds: list[Literal["album", "track", "playlist"]] = ["album", "track", "playlist"]
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)


class SearchResult(BaseModel):
    ref: str
    kind: str
    title: str
    artist: str | None = None
    album: str | None = None
    year: int | None = None
    track_count: int | None = None
    offered: Offered | None = None
    url: str | None = None


class ServiceResults(BaseModel):
    service: str
    results: list[SearchResult]
    next_page: int | None
    # The service failed or timed out; the others answered.
    error: str | None = None


class ResolveIn(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    service: str | None = None
    ref: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def _one(self) -> "ResolveIn":
        if (self.url is None) == (self.ref is None) or (self.ref is not None and not self.service):
            raise ValueError("give either url, or service and ref")
        return self


class ResolvedTrack(BaseModel):
    ref: str
    title: str
    artist: str | None = None
    album: str | None = None
    album_artist: str | None = None
    disc_number: int | None = None
    track_number: int | None = None
    duration_ms: int | None = None
    isrc: str | None = None
    offered: Offered | None = None
    status: DuplicateStatus
    recording_id: str | None = None
    # The existing original's effective (or, before the analysis, declared) quality.
    existing_quality: QualityTier | None = None


class ResolveOut(BaseModel):
    service: str
    item: SearchResult
    tracks: list[ResolvedTrack]


def clean(model: type[BaseModel], value: Any) -> dict[str, Any]:
    """The known fields of a service's answer (unknown fields are ignored, interface v1)."""
    if not isinstance(value, dict):
        return {}
    return {name: value[name] for name in model.model_fields if name in value}


class OrderIn(BaseModel):
    """Order tracks (refs) of a resolved item (``ref``) from one service."""

    service: str
    ref: str = Field(max_length=256)
    tracks: list[str] = Field(min_length=1, max_length=500)
    quality: str = Field(default="best", max_length=32)


class OrderOut(BaseModel):
    order_id: str
    job_id: str
    items: int
    already_present: int


class OrderRow(StreamRow):
    """A download order with the counts of its items (mockup Main: total, done, running,
    waiting, failed)."""

    title: str
    service_name: str
    short: str | None
    status: OrderStatus
    message: str | None
    total: int
    done: int
    running: int
    waiting: int
    failed: int
    created_at: datetime
    finished_at: datetime | None


class OrderItemRow(StreamRow):
    position: int
    title: str
    artist: str | None
    album: str | None
    offered: Offered | None
    duplicate: str
    state: OrderItemState
    waiting_reason: WaitingReason | None
    progress: float
    outcome: ItemOutcome | None
    message: str | None
