"""Catalog queries. Search uses PostgreSQL Russian full-text plus tags and titles.

The closed article body is intentionally excluded from search so a query cannot
reveal text the user has not opened.
"""

import uuid

from sqlalchemy import func, nullslast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Material, MaterialTag, Tag


async def category_tree_ids(session: AsyncSession, category_id: uuid.UUID) -> list[uuid.UUID]:
    rows = (await session.scalars(select(Category))).all()
    children: dict[uuid.UUID | None, list[Category]] = {}
    for row in rows:
        children.setdefault(row.parent_id, []).append(row)
    found = []

    def walk(current: uuid.UUID) -> None:
        found.append(current)
        for child in children.get(current, []):
            walk(child.id)

    walk(category_id)
    return found


def published_query():
    return select(Material).where(Material.status == "published")


def apply_search(stmt, query: str):
    query = query.strip()
    if not query:
        return stmt
    like = f"%{query}%"
    tsquery = func.plainto_tsquery("russian", query)
    tag_match = select(MaterialTag.material_id).join(Tag, Tag.id == MaterialTag.tag_id).where(Tag.name.ilike(like))
    return stmt.where(
        or_(
            Material.search_vector.op("@@")(tsquery),
            Material.title.ilike(like),
            Material.title_en.ilike(like),
            Material.summary.ilike(like),
            Material.summary_en.ilike(like),
            Material.content_outline.ilike(like),
            Material.content_outline_en.ilike(like),
            Material.id.in_(tag_match),
        )
    )


def apply_sort(stmt, sort: str):
    if sort == "old":
        return stmt.order_by(nullslast(Material.published_at.asc()), Material.created_at.asc())
    return stmt.order_by(
        Material.is_featured.desc(),
        nullslast(Material.published_at.desc()),
        Material.created_at.desc(),
    )
