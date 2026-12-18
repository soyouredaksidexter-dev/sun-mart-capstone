"""Fase 3: rekomendasi restock, flag verifikasi, dashboard, dan CSV transkrip."""

import csv
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.services.restock import calculate

H = dict[str, dict[str, str]]
S = Settings(priority_critical_days=3, priority_soon_days=7, restock_cover_days=14,
             forecast_window_days=28)


# ---------------------------------------------------------------- rumus (unit)


@pytest.mark.parametrize(
    ("stock", "avg", "mn", "prio", "days", "buy"),
    [
        (0, 2.0, 5, "Kritis", 0.0, 28),       # stok habis
        (-4, 2.0, 5, "Kritis", 0.0, 32),      # stok minus dianggap 0 hari
        (6, 2.0, 5, "Kritis", 3.0, 22),       # 3 hari -> batas Kritis (inklusif)
        (14, 2.0, 5, "Segera restock", 7.0, 14),
        (15, 2.0, 5, "Aman", 7.5, 13),
        (40, 2.0, 5, "Aman", 20.0, 0),        # sudah cukup 14 hari
        (3, 0.0, 10, "Aman", None, 7),        # tanpa penjualan: tidak ada sisa hari, tetap isi ke min_stock
        (0, 0.0, 0, "Kritis", 0.0, 0),
    ],
)
def test_calculation(stock: int, avg: float, mn: int, prio: str, days: float | None, buy: int) -> None:
    c = calculate(stock, avg, mn, S)
    assert (c.priority, c.days_left, c.suggested_qty) == (prio, days, buy)


def test_thresholds_are_configurable() -> None:
    loose = Settings(priority_critical_days=1, priority_soon_days=2, restock_cover_days=7)
    assert calculate(6, 2.0, 0, loose).priority == "Aman"
    assert calculate(6, 2.0, 0, loose).suggested_qty == 8


# ---------------------------------------------------------------- lewat API


def _sell(client: TestClient, tokens: H, pid: int, qty: int) -> None:
    r = client.post("/api/sales", json={"items": [{"product_id": pid, "qty": qty}]},
                    headers={**tokens["kasir"], "Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 201, r.text


def _rec(client: TestClient, tokens: H, pid: int) -> dict:
    r = client.get("/api/restock-recommendations?size=500", headers=tokens["pemilik"])
    assert r.status_code == 200
    return next(i for i in r.json()["items"] if i["product_id"] == pid)


def test_recommendation_changes_after_stock_correction(
    client: TestClient, tokens: H, make_product
) -> None:
    p = make_product(stock=100, min_stock=5)
    _sell(client, tokens, p["id"], 56)  # 56 / 28 hari = 2 per hari; sisa 44 -> 22 hari
    before = _rec(client, tokens, p["id"])
    assert before["avg_daily_sales"] == 2.0
    assert (before["priority"], before["days_left"], before["suggested_qty"]) == ("Aman", 22.0, 0)
    assert before["needs_verification"]  # belum pernah opname
    assert "Belum pernah di-opname" in before["verification_reasons"]

    # opname: fisik ternyata 4. Stok sistem belum berubah -> prioritas sama, tapi flag verifikasi
    client.post("/api/opnames", headers=tokens["stok"],
                json={"items": [{"product_id": p["id"], "physical_qty": 4}]})
    mid = _rec(client, tokens, p["id"])
    assert mid["priority"] == "Aman"
    assert mid["needs_verification"]
    assert mid["verification_reasons"] == ["Selisih opname -40 belum disesuaikan"]

    # penyesuaian -> stok 4 -> 2 hari -> Kritis, usulan beli 28 - 4 = 24, flag hilang
    client.post("/api/adjustments", headers=tokens["stok"],
                json={"product_id": p["id"], "reason": "Hilang di gudang"})
    after = _rec(client, tokens, p["id"])
    assert (after["priority"], after["days_left"], after["suggested_qty"]) == ("Kritis", 2.0, 24)
    assert not after["needs_verification"]


def test_verification_flag_rules(client: TestClient, tokens: H, make_product) -> None:
    p = make_product(stock=10)
    assert _rec(client, tokens, p["id"])["needs_verification"]  # belum opname
    client.post("/api/opnames", headers=tokens["stok"],
                json={"items": [{"product_id": p["id"], "physical_qty": 10}]})
    assert not _rec(client, tokens, p["id"])["needs_verification"]  # opname sesuai
    _sell(client, tokens, p["id"], 12)  # stok -2
    r = _rec(client, tokens, p["id"])
    assert r["needs_verification"] and r["verification_reasons"] == ["Stok minus"]
    assert r["priority"] == "Kritis"


def test_recommendations_sorted_filtered_and_show_assumptions(client: TestClient, tokens: H) -> None:
    body = client.get("/api/restock-recommendations?size=500", headers=tokens["stok"]).json()
    order = {"Kritis": 0, "Segera restock": 1, "Aman": 2}
    prios = [order[i["priority"]] for i in body["items"]]
    assert prios == sorted(prios)
    assert sum(body["counts"].values()) == body["total"]
    assert body["assumptions"]["forecast_window_days"] == 28
    assert "bukan pesanan" in body["note"]
    crit = client.get("/api/restock-recommendations?priority=Kritis", headers=tokens["stok"]).json()
    assert crit["total"] == body["counts"]["Kritis"]
    assert all(i["priority"] == "Kritis" for i in crit["items"])


def test_dashboard_consistent_with_recommendations(client: TestClient, tokens: H) -> None:
    d = client.get("/api/dashboard?limit=500", headers=tokens["pemilik"]).json()
    recs = client.get("/api/restock-recommendations?size=500", headers=tokens["pemilik"]).json()
    ai = client.get("/api/restock/ai?size=1", headers=tokens["pemilik"]).json()
    assert d["total_products"] == recs["total"]
    # angka restock dashboard = hasil model AI (revisi tim)
    assert d["needs_restock"] == ai["counts"]["Kritis"] + ai["counts"]["Segera restock"]
    assert d["stock_safe"] == ai["counts"]["Aman"]
    assert d["ai_not_calculated"] == ai["counts"]["Belum dihitung"]
    assert d["needs_check"] == len(d["check_items"]) == sum(i["needs_verification"] for i in recs["items"])
    # kasus uji seed ikut muncul
    names = {i["name"]: i for i in d["check_items"]}
    assert "Kopi Sachet (10 pcs)" in names and "Gula Pasir 1 kg" in names
    assert d["check_items"][0]["current_stock"] < 0  # stok minus paling atas
    small = client.get("/api/dashboard?limit=2", headers=tokens["pemilik"]).json()
    assert len(small["check_items"]) == 2 and small["needs_check"] == d["needs_check"]


@pytest.mark.parametrize("query", ["", "?type=SALE", "?from=2026-01-01&to=2030-12-31&type=ADJUSTMENT"])
def test_csv_matches_movement_history(client: TestClient, tokens: H, query: str) -> None:
    r = client.get(f"/api/reports/movements.csv{query}", headers=tokens["pemilik"])
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    header, data = rows[0], rows[1:]
    assert header[0] == "Waktu (WIB)"

    sep = "&" if query else "?"
    hist, page = [], 1
    while True:
        b = client.get(f"/api/movements{query}{sep}size=500&page={page}", headers=tokens["pemilik"]).json()
        hist += b["items"]
        if len(hist) >= b["total"]:
            break
        page += 1
    assert len(data) == len(hist) > 0
    label = {"SALE": "Penjualan", "GOODS_IN": "Barang masuk", "ADJUSTMENT": "Penyesuaian",
             "INITIAL": "Stok awal"}
    for row, h in zip(data, hist, strict=True):
        assert row[1:8] == [label[h["type"]], h["sku"], h["product_name"], str(h["quantity_change"]),
                            str(h["stock_after"]), h["user"], h["note"] or ""]


def test_cashier_cannot_see_reports(client: TestClient, tokens: H) -> None:
    for path in ("/api/dashboard", "/api/restock-recommendations", "/api/reports/movements.csv"):
        assert client.get(path, headers=tokens["kasir"]).status_code == 403
