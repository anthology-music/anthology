"""A count of the changes of a play queue and the preference for stored music (change
android-offline).

Revision ID: 0038
Revises: 0037
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Plain ``ADD``/``DROP COLUMN``, also on SQLite: batch mode would rebuild the tables, and dropping
# ``play_queues`` deletes the entries that refer to it.
def upgrade() -> None:
    op.add_column(
        "play_queues", sa.Column("version", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "user_device_settings",
        sa.Column("prefer_offline", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("user_device_settings", "prefer_offline")
    op.drop_column("play_queues", "version")
