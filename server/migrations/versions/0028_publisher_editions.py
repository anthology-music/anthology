"""Editions of works from publishers, their searches and the review of work assignments; the
lookup keys of works and persons; publishers in the search.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-25
"""

from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

from anthology.works.keys import name_key, title_key

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESTAMP = sa.DateTime(timezone=True)
SORT_NAME = sa.String(255).with_variant(sa.String(255, collation="C"), "postgresql")
SORT_TITLE = sa.Text().with_variant(sa.Text(collation="C"), "postgresql")
BATCH = 1_000
TYPES = (
    "recording_match",
    "musicbrainz_suggestion",
    "import_title",
    "import_replacement",
    "quality_finding",
    "tag_conflict",
)
ORIGINS = ("fuzzy_match", "musicbrainz", "import", "quality_analysis")
SUPPRESSING = "status IN ('open', 'deferred', 'rejected')"


def _check(table: str, column: str, values: tuple[str, ...]) -> sa.CheckConstraint:
    return sa.CheckConstraint(_allowed(column, values), name=op.f(f"ck_{table}_{column}"))


def _allowed(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(f"'{value}'" for value in values)})"


def _fk(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete=ondelete
    )


def _fill_keys(table: str, source: str, column: str, key: Callable[[str], str]) -> None:
    rows = sa.table(table, sa.column("id", sa.Uuid), sa.column(source), sa.column(column))
    connection = op.get_bind()
    after = None
    while True:
        query = sa.select(rows.c.id, rows.c[source]).order_by(rows.c.id).limit(BATCH)
        if after is not None:
            query = query.where(rows.c.id > after)
        batch = connection.execute(query).all()
        if not batch:
            return
        connection.execute(
            sa.update(rows)
            .where(rows.c.id == sa.bindparam("row_id"))
            .values({column: sa.bindparam("key")}),
            [{"row_id": row_id, "key": key(text)} for row_id, text in batch],
        )
        after = batch[-1][0]


def _review_values(types: tuple[str, ...], origins: tuple[str, ...]) -> None:
    """The allowed types and origins of the review tables."""
    # SQLite rebuilds the table; the partial index is not reflected with its condition.
    op.drop_index("uq_review_items_suppression_key", table_name="review_items")
    for table in ("review_items", "review_counters"):
        with op.batch_alter_table(table) as batch:
            for column, values in (("type", types), ("origin", origins)):
                batch.drop_constraint(op.f(f"ck_{table}_{column}"), type_="check")
                batch.create_check_constraint(
                    op.f(f"ck_{table}_{column}"), _allowed(column, values)
                )
    op.create_index(
        "uq_review_items_suppression_key",
        "review_items",
        ["suppression_key"],
        unique=True,
        postgresql_where=sa.text(SUPPRESSING),
        sqlite_where=sa.text(SUPPRESSING),
    )


def upgrade() -> None:
    for table, source, column, key in (
        ("works", "title", "title_key", title_key),
        ("persons", "name", "name_key", name_key),
    ):
        op.add_column(
            table, sa.Column(column, sa.String(512), nullable=False, server_default="")
        )
        _fill_keys(table, source, column, key)
        op.create_index(f"ix_{table}_{column}", table, [column])
    op.add_column("publishers", sa.Column("catalogue_job_id", sa.Uuid(), nullable=True))
    op.create_table(
        "publications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("publisher_id", sa.Uuid(), nullable=True),
        sa.Column("publisher_name", SORT_NAME, nullable=False),
        sa.Column("product_key", sa.String(64), nullable=False),
        sa.Column("title", SORT_TITLE, nullable=False),
        sa.Column("composer", sa.Text(), nullable=True),
        sa.Column("arrangers_json", sa.Text(), nullable=False),
        sa.Column("original_title", sa.Text(), nullable=True),
        sa.Column("instrumentation", sa.Text(), nullable=True),
        sa.Column("grade", sa.Text(), nullable=True),
        sa.Column("duration_sec", sa.Integer(), nullable=True),
        sa.Column("order_number", sa.Text(), nullable=True),
        sa.Column("ismn", sa.String(32), nullable=True),
        sa.Column("iswc", sa.Text(), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("fetched_at", TIMESTAMP, nullable=False),
        _fk("publications", "publisher_id", "publishers", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_publications")),
        sa.UniqueConstraint(
            "publisher_id", "product_key", name=op.f("uq_publications_publisher_id_product_key")
        ),
    )
    op.create_index("ix_publications_ismn", "publications", ["ismn"])
    op.create_table(
        "publication_works",
        sa.Column("publication_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("origin", sa.String(32), nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        _check("publication_works", "state", ("linked", "unlinked", "rejected")),
        _check("publication_works", "origin", ("identifier", "review")),
        _fk("publication_works", "publication_id", "publications", "CASCADE"),
        _fk("publication_works", "work_id", "works", "CASCADE"),
        sa.PrimaryKeyConstraint("publication_id", "work_id", name=op.f("pk_publication_works")),
    )
    op.create_index(
        "ix_publication_works_work", "publication_works", ["work_id", "publication_id"]
    )
    op.create_table(
        "publisher_searches",
        sa.Column("publisher_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("searched_at", TIMESTAMP, nullable=True),
        sa.Column("config_version", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(32), nullable=True),
        sa.Column("code", sa.String(32), nullable=True),
        sa.Column("matches", sa.Integer(), nullable=True),
        sa.Column("next_at", TIMESTAMP, nullable=True),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", TIMESTAMP, nullable=True),
        _check("publisher_searches", "outcome", ("found", "nothing_found", "failed")),
        _fk("publisher_searches", "publisher_id", "publishers", "CASCADE"),
        _fk("publisher_searches", "work_id", "works", "CASCADE"),
        sa.PrimaryKeyConstraint("publisher_id", "work_id", name=op.f("pk_publisher_searches")),
    )
    op.create_index(
        "ix_publisher_searches_due", "publisher_searches", ["publisher_id", "next_at"]
    )
    op.create_index("ix_publisher_searches_work", "publisher_searches", ["work_id"])
    op.create_index(op.f("ix_publisher_searches_job_id"), "publisher_searches", ["job_id"])
    _review_values((*TYPES, "work_assignment"), (*ORIGINS, "publisher"))
    op.create_index(
        "ix_review_items_group_source", "review_items", ["status", "type", "group_source"]
    )
    op.add_column(
        "search_documents",
        sa.Column("publisher", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    # The entries do not fit the narrower constraints.
    for table in ("review_items", "review_counters"):
        op.execute(f"DELETE FROM {table} WHERE type = 'work_assignment'")
    # Not batch_alter_table: rebuilding the table on SQLite would lose the full-text triggers.
    op.drop_column("search_documents", "publisher")
    op.drop_index("ix_review_items_group_source", table_name="review_items")
    _review_values(TYPES, ORIGINS)
    for table in ("publisher_searches", "publication_works", "publications"):
        op.drop_table(table)
    op.drop_column("publishers", "catalogue_job_id")
    for table, column in (("persons", "name_key"), ("works", "title_key")):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
        op.drop_column(table, column)
