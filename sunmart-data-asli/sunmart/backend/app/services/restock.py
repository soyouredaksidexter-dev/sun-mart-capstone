"""Rekomendasi restock (bantuan keputusan, BUKAN pesanan otomatis).

Metode (semua ambang dari konfigurasi, lihat app/config.py):
- rata_rata_harian = total qty terjual (penjualan SUCCESS) dalam N hari terakhir / jumlah hari
  berjualan dalam jendela itu (hari yang tercatat ada penjualan di toko, maksimal N).
  Jendela dihitung mundur dari penjualan terakhir. Untuk toko yang buka tiap hari hasilnya
  sama dengan "/ N"; bedanya, jeda data (mis. impor IPOS berhenti 30 Nov lalu ada transaksi
  baru hari ini) tidak membuat rata-rata ikut turun.
- sisa_hari = stok / rata_rata_harian; stok <= 0 dianggap 0 hari; tanpa penjualan -> tak hingga.
- prioritas: Kritis bila stok <= 0 atau sisa_hari <= CRITICAL; Segera restock bila
  sisa_hari <= SOON; selain itu Aman.
- usulan_beli = max(0, ceil(max(rata_rata * COVER, min_stock) - stok)): cukup untuk COVER hari
  dan tidak kurang dari stok minimum.
- flag "Stok perlu diverifikasi": stok minus, ada selisih opname, atau belum pernah opname.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Product, Sale, SaleItem, SaleStatus
from app.services.views import needs_verification

Priority = Literal["Kritis", "Segera restock", "Aman"]
PRIORITY_ORDER: dict[str, int] = {"Kritis": 0, "Segera restock": 1, "Aman": 2}


@dataclass(frozen=True)
class Calc:
    avg_daily: float
    days_left: float | None  # None = tidak ada penjualan (tak hingga)
    priority: Priority
    suggested_qty: int


def calculate(stock: int, avg_daily: float, min_stock: int, s: Settings) -> Calc:
    if stock <= 0:
        days: float | None = 0.0
    elif avg_daily > 0:
        days = stock / avg_daily
    else:
        days = None
    if stock <= 0 or (days is not None and days <= s.priority_critical_days):
        prio: Priority = "Kritis"
    elif days is not None and days <= s.priority_soon_days:
        prio = "Segera restock"
    else:
        prio = "Aman"
    target = max(avg_daily * s.restock_cover_days, min_stock)
    buy = max(0, math.ceil(round(target - stock, 6)))
    return Calc(avg_daily, days, prio, buy)


def latest_sale_at(db: Session) -> datetime | None:
    return db.scalar(select(func.max(Sale.created_at)).where(Sale.status == SaleStatus.SUCCESS))


def average_daily_sales(db: Session, window_days: int, now: datetime | None = None) -> dict[int, float]:
    end = now or latest_sale_at(db) or datetime.now(UTC)
    since = end - timedelta(days=window_days)
    in_window = (Sale.status == SaleStatus.SUCCESS, Sale.created_at > since, Sale.created_at <= end)
    wib_day = func.date(func.timezone("Asia/Jakarta", Sale.created_at))
    days = db.scalar(select(func.count(func.distinct(wib_day))).where(*in_window)) or 0
    days = max(1, min(window_days, days))
    rows = db.execute(
        select(SaleItem.product_id, func.sum(SaleItem.qty))
        .join(Sale, Sale.id == SaleItem.sale_id)
        .where(*in_window)
        .group_by(SaleItem.product_id)
    ).all()
    return {pid: float(qty) / days for pid, qty in rows}


@dataclass(frozen=True)
class Recommendation:
    product: Product
    calc: Calc
    needs_verification: bool
    reasons: list[str]


def _reasons(p: Product) -> list[str]:
    out = []
    if p.current_stock < 0:
        out.append("Stok minus")
    if p.unresolved_diff is not None:
        out.append(f"Selisih opname {p.unresolved_diff:+d} belum disesuaikan")
    if p.last_opname_at is None:
        out.append("Belum pernah di-opname")
    return out


def recommendations(db: Session) -> list[Recommendation]:
    s = get_settings()
    avg = average_daily_sales(db, s.forecast_window_days)
    out = []
    for p in db.scalars(select(Product).where(Product.is_active.is_(True))):
        c = calculate(p.current_stock, avg.get(p.id, 0.0), p.min_stock, s)
        out.append(Recommendation(p, c, needs_verification(p), _reasons(p)))
    # Paling mendesak dulu; sisa hari sama (mis. stok habis) -> yang paling laris dulu.
    out.sort(key=lambda r: (
        PRIORITY_ORDER[r.calc.priority],
        r.calc.days_left if r.calc.days_left is not None else math.inf,
        -r.calc.avg_daily,
        r.product.name,
    ))
    return out
