"""One-time codes that sign in a further device (change app-delivery).

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sign_in_codes",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("user_device_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_sign_in_codes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_device_id"],
            ["user_devices.id"],
            name=op.f("fk_sign_in_codes_user_device_id_user_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_sign_in_codes")),
    )
    op.create_index(
        op.f("ix_sign_in_codes_code_hash"), "sign_in_codes", ["code_hash"], unique=True
    )
    op.create_index(
        op.f("ix_sign_in_codes_user_device_id"), "sign_in_codes", ["user_device_id"]
    )


def downgrade() -> None:
    op.drop_table("sign_in_codes")
