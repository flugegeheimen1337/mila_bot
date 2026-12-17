"""Admin API. Every mutation is written to the audit log."""

import csv
import io
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    current_admin,
    get_stars_client,
    get_yookassa_client,
    limit_auth,
    limit_login_poll,
    require_any,
)
from app.api.present import package_template, user_package
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import verify_login_widget
from app.models import (
    Admin,
    AdminAuditLog,
    BalanceTransaction,
    Category,
    Material,
    MaterialMedia,
    MaterialTag,
    NotificationJob,
    NotificationTemplate,
    Order,
    PackageTemplate,
    Payment,
    StoredFile,
    Tag,
    User,
    UserLibrary,
    UserPackage,
)
from app.payments.service import refund_order
from app.services.audit import write_audit
from app.services.auth_service import (
    consume_login_challenge,
    create_login_challenge,
    dev_admin,
    ensure_admin_for_telegram,
    issue_admin_session,
    login_url,
)
from app.services.balance import adjust_package, grant_package, sum_balance
from app.services.notifications import enqueue, render_notice, render_template, telegram_html
from app.services.sanitize import sanitize_html
from app.services.settings_store import EDITABLE, get_raw, public_settings, put_raw
from app.services.slug import slugify
from app.services.timeutil import utcnow
from app.storage.service import StorageService

router = APIRouter(prefix="/admin", tags=["admin"])
owner = require_any("finance")
content = require_any("content")
readers = require_any("users_read", "payments_read", "content")


class TelegramAdminIn(BaseModel):
    id: int
    first_name: str = ""
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None
    auth_date: int
    hash: str


class BotCodeIn(BaseModel):
    code: str = Field(min_length=8, max_length=64)


class DevAdminIn(BaseModel):
    password: str


class CategoryIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    title_en: str | None = None
    slug: str | None = None
    description: str = ""
    description_en: str | None = None
    parent_id: uuid.UUID | None = None
    sort_order: int = 0


class MaterialIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    title_en: str | None = None
    slug: str | None = None
    category_id: uuid.UUID
    summary: str = ""
    summary_en: str | None = None
    content_outline: str = ""
    content_outline_en: str | None = None
    body_html: str = ""
    body_html_en: str | None = None
    tag_names: list[str] = []
    is_featured: bool = False


class PublishIn(BaseModel):
    confirm_consent: bool = False


class PackageIn(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    description: str = ""
    credits_count: int = Field(ge=1, le=1000)
    price_rub_kopecks: int = Field(ge=0)
    price_xtr: int = Field(ge=0)
    duration_months: int = Field(ge=1, le=36)
    is_active: bool = True
    is_recommended: bool = False
    sort_order: int = 0


class CreditIn(BaseModel):
    credits: int = Field(ge=1, le=1000)
    duration_months: int = Field(ge=1, le=36)
    reason: str = Field(min_length=3, max_length=500)


class AdjustIn(BaseModel):
    credits_delta: int = Field(ge=-1000, le=1000)
    reason: str = Field(min_length=3, max_length=500)


class BlockIn(BaseModel):
    blocked: bool
    reason: str = Field(min_length=3, max_length=500)


class EraseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class RefundIn(BaseModel):
    order_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=500)
    acknowledge_spent: bool = False


class TemplateIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1)
    is_active: bool = True


class BroadcastIn(BaseModel):
    template_code: str = "broadcast_manual"
    material_id: uuid.UUID | None = None
    preview_only: bool = False
    text: str | None = Field(default=None, max_length=3500)
    media_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class TestNoticeIn(BaseModel):
    template_code: str
    telegram_id: int


class ReorderIn(BaseModel):
    ids: list[uuid.UUID]


def _agent(request: Request) -> str:
    return request.headers.get("user-agent", "")


async def _unique_slug(db, model, source: str, current: uuid.UUID | None = None) -> str:
    base = slugify(source)
    slug = base
    number = 2
    while True:
        stmt = select(model).where(model.slug == slug)
        if current is not None:
            stmt = stmt.where(model.id != current)
        if await db.scalar(stmt) is None:
            return slug
        slug = f"{base[:70]}-{number}"
        number += 1


async def _set_tags(db, material_id, names: list[str]) -> None:
    existing = (await db.scalars(select(MaterialTag).where(MaterialTag.material_id == material_id))).all()
    for row in existing:
        await db.delete(row)
    await db.flush()
    for name in names:
        cleaned = name.strip()
        if not cleaned:
            continue
        slug = slugify(cleaned, "tag")
        tag = await db.scalar(select(Tag).where(Tag.slug == slug))
        if tag is None:
            tag = Tag(slug=slug, name=cleaned[:80])
            db.add(tag)
            await db.flush()
        db.add(MaterialTag(material_id=material_id, tag_id=tag.id))


@router.post("/auth/telegram", dependencies=[Depends(limit_auth)])
async def admin_telegram(body: TelegramAdminIn, request: Request, db: AsyncSession = Depends(get_db)):
    profile = verify_login_widget(body.model_dump())
    admin = await ensure_admin_for_telegram(db, profile)
    token = await issue_admin_session(db, admin, _agent(request))
    return {"token": token, "admin_id": str(admin.id)}


@router.post("/auth/bot-link", dependencies=[Depends(limit_auth)])
async def admin_bot_link(db: AsyncSession = Depends(get_db)):
    row = await create_login_challenge(db, "admin")
    return {"code": row.code, "url": login_url("admin", row.code)}


@router.post("/auth/bot-link/poll", dependencies=[Depends(limit_login_poll)])
async def admin_bot_link_poll(body: BotCodeIn, request: Request, db: AsyncSession = Depends(get_db)):
    return await consume_login_challenge(db, body.code, "admin", _agent(request))


@router.post("/auth/dev-login", dependencies=[Depends(limit_auth)])
async def admin_dev(body: DevAdminIn, request: Request, db: AsyncSession = Depends(get_db)):
    admin = await dev_admin(db, body.password)
    token = await issue_admin_session(db, admin, _agent(request))
    return {"token": token, "admin_id": str(admin.id)}


@router.get("/me")
async def admin_me(admin: Admin = Depends(current_admin)):
    return {
        "id": str(admin.id),
        "display_name": admin.display_name,
        "role": admin.role.code if admin.role else None,
        "telegram_id": admin.telegram_id,
    }


@router.get("/dashboard")
async def dashboard(admin: Admin = Depends(readers), db: AsyncSession = Depends(get_db)):
    users = int(await db.scalar(select(func.count()).select_from(User)) or 0)
    border = utcnow() - timedelta(days=30)
    active = int(await db.scalar(select(func.count()).select_from(User).where(User.last_seen_at >= border)) or 0)
    purchases = int(await db.scalar(select(func.count()).select_from(Order).where(Order.status == "paid")) or 0)
    opened = int(await db.scalar(select(func.count()).select_from(UserLibrary)) or 0)
    revenue_rows = (
        await db.execute(
            select(Payment.currency, func.coalesce(func.sum(Payment.amount_minor), 0))
            .where(Payment.status == "succeeded")
            .group_by(Payment.currency)
        )
    ).all()
    recent = (
        await db.execute(
            select(Payment, Order, User)
            .join(Order, Order.id == Payment.order_id)
            .join(User, User.id == Order.user_id)
            .order_by(Payment.created_at.desc())
            .limit(8)
        )
    ).all()
    return {
        "users": users,
        "active_users": active,
        "purchases": purchases,
        "opened_materials": opened,
        "revenue": [{"currency": currency, "amount_minor": int(amount)} for currency, amount in revenue_rows],
        "recent_payments": [
            {
                "id": str(payment.id),
                "status": payment.status,
                "provider": payment.provider,
                "amount_minor": payment.amount_minor,
                "currency": payment.currency,
                "created_at": payment.created_at.isoformat(),
                "user_name": user.first_name,
                "telegram_id": user.telegram_id,
                "package": order.snapshot_title,
            }
            for payment, order, user in recent
        ],
    }


@router.get("/materials")
async def list_materials(
    q: str | None = None,
    status: str | None = None,
    admin: Admin = Depends(content),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Material).order_by(Material.updated_at.desc())
    if status:
        stmt = stmt.where(Material.status == status)
    if q:
        stmt = stmt.where(or_(Material.title.ilike(f"%{q}%"), Material.title_en.ilike(f"%{q}%")))
    rows = (await db.scalars(stmt.limit(200))).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "slug": row.slug,
                "status": row.status,
                "summary": row.summary,
                "category_id": str(row.category_id),
                "is_featured": row.is_featured,
                "updated_at": row.updated_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.post("/materials")
async def create_material(body: MaterialIn, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    category = await db.get(Category, body.category_id)
    if category is None:
        raise AppError("not_found", "Категория не найдена", 404)
    material = Material(
        category_id=category.id,
        created_by=admin.id,
        slug=await _unique_slug(db, Material, body.slug or body.title),
        title=body.title.strip(),
        title_en=(body.title_en or "").strip(),
        summary=body.summary.strip(),
        summary_en=(body.summary_en or "").strip(),
        content_outline=body.content_outline.strip(),
        content_outline_en=(body.content_outline_en or "").strip(),
        body_html=sanitize_html(body.body_html),
        body_html_en=sanitize_html(body.body_html_en or ""),
        is_featured=body.is_featured,
        status="draft",
    )
    db.add(material)
    await db.flush()
    await _set_tags(db, material.id, body.tag_names)
    await write_audit(db, admin, "material.create", "material", str(material.id), payload={"title": material.title})
    return {"id": str(material.id), "slug": material.slug}


@router.get("/materials/{material_id}")
async def get_material(material_id: uuid.UUID, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    material = await _material(db, material_id)
    tags = (
        await db.execute(
            select(Tag.name).join(MaterialTag, MaterialTag.tag_id == Tag.id).where(MaterialTag.material_id == material.id)
        )
    ).scalars().all()
    media = (
        await db.scalars(select(MaterialMedia).where(MaterialMedia.material_id == material.id).order_by(MaterialMedia.sort_order))
    ).all()
    return {
        "id": str(material.id),
        "title": material.title,
        "title_en": material.title_en,
        "slug": material.slug,
        "category_id": str(material.category_id),
        "summary": material.summary,
        "summary_en": material.summary_en,
        "content_outline": material.content_outline,
        "content_outline_en": material.content_outline_en,
        "body_html": material.body_html,
        "body_html_en": material.body_html_en,
        "status": material.status,
        "is_featured": material.is_featured,
        "cover_file_id": str(material.cover_file_id) if material.cover_file_id else None,
        "tag_names": list(tags),
        "media": [
            {
                "id": str(item.id),
                "file_id": str(item.file_id),
                "kind": item.kind,
                "caption": item.caption,
                "url": f"/api/media/{item.file_id}",
                "sort_order": item.sort_order,
            }
            for item in media
        ],
    }


@router.patch("/materials/{material_id}")
async def update_material(
    material_id: uuid.UUID,
    body: MaterialIn,
    admin: Admin = Depends(content),
    db: AsyncSession = Depends(get_db),
):
    material = await _material(db, material_id)
    material.title = body.title.strip()
    material.slug = await _unique_slug(db, Material, body.slug or body.title, material.id)
    material.category_id = body.category_id
    material.summary = body.summary.strip()
    material.content_outline = body.content_outline.strip()
    material.body_html = sanitize_html(body.body_html)
    if body.title_en is not None:
        material.title_en = body.title_en.strip()
    if body.summary_en is not None:
        material.summary_en = body.summary_en.strip()
    if body.content_outline_en is not None:
        material.content_outline_en = body.content_outline_en.strip()
    if body.body_html_en is not None:
        material.body_html_en = sanitize_html(body.body_html_en)
    material.is_featured = body.is_featured
    material.updated_at = utcnow()
    await _set_tags(db, material.id, body.tag_names)
    await write_audit(db, admin, "material.update", "material", str(material.id))
    return {"ok": True}


@router.post("/materials/{material_id}/publish")
async def publish(material_id: uuid.UUID, body: PublishIn, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    if not body.confirm_consent:
        raise AppError("consent_required", "Подтвердите, что материал согласован к публикации", 422)
    material = await _material(db, material_id)
    if not material.title.strip() or not material.summary.strip():
        raise AppError("incomplete", "Заполните название и краткое описание", 422)
    warnings = []
    if not 300 <= len(material.summary) <= 500:
        warnings.append("Краткое описание лучше держать в диапазоне 300–500 знаков")
    if len(material.body_html) < 4000:
        warnings.append("Полный текст короче ориентира 4000 знаков")
    material.status = "published"
    if material.published_at is None:
        material.published_at = utcnow()
    material.updated_at = utcnow()
    await write_audit(db, admin, "material.publish", "material", str(material.id))
    return {"ok": True, "warnings": warnings}


@router.post("/materials/{material_id}/unpublish")
async def unpublish(material_id: uuid.UUID, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    material = await _material(db, material_id)
    material.status = "draft"
    material.updated_at = utcnow()
    await write_audit(db, admin, "material.unpublish", "material", str(material.id))
    return {"ok": True}


@router.post("/materials/{material_id}/archive")
async def archive(material_id: uuid.UUID, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    material = await _material(db, material_id)
    material.status = "archived"
    material.updated_at = utcnow()
    await write_audit(db, admin, "material.archive", "material", str(material.id))
    return {"ok": True}


@router.post("/materials/{material_id}/duplicate")
async def duplicate(material_id: uuid.UUID, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    source = await _material(db, material_id)
    copy = Material(
        category_id=source.category_id,
        cover_file_id=source.cover_file_id,
        created_by=admin.id,
        slug=await _unique_slug(db, Material, f"{source.slug}-copy"),
        title=f"{source.title} (копия)"[:200],
        title_en=source.title_en,
        summary=source.summary,
        summary_en=source.summary_en,
        content_outline=source.content_outline,
        content_outline_en=source.content_outline_en,
        body_html=source.body_html,
        body_html_en=source.body_html_en,
        status="draft",
        is_featured=False,
    )
    db.add(copy)
    await db.flush()
    tags = (await db.scalars(select(MaterialTag).where(MaterialTag.material_id == source.id))).all()
    for tag in tags:
        db.add(MaterialTag(material_id=copy.id, tag_id=tag.tag_id))
    media = (await db.scalars(select(MaterialMedia).where(MaterialMedia.material_id == source.id))).all()
    for item in media:
        db.add(
            MaterialMedia(
                material_id=copy.id,
                file_id=item.file_id,
                kind=item.kind,
                sort_order=item.sort_order,
                caption=item.caption,
            )
        )
    await write_audit(db, admin, "material.duplicate", "material", str(copy.id), payload={"source": str(source.id)})
    return {"id": str(copy.id)}


@router.post("/materials/{material_id}/media")
async def upload_media(
    material_id: uuid.UUID,
    file: UploadFile = File(...),
    kind: str = Form(default="image"),
    caption: str = Form(default=""),
    admin: Admin = Depends(content),
    db: AsyncSession = Depends(get_db),
):
    if kind not in {"image", "video", "cover"}:
        raise AppError("bad_kind", "Тип файла должен быть image, video или cover", 422)
    material = await _material(db, material_id)
    payload = await file.read()
    visibility = "authenticated" if kind == "cover" else "private"
    stored_data = StorageService().save(payload, file.content_type or "", file.filename or "file", visibility)
    stored = StoredFile(**stored_data)
    db.add(stored)
    await db.flush()
    media_kind = "cover" if kind == "cover" else ("video" if stored.mime_type.startswith("video/") else "image")
    last = await db.scalar(select(func.max(MaterialMedia.sort_order)).where(MaterialMedia.material_id == material.id))
    media = MaterialMedia(
        material_id=material.id,
        file_id=stored.id,
        kind=media_kind,
        sort_order=(last or 0) + 1,
        caption=caption[:500],
    )
    db.add(media)
    if kind == "cover":
        material.cover_file_id = stored.id
    material.updated_at = utcnow()
    await write_audit(db, admin, "material.media", "material", str(material.id), payload={"file_id": str(stored.id)})
    return {"id": str(media.id), "file_id": str(stored.id), "url": f"/api/media/{stored.id}"}


@router.patch("/materials/{material_id}/media/order")
async def reorder_media(
    material_id: uuid.UUID,
    body: ReorderIn,
    admin: Admin = Depends(content),
    db: AsyncSession = Depends(get_db),
):
    await _material(db, material_id)
    for index, media_id in enumerate(body.ids):
        media = await db.get(MaterialMedia, media_id)
        if media and media.material_id == material_id:
            media.sort_order = index
    await write_audit(db, admin, "material.media.reorder", "material", str(material_id))
    return {"ok": True}


@router.delete("/materials/{material_id}/media/{media_id}")
async def delete_media(
    material_id: uuid.UUID,
    media_id: uuid.UUID,
    admin: Admin = Depends(content),
    db: AsyncSession = Depends(get_db),
):
    media = await db.get(MaterialMedia, media_id)
    if media is None or media.material_id != material_id:
        raise AppError("not_found", "Файл не найден", 404)
    await db.delete(media)
    await write_audit(db, admin, "material.media.delete", "material", str(material_id))
    return {"ok": True}


@router.get("/categories")
async def list_categories(admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Category).order_by(Category.sort_order, Category.title))).all()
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
                "is_archived": row.is_archived,
            }
            for row in rows
        ]
    }


@router.post("/categories")
async def create_category(body: CategoryIn, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    row = Category(
        parent_id=body.parent_id,
        slug=await _unique_slug(db, Category, body.slug or body.title),
        title=body.title.strip(),
        title_en=(body.title_en or "").strip(),
        description=body.description.strip(),
        description_en=(body.description_en or "").strip(),
        sort_order=body.sort_order,
    )
    db.add(row)
    await db.flush()
    await write_audit(db, admin, "category.create", "category", str(row.id))
    return {"id": str(row.id)}


@router.patch("/categories/{category_id}")
async def update_category(
    category_id: uuid.UUID,
    body: CategoryIn,
    admin: Admin = Depends(content),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(Category, category_id)
    if row is None:
        raise AppError("not_found", "Категория не найдена", 404)
    if body.parent_id == row.id:
        raise AppError("bad_parent", "Категория не может быть родителем самой себя", 422)
    row.title = body.title.strip()
    row.slug = await _unique_slug(db, Category, body.slug or body.title, row.id)
    row.description = body.description.strip()
    if body.title_en is not None:
        row.title_en = body.title_en.strip()
    if body.description_en is not None:
        row.description_en = body.description_en.strip()
    row.parent_id = body.parent_id
    row.sort_order = body.sort_order
    row.updated_at = utcnow()
    await write_audit(db, admin, "category.update", "category", str(row.id))
    return {"ok": True}


@router.post("/categories/{category_id}/archive")
async def archive_category(category_id: uuid.UUID, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    row = await db.get(Category, category_id)
    if row is None:
        raise AppError("not_found", "Категория не найдена", 404)
    row.is_archived = True
    row.updated_at = utcnow()
    await write_audit(db, admin, "category.archive", "category", str(row.id))
    return {"ok": True}


@router.post("/categories/reorder")
async def reorder_categories(body: ReorderIn, admin: Admin = Depends(content), db: AsyncSession = Depends(get_db)):
    for index, category_id in enumerate(body.ids):
        row = await db.get(Category, category_id)
        if row:
            row.sort_order = index
    await write_audit(db, admin, "category.reorder", "category", None)
    return {"ok": True}


@router.get("/packages")
async def list_packages(admin: Admin = Depends(owner), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(PackageTemplate).order_by(PackageTemplate.sort_order))).all()
    return {"items": [package_template(row) for row in rows]}


@router.post("/packages")
async def create_package(body: PackageIn, admin: Admin = Depends(owner), db: AsyncSession = Depends(get_db)):
    if body.is_recommended:
        await _clear_recommended(db)
    row = PackageTemplate(**body.model_dump())
    db.add(row)
    await db.flush()
    await write_audit(db, admin, "package.create", "package_template", str(row.id))
    return {"id": str(row.id)}


@router.patch("/packages/{package_id}")
async def update_package(
    package_id: uuid.UUID,
    body: PackageIn,
    admin: Admin = Depends(owner),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(PackageTemplate, package_id)
    if row is None:
        raise AppError("not_found", "Тариф не найден", 404)
    if body.is_recommended:
        await _clear_recommended(db)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    row.updated_at = utcnow()
    await write_audit(db, admin, "package.update", "package_template", str(row.id))
    return {"ok": True}


@router.get("/users")
async def list_users(
    q: str | None = None,
    admin: Admin = Depends(require_any("users_read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).order_by(User.created_at.desc()).limit(100)
    if q:
        filters = [User.first_name.ilike(f"%{q}%"), User.username.ilike(f"%{q}%")]
        if q.isdigit():
            filters.append(User.telegram_id == int(q))
        stmt = select(User).where(or_(*filters)).limit(100)
    rows = (await db.scalars(stmt)).all()
    ids = [row.id for row in rows]
    balances: dict = {}
    libraries: dict = {}
    if ids:
        now = utcnow()
        balance_rows = (
            await db.execute(
                select(UserPackage.user_id, func.coalesce(func.sum(UserPackage.credits_remaining), 0))
                .where(
                    UserPackage.user_id.in_(ids),
                    UserPackage.status == "active",
                    UserPackage.expires_at > now,
                    UserPackage.credits_remaining > 0,
                )
                .group_by(UserPackage.user_id)
            )
        ).all()
        library_rows = (
            await db.execute(
                select(UserLibrary.user_id, func.count()).where(UserLibrary.user_id.in_(ids)).group_by(UserLibrary.user_id)
            )
        ).all()
        balances = {user_id: int(total) for user_id, total in balance_rows}
        libraries = {user_id: int(total) for user_id, total in library_rows}
    return {
        "items": [
            {
                "id": str(row.id),
                "telegram_id": row.telegram_id,
                "username": row.username,
                "first_name": row.first_name,
                "last_name": row.last_name,
                "is_blocked": row.is_blocked,
                "balance": balances.get(row.id, 0),
                "library_count": libraries.get(row.id, 0),
                "created_at": row.created_at.isoformat(),
                "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
            }
            for row in rows
        ]
    }


@router.get("/users/{user_id}")
async def get_user(user_id: uuid.UUID, admin: Admin = Depends(require_any("users_read")), db: AsyncSession = Depends(get_db)):
    user = await _user(db, user_id)
    packages = (await db.scalars(select(UserPackage).where(UserPackage.user_id == user.id).order_by(UserPackage.purchased_at.desc()))).all()
    orders = (await db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(50))).all()
    txs = (
        await db.scalars(
            select(BalanceTransaction).where(BalanceTransaction.user_id == user.id).order_by(BalanceTransaction.created_at.desc()).limit(50)
        )
    ).all()
    library = int(await db.scalar(select(func.count()).select_from(UserLibrary).where(UserLibrary.user_id == user.id)) or 0)
    return {
        "id": str(user.id),
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "is_blocked": user.is_blocked,
        "is_erased": user.is_erased,
        "balance": await sum_balance(db, user.id),
        "library_count": library,
        "packages": [user_package(row) for row in packages],
        "orders": [
            {"id": str(row.id), "status": row.status, "title": row.snapshot_title, "amount_minor": row.amount_minor, "currency": row.currency, "created_at": row.created_at.isoformat()}
            for row in orders
        ],
        "transactions": [
            {"id": str(row.id), "type": row.type, "credits_delta": row.credits_delta, "reason": row.reason, "created_at": row.created_at.isoformat()}
            for row in txs
        ],
    }


@router.post("/users/{user_id}/credits")
async def grant_credits(user_id: uuid.UUID, body: CreditIn, admin: Admin = Depends(owner), db: AsyncSession = Depends(get_db)):
    user = await _user(db, user_id)
    package = await grant_package(
        db,
        user=user,
        credits=body.credits,
        duration_months=body.duration_months,
        title=f"Начисление администратора: {body.credits}",
        price_minor=0,
        currency="RUB",
        source="admin",
        order_id=None,
        template_id=None,
        admin=admin,
        reason=body.reason.strip(),
        idempotency_key=f"admin-grant:{uuid.uuid4()}",
    )
    await write_audit(db, admin, "user.credit", "user", str(user.id), body.reason, {"package_id": str(package.id)})
    return {"package_id": str(package.id), "balance": await sum_balance(db, user.id)}


@router.post("/users/{user_id}/packages/{package_id}/adjust")
async def adjust(
    user_id: uuid.UUID,
    package_id: uuid.UUID,
    body: AdjustIn,
    admin: Admin = Depends(owner),
    db: AsyncSession = Depends(get_db),
):
    package = await db.get(UserPackage, package_id)
    if package is None or package.user_id != user_id:
        raise AppError("not_found", "Пакет не найден", 404)
    await adjust_package(db, admin=admin, package=package, credits_delta=body.credits_delta, reason=body.reason)
    await write_audit(db, admin, "user.adjust", "user_package", str(package.id), body.reason, {"delta": body.credits_delta})
    return {"credits_remaining": package.credits_remaining}


@router.post("/users/{user_id}/block")
async def block_user(user_id: uuid.UUID, body: BlockIn, admin: Admin = Depends(owner), db: AsyncSession = Depends(get_db)):
    user = await _user(db, user_id)
    user.is_blocked = body.blocked
    user.updated_at = utcnow()
    await write_audit(db, admin, "user.block" if body.blocked else "user.unblock", "user", str(user.id), body.reason)
    return {"ok": True}


@router.post("/users/{user_id}/erase")
async def erase_user(user_id: uuid.UUID, body: EraseIn, admin: Admin = Depends(owner), db: AsyncSession = Depends(get_db)):
    user = await _user(db, user_id)
    user.username = None
    user.first_name = "Удалённый пользователь"
    user.last_name = None
    user.photo_url = None
    user.email = None
    user.language_code = None
    user.is_blocked = True
    user.is_erased = True
    user.updated_at = utcnow()
    await write_audit(db, admin, "user.erase", "user", str(user.id), body.reason)
    return {"ok": True}


@router.get("/payments")
async def payments(
    status: str | None = None,
    provider: str | None = None,
    admin: Admin = Depends(require_any("payments_read")),
    db: AsyncSession = Depends(get_db),
):
    rows = await _payment_rows(db, status, provider)
    return {"items": rows}


@router.get("/payments/export")
async def export_payments(admin: Admin = Depends(require_any("payments_read")), db: AsyncSession = Depends(get_db)):
    rows = await _payment_rows(db, None, None, limit=5000)
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(["date", "user", "telegram_id", "provider", "amount_minor", "currency", "status", "package", "payment_id"])
    for row in rows:
        writer.writerow([
            row["created_at"],
            row["user_name"],
            row["telegram_id"],
            row["provider"],
            row["amount_minor"],
            row["currency"],
            row["status"],
            row["package"],
            row["provider_payment_id"] or row["id"],
        ])
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=payments.csv"},
    )


@router.post("/refunds")
async def create_refund(
    body: RefundIn,
    admin: Admin = Depends(owner),
    db: AsyncSession = Depends(get_db),
    stars=Depends(get_stars_client),
    yookassa=Depends(get_yookassa_client),
):
    order = await db.get(Order, body.order_id)
    if order is None:
        raise AppError("not_found", "Заказ не найден", 404)
    refund = await refund_order(
        db,
        order=order,
        admin=admin,
        reason=body.reason,
        acknowledge_spent=body.acknowledge_spent,
        stars=stars,
        yookassa=yookassa,
    )
    await write_audit(db, admin, "refund.create", "order", str(order.id), body.reason, {"refund_id": str(refund.id)})
    return {"id": str(refund.id), "status": refund.status, "credits_adjusted": refund.credits_adjusted}


@router.get("/notification-templates")
async def templates(admin: Admin = Depends(require_any("notifications")), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(NotificationTemplate).order_by(NotificationTemplate.code))).all()
    return {
        "items": [
            {"code": row.code, "title": row.title, "body": row.body, "is_active": row.is_active} for row in rows
        ]
    }


@router.patch("/notification-templates/{code}")
async def update_template(
    code: str,
    body: TemplateIn,
    admin: Admin = Depends(require_any("notifications")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(NotificationTemplate).where(NotificationTemplate.code == code))
    if row is None:
        raise AppError("not_found", "Шаблон не найден", 404)
    row.title = body.title
    cleaned = telegram_html(body.body)
    if not cleaned:
        raise AppError("empty_template", "В тексте не осталось сообщения", 422)
    row.body = cleaned
    row.is_active = body.is_active
    row.updated_at = utcnow()
    await write_audit(db, admin, "template.update", "notification_template", code)
    return {"ok": True}


@router.post("/notifications/test")
async def test_notification(
    body: TestNoticeIn,
    admin: Admin = Depends(require_any("notifications")),
    db: AsyncSession = Depends(get_db),
):
    template = await db.scalar(select(NotificationTemplate).where(NotificationTemplate.code == body.template_code))
    if template is None:
        raise AppError("not_found", "Шаблон не найден", 404)
    user = await db.scalar(select(User).where(User.telegram_id == body.telegram_id))
    rendered = render_template(template.body, {"first_name": user.first_name if user else "тест", "app_name": "BAAV CASEBOOK"})
    if user is None:
        return {"status": "preview", "text": rendered}
    await enqueue(db, template_code=template.code, user=user, values={"first_name": user.first_name}, dedupe_key=f"test:{uuid.uuid4()}")
    await write_audit(db, admin, "notification.test", "notification_template", template.code)
    return {"status": "queued", "text": rendered}


_TELEGRAM_VIDEO_BYTES = 50 * 1024 * 1024


@router.post("/broadcasts/media")
async def upload_broadcast_media(
    file: UploadFile = File(...),
    admin: Admin = Depends(require_any("notifications")),
    db: AsyncSession = Depends(get_db),
):
    payload = await file.read()
    stored_data = StorageService().save(payload, file.content_type or "", file.filename or "broadcast", "public")
    storage = StorageService()
    if stored_data["mime_type"].startswith("video/"):
        if stored_data["mime_type"] != "video/mp4" or stored_data["size_bytes"] > _TELEGRAM_VIDEO_BYTES:
            storage.delete(stored_data["storage_key"])
            if stored_data["mime_type"] != "video/mp4":
                raise AppError("file_type", "Для рассылки загрузите видео MP4", 415)
            raise AppError("file_too_large", "Видео для рассылки должно быть не больше 50 МБ", 413)
    stored = StoredFile(**stored_data)
    db.add(stored)
    await db.flush()
    await write_audit(db, admin, "broadcast.media", "stored_file", str(stored.id))
    kind = "video" if stored.mime_type.startswith("video/") else "photo"
    return {"id": str(stored.id), "url": f"/api/media/{stored.id}", "kind": kind, "name": stored.original_name}


async def _broadcast_media(db: AsyncSession, media_ids: list[uuid.UUID]) -> list[dict]:
    seen: list[uuid.UUID] = []
    for media_id in media_ids:
        if media_id not in seen:
            seen.append(media_id)
    if len(seen) > 10:
        raise AppError("too_many_files", "В одной рассылке не больше 10 файлов", 422)
    base = get_settings().app_public_url.rstrip("/")
    items: list[dict] = []
    for media_id in seen:
        stored = await db.get(StoredFile, media_id)
        if stored is None or stored.visibility != "public":
            raise AppError("bad_media", "Файл рассылки не найден", 422)
        if stored.mime_type.startswith("video/"):
            kind = "video"
        elif stored.mime_type.startswith("image/"):
            kind = "photo"
        else:
            raise AppError("bad_media", "В рассылку можно добавить фото или видео MP4", 422)
        items.append({"url": f"{base}/api/media/{stored.id}", "kind": kind})
    return items


@router.post("/broadcasts")
async def broadcast(body: BroadcastIn, admin: Admin = Depends(require_any("notifications")), db: AsyncSession = Depends(get_db)):
    message = (body.text or "").strip()
    attachments = await _broadcast_media(db, body.media_ids)
    manual = body.template_code == "broadcast_manual" or bool(message) or bool(attachments)
    if manual:
        if not message and not attachments:
            raise AppError("broadcast_empty", "Напишите текст или добавьте фото или видео", 422)
        template = await db.scalar(select(NotificationTemplate).where(NotificationTemplate.code == "broadcast_manual"))
        if template is None:
            template = NotificationTemplate(code="broadcast_manual", title="Рассылка", body="{message}", is_active=True)
            db.add(template)
            await db.flush()
        elif template.body != "{message}":
            template.body = "{message}"
            template.is_active = True
        users = (
            await db.scalars(
                select(User).where(
                    User.is_blocked.is_(False),
                    User.is_erased.is_(False),
                    User.bot_blocked.is_(False),
                )
            )
        ).all()
        sample = render_notice("broadcast_manual", "{message}", {"message": message})
        if body.preview_only:
            return {"recipients": len(users), "text": sample, "media": len(attachments)}
        campaign = uuid.uuid4()
        for user in users:
            await enqueue(
                db,
                template_code="broadcast_manual",
                user=user,
                values={"message": message, "first_name": user.first_name or ""},
                media=attachments,
                dedupe_key=f"broadcast:{campaign}:{user.id}",
            )
        await write_audit(
            db,
            admin,
            "broadcast.create",
            "notification_template",
            "broadcast_manual",
            payload={"recipients": len(users), "media": len(attachments)},
        )
        return {"recipients": len(users), "text": sample, "media": len(attachments)}
    template = await db.scalar(select(NotificationTemplate).where(NotificationTemplate.code == body.template_code))
    if template is None:
        raise AppError("not_found", "Шаблон не найден", 404)
    material = await db.get(Material, body.material_id) if body.material_id else None
    users = (
        await db.scalars(
            select(User).where(
                User.notify_new_materials.is_(True),
                User.is_blocked.is_(False),
                User.is_erased.is_(False),
                User.bot_blocked.is_(False),
            )
        )
    ).all()
    sample = render_template(
        template.body,
        {"first_name": "Имя", "material_title": material.title if material else "", "app_name": "BAAV CASEBOOK"},
    )
    if body.preview_only:
        return {"recipients": len(users), "text": sample}
    campaign = uuid.uuid4()
    for user in users:
        await enqueue(
            db,
            template_code=template.code,
            user=user,
            values={"first_name": user.first_name, "material_title": material.title if material else ""},
            dedupe_key=f"broadcast:{template.code}:{campaign}:{user.id}",
        )
    await write_audit(db, admin, "broadcast.create", "notification_template", template.code, payload={"recipients": len(users)})
    return {"recipients": len(users), "text": sample}


@router.get("/notification-jobs")
async def jobs(admin: Admin = Depends(require_any("notifications")), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(NotificationJob).order_by(NotificationJob.created_at.desc()).limit(100))).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "template_code": row.template_code,
                "status": row.status,
                "attempts": row.attempts,
                "last_error": row.last_error,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/settings")
async def admin_settings(admin: Admin = Depends(require_any("settings", "content")), db: AsyncSession = Depends(get_db)):
    data = {key: await get_raw(db, key) for key in EDITABLE}
    data["public"] = await public_settings(db)
    return data


@router.patch("/settings/{key}")
async def patch_setting(
    key: str,
    request: Request,
    admin: Admin = Depends(require_any("settings", "content")),
    db: AsyncSession = Depends(get_db),
):
    value = await request.json()
    if not isinstance(value, dict):
        raise AppError("bad_setting", "Настройка должна быть объектом", 422)
    await put_raw(db, key, value)
    await write_audit(db, admin, "settings.update", "app_setting", key)
    return {"ok": True}


@router.post("/logo")
async def upload_logo(
    file: UploadFile = File(...),
    admin: Admin = Depends(require_any("settings", "content")),
    db: AsyncSession = Depends(get_db),
):
    payload = await file.read()
    stored_data = StorageService().save(payload, file.content_type or "", file.filename or "logo", "public")
    stored = StoredFile(**stored_data)
    db.add(stored)
    await db.flush()
    await put_raw(db, "logo_file_id", {"value": str(stored.id)})
    await write_audit(db, admin, "settings.logo", "stored_file", str(stored.id))
    return {"url": f"/api/media/{stored.id}"}


@router.get("/audit")
async def audit(admin: Admin = Depends(owner), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(200))).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "action": row.action,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "reason": row.reason,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


async def _material(db, material_id: uuid.UUID) -> Material:
    material = await db.get(Material, material_id)
    if material is None:
        raise AppError("not_found", "Материал не найден", 404)
    return material


async def _user(db, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError("not_found", "Пользователь не найден", 404)
    return user


async def _clear_recommended(db) -> None:
    rows = (await db.scalars(select(PackageTemplate).where(PackageTemplate.is_recommended.is_(True)))).all()
    for row in rows:
        row.is_recommended = False


async def _payment_rows(db, status, provider, limit: int = 200) -> list[dict]:
    stmt = (
        select(Payment, Order, User)
        .join(Order, Order.id == Payment.order_id)
        .join(User, User.id == Order.user_id)
        .order_by(Payment.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(Payment.status == status)
    if provider:
        stmt = stmt.where(Payment.provider == provider)
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": str(payment.id),
            "order_id": str(order.id),
            "status": payment.status,
            "provider": payment.provider,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
            "created_at": payment.created_at.isoformat(),
            "user_name": f"{user.first_name} {user.last_name or ''}".strip(),
            "telegram_id": user.telegram_id,
            "package": order.snapshot_title,
            "provider_payment_id": payment.provider_payment_id,
        }
        for payment, order, user in rows
    ]
