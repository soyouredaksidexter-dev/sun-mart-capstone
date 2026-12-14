"""Error domain dan handler agar semua pesan error berbahasa Indonesia."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class DomainError(Exception):
    """Pelanggaran aturan bisnis. Pesan ditampilkan apa adanya ke pengguna."""

    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotFound(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 404)


class Conflict(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 409)


_FIELD = {
    "product_id": "Produk",
    "qty": "Jumlah",
    "physical_qty": "Stok fisik",
    "price": "Harga",
    "min_stock": "Stok minimum",
    "initial_stock": "Stok awal",
    "name": "Nama",
    "category": "Kategori",
    "reason": "Alasan",
    "items": "Daftar barang",
    "username": "Username",
    "password": "Password",
    "sku": "SKU",
}


def _pesan(err: dict[str, Any]) -> str:
    t, ctx = err.get("type", ""), err.get("ctx") or {}
    return {
        "missing": "wajib diisi",
        "greater_than": f"harus lebih dari {ctx.get('gt')}",
        "greater_than_equal": f"minimal {ctx.get('ge')}",
        "less_than_equal": f"maksimal {ctx.get('le')}",
        "string_too_short": "tidak boleh kosong",
        "string_too_long": f"maksimal {ctx.get('max_length')} karakter",
        "too_short": f"minimal {ctx.get('min_length')} item",
        "int_parsing": "harus berupa bilangan bulat",
        "int_from_float": "harus berupa bilangan bulat",
        "decimal_parsing": "harus berupa angka",
        "float_parsing": "harus berupa angka",
        "date_from_datetime_parsing": "format tanggal harus YYYY-MM-DD",
        "date_parsing": "format tanggal harus YYYY-MM-DD",
        "enum": "nilai tidak dikenal",
        "literal_error": "nilai tidak dikenal",
        "value_error": str(ctx.get("error", "nilai tidak valid")),
    }.get(t, "nilai tidak valid")


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for e in exc.errors():
            loc = [str(x) for x in e["loc"] if x not in ("body", "query", "path", "header")]
            field = _FIELD.get(loc[-1], loc[-1]) if loc else "Data"
            errors.append({"field": ".".join(loc), "pesan": f"{field} {_pesan(e)}"})
        detail = errors[0]["pesan"] if errors else "Data tidak valid"
        return JSONResponse({"detail": detail, "errors": errors}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        default = {404: "Halaman atau data tidak ditemukan", 405: "Metode tidak diizinkan"}
        detail = exc.detail if isinstance(exc.detail, str) and exc.status_code not in default else None
        return JSONResponse(
            {"detail": detail or default.get(exc.status_code, "Terjadi kesalahan")},
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )
