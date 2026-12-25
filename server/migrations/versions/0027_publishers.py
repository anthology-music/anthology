"""Publisher registry, its test searches and stored pages; wider request slot targets.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESTAMP = sa.DateTime(timezone=True)
SORT = sa.String(1024).with_variant(sa.String(1024, collation="C"), "postgresql")


def _check(table: str, column: str, values: tuple[str, ...]) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=op.f(f"ck_{table}_{column}"))


def _fk(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete=ondelete
    )


def upgrade() -> None:
    op.create_table(
        "publishers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("sort_name", SORT, nullable=False),
        sa.Column("country", sa.String(64), nullable=True),
        sa.Column("website", sa.String(2048), nullable=False),
        sa.Column("adapter_type", sa.String(64), nullable=False),
        sa.Column("adapter_config_json", sa.Text(), nullable=False),
        sa.Column("profile_ref", sa.String(255), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("rate_limit_per_min", sa.Integer(), nullable=False),
        sa.Column("last_queried_at", TIMESTAMP, nullable=True),
        sa.Column("config_version", sa.Integer(), nullable=False),
        sa.Column("terms_confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("terms_confirmed_at", TIMESTAMP, nullable=True),
        _fk("publishers", "terms_confirmed_by", "users", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_publishers")),
        sa.UniqueConstraint("sort_name", name=op.f("uq_publishers_sort_name")),
    )
    op.create_index("ix_publishers_sort", "publishers", ["sort_name", "id"])
    op.create_index(
        op.f("ix_publishers_terms_confirmed_by"), "publishers", ["terms_confirmed_by"]
    )
    op.create_table(
        "publisher_tests",
        sa.Column("publisher_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("query_title", sa.String(500), nullable=False),
        sa.Column("query_person", sa.String(500), nullable=True),
        sa.Column("config_version", sa.Integer(), nullable=False),
        sa.Column("website", sa.String(2048), nullable=False),
        sa.Column("adapter_type", sa.String(64), nullable=False),
        sa.Column("adapter_config_json", sa.Text(), nullable=False),
        sa.Column("started_at", TIMESTAMP, nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("code", sa.String(32), nullable=True),
        sa.Column("detail", sa.String(255), nullable=True),
        sa.Column("hits_json", sa.Text(), nullable=False),
        sa.Column("requests_json", sa.Text(), nullable=False),
        _check("publisher_tests", "state", ("running", "ok", "nothing_found", "failed")),
        _fk("publisher_tests", "publisher_id", "publishers", "CASCADE"),
        sa.PrimaryKeyConstraint("publisher_id", name=op.f("pk_publisher_tests")),
    )
    op.create_index(op.f("ix_publisher_tests_job_id"), "publisher_tests", ["job_id"])
    op.create_table(
        "publisher_pages",
        sa.Column("publisher_id", sa.Uuid(), nullable=False),
        sa.Column("url_hash", sa.String(64), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("redirect_url", sa.Text(), nullable=True),
        sa.Column("content_type", sa.String(255), nullable=True),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column("robots", sa.String(16), nullable=True),
        sa.Column("fetched_at", TIMESTAMP, nullable=False),
        sa.Column("expires_at", TIMESTAMP, nullable=False),
        _check(
            "publisher_pages",
            "outcome",
            (
                "page",
                "redirect",
                "robots_disallowed",
                "refused",
                "not_metadata",
                "too_large",
                "failed",
            ),
        ),
        _fk("publisher_pages", "publisher_id", "publishers", "CASCADE"),
        sa.PrimaryKeyConstraint("publisher_id", "url_hash", name=op.f("pk_publisher_pages")),
    )
    op.create_index(op.f("ix_publisher_pages_fetched_at"), "publisher_pages", ["fetched_at"])
    op.create_index(op.f("ix_publisher_pages_expires_at"), "publisher_pages", ["expires_at"])
    with op.batch_alter_table("lookup_schedule") as batch:
        batch.alter_column(
            "target", existing_type=sa.String(32), type_=sa.String(64), existing_nullable=False
        )


def downgrade() -> None:
    # The publishers' slots do not fit the narrow column.
    op.execute("DELETE FROM lookup_schedule WHERE target LIKE 'publisher:%'")
    with op.batch_alter_table("lookup_schedule") as batch:
        batch.alter_column(
            "target", existing_type=sa.String(64), type_=sa.String(32), existing_nullable=False
        )
    op.drop_table("publisher_pages")
    op.drop_table("publisher_tests")
    op.drop_table("publishers")
