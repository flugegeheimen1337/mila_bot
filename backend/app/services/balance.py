"""Credit ledger.

The balance is the sum of remaining credits on packages that are still active.
There is no single balance column on the user. Spend the package that expires
soonest; if two expire together, spend the one purchased earlier.
Expired packages burn only their own remainder.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Admin, BalanceTransaction, Material, User, UserLibrary, UserPackage
from app.services.notifications import enqueue
from app.services.timeutil import add_calendar_months, format_local, utcnow


@dataclass
class OpenResult:
    already_owned: bool
    balance: int
    library_id: uuid.UUID
    package_id: uuid.UUID | None = None


async def sum_balance(session: AsyncSession, user_id: uuid.UUID, now=None) -> int:
    now = now or utcnow()
    value = await session.scalar(
        select(func.coalesce(func.sum(UserPackage.credits_remaining), 0)).where(
            UserPackage.user_id == user_id,
            UserPackage.status == "active",
            UserPackage.expires_at > now,
            UserPackage.credits_remaining > 0,
        )
    )
    return int(value or 0)


async def nearest_expiry(session: AsyncSession, user_id: uuid.UUID, now=None):
    now = now or utcnow()
    return await session.scalar(
        select(func.min(UserPackage.expires_at)).where(
            UserPackage.user_id == user_id,
            UserPackage.status == "active",
            UserPackage.expires_at > now,
            UserPackage.credits_remaining > 0,
        )
    )


async def expire_due_packages(session: AsyncSession, user_id: uuid.UUID | None, now=None) -> int:
    """Burn unused credits on due packages. Pass user_id=None to scan everyone."""

    now = now or utcnow()
    stmt = select(UserPackage).where(UserPackage.status == "active", UserPackage.expires_at <= now)
    if user_id is not None:
        stmt = stmt.where(UserPackage.user_id == user_id)
    stmt = stmt.with_for_update(skip_locked=user_id is None)
    packages = (await session.scalars(stmt)).all()
    burned = 0
    settings = get_settings()
    for package in packages:
        user = await session.get(User, package.user_id)
        remaining = package.credits_remaining
        if remaining > 0:
            session.add(
                BalanceTransaction(
                    user_id=package.user_id,
                    user_package_id=package.id,
                    type="expire_burn",
                    credits_delta=-remaining,
                    credits_after=0,
                    reason="Срок действия пакета истёк",
                    idempotency_key=f"burn:{package.id}",
                )
            )
            package.credits_remaining = 0
            burned += 1
            if user and user.notify_burn:
                balance = await sum_balance(session, package.user_id, now)
                await enqueue(
                    session,
                    template_code="notify_burn",
                    user=user,
                    values={
                        "package_title": package.snapshot_title,
                        "burned": remaining,
                        "balance": balance,
                        "expires_at": format_local(package.expires_at, settings.display_timezone),
                    },
                    dedupe_key=f"burn-notice:{package.id}",
                )
        package.status = "expired"
        package.updated_at = now
    await session.flush()
    return burned


async def list_active_packages(session: AsyncSession, user_id: uuid.UUID, now=None) -> list[UserPackage]:
    now = now or utcnow()
    rows = (
        await session.scalars(
            select(UserPackage)
            .where(UserPackage.user_id == user_id)
            .order_by(UserPackage.expires_at.asc(), UserPackage.purchased_at.asc())
        )
    ).all()
    return list(rows)


async def open_material(session: AsyncSession, user: User, material_id: uuid.UUID) -> OpenResult:
    now = utcnow()
    if user.is_blocked or user.is_erased:
        raise AppError("user_blocked", "Аккаунт заблокирован", 403)

    await session.scalar(select(User).where(User.id == user.id).with_for_update())
    material = await session.get(Material, material_id)
    if material is None:
        raise AppError("not_found", "Материал не найден", 404)

    existing = await session.scalar(
        select(UserLibrary).where(UserLibrary.user_id == user.id, UserLibrary.material_id == material.id)
    )
    if existing:
        return OpenResult(True, await sum_balance(session, user.id, now), existing.id)

    if material.status != "published":
        raise AppError("not_found", "Материал не найден", 404)

    await expire_due_packages(session, user.id, now)
    package = await session.scalar(
        select(UserPackage)
        .where(
            UserPackage.user_id == user.id,
            UserPackage.status == "active",
            UserPackage.credits_remaining > 0,
            UserPackage.expires_at > now,
        )
        .order_by(UserPackage.expires_at.asc(), UserPackage.purchased_at.asc(), UserPackage.id.asc())
        .limit(1)
        .with_for_update()
    )
    if package is None:
        raise AppError(
            "insufficient_balance",
            "Недостаточно разборов. Выберите пакет, чтобы открыть материал.",
            402,
        )

    package.credits_remaining -= 1
    package.updated_at = now
    if package.credits_remaining == 0:
        package.status = "exhausted"

    transaction = BalanceTransaction(
        user_id=user.id,
        user_package_id=package.id,
        material_id=material.id,
        type="debit_material",
        credits_delta=-1,
        credits_after=package.credits_remaining,
        reason=material.title,
        idempotency_key=f"open:{user.id}:{material.id}",
    )
    library = UserLibrary(
        user_id=user.id,
        material_id=material.id,
        user_package_id=package.id,
    )
    session.add(transaction)
    try:
        async with session.begin_nested():
            await session.flush()
            library.balance_transaction_id = transaction.id
            session.add(library)
            await session.flush()
    except IntegrityError as exc:
        raise AppError("already_open", "Материал уже открыт", 409) from exc

    return OpenResult(False, await sum_balance(session, user.id, now), library.id, package.id)


async def grant_package(
    session: AsyncSession,
    *,
    user: User,
    credits: int,
    duration_months: int,
    title: str,
    price_minor: int,
    currency: str,
    source: str,
    order_id: uuid.UUID | None,
    template_id: uuid.UUID | None,
    admin: Admin | None = None,
    reason: str = "",
    idempotency_key: str,
) -> UserPackage:
    now = utcnow()
    await session.scalar(select(User).where(User.id == user.id).with_for_update())
    package = UserPackage(
        user_id=user.id,
        package_template_id=template_id,
        order_id=order_id,
        source=source,
        purchased_at=now,
        activated_at=now,
        expires_at=add_calendar_months(now, duration_months),
        credits_total=credits,
        credits_remaining=credits,
        status="active",
        snapshot_title=title,
        snapshot_duration_months=duration_months,
        snapshot_price_minor=price_minor,
        snapshot_currency=currency,
    )
    session.add(package)
    await session.flush()
    session.add(
        BalanceTransaction(
            user_id=user.id,
            user_package_id=package.id,
            admin_id=admin.id if admin else None,
            type="credit_purchase" if source == "purchase" else "admin_adjustment",
            credits_delta=credits,
            credits_after=credits,
            reason=reason or title,
            idempotency_key=idempotency_key,
        )
    )
    await session.flush()
    return package


async def adjust_package(
    session: AsyncSession,
    *,
    admin: Admin,
    package: UserPackage,
    credits_delta: int,
    reason: str,
) -> UserPackage:
    now = utcnow()
    if package.status in {"expired", "refunded", "canceled"}:
        raise AppError("package_closed", "Закрытый пакет нельзя корректировать. Создайте новое начисление.", 409)
    if not reason or len(reason.strip()) < 3:
        raise AppError("reason_required", "Укажите причину корректировки", 422)
    await session.scalar(select(UserPackage).where(UserPackage.id == package.id).with_for_update())
    new_remaining = package.credits_remaining + credits_delta
    if new_remaining < 0:
        raise AppError("negative_balance", "Нельзя увести остаток пакета ниже нуля", 409)
    if credits_delta > 0:
        package.credits_total += credits_delta
    package.credits_remaining = new_remaining
    package.updated_at = now
    if package.credits_remaining == 0:
        package.status = "exhausted"
    elif package.expires_at > now:
        package.status = "active"
    session.add(
        BalanceTransaction(
            user_id=package.user_id,
            user_package_id=package.id,
            admin_id=admin.id,
            type="admin_adjustment",
            credits_delta=credits_delta,
            credits_after=package.credits_remaining,
            reason=reason.strip(),
            idempotency_key=f"adjust:{package.id}:{uuid.uuid4()}",
        )
    )
    return package


async def refund_package_credits(session: AsyncSession, package: UserPackage, admin: Admin, reason: str) -> int:
    """Remove only the unused remainder. Previously opened materials stay in the library."""

    now = utcnow()
    await session.scalar(select(UserPackage).where(UserPackage.id == package.id).with_for_update())
    remaining = package.credits_remaining
    if remaining > 0:
        session.add(
            BalanceTransaction(
                user_id=package.user_id,
                user_package_id=package.id,
                admin_id=admin.id,
                type="refund_adjustment",
                credits_delta=-remaining,
                credits_after=0,
                reason=reason,
                idempotency_key=f"refund:{package.id}",
            )
        )
        package.credits_remaining = 0
    package.status = "refunded"
    package.updated_at = now
    return remaining
