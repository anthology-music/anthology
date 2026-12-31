"""A replaced refresh token is accepted until its replacement is used (change
interrupted-sign-in-renewal).

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Plain ``ADD``/``DROP COLUMN``, also on SQLite: batch mode would rebuild ``user_devices``, and
# dropping the table deletes the device settings and sign-in codes that refer to it.
def upgrade() -> None:
    op.add_column("user_devices", sa.Column("previous_refresh_token_hash", sa.String(64)))
    op.add_column(
        "user_devices",
        sa.Column("renewal", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("user_devices", "renewal")
    op.drop_column("user_devices", "previous_refresh_token_hash")
