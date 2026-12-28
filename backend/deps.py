"""FastAPI dependencies."""

from __future__ import annotations

from fastapi import Cookie, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.db.models import User
from backend.db.session import get_session
from backend.services.users import cap_unpaid_free_balance, create_guest_user, get_user_by_token


async def current_user(
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    pdf_session: str | None = Cookie(default=None, alias="pdf_session"),
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> User:
    bearer = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
    raw = pdf_session or bearer or token
    user = await get_user_by_token(session, raw)
    if user is None:
        user = await create_guest_user(session, settings)
    return await cap_unpaid_free_balance(session, settings, user)
