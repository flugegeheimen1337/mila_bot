"""PayHot checkout for foreign cards, Apple Pay, and Google Pay.

The live routes on this shop accept EUR. The ruble package price is converted
with the Bank of Russia rate and rounded up to the next cent. A webhook is only
a hint: the payment is read back from PayHot before a package is granted.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
from decimal import ROUND_CEILING, Decimal
from typing import Any
from xml.etree import ElementTree

import httpx

from app.core.errors import AppError

logger = logging.getLogger(__name__)

PAYHOT_API = "https://app.pay.hot/api/v2"
PAYHOT_METHODS = {"card", "applepay", "googlepay"}
CBR_DAILY = "https://www.cbr.ru/scripts/XML_daily.asp"
SIGNATURE = re.compile(r"^t=([0-9]{1,12}),v2=([a-f0-9]{64})$")

_rate_cache: dict[str, Any] = {"at": 0.0, "value": None}


def rub_kopecks_to_eur_cents(kopecks: int, eur_rub: Decimal) -> int:
    if kopecks <= 0 or eur_rub <= 0:
        raise AppError("rate_unavailable", "Курс для зарубежной оплаты недоступен", 503)
    euros = (Decimal(kopecks) / Decimal(100)) / eur_rub
    cents = (euros * Decimal(100)).to_integral_value(rounding=ROUND_CEILING)
    return int(cents)


def verify_payhot_signature(header: str, raw: bytes, secret: str, now: int | None = None) -> bool:
    match = SIGNATURE.fullmatch(header or "")
    if not match or not secret:
        return False
    timestamp = int(match.group(1))
    if abs((now if now is not None else int(time.time())) - timestamp) > 300:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, match.group(2))


def payhot_payment_id(body: dict) -> str | None:
    candidates = [
        body.get("payment_id"),
        (body.get("payment") or {}).get("id") if isinstance(body.get("payment"), dict) else None,
        (body.get("data") or {}).get("id") if isinstance(body.get("data"), dict) else None,
    ]
    data = body.get("data")
    if isinstance(data, dict) and isinstance(data.get("payment"), dict):
        candidates.append(data["payment"].get("id"))
    obj = body.get("object")
    if isinstance(obj, dict):
        candidates.append(obj.get("id"))
    for value in candidates:
        if value:
            return str(value)
    return None


async def eur_rub_rate() -> Decimal:
    now = time.time()
    cached = _rate_cache["value"]
    if cached is not None and now - float(_rate_cache["at"]) < 3600:
        return cached
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(CBR_DAILY)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("cbr_rate_unavailable")
        raise AppError("rate_unavailable", "Курс ЦБ для зарубежной оплаты сейчас недоступен", 503) from exc
    root = ElementTree.fromstring(response.content)
    for node in root.findall("Valute"):
        if (node.findtext("CharCode") or "") != "EUR":
            continue
        nominal = Decimal((node.findtext("Nominal") or "1").replace(",", "."))
        value = Decimal((node.findtext("Value") or "0").replace(",", "."))
        if nominal <= 0 or value <= 0:
            break
        rate = value / nominal
        _rate_cache["at"] = now
        _rate_cache["value"] = rate
        return rate
    raise AppError("rate_unavailable", "Курс ЦБ для зарубежной оплаты сейчас недоступен", 503)


class PayHotClient:
    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self.client = client

    async def create_payment(
        self,
        *,
        order_id: str,
        customer_id: str,
        amount_minor: int,
        method: str,
        return_url: str,
    ) -> dict[str, Any]:
        if method not in PAYHOT_METHODS:
            raise AppError("method_unknown", "Этот способ зарубежной оплаты недоступен", 422)
        body = {
            "merchant_order_reference": order_id,
            "amount_minor": str(amount_minor),
            "currency": "EUR",
            "payment_method": method,
            "customer": {"id": customer_id},
            "success_return_url": return_url,
            "failure_return_url": return_url,
        }
        data = await self._request("POST", "/payments", body, order_id)
        payment = data.get("payment") or {}
        checkout = data.get("checkout") or {}
        url = checkout.get("url") or ""
        payment_id = payment.get("id")
        if payment_id and not str(url).startswith("https://"):
            session = await self._request("POST", f"/payments/{payment_id}/checkout-sessions", {}, f"{order_id}-checkout")
            url = ((session.get("checkout") or {}).get("url")) or ""
        if not payment_id or not str(url).startswith("https://"):
            raise AppError("provider_rejected", "PayHot не вернул страницу оплаты", 502)
        return {"id": str(payment_id), "status": payment.get("status"), "confirmation_url": url}

    async def get_payment(self, payment_id: str) -> dict[str, Any]:
        data = await self._request("GET", f"/payments/{payment_id}", None, None)
        payment = data.get("payment") or data
        try:
            amount = int(str(payment.get("amount_minor")))
        except (TypeError, ValueError):
            amount = 0
        return {
            "id": str(payment.get("id") or payment_id),
            "status": payment.get("status"),
            "currency": payment.get("currency"),
            "amount_minor": amount,
            "merchant_order_reference": payment.get("merchant_order_reference"),
            "payment_method": payment.get("payment_method"),
        }

    async def _request(self, method: str, path: str, body: dict | None, idempotence_key: str | None) -> dict:
        if not self.api_key:
            raise AppError("provider_not_configured", "PayHot не настроен", 503)
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.api_key}"}
        if idempotence_key:
            headers["Idempotency-Key"] = idempotence_key
        owns_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=20)
        try:
            response = await client.request(method, f"{PAYHOT_API}{path}", json=body, headers=headers)
        except httpx.HTTPError as exc:
            logger.error("payhot_network_error", extra={"path": path})
            raise AppError("provider_unavailable", "PayHot временно недоступен", 502) from exc
        finally:
            if owns_client:
                await client.aclose()
        if response.status_code >= 400:
            logger.error("payhot_rejected", extra={"path": path, "status_code": response.status_code})
            raise AppError("provider_rejected", "PayHot отклонил запрос", 502)
        return response.json()
