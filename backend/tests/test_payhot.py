import hashlib
import hmac
from decimal import Decimal

import pytest

from app.payments.payhot import payhot_payment_id, rub_kopecks_to_eur_cents, verify_payhot_signature


def test_ruble_price_rounds_up_to_the_next_euro_cent():
    assert rub_kopecks_to_eur_cents(69000, Decimal("89.0695")) == 775


def test_payhot_signature_accepts_the_signed_body_and_rejects_a_changed_one():
    secret = "whsec_v2_test"
    raw = b'{"payment_id":"pay-1"}'
    timestamp = 1_700_000_000
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
    header = f"t={timestamp},v2={digest}"
    assert verify_payhot_signature(header, raw, secret, now=timestamp)
    assert not verify_payhot_signature(header, b'{"payment_id":"pay-2"}', secret, now=timestamp)
    assert not verify_payhot_signature(header, raw, secret, now=timestamp + 301)


def test_payhot_payment_id_reads_the_nested_payment():
    assert payhot_payment_id({"data": {"payment": {"id": "01abc"}}}) == "01abc"


@pytest.mark.asyncio
async def test_payhot_sync_grants_only_after_the_remote_payment_matches(client, monkeypatch):
    from app.api.deps import get_payhot_client
    from app.core.config import get_settings
    from app.main import app
    from tests.test_platform import admin_headers, make_package, user_headers

    admin = await admin_headers(client)
    headers = await user_headers(client, telegram_id=940000777)
    package_id = await make_package(client, admin, credits=1, rub=69000)
    created = {}

    class FakePayHot:
        async def create_payment(self, **kwargs):
            created.update(kwargs)
            return {"id": "ph-test-1", "status": "requires_payment_method", "confirmation_url": "https://go.pay.hot/checkout/test"}

        async def get_payment(self, payment_id):
            return {
                "id": payment_id,
                "status": created.get("remote_status", "requires_payment_method"),
                "currency": "EUR",
                "amount_minor": created["amount_minor"],
                "merchant_order_reference": created["order_id"],
            }

    async def fake_rate():
        return Decimal("89.0695")

    monkeypatch.setattr("app.payments.service.eur_rub_rate", fake_rate)
    monkeypatch.setattr("app.api.routes.commerce.eur_rub_rate", fake_rate)
    app.dependency_overrides[get_payhot_client] = lambda: FakePayHot()
    settings = get_settings()
    settings.payhot_enabled = True
    settings.payhot_api_key = "phk_test"
    try:
        quote = await client.get(f"/api/payments/payhot/quote?package_id={package_id}", headers=headers)
        assert quote.status_code == 200, quote.text
        assert quote.json()["amount_minor"] == 775
        order = await client.post(
            "/api/orders",
            headers=headers,
            json={"package_id": package_id, "provider": "payhot", "method": "card"},
        )
        assert order.status_code == 200, order.text
        body = order.json()
        assert body["currency"] == "EUR"
        assert body["amount_minor"] == 775
        assert body["confirmation_url"].startswith("https://")
        pending = await client.post(f"/api/payments/payhot/sync?order_id={body['id']}", headers=headers)
        assert pending.json()["status"] == "pending"
        me = await client.get("/api/me", headers=headers)
        assert me.json()["balance"] == 0
        created["remote_status"] = "succeeded"
        paid = await client.post(f"/api/payments/payhot/sync?order_id={body['id']}", headers=headers)
        assert paid.json()["status"] == "applied"
        me = await client.get("/api/me", headers=headers)
        assert me.json()["balance"] == 1
        again = await client.post(f"/api/payments/payhot/sync?order_id={body['id']}", headers=headers)
        assert again.json()["status"] in {"duplicate", "ignored", "applied"}
        me = await client.get("/api/me", headers=headers)
        assert me.json()["balance"] == 1
    finally:
        app.dependency_overrides.clear()
        settings.payhot_enabled = False
        settings.payhot_api_key = ""
