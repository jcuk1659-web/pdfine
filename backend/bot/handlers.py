"""aiogram routers: PDF files go through the shared document service."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from urllib.parse import urlparse

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.config import Settings
from backend.services.documents import DocumentError, pages_due, translate_for_user
from backend.services.pdf_engine import PdfEngineError
from backend.services.users import (
    BalanceError,
    cap_unpaid_free_balance,
    get_or_create_telegram_user,
    get_user_by_token,
    link_telegram,
)

logger = logging.getLogger(__name__)
router = Router()

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def telegram_button_url(url: str) -> str | None:
    """Return a URL Telegram accepts on an inline button.

    localhost and loopback hosts are valid in the browser, but Bot API
    rejects them as ``Wrong HTTP URL``.
    """
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host or host in _LOCAL_HOSTS:
        return None
    return (url or "").strip()


def link_keyboard(label: str, url: str) -> InlineKeyboardMarkup | None:
    button_url = telegram_button_url(url)
    if button_url is None:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, url=button_url)]]
    )


def build_router(session_factory: async_sessionmaker[AsyncSession], settings: Settings) -> Router:
    @router.message(CommandStart())
    async def start(message: Message, command: CommandObject | None = None) -> None:
        payload = (command.args or "").strip() if command else ""
        if payload.startswith("link_") and message.from_user is not None:
            token = payload.removeprefix("link_").strip()
            async with session_factory() as session:
                web_user = await get_user_by_token(session, token)
                if web_user is None:
                    await message.answer(
                        "Ссылка устарела. Откройте сайт и запросите бонус ещё раз."
                    )
                    return
                before = web_user.pages_balance
                try:
                    linked = await link_telegram(
                        session, settings, web_user, message.from_user.id
                    )
                except BalanceError as exc:
                    await message.answer(str(exc))
                    return
                gained = linked.pages_balance - before
                balance = linked.pages_balance
            if gained > 0:
                await message.answer(
                    f"Telegram привязан. На баланс добавлено {gained} стр. "
                    "Вернитесь на сайт — баланс обновится."
                )
            else:
                await message.answer(
                    f"Этот Telegram уже привязан. На балансе {balance} стр."
                )
            return

        if message.from_user is None:
            return
        if payload.startswith("buy_"):
            code = payload.removeprefix("buy_")
            catalog = {
                "10": ("10 страниц", "59 ₽", ""),
                "30": ("30 страниц", "149 ₽", ""),
                "150": ("150 страниц", "490 ₽", ""),
                "600": ("600 страниц", "1 490 ₽", ""),
            }
            offer = catalog.get(code)
            async with session_factory() as session:
                user = await get_or_create_telegram_user(
                    session, settings, message.from_user.id
                )
            if offer is None:
                await message.answer("Не нашёл такой пакет. Откройте тарифы на сайте.")
                return
            title, price, extra = offer
            await message.answer(
                f"Пакет: {title} за {price}.{extra}\n"
                "Страницы не сгорают. Оплатите пакет на сайте pdfine.ru — "
                "после оплаты страницы появятся на балансе.\n"
                f"Сейчас доступно {user.pages_balance} стр."
            )
            return

        async with session_factory() as session:
            user = await get_or_create_telegram_user(session, settings, message.from_user.id)
        await message.answer(
            "Пришлите PDF — переведу доступные страницы с вашего баланса "
            f"(сейчас {user.pages_balance}, новым пользователям даём "
            f"{settings.guest_free_pages} бесплатные страницы).\n"
            "После перевода пришлю файл и ссылку на веб-редактор."
        )

    @router.message(F.document)
    async def handle_document(message: Message) -> None:
        document = message.document
        if document is None:
            return
        name = document.file_name or "document.pdf"
        if not name.lower().endswith(".pdf"):
            await message.answer("Нужен файл в формате PDF.")
            return
        if document.file_size and document.file_size > 20 * 1024 * 1024:
            site = settings.web_app_url.rstrip("/") or "http://localhost:3000"
            text = (
                "Telegram не принимает через бота файлы больше 20 МБ. "
                "Крупные PDF — до 100 МБ — можно загрузить на сайте."
            )
            keyboard = link_keyboard("Загрузить на сайте", site)
            if keyboard is None:
                text = f"{text}\n{site}"
            await message.answer(text, reply_markup=keyboard)
            return

        status = await message.answer("Перевожу PDF, это может занять минуту…")
        tmp_dir = settings.resolved_data_dir / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / f"tg-{message.from_user.id}-{document.file_id}.pdf"
        try:
            await message.bot.download(document, destination=tmp_path)
            payload = tmp_path.read_bytes()
            async with session_factory() as session:
                user = await get_or_create_telegram_user(session, settings, message.from_user.id)
                user = await cap_unpaid_free_balance(session, settings, user)
                stored = await translate_for_user(
                    session,
                    settings,
                    user,
                    source_bytes=payload,
                    filename=name,
                    profile="general",
                    page_from=1,
                )
                await session.refresh(user)
                result_path = Path(stored.result_pdf_path or "")
                editor_url = (
                    f"{settings.web_app_url.rstrip('/')}/editor/{stored.id}"
                    f"?token={user.session_token}"
                )
                keyboard = link_keyboard("Открыть веб-редактор", editor_url)
                caption = (
                    f"Готово: {stored.translated_pages} стр. из {stored.total_pages}. "
                    f"Осталось страниц: {user.pages_balance}."
                )
                if keyboard is None:
                    caption = f"{caption}\nРедактор: {editor_url}"
                due = await asyncio.to_thread(pages_due, stored)
                if due > 0:
                    await message.answer(
                        caption + "\nСкачать PDF можно после оплаты оставшихся страниц в редакторе.",
                        reply_markup=keyboard,
                    )
                elif stored.translated_pages < stored.total_pages:
                    await message.answer(
                        caption + "\nОставшиеся пустые и уже русские страницы допереводятся в редакторе.",
                        reply_markup=keyboard,
                    )
                elif result_path.is_file():
                    await message.answer_document(
                        FSInputFile(result_path, filename=Path(name).stem + ".ru.pdf"),
                        caption=caption,
                        reply_markup=keyboard,
                    )
                else:
                    await message.answer(caption, reply_markup=keyboard)
        except BalanceError as exc:
            await message.answer(str(exc))
        except (PdfEngineError, DocumentError) as exc:
            await message.answer(str(exc))
        except Exception:
            logger.exception("Telegram PDF translation failed")
            await message.answer("Не удалось перевести файл. Попробуйте другой PDF.")
        finally:
            tmp_path.unlink(missing_ok=True)
            try:
                await status.delete()
            except Exception:
                pass

    @router.message()
    async def fallback(message: Message) -> None:
        await message.answer("Пришлите PDF-файл для перевода.")

    return router
