from datetime import date, timedelta

from app.analytics.indicators import compute_indicators


def bars_from_closes(closes: list[float]) -> list[dict]:
    start = date(2025, 1, 1)
    return [
        {
            "date": start + timedelta(days=index),
            "open": close - 0.5,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "volume": 1_000_000 + index,
        }
        for index, close in enumerate(closes)
    ]


def test_sma_known_series():
    bars = bars_from_closes([float(value) for value in range(1, 31)])

    indicators = compute_indicators(bars)

    assert indicators["sma20"] == 20.5
    assert indicators["sma50"] is None
    assert indicators["ema20"] is not None
    assert indicators["rsi14"] is not None
    assert 0 <= indicators["rsi14"] <= 100
    assert indicators["trend"] == "unknown"


def test_short_series_returns_none():
    indicators = compute_indicators(bars_from_closes([1.0, 2.0, 3.0]))

    assert indicators["sma20"] is None
    assert indicators["ema20"] is None
    assert indicators["rsi14"] is None
    assert indicators["macd"] is None
    assert indicators["day_change_pct"] is not None


def test_empty_series():
    indicators = compute_indicators([])

    assert indicators["sma20"] is None
    assert indicators["trend"] == "unknown"
    assert indicators["high_52w"] is None


def test_trend_up_on_increasing_series():
    bars = bars_from_closes([100.0 + index for index in range(260)])

    indicators = compute_indicators(bars)

    assert indicators["trend"] == "up"
    assert indicators["sma200"] is not None
    assert indicators["high_52w"] == 359.0
