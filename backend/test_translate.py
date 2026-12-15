"""Translate one PDF file.

From the project root, after copying .env.example to .env:

    python backend/test_translate.py document.pdf
    python backend/test_translate.py document.pdf -o document.ru.pdf --target-lang ru
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(
        description="Переводит один PDF по текстовым блокам, сохраняя координаты, картинки и таблицы.",
    )
    parser.add_argument("pdf", type=Path, help="Исходный PDF")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Куда записать перевод. По умолчанию <имя>.<язык>.pdf рядом с исходником.",
    )
    parser.add_argument("--source-lang", default=None, help="Язык оригинала, по умолчанию из .env или auto")
    parser.add_argument("--target-lang", default=None, help="Язык перевода, по умолчанию из .env или ru")
    parser.add_argument("--model", default=None, help="Имя модели на OpenAI-совместимом API")
    parser.add_argument("--base-url", default=None, help="Базовый URL API, например https://api.deepseek.com")
    parser.add_argument("--font", type=Path, default=None, help="TTF/OTF с кириллицей")
    parser.add_argument("-v", "--verbose", action="store_true", help="Подробный лог")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:
        pass

    try:
        from backend.services.pdf_engine import PdfEngineError, translate_pdf
    except ImportError as exc:
        print(
            "Не удалось импортировать движок. Установите зависимости: pip install -r requirements.txt",
            file=sys.stderr,
        )
        print(exc, file=sys.stderr)
        return 1

    source = args.pdf
    target_hint = (args.target_lang or os.getenv("TARGET_LANG") or "ru").strip() or "ru"
    output = args.output or source.with_name(f"{source.stem}.{target_hint}.pdf")

    try:
        result = translate_pdf(
            source,
            output,
            source_lang=args.source_lang,
            target_lang=args.target_lang,
            base_url=args.base_url,
            model=args.model,
            font_path=args.font,
        )
    except PdfEngineError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    print(f"Страниц: {result.pages}")
    print(f"Текстовых блоков: {result.blocks_total}")
    print(f"Переведено: {result.blocks_translated}")
    print(f"Файл: {result.output_path}")
    if result.blocks_total == 0:
        print("Текстовый слой не найден. Скан без OCR этим скриптом не переводится.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
