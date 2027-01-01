"""Checks that translation guards keep source facts."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.pdf_engine import (  # noqa: E402
    _already_in_target,
    _incomplete_russian,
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

    years = "The service term is 3 years from signature."
    _check(
        "changed single digit rejected",
        _prepare_translated_text(years, "Срок обслуживания составляет 1 год с подписания.", "ru") == years,
    )
    _check(
        "kept single digit accepted",
        "3" in _prepare_translated_text(years, "Срок обслуживания составляет 3 года с подписания.", "ru"),
    )
    term = "Term 1"
    _check(
        "worded single digit kept",
        "триместр" in _prepare_translated_text(term, "Первый триместр", "ru").lower(),
    )
    mixed = "Согласно договору From the Recipient the payment is due."
    _check("mixed line still translated", not _already_in_target(mixed, "ru"))

    chinese_date = "1995秆 2 月 第一版 1995年 2 月 第 一 次 印 别"
    chinese_ok = "1995 г. февраль первое издание, февраль 1995 г. первый тираж"
    _check(
        "chinese month may become a word",
        "февраль" in _prepare_translated_text(chinese_date, chinese_ok, "ru"),
    )
    _check(
        "chinese year still required",
        _prepare_translated_text(chinese_date, "1996 г. февраль первое издание", "ru") == chinese_date,
    )
    chinese_price = "定价: 50元"
    _check(
        "chinese price still required",
        _prepare_translated_text(chinese_price, "Цена: 20 юаней", "ru") == chinese_price,
    )
    _check(
        "stray cyrillic still incomplete",
        _incomplete_russian(
            "Please review the attached service schedule.",
            "Please review the attached service schedule. я",
            "ru",
        ),
    )
    _check(
        "partial english still incomplete",
        _incomplete_russian(
            "The warranty covers parts and labour.",
            "Гарантия covers parts and labour.",
            "ru",
        ),
    )
    _check(
        "chinese leftover incomplete",
        _incomplete_russian("本合同自签字之日起生效", "本合同自签字之日起生效", "ru"),
    )
    _check(
        "kept latin name stays",
        not _incomplete_russian("Siemens Energy", "Siemens Energy", "ru"),
    )
    _check(
        "short latin label stays",
        not _incomplete_russian("Fig. 2", "Fig. 2", "ru"),
    )
    _check(
        "good russian complete",
        not _incomplete_russian(
            "The warranty covers parts and labour.",
            "Гарантия покрывает детали и работу.",
            "ru",
        ),
    )
    print("all guards passed")


if __name__ == "__main__":
    main()
