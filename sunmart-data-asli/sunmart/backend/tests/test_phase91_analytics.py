"""Analisis penjualan untuk pemilik: dihitung langsung dari database."""

import uuid
from datetime import datetime

from fastapi.testclient import TestClient

from app.services.views import WIB

H = dict[str, dict[str, str]]


def _month() -> str:
    return datetime.now(WIB).strftime("%Y-%m")


def _get(client: TestClient, tokens: H, **params):
    return client.get("/api/reports/analytics", params=params, headers=tokens["pemilik"])


def test_owner_only(client: TestClient, tokens: H) -> None:
    for role in ("kasir", "stok"):
        assert client.get("/api/reports/analytics", headers=tokens[role]).status_code == 403
    assert _get(client, tokens).status_code == 200
    assert _get(client, tokens, month="2026-13").status_code == 422


def test_sales_follow_database(client: TestClient, tokens: H, make_product) -> None:
    m = _month()
    res = _get(client, tokens, month=m)
    before = res.json() if res.status_code == 200 else None
    p = make_product(stock=20000, price=1000)
    r = client.post("/api/sales", json={"items": [{"product_id": p["id"], "qty": 9000}]},
                    headers={**tokens["kasir"], "Idempotency-Key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text

    d = _get(client, tokens, month=m).json()
    assert d["month"] == m and d["current"]["month"] == m
    b_units = before["current"]["units"] if before else 0
    b_trx = before["current"]["transactions"] if before else 0
    assert d["current"]["units"] == b_units + 9000
    assert d["current"]["transactions"] == b_trx + 1
    assert d["months"][-1]["month"] == m  # tren urut lama -> baru
    top = d["top_products"][0]
    assert top["product_id"] == p["id"] and top["units"] == 9000 and top["revenue"] == "9000000.00"


def test_goods_out_counts_as_adjustment(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=50)
    m = _month()
    before = _get(client, tokens, month=m).json()["adjustments_in_month"]
    r = client.post("/api/goods-issues", headers=tokens["stok"], json={
        "reason": "Rusak/kedaluwarsa", "items": [{"product_id": p["id"], "qty": 2}]})
    assert r.status_code == 201, r.text
    d = _get(client, tokens, month=m, limit=50).json()
    assert d["adjustments_in_month"] == before + 1
    row = next((x for x in d["top_adjusted"] if x["product_id"] == p["id"]), None)
    if row:  # bisa tidak masuk 50 besar bila data uji lain lebih banyak
        assert row["goods_out"] == 1 and row["opname"] == 0
