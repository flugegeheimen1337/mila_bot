from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_payhot_client, get_yookassa_client
from app.core.database import get_db
from app.core.errors import AppError
from app.core.rate_limit import get_redis
from app.models import PaymentEvent
from app.core.config import get_settings
from app.payments.payhot import payhot_payment_id, verify_payhot_signature
from app.payments.service import apply_payhot_payment, apply_remote_payment
from app.services.sanitize import sanitize_html
from app.services.settings_store import get_raw, public_settings

router = APIRouter(tags=["public"])


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    await db.execute(text("SELECT 1"))
    redis_ok = False
    try:
        redis_ok = bool(await get_redis().ping())
    except Exception:
        redis_ok = False
    body = {"status": "ok" if redis_ok else "degraded", "database": "ok", "redis": "ok" if redis_ok else "down"}
    return JSONResponse(body, status_code=200 if redis_ok else 503)


@router.get("/settings/public")
async def settings_public(db: AsyncSession = Depends(get_db)):
    return await public_settings(db)


@router.get("/legal/{code}")
async def legal(code: str, db: AsyncSession = Depends(get_db)):
    key = {"terms": "legal_terms", "privacy": "legal_privacy", "offer": "legal_offer"}.get(code)
    if key is None:
        raise AppError("not_found", "Документ не найден", 404)
    raw = await get_raw(db, key)
    return {"code": code, "title": raw.get("title") or code, "html": sanitize_html(raw.get("html") or "")}


@router.post("/payments/yookassa/webhook")
async def yookassa_webhook(request: Request, db: AsyncSession = Depends(get_db), yookassa=Depends(get_yookassa_client)):
    """Notification entry point. The body is not trusted; the payment is loaded from the API."""

    try:
        body = await request.json()
    except Exception as exc:
        raise AppError("bad_payload", "Некорректное уведомление", 400) from exc
    obj = body.get("object") or {}
    payment_id = obj.get("id")
    if not payment_id:
        return {"status": "ignored"}
    remote = await yookassa.get_payment(str(payment_id))
    metadata = remote.get("metadata") or {}
    order_id = metadata.get("order_id")
    if not order_id:
        return {"status": "ignored"}
    from uuid import UUID

    from app.models import Order

    try:
        order = await db.get(Order, UUID(str(order_id)))
    except ValueError:
        return {"status": "ignored"}
    if order is None:
        return {"status": "ignored"}
    try:
        result = await apply_remote_payment(db, order, remote, "yookassa")
    except AppError as exc:
        if exc.code != "amount_mismatch":
            raise
        remote_id = remote.get("id")
        await db.rollback()
        event_key = f"yookassa:{remote_id}:amount_mismatch"
        exists = await db.scalar(select(PaymentEvent).where(PaymentEvent.event_key == event_key))
        if exists is None:
            db.add(
                PaymentEvent(
                    provider="yookassa",
                    event_key=event_key,
                    event_type="amount_mismatch",
                    payload={"status": remote.get("status")},
                    status="failed",
                    error="amount_mismatch",
                )
            )
        return {"status": "rejected"}
    return {"status": result}


@router.post("/payments/payhot/webhook")
async def payhot_webhook(request: Request, db: AsyncSession = Depends(get_db), payhot=Depends(get_payhot_client)):
    """Signed notification. The body is not trusted until the payment is read from PayHot."""

    settings = get_settings()
    if not settings.payhot_webhook_secret:
        raise AppError("provider_not_configured", "Подпись PayHot ещё не настроена", 503)
    raw = await request.body()
    signature = request.headers.get("payhot-signature", "")
    if not verify_payhot_signature(signature, raw, settings.payhot_webhook_secret):
        raise AppError("forbidden", "Неверная подпись PayHot", 403)
    try:
        body = await request.json()
    except Exception as exc:
        raise AppError("bad_payload", "Некорректное уведомление", 400) from exc
    if not isinstance(body, dict):
        raise AppError("bad_payload", "Некорректное уведомление", 400)
    payment_id = payhot_payment_id(body)
    if not payment_id:
        return {"success": True}
    remote = await payhot.get_payment(payment_id)
    order_ref = remote.get("merchant_order_reference")
    if not order_ref:
        return {"success": True}
    from uuid import UUID

    from app.models import Order

    try:
        order = await db.get(Order, UUID(str(order_ref)))
    except ValueError:
        return {"success": True}
    if order is None or order.provider != "payhot":
        return {"success": True}
    try:
        await apply_payhot_payment(db, order, remote)
    except AppError as exc:
        if exc.code != "amount_mismatch":
            raise
        await db.rollback()
        event_key = f"payhot:{remote.get('id')}:amount_mismatch"
        exists = await db.scalar(select(PaymentEvent).where(PaymentEvent.event_key == event_key))
        if exists is None:
            db.add(
                PaymentEvent(
                    provider="payhot",
                    event_key=event_key,
                    event_type="amount_mismatch",
                    payload={"status": remote.get("status")},
                    status="failed",
                    error="amount_mismatch",
                )
            )
    return {"success": True}


@router.post("/bot/webhook")
async def telegram_webhook(request: Request):
    """Receives Bot API updates when BOT_MODE=webhook. Polling mode keeps this closed."""

    import hmac

    from app.bot.runner import get_bot
    from app.core.config import get_settings

    settings = get_settings()
    if settings.bot_mode != "webhook" or not settings.bot_token:
        raise AppError("not_found", "Не найдено", 404)
    if settings.bot_webhook_secret:
        secret = request.headers.get("x-telegram-bot-api-secret-token", "")
        if not hmac.compare_digest(secret, settings.bot_webhook_secret):
            raise AppError("forbidden", "Неверная подпись webhook", 403)
    bot, dispatcher = get_bot()
    await dispatcher.feed_raw_update(bot, await request.json())
    return {"ok": True}
