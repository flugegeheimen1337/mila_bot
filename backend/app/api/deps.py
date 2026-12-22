from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.models import Admin
from app.payments.payhot import PayHotClient
from app.payments.providers import StarsClient, YooKassaClient
from app.services.auth_service import admin_from_token, user_from_token

ROLE_PERMISSIONS = {
    "editor": {"content", "notifications"},
    "support": {"users_read", "payments_read"},
    "owner": {"content", "notifications", "users_read", "payments_read", "finance", "settings"},
}


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError("unauthorized", "Нужно войти снова", 401)
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise AppError("unauthorized", "Нужно войти снова", 401)
    return token


async def current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await user_from_token(db, bearer(authorization))


async def current_admin(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Admin:
    return await admin_from_token(db, bearer(authorization))


def require_any(*permissions: str):
    async def dependency(admin: Admin = Depends(current_admin)) -> Admin:
        code = admin.role.code if admin.role else ""
        if code == "owner":
            return admin
        allowed = ROLE_PERMISSIONS.get(code, set())
        if not set(permissions).intersection(allowed):
            raise AppError("forbidden", "Недостаточно прав", 403)
        return admin

    return dependency


def get_yookassa_client() -> YooKassaClient:
    settings = get_settings()
    return YooKassaClient(settings.yookassa_shop_id, settings.yookassa_secret_key)


def get_stars_client() -> StarsClient:
    return StarsClient(get_settings().bot_token)


def get_payhot_client() -> PayHotClient:
    return PayHotClient(get_settings().payhot_api_key)


async def limit_auth(request: Request) -> None:
    await enforce_rate_limit(f"rl:auth:{client_ip(request)}", 20, 60)


async def limit_login_poll(request: Request) -> None:
    await enforce_rate_limit(f"rl:loginpoll:{client_ip(request)}", 40, 60)


async def limit_write(request: Request) -> None:
    await enforce_rate_limit(f"rl:write:{client_ip(request)}", 60, 60)
