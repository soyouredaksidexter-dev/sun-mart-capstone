"""Konversi model -> respons API dan aturan tampilan status stok (dipakai ulang di Fase 3)."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    GoodsIssue,
    GoodsReceipt,
    Product,
    Sale,
    StockMovement,
    StockOpname,
    User,
)
from app.schemas import (
    IssueItemOut,
    IssueOut,
    OpnameItemOut,
    OpnameOut,
    ReceiptItemOut,
    ReceiptOut,
    SaleItemOut,
    SaleOut,
    StockOut,
    StockStatus,
)

WIB = ZoneInfo("Asia/Jakarta")


def stock_status(p: Product) -> StockStatus:
    if p.current_stock < 0:
        return "minus"
    if p.current_stock <= p.min_stock:
        return "menipis"
    return "aman"


def needs_verification(p: Product) -> bool:
    """Flag "Stok perlu diverifikasi": minus, ada selisih opname, atau belum pernah opname."""
    return p.current_stock < 0 or p.unresolved_diff is not None or p.last_opname_at is None


def stock_out(p: Product) -> StockOut:
    base = StockOut.model_validate(
        {**{c: getattr(p, c) for c in StockOut.model_fields if hasattr(p, c)},
         "status": stock_status(p), "needs_verification": needs_verification(p)}
    )
    return base


def wib_range(d_from: date | None, d_to: date | None) -> tuple[datetime | None, datetime | None]:
    """Tanggal (WIB, inklusif) -> rentang UTC [awal, akhir)."""
    start = datetime.combine(d_from, time.min, WIB).astimezone(UTC) if d_from else None
    end = (
        datetime.combine(d_to + timedelta(days=1), time.min, WIB).astimezone(UTC) if d_to else None
    )
    return start, end


def _stock_after(db: Session, ref_type: str, ref_id: int) -> dict[int, int]:
    rows = db.execute(
        select(StockMovement.product_id, StockMovement.stock_after).where(
            StockMovement.reference_type == ref_type, StockMovement.reference_id == ref_id
        )
    ).all()
    return {pid: after for pid, after in rows}


def sale_out(db: Session, sale: Sale) -> SaleOut:
    after = _stock_after(db, "sale", sale.id)
    items: list[SaleItemOut] = []
    warnings: list[str] = []
    for it in sale.items:
        p = db.get(Product, it.product_id)
        assert p is not None
        sa = after.get(p.id, p.current_stock)
        items.append(SaleItemOut(
            product_id=p.id, sku=p.sku, name=p.name, qty=it.qty, unit_price=it.unit_price,
            subtotal=it.unit_price * it.qty, stock_after=sa,
        ))
        if sa < 0:
            warnings.append(f"Stok {p.name} menjadi minus ({sa}). Periksa lewat stock opname.")
    cashier = db.get(User, sale.cashier_id)
    return SaleOut(
        id=sale.id, idempotency_key=sale.idempotency_key, status=sale.status, total=sale.total,
        payment_method=sale.payment_method or "TUNAI", amount_paid=sale.amount_paid,
        change_amount=sale.change_amount, created_at=sale.created_at, cashier=cashier.name if cashier else "-", items=items,
        warnings=warnings,
    )


def receipt_out(db: Session, gr: GoodsReceipt) -> ReceiptOut:
    after = _stock_after(db, "goods_receipt", gr.id)
    user = db.get(User, gr.user_id)
    items = []
    for it in gr.items:
        p = db.get(Product, it.product_id)
        assert p is not None
        items.append(ReceiptItemOut(
            product_id=p.id, name=p.name, qty=it.qty, supplier_note=it.supplier_note,
            stock_after=after.get(p.id, p.current_stock),
        ))
    return ReceiptOut(id=gr.id, created_at=gr.created_at, user=user.name if user else "-",
                      items=items)


def issue_out(db: Session, gi: GoodsIssue) -> IssueOut:
    after = _stock_after(db, "goods_issue", gi.id)
    user = db.get(User, gi.user_id)
    items = []
    for it in gi.items:
        p = db.get(Product, it.product_id)
        assert p is not None
        items.append(IssueItemOut(product_id=p.id, name=p.name, qty=it.qty,
                                  stock_after=after.get(p.id, p.current_stock)))
    return IssueOut(id=gi.id, created_at=gi.created_at, user=user.name if user else "-",
                    reason=gi.reason, note=gi.note, items=items)


def opname_out(db: Session, op: StockOpname) -> OpnameOut:
    user = db.get(User, op.user_id)
    items = []
    for it in op.items:
        p = db.get(Product, it.product_id)
        assert p is not None
        status = "sesuai" if it.difference == 0 else "surplus" if it.difference > 0 else "minus"
        items.append(OpnameItemOut(
            id=it.id, product_id=p.id, sku=p.sku, name=p.name, system_qty=it.system_qty,
            physical_qty=it.physical_qty, difference=it.difference, status=status,
        ))
    return OpnameOut(id=op.id, created_at=op.created_at, user=user.name if user else "-",
                     items=items)
