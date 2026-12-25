"""Bind order confirmations to a SHA-256 snapshot hash of exact cart contents.

Revision ID: 0005_order_confirmation_snapshot
Revises: 0004_unique_active_cart
Create Date: 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_order_confirmation_snapshot"
down_revision: str | None = "0004_unique_active_cart"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_confirmations",
        sa.Column("cart_snapshot_hash", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("order_confirmations", "cart_snapshot_hash")
