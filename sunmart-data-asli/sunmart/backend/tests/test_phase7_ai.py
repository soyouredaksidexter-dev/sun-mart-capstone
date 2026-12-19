"""Restock dari model AI tim AE: GET /forecast (mingguan) -> POST /restock, disimpan di ai_restock."""

import io
import json
import urllib.error
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import ae_client
from tests import fake_ae

H = dict[str, dict[str, str]]


@pytest.fixture
def ae(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Arahkan ae_client.call ke server AE tiruan (tetap lewat HTTP, lengkap dengan X-API-Key)."""
    fake = TestClient(fake_ae.app)
    fake_ae.calls.clear()
    monkeypatch.setattr(get_settings(), "ae_api_url", "http://ae.test")
    monkeypatch.setattr(get_settings(), "ae_api_key", fake_ae.KEY)

    def call(method: str, path: str, body: dict | None = None) -> Any:
        r = fake.request(method, path, json=body, headers={"X-API-Key": get_settings().ae_api_key})
        if r.status_code >= 400:
            raise ae_client.AIUnavailable(f"Layanan AI menolak permintaan ({r.status_code})")
        return r.json()["data"]

    monkeypatch.setattr(ae_client, "call", call)
    return fake


def _fc(sku: str, f7: float | None, status: str = "ok", tier: str = "A") -> dict:
    return {"sku_id": sku, "item_name": None, "category": None, "tier": tier, "demand_class": "smooth",
            "forecast_7d": f7, "status": status, "sold_days_56": 30, "qty_56": (f7 or 0) * 8,
            "max_weekly_qty_8w": (f7 or 0) * 1.5, "last_sale_date": "2026-12-14"}


def _sync_all(client: TestClient, tokens: H, limit: int) -> list[dict]:
    steps, offset = [], 0
    while offset is not None:
        r = client.post("/api/restock/ai/sync", json={"offset": offset, "limit": limit}, headers=tokens["pemilik"])
        assert r.status_code == 200, r.text
        steps.append(r.json())
        offset = r.json()["next_offset"]
    return steps


def test_sync_list_refresh(client: TestClient, tokens: H, make_product, ae: TestClient) -> None:
    laris, sedang, baru = make_product(stock=2), make_product(stock=40), make_product(stock=10)
    fake_ae.STORE.update(origin_date="2026-12-14", model_version="m-2026w51", items=[
        _fc(laris["sku"], 14.0), _fc(sedang["sku"], 7.0, tier="B"), _fc("SKU-TIDAK-ADA", 3.0),
        _fc(baru["sku"], None, status="riwayat_kurang", tier="C"),
    ])
    steps = _sync_all(client, tokens, limit=2)
    assert [s["done"] for s in steps] == [2, 4] and steps[-1]["next_offset"] is None
    assert steps[-1]["origin_date"] == "2026-12-14" and steps[-1]["model_version"] == "m-2026w51"
    assert steps[-1]["finished_at"] and steps[-1]["params_used"]["lead_time_days"] == 2
    # GET /forecast dipanggil per halaman, lalu POST /restock untuk halaman itu
    kinds = [k for k, _ in fake_ae.calls]
    assert kinds == ["get_forecast", "restock", "get_forecast", "restock"]
    sent = fake_ae.calls[1][1]["items"]
    assert {i["sku_id"]: i["current_stock"] for i in sent} == {laris["sku"]: 2, sedang["sku"]: 40}

    page = client.get(f"/api/restock/ai?q={laris['sku']}", headers=tokens["pemilik"]).json()
    x = page["items"][0]
    assert x["status"] == "Kritis" and x["suggested_order"] > 0 and x["forecast_7d"] == 14.0
    assert x["stock_used"] == 2 and x["stock_changed"] is False and x["tier"] == "A"
    assert page["sync"]["origin_date"] == "2026-12-14"
    s = client.get(f"/api/restock/ai?q={sedang['sku']}", headers=tokens["pemilik"]).json()["items"][0]
    assert s["status"] == "Aman"
    b = client.get(f"/api/restock/ai?q={baru['sku']}", headers=tokens["pemilik"]).json()["items"][0]
    assert b["status"] == "Cek manual" and b["forecast_status"] == "riwayat_kurang"

    # urutan: Kritis di atas, Belum dihitung paling bawah
    all_rows = client.get("/api/restock/ai?size=500", headers=tokens["pemilik"]).json()
    order = {"Kritis": 0, "Segera restock": 1, "Cek manual": 2, "Aman": 3, "Belum dihitung": 4}
    ranks = [order[i["status"]] for i in all_rows["items"]]
    assert ranks == sorted(ranks)
    assert all_rows["counts"]["Kritis"] >= 1 and all_rows["counts"]["Belum dihitung"] >= 1
    crit = client.get("/api/restock/ai?status=Kritis", headers=tokens["pemilik"]).json()
    assert all(i["status"] == "Kritis" for i in crit["items"]) and crit["total"] == all_rows["counts"]["Kritis"]

    # dashboard memakai angka AI
    d = client.get("/api/dashboard?limit=500", headers=tokens["pemilik"]).json()
    assert d["ai_origin_date"] == "2026-12-14"
    assert any(r["product_id"] == laris["id"] and r["priority"] == "Kritis" for r in d["restock_items"])

    # stok berubah -> ditandai, lalu hitung ulang hanya produk itu
    client.post("/api/goods-receipts", json={"items": [{"product_id": sedang["id"], "qty": 5}]},
                headers=tokens["stok"])
    changed = client.get(f"/api/restock/ai?q={sedang['sku']}", headers=tokens["pemilik"]).json()["items"][0]
    assert changed["stock_changed"] is True and changed["current_stock"] == 45
    fake_ae.calls.clear()
    r = client.post("/api/restock/ai/refresh", json={"product_ids": [laris["id"], sedang["id"]]},
                    headers=tokens["pemilik"])
    assert r.json() == {"updated": 1}
    assert [i["sku_id"] for i in fake_ae.calls[0][1]["items"]] == [sedang["sku"]]
    again = client.get(f"/api/restock/ai?q={sedang['sku']}", headers=tokens["pemilik"]).json()["items"][0]
    assert again["stock_changed"] is False and again["stock_used"] == 45

    # forecast minggu berikutnya: hasil lama yang tidak ada lagi dibuang
    fake_ae.STORE.update(origin_date="2026-12-21", items=[_fc(laris["sku"], 10.0)])
    _sync_all(client, tokens, limit=500)
    gone = client.get(f"/api/restock/ai?q={sedang['sku']}", headers=tokens["pemilik"]).json()["items"][0]
    assert gone["status"] == "Belum dihitung"

    assert client.get("/api/restock/ai", headers=tokens["kasir"]).status_code == 403
    assert client.get("/api/restock/ai", headers=tokens["stok"]).status_code == 200


def test_sync_without_forecast(client: TestClient, tokens: H, ae: TestClient) -> None:
    fake_ae.STORE.update(origin_date=None, items=[])
    r = client.post("/api/restock/ai/sync", json={"offset": 0}, headers=tokens["pemilik"])
    assert r.status_code == 404 and "belum punya hasil forecast" in r.json()["detail"]


def test_ai_not_configured(client: TestClient, tokens: H, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ae_api_url", "")
    r = client.post("/api/restock/ai/sync", json={"offset": 0}, headers=tokens["pemilik"])
    assert r.status_code == 503 and "belum diatur" in r.json()["detail"]


def test_ae_client_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ae_api_url", "http://ae.test")
    monkeypatch.setattr(get_settings(), "ae_api_key", "k")

    def boom(exc: Exception):
        def f(req, timeout):
            assert req.get_header("X-api-key") == "k"
            raise exc
        return f

    cases = [
        (urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b'{"detail":"Invalid API key"}')), 502, "Invalid API key"),
        (TimeoutError(), 504, "terlalu lama"),
        (urllib.error.URLError("refused"), 502, "tidak bisa dihubungi"),
    ]
    for exc, code, text in cases:
        monkeypatch.setattr(ae_client.urllib.request, "urlopen", boom(exc))
        with pytest.raises(ae_client.AIUnavailable) as e:
            ae_client.call("POST", "/forecast", {})
        assert e.value.status_code == code and text in e.value.message

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a: object) -> None:
            pass

    body = {"code": 200, "success": True, "message": "OK", "data": {"x": 1}}
    monkeypatch.setattr(ae_client.urllib.request, "urlopen", lambda req, timeout: Resp(json.dumps(body).encode()))
    assert ae_client.call("GET", "/health") == {"x": 1}
    body = {"code": 500, "success": False, "message": "model belum dilatih", "data": None}
    monkeypatch.setattr(ae_client.urllib.request, "urlopen", lambda req, timeout: Resp(json.dumps(body).encode()))
    with pytest.raises(ae_client.AIUnavailable, match="model belum dilatih"):
        ae_client.call("POST", "/restock", {})




def test_sync_query_count_does_not_grow_with_products(
    client: TestClient, tokens: H, make_product, ae: TestClient,
) -> None:
    """Satu tahap sinkron harus memakai jumlah kueri tetap, bukan satu kueri per produk
    (tiap kueri ke Neon menyeberang jaringan; 500 kueri per tahap = sinkron 40-50 menit)."""
    from sqlalchemy import event

    from app.db import engine

    prods = [make_product(stock=5) for _ in range(40)]
    fake_ae.STORE.update(origin_date="2026-12-14", model_version="m", items=[_fc(p["sku"], 7.0) for p in prods])
    count = {"n": 0}

    def on_exec(*_: object, **__: object) -> None:
        count["n"] += 1

    event.listen(engine, "before_cursor_execute", on_exec)
    try:
        for _ in range(2):  # pertama menyisipkan hasil baru, kedua memperbarui
            count["n"] = 0
            r = client.post("/api/restock/ai/sync", json={"offset": 0, "limit": 500}, headers=tokens["pemilik"])
            assert r.status_code == 200, r.text
            assert count["n"] <= 15, count["n"]  # sebelumnya: 40 produk -> 40+ kueri
            assert set(r.json()["timings"]) == {"forecast", "restock", "simpan"}
    finally:
        event.remove(engine, "before_cursor_execute", on_exec)


def test_forecast_sync_then_sync(client: TestClient, tokens: H, make_product, ae: TestClient) -> None:
    """Tombol Perbarui dari AI: POST /forecast/sync dulu (as_of_date saja), lalu GET /forecast + POST /restock."""
    p = make_product(stock=3)
    fake_ae.STORE.update(origin_date="2026-12-14", model_version="m", items=[_fc(p["sku"], 14.0)])
    r = client.post("/api/restock/ai/forecast", json={"as_of_date": "2026-12-19"}, headers=tokens["pemilik"])
    assert r.status_code == 200, r.text
    assert r.json()["as_of_date"] == "2026-12-19" and r.json()["result"]["saved_to_store"] is True
    assert fake_ae.calls[-1] == ("forecast_sync", {"as_of_date": "2026-12-19"})
    s = client.post("/api/restock/ai/sync", json={"offset": 0, "limit": 1000}, headers=tokens["pemilik"]).json()
    assert s["origin_date"] == "2026-12-19"  # forecast baru yang dipakai
    from datetime import timedelta

    from app.routers.ml import _today_wib

    default = client.post("/api/restock/ai/forecast", json={}, headers=tokens["pemilik"]).json()
    assert default["as_of_date"] == (_today_wib() - timedelta(days=1)).isoformat()  # default: kemarin WIB
    assert client.post("/api/restock/ai/forecast", json={}, headers=tokens["kasir"]).status_code == 403
