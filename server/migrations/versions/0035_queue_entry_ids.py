"""Entries of play queues never get the ID of a deleted one on SQLite either: clients compare
the entries by ID. PostgreSQL never reuses one.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rebuild(**table_kwargs: bool) -> None:
    if op.get_bind().dialect.name != "sqlite":
        return
    with op.batch_alter_table(
        "play_queue_entries", recreate="always", table_kwargs=table_kwargs
    ):
        pass


def upgrade() -> None:
    _rebuild(sqlite_autoincrement=True)


def downgrade() -> None:
    _rebuild()
