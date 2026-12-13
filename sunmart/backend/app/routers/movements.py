from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, select

from app.deps import DB, HistoryViewer
from app.errors import DomainError
from app.models import MovementType, Product, StockMovement, User
from app.schemas import MovementOut, Page
from app.services.views import wib_range

router = APIRouter(tags=["riwayat"])


def movements_query(
    product_id: int | None, type_: MovementType | None, d_from: date | None, d_to: date | None
) -> Select[tuple[StockMovement, Product, User]]:
    """Query riwayat yang sama dipakai tabel di aplikasi dan CSV transkrip (Fase 3)."""
    if d_from and d_to and d_from > d_to:
        raise DomainError("Tanggal awal tidak boleh setelah tanggal akhir.")
    stmt = (
        select(StockMovement, Product, User)
        .join(Product, Product.id == StockMovement.product_id)
        .join(User, User.id == StockMovement.user_id)
    )
    if product_id is not None:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if type_ is not None:
        stmt = stmt.where(StockMovement.type == type_)
    start, end = wib_range(d_from, d_to)
    if start:
        stmt = stmt.where(StockMovement.created_at >= start)
    if end:
        stmt = stmt.where(StockMovement.created_at < end)
    return stmt.order_by(StockMovement.created_at.desc(), StockMovement.id.desc())


def movement_out(m: StockMovement, p: Product, u: User) -> MovementOut:
    return MovementOut(
        id=m.id, created_at=m.created_at, type=m.type, product_id=p.id, sku=p.sku,
        product_name=p.name, quantity_change=m.quantity_change, stock_after=m.stock_after,
        user=u.name, note=m.note, reference_type=m.reference_type, reference_id=m.reference_id,
    )


@router.get("/movements", response_model=Page[MovementOut], summary="Riwayat pergerakan stok")
def list_movements(
    db: DB,
    _: HistoryViewer,
    product_id: int | None = None,
    type: Annotated[MovementType | None, Query(description="SALE, GOODS_IN, ADJUSTMENT, INITIAL")] = None,
    date_from: Annotated[date | None, Query(alias="from", description="YYYY-MM-DD (WIB)")] = None,
    date_to: Annotated[date | None, Query(alias="to", description="YYYY-MM-DD (WIB), inklusif")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> Page[MovementOut]:
    stmt = movements_query(product_id, type, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.execute(stmt.offset((page - 1) * size).limit(size)).all()
    return Page(items=[movement_out(*r) for r in rows], total=total, page=page, size=size)
