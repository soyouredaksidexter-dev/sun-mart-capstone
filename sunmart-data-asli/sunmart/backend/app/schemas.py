from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import MovementType, Role, SaleStatus

T = TypeVar("T")
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

StockStatus = Literal["minus", "menipis", "aman"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


# ---------------------------------------------------------------- auth


class LoginIn(BaseModel):
    username: NonBlank
    password: NonBlank


class UserOut(ORM):
    id: int
    username: str
    name: str
    role: Role


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


# ---------------------------------------------------------------- produk & stok


Barcode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z-]{4,32}$")]
"""Barcode hasil scan: 4-32 karakter angka/huruf/tanda minus (UPC-A 12 digit, EAN-13, EAN-8, Code128)."""


class ProductIn(BaseModel):
    barcode: Barcode
    sku: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    min_stock: int = Field(ge=0)
    initial_stock: int = Field(default=0, ge=0)


class ProductPatch(BaseModel):
    """Stok TIDAK bisa diubah di sini; gunakan barang masuk atau opname + penyesuaian."""

    barcode: Barcode | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)] | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    min_stock: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class ProductOut(ORM):
    id: int
    sku: str
    barcode: str | None
    name: str
    category: str
    price: Decimal
    min_stock: int
    current_stock: int
    last_opname_at: datetime | None
    unresolved_diff: int | None
    is_active: bool


class StockOut(ProductOut):
    status: StockStatus
    needs_verification: bool


# ---------------------------------------------------------------- penjualan


class SaleItemIn(BaseModel):
    product_id: int
    qty: int = Field(gt=0, le=10_000)


PaymentMethod = Literal["TUNAI", "QRIS"]


class SaleIn(BaseModel):
    items: list[SaleItemIn] = Field(min_length=1)
    payment_method: PaymentMethod = "TUNAI"
    amount_paid: Decimal | None = Field(
        None, ge=0, le=Decimal(1000000000),
        description="Uang diterima (tunai). Kosong = uang pas. Untuk QRIS diabaikan (= total).",
    )


class SaleItemOut(BaseModel):
    product_id: int
    sku: str
    name: str
    qty: int
    unit_price: Decimal
    subtotal: Decimal
    stock_after: int


class SaleOut(BaseModel):
    id: int
    idempotency_key: str
    status: SaleStatus
    total: Decimal
    payment_method: PaymentMethod
    amount_paid: Decimal | None
    change_amount: Decimal | None
    created_at: datetime
    cashier: str
    items: list[SaleItemOut]
    warnings: list[str]


# ---------------------------------------------------------------- barang masuk


class ReceiptItemIn(BaseModel):
    product_id: int
    qty: int = Field(gt=0)
    supplier_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class ReceiptIn(BaseModel):
    items: list[ReceiptItemIn] = Field(min_length=1)


class ReceiptItemOut(BaseModel):
    product_id: int
    name: str
    qty: int
    supplier_note: str | None
    stock_after: int


class ReceiptOut(BaseModel):
    id: int
    created_at: datetime
    user: str
    items: list[ReceiptItemOut]


# ---------------------------------------------------------------- barang keluar


class IssueItemIn(BaseModel):
    product_id: int
    qty: int = Field(gt=0)


class IssueIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    items: list[IssueItemIn] = Field(min_length=1)


class IssueItemOut(BaseModel):
    product_id: int
    name: str
    qty: int
    stock_after: int


class IssueOut(BaseModel):
    id: int
    created_at: datetime
    user: str
    reason: str
    note: str | None
    items: list[IssueItemOut]


# ---------------------------------------------------------------- kategori

CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
CategoryDesc = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class CategoryIn(BaseModel):
    name: CategoryName
    description: CategoryDesc | None = None


class CategoryPatch(BaseModel):
    name: CategoryName | None = None
    description: CategoryDesc | None = None


class CategoryOut(BaseModel):
    id: int
    name: str
    description: str | None
    product_count: int
    active_product_count: int


# ---------------------------------------------------------------- opname & penyesuaian


class OpnameItemIn(BaseModel):
    product_id: int
    physical_qty: int = Field(ge=0)


class OpnameIn(BaseModel):
    items: list[OpnameItemIn] = Field(min_length=1)


DiffStatus = Literal["sesuai", "surplus", "minus"]


class OpnameItemOut(BaseModel):
    id: int
    product_id: int
    sku: str
    name: str
    system_qty: int
    physical_qty: int
    difference: int
    status: DiffStatus


class OpnameOut(BaseModel):
    id: int
    created_at: datetime
    user: str
    items: list[OpnameItemOut]


class AdjustmentIn(BaseModel):
    product_id: int
    reason: str = Field(max_length=500)  # kosong ditolak dengan pesan jelas di service
    opname_item_id: int | None = None


class AdjustmentOut(BaseModel):
    id: int
    product_id: int
    difference: int
    reason: str
    stock_after: int
    created_at: datetime


# ---------------------------------------------------------------- riwayat


class MovementOut(BaseModel):
    id: int
    created_at: datetime
    type: MovementType
    product_id: int
    sku: str
    product_name: str
    quantity_change: int
    stock_after: int
    user: str
    note: str | None
    reference_type: str | None
    reference_id: int | None


class ImportResult(BaseModel):
    kind: str
    rows: int
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = []


# ---------------------------------------------------------------- rekomendasi & dashboard (Fase 3)

PriorityLabel = Literal["Kritis", "Segera restock", "Aman"]


class RecommendationOut(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    current_stock: int
    min_stock: int
    avg_daily_sales: float
    days_left: float | None  # null = belum ada penjualan dalam jendela forecasting
    priority: PriorityLabel
    suggested_qty: int
    needs_verification: bool
    verification_reasons: list[str]


class Assumptions(BaseModel):
    """Asumsi tim yang dipakai perhitungan (bisa diubah lewat .env)."""

    forecast_window_days: int
    priority_critical_days: float
    priority_soon_days: float
    restock_cover_days: int
    allow_negative_stock: bool
    sales_data_until: datetime | None = None  # penjualan terakhir yang menjadi acuan forecast


class RecommendationPage(Page[RecommendationOut]):
    counts: dict[str, int]
    assumptions: Assumptions
    note: str = "Rekomendasi adalah bantuan keputusan, bukan pesanan pembelian otomatis."


class CheckItem(BaseModel):
    product_id: int
    sku: str
    name: str
    current_stock: int
    unresolved_diff: int | None
    reasons: list[str]


class DashboardOut(BaseModel):
    """Angka = jumlah penuh; daftar dibatasi `limit` teratas (paling mendesak dulu)."""

    needs_check: int
    needs_restock: int
    stock_safe: int
    total_products: int
    check_items: list[CheckItem]
    restock_items: list[RecommendationOut]
    # Sumber angka restock: hasil model AI tim AE (tabel ai_restock). None = belum pernah disinkron.
    ai_origin_date: date | None = None
    ai_not_calculated: int = 0
