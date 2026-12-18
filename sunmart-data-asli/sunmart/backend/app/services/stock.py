"""SATU-SATUNYA jalur perubahan stok.

Aturan:
- Setiap fungsi publik = satu transaksi database (commit di akhir, rollback bila gagal).
- Baris produk dikunci dengan SELECT ... FOR UPDATE (urut id agar tidak deadlock)
  sebelum stok dibaca/diubah, sehingga aman dari balapan data.
- Setiap perubahan stok menulis tepat satu baris stock_movements (append-only).

Parameter `at` hanya dipakai seed/impor untuk data historis; API selalu memakai waktu sekarang.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import Conflict, DomainError, NotFound
from app.models import (
    Category,
    GoodsIssue,
    GoodsIssueItem,
    GoodsReceipt,
    GoodsReceiptItem,
    MovementType,
    Product,
    Sale,
    SaleItem,
    SaleStatus,
    StockAdjustment,
    StockMovement,
    StockOpname,
    StockOpnameItem,
    User,
)


@contextmanager
def _tx(db: Session) -> Iterator[None]:
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


def _now(at: datetime | None) -> datetime:
    return at or datetime.now(UTC)


def _lock(db: Session, ids: Iterable[int]) -> dict[int, Product]:
    wanted = sorted(set(ids))
    rows = db.scalars(
        select(Product)
        .where(Product.id.in_(wanted))
        .order_by(Product.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    found = {p.id: p for p in rows}
    missing = [i for i in wanted if i not in found]
    if missing:
        raise NotFound(f"Produk dengan id {', '.join(map(str, missing))} tidak ditemukan.")
    return found


def _move(
    db: Session,
    p: Product,
    kind: MovementType,
    qty: int,
    user: User,
    at: datetime,
    ref_type: str | None,
    ref_id: int | None,
    note: str | None = None,
) -> StockMovement:
    """Ubah stok produk yang SUDAH dikunci dan tulis riwayatnya."""
    p.current_stock += qty
    m = StockMovement(
        product_id=p.id, type=kind, quantity_change=qty, stock_after=p.current_stock,
        reference_type=ref_type, reference_id=ref_id, note=note, user_id=user.id, created_at=at,
    )
    db.add(m)
    return m


# ---------------------------------------------------------------- produk


def create_product(
    db: Session,
    user: User,
    *,
    name: str,
    category: str,
    price: Decimal,
    min_stock: int,
    initial_stock: int = 0,
    sku: str | None = None,
    barcode: str | None = None,
    at: datetime | None = None,
) -> Product:
    at = _now(at)
    check_barcode_free(db, barcode)
    ensure_category(db, category)
    sku = sku or barcode  # seperti data IPOS: kode produk = barcode bila tidak diisi
    with _tx(db):
        p = Product(
            sku=sku or f"TMP-{datetime.now(UTC).timestamp()}", barcode=barcode, name=name, category=category,
            price=price, min_stock=min_stock, current_stock=0, is_active=True,
        )
        db.add(p)
        try:
            db.flush()
        except IntegrityError as e:
            raise Conflict(f"SKU {sku} sudah dipakai produk lain.") from e
        if not sku:
            p.sku = f"SKU-NEW-{p.id:04d}"
        if initial_stock:
            _move(db, p, MovementType.INITIAL, initial_stock, user, at, "product", p.id, "Stok awal")
    return p


def ensure_category(db: Session, name: str) -> Category:
    """Kategori dari impor/seed dibuat otomatis bila belum ada di master."""
    c = db.scalar(select(Category).where(Category.name == name))
    if c is None:
        c = Category(name=name)
        db.add(c)
        db.flush()
    return c


def check_barcode_free(db: Session, barcode: str | None, except_id: int | None = None) -> None:
    """Satu barcode hanya untuk satu produk; pesan menyebut produk yang sudah memakainya."""
    if not barcode:
        return
    other = db.scalar(select(Product).where(Product.barcode == barcode))
    if other is not None and other.id != except_id:
        raise Conflict(f"Barcode {barcode} sudah dipakai produk {other.name}.")


# ---------------------------------------------------------------- penjualan


@dataclass(frozen=True)
class SaleLine:
    product_id: int
    qty: int


@dataclass
class SaleResult:
    sale: Sale
    replayed: bool


def _existing_sale(db: Session, key: str) -> Sale | None:
    return db.scalar(select(Sale).where(Sale.idempotency_key == key))


def _replay(sale: Sale) -> SaleResult:
    if sale.status == SaleStatus.FAILED:
        raise DomainError(sale.failure_reason or "Transaksi gagal.")
    return SaleResult(sale, replayed=True)


def create_sale(
    db: Session,
    cashier: User,
    idempotency_key: str,
    lines: list[SaleLine],
    at: datetime | None = None,
    payment_method: str = "TUNAI",
    amount_paid: Decimal | None = None,
) -> SaleResult:
    """Proses penjualan secara atomik dan idempoten.

    - Key sama -> hasil yang sama, stok tidak berkurang lagi (juga untuk request bersamaan:
      INSERT ke kolom unik menunggu transaksi lain selesai).
    - Gagal di tengah -> rollback penuh; hanya baris sale FAILED (tanpa item) yang dicatat.
    """
    at = _now(at)
    if not lines:
        raise DomainError("Keranjang kosong. Tambahkan minimal satu produk.")
    if payment_method not in ("TUNAI", "QRIS"):
        raise DomainError("Metode pembayaran harus TUNAI atau QRIS.")
    if (s := _existing_sale(db, idempotency_key)) is not None:
        db.rollback()
        return _replay(s)

    merged: dict[int, int] = {}
    for ln in lines:
        merged[ln.product_id] = merged.get(ln.product_id, 0) + ln.qty

    try:
        with _tx(db):
            sale = Sale(
                idempotency_key=idempotency_key, cashier_id=cashier.id, total=Decimal(0),
                status=SaleStatus.SUCCESS, created_at=at, payment_method=payment_method,
            )
            db.add(sale)
            db.flush()  # klaim key; request ganda yang bersamaan tertahan di sini
            products = _lock(db, merged)
            allow_negative = get_settings().allow_negative_stock
            total = Decimal(0)
            for pid, qty in merged.items():
                p = products[pid]
                if not p.is_active:
                    raise DomainError(f"Produk {p.name} sudah tidak aktif dan tidak bisa dijual.")
                if not allow_negative and p.current_stock < qty:
                    raise DomainError(
                        f"Stok {p.name} tidak cukup (tersisa {p.current_stock}, diminta {qty})."
                    )
                db.add(SaleItem(sale_id=sale.id, product_id=pid, qty=qty, unit_price=p.price))
                _move(db, p, MovementType.SALE, -qty, cashier, at, "sale", sale.id,
                      "Bayar QRIS" if payment_method == "QRIS" else "Bayar tunai")
                total += p.price * qty
            sale.total = total
            if payment_method == "QRIS":
                paid = total  # QRIS statis: kasir memastikan nominal yang masuk sama dengan total
            else:
                paid = total if amount_paid is None else Decimal(amount_paid).quantize(Decimal("0.01"))
                if paid < total:
                    raise DomainError(
                        f"Uang diterima Rp{paid:,.0f} kurang dari total Rp{total:,.0f}.".replace(",", ".")
                    )
            sale.amount_paid, sale.change_amount = paid, paid - total
        return SaleResult(sale, replayed=False)
    except IntegrityError:
        # Key yang sama baru saja disimpan oleh request lain.
        if (s := _existing_sale(db, idempotency_key)) is not None:
            db.rollback()
            return _replay(s)
        raise
    except DomainError as e:
        _record_failed(db, cashier, idempotency_key, e.message, at)
        raise


def _record_failed(db: Session, cashier: User, key: str, reason: str, at: datetime) -> None:
    try:
        with _tx(db):
            db.add(
                Sale(
                    idempotency_key=key, cashier_id=cashier.id, total=Decimal(0),
                    status=SaleStatus.FAILED, failure_reason=reason, created_at=at,
                )
            )
    except IntegrityError:
        pass  # key sudah tercatat oleh request lain


# ---------------------------------------------------------------- barang masuk


@dataclass(frozen=True)
class ReceiptLine:
    product_id: int
    qty: int
    supplier_note: str | None = None


def receive_goods(
    db: Session, user: User, lines: list[ReceiptLine], at: datetime | None = None
) -> GoodsReceipt:
    at = _now(at)
    if not lines:
        raise DomainError("Daftar barang masuk kosong.")
    if any(ln.qty <= 0 for ln in lines):
        raise DomainError("Jumlah barang masuk harus lebih dari 0.")
    with _tx(db):
        gr = GoodsReceipt(user_id=user.id, created_at=at)
        db.add(gr)
        db.flush()
        products = _lock(db, (ln.product_id for ln in lines))
        for ln in lines:
            p = products[ln.product_id]
            db.add(GoodsReceiptItem(
                receipt_id=gr.id, product_id=p.id, qty=ln.qty, supplier_note=ln.supplier_note
            ))
            _move(db, p, MovementType.GOODS_IN, ln.qty, user, at, "goods_receipt", gr.id,
                  ln.supplier_note)
    return gr


# ---------------------------------------------------------------- barang keluar

ISSUE_REASONS = ("Penjualan grosir", "Rusak/kedaluwarsa", "Retur ke supplier", "Pemakaian sendiri", "Lainnya")


@dataclass(frozen=True)
class IssueLine:
    product_id: int
    qty: int


def issue_goods(
    db: Session, user: User, reason: str, lines: list[IssueLine], note: str | None = None,
    at: datetime | None = None,
) -> GoodsIssue:
    """Barang keluar non-kasir. Ditolak bila melebihi stok sistem (cek dulu lewat opname)."""
    at = _now(at)
    reason = (reason or "").strip()
    if reason not in ISSUE_REASONS:
        raise DomainError(f"Alasan barang keluar harus salah satu dari: {', '.join(ISSUE_REASONS)}.")
    if reason == "Lainnya" and not (note or "").strip():
        raise DomainError("Untuk alasan Lainnya, keterangan wajib diisi.")
    if not lines:
        raise DomainError("Daftar barang keluar kosong.")
    if any(ln.qty <= 0 for ln in lines):
        raise DomainError("Jumlah barang keluar harus lebih dari 0.")
    with _tx(db):
        products = _lock(db, (ln.product_id for ln in lines))
        need: dict[int, int] = {}
        for ln in lines:
            need[ln.product_id] = need.get(ln.product_id, 0) + ln.qty
        for pid, qty in need.items():
            p = products[pid]
            if not p.is_active:
                raise Conflict(f"Produk {p.name} sudah nonaktif.")
            if qty > p.current_stock:
                raise Conflict(
                    f"Stok {p.name} di sistem hanya {p.current_stock}, tidak cukup untuk keluar {qty}. "
                    "Lakukan stock opname bila stok fisik berbeda."
                )
        gi = GoodsIssue(user_id=user.id, reason=reason, note=(note or "").strip() or None, created_at=at)
        db.add(gi)
        db.flush()
        text = reason + (f" - {gi.note}" if gi.note else "")
        for ln in lines:
            db.add(GoodsIssueItem(issue_id=gi.id, product_id=ln.product_id, qty=ln.qty))
            _move(db, products[ln.product_id], MovementType.GOODS_OUT, -ln.qty, user, at,
                  "goods_issue", gi.id, text)
    return gi


# ---------------------------------------------------------------- stock opname


@dataclass(frozen=True)
class OpnameLine:
    product_id: int
    physical_qty: int


def create_opname(
    db: Session, user: User, lines: list[OpnameLine], at: datetime | None = None
) -> StockOpname:
    """Catat hitung fisik. Stok sistem TIDAK berubah sampai ada penyesuaian."""
    at = _now(at)
    if not lines:
        raise DomainError("Isi minimal satu stok fisik.")
    if len({ln.product_id for ln in lines}) != len(lines):
        raise DomainError("Satu produk hanya boleh muncul sekali dalam satu opname.")
    if any(ln.physical_qty < 0 for ln in lines):
        raise DomainError("Stok fisik tidak boleh negatif.")
    with _tx(db):
        op = StockOpname(user_id=user.id, created_at=at)
        db.add(op)
        db.flush()
        products = _lock(db, (ln.product_id for ln in lines))
        for ln in lines:
            p = products[ln.product_id]
            diff = ln.physical_qty - p.current_stock
            db.add(StockOpnameItem(
                opname_id=op.id, product_id=p.id, system_qty=p.current_stock,
                physical_qty=ln.physical_qty, difference=diff,
            ))
            p.last_opname_at = at
            p.unresolved_diff = diff if diff != 0 else None
    return op


# ---------------------------------------------------------------- penyesuaian


def adjust_stock(
    db: Session,
    user: User,
    product_id: int,
    reason: str,
    opname_item_id: int | None = None,
    at: datetime | None = None,
) -> StockAdjustment:
    """Selesaikan selisih opname terakhir: stok disamakan dengan stok fisik.

    Bila ada transaksi setelah opname, stok baru = stok sekarang + selisih opname
    (= stok fisik saat dihitung, dikoreksi pergerakan sesudahnya). Tanpa transaksi
    sesudah opname hasilnya persis sama dengan stok fisik.
    """
    at = _now(at)
    reason = (reason or "").strip()
    if not reason:
        raise DomainError("Alasan penyesuaian wajib diisi.")
    with _tx(db):
        p = _lock(db, [product_id])[product_id]
        if p.unresolved_diff is None:
            raise Conflict(f"Tidak ada selisih opname yang perlu disesuaikan untuk {p.name}.")
        latest = db.scalar(
            select(StockOpnameItem)
            .join(StockOpname)
            .where(StockOpnameItem.product_id == p.id)
            .order_by(StockOpname.created_at.desc(), StockOpnameItem.id.desc())
            .limit(1)
        )
        if latest is None:  # tidak seharusnya terjadi
            raise Conflict("Data opname untuk produk ini tidak ditemukan.")
        if opname_item_id is not None and opname_item_id != latest.id:
            raise Conflict("Hanya hasil opname terakhir yang bisa disesuaikan.")
        diff = latest.difference
        adj = StockAdjustment(
            product_id=p.id, opname_item_id=latest.id, difference=diff, reason=reason,
            user_id=user.id, created_at=at,
        )
        db.add(adj)
        db.flush()
        _move(db, p, MovementType.ADJUSTMENT, diff, user, at, "stock_adjustment", adj.id, reason)
        p.unresolved_diff = None
    return adj


def set_stock_from_import(
    db: Session, user: User, product_id: int, qty: int, source: str, at: datetime | None = None
) -> int:
    """Samakan stok dengan angka dari file impor. Tercatat sebagai INITIAL (produk belum
    punya riwayat) atau ADJUSTMENT dengan alasan impor. Mengembalikan selisih."""
    at = _now(at)
    with _tx(db):
        p = _lock(db, [product_id])[product_id]
        diff = qty - p.current_stock
        if diff == 0:
            return 0
        has_history = db.scalar(
            select(StockMovement.id).where(StockMovement.product_id == p.id).limit(1)
        )
        if has_history is None:
            _move(db, p, MovementType.INITIAL, diff, user, at, "import", None, source)
        else:
            reason = f"Impor stok dari {source}"
            adj = StockAdjustment(product_id=p.id, difference=diff, reason=reason,
                                  user_id=user.id, created_at=at)
            db.add(adj)
            db.flush()
            _move(db, p, MovementType.ADJUSTMENT, diff, user, at, "stock_adjustment", adj.id,
                  reason)
    return diff
