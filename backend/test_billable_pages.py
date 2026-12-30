"""Checks which PDF pages consume the paid translation balance."""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.pdf_engine import billable_page_indices  # noqa: E402


def _check(name: str, condition: bool) -> None:
    if not condition:
        raise SystemExit(f"FAIL {name}")
    print(f"OK {name}")


def _font_path() -> str:
    for candidate in (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ):
        if candidate.is_file():
            return str(candidate)
    raise SystemExit("FAIL no Cyrillic font for billable-page test")


def _stamp_image(page: pymupdf.Page) -> None:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 80), False)
    pix.set_rect(pix.irect, (40, 40, 40))
    page.insert_image(page.rect, pixmap=pix)


def main() -> None:
    font = _font_path()
    path = ROOT / "backend" / "data" / "tmp" / "billable-pages.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()

    page = doc.new_page()
    page.insert_font(fontname="body", fontfile=font)
    page.insert_text((72, 72), "Договор подряда на выполнение работ", fontname="body", fontsize=12)

    page = doc.new_page()
    page.insert_text((72, 72), "The service agreement starts on Monday.", fontsize=12)

    doc.new_page()

    page = doc.new_page()
    _stamp_image(page)

    page = doc.new_page()
    _stamp_image(page)
    page.insert_font(fontname="body", fontfile=font)
    page.insert_text((72, 72), "Да", fontname="body", fontsize=12)

    page = doc.new_page()
    _stamp_image(page)
    page.insert_font(fontname="body", fontfile=font)
    page.insert_text((72, 72), "Договор подряда на выполнение работ", fontname="body", fontsize=12)

    doc.save(path)
    doc.close()

    billable = billable_page_indices(path, [0, 1, 2, 3, 4, 5], source_lang="auto", target_lang="ru")
    _check("russian page is free", 0 not in billable)
    _check("english page is billable", 1 in billable)
    _check("empty page is free", 2 not in billable)
    _check("image-only page is billable", 3 in billable)
    _check("stamped scan is billable", 4 in billable)
    _check("illustrated russian page stays free", 5 not in billable)
    path.unlink(missing_ok=True)
    print("all billable pages passed")


if __name__ == "__main__":
    main()
