"""Support preview confirmations without pre-creating orders and add lifecycle timestamps.

Revision ID: 0002_order_lifecycle
Revises: 0001_initial_schema
Create Date: 2026-12-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_order_lifecycle"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("placed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("preparing_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "orders", sa.Column("out_for_delivery_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("orders", sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("cancellation_reason", sa.Text(), nullable=True))

    op.alter_column(
        "order_confirmations",
        "order_id",
        existing_type=sa.String(length=36),
        nullable=True,
    )
    op.add_column(
        "order_confirmations",
        sa.Column("cart_id", sa.String(length=36), nullable=True),
    )
    op.create_index(
        "ix_order_confirmations_cart_id",
        "order_confirmations",
        ["cart_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_order_confirmations_cart_id_carts",
        "order_confirmations",
        "carts",
        ["cart_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_order_confirmations_cart_id_carts",
        "order_confirmations",
        type_="foreignkey",
    )
    op.drop_index("ix_order_confirmations_cart_id", table_name="order_confirmations")
    op.drop_column("order_confirmations", "cart_id")
    op.alter_column(
        "order_confirmations",
        "order_id",
        existing_type=sa.String(length=36),
        nullable=False,
    )

    op.drop_column("orders", "cancellation_reason")
    op.drop_column("orders", "cancelled_at")
    op.drop_column("orders", "delivered_at")
    op.drop_column("orders", "out_for_delivery_at")
    op.drop_column("orders", "preparing_at")
    op.drop_column("orders", "accepted_at")
    op.drop_column("orders", "placed_at")
