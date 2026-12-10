from datetime import date, timedelta

from app.analytics.charts import render_chart_svg
from app.analytics.indicators import compute_indicators


def make_bars(days: int = 120) -> list[dict]:
    start = date(2025, 1, 1)
    rows = []
    for index in range(days):
        close = 100.0 + index * 0.4
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": close - 0.3,
                "high": close + 1.2,
                "low": close - 1.1,
                "close": close,
                "volume": 1_000_000 + index * 1000,
            }
        )
    return rows


def test_chart_returns_valid_svg():
    bars = make_bars()
    indicators = compute_indicators(bars)

    svg = render_chart_svg("AAPL", bars, indicators)

    assert svg.startswith(b"<svg")
    assert b"</svg>" in svg
    assert b"AAPL" in svg
    assert len(svg) > 5_000
