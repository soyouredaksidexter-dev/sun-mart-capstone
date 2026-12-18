"""Tes memakai database terpisah (TEST_DATABASE_URL), tidak pernah database dev."""

import os
from collections.abc import Iterator

import pytest

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://sunmart:sunmart@localhost:5432/sunmart_test"
)

from alembic.config import Config
from sqlalchemy.orm import Session

from alembic import command
from app.db import SessionLocal
from app.seed import seed

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session", autouse=True)
def _migrated_and_seeded() -> None:
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "alembic"))
    command.upgrade(cfg, "head")
    seed(reset=True)
    from app.services.stock import ensure_category

    with SessionLocal() as s:  # kategori yang dipakai helper tes
        for name in ("Tes", "Minuman"):
            ensure_category(s, name)
        s.commit()


@pytest.fixture
def db() -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


# ---------------------------------------------------------------- helper API (Fase 2)

import itertools
import uuid

from fastapi.testclient import TestClient

from app.main import app

_counter = itertools.count(1)


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="session")
def tokens(client: TestClient) -> dict[str, dict[str, str]]:
    out = {}
    for role, (u, pw) in {
        "kasir": ("kasir1", "kasir123"),
        "stok": ("stok1", "stok123"),
        "pemilik": ("pemilik1", "pemilik123"),
    }.items():
        r = client.post("/api/auth/login", json={"username": u, "password": pw})
        assert r.status_code == 200, r.text
        out[role] = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return out


@pytest.fixture
def make_product(client: TestClient, tokens: dict[str, dict[str, str]]):
    """Buat produk baru yang terisolasi untuk satu tes."""

    def _make(stock: int = 10, min_stock: int = 5, price: int = 10000) -> dict:
        n = next(_counter)
        r = client.post(
            "/api/products",
            json={"sku": f"TEST-{uuid.uuid4().hex[:8]}", "barcode": f"99{uuid.uuid4().int % 10**11:011d}",
                  "name": f"Produk Tes {n}",
                  "category": "Tes", "price": price, "min_stock": min_stock,
                  "initial_stock": stock},
            headers=tokens["stok"],
        )
        assert r.status_code == 201, r.text
        return r.json()

    return _make
