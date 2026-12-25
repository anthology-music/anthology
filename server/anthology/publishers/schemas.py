"""Schemas of the publisher administration and its stream (spec: publishers)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from anthology.publishers.adapters.base import FieldKind
from anthology.publishers.models import SearchOutcome, TestState
from anthology.sync.messages import StreamRow

Status = Literal["active", "inactive", "unavailable"]


class ConfigFieldOut(BaseModel):
    name: str
    kind: FieldKind
    required: bool
    default: str | int | None


class AdapterOut(BaseModel):
    """An installed adapter type with the inputs of its configuration."""

    type: str
    fields: list[ConfigFieldOut]


class PublisherIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    country: str | None = Field(default=None, max_length=64)
    website: str = Field(min_length=1, max_length=2048)
    adapter_type: str = Field(min_length=1, max_length=64)
    adapter_config: dict[str, Any] = Field(default_factory=dict)
    rate_limit_per_min: int = Field(default=6, ge=1, le=60)


class PublisherPatch(BaseModel):
    """Fields left out stay as they are."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    country: str | None = Field(default=None, max_length=64)
    website: str | None = Field(default=None, min_length=1, max_length=2048)
    adapter_type: str | None = Field(default=None, min_length=1, max_length=64)
    adapter_config: dict[str, Any] | None = None
    rate_limit_per_min: int | None = Field(default=None, ge=1, le=60)


class PublisherOut(BaseModel):
    id: str
    name: str
    country: str | None
    website: str
    adapter_type: str
    adapter_config: dict[str, Any]
    rate_limit_per_min: int
    status: Status
    active: bool
    # A test search counts for activation only with the same version.
    config_version: int
    terms_confirmed_by: str | None
    terms_confirmed_at: datetime | None
    last_queried_at: datetime | None


class ActivateIn(BaseModel):
    terms_confirmed: bool = False


class TestIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    person: str | None = Field(default=None, max_length=500)


class HitOut(BaseModel):
    title: str | None
    composers: list[str]
    arrangers: list[str]
    original_title: str | None
    instrumentation: str | None
    grade: str | None
    duration_sec: int | None
    order_number: str | None
    ismn: str | None
    iswc: str | None
    link: str | None
    excerpts: dict[str, str]


class RequestOut(BaseModel):
    """One address of a test search; values of query parameters other than the search term
    are masked."""

    url: str
    status: int | None
    outcome: str
    reason: str | None
    robots: Literal["allowed", "disallowed"] | None
    cached: bool


class TestOut(BaseModel):
    """The last test search. ``code`` says why it failed; ``detail`` is the refused host or
    the HTTP status."""

    state: TestState
    code: str | None
    detail: str | None
    job_id: str | None
    title: str
    person: str | None
    config_version: int
    started_at: datetime
    hits: list[HitOut]
    requests: list[RequestOut]


class PublisherRow(StreamRow):
    name: str
    country: str | None
    website: str
    adapter_type: str
    status: Status
    rate_limit_per_min: int
    last_queried_at: datetime | None
    test_state: TestState | None
    test_code: str | None


class WorkEditionRow(StreamRow):
    """An edition of a work; ``fetched_at``: when its page was read."""

    publisher: str
    title: str
    order_number: str | None
    ismn: str | None
    instrumentation: str | None
    grade: str | None
    duration_sec: int | None
    link: str | None
    fetched_at: datetime


class PublisherSearchRow(StreamRow):
    """The searches of a work at one active publisher; ``job_id``: the running search."""

    publisher: str
    outcome: SearchOutcome | None
    code: str | None
    matches: int | None
    searched_at: datetime | None
    job_id: str | None


class SearchStartedOut(BaseModel):
    job_id: str
