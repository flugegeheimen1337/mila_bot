"""Bot process. Polling is for development; production receives updates on the API webhook."""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo

from app.bot.handlers import router
from app.bot.preview import DESCRIPTION, SHORT_DESCRIPTION, greeting_card
from app.core.config import get_settings
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)
_bot: Bot | None = None
_dispatcher: Dispatcher | None = None


def get_bot() -> tuple[Bot, Dispatcher]:
    global _bot, _dispatcher
    settings = get_settings()
    if _dispatcher is None:
        _bot = Bot(token=settings.bot_token)
        _dispatcher = Dispatcher()
        _dispatcher.include_router(router)
    return _bot, _dispatcher  # type: ignore[return-value]


async def prepare(bot: Bot) -> None:
    settings = get_settings()
    info = await bot.get_webhook_info()
    expected = settings.webhook_url
    if info.url and info.url != expected:
        logger.warning("replacing_previous_webhook", extra={"previous_host": info.url.split("/")[2] if "://" in info.url else "set"})
        await bot.delete_webhook(drop_pending_updates=False)
    if settings.bot_mode == "webhook":
        if not expected or not settings.bot_webhook_secret:
            logger.error("webhook_mode_requires_domain_and_secret")
            return
        await bot.set_webhook(
            url=expected,
            secret_token=settings.bot_webhook_secret,
            drop_pending_updates=False,
            allowed_updates=["message", "pre_checkout_query"],
        )
    elif info.url:
        await bot.delete_webhook(drop_pending_updates=False)
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Открыть базу знаний"),
            BotCommand(command="help", description="Как пользоваться"),
            BotCommand(command="paysupport", description="Вопросы по оплате"),
        ]
    )
    if settings.app_public_url.startswith("https://"):
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="База знаний", web_app=WebAppInfo(url=settings.app_public_url))
        )
    try:
        description = DESCRIPTION
        from sqlalchemy import select

        from app.core.database import SessionFactory
        from app.models import NotificationTemplate
        from app.services.settings_store import text_setting

        async with SessionFactory() as session:
            template = await session.scalar(select(NotificationTemplate).where(NotificationTemplate.code == "bot_start"))
            app_name = await text_setting(session, "app_name")
        if template and template.is_active:
            description = greeting_card(template.body, app_name) or DESCRIPTION
        await bot.set_my_description(description=description)
        await bot.set_my_short_description(short_description=SHORT_DESCRIPTION)
    except Exception:
        logger.warning("bot_description_not_set")


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    if not settings.bot_token:
        logger.warning("bot_token_empty_idle")
        while True:
            await asyncio.sleep(3600)
    bot, dispatcher = get_bot()
    await prepare(bot)
    if settings.bot_mode == "webhook":
        logger.info("bot_webhook_configured")
        while True:
            await asyncio.sleep(3600)
    await dispatcher.start_polling(bot, allowed_updates=["message", "pre_checkout_query"])


if __name__ == "__main__":
    asyncio.run(main())
