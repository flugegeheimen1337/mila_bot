"""Acceptance scenarios from the technical specification."""

import asyncio
import hashlib
import hmac
import json
import time
from datetime import timedelta
from urllib.parse import urlencode
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.core.config import mock_payments_allowed
from app.core.database import SessionFactory
from app.core.errors import AppError
from app.models import Material, PackageTemplate, User, UserLibrary, UserPackage
from app.payments.service import fulfill_paid_order, mark_order_canceled, refund_order
from app.services.auth_service import dev_admin
from app.services.balance import expire_due_packages, grant_package, open_material, sum_balance
from app.services.notifications import deliver_pending, enqueue
from app.services.sanitize import sanitize_html
from app.services.timeutil import add_calendar_months, utcnow
from app.storage.service import StorageService
from tests.conftest import reset

BOT = "123456789:AAEtestTokenForUnitTestsOnly"


def init_data(user: dict, auth_date: int | None = None, token: str = BOT) -> str:
    pairs = {
        "auth_date": str(auth_date or int(time.time())),
        "query_id": "AAEtest",
        "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False),
    }
    check = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode({**pairs, "hash": digest})


async def admin_headers(client) -> dict:
    response = await client.post("/api/admin/auth/dev-login", json={"password": "test-admin-password"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def user_headers(client, telegram_id=910000001, first_name="Тест") -> dict:
    payload = init_data({"id": telegram_id, "first_name": first_name, "username": "tester"})
    response = await client.post("/api/auth/telegram", json={"init_data": payload})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def make_category(client, headers, title="Алопеции") -> str:
    response = await client.post(
        "/api/admin/categories",
        headers=headers,
        json={"title": title, "description": "Учебная категория"},
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def make_material(client, headers, category_id, title="Учебный материал про плотность") -> str:
    summary = ("Демонстрационное описание материала для проверки каталога и доступа. " * 8)[:420]
    response = await client.post(
        "/api/admin/materials",
        headers=headers,
        json={
            "title": title,
            "category_id": category_id,
            "summary": summary,
            "content_outline": "Состав учебного разбора",
            "body_html": "<p>Закрытый текст</p><script>alert(1)</script>",
            "tag_names": ["плотность"],
        },
    )
    assert response.status_code == 200, response.text
    material_id = response.json()["id"]
    published = await client.post(
        f"/api/admin/materials/{material_id}/publish",
        headers=headers,
        json={"confirm_consent": True},
    )
    assert published.status_code == 200, published.text
    return material_id


async def make_package(client, headers, credits=5, months=1, rub=310000) -> str:
    response = await client.post(
        "/api/admin/packages",
        headers=headers,
        json={
            "title": f"{credits} разборов",
            "description": "Тест",
            "credits_count": credits,
            "price_rub_kopecks": rub,
            "price_xtr": 100,
            "duration_months": months,
            "is_active": True,
            "sort_order": credits,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_calendar_months_clamp_to_last_valid_day():
    january = utcnow().replace(year=2026, month=1, day=31, hour=10, minute=0, second=0, microsecond=0)
    assert add_calendar_months(january, 1).month == 2
    assert add_calendar_months(january, 1).day == 28
    leap = january.replace(year=2024)
    assert add_calendar_months(leap, 1).day == 29


def test_mock_payments_are_impossible_in_production():
    assert mock_payments_allowed("production", True) is False
    assert mock_payments_allowed("development", True) is True
    assert mock_payments_allowed("development", False) is False


def test_html_from_the_editor_is_sanitized():
    cleaned = sanitize_html('<p onclick="x">Текст</p><script>bad()</script><img src="https://evil.test/a.jpg"><a href="javascript:alert(1)">x</a>')
    assert "script" not in cleaned
    assert "onclick" not in cleaned
    assert "javascript:" not in cleaned
    assert "<img" not in cleaned


def test_storage_rejects_path_traversal():
    storage = StorageService("/tmp/baav-test-storage")
    with pytest.raises(AppError):
        storage.path_for("../etc/passwd")
    with pytest.raises(AppError):
        storage.path_for("private/not-a-key.jpg")


@pytest.mark.asyncio
async def test_scenarios(client):
    # 21. Fake initData is rejected. 2. Valid initData registers the user.
    forged = await client.post("/api/auth/telegram", json={"init_data": "auth_date=1&user=%7B%22id%22%3A1%7D&hash=deadbeef"})
    assert forged.status_code == 401

    stale = init_data({"id": 1, "first_name": "Старый"}, auth_date=int(time.time()) - 90000)
    assert (await client.post("/api/auth/telegram", json={"init_data": stale})).status_code == 401

    headers = await user_headers(client)
    me = await client.get("/api/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["first_name"] == "Тест"
    again = await user_headers(client)
    same = await client.get("/api/me", headers=again)
    assert same.json()["id"] == me.json()["id"]

    admin = await admin_headers(client)
    # 17. Create and publish a material.
    category_id = await make_category(client, admin)
    material_id = await make_material(client, admin, category_id, "Гнездная алопеция учебная")
    second_id = await make_material(client, admin, category_id, "Другая учебная карточка")

    # 3 and 4. Catalog and search.
    catalog = await client.get("/api/materials", headers=headers)
    assert catalog.status_code == 200
    assert catalog.json()["total"] == 2
    found = await client.get("/api/materials", headers=headers, params={"q": "гнездная"})
    assert found.json()["total"] == 1
    assert "гнезд" in found.json()["items"][0]["title"].lower()

    # 20. Closed part is hidden without access.
    hidden = await client.get(f"/api/materials/{material_id}", headers=headers)
    assert hidden.json()["body_html"] is None
    assert hidden.json()["has_access"] is False

    # 15. Insufficient balance.
    denied = await client.post(f"/api/materials/{material_id}/open", headers=headers)
    assert denied.status_code == 402

    # 16. Admin manual credit.
    user_id = me.json()["id"]
    credited = await client.post(
        f"/api/admin/users/{user_id}/credits",
        headers=admin,
        json={"credits": 2, "duration_months": 1, "reason": "Учебное начисление"},
    )
    assert credited.status_code == 200
    assert credited.json()["balance"] == 2

    # 5, 6, 7. Buy a package, receive credits, spend one.
    package_id = await make_package(client, admin, credits=3, rub=195000)
    order = await client.post("/api/orders", headers=headers, json={"package_id": package_id, "provider": "mock"})
    assert order.status_code == 200, order.text
    payment_id = order.json()["payment_id"]
    confirmed = await client.post(f"/api/payments/mock/{payment_id}/confirm", headers=headers)
    assert confirmed.json()["status"] == "applied"
    # 13. Repeating the payment event does not grant the package twice.
    repeated = await client.post(f"/api/payments/mock/{payment_id}/confirm", headers=headers)
    assert repeated.json()["status"] == "duplicate"
    balance = (await client.get("/api/me", headers=headers)).json()["balance"]
    assert balance == 5  # 2 admin + 3 purchased

    opened = await client.post(f"/api/materials/{material_id}/open", headers=headers)
    assert opened.status_code == 200, opened.text
    assert opened.json()["already_owned"] is False
    assert opened.json()["balance"] == 4

    # 8. Reopening does not charge again.
    reopened = await client.post(f"/api/materials/{material_id}/open", headers=headers)
    assert reopened.json()["already_owned"] is True
    assert reopened.json()["balance"] == 4
    visible = await client.get(f"/api/materials/{material_id}", headers=headers)
    assert "Закрытый текст" in visible.json()["body_html"]
    assert "<script" not in visible.json()["body_html"]

    # 19. Changing the tariff does not change a purchased package.
    changed = await client.patch(
        f"/api/admin/packages/{package_id}",
        headers=admin,
        json={
            "title": "Другое название",
            "description": "Новые условия",
            "credits_count": 30,
            "price_rub_kopecks": 999900,
            "price_xtr": 10,
            "duration_months": 6,
            "is_active": True,
            "sort_order": 1,
        },
    )
    assert changed.status_code == 200
    packages = (await client.get("/api/me/packages", headers=headers)).json()["items"]
    purchased = [item for item in packages if item["source"] == "purchase"]
    assert purchased[0]["credits_total"] == 3
    assert purchased[0]["title"] == "3 разборов"

    # 23. Cancellation does not grant a package.
    fresh = await make_package(client, admin, credits=1, rub=69000)
    pending = await client.post("/api/orders", headers=headers, json={"package_id": fresh, "provider": "mock"})
    async with SessionFactory() as session:
        await mark_order_canceled(
            session,
            order_id=UUID(pending.json()["id"]),
            provider="mock",
            event_key=f"cancel:{pending.json()['id']}",
        )
        await session.commit()
    assert (await client.get(f"/api/orders/{pending.json()['id']}", headers=headers)).json()["status"] == "canceled"

    # 18. A notification is rendered and delivered once.
    class FakeSender:
        def __init__(self):
            self.messages = []

        async def send_message(self, telegram_id, text):
            self.messages.append((telegram_id, text))

    async with SessionFactory() as session:
        await deliver_pending(session, FakeSender())
        user = await session.scalar(select(User).where(User.telegram_id == 910000001))
        await enqueue(
            session,
            template_code="notify_purchase",
            user=user,
            values={"package_title": "3 разборов", "credits": 3, "duration": "1 месяц", "expires_at": "01.01.2027 12:00", "balance": 4},
            dedupe_key="purchase-test-once",
        )
        await enqueue(
            session,
            template_code="notify_purchase",
            user=user,
            values={"package_title": "3 разборов", "credits": 3, "duration": "1 месяц", "expires_at": "01.01.2027 12:00", "balance": 4},
            dedupe_key="purchase-test-once",
        )
        sender = FakeSender()
        sent = await deliver_pending(session, sender)
        await session.commit()
    assert sent == 1
    assert "3 разборов" in sender.messages[0][1]

    # Library keeps the opened material.
    library = await client.get("/api/library", headers=headers)
    assert any(item["id"] == material_id for item in library.json()["items"])
    assert second_id


@pytest.mark.asyncio
async def test_balance_rules_and_refunds():
    await reset()
    async with SessionFactory() as session:
        admin = await dev_admin(session, "test-admin-password")
        user = User(telegram_id=920000001, first_name="Баланс")
        session.add(user)
        await session.flush()
        early = await grant_package(
            session,
            user=user,
            credits=1,
            duration_months=1,
            title="Ближний",
            price_minor=100,
            currency="RUB",
            source="admin",
            order_id=None,
            template_id=None,
            admin=admin,
            reason="Тест ближнего пакета",
            idempotency_key="grant-early",
        )
        later = await grant_package(
            session,
            user=user,
            credits=10,
            duration_months=2,
            title="Дальний",
            price_minor=200,
            currency="RUB",
            source="admin",
            order_id=None,
            template_id=None,
            admin=admin,
            reason="Тест дальнего пакета",
            idempotency_key="grant-later",
        )
        early.expires_at = utcnow() + timedelta(days=5)
        later.expires_at = utcnow() + timedelta(days=40)
        category = __import__("app.models", fromlist=["Category"]).Category(title="Тест", slug="balance-test", description="")
        session.add(category)
        await session.flush()
        material = Material(
            category_id=category.id,
            slug="balance-material",
            title="Материал списания",
            summary="x" * 320,
            content_outline="состав",
            body_html="<p>секрет</p>",
            status="published",
            published_at=utcnow(),
        )
        kept = Material(
            category_id=category.id,
            slug="kept-material",
            title="Останется в библиотеке",
            summary="y" * 320,
            content_outline="состав",
            body_html="<p>доступ сохраняется</p>",
            status="published",
            published_at=utcnow(),
        )
        session.add_all([material, kept])
        await session.flush()

        # 9. Several packages are summed.
        assert await sum_balance(session, user.id) == 11
        # 10. The package that expires sooner is spent first.
        await open_material(session, user, material.id)
        await session.refresh(early)
        await session.refresh(later)
        assert early.credits_remaining == 0
        assert later.credits_remaining == 10

        # 12. Access remains after the paying package expires.
        await open_material(session, user, kept.id)
        early.expires_at = utcnow() - timedelta(days=1)
        early.status = "active"
        early.credits_remaining = 0
        later.expires_at = utcnow() - timedelta(minutes=1)
        # 11. Only the unused remainder of the expired package burns.
        later.credits_remaining = 4
        later.status = "active"
        burned = await expire_due_packages(session, user.id)
        await session.refresh(later)
        assert burned == 1
        assert later.credits_remaining == 0
        assert later.status == "expired"
        assert await sum_balance(session, user.id) == 0
        owned = await session.scalar(select(func.count()).select_from(UserLibrary).where(UserLibrary.user_id == user.id))
        assert owned == 2

        # 24. Refund removes only the unused remainder and keeps opened materials.
        buyer = User(telegram_id=920000002, first_name="Возврат")
        session.add(buyer)
        await session.flush()
        template = PackageTemplate(
            title="Пакет возврата",
            credits_count=5,
            price_rub_kopecks=310000,
            price_xtr=100,
            duration_months=1,
        )
        session.add(template)
        await session.flush()
        from app.payments.service import confirm_mock, create_order

        order, payment = await create_order(session, user=buyer, template=template, provider="mock", method=None, email=None)
        await confirm_mock(session, payment.id, buyer)
        package = await session.scalar(select(UserPackage).where(UserPackage.order_id == order.id))
        await open_material(session, buyer, kept.id)
        await session.refresh(package)
        with pytest.raises(AppError) as denied:
            await refund_order(session, order=order, admin=admin, reason="Частичный возврат", acknowledge_spent=False)
        assert denied.value.code == "spent_credits"
        refund = await refund_order(
            session,
            order=order,
            admin=admin,
            reason="Возврат остатка",
            acknowledge_spent=True,
        )
        await session.refresh(package)
        assert refund.credits_adjusted == 4
        assert package.credits_remaining == 0
        assert package.status == "refunded"
        still_there = await session.scalar(
            select(UserLibrary).where(UserLibrary.user_id == buyer.id, UserLibrary.material_id == kept.id)
        )
        assert still_there is not None

        # 22. A mismatched amount does not grant credits.
        other = User(telegram_id=920000003, first_name="Сумма")
        session.add(other)
        await session.flush()
        bad_order, bad_payment = await create_order(
            session, user=other, template=template, provider="mock", method=None, email=None
        )
        with pytest.raises(AppError) as mismatch:
            await fulfill_paid_order(
                session,
                order_id=bad_order.id,
                amount_minor=bad_order.amount_minor - 1,
                currency="RUB",
                provider="mock",
                provider_payment_id=bad_payment.provider_payment_id,
                telegram_payment_charge_id=None,
                event_key="mock:wrong-amount",
                event_type="mock_succeeded",
            )
        assert mismatch.value.code == "amount_mismatch"
        assert await session.scalar(select(func.count()).select_from(UserPackage).where(UserPackage.user_id == other.id)) == 0
        await session.commit()


@pytest.mark.asyncio
async def test_parallel_open_charges_once():
    await reset()
    async with SessionFactory() as session:
        admin = await dev_admin(session, "test-admin-password")
        user = User(telegram_id=930000001, first_name="Гонка")
        session.add(user)
        await session.flush()
        await grant_package(
            session,
            user=user,
            credits=1,
            duration_months=1,
            title="Один",
            price_minor=100,
            currency="RUB",
            source="admin",
            order_id=None,
            template_id=None,
            admin=admin,
            reason="Один разбор на двоих запросов",
            idempotency_key="grant-race",
        )
        category = __import__("app.models", fromlist=["Category"]).Category(title="Гонка", slug="race", description="")
        session.add(category)
        await session.flush()
        material = Material(
            category_id=category.id,
            slug="race-material",
            title="Параллельное открытие",
            summary="z" * 320,
            content_outline="",
            body_html="<p>один</p>",
            status="published",
            published_at=utcnow(),
        )
        session.add(material)
        await session.flush()
        user_id = user.id
        material_id = material.id
        await session.commit()

    async def once():
        async with SessionFactory() as session:
            current = await session.get(User, user_id)
            result = await open_material(session, current, material_id)
            await session.commit()
            return result

    first, second = await asyncio.gather(once(), once())
    assert {first.already_owned, second.already_owned} == {False, True}
    async with SessionFactory() as session:
        assert await sum_balance(session, user_id) == 0
        count = await session.scalar(select(func.count()).select_from(UserLibrary).where(UserLibrary.user_id == user_id))
        assert count == 1


@pytest.mark.asyncio
async def test_yookassa_webhook_verifies_remote_payment(client):
    admin = await admin_headers(client)
    headers = await user_headers(client, telegram_id=940000001)
    package_id = await make_package(client, admin, credits=1, rub=69000)
    from app.api.deps import get_yookassa_client
    from app.main import app

    created = {}

    class FakeYoo:
        async def create_payment(self, **kwargs):
            created["amount"] = kwargs["amount_kopecks"]
            created["order_id"] = kwargs["order_id"]
            return {"id": "yk-test-1", "status": "pending", "confirmation_url": "https://yookassa.ru/checkout/test"}

        async def get_payment(self, payment_id):
            return {
                "id": payment_id,
                "status": "succeeded",
                "paid": True,
                "amount": {"value": "1.00", "currency": "RUB"},
                "metadata": {"order_id": created["order_id"]},
            }

        async def create_refund(self, *args, **kwargs):
            return {"id": "rf-1", "status": "succeeded"}

    app.dependency_overrides[get_yookassa_client] = lambda: FakeYoo()
    try:
        # Enable the provider only for this call by patching settings cache.
        from app.core.config import get_settings

        settings = get_settings()
        settings.yookassa_enabled = True
        settings.yookassa_shop_id = "shop"
        settings.yookassa_secret_key = "secret"
        order = await client.post(
            "/api/orders",
            headers=headers,
            json={"package_id": package_id, "provider": "yookassa", "method": "bank_card", "email": "buyer@example.com"},
        )
        assert order.status_code == 200, order.text
        webhook = await client.post("/api/payments/yookassa/webhook", json={"event": "payment.succeeded", "object": {"id": "yk-test-1"}})
        assert webhook.status_code == 200
        assert webhook.json()["status"] == "rejected"
        me = await client.get("/api/me", headers=headers)
        assert me.json()["balance"] == 0
        duplicate = await client.post("/api/payments/yookassa/webhook", json={"event": "payment.succeeded", "object": {"id": "yk-test-1"}})
        assert duplicate.json()["status"] == "rejected"
    finally:
        app.dependency_overrides.clear()
        get_settings().yookassa_enabled = False


def test_backup_roundtrip(tmp_path):
    import os
    import shutil
    import subprocess

    if shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        pytest.skip("PostgreSQL client tools are not installed")
    dump = tmp_path / "baav.dump"
    env = {**os.environ, "PGPASSWORD": "baav"}
    subprocess.check_call(
        ["pg_dump", "-h", "127.0.0.1", "-U", "baav", "-d", "baav_test", "-Fc", "-f", str(dump)],
        env=env,
    )
    assert dump.stat().st_size > 0
    subprocess.check_call(["pg_restore", "-l", str(dump)], env=env)


async def test_browser_login_through_the_bot(client):
    created = await client.post("/api/auth/bot-link")
    assert created.status_code == 200, created.text
    code = created.json()["code"]
    assert created.json()["url"].endswith(f"?start=u{code}")
    waiting = await client.post("/api/auth/bot-link/poll", json={"code": code})
    assert waiting.json()["status"] == "pending"
    async with SessionFactory() as session:
        from app.services.auth_service import approve_bot_login

        await approve_bot_login(session, code, {"id": 770001, "first_name": "Мастер"}, "user")
        await session.commit()
    done = await client.post("/api/auth/bot-link/poll", json={"code": code})
    assert done.json()["status"] == "ok"
    me = await client.get("/api/me", headers={"Authorization": f"Bearer {done.json()['token']}"})
    assert me.json()["telegram_id"] == 770001
    again = await client.post("/api/auth/bot-link/poll", json={"code": code})
    assert again.status_code == 400


async def test_first_browser_admin_becomes_owner(client):
    created = await client.post("/api/admin/auth/bot-link")
    code = created.json()["code"]
    assert "?start=a" in created.json()["url"]
    async with SessionFactory() as session:
        from app.services.auth_service import approve_bot_login

        await approve_bot_login(session, code, {"id": 770002, "first_name": "Владелец"}, "admin")
        await session.commit()
    done = await client.post("/api/admin/auth/bot-link/poll", json={"code": code})
    assert done.status_code == 200, done.text
    me = await client.get("/api/admin/me", headers={"Authorization": f"Bearer {done.json()['token']}"})
    assert me.json()["role"] == "owner"
    second = await client.post("/api/admin/auth/bot-link")
    async with SessionFactory() as session:
        from app.core.errors import AppError
        from app.services.auth_service import approve_bot_login

        with pytest.raises(AppError) as caught:
            await approve_bot_login(session, second.json()["code"], {"id": 770003, "first_name": "Чужой"}, "admin")
        assert caught.value.status_code == 403


def test_bot_reply_removes_the_old_keyboard():
    import asyncio

    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.bot.handlers import _answer

    class Sent:
        def __init__(self, log: list) -> None:
            self.log = log

        async def delete(self) -> None:
            self.log.append("deleted")

    class Msg:
        def __init__(self) -> None:
            self.log: list = []

        async def answer(self, text: str, reply_markup=None, parse_mode=None) -> Sent:
            self.log.append(type(reply_markup).__name__ if reply_markup is not None else "none")
            return Sent(self.log)

    message = Msg()
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть", url="https://baav.example")]])
    asyncio.run(_answer(message, "Текст", keyboard))
    assert message.log == ["ReplyKeyboardRemove", "deleted", "InlineKeyboardMarkup"]


def test_bot_preview_fits_the_empty_chat_card():
    from app.bot.preview import DESCRIPTION, SHORT_DESCRIPTION, greeting_card

    assert len(DESCRIPTION) <= 512
    assert len(SHORT_DESCRIPTION) <= 120
    assert "<" not in DESCRIPTION
    assert "База знаний" in DESCRIPTION
    card = greeting_card("Здравствуйте{name_part}!\n\n<b>{app_name}</b> — база.", "BAAV CASEBOOK")
    assert "<b>" not in card
    assert "BAAV CASEBOOK — база." in card
    assert "{name_part}" not in card
    assert len(card) <= 512


def test_site_button_uses_webapp_only_for_https():
    from app.bot.handlers import site_button

    secure = site_button("https://baav.example", "Открыть")
    assert secure is not None and secure.web_app is not None and secure.url is None
    plain = site_button("http://83.141.76.237:8080", "Открыть")
    assert plain is not None and plain.url == "http://83.141.76.237:8080" and plain.web_app is None
    assert site_button("", "Открыть") is None
