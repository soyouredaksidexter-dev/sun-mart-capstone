"""Tiruan API tim AE, mengikuti openapi.json mereka (dipakai tes dan uji di browser).

Jalankan manual:  uvicorn tests.fake_ae:app --port 9000
"""

import math
from datetime import UTC, date, datetime, timedelta

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

KEY = "rahasia-dong"
app = FastAPI(title="Tiruan Sun Mart AI API")
calls: list[tuple[str, dict]] = []


def ok(data: dict) -> dict:
    return {"code": 200, "success": True, "message": "OK", "data": data}


def check(key: str | None) -> None:
    if key != KEY:
        raise HTTPException(401, "Invalid API key")


class Sale(BaseModel):
    sku_id: str
    date: date
    qty: float


class Meta(BaseModel):
    sku_id: str
    item_name: str | None = None
    category: str | None = None


class ForecastReq(BaseModel):
    as_of_date: date
    start_date: date
    history_days: int | None = None
    products: list[Meta] | None = None
    sales: list[Sale] = []


# Hasil forecast tersimpan (AE: dijalankan tiap Senin 06.00), dibaca lewat GET /forecast.
STORE: dict = {"origin_date": None, "model_version": "tiruan-1", "items": []}


@app.get("/forecast")
def get_forecast(origin_date: date | None = None, limit: int = 100, offset: int = 0,
                 x_api_key: str | None = Header(None)) -> dict:
    check(x_api_key)
    calls.append(("get_forecast", {"origin_date": origin_date, "limit": limit, "offset": offset}))
    if STORE["origin_date"] is None or (origin_date and str(origin_date) != str(STORE["origin_date"])):
        return ok({"origin_date": None, "horizon_days": 7, "model_version": None, "total": 0, "items": []})
    items = STORE["items"]
    return ok({"origin_date": STORE["origin_date"], "horizon_days": 7, "model_version": STORE["model_version"],
               "total": len(items), "items": items[offset:offset + limit]})


class SyncReq(BaseModel):
    as_of_date: date


@app.post("/forecast/sync")
def forecast_sync(body: SyncReq, x_api_key: str | None = Header(None)) -> dict:
    """Tiruan: AE menarik /api/ml/* lalu menyimpan forecast baru ber-origin as_of_date."""
    check(x_api_key)
    calls.append(("forecast_sync", body.model_dump(mode="json")))
    STORE["origin_date"] = str(body.as_of_date)
    return ok({"origin_date": str(body.as_of_date), "total": len(STORE["items"]), "saved_to_store": True})


@app.post("/forecast")
def forecast(body: ForecastReq, x_api_key: str | None = Header(None)) -> dict:
    check(x_api_key)
    calls.append(("forecast", {"products": len(body.products or []), "sales": len(body.sales)}))
    by_sku: dict[str, list[Sale]] = {}
    for sale in body.sales:
        by_sku.setdefault(sale.sku_id, []).append(sale)
    items = []
    for m in body.products or []:
        rows = by_sku.get(m.sku_id, [])
        qty = sum(s.qty for s in rows)
        days = len({s.date for s in rows})
        weeks = [sum(s.qty for s in rows if 0 <= (body.as_of_date - s.date).days - 7 * w < 7) for w in range(8)]
        status = "ok" if days >= 8 else ("riwayat_kurang" if days else "tidak_laku_30_hari")
        items.append({
            "sku_id": m.sku_id, "item_name": m.item_name, "category": m.category,
            "tier": "A" if qty >= 50 else "B" if qty >= 10 else "C", "demand_class": "smooth" if days >= 20 else "intermittent",
            "forecast_7d": round(qty / 8, 2) if days else 0.0, "status": status, "sold_days_56": days, "qty_56": qty,
            "max_weekly_qty_8w": max(weeks), "last_sale_date": max((s.date for s in rows), default=None),
        })
    STORE.update(origin_date=str(body.as_of_date), items=items)
    return ok({"origin_date": body.as_of_date, "horizon_days": 7, "model_version": "tiruan-1",
               "generated_at": datetime(2026, 12, 17, 12, tzinfo=UTC).isoformat(), "saved_to_store": False, "items": items})


class RestockItem(BaseModel):
    sku_id: str
    item_name: str | None = None
    category: str | None = None
    forecast_7d: float | None = None
    tier: str
    current_stock: float
    stock_reliability: str = "Terverifikasi"
    demand_class: str | None = None
    qty_56: float | None = None
    max_weekly_qty_8w: float | None = None
    status: str | None = None


class RestockReq(BaseModel):
    origin_date: date | None = None
    as_of_date: date | None = None
    params: dict | None = None
    items: list[RestockItem]


@app.post("/restock")
def restock(body: RestockReq, x_api_key: str | None = Header(None)) -> dict:
    check(x_api_key)
    calls.append(("restock", body.model_dump(mode="json")))
    out = []
    for i in body.items:
        rate = (i.forecast_7d or 0) / 7
        left = None if rate == 0 else round(max(i.current_stock, 0) / rate, 1)
        safety = math.ceil(rate * 2)
        target = math.ceil(rate * 14) + safety
        order = max(0, target - max(int(i.current_stock), 0))
        flags = [] if i.stock_reliability == "Terverifikasi" else ["stok_perlu_verifikasi"]
        if i.forecast_7d is None or i.status in ("riwayat_kurang", "tidak_laku_30_hari"):
            st, order = "Cek manual", 0
        elif i.current_stock <= 0 or (left is not None and left <= 3):
            st = "Kritis"
        elif left is not None and left <= 7:
            st = "Segera restock"
        else:
            st = "Aman"
        out.append({"sku_id": i.sku_id, "item_name": i.item_name, "category": i.category, "tier": i.tier,
                    "current_stock": i.current_stock, "forecast_7d": i.forecast_7d, "daily_rate": round(rate, 2),
                    "days_left": left, "safety_stock": safety, "target_stock": target, "reorder_point": safety + rate * 2,
                    "suggested_order": order, "status": st,
                    "summary": f"Perkiraan {i.forecast_7d or 0:g} terjual 7 hari ke depan; beli {order}.", "flags": flags})
    outdated = bool(body.origin_date and body.as_of_date and body.as_of_date - body.origin_date > timedelta(days=7))
    return ok({"origin_date": body.origin_date, "is_forecast_outdated": outdated,
               "warning": "Lead time masih asumsi 2 hari." if out else None, "items": out,
               "params_used": {"safety_mode": "percent", "service_level": 0.95, "safety_percent": 0.2,
                               "lead_time_days": 2, "lead_time_is_assumption": True, "review_period_days": 7,
                               "coverage_days": 14, "stale_forecast_days": 7}})


@app.post("/chat")
def chat(body: dict, x_api_key: str | None = Header(None)) -> dict:
    check(x_api_key)
    return ok({"reply": f"(tiruan) Anda bertanya: {body.get('message')}", "session_id": body.get("session_id"),
               "tools_used": [], "fallback_used": False})
