"""Scheduler and notification sender in one small process."""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.logging import setup_logging
from app.models import User, UserPackage
from app.payments.providers import StarsClient
from app.services.balance import expire_due_packages
from app.services.notifications import NoticeSkipped, broadcast_requests, deliver_pending, enqueue
from app.services.settings_store import text_setting
from app.services.timeutil import format_local, utcnow

logger = logging.getLogger(__name__)


class BotSender:
    def __init__(self) -> None:
        settings = get_settings()
        self.client = StarsClient(settings.bot_token) if settings.bot_token else None

    async def send_message(self, telegram_id: int, text: str) -> None:
        if self.client is None:
            raise NoticeSkipped("Бот не настроен")
        # sendMessage is not a payment method; call it through the same guarded HTTP client.
        await self.client._call("sendMessage", {"chat_id": telegram_id, "text": text, "parse_mode": "HTML"})

    async def send_broadcast(self, telegram_id: int, text: str, media: list[dict]) -> None:
        if self.client is None:
            raise NoticeSkipped("Бот не настроен")
        calls = broadcast_requests(telegram_id, text, media)
        if not calls:
            raise NoticeSkipped("Пустая рассылка")
        for method, body in calls:
            await self.client._call(method, body, timeout=20 if method == "sendMessage" else 120)


async def schedule_expiry_notices(session) -> None:
    now = utcnow()
    rows = (
        await session.scalars(
            select(UserPackage).where(
                UserPackage.status == "active",
                UserPackage.credits_remaining > 0,
                UserPackage.expires_at > now,
                UserPackage.expires_at <= now + timedelta(days=7),
            )
        )
    ).all()
    timezone_name = await text_setting(session, "display_timezone")
    for package in rows:
        user = await session.get(User, package.user_id)
        if user is None or not user.notify_expiry:
            continue
        days = (package.expires_at - now).total_seconds() / 86400
        if days <= 1:
            code, label = "notify_expiry_1d", "1d"
        elif days <= 3:
            code, label = "notify_expiry_3d", "3d"
        else:
            code, label = "notify_expiry_7d", "7d"
        await enqueue(
            session,
            template_code=code,
            user=user,
            values={
                "package_title": package.snapshot_title,
                "credits": package.credits_remaining,
                "expires_at": format_local(package.expires_at, timezone_name),
            },
            dedupe_key=f"expiry:{package.id}:{label}",
        )


_synced_card = ""


async def sync_greeting_card() -> None:
    """Publish the editable start text to the empty-chat card. Telegram is reachable from this process."""

    global _synced_card
    settings = get_settings()
    if not settings.bot_token:
        return
    from app.bot.preview import DESCRIPTION, SHORT_DESCRIPTION, greeting_card
    from app.models import NotificationTemplate

    async with SessionFactory() as session:
        template = await session.scalar(select(NotificationTemplate).where(NotificationTemplate.code == "bot_start"))
        app_name = await text_setting(session, "app_name")
    text = greeting_card(template.body, app_name) if template and template.is_active else DESCRIPTION
    if not text or text == _synced_card:
        return
    from aiogram import Bot

    bot = Bot(token=settings.bot_token)
    try:
        await bot.set_my_description(description=text)
        await bot.set_my_short_description(short_description=SHORT_DESCRIPTION)
    finally:
        await bot.session.close()
    _synced_card = text


async def tick() -> None:
    async with SessionFactory() as session:
        burned = await expire_due_packages(session, None)
        await schedule_expiry_notices(session)
        await session.commit()
        if burned:
            logger.info("packages_expired", extra={"count": burned})
    async with SessionFactory() as session:
        sent = await deliver_pending(session, BotSender(), limit=20)
        await session.commit()
        if sent:
            logger.info("notifications_sent", extra={"count": sent})


async def main() -> None:
    setup_logging(get_settings().log_level)
    logger.info("worker_started")
    next_schedule = utcnow()
    while True:
        now = utcnow()
        try:
            if now >= next_schedule:
                async with SessionFactory() as session:
                    burned = await expire_due_packages(session, None)
                    await schedule_expiry_notices(session)
                    await session.commit()
                if burned:
                    logger.info("packages_expired", extra={"count": burned})
                await sync_greeting_card()
                next_schedule = now + timedelta(seconds=60)
            async with SessionFactory() as session:
                await deliver_pending(session, BotSender(), limit=20)
                await session.commit()
        except Exception:
            logger.exception("worker_tick_failed")
        await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
