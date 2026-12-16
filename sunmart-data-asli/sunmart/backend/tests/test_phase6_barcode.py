"""Barcode produk: wajib saat tambah produk, unik, dan bisa dicari lewat hasil scan."""

import uuid

from fastapi.testclient import TestClient

H = dict[str, dict[str, str]]


def _code() -> str:
    return f"89{uuid.uuid4().int % 10**11:011d}"  # 13 digit seperti EAN-13


def _new(client: TestClient, tokens: H, **kw) -> object:
    body = {"name": "Teh Botol 450ml", "category": "Minuman", "price": 5000, "min_stock": 5,
            "initial_stock": 12, **kw}
    return client.post("/api/products", json=body, headers=tokens["stok"])


def test_create_requires_barcode(client: TestClient, tokens: H) -> None:
    r = _new(client, tokens)
    assert r.status_code == 422
    assert _new(client, tokens, barcode="12").status_code == 422  # terlalu pendek
    assert _new(client, tokens, barcode="89 99 1").status_code == 422  # spasi di tengah


def test_create_scan_and_lookup(client: TestClient, tokens: H) -> None:
    code = _code()
    r = _new(client, tokens, barcode=f"  {code} ")
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["barcode"] == code and p["sku"] == code  # kode produk ikut barcode bila kosong

    for role in ("kasir", "stok", "pemilik"):
        found = client.get(f"/api/stock/barcode/{code}", headers=tokens[role])
        assert found.status_code == 200 and found.json()["id"] == p["id"]
        assert found.json()["current_stock"] == 12 and found.json()["status"] == "aman"

    miss = client.get("/api/stock/barcode/0000000000000", headers=tokens["kasir"])
    assert miss.status_code == 404 and miss.json()["detail"] == "Barcode 0000000000000 belum terdaftar."

    s = client.get(f"/api/stock?q={code[-6:]}", headers=tokens["kasir"]).json()
    assert any(i["id"] == p["id"] for i in s["items"])


def test_barcode_unique(client: TestClient, tokens: H) -> None:
    code = _code()
    first = _new(client, tokens, barcode=code, sku=f"A-{code}").json()
    dup = _new(client, tokens, barcode=code, sku=f"B-{code}")
    assert dup.status_code == 409
    assert dup.json()["detail"] == f"Barcode {code} sudah dipakai produk {first['name']}."

    other = _new(client, tokens, barcode=_code()).json()
    clash = client.patch(f"/api/products/{other['id']}", json={"barcode": code}, headers=tokens["stok"])
    assert clash.status_code == 409
    same = client.patch(f"/api/products/{first['id']}", json={"barcode": code}, headers=tokens["stok"])
    assert same.status_code == 200


def test_patch_barcode_for_existing_product(client: TestClient, tokens: H, make_product) -> None:
    p = make_product()
    code = _code()
    r = client.patch(f"/api/products/{p['id']}", json={"barcode": code}, headers=tokens["stok"])
    assert r.status_code == 200 and r.json()["barcode"] == code
    assert client.get(f"/api/stock/barcode/{code}", headers=tokens["kasir"]).json()["id"] == p["id"]


def test_ml_products_include_barcode(client: TestClient, tokens: H) -> None:
    code = _code()
    _new(client, tokens, barcode=code)
    items = client.get("/api/ml/products", headers=tokens["pemilik"]).json()["items"]
    assert any(i["barcode"] == code for i in items)
