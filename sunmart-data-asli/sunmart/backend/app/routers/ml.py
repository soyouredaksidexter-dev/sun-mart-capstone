"""Data untuk tim AI Engineer (demand forecasting & rekomendasi restock).

Semua route hanya-baca; dipakai oleh service model AE atau oleh backend saat tombol restock diklik.

Konsep tanggal (semua WIB):
- origin_date   = tanggal acuan (tanggal klik restock). Default: hari ini.
- start_date    = origin_date - days + 1 (default days=56) -> data transaksi 56 hari termasuk origin.
- forecast_start= origin_date + 1 (besok), forecast_end = origin_date + horizon (default 7).
- last_transaction_date = tanggal penjualan terakhir yang tercatat (data IPOS berakhir 30 Nov 2026).

Akses: header `X-API-Key: <ML_API_KEY>` (service AE, tanpa login) atau token login
pengelola stok/pemilik.

Respons dibagi per halaman (page/size) agar tidak melewati batas ukuran respons Vercel (4,5 MB).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.deps import DB, MLAccess
from app.errors import DomainError
from app.models import Product, Sale, SaleItem, SaleStatus
from app.services.views import WIB, wib_range

router = APIRouter(prefix="/ml", tags=["data untuk AI (AE)"])


class Window(BaseModel):
    origin_date: date
    start_date: date
    end_date: date
    days: int
    forecast_start: date
    forecast_end: date
    horizon_days: int
    last_transaction_date: date | None


class ProductRow(BaseModel):
    product_id: int
    sku: str
    barcode: str | None
    name: str
    category: str
    price: Decimal
    current_stock: int
    min_stock: int


class ProductsOut(BaseModel):
    items: list[ProductRow]
    total: int


class DailyRow(BaseModel):
    date: date
    product_id: int
    sku: str
    qty: int
    revenue: Decimal
    transactions: int


class TxRow(BaseModel):
    datetime: datetime
    date: date
    transaction_no: str
    product_id: int
    sku: str
    qty: int
    unit_price: Decimal
    subtotal: Decimal


class SalesOut(BaseModel):
    window: Window
    granularity: Literal["daily", "transaction"]
    items: list[DailyRow] | list[TxRow]
    total: int
    page: int
    size: int


def _today_wib() -> date:
    return datetime.now(WIB).date()


def _last_tx_date(db: DB) -> date | None:  # type: ignore[valid-type]
    last = db.scalar(select(func.max(Sale.created_at)).where(Sale.status == SaleStatus.SUCCESS))
    return last.astimezone(WIB).date() if last else None


def make_window(db, origin: date | None, days: int, horizon: int) -> Window:  # noqa: ANN001
    origin = origin or _today_wib()
    return Window(
        origin_date=origin,
        start_date=origin - timedelta(days=days - 1),
        end_date=origin,
        days=days,
        forecast_start=origin + timedelta(days=1),
        forecast_end=origin + timedelta(days=horizon),
        horizon_days=horizon,
        last_transaction_date=_last_tx_date(db),
    )


Origin = Annotated[date | None, Query(description="Tanggal acuan YYYY-MM-DD (WIB). Default: hari ini")]
Days = Annotated[int, Query(ge=1, le=365, description="Jumlah hari data ke belakang, termasuk origin")]
Horizon = Annotated[int, Query(ge=1, le=60, description="Jumlah hari prediksi ke depan")]


@router.get("/window", response_model=Window, summary="Hitung rentang tanggal data & prediksi")
def window(db: DB, _: MLAccess, origin_date: Origin = None, days: Days = 56,
           horizon: Horizon = 7) -> Window:
    return make_window(db, origin_date, days, horizon)


@router.get("/products", response_model=ProductsOut, summary="Semua produk aktif (data master untuk model)")
def products(db: DB, _: MLAccess) -> ProductsOut:
    rows = db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.id)).all()
    return ProductsOut(
        items=[ProductRow(product_id=p.id, sku=p.sku, barcode=p.barcode, name=p.name, category=p.category, price=p.price,
                          current_stock=p.current_stock, min_stock=p.min_stock) for p in rows],
        total=len(rows),
    )


@router.get("/sales", response_model=SalesOut, summary="Transaksi penjualan dalam jendela origin - N hari")
def sales(
    db: DB,
    _: MLAccess,
    origin_date: Origin = None,
    days: Days = 56,
    horizon: Horizon = 7,
    granularity: Annotated[Literal["daily", "transaction"], Query(
        description="daily = total qty per produk per hari; transaction = per baris transaksi")] = "daily",
    product_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=10000)] = 5000,
) -> SalesOut:
    w = make_window(db, origin_date, days, horizon)
    start, end = wib_range(w.start_date, w.end_date)
    if start is None or end is None:  # tidak terjadi; untuk pemeriksa tipe
        raise DomainError("Rentang tanggal tidak valid.")
    where = [Sale.status == SaleStatus.SUCCESS, Sale.created_at >= start, Sale.created_at < end]
    if product_id is not None:
        where.append(SaleItem.product_id == product_id)
    day = func.date(func.timezone("Asia/Jakarta", Sale.created_at))
    base = select(SaleItem, Sale, Product).join(Sale, Sale.id == SaleItem.sale_id).join(
        Product, Product.id == SaleItem.product_id).where(*where)

    if granularity == "daily":
        stmt = (
            select(day.label("d"), Product.id, Product.sku, func.sum(SaleItem.qty),
                   func.sum(SaleItem.qty * SaleItem.unit_price), func.count(func.distinct(Sale.id)))
            .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
            .join(Product, Product.id == SaleItem.product_id).where(*where)
            .group_by(day, Product.id, Product.sku)
        )
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = db.execute(stmt.order_by(day, Product.id).offset((page - 1) * size).limit(size)).all()
        items: list = [DailyRow(date=d, product_id=pid, sku=sku, qty=int(q), revenue=Decimal(r),
                                transactions=int(n)) for d, pid, sku, q, r, n in rows]
    else:
        total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = db.execute(base.order_by(Sale.created_at, SaleItem.id)
                          .offset((page - 1) * size).limit(size)).all()
        items = []
        for it, s, p in rows:
            local = s.created_at.astimezone(WIB)
            items.append(TxRow(
                datetime=local, date=local.date(),
                transaction_no=s.idempotency_key.removeprefix("ipos:"), product_id=p.id, sku=p.sku,
                qty=it.qty, unit_price=it.unit_price, subtotal=it.unit_price * it.qty,
            ))
    return SalesOut(window=w, granularity=granularity, items=items, total=total, page=page, size=size)
