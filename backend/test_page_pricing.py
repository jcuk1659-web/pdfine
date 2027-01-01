"""Checks exact-page checkout quotes and payment amount matching."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.payments import (  # noqa: E402
    MIN_PAYMENT_RUB,
    PAGE_RATE_RUB,
    PaymentError,
    exact_payment_matches,
    min_checkout_pages,
    quote_pages,
)


def _check(name: str, condition: bool) -> None:
    if not condition:
        raise SystemExit(f"FAIL {name}")
    print(f"OK {name}")


def main() -> None:
    _check("rate", PAGE_RATE_RUB == 2)
    _check("floor", MIN_PAYMENT_RUB == 20)
    _check("min pages", min_checkout_pages() == 10)
    _check("one page raises to floor", quote_pages(1) == (10, 20))
    _check("five pages raise to floor", quote_pages(5) == (10, 20))
    _check("ten pages stay exact", quote_pages(10) == (10, 20))
    _check("twenty six pages stay exact", quote_pages(26) == (26, 52))
    _check("forty six pages stay exact", quote_pages(46) == (46, 92))
    _check("one hundred seventy three pages stay exact", quote_pages(173) == (173, 346))

    try:
        quote_pages(0)
        raise SystemExit("FAIL zero pages accepted")
    except PaymentError:
        print("OK zero pages rejected")

    try:
        quote_pages(5001)
        raise SystemExit("FAIL oversized order accepted")
    except PaymentError:
        print("OK oversized order rejected")

    _check(
        "matching exact payment",
        exact_payment_matches(46, 92.0, "92.00", "RUB"),
    )
    _check(
        "underpaid exact payment rejected",
        not exact_payment_matches(46, 92.0, "20.00", "RUB"),
    )
    _check(
        "floor payment credits billed pages",
        exact_payment_matches(10, 20.0, "20.00", "RUB"),
    )
    _check(
        "previous rate payment still matches stored amount",
        exact_payment_matches(46, 230.0, "230.00", "RUB"),
    )


if __name__ == "__main__":
    main()
