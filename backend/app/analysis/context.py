"""Build a compact, secret-free market context snapshot."""

from __future__ import annotations

from datetime import UTC, datetime, time

from sqlalchemy.orm import Session

from app.analytics.indicators import compute_indicators
from app.data.market import freshness
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem

_INDICATOR_BARS = 504


class ContextError(Exception):
    """Raised when a symbol has no usable market data."""


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _bar_payload(row: Bar) -> dict:
    return {
        "date": row.date.isoformat(),
        "close": float(row.close),
        "volume": int(row.volume or 0),
    }


def build_context(
    db: Session,
    symbol: str,
    bar_limit: int = 90,
    news_limit: int = 8,
) -> dict:
    """Return recent bars/indicators/news for ``symbol`` without secrets."""
    normalized = symbol.strip().upper()
    instrument = db.get(Instrument, normalized)

    output_limit = max(0, int(bar_limit))
    query_limit = max(output_limit, _INDICATOR_BARS)
    rows = (
        db.query(Bar)
        .filter(Bar.symbol == normalized)
        .order_by(Bar.date.desc())
        .limit(query_limit)
        .all()
    )
    ordered_rows = list(reversed(rows))
    all_bars = [_bar_payload(row) for row in ordered_rows]
    if instrument is None or not all_bars:
        raise ContextError(f"No market data for {normalized}")

    indicator_bars = [
        {
            "date": row.date,
            "open": float(row.open if row.open is not None else row.close),
            "high": float(row.high if row.high is not None else row.close),
            "low": float(row.low if row.low is not None else row.close),
            "close": float(row.close),
            "volume": int(row.volume or 0),
        }
        for row in ordered_rows[-_INDICATOR_BARS:]
    ]
    context_bars = all_bars[-output_limit:] if output_limit else []
    indicators = compute_indicators(indicator_bars)

    # Point-in-time guard: never show headlines published after the last bar.
    as_of_date = ordered_rows[-1].date
    as_of_cutoff = datetime.combine(as_of_date, time.max)
    news_rows = (
        db.query(NewsItem)
        .filter(
            NewsItem.symbol == normalized,
            NewsItem.published_at.isnot(None),
            NewsItem.published_at <= as_of_cutoff,
        )
        .order_by(NewsItem.published_at.desc())
        .limit(max(0, int(news_limit)))
        .all()
    )
    news = [
        {
            "title": row.title,
            "publisher": row.publisher,
            "published_at": _iso(row.published_at),
        }
        for row in news_rows
    ]

    return {
        "symbol": normalized,
        "name": instrument.name,
        "sector": instrument.sector,
        "as_of": all_bars[-1]["date"],
        "stale": freshness(as_of_date),
        "reference_close": all_bars[-1]["close"],
        "atr14": indicators.get("atr14"),
        "bars": context_bars,
        "indicators": indicators,
        "news": news,
    }
