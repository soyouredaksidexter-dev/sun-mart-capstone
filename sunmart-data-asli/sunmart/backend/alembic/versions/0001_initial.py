"""Skema awal Sun Mart + proteksi append-only stock_movements.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-02
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

user_role = pg.ENUM("kasir", "pengelola_stok", "pemilik", name="user_role", create_type=False)
movement_type = pg.ENUM(
    "SALE", "GOODS_IN", "ADJUSTMENT", "INITIAL", name="movement_type", create_type=False
)
sale_status = pg.ENUM("SUCCESS", "FAILED", name="sale_status", create_type=False)

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    bind = op.get_bind()
    for e in (user_role, movement_type, sale_status):
        e.create(bind, checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String(50), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", user_role, nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
    )

    op.create_table(
        "products",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("sku", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("min_stock", sa.Integer, nullable=False),
        sa.Column("current_stock", sa.Integer, nullable=False),
        sa.Column("last_opname_at", TS),
        sa.Column("unresolved_diff", sa.Integer),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.CheckConstraint("price > 0", name="ck_products_price_positive"),
        sa.CheckConstraint("min_stock >= 0", name="ck_products_min_stock_nonneg"),
    )

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("type", movement_type, nullable=False),
        sa.Column("quantity_change", sa.Integer, nullable=False),
        sa.Column("stock_after", sa.Integer, nullable=False),
        sa.Column("reference_type", sa.String(40)),
        sa.Column("reference_id", sa.Integer),
        sa.Column("note", sa.Text),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_stock_movements_product_created", "stock_movements", ["product_id", "created_at"]
    )
    op.create_index("ix_stock_movements_created", "stock_movements", ["created_at"])

    op.create_table(
        "sales",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("idempotency_key", sa.String(100), nullable=False, unique=True),
        sa.Column("cashier_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("total", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sale_status, nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_sales_created", "sales", ["created_at"])

    op.create_table(
        "sale_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "sale_id", sa.Integer, sa.ForeignKey("sales.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("qty", sa.Integer, nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("qty > 0", name="ck_sale_items_qty_positive"),
    )

    op.create_table(
        "goods_receipts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "goods_receipt_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "receipt_id",
            sa.Integer,
            sa.ForeignKey("goods_receipts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("qty", sa.Integer, nullable=False),
        sa.Column("supplier_note", sa.Text),
        sa.CheckConstraint("qty > 0", name="ck_goods_receipt_items_qty_positive"),
    )

    op.create_table(
        "stock_opnames",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "stock_opname_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "opname_id",
            sa.Integer,
            sa.ForeignKey("stock_opnames.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("system_qty", sa.Integer, nullable=False),
        sa.Column("physical_qty", sa.Integer, nullable=False),
        sa.Column("difference", sa.Integer, nullable=False),
        sa.CheckConstraint("physical_qty >= 0", name="ck_opname_items_physical_nonneg"),
        sa.CheckConstraint("difference = physical_qty - system_qty", name="ck_opname_items_diff"),
    )

    op.create_table(
        "stock_adjustments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("opname_item_id", sa.Integer, sa.ForeignKey("stock_opname_items.id")),
        sa.Column("difference", sa.Integer, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(btrim(reason)) > 0", name="ck_adjustments_reason_not_blank"),
    )

    # Riwayat append-only: tolak UPDATE/DELETE di level database.
    op.execute(
        """
        CREATE FUNCTION stock_movements_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Riwayat stok (stock_movements) tidak boleh diubah atau dihapus';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_stock_movements_append_only
        BEFORE UPDATE OR DELETE ON stock_movements
        FOR EACH ROW EXECUTE FUNCTION stock_movements_append_only();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_stock_movements_append_only ON stock_movements")
    op.execute("DROP FUNCTION IF EXISTS stock_movements_append_only()")
    for t in (
        "stock_adjustments",
        "stock_opname_items",
        "stock_opnames",
        "goods_receipt_items",
        "goods_receipts",
        "sale_items",
        "sales",
        "stock_movements",
        "products",
        "users",
    ):
        op.drop_table(t)
    bind = op.get_bind()
    for e in (sale_status, movement_type, user_role):
        e.drop(bind, checkfirst=True)
