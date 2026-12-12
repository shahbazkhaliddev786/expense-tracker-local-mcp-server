"""Shared helpers for money and dates.

Money is stored as integer cents everywhere (AR3). Convert at the display boundary only.
Using Decimal (not float) avoids drift like 0.1 + 0.2 == 0.30000000000000004.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

_CENTS = Decimal("0.01")
_ISO_DATE = "%Y-%m-%d"


def to_cents(amount: float | int | str | Decimal) -> int:
    """Convert a currency amount to integer cents.

    Accepts numbers or strings (e.g. 45, 45.0, "45.00"). Rounds half-up to the nearest cent.
    """
    value = Decimal(str(amount)).quantize(_CENTS, rounding=ROUND_HALF_UP)
    return int(value * 100)


def from_cents(cents: int) -> str:
    """Format integer cents as a plain decimal string, e.g. 4500 -> '45.00'."""
    return str((Decimal(cents) / 100).quantize(_CENTS, rounding=ROUND_HALF_UP))


def parse_date(value: str | None) -> str:
    """Validate and normalize an ISO date (YYYY-MM-DD); default to today when None.

    Raises ValueError on malformed input.
    """
    if value is None:
        return today_iso()
    # strptime raises ValueError on anything that isn't a real YYYY-MM-DD date.
    return datetime.strptime(value, _ISO_DATE).date().isoformat()


def today_iso() -> str:
    """Today's date as an ISO string (YYYY-MM-DD)."""
    return date.today().isoformat()


def now_iso() -> str:
    """Current UTC timestamp as an ISO datetime string."""
    return datetime.now(timezone.utc).isoformat()
