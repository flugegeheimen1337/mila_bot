from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Material, MaterialMedia, MaterialTag, StoredFile, Tag, UserLibrary
from app.services.timeutil import utcnow


def iso(value) -> str | None:
    return value.isoformat() if value else None


def package_template(row) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "description": row.description,
        "credits": row.credits_count,
        "duration_months": row.duration_months,
        "price_rub_kopecks": row.price_rub_kopecks,
        "price_xtr": row.price_xtr,
        "is_active": row.is_active,
        "is_recommended": row.is_recommended,
        "sort_order": row.sort_order,
    }


def user_package(row) -> dict:
    return {
        "id": str(row.id),
        "title": row.snapshot_title,
        "credits_total": row.credits_total,
        "credits_remaining": row.credits_remaining,
        "status": row.status,
        "purchased_at": iso(row.purchased_at),
        "activated_at": iso(row.activated_at),
        "expires_at": iso(row.expires_at),
        "duration_months": row.snapshot_duration_months,
        "price_minor": row.snapshot_price_minor,
        "currency": row.snapshot_currency,
        "source": row.source,
        "template_id": str(row.package_template_id) if row.package_template_id else None,
        "order_id": str(row.order_id) if row.order_id else None,
    }


def order_brief(order, payment=None) -> dict:
    return {
        "id": str(order.id),
        "status": order.status,
        "provider": order.provider,
        "amount_minor": order.amount_minor,
        "currency": order.currency,
        "title": order.snapshot_title,
        "credits": order.snapshot_credits,
        "duration_months": order.snapshot_duration_months,
        "created_at": iso(order.created_at),
        "paid_at": iso(order.paid_at),
        "payment_id": str(payment.id) if payment else None,
        "confirmation_url": payment.confirmation_url if payment else None,
        "provider_payment_id": payment.provider_payment_id if payment else None,
    }


async def tags_for(session: AsyncSession, material_ids: list) -> dict:
    if not material_ids:
        return {}
    rows = (
        await session.execute(
            select(MaterialTag.material_id, Tag).join(Tag, Tag.id == MaterialTag.tag_id).where(
                MaterialTag.material_id.in_(material_ids)
            )
        )
    ).all()
    grouped: dict = {}
    for material_id, tag in rows:
        grouped.setdefault(material_id, []).append({"slug": tag.slug, "name": tag.name})
    return grouped


async def owned_ids(session: AsyncSession, user_id, material_ids: list) -> set:
    if not material_ids:
        return set()
    rows = (
        await session.scalars(
            select(UserLibrary.material_id).where(
                UserLibrary.user_id == user_id,
                UserLibrary.material_id.in_(material_ids),
            )
        )
    ).all()
    return set(rows)


def material_card(material: Material, category: Category | None, tags: list, has_access: bool) -> dict:
    published = material.published_at
    return {
        "id": str(material.id),
        "slug": material.slug,
        "title": material.title,
        "title_en": material.title_en,
        "summary": material.summary,
        "summary_en": material.summary_en,
        "content_outline": material.content_outline,
        "content_outline_en": material.content_outline_en,
        "status": material.status,
        "is_featured": material.is_featured,
        "published_at": iso(published),
        "is_new": bool(published and published >= utcnow() - timedelta(days=14)),
        "has_access": has_access,
        "cover_url": f"/api/media/{material.cover_file_id}" if material.cover_file_id else None,
        "category": None
        if category is None
        else {
            "id": str(category.id),
            "slug": category.slug,
            "title": category.title,
            "title_en": category.title_en,
        },
        "tags": tags,
    }


async def gallery(session: AsyncSession, material_id, include_private: bool) -> list[dict]:
    rows = (
        await session.execute(
            select(MaterialMedia, StoredFile)
            .join(StoredFile, StoredFile.id == MaterialMedia.file_id)
            .where(MaterialMedia.material_id == material_id)
            .order_by(MaterialMedia.sort_order, MaterialMedia.created_at)
        )
    ).all()
    items = []
    for media, stored in rows:
        if stored.visibility == "private" and not include_private:
            continue
        if media.kind == "cover":
            continue
        items.append(
            {
                "id": str(media.id),
                "file_id": str(stored.id),
                "kind": media.kind,
                "caption": media.caption,
                "url": f"/api/media/{stored.id}",
                "thumb_url": f"/api/media/{stored.id}/thumb" if stored.thumb_key else None,
            }
        )
    return items
