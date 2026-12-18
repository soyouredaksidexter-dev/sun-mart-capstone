"""Metode pembayaran penjualan (tunai / QRIS statis, tanpa payment gateway).

Revision ID: 0005_payment_method
Revises: 0004_revisi_tim
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_payment_method"
down_revision: str | None = "0004_revisi_tim"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sales", sa.Column("payment_method", sa.String(10), nullable=False, server_default="TUNAI"))
    op.add_column("sales", sa.Column("amount_paid", sa.Numeric(14, 2)))
    op.add_column("sales", sa.Column("change_amount", sa.Numeric(14, 2)))
    op.create_check_constraint("ck_sales_payment_method", "sales", "payment_method IN ('TUNAI', 'QRIS')")
    # Transaksi lama (data IPOS & sebelum fitur ini): dianggap tunai uang pas.
    op.execute("UPDATE sales SET amount_paid = total, change_amount = 0 WHERE status = 'SUCCESS'")


def downgrade() -> None:
    op.drop_constraint("ck_sales_payment_method", "sales", type_="check")
    op.drop_column("sales", "change_amount")
    op.drop_column("sales", "amount_paid")
    op.drop_column("sales", "payment_method")
