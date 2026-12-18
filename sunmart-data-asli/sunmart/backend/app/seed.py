"""Seed data demo Sun Mart.

Jalankan:  python -m app.seed            (gagal jika data sudah ada)
           python -m app.seed --reset    (kosongkan semua tabel lalu isi ulang; HANYA untuk dev)

Isi:
- 4 user: kasir1, kasir2, stok1, pemilik1
- 30 produk (sembako, rumah tangga, obat, minuman) dengan SKU
- 60 hari penjualan simulasi (random dengan seed tetap)
- barang masuk otomatis saat stok di bawah minimum (simulasi pemasok)
- opname lengkap H-30 (dengan 1 penyesuaian) dan opname H-2
- kasus uji: 1-2 produk stok minus, 2 produk selisih opname belum disesuaikan,
  1 produk belum pernah di-opname

Semua perubahan stok lewat app.services.stock (jalur yang sama dengan API), hanya
dengan waktu historis.
"""

from __future__ import annotations

import argparse
import math
import random
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Product, Role, User
from app.security import hash_password
from app.services import stock as svc

WIB = ZoneInfo("Asia/Jakarta")
SIM_DAYS = 60
RNG_SEED = 20261202

# (sku, nama, kategori, harga, stok_min, rata2 terjual per hari)
CATALOG: list[tuple[str, str, str, int, int, float]] = [
    ("SKU-RIC-0051", "Beras 5 kg", "Sembako", 68000, 10, 3.0),
    ("SKU-RIC-0010", "Beras 10 kg", "Sembako", 132000, 6, 1.2),
    ("SKU-SUG-0394", "Gula Pasir 1 kg", "Sembako", 17500, 15, 2.5),
    ("SKU-NOO-0012", "Mie Instan Goreng", "Sembako", 3500, 80, 18.0),
    ("SKU-NOO-0013", "Mie Instan Kuah Ayam", "Sembako", 3300, 60, 12.0),
    ("SKU-OIL-0102", "Minyak Goreng 2 L", "Sembako", 38000, 12, 4.0),
    ("SKU-OIL-0101", "Minyak Goreng 1 L", "Sembako", 19500, 15, 3.0),
    ("SKU-EGG-0031", "Telur Ayam 1 kg", "Sembako", 29000, 15, 2.5),
    ("SKU-FLR-0021", "Tepung Terigu 1 kg", "Sembako", 13000, 10, 1.5),
    ("SKU-SLT-0005", "Garam Dapur 250 g", "Sembako", 4000, 10, 1.2),
    ("SKU-KCP-0014", "Kecap Manis 520 ml", "Sembako", 24000, 8, 1.0),
    ("SKU-SAR-0007", "Sarden Kaleng 425 g", "Sembako", 27500, 8, 0.8),
    ("SKU-SOP-0081", "Sabun Cuci Bubuk 800 g", "Rumah tangga", 21000, 10, 1.5),
    ("SKU-SOP-0082", "Sabun Cuci Piring 780 ml", "Rumah tangga", 15500, 10, 1.8),
    ("SKU-SOP-0090", "Sabun Mandi Batang", "Rumah tangga", 4500, 20, 3.0),
    ("SKU-SHP-0011", "Sampo Sachet (12 pcs)", "Rumah tangga", 11000, 12, 1.6),
    ("SKU-TPS-0003", "Pasta Gigi 190 g", "Rumah tangga", 14000, 10, 1.1),
    ("SKU-TIS-0040", "Tisu Wajah 250 lembar", "Rumah tangga", 16000, 8, 0.9),
    ("SKU-MOS-0002", "Obat Nyamuk Bakar", "Rumah tangga", 9000, 10, 1.4),
    ("SKU-LPG-0003", "Pewangi Pakaian 900 ml", "Rumah tangga", 19000, 6, 0.6),
    ("SKU-MED-0007", "Paracetamol 500 mg (strip)", "Obat", 5000, 10, 1.0),
    ("SKU-MED-0012", "Obat Batuk Sirup 60 ml", "Obat", 18000, 5, 0.5),
    ("SKU-MED-0020", "Minyak Kayu Putih 60 ml", "Obat", 23000, 6, 0.7),
    ("SKU-MED-0031", "Plester Luka (10 pcs)", "Obat", 7000, 8, 0.6),
    ("SKU-MED-0044", "Obat Maag Tablet (strip)", "Obat", 9500, 6, 0.6),
    ("SKU-DRK-1102", "Susu UHT 1 L", "Minuman", 18500, 12, 3.0),
    ("SKU-DRK-0600", "Air Mineral 600 ml", "Minuman", 3500, 48, 14.0),
    ("SKU-DRK-1500", "Air Mineral 1,5 L", "Minuman", 6500, 24, 5.0),
    ("SKU-DRK-0250", "Teh Kotak 250 ml", "Minuman", 4000, 24, 6.0),
    ("SKU-COF-0010", "Kopi Sachet (10 pcs)", "Minuman", 15000, 12, 2.0),
]

# Kasus uji (berdasarkan SKU)
# Skenario stok minus: di 30 hari terakhir, restock terakhir produk ini sengaja kurang
# (mis. barang masuk tidak tercatat lengkap) lalu tidak dipesan lagi, sehingga penjualan
# yang tetap diproses (ALLOW_NEGATIVE_STOCK) membuat stok berakhir minus +- NEGATIVE_SHORTFALL.
NEGATIVE_SKUS = {"SKU-OIL-0102", "SKU-DRK-1102"}
NEGATIVE_WINDOW_DAYS = 30
NEGATIVE_SHORTFALL = 15
DIFF_SKUS = {"SKU-SUG-0394": -3, "SKU-SOP-0090": +2}  # selisih opname H-2, belum disesuaikan
NEVER_OPNAME_SKU = "SKU-COF-0010"  # belum pernah di-opname
ADJUSTED_SKU = "SKU-NOO-0012"  # selisih opname H-30 yang sudah disesuaikan (contoh jejak audit)


@dataclass
class Ctx:
    db: Session
    kasir: list[User]
    stok: User
    products: list[Product]
    demand: dict[int, float]
    sold: dict[int, int]


def _at(day: date, hour: int, minute: int) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=WIB).astimezone(UTC)


def _reset(db: Session) -> None:
    db.execute(
        text(
            "TRUNCATE ai_restock, ai_sync, goods_issue_items, goods_issues, "
            "stock_adjustments, stock_opname_items, stock_opnames, "
            "goods_receipt_items, goods_receipts, sale_items, sales, stock_movements, "
            "products, categories, users RESTART IDENTITY CASCADE"
        )
    )
    db.commit()


def _users(db: Session) -> tuple[list[User], User, User]:
    k1 = User(username="kasir1", password_hash=hash_password("kasir123"), role=Role.kasir, name="Kasir 1")
    k2 = User(username="kasir2", password_hash=hash_password("kasir123"), role=Role.kasir, name="Kasir 2")
    s = User(username="stok1", password_hash=hash_password("stok123"), role=Role.pengelola_stok, name="Pengelola Stok")
    o = User(username="pemilik1", password_hash=hash_password("pemilik123"), role=Role.pemilik, name="Pemilik")
    db.add_all([k1, k2, s, o])
    db.flush()
    return [k1, k2], s, o


def _products(db: Session, stok: User, start: date) -> tuple[list[Product], dict[int, float]]:
    products: list[Product] = []
    demand: dict[int, float] = {}
    for sku, name, cat, price, mn, d in CATALOG:
        initial = max(mn * 2, math.ceil(d * 21))  # cukup ~3 minggu
        p = svc.create_product(
            db, stok, sku=sku, name=name, category=cat, price=Decimal(price), min_stock=mn,
            initial_stock=initial, at=_at(start, 7, 0),
        )
        products.append(p)
        demand[p.id] = d
    return products, demand


def _receive(c: Ctx, day: date, items: list[tuple[Product, int]], note: str) -> None:
    svc.receive_goods(
        c.db, c.stok, [svc.ReceiptLine(p.id, q, note) for p, q in items], at=_at(day, 7, 30)
    )


def _sell_day(c: Ctx, rng: random.Random, day: date) -> None:
    weekend = day.weekday() >= 5
    weights = [c.demand[p.id] for p in c.products]
    expected_units = sum(weights) * (1.2 if weekend else 1.0)
    units_left = max(1, int(rng.gauss(expected_units, expected_units * 0.12)))
    txs: list[tuple[datetime, User, dict[int, int]]] = []
    while units_left > 0:
        basket: dict[int, int] = {}
        for _ in range(rng.choice([1, 1, 2, 2, 3, 4])):
            p = rng.choices(c.products, weights=weights)[0]
            q = 1 if c.demand[p.id] < 3 else rng.choice([1, 1, 2, 3])
            basket[p.id] = basket.get(p.id, 0) + q
        units_left -= sum(basket.values())
        at = _at(day, rng.randint(8, 20), rng.randint(0, 59)) + timedelta(seconds=rng.randint(0, 59))
        txs.append((at, rng.choice(c.kasir), basket))
    # Simpan berurutan waktu agar stock_after di riwayat kronologis.
    txs.sort(key=lambda t: t[0])
    for at, cashier, basket in txs:
        key = str(uuid.UUID(int=rng.getrandbits(128), version=4))
        svc.create_sale(c.db, cashier, key, [svc.SaleLine(pid, q) for pid, q in basket.items()], at=at)
        for pid, q in basket.items():
            c.sold[pid] += q


def _opname(c: Ctx, day: date, products: list[Product], diffs: dict[str, int]) -> None:
    lines = [svc.OpnameLine(p.id, max(0, p.current_stock + diffs.get(p.sku, 0))) for p in products]
    svc.create_opname(c.db, c.stok, lines, at=_at(day, 21, 0))


def seed(reset: bool = False, today: date | None = None) -> None:
    rng = random.Random(RNG_SEED)
    with SessionLocal() as db:
        if reset:
            _reset(db)
        elif db.scalar(select(User.id).limit(1)) is not None:
            raise SystemExit("Data sudah ada. Pakai --reset untuk mengisi ulang (menghapus semua data).")

        kasir, stok, _owner = _users(db)
        db.commit()
        today = today or datetime.now(WIB).date()
        start = today - timedelta(days=SIM_DAYS)
        products, demand = _products(db, stok, start)
        c = Ctx(db, kasir, stok, products, demand, {p.id: 0 for p in products})
        by_sku = {p.sku: p for p in products}

        # produk yang dipesan kemarin -> jumlah khusus (None = jumlah normal)
        pending: dict[int, int | None] = {}
        for i in range(SIM_DAYS):
            day = start + timedelta(days=i)
            days_left = SIM_DAYS - i
            if pending:
                items = []
                for p in products:
                    if p.id in pending:
                        qty = pending[p.id] or math.ceil(demand[p.id] * rng.choice([14, 18, 21]))
                        items.append((p, qty))
                _receive(c, day, items, rng.choice(["Pemasok A", "Pemasok B", "Agen Sembako Jaya"]))
                pending.clear()

            _sell_day(c, rng, day)

            if i == SIM_DAYS - 30:  # opname lengkap H-30, satu produk selisih lalu disesuaikan
                targets = [p for p in products if p.sku != NEVER_OPNAME_SKU]
                _opname(c, day, targets, {ADJUSTED_SKU: -6})
                svc.adjust_stock(
                    db, stok, by_sku[ADJUSTED_SKU].id,
                    "Kemasan rusak terkena air saat bongkar muat", at=_at(day, 21, 15),
                )

            if i == SIM_DAYS - 2:  # opname H-2: dua produk berselisih, belum disesuaikan
                targets = [
                    p for p in products
                    if p.sku != NEVER_OPNAME_SKU and p.sku not in NEGATIVE_SKUS
                ]
                _opname(c, day, targets, DIFF_SKUS)

            # Pesan ulang bila di bawah minimum
            remaining = days_left - 1
            for p in products:
                if p.sku in NEGATIVE_SKUS and remaining <= NEGATIVE_WINDOW_DAYS:
                    # Skenario minus: pasok hanya sampai proyeksi akhir +- -NEGATIVE_SHORTFALL.
                    eff = c.sold[p.id] / (i + 1)
                    projected_end = p.current_stock - eff * remaining
                    if remaining > 0 and projected_end < -NEGATIVE_SHORTFALL - 5:
                        pending[p.id] = math.ceil(-NEGATIVE_SHORTFALL - projected_end)
                elif p.current_stock <= p.min_stock:
                    pending[p.id] = None

        db.commit()

        n_sales = db.scalar(text("SELECT count(*) FROM sales"))
        n_mov = db.scalar(text("SELECT count(*) FROM stock_movements"))
        print(f"Seed selesai: {len(products)} produk, {n_sales} penjualan, {n_mov} riwayat stok.")
        for p in products:
            flags = []
            if p.current_stock < 0:
                flags.append("MINUS")
            if p.unresolved_diff is not None:
                flags.append(f"selisih {p.unresolved_diff:+d}")
            if p.last_opname_at is None:
                flags.append("belum opname")
            if flags:
                print(f"  {p.sku:14} {p.name:28} stok={p.current_stock:5}  {', '.join(flags)}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Isi data demo Sun Mart")
    ap.add_argument("--reset", action="store_true", help="hapus semua data lalu isi ulang (dev saja)")
    seed(reset=ap.parse_args().reset)


if __name__ == "__main__":
    main()
