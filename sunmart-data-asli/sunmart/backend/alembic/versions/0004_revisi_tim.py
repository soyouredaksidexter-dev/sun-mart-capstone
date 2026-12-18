"""Revisi tim: master kategori, barang keluar, hasil restock AI.

Revision ID: 0004_revisi_tim
Revises: 0003_product_barcode
Create Date: 2026-12-18
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_revisi_tim"
down_revision: str | None = "0003_product_barcode"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ---- master kategori (diisi dari kategori produk yang sudah ada)
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("description", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_categories_name_not_blank"),
    )
    op.execute("INSERT INTO categories (name) SELECT DISTINCT category FROM products ORDER BY 1")
    op.create_foreign_key("fk_products_category", "products", "categories", ["category"], ["name"],
                          onupdate="CASCADE")

    # ---- barang keluar
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE movement_type ADD VALUE IF NOT EXISTS 'GOODS_OUT'")
    op.create_table(
        "goods_issues",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(btrim(reason)) > 0", name="ck_goods_issues_reason_not_blank"),
    )
    op.create_table(
        "goods_issue_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("issue_id", sa.Integer, sa.ForeignKey("goods_issues.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("qty", sa.Integer, nullable=False),
        sa.CheckConstraint("qty > 0", name="ck_goods_issue_items_qty_positive"),
    )

    # ---- hasil restock AI
    op.create_table(
        "ai_restock",
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("origin_date", sa.Date, nullable=False),
        sa.Column("tier", sa.String(4)),
        sa.Column("demand_class", sa.String(40)),
        sa.Column("forecast_status", sa.String(40)),
        sa.Column("forecast_7d", sa.Float),
        sa.Column("qty_56", sa.Float),
        sa.Column("max_weekly_qty_8w", sa.Float),
        sa.Column("last_sale_date", sa.Date),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("suggested_order", sa.Integer),
        sa.Column("daily_rate", sa.Float),
        sa.Column("days_left", sa.Float),
        sa.Column("safety_stock", sa.Float),
        sa.Column("target_stock", sa.Float),
        sa.Column("reorder_point", sa.Float),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
        sa.Column("flags", sa.JSON, nullable=False),
        sa.Column("stock_used", sa.Integer, nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_restock_status", "ai_restock", ["status"])
    op.create_table(
        "ai_sync",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("origin_date", sa.Date),
        sa.Column("model_version", sa.String(60)),
        sa.Column("total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("done", sa.Integer, nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("warning", sa.Text),
        sa.Column("is_forecast_outdated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("params_used", sa.JSON),
    )


def downgrade() -> None:
    op.drop_table("ai_sync")
    op.drop_index("ix_ai_restock_status", table_name="ai_restock")
    op.drop_table("ai_restock")
    op.drop_table("goods_issue_items")
    op.drop_table("goods_issues")
    # Nilai enum GOODS_OUT tidak bisa dihapus dari PostgreSQL; dibiarkan.
    op.drop_constraint("fk_products_category", "products", type_="foreignkey")
    op.drop_table("categories")
