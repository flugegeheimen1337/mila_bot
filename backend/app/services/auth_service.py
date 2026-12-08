"""User and admin sessions. Tokens are random and only their hashes are stored."""

import hmac

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import expiry_from_now, hash_token, new_token
from app.models import Admin, AdminSession, Role, User, UserSession
from app.services.timeutil import utcnow

DEMO_TELEGRAM_ID = 900000001


async def upsert_telegram_user(session: AsyncSession, profile: dict) -> User:
    telegram_id = int(profile["id"])
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    now = utcnow()
    if user is None:
        user = User(telegram_id=telegram_id, first_name=(profile.get("first_name") or "Гость")[:128])
        session.add(user)
    if not user.is_erased:
        user.username = (profile.get("username") or None)
        user.first_name = (profile.get("first_name") or user.first_name or "Гость")[:128]
        user.last_name = profile.get("last_name")
        photo = profile.get("photo_url")
        if isinstance(photo, str) and photo.startswith("https://"):
            user.photo_url = photo[:1000]
        user.language_code = (profile.get("language_code") or None)
    user.last_seen_at = now
    user.updated_at = now
    await session.flush()
    return user


async def issue_user_session(session: AsyncSession, user: User, user_agent: str | None) -> str:
    if user.is_blocked or user.is_erased:
        raise AppError("user_blocked", "Аккаунт заблокирован", 403)
    token = new_token()
    session.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=expiry_from_now(days=get_settings().session_days),
            user_agent=(user_agent or "")[:256] or None,
        )
    )
    return token


async def user_from_token(session: AsyncSession, token: str) -> User:
    row = await session.scalar(
        select(UserSession).where(UserSession.token_hash == hash_token(token), UserSession.revoked_at.is_(None))
    )
    if row is None or row.expires_at <= utcnow():
        raise AppError("unauthorized", "Нужно войти снова", 401)
    user = await session.get(User, row.user_id)
    if user is None or user.is_erased:
        raise AppError("unauthorized", "Нужно войти снова", 401)
    now = utcnow()
    if user.last_seen_at is None or (now - user.last_seen_at).total_seconds() > 900:
        user.last_seen_at = now
    return user


async def revoke_user_token(session: AsyncSession, token: str) -> None:
    row = await session.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if row is not None and row.revoked_at is None:
        row.revoked_at = utcnow()


async def _owner_role(session: AsyncSession) -> Role:
    role = await session.scalar(select(Role).where(Role.code == "owner"))
    if role is None:
        raise AppError("not_bootstrapped", "Роли администраторов ещё не созданы", 503)
    return role


async def ensure_admin_for_telegram(session: AsyncSession, profile: dict) -> Admin:
    settings = get_settings()
    telegram_id = int(profile["id"])
    if telegram_id not in settings.admin_ids:
        existing = await session.scalar(select(Admin).where(Admin.telegram_id == telegram_id, Admin.is_active.is_(True)))
        if existing is None:
            raise AppError("forbidden", "Нет доступа к административной панели", 403)
        return existing
    admin = await session.scalar(select(Admin).where(Admin.telegram_id == telegram_id))
    if admin is None:
        name = " ".join(part for part in [profile.get("first_name"), profile.get("last_name")] if part) or "Администратор"
        admin = Admin(role_id=(await _owner_role(session)).id, telegram_id=telegram_id, display_name=name[:128])
        session.add(admin)
        await session.flush()
    if not admin.is_active:
        raise AppError("forbidden", "Учётная запись администратора отключена", 403)
    return admin


async def issue_admin_session(session: AsyncSession, admin: Admin, user_agent: str | None) -> str:
    token = new_token()
    session.add(
        AdminSession(
            admin_id=admin.id,
            token_hash=hash_token(token),
            expires_at=expiry_from_now(hours=get_settings().admin_session_hours),
            user_agent=(user_agent or "")[:256] or None,
        )
    )
    return token


async def admin_from_token(session: AsyncSession, token: str) -> Admin:
    row = await session.scalar(
        select(AdminSession).where(AdminSession.token_hash == hash_token(token), AdminSession.revoked_at.is_(None))
    )
    if row is None or row.expires_at <= utcnow():
        raise AppError("unauthorized", "Нужно войти снова", 401)
    admin = await session.scalar(select(Admin).options(selectinload(Admin.role)).where(Admin.id == row.admin_id))
    if admin is None or not admin.is_active:
        raise AppError("unauthorized", "Нужно войти снова", 401)
    return admin


async def dev_user(session: AsyncSession) -> User:
    if not get_settings().allow_dev_login:
        raise AppError("not_found", "Не найдено", 404)
    return await upsert_telegram_user(
        session,
        {"id": DEMO_TELEGRAM_ID, "first_name": "Ангелина", "last_name": "Демо", "username": "demo_master"},
    )


async def dev_admin(session: AsyncSession, password: str) -> Admin:
    settings = get_settings()
    if not settings.allow_dev_login or not settings.admin_dev_password:
        raise AppError("not_found", "Не найдено", 404)
    if not hmac.compare_digest(password, settings.admin_dev_password):
        raise AppError("login_invalid", "Неверный пароль", 401)
    admin = await session.scalar(select(Admin).where(Admin.display_name == "Локальный администратор"))
    if admin is None:
        admin = Admin(
            role_id=(await _owner_role(session)).id,
            display_name="Локальный администратор",
        )
        session.add(admin)
        await session.flush()
    return admin
