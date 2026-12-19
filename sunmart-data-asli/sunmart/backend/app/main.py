"""Entry point FastAPI. Semua endpoint di bawah prefix /api; dokumentasi di /api/docs."""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings
from app.db import engine
from app.errors import register_error_handlers
from app.routers import (
    ai,
    analytics,
    auth,
    categories,
    imports,
    inventory,
    ml,
    movements,
    reports,
    sales,
)

settings = get_settings()

app = FastAPI(
    title="Sun Mart API",
    description="Prototipe POS dan manajemen inventaris untuk UMKM (bukan sistem produksi).",
    version="0.3.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Idempotent-Replayed", "Content-Disposition"],
)
register_error_handlers(app)

api = APIRouter(prefix="/api")


@api.get("/health", tags=["sistem"])
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "terhubung"}


for r in (auth.router, inventory.router, sales.router, movements.router, reports.router,
          imports.router, ml.router, ai.router, categories.router, analytics.router):
    api.include_router(r)
app.include_router(api)
