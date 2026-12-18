"""Model data Sun Mart (SQLAlchemy 2.x, bertipe).

Catatan desain:
- products.current_stock adalah saldo berjalan; stock_movements adalah buku besar
  append-only. Invarian: current_stock == stock_after movement terakhir produk itu.
- stock_movements dilindungi trigger database (lihat migrasi 0001) sehingga
  UPDATE/DELETE ditolak bahkan jika ada bug di aplikasi.
- Semua waktu disimpan sebagai TIMESTAMPTZ (UTC); tampilan di frontend memakai WIB.
"""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Role(str, enum.Enum):
    kasir = "kasir"
    pengelola_stok = "pengelola_stok"
    pemilik = "pemilik"


class MovementType(str, enum.Enum):
    SALE = "SALE"
    GOODS_IN = "GOODS_IN"
    ADJUSTMENT = "ADJUSTMENT"
    INITIAL = "INITIAL"
    GOODS_OUT = "GOODS_OUT"


class SaleStatus(str, enum.Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class Category(Base):
    """Master kategori. products.category merujuk ke name (ON UPDATE CASCADE):
    mengganti nama kategori otomatis mengganti kategori semua produknya."""

    __tablename__ = "categories"
    __table_args__ = (CheckConstraint("length(btrim(name)) > 0", name="ck_categories_name_not_blank"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price > 0", name="ck_products_price_positive"),
        CheckConstraint("min_stock >= 0", name="ck_products_min_stock_nonneg"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    # Barcode di kemasan (UPC/EAN, dibaca alat scan). Kosong untuk barang curah/tanpa barcode.
    barcode: Mapped[str | None] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    category: Mapped[str] = mapped_column(
        String(60), ForeignKey("categories.name", onupdate="CASCADE"), nullable=False
    )
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    min_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_opname_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unresolved_diff: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class StockMovement(Base):
    """RIWAYAT pergerakan stok. Append-only."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("ix_stock_movements_product_created", "product_id", "created_at"),
        Index("ix_stock_movements_created", "created_at"),
        Index("ix_stock_movements_reference", "reference_type", "reference_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    type: Mapped[MovementType] = mapped_column(
        _enum(MovementType, "movement_type"), nullable=False
    )
    quantity_change: Mapped[int] = mapped_column(Integer, nullable=False)
    stock_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(40))
    reference_id: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    product: Mapped[Product] = relationship()
    user: Mapped[User] = relationship()


class Sale(TimestampMixin, Base):
    __tablename__ = "sales"
    __table_args__ = (
        Index("ix_sales_created", "created_at"),
        CheckConstraint("payment_method IN ('TUNAI', 'QRIS')", name="ck_sales_payment_method"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    cashier_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[SaleStatus] = mapped_column(_enum(SaleStatus, "sale_status"), nullable=False)
    # Diisi bila status FAILED, agar request ulang dengan key sama mendapat jawaban yang sama.
    failure_reason: Mapped[str | None] = mapped_column(Text)
    # Metode bayar (tanpa payment gateway): TUNAI atau QRIS statis toko.
    payment_method: Mapped[str] = mapped_column(String(10), nullable=False, server_default="TUNAI")
    amount_paid: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    change_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    items: Mapped[list["SaleItem"]] = relationship(back_populates="sale")


class SaleItem(Base):
    __tablename__ = "sale_items"
    __table_args__ = (CheckConstraint("qty > 0", name="ck_sale_items_qty_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    sale: Mapped[Sale] = relationship(back_populates="items")


class GoodsReceipt(TimestampMixin, Base):
    __tablename__ = "goods_receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    items: Mapped[list["GoodsReceiptItem"]] = relationship(back_populates="receipt")


class GoodsReceiptItem(Base):
    __tablename__ = "goods_receipt_items"
    __table_args__ = (CheckConstraint("qty > 0", name="ck_goods_receipt_items_qty_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(
        ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_note: Mapped[str | None] = mapped_column(Text)

    receipt: Mapped[GoodsReceipt] = relationship(back_populates="items")


class GoodsIssue(TimestampMixin, Base):
    """Barang keluar selain penjualan kasir: grosir, rusak, retur ke supplier, dll."""

    __tablename__ = "goods_issues"
    __table_args__ = (CheckConstraint("length(btrim(reason)) > 0", name="ck_goods_issues_reason_not_blank"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    items: Mapped[list["GoodsIssueItem"]] = relationship(back_populates="issue")


class GoodsIssueItem(Base):
    __tablename__ = "goods_issue_items"
    __table_args__ = (CheckConstraint("qty > 0", name="ck_goods_issue_items_qty_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("goods_issues.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)

    issue: Mapped[GoodsIssue] = relationship(back_populates="items")


class StockOpname(TimestampMixin, Base):
    __tablename__ = "stock_opnames"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    items: Mapped[list["StockOpnameItem"]] = relationship(back_populates="opname")


class StockOpnameItem(Base):
    __tablename__ = "stock_opname_items"
    __table_args__ = (
        CheckConstraint("physical_qty >= 0", name="ck_opname_items_physical_nonneg"),
        CheckConstraint("difference = physical_qty - system_qty", name="ck_opname_items_diff"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    opname_id: Mapped[int] = mapped_column(
        ForeignKey("stock_opnames.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    system_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    physical_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    difference: Mapped[int] = mapped_column(Integer, nullable=False)

    opname: Mapped[StockOpname] = relationship(back_populates="items")


class StockAdjustment(TimestampMixin, Base):
    __tablename__ = "stock_adjustments"
    __table_args__ = (
        CheckConstraint("length(btrim(reason)) > 0", name="ck_adjustments_reason_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    opname_item_id: Mapped[int | None] = mapped_column(ForeignKey("stock_opname_items.id"))
    difference: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)


class AIRestock(Base):
    """Hasil model AI tim AE per produk: forecast mingguan (GET /forecast) + hitungan restock
    (POST /restock) memakai stok saat dihitung (stock_used)."""

    __tablename__ = "ai_restock"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    origin_date: Mapped[date] = mapped_column(Date, nullable=False)
    tier: Mapped[str | None] = mapped_column(String(4))
    demand_class: Mapped[str | None] = mapped_column(String(40))
    forecast_status: Mapped[str | None] = mapped_column(String(40))
    forecast_7d: Mapped[float | None] = mapped_column(Float)
    qty_56: Mapped[float | None] = mapped_column(Float)
    max_weekly_qty_8w: Mapped[float | None] = mapped_column(Float)
    last_sale_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    suggested_order: Mapped[int | None] = mapped_column(Integer)
    daily_rate: Mapped[float | None] = mapped_column(Float)
    days_left: Mapped[float | None] = mapped_column(Float)
    safety_stock: Mapped[float | None] = mapped_column(Float)
    target_stock: Mapped[float | None] = mapped_column(Float)
    reorder_point: Mapped[float | None] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    stock_used: Mapped[int] = mapped_column(Integer, nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    product: Mapped[Product] = relationship()


class AISync(Base):
    """Satu baris (id=1): status penyalinan forecast AE terakhir."""

    __tablename__ = "ai_sync"

    id: Mapped[int] = mapped_column(primary_key=True)
    origin_date: Mapped[date | None] = mapped_column(Date)
    model_version: Mapped[str | None] = mapped_column(String(60))
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    done: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    warning: Mapped[str | None] = mapped_column(Text)
    is_forecast_outdated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    params_used: Mapped[dict | None] = mapped_column(JSON)
