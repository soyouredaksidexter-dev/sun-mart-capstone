"""Muat data asli hasil konversi ekspor IPOS (backend/data/ipos/*.csv.gz) ke database.

Jalankan:  python -m app.ipos_load            (gagal jika data sudah ada)
           python -m app.ipos_load --reset    (kosongkan semua tabel lalu muat ulang)

Memakai COPY sehingga cepat juga ke database online (Neon). File CSV dibuat oleh
scripts/convert_ipos.py dari Excel IPOS; riwayat stok sudah dihitung urut waktu sehingga
stok tiap produk = jumlah seluruh riwayatnya (invarian yang sama dengan aplikasi).
"""

from __future__ import annotations

import argparse
import csv
import gzip
from pathlib import Path

from sqlalchemy import select, text

from app.db import SessionLocal, engine
from app.models import Role, User
from app.security import hash_password

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "ipos"

# Akun login. Id tetap karena CSV merujuk user_id ini. Username kasir = kode USERKASIR di IPOS.
USERS: list[tuple[int, str, str, Role, str, str]] = [
    # id, username, nama, peran, password, kode IPOS
    (1, "kasir1", "Kasir 1", Role.kasir, "kasir123", "KASIR1"),
    (2, "kasir2", "Kasir 2", Role.kasir, "kasir123", "KASIR2"),
    (3, "kasir3", "Kasir 3", Role.kasir, "kasir123", "KASIR3"),
    (4, "kasir4", "Kasir 4", Role.kasir, "kasir123", "KASIR4"),
    (5, "kasir5", "Kasir 5", Role.kasir, "kasir123", "KASIR5"),
    (6, "spv1", "Supervisor 1", Role.kasir, "kasir123", "SPV1"),
    (7, "admin", "Admin", Role.pengelola_stok, "stok123", "ADMIN"),
    (8, "gudang", "Gudang", Role.pengelola_stok, "stok123", "GUDANG"),
    (9, "stok1", "Pengelola Stok", Role.pengelola_stok, "stok123", ""),
    (10, "pemilik1", "Pemilik", Role.pemilik, "pemilik123", ""),
]
IPOS_USER_ID = {code: uid for uid, _, _, _, _, code in USERS if code}

# Urutan muat mengikuti foreign key.
TABLES: list[tuple[str, list[str]]] = [
    ("products", ["id", "sku", "name", "category", "price", "min_stock", "current_stock",
                  "last_opname_at", "unresolved_diff", "is_active"]),
    ("sales", ["id", "idempotency_key", "cashier_id", "total", "status", "created_at"]),
    ("sale_items", ["id", "sale_id", "product_id", "qty", "unit_price"]),
    ("goods_receipts", ["id", "user_id", "created_at"]),
    ("goods_receipt_items", ["id", "receipt_id", "product_id", "qty", "supplier_note"]),
    ("stock_opnames", ["id", "user_id", "created_at"]),
    ("stock_opname_items", ["id", "opname_id", "product_id", "system_qty", "physical_qty",
                            "difference"]),
    ("stock_adjustments", ["id", "product_id", "opname_item_id", "difference", "reason",
                           "user_id", "created_at"]),
    ("stock_movements", ["id", "product_id", "type", "quantity_change", "stock_after",
                         "reference_type", "reference_id", "note", "user_id", "created_at"]),
]

ALL_TABLES = ("ai_restock, ai_sync, goods_issue_items, goods_issues, "
              "stock_adjustments, stock_opname_items, stock_opnames, goods_receipt_items, "
              "goods_receipts, sale_items, sales, stock_movements, products, categories, users")


# Kode item IPOS berupa angka 8-14 digit = barcode kemasan (UPC/EAN); kode huruf = barang tanpa barcode.
BACKFILL_BARCODE = (
    "UPDATE products SET barcode = sku WHERE barcode IS NULL AND sku ~ '^[0-9]{8,14}$'"
)


def load(reset: bool = False, data_dir: Path = DATA_DIR) -> None:
    missing = [t for t, _ in TABLES if not (data_dir / f"{t}.csv.gz").exists()]
    if missing:
        raise SystemExit(f"File data tidak ditemukan di {data_dir}: {', '.join(missing)}")

    with SessionLocal() as db:
        if reset:
            db.execute(text(f"TRUNCATE {ALL_TABLES} RESTART IDENTITY CASCADE"))
            db.commit()
        elif db.scalar(select(User.id).limit(1)) is not None:
            raise SystemExit("Data sudah ada. Pakai --reset untuk mengganti seluruh data.")
        for uid, username, name, role, pw, _ in USERS:
            db.add(User(id=uid, username=username, name=name, role=role,
                        password_hash=hash_password(pw)))
        db.commit()

    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        # Master kategori dulu (products.category -> categories.name).
        with gzip.open(data_dir / "products.csv.gz", "rt", encoding="utf-8") as f:
            cats = sorted({row["category"] for row in csv.DictReader(f)})
        cur.executemany("INSERT INTO categories (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
                        [(c,) for c in cats])
        for table, cols in TABLES:
            path = data_dir / f"{table}.csv.gz"
            with gzip.open(path, "rb") as f, cur.copy(
                f"COPY {table} ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv, HEADER true)"
            ) as cp:
                while chunk := f.read(1 << 20):
                    cp.write(chunk)
            print(f"  {table}: dimuat")
        for table, _ in [("users", None), ("categories", None), *TABLES]:
            cur.execute(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT max(id) FROM {table}), 1))"
            )
        cur.execute(BACKFILL_BARCODE)
        raw.commit()
        cur.execute("ANALYZE")
        raw.commit()
    finally:
        raw.close()

    with SessionLocal() as db:
        counts = {t: db.scalar(text(f"SELECT count(*) FROM {t}")) for t in
                  ("products", "sales", "sale_items", "stock_movements")}
    print("Selesai: " + ", ".join(f"{v} {k}" for k, v in counts.items()))


def main() -> None:
    ap = argparse.ArgumentParser(description="Muat data asli IPOS Sunmart ke database")
    ap.add_argument("--reset", action="store_true", help="hapus seluruh data lalu muat ulang")
    ap.add_argument("--dir", type=Path, default=DATA_DIR, help="folder file *.csv.gz")
    a = ap.parse_args()
    load(reset=a.reset, data_dir=a.dir)


if __name__ == "__main__":
    main()
