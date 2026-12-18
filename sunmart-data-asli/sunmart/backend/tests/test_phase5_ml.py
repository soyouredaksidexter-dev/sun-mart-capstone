"""Route data untuk tim AE: jendela tanggal, produk, penjualan harian & per transaksi."""

import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

H = dict[str, dict[str, str]]


def test_window_dates(client: TestClient, tokens: H) -> None:
    r = client.get("/api/ml/window?origin_date=2026-11-30", headers=tokens["pemilik"]).json()
    assert r["start_date"] == "2026-10-06" and r["end_date"] == "2026-11-30" and r["days"] == 56
    assert r["forecast_start"] == "2026-12-01" and r["forecast_end"] == "2026-12-07"


def test_products_and_sales(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=50)
    for q in (3, 4):
        client.post("/api/sales", json={"items": [{"product_id": p["id"], "qty": q}]},
                    headers={**tokens["kasir"], "Idempotency-Key": str(uuid.uuid4())})
    prods = client.get("/api/ml/products", headers=tokens["pemilik"]).json()
    assert prods["total"] == len(prods["items"]) and any(i["sku"] == p["sku"] for i in prods["items"])

    today = client.get("/api/ml/window", headers=tokens["pemilik"]).json()["origin_date"]
    daily = client.get(f"/api/ml/sales?product_id={p['id']}", headers=tokens["pemilik"]).json()
    assert daily["window"]["origin_date"] == today
    assert [(i["date"], i["qty"], i["transactions"]) for i in daily["items"]] == [(today, 7, 2)]

    tx = client.get(f"/api/ml/sales?product_id={p['id']}&granularity=transaction",
                    headers=tokens["pemilik"]).json()
    assert sorted(i["qty"] for i in tx["items"]) == [3, 4] and tx["total"] == 2

    old = (date.fromisoformat(today) - timedelta(days=100)).isoformat()
    none = client.get(f"/api/ml/sales?product_id={p['id']}&origin_date={old}", headers=tokens["pemilik"]).json()
    assert none["total"] == 0


def test_paging_and_access(client: TestClient, tokens: H) -> None:
    a = client.get("/api/ml/sales?size=10", headers=tokens["stok"]).json()
    b = client.get("/api/ml/sales?size=10&page=2", headers=tokens["stok"]).json()
    assert a["total"] > 10 and len(a["items"]) == 10 and a["items"] != b["items"]
    assert client.get("/api/ml/sales", headers=tokens["kasir"]).status_code == 403


def test_api_key_access(client: TestClient, monkeypatch) -> None:
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "ml_api_key", "kunci-rahasia-ae")
    ok = client.get("/api/ml/window?origin_date=2026-11-30", headers={"X-API-Key": "kunci-rahasia-ae"})
    assert ok.status_code == 200 and ok.json()["days"] == 56
    assert client.get("/api/ml/products", headers={"X-API-Key": "kunci-rahasia-ae"}).status_code == 200
    assert client.get("/api/ml/sales?size=5", headers={"X-API-Key": "kunci-rahasia-ae"}).status_code == 200
    bad = client.get("/api/ml/window", headers={"X-API-Key": "salah"})
    assert bad.status_code == 401 and bad.json()["detail"] == "X-API-Key tidak valid."
    assert client.get("/api/ml/window").status_code == 401
    # kunci ML tidak membuka endpoint lain
    assert client.get("/api/stock", headers={"X-API-Key": "kunci-rahasia-ae"}).status_code == 401


def test_api_key_disabled_when_empty(client: TestClient, monkeypatch) -> None:
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "ml_api_key", "")
    assert client.get("/api/ml/window", headers={"X-API-Key": ""}).status_code == 401
    assert client.get("/api/ml/window", headers={"X-API-Key": "apa-saja"}).status_code == 401
