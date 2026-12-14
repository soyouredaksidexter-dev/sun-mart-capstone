"""Dependency FastAPI: sesi DB, pengguna saat ini, dan pembatasan peran (RBAC).

RBAC dijaga di backend: endpoint yang tidak diizinkan mengembalikan 403,
bukan sekadar disembunyikan dari menu.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Role, User
from app.security import decode_access_token

_bearer = HTTPBearer(auto_error=False)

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
StockManager = Annotated[User, Depends(require(Role.pengelola_stok))]
Cashier = Annotated[User, Depends(require(Role.kasir))]
StockViewer = Annotated[User, Depends(require(Role.kasir, Role.pengelola_stok, Role.pemilik))]
HistoryViewer = Annotated[User, Depends(require(Role.pengelola_stok, Role.pemilik))]
