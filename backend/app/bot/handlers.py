"""Telegram bot commands. User-facing copy comes from editable templates."""

import logging
import uuid
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.errors import AppError
from app.models import NotificationTemplate
from app.payments.service import fulfill_paid_order, validate_pre_checkout
from app.services.auth_service import approve_bot_login, upsert_telegram_user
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
    open_button = site_button(settings.app_public_url, open_title)
    if open_button is not None:
        buttons.append([open_button])
    if support_url:
        buttons.append([InlineKeyboardButton(text=support_title, url=support_url)])
    if not buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def site_button(url: str, title: str) -> InlineKeyboardButton | None:
    """Telegram accepts a Mini App button only for https. An http address is an ordinary link."""
    cleaned = url.strip()
    if cleaned.startswith("https://"):
        return InlineKeyboardButton(text=title, web_app=WebAppInfo(url=cleaned))
    if cleaned.startswith("http://"):
        return InlineKeyboardButton(text=title, url=cleaned)
    return None


def _with_site_link(text: str) -> str:
    url = get_settings().app_public_url.strip()
    if not url.startswith("http"):
        return text
    safe = escape(url, quote=True)
    return f'{text}\n\n<a href="{safe}">Открыть базу знаний</a>'


async def _remember(message: Message) -> None:
    user = message.from_user
    if user is None:
        return
    logger.info("bot_user telegram_id=%s", user.id)
    async with SessionFactory() as session:
        await upsert_telegram_user(
            session,
            {
                "id": user.id,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "username": user.username,
                "language_code": user.language_code,
            },
        )
        await session.commit()


async def _answer(message: Message, text: str, keyboard: InlineKeyboardMarkup | None) -> None:
    """Drop a reply keyboard left by the previous bot, then attach the current inline button."""
    try:
        sent = await message.answer(text, reply_markup=ReplyKeyboardRemove(), parse_mode="HTML")
    except TelegramBadRequest:
        logger.warning("bot_reply_without_keyboard")
        await message.answer(text, parse_mode="HTML")
        return
    if keyboard is None:
        return
    try:
        await sent.edit_reply_markup(reply_markup=keyboard)
    except TelegramBadRequest:
        logger.warning("bot_inline_keyboard_failed")
        await message.answer("Открыть базу можно кнопкой ниже.", reply_markup=keyboard)


async def _reply(message: Message, text: str) -> None:
    await _answer(message, _with_site_link(text), await _keyboard())


@router.message(CommandStart())
async def start(message: Message, command: CommandObject) -> None:
    args = (command.args or "").strip()
    if len(args) > 8 and args[0] in {"u", "a"}:
        await _confirm_browser_login(message, "admin" if args[0] == "a" else "user", args[1:])
        return
    await _remember(message)
    name = message.from_user.first_name if message.from_user else ""
    text, _title = await _text("bot_start", {"first_name": name, "name_part": f", {name}" if name else ""})
    await _reply(message, text)


async def _confirm_browser_login(message: Message, purpose: str, code: str) -> None:
    user = message.from_user
    if user is None:
        return
    async with SessionFactory() as session:
        try:
            await approve_bot_login(
                session,
                code,
                {
                    "id": user.id,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "username": user.username,
                    "language_code": user.language_code,
                },
                purpose,
            )
            await session.commit()
        except AppError as exc:
            await session.rollback()
            await _answer(message, exc.message, None)
            return
    if purpose == "admin":
        await _answer(message, "Вход в панель подтверждён. Вернитесь в браузер — страница откроется сама.", None)
        return
    await _answer(message, "Вход подтверждён. Вернитесь на страницу — она откроется сама.", None)


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    await _remember(message)
    text, _title = await _text("bot_help")
    await _reply(message, text)


@router.message(Command("paysupport"))
async def paysupport(message: Message) -> None:
    await _remember(message)
    text, _title = await _text("bot_paysupport")
    await _reply(message, text)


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


@router.message()
async def replace_legacy_menu(message: Message) -> None:
    """Any old reply-keyboard button sends its label as a message. Answer and remove that menu."""
    await _remember(message)
    name = message.from_user.first_name if message.from_user else ""
    text, _title = await _text("bot_start", {"first_name": name, "name_part": f", {name}" if name else ""})
    await _reply(message, text)
