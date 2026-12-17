"""Rekomendasi restock dari model AI tim AE.

Alur satu klik "Hitung dengan AI" (per kelompok maks. 20 produk, ±6 detik):
1. Ambil penjualan harian 56 hari (origin - 55 s.d. origin, WIB) untuk produk yang dipilih.
2. POST {AE}/forecast  -> perkiraan permintaan 7 hari, tier, kelas permintaan per SKU.
3. POST {AE}/restock   -> hasil forecast + stok terkini -> usulan beli, status, ringkasan.
4. Gabungkan dengan data produk kita (product_id, nama) lalu kirim ke website.
"""

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.deps import DB, HistoryViewer
from app.errors import DomainError
from app.models import Product, Sale, SaleItem, SaleStatus
from app.routers.ml import _last_tx_date, _today_wib
from app.services import ae_client
from app.services.views import needs_verification, wib_range

router = APIRouter(tags=["AI (model tim AE)"])

HISTORY_DAYS = 56
MAX_BATCH = 20


class AIRestockIn(BaseModel):
    product_ids: Annotated[list[int], Field(min_length=1, max_length=MAX_BATCH)]
    origin_date: date | None = Field(
        None, description="Tanggal acuan (tanggal klik). Kosong = tanggal transaksi terakhir, atau hari ini.")


class AIRestockItem(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    current_stock: int
    tier: str | None
    demand_class: str | None
    forecast_status: str | None
    forecast_7d: float | None
    daily_rate: float | None
    days_left: float | None
    safety_stock: float | None
    target_stock: float | None
    reorder_point: float | None
    suggested_order: int | None
    status: str
    summary: str
    flags: list[str]


class AIRestockOut(BaseModel):
    origin_date: date
    start_date: date
    model_version: str | None
    generated_at: str | None
    is_forecast_outdated: bool
    warning: str | None
    params_used: dict[str, Any] | None
    items: list[AIRestockItem]


def _num(v: Any) -> float | None:
    return None if v is None else float(v)


@router.post("/restock/ai", response_model=AIRestockOut, summary="Rekomendasi restock dari model AI (AE)")
def ai_restock(body: AIRestockIn, db: DB, _: HistoryViewer) -> AIRestockOut:
    origin = body.origin_date or _last_tx_date(db) or _today_wib()
    start = origin - timedelta(days=HISTORY_DAYS - 1)
    ids = list(dict.fromkeys(body.product_ids))
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids)))}
    missing = [i for i in ids if i not in products]
    if missing:
        raise DomainError(f"Produk tidak ditemukan: {', '.join(map(str, missing))}.", 404)
    by_sku = {p.sku: p for p in products.values()}

    lo, hi = wib_range(start, origin)
    day = func.date(func.timezone("Asia/Jakarta", Sale.created_at))
    rows = db.execute(
        select(day, Product.sku, func.sum(SaleItem.qty))
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .where(Sale.status == SaleStatus.SUCCESS, Sale.created_at >= lo, Sale.created_at < hi,
               SaleItem.product_id.in_(ids))
        .group_by(day, Product.sku).order_by(day)
    ).all()

    forecast = ae_client.call("POST", "/forecast", {
        "as_of_date": origin.isoformat(),
        "start_date": start.isoformat(),
        "history_days": HISTORY_DAYS,
        "products": [{"sku_id": p.sku, "item_name": p.name, "category": p.category} for p in products.values()],
        "sales": [{"sku_id": sku, "date": d.isoformat(), "qty": float(q)} for d, sku, q in rows if q and q > 0],
    }) or {}
    fc = {f["sku_id"]: f for f in forecast.get("items", []) if f.get("sku_id") in by_sku}

    restock_in = []
    for sku, p in by_sku.items():
        f = fc.get(sku, {})
        restock_in.append({
            "sku_id": sku, "item_name": p.name, "category": p.category,
            "forecast_7d": f.get("forecast_7d"), "tier": f.get("tier") or "C",
            "current_stock": p.current_stock,
            "stock_reliability": "Perlu verifikasi" if needs_verification(p) else "Terverifikasi",
            "demand_class": f.get("demand_class"), "qty_56": f.get("qty_56"),
            "max_weekly_qty_8w": f.get("max_weekly_qty_8w"), "status": f.get("status"),
        })
    restock = ae_client.call("POST", "/restock", {
        "origin_date": (forecast.get("origin_date") or origin.isoformat()),
        "as_of_date": origin.isoformat(),
        "items": restock_in,
    }) or {}

    items = []
    for r in restock.get("items", []):
        p = by_sku.get(r.get("sku_id"))
        if p is None:
            continue
        f = fc.get(p.sku, {})
        items.append(AIRestockItem(
            product_id=p.id, sku=p.sku, name=p.name, category=p.category, current_stock=p.current_stock,
            tier=r.get("tier") or f.get("tier"), demand_class=f.get("demand_class"),
            forecast_status=f.get("status"), forecast_7d=_num(r.get("forecast_7d")),
            daily_rate=_num(r.get("daily_rate")), days_left=_num(r.get("days_left")),
            safety_stock=_num(r.get("safety_stock")), target_stock=_num(r.get("target_stock")),
            reorder_point=_num(r.get("reorder_point")),
            suggested_order=None if r.get("suggested_order") is None else int(r["suggested_order"]),
            status=r.get("status") or "Cek manual", summary=r.get("summary") or "", flags=r.get("flags") or [],
        ))
    order = {pid: i for i, pid in enumerate(ids)}
    items.sort(key=lambda x: order[x.product_id])
    return AIRestockOut(
        origin_date=origin, start_date=start, model_version=forecast.get("model_version"),
        generated_at=forecast.get("generated_at"), is_forecast_outdated=bool(restock.get("is_forecast_outdated")),
        warning=restock.get("warning"), params_used=restock.get("params_used"), items=items,
    )
