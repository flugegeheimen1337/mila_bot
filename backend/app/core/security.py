"""Telegram authentication and session tokens.

Mini App initData and the Login Widget use different HMAC secrets.
Neither client-supplied profile field is trusted before the signature check.
"""

import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl

from app.core.config import get_settings
from app.core.errors import AppError


def _secret() -> str:
    return get_settings().session_secret


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(f"{_secret()}:{token}".encode()).hexdigest()


def expiry_from_now(*, days: int = 0, hours: int = 0) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days, hours=hours)


def _check_auth_date(auth_date: int) -> None:
    now = int(time.time())
    settings = get_settings()
    if auth_date > now + 60:
        raise AppError("auth_date_invalid", "Дата авторизации Telegram некорректна", 401)
    if now - auth_date > settings.auth_max_age_seconds:
        raise AppError("auth_date_expired", "Срок авторизации Telegram истёк. Откройте приложение ещё раз", 401)


def verify_init_data(init_data: str) -> dict:
    """Validate Telegram WebApp initData. Raises AppError on any failure."""

    token = get_settings().bot_token
    if not token:
        raise AppError("bot_not_configured", "Telegram-бот не настроен", 503)
    if not init_data or len(init_data) > 4096:
        raise AppError("init_data_invalid", "Некорректные данные Telegram", 401)

    parsed = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise AppError("init_data_invalid", "Подпись Telegram отсутствует", 401)

    data_check = "\n".join(f"{key}={parsed[key]}" for key in sorted(parsed))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise AppError("init_data_invalid", "Подпись Telegram не прошла проверку", 401)

    try:
        auth_date = int(parsed.get("auth_date", "0"))
    except ValueError as exc:
        raise AppError("init_data_invalid", "Некорректная дата авторизации", 401) from exc
    _check_auth_date(auth_date)

    user_raw = parsed.get("user")
    if not user_raw:
        raise AppError("init_data_invalid", "В данных Telegram нет пользователя", 401)
    try:
        user = json.loads(user_raw)
    except json.JSONDecodeError as exc:
        raise AppError("init_data_invalid", "Профиль Telegram не читается", 401) from exc
    if "id" not in user:
        raise AppError("init_data_invalid", "В профиле Telegram нет идентификатора", 401)
    user["auth_date"] = auth_date
    return user


def verify_login_widget(data: dict) -> dict:
    """Validate Telegram Login Widget payload."""

    token = get_settings().bot_token
    if not token:
        raise AppError("bot_not_configured", "Telegram-бот не настроен", 503)
    received_hash = str(data.get("hash") or "")
    if not received_hash:
        raise AppError("login_invalid", "Подпись Telegram отсутствует", 401)

    pairs = []
    for key in sorted(data):
        if key == "hash" or data[key] is None:
            continue
        pairs.append(f"{key}={data[key]}")
    data_check = "\n".join(pairs)
    secret = hashlib.sha256(token.encode()).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise AppError("login_invalid", "Подпись Telegram не прошла проверку", 401)
    try:
        auth_date = int(data["auth_date"])
        telegram_id = int(data["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AppError("login_invalid", "Данные Telegram неполные", 401) from exc
    _check_auth_date(auth_date)
    return {
        "id": telegram_id,
        "first_name": str(data.get("first_name") or ""),
        "last_name": data.get("last_name"),
        "username": data.get("username"),
        "photo_url": data.get("photo_url"),
        "auth_date": auth_date,
    }
