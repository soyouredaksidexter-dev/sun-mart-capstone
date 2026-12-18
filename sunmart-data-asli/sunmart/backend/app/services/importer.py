"""Impor CSV dari file ekspor IPOS (tanpa koneksi langsung ke database IPOS).

Tiga jenis file, disarankan diimpor berurutan:
1. products : sku, nama, kategori, harga, stok_min[, stok_awal]   -> buat/ubah produk (by SKU)
2. sales    : tanggal, sku, qty[, harga_satuan][, no_faktur]       -> riwayat penjualan HISTORIS
             untuk forecasting. TIDAK mengubah stok (stok saat ini diambil dari file stok).
             Idempoten: impor ulang file yang sama tidak menggandakan data.
3. stock    : sku, stok                                            -> samakan stok dengan IPOS,
             tercatat di riwayat (INITIAL atau ADJUSTMENT beralasan "Impor stok dari ...").

Pemisah kolom koma atau titik koma; nama kolom boleh Indonesia atau Inggris.
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import UTC, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.models import Product, Sale, SaleItem, SaleStatus, User
from app.schemas import ImportResult
from app.services import stock as svc

WIB = ZoneInfo("Asia/Jakarta")
Kind = Literal["products", "stock", "sales"]

ALIASES = {
    "sku": ("sku", "kode", "kode_barang", "kode barang"),
    "name": ("name", "nama", "nama_barang", "nama barang"),
    "category": ("category", "kategori", "jenis"),
    "price": ("price", "harga", "harga_jual", "harga jual"),
    "min_stock": ("min_stock", "stok_min", "stok minimum", "stok_minimum", "minimum"),
    "initial_stock": ("initial_stock", "stok_awal", "stok awal"),
    "qty": ("qty", "jumlah", "stok", "stock", "kuantitas"),
    "date": ("date", "tanggal", "tgl"),
    "unit_price": ("unit_price", "harga_satuan", "harga satuan"),
    "receipt_no": ("receipt_no", "no_faktur", "no faktur", "nota", "no_nota"),
}
REQUIRED: dict[Kind, tuple[str, ...]] = {
    "products": ("sku", "name", "category", "price", "min_stock"),
    "stock": ("sku", "qty"),
    "sales": ("date", "sku", "qty"),
}


def _rows(content: str) -> list[dict[str, str]]:
    content = content.lstrip("﻿")
    first = content.splitlines()[0] if content.strip() else ""
    delim = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(content), delimiter=delim)
    lookup = {a: k for k, al in ALIASES.items() for a in al}
    out = []
    for raw in reader:
        row = {}
        for h, v in raw.items():
            if h is None:
                continue
            key = lookup.get(h.strip().lower())
            if key:
                row[key] = (v or "").strip()
        out.append(row)
    return out


def _number(s: str) -> Decimal:
    s = re.sub(r"(?i)rp|\s", "", s)
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    elif "," in s:
        s = s.replace(",", ".")
    return Decimal(s)


def _int(s: str) -> int:
    d = _number(s)
    if d != d.to_integral_value():
        raise InvalidOperation
    return int(d)


def _date(s: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M",
                "%d/%m/%Y", "%d-%m-%Y"):
        try:
            d = datetime.strptime(s, fmt)
            if fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                d = datetime.combine(d.date(), time(12, 0))
            return d.replace(tzinfo=WIB).astimezone(UTC)
        except ValueError:
            continue
    raise ValueError


def run_import(db: Session, user: User, kind: Kind, content: str, source: str) -> ImportResult:
    rows = _rows(content)
    if not rows:
        raise DomainError("File CSV kosong atau tidak memiliki baris data.")
    missing = [c for c in REQUIRED[kind] if c not in rows[0]]
    if missing:
        raise DomainError(f"Kolom wajib tidak ditemukan: {', '.join(missing)}.")
    res = ImportResult(kind=kind, rows=len(rows))
    by_sku = {p.sku: p for p in db.scalars(select(Product))}
    {"products": _products, "stock": _stock, "sales": _sales}[kind](db, user, rows, by_sku, res, source)
    return res


def _products(db, user, rows, by_sku, res: ImportResult, source: str) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            price, mn = _number(r["price"]), _int(r["min_stock"])
            init = _int(r["initial_stock"]) if r.get("initial_stock") else 0
            if price <= 0 or mn < 0 or init < 0 or not r["name"] or not r["sku"]:
                raise ValueError
        except (InvalidOperation, ValueError, KeyError):
            res.errors.append(f"Baris {n}: data produk tidak valid.")
            continue
        p = by_sku.get(r["sku"])
        if p is None:
            p = svc.create_product(db, user, sku=r["sku"], name=r["name"], category=r["category"],
                                   price=price, min_stock=mn, initial_stock=init)
            by_sku[p.sku] = p
            res.created += 1
        else:
            svc.ensure_category(db, r["category"])
            p.name, p.category, p.price, p.min_stock = r["name"], r["category"], price, mn
            db.commit()
            res.updated += 1


def _stock(db, user, rows, by_sku, res: ImportResult, source: str) -> None:
    for n, r in enumerate(rows, start=2):
        p = by_sku.get(r.get("sku", ""))
        if p is None:
            res.errors.append(f"Baris {n}: SKU {r.get('sku')} tidak dikenal.")
            continue
        try:
            qty = _int(r["qty"])
        except (InvalidOperation, ValueError):
            res.errors.append(f"Baris {n}: stok harus bilangan bulat.")
            continue
        if svc.set_stock_from_import(db, user, p.id, qty, source):
            res.updated += 1
        else:
            res.skipped += 1


def _sales(db, user, rows, by_sku, res: ImportResult, source: str) -> None:
    groups: dict[str, list[tuple[datetime, Product, int, Decimal]]] = defaultdict(list)
    for n, r in enumerate(rows, start=2):
        p = by_sku.get(r.get("sku", ""))
        if p is None:
            res.errors.append(f"Baris {n}: SKU {r.get('sku')} tidak dikenal.")
            continue
        try:
            at, qty = _date(r["date"]), _int(r["qty"])
            price = _number(r["unit_price"]) if r.get("unit_price") else p.price
            if qty <= 0 or price <= 0:
                raise ValueError
        except (InvalidOperation, ValueError):
            res.errors.append(f"Baris {n}: tanggal, jumlah, atau harga tidak valid.")
            continue
        key = f"ipos:{r['receipt_no']}" if r.get("receipt_no") else f"ipos:{r['date']}:{p.sku}:{n}"
        groups[key].append((at, p, qty, price))

    existing = set(db.scalars(select(Sale.idempotency_key).where(Sale.idempotency_key.in_(groups))))
    for key, lines in groups.items():
        if key in existing:
            res.skipped += 1
            continue
        sale = Sale(
            idempotency_key=key, cashier_id=user.id, status=SaleStatus.SUCCESS, created_at=lines[0][0],
            total=sum((pr * q for _, _, q, pr in lines), Decimal(0)),
        )
        db.add(sale)
        db.flush()
        for _, p, q, pr in lines:
            db.add(SaleItem(sale_id=sale.id, product_id=p.id, qty=q, unit_price=pr))
        res.created += 1
    db.commit()
