"""Enforce at most one active cart per user with a partial unique index.

Revision ID: 0004_unique_active_cart
Revises: 0003_high_value_confirmations
Create Date: 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_unique_active_cart"
down_revision: str | None = "0003_high_value_confirmations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX_NAME = "uq_carts_user_active"


def upgrade() -> None:
    # Fail loudly if duplicate active carts exist; never delete or merge user data automatically.
    bind = op.get_bind()
    duplicates = bind.execute(
        sa.text(
            """
            SELECT user_id, COUNT(*) AS active_count
            FROM carts
            WHERE status = 'active'
            GROUP BY user_id
            HAVING COUNT(*) > 1
            ORDER BY user_id
            """
        )
    ).fetchall()
    if duplicates:
        sample = ", ".join(f"{row[0]} ({row[1]})" for row in duplicates[:10])
        raise RuntimeError(
            f"Cannot create {INDEX_NAME}: found {len(duplicates)} user(s) with "
            f"multiple active carts: {sample}. Resolve duplicates manually before migrating."
        )

    op.create_index(
        INDEX_NAME,
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="carts")
