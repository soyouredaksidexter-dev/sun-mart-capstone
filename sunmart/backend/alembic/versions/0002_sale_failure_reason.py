"""Alasan transaksi gagal + index referensi riwayat.

Revision ID: 0002_sale_failure_reason
Revises: 0001_initial
Create Date: 2026-12-02
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_sale_failure_reason"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sales", sa.Column("failure_reason", sa.Text(), nullable=True))
    op.create_index(
        "ix_stock_movements_reference", "stock_movements", ["reference_type", "reference_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_stock_movements_reference", table_name="stock_movements")
    op.drop_column("sales", "failure_reason")
