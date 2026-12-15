"""Run: python -m backend.bot"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


async def run() -> None:
    from aiogram import Bot, Dispatcher

    from backend.config import get_settings
    from backend.db.session import init_db, session_factory
    from backend.bot.handlers import build_router

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = get_settings()
    if not settings.telegram_bot_token.strip():
        raise SystemExit("Укажите TELEGRAM_BOT_TOKEN в .env")
    await init_db(settings)
    bot = Bot(settings.telegram_bot_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(session_factory(), settings))
    await dispatcher.start_polling(bot)


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
