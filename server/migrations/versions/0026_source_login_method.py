"""Device logins and logout of source services; why order items wait; clean-up of cancelled orders.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    # Filled by the next check of each service.
    op.add_column("source_services", sa.Column("login_method", sa.String(32), nullable=True))
    op.add_column(
        "source_services",
        sa.Column("logout_pending", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("source_services", sa.Column("session_lease_until", TIMESTAMP, nullable=True))
    op.add_column(
        "download_orders",
        sa.Column("cleanup_pending", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    with op.batch_alter_table("download_order_items") as batch:
        batch.add_column(sa.Column("waiting_reason", sa.String(32), nullable=True))
        batch.create_check_constraint(
            op.f("ck_download_order_items_waiting_reason"),
            "waiting_reason IN ('rate_limited', 'login_missing')",
        )


def downgrade() -> None:
    with op.batch_alter_table("download_orders") as batch:
        batch.drop_column("cleanup_pending")
    with op.batch_alter_table("download_order_items") as batch:
        batch.drop_constraint(op.f("ck_download_order_items_waiting_reason"), type_="check")
        batch.drop_column("waiting_reason")
    with op.batch_alter_table("source_services") as batch:
        batch.drop_column("session_lease_until")
        batch.drop_column("logout_pending")
        batch.drop_column("login_method")
