"""Runtime configuration.

Secrets come from the environment. Production refuses to boot without a session
secret and never enables the mock payment provider, even if the flag is set.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def mock_payments_allowed(app_env: str, enabled: bool) -> bool:
    """Mock payments are a local development tool and are hard-disabled in production."""

    return app_env != "production" and enabled


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_domain: str = ""
    api_domain: str = ""
    admin_domain: str = ""
    app_public_url: str = "http://localhost:8080"
    admin_public_url: str = "http://localhost:8081"
    bot_token: str = ""
    bot_username: str = ""
    bot_mode: str = "polling"
    bot_webhook_secret: str = ""
    database_url: str = "postgresql+psycopg://baav:baav@127.0.0.1:5432/baav"
    redis_url: str = "redis://127.0.0.1:6379/0"
    jwt_secret: str = ""
    admin_telegram_ids: str = ""
    admin_dev_password: str = ""
    yookassa_shop_id: str = ""
    yookassa_secret_key: str = ""
    yookassa_enabled: bool = False
    payhot_api_key: str = ""
    payhot_webhook_secret: str = ""
    payhot_enabled: bool = False
    stars_enabled: bool = False
    mock_payments_enabled: bool = True
    storage_path: str = "./var/storage"
    support_contact: str = ""
    log_level: str = "INFO"
    session_days: int = 30
    admin_session_hours: int = 12
    auth_max_age_seconds: int = 86400
    trust_proxy: bool = False
    cors_origins: str = ""
    max_image_bytes: int = 10 * 1024 * 1024
    max_video_bytes: int = 100 * 1024 * 1024
    display_timezone: str = "Europe/Moscow"

    run_migrations: bool = Field(default=False, validation_alias="RUN_MIGRATIONS")

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def session_secret(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        if self.is_production:
            raise RuntimeError("JWT_SECRET is required in production")
        return "dev-only-session-secret"

    @property
    def allow_mock_payments(self) -> bool:
        return mock_payments_allowed(self.app_env, self.mock_payments_enabled)

    @property
    def allow_dev_login(self) -> bool:
        return not self.is_production

    @property
    def admin_ids(self) -> set[int]:
        values: set[int] = set()
        for part in self.admin_telegram_ids.split(","):
            part = part.strip()
            if part:
                values.add(int(part))
        return values

    @property
    def webhook_url(self) -> str:
        if not self.api_domain:
            return ""
        return f"https://{self.api_domain}/api/bot/webhook"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [
            "http://localhost:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:5174",
            "http://localhost:8080",
            "http://localhost:8081",
        ]
        for value in (self.app_public_url, self.admin_public_url, self.cors_origins):
            for item in value.split(","):
                item = item.strip().rstrip("/")
                if item and item not in origins:
                    origins.append(item)
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
