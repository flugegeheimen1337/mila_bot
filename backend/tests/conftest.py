import os
from pathlib import Path

os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "postgresql+psycopg://baav:baav@127.0.0.1:5432/baav_test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6379/1"
os.environ["JWT_SECRET"] = "test-session-secret"
os.environ["BOT_TOKEN"] = "123456789:AAEtestTokenForUnitTestsOnly"
os.environ["BOT_USERNAME"] = "baav_test_bot"
os.environ["ADMIN_DEV_PASSWORD"] = "test-admin-password"
os.environ["MOCK_PAYMENTS_ENABLED"] = "true"
os.environ["STARS_ENABLED"] = "false"
os.environ["YOOKASSA_ENABLED"] = "false"
os.environ["STORAGE_PATH"] = "/tmp/baav-test-storage"
os.environ["APP_PUBLIC_URL"] = "http://localhost:8080"

Path("/tmp/baav-test-storage").mkdir(parents=True, exist_ok=True)

import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.database import SessionFactory
from app.core.rate_limit import get_redis
from app.main import app
from app.seed import bootstrap


@pytest_asyncio.fixture(scope="session", autouse=True)
async def migrated():
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    yield


async def reset() -> None:
    async with SessionFactory() as session:
        await session.execute(
            text(
                """
                TRUNCATE TABLE
                  notification_history, notification_jobs, refunds, payment_events,
                  user_favorites, user_library, balance_transactions, user_packages,
                  payments, orders, material_tags, material_media, materials, tags,
                  categories, stored_files, admin_audit_logs, admin_sessions,
                  user_sessions, login_challenges, users, admins, notification_templates,
                  package_templates, app_settings, roles
                RESTART IDENTITY CASCADE
                """
            )
        )
        await bootstrap(session)
        await session.commit()
    try:
        await get_redis().flushdb()
    except Exception:
        pass


@pytest_asyncio.fixture
async def client():
    await reset()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
