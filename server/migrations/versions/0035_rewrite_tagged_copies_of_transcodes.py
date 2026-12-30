"""Tagged copies of transcodes are written anew (change android-app).

The tagger left the positions in the index of their fragments where the fragments were before
it wrote the tags, so that players could not seek in them. Marked stale, they are written again
at their next request, or removed by the next sweep. Transcodes and copies of originals stay.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-30
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    cache = sa.table(
        "transcode_cache",
        sa.column("variant_key", sa.String),
        sa.column("kind", sa.String),
        sa.column("format", sa.String),
        sa.column("status", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.execute(
        cache.update()
        .where(
            cache.c.kind == "tagged_copy",
            cache.c.format.in_(["aac", "alac"]),
            # A copy of an original (in the same formats) has "original" for its variant.
            cache.c.variant_key.not_like("%:original:%"),
            cache.c.status != "running",
        )
        .values(status="failed", created_at=datetime(2000, 1, 1, tzinfo=UTC))
    )


def downgrade() -> None:
    pass  # the copies are written again either way
