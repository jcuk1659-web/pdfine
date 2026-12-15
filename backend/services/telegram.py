"""Telegram bot identity. The bot token never leaves the server."""

from __future__ import annotations

import httpx

_username: str | None = None


async def bot_username(token: str) -> str:
    """Return the bot's public username, cached after the first success."""

    global _username
    if _username:
        return _username
    cleaned = token.strip()
    if not cleaned:
        return ""
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(f"https://api.telegram.org/bot{cleaned}/getMe")
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        return ""
    name = str((payload.get("result") or {}).get("username") or "").strip()
    if name:
        _username = name
    return name
