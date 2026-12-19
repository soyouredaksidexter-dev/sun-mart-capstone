"""Dependency FastAPI: sesi DB, pengguna saat ini, dan pembatasan peran (RBAC).

RBAC dijaga di backend: endpoint yang tidak diizinkan mengembalikan 403,
bukan sekadar disembunyikan dari menu.
"""

import secrets
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Role, User
from app.security import decode_access_token

_bearer = HTTPBearer(auto_error=False)
_api_key = APIKeyHeader(name="X-API-Key", auto_error=False,
                        description="Kunci service AE (nilai ML_API_KEY). Dipakai hanya untuk /api/ml/*.")

DB = Annotated[Session, Depends(get_db)]


def current_user(
    db: DB, cred: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    unauthorized = HTTPException(
        401, "Sesi tidak valid atau sudah berakhir. Silakan masuk lagi.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if cred is None:
        raise unauthorized
    uid = decode_access_token(cred.credentials)
    user = db.get(User, uid) if uid is not None else None
    if user is None:
        raise unauthorized
    return user


def require(*roles: Role) -> Callable[..., User]:
    def dep(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Peran Anda tidak memiliki akses untuk aksi ini.")
        return user

    return dep


CurrentUser = Annotated[User, Depends(current_user)]
# Hak akses per kelompok endpoint
# Pemilik boleh melakukan semua pekerjaan kasir dan pengelola stok (revisi tim, Des 2026).
StockManager = Annotated[User, Depends(require(Role.pengelola_stok, Role.pemilik))]
Cashier = Annotated[User, Depends(require(Role.kasir, Role.pemilik))]
StockViewer = Annotated[User, Depends(require(Role.kasir, Role.pengelola_stok, Role.pemilik))]
HistoryViewer = Annotated[User, Depends(require(Role.pengelola_stok, Role.pemilik))]
Owner = Annotated[User, Depends(require(Role.pemilik))]


def ml_access(
    db: DB,
    key: Annotated[str | None, Depends(_api_key)],
    cred: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """Akses route /api/ml/*: header X-API-Key (service AE, tanpa login) ATAU token login
    pengelola stok/pemilik (dipakai web dan Swagger)."""
    if key is not None:
        expected = get_settings().ml_api_key
        if expected and secrets.compare_digest(key.encode(), expected.encode()):
            return "ae-service"
        raise HTTPException(401, "X-API-Key tidak valid.")
    user = current_user(db, cred)
    if user.role not in (Role.pengelola_stok, Role.pemilik):
        raise HTTPException(403, "Peran Anda tidak memiliki akses untuk aksi ini.")
    return user.username


MLAccess = Annotated[str, Depends(ml_access)]
