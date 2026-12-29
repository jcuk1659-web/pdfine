"""Checks that translation guards keep source facts."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.pdf_engine import (  # noqa: E402
    _already_in_target,
    _leftover_english,
    _prepare_translated_text,
    _unreadable_source,
)


def _check(name: str, condition: bool) -> None:
    if not condition:
        raise SystemExit(f"FAIL {name}")
    print(f"OK {name}")


def main() -> None:
    russian = "Дата формирования   08.09.2026"
    _check("russian stays russian", _already_in_target(russian, "ru"))
    _check(
        "changed date rejected",
        _prepare_translated_text(russian, "Дата формирования   08.12.2026", "ru") == russian,
    )

    contract = "3.3. Заказчик выплачивает предоплату в размере 50% от суммы."
    _check(
        "changed percent rejected",
        _prepare_translated_text(
            contract,
            "3.3. Заказчик выплачивает предоплату в размере 20% от суммы.",
            "ru",
        )
        == contract,
    )

    blank = "Студента ________________________________"
    _check(
        "filled blank rejected",
        _prepare_translated_text(blank, "Студента Иванов Иван", "ru") == blank,
    )

    english = "The plant was founded in the beginning of the 19th century."
    ordinal = "Завод основан в начале XIX века."
    _check(
        "ordinal century kept",
        "XIX" in _prepare_translated_text(english, ordinal, "ru"),
    )

    dated = "Order date: 12 March 2024"
    _check(
        "changed year rejected",
        _prepare_translated_text(dated, "Дата заказа: 12 марта 2025", "ru") == dated,
    )
    _check(
        "kept date accepted",
        "2024" in _prepare_translated_text(dated, "Дата заказа: 12 марта 2024", "ru"),
    )

    partial = (
        "Это изделие свободного кроя, featuring panels of Inlay Knitting "
        "down each shoulder and down the centre front."
    )
    _check("leftover english detected", _leftover_english(english, partial, "ru"))
    _check("garbage skipped", _unreadable_source("XXXXXXXXXX" + "\x01\x02" + "abc"))
    _check("ukrainian not treated as russian", not _already_in_target("Це договір про оплату", "ru"))
    print("all guards passed")


if __name__ == "__main__":
    main()
