"""Produk, stok terkini, barang masuk, stock opname, dan penyesuaian."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, or_, select

from app.deps import DB, StockManager, StockViewer
from app.errors import Conflict, NotFound
from app.models import GoodsIssue, GoodsReceipt, Product, StockOpname
from app.routers.categories import require_category
from app.schemas import (
    AdjustmentIn,
    AdjustmentOut,
    IssueIn,
    IssueOut,
    OpnameIn,
    OpnameOut,
    Page,
    ProductIn,
    ProductOut,
    ProductPatch,
    ReceiptIn,
    ReceiptOut,
    StockOut,
    StockStatus,
)
from app.services import stock as svc
from app.services.views import issue_out, opname_out, receipt_out, stock_out

router = APIRouter(tags=["inventaris"])

PageNo = Annotated[int, Query(ge=1, description="Halaman (mulai 1)")]
Size = Annotated[int, Query(ge=1, le=500, description="Jumlah per halaman")]


def _search(stmt: Select[tuple[Product]], q: str | None, category: str | None) -> Select[tuple[Product]]:
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.sku.ilike(like), Product.barcode.ilike(like)))
    if category:
        stmt = stmt.where(Product.category == category)
    return stmt


# ---------------------------------------------------------------- produk (pengelola stok)


@router.get("/products", response_model=Page[ProductOut], summary="Daftar produk")
def list_products(
    db: DB, _: StockManager, q: str | None = None, category: str | None = None,
    include_inactive: bool = False,
    active: Annotated[Literal["aktif", "nonaktif", "semua"] | None, Query(
        description="Filter status produk; default aktif")] = None,
    page: PageNo = 1, size: Size = 50,
) -> Page[ProductOut]:
    stmt = _search(select(Product), q, category)
    mode = active or ("semua" if include_inactive else "aktif")
    if mode == "aktif":
        stmt = stmt.where(Product.is_active.is_(True))
    elif mode == "nonaktif":
        stmt = stmt.where(Product.is_active.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Product.name).offset((page - 1) * size).limit(size)).all()
    return Page(items=[ProductOut.model_validate(p) for p in rows], total=total, page=page, size=size)


@router.post("/products", response_model=ProductOut, status_code=201, summary="Tambah produk")
def create_product(body: ProductIn, db: DB, user: StockManager) -> ProductOut:
    require_category(db, body.category)
    p = svc.create_product(
        db, user, sku=body.sku, barcode=body.barcode, name=body.name, category=body.category, price=body.price,
        min_stock=body.min_stock, initial_stock=body.initial_stock,
    )
    return ProductOut.model_validate(p)


@router.get("/products/{product_id}", response_model=ProductOut, summary="Detail produk")
def get_product(product_id: int, db: DB, _: StockManager) -> ProductOut:
    p = db.get(Product, product_id)
    if p is None:
        raise NotFound("Produk tidak ditemukan.")
    return ProductOut.model_validate(p)


@router.delete("/products/{product_id}", response_model=ProductOut, summary="Hapus (nonaktifkan) produk")
def delete_product(product_id: int, db: DB, _: StockManager) -> ProductOut:
    """Produk tidak dihapus permanen karena riwayat stoknya wajib tetap ada (append-only).
    Produk nonaktif hilang dari kasir & daftar stok; bisa diaktifkan lagi lewat PATCH is_active=true."""
    p = db.get(Product, product_id)
    if p is None:
        raise NotFound("Produk tidak ditemukan.")
    p.is_active = False
    db.commit()
    return ProductOut.model_validate(p)


@router.patch("/products/{product_id}", response_model=ProductOut, summary="Ubah data produk")
def update_product(product_id: int, body: ProductPatch, db: DB, _: StockManager) -> ProductOut:
    p = db.get(Product, product_id)
    if p is None:
        raise NotFound("Produk tidak ditemukan.")
    data = body.model_dump(exclude_unset=True)
    if data.get("barcode"):
        svc.check_barcode_free(db, data["barcode"], except_id=p.id)
    if data.get("category"):
        require_category(db, data["category"])
    for k, v in data.items():
        if v is None:
            raise Conflict(f"Kolom {k} tidak boleh dikosongkan.")
        setattr(p, k, v)
    db.commit()
    return ProductOut.model_validate(p)


# ---------------------------------------------------------------- stok terkini (semua peran)


@router.get("/stock", response_model=Page[StockOut], summary="Stok terkini + status")
def current_stock(
    db: DB, _: StockViewer, q: str | None = None, category: str | None = None,
    status: StockStatus | None = None, unresolved: bool = False, page: PageNo = 1, size: Size = 200,
) -> Page[StockOut]:
    stmt = _search(select(Product).where(Product.is_active.is_(True)), q, category)
    if unresolved:  # hanya produk dengan selisih opname yang belum disesuaikan
        stmt = stmt.where(Product.unresolved_diff.is_not(None))
    if status == "minus":
        stmt = stmt.where(Product.current_stock < 0)
    elif status == "menipis":
        stmt = stmt.where(Product.current_stock >= 0, Product.current_stock <= Product.min_stock)
    elif status == "aman":
        stmt = stmt.where(Product.current_stock > Product.min_stock)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Product.name).offset((page - 1) * size).limit(size)).all()
    return Page(items=[stock_out(p) for p in rows], total=total, page=page, size=size)


@router.get("/stock/barcode/{code}", response_model=StockOut, summary="Cari produk lewat scan barcode")
def by_barcode(code: str, db: DB, _: StockViewer) -> StockOut:
    """Dipakai kasir & form produk: hasil scan dicocokkan persis ke barcode, lalu ke kode produk."""
    code = code.strip()
    p = db.scalar(select(Product).where(Product.barcode == code)) or db.scalar(
        select(Product).where(Product.sku == code)
    )
    if p is None:
        raise NotFound(f"Barcode {code} belum terdaftar.")
    return stock_out(p)


@router.get("/categories", response_model=list[str], summary="Daftar kategori produk aktif")
def categories(db: DB, _: StockViewer) -> list[str]:
    return list(db.scalars(
        select(Product.category).where(Product.is_active.is_(True)).distinct().order_by(Product.category)
    ))


# ---------------------------------------------------------------- barang keluar


@router.get("/goods-issues/reasons", response_model=list[str], summary="Pilihan alasan barang keluar")
def issue_reasons(_: StockManager) -> list[str]:
    return list(svc.ISSUE_REASONS)


@router.post("/goods-issues", response_model=IssueOut, status_code=201, summary="Catat barang keluar")
def goods_issue(body: IssueIn, db: DB, user: StockManager) -> IssueOut:
    """Barang keluar selain penjualan kasir (grosir, rusak, retur supplier, dll). Stok berkurang."""
    gi = svc.issue_goods(db, user, body.reason, [svc.IssueLine(i.product_id, i.qty) for i in body.items],
                         body.note)
    gi = db.get(GoodsIssue, gi.id)
    assert gi is not None
    return issue_out(db, gi)


# ---------------------------------------------------------------- barang masuk


@router.post("/goods-receipts", response_model=ReceiptOut, status_code=201, summary="Catat barang masuk")
def goods_receipt(body: ReceiptIn, db: DB, user: StockManager) -> ReceiptOut:
    gr = svc.receive_goods(
        db, user, [svc.ReceiptLine(i.product_id, i.qty, i.supplier_note) for i in body.items]
    )
    gr = db.get(GoodsReceipt, gr.id)
    assert gr is not None
    return receipt_out(db, gr)


# ---------------------------------------------------------------- opname & penyesuaian


@router.post("/opnames", response_model=OpnameOut, status_code=201, summary="Simpan hasil stock opname")
def create_opname(body: OpnameIn, db: DB, user: StockManager) -> OpnameOut:
    op = svc.create_opname(db, user, [svc.OpnameLine(i.product_id, i.physical_qty) for i in body.items])
    op = db.get(StockOpname, op.id)
    assert op is not None
    return opname_out(db, op)


@router.get("/opnames/{opname_id}", response_model=OpnameOut, summary="Detail stock opname")
def get_opname(opname_id: int, db: DB, _: StockManager) -> OpnameOut:
    op = db.get(StockOpname, opname_id)
    if op is None:
        raise NotFound("Data opname tidak ditemukan.")
    return opname_out(db, op)


@router.post("/adjustments", response_model=AdjustmentOut, status_code=201, summary="Sesuaikan stok setelah opname")
def adjust(body: AdjustmentIn, db: DB, user: StockManager) -> AdjustmentOut:
    adj = svc.adjust_stock(db, user, body.product_id, body.reason, body.opname_item_id)
    p = db.get(Product, adj.product_id)
    assert p is not None
    return AdjustmentOut(
        id=adj.id, product_id=adj.product_id, difference=adj.difference, reason=adj.reason,
        stock_after=p.current_stock, created_at=adj.created_at,
    )
