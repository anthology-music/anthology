"""Catalogue files of publishers: their imports and products; publishers without a website.

``publishers`` must not be rebuilt on SQLite: Alembic's batch mode would drop the table, and
with ``foreign_keys=ON`` that deletes or detaches every row that refers to it. The website
becomes optional by adding a column, copying, dropping the old one and renaming.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-25
"""

import hashlib
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESTAMP = sa.DateTime(timezone=True)
BATCH = 1_000
# Cannot be reached (RFC 2606).
NO_WEBSITE = "https://invalid.invalid/"


def _title_hash(title: str) -> str:
    """``matching.title_hash`` as it was at this revision."""
    compared = " ".join(unicodedata.normalize("NFKC", title or "").casefold().split())
    return hashlib.sha256(compared.encode()).hexdigest()


def _fill_title_hashes() -> None:
    rows = sa.table(
        "publications",
        sa.column("id", sa.Uuid),
        sa.column("title"),
        sa.column("title_hash"),
    )
    connection = op.get_bind()
    after = None
    while True:
        query = sa.select(rows.c.id, rows.c.title).order_by(rows.c.id).limit(BATCH)
        if after is not None:
            query = query.where(rows.c.id > after)
        batch = connection.execute(query).all()
        if not batch:
            return
        connection.execute(
            sa.update(rows)
            .where(rows.c.id == sa.bindparam("row_id"))
            .values(title_hash=sa.bindparam("key")),
            [{"row_id": row_id, "key": _title_hash(title)} for row_id, title in batch],
        )
        after = batch[-1][0]


def _replace_website(table: str, column: sa.Column, value: str) -> None:
    """Put ``column`` with ``value`` in place of ``website``."""
    op.add_column(table, column)
    op.execute(f"UPDATE {table} SET website_new = {value}")  # noqa: S608  (constants)
    op.drop_column(table, "website")
    op.execute(f"ALTER TABLE {table} RENAME COLUMN website_new TO website")


def upgrade() -> None:
    for table in ("publishers", "publisher_tests"):
        _replace_website(
            table, sa.Column("website_new", sa.String(2048), nullable=True), "website"
        )

    op.add_column(
        "publisher_searches",
        sa.Column("repeat", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("publications", sa.Column("title_hash", sa.String(64), nullable=True))
    _fill_title_hashes()
    op.create_index("ix_publications_title_hash", "publications", ["publisher_id", "title_hash"])

    op.create_table(
        "publisher_catalogues",
        sa.Column("publisher_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Uuid(), nullable=True),
        sa.Column("pending_generation", sa.Uuid(), nullable=True),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(32), nullable=True),
        sa.Column("file_name", sa.String(255), nullable=True),
        sa.Column("columns_json", sa.Text(), nullable=True),
        sa.Column("report_json", sa.Text(), nullable=True),
        sa.Column("products", sa.Integer(), nullable=False),
        sa.Column("imported_at", TIMESTAMP, nullable=True),
        sa.Column("imported_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["publisher_id"],
            ["publishers.id"],
            name=op.f("fk_publisher_catalogues_publisher_id_publishers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["imported_by"],
            ["users.id"],
            name=op.f("fk_publisher_catalogues_imported_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("publisher_id", name=op.f("pk_publisher_catalogues")),
    )
    op.create_index(
        "ix_publisher_catalogues_imported_by", "publisher_catalogues", ["imported_by"]
    )

    op.create_table(
        "catalogue_products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("publisher_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title_key", sa.Text(), nullable=False),
        sa.Column("product_key", sa.String(64), nullable=False),
        sa.Column("last_names", sa.Text(), nullable=False),
        sa.Column("hit_json", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["publisher_id"],
            ["publishers.id"],
            name=op.f("fk_catalogue_products_publisher_id_publishers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalogue_products")),
    )
    for name, column in (("title", "title_key"), ("key", "product_key")):
        op.create_index(
            f"ix_catalogue_products_{name}",
            "catalogue_products",
            ["publisher_id", "generation", column],
        )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_catalogue_products_title_trigram ON catalogue_products "
            "USING gin (title_key gin_trgm_ops)"
        )


def downgrade() -> None:
    op.drop_table("catalogue_products")
    op.drop_table("publisher_catalogues")
    op.drop_index("ix_publications_title_hash", table_name="publications")
    op.drop_column("publications", "title_hash")
    op.drop_column("publisher_searches", "repeat")
    op.execute("UPDATE publishers SET active = false WHERE website IS NULL")
    for table in ("publishers", "publisher_tests"):
        _replace_website(
            table,
            # SQLite adds a column that may not be empty only with a default.
            sa.Column("website_new", sa.String(2048), server_default=NO_WEBSITE, nullable=False),
            f"COALESCE(website, '{NO_WEBSITE}')",
        )
