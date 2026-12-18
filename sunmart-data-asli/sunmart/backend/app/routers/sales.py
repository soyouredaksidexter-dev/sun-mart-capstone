from typing import Annotated

from fastapi import APIRouter, Header, Response

from app.deps import DB, Cashier
from app.errors import DomainError
from app.models import Sale
from app.schemas import SaleIn, SaleOut
from app.services import stock as svc
from app.services.views import sale_out

router = APIRouter(tags=["penjualan"])


@router.post(
    "/sales",
    response_model=SaleOut,
    status_code=201,
    summary="Proses penjualan (wajib header Idempotency-Key)",
    responses={200: {"description": "Request ulang dengan key yang sama: hasil sebelumnya"}},
)
def create_sale(
    body: SaleIn,
    db: DB,
    user: Cashier,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)] = None,
) -> SaleOut:
    if not idempotency_key or not idempotency_key.strip():
        raise DomainError("Header Idempotency-Key wajib diisi untuk mencegah transaksi ganda.", 400)
    res = svc.create_sale(
        db, user, idempotency_key.strip(), [svc.SaleLine(i.product_id, i.qty) for i in body.items],
        payment_method=body.payment_method, amount_paid=body.amount_paid,
    )
    if res.replayed:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    sale = db.get(Sale, res.sale.id)
    assert sale is not None
    return sale_out(db, sale)
