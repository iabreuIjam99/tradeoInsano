"""Event-driven backtest engine.

Decisions are made on bar ``t`` using only ``bars[:t+1]`` (no lookahead) and
orders fill at the open of ``bars[t+1]``. Commission, half-spread and slippage
are charged on every fill, and cash/position constraints are enforced so the
simulation never goes short cash or shares.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date
from typing import Protocol

_EPSILON = 1e-9
_RELATIVE_TOLERANCE = 1e-12
_COST_FIELDS = ("commission_bps", "spread_bps", "slippage_bps")
_PRICE_KEYS = ("open", "close", "high", "low")

# Bumped whenever the engine changes the produced curves/trades. It is part of
# the reproducibility hash so results from different engine generations never
# collide, even when bars, params and config are identical.
ENGINE_VERSION = "2"


@dataclass
class BacktestConfig:
    initial_cash: float = 10_000.0
    commission_bps: float = 1.0
    spread_bps: float = 2.0
    slippage_bps: float = 3.0
    max_position_pct: float = 0.25
    rebalance_threshold_pct: float = 0.01


@dataclass
class Trade:
    date: date
    side: str  # "buy" | "sell"
    shares: float
    price: float
    cost: float


@dataclass
class BacktestResult:
    equity: list[dict[str, object]]
    # ^ {date, equity, cash, shares, close}, starting at bars[0] with cash.
    trades: list[Trade]
    data_hash: str
    strategy: str
    params: dict[str, object]


class Strategy(Protocol):
    name: str
    params: dict[str, object]

    def target_exposure(self, history: list[dict]) -> float: ...


def _clamp_non_negative(value: float, scale: float) -> float:
    """Remove float noise at zero without ever inventing cash or shares.

    The tolerance scales with the magnitude of the numbers involved, so a
    large notional (where float subtraction leaves ~1e-9 of dust) is clamped
    while a real overspend still raises.
    """
    tolerance = max(_EPSILON, abs(scale) * _RELATIVE_TOLERANCE)
    if value >= 0.0:
        return value
    if value >= -tolerance:
        return 0.0
    raise ValueError(
        f"value became negative beyond tolerance: {value} (scale={scale})"
    )


def _finite_float(value: object, label: str) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a finite number") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"{label} must be finite")
    return numeric


def _validate_config(config: BacktestConfig) -> float:
    cash = _finite_float(config.initial_cash, "initial_cash")
    if cash <= 0:
        raise ValueError("initial_cash must be > 0")

    costs: list[float] = []
    for field_name in _COST_FIELDS:
        cost = _finite_float(getattr(config, field_name), field_name)
        if cost < 0:
            raise ValueError(f"{field_name} must be non-negative")
        costs.append(cost)

    max_pct = _finite_float(config.max_position_pct, "max_position_pct")
    if not 0 < max_pct <= 1:
        raise ValueError("max_position_pct must be in (0, 1]")

    rebalance_pct = _finite_float(
        config.rebalance_threshold_pct, "rebalance_threshold_pct"
    )
    if not 0 <= rebalance_pct <= 1.0:
        raise ValueError("rebalance_threshold_pct must be in [0, 1]")

    rate = (costs[0] + costs[1] / 2 + costs[2]) / 10_000
    if not math.isfinite(rate) or rate >= 1:
        raise ValueError("combined cost rate must be finite and < 1")
    return rate


def _validate_bars(bars: list[dict]) -> None:
    if len(bars) < 2:
        raise ValueError("run_backtest requires at least 2 bars")

    previous_date: object | None = None
    for index, bar in enumerate(bars):
        if "date" not in bar:
            raise ValueError(f"bar {index} is missing 'date'")
        for key in ("open", "close"):
            if key not in bar:
                raise ValueError(f"bar {index} is missing '{key}'")

        for key in _PRICE_KEYS:
            if key in bar:
                price = _finite_float(bar[key], f"bar {index} {key}")
                if price <= 0:
                    raise ValueError(f"bar {index} {key} must be > 0")
        if "volume" in bar:
            volume = _finite_float(bar["volume"], f"bar {index} volume")
            if volume < 0:
                raise ValueError(f"bar {index} volume must be non-negative")

        current_date = bar["date"]
        if current_date is None:
            raise ValueError(f"bar {index} date must not be None")
        if previous_date is not None:
            try:
                if current_date <= previous_date:
                    raise ValueError("bar dates must be strictly ascending")
            except TypeError as exc:
                raise ValueError("bar dates must be comparable") from exc
        previous_date = current_date


def _validate_inputs(bars: list[dict], config: BacktestConfig) -> float:
    rate = _validate_config(config)
    _validate_bars(bars)
    return rate


def _data_hash(
    symbol: str,
    bars: list[dict],
    strategy_name: str,
    params: dict[str, object],
    config: BacktestConfig,
) -> str:
    params_payload = json.dumps(params, sort_keys=True, default=str)
    lines = [
        f"engine={ENGINE_VERSION}",
        symbol,
        strategy_name,
        params_payload,
        f"{float(config.commission_bps)}|{float(config.spread_bps)}"
        f"|{float(config.slippage_bps)}",
        f"{float(config.initial_cash)}|{float(config.max_position_pct)}"
        f"|{float(config.rebalance_threshold_pct)}",
    ]
    for bar in bars:
        parts = [
            str(bar["date"]),
            f"{float(bar['open']):.6f}",
            f"{float(bar['close']):.6f}",
        ]
        for key in ("high", "low", "volume"):
            if key in bar:
                parts.append(f"{float(bar[key]):.6f}")
        lines.append("|".join(parts))
    digest = hashlib.sha256("\n".join(lines).encode("utf-8"))
    return digest.hexdigest()


def run_backtest(
    symbol: str,
    bars: list[dict],
    strategy: Strategy,
    config: BacktestConfig = BacktestConfig(),
) -> BacktestResult:
    """Run an event-driven backtest over ``bars`` (ascending) for ``symbol``.

    The returned ``equity`` curve starts with a row at ``bars[0]`` holding
    ``initial_cash`` and zero shares, so the return/drawdown base is the
    starting capital rather than the post-fill equity of the first day. Every
    subsequent row is marked at the close of a bar after its fill.
    """
    rate = _validate_inputs(bars, config)

    reset = getattr(strategy, "reset", None)
    if callable(reset):
        reset()

    cash = float(config.initial_cash)
    shares = 0.0
    # Snapshot metadata before the loop so a stateful strategy cannot rewrite
    # the reproducibility hash mid-run.
    strategy_name = str(strategy.name)
    params_snapshot = copy.deepcopy(dict(strategy.params))
    data_hash = _data_hash(
        symbol, bars, strategy_name, params_snapshot, config
    )
    trades: list[Trade] = []
    equity_curve: list[dict[str, object]] = [
        {
            "date": bars[0]["date"],
            "equity": cash,
            "cash": cash,
            "shares": 0.0,
            "close": float(bars[0]["close"]),
        }
    ]
    last_target: float | None = None

    for index in range(len(bars) - 1):
        history = bars[: index + 1]
        try:
            raw_target = float(strategy.target_exposure(history))
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "target_exposure must return a finite number"
            ) from exc
        if not math.isfinite(raw_target):
            raise ValueError("target_exposure must return a finite number")
        target = min(max(raw_target, 0.0), 1.0)

        next_bar = bars[index + 1]
        fill_price = float(next_bar["open"])
        current_close = float(bars[index]["close"])

        equity_now = cash + shares * current_close
        target_value = equity_now * min(target, config.max_position_pct)
        target_shares = target_value / fill_price

        delta = target_shares - shares
        target_changed = (
            last_target is None
            or abs(target - last_target) > _RELATIVE_TOLERANCE
        )
        if target == 0.0 or target_changed:
            should_trade = True
        else:
            drift = abs(delta * fill_price)
            should_trade = (
                drift > equity_now * config.rebalance_threshold_pct
            )

        quantity = 0.0
        side = "buy" if delta > 0 else "sell"
        if should_trade:
            if side == "buy":
                # Include the per-share cost so cash never goes negative.
                affordable = cash / (fill_price * (1.0 + rate))
                quantity = min(abs(delta), max(affordable, 0.0))
            else:
                quantity = min(abs(delta), shares)

        if quantity > _EPSILON:
            notional = quantity * fill_price
            cost = notional * rate
            cash_before = cash
            shares_before = shares
            if side == "buy":
                cash -= notional + cost
                shares += quantity
            else:
                cash += notional - cost
                shares -= quantity
            cash = _clamp_non_negative(
                cash, max(abs(cash_before), notional)
            )
            shares = _clamp_non_negative(
                shares, max(abs(shares_before), quantity)
            )
            trades.append(
                Trade(
                    date=next_bar["date"],
                    side=side,
                    shares=quantity,
                    price=fill_price,
                    cost=cost,
                )
            )
            last_target = target

        next_close = float(next_bar["close"])
        equity_curve.append(
            {
                "date": next_bar["date"],
                "equity": cash + shares * next_close,
                "cash": cash,
                "shares": shares,
                "close": next_close,
            }
        )

    return BacktestResult(
        equity=equity_curve,
        trades=trades,
        data_hash=data_hash,
        strategy=strategy_name,
        params=copy.deepcopy(params_snapshot),
    )
