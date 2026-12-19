"""Analisis penjualan untuk pemilik (ide tim Data Science, Des 2026).

Semua angka dihitung langsung dari database (sales, sale_items, stock_movements),
jadi ikut berubah setiap ada transaksi baru di kasir. Bulan = bulan kalender WIB.
Status stok sengaja TIDAK dihitung di sini: sumbernya satu, yaitu model AI di
halaman Rekomendasi restock.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import case, distinct, func, select

from app.deps import DB, Owner
from app.models import (
    MovementType,
    Product,
    Sale,
    SaleItem,
    SaleStatus,
    StockAdjustment,
    StockMovement,
)
from app.services.views import WIB

router = APIRouter(tags=["laporan"])



class MonthRow(BaseModel):
    month: str  # "2026-11"
    units: int
    transactions: int
    revenue: Decimal
    products_sold: int


class TopProduct(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    units: int
    revenue: Decimal


class TopAdjusted(BaseModel):
    product_id: int
    sku: str
    name: str
    opname: int
    goods_out: int
    total: int


class AnalyticsOut(BaseModel):
    month: str | None
    months: list[MonthRow]  # tren semua bulan, urut lama -> baru
    current: MonthRow | None
    previous: MonthRow | None
    adjustments_in_month: int
    top_products: list[TopProduct]
    top_adjusted: list[TopAdjusted]
    adjusted_period: str  # rentang data top_adjusted, mis. "Jun 2026 - Des 2026"


# Penyesuaian stok = selisih stock opname + barang keluar non-penjualan (rusak, expired,
# dipakai sendiri, grosir, retur ke supplier). Retur penjualan dari pelanggan tidak dihitung.
# Definisi ini sama dengan analisis tim DS (2.373 opname + 726 item keluar = 3.099).
IS_OPNAME = case((StockAdjustment.opname_item_id.is_not(None), 1), else_=0)


def _adj_base(stmt):
    return stmt.select_from(StockMovement).outerjoin(
        StockAdjustment,
        (StockMovement.reference_type == "stock_adjustment")
        & (StockAdjustment.id == StockMovement.reference_id),
    ).where(
        (StockMovement.type == MovementType.GOODS_OUT)
        | ((StockMovement.type == MovementType.ADJUSTMENT)
           & (StockAdjustment.opname_item_id.is_not(None)
              | ~func.coalesce(StockMovement.note, "").like("Retur penjualan%")))
    )


def _month_range(month: str) -> tuple[datetime, datetime]:
    y, m = int(month[:4]), int(month[5:7])
    start = datetime(y, m, 1, tzinfo=WIB)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=WIB)
    return start, end


def _prev_month(today: date) -> str:
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    return f"{y:04d}-{m:02d}"


@router.get("/reports/analytics", response_model=AnalyticsOut,
            summary="Analisis penjualan bulanan untuk pemilik")
def analytics(
    db: DB,
    _: Owner,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                                       description="Bulan YYYY-MM (WIB). Kosong = bulan lalu.")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> AnalyticsOut:
    ok = Sale.status == SaleStatus.SUCCESS
    m_expr = func.to_char(func.timezone("Asia/Jakarta", Sale.created_at), "YYYY-MM")
    revenue = func.sum(SaleItem.qty * SaleItem.unit_price)

    # 1) Tren per bulan (satu query agregat untuk semua bulan)
    rows = db.execute(
        select(m_expr, func.sum(SaleItem.qty), func.count(distinct(Sale.id)), revenue,
               func.count(distinct(SaleItem.product_id)))
        .join(SaleItem, SaleItem.sale_id == Sale.id).where(ok).group_by(m_expr).order_by(m_expr)
    ).all()
    months = [MonthRow(month=r[0], units=r[1] or 0, transactions=r[2], revenue=r[3] or 0,
                       products_sold=r[4]) for r in rows]
    by_month = {r.month: r for r in months}

    if month is None:
        # Default bulan lalu (bulan penuh terakhir); kalau tidak ada datanya, bulan terakhir yang ada.
        month = _prev_month(datetime.now(WIB).date())
        if month not in by_month:
            month = months[-1].month if months else None
    elif month not in by_month and months:
        raise HTTPException(404, f"Belum ada data penjualan untuk bulan {month}.")

    current = by_month.get(month) if month else None
    keys = [r.month for r in months]
    previous = months[keys.index(month) - 1] if month in keys and keys.index(month) > 0 else None

    top_products: list[TopProduct] = []
    adj_month = 0
    if month:
        start, end = _month_range(month)
        in_month = (Sale.created_at >= start) & (Sale.created_at < end)
        units = func.sum(SaleItem.qty).label("units")
        top_products = [TopProduct(product_id=r[0], sku=r[1], name=r[2], category=r[3],
                                   units=r[4], revenue=r[5]) for r in db.execute(
            select(Product.id, Product.sku, Product.name, Product.category, units, revenue)
            .select_from(Sale).join(SaleItem, SaleItem.sale_id == Sale.id)
            .join(Product, Product.id == SaleItem.product_id)
            .where(ok, in_month).group_by(Product.id).order_by(units.desc(), Product.name).limit(limit))]
        adj_month = db.scalar(
            _adj_base(select(func.count())).where(
                StockMovement.created_at >= start, StockMovement.created_at < end)) or 0

    # 2) Produk paling sering disesuaikan (opname + barang keluar), seluruh data
    total = func.count().label("total")
    top_adjusted = [TopAdjusted(product_id=r[0], sku=r[1], name=r[2], opname=r[3], goods_out=r[4],
                                total=r[5]) for r in db.execute(
        _adj_base(select(Product.id, Product.sku, Product.name, func.sum(IS_OPNAME),
                         func.sum(1 - IS_OPNAME), total))
        .join(Product, Product.id == StockMovement.product_id)
        .group_by(Product.id).order_by(total.desc(), Product.name).limit(limit))]

    span = db.execute(_adj_base(select(func.min(StockMovement.created_at),
                                       func.max(StockMovement.created_at)))).one()
    bulan = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    fmt = lambda d: f"{bulan[d.astimezone(WIB).month - 1]} {d.astimezone(WIB).year}"
    period = f"{fmt(span[0])} - {fmt(span[1])}" if span[0] else ""

    return AnalyticsOut(month=month, months=months, current=current, previous=previous,
                        adjustments_in_month=adj_month, top_products=top_products,
                        top_adjusted=top_adjusted,
                        adjusted_period=period)
