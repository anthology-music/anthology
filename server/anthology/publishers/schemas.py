"""Schemas of the publisher administration and its stream (spec: publishers)."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator

from anthology.publishers.adapters.base import FieldKind
from anthology.publishers.adapters.loading import FailureReason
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
    # Its products come from an imported file; the site is never queried.
    reads_catalogue: bool


class PluginOut(BaseModel):
    """A distribution of the plugin folder; ``name``: of its metadata folder if the metadata
    cannot be read."""

    name: str
    version: str | None
    license: str | None
    adapters: list[str]
    state: Literal["loaded", "failed"]
    reason: FailureReason | None


class ProfileSource(BaseModel):
    """A profile document as text, and the address it was read from."""

    document: str
    url: str | None = Field(default=None, max_length=2048)


class PublisherIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    country: str | None = Field(default=None, max_length=64)
    # Needed unless the adapter reads a catalogue file.
    website: str | None = Field(default=None, max_length=2048)
    adapter_type: str = Field(min_length=1, max_length=64)
    adapter_config: dict[str, Any] = Field(default_factory=dict)
    rate_limit_per_min: int = Field(default=6, ge=1, le=60)
    # The profile the values come from, possibly edited.
    profile: ProfileSource | None = None


class PublisherPatch(BaseModel):
    """Fields left out stay as they are; a website given as null or empty is removed."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    country: str | None = Field(default=None, max_length=64)
    website: str | None = Field(default=None, max_length=2048)
    adapter_type: str | None = Field(default=None, min_length=1, max_length=64)
    adapter_config: dict[str, Any] | None = None
    rate_limit_per_min: int | None = Field(default=None, ge=1, le=60)


class PublisherOut(BaseModel):
    id: str
    name: str
    country: str | None
    website: str | None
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
    # ``id@version`` of the imported profile and the address it was read from.
    profile_ref: str | None
    profile_url: str | None


class ProfileReadIn(BaseModel):
    """Either the document or the address to read it from."""

    document: str | None = None
    url: str | None = Field(default=None, max_length=2048)

    @model_validator(mode="after")
    def _one_source(self) -> "ProfileReadIn":
        if (self.document is None) == (self.url is None):
            raise ValueError("either document or url")
        return self


class ProfileValuesOut(BaseModel):
    """A profile's values as they would be stored."""

    id: str
    version: int
    name: str
    country: str | None
    website: str
    adapter_type: str
    adapter_config: dict[str, Any]
    rate_limit_per_min: int


class ProfileReadOut(BaseModel):
    """``same_profile`` and ``same_name``: publishers that use them already."""

    document: str
    url: str | None
    profile: ProfileValuesOut
    same_profile: list[str]
    same_name: list[str]


class ProfileCompareIn(BaseModel):
    """Without a document, the publisher's address is read."""

    document: str | None = None


class ProfileChangeOut(BaseModel):
    """One value the newer version changes. ``field``: ``name``, ``country``, ``website``,
    ``rate_limit_per_min``, ``adapter_config.<option>`` (null: the option is missing) or
    ``adapter`` (``adapter_type`` and ``adapter_config`` as one choice). A ``conflict`` was also
    changed locally; ``take`` is the preselection."""

    field: str
    current: Any
    new: Any
    conflict: bool
    take: bool


class ProfileCompareOut(BaseModel):
    document: str
    version: int
    current_version: int
    changes: list[ProfileChangeOut]
    token: str


class ProfileUpdateIn(BaseModel):
    document: str
    token: str
    take: list[str]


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
    # A language model read the values.
    from_model: bool = False


class LanguageModelOut(BaseModel):
    name: str
    host: str


class LanguageModelInfoOut(BaseModel):
    """The language model of the installation, None without one, and the adapter types that
    need one."""

    model: LanguageModelOut | None
    adapters: list[str]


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
    website: str | None
    adapter_type: str
    status: Status
    rate_limit_per_min: int
    last_queried_at: datetime | None
    test_state: TestState | None
    test_code: str | None
    profile_ref: str | None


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


class StartedJobOut(BaseModel):
    job_id: str


CatalogueField = Literal[
    "title",
    "composers",
    "arrangers",
    "original_title",
    "instrumentation",
    "grade",
    "duration_sec",
    "order_number",
    "ismn",
    "iswc",
    "link",
]


class CatalogueUploadOut(BaseModel):
    upload: str
    file_name: str


class CataloguePreviewOut(BaseModel):
    """The first rows of a sheet as text. ``heading_row`` (from 1) and ``columns`` (field ->
    column index) are the given or suggested ones; ``heading_row`` is null if no row looks
    like headings. ``sheets`` is empty for CSV."""

    file_name: str
    sheets: list[str]
    sheet: str | None
    rows: list[list[str]]
    heading_row: int | None
    columns: dict[CatalogueField, int]


class CatalogueImportIn(BaseModel):
    """The title column is required."""

    upload: str
    sheet: str | None = Field(default=None, max_length=255)
    heading_row: int = Field(ge=1, le=20)
    columns: dict[CatalogueField, Annotated[int, Field(ge=0, le=99)]]


class RowsLeftOut(BaseModel):
    """``rows``: the first row numbers."""

    count: int
    rows: list[int]


class CatalogueReport(BaseModel):
    rows: int  # taken over
    no_title: RowsLeftOut
    duplicate: RowsLeftOut


class CatalogueOut(BaseModel):
    """The catalogue of a publisher. File, products, time and report: of the imported file;
    ``code``: why the last import failed, with the ``limit`` a file exceeded; ``job_id``: the
    running import."""

    file_name: str | None
    products: int
    imported_at: datetime | None
    report: CatalogueReport | None
    code: str | None
    limit: int | None
    job_id: str | None
