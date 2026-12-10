"""Technical indicators computed from daily bars (pure Python)."""

from __future__ import annotations


def _sma(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    window = values[-period:]
    return sum(window) / period


def _ema_series(values: list[float], period: int) -> list[float | None]:
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    seed = sum(values[:period]) / period
    out: list[float | None] = [None] * (period - 1) + [seed]
    previous = seed
    for value in values[period:]:
        previous = value * k + previous * (1 - k)
        out.append(previous)
    return out


def _last(values: list[float | None]) -> float | None:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) < period + 1:
        return None
    deltas = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(delta, 0.0) for delta in deltas]
    losses = [max(-delta, 0.0) for delta in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for index in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[index]) / period
        avg_loss = (avg_loss * (period - 1) + losses[index]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def atr(bars: list[dict], period: int = 14) -> float | None:
    if len(bars) < period + 1:
        return None
    true_ranges: list[float] = []
    for index in range(1, len(bars)):
        high = bars[index]["high"]
        low = bars[index]["low"]
        prev_close = bars[index - 1]["close"]
        true_ranges.append(
            max(high - low, abs(high - prev_close), abs(low - prev_close))
        )

    value = sum(true_ranges[:period]) / period
    for tr in true_ranges[period:]:
        value = (value * (period - 1) + tr) / period
    return value


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def compute_indicators(bars: list[dict]) -> dict:
    """Return a dict of indicators; missing data yields None, never NaN."""
    if not bars:
        return {
            "sma20": None,
            "sma50": None,
            "sma200": None,
            "ema20": None,
            "ema50": None,
            "rsi14": None,
            "macd": None,
            "macd_signal": None,
            "macd_hist": None,
            "atr14": None,
            "avg_volume20": None,
            "high_52w": None,
            "low_52w": None,
            "day_change_pct": None,
            "trend": "unknown",
        }

    ordered = sorted(bars, key=lambda row: row["date"])
    closes = [float(row["close"]) for row in ordered]
    volumes = [float(row.get("volume") or 0) for row in ordered]

    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    sma200 = _sma(closes, 200)

    ema20 = _last(_ema_series(closes, 20))
    ema50 = _last(_ema_series(closes, 50))

    ema12 = _ema_series(closes, 12)
    ema26 = _ema_series(closes, 26)
    macd_series = [
        fast - slow
        for fast, slow in zip(ema12, ema26, strict=False)
        if fast is not None and slow is not None
    ]
    macd_value = macd_series[-1] if macd_series else None
    signal_series = _ema_series(macd_series, 9)
    signal_value = _last(signal_series)
    hist_value = (
        macd_value - signal_value
        if macd_value is not None and signal_value is not None
        else None
    )

    day_change = None
    if len(closes) >= 2 and closes[-2] != 0:
        day_change = (closes[-1] / closes[-2] - 1) * 100

    window = closes[-252:]
    avg_volume = _sma(volumes, 20)

    if sma50 is not None and sma200 is not None:
        if closes[-1] > sma50 > sma200:
            trend = "up"
        elif closes[-1] < sma50 < sma200:
            trend = "down"
        else:
            trend = "flat"
    else:
        trend = "unknown"

    return {
        "sma20": _round(sma20),
        "sma50": _round(sma50),
        "sma200": _round(sma200),
        "ema20": _round(ema20),
        "ema50": _round(ema50),
        "rsi14": _round(rsi(closes)),
        "macd": _round(macd_value),
        "macd_signal": _round(signal_value),
        "macd_hist": _round(hist_value),
        "atr14": _round(atr(ordered)),
        "avg_volume20": _round(avg_volume, 0),
        "high_52w": _round(max(window)),
        "low_52w": _round(min(window)),
        "day_change_pct": _round(day_change),
        "trend": trend,
    }
