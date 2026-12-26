"""Offline marks, the last change of every favorite and the client's ID of a play (change
offline-sync).

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MARK_TARGETS = ("release", "playlist")
FAVORITE_TARGETS = ("recording", "release", "artist", "work")


def _target_type(table: str, values: tuple[str, ...]) -> list:
    return [
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.CheckConstraint(
            f"target_type IN ({', '.join(f"'{value}'" for value in values)})",
            name=op.f(f"ck_{table}_target_type"),
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "offline_marks",
        sa.Column("user_device_id", sa.Uuid(), nullable=False),
        *_target_type("offline_marks", MARK_TARGETS),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_device_id"],
            ["user_devices.id"],
            name=op.f("fk_offline_marks_user_device_id_user_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_device_id", "target_type", "target_id", name=op.f("pk_offline_marks")
        ),
    )
    op.create_index("ix_offline_marks_target", "offline_marks", ["target_id", "target_type"])

    op.create_table(
        "favorite_states",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        *_target_type("favorite_states", FAVORITE_TARGETS),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("favorite", sa.Boolean(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_favorite_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "target_type", "target_id", name=op.f("pk_favorite_states")
        ),
    )
    op.create_index(op.f("ix_favorite_states_target_id"), "favorite_states", ["target_id"])
    op.execute(
        "INSERT INTO favorite_states (user_id, target_type, target_id, favorite, changed_at) "
        "SELECT user_id, target_type, target_id, TRUE, created_at FROM favorites"
    )

    op.add_column("play_history", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_index(
        "ix_play_history_user_client", "play_history", ["user_id", "client_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_play_history_user_client", table_name="play_history")
    with op.batch_alter_table("play_history") as batch:
        batch.drop_column("client_id")
    op.drop_table("favorite_states")
    op.drop_table("offline_marks")
