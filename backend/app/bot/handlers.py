"""Telegram bot commands. User-facing copy comes from editable templates."""

import logging
import uuid

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, PreCheckoutQuery, WebAppInfo
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.errors import AppError
from app.models import NotificationTemplate
from app.payments.service import fulfill_paid_order, validate_pre_checkout
from app.services.notifications import render_template
from app.services.settings_store import get_raw, text_setting

logger = logging.getLogger(__name__)
router = Router()

FALLBACK = {
    "bot_start": "Здравствуйте! Откройте базу знаний кнопкой ниже.",
    "bot_help": "Откройте приложение, выберите пакет разборов и изучайте материалы. Поддержка: {support}",
    "bot_paysupport": "Если оплата прошла, а пакет не появился, напишите в поддержку: {support}",
}


async def _text(code: str, values: dict | None = None) -> tuple[str, str]:
    async with SessionFactory() as session:
        template = await session.scalar(select(NotificationTemplate).where(NotificationTemplate.code == code))
        support = await text_setting(session, "support_contact")
        app_name = await text_setting(session, "app_name")
    merged = {"support": support or "поддержка", "app_name": app_name, **(values or {})}
    if template and template.is_active:
        return render_template(template.body, merged), template.title
    return render_template(FALLBACK.get(code, ""), merged), "Открыть базу знаний"


async def _keyboard() -> InlineKeyboardMarkup | None:
    settings = get_settings()
    async with SessionFactory() as session:
        support_url = (await get_raw(session, "support_url")).get("value") or ""
        open_title = "Открыть базу знаний"
        template = await session.scalar(select(NotificationTemplate).where(NotificationTemplate.code == "bot_open_button"))
        if template:
            open_title = template.title
        support_title = "Поддержка"
        support_template = await session.scalar(
            select(NotificationTemplate).where(NotificationTemplate.code == "bot_support_button")
        )
        if support_template:
            support_title = support_template.title
    buttons = []
    if settings.app_public_url:
        buttons.append([InlineKeyboardButton(text=open_title, web_app=WebAppInfo(url=settings.app_public_url))])
    if support_url:
        buttons.append([InlineKeyboardButton(text=support_title, url=support_url)])
    if not buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(CommandStart())
async def start(message: Message) -> None:
    name = message.from_user.first_name if message.from_user else ""
    text, _title = await _text("bot_start", {"first_name": name, "name_part": f", {name}" if name else ""})
    await message.answer(text, reply_markup=await _keyboard(), parse_mode="HTML")


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    text, _title = await _text("bot_help")
    await message.answer(text, reply_markup=await _keyboard(), parse_mode="HTML")


@router.message(Command("paysupport"))
async def paysupport(message: Message) -> None:
    text, _title = await _text("bot_paysupport")
    await message.answer(text, parse_mode="HTML")


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    async with SessionFactory() as session:
        ok, error = await validate_pre_checkout(
            session,
            payload=query.invoice_payload,
            currency=query.currency,
            total_amount=query.total_amount,
            telegram_user_id=query.from_user.id,
        )
    await query.answer(ok=ok, error_message=error)


@router.message(F.successful_payment)
async def successful_payment(message: Message) -> None:
    payment = message.successful_payment
    if payment is None or message.from_user is None:
        return
    try:
        order_id = uuid.UUID(payment.invoice_payload)
    except ValueError:
        logger.error("stars_payload_invalid")
        return
    async with SessionFactory() as session:
        try:
            await fulfill_paid_order(
                session,
                order_id=order_id,
                amount_minor=payment.total_amount,
                currency=payment.currency,
                provider="stars",
                provider_payment_id=payment.telegram_payment_charge_id,
                telegram_payment_charge_id=payment.telegram_payment_charge_id,
                event_key=f"stars:{payment.telegram_payment_charge_id}",
                event_type="successful_payment",
                payload={"currency": payment.currency, "total_amount": payment.total_amount},
            )
            await session.commit()
        except AppError as exc:
            await session.rollback()
            if exc.code == "amount_mismatch":
                logger.error("stars_amount_mismatch", extra={"order_id": str(order_id)})
                return
            logger.error("stars_fulfill_failed", extra={"code": exc.code})
            raise
