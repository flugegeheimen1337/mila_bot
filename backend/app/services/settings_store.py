"""Editable application settings. Secrets never live in this table."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.content.legal_documents import LEGAL, needs_legal_refresh
from app.core.config import get_settings
from app.models import AppSetting
from app.services.timeutil import utcnow

SUPPORT_CONTACT = "baavsmp@gmail.com, +7 977 747-69-55"

SECRET_MARKERS = ("token", "secret", "password", "api_key")

DEFAULTS: dict[str, dict] = {
    "app_name": {"value": "BAAV CASEBOOK"},
    "app_subtitle": {
        "value": "Экспертная база знаний для специалистов в области трихологии и эстетической медицины"
    },
    "support_contact": {"value": ""},
    "support_url": {"value": ""},
    "logo_file_id": {"value": ""},
    "display_timezone": {"value": "Europe/Moscow"},
    "colors": {
        "bg": "#F7F4EF",
        "card": "#FFFDF9",
        "accent": "#502638",
        "accent_soft": "#E1ECEF",
        "text": "#292529",
        "muted": "#777177",
    },
    "fiscal": {
        "receipts_enabled": False,
        "vat_code": 1,
        "tax_system_code": None,
        "payment_mode": "full_payment",
        "payment_subject": "service",
        "receipt_item_name": "Доступ к пакету материалов базы знаний",
    },
}
DEFAULTS.update(LEGAL)

EDITABLE = set(DEFAULTS)


async def get_raw(session: AsyncSession, key: str) -> dict:
    row = await session.get(AppSetting, key)
    if row is None:
        return DEFAULTS.get(key, {})
    return row.value


async def ensure_customer_content(session: AsyncSession) -> None:
    """Publish the supplied legal texts and support contact when the database still has blanks."""

    for key, value in LEGAL.items():
        row = await session.get(AppSetting, key)
        if row is None:
            session.add(AppSetting(key=key, value=value, updated_at=utcnow()))
            continue
        current = row.value or {}
        if needs_legal_refresh(current.get("html")):
            row.value = value
            row.updated_at = utcnow()
    contact = await session.get(AppSetting, "support_contact")
    supplied = {"value": SUPPORT_CONTACT}
    if contact is None:
        session.add(AppSetting(key="support_contact", value=supplied, updated_at=utcnow()))
    elif not str((contact.value or {}).get("value") or "").strip():
        contact.value = supplied
        contact.updated_at = utcnow()


async def put_raw(session: AsyncSession, key: str, value: dict) -> None:
    if key not in EDITABLE or any(marker in key for marker in SECRET_MARKERS):
        from app.core.errors import AppError

        raise AppError("setting_forbidden", "Эту настройку нельзя менять из панели", 403)
    row = await session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value, updated_at=utcnow()))
    else:
        row.value = value
        row.updated_at = utcnow()


async def text_setting(session: AsyncSession, key: str) -> str:
    raw = await get_raw(session, key)
    value = raw.get("value")
    if value:
        return str(value)
    if key == "support_contact":
        return get_settings().support_contact
    if key == "display_timezone":
        return get_settings().display_timezone
    return str(DEFAULTS.get(key, {}).get("value", ""))


async def public_settings(session: AsyncSession) -> dict:
    settings = get_settings()
    colors = await get_raw(session, "colors")
    logo_id = (await get_raw(session, "logo_file_id")).get("value") or ""
    return {
        "app_name": await text_setting(session, "app_name"),
        "app_subtitle": await text_setting(session, "app_subtitle"),
        "support_contact": await text_setting(session, "support_contact"),
        "support_url": (await get_raw(session, "support_url")).get("value") or "",
        "logo_url": f"/api/media/{logo_id}" if logo_id else None,
        "bot_username": settings.bot_username,
        "display_timezone": await text_setting(session, "display_timezone"),
        "colors": colors,
        "features": {
            "mock_payments": settings.allow_mock_payments,
            "stars": settings.stars_enabled and bool(settings.bot_token),
            "yookassa": settings.yookassa_enabled and bool(settings.yookassa_shop_id and settings.yookassa_secret_key),
            "payhot": settings.payhot_enabled and bool(settings.payhot_api_key),
            "dev_login": settings.allow_dev_login,
        },
        "documents": [
            {"code": "terms", "title": (await get_raw(session, "legal_terms")).get("title") or "Согласие на обработку персональных данных"},
            {"code": "privacy", "title": (await get_raw(session, "legal_privacy")).get("title") or "Политика конфиденциальности"},
            {"code": "offer", "title": (await get_raw(session, "legal_offer")).get("title") or "Публичная оферта"},
        ],
    }
