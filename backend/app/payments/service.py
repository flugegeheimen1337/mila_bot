"""Order fulfilment. Granting a package happens only inside this module."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Order, Payment, PaymentEvent, Refund, User, UserPackage
from app.payments.payhot import PAYHOT_METHODS, PayHotClient, eur_rub_rate, rub_kopecks_to_eur_cents
from app.payments.providers import StarsClient, YooKassaClient
from app.services.balance import grant_package, refund_package_credits, sum_balance
from app.services.money import rub_kopecks_to_value, rub_value_to_kopecks
from app.services.notifications import enqueue
from app.services.settings_store import get_raw, text_setting
from app.services.timeutil import format_local, utcnow


async def create_order(
    session: AsyncSession,
    *,
    user: User,
    template,
    provider: str,
    method: str | None,
    email: str | None,
    yookassa: YooKassaClient | None = None,
    stars: StarsClient | None = None,
    payhot: PayHotClient | None = None,
) -> tuple[Order, Payment]:
    settings = get_settings()
    if user.is_blocked or user.is_erased:
        raise AppError("user_blocked", "Аккаунт заблокирован", 403)
    if not template.is_active:
        raise AppError("package_inactive", "Этот пакет сейчас недоступен", 409)

    if provider == "mock":
        if not settings.allow_mock_payments:
            raise AppError("not_found", "Не найдено", 404)
        amount = template.price_rub_kopecks
        currency = "RUB"
    elif provider == "yookassa":
        if not (settings.yookassa_enabled and settings.yookassa_shop_id and settings.yookassa_secret_key):
            raise AppError("provider_disabled", "Оплата картой сейчас недоступна", 409)
        amount = template.price_rub_kopecks
        currency = "RUB"
    elif provider == "stars":
        if not (settings.stars_enabled and settings.bot_token):
            raise AppError("provider_disabled", "Оплата Stars сейчас недоступна", 409)
        amount = template.price_xtr
        currency = "XTR"
    elif provider == "payhot":
        if not (settings.payhot_enabled and settings.payhot_api_key):
            raise AppError("provider_disabled", "Зарубежная оплата сейчас недоступна", 409)
        if method not in PAYHOT_METHODS:
            raise AppError("method_unknown", "Этот способ зарубежной оплаты недоступен", 422)
        amount = rub_kopecks_to_eur_cents(template.price_rub_kopecks, await eur_rub_rate())
        currency = "EUR"
    else:
        raise AppError("provider_unknown", "Неизвестный способ оплаты", 400)

    if amount <= 0:
        raise AppError("price_not_set", "Стоимость пакета ещё не назначена", 409)

    order = Order(
        user_id=user.id,
        package_template_id=template.id,
        status="pending",
        provider=provider,
        amount_minor=amount,
        currency=currency,
        snapshot_title=template.title,
        snapshot_credits=template.credits_count,
        snapshot_duration_months=template.duration_months,
        customer_email=email,
        idempotency_key=f"order:{uuid.uuid4()}",
    )
    session.add(order)
    await session.flush()
    payment = Payment(
        order_id=order.id,
        provider=provider,
        status="pending",
        amount_minor=amount,
        currency=currency,
        idempotence_key=str(order.id),
    )
    session.add(payment)
    await session.flush()

    if provider == "mock":
        payment.provider_payment_id = f"mock_{payment.id}"
        payment.confirmation_url = f"{settings.app_public_url}/pay/mock/{payment.id}"
    elif provider == "stars":
        client = stars or StarsClient(settings.bot_token)
        payment.confirmation_url = await client.create_invoice_link(
            template.title,
            template.description or template.title,
            str(order.id),
            amount,
        )
    elif provider == "yookassa":
        client = yookassa or YooKassaClient(settings.yookassa_shop_id, settings.yookassa_secret_key)
        receipt = await _receipt(session, template.title, amount, email)
        created = await client.create_payment(
            order_id=str(order.id),
            amount_kopecks=amount,
            return_url=f"{settings.app_public_url}/pay/return?order_id={order.id}",
            description=f"Пакет {template.title}",
            idempotence_key=str(order.id),
            method=method,
            receipt=receipt,
        )
        payment.provider_payment_id = created["id"]
        payment.confirmation_url = created["confirmation_url"]
    elif provider == "payhot":
        client = payhot or PayHotClient(settings.payhot_api_key)
        created = await client.create_payment(
            order_id=str(order.id),
            customer_id=str(user.id),
            amount_minor=amount,
            method=method or "",
            return_url=f"{settings.app_public_url}/pay/return?order_id={order.id}",
        )
        payment.provider_payment_id = created["id"]
        payment.confirmation_url = created["confirmation_url"]
    payment.updated_at = utcnow()
    return order, payment


async def _receipt(session: AsyncSession, title: str, amount: int, email: str | None) -> dict | None:
    fiscal = await get_raw(session, "fiscal")
    if not fiscal.get("receipts_enabled"):
        return None
    if not email:
        raise AppError("email_required", "Для чека укажите email", 422)
    item_name = str(fiscal.get("receipt_item_name") or f"Пакет {title}")[:128]
    item = {
        "description": item_name,
        "quantity": "1.000",
        "amount": {"value": rub_kopecks_to_value(amount), "currency": "RUB"},
        "vat_code": int(fiscal.get("vat_code") or 1),
        "payment_mode": fiscal.get("payment_mode") or "full_payment",
        "payment_subject": fiscal.get("payment_subject") or "service",
    }
    receipt: dict = {"customer": {"email": email}, "items": [item], "internet": True}
    if fiscal.get("tax_system_code"):
        receipt["tax_system_code"] = int(fiscal["tax_system_code"])
    return receipt


async def fulfill_paid_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    amount_minor: int,
    currency: str,
    provider: str,
    provider_payment_id: str | None,
    telegram_payment_charge_id: str | None,
    event_key: str,
    event_type: str,
    payload: dict | None = None,
) -> str:
    existing = await session.scalar(select(PaymentEvent).where(PaymentEvent.event_key == event_key))
    if existing and existing.status in {"applied", "duplicate"}:
        return "duplicate"

    order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise AppError("order_not_found", "Заказ не найден", 404)
    if order.provider != provider:
        raise AppError("provider_mismatch", "Провайдер платежа не совпадает с заказом", 409)
    if order.amount_minor != amount_minor or order.currency != currency:
        raise AppError("amount_mismatch", "Сумма или валюта платежа не совпадает с заказом", 409)
    if order.status == "paid":
        await _event(session, order, None, provider, event_key, event_type, "duplicate", payload)
        return "duplicate"
    if order.status != "pending":
        raise AppError("order_not_pending", "Заказ нельзя оплатить в текущем статусе", 409)

    user = await session.get(User, order.user_id)
    if user is None or user.is_blocked or user.is_erased:
        raise AppError("user_unavailable", "Пользователь не может получить пакет", 409)

    now = utcnow()
    order.status = "paid"
    order.paid_at = now
    order.updated_at = now
    payment = await session.scalar(select(Payment).where(Payment.order_id == order.id).with_for_update())
    if payment is None:
        raise AppError("payment_missing", "Платёж заказа не найден", 409)
    if provider_payment_id and payment.provider_payment_id and payment.provider_payment_id != provider_payment_id:
        raise AppError("payment_mismatch", "Идентификатор платежа не совпадает", 409)
    payment.status = "succeeded"
    payment.provider_payment_id = provider_payment_id or payment.provider_payment_id
    payment.telegram_payment_charge_id = telegram_payment_charge_id
    payment.updated_at = now

    package = await grant_package(
        session,
        user=user,
        credits=order.snapshot_credits,
        duration_months=order.snapshot_duration_months,
        title=order.snapshot_title,
        price_minor=order.amount_minor,
        currency=order.currency,
        source="purchase",
        order_id=order.id,
        template_id=order.package_template_id,
        idempotency_key=f"purchase:{order.id}",
        reason="Оплата пакета",
    )
    await _event(session, order, payment, provider, event_key, event_type, "applied", payload)
    timezone_name = await text_setting(session, "display_timezone")
    balance = await sum_balance(session, user.id, now)
    await enqueue(
        session,
        template_code="notify_purchase",
        user=user,
        values={
            "package_title": package.snapshot_title,
            "credits": package.credits_total,
            "duration": _months(package.snapshot_duration_months),
            "expires_at": format_local(package.expires_at, timezone_name),
            "balance": balance,
        },
        dedupe_key=f"purchase:{order.id}",
    )
    return "applied"


async def mark_order_canceled(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    provider: str,
    event_key: str,
    payload: dict | None = None,
) -> str:
    order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise AppError("order_not_found", "Заказ не найден", 404)
    if order.status == "paid":
        await _event(session, order, None, provider, event_key, "canceled", "ignored", payload)
        return "ignored"
    if order.status == "pending":
        order.status = "canceled"
        order.updated_at = utcnow()
        payment = await session.scalar(select(Payment).where(Payment.order_id == order.id))
        if payment is not None:
            payment.status = "canceled"
            payment.updated_at = utcnow()
    await _event(session, order, None, provider, event_key, "canceled", "applied", payload)
    return "canceled"


async def confirm_mock(session: AsyncSession, payment_id: uuid.UUID, user: User) -> str:
    if not get_settings().allow_mock_payments:
        raise AppError("not_found", "Не найдено", 404)
    payment = await session.get(Payment, payment_id)
    if payment is None or payment.provider != "mock":
        raise AppError("not_found", "Платёж не найден", 404)
    order = await session.get(Order, payment.order_id)
    if order is None or order.user_id != user.id:
        raise AppError("not_found", "Платёж не найден", 404)
    return await fulfill_paid_order(
        session,
        order_id=order.id,
        amount_minor=order.amount_minor,
        currency=order.currency,
        provider="mock",
        provider_payment_id=payment.provider_payment_id,
        telegram_payment_charge_id=None,
        event_key=f"mock:{payment.id}:succeeded",
        event_type="mock_succeeded",
        payload={"payment_id": str(payment.id)},
    )


async def apply_remote_payment(session: AsyncSession, order: Order, remote: dict, provider: str) -> str:
    if not _remote_matches(order, remote):
        raise AppError("amount_mismatch", "Сумма или валюта платежа не совпадает с заказом", 409)
    status = remote.get("status")
    event_key = f"{provider}:{remote.get('id')}:{status}"
    if status == "succeeded":
        return await fulfill_paid_order(
            session,
            order_id=order.id,
            amount_minor=order.amount_minor,
            currency=order.currency,
            provider=provider,
            provider_payment_id=str(remote.get("id")),
            telegram_payment_charge_id=None,
            event_key=event_key,
            event_type="payment.succeeded",
            payload={"id": remote.get("id"), "status": status},
        )
    if status == "canceled":
        return await mark_order_canceled(
            session,
            order_id=order.id,
            provider=provider,
            event_key=event_key,
            payload={"id": remote.get("id"), "status": status},
        )
    await _event(session, order, None, provider, event_key, str(status), "ignored", {"status": status})
    return "ignored"


async def apply_payhot_payment(session: AsyncSession, order: Order, remote: dict) -> str:
    if not _payhot_matches(order, remote):
        raise AppError("amount_mismatch", "Сумма или валюта платежа не совпадает с заказом", 409)
    status = remote.get("status")
    event_key = f"payhot:{remote.get('id')}:{status}"
    if status == "succeeded":
        return await fulfill_paid_order(
            session,
            order_id=order.id,
            amount_minor=order.amount_minor,
            currency=order.currency,
            provider="payhot",
            provider_payment_id=str(remote.get("id")),
            telegram_payment_charge_id=None,
            event_key=event_key,
            event_type="payment.succeeded",
            payload={"id": remote.get("id"), "status": status},
        )
    if status in {"failed", "cancelled", "canceled"}:
        return await mark_order_canceled(
            session,
            order_id=order.id,
            provider="payhot",
            event_key=event_key,
            payload={"id": remote.get("id"), "status": status},
        )
    await _event(session, order, None, "payhot", event_key, str(status), "ignored", {"status": status})
    return "pending" if order.status == "pending" else "ignored"


def _payhot_matches(order: Order, remote: dict) -> bool:
    return (
        remote.get("currency") == order.currency == "EUR"
        and remote.get("amount_minor") == order.amount_minor
        and str(remote.get("merchant_order_reference")) == str(order.id)
    )


def _remote_matches(order: Order, remote: dict) -> bool:
    amount = remote.get("amount") or {}
    try:
        minor = rub_value_to_kopecks(str(amount.get("value")))
    except Exception:
        return False
    metadata = remote.get("metadata") or {}
    return (
        amount.get("currency") == order.currency
        and minor == order.amount_minor
        and str(metadata.get("order_id")) == str(order.id)
    )


async def validate_pre_checkout(session: AsyncSession, *, payload: str, currency: str, total_amount: int, telegram_user_id: int) -> tuple[bool, str | None]:
    try:
        order_id = uuid.UUID(payload)
    except ValueError:
        return False, "Счёт не найден. Откройте оплату ещё раз."
    order = await session.get(Order, order_id)
    if order is None or order.status != "pending" or order.provider != "stars":
        return False, "Заказ недоступен. Откройте оплату ещё раз."
    user = await session.get(User, order.user_id)
    if user is None or user.telegram_id != telegram_user_id:
        return False, "Заказ оформлен другим пользователем."
    if currency != "XTR" or total_amount != order.amount_minor:
        return False, "Сумма заказа изменилась. Откройте оплату ещё раз."
    return True, None


async def refund_order(
    session: AsyncSession,
    *,
    order: Order,
    admin,
    reason: str,
    acknowledge_spent: bool,
    stars: StarsClient | None = None,
    yookassa: YooKassaClient | None = None,
) -> Refund:
    if order.status != "paid":
        raise AppError("order_not_paid", "Возврат доступен только для оплаченного заказа", 409)
    if not reason or len(reason.strip()) < 3:
        raise AppError("reason_required", "Укажите причину возврата", 422)
    package = await session.scalar(select(UserPackage).where(UserPackage.order_id == order.id))
    if package is None:
        raise AppError("package_missing", "Пакет заказа не найден", 409)
    spent = package.credits_total - package.credits_remaining
    if spent > 0 and not acknowledge_spent:
        raise AppError(
            "spent_credits",
            "Часть разборов уже использована. Подтвердите возврат только неиспользованного остатка.",
            409,
            {"credits_spent": spent, "credits_remaining": package.credits_remaining},
        )
    payment = await session.scalar(select(Payment).where(Payment.order_id == order.id))
    if payment is None:
        raise AppError("payment_missing", "Платёж заказа не найден", 409)

    provider_refund_id = None
    settings = get_settings()
    if order.provider == "yookassa" and payment.provider_payment_id:
        client = yookassa or YooKassaClient(settings.yookassa_shop_id, settings.yookassa_secret_key)
        remote = await client.create_refund(payment.provider_payment_id, order.amount_minor, str(uuid.uuid4()))
        if remote.get("status") not in {"succeeded", "pending"}:
            raise AppError("provider_rejected", "ЮKassa не приняла возврат", 502)
        provider_refund_id = remote.get("id")
        if remote.get("status") != "succeeded":
            raise AppError("refund_pending", "ЮKassa ещё проводит возврат. Повторите проверку позже.", 409)
    elif order.provider == "stars":
        if not payment.telegram_payment_charge_id:
            raise AppError("charge_missing", "Нет идентификатора платежа Stars", 409)
        user = await session.get(User, order.user_id)
        client = stars or StarsClient(settings.bot_token)
        await client.refund(user.telegram_id, payment.telegram_payment_charge_id)
        provider_refund_id = payment.telegram_payment_charge_id
    elif order.provider == "mock":
        if not settings.allow_mock_payments:
            raise AppError("not_found", "Не найдено", 404)
        provider_refund_id = f"mock_refund_{payment.id}"
    elif order.provider == "payhot":
        raise AppError(
            "refund_in_cabinet",
            "Деньги по зарубежной оплате возвращаются в кабинете PayHot. После этого скорректируйте баланс отдельно.",
            409,
        )
    else:
        raise AppError("provider_unknown", "Возврат для этого провайдера не настроен", 409)

    adjusted = await refund_package_credits(session, package, admin, reason.strip())
    order.status = "refunded"
    order.updated_at = utcnow()
    payment.status = "refunded"
    payment.updated_at = utcnow()
    refund = Refund(
        payment_id=payment.id,
        order_id=order.id,
        user_id=order.user_id,
        admin_id=admin.id,
        amount_minor=order.amount_minor,
        currency=order.currency,
        status="completed",
        reason=reason.strip(),
        acknowledge_spent=acknowledge_spent,
        credits_spent=spent,
        credits_adjusted=adjusted,
        provider_refund_id=provider_refund_id,
    )
    session.add(refund)
    await _event(
        session,
        order,
        payment,
        order.provider,
        f"refund:{order.id}",
        "refund",
        "applied",
        {"credits_adjusted": adjusted, "credits_spent": spent},
    )
    return refund


async def _event(session, order, payment, provider, event_key, event_type, status, payload) -> None:
    existing = await session.scalar(select(PaymentEvent).where(PaymentEvent.event_key == event_key))
    if existing:
        return
    session.add(
        PaymentEvent(
            payment_id=payment.id if payment else None,
            order_id=order.id if order else None,
            provider=provider,
            event_key=event_key,
            event_type=event_type,
            payload=payload or {},
            status=status,
            processed_at=utcnow(),
        )
    )


def _months(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        word = "месяц"
    elif count % 10 in {2, 3, 4} and count % 100 not in {12, 13, 14}:
        word = "месяца"
    else:
        word = "месяцев"
    return f"{count} {word}"
