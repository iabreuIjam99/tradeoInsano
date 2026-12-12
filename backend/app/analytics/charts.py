"""Candlestick charts as inline SVG and a dependency-free PNG."""

from __future__ import annotations

import binascii
import struct
import zlib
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


# ---------------------------------------------------------------------------
# PNG renderer (pure Python: zlib + struct, no Pillow/matplotlib)
# ---------------------------------------------------------------------------

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_RGBA_BYTES = 4
_BG = (10, 10, 11, 255)
_GRID = (38, 38, 44, 255)
_GREEN = (34, 197, 94, 255)
_RED = (239, 68, 68, 255)
_EMA20 = (56, 189, 248, 255)
_EMA50 = (124, 58, 237, 255)


def _blend(
    color: tuple[int, int, int, int], alpha: float
) -> tuple[int, int, int, int]:
    """Blend ``color`` over the dark background with the given opacity."""
    red, green, blue, _ = color
    return (
        int(red * alpha + _BG[0] * (1 - alpha)),
        int(green * alpha + _BG[1] * (1 - alpha)),
        int(blue * alpha + _BG[2] * (1 - alpha)),
        255,
    )


class _PngCanvas:
    """Minimal RGBA canvas; every primitive is clipped to the surface."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.pixels = bytearray(bytes(_BG) * width * height)

    def _set(
        self, x: int, y: int, color: tuple[int, int, int, int]
    ) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            index = (y * self.width + x) * _RGBA_BYTES
            self.pixels[index : index + _RGBA_BYTES] = bytes(color)

    def fill_rect(
        self,
        left: int,
        top: int,
        right: int,
        bottom: int,
        color: tuple[int, int, int, int],
    ) -> None:
        left = max(0, left)
        top = max(0, top)
        right = min(self.width, right)
        bottom = min(self.height, bottom)
        if right <= left or bottom <= top:
            return
        row = bytes(color) * (right - left)
        span = len(row)
        for y in range(top, bottom):
            start = (y * self.width + left) * _RGBA_BYTES
            self.pixels[start : start + span] = row

    def line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        color: tuple[int, int, int, int],
        thickness: int = 1,
    ) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        step_x = 1 if x0 < x1 else -1
        step_y = 1 if y0 < y1 else -1
        error = dx + dy
        while True:
            if thickness <= 1:
                self._set(x0, y0, color)
            else:
                self.fill_rect(
                    x0, y0, x0 + thickness, y0 + thickness, color
                )
            if x0 == x1 and y0 == y1:
                break
            doubled = 2 * error
            if doubled >= dy:
                error += dy
                x0 += step_x
            if doubled <= dx:
                error += dx
                y0 += step_y


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = binascii.crc32(tag + payload) & 0xFFFFFFFF
    return (
        struct.pack(">I", len(payload))
        + tag
        + payload
        + struct.pack(">I", crc)
    )


def _encode_png(width: int, height: int, pixels: bytearray) -> bytes:
    """Encode an RGBA pixel buffer as PNG with filter 0 per scanline."""
    stride = width * _RGBA_BYTES
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw.extend(pixels[y * stride : (y + 1) * stride])
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        _PNG_MAGIC
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw)))
        + _png_chunk(b"IEND", b"")
    )


def render_chart_png(symbol: str, bars: list[dict], indicators: dict) -> bytes:
    """Render the same dark candlestick chart as RGBA PNG bytes.

    The prompt supplies the symbol, date and indicator values, so the raster
    itself carries no text: just candles, EMA20/50 and volume.
    """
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

    canvas = _PngCanvas(WIDTH, HEIGHT)

    for index in range(5):
        value = min_price + span * index / 4
        y = int(round(price_y(value)))
        canvas.fill_rect(LEFT, y, WIDTH - RIGHT, y + 1, _GRID)

    body_width = max(1.2, plot_width / max(count, 1) * 0.62)
    half_body = max(1, int(round(body_width / 2)))

    for index, bar in enumerate(ordered):
        open_price = float(bar["open"])
        close_price = float(bar["close"])
        high = float(bar["high"])
        low = float(bar["low"])
        color = _GREEN if close_price >= open_price else _RED
        x = int(round(x_at(index)))

        canvas.line(
            x,
            int(round(price_y(high))),
            x,
            int(round(price_y(low))),
            color,
        )

        body_top = int(round(price_y(max(open_price, close_price))))
        body_bottom = int(round(price_y(min(open_price, close_price))))
        if body_bottom <= body_top:
            body_bottom = body_top + 1
        canvas.fill_rect(
            x - half_body,
            body_top,
            x + half_body,
            body_bottom,
            color,
        )

        volume_top = int(round(volume_y(volumes[index])))
        canvas.fill_rect(
            x - half_body,
            volume_top,
            x + half_body,
            VOLUME_BOTTOM,
            _blend(color, 0.45),
        )

    def draw_series(
        values: list[float | None], color: tuple[int, int, int, int]
    ) -> None:
        points = [
            (int(round(x_at(index))), int(round(price_y(value))))
            for index, value in enumerate(values)
            if value is not None
        ]
        for (xa, ya), (xb, yb) in zip(points, points[1:], strict=False):
            canvas.line(xa, ya, xb, yb, color, thickness=2)

    draw_series(ema20, _EMA20)
    draw_series(ema50, _EMA50)

    return _encode_png(WIDTH, HEIGHT, canvas.pixels)
