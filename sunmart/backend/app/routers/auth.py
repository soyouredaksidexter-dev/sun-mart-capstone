from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.deps import DB, CurrentUser
from app.models import User
from app.schemas import LoginIn, TokenOut, UserOut
from app.security import create_access_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut, summary="Masuk dan dapatkan token")
def login(body: LoginIn, db: DB) -> TokenOut:
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Username atau password salah.")
    return TokenOut(
        access_token=create_access_token(user.id, user.role.value),
        user=UserOut.model_validate(user),
    )


@router.get("/me", response_model=UserOut, summary="Pengguna yang sedang masuk")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
