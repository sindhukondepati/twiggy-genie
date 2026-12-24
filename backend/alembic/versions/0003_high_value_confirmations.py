"""Link distinct secondary high-value confirmations to their preview confirmation.

Revision ID: 0003_high_value_confirmations
Revises: 0002_order_lifecycle
Create Date: 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_high_value_confirmations"
down_revision: str | None = "0002_order_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_confirmations",
        sa.Column("parent_confirmation_id", sa.String(length=36), nullable=True),
    )
    op.create_index(
        "ix_order_confirmations_parent_confirmation_id",
        "order_confirmations",
        ["parent_confirmation_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_order_confirmations_parent_id",
        "order_confirmations",
        "order_confirmations",
        ["parent_confirmation_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_order_confirmations_parent_id",
        "order_confirmations",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_order_confirmations_parent_confirmation_id",
        table_name="order_confirmations",
    )
    op.drop_column("order_confirmations", "parent_confirmation_id")
