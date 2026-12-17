"""Payment provider adapters.

Prices are always taken from the order snapshot on the server.
A provider callback is not treated as proof until the payment is re-read
from that provider and the amount, currency, and order id match.
"""

import logging
from typing import Any

import httpx

from app.core.errors import AppError
from app.services.money import rub_kopecks_to_value

logger = logging.getLogger(__name__)


class YooKassaClient:
    """https://yookassa.ru/developers/api#create_payment"""

    def __init__(self, shop_id: str, secret_key: str, client: httpx.AsyncClient | None = None) -> None:
        self.shop_id = shop_id
        self.secret_key = secret_key
        self.client = client

    async def create_payment(
        self,
        *,
        order_id: str,
        amount_kopecks: int,
        return_url: str,
        description: str,
        idempotence_key: str,
        method: str | None,
        receipt: dict | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "amount": {"value": rub_kopecks_to_value(amount_kopecks), "currency": "RUB"},
            "capture": True,
            "confirmation": {"type": "redirect", "return_url": return_url},
            "description": description[:128],
            "metadata": {"order_id": order_id},
        }
        if method == "sbp":
            body["payment_method_data"] = {"type": "sbp"}
        if receipt:
            body["receipt"] = receipt
        data = await self._request("POST", "/payments", body, idempotence_key)
        confirmation = data.get("confirmation") or {}
        return {
            "id": data.get("id"),
            "status": data.get("status"),
            "confirmation_url": confirmation.get("confirmation_url"),
        }

    async def get_payment(self, payment_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/payments/{payment_id}", None, None)

    async def create_refund(self, payment_id: str, amount_kopecks: int, idempotence_key: str) -> dict[str, Any]:
        body = {
            "payment_id": payment_id,
            "amount": {"value": rub_kopecks_to_value(amount_kopecks), "currency": "RUB"},
        }
        return await self._request("POST", "/refunds", body, idempotence_key)

    async def _request(self, method: str, path: str, body: dict | None, idempotence_key: str | None) -> dict:
        if not self.shop_id or not self.secret_key:
            raise AppError("provider_not_configured", "ЮKassa не настроена", 503)
        headers = {"Idempotence-Key": idempotence_key} if idempotence_key else {}
        owns_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=20)
        try:
            response = await client.request(
                method,
                f"https://api.yookassa.ru/v3{path}",
                json=body,
                headers=headers,
                auth=(self.shop_id, self.secret_key),
            )
        except httpx.HTTPError as exc:
            logger.error("yookassa_network_error", extra={"path": path})
            raise AppError("provider_unavailable", "ЮKassa временно недоступна", 502) from exc
        finally:
            if owns_client:
                await client.aclose()
        if response.status_code >= 400:
            logger.error("yookassa_rejected", extra={"path": path, "status_code": response.status_code})
            raise AppError("provider_rejected", "ЮKassa отклонила запрос", 502)
        return response.json()


class StarsClient:
    """Telegram Stars: currency XTR, empty provider_token, one price line.

    https://core.telegram.org/bots/payments-stars
    """

    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        self.token = token
        self.client = client

    async def create_invoice_link(self, title: str, description: str, payload: str, amount: int) -> str:
        data = await self._call(
            "createInvoiceLink",
            {
                "title": title[:32],
                "description": (description or title)[:255],
                "payload": payload,
                "provider_token": "",
                "currency": "XTR",
                "prices": [{"label": title[:32], "amount": amount}],
            },
        )
        return str(data)

    async def refund(self, telegram_user_id: int, charge_id: str) -> None:
        await self._call(
            "refundStarPayment",
            {"user_id": telegram_user_id, "telegram_payment_charge_id": charge_id},
        )

    async def _call(self, method: str, body: dict, timeout: float = 20) -> Any:
        if not self.token:
            raise AppError("provider_not_configured", "Telegram-бот не настроен", 503)
        owns_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=timeout)
        try:
            response = await client.post(f"https://api.telegram.org/bot{self.token}/{method}", json=body)
        except httpx.HTTPError as exc:
            logger.error("stars_network_error", extra={"method": method})
            raise AppError("provider_unavailable", "Telegram временно недоступен", 502) from exc
        finally:
            if owns_client:
                await client.aclose()
        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("stars_bad_response", extra={"method": method})
            raise AppError("provider_rejected", "Telegram вернул некорректный ответ", 502) from exc
        if not payload.get("ok"):
            description = str(payload.get("description") or "")
            logger.error("stars_rejected", extra={"method": method, "status_code": response.status_code})
            if response.status_code == 403 or "blocked" in description.lower() or "forbidden" in description.lower():
                raise AppError("bot_blocked", "forbidden", 403)
            raise AppError("provider_rejected", "Telegram отклонил платёжный запрос", 502)
        return payload.get("result")
