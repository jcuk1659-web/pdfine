"""Translate a PDF by text blocks, keeping images, vector tables, and bbox layout.

Pipeline:
1. Read type-0 blocks with ``page.get_text("dict")`` and their bboxes.
2. Translate those strings through an OpenAI-compatible chat API.
3. Redact only the glyphs (``fill=False``, images and line art kept).
4. Draw the translation with a Unicode TTF, shrinking the font until it fits.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

import httpx
import pymupdf

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

_MIN_FONT_SIZE = 4.5
_ALIGN_LEFT = 0
_ALIGN_CENTER = 1
_ALIGN_RIGHT = 2

_NEW_ITEM_RE = re.compile(r"^(?:[•●▪‣*]|\-\s|\d{1,3}[.)])")
_MARKER_RE = re.compile(r"^(\s*(?:[•●▪‣*]|\-\s|\d{1,3}[.)])\s*)")
_URL_RE = re.compile(r"https?://\S+")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
_THOUSANDS_RE = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[\u00A0\u202F\u2009 ]\d{3})+)([.,]\d+)?"
)
_TABLE_PAD_RIGHT = 4.5
_LINE_GAP_SPLIT = 4.0
# OCR still runs when a page has fewer native marks than this.
_OCR_SPARSE_NATIVE_LIMIT = 12

_GLYPH_REPLACEMENTS = {
    "℃": "°C",
    "℉": "°F",
    "Ω": "Ohm",
    "Ω": "Ohm",
    "µ": "u",
    "≠": "!=",
    "≈": "~",
    "㎡": "m2",
    "㎜": "mm",
    "㎝": "cm",
    "㎞": "km",
    "㎏": "kg",
    "\u3000": " ",
    "；": ";",
    "：": ":",
    "（": "(",
    "）": ")",
    "，": ",",
    "。": ".",
}
# Kept when the face has the glyph. Arial has these; a fallback face may not.
_GLYPH_FALLBACKS = {
    "≤": "<=",
    "≥": ">=",
    "×": "x",
    "÷": "/",
    "−": "-",
    "–": "-",
    "—": "-",
    "·": ".",
    "•": "-",
}
_LATIN_TITLE_RE = re.compile(
    r"[A-Z][A-Z0-9&/'-]*(?:[ \t\u00a0]+[A-Z][A-Z0-9&/'-]*)+"
)

TRANSLATION_PROFILES = ("general", "legal", "technical", "marketplace")
_PROFILE_HINTS = {
    "general": (
        " Translate journal titles, abstracts, section headings, body paragraphs and "
        "figure/table captions fully — never leave an English paragraph under a translated heading. "
        "Keep chemical element symbols, alloy codes (e.g. AXMZ1000, EF-T6, DRX), DOI and URLs unchanged."
    ),
    "legal": " Legal/contract register; keep party names and clause numbers.",
    "technical": " Datasheet style; keep units, model codes and tolerances.",
    "marketplace": " Short marketplace listing copy; keep brand names and SKUs.",
}

SOURCE_LANGUAGE_CODES = frozenset(
    {
        "auto",
        "ru",
        "en",
        "de",
        "fr",
        "es",
        "it",
        "pt",
        "zh",
        "ja",
        "ko",
        "uk",
        "kk",
        "be",
        "tg",
        "uz",
        "ky",
        "tr",
        "ar",
        "pl",
    }
)


_LANGUAGE_NAMES = {
    "auto": "the language of the fragment",
    "ru": "Russian",
    "en": "English",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "uk": "Ukrainian",
    "kk": "Kazakh",
    "be": "Belarusian",
    "tg": "Tajik",
    "uz": "Uzbek",
    "ky": "Kyrgyz",
    "tr": "Turkish",
    "ar": "Arabic",
    "pl": "Polish",
}


class PdfEngineError(Exception):
    """Expected failure the caller can show to a user."""


class _ParseError(Exception):
    """Model response could not be mapped back onto the batch."""


@dataclass(slots=True)
class TextBlock:
    """One visual text block and the geometry the translation must reuse."""

    page_index: int
    bbox: tuple[float, float, float, float]
    text: str
    font_size: float
    color: tuple[float, float, float]
    bold: bool
    align: int
    single_line: bool
    background: tuple[float, float, float] | None
    in_table: bool = False
    paint_bbox: tuple[float, float, float, float] | None = None
    # OCR overlays sit on pixels; paint an opaque plate before drawing text.
    cover_source: bool = False


@dataclass(slots=True)
class EditorBlock:
    """Block payload for the web editor and rebuild."""

    id: str
    page_index: int
    bbox: tuple[float, float, float, float]
    text: str
    translation: str
    font_size: float
    color: tuple[float, float, float]
    bold: bool
    align: int
    single_line: bool
    background: tuple[float, float, float] | None
    in_table: bool = False
    cover_source: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "page_index": self.page_index,
            "bbox": list(self.bbox),
            "text": self.text,
            "translation": self.translation,
            "font_size": self.font_size,
            "color": list(self.color),
            "bold": self.bold,
            "align": self.align,
            "single_line": self.single_line,
            "background": list(self.background) if self.background is not None else None,
            "in_table": self.in_table,
            "cover_source": self.cover_source,
        }

    def to_text_block(self) -> TextBlock:
        return TextBlock(
            page_index=self.page_index,
            bbox=self.bbox,
            text=self.text,
            font_size=self.font_size,
            color=self.color,
            bold=self.bold,
            align=self.align,
            single_line=self.single_line,
            background=self.background,
            in_table=self.in_table,
            cover_source=self.cover_source,
        )


def editor_block_from_dict(payload: dict, fallback_index: int = 0) -> EditorBlock:
    bbox_raw = payload.get("bbox") or (0, 0, 0, 0)
    bbox = (float(bbox_raw[0]), float(bbox_raw[1]), float(bbox_raw[2]), float(bbox_raw[3]))
    color_raw = payload.get("color") or (0, 0, 0)
    color = (float(color_raw[0]), float(color_raw[1]), float(color_raw[2]))
    background = payload.get("background")
    bg_tuple: tuple[float, float, float] | None = None
    if background is not None and len(background) >= 3:
        bg_tuple = (float(background[0]), float(background[1]), float(background[2]))
    source_text = str(payload.get("text") or "")
    translation = str(payload.get("translation") if payload.get("translation") is not None else source_text)
    return EditorBlock(
        id=str(payload.get("id") or f"b{fallback_index}"),
        page_index=int(payload.get("page_index") or 0),
        bbox=bbox,
        text=source_text,
        translation=translation,
        font_size=float(payload.get("font_size") or 11),
        color=color,
        bold=bool(payload.get("bold")),
        align=int(payload.get("align") or 0),
        single_line=bool(payload.get("single_line", True)),
        background=bg_tuple,
        in_table=bool(payload.get("in_table")),
        cover_source=bool(payload.get("cover_source")),
    )


@dataclass(slots=True)
class TranslationResult:
    source_path: Path
    output_path: Path
    pages: int
    blocks_total: int
    blocks_translated: int
    editor_blocks: list[EditorBlock] = field(default_factory=list)
    translated_page_indices: list[int] = field(default_factory=list)


@dataclass(slots=True)
class _FontAssets:
    regular_path: Path
    bold_path: Path
    regular_name: str
    bold_name: str
    regular: pymupdf.Font
    bold: pymupdf.Font


def extract_text_blocks(
    source: str | Path,
    *,
    page_indices: set[int] | None = None,
) -> list[TextBlock]:
    """Return text blocks with bboxes. Images and vector drawings stay unread."""

    path = Path(source)
    if not path.is_file():
        raise PdfEngineError(f"Файл не найден: {path}")
    try:
        document = pymupdf.open(path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    try:
        _ensure_open_document(document)
        return _extract_document(document, page_indices=page_indices)
    finally:
        document.close()


def count_pdf_pages(source: str | Path) -> int:
    path = Path(source)
    if not path.is_file():
        raise PdfEngineError(f"Файл не найден: {path}")
    try:
        document = pymupdf.open(path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    try:
        _ensure_open_document(document)
        return int(document.page_count)
    finally:
        document.close()


def billable_page_indices(
    source: str | Path,
    page_indices: list[int],
    *,
    source_lang: str = "auto",
    target_lang: str = "ru",
) -> list[int]:
    """Pages that need paid translation. Empty and already-target pages are free.

    A scan stays billable: the text is inside the image and is only visible
    after OCR. A short Russian stamp on that image does not make the page free.
    """

    path = Path(source)
    if not path.is_file():
        raise PdfEngineError(f"Файл не найден: {path}")
    try:
        document = pymupdf.open(path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    billable: list[int] = []
    try:
        _ensure_open_document(document)
        for page_index in page_indices:
            if page_index < 0 or page_index >= document.page_count:
                continue
            if _page_is_billable(document[page_index], source_lang, target_lang):
                billable.append(page_index)
    finally:
        document.close()
    return billable


def _page_has_raster_images(page: pymupdf.Page) -> bool:
    try:
        return bool(page.get_images(full=True))
    except Exception:
        return False


def _page_native_marks(page: pymupdf.Page) -> int:
    return len(re.findall(r"\S", page.get_text("text") or ""))


def _page_is_billable(page: pymupdf.Page, source_lang: str, target_lang: str) -> bool:
    text = page.get_text("text") or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    images = _page_has_raster_images(page)
    if not any(any(char.isalpha() for char in line) for line in lines):
        return images
    for line in lines:
        if (
            _needs_translation(line)
            and not _already_in_target(line, target_lang, source_lang)
            and not _unreadable_source(line)
        ):
            return True
    # OCR still reads a scan when the text layer is only a short stamp.
    if images and _page_native_marks(page) < _OCR_SPARSE_NATIVE_LIMIT:
        return True
    return False


def page_sizes(source: str | Path) -> list[tuple[float, float]]:
    """Return each page size in PDF points, in page order."""

    path = Path(source)
    if not path.is_file():
        raise PdfEngineError(f"Файл не найден: {path}")
    try:
        document = pymupdf.open(path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    try:
        _ensure_open_document(document)
        return [
            (float(page.rect.width), float(page.rect.height))
            for page in document
        ]
    finally:
        document.close()


def render_page_previews(
    source: str | Path,
    output_dir: str | Path,
    *,
    page_indices: list[int] | None = None,
    scale: float = 1.4,
) -> list[Path]:
    """Write PNG previews for the given 0-based page indices."""

    path = Path(source)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        document = pymupdf.open(path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    written: list[Path] = []
    try:
        _ensure_open_document(document)
        indices = page_indices if page_indices is not None else list(range(document.page_count))
        matrix = pymupdf.Matrix(scale, scale)
        for page_index in indices:
            if page_index < 0 or page_index >= document.page_count:
                continue
            page = document[page_index]
            pixmap = page.get_pixmap(matrix=_capped_matrix(page, scale), alpha=False)
            dest = out / f"page-{page_index + 1}.png"
            pixmap.save(str(dest))
            written.append(dest)
    finally:
        document.close()
    return written


def render_layout_previews(
    source: str | Path,
    output_dir: str | Path,
    blocks: list[EditorBlock] | list[dict],
    *,
    page_indices: list[int] | None = None,
    scale: float = 1.4,
) -> list[Path]:
    """PNG of the page furniture with editor-block text removed.

    Tables, rules, fills and images stay. Glyphs that belong to editable
    blocks are redacted in memory and are not written back to the source PDF.
    """

    path = Path(source)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    parsed = [
        item if isinstance(item, EditorBlock) else editor_block_from_dict(item, index)
        for index, item in enumerate(blocks)
    ]
    try:
        document = pymupdf.open(path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    written: list[Path] = []
    try:
        _ensure_open_document(document)
        indices = page_indices if page_indices is not None else list(range(document.page_count))
        matrix = pymupdf.Matrix(scale, scale)
        for page_index in indices:
            if page_index < 0 or page_index >= document.page_count:
                continue
            page = document[page_index]
            rects: list[pymupdf.Rect] = []
            for block in parsed:
                if block.page_index != page_index:
                    continue
                rect = _expanded_rect(block.to_text_block(), page)
                if rect is not None:
                    rects.append(rect)
            if rects:
                try:
                    page.clean_contents()
                except (RuntimeError, ValueError):
                    logger.debug("clean_contents пропущен", exc_info=True)
                _redact_text(page, rects)
            page_scale = _capped_scale(page, scale)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(page_scale, page_scale), alpha=False)
            paper = _page_background_rgb(page)
            # Image / OCR glyphs survive redaction (images=NONE). Bleach those
            # boxes on the PNG so the editor overlay is not double English.
            for block in parsed:
                if block.page_index != page_index:
                    continue
                _bleach_pixmap_rect(pixmap, block.bbox, page_scale, fill=paper)
            dest = out / f"page-{page_index + 1}.png"
            pixmap.save(str(dest))
            written.append(dest)
    finally:
        document.close()
    return written


def translate_pdf(
    source: str | Path,
    output: str | Path,
    *,
    source_lang: str | None = None,
    target_lang: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    font_path: str | Path | None = None,
    bold_font_path: str | Path | None = None,
    page_indices: set[int] | None = None,
    profile: str = "general",
) -> TranslationResult:
    """Translate ``source`` into ``output`` without rebuilding the page."""

    _load_env()
    source_path = Path(source)
    output_path = Path(output)
    if not source_path.is_file():
        raise PdfEngineError(f"Файл не найден: {source_path}")

    source_lang = (source_lang or os.getenv("SOURCE_LANG") or "auto").strip() or "auto"
    target_lang = (target_lang or os.getenv("TARGET_LANG") or "ru").strip() or "ru"

    try:
        document = pymupdf.open(source_path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc

    partial = output_path.with_name(output_path.name + ".partial")
    try:
        _ensure_open_document(document)
        if document.page_count == 0:
            raise PdfEngineError("В PDF нет страниц.")
        pages = document.page_count
        selected_pages = _normalize_page_indices(page_indices, pages)
        blocks = _extract_document(document, page_indices=set(selected_pages))
        ocr_blocks = _ocr_image_text_blocks(
            document,
            page_indices=set(selected_pages),
            existing=blocks,
            source_lang=source_lang,
        )
        if ocr_blocks:
            logger.info("OCR: добавлено блоков с картинок: %s", len(ocr_blocks))
            blocks = blocks + ocr_blocks
        logger.info("Страниц: %s, текстовых блоков: %s", pages, len(blocks))
        if not any(_needs_translation(block.text) for block in blocks):
            if _page_has_images(document, set(selected_pages)):
                if _ocr_enabled():
                    raise PdfEngineError(
                        "Не удалось прочитать текст на скане. "
                        "Загрузите более чёткий PDF или файл, где текст можно выделить."
                    )
                raise PdfEngineError(
                    "Похоже на скан или текст только на картинках. "
                    "Включите OCR_ENABLED=true в .env и установите Tesseract, "
                    "либо сделайте OCR заранее."
                )
            document.close()
            document = None
            _copy_output(source_path, output_path)
            return TranslationResult(
                source_path=source_path,
                output_path=output_path,
                pages=pages,
                blocks_total=len(blocks),
                blocks_translated=0,
                editor_blocks=_to_editor_blocks(blocks, {}),
                translated_page_indices=selected_pages,
            )

        key = (api_key or os.getenv("OPENAI_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or "").strip()
        if not key:
            raise PdfEngineError(
                "Нет ключа API. Укажите OPENAI_API_KEY или DEEPSEEK_API_KEY в .env."
            )
        endpoint = (
            base_url
            or os.getenv("OPENAI_BASE_URL")
            or os.getenv("DEEPSEEK_BASE_URL")
            or "https://api.deepseek.com"
        ).strip()
        model_name = (
            model or os.getenv("OPENAI_MODEL") or os.getenv("DEEPSEEK_MODEL") or "deepseek-chat"
        ).strip()
        fonts = _load_fonts(font_path, bold_font_path)
        logger.info("Шрифт: %s", fonts.regular_path)
        if fonts.bold_path != fonts.regular_path:
            logger.info("Жирный шрифт: %s", fonts.bold_path)

        jobs, translations = _translated_jobs(
            blocks,
            source_lang=source_lang,
            target_lang=target_lang,
            api_key=key,
            base_url=endpoint,
            model=model_name,
            profile=profile,
        )
        editor_blocks = _to_editor_blocks(blocks, translations)
        translated_count = len(jobs)
        if not jobs:
            document.close()
            document = None
            _copy_output(source_path, output_path)
            return TranslationResult(
                source_path=source_path,
                output_path=output_path,
                pages=pages,
                blocks_total=len(blocks),
                blocks_translated=0,
                editor_blocks=editor_blocks,
                translated_page_indices=selected_pages,
            )

        jobs = _include_source_font_runs(blocks, jobs, fonts)
        _render(document, jobs, fonts)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        document.save(str(partial), garbage=4, deflate=True)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    finally:
        if document is not None:
            document.close()

    partial.replace(output_path)
    logger.info("Сохранено: %s (переведено блоков: %s)", output_path, translated_count)
    return TranslationResult(
        source_path=source_path,
        output_path=output_path,
        pages=pages,
        blocks_total=len(blocks),
        blocks_translated=translated_count,
        editor_blocks=editor_blocks,
        translated_page_indices=selected_pages,
    )


def rebuild_pdf(
    source: str | Path,
    output: str | Path,
    editor_blocks: list[EditorBlock] | list[dict],
    *,
    font_path: str | Path | None = None,
    bold_font_path: str | Path | None = None,
) -> TranslationResult:
    """Write edited translations into the original PDF using the same bboxes."""

    _load_env()
    source_path = Path(source)
    output_path = Path(output)
    if not source_path.is_file():
        raise PdfEngineError(f"Файл не найден: {source_path}")
    parsed = [
        item if isinstance(item, EditorBlock) else editor_block_from_dict(item, index)
        for index, item in enumerate(editor_blocks)
    ]
    jobs: list[tuple[TextBlock, str]] = []
    for item in parsed:
        chosen = item.translation if item.translation.strip() else item.text
        prepared = _sanitize_pdf_text(chosen)
        if not prepared.strip():
            continue
        block = item.to_text_block()
        jobs.append((block, prepared))
    try:
        document = pymupdf.open(source_path)
    except pymupdf.FileDataError as exc:
        raise PdfEngineError(f"Не удалось открыть PDF: {exc}") from exc
    partial = output_path.with_name(output_path.name + ".partial")
    try:
        _ensure_open_document(document)
        pages = document.page_count
        fonts = _load_fonts(font_path, bold_font_path)
        if jobs:
            # Fit like translate_pdf. exact_size=True kept the source size,
            # wrapped Cyrillic past the one-line bbox, then dropped the rest
            # ("Текст обрезан в блоке") — headers became just «Тестовая».
            _render(document, jobs, fonts, exact_size=False)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        document.save(str(partial), garbage=4, deflate=True)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    finally:
        document.close()
    partial.replace(output_path)
    translated_pages = sorted({item.page_index for item in parsed})
    return TranslationResult(
        source_path=source_path,
        output_path=output_path,
        pages=pages,
        blocks_total=len(parsed),
        blocks_translated=len(jobs),
        editor_blocks=parsed,
        translated_page_indices=translated_pages,
    )


def _copy_output(source_path: Path, output_path: Path) -> None:
    if source_path.resolve() == output_path.resolve():
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, output_path)


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(_PROJECT_ROOT / ".env")


def looks_like_pdf(payload: bytes) -> bool:
    """True when the upload starts with a PDF header, allowing a short prefix."""

    return b"%PDF" in payload[:1024]


def _ensure_open_document(document: pymupdf.Document) -> None:
    if not document.is_pdf:
        raise PdfEngineError("Нужен файл PDF.")
    if document.needs_pass:
        raise PdfEngineError("PDF закрыт паролем. Снимите пароль и повторите.")


def _text_flags() -> int:
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE
    flags |= getattr(pymupdf, "TEXT_DEHYPHENATE", 0)
    preserve_images = getattr(pymupdf, "TEXT_PRESERVE_IMAGES", 0)
    return flags & ~preserve_images


def _normalize_page_indices(page_indices: set[int] | None, page_count: int) -> list[int]:
    if page_count <= 0:
        return []
    if not page_indices:
        return list(range(page_count))
    selected = sorted(index for index in page_indices if 0 <= index < page_count)
    if not selected:
        raise PdfEngineError("Указанный диапазон страниц пуст.")
    return selected


def _to_editor_blocks(blocks: list[TextBlock], translations: dict[int, str]) -> list[EditorBlock]:
    result: list[EditorBlock] = []
    for index, block in enumerate(blocks):
        translation = translations.get(id(block), block.text)
        result.append(
            EditorBlock(
                id=f"p{block.page_index}-b{index}",
                page_index=block.page_index,
                bbox=block.bbox,
                text=block.text,
                translation=translation,
                font_size=block.font_size,
                color=block.color,
                bold=block.bold,
                align=block.align,
                single_line=block.single_line,
                background=block.background,
                in_table=block.in_table,
                cover_source=block.cover_source,
            )
        )
    return result


def _extract_document(
    document: pymupdf.Document,
    *,
    page_indices: set[int] | None = None,
) -> list[TextBlock]:
    flags = _text_flags()
    blocks: list[TextBlock] = []
    for page_index, page in enumerate(document):
        if page_indices is not None and page_index not in page_indices:
            continue
        try:
            raw = page.get_text("dict", flags=flags, sort=True)
        except TypeError:
            raw = page.get_text("dict", flags=flags)
        grid = _table_grid(page)
        page_blocks: list[TextBlock] = []
        for block in raw.get("blocks") or []:
            if int(block.get("type", 0)) != 0:
                continue
            for extracted in _blocks_from_dict(page, page_index, block, grid):
                page_blocks.append(extracted)
        if _page_has_invisible_image_text(page):
            sample = _sandwich_pixmap(page)
            page_blocks = [_style_sandwich_block(page, item, sample) for item in page_blocks]
            page_blocks = _merge_sandwich_lines(page_blocks)
        blocks.extend(page_blocks)
    return blocks


def _ocr_enabled() -> bool:
    return (os.getenv("OCR_ENABLED") or "").strip().lower() in {"1", "true", "yes", "on"}


def _tessdata_dir() -> Path | None:
    """Return the first existing Tesseract data directory."""

    candidates: list[Path] = []
    prefix = (os.getenv("TESSDATA_PREFIX") or "").strip()
    if prefix:
        candidates.append(Path(prefix))
    candidates.extend(
        (
            Path("/usr/share/tesseract-ocr/5/tessdata"),
            Path("/usr/share/tesseract-ocr/4.00/tessdata"),
            Path("/usr/share/tessdata"),
        )
    )
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def _tesseract_lang(source_lang: str) -> str:
    """Best-effort Tesseract pack list for mixed source pages."""

    mapping = {
        "auto": "eng+rus+chi_sim+deu+fra",
        "en": "eng",
        "ru": "rus+eng",
        "zh": "chi_sim+eng",
        "de": "deu+eng",
        "fr": "fra+eng",
        "es": "spa+eng",
        "ja": "jpn+eng",
        "ko": "kor+eng",
        "uk": "ukr+eng",
        "kk": "kaz+eng",
        "ar": "ara+eng",
    }
    requested = mapping.get((source_lang or "auto").lower(), "eng")
    tessdata = _tessdata_dir()
    if tessdata is None:
        return requested
    installed = {path.stem for path in tessdata.glob("*.traineddata")}
    available = [lang for lang in requested.split("+") if lang in installed]
    if available:
        return "+".join(available)
    if "eng" in installed:
        return "eng"
    return requested


def _page_has_images(document: pymupdf.Document, page_indices: set[int]) -> bool:
    for page_index in page_indices:
        if page_index < 0 or page_index >= document.page_count:
            continue
        try:
            if document[page_index].get_images(full=True):
                return True
        except Exception:
            continue
    return False


def _rects_overlap(left: tuple[float, float, float, float], right: tuple[float, float, float, float]) -> bool:
    ax0, ay0, ax1, ay1 = left
    bx0, by0, bx1, by1 = right
    return not (ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0)


def _ocr_image_text_blocks(
    document: pymupdf.Document,
    *,
    page_indices: set[int],
    existing: list[TextBlock],
    source_lang: str,
) -> list[TextBlock]:
    """OCR text painted inside images. Off unless OCR_ENABLED=true + Tesseract.

    Native type-0 text stays the primary path. Image pixels are not removed;
    translations are drawn as overlays with a light background.
    """

    if not _ocr_enabled():
        return []
    if not hasattr(pymupdf.Page, "get_textpage_ocr"):
        logger.warning("OCR_ENABLED, но PyMuPDF без get_textpage_ocr — пропуск")
        return []

    by_page: dict[int, list[TextBlock]] = defaultdict(list)
    for block in existing:
        by_page[block.page_index].append(block)

    tess_lang = _tesseract_lang(source_lang)
    found: list[TextBlock] = []
    flags = _text_flags()
    for page_index in sorted(page_indices):
        if page_index < 0 or page_index >= document.page_count:
            continue
        page = document[page_index]
        try:
            images = page.get_images(full=True)
        except Exception:
            images = []
        # Only OCR scan-like pages. Running Tesseract on every illustrated
        # text PDF hangs/kills uvicorn and the upload UI looks like a reload.
        native = by_page.get(page_index) or []
        # Digits in a scan text layer are not a text page. Count letters only.
        native_letters = sum(1 for block in native for char in block.text if char.isalpha())
        if native_letters >= _OCR_SPARSE_NATIVE_LIMIT:
            continue
        if not images and native_letters >= _OCR_SPARSE_NATIVE_LIMIT:
            continue
        try:
            # Higher DPI catches large display titles like «INVOICE».
            textpage = page.get_textpage_ocr(
                flags=0,
                language=tess_lang,
                dpi=_capped_dpi(page, 280),
                full=True,
            )
            raw = page.get_text("dict", flags=flags, sort=True, textpage=textpage)
        except Exception as exc:
            logger.warning("OCR страницы %s не удался: %s", page_index + 1, exc)
            continue

        page_found: list[TextBlock] = []
        grid = ( [], [])
        for block in raw.get("blocks") or []:
            if int(block.get("type", 0)) != 0:
                continue
            for extracted in _blocks_from_dict(page, page_index, block, grid):
                refined = _finalize_ocr_block(page, extracted, native, page_found)
                if refined is not None:
                    page_found.append(refined)

        # Word pass picks up titles the dict path sometimes drops.
        for extracted in _ocr_blocks_from_words(page, page_index, textpage):
            refined = _finalize_ocr_block(page, extracted, native, page_found)
            if refined is not None:
                page_found.append(refined)

        # Large banner titles (INVOICE) often miss both passes — OCR the top band alone.
        for extracted in _ocr_top_banner_blocks(page, page_index, tess_lang, page_found):
            refined = _finalize_ocr_block(page, extracted, native, page_found)
            if refined is not None:
                page_found.append(refined)

        found.extend(page_found)
    return found


def _ocr_top_banner_blocks(
    page: pymupdf.Page,
    page_index: int,
    tess_lang: str,
    already: list[TextBlock],
) -> list[TextBlock]:
    """Re-OCR the top strip when no large title block was found."""

    band = pymupdf.Rect(
        page.rect.x0,
        page.rect.y0,
        page.rect.x1,
        page.rect.y0 + min(140.0, page.rect.height * 0.22),
    )
    has_large = any(
        block.bbox[1] <= band.y1
        and (block.bbox[3] - block.bbox[1]) >= 18
        and len(block.text.strip()) <= 32
        for block in already
    )
    if has_large:
        return []
    try:
        pixmap = page.get_pixmap(clip=band, matrix=_capped_matrix(page, 3), alpha=False)
    except (RuntimeError, ValueError):
        return []
    temp = pymupdf.open()
    built: list[TextBlock] = []
    words: list = []
    try:
        scratch = temp.new_page(width=band.width, height=band.height)
        scratch.insert_image(scratch.rect, pixmap=pixmap)
        try:
            textpage = scratch.get_textpage_ocr(
                flags=0,
                language=tess_lang,
                dpi=_capped_dpi(scratch, 320),
                full=True,
            )
            raw = scratch.get_text("dict", sort=True, textpage=textpage)
            words = scratch.get_text("words", textpage=textpage) or []
        except Exception:
            return []
        for block in raw.get("blocks") or []:
            if int(block.get("type", 0)) != 0:
                continue
            for extracted in _blocks_from_dict(scratch, page_index, block, ([], [])):
                x0, y0, x1, y1 = extracted.bbox
                mapped = (
                    band.x0 + x0,
                    band.y0 + y0,
                    band.x0 + x1,
                    band.y0 + y1,
                )
                built.append(replace(extracted, bbox=mapped, page_index=page_index))
    finally:
        temp.close()

    if not built and words:
        # Fallback: join all words in the banner into one title line.
        tokens = [
            str(word[4]).strip()
            for word in words
            if word and len(word) >= 5 and str(word[4]).strip()
        ]
        text = " ".join(tokens).strip()
        if _needs_translation(text):
            xs = [float(word[0]) for word in words if word and len(word) >= 5]
            ys = [float(word[1]) for word in words if word and len(word) >= 5]
            xe = [float(word[2]) for word in words if word and len(word) >= 5]
            ye = [float(word[3]) for word in words if word and len(word) >= 5]
            if xs and ys and xe and ye:
                mapped = (
                    band.x0 + min(xs),
                    band.y0 + min(ys),
                    band.x0 + max(xe),
                    band.y0 + max(ye),
                )
                height = max(1.0, mapped[3] - mapped[1])
                built.append(
                    TextBlock(
                        page_index=page_index,
                        bbox=mapped,
                        text=text,
                        font_size=_ocr_font_size_from_bbox(mapped, height * 0.8),
                        color=_sample_ink_color(page, mapped),
                        bold=True,
                        align=_ALIGN_LEFT,
                        single_line=True,
                        background=None,
                        in_table=False,
                    )
                )
    return built


def _ocr_blocks_from_words(
    page: pymupdf.Page,
    page_index: int,
    textpage: object,
) -> list[TextBlock]:
    """Build line blocks from OCR words — recovers sparse large titles."""

    try:
        words = page.get_text("words", textpage=textpage)
    except TypeError:
        try:
            words = page.get_text("words")
        except Exception:
            return []
    except Exception:
        return []

    by_line: dict[tuple[int, int], list[tuple[float, float, float, float, str]]] = defaultdict(list)
    for word in words or []:
        if not word or len(word) < 7:
            continue
        x0, y0, x1, y1 = float(word[0]), float(word[1]), float(word[2]), float(word[3])
        token = str(word[4] or "").strip()
        if not token:
            continue
        block_no, line_no = int(word[5]), int(word[6])
        by_line[(block_no, line_no)].append((x0, y0, x1, y1, token))

    built: list[TextBlock] = []
    for _key, parts in sorted(by_line.items(), key=lambda item: (item[1][0][1], item[1][0][0])):
        ordered = sorted(parts, key=lambda part: part[0])
        text = " ".join(part[4] for part in ordered).strip()
        if not _needs_translation(text):
            continue
        x0 = min(part[0] for part in ordered)
        y0 = min(part[1] for part in ordered)
        x1 = max(part[2] for part in ordered)
        y1 = max(part[3] for part in ordered)
        bbox = (x0, y0, x1, y1)
        height = max(1.0, y1 - y0)
        size = _ocr_font_size_from_bbox(bbox, height * 0.72)
        color = _sample_ink_color(page, bbox)
        built.append(
            TextBlock(
                page_index=page_index,
                bbox=bbox,
                text=text,
                font_size=size,
                color=color,
                bold=_ocr_looks_bold(text, height),
                align=_ALIGN_LEFT,
                single_line=True,
                background=None,
                in_table=False,
            )
        )
    return built


def _finalize_ocr_block(
    page: pymupdf.Page,
    extracted: TextBlock,
    native: list[TextBlock],
    already: list[TextBlock],
) -> TextBlock | None:
    """Drop overlaps, restore ink color / display size, widen cover plate."""

    if not _needs_translation(extracted.text):
        return None
    if any(_rects_overlap(extracted.bbox, other.bbox) for other in native):
        return None
    if any(_rects_overlap(extracted.bbox, other.bbox) for other in already):
        return None

    x0, y0, x1, y1 = extracted.bbox
    size = _ocr_font_size_from_bbox(extracted.bbox, extracted.font_size)
    color = _sample_ink_color(page, extracted.bbox)
    # Fall back to OCR span color when sampling fails (near-black page noise).
    if color == (0.0, 0.0, 0.0) and extracted.color != (0.0, 0.0, 0.0):
        color = extracted.color
    # Modest right pad — large 1.8x pad punched white notches through frame lines.
    pad = max(2.0, size * 0.12)
    cover_box = (
        max(page.rect.x0 + 8.0, x0 - pad),
        max(page.rect.y0 + 8.0, y0 - pad * 0.4),
        min(page.rect.x1 - 8.0, x1 + pad * 0.7),
        min(page.rect.y1 - 8.0, y1 + pad * 0.45),
    )
    return replace(
        extracted,
        bbox=cover_box,
        paint_bbox=cover_box,
        font_size=size,
        color=color,
        bold=extracted.bold or _ocr_looks_bold(extracted.text, y1 - y0),
        # Real plate color is sampled per-line during bleach (cell vs page paper).
        background=None,
        single_line=True,
        cover_source=True,
    )


def _ocr_font_size_from_bbox(
    bbox: tuple[float, float, float, float],
    span_size: float,
) -> float:
    """Prefer glyph box height for display titles; OCR span size is often low."""

    height = max(1.0, bbox[3] - bbox[1])
    from_box = height * 0.72
    if span_size < 4:
        return max(11.0, min(from_box, 48.0))
    if from_box >= span_size * 1.35:
        return max(span_size, min(from_box, span_size * 2.8, 52.0))
    return max(span_size, min(from_box * 0.95, 48.0))


def _ocr_looks_bold(text: str, line_height: float) -> bool:
    compact = text.strip()
    if line_height >= 22:
        return True
    if compact.isupper() and 2 <= len(compact) <= 24 and " " not in compact.strip():
        return True
    return False


def _sample_ink_color(
    page: pymupdf.Page,
    bbox: tuple[float, float, float, float],
) -> tuple[float, float, float]:
    """Dominant non-background ink in a bbox (keeps green «+18%» etc.)."""

    rect = pymupdf.Rect(bbox) & page.rect
    if rect.width < 2 or rect.height < 2:
        return (0.0, 0.0, 0.0)
    try:
        pixmap = page.get_pixmap(clip=rect, matrix=pymupdf.Matrix(2, 2), alpha=False)
    except (RuntimeError, ValueError):
        return (0.0, 0.0, 0.0)
    pixels = [_pixel_rgb(pixmap, x, y) for y in range(pixmap.height) for x in range(pixmap.width)]
    if not pixels:
        return (0.0, 0.0, 0.0)
    background = Counter(_quantize(pixel) for pixel in pixels).most_common(1)[0][0]
    ink: list[tuple[int, int, int]] = []
    for pixel in pixels:
        if sum(abs(left - right) for left, right in zip(pixel, background)) >= 40:
            ink.append(pixel)
    if not ink:
        return (0.0, 0.0, 0.0)
    # Anti-aliased edges inflate gray "ink"; prefer true chroma when present.
    chromatic = [pixel for pixel in ink if max(pixel) - min(pixel) >= 28]
    use_chroma = len(chromatic) >= 80 or (
        chromatic and len(chromatic) / max(len(ink), 1) >= 0.04
    )
    chosen = chromatic if use_chroma else ink
    red = sum(pixel[0] for pixel in chosen) / len(chosen) / 255.0
    green = sum(pixel[1] for pixel in chosen) / len(chosen) / 255.0
    blue = sum(pixel[2] for pixel in chosen) / len(chosen) / 255.0
    chroma = max(red, green, blue) - min(red, green, blue)
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    # Washed-out gray samples make translated overlays look faded.
    if chroma < 0.08 and luminance > 0.2:
        return (0.08, 0.1, 0.14)
    if luminance > 0.72:
        scale = 0.42 / max(luminance, 0.01)
        return (red * scale, green * scale, blue * scale)
    return (red, green, blue)


def _table_grid(page: pymupdf.Page) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """Vertical and horizontal strokes from vector drawings (table rules)."""

    verts: list[tuple[float, float, float]] = []
    horiz: list[tuple[float, float, float]] = []
    try:
        drawings = page.get_drawings()
    except (RuntimeError, ValueError):
        return verts, horiz
    for drawing in drawings:
        for item in drawing.get("items") or []:
            if not item or item[0] != "l" or len(item) < 3:
                continue
            start, end = item[1], item[2]
            x0, y0 = float(start.x), float(start.y)
            x1, y1 = float(end.x), float(end.y)
            if abs(x0 - x1) <= 0.8 and abs(y0 - y1) > 8:
                verts.append((x0, min(y0, y1), max(y0, y1)))
            elif abs(y0 - y1) <= 0.8 and abs(x0 - x1) > 8:
                horiz.append((y0, min(x0, x1), max(x0, x1)))
    return verts, horiz


def _snap_to_cell(
    rect: pymupdf.Rect,
    grid: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
) -> tuple[pymupdf.Rect, bool]:
    verts, horiz = grid
    if not verts or not horiz:
        return rect, False
    cx = (rect.x0 + rect.x1) / 2
    cy = (rect.y0 + rect.y1) / 2
    lefts = [x for x, top, bottom in verts if x < cx - 0.6 and top - 1 <= cy <= bottom + 1]
    rights = [x for x, top, bottom in verts if x > cx + 0.6 and top - 1 <= cy <= bottom + 1]
    tops = [y for y, left, right in horiz if y < cy - 0.6 and left - 1 <= cx <= right + 1]
    bottoms = [y for y, left, right in horiz if y > cy + 0.6 and left - 1 <= cx <= right + 1]
    if not lefts or not rights or not tops or not bottoms:
        return rect, False
    pad = 0.9
    snapped = pymupdf.Rect(max(lefts) + pad, max(tops) + pad, min(rights) - pad, min(bottoms) - pad)
    if snapped.is_empty or snapped.width < 2 or snapped.height < 2:
        return rect, False
    return snapped, True


def _is_column_row(lines: list[dict]) -> bool:
    if len(lines) < 2:
        return False
    boxes = [pymupdf.Rect(line.get("bbox") or (0, 0, 0, 0)) for line in lines]
    overlaps = 0
    for left, right in zip(boxes, boxes[1:]):
        first, second = (left, right) if left.x0 <= right.x0 else (right, left)
        y_overlap = min(first.y1, second.y1) - max(first.y0, second.y0)
        min_h = min(first.height, second.height)
        if min_h > 0 and y_overlap > min_h * 0.35 and first.x1 <= second.x0 + 2:
            overlaps += 1
    return overlaps >= 1


def _line_groups(lines: list[dict]) -> list[list[dict]]:
    """Keep a table row as cells; split stacked lines that have a real gap."""

    if _is_column_row(lines):
        return [[line] for line in lines]
    groups: list[list[dict]] = []
    current: list[dict] = []
    previous: pymupdf.Rect | None = None
    for line in lines:
        box = pymupdf.Rect(line.get("bbox") or (0, 0, 0, 0))
        if current and previous is not None:
            gap = box.y0 - previous.y1
            limit = max(_LINE_GAP_SPLIT, min(previous.height, box.height, 12.0) * 0.3)
            span_width = max(box.x1, previous.x1) - min(box.x0, previous.x0)
            # Short previous line + another line is a new label, not a wrap.
            separate_label = span_width > 1 and previous.width < span_width * 0.82
            if gap > limit or separate_label:
                groups.append(current)
                current = []
        current.append(line)
        previous = box
    if current:
        groups.append(current)
    return groups


def _blocks_from_dict(
    page: pymupdf.Page,
    page_index: int,
    block: dict,
    grid: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
) -> list[TextBlock]:
    lines = block.get("lines") or []
    if not lines or any(not _is_horizontal(line) for line in lines):
        return []
    found: list[TextBlock] = []
    for group in _line_groups(lines):
        cell = dict(block)
        cell["lines"] = group
        if len(group) == 1:
            cell["bbox"] = group[0].get("bbox") or block.get("bbox")
        else:
            union = pymupdf.Rect(group[0].get("bbox") or block.get("bbox"))
            for line in group[1:]:
                union |= pymupdf.Rect(line.get("bbox") or union)
            cell["bbox"] = (union.x0, union.y0, union.x1, union.y1)
        extracted = _block_from_dict(page, page_index, cell, grid)
        if extracted is not None:
            found.append(extracted)
    return found


def _block_from_dict(
    page: pymupdf.Page,
    page_index: int,
    block: dict,
    grid: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]] | None = None,
) -> TextBlock | None:
    lines = block.get("lines") or []
    if not lines or any(not _is_horizontal(line) for line in lines):
        return None

    span_rows: list[dict] = []
    line_info: list[tuple[str, float, pymupdf.Rect]] = []
    for line in lines:
        text = _line_text(line).strip()
        line_box = pymupdf.Rect(line.get("bbox") or block.get("bbox") or (0, 0, 0, 0))
        line_info.append((text, line_box.width, line_box))
        span_rows.extend(line.get("spans") or [])

    block_box = pymupdf.Rect(block.get("bbox") or (0, 0, 0, 0)) & page.rect
    in_table = False
    if grid is not None:
        snapped, in_table = _snap_to_cell(block_box, grid)
        block_box = snapped & page.rect
    if block_box.is_empty or block_box.width < 2 or block_box.height < 2:
        return None

    text = _assemble_lines(
        [(item_text, width) for item_text, width, _box in line_info],
        block_box.width,
    )
    if not text:
        return None

    font_size = _dominant_size(span_rows)
    color = _dominant_color(span_rows)
    nonempty_boxes = [box for item_text, _width, box in line_info if item_text]
    return TextBlock(
        page_index=page_index,
        bbox=(block_box.x0, block_box.y0, block_box.x1, block_box.y1),
        text=text,
        font_size=font_size,
        color=color,
        bold=_is_bold(span_rows),
        align=_detect_align(block_box, nonempty_boxes),
        single_line=len(nonempty_boxes) == 1,
        background=_sample_background(page, block_box, color),
        in_table=in_table,
    )


def _is_horizontal(line: dict) -> bool:
    if int(line.get("wmode") or 0) == 1:
        return False
    direction = line.get("dir") or (1.0, 0.0)
    try:
        dx = float(direction[0])
        dy = float(direction[1])
    except (TypeError, IndexError, ValueError):
        return True
    return abs(dx) >= 0.95 and abs(dy) <= 0.2


def _line_text(line: dict) -> str:
    parts: list[str] = []
    previous_x1: float | None = None
    for span in line.get("spans") or []:
        text = str(span.get("text") or "")
        if not text:
            continue
        bbox = span.get("bbox") or (0, 0, 0, 0)
        x0 = float(bbox[0])
        if (
            previous_x1 is not None
            and parts
            and not parts[-1].endswith((" ", "\u00a0"))
            and not text.startswith((" ", "\u00a0"))
            and x0 - previous_x1 > float(span.get("size") or 10) * 0.25
        ):
            parts.append(" ")
        parts.append(text)
        previous_x1 = float(bbox[2])
    return "".join(parts)


def _assemble_lines(lines: list[tuple[str, float]], block_width: float) -> str:
    result = ""
    previous_width = 0.0
    paragraph_break = False
    for text, width in lines:
        if not text:
            if result:
                paragraph_break = True
            continue
        if not result:
            result = text
            previous_width = width
            paragraph_break = False
            continue
        if paragraph_break:
            result = f"{result}\n{text}"
            previous_width = width
            paragraph_break = False
            continue
        if result.endswith("-"):
            result = result[:-1] + text if text[:1].islower() else result + text
            previous_width = width
            continue
        short_line = block_width > 0 and previous_width < block_width * 0.75
        starts_item = _NEW_ITEM_RE.match(text) is not None
        if result[-1:] in ".!?:;" or starts_item or (short_line and text[:1].isupper()):
            result = f"{result}\n{text}"
        else:
            result = f"{result} {text}"
        previous_width = width
    return result.strip()


def _dominant_size(spans: list[dict]) -> float:
    total = 0.0
    weight = 0
    for span in spans:
        text = str(span.get("text") or "")
        count = max(len(text), 1)
        size = float(span.get("size") or 0)
        if size <= 0:
            continue
        total += size * count
        weight += count
    if weight == 0:
        return 11.0
    return total / weight


def _dominant_color(spans: list[dict]) -> tuple[float, float, float]:
    counts: Counter[int] = Counter()
    for span in spans:
        count = max(len(str(span.get("text") or "")), 1)
        counts[int(span.get("color") or 0)] += count
    if not counts:
        return (0.0, 0.0, 0.0)
    value = counts.most_common(1)[0][0]
    return (
        ((value >> 16) & 255) / 255,
        ((value >> 8) & 255) / 255,
        (value & 255) / 255,
    )


def _is_bold(spans: list[dict]) -> bool:
    bold = 0
    total = 0
    for span in spans:
        count = max(len(str(span.get("text") or "")), 1)
        total += count
        if int(span.get("flags") or 0) & 16:
            bold += count
    return total > 0 and bold * 2 >= total


def _detect_align(block_box: pymupdf.Rect, line_boxes: list[pymupdf.Rect]) -> int:
    width = block_box.width
    if width <= 1 or not line_boxes:
        return _ALIGN_LEFT
    gaps = []
    for box in line_boxes:
        left = box.x0 - block_box.x0
        right = block_box.x1 - box.x1
        gaps.append((left + right, left, right))
    _unused, left, right = min(gaps, key=lambda item: item[0])
    if left > width * 0.15 and abs(left - right) <= max(4.0, width * 0.12):
        return _ALIGN_CENTER
    if left > right + max(6.0, width * 0.12) and left > width * 0.2:
        return _ALIGN_RIGHT
    return _ALIGN_LEFT


def _sample_background(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    text_color: tuple[float, float, float],
) -> tuple[float, float, float] | None:
    clip = pymupdf.Rect(rect) & page.rect
    if clip.width < 2 or clip.height < 2:
        return None
    try:
        pixmap = page.get_pixmap(clip=clip, alpha=False)
    except (RuntimeError, ValueError):
        return None
    width, height = pixmap.width, pixmap.height
    if width < 2 or height < 2:
        return None

    x0 = min(width - 1, max(0, int(width * 0.15)))
    x1 = max(x0 + 1, min(width, int(width * 0.85)))
    y0 = min(height - 1, max(0, int(height * 0.15)))
    y1 = max(y0 + 1, min(height, int(height * 0.85)))
    samples: list[tuple[int, int, int]] = []
    for x in range(x0, x1):
        samples.append(_quantize(_pixel_rgb(pixmap, x, y0)))
        samples.append(_quantize(_pixel_rgb(pixmap, x, y1 - 1)))
    for y in range(y0, y1):
        samples.append(_quantize(_pixel_rgb(pixmap, x0, y)))
        samples.append(_quantize(_pixel_rgb(pixmap, x1 - 1, y)))
    if not samples:
        return None

    text_quantized = _quantize(tuple(int(channel * 255) for channel in text_color))
    ranked = Counter(samples).most_common()
    if len(ranked) > 8:
        return None
    for color, _count in ranked:
        if sum(abs(a - b) for a, b in zip(color, text_quantized)) >= 48:
            return tuple(channel / 255 for channel in color)
    return None


def _pixel_rgb(pixmap: pymupdf.Pixmap, x: int, y: int) -> tuple[int, int, int]:
    pixel = pixmap.pixel(x, y)
    if len(pixel) == 1:
        value = int(pixel[0])
        return (value, value, value)
    return (int(pixel[0]), int(pixel[1]), int(pixel[2]))


def _quantize(color: tuple[int, int, int]) -> tuple[int, int, int]:
    return tuple((channel // 16) * 16 for channel in color)


def _needs_translation(text: str) -> bool:
    stripped = text.strip()
    if not any(char.isalpha() for char in stripped):
        return False
    if _URL_RE.fullmatch(stripped) or _EMAIL_RE.fullmatch(stripped):
        return False
    return True


_NON_RU_CYRILLIC = frozenset("іїєґІЇЄҐәғқңөұүһӘҒҚҢӨҰҮҺўЎ")
_BLANK_RE = re.compile(r"_{3,}|\.{5,}|…{2,}")
_EN_RUN_RE = re.compile(r"\b(?:[A-Za-z]{3,}[\s,;:]+(?:and\s+|or\s+|of\s+|the\s+|to\s+|for\s+|in\s+|on\s+)?){3,}[A-Za-z]{3,}\b")
_MAX_RENDER_SIDE = 2400


def _capped_scale(page: pymupdf.Page, desired: float) -> float:
    """Keep pixmaps inside a side limit so a huge scan cannot exhaust RAM."""

    long_side = max(float(page.rect.width), float(page.rect.height), 1.0)
    if long_side * desired <= _MAX_RENDER_SIDE:
        return desired
    return max(0.35, _MAX_RENDER_SIDE / long_side)


def _capped_matrix(page: pymupdf.Page, desired: float) -> pymupdf.Matrix:
    scale = _capped_scale(page, desired)
    return pymupdf.Matrix(scale, scale)


def _capped_dpi(page: pymupdf.Page, desired: int) -> int:
    long_pt = max(float(page.rect.width), float(page.rect.height), 1.0)
    max_dpi = int(_MAX_RENDER_SIDE * 72 / long_pt)
    if max_dpi <= 0:
        return desired
    # Tesseract ignores requests below 70 dpi and renders anyway.
    return max(70, min(desired, max(70, max_dpi)))


def _letter_counts(text: str) -> tuple[int, int, int]:
    cyrillic = latin = cjk = 0
    for char in text:
        if "\u0400" <= char <= "\u04ff":
            cyrillic += 1
        elif "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff":
            cjk += 1
        elif char.isascii() and char.isalpha():
            latin += 1
    return cyrillic, latin, cjk


def _already_in_target(text: str, target_lang: str, source_lang: str = "auto") -> bool:
    """True when the fragment is already written in the target language."""

    target = (target_lang or "ru").lower()
    source = (source_lang or "auto").lower()
    cyrillic, latin, cjk = _letter_counts(text)
    if target == "ru":
        if source in {"uk", "kk", "be"}:
            return False
        if any(char in _NON_RU_CYRILLIC for char in text):
            return False
        if cyrillic >= 2 and cyrillic >= latin and cjk == 0:
            # A Russian line with a real English phrase still needs translation.
            return len(re.findall(r"[A-Za-z]{3,}", text)) < 3
        return False
    if source == target and source not in {"", "auto"}:
        if target in {"zh", "ja"}:
            return cjk >= 2 and cjk >= latin and cyrillic == 0
        return latin >= 4 and latin > cyrillic and cjk == 0
    return False


def _unreadable_source(text: str) -> bool:
    """True when the extracted text is garbage and must not be sent to the model."""

    stripped = text.strip()
    if not stripped:
        return False
    if "\ufffd" in stripped:
        return True
    if re.search(r"(.)\1{9,}", stripped):
        return True
    controls = sum(1 for char in stripped if ord(char) < 32 and char not in "\n\t")
    return controls >= 2


def _digit_groups(text: str) -> list[str]:
    compact = re.sub(r"(?<=\d)[\s\u00A0\u202F\u2009](?=\d)", "", text or "")
    return re.findall(r"\d+", compact)


def _numbers_preserved(source: str, translated: str, target_lang: str, source_lang: str = "auto") -> bool:
    """Reject changed amounts. English ordinals such as 19th may become XIX."""

    src = Counter(_digit_groups(source))
    dst = Counter(_digit_groups(translated))
    if _already_in_target(source, target_lang, source_lang) or _has_cyrillic(source):
        return src == dst
    ordinals = set(re.findall(r"\d+(?=(?:st|nd|rd|th)\b)", source, flags=re.IGNORECASE))
    for number, count in dst.items():
        if len(number) >= 2 and count > src[number]:
            return False
    for number, count in src.items():
        if dst[number] >= count:
            continue
        if number in ordinals and len(number) <= 2:
            continue
        # "Term 1" may become "Первый триместр". A new digit means the amount changed.
        if len(number) == 1 and not any(char.isdigit() for char in translated):
            continue
        # 2月 can become «февраль». Year and longer numbers still have to stay.
        if _has_cjk(source) and len(number) <= 2 and _cjk_calendar_number(source, number):
            continue
        return False
    return True


def _cjk_calendar_number(source: str, number: str) -> bool:
    """True when the number is a Chinese month or day, not a price or code."""

    return bool(re.search(rf"(?<!\d){re.escape(number)}\s*[月日]", source))


def _blanks_filled(source: str, translated: str) -> bool:
    if not _BLANK_RE.search(source):
        return False
    if _BLANK_RE.search(translated):
        return False
    source_letters = sum(1 for char in source if char.isalpha())
    translated_letters = sum(1 for char in translated if char.isalpha())
    return translated_letters > source_letters + 2


def _kept_latin_name(source: str) -> bool:
    """True when the fragment is a short Latin name or brand, not a sentence."""

    words = re.findall(r"[A-Za-z]+", source or "")
    if not words or len(words) > 4:
        return False
    if re.search(r"\b[a-z]{3,}\b", source or ""):
        return False
    return all(word[:1].isupper() for word in words)


def _incomplete_russian(source: str, translated: str, target_lang: str) -> bool:
    """True when a RU translation still leaves the source language in place."""

    if (target_lang or "").lower() != "ru":
        return False
    if not _needs_translation(source) or _unreadable_source(source):
        return False
    if _already_in_target(source, target_lang):
        return False
    _src_cyr, src_lat, src_cjk = _letter_counts(source)
    dst_cyr, dst_lat, dst_cjk = _letter_counts(translated)
    if src_cjk >= 2:
        if dst_cyr < 2 and dst_cjk >= 2:
            return True
        return dst_cjk >= 4 and dst_cjk >= dst_cyr
    if src_lat < 4 or _has_cyrillic(source):
        return False
    if _kept_latin_name(source) and (translated.strip() == source.strip() or dst_cyr < 2):
        return False
    if dst_cyr < 2:
        words = re.findall(r"[A-Za-z]+", source)
        # Short labels, codes and units often stay Latin on purpose.
        return len(words) >= 3 or src_lat >= 16
    if dst_lat >= 12 and dst_lat > dst_cyr:
        return True
    return _leftover_english(source, translated, target_lang)


def _retry_source_lang(source_lang: str, text: str) -> str:
    requested = (source_lang or "auto").lower()
    if requested not in {"", "auto"}:
        return requested
    if _has_cjk(text):
        return "zh"
    return "en"


def _better_russian_retry(source: str, current: str, retry: str, target_lang: str) -> bool:
    prepared_retry = _prepare_translated_text(source, retry, target_lang)
    if not prepared_retry.strip():
        return False
    if not _incomplete_russian(source, prepared_retry, target_lang):
        return True
    prepared_current = _prepare_translated_text(source, current, target_lang)
    return _letter_counts(prepared_retry)[0] > _letter_counts(prepared_current)[0]


def _leftover_english(source: str, translated: str, target_lang: str) -> bool:
    if (target_lang or "").lower() != "ru":
        return False
    if _has_cyrillic(source) or _has_cjk(source):
        return False
    if not _has_cyrillic(translated):
        return False
    return bool(_EN_RUN_RE.search(translated))


def _equivalent(left: str, right: str) -> bool:
    def normalize(value: str) -> str:
        return " ".join(unicodedata.normalize("NFC", value).split())

    return normalize(left) == normalize(right)


def _has_cjk(text: str) -> bool:
    return any(
        "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff" for char in text
    )


def _has_cyrillic(text: str) -> bool:
    return any("\u0400" <= char <= "\u04ff" for char in text)


def _echoed_source(
    source: dict[str, str],
    translated: dict[str, str],
    *,
    target_lang: str = "ru",
) -> bool:
    """True when the model mostly left source language instead of translating."""

    target = (target_lang or "ru").lower()
    comparable = 0
    echoed = 0
    for key, original in source.items():
        if not _needs_translation(original):
            continue
        candidate = (translated.get(key) or "").strip()
        if target == "ru":
            # English/Latin OCR and CJK both must yield Cyrillic for Russian.
            if _has_cyrillic(original) and not _has_cjk(original):
                continue
            if not (any(ch.isascii() and ch.isalpha() for ch in original) or _has_cjk(original)):
                continue
            comparable += 1
            if not _has_cyrillic(candidate) or _equivalent(original, candidate):
                echoed += 1
            continue
        if _has_cjk(original):
            comparable += 1
            if _equivalent(original, candidate) or not candidate:
                echoed += 1
    if comparable == 0:
        return False
    threshold = 0.5 if comparable <= 4 else 0.7
    return echoed / comparable >= threshold


def _keep_marker(source: str, translated: str) -> str:
    match = _MARKER_RE.match(source)
    if not match:
        return translated
    marker = match.group(1)
    token = marker.strip()
    if translated.lstrip().startswith(token):
        return translated
    body = _MARKER_RE.sub("", translated, count=1).lstrip()
    return f"{marker}{body}"


def _nbsp_thousands(text: str) -> str:
    """Keep thousand groups like 5 686.40 on one line."""

    def _replace(match: re.Match[str]) -> str:
        number = match.group(1).replace(" ", "\u00A0").replace("\u202F", "\u00A0").replace("\u2009", "\u00A0")
        fraction = match.group(2) or ""
        return number + fraction

    return _THOUSANDS_RE.sub(_replace, text)


def _sanitize_pdf_text(text: str, font: pymupdf.Font | None = None) -> str:
    """Replace rare symbols the face lacks. ≤ and × stay when the font has them."""

    for source, target in _GLYPH_REPLACEMENTS.items():
        if source in text:
            text = text.replace(source, target)
    text = _nbsp_thousands(text)
    if font is None:
        return text
    pieces: list[str] = []
    for char in text:
        code = ord(char)
        if char in "\n\t\u00A0" or code < 32:
            pieces.append(char)
            continue
        try:
            present = bool(font.has_glyph(code))
        except (AttributeError, TypeError, ValueError):
            present = True
        if present:
            pieces.append(char)
            continue
        pieces.append(_GLYPH_FALLBACKS.get(char, _GLYPH_REPLACEMENTS.get(char, " ")))
    return "".join(pieces)


# Short all-caps banners the model often leaves in English on RU targets.
_RU_BANNER_GLOSSARY = {
    "INVOICE": "СЧЁТ",
    "RECEIPT": "ЧЕК",
    "STATEMENT": "ВЫПИСКА",
    "QUOTE": "КП",
    "QUOTATION": "КП",
    "ESTIMATE": "СМЕТА",
    "ORDER": "ЗАКАЗ",
    "PACKING LIST": "УПАКОВОЧНЫЙ ЛИСТ",
    "DELIVERY NOTE": "НАКЛАДНАЯ",
    "TOTAL": "ИТОГО",
    "A B S T R A C T": "АННОТАЦИЯ",
    "ABSTRACT": "АННОТАЦИЯ",
    "A R T I C L E I N F O": "ИНФО О СТАТЬЕ",
    "ARTICLE INFO": "ИНФО О СТАТЬЕ",
    "A R T I C L E": "СТАТЬЯ",
    "I N F O": "ИНФО",
    "KEYWORDS": "КЛЮЧЕВЫЕ СЛОВА",
    "K E Y W O R D S": "КЛЮЧЕВЫЕ СЛОВА",
}

# Explicit product/brand marks that must survive (not ordinary English words).
_PROTECTED_LATIN_MARKS = frozenset({"pdfine"})


def _apply_ru_banner_glossary(source: str, translated: str, target_lang: str) -> str:
    """Replace untranslated ALL-CAPS banners like «INVOICE» with Russian."""

    if (target_lang or "").lower() != "ru":
        return translated
    key = " ".join(source.strip().upper().split())
    if key not in _RU_BANNER_GLOSSARY:
        return translated
    if _has_cyrillic(translated) and not _equivalent(source, translated):
        return translated
    return _RU_BANNER_GLOSSARY[key]


def _drop_parallel_latin(source: str, translated: str) -> str:
    """Drop an all-caps English title repeated next to its translation.

    Bilingual lines look like «商业发票  COMMERCIAL INVOICE». The model often
    translates the Chinese and keeps the English. The English is the same phrase.
    """

    if not _has_cjk(source):
        return translated
    phrases: list[str] = []
    for match in _LATIN_TITLE_RE.finditer(source.replace("\u00a0", " ")):
        phrase = " ".join(match.group(0).split())
        if len(phrase) >= 8 and phrase not in phrases:
            phrases.append(phrase)
    if not phrases:
        return translated
    result = translated.replace("\u00a0", " ")
    for phrase in phrases:
        pattern = re.compile(re.escape(phrase).replace(r"\ ", r"\s+"))
        result = pattern.sub(" ", result)
    result = re.sub(r"[ \t]{2,}", " ", result).strip()
    if not result or not any(char.isalpha() for char in result):
        return translated
    if _has_cyrillic(translated) and not _has_cyrillic(result):
        return translated
    return result


def _bind_tokens(text: str) -> str:
    """Keep a short tail on the same line as the word it belongs to."""

    nbsp = "\u00a0"
    text = re.sub(r"(\d)\s+(г\.)", rf"\1{nbsp}\2", text)
    text = re.sub(r"(Co\.,)\s+(Ltd\.)", rf"\1{nbsp}\2", text)
    text = re.sub(r"(\d)\s+(шт\.)", rf"\1{nbsp}\2", text)
    return text


def _ensure_source_numbers(
    source: str,
    translated: str,
    target_lang: str = "ru",
    source_lang: str = "auto",
) -> str:
    """Reject translations that change digits, fill blanks, or collapse the line.

    A changed date, amount or percentage is worse than an untranslated line.
    English ordinals such as 19th may become XIX; every other number of two or
    more digits must survive, and the model must not invent a new one.
    """

    src = source.strip()
    dst = translated.strip()
    if not dst:
        return source

    keep_cyrillic = _has_cyrillic(dst) and not _equivalent(src, dst)

    if not _numbers_preserved(src, dst, target_lang, source_lang):
        logger.warning("В переводе изменились числа, оставляю исходник: «%s»", src[:80])
        return source
    if _blanks_filled(src, dst):
        logger.warning("В переводе заполнены пустые поля, оставляю исходник: «%s»", src[:80])
        return source

    # Product brands / codes should survive; ordinary English words must not
    # block a good translation ("page-order" is not a brand).
    for token in _brand_tokens(src):
        if not _identifier_present(token, dst):
            logger.warning(
                "В переводе пропал идентификатор «%s» из «%s»%s",
                token,
                src[:80],
                "; оставляю русский перевод" if keep_cyrillic else "; оставляю исходник",
            )
            if _has_cyrillic(src) or not keep_cyrillic:
                return source

    # Short table labels (Mg, Al, Bal) must not trip the length floor.
    if len(src) >= 12 and len(dst) < max(6, int(len(src) * 0.4)):
        logger.warning(
            "Перевод слишком короткий для «%s»%s",
            src[:80],
            "; оставляю русский перевод" if keep_cyrillic and len(dst) >= 12 else "; оставляю исходник",
        )
        if not (keep_cyrillic and len(dst) >= 12):
            return source
    return translated


def _identifier_present(token: str, destination: str) -> bool:
    """True if the brand/code survives, allowing «AZ-series» → «серия AZ»."""

    dst = destination or ""
    if token.lower() in dst.lower() or token in dst:
        return True
    parts = [part for part in re.split(r"[-_]", token) if part]
    cores = [
        part
        for part in parts
        if any(char.isdigit() for char in part)
        or (part.isupper() and 2 <= len(part) <= 8)
    ]
    if not cores:
        return False
    lowered = dst.lower()
    return all(core.lower() in lowered for core in cores)


_COMMON_LATIN_WORDS = frozenset(
    {
        "page",
        "pages",
        "end",
        "of",
        "the",
        "and",
        "for",
        "test",
        "check",
        "order",
        "with",
        "from",
        "this",
        "that",
        "into",
        "onto",
        "over",
        "under",
        "line",
        "item",
        "total",
        "date",
        "name",
        "code",
        "type",
        "size",
        "note",
        "notes",
        "table",
        "figure",
        "chapter",
        "section",
        "appendix",
        "sample",
        "example",
        "description",
        "quantity",
        "price",
        "amount",
        "number",
        "value",
        "unit",
        "units",
        "usd",
        "eur",
        "gbp",
        "pcs",
        "sku",
        "customer",
        "product",
        "please",
        "pay",
        "within",
        "days",
        "thank",
        "you",
        "your",
        "business",
        "monthly",
        "sales",
        "report",
        "january",
        "february",
        "march",
        "april",
        "growth",
        "versus",
        "last",
        "year",
        "wireless",
        "mouse",
        "invoice",
        "company",
        "trading",
    }
)


def _is_protective_latin_token(token: str) -> bool:
    """True for brands/SKUs that must survive; false for ordinary English labels.

    Do not treat every lowercase English word as a brand — that rolled back
    whole academic paragraphs when the model correctly translated them.
    """

    lower = token.lower()
    if lower in _COMMON_LATIN_WORDS:
        return False
    # Hyphenated lowercase compounds are phrases ("page-order"), not brands.
    if "-" in token and token == token.lower():
        return False
    if lower in _PROTECTED_LATIN_MARKS:
        return True
    if any(char.isdigit() for char in token):
        return True
    if token.isupper() and 2 <= len(token) <= 6:
        return True
    # Hyphenated codes: protect when a part is ALLCAPS or has digits (AZ-series, FFG-no).
    if "-" in token or "_" in token:
        parts = [part for part in re.split(r"[-_]", token) if part]
        if any(any(char.isdigit() for char in part) for part in parts):
            return True
        if any(part.isupper() and 2 <= len(part) <= 8 for part in parts):
            return True
        return False
    # CamelCase / internal capitals (iPhone), not plain Title Case (Customer).
    if any(char.isupper() for char in token[1:]) and not token.isupper():
        return True
    return False


def _brand_tokens(source: str) -> list[str]:
    """Latin tokens that look like brands/SKUs, not ordinary English words."""

    found: list[str] = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", source):
        if not _is_protective_latin_token(token):
            continue
        if token not in found:
            found.append(token)
    return found


def _is_atomic_token(text: str) -> bool:
    """Digits and short codes must stay one piece — splitting «10» yields a clipped «1»."""

    stripped = text.strip()
    if not stripped or any(char.isspace() for char in stripped):
        return False
    if len(stripped) > 24:
        return False
    return not any(char.isalpha() for char in stripped)


def _include_source_font_runs(
    blocks: list[TextBlock],
    jobs: list[tuple[TextBlock, str]],
    fonts: _FontAssets,
) -> list[tuple[TextBlock, str]]:
    """Redraw digits and codes on a translated page in the same face as the translation.

    Row numbers and prices have no letters, so they never go to the model.
    Leaving them in the source CJK face makes one table row look like two fonts.
    """

    replaced = {id(block) for block, _text in jobs}
    pages = {block.page_index for block, _text in jobs}
    merged = list(jobs)
    for block in blocks:
        if block.page_index not in pages or id(block) in replaced:
            continue
        if not block.text.strip():
            continue
        font = fonts.bold if block.bold else fonts.regular
        prepared = _bind_tokens(_sanitize_pdf_text(block.text, font))
        if prepared != _bind_tokens(block.text) and _has_cjk(block.text):
            # The face has no glyphs for this run. Leave the source font in place.
            continue
        merged.append((block, prepared))
    return merged


def _expects_cyrillic_ru(source: str, target_lang: str) -> bool:
    """True when a RU target must produce Cyrillic for this Latin/CJK source."""

    if (target_lang or "").lower() != "ru":
        return False
    stripped = source.strip()
    if _has_cyrillic(stripped) and not _has_cjk(stripped):
        return False
    # Element symbols / table stubs (Mg, Al, Bal, wt. %) stay Latin.
    compact = re.sub(r"[^A-Za-z]+", "", stripped)
    if len(compact) <= 3 and compact.isalpha():
        return False
    return any(ch.isascii() and ch.isalpha() for ch in stripped) or _has_cjk(stripped)


def _prepare_translated_text(
    source: str,
    candidate: str,
    target_lang: str,
) -> str:
    prepared = _drop_parallel_latin(
        source,
        _sanitize_pdf_text(_keep_marker(source, candidate)),
    )
    prepared = _ensure_source_numbers(source, prepared, target_lang)
    return _apply_ru_banner_glossary(source, prepared, target_lang)


def _translated_jobs(
    blocks: list[TextBlock],
    *,
    source_lang: str,
    target_lang: str,
    api_key: str,
    base_url: str,
    model: str,
    profile: str = "general",
) -> tuple[list[tuple[TextBlock, str]], dict[int, str]]:
    selected = [
        block
        for block in blocks
        if _needs_translation(block.text)
        and not _already_in_target(block.text, target_lang, source_lang)
        and not _unreadable_source(block.text)
    ]
    translations: dict[int, str] = {id(block): block.text for block in blocks}
    if not selected:
        return [], translations
    by_page: dict[int, list[TextBlock]] = defaultdict(list)
    for block in selected:
        by_page[block.page_index].append(block)
    logger.info(
        "Фрагментов к переводу: %s, страниц: %s (один запрос на страницу)",
        len(selected),
        len(by_page),
    )
    translator = _Translator(api_key=api_key, base_url=base_url, model=model)
    jobs: list[tuple[TextBlock, str]] = []
    try:
        for page_index in sorted(by_page):
            page_blocks = by_page[page_index]
            mapping = {str(index): block.text for index, block in enumerate(page_blocks)}
            translated_map = translator.translate_page(
                mapping,
                page_number=page_index + 1,
                source_lang=source_lang,
                target_lang=target_lang,
                profile=profile,
            )
            retry_source = source_lang
            if source_lang.lower() == "auto" and not any(
                _has_cjk(text) for text in mapping.values()
            ):
                retry_source = "en"
            if _echoed_source(mapping, translated_map, target_lang=target_lang):
                logger.warning(
                    "Модель вернула страницу %s почти без перевода, повторяю запрос",
                    page_index + 1,
                )
                translated_map = translator.translate_page(
                    mapping,
                    page_number=page_index + 1,
                    source_lang=retry_source,
                    target_lang=target_lang,
                    profile=profile,
                )

            # Retry fragments that never became Russian, including a stray Cyrillic letter.
            stale: dict[str, str] = {}
            for index, block in enumerate(page_blocks):
                key = str(index)
                candidate = (translated_map.get(key) or "").strip()
                prepared = _prepare_translated_text(block.text, candidate or block.text, target_lang)
                if _incomplete_russian(block.text, prepared, target_lang):
                    stale[key] = block.text
            if stale:
                logger.warning(
                    "На странице %s перевод неполный: %s фрагм., повторяю по одному",
                    page_index + 1,
                    len(stale),
                )
                for key, source_text in stale.items():
                    single = translator.translate_page(
                        {key: source_text},
                        page_number=page_index + 1,
                        source_lang=_retry_source_lang(retry_source, source_text),
                        target_lang=target_lang,
                        profile=profile,
                    )
                    retry = (single.get(key) or "").strip()
                    current = (translated_map.get(key) or "").strip()
                    if retry and _better_russian_retry(source_text, current or source_text, retry, target_lang):
                        translated_map[key] = retry
                still_stale: dict[str, str] = {}
                for key, source_text in stale.items():
                    candidate = (translated_map.get(key) or "").strip()
                    prepared = _prepare_translated_text(source_text, candidate or source_text, target_lang)
                    if _incomplete_russian(source_text, prepared, target_lang):
                        still_stale[key] = source_text
                if still_stale:
                    logger.warning(
                        "На странице %s перевод всё ещё неполный: %s фрагм.",
                        page_index + 1,
                        len(still_stale),
                    )
                    for key, source_text in still_stale.items():
                        single = translator.translate_page(
                            {key: source_text},
                            page_number=page_index + 1,
                            source_lang=_retry_source_lang(retry_source, source_text),
                            target_lang=target_lang,
                            profile=profile,
                        )
                        retry = (single.get(key) or "").strip()
                        current = (translated_map.get(key) or "").strip()
                        if retry and _better_russian_retry(source_text, current or source_text, retry, target_lang):
                            translated_map[key] = retry

            for index, block in enumerate(page_blocks):
                candidate = translated_map.get(str(index), "")
                if not candidate.strip():
                    logger.warning(
                        "Пустой перевод на странице %s, исходный текст оставлен",
                        block.page_index + 1,
                    )
                    continue
                prepared = _prepare_translated_text(block.text, candidate, target_lang)
                if not prepared.strip():
                    logger.warning(
                        "Перевод на странице %s стёрся, исходный текст оставлен",
                        block.page_index + 1,
                    )
                    continue
                translations[id(block)] = prepared
                if _expects_cyrillic_ru(block.text, target_lang) and (
                    not _has_cyrillic(prepared) or _equivalent(block.text, prepared)
                ):
                    logger.warning(
                        "Фрагмент стр.%s остался без русского перевода: «%s»",
                        block.page_index + 1,
                        block.text[:80],
                    )
                    continue
                if _equivalent(block.text, prepared):
                    continue
                jobs.append((block, prepared))
    finally:
        translator.close()
    return jobs, translations


class _Translator:
    def __init__(self, *, api_key: str, base_url: str, model: str) -> None:
        self._api_key = api_key
        self._model = model
        self._url = _completions_url(base_url)
        self._client = httpx.Client(timeout=httpx.Timeout(120.0, connect=20.0))
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def close(self) -> None:
        if self.prompt_tokens or self.completion_tokens:
            logger.info(
                "Токены документа: prompt_tokens=%s completion_tokens=%s total=%s",
                self.prompt_tokens,
                self.completion_tokens,
                self.prompt_tokens + self.completion_tokens,
            )
        self._client.close()

    def translate_page(
        self,
        fragments: dict[str, str],
        *,
        page_number: int,
        source_lang: str,
        target_lang: str,
        profile: str = "general",
    ) -> dict[str, str]:
        logger.info("Перевод страницы %s (%s фрагментов, 1 запрос)", page_number, len(fragments))
        before_prompt, before_completion = self.prompt_tokens, self.completion_tokens
        translated = self._translate_group(
            fragments,
            page_number=page_number,
            source_lang=source_lang,
            target_lang=target_lang,
            profile=profile,
        )
        logger.info(
            "Токены страницы %s: prompt_tokens=%s completion_tokens=%s total=%s",
            page_number,
            self.prompt_tokens - before_prompt,
            self.completion_tokens - before_completion,
            (self.prompt_tokens - before_prompt) + (self.completion_tokens - before_completion),
        )
        return translated

    def _translate_group(
        self,
        fragments: dict[str, str],
        *,
        page_number: int,
        source_lang: str,
        target_lang: str,
        profile: str = "general",
    ) -> dict[str, str]:
        try:
            return self._translate_once(
                fragments,
                page_number=page_number,
                source_lang=source_lang,
                target_lang=target_lang,
                profile=profile,
            )
        except _ParseError as exc:
            keys = list(fragments)
            if len(keys) == 1:
                raise PdfEngineError(f"Не удалось перевести текстовый блок ({exc}).") from exc
            middle = max(1, len(keys) // 2)
            logger.warning(
                "Страницу %s делю на два запроса (%s + %s): %s",
                page_number,
                middle,
                len(keys) - middle,
                exc,
            )
            left = {key: fragments[key] for key in keys[:middle]}
            right = {key: fragments[key] for key in keys[middle:]}
            merged = self._translate_group(
                left,
                page_number=page_number,
                source_lang=source_lang,
                target_lang=target_lang,
                profile=profile,
            )
            merged.update(
                self._translate_group(
                    right,
                    page_number=page_number,
                    source_lang=source_lang,
                    target_lang=target_lang,
                    profile=profile,
                )
            )
            return merged

    def _translate_once(
        self,
        fragments: dict[str, str],
        *,
        page_number: int,
        source_lang: str,
        target_lang: str,
        profile: str = "general",
    ) -> dict[str, str]:
        payload = _chat_payload(
            fragments,
            model=self._model,
            source_lang=source_lang,
            target_lang=target_lang,
            profile=profile,
        )
        data = self._post_json(payload)
        prompt_tokens, completion_tokens = _usage_counts(data)
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        logger.info(
            "Токены запроса (страница %s, %s ключей): prompt_tokens=%s completion_tokens=%s",
            page_number,
            len(fragments),
            prompt_tokens,
            completion_tokens,
        )
        content = _message_text(data)
        parsed = _load_json_content(content)
        return _coerce_id_map(parsed, list(fragments))

    def _post_json(self, payload: dict) -> dict:
        current = payload
        last_error: PdfEngineError | None = None
        for drop in (
            (),
            ("reasoning_effort", "reasoning", "enable_thinking", "thinking", "chat_template_kwargs"),
            ("max_completion_tokens",),
            ("response_format",),
        ):
            if drop:
                current = dict(current)
                for key in drop:
                    current.pop(key, None)
            try:
                return self._post(current)
            except PdfEngineError as exc:
                if " 400" not in f" {exc}":
                    raise
                last_error = exc
        raise last_error or PdfEngineError("API вернуло 400.")

    def _post(self, payload: dict) -> dict:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self._client.post(self._url, content=body, headers=headers)
            except httpx.TransportError as exc:
                last_error = exc
                time.sleep(1.2 * (attempt + 1))
                continue
            if response.status_code in {429, 500, 502, 503, 504}:
                last_error = PdfEngineError(f"API временно недоступен ({response.status_code}).")
                time.sleep(1.2 * (attempt + 1))
                continue
            if response.status_code in {401, 403}:
                raise PdfEngineError(
                    "API отклонил ключ. Проверьте OPENAI_API_KEY и OPENAI_BASE_URL в .env."
                )
            if response.status_code >= 400:
                detail = " ".join(response.text.split())[:400]
                raise PdfEngineError(f"API вернуло {response.status_code}: {detail}")
            try:
                return response.json()
            except json.JSONDecodeError as exc:
                raise PdfEngineError("API вернуло не-JSON ответ.") from exc
        raise PdfEngineError("Не удалось получить ответ от API перевода.") from last_error


def _usage_counts(data: dict) -> tuple[int, int]:
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return 0, 0
    prompt = usage.get("prompt_tokens") or usage.get("input_tokens") or 0
    completion = usage.get("completion_tokens") or usage.get("output_tokens") or 0
    details = usage.get("completion_tokens_details") or usage.get("output_tokens_details") or {}
    reasoning = 0
    if isinstance(details, dict):
        reasoning = int(details.get("reasoning_tokens") or 0)
        if reasoning:
            logger.info("reasoning_tokens=%s", reasoning)
    try:
        return int(prompt), int(completion)
    except (TypeError, ValueError):
        return 0, 0


def _completions_url(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _language_name(code: str) -> str:
    return _LANGUAGE_NAMES.get(code.lower(), code)


def _chat_payload(
    fragments: dict[str, str],
    *,
    model: str,
    source_lang: str,
    target_lang: str,
    profile: str = "general",
) -> dict:
    target = _language_name(target_lang)
    hint = _PROFILE_HINTS.get(profile, "") or _PROFILE_HINTS["general"]
    if source_lang.lower() == "auto":
        system = (
            f"Translate each JSON value to {target}. Reply with the same JSON object and keys. "
            "Write only in the target script. Transliterate company names, personal names and street names; "
            "do not invent another street and do not leave those names in English when the target is not English. "
            "If a line repeats the same phrase in a second language, output the target text once. "
            "Preserve every digit, page number, brand name and identifier from the source; never drop them "
            "to shorten the line. Prefer a complete translation over a compact one. "
            "Translate ordinary English words around a brand; keep the brand token itself. "
            "Do not leave English invoice/UI labels, journal titles or abstracts untranslated when the target is Russian. "
            'Spaced headings like "A B S T R A C T" become a normal target word (e.g. "АННОТАЦИЯ"). '
            'Example: "Test page 10 of 12" -> "Тестовая страница 10 из 12" (keep both numbers). '
            'Example: "pdfine page-order check" -> "проверка порядка страниц pdfine". '
            'Example: "Customer: Acme Trading Co." -> "Заказчик: Acme Trading Co.". '
            'Example: "Order date: 12 March 2024" -> "Дата заказа: 12 марта 2024". '
            'Example: "INVOICE" -> "СЧЁТ". '
            "If a value is already in the target language, return it unchanged. "
            "Do not correct, complete, or rewrite it. Never change dates, amounts, percentages, "
            "addresses, emails or identifiers. Never fill blank lines, underscores or empty form fields. "
            "If the source is unreadable garbage, return the source unchanged and do not invent a document. "
            f"Keep numbers, SKUs, URLs, units and symbols such as ≤ ≥ ± attached to the words they qualify.{hint}"
        )
    else:
        system = (
            f"Translate each JSON value from {_language_name(source_lang)} to {target}. "
            "Reply with the same JSON object and keys. "
            "Write only in the target script. Transliterate company names, personal names and street names; "
            "do not invent another street and do not leave those names in English when the target is not English. "
            "If a line repeats the same phrase in a second language, output the target text once. "
            "Preserve every digit, page number, brand name and identifier from the source; never drop them "
            "to shorten the line. Prefer a complete translation over a compact one. "
            "Translate ordinary English words around a brand; keep the brand token itself. "
            "Do not leave English invoice/UI labels, journal titles or abstracts untranslated when the target is Russian. "
            'Spaced headings like "A B S T R A C T" become a normal target word (e.g. "АННОТАЦИЯ"). '
            'Example: "Test page 10 of 12" -> "Тестовая страница 10 из 12" (keep both numbers). '
            'Example: "pdfine page-order check" -> "проверка порядка страниц pdfine". '
            'Example: "Customer: Acme Trading Co." -> "Заказчик: Acme Trading Co.". '
            'Example: "Order date: 12 March 2024" -> "Дата заказа: 12 марта 2024". '
            'Example: "INVOICE" -> "СЧЁТ". '
            "If a value is already in the target language, return it unchanged. "
            "Do not correct, complete, or rewrite it. Never change dates, amounts, percentages, "
            "addresses, emails or identifiers. Never fill blank lines, underscores or empty form fields. "
            "If the source is unreadable garbage, return the source unchanged and do not invent a document. "
            f"Keep numbers, SKUs, URLs, units and symbols such as ≤ ≥ ± attached to the words they qualify.{hint}"
        )
    user = json.dumps(fragments, ensure_ascii=False, separators=(",", ":"))
    estimated = min(8192, max(1024, sum(len(text) for text in fragments.values()) * 2 + 256))
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": estimated,
        "max_completion_tokens": estimated,
        "reasoning_effort": "none",
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }


def _message_text(data: dict) -> str:
    try:
        choice = data["choices"][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise _ParseError("в ответе нет choices") from exc
    message = choice.get("message") or {}
    content = message.get("content")
    if not content:
        content = message.get("reasoning_content") or data.get("output_text")
    if isinstance(content, list):
        pieces: list[str] = []
        for part in content:
            if isinstance(part, str):
                pieces.append(part)
            elif isinstance(part, dict):
                pieces.append(str(part.get("text") or part.get("content") or ""))
        content = "".join(pieces)
    if not isinstance(content, str) or not content.strip():
        if choice.get("finish_reason") == "length":
            raise _ParseError("ответ обрезан по длине")
        raise _ParseError("пустой ответ модели")
    return content


def _load_json_content(content: str) -> object:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    object_at = text.find("{")
    array_at = text.find("[")
    if object_at == -1 and array_at == -1:
        raise _ParseError("в ответе нет JSON")
    if array_at != -1 and (object_at == -1 or array_at < object_at):
        start, end = array_at, text.rfind("]")
    else:
        start, end = object_at, text.rfind("}")
    if end <= start:
        raise _ParseError("в ответе нет JSON")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise _ParseError("не удалось разобрать JSON") from exc


def _unwrap_translation_object(payload: object) -> object:
    if not isinstance(payload, dict):
        return payload
    for key in ("translations", "fragments", "items", "result", "texts"):
        nested = payload.get(key)
        if isinstance(nested, (dict, list)):
            return nested
    return payload


def _value_as_text(item: object) -> str:
    if item is None:
        return ""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("text", "translation", "value"):
            if isinstance(item.get(key), str):
                return item[key]
    return str(item)


def _coerce_id_map(payload: object, expected_ids: list[str]) -> dict[str, str]:
    data = _unwrap_translation_object(payload)
    if isinstance(data, list):
        if len(data) != len(expected_ids):
            raise _ParseError(f"длина {len(data)} != {len(expected_ids)}")
        return {key: _value_as_text(item) for key, item in zip(expected_ids, data)}
    if not isinstance(data, dict):
        raise _ParseError("ожидался JSON-объект {id: текст}")
    missing = [key for key in expected_ids if key not in data and str(key) not in data]
    if missing:
        raise _ParseError(f"нет ключей {missing[:8]}")
    result: dict[str, str] = {}
    for key in expected_ids:
        item = data[key] if key in data else data[str(key)]
        result[key] = _value_as_text(item)
    return result


def _load_fonts(
    font_path: str | Path | None,
    bold_font_path: str | Path | None,
) -> _FontAssets:
    regular = _explicit_font(font_path, "PDF_FONT_PATH") or _discover_font(_REGULAR_CANDIDATES)
    if regular is None:
        raise PdfEngineError(
            "Не найден TTF с кириллицей. Укажите PDF_FONT_PATH, например C:\\Windows\\Fonts\\arial.ttf."
        )
    bold = _explicit_font(bold_font_path, "PDF_FONT_BOLD_PATH") or _discover_font(_BOLD_CANDIDATES)
    if bold is None:
        bold = regular
    regular_font = pymupdf.Font(fontfile=str(regular))
    bold_font = regular_font if bold == regular else pymupdf.Font(fontfile=str(bold))
    same_file = bold.resolve() == regular.resolve()
    return _FontAssets(
        regular_path=regular,
        bold_path=bold,
        regular_name="CyrR",
        bold_name="CyrR" if same_file else "CyrB",
        regular=regular_font,
        bold=bold_font,
    )


def _explicit_font(value: str | Path | None, env_name: str) -> Path | None:
    raw = str(value) if value else os.getenv(env_name, "")
    raw = raw.strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    if not path.is_file():
        raise PdfEngineError(f"{env_name} не найден: {raw}")
    return path


def _discover_font(candidates: tuple[Path, ...]) -> Path | None:
    for path in candidates:
        if path.is_file():
            return path
    return None


def _windows_font(*names: str) -> tuple[Path, ...]:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    folder = windir / "Fonts"
    return tuple(folder / name for name in names)


_REGULAR_CANDIDATES = (
    *_windows_font("arial.ttf", "segoeui.ttf", "calibri.ttf", "arialuni.ttf"),
    _PROJECT_ROOT / "backend" / "fonts" / "DejaVuSans.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/Library/Fonts/Arial.ttf"),
)
_BOLD_CANDIDATES = (
    *_windows_font("arialbd.ttf", "segoeuib.ttf", "calibrib.ttf"),
    _PROJECT_ROOT / "backend" / "fonts" / "DejaVuSans-Bold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    Path("/Library/Fonts/Arial Bold.ttf"),
)


def _render(
    document: pymupdf.Document,
    jobs: list[tuple[TextBlock, str]],
    fonts: _FontAssets,
    *,
    exact_size: bool = False,
) -> None:
    by_page: dict[int, list[tuple[TextBlock, str]]] = defaultdict(list)
    for block, text in jobs:
        by_page[block.page_index].append((block, text))
    for page_index, page_jobs in by_page.items():
        _replace_page_text(document[page_index], page_jobs, fonts, exact_size=exact_size)


def _plain_paper(block: TextBlock) -> bool:
    """White paper can grow downward. Light text on a colored bar cannot."""

    if all(channel >= 0.82 for channel in block.color):
        return False
    background = block.background
    if background is None:
        return True
    return all(channel >= 0.9 for channel in background)


def _column_groups(blocks: list[TextBlock]) -> list[list[TextBlock]]:
    """Stack body lines that share a column, a face and a size."""

    # OCR overlays keep their own cover plates — column reflow stacked them
    # and left English bitmap glyphs showing through.
    items = [block for block in blocks if not block.in_table and not block.cover_source]
    items.sort(key=lambda block: (block.bbox[1], block.bbox[0]))
    groups: list[list[TextBlock]] = []
    for block in items:
        attached = False
        for group in groups:
            previous = group[-1]
            same_column = abs(block.bbox[0] - previous.bbox[0]) <= 8
            gap = block.bbox[1] - previous.bbox[3]
            same_style = previous.bold == block.bold and abs(previous.font_size - block.font_size) <= 1.25
            if same_column and same_style and -1 <= gap <= max(16.0, previous.font_size * 1.4):
                group.append(block)
                attached = True
                break
        if not attached:
            groups.append([block])
    return groups


def _right_edge(page: pymupdf.Page, group: list[TextBlock], blocks: list[TextBlock]) -> float:
    column_right = max(block.bbox[2] for block in group)
    edge = page.rect.x1 - 28
    y0 = min(block.bbox[1] for block in group)
    members = {id(block) for block in group}
    for other in blocks:
        if id(other) in members:
            continue
        ox0, oy0, _ox1, oy1 = other.bbox
        if ox0 < column_right - 2 or oy1 < y0 + 1:
            continue
        edge = min(edge, ox0 - 8)
    return max(edge, column_right)


def _bottom_edge(
    page: pymupdf.Page,
    group: list[TextBlock],
    blocks: list[TextBlock],
    right_edge: float,
) -> float:
    column_left = min(block.bbox[0] for block in group)
    y_start = max(block.bbox[3] for block in group)
    edge = page.rect.y1 - 28
    members = {id(block) for block in group}
    for other in blocks:
        if id(other) in members:
            continue
        ox0, oy0, ox1, _oy1 = other.bbox
        if oy0 < y_start - 1:
            continue
        if ox1 < column_left + 4 or ox0 > right_edge - 4:
            continue
        edge = min(edge, oy0 - 6)
    return edge


def _inner_width(x0: float, x1: float) -> float:
    return max(2.0, x1 - x0 - 2.4)


def _stack_height(
    entries: list[tuple[TextBlock, str, pymupdf.Font]],
    size: float,
    right: float,
) -> float:
    total = 0.0
    gap = max(2.0, size * 0.35)
    for index, (block, text, font) in enumerate(entries):
        width = _inner_width(block.bbox[0], right)
        lines = _layout_lines(text, font, size, width)
        total += _block_height(font, size, len(lines)) + 2.0
        if index:
            total += gap
    return total


def _place_column(
    page: pymupdf.Page,
    group: list[TextBlock],
    texts: dict[int, str],
    fonts: _FontAssets,
    blocks: list[TextBlock],
) -> list[tuple[TextBlock, str]]:
    """Give a column one face size and the free width beside it.

    Source bboxes hug the original glyphs. Russian is wider, so each line used
    to shrink on its own and a list ended up in several sizes. Wrapped tails
    were clipped because the box was one line tall.
    """

    entries: list[tuple[TextBlock, str, pymupdf.Font]] = []
    for block in group:
        font = fonts.bold if block.bold else fonts.regular
        text = _bind_tokens(_sanitize_pdf_text(texts[id(block)], font))
        entries.append((block, text, font))
    right = _right_edge(page, group, blocks)
    source_size = min(block.font_size for block in group)
    can_reflow = all(_plain_paper(block) for block in group)

    def fits_own_box(size: float) -> bool:
        for block, text, font in entries:
            width = _inner_width(block.bbox[0], right)
            height = block.bbox[3] - block.bbox[1] - 0.6
            lines = _layout_lines(text, font, size, width)
            if _block_height(font, size, len(lines)) > height + 0.4:
                return False
        return True

    reflow = can_reflow and not fits_own_box(source_size)
    size = source_size
    if reflow:
        y0 = min(block.bbox[1] for block in group)
        bottom = _bottom_edge(page, group, blocks, right)
        available = max(8.0, bottom - y0)
        if _stack_height(entries, source_size, right) > available:
            low, high = _MIN_FONT_SIZE, source_size
            size = _MIN_FONT_SIZE
            for _ in range(12):
                mid = (low + high) / 2
                if _stack_height(entries, mid, right) <= available:
                    size = mid
                    low = mid
                else:
                    high = mid

    placed: list[tuple[TextBlock, str]] = []
    cursor = min(block.bbox[1] for block in group)
    gap = max(2.0, size * 0.35)
    for block, text, font in entries:
        paint = block.bbox
        width = _inner_width(block.bbox[0], right)
        if reflow and not block.single_line:
            lines = _layout_lines(text, font, size, width)
            height = _block_height(font, size, len(lines)) + 2.0
            draw = (block.bbox[0], cursor, right, cursor + height)
            cursor += height + gap
            single_line = len(lines) == 1
            font_size = size
        elif reflow and block.single_line:
            # One-line source cells stay one line: widen, keep height, shrink in draw.
            height = max(block.bbox[3] - block.bbox[1], size + 2.0)
            draw = (block.bbox[0], cursor, right, cursor + height)
            cursor += height + gap
            single_line = True
            font_size = size
        else:
            draw = (block.bbox[0], block.bbox[1], right, block.bbox[3])
            font_size = block.font_size
            if block.single_line:
                single_line = True
            else:
                lines = _layout_lines(text, font, font_size, width)
                single_line = len(lines) == 1
        placed.append(
            (
                replace(
                    block,
                    bbox=draw,
                    paint_bbox=paint,
                    font_size=font_size,
                    single_line=single_line,
                ),
                text,
            )
        )
    if reflow and len(group) > 1:
        logger.info("Колонка из %s строк, общий кегль %.1f", len(group), size)
    return placed


def _place_page_jobs(
    page: pymupdf.Page,
    jobs: list[tuple[TextBlock, str]],
    fonts: _FontAssets,
) -> list[tuple[TextBlock, str]]:
    blocks = [block for block, _text in jobs]
    texts = {id(block): text for block, text in jobs}
    grouped: set[int] = set()
    placed: list[tuple[TextBlock, str]] = []
    for group in _column_groups(blocks):
        grouped.update(id(block) for block in group)
        placed.extend(_place_column(page, group, texts, fonts, blocks))
    for block, text in jobs:
        if id(block) in grouped:
            continue
        font = fonts.bold if block.bold else fonts.regular
        placed.append((block, _bind_tokens(_sanitize_pdf_text(text, font))))
    return placed


def _replace_page_text(
    page: pymupdf.Page,
    jobs: list[tuple[TextBlock, str]],
    fonts: _FontAssets,
    *,
    exact_size: bool = False,
) -> None:
    try:
        page.clean_contents()
    except (RuntimeError, ValueError):
        logger.debug("clean_contents пропущен", exc_info=True)

    sandwich = _page_has_invisible_image_text(page)
    if sandwich:
        sample = _sandwich_pixmap(page)
        styled = [_style_sandwich_block(page, block, sample) for block, _text in jobs]
        jobs = [(block, text) for block, (_old, text) in zip(styled, jobs)]
        jobs = _widen_sandwich_lines(page, jobs, fonts)

    if not exact_size:
        jobs = _place_page_jobs(page, jobs, fonts)

    if sandwich:
        # Visible letters live in the page image. The text layer is invisible,
        # so glyph redaction alone leaves the source language on the picture.
        jobs = [
            (replace(block, cover_source=True, paint_bbox=block.paint_bbox or block.bbox), text)
            for block, text in jobs
        ]
        rects = []
        for block, _text in jobs:
            source = replace(block, bbox=block.paint_bbox or block.bbox)
            rect = _expanded_rect(source, page)
            if rect is not None:
                rects.append(rect)
        if rects:
            _redact_text(page, rects)
        for block, _text in jobs:
            _paint_sandwich_cover(page, block)
        _register_fonts(page, fonts)
        for block, text in jobs:
            _draw_block(page, block, text, fonts, exact_size=exact_size, paint=False)
        return

    if _page_is_full_image_scan(page):
        # Scan/image page: always bleach under every drawn line (drops English glyphs).
        jobs = [(replace(block, cover_source=True), text) for block, text in jobs]
    ocr_jobs = [(block, text) for block, text in jobs if block.cover_source]
    native_jobs = [(block, text) for block, text in jobs if not block.cover_source]
    if ocr_jobs:
        # Overlay stamps sit under the page XObject image — bleach the bitmap.
        _bleach_ocr_bitmaps(page, ocr_jobs, fonts)

    rects: list[pymupdf.Rect] = []
    for block, _text in native_jobs:
        source = replace(block, bbox=block.paint_bbox) if block.paint_bbox else block
        rect = _expanded_rect(source, page)
        if rect is not None:
            rects.append(rect)
    if rects:
        _redact_text(page, rects)
    for block, _text in native_jobs:
        _paint_background(page, block)
    _register_fonts(page, fonts)
    for block, text in jobs:
        # OCR glyphs are already bleached into the replacement page image.
        _draw_block(page, block, text, fonts, exact_size=exact_size, paint=False)


def _expanded_rect(block: TextBlock, page: pymupdf.Page) -> pymupdf.Rect | None:
    rect = pymupdf.Rect(block.bbox)
    # Thin affiliation / footnote lines often leave glyph halos after redact.
    pad_x = 0.35
    pad_y = 0.45 if (not block.in_table and block.font_size <= 8.5 and len(block.text) >= 40) else 0.3
    rect.x0 -= pad_x
    rect.y0 -= pad_y
    rect.x1 += pad_x
    rect.y1 += pad_y
    rect &= page.rect
    if rect.is_empty or rect.width < 1 or rect.height < 1:
        return None
    return rect


def _redact_text(page: pymupdf.Page, rects: list[pymupdf.Rect]) -> None:
    """Remove glyphs only. fill=False keeps the cell transparent.

    Replacement text is drawn later with a Unicode font. Base-14 fonts used by
    redaction annotations have no Cyrillic. Default apply_redactions also
    punches images and deletes table strokes, so both are set to NONE.
    """

    for rect in rects:
        page.add_redact_annot(rect, text=None, fill=False, cross_out=False)
    kwargs = {
        "images": int(getattr(pymupdf, "PDF_REDACT_IMAGE_NONE", 0)),
        "graphics": int(getattr(pymupdf, "PDF_REDACT_LINE_ART_NONE", 0)),
        "text": int(getattr(pymupdf, "PDF_REDACT_TEXT_REMOVE", 0)),
    }
    try:
        page.apply_redactions(**kwargs)
    except TypeError:
        page.apply_redactions(images=kwargs["images"])


def _register_fonts(page: pymupdf.Page, fonts: _FontAssets) -> None:
    page.insert_font(fontname=fonts.regular_name, fontfile=str(fonts.regular_path))
    if fonts.bold_name != fonts.regular_name:
        page.insert_font(fontname=fonts.bold_name, fontfile=str(fonts.bold_path))


def _draw_block(
    page: pymupdf.Page,
    block: TextBlock,
    text: str,
    fonts: _FontAssets,
    *,
    exact_size: bool = False,
    paint: bool = True,
) -> None:
    font = fonts.bold if block.bold else fonts.regular
    fontname = fonts.bold_name if block.bold else fonts.regular_name
    rect = pymupdf.Rect(block.bbox) & page.rect
    if rect.is_empty:
        return
    if paint:
        _paint_background(page, block)
    pad_left = 1.2 if rect.width > 8 else 0.0
    pad_right = _TABLE_PAD_RIGHT if block.in_table and rect.width > 12 else (1.2 if rect.width > 8 else 0.0)
    pad_y = 0.3 if rect.height > 6 else 0.0
    inner = pymupdf.Rect(rect.x0 + pad_left, rect.y0 + pad_y, rect.x1 - pad_right, rect.y1 - pad_y)
    if inner.width < 2 or inner.height < 2:
        inner = rect

    text = _bind_tokens(_sanitize_pdf_text(text, font))
    max_size = block.font_size if block.font_size > 0 else 11.0
    # Pure digit/code runs often sit in a tight glyph bbox; widen slightly so
    # «10» is not character-split into «1» + «0» and then clipped.
    draw_width = inner.width
    if _is_atomic_token(text):
        needed = font.text_length(text, max_size)
        if needed > draw_width:
            grow = min(needed - draw_width + 2.0, max(8.0, max_size * 0.35))
            inner = pymupdf.Rect(
                max(page.rect.x0, inner.x0 - grow * 0.15),
                inner.y0,
                min(page.rect.x1, inner.x1 + grow),
                inner.y1,
            )
            draw_width = inner.width
    floor = _MIN_FONT_SIZE if inner.height >= _MIN_FONT_SIZE else max(2.0, inner.height * 0.75)
    min_size = min(floor, max_size)
    prefer_single = block.single_line or _is_atomic_token(text)
    size, lines = _resolve_draw_layout(
        text,
        font,
        draw_width,
        inner.height,
        max_size,
        min_size,
        prefer_single=prefer_single,
        exact_size=exact_size,
    )
    step = _line_step(font, size)
    visual = _block_height(font, size, len(lines))
    if prefer_single and visual < inner.height:
        top = inner.y0 + (inner.height - visual) / 2
    else:
        top = inner.y0
    baseline = top + _ascender(font) * size
    limit = inner.y1 + _descender(font) * size
    for line in lines:
        if baseline > limit + 0.6:
            # Last resort: collapse to one shrinking line instead of dropping tails.
            size, lines = _fit_single_line(
                text, font, draw_width, inner.height, max_size, min_size
            )
            step = _line_step(font, size)
            visual = _block_height(font, size, 1)
            top = (
                inner.y0 + (inner.height - visual) / 2
                if visual < inner.height
                else inner.y0
            )
            baseline = top + _ascender(font) * size
            line = lines[0] if lines else text
            if line:
                width = font.text_length(line, size)
                if block.align == _ALIGN_CENTER:
                    x = inner.x0 + max(0.0, (inner.width - width) / 2)
                elif block.align == _ALIGN_RIGHT:
                    x = inner.x1 - width
                else:
                    x = inner.x0
                page.insert_text(
                    (x, baseline),
                    line,
                    fontname=fontname,
                    fontsize=size,
                    color=block.color,
                    overlay=True,
                )
            return
        if line:
            width = font.text_length(line, size)
            if block.align == _ALIGN_CENTER:
                x = inner.x0 + max(0.0, (inner.width - width) / 2)
            elif block.align == _ALIGN_RIGHT:
                x = inner.x1 - width
            else:
                x = inner.x0
            page.insert_text(
                (x, baseline),
                line,
                fontname=fontname,
                fontsize=size,
                color=block.color,
                overlay=True,
            )
        baseline += step


def _paint_background(page: pymupdf.Page, block: TextBlock) -> None:
    # OCR cover_source without an explicit fill: ink was wiped on the bitmap —
    # do not stamp a gray/white vector plate on top.
    if block.background is None:
        return
    base = block.paint_bbox or block.bbox
    rect = pymupdf.Rect(base) & page.rect
    if rect.is_empty:
        return
    if block.cover_source:
        pad = max(1.0, (block.font_size or 11.0) * 0.06)
        cover = pymupdf.Rect(
            rect.x0 - pad * 0.3,
            rect.y0 - pad * 0.2,
            rect.x1 - 0.8,
            rect.y1 + pad * 0.2,
        ) & page.rect
        fill = block.background
        page.draw_rect(cover, color=fill, fill=fill, width=0, overlay=True)
        return
    inset = 0.9
    cover = pymupdf.Rect(rect.x0 + inset, rect.y0 + inset, rect.x1 - inset, rect.y1 - inset)
    if cover.width < 1 or cover.height < 1 or cover.is_empty:
        return
    fill = block.background or (1.0, 1.0, 1.0)
    page.draw_rect(
        cover,
        color=fill,
        fill=fill,
        width=0,
        overlay=True,
    )


def _page_has_invisible_image_text(page: pymupdf.Page) -> bool:
    """True when a full-page picture holds the visible text and the text layer is hidden."""

    if not _page_image_covers_page(page):
        return False
    try:
        traces = page.get_texttrace()
    except (RuntimeError, ValueError):
        return False
    if len(traces) < 2:
        return False
    invisible = sum(1 for item in traces if int(item.get("type") or 0) == 3)
    return invisible >= max(2, int(len(traces) * 0.8))


def _page_image_covers_page(page: pymupdf.Page) -> bool:
    area = max(page.rect.width * page.rect.height, 1.0)
    try:
        infos = page.get_image_info()
    except (RuntimeError, ValueError):
        return False
    for item in infos:
        bbox = item.get("bbox")
        if not bbox:
            continue
        rect = pymupdf.Rect(bbox) & page.rect
        if rect.get_area() / area >= 0.7:
            return True
    return False


def _sandwich_pixmap(page: pymupdf.Page) -> pymupdf.Pixmap:
    """One page snapshot for every hidden-text block on that page."""

    return page.get_pixmap(matrix=_capped_matrix(page, 1.5), alpha=False)


def _style_sandwich_block(
    page: pymupdf.Page,
    block: TextBlock,
    pixmap: pymupdf.Pixmap | None = None,
) -> TextBlock:
    """Take ink and paper colors from the picture. The hidden text layer is black."""

    sample = pixmap if pixmap is not None else _sandwich_pixmap(page)
    background = _sandwich_background(page, block.bbox, sample)
    color = _sandwich_ink(page, block.bbox, background, sample)
    return replace(
        block,
        color=color,
        background=background,
        cover_source=True,
        paint_bbox=block.paint_bbox or block.bbox,
    )


def _sandwich_background(
    page: pymupdf.Page,
    bbox: tuple[float, float, float, float],
    pixmap: pymupdf.Pixmap,
) -> tuple[float, float, float]:
    """Paper or plate color under hidden image text."""

    rect = pymupdf.Rect(bbox) & page.rect
    scale_x = pixmap.width / max(page.rect.width, 1.0)
    scale_y = pixmap.height / max(page.rect.height, 1.0)
    inside: list[tuple[int, int, int]] = []
    outside: list[tuple[int, int, int]] = []
    x0 = max(0, int((rect.x0 - 4) * scale_x))
    y0 = max(0, int((rect.y0 - 4) * scale_y))
    x1 = min(pixmap.width, int((rect.x1 + 4) * scale_x) + 1)
    y1 = min(pixmap.height, int((rect.y1 + 4) * scale_y) + 1)
    for y in range(y0, y1, 2):
        for x in range(x0, x1, 2):
            px = (x + 0.5) / scale_x
            py = (y + 0.5) / scale_y
            color = _pixel_rgb(pixmap, x, y)
            if rect.x0 <= px <= rect.x1 and rect.y0 <= py <= rect.y1:
                inside.append(color)
            else:
                outside.append(color)

    def mode(colors: list[tuple[int, int, int]]) -> tuple[tuple[int, int, int] | None, float]:
        if not colors:
            return None, 0.0
        ranked = Counter((r // 8 * 8, g // 8 * 8, b // 8 * 8) for r, g, b in colors).most_common(1)[0]
        return ranked[0], ranked[1] / len(colors)

    inside_mode, inside_share = mode(inside)
    outside_mode, outside_share = mode(outside)
    chosen = inside_mode or outside_mode or (248, 248, 248)
    if (
        outside_mode is not None
        and inside_mode is not None
        and outside_share >= 0.55
        and sum(abs(left - right) for left, right in zip(outside_mode, inside_mode)) < 36
    ):
        chosen = outside_mode
    elif inside_mode is not None and inside_share >= 0.42:
        chosen = inside_mode
    elif outside_mode is not None:
        chosen = outside_mode
    return (chosen[0] / 255, chosen[1] / 255, chosen[2] / 255)


def _sandwich_ink(
    page: pymupdf.Page,
    bbox: tuple[float, float, float, float],
    background: tuple[float, float, float],
    pixmap: pymupdf.Pixmap,
) -> tuple[float, float, float]:
    """Visible letter color on the page image. Light text on a dark plate stays light."""

    rect = pymupdf.Rect(bbox) & page.rect
    scale_x = pixmap.width / max(page.rect.width, 1.0)
    scale_y = pixmap.height / max(page.rect.height, 1.0)
    paper = tuple(int(channel * 255) for channel in background)
    ink: list[tuple[int, int, int]] = []
    x0 = max(0, int(rect.x0 * scale_x))
    y0 = max(0, int(rect.y0 * scale_y))
    x1 = min(pixmap.width, int(rect.x1 * scale_x) + 1)
    y1 = min(pixmap.height, int(rect.y1 * scale_y) + 1)
    for y in range(y0, y1, 2):
        for x in range(x0, x1, 2):
            pixel = _pixel_rgb(pixmap, x, y)
            if sum(abs(left - right) for left, right in zip(pixel, paper)) >= 48:
                ink.append(pixel)
    paper_lum = 0.299 * background[0] + 0.587 * background[1] + 0.114 * background[2]
    if len(ink) < 8:
        return (0.96, 0.96, 0.96) if paper_lum < 0.45 else (0.08, 0.09, 0.12)
    # Average ink includes pale edges and washes the letters out. Keep the
    # stroke itself: darkest pixels on light paper, lightest on a dark plate.
    ink.sort(key=lambda pixel: 0.299 * pixel[0] + 0.587 * pixel[1] + 0.114 * pixel[2])
    keep = max(8, len(ink) // 4)
    chosen = ink[:keep] if paper_lum >= 0.55 else ink[-keep:]
    red = sum(pixel[0] for pixel in chosen) / len(chosen) / 255
    green = sum(pixel[1] for pixel in chosen) / len(chosen) / 255
    blue = sum(pixel[2] for pixel in chosen) / len(chosen) / 255
    return (red, green, blue)


def _merge_sandwich_lines(blocks: list[TextBlock]) -> list[TextBlock]:
    """Join wrapped paragraph lines so a long translation can keep a readable size."""

    if len(blocks) < 2:
        return blocks
    ordered = sorted(blocks, key=lambda block: (block.bbox[1], block.bbox[0]))
    merged: list[TextBlock] = []
    current = ordered[0]
    for nxt in ordered[1:]:
        gap = nxt.bbox[1] - current.bbox[3]
        same_paragraph = (
            abs(nxt.bbox[0] - current.bbox[0]) <= 6
            and abs(nxt.font_size - current.font_size) <= 1.6
            and -1.5 <= gap <= max(4.0, current.font_size * 0.45)
            and current.bbox[2] - current.bbox[0] >= 180
            and nxt.bbox[2] - nxt.bbox[0] >= 120
        )
        if same_paragraph:
            current = replace(
                current,
                bbox=(
                    min(current.bbox[0], nxt.bbox[0]),
                    current.bbox[1],
                    max(current.bbox[2], nxt.bbox[2]),
                    nxt.bbox[3],
                ),
                text=f"{current.text.rstrip()} {nxt.text.lstrip()}",
                single_line=False,
                paint_bbox=None,
            )
            continue
        merged.append(current)
        current = nxt
    merged.append(current)
    return merged


def _widen_sandwich_lines(
    page: pymupdf.Page,
    jobs: list[tuple[TextBlock, str]],
    fonts: _FontAssets,
) -> list[tuple[TextBlock, str]]:
    """Give a long translation free space to the right, without entering the next column."""

    blocks = [block for block, _text in jobs]
    widened: list[tuple[TextBlock, str]] = []
    for block, text in jobs:
        width = block.bbox[2] - block.bbox[0]
        font = fonts.bold if block.bold else fonts.regular
        needed = font.text_length(text, block.font_size if block.font_size > 0 else 11.0)
        if not block.single_line or width < 160 or needed <= width + 2:
            widened.append((block, text))
            continue
        right = page.rect.x1 - 28.0
        for other in blocks:
            if other is block:
                continue
            same_band = other.bbox[1] < block.bbox[3] - 1 and other.bbox[3] > block.bbox[1] + 1
            if same_band and other.bbox[0] >= block.bbox[2] - 1:
                right = min(right, other.bbox[0] - 6.0)
        if right > block.bbox[2] + 8.0:
            block = replace(block, bbox=(block.bbox[0], block.bbox[1], right, block.bbox[3]))
        widened.append((block, text))
    return widened


def _paint_sandwich_cover(page: pymupdf.Page, block: TextBlock) -> None:
    """Cover picture glyphs. A vector plate paints above the page image."""

    if block.background is None:
        return
    glyph = pymupdf.Rect(block.paint_bbox or block.bbox)
    cover = pymupdf.Rect(glyph.x0 - 1.6, glyph.y0 - 1.3, glyph.x1 + 1.7, glyph.y1 + 1.4) & page.rect
    if cover.is_empty or cover.width < 1 or cover.height < 1:
        return
    fill = block.background
    page.draw_rect(cover, color=fill, fill=fill, width=0, overlay=True)


def _page_is_full_image_scan(page: pymupdf.Page) -> bool:
    """True when the page is basically one big image (OCR / scan PDF)."""

    try:
        images = page.get_images(full=True)
    except Exception:
        return False
    if not images:
        return False
    area = max(page.rect.width * page.rect.height, 1.0)
    try:
        blocks = page.get_text("dict").get("blocks") or []
    except Exception:
        blocks = []
    native_letters = 0
    for block in blocks:
        if int(block.get("type", 0)) != 0:
            continue
        for line in block.get("lines") or []:
            for span in line.get("spans") or []:
                native_letters += sum(1 for ch in str(span.get("text") or "") if not ch.isspace())
    if native_letters >= 40:
        return False
    # Full-bleed or near-full image.
    for item in page.get_image_info(xrefs=True) if hasattr(page, "get_image_info") else []:
        bbox = item.get("bbox")
        if not bbox:
            continue
        rect = pymupdf.Rect(bbox) & page.rect
        if rect.get_area() / area >= 0.55:
            return True
    return len(images) >= 1 and native_letters < 12


def _page_background_rgb(page: pymupdf.Page) -> tuple[int, int, int]:
    """Sample page paper color from corners (avoids pure-white OCR plates)."""

    try:
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(0.4, 0.4), alpha=False)
    except (RuntimeError, ValueError):
        return (245, 247, 250)
    points = [
        (2, 2),
        (max(2, pixmap.width - 3), 2),
        (2, max(2, pixmap.height - 3)),
        (max(2, pixmap.width - 3), max(2, pixmap.height - 3)),
        (pixmap.width // 2, 2),
    ]
    samples = [_quantize(_pixel_rgb(pixmap, x, y)) for x, y in points if x < pixmap.width and y < pixmap.height]
    if not samples:
        return (245, 247, 250)
    return Counter(samples).most_common(1)[0][0]


def _local_background_from_pixmap(
    pixmap: pymupdf.Pixmap,
    bbox: tuple[float, float, float, float],
    scale: float,
) -> tuple[int, int, int]:
    """Average light paper near a line so plates match cell/page."""

    x0, y0, x1, y1 = bbox
    ix0 = max(0, int(x0 * scale))
    iy0 = max(0, int(y0 * scale))
    ix1 = min(pixmap.width, max(ix0 + 1, int(x1 * scale)))
    iy1 = min(pixmap.height, max(iy0 + 1, int(y1 * scale)))
    samples: list[tuple[int, int, int]] = []
    mid_y = (iy0 + iy1) // 2
    mid_x = (ix0 + ix1) // 2
    coords: list[tuple[int, int]] = []
    for dx in range(-8, 9, 2):
        coords.append((max(0, ix0 - 5), max(0, min(pixmap.height - 1, mid_y + dx))))
        coords.append((min(pixmap.width - 1, ix1 + 4), max(0, min(pixmap.height - 1, mid_y + dx))))
    for dy in (-5, -3, -1, 1, 3, 5):
        coords.append((max(0, mid_x), max(0, min(pixmap.height - 1, iy0 + dy))))
        coords.append((max(0, mid_x), max(0, min(pixmap.height - 1, iy1 + dy))))
    for y in range(max(0, iy0 - 2), min(pixmap.height, iy1 + 3), 2):
        for x in range(max(0, ix0 - 10), max(0, ix0 - 2), 2):
            coords.append((x, y))
    for x, y in coords:
        pixel = _pixel_rgb(pixmap, x, y)
        luminance = 0.299 * pixel[0] + 0.587 * pixel[1] + 0.114 * pixel[2]
        if luminance >= 215:
            samples.append(pixel)
    if not samples:
        return (245, 247, 250)
    return (
        int(round(sum(pixel[0] for pixel in samples) / len(samples))),
        int(round(sum(pixel[1] for pixel in samples) / len(samples))),
        int(round(sum(pixel[2] for pixel in samples) / len(samples))),
    )


def _ocr_frame_right(
    pixmap: pymupdf.Pixmap,
    y0: float,
    y1: float,
    start_x: float,
    limit_x: float,
    scale: float,
    fill: tuple[int, int, int],
) -> float | None:
    """First cool frame stroke to the right of glyphs (scan starts past text)."""

    if limit_x <= start_x:
        return None
    fr, fg, fb = fill
    # Only meaningful inside near-white cells.
    if fr < 248 or fg < 248 or fb < 248:
        return None
    iy0 = max(0, int(y0 * scale))
    iy1 = min(pixmap.height, max(iy0 + 1, int(y1 * scale)))
    mid_y = (iy0 + iy1) // 2
    x = max(0, int(start_x * scale))
    end = min(pixmap.width - 1, int(limit_x * scale))
    run = 0
    need = max(2, int(round(0.5 * scale)))
    step = max(1, int(round(0.25 * scale)))
    while x <= end:
        hits = 0
        for dy in (-4, -2, 0, 2, 4):
            yy = max(0, min(pixmap.height - 1, mid_y + dy))
            r, g, b = _pixel_rgb(pixmap, x, yy)
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            sat = max(r, g, b) - min(r, g, b)
            if lum < 155 or lum > 235:
                continue
            # Real frame is blue-gray; green Growth halos also have b>r — exclude them.
            if (
                (b - r) >= 6
                and b >= g - 2
                and sat <= 55
                and abs(r - fr) + abs(g - fg) + abs(b - fb) >= 28
            ):
                hits += 1
        if hits >= 2:
            run += 1
            if run >= need:
                return x / scale
        else:
            run = 0
        x += step
    return None


def _bleach_pixmap_rect(
    pixmap: pymupdf.Pixmap,
    bbox: tuple[float, float, float, float],
    scale: float,
    fill: tuple[int, int, int] | None = None,
    *,
    max_x: float | None = None,
) -> None:
    """Fill one PDF-space bbox on a pixmap (editor layout / OCR plates)."""

    x0, y0, x1, y1 = bbox
    if max_x is not None:
        x1 = min(x1, max_x)
    # Left/vertical pad kills glyph halos; right pad stays small for frames.
    pad_l = 2.2 * scale
    pad_r = 0.9 * scale
    pad_y = 1.6 * scale
    ix0 = max(0, int(x0 * scale - pad_l))
    iy0 = max(0, int(y0 * scale - pad_y * 0.55))
    ix1 = min(pixmap.width, int(x1 * scale + pad_r))
    if max_x is not None:
        ix1 = min(ix1, max(ix0 + 1, int(max_x * scale)))
    iy1 = min(pixmap.height, int(y1 * scale + pad_y * 0.55))
    if ix1 <= ix0 or iy1 <= iy0:
        return
    if fill is None:
        fill = _local_background_from_pixmap(pixmap, bbox, scale)
    pixmap.set_rect(pymupdf.IRect(ix0, iy0, ix1, iy1), fill)


def _paper_rgb_from_pixmap(pixmap: pymupdf.Pixmap) -> tuple[int, int, int]:
    """Unquantized corner sample — quantized paper was matching gray glyph halos."""

    points = [
        (2, 2),
        (max(2, pixmap.width - 3), 2),
        (2, max(2, pixmap.height - 3)),
        (max(2, pixmap.width - 3), max(2, pixmap.height - 3)),
        (pixmap.width // 2, 2),
    ]
    samples = [
        _pixel_rgb(pixmap, x, y)
        for x, y in points
        if x < pixmap.width and y < pixmap.height
    ]
    if not samples:
        return (244, 247, 249)
    return (
        int(round(sum(p[0] for p in samples) / len(samples))),
        int(round(sum(p[1] for p in samples) / len(samples))),
        int(round(sum(p[2] for p in samples) / len(samples))),
    )


def _restore_frame_and_paper(
    pix: pymupdf.Pixmap,
    original: pymupdf.Pixmap,
    paper: tuple[int, int, int],
    dirty: list[tuple[int, int, int, int]],
) -> None:
    """Put back frame strokes / page paper wiped by white cell bleach pads.

    Dark English ink and neutral gray glyph halos stay bleached. Only cool
    frame lines and true page-paper tint are copied back.
    """

    pr, pg, pb = _paper_rgb_from_pixmap(original)
    _ = paper  # caller still passes page-level paper; pixmap sample is sharper
    for ix0, iy0, ix1, iy1 in dirty:
        ix0 = max(0, ix0)
        iy0 = max(0, iy0)
        ix1 = min(pix.width, ix1)
        iy1 = min(pix.height, iy1)
        for y in range(iy0, iy1):
            for x in range(ix0, ix1):
                cur = _pixel_rgb(pix, x, y)
                if cur[0] < 250 or cur[1] < 250 or cur[2] < 250:
                    continue
                old = _pixel_rgb(original, x, y)
                if old[0] >= 250 and old[1] >= 250 and old[2] >= 250:
                    continue
                olum = 0.299 * old[0] + 0.587 * old[1] + 0.114 * old[2]
                # Intentionally bleached glyph ink — leave white.
                if olum < 155:
                    continue
                r, g, b = old
                sat = max(r, g, b) - min(r, g, b)
                # Neutral gray anti-alias of English glyphs — never restore.
                if sat <= 14 and abs(b - r) <= 4:
                    continue
                # Green ink / halos (Growth line) — must stay bleached.
                if g > b + 6 and g > r + 6:
                    continue
                # Frame: cool blue-gray stroke (blue >= green), not green text.
                is_frame = (
                    165.0 <= olum <= 230.0
                    and (b - r) >= 6
                    and b >= g - 2
                    and sat <= 55
                )
                # True page paper only (cool tint close to sampled paper).
                is_paper = (
                    abs(r - pr) + abs(g - pg) + abs(b - pb) <= 22
                    and (b - r) >= 2
                    and b >= g - 2
                )
                if is_frame or is_paper:
                    pix.set_pixel(x, y, old)


def _wipe_residual_ink(
    pixmap: pymupdf.Pixmap,
    bbox: tuple[float, float, float, float],
    scale: float,
    fill: tuple[int, int, int],
    *,
    max_x: float | None = None,
) -> None:
    """Force-fill leftover colored/dark pixels after solid bleach (e.g. green +18%)."""

    x0, y0, x1, y1 = bbox
    if max_x is not None:
        x1 = min(x1, max_x)
    pad_l = 2.0 * scale
    pad_r = 0.8 * scale
    pad_y = 1.4 * scale
    ix0 = max(0, int(x0 * scale - pad_l))
    iy0 = max(0, int(y0 * scale - pad_y * 0.5))
    ix1 = min(pixmap.width, int(x1 * scale + pad_r))
    if max_x is not None:
        ix1 = min(ix1, max(ix0 + 1, int(max_x * scale)))
    iy1 = min(pixmap.height, int(y1 * scale + pad_y * 0.5))
    fr, fg, fb = fill
    fill_lum = 0.299 * fr + 0.587 * fg + 0.114 * fb
    for y in range(iy0, iy1):
        for x in range(ix0, ix1):
            r, g, b = _pixel_rgb(pixmap, x, y)
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            sat = max(r, g, b) - min(r, g, b)
            # Keep cool frame-like pixels for the later restore pass.
            if lum >= 165 and (b - r) >= 6 and b >= g - 2 and sat <= 55:
                continue
            if lum <= fill_lum - 10 or sat >= 18 or g > r + 12:
                pixmap.set_pixel(x, y, (fr, fg, fb))


def _bleach_dirty_irect(
    bbox: tuple[float, float, float, float],
    scale: float,
    max_x: float | None,
) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = bbox
    if max_x is not None:
        x1 = min(x1, max_x)
    pad_l = 2.2 * scale
    pad_r = 0.9 * scale
    pad_y = 1.6 * scale
    return (
        int(x0 * scale - pad_l),
        int(y0 * scale - pad_y * 0.55),
        int(x1 * scale + pad_r) if max_x is None else int(min(x1, max_x) * scale),
        int(y1 * scale + pad_y * 0.55),
    )


def _bleach_ocr_bitmaps(
    page: pymupdf.Page,
    ocr_jobs: list[tuple[TextBlock, str]],
    fonts: _FontAssets | None = None,
) -> None:
    """Rasterize the page, cover OCR lines with local paper color, replace the image.

    Vector overlays sit under full-page XObject images, so stamps looked like a
    no-op and English doubled under the new text layer.
    """

    if not ocr_jobs:
        return
    # 3x keeps the rebuilt page sharper than 2x (less "мыло").
    scale = _capped_scale(page, 3.0)
    mat = pymupdf.Matrix(scale, scale)
    paper = _page_background_rgb(page)
    try:
        pix = page.get_pixmap(matrix=mat, alpha=False)
    except Exception:
        logger.warning("OCR bleach: не удалось снять pixmap", exc_info=True)
        bg = (paper[0] / 255.0, paper[1] / 255.0, paper[2] / 255.0)
        for block, _text in ocr_jobs:
            _paint_background(page, replace(block, cover_source=True, background=bg))
        return

    original = pymupdf.Pixmap(pix)
    dirty: list[tuple[int, int, int, int]] = []

    for block, text in ocr_jobs:
        glyph = block.paint_bbox or block.bbox
        x0, y0, x1, y1 = block.bbox
        gx0, gy0, gx1, gy1 = glyph
        size = block.font_size if block.font_size > 0 else 11.0
        if fonts is not None:
            face = fonts.bold if block.bold else fonts.regular
            needed = face.text_length(text, size) + 4.0
        else:
            needed = max(x1 - x0, len(text) * size * 0.55)
        left = min(x0, gx0)
        top = min(y0, gy0)
        bottom = max(y1, gy1)
        en_right = max(x1, gx1)
        # Draw box may grow for longer Cyrillic; bleach stays on English glyphs only
        # so white plates do not punch through the sales-report frame.
        draw_right = min(page.rect.x1 - 8.0, max(en_right, x0 + needed))
        bleach = (left, top, en_right, bottom)
        local = _local_background_from_pixmap(pix, bleach, scale)
        # Scan from mid-line (still inside the cell even if OCR box overshoots).
        scan_from = left + max(24.0, (en_right - left) * 0.45)
        frame_x = _ocr_frame_right(
            original, top, bottom, scan_from, page.rect.x1 - 8.0, scale, local
        )
        max_x = (frame_x - 2.5) if frame_x is not None else None
        if max_x is not None:
            bleach = (left, top, min(en_right, max_x), bottom)
            draw_right = min(draw_right, max_x)
        draw = (left, top, draw_right, bottom)
        block.bbox = draw
        block.paint_bbox = draw
        # Bitmap plate is enough — no extra gray vector rect.
        block.background = None
        dirty.append(_bleach_dirty_irect(bleach, scale, max_x))
        _bleach_pixmap_rect(pix, bleach, scale, fill=local, max_x=max_x)
        # Second pass: kill leftover green/black anti-alias inside the plate.
        _wipe_residual_ink(pix, bleach, scale, local, max_x=max_x)

    # Safety net: put frame + outer paper back if any white pad still spilled.
    _restore_frame_and_paper(pix, original, paper, dirty)

    page_rect = page.rect
    page.add_redact_annot(
        page_rect,
        text=None,
        fill=(paper[0] / 255.0, paper[1] / 255.0, paper[2] / 255.0),
        cross_out=False,
    )
    image_mode = int(
        getattr(
            pymupdf,
            "PDF_REDACT_IMAGE_REMOVE",
            getattr(pymupdf, "PDF_REDACT_IMAGE_PIXELS", 2),
        )
    )
    kwargs = {
        "images": image_mode,
        "graphics": int(getattr(pymupdf, "PDF_REDACT_LINE_ART_NONE", 0)),
        "text": int(getattr(pymupdf, "PDF_REDACT_TEXT_REMOVE", 0)),
    }
    try:
        page.apply_redactions(**kwargs)
    except TypeError:
        page.apply_redactions(images=kwargs["images"])
    page.insert_image(page_rect, pixmap=pix, overlay=True)


def _ascender(font: pymupdf.Font) -> float:
    value = float(font.ascender)
    return value if value > 0.1 else 0.8


def _descender(font: pymupdf.Font) -> float:
    value = float(font.descender)
    return value if value < -0.05 else -0.2


def _line_step(font: pymupdf.Font, fontsize: float) -> float:
    natural = (_ascender(font) - _descender(font)) * fontsize
    return max(natural, fontsize * 1.15)


def _block_height(font: pymupdf.Font, fontsize: float, line_count: int) -> float:
    if line_count <= 0:
        return 0.0
    glyph = (_ascender(font) - _descender(font)) * fontsize
    return glyph + (line_count - 1) * _line_step(font, fontsize)


def _resolve_draw_layout(
    text: str,
    font: pymupdf.Font,
    max_width: float,
    max_height: float,
    max_size: float,
    min_size: float,
    *,
    prefer_single: bool,
    exact_size: bool,
) -> tuple[float, list[str]]:
    """Pick a size/lines that fit the bbox. Prefer source size only when it fits."""

    def fits(size: float, lines: list[str]) -> bool:
        if any(line and font.text_length(line, size) > max_width + 0.5 for line in lines):
            return False
        return _block_height(font, size, max(1, len(lines))) <= max_height + 0.4

    if prefer_single:
        compact = " ".join(text.replace("\n", " ").split()) or text
        if exact_size and fits(max_size, [compact]):
            return max_size, [compact]
        return _fit_single_line(text, font, max_width, max_height, max_size, min_size)

    if exact_size:
        lines = _layout_lines(text, font, max_size, max_width)
        if fits(max_size, lines):
            return max_size, lines

    size, lines = _fit_text(text, font, max_width, max_height, max_size, min_size)
    if fits(size, lines):
        return size, lines
    # Multi-line still overflows a short cell — keep the whole string on one line.
    return _fit_single_line(text, font, max_width, max_height, max_size, min_size)


def _fit_text(
    text: str,
    font: pymupdf.Font,
    max_width: float,
    max_height: float,
    max_size: float,
    min_size: float,
) -> tuple[float, list[str]]:
    max_size = max(max_size, min_size)

    def lines_at(size: float) -> list[str] | None:
        lines = _layout_lines(text, font, size, max_width)
        while len(lines) > 1 and lines[-1] == "":
            lines.pop()
        if any(line and font.text_length(line, size) > max_width + 0.5 for line in lines):
            return None
        if _block_height(font, size, len(lines)) <= max_height + 0.4:
            return lines
        return None

    fitted = lines_at(max_size)
    if fitted is not None:
        return max_size, fitted

    best_size = min_size
    best_lines = _layout_lines(text, font, min_size, max_width)
    low, high = min_size, max_size
    for _ in range(14):
        mid = (low + high) / 2
        fitted = lines_at(mid)
        if fitted is not None:
            best_size = mid
            best_lines = fitted
            low = mid
        else:
            high = mid
    return best_size, best_lines


def _fit_single_line(
    text: str,
    font: pymupdf.Font,
    max_width: float,
    max_height: float,
    max_size: float,
    min_size: float,
) -> tuple[float, list[str]]:
    """Shrink until the whole string fits one line — never split digits like «10»."""

    max_size = max(max_size, min_size)
    compact = " ".join(text.replace("\n", " ").split()) or text

    def fits(size: float) -> bool:
        if font.text_length(compact, size) > max_width + 0.5:
            return False
        return _block_height(font, size, 1) <= max_height + 0.4

    if fits(max_size):
        return max_size, [compact]
    best = min_size
    low, high = min_size, max_size
    for _ in range(14):
        mid = (low + high) / 2
        if fits(mid):
            best = mid
            low = mid
        else:
            high = mid
    return best, [compact]


def _layout_lines(text: str, font: pymupdf.Font, fontsize: float, max_width: float) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        lines.extend(_wrap_paragraph(paragraph.strip(), font, fontsize, max_width))
    return lines or [""]


def _wrap_paragraph(
    text: str,
    font: pymupdf.Font,
    fontsize: float,
    max_width: float,
) -> list[str]:
    if not text:
        return [""]
    if _is_atomic_token(text):
        return [text]
    words = [part for part in re.split(r"[ \t]+", text) if part]
    if not words:
        return [""]
    lines: list[str] = []
    current: list[str] = []

    def length(parts: list[str]) -> float:
        return font.text_length(" ".join(parts), fontsize)

    for word in words:
        if max_width > 0 and font.text_length(word, fontsize) > max_width:
            if current:
                lines.append(" ".join(current))
                current = []
            lines.extend(_split_long_token(word, font, fontsize, max_width))
            continue
        trial = [*current, word]
        if current and max_width > 0 and length(trial) > max_width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current = trial
    if current:
        lines.append(" ".join(current))
    if len(lines) >= 2:
        last = lines[-1].split()
        previous = lines[-2].split()
        if len(last) == 1 and len(previous) >= 2:
            moved = previous[-1]
            merged = f"{moved} {lines[-1]}"
            if max_width <= 0 or font.text_length(merged, fontsize) <= max_width:
                lines[-2] = " ".join(previous[:-1])
                lines[-1] = merged
    return lines or [""]


def _split_long_token(
    token: str,
    font: pymupdf.Font,
    fontsize: float,
    max_width: float,
) -> list[str]:
    if max_width <= 0:
        return [token]
    if _is_atomic_token(token):
        return [token]
    parts: list[str] = []
    current = ""
    for char in token:
        trial = current + char
        if current and font.text_length(trial, fontsize) > max_width:
            parts.append(current)
            current = char
        else:
            current = trial
    if current:
        parts.append(current)
    return parts or [token]
