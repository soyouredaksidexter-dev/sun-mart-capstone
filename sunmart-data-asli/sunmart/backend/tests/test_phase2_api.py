"""Fase 2: aturan bisnis stok, idempotensi, konkurensi, opname, dan RBAC."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import MovementType, Product, Sale, SaleStatus, StockMovement, User
from app.services import stock as svc

H = dict[str, dict[str, str]]


def stock_of(db: Session, pid: int) -> int:
    db.expire_all()
    p = db.get(Product, pid)
    assert p is not None
    return p.current_stock


def movements(db: Session, pid: int) -> list[StockMovement]:
    return list(db.scalars(
        select(StockMovement).where(StockMovement.product_id == pid).order_by(StockMovement.id)
    ))


def sell(client: TestClient, tokens: H, items: list[dict], key: str | None = None):
    return client.post(
        "/api/sales", json={"items": items},
        headers={**tokens["kasir"], "Idempotency-Key": key or str(uuid.uuid4())},
    )


# ---------------------------------------------------------------- auth


def test_login_wrong_password_in_indonesian(client: TestClient) -> None:
    r = client.post("/api/auth/login", json={"username": "kasir1", "password": "salah"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Username atau password salah."


def test_me_and_missing_token(client: TestClient, tokens: H) -> None:
    assert client.get("/api/auth/me", headers=tokens["pemilik"]).json()["role"] == "pemilik"
    r = client.get("/api/stock")
    assert r.status_code == 401
    assert "Silakan masuk" in r.json()["detail"]


# ---------------------------------------------------------------- penjualan


def test_sale_success_reduces_stock_and_writes_movement(
    client: TestClient, tokens: H, make_product, db: Session
) -> None:
    p = make_product(stock=10, price=5000)
    r = sell(client, tokens, [{"product_id": p["id"], "qty": 3}])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "SUCCESS"
    assert float(body["total"]) == 15000
    assert body["items"][0]["stock_after"] == 7
    assert stock_of(db, p["id"]) == 7
    last = movements(db, p["id"])[-1]
    assert (last.type, last.quantity_change, last.stock_after) == (MovementType.SALE, -3, 7)
    assert last.reference_type == "sale" and last.reference_id == body["id"]


def test_failed_sale_does_not_change_stock(
    client: TestClient, tokens: H, make_product, db: Session
) -> None:
    a, b = make_product(stock=10), make_product(stock=10)
    before = (stock_of(db, a["id"]), len(movements(db, a["id"])))
    # produk kedua tidak ada -> seluruh transaksi dibatalkan (termasuk produk pertama)
    r = sell(client, tokens, [{"product_id": a["id"], "qty": 2}, {"product_id": 999999, "qty": 1}])
    assert r.status_code == 404
    assert "tidak ditemukan" in r.json()["detail"]
    assert (stock_of(db, a["id"]), len(movements(db, a["id"]))) == before
    # validasi: qty 0, keranjang kosong, tanpa Idempotency-Key
    r = sell(client, tokens, [{"product_id": b["id"], "qty": 0}])
    assert r.status_code == 422 and r.json()["detail"] == "Jumlah harus lebih dari 0"
    assert sell(client, tokens, []).status_code == 422
    r = client.post("/api/sales", json={"items": [{"product_id": b["id"], "qty": 1}]},
                    headers=tokens["kasir"])
    assert r.status_code == 400 and "Idempotency-Key" in r.json()["detail"]
    assert stock_of(db, b["id"]) == 10


def test_failed_sale_recorded_and_replayed(
    client: TestClient, tokens: H, make_product, db: Session
) -> None:
    p = make_product(stock=10)
    client.patch(f"/api/products/{p['id']}", json={"is_active": False}, headers=tokens["stok"])
    key = str(uuid.uuid4())
    r1 = sell(client, tokens, [{"product_id": p["id"], "qty": 1}], key)
    r2 = sell(client, tokens, [{"product_id": p["id"], "qty": 1}], key)
    assert r1.status_code == r2.status_code == 422
    assert r1.json() == r2.json()
    s = db.scalar(select(Sale).where(Sale.idempotency_key == key))
    assert s is not None and s.status == SaleStatus.FAILED and not s.items
    assert stock_of(db, p["id"]) == 10


def test_duplicate_idempotency_key_reduces_stock_once(
    client: TestClient, tokens: H, make_product, db: Session
) -> None:
    p = make_product(stock=10)
    key = str(uuid.uuid4())
    r1 = sell(client, tokens, [{"product_id": p["id"], "qty": 4}], key)
    r2 = sell(client, tokens, [{"product_id": p["id"], "qty": 4}], key)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r2.headers["Idempotent-Replayed"] == "true"
    assert r1.json() == r2.json()
    assert stock_of(db, p["id"]) == 6
    assert sum(m.type == MovementType.SALE for m in movements(db, p["id"])) == 1


def test_concurrent_duplicate_key_reduces_once(make_product, db: Session) -> None:
    p = make_product(stock=50)
    key = str(uuid.uuid4())

    def go(_: int) -> int:
        with SessionLocal() as s:
            cashier = s.scalar(select(User).where(User.username == "kasir1"))
            return svc.create_sale(s, cashier, key, [svc.SaleLine(p["id"], 5)]).sale.id

    with ThreadPoolExecutor(8) as ex:
        ids = set(ex.map(go, range(8)))
    assert len(ids) == 1
    assert stock_of(db, p["id"]) == 45


def test_concurrent_sales_keep_stock_correct(make_product, db: Session) -> None:
    p = make_product(stock=100)
    n, qty = 40, 2

    def go(_: int) -> None:
        with SessionLocal() as s:
            cashier = s.scalar(select(User).where(User.username == "kasir2"))
            svc.create_sale(s, cashier, str(uuid.uuid4()), [svc.SaleLine(p["id"], qty)])

    with ThreadPoolExecutor(10) as ex:
        list(ex.map(go, range(n)))
    assert stock_of(db, p["id"]) == 100 - n * qty
    sales = [m for m in movements(db, p["id"]) if m.type == MovementType.SALE]
    assert len(sales) == n
    # stock_after berurutan tanpa celah/duplikat: bukti tidak ada lost update
    assert sorted(m.stock_after for m in sales) == list(range(100 - n * qty, 100, qty))


def test_negative_stock_allowed_and_flagged(
    client: TestClient, tokens: H, make_product
) -> None:
    p = make_product(stock=2)
    r = sell(client, tokens, [{"product_id": p["id"], "qty": 5}])
    assert r.status_code == 201
    assert r.json()["items"][0]["stock_after"] == -3
    assert "minus" in r.json()["warnings"][0]
    row = next(i for i in client.get("/api/stock?status=minus", headers=tokens["kasir"]).json()["items"]
               if i["id"] == p["id"])
    assert row["status"] == "minus" and row["needs_verification"]


def test_negative_stock_rejected_when_config_off(
    client: TestClient, tokens: H, make_product, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "allow_negative_stock", False)
    p = make_product(stock=2)
    r = sell(client, tokens, [{"product_id": p["id"], "qty": 5}])
    assert r.status_code == 422 and "tidak cukup" in r.json()["detail"]
    assert stock_of(db, p["id"]) == 2


# ---------------------------------------------------------------- barang masuk


def test_goods_receipt(client: TestClient, tokens: H, make_product, db: Session) -> None:
    p = make_product(stock=3)
    r = client.post("/api/goods-receipts", headers=tokens["stok"],
                    json={"items": [{"product_id": p["id"], "qty": 12, "supplier_note": "Pemasok A"}]})
    assert r.status_code == 201
    assert r.json()["items"][0]["stock_after"] == 15
    m = movements(db, p["id"])[-1]
    assert (m.type, m.quantity_change, m.note) == (MovementType.GOODS_IN, 12, "Pemasok A")
    bad = client.post("/api/goods-receipts", headers=tokens["stok"],
                      json={"items": [{"product_id": p["id"], "qty": 0}]})
    assert bad.status_code == 422 and bad.json()["detail"] == "Jumlah harus lebih dari 0"
    assert stock_of(db, p["id"]) == 15


# ---------------------------------------------------------------- opname & penyesuaian


def test_opname_and_adjustment(client: TestClient, tokens: H, make_product, db: Session) -> None:
    a, b, c = make_product(stock=20), make_product(stock=8), make_product(stock=5)
    r = client.post("/api/opnames", headers=tokens["stok"], json={"items": [
        {"product_id": a["id"], "physical_qty": 17},
        {"product_id": b["id"], "physical_qty": 10},
        {"product_id": c["id"], "physical_qty": 5},
    ]})
    assert r.status_code == 201
    got = {i["product_id"]: (i["difference"], i["status"]) for i in r.json()["items"]}
    assert got == {a["id"]: (-3, "minus"), b["id"]: (2, "surplus"), c["id"]: (0, "sesuai")}
    # stok sistem belum berubah, selisih tercatat
    assert stock_of(db, a["id"]) == 20
    assert db.get(Product, a["id"]).unresolved_diff == -3  # type: ignore[union-attr]
    assert db.get(Product, c["id"]).unresolved_diff is None  # type: ignore[union-attr]
    assert client.get(f"/api/opnames/{r.json()['id']}", headers=tokens["stok"]).status_code == 200

    # tanpa alasan -> ditolak
    for reason in ("", "   "):
        bad = client.post("/api/adjustments", headers=tokens["stok"],
                          json={"product_id": a["id"], "reason": reason})
        assert bad.status_code == 422 and bad.json()["detail"] == "Alasan penyesuaian wajib diisi."
    assert stock_of(db, a["id"]) == 20

    ok = client.post("/api/adjustments", headers=tokens["stok"],
                     json={"product_id": a["id"], "reason": "Barang rusak"})
    assert ok.status_code == 201 and ok.json()["stock_after"] == 17
    assert stock_of(db, a["id"]) == 17
    db.expire_all()
    assert db.get(Product, a["id"]).unresolved_diff is None  # type: ignore[union-attr]
    m = movements(db, a["id"])[-1]
    assert (m.type, m.quantity_change, m.note) == (MovementType.ADJUSTMENT, -3, "Barang rusak")
    # tidak bisa disesuaikan dua kali
    again = client.post("/api/adjustments", headers=tokens["stok"],
                        json={"product_id": a["id"], "reason": "lagi"})
    assert again.status_code == 409


def test_adjustment_accounts_for_sales_after_opname(
    client: TestClient, tokens: H, make_product, db: Session
) -> None:
    p = make_product(stock=20)
    client.post("/api/opnames", headers=tokens["stok"],
                json={"items": [{"product_id": p["id"], "physical_qty": 18}]})
    sell(client, tokens, [{"product_id": p["id"], "qty": 5}])  # setelah opname
    r = client.post("/api/adjustments", headers=tokens["stok"],
                    json={"product_id": p["id"], "reason": "Hilang"})
    assert r.json()["stock_after"] == 13  # fisik 18 - terjual 5


# ---------------------------------------------------------------- riwayat & impor


def test_movements_filter_and_pagination(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10)
    sell(client, tokens, [{"product_id": p["id"], "qty": 1}])
    r = client.get(f"/api/movements?product_id={p['id']}&size=1", headers=tokens["pemilik"])
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2 and len(body["items"]) == 1
    assert body["items"][0]["type"] == "SALE"  # terbaru dulu
    r = client.get(f"/api/movements?product_id={p['id']}&type=INITIAL", headers=tokens["stok"])
    assert r.json()["total"] == 1
    bad = client.get("/api/movements?from=2026-12-10&to=2026-12-01", headers=tokens["stok"])
    assert bad.status_code == 422


def test_import_csv(client: TestClient, tokens: H, db: Session) -> None:
    sku = f"IPOS-{uuid.uuid4().hex[:6]}"
    prod = f"kode;nama;kategori;harga;stok_min\n{sku};Kopi Bubuk 200 g;Minuman;Rp 24.500;5\n"
    r = client.post("/api/imports/products", headers=tokens["stok"],
                    files={"file": ("produk.csv", prod, "text/csv")})
    assert r.status_code == 200 and r.json()["created"] == 1, r.text
    p = db.scalar(select(Product).where(Product.sku == sku))
    assert p is not None and float(p.price) == 24500

    sales = f"tanggal,sku,qty,no_faktur\n2026-11-01,{sku},3,F-{sku}\n2026-11-02,{sku},2,\n"
    r1 = client.post("/api/imports/sales", headers=tokens["stok"],
                     files={"file": ("jual.csv", sales, "text/csv")})
    r2 = client.post("/api/imports/sales", headers=tokens["stok"],
                     files={"file": ("jual.csv", sales, "text/csv")})
    assert r1.json()["created"] == 2 and r2.json()["skipped"] == 2  # idempoten
    assert stock_of(db, p.id) == 0  # penjualan historis tidak mengubah stok

    r = client.post("/api/imports/stock", headers=tokens["stok"],
                    files={"file": ("stok.csv", f"sku,stok\n{sku},40\n", "text/csv")})
    assert r.json()["updated"] == 1
    assert stock_of(db, p.id) == 40
    assert movements(db, p.id)[-1].stock_after == 40

    bad = client.post("/api/imports/stock", headers=tokens["stok"],
                      files={"file": ("x.csv", "nama\nA\n", "text/csv")})
    assert bad.status_code == 422 and "Kolom wajib" in bad.json()["detail"]


# ---------------------------------------------------------------- RBAC


SALES_PATHS = {"/api/sales"}


def _write_routes(fake_id: str = "999999999") -> list[tuple[str, str, str]]:
    """Semua endpoint tulis dari skema OpenAPI, jadi endpoint baru otomatis ikut dites."""
    out = []
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if method in ("post", "put", "patch", "delete") and path != "/api/auth/login":
                url = path.replace("{kind}", "stock")
                for k in ("{product_id}", "{category_id}", "{opname_id}"):
                    url = url.replace(k, fake_id)
                out.append((method.upper(), url, path))
    return out


def test_owner_can_reach_every_write_endpoint(client: TestClient, tokens: H) -> None:
    """Pemilik boleh semua aksi kasir dan pengelola stok (id palsu -> 404/422, bukan 403)."""
    routes = _write_routes()
    assert len(routes) >= 7
    for method, url, _ in routes:
        if url.startswith("/api/restock/ai"):
            continue  # memanggil layanan AE; dites terpisah
        r = client.request(method, url, headers={**tokens["pemilik"], "Idempotency-Key": "x"}, json={})
        assert r.status_code != 403, (method, url, r.status_code)


def test_cashier_and_stock_manager_stay_in_their_lane(client: TestClient, tokens: H) -> None:
    for method, url, path in _write_routes():
        if path.startswith("/api/restock/ai"):
            continue
        if path in SALES_PATHS:
            r = client.request(method, url, headers={**tokens["stok"], "Idempotency-Key": "x"}, json={})
        else:
            r = client.request(method, url, headers={**tokens["kasir"], "Idempotency-Key": "x"}, json={})
        assert r.status_code == 403, (method, url, r.status_code)
        assert r.json()["detail"] == "Peran Anda tidak memiliki akses untuk aksi ini."


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/products"), ("POST", "/api/products"), ("PATCH", "/api/products/1"),
     ("POST", "/api/opnames"), ("GET", "/api/opnames/1"), ("POST", "/api/adjustments"),
     ("POST", "/api/goods-receipts"), ("GET", "/api/movements")],
)
def test_cashier_blocked_from_stock_management(client: TestClient, tokens: H, method: str, path: str) -> None:
    assert client.request(method, path, headers=tokens["kasir"], json={}).status_code == 403


def test_role_read_access(client: TestClient, tokens: H) -> None:
    for role in ("kasir", "stok", "pemilik"):
        assert client.get("/api/stock", headers=tokens[role]).status_code == 200
    assert client.get("/api/movements", headers=tokens["pemilik"]).status_code == 200
    # hanya kasir yang memproses penjualan
    r = client.post("/api/sales", headers={**tokens["stok"], "Idempotency-Key": "y"},
                    json={"items": [{"product_id": 1, "qty": 1}]})
    assert r.status_code == 403


def test_ledger_invariant_still_holds(db: Session) -> None:
    """Setelah semua tes di atas: stok tiap produk == jumlah riwayatnya."""
    db.expire_all()
    for p in db.scalars(select(Product)):
        total = db.scalar(select(func.coalesce(func.sum(StockMovement.quantity_change), 0))
                          .where(StockMovement.product_id == p.id))
        assert p.current_stock == total, p.sku
