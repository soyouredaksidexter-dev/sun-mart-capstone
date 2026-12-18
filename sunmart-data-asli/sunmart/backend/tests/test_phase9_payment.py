"""Metode pembayaran kasir: tunai (uang diterima + kembalian) dan QRIS statis, tanpa API."""

import uuid

from fastapi.testclient import TestClient

H = dict[str, dict[str, str]]


def _sell(client: TestClient, tokens: H, body: dict, key: str | None = None):
    return client.post("/api/sales", json=body,
                       headers={**tokens["kasir"], "Idempotency-Key": key or uuid.uuid4().hex})


def test_cash_with_change(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10, price=12500)
    r = _sell(client, tokens, {"items": [{"product_id": p["id"], "qty": 3}], "payment_method": "TUNAI",
                               "amount_paid": 50000})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["total"] == "37500.00" and s["payment_method"] == "TUNAI"
    assert s["amount_paid"] == "50000.00" and s["change_amount"] == "12500.00"
    mv = client.get(f"/api/movements?product_id={p['id']}", headers=tokens["stok"]).json()["items"][0]
    assert mv["type"] == "SALE" and mv["note"] == "Bayar tunai"


def test_cash_exact_when_amount_missing(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10, price=5000)
    s = _sell(client, tokens, {"items": [{"product_id": p["id"], "qty": 2}]}).json()
    assert s["payment_method"] == "TUNAI" and s["amount_paid"] == "10000.00" and s["change_amount"] == "0.00"


def test_cash_not_enough_rolls_back(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10, price=12500)
    key = uuid.uuid4().hex
    r = _sell(client, tokens, {"items": [{"product_id": p["id"], "qty": 2}], "amount_paid": 20000}, key)
    assert r.status_code == 422
    assert r.json()["detail"] == "Uang diterima Rp20.000 kurang dari total Rp25.000."
    stock = client.get(f"/api/products/{p['id']}", headers=tokens["stok"]).json()["current_stock"]
    assert stock == 10  # stok tidak berkurang
    again = _sell(client, tokens, {"items": [{"product_id": p["id"], "qty": 2}], "amount_paid": 30000}, key)
    assert again.status_code == 422  # key yang sudah gagal tetap gagal (idempoten)


def test_qris(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10, price=7000)
    s = _sell(client, tokens, {"items": [{"product_id": p["id"], "qty": 2}], "payment_method": "QRIS",
                               "amount_paid": 999999}).json()
    assert s["payment_method"] == "QRIS" and s["amount_paid"] == "14000.00" and s["change_amount"] == "0.00"
    mv = client.get(f"/api/movements?product_id={p['id']}", headers=tokens["stok"]).json()["items"][0]
    assert mv["note"] == "Bayar QRIS"


def test_invalid_method(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10)
    r = _sell(client, tokens, {"items": [{"product_id": p["id"], "qty": 1}], "payment_method": "DEBIT"})
    assert r.status_code == 422
