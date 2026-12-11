"""Candlestick chart rendered as inline SVG (no native dependencies)."""

from __future__ import annotations

from html import escape

from app.analytics.indicators import _ema_series

WIDTH = 1200
HEIGHT = 700
LEFT = 70
RIGHT = 20
PRICE_TOP = 70
PRICE_BOTTOM = 470
VOLUME_TOP = 510
VOLUME_BOTTOM = 660


def _polyline(values: list[float | None], x_at, y_at) -> str:
    points = [
        f"{x_at(index):.1f},{y_at(value):.1f}"
        for index, value in enumerate(values)
        if value is not None
    ]
    return " ".join(points)


def render_chart_svg(symbol: str, bars: list[dict], indicators: dict) -> bytes:
    """Render a dark candlestick chart with EMA20/50 and volume as SVG bytes."""
    ordered = sorted(bars, key=lambda row: row["date"])
    if not ordered:
        raise ValueError("No bars to render")

    closes = [float(row["close"]) for row in ordered]
    volumes = [float(row.get("volume") or 0) for row in ordered]
    highs = [float(row["high"]) for row in ordered]
    lows = [float(row["low"]) for row in ordered]

    ema20 = _ema_series(closes, 20)
    ema50 = _ema_series(closes, 50)

    min_price = min(lows)
    max_price = max(highs)
    span = (max_price - min_price) or 1.0
    max_volume = max(volumes) or 1.0

    count = len(ordered)
    plot_width = WIDTH - LEFT - RIGHT
    step = plot_width / max(count, 1)

    def x_at(index: int) -> float:
        return LEFT + (index + 0.5) * step

    def price_y(value: float) -> float:
        return PRICE_BOTTOM - (value - min_price) / span * (
            PRICE_BOTTOM - PRICE_TOP
        )

    def volume_y(value: float) -> float:
        return VOLUME_BOTTOM - value / max_volume * (
            VOLUME_BOTTOM - VOLUME_TOP
        )

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
        f'height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#0a0a0b"/>',
    ]

    for index in range(5):
        value = min_price + span * index / 4
        y = price_y(value)
        parts.append(
            f'<line x1="{LEFT}" y1="{y:.1f}" x2="{WIDTH - RIGHT}" '
            f'y2="{y:.1f}" stroke="#26262c" stroke-width="0.7"/>'
        )
        parts.append(
            f'<text x="{LEFT - 8}" y="{y + 3:.1f}" fill="#a1a1aa" '
            f'font-size="10" text-anchor="end">{value:.2f}</text>'
        )

    body_width = max(1.2, plot_width / max(count, 1) * 0.62)
    for index, bar in enumerate(ordered):
        open_price = float(bar["open"])
        close_price = float(bar["close"])
        high = float(bar["high"])
        low = float(bar["low"])
        color = "#22c55e" if close_price >= open_price else "#ef4444"
        x = x_at(index)
        parts.append(
            f'<line x1="{x:.1f}" y1="{price_y(high):.1f}" x2="{x:.1f}" '
            f'y2="{price_y(low):.1f}" stroke="{color}" stroke-width="0.9"/>'
        )
        body_top = price_y(max(open_price, close_price))
        body_bottom = price_y(min(open_price, close_price))
        height = max(1.0, body_bottom - body_top)
        parts.append(
            f'<rect x="{x - body_width / 2:.1f}" y="{body_top:.1f}" '
            f'width="{body_width:.1f}" height="{height:.1f}" fill="{color}"/>'
        )
        volume_height = VOLUME_BOTTOM - volume_y(volumes[index])
        parts.append(
            f'<rect x="{x - body_width / 2:.1f}" y="{volume_y(volumes[index]):.1f}" '
            f'width="{body_width:.1f}" height="{volume_height:.1f}" '
            f'fill="{color}" fill-opacity="0.45"/>'
        )

    parts.append(
        f'<polyline points="{_polyline(ema20, x_at, price_y)}" fill="none" '
        f'stroke="#38bdf8" stroke-width="1.4"/>'
    )
    parts.append(
        f'<polyline points="{_polyline(ema50, x_at, price_y)}" fill="none" '
        f'stroke="#7c3aed" stroke-width="1.4"/>'
    )

    tick_count = min(8, count)
    stride = max(1, count // max(tick_count, 1))
    for index in range(0, count, stride):
        parts.append(
            f'<text x="{x_at(index):.1f}" y="{VOLUME_BOTTOM + 22}" '
            f'fill="#a1a1aa" font-size="9" text-anchor="middle">'
            f"{ordered[index]['date']}</text>"
        )

    trend = indicators.get("trend", "—")
    rsi = indicators.get("rsi14")
    rsi_text = "—" if rsi is None else f"{rsi:.1f}"
    parts.append(
        f'<text x="{LEFT}" y="28" fill="#e5e5e7" font-size="16" '
        f'font-weight="600">{escape(symbol)} · diario · '
        f"{ordered[-1]['date']}</text>"
    )
    parts.append(
        f'<text x="{LEFT}" y="47" fill="#a1a1aa" font-size="11">'
        f"tendencia {escape(str(trend))} · RSI {rsi_text} · "
        f"cierre {closes[-1]:.2f}</text>"
    )
    parts.append(
        f'<text x="{WIDTH - RIGHT}" y="28" fill="#38bdf8" font-size="10" '
        f'text-anchor="end">EMA20</text>'
    )
    parts.append(
        f'<text x="{WIDTH - RIGHT}" y="44" fill="#7c3aed" font-size="10" '
        f'text-anchor="end">EMA50</text>'
    )
    parts.append("</svg>")
    return "".join(parts).encode("utf-8")
