"""Fase 1: skema, proteksi riwayat, dan konsistensi data seed."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.main import app
from app.models import MovementType, Product, Role, Sale, SaleItem, StockMovement, User


def test_health() -> None:
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_seed_users_and_products(db: Session) -> None:
    roles = {u.username: u.role for u in db.scalars(select(User))}
    assert roles["kasir1"] == Role.kasir
    assert roles["stok1"] == Role.pengelola_stok
    assert roles["pemilik1"] == Role.pemilik
    assert db.scalar(select(func.count(Product.id))) == 30


def test_current_stock_equals_ledger(db: Session) -> None:
    """Invarian inti: stok produk == jumlah semua movement == stock_after terakhir."""
    for p in db.scalars(select(Product)):
        total = db.scalar(
            select(func.sum(StockMovement.quantity_change)).where(StockMovement.product_id == p.id)
        )
        last = db.scalar(
            select(StockMovement.stock_after)
            .where(StockMovement.product_id == p.id)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .limit(1)
        )
        assert p.current_stock == total == last, p.sku


def test_sales_match_items_and_movements(db: Session) -> None:
    item_qty = db.scalar(select(func.sum(SaleItem.qty)))
    sale_mov = db.scalar(
        select(func.sum(StockMovement.quantity_change)).where(
            StockMovement.type == MovementType.SALE
        )
    )
    assert sale_mov == -item_qty
    bad_totals = db.scalar(
        text(
            "SELECT count(*) FROM sales s JOIN (SELECT sale_id, sum(qty*unit_price) t "
            "FROM sale_items GROUP BY sale_id) i ON i.sale_id = s.id WHERE i.t <> s.total"
        )
    )
    assert bad_totals == 0
    days = db.scalar(text("SELECT count(DISTINCT (created_at AT TIME ZONE 'Asia/Jakarta')::date) FROM sales"))
    assert days == 60
    assert db.scalar(select(func.count(Sale.id))) > 1000


def test_seed_contains_test_cases(db: Session) -> None:
    products = list(db.scalars(select(Product)))
    assert 1 <= sum(p.current_stock < 0 for p in products) <= 2
    assert sum(p.unresolved_diff is not None for p in products) == 2
    assert sum(p.last_opname_at is None for p in products) == 1
    assert db.scalar(text("SELECT count(*) FROM stock_adjustments")) >= 1


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE stock_movements SET quantity_change = 0 WHERE id = (SELECT min(id) FROM stock_movements)",
        "DELETE FROM stock_movements WHERE id = (SELECT min(id) FROM stock_movements)",
    ],
)
def test_movements_are_append_only(db: Session, sql: str) -> None:
    with pytest.raises(DBAPIError, match="tidak boleh diubah"):
        db.execute(text(sql))


def test_adjustment_reason_cannot_be_blank(db: Session) -> None:
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO stock_adjustments (product_id, difference, reason, user_id) "
                "VALUES (1, 1, '   ', 1)"
            )
        )
