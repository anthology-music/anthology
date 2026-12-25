"""The language model: its stored answers and daily requests, what it read, the host the terms
were confirmed for, pages reserved from text and data mining, and the origin of its review
entries.

``publishers`` and ``publications`` must not be rebuilt on SQLite: only ``ADD COLUMN``.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESTAMP = sa.DateTime(timezone=True)
ORIGINS = ("fuzzy_match", "musicbrainz", "import", "quality_analysis", "publisher")
SUPPRESSING = "status IN ('open', 'deferred', 'rejected')"


def _origins(origins: tuple[str, ...]) -> None:
    """The allowed origins of the review tables."""
    allowed = f"origin IN ({', '.join(f"'{value}'" for value in origins)})"
    # SQLite rebuilds the table; the partial index is not reflected with its condition.
    op.drop_index("uq_review_items_suppression_key", table_name="review_items")
    for table in ("review_items", "review_counters"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(op.f(f"ck_{table}_origin"), type_="check")
            batch.create_check_constraint(op.f(f"ck_{table}_origin"), allowed)
    op.create_index(
        "uq_review_items_suppression_key",
        "review_items",
        ["suppression_key"],
        unique=True,
        postgresql_where=sa.text(SUPPRESSING),
        sqlite_where=sa.text(SUPPRESSING),
    )


def upgrade() -> None:
    # A cache: the reservation header of the stored pages is unknown.
    op.execute("DELETE FROM publisher_pages")
    op.add_column(
        "publisher_pages",
        sa.Column("mining_reserved", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "publications",
        sa.Column("from_model", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "publishers", sa.Column("confirmed_model_host", sa.String(255), nullable=True)
    )
    op.create_table(
        "publisher_extractions",
        sa.Column("publisher_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("answer_json", sa.Text(), nullable=True),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        sa.Column("used_at", TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(
            ["publisher_id"],
            ["publishers.id"],
            name=op.f("fk_publisher_extractions_publisher_id_publishers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("publisher_id", "key", name=op.f("pk_publisher_extractions")),
    )
    op.create_index(
        op.f("ix_publisher_extractions_used_at"), "publisher_extractions", ["used_at"]
    )
    op.create_table(
        "language_model_usage",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_language_model_usage")),
    )
    _origins((*ORIGINS, "llm"))


def downgrade() -> None:
    op.execute("UPDATE review_items SET origin = 'publisher' WHERE origin = 'llm'")
    # The key of a counter contains the origin: add the values to the publisher's counters.
    same = (
        "l.type = review_counters.type AND l.confidence = review_counters.confidence "
        "AND l.status = review_counters.status AND l.origin = 'llm'"
    )
    op.execute(
        "UPDATE review_counters SET value = value + "
        f"(SELECT l.value FROM review_counters AS l WHERE {same}) "
        f"WHERE origin = 'publisher' AND EXISTS (SELECT 1 FROM review_counters AS l WHERE {same})"
    )
    op.execute(
        "INSERT INTO review_counters (type, origin, confidence, status, value) "
        "SELECT l.type, 'publisher', l.confidence, l.status, l.value FROM review_counters AS l "
        "WHERE l.origin = 'llm' AND NOT EXISTS (SELECT 1 FROM review_counters AS p "
        "WHERE p.type = l.type AND p.confidence = l.confidence AND p.status = l.status "
        "AND p.origin = 'publisher')"
    )
    op.execute("DELETE FROM review_counters WHERE origin = 'llm'")
    _origins(ORIGINS)
    op.drop_table("language_model_usage")
    op.drop_table("publisher_extractions")
    op.drop_column("publishers", "confirmed_model_host")
    op.drop_column("publications", "from_model")
    op.drop_column("publisher_pages", "mining_reserved")
