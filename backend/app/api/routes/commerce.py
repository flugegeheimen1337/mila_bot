import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_payhot_client, get_stars_client, get_yookassa_client, limit_write
from app.api.present import material_card, order_brief, package_template, tags_for, user_package
from app.core.database import get_db
from app.core.errors import AppError
from app.models import (
    BalanceTransaction,
    Category,
    Material,
    Order,
    PackageTemplate,
    Payment,
    UserFavorite,
    UserLibrary,
)
from app.payments.payhot import eur_rub_rate, rub_kopecks_to_eur_cents
from app.payments.service import apply_payhot_payment, apply_remote_payment, confirm_mock, create_order
from app.core.config import get_settings
from app.services.balance import expire_due_packages, open_material
from app.services.catalog import apply_search, apply_sort
from app.services.timeutil import utcnow

router = APIRouter(tags=["commerce"])


class OrderIn(BaseModel):
    package_id: uuid.UUID
    provider: str = Field(pattern="^(mock|yookassa|stars|payhot)$")
    method: str | None = Field(default=None, pattern="^(bank_card|sbp|card|applepay|googlepay)$")
    email: str | None = None


class OpenOut(BaseModel):
    already_owned: bool
    balance: int
    library_id: str


@router.get("/packages")
async def packages(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(
            select(PackageTemplate).where(PackageTemplate.is_active.is_(True)).order_by(PackageTemplate.sort_order)
        )
    ).all()
    return {"items": [package_template(row) for row in rows]}


@router.post("/orders", dependencies=[Depends(limit_write)])
async def post_order(
    body: OrderIn,
    user=Depends(current_user),
    db: AsyncSession = Depends(get_db),
    yookassa=Depends(get_yookassa_client),
    stars=Depends(get_stars_client),
    payhot=Depends(get_payhot_client),
):
    template = await db.get(PackageTemplate, body.package_id)
    if template is None:
        raise AppError("not_found", "Пакет не найден", 404)
    email = (body.email or user.email or "").strip() or None
    if email:
        user.email = email
    order, payment = await create_order(
        db,
        user=user,
        template=template,
        provider=body.provider,
        method=body.method,
        email=email,
        yookassa=yookassa,
        stars=stars,
        payhot=payhot,
    )
    return order_brief(order, payment)


@router.get("/orders")
async def my_orders(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(100))
    ).all()
    payments = {
        row.order_id: row
        for row in (await db.scalars(select(Payment).where(Payment.order_id.in_([item.id for item in rows] or [uuid.uuid4()])))).all()
    }
    return {"items": [order_brief(row, payments.get(row.id)) for row in rows]}


@router.get("/orders/{order_id}")
async def my_order(order_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    order = await _own_order(db, user.id, order_id)
    payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
    return order_brief(order, payment)


@router.post("/payments/mock/{payment_id}/confirm", dependencies=[Depends(limit_write)])
async def mock_confirm(payment_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    result = await confirm_mock(db, payment_id, user)
    return {"status": result}


@router.get("/payments/payhot/quote")
async def payhot_quote(package_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    settings = get_settings()
    if not (settings.payhot_enabled and settings.payhot_api_key):
        raise AppError("provider_disabled", "Зарубежная оплата сейчас недоступна", 409)
    template = await db.get(PackageTemplate, package_id)
    if template is None or not template.is_active:
        raise AppError("not_found", "Пакет не найден", 404)
    rate = await eur_rub_rate()
    amount = rub_kopecks_to_eur_cents(template.price_rub_kopecks, rate)
    return {"amount_minor": amount, "currency": "EUR", "rate": str(rate)}


@router.post("/payments/payhot/sync")
async def payhot_sync(
    order_id: uuid.UUID,
    user=Depends(current_user),
    db: AsyncSession = Depends(get_db),
    payhot=Depends(get_payhot_client),
):
    """Return URL. The redirect is not proof; the payment is read from PayHot."""

    order = await _own_order(db, user.id, order_id)
    if order.provider != "payhot":
        raise AppError("provider_mismatch", "Это не платёж PayHot", 409)
    payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
    if payment is None or not payment.provider_payment_id:
        raise AppError("payment_missing", "Платёж ещё не создан", 409)
    remote = await payhot.get_payment(payment.provider_payment_id)
    try:
        result = await apply_payhot_payment(db, order, remote)
    except AppError as exc:
        if exc.code == "amount_mismatch":
            await _reject_amount(db, order, remote, "payhot")
            return {"status": "rejected"}
        raise
    return {"status": result, "order_status": order.status}


@router.post("/payments/yookassa/sync")
async def yookassa_sync(
    order_id: uuid.UUID,
    user=Depends(current_user),
    db: AsyncSession = Depends(get_db),
    yookassa=Depends(get_yookassa_client),
):
    """User return URL. The redirect itself is not proof; the payment is read from YooKassa."""

    order = await _own_order(db, user.id, order_id)
    if order.provider != "yookassa":
        raise AppError("provider_mismatch", "Это не платёж ЮKassa", 409)
    payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
    if payment is None or not payment.provider_payment_id:
        raise AppError("payment_missing", "Платёж ещё не создан", 409)
    remote = await yookassa.get_payment(payment.provider_payment_id)
    try:
        result = await apply_remote_payment(db, order, remote, "yookassa")
    except AppError as exc:
        if exc.code == "amount_mismatch":
            await _reject_amount(db, order, remote)
            return {"status": "rejected"}
        raise
    return {"status": result, "order_status": order.status}


@router.post("/materials/{material_id}/open", dependencies=[Depends(limit_write)])
async def open_route(material_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    result = await open_material(db, user, material_id)
    return {"already_owned": result.already_owned, "balance": result.balance, "library_id": str(result.library_id)}


@router.get("/library")
async def library(
    q: str | None = None,
    category: str | None = None,
    sort: str = Query(default="new", pattern="^(new|old)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    user=Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Material).join(UserLibrary, UserLibrary.material_id == Material.id).where(UserLibrary.user_id == user.id)
    if category:
        found = await db.scalar(select(Category).where(Category.slug == category))
        if found:
            from app.services.catalog import category_tree_ids

            stmt = stmt.where(Material.category_id.in_(await category_tree_ids(db, found.id)))
    if q:
        stmt = apply_search(stmt, q)
    total = int(await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (await db.scalars(apply_sort(stmt, sort).offset((page - 1) * page_size).limit(page_size))).all()
    ids = [row.id for row in rows]
    cat_rows = (
        await db.scalars(select(Category).where(Category.id.in_([row.category_id for row in rows] or [uuid.uuid4()])))
    ).all()
    categories = {row.id: row for row in cat_rows}
    tag_map = await tags_for(db, ids)
    return {
        "items": [material_card(row, categories.get(row.category_id), tag_map.get(row.id, []), True) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/favorites")
async def favorites(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(
            select(Material)
            .join(UserFavorite, UserFavorite.material_id == Material.id)
            .where(UserFavorite.user_id == user.id)
            .order_by(UserFavorite.created_at.desc())
        )
    ).all()
    return {"items": [{"id": str(row.id), "title": row.title, "title_en": row.title_en, "slug": row.slug} for row in rows]}


@router.post("/favorites/{material_id}")
async def add_favorite(material_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    material = await db.get(Material, material_id)
    if material is None or material.status != "published":
        owned = await db.scalar(
            select(UserLibrary).where(UserLibrary.user_id == user.id, UserLibrary.material_id == material_id)
        )
        if owned is None:
            raise AppError("not_found", "Материал не найден", 404)
    existing = await db.scalar(
        select(UserFavorite).where(UserFavorite.user_id == user.id, UserFavorite.material_id == material_id)
    )
    if existing is None:
        db.add(UserFavorite(user_id=user.id, material_id=material_id))
    return {"ok": True}


@router.delete("/favorites/{material_id}")
async def remove_favorite(material_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.scalar(
        select(UserFavorite).where(UserFavorite.user_id == user.id, UserFavorite.material_id == material_id)
    )
    if row is not None:
        await db.delete(row)
    return {"ok": True}


@router.get("/me/transactions")
async def transactions(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(
            select(BalanceTransaction).where(BalanceTransaction.user_id == user.id).order_by(BalanceTransaction.created_at.desc()).limit(200)
        )
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "type": row.type,
                "credits_delta": row.credits_delta,
                "credits_after": row.credits_after,
                "reason": row.reason,
                "material_id": str(row.material_id) if row.material_id else None,
                "package_id": str(row.user_package_id) if row.user_package_id else None,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/me/packages")
async def my_packages(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    await expire_due_packages(db, user.id, utcnow())
    from app.services.balance import list_active_packages

    rows = await list_active_packages(db, user.id)
    return {"items": [user_package(row) for row in rows]}


async def _own_order(db: AsyncSession, user_id, order_id: uuid.UUID) -> Order:
    order = await db.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise AppError("not_found", "Заказ не найден", 404)
    return order


async def _reject_amount(db, order, remote, provider: str = "yookassa") -> None:
    from app.models import PaymentEvent

    order_id = order.id
    remote_id = remote.get("id")
    status = remote.get("status")
    await db.rollback()
    db.add(
        PaymentEvent(
            order_id=order_id,
            provider=provider,
            event_key=f"{provider}:{remote_id}:amount_mismatch",
            event_type="amount_mismatch",
            payload={"status": status},
            status="failed",
            error="amount_mismatch",
        )
    )
