"""Canonical market symbol validation shared by data and product layers.

Yahoo accepts indices (``^GSPC``) and FX pairs (``EURUSD=X``) as well as plain
tickers. The watchlist can store any of those, so the mission universe must
accept the same alphabet instead of defining a stricter one.
"""

from __future__ import annotations

import re

SYMBOL_RE = re.compile(r"^[A-Z0-9.\-^=]{1,15}$")


def normalize_symbol(value: object) -> str:
    """Return the canonical symbol or raise ``ValueError``."""
    if not isinstance(value, str):
        raise ValueError("Invalid symbol")
    symbol = value.strip().upper()
    if not SYMBOL_RE.fullmatch(symbol):
        raise ValueError("Invalid symbol")
    return symbol


def is_valid_symbol(value: object) -> bool:
    """Return ``True`` when ``value`` is a canonicalizable symbol."""
    try:
        normalize_symbol(value)
    except ValueError:
        return False
    return True
