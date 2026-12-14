"""CLI impor CSV IPOS.

Contoh:
  python -m app.importer products data/produk.csv
  python -m app.importer sales data/penjualan.csv
  python -m app.importer stock data/stok.csv --user stok1
"""

import argparse
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Role, User
from app.services.importer import run_import


def main() -> None:
    ap = argparse.ArgumentParser(description="Impor CSV ekspor IPOS ke Sun Mart")
    ap.add_argument("kind", choices=["products", "sales", "stock"])
    ap.add_argument("file", type=Path)
    ap.add_argument("--user", default="stok1", help="username pengelola stok pencatat")
    a = ap.parse_args()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == a.user))
        if user is None or user.role != Role.pengelola_stok:
            raise SystemExit(f"User {a.user} tidak ada atau bukan pengelola stok.")
        content = a.file.read_text(encoding="utf-8-sig")
        res = run_import(db, user, a.kind, content, f"IPOS ({a.file.name})")
    print(f"{res.kind}: {res.rows} baris, {res.created} dibuat, {res.updated} diubah, "
          f"{res.skipped} dilewati, {len(res.errors)} error")
    for e in res.errors:
        print("  -", e)


if __name__ == "__main__":
    main()
