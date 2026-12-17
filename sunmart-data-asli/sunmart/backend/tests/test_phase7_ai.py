"""Sambungan ke model AI tim AE: POST /forecast lalu POST /restock (server AE ditiru)."""

import io
import json
import urllib.error
import uuid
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


def _sell(client: TestClient, tokens: H, pid: int, qty: int, n: int) -> None:
    for _ in range(n):
        r = client.post("/api/sales", json={"items": [{"product_id": pid, "qty": qty}]},
                        headers={**tokens["kasir"], "Idempotency-Key": uuid.uuid4().hex})
        assert r.status_code == 201, r.text


def test_ai_restock_flow(client: TestClient, tokens: H, make_product, ae: TestClient) -> None:
    laris = make_product(stock=20)
    sepi = make_product(stock=50)
    _sell(client, tokens, laris["id"], 3, 4)

    r = client.post("/api/restock/ai", json={"product_ids": [laris["id"], sepi["id"]]}, headers=tokens["stok"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["model_version"] == "tiruan-1"
    assert (date := d["origin_date"]) and d["start_date"] < date
    by_id = {i["product_id"]: i for i in d["items"]}
    assert list(by_id) == [laris["id"], sepi["id"]]  # urutan sesuai permintaan
    assert by_id[laris["id"]]["current_stock"] == 8 and by_id[laris["id"]]["forecast_7d"] == 1.5
    assert by_id[sepi["id"]]["status"] == "Cek manual"  # tanpa penjualan

    kind, sent = fake_ae.calls[0]
    assert kind == "forecast" and sent["history_days"] == 56
    assert {s["sku_id"] for s in sent["sales"]} == {laris["sku"]} and sum(s["qty"] for s in sent["sales"]) == 12
    kind, sent = fake_ae.calls[1]
    assert kind == "restock" and {i["sku_id"] for i in sent["items"]} == {laris["sku"], sepi["sku"]}
    assert all(i["stock_reliability"] in ("Terverifikasi", "Perlu verifikasi") for i in sent["items"])

    assert client.post("/api/restock/ai", json={"product_ids": [laris["id"]]},
                       headers=tokens["pemilik"]).status_code == 200
    assert client.post("/api/restock/ai", json={"product_ids": [laris["id"]]},
                       headers=tokens["kasir"]).status_code == 403


def test_ai_restock_validation(client: TestClient, tokens: H, ae: TestClient) -> None:
    assert client.post("/api/restock/ai", json={"product_ids": []}, headers=tokens["stok"]).status_code == 422
    assert client.post("/api/restock/ai", json={"product_ids": list(range(1, 22))},
                       headers=tokens["stok"]).status_code == 422
    r = client.post("/api/restock/ai", json={"product_ids": [987654321]}, headers=tokens["stok"])
    assert r.status_code == 404


def test_ai_not_configured(client: TestClient, tokens: H, make_product, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ae_api_url", "")
    p = make_product()
    r = client.post("/api/restock/ai", json={"product_ids": [p["id"]]}, headers=tokens["stok"])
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
