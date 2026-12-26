"""YooKassa checkout and page-pack crediting."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings
from backend.db.models import Payment, User

logger = logging.getLogger(__name__)

YOOKASSA_API = "https://api.yookassa.ru/v3"

# Server-side prices. The browser cannot choose the amount.
PACKS: dict[str, dict[str, int | str]] = {
    "10": {"pages": 10, "price_rub": 59, "title": "10 страниц"},
    "30": {"pages": 30, "price_rub": 149, "title": "30 страниц"},
    "150": {"pages": 150, "price_rub": 490, "title": "150 страниц", "pro_days": 30},
    "600": {"pages": 600, "price_rub": 1490, "title": "600 страниц"},
}


class PaymentError(Exception):
    """Checkout could not be started or confirmed."""


def _payment_return_path(return_path: str | None) -> str:
    """Keep the YooKassa return on this site and mark the payment return."""

    raw = (return_path or "").strip()
    if not raw.startswith("/") or raw.startswith("//") or "://" in raw or "\\" in raw:
        return "/?payment=return"
    path = raw.split("?", 1)[0]
    if path != "/" and not path.startswith("/editor/"):
        return "/?payment=return"
    if path.startswith("/editor/"):
        doc_id = path.removeprefix("/editor/")
        if not doc_id.isdigit():
            return "/?payment=return"
        return f"/editor/{doc_id}?payment=return"
    return "/?payment=return"


def pack_or_error(pack_id: str) -> dict[str, int | str]:
    pack = PACKS.get(pack_id)
    if pack is None:
        raise PaymentError("Такого пакета нет.")
    return pack


def pack_count_or_error(pack_count: int) -> int:
    if pack_count < 1 or pack_count > 9:
        raise PaymentError("Можно оплатить от 1 до 9 одинаковых пакетов.")
    return pack_count


async def create_checkout(
    session: AsyncSession,
    settings: Settings,
    user: User,
    pack_id: str,
    pack_count: int = 1,
    return_path: str | None = None,
) -> str:
    if not settings.yookassa_enabled:
        raise PaymentError("Оплата пока не подключена.")
    pack = pack_or_error(pack_id)
    count = pack_count_or_error(pack_count)
    price_rub = int(pack["price_rub"]) * count
    pages_added = int(pack["pages"]) * count
    title = str(pack["title"]) if count == 1 else f"{count} × {pack['title']}"
    payment = Payment(
        user_id=user.id,
        amount=float(price_rub),
        pages_added=pages_added,
        status="pending",
        pack_id=pack_id,
        created_at=datetime.utcnow(),
    )
    session.add(payment)
    await session.commit()
    await session.refresh(payment)

    return_url = settings.web_app_url.rstrip("/") + _payment_return_path(return_path)
    payload = {
        "amount": {"value": f"{price_rub:.2f}", "currency": "RUB"},
        "capture": True,
        "confirmation": {"type": "redirect", "return_url": return_url},
        "description": f"pdfine: {title}",
        "metadata": {
            "payment_id": str(payment.id),
            "user_id": str(user.id),
            "pack_id": pack_id,
            "pack_count": str(count),
        },
    }
    data = await _yookassa_request(settings, "POST", "/payments", payload, uuid.uuid4().hex)
    provider_id = str(data.get("id") or "")
    confirmation = data.get("confirmation") or {}
    confirmation_url = str(confirmation.get("confirmation_url") or "")
    if not provider_id or not confirmation_url:
        payment.status = "failed"
        await session.commit()
        raise PaymentError("ЮKassa не вернула ссылку на оплату.")
    payment.provider_payment_id = provider_id
    await session.commit()
    return confirmation_url


async def sync_user_payments(session: AsyncSession, settings: Settings, user: User) -> int:
    """Credit succeeded payments that the webhook has not applied yet."""
    if not settings.yookassa_enabled:
        return user.pages_balance
    result = await session.execute(
        select(Payment).where(
            Payment.user_id == user.id,
            Payment.status == "pending",
            Payment.provider_payment_id.is_not(None),
        )
    )
    for payment in result.scalars():
        if not payment.provider_payment_id:
            continue
        remote = await fetch_payment(settings, payment.provider_payment_id)
        await apply_remote_payment(session, settings, remote)
    await session.refresh(user)
    return user.pages_balance


async def handle_notification(session: AsyncSession, settings: Settings, body: dict[str, Any]) -> None:
    event = str(body.get("event") or "")
    obj = body.get("object") or {}
    provider_id = str(obj.get("id") or "")
    if event not in {"payment.succeeded", "payment.canceled"} or not provider_id:
        return
    remote = await fetch_payment(settings, provider_id)
    await apply_remote_payment(session, settings, remote)


async def fetch_payment(settings: Settings, provider_id: str) -> dict[str, Any]:
    return await _yookassa_request(settings, "GET", f"/payments/{provider_id}")


async def apply_remote_payment(
    session: AsyncSession,
    settings: Settings,
    remote: dict[str, Any],
) -> None:
    provider_id = str(remote.get("id") or "")
    if not provider_id:
        return
    recipient = remote.get("recipient") or {}
    account_id = str(recipient.get("account_id") or "")
    if account_id and account_id != settings.yookassa_shop_id.strip():
        logger.warning("Платёж %s пришёл для другого магазина", provider_id)
        return
    if bool(remote.get("test")) and not settings.yookassa_accept_test:
        logger.warning("Тестовый платёж %s отклонён", provider_id)
        return

    result = await session.execute(
        select(Payment).where(Payment.provider_payment_id == provider_id)
    )
    payment = result.scalar_one_or_none()
    if payment is None:
        metadata = remote.get("metadata") or {}
        local_id = str(metadata.get("payment_id") or "")
        if local_id.isdigit():
            payment = await session.get(Payment, int(local_id))
    if payment is None:
        logger.warning("Платёж %s не найден в базе", provider_id)
        return
    if payment.status == "succeeded":
        return

    status = str(remote.get("status") or "")
    if status == "canceled":
        payment.status = "canceled"
        await session.commit()
        return
    if status != "succeeded" or not bool(remote.get("paid")):
        return

    pack = PACKS.get(payment.pack_id)
    amount = remote.get("amount") or {}
    paid_value = str(amount.get("value") or "")
    paid_currency = str(amount.get("currency") or "")
    unit_pages = int(pack["pages"]) if pack is not None else 0
    unit_price = int(pack["price_rub"]) if pack is not None else 0
    count = payment.pages_added // unit_pages if unit_pages else 0
    expected = f"{unit_price * count:.2f}" if count else ""
    if (
        pack is None
        or paid_currency != "RUB"
        or count < 1
        or count > 9
        or payment.pages_added != unit_pages * count
        or paid_value != expected
        or float(payment.amount) != float(unit_price * count)
    ):
        logger.warning("Сумма платежа %s не совпала с пакетом", provider_id)
        return

    user = await session.get(User, payment.user_id)
    if user is None:
        return
    user.pages_balance += payment.pages_added
    pro_days = int(pack.get("pro_days") or 0)
    if pro_days:
        start = user.pro_editor_until if user.pro_editor_until and user.pro_editor_until > datetime.utcnow() else datetime.utcnow()
        user.pro_editor_until = start + timedelta(days=pro_days)
    payment.status = "succeeded"
    payment.provider_payment_id = provider_id
    await session.commit()
    logger.info("Начислено %s стр. по платежу %s", payment.pages_added, provider_id)


async def _yookassa_request(
    settings: Settings,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    idempotence_key: str | None = None,
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if idempotence_key:
        headers["Idempotence-Key"] = idempotence_key
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.request(
                method,
                YOOKASSA_API + path,
                json=payload,
                headers=headers,
                auth=(settings.yookassa_shop_id.strip(), settings.yookassa_secret_key.strip()),
            )
    except httpx.HTTPError as exc:
        raise PaymentError("Не удалось связаться с ЮKassa.") from exc
    if response.status_code >= 400:
        logger.warning("ЮKassa ответила %s", response.status_code)
        raise PaymentError("ЮKassa отклонила запрос на оплату.")
    data = response.json()
    if not isinstance(data, dict):
        raise PaymentError("ЮKassa вернула неожиданный ответ.")
    return data
