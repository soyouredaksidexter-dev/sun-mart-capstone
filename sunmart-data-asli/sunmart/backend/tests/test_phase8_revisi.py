"""Revisi tim: CRUD produk & kategori, barang keluar, akses pemilik."""

import uuid

from fastapi.testclient import TestClient

H = dict[str, dict[str, str]]


def _cat(client: TestClient, tokens: H, **kw) -> dict:
    body = {"name": f"Kat {uuid.uuid4().hex[:6]}", "description": "Kategori tes", **kw}
    r = client.post("/api/categories", json=body, headers=tokens["stok"])
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- kategori


def test_category_crud(client: TestClient, tokens: H) -> None:
    c = _cat(client, tokens)
    assert c["product_count"] == 0 and c["description"] == "Kategori tes"
    dup = client.post("/api/categories", json={"name": c["name"].upper()}, headers=tokens["stok"])
    assert dup.status_code == 409 and "sudah ada" in dup.json()["detail"]

    p = client.post("/api/products", json={"barcode": f"77{uuid.uuid4().int % 10**11:011d}", "name": "Kopi Tes",
                    "category": c["name"], "price": 3000, "min_stock": 2, "initial_stock": 5},
                    headers=tokens["stok"]).json()

    # ganti nama -> produk ikut pindah (ON UPDATE CASCADE)
    new = f"Kopi {uuid.uuid4().hex[:6]}"
    r = client.patch(f"/api/categories/{c['id']}", json={"name": new, "description": ""}, headers=tokens["stok"])
    assert r.status_code == 200 and r.json()["name"] == new and r.json()["description"] is None
    assert r.json()["product_count"] == 1
    assert client.get(f"/api/products/{p['id']}", headers=tokens["stok"]).json()["category"] == new

    lst = client.get(f"/api/categories/master?q={new}", headers=tokens["stok"]).json()
    assert [x["name"] for x in lst] == [new] and lst[0]["active_product_count"] == 1

    blocked = client.delete(f"/api/categories/{c['id']}", headers=tokens["stok"])
    assert blocked.status_code == 409 and "masih dipakai 1 produk" in blocked.json()["detail"]

    other = _cat(client, tokens)
    client.patch(f"/api/products/{p['id']}", json={"category": other["name"]}, headers=tokens["stok"])
    assert client.delete(f"/api/categories/{c['id']}", headers=tokens["stok"]).status_code == 204
    assert client.delete(f"/api/categories/{c['id']}", headers=tokens["stok"]).status_code == 404


def test_product_needs_existing_category(client: TestClient, tokens: H, make_product) -> None:
    r = client.post("/api/products", json={"barcode": f"78{uuid.uuid4().int % 10**11:011d}", "name": "X",
                    "category": "Tidak Ada Kategori", "price": 1000, "min_stock": 0}, headers=tokens["stok"])
    assert r.status_code == 422 and "belum ada" in r.json()["detail"]
    p = make_product()
    r = client.patch(f"/api/products/{p['id']}", json={"category": "Tidak Ada Kategori"}, headers=tokens["stok"])
    assert r.status_code == 422


# ---------------------------------------------------------------- produk


def test_product_crud(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=7)
    got = client.get(f"/api/products/{p['id']}", headers=tokens["stok"]).json()
    assert got["name"] == p["name"]

    r = client.patch(f"/api/products/{p['id']}", json={"name": "Nama Baru", "price": 12500, "min_stock": 3},
                     headers=tokens["stok"])
    assert r.status_code == 200 and r.json()["name"] == "Nama Baru" and r.json()["current_stock"] == 7

    d = client.delete(f"/api/products/{p['id']}", headers=tokens["stok"])
    assert d.status_code == 200 and d.json()["is_active"] is False
    stock = client.get(f"/api/stock?q={p['sku']}", headers=tokens["kasir"]).json()
    assert stock["total"] == 0  # hilang dari kasir/stok
    off = client.get(f"/api/products?active=nonaktif&q={p['sku']}", headers=tokens["stok"]).json()
    assert [x["id"] for x in off["items"]] == [p["id"]]
    sale = client.post("/api/sales", json={"items": [{"product_id": p["id"], "qty": 1}]},
                       headers={**tokens["kasir"], "Idempotency-Key": uuid.uuid4().hex})
    assert sale.status_code in (409, 422)

    on = client.patch(f"/api/products/{p['id']}", json={"is_active": True}, headers=tokens["stok"])
    assert on.json()["is_active"] is True
    assert client.get(f"/api/stock?q={p['sku']}", headers=tokens["kasir"]).json()["total"] == 1
    # riwayat stok tetap utuh
    mv = client.get(f"/api/movements?product_id={p['id']}", headers=tokens["stok"]).json()
    assert mv["total"] == 1


# ---------------------------------------------------------------- barang keluar


def test_goods_issue(client: TestClient, tokens: H, make_product) -> None:
    reasons = client.get("/api/goods-issues/reasons", headers=tokens["stok"]).json()
    assert "Penjualan grosir" in reasons

    a, b = make_product(stock=30), make_product(stock=5)
    r = client.post("/api/goods-issues", json={
        "reason": "Penjualan grosir", "note": "Toko Makmur",
        "items": [{"product_id": a["id"], "qty": 12}, {"product_id": b["id"], "qty": 5}],
    }, headers=tokens["stok"])
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["reason"] == "Penjualan grosir" and out["note"] == "Toko Makmur"
    assert {i["product_id"]: i["stock_after"] for i in out["items"]} == {a["id"]: 18, b["id"]: 0}

    mv = client.get(f"/api/movements?product_id={a['id']}", headers=tokens["stok"]).json()["items"][0]
    assert mv["type"] == "GOODS_OUT" and mv["quantity_change"] == -12 and "Toko Makmur" in mv["note"]

    too_many = client.post("/api/goods-issues", json={"reason": "Rusak/kedaluwarsa",
                           "items": [{"product_id": b["id"], "qty": 1}]}, headers=tokens["stok"])
    assert too_many.status_code == 409 and "hanya 0" in too_many.json()["detail"]
    bad = client.post("/api/goods-issues", json={"reason": "Hilang", "items": [{"product_id": a["id"], "qty": 1}]},
                      headers=tokens["stok"])
    assert bad.status_code == 422
    need_note = client.post("/api/goods-issues", json={"reason": "Lainnya", "items": [{"product_id": a["id"], "qty": 1}]},
                            headers=tokens["stok"])
    assert need_note.status_code == 422 and "keterangan" in need_note.json()["detail"]
    # stok a tidak berubah oleh permintaan yang ditolak
    assert client.get(f"/api/products/{a['id']}", headers=tokens["stok"]).json()["current_stock"] == 18

    csv = client.get(f"/api/reports/movements.csv?product_id={a['id']}", headers=tokens["pemilik"]).text
    assert "Barang keluar" in csv


# ---------------------------------------------------------------- pemilik


def test_owner_does_cashier_and_stock_work(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10)
    sale = client.post("/api/sales", json={"items": [{"product_id": p["id"], "qty": 2}]},
                       headers={**tokens["pemilik"], "Idempotency-Key": uuid.uuid4().hex})
    assert sale.status_code == 201
    gr = client.post("/api/goods-receipts", json={"items": [{"product_id": p["id"], "qty": 4}]},
                     headers=tokens["pemilik"])
    assert gr.status_code == 201
    gi = client.post("/api/goods-issues", json={"reason": "Pemakaian sendiri",
                     "items": [{"product_id": p["id"], "qty": 1}]}, headers=tokens["pemilik"])
    assert gi.status_code == 201 and gi.json()["items"][0]["stock_after"] == 11
    assert client.get("/api/products", headers=tokens["pemilik"]).status_code == 200
    assert client.get("/api/categories/master", headers=tokens["pemilik"]).status_code == 200
