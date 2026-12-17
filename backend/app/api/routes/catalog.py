import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.api.present import gallery, material_card, owned_ids, tags_for
from app.core.database import get_db
from app.core.errors import AppError
from app.models import Category, Material, MaterialMedia, UserFavorite
from app.services.catalog import apply_search, apply_sort, category_tree_ids, published_query

router = APIRouter(tags=["catalog"])


@router.get("/categories")
async def categories(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(select(Category).where(Category.is_archived.is_(False)).order_by(Category.sort_order, Category.title))
    ).all()
    counts = dict(
        (
            await db.execute(
                select(Material.category_id, func.count())
                .where(Material.status == "published")
                .group_by(Material.category_id)
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "parent_id": str(row.parent_id) if row.parent_id else None,
                "slug": row.slug,
                "title": row.title,
                "title_en": row.title_en,
                "description": row.description,
                "description_en": row.description_en,
                "sort_order": row.sort_order,
                "materials_count": int(counts.get(row.id, 0)),
            }
            for row in rows
        ]
    }


@router.get("/materials")
async def materials(
    q: str | None = None,
    category: str | None = None,
    tag: str | None = None,
    sort: str = Query(default="new", pattern="^(new|old)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    user=Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = published_query()
    if category:
        found = await db.scalar(select(Category).where((Category.slug == category) | (Category.id == _maybe_uuid(category))))
        if found is None or found.is_archived:
            raise AppError("not_found", "Категория не найдена", 404)
        stmt = stmt.where(Material.category_id.in_(await category_tree_ids(db, found.id)))
    if tag:
        from app.models import MaterialTag, Tag

        stmt = stmt.where(
            Material.id.in_(
                select(MaterialTag.material_id).join(Tag, Tag.id == MaterialTag.tag_id).where(Tag.slug == tag)
            )
        )
    if q:
        stmt = apply_search(stmt, q)
    total = int(await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (await db.scalars(apply_sort(stmt, sort).offset((page - 1) * page_size).limit(page_size))).all()
    return await _cards(db, user.id, rows, total, page, page_size)


@router.get("/materials/{material_id}")
async def material_detail(material_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    material = await db.get(Material, material_id)
    if material is None:
        raise AppError("not_found", "Материал не найден", 404)
    access = await owned_ids(db, user.id, [material.id])
    has_access = material.id in access
    if material.status != "published" and not has_access:
        raise AppError("not_found", "Материал не найден", 404)
    category = await db.get(Category, material.category_id)
    tag_map = await tags_for(db, [material.id])
    payload = material_card(material, category, tag_map.get(material.id, []), has_access)
    hidden_media = int(
        await db.scalar(
            select(func.count()).select_from(MaterialMedia).where(
                MaterialMedia.material_id == material.id,
                MaterialMedia.kind != "cover",
            )
        )
        or 0
    )
    favorite = await db.scalar(
        select(UserFavorite).where(UserFavorite.user_id == user.id, UserFavorite.material_id == material.id)
    )
    payload["favorite"] = favorite is not None
    payload["gallery_count"] = hidden_media
    if has_access:
        payload["body_html"] = material.body_html
        payload["body_html_en"] = material.body_html_en
        payload["gallery"] = await gallery(db, material.id, True)
    else:
        payload["body_html"] = None
        payload["body_html_en"] = None
        payload["gallery"] = []
    return payload


async def _cards(db, user_id, rows, total, page, page_size):
    ids = [row.id for row in rows]
    categories = {
        row.id: row
        for row in (
            await db.scalars(select(Category).where(Category.id.in_([item.category_id for item in rows] or [uuid.uuid4()])))
        ).all()
    }
    tag_map = await tags_for(db, ids)
    access = await owned_ids(db, user_id, ids)
    return {
        "items": [
            material_card(row, categories.get(row.category_id), tag_map.get(row.id, []), row.id in access) for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _maybe_uuid(value: str):
    try:
        return uuid.UUID(value)
    except ValueError:
        return uuid.uuid4()
