"""Kolom barcode produk (UPC/EAN untuk alat scan).

Revision ID: 0003_product_barcode
Revises: 0002_sale_failure_reason
Create Date: 2026-12-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_product_barcode"
down_revision: str | None = "0002_sale_failure_reason"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("barcode", sa.String(32), nullable=True))
    op.create_unique_constraint("uq_products_barcode", "products", ["barcode"])
    # Data IPOS: kode item 8-14 digit adalah barcode kemasan.
    op.execute("UPDATE products SET barcode = sku WHERE sku ~ '^[0-9]{8,14}$'")


def downgrade() -> None:
    op.drop_constraint("uq_products_barcode", "products", type_="unique")
    op.drop_column("products", "barcode")
