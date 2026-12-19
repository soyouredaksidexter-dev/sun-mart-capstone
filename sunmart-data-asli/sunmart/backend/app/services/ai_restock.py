"""Restock dari model AI tim AE.

AE menjalankan forecast seluruh produk tiap Senin 06.00 dan menyimpannya. Kita:
1. sync_page   : GET {AE}/forecast (per halaman) -> POST {AE}/restock dengan stok kita -> simpan ke ai_restock.
2. refresh     : hitung ulang POST {AE}/restock untuk produk yang stoknya berubah sejak dihitung
                 (forecast tetap; hanya stok yang baru).
Halaman Rekomendasi restock & dashboard membaca tabel ai_restock, jadi cepat, bisa diurutkan & difilter.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.models import AIRestock, AISync, Product
from app.services import ae_client
from app.services.views import needs_verification

STATUS_ORDER = {"Kritis": 0, "Segera restock": 1, "Cek manual": 2, "Aman": 3}
log = logging.getLogger("sunmart.ai")


def _f(v: Any) -> float | None:
    return None if v is None else float(v)


def _d(v: Any) -> date | None:
    return date.fromisoformat(v) if isinstance(v, str) and v else None


def state(db: Session) -> AISync:
    s = db.get(AISync, 1)
    if s is None:
        s = AISync(id=1, total=0, done=0, is_forecast_outdated=False)
        db.add(s)
        db.flush()
    return s


def _restock_input(p: Product, f: dict[str, Any]) -> dict[str, Any]:
    return {
        "sku_id": p.sku, "item_name": p.name, "category": p.category,
        "forecast_7d": f.get("forecast_7d"), "tier": f.get("tier") or "C",
        "current_stock": p.current_stock,
        "stock_reliability": "Perlu verifikasi" if needs_verification(p) else "Terverifikasi",
        "demand_class": f.get("demand_class"), "qty_56": f.get("qty_56"),
        "max_weekly_qty_8w": f.get("max_weekly_qty_8w"), "status": f.get("status"),
    }


def _save(
    db: Session, origin: date, pairs: list[tuple[Product, dict[str, Any]]],
    t: dict[str, float] | None = None,
) -> dict[str, Any]:
    """POST /restock untuk pasangan (produk, forecast) lalu simpan hasilnya."""
    t = t if t is not None else {}
    if not pairs:
        return {}
    by_sku = {p.sku: (p, f) for p, f in pairs}
    t0 = time.perf_counter()
    out = ae_client.call("POST", "/restock", {
        "origin_date": origin.isoformat(), "as_of_date": origin.isoformat(),
        "items": [_restock_input(p, f) for p, f in pairs],
    }) or {}
    t["restock"] = time.perf_counter() - t0
    t1 = time.perf_counter()
    now = datetime.now(UTC)
    # Satu kueri untuk semua hasil lama produk di halaman ini (bukan satu kueri per produk):
    # tiap kueri ke Neon menyeberang jaringan, jadi 500 kueri per tahap membuat sinkron sangat lambat.
    ids = [p.id for p, _ in pairs]
    existing = {r.product_id: r for r in db.scalars(select(AIRestock).where(AIRestock.product_id.in_(ids)))}
    for r in out.get("items", []):
        hit = by_sku.get(r.get("sku_id"))
        if hit is None:
            continue
        p, f = hit
        row = existing.get(p.id) or AIRestock(product_id=p.id)
        row.origin_date = origin
        row.tier = r.get("tier") or f.get("tier")
        row.demand_class = f.get("demand_class")
        row.forecast_status = f.get("status")
        row.forecast_7d = _f(r.get("forecast_7d", f.get("forecast_7d")))
        row.qty_56 = _f(f.get("qty_56"))
        row.max_weekly_qty_8w = _f(f.get("max_weekly_qty_8w"))
        row.last_sale_date = _d(f.get("last_sale_date"))
        row.status = r.get("status") or "Cek manual"
        row.suggested_order = None if r.get("suggested_order") is None else int(r["suggested_order"])
        row.daily_rate = _f(r.get("daily_rate"))
        row.days_left = _f(r.get("days_left"))
        row.safety_stock = _f(r.get("safety_stock"))
        row.target_stock = _f(r.get("target_stock"))
        row.reorder_point = _f(r.get("reorder_point"))
        row.summary = r.get("summary") or ""
        row.flags = list(r.get("flags") or [])
        row.stock_used = p.current_stock
        row.calculated_at = now
        db.add(row)
    t["simpan"] = time.perf_counter() - t1
    return out


def sync_page(
    db: Session, offset: int, limit: int, origin_date: date | None = None,
    timings: dict[str, float] | None = None,
) -> AISync:
    """Satu langkah sinkron. offset=0 memulai ulang (dan memakai forecast terbaru bila origin kosong).
    `timings` (opsional) diisi lama tiap bagian dalam detik: forecast, restock, simpan."""
    t = timings if timings is not None else {}
    s = state(db)
    if offset > 0 and s.origin_date is not None:
        origin_date = s.origin_date
    params = f"?limit={limit}&offset={offset}" + (f"&origin_date={origin_date.isoformat()}" if origin_date else "")
    t0 = time.perf_counter()
    fc = ae_client.call("GET", "/forecast" + params) or {}
    t["forecast"] = time.perf_counter() - t0
    origin = _d(fc.get("origin_date"))
    if origin is None:
        raise DomainError("Model AI belum punya hasil forecast. Minta tim AE menjalankan forecast dulu.", 404)
    items = fc.get("items", [])
    skus = [i.get("sku_id") for i in items if i.get("sku_id")]
    products = {p.sku: p for p in db.scalars(select(Product).where(Product.sku.in_(skus), Product.is_active.is_(True)))}
    pairs = [(products[i["sku_id"]], i) for i in items if i.get("sku_id") in products]

    now = datetime.now(UTC)
    if offset == 0:
        s.started_at, s.finished_at, s.done, s.warning = now, None, 0, None
    s.origin_date = origin
    s.model_version = fc.get("model_version")
    s.total = int(fc.get("total") or 0)
    t["restock"] = 0.0
    out = _save(db, origin, pairs, t)
    t1 = time.perf_counter()
    if out:
        s.warning = out.get("warning") or s.warning
        s.is_forecast_outdated = bool(out.get("is_forecast_outdated"))
        s.params_used = out.get("params_used")
    s.done = min(offset + len(items), s.total)
    if not items or s.done >= s.total:
        s.finished_at = now
        # buang hasil forecast lama (produk yang tidak ada lagi di forecast minggu ini);
        # flush dulu supaya baris yang baru diperbarui sudah ber-origin baru sebelum DELETE.
        db.flush()
        db.execute(delete(AIRestock).where(AIRestock.origin_date != origin)
                   .execution_options(synchronize_session=False))
    db.commit()
    t["simpan"] = t.get("simpan", 0.0) + time.perf_counter() - t1
    log.info("sync offset=%s n=%s forecast=%.2fs restock=%.2fs simpan=%.2fs",
             offset, len(items), t["forecast"], t["restock"], t["simpan"])
    return s


def run_forecast(as_of_date: date) -> tuple[dict[str, Any], float]:
    """Minta AE menghitung forecast terbaru sekarang (POST /forecast/sync).
    AE sendiri yang mengambil data dari /api/ml/products dan /api/ml/sales kita (±30 detik)."""
    t0 = time.perf_counter()
    out = ae_client.call("POST", "/forecast/sync", {"as_of_date": as_of_date.isoformat()}) or {}
    took = time.perf_counter() - t0
    log.info("forecast/sync as_of_date=%s %.1fs", as_of_date, took)
    return (out if isinstance(out, dict) else {"result": out}), took


def refresh(db: Session, product_ids: list[int]) -> int:
    """Hitung ulang restock untuk produk yang stoknya berubah; forecast tetap dari tabel."""
    # Hasil lama + produknya dalam satu kueri (bukan satu kueri produk per baris).
    rows = db.execute(
        select(AIRestock, Product).join(Product, Product.id == AIRestock.product_id)
        .where(AIRestock.product_id.in_(product_ids))
    ).all()
    pairs, origin = [], None
    for r, p in rows:
        if p.current_stock == r.stock_used:
            continue
        origin = r.origin_date
        pairs.append((p, {
            "tier": r.tier, "demand_class": r.demand_class, "status": r.forecast_status,
            "forecast_7d": r.forecast_7d, "qty_56": r.qty_56, "max_weekly_qty_8w": r.max_weekly_qty_8w,
            "last_sale_date": r.last_sale_date.isoformat() if r.last_sale_date else None,
        }))
    if not pairs or origin is None:
        return 0
    _save(db, origin, pairs)
    db.commit()
    return len(pairs)
