from typing import Literal

from fastapi import APIRouter, UploadFile

from app.deps import DB, StockManager
from app.errors import DomainError
from app.schemas import ImportResult
from app.services.importer import run_import

router = APIRouter(tags=["impor"])

MAX_BYTES = 5 * 1024 * 1024


@router.post(
    "/imports/{kind}",
    response_model=ImportResult,
    summary="Impor CSV ekspor IPOS (products, sales, stock)",
)
async def import_csv(
    kind: Literal["products", "stock", "sales"], file: UploadFile, db: DB, user: StockManager
) -> ImportResult:
    raw = await file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise DomainError("Ukuran file maksimal 5 MB.", 413)
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("latin-1")
    return run_import(db, user, kind, content, f"IPOS ({file.filename or 'file CSV'})")
