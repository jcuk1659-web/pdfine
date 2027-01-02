"""Document translation, rebuild and preview files."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime
from time import time_ns
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.db.models import Document, User
from backend.db.session import session_factory
from backend.services.pdf_engine import (
    SOURCE_LANGUAGE_CODES,
    TRANSLATION_PROFILES,
    PdfEngineError,
    count_pdf_pages,
    page_sizes,
    billable_page_indices,
    rebuild_pdf,
    render_layout_previews,
    render_page_previews,
    translate_pdf,
)
from backend.services.users import BalanceError, charge_pages, refund_pages

logger = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_FINISHING: set[int] = set()


class DocumentError(Exception):
    """Expected document-layer failure."""


def parse_page_range(
    page_from: int | None,
    page_to: int | None,
    pages: str | None,
    total_pages: int,
    *,
    limit: int | None = None,
) -> list[int]:
    indices: set[int] = set()
    if pages and pages.strip():
        for part in pages.split(","):
            piece = part.strip()
            if not piece:
                continue
            if "-" in piece:
                start_s, end_s = piece.split("-", 1)
                start, end = int(start_s), int(end_s)
                if start > end:
                    start, end = end, start
                indices.update(range(start, end + 1))
            else:
                indices.add(int(piece))
    elif page_from or page_to:
        start = page_from or 1
        end = page_to or total_pages
        if start > end:
            start, end = end, start
        indices.update(range(start, end + 1))
    else:
        indices.update(range(1, total_pages + 1))
    zero_based = [index - 1 for index in sorted(indices) if 1 <= index <= total_pages]
    if not zero_based:
        raise DocumentError("Указанный диапазон страниц пуст.")
    if limit is not None:
        return zero_based[:limit]
    return zero_based


def normalize_profile(profile: str | None) -> str:
    value = (profile or "general").strip().lower()
    if value not in TRANSLATION_PROFILES:
        raise DocumentError("Неизвестный профиль перевода. Доступны: general, legal, technical, marketplace.")
    return value


def normalize_source_lang(source_lang: str | None, fallback: str) -> str:
    value = (source_lang or "").strip().lower() or (fallback or "auto").strip().lower() or "auto"
    if value not in SOURCE_LANGUAGE_CODES:
        raise DocumentError("Неизвестный язык оригинала.")
    return value


def normalize_target_lang(target_lang: str | None, fallback: str) -> str:
    value = (target_lang or "").strip().lower() or (fallback or "ru").strip().lower() or "ru"
    if value == "auto" or value not in SOURCE_LANGUAGE_CODES:
        raise DocumentError("Неизвестный язык перевода.")
    return value


def document_dir(settings: Settings, user_id: int, document_id: int) -> Path:
    path = settings.resolved_data_dir / "files" / str(user_id) / str(document_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def translate_for_user(
    session: AsyncSession,
    settings: Settings,
    user: User,
    *,
    source_bytes: bytes,
    filename: str,
    profile: str,
    page_from: int | None = None,
    page_to: int | None = None,
    pages: str | None = None,
    page_limit: int | None = None,
    source_lang: str | None = None,
    target_lang: str | None = None,
    progressive: bool = False,
) -> Document:
    profile_name = normalize_profile(profile)
    resolved_source = normalize_source_lang(source_lang, settings.source_lang)
    resolved_target = normalize_target_lang(target_lang, settings.target_lang)
    safe_name = _safe_filename(filename)
    staging_dir = settings.resolved_data_dir / "tmp"
    staging_dir.mkdir(parents=True, exist_ok=True)
    staging = staging_dir / f"upload-{user.id}-{time_ns()}.pdf"
    staging.write_bytes(source_bytes)

    try:
        total_pages = await asyncio.to_thread(count_pdf_pages, staging)
        requested = parse_page_range(
            page_from,
            page_to,
            pages,
            total_pages,
            limit=page_limit,
        )
        billable = set(
            await asyncio.to_thread(
                billable_page_indices,
                staging,
                requested,
                source_lang=resolved_source,
                target_lang=resolved_target,
            )
        )
        billable_count = sum(1 for index in requested if index in billable)
        if settings.page_limits_enabled and billable_count and user.pages_balance <= 0:
            raise BalanceError("Недостаточно страниц на балансе.")
        charged = await charge_pages(session, user, billable_count) if billable_count else 0
        selected = _affordable_prefix(requested, billable, charged if settings.page_limits_enabled else billable_count)
        if not selected:
            raise BalanceError("Недостаточно страниц на балансе.")
        document = Document(
            user_id=user.id,
            filename=safe_name,
            total_pages=total_pages,
            translated_pages=0,
            blocks_json="[]",
            original_pdf_path="",
            result_pdf_path=None,
            profile=profile_name,
            source_lang=resolved_source,
            target_lang=resolved_target,
            status="translating",
            charged_pages=charged,
            job_pages_json=json.dumps(selected),
            error_message="",
            created_at=datetime.utcnow(),
        )
        session.add(document)
        await session.commit()
        await session.refresh(document)

        folder = document_dir(settings, user.id, document.id)
        original = folder / "original.pdf"
        result = folder / "result.pdf"
        original.write_bytes(source_bytes)
        document.original_pdf_path = str(original)
        await session.commit()

        first_batch = selected[:1] if progressive and len(selected) > 1 else selected
        try:
            translation = await asyncio.to_thread(
                translate_pdf,
                original,
                result,
                source_lang=resolved_source,
                target_lang=resolved_target,
                profile=profile_name,
                page_indices=set(first_batch),
            )
        except Exception as exc:
            await refund_pages(session, user, charged)
            document.status = "failed"
            document.charged_pages = 0
            document.error_message = (
                str(exc)
                if isinstance(exc, (PdfEngineError, DocumentError))
                else "Не удалось перевести файл. Страницы вернулись на баланс."
            )[:512]
            await session.commit()
            raise

        await asyncio.to_thread(
            render_page_previews,
            result if result.is_file() else original,
            folder / "previews",
            page_indices=first_batch,
        )
        document.result_pdf_path = str(result)
        document.translated_pages = len(first_batch)
        document.status = "translating" if len(first_batch) < len(selected) else "ready"
        document.blocks_json = json.dumps(
            [block.to_dict() for block in translation.editor_blocks],
            ensure_ascii=False,
        )
        await session.commit()
        await session.refresh(document)
        return document
    finally:
        staging.unlink(missing_ok=True)


def _affordable_prefix(requested: list[int], billable: set[int], budget: int) -> list[int]:
    """Take pages in order until the next billable page no longer fits in the budget."""

    selected: list[int] = []
    used = 0
    for index in requested:
        if index in billable:
            if used >= budget:
                break
            used += 1
        selected.append(index)
    return selected


def pages_due(document: Document) -> int:
    """Billable pages that are not translated yet."""

    remaining = list(range(document.translated_pages or 0, document.total_pages or 0))
    if not remaining or not document.original_pdf_path:
        return max(0, (document.total_pages or 0) - (document.translated_pages or 0))
    return len(
        billable_page_indices(
            document.original_pdf_path,
            remaining,
            source_lang=document.source_lang or "auto",
            target_lang=document.target_lang or "ru",
        )
    )


def job_page_indices(document: Document) -> list[int]:
    """Return the charged 0-based pages of the current translation job."""

    try:
        payload = json.loads(document.job_pages_json or "[]")
    except json.JSONDecodeError:
        payload = []
    if not isinstance(payload, list):
        return []
    pages: list[int] = []
    for item in payload:
        try:
            pages.append(int(item))
        except (TypeError, ValueError):
            continue
    return pages


async def _append_page_translation(
    session: AsyncSession,
    settings: Settings,
    document: Document,
    page_index: int,
) -> None:
    """Translate one more charged page and rebuild the result PDF."""

    original = Path(document.original_pdf_path)
    folder = document_dir(settings, document.user_id, document.id)
    partial = folder / "continue.pdf"
    try:
        translation = await asyncio.to_thread(
            translate_pdf,
            original,
            partial,
            source_lang=document.source_lang or settings.source_lang,
            target_lang=document.target_lang or settings.target_lang,
            profile=document.profile or "general",
            page_indices={page_index},
        )
        merged = load_blocks(document) + [block.to_dict() for block in translation.editor_blocks]
        result = folder / "result.pdf"
        rebuilt = await asyncio.to_thread(rebuild_pdf, original, result, merged)
        await asyncio.to_thread(
            render_page_previews,
            result,
            folder / "previews",
            page_indices=[page_index],
        )
    finally:
        partial.unlink(missing_ok=True)

    document.result_pdf_path = str(result)
    document.blocks_json = json.dumps(
        [block.to_dict() for block in rebuilt.editor_blocks],
        ensure_ascii=False,
    )
    document.translated_pages = min(document.total_pages, document.translated_pages + 1)
    await session.commit()
    await session.refresh(document)


async def finish_document_translation(document_id: int, user_id: int, settings: Settings | None = None) -> None:
    """Translate the remaining charged pages after the editor is already open."""

    if document_id in _FINISHING:
        return
    _FINISHING.add(document_id)
    settings = settings or get_settings()
    try:
        async with session_factory()() as session:
            document = await session.get(Document, document_id)
            user = await session.get(User, user_id)
            if document is None or user is None or document.user_id != user_id:
                return
            if (document.status or "ready") != "translating":
                return
            pages = job_page_indices(document)
            try:
                while document.translated_pages < len(pages):
                    page_index = pages[document.translated_pages]
                    await _append_page_translation(session, settings, document, page_index)
            except Exception:
                logger.exception("Не удалось доперевести документ %s", document_id)
                unfinished_pages = pages[document.translated_pages :]
                unfinished = await asyncio.to_thread(
                    billable_page_indices,
                    Path(document.original_pdf_path),
                    unfinished_pages,
                    source_lang=document.source_lang or settings.source_lang,
                    target_lang=document.target_lang or settings.target_lang,
                )
                await refund_pages(session, user, len(unfinished))
                document.status = "failed"
                document.error_message = "Не удалось доперевести остальные страницы. Непереведённые страницы вернулись на баланс."
                await session.commit()
                return
            document.status = "ready"
            document.error_message = ""
            await session.commit()
    finally:
        _FINISHING.discard(document_id)


def schedule_finish_translation(document_id: int, user_id: int, settings: Settings | None = None) -> None:
    """Start the remaining translation without blocking the upload response."""

    asyncio.create_task(finish_document_translation(document_id, user_id, settings))


async def resume_unfinished_translations(settings: Settings | None = None) -> None:
    """Restart translations that were interrupted by a process restart."""

    settings = settings or get_settings()
    async with session_factory()() as session:
        result = await session.execute(select(Document).where(Document.status == "translating"))
        documents = list(result.scalars())
    for document in documents:
        if document.translated_pages <= 0 or not document.result_pdf_path:
            continue
        schedule_finish_translation(document.id, document.user_id, settings)
    await fail_interrupted_uploads(settings)


async def fail_interrupted_uploads(settings: Settings | None = None) -> None:
    """Mark uploads killed before the first page and return their pages."""

    settings = settings or get_settings()
    async with session_factory()() as session:
        result = await session.execute(
            select(Document).where(
                Document.translated_pages == 0,
                Document.status != "failed",
            )
        )
        documents = list(result.scalars())
        for document in documents:
            if document.result_pdf_path:
                continue
            user = await session.get(User, document.user_id)
            charged = int(document.charged_pages or 0)
            if user is not None and charged > 0:
                await refund_pages(session, user, charged)
            document.charged_pages = 0
            document.status = "failed"
            document.error_message = "Перевод прервался. Страницы вернулись на баланс. Загрузите файл ещё раз."
        if documents:
            await session.commit()


async def continue_document(
    session: AsyncSession,
    settings: Settings,
    user: User,
    document_id: int,
) -> Document:
    """Translate the next unpaid pages of an existing document."""

    document = await get_owned_document(session, user, document_id)
    if (document.status or "ready") == "translating":
        raise DocumentError("Перевод ещё идёт. Дождитесь окончания.")
    original = Path(document.original_pdf_path)
    if not original.is_file():
        raise DocumentError("Исходный PDF не найден.")
    remaining = list(range(document.translated_pages, document.total_pages))
    if not remaining:
        raise DocumentError("Все страницы этого файла уже переведены.")

    billable = set(
        await asyncio.to_thread(
            billable_page_indices,
            original,
            remaining,
            source_lang=document.source_lang or settings.source_lang,
            target_lang=document.target_lang or settings.target_lang,
        )
    )
    billable_count = sum(1 for index in remaining if index in billable)
    charged = await charge_pages(session, user, billable_count) if billable_count else 0
    selected = _affordable_prefix(
        remaining,
        billable,
        charged if settings.page_limits_enabled else billable_count,
    )
    if not selected:
        raise DocumentError("Все страницы этого файла уже переведены.")
    folder = document_dir(settings, user.id, document.id)
    partial = folder / "continue.pdf"
    try:
        translation = await asyncio.to_thread(
            translate_pdf,
            original,
            partial,
            source_lang=document.source_lang or settings.source_lang,
            target_lang=document.target_lang or settings.target_lang,
            profile=document.profile or "general",
            page_indices=set(selected),
        )
        merged = load_blocks(document) + [block.to_dict() for block in translation.editor_blocks]
        result = folder / "result.pdf"
        rebuilt = await asyncio.to_thread(rebuild_pdf, original, result, merged)
        pages = rebuilt.translated_page_indices
        await asyncio.to_thread(render_page_previews, result, folder / "previews", page_indices=pages)
    except Exception:
        await refund_pages(session, user, charged)
        raise
    finally:
        partial.unlink(missing_ok=True)

    document.result_pdf_path = str(result)
    document.blocks_json = json.dumps(
        [block.to_dict() for block in rebuilt.editor_blocks],
        ensure_ascii=False,
    )
    document.translated_pages = min(document.total_pages, document.translated_pages + len(selected))
    await session.commit()
    await session.refresh(document)
    return document


async def rebuild_document(
    session: AsyncSession,
    settings: Settings,
    user: User,
    document_id: int,
    blocks: list[dict],
) -> Document:
    document = await get_owned_document(session, user, document_id)
    if (document.status or "ready") == "translating":
        raise DocumentError("Перевод ещё идёт. Дождитесь окончания.")
    original = Path(document.original_pdf_path)
    if not original.is_file():
        raise DocumentError("Исходный PDF не найден.")
    folder = document_dir(settings, user.id, document.id)
    result = folder / "result.pdf"
    rebuilt = await asyncio.to_thread(rebuild_pdf, original, result, blocks)
    pages = rebuilt.translated_page_indices
    await asyncio.to_thread(render_page_previews, result, folder / "previews", page_indices=pages)
    document.result_pdf_path = str(result)
    document.blocks_json = json.dumps(
        [block.to_dict() for block in rebuilt.editor_blocks],
        ensure_ascii=False,
    )
    document.translated_pages = len(pages)
    await session.commit()
    await session.refresh(document)
    return document


async def get_owned_document(session: AsyncSession, user: User, document_id: int) -> Document:
    result = await session.execute(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )
    document = result.scalar_one_or_none()
    if document is None:
        raise DocumentError("Документ не найден.")
    return document


def preview_paths(document: Document) -> list[Path]:
    return _page_pngs(document, "previews")


def _preview_page_number(path: Path) -> int:
    """Parse ``page-12.png`` as 12. Lexicographic name sort breaks 10+ pages."""

    stem = path.stem
    if "-" not in stem:
        return 0
    try:
        return int(stem.rsplit("-", 1)[-1])
    except ValueError:
        return 0


def _page_pngs(document: Document, folder_name: str) -> list[Path]:
    if not document.original_pdf_path:
        return []
    folder = Path(document.original_pdf_path).parent / folder_name
    if not folder.is_dir():
        return []
    return sorted(folder.glob("page-*.png"), key=_preview_page_number)


def page_metrics(document: Document) -> list[dict[str, float | int]]:
    path = Path(document.original_pdf_path)
    if not path.is_file():
        return []
    sizes = page_sizes(path)
    return [
        {"page": index + 1, "width": width, "height": height}
        for index, (width, height) in enumerate(sizes)
    ]


def layout_signature(blocks: list[dict]) -> str:
    """Stable key for the text rectangles stripped from the layout preview."""

    rects: list[list[float]] = []
    for block in blocks:
        raw = block.get("bbox") or [0, 0, 0, 0]
        if len(raw) < 4:
            continue
        rects.append([round(float(raw[0]), 2), round(float(raw[1]), 2), round(float(raw[2]), 2), round(float(raw[3]), 2)])
    # v2: also bleach image/OCR glyphs on the PNG (redaction alone cannot).
    payload = json.dumps({"v": 2, "rects": rects}, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ensure_layout_preview(document: Document, page: int) -> Path:
    """Render one blank page layout. ``page`` is 1-based.

    The PNG keeps tables, frames, fills and images from the original PDF and
    drops glyphs that belong to editable blocks.
    """

    original = Path(document.original_pdf_path)
    if not original.is_file():
        raise DocumentError("Исходный PDF не найден.")
    if page < 1:
        raise DocumentError("Макет страницы не найден.")
    page_blocks = [
        block for block in load_blocks(document) if int(block.get("page_index") or 0) == page - 1
    ]
    signature = layout_signature(page_blocks)
    folder = original.parent / "layout"
    dest = folder / f"page-{page}.png"
    stamp = folder / f"page-{page}.stamp"
    if dest.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8") == signature:
        return dest
    written = render_layout_previews(original, folder, page_blocks, page_indices=[page - 1])
    if not dest.is_file():
        if written:
            return written[0]
        raise DocumentError("Макет страницы не найден.")
    stamp.write_text(signature, encoding="utf-8")
    return dest


def ensure_original_preview(document: Document, page: int) -> Path:
    """Render one original page PNG. ``page`` is 1-based."""

    original = Path(document.original_pdf_path)
    if not original.is_file():
        raise DocumentError("Исходный PDF не найден.")
    if page < 1:
        raise DocumentError("Превью страницы не найдено.")
    folder = original.parent / "originals"
    dest = folder / f"page-{page}.png"
    if dest.is_file():
        return dest
    written = render_page_previews(original, folder, page_indices=[page - 1])
    if dest.is_file():
        return dest
    if written:
        return written[0]
    raise DocumentError("Превью страницы не найдено.")


def load_blocks(document: Document) -> list[dict]:
    try:
        payload = json.loads(document.blocks_json or "[]")
    except json.JSONDecodeError as exc:
        raise PdfEngineError("Не удалось прочитать блоки документа.") from exc
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _safe_filename(name: str) -> str:
    raw = Path(name).name or "document.pdf"
    cleaned = _SAFE_NAME.sub("_", raw).strip("._")
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned or 'document'}.pdf"
    return cleaned[:180]
