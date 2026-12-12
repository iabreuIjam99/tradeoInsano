"""Token usage accounting plus LLM cost and analysis settings readers."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.timeutils import local_day_range_utc, today_local
from app.models.thesis import Thesis
from app.services.secrets_store import SecretsStore

_USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")


def _zero_usage() -> dict:
    return {key: 0 for key in _USAGE_KEYS}


def _parse_usage(raw: object) -> dict:
    """Parse a stored usage blob, ignoring malformed and unsafe values."""
    if not isinstance(raw, str) or not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _token_value(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return int(number)


def _as_nonneg_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number) or number < 0:
        return default
    return number


def _as_nonneg_int(
    value: object, default: int, minimum: int, maximum: int
) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return default
    return max(minimum, min(maximum, number))


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def usage_totals(
    db: Session, since: datetime | None = None
) -> dict:
    """Sum stored token usage for theses created since ``since``.

    The default window is the current local calendar day. Malformed JSON,
    booleans, non-finite numbers and negative values are ignored.
    """
    if since is None:
        today = today_local()
        since, _ = local_day_range_utc(today, today)
    totals = _zero_usage()
    rows = (
        db.query(Thesis.usage_json)
        .filter(Thesis.created_at >= _utc_naive(since))
        .all()
    )
    for (raw,) in rows:
        usage = _parse_usage(raw)
        prompt = _token_value(usage.get("prompt_tokens"))
        completion = _token_value(usage.get("completion_tokens"))
        total = _token_value(usage.get("total_tokens"))
        if prompt is not None:
            totals["prompt_tokens"] += prompt
        if completion is not None:
            totals["completion_tokens"] += completion
        # Some providers omit total_tokens or send 0; derive it so the daily
        # limit still sees the consumed tokens.
        if total is None or (total == 0 and (prompt or completion)):
            total = (prompt or 0) + (completion or 0)
        totals["total_tokens"] += total
    return totals


def usage_cost(
    usage: dict,
    price_input_per_1k: float,
    price_output_per_1k: float,
) -> float:
    """Return the optional cost of a usage dict, per 1k prompt/completion.

    Missing or malformed prices and usage are treated as zero; the result is
    always finite, non-negative and rounded to six decimals.
    """
    source = usage if isinstance(usage, dict) else {}
    prompt = _token_value(source.get("prompt_tokens")) or 0
    completion = _token_value(source.get("completion_tokens")) or 0
    price_input = _as_nonneg_float(price_input_per_1k)
    price_output = _as_nonneg_float(price_output_per_1k)
    cost = (prompt / 1000.0) * price_input + (
        completion / 1000.0
    ) * price_output
    if not math.isfinite(cost) or cost < 0:
        return 0.0
    return round(cost, 6)


def get_llm_cost_settings(db: Session) -> dict:
    """Read optional per-1k prices and the daily token limit (0 = off)."""
    store = SecretsStore(db)
    return {
        "price_input_per_1k": _as_nonneg_float(
            store.get("llm.price_input_per_1k"), 0.0
        ),
        "price_output_per_1k": _as_nonneg_float(
            store.get("llm.price_output_per_1k"), 0.0
        ),
        "daily_token_limit": _as_nonneg_int(
            store.get("llm.daily_token_limit"), 0, 0, 1_000_000_000
        ),
    }


def get_analysis_settings(db: Session) -> dict:
    """Read analysis cache/symbol settings with safe defaults and bounds."""
    store = SecretsStore(db)
    return {
        "cache_days": _as_nonneg_int(
            store.get("analysis.cache_days"), 1, 0, 30
        ),
        "symbols_per_cycle": _as_nonneg_int(
            store.get("analysis.symbols_per_cycle"), 5, 1, 50
        ),
    }
