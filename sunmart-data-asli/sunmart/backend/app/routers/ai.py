"""Rekomendasi restock dari model AI tim AE (satu-satunya sumber rekomendasi di website).

- POST /restock/ai/sync     salin forecast mingguan AE + hitung restock, per halaman (dipanggil berulang).
- GET  /restock/ai          daftar hasil (urut prioritas, filter status, cari, halaman).
- POST /restock/ai/refresh  hitung ulang produk yang stoknya berubah sejak dihitung.
- GET  /restock/ai/status   status sinkron terakhir.
"""

from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select

from app.deps import DB, HistoryViewer
from app.models import AIRestock, Product
from app.routers.ml import _today_wib
from app.services import ai_restock as svc
from app.services.restock import _reasons
from app.services.views import needs_verification

router = APIRouter(tags=["AI (model tim AE)"])

AIStatus = Literal["Kritis", "Segera restock", "Cek manual", "Aman", "Belum dihitung"]


class SyncStatus(BaseModel):
    origin_date: date | None
    model_version: str | None
    total: int
    done: int
    started_at: datetime | None
    finished_at: datetime | None
    warning: str | None
    is_forecast_outdated: bool
    params_used: dict[str, Any] | None


class SyncIn(BaseModel):
    offset: int = Field(0, ge=0)
    limit: int = Field(500, ge=1, le=1000)
    origin_date: date | None = None


class SyncOut(SyncStatus):
    next_offset: int | None
    timings: dict[str, float] = Field(
        default_factory=dict, description="Lama tiap bagian tahap ini (detik): forecast, restock, simpan")


class ForecastIn(BaseModel):
    as_of_date: date | None = Field(
        None, description="Data penjualan dipakai sampai tanggal ini. Kosong = kemarin (WIB), "
                          "karena transaksi hari ini belum lengkap.")


class ForecastOut(BaseModel):
    as_of_date: date
    seconds: float
    result: dict[str, Any]


class RefreshIn(BaseModel):
    product_ids: Annotated[list[int], Field(min_length=1, max_length=200)]


class AIItem(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    current_stock: int
    min_stock: int
    stock_used: int | None
    stock_changed: bool
    needs_verification: bool
    verification_reasons: list[str]
    status: AIStatus
    tier: str | None
    demand_class: str | None
    forecast_status: str | None
    forecast_7d: float | None
    daily_rate: float | None
    days_left: float | None
    suggested_order: int | None
    summary: str
    flags: list[str]
    calculated_at: datetime | None


class AIPage(BaseModel):
    items: list[AIItem]
    total: int
    page: int
    size: int
    counts: dict[str, int]
    sync: SyncStatus


def _status(db: DB) -> SyncStatus:
    s = svc.state(db)
    return SyncStatus(origin_date=s.origin_date, model_version=s.model_version, total=s.total, done=s.done,
                      started_at=s.started_at, finished_at=s.finished_at, warning=s.warning,
                      is_forecast_outdated=s.is_forecast_outdated, params_used=s.params_used)


@router.get("/restock/ai/status", response_model=SyncStatus, summary="Status sinkron forecast AI")
def ai_status(db: DB, _: HistoryViewer) -> SyncStatus:
    return _status(db)


@router.post("/restock/ai/sync", response_model=SyncOut, summary="Salin forecast AE + hitung restock (1 halaman)")
def ai_sync(body: SyncIn, db: DB, _: HistoryViewer) -> SyncOut:
    timings: dict[str, float] = {}
    s = svc.sync_page(db, body.offset, body.limit, body.origin_date, timings)
    nxt = body.offset + body.limit  # frontend boleh memperkecil limit di tengah jalan
    st = _status(db)
    return SyncOut(**st.model_dump(), next_offset=None if s.finished_at else nxt,
                   timings={k: round(v, 2) for k, v in timings.items()})


@router.post("/restock/ai/forecast", response_model=ForecastOut,
             summary="Minta AE menghitung forecast terbaru (POST /forecast/sync)")
def ai_forecast(body: ForecastIn, _: HistoryViewer) -> ForecastOut:
    """Langkah pertama tombol "Perbarui dari AI": AE mengambil data penjualan terbaru dari
    /api/ml/* lalu menghitung forecast. Setelah itu website menjalankan /restock/ai/sync."""
    # Usulan tim AE: pakai data sampai kemarin, karena transaksi hari ini masih berjalan.
    as_of = body.as_of_date or (_today_wib() - timedelta(days=1))
    result, took = svc.run_forecast(as_of)
    return ForecastOut(as_of_date=as_of, seconds=round(took, 1), result=result)


@router.post("/restock/ai/refresh", summary="Hitung ulang produk yang stoknya berubah")
def ai_refresh(body: RefreshIn, db: DB, _: HistoryViewer) -> dict[str, int]:
    return {"updated": svc.refresh(db, body.product_ids)}


def ai_query(status: AIStatus | None = None, q: str | None = None):
    st = func.coalesce(AIRestock.status, "Belum dihitung")
    order = case(
        (st == "Kritis", 0), (st == "Segera restock", 1), (st == "Cek manual", 2), (st == "Aman", 3), else_=4,
    )
    stmt = select(Product, AIRestock).outerjoin(AIRestock, AIRestock.product_id == Product.id).where(
        Product.is_active.is_(True))
    if status:
        stmt = stmt.where(st == status)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.sku.ilike(like), Product.barcode.ilike(like)))
    return stmt, st, order


def item_out(p: Product, r: AIRestock | None) -> AIItem:
    return AIItem(
        product_id=p.id, sku=p.sku, name=p.name, category=p.category, current_stock=p.current_stock,
        min_stock=p.min_stock, stock_used=r.stock_used if r else None,
        stock_changed=bool(r and r.stock_used != p.current_stock),
        needs_verification=needs_verification(p), verification_reasons=_reasons(p),
        status=r.status if r else "Belum dihitung",  # type: ignore[arg-type]
        tier=r.tier if r else None, demand_class=r.demand_class if r else None,
        forecast_status=r.forecast_status if r else None, forecast_7d=r.forecast_7d if r else None,
        daily_rate=r.daily_rate if r else None, days_left=r.days_left if r else None,
        suggested_order=r.suggested_order if r else None, summary=r.summary if r else "",
        flags=list(r.flags) if r else [], calculated_at=r.calculated_at if r else None,
    )


def ai_counts(db: DB) -> dict[str, int]:
    st = func.coalesce(AIRestock.status, "Belum dihitung")
    rows = db.execute(select(st, func.count()).select_from(Product).outerjoin(
        AIRestock, AIRestock.product_id == Product.id).where(Product.is_active.is_(True)).group_by(st)).all()
    out = dict.fromkeys(("Kritis", "Segera restock", "Cek manual", "Aman", "Belum dihitung"), 0)
    out.update({k: v for k, v in rows})
    return out


@router.get("/restock/ai", response_model=AIPage, summary="Rekomendasi restock dari AI (urut prioritas)")
def ai_list(
    db: DB, _: HistoryViewer, status: AIStatus | None = None, q: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1, size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> AIPage:
    stmt, _st, order = ai_query(status, q)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(
        order, AIRestock.days_left.asc().nulls_last(), AIRestock.forecast_7d.desc().nulls_last(), Product.name,
    ).offset((page - 1) * size).limit(size)).all()
    return AIPage(items=[item_out(p, r) for p, r in rows], total=total, page=page, size=size,
                  counts=ai_counts(db), sync=_status(db))
