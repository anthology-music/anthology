"""Publishers, their last test search and the stored answers of their sites (spec: publishers)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from anthology.db import Base
from anthology.db.enums import str_enum
from anthology.db.types import UTCDateTime, sort_text, utcnow


class TestState(enum.StrEnum):
    RUNNING = "running"
    OK = "ok"
    NOTHING_FOUND = "nothing_found"
    FAILED = "failed"


class PageOutcome(enum.StrEnum):
    """What the request for one address ended with."""

    PAGE = "page"
    REDIRECT = "redirect"
    ROBOTS_DISALLOWED = "robots_disallowed"
    REFUSED = "refused"
    NOT_METADATA = "not_metadata"
    TOO_LARGE = "too_large"
    FAILED = "failed"


class Publisher(Base):
    __tablename__ = "publishers"
    __table_args__ = (Index("ix_publishers_sort", "sort_name", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    # The folded name: unique, and the order of the list.
    sort_name: Mapped[str] = mapped_column(sort_text(1024), unique=True)
    country: Mapped[str | None] = mapped_column(String(64))
    website: Mapped[str] = mapped_column(String(2048))
    adapter_type: Mapped[str] = mapped_column(String(64))
    adapter_config_json: Mapped[str] = mapped_column(Text, default="{}")
    # For profiles (change publisher-adapters-core-split); unused so far.
    profile_ref: Mapped[str | None] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, default=6)
    last_queried_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    config_version: Mapped[int] = mapped_column(Integer, default=1)
    terms_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    terms_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PublisherTest(Base):
    """The last test search of a publisher, with the configuration it uses."""

    __tablename__ = "publisher_tests"

    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publishers.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    query_title: Mapped[str] = mapped_column(String(500))
    query_person: Mapped[str | None] = mapped_column(String(500))
    config_version: Mapped[int] = mapped_column(Integer)
    # The configuration the test started with: a change meanwhile does not alter it.
    website: Mapped[str] = mapped_column(String(2048))
    adapter_type: Mapped[str] = mapped_column(String(64))
    adapter_config_json: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    state: Mapped[TestState] = mapped_column(str_enum(TestState, "state"))
    code: Mapped[str | None] = mapped_column(String(32))
    detail: Mapped[str | None] = mapped_column(String(255))
    hits_json: Mapped[str] = mapped_column(Text, default="[]")
    requests_json: Mapped[str] = mapped_column(Text, default="[]")


class PublisherPage(Base):
    """A stored answer of a publisher's site, or why an address gave none."""

    __tablename__ = "publisher_pages"

    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publishers.id", ondelete="CASCADE"), primary_key=True
    )
    url_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    outcome: Mapped[PageOutcome] = mapped_column(str_enum(PageOutcome, "outcome"))
    reason: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[int | None] = mapped_column(Integer)
    redirect_url: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str | None] = mapped_column(String(255))
    body: Mapped[bytes | None] = mapped_column(LargeBinary)  # zlib
    robots: Mapped[str | None] = mapped_column(String(16))
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
