"""Master kategori produk (CRUD)."""

from fastapi import APIRouter
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.deps import DB, StockManager
from app.errors import Conflict, DomainError, NotFound
from app.models import Category, Product
from app.schemas import CategoryIn, CategoryOut, CategoryPatch

router = APIRouter(tags=["kategori"])


def require_category(db: Session, name: str) -> Category:
    c = db.scalar(select(Category).where(Category.name == name))
    if c is None:
        raise DomainError(f"Kategori {name} belum ada. Tambahkan dulu di menu Kategori.")
    return c


def _out(db: Session, c: Category) -> CategoryOut:
    total, active = db.execute(
        select(func.count(Product.id), func.count(case((Product.is_active.is_(True), 1))))
        .where(Product.category == c.name)
    ).one()
    return CategoryOut(id=c.id, name=c.name, description=c.description,
                       product_count=total, active_product_count=active)


def _name_free(db: Session, name: str, except_id: int | None = None) -> None:
    other = db.scalar(select(Category).where(func.lower(Category.name) == name.lower()))
    if other is not None and other.id != except_id:
        raise Conflict(f"Kategori {other.name} sudah ada.")


@router.get("/categories/master", response_model=list[CategoryOut], summary="Master kategori + jumlah produk")
def list_categories(db: DB, _: StockManager, q: str | None = None) -> list[CategoryOut]:
    counts = (
        select(Product.category.label("name"), func.count().label("total"),
               func.count(case((Product.is_active.is_(True), 1))).label("active"))
        .group_by(Product.category).subquery()
    )
    stmt = (select(Category, func.coalesce(counts.c.total, 0), func.coalesce(counts.c.active, 0))
            .outerjoin(counts, counts.c.name == Category.name).order_by(Category.name))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Category.name.ilike(like) | Category.description.ilike(like))
    return [CategoryOut(id=c.id, name=c.name, description=c.description, product_count=t,
                        active_product_count=a) for c, t, a in db.execute(stmt)]


@router.post("/categories", response_model=CategoryOut, status_code=201, summary="Tambah kategori")
def create_category(body: CategoryIn, db: DB, _: StockManager) -> CategoryOut:
    _name_free(db, body.name)
    c = Category(name=body.name, description=body.description or None)
    db.add(c)
    db.commit()
    return _out(db, c)


@router.patch("/categories/{category_id}", response_model=CategoryOut, summary="Ubah kategori")
def update_category(category_id: int, body: CategoryPatch, db: DB, _: StockManager) -> CategoryOut:
    """Mengganti nama ikut mengganti kategori semua produknya (ON UPDATE CASCADE di database)."""
    c = db.get(Category, category_id)
    if c is None:
        raise NotFound("Kategori tidak ditemukan.")
    data = body.model_dump(exclude_unset=True)
    if data.get("name"):
        _name_free(db, data["name"], except_id=c.id)
        c.name = data["name"]
    if "description" in data:
        c.description = data["description"] or None
    db.commit()
    db.expire_all()  # produk yang sudah dimuat ikut membaca nama kategori baru
    return _out(db, c)


@router.delete("/categories/{category_id}", status_code=204, summary="Hapus kategori")
def delete_category(category_id: int, db: DB, _: StockManager) -> None:
    c = db.get(Category, category_id)
    if c is None:
        raise NotFound("Kategori tidak ditemukan.")
    used = db.scalar(select(func.count()).where(Product.category == c.name)) or 0
    if used:
        raise Conflict(f"Kategori {c.name} masih dipakai {used} produk. Pindahkan produknya dulu.")
    db.delete(c)
    db.commit()
