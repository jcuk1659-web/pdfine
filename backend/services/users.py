"""User accounts, guest sessions and page balance."""

from __future__ import annotations

import secrets
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings
from backend.db.models import Document, Payment, User


class BalanceError(Exception):
    """Not enough pages on the account."""


async def get_user_by_token(session: AsyncSession, token: str | None) -> User | None:
    if not token:
        return None
    result = await session.execute(select(User).where(User.session_token == token))
    return result.scalar_one_or_none()


async def get_user_by_telegram(session: AsyncSession, telegram_id: int) -> User | None:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def create_guest_user(session: AsyncSession, settings: Settings) -> User:
    user = User(
        session_token=_new_token(),
        pages_balance=settings.guest_free_pages,
        created_at=datetime.utcnow(),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def get_or_create_telegram_user(
    session: AsyncSession,
    settings: Settings,
    telegram_id: int,
) -> User:
    user = await get_user_by_telegram(session, telegram_id)
    if user is not None:
        if not user.session_token:
            user.session_token = _new_token()
            await session.commit()
            await session.refresh(user)
        return user
    user = User(
        telegram_id=telegram_id,
        session_token=_new_token(),
        pages_balance=settings.guest_free_pages,
        created_at=datetime.utcnow(),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def link_telegram(
    session: AsyncSession,
    settings: Settings,
    user: User,
    telegram_id: int,
) -> User:
    if user.telegram_id == telegram_id:
        return user
    existing = await get_user_by_telegram(session, telegram_id)
    if existing is not None and existing.id != user.id:
        raise BalanceError("Этот Telegram уже привязан к другому аккаунту.")
    user.telegram_id = telegram_id
    bonus_used = await _telegram_bonus_granted(session, user.id)
    if not bonus_used:
        user.pages_balance += settings.telegram_bonus_pages
        session.add(
            Payment(
                user_id=user.id,
                amount=0,
                pages_added=settings.telegram_bonus_pages,
                status="telegram_bonus",
                created_at=datetime.utcnow(),
            )
        )
    await session.commit()
    await session.refresh(user)
    return user


async def cap_unpaid_free_balance(
    session: AsyncSession,
    settings: Settings,
    user: User,
) -> User:
    """Keep unpaid leftover trial pages within the current free allowance.

    Paid balances and manual grants of 100 pages or more stay untouched.
    """

    if not settings.page_limits_enabled or user.pages_balance >= 100:
        return user
    paid = await session.execute(
        select(Payment.id).where(
            Payment.user_id == user.id,
            Payment.status == "succeeded",
        )
    )
    if paid.scalar_one_or_none() is not None:
        return user
    consumed_result = await session.execute(
        select(func.coalesce(func.sum(Document.charged_pages), 0)).where(Document.user_id == user.id)
    )
    consumed = int(consumed_result.scalar_one() or 0)
    allowance = settings.guest_free_pages
    if await _telegram_bonus_granted(session, user.id):
        allowance += settings.telegram_bonus_pages
    capped = min(user.pages_balance, max(0, allowance - consumed))
    if capped == user.pages_balance:
        return user
    user.pages_balance = capped
    await session.commit()
    await session.refresh(user)
    return user


async def charge_pages(session: AsyncSession, user: User, pages: int) -> int:
    if pages <= 0:
        raise BalanceError("Нет страниц для перевода.")
    from backend.config import get_settings

    if not get_settings().page_limits_enabled:
        return pages
    if user.pages_balance <= 0:
        raise BalanceError("Недостаточно страниц на балансе.")
    charged = min(pages, user.pages_balance)
    user.pages_balance -= charged
    await session.commit()
    await session.refresh(user)
    return charged


async def refund_pages(session: AsyncSession, user: User, pages: int) -> None:
    if pages <= 0:
        return
    from backend.config import get_settings

    if not get_settings().page_limits_enabled:
        return
    user.pages_balance += pages
    await session.commit()
    await session.refresh(user)


async def _telegram_bonus_granted(session: AsyncSession, user_id: int) -> bool:
    result = await session.execute(
        select(Payment.id).where(
            Payment.user_id == user_id,
            Payment.status == "telegram_bonus",
        )
    )
    return result.scalar_one_or_none() is not None


def _new_token() -> str:
    return secrets.token_urlsafe(32)
