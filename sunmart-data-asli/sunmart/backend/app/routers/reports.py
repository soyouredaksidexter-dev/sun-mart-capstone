"""Dashboard, rekomendasi restock, dan transkrip CSV riwayat stok."""

import csv
import io
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.config import get_settings
from app.deps import DB, HistoryViewer
from app.models import MovementType
from app.routers.movements import movement_out, movements_query
from app.schemas import (
    Assumptions,
    CheckItem,
    DashboardOut,
    PriorityLabel,
    RecommendationOut,
    RecommendationPage,
)
from app.services.restock import Recommendation, latest_sale_at, recommendations
from app.services.views import WIB

router = APIRouter(tags=["laporan"])

TYPE_LABEL = {
    MovementType.SALE: "Penjualan",
    MovementType.GOODS_IN: "Barang masuk",
    MovementType.ADJUSTMENT: "Penyesuaian",
    MovementType.INITIAL: "Stok awal",
}


def _rec_out(r: Recommendation) -> RecommendationOut:
    p, c = r.product, r.calc
    return RecommendationOut(
        product_id=p.id, sku=p.sku, name=p.name, category=p.category,
        current_stock=p.current_stock, min_stock=p.min_stock,
        avg_daily_sales=round(c.avg_daily, 2),
        days_left=round(c.days_left, 1) if c.days_left is not None else None,
        priority=c.priority, suggested_qty=c.suggested_qty,
        needs_verification=r.needs_verification, verification_reasons=r.reasons,
    )


@router.get("/restock-recommendations", response_model=RecommendationPage,
            summary="Rekomendasi restock berprioritas")
def restock_recommendations(
    db: DB,
    _: HistoryViewer,
    priority: PriorityLabel | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=500)] = 100,
) -> RecommendationPage:
    s = get_settings()
    recs = recommendations(db)
    counts = {k: sum(r.calc.priority == k for r in recs) for k in ("Kritis", "Segera restock", "Aman")}
    rows = [r for r in recs if priority is None or r.calc.priority == priority]
    return RecommendationPage(
        items=[_rec_out(r) for r in rows[(page - 1) * size: page * size]],
        total=len(rows), page=page, size=size, counts=counts,
        assumptions=Assumptions(
            forecast_window_days=s.forecast_window_days,
            priority_critical_days=s.priority_critical_days,
            priority_soon_days=s.priority_soon_days,
            restock_cover_days=s.restock_cover_days,
            allow_negative_stock=s.allow_negative_stock,
            sales_data_until=latest_sale_at(db),
        ),
    )


@router.get("/dashboard", response_model=DashboardOut, summary="Ringkasan dashboard")
def dashboard(
    db: DB, _: HistoryViewer, limit: Annotated[int, Query(ge=1, le=500)] = 20
) -> DashboardOut:
    recs = recommendations(db)
    check = [r for r in recs if r.needs_verification]
    # urutkan: minus dulu, lalu selisih, lalu belum opname
    check.sort(key=lambda r: (r.product.current_stock >= 0, r.product.unresolved_diff is None,
                              r.product.name))
    restock = [r for r in recs if r.calc.priority != "Aman"]
    return DashboardOut(
        needs_check=len(check),
        needs_restock=len(restock),
        stock_safe=len(recs) - len(restock),
        total_products=len(recs),
        check_items=[CheckItem(
            product_id=r.product.id, sku=r.product.sku, name=r.product.name,
            current_stock=r.product.current_stock, unresolved_diff=r.product.unresolved_diff,
            reasons=r.reasons,
        ) for r in check[:limit]],
        restock_items=[_rec_out(r) for r in restock[:limit]],
    )


CSV_HEADER = ["Waktu (WIB)", "Jenis", "SKU", "Produk", "Jumlah", "Stok sesudah", "Pengguna",
              "Catatan", "Referensi"]


@router.get(
    "/reports/movements.csv",
    summary="Unduh transkrip riwayat stok (CSV, pemisah titik koma)",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def movements_csv(
    db: DB,
    _: HistoryViewer,
    product_id: int | None = None,
    type: Annotated[MovementType | None, Query()] = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> Response:
    # Query yang sama persis dengan GET /movements, jadi isi CSV = data riwayat di aplikasi.
    # Disusun penuh sebelum dikirim karena sesi DB ditutup setelah handler selesai.
    stmt = movements_query(product_id, type, date_from, date_to)
    buf = io.StringIO()
    buf.write("\ufeff")  # BOM agar Excel membaca UTF-8
    w = csv.writer(buf, delimiter=";")
    w.writerow(CSV_HEADER)
    for r in db.execute(stmt):
        m = movement_out(*r)
        w.writerow([
            m.created_at.astimezone(WIB).strftime("%Y-%m-%d %H:%M:%S"), TYPE_LABEL[m.type],
            m.sku, m.product_name, m.quantity_change, m.stock_after, m.user, m.note or "",
            f"{m.reference_type}#{m.reference_id}" if m.reference_type and m.reference_id else "",
        ])
    name = f"sunmart-riwayat-{date_from or 'awal'}_{date_to or 'akhir'}.csv"
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
