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
    UniqueConstraint,
    Uuid,
    false,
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
    # None only for a publisher whose adapter reads a catalogue file.
    website: Mapped[str | None] = mapped_column(String(2048))
    adapter_type: Mapped[str] = mapped_column(String(64))
    adapter_config_json: Mapped[str] = mapped_column(Text, default="{}")
    # ``id@version`` of the imported profile; the rest is in ``publisher_profiles``.
    profile_ref: Mapped[str | None] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, default=6)
    last_queried_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    config_version: Mapped[int] = mapped_column(Integer, default=1)
    # The last job of the automatic search.
    catalogue_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    terms_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    terms_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # The host of the language model (with the port) the terms were confirmed for; None for a
    # publisher whose adapter uses no model, or without a confirmation.
    confirmed_model_host: Mapped[str | None] = mapped_column(String(255))


class PublisherProfile(Base):
    """The profile a publisher was imported from. Its own table, so that the document's values
    are not part of every query for publishers."""

    __tablename__ = "publisher_profiles"

    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publishers.id", ondelete="CASCADE"), primary_key=True
    )
    # Identifier, version and the values as they would be stored for a publisher.
    base_json: Mapped[str] = mapped_column(Text)
    # Where it was read from; may contain an access token.
    url: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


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
    website: Mapped[str | None] = mapped_column(String(2048))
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
    # The answer's header reserves text and data mining (spec: publishers, Pages reserved).
    mining_reserved: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class PublisherExtraction(Base):
    """A stored answer of the language model about the text of a page of a publisher."""

    __tablename__ = "publisher_extractions"

    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publishers.id", ondelete="CASCADE"), primary_key=True
    )
    # Hash of the interface, host, model, kind of page, text and the version of the request.
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The checked answer; None: the answer could not be used (kept for a day).
    answer_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    used_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class Publication(Base):
    """A product of a publisher's catalogue that matched a work (spec: publishers, Editions of
    works). Without a publisher once it was deleted; ``publisher_name`` stays."""

    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint("publisher_id", "product_key"),
        Index("ix_publications_ismn", "ismn"),
        Index("ix_publications_title_hash", "publisher_id", "title_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    publisher_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("publishers.id", ondelete="SET NULL")
    )
    # Name and title order the editions of a work.
    publisher_name: Mapped[str] = mapped_column(sort_text(255))
    # Hash of the product link, else of the order number, else of the ISMN; of a product of a
    # catalogue file the hash of what its row holds (``matching.identity``).
    product_key: Mapped[str] = mapped_column(String(64))
    # ``matching.title_hash`` of the title.
    title_hash: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text().with_variant(Text(collation="C"), "postgresql"))
    composer: Mapped[str | None] = mapped_column(Text)
    arrangers_json: Mapped[str] = mapped_column(Text, default="[]")
    original_title: Mapped[str | None] = mapped_column(Text)
    instrumentation: Mapped[str | None] = mapped_column(Text)
    grade: Mapped[str | None] = mapped_column(Text)
    duration_sec: Mapped[int | None] = mapped_column(Integer)
    order_number: Mapped[str | None] = mapped_column(Text)
    ismn: Mapped[str | None] = mapped_column(String(32))
    iswc: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # A language model read the values (spec: publishers, Products read by a language model).
    from_model: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class LinkState(enum.StrEnum):
    LINKED = "linked"
    # Unlinked and rejected remember a person's decision: no search links or suggests again.
    UNLINKED = "unlinked"
    REJECTED = "rejected"


class LinkOrigin(enum.StrEnum):
    IDENTIFIER = "identifier"
    REVIEW = "review"


class PublicationWork(Base):
    """Whether a publication is an edition of a work."""

    __tablename__ = "publication_works"
    __table_args__ = (Index("ix_publication_works_work", "work_id", "publication_id"),)

    publication_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publications.id", ondelete="CASCADE"), primary_key=True
    )
    work_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("works.id", ondelete="CASCADE"), primary_key=True
    )
    state: Mapped[LinkState] = mapped_column(str_enum(LinkState, "state"))
    origin: Mapped[LinkOrigin] = mapped_column(str_enum(LinkOrigin, "origin"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SearchOutcome(enum.StrEnum):
    FOUND = "found"
    NOTHING_FOUND = "nothing_found"
    FAILED = "failed"


class PublisherSearch(Base):
    """The searches of one work at one publisher."""

    __tablename__ = "publisher_searches"
    __table_args__ = (
        Index("ix_publisher_searches_due", "publisher_id", "next_at"),
        Index("ix_publisher_searches_work", "work_id"),
    )

    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publishers.id", ondelete="CASCADE"), primary_key=True
    )
    work_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("works.id", ondelete="CASCADE"), primary_key=True
    )
    searched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    config_version: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[SearchOutcome | None] = mapped_column(str_enum(SearchOutcome, "outcome"))
    code: Mapped[str | None] = mapped_column(String(32))
    matches: Mapped[int | None] = mapped_column(Integer)
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Due although the work is no arrangement: an imported catalogue file is searched once
    # for the works it concerns.
    repeat: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # The running or last manual search.
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    # First attempt of the running search.
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PublisherCatalogue(Base):
    """The imported catalogue file of a publisher and its import (spec: publishers, Catalogue
    import). ``generation`` is the visible set of products, None before the first import;
    ``pending_generation`` the one a running import writes."""

    __tablename__ = "publisher_catalogues"
    __table_args__ = (Index("ix_publisher_catalogues_imported_by", "imported_by"),)

    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publishers.id", ondelete="CASCADE"), primary_key=True
    )
    generation: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    pending_generation: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # The running or last import, and why it failed.
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    code: Mapped[str | None] = mapped_column(String(32))
    # Of the visible generation.
    file_name: Mapped[str | None] = mapped_column(String(255))
    columns_json: Mapped[str | None] = mapped_column(Text)
    report_json: Mapped[str | None] = mapped_column(Text)
    products: Mapped[int] = mapped_column(Integer, default=0)
    imported_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    imported_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class CatalogueProduct(Base):
    """One row of a catalogue file. PostgreSQL has a trigram index on ``title_key`` as well
    (migration 0030)."""

    __tablename__ = "catalogue_products"
    __table_args__ = (
        Index("ix_catalogue_products_title", "publisher_id", "generation", "title_key"),
        Index("ix_catalogue_products_key", "publisher_id", "generation", "product_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    publisher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publishers.id", ondelete="CASCADE"))
    generation: Mapped[uuid.UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    title_key: Mapped[str] = mapped_column(Text)
    product_key: Mapped[str] = mapped_column(String(64))
    last_names: Mapped[str] = mapped_column(Text)
    hit_json: Mapped[str] = mapped_column(Text)
