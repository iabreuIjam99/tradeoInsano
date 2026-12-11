"""Event-driven backtest engine.

Decisions are made on bar ``t`` using only ``bars[:t+1]`` (no lookahead) and
orders fill at the open of ``bars[t+1]``. Commission, half-spread and slippage
are charged on every fill, and cash/position constraints are enforced so the
simulation never goes short cash or shares.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date
from typing import Protocol

_EPSILON = 1e-9


@dataclass
class BacktestConfig:
    initial_cash: float = 10_000.0
    commission_bps: float = 1.0
    spread_bps: float = 2.0
    slippage_bps: float = 3.0
    max_position_pct: float = 0.25


@dataclass
class Trade:
    date: date
    side: str  # "buy" | "sell"
    shares: float
    price: float
    cost: float


@dataclass
class BacktestResult:
    equity: list[dict[str, object]]  # {date, equity, cash, shares, close}
    trades: list[Trade]
    data_hash: str
    strategy: str
    params: dict[str, object]


class Strategy(Protocol):
    name: str
    params: dict[str, object]

    def target_exposure(self, history: list[dict]) -> float: ...


def _validate_inputs(bars: list[dict], config: BacktestConfig) -> None:
    if len(bars) < 2:
        raise ValueError("run_backtest requires at least 2 bars")
    if config.initial_cash < 0:
        raise ValueError("initial_cash must be non-negative")
    for field_name in ("commission_bps", "spread_bps", "slippage_bps"):
        if getattr(config, field_name) < 0:
            raise ValueError(f"{field_name} must be non-negative")
    if config.max_position_pct < 0:
        raise ValueError("max_position_pct must be non-negative")
    required = ("date", "open", "close")
    for index, bar in enumerate(bars):
        missing = [key for key in required if key not in bar]
        if missing:
            raise ValueError(f"bar {index} is missing keys: {', '.join(missing)}")
        if float(bar["open"]) <= 0 or float(bar["close"]) <= 0:
            raise ValueError(f"bar {index} has a non-positive price")


def _data_hash(
    symbol: str, bars: list[dict], strategy: Strategy, config: BacktestConfig
) -> str:
    params = json.dumps(dict(strategy.params), sort_keys=True, default=str)
    lines = [
        symbol,
        strategy.name,
        params,
        f"{config.commission_bps}|{config.spread_bps}|{config.slippage_bps}",
        f"{config.initial_cash}|{config.max_position_pct}",
    ]
    lines.extend(f"{bar['date']}|{float(bar['close']):.6f}" for bar in bars)
    digest = hashlib.sha256("\n".join(lines).encode("utf-8"))
    return digest.hexdigest()


def run_backtest(
    symbol: str,
    bars: list[dict],
    strategy: Strategy,
    config: BacktestConfig = BacktestConfig(),
) -> BacktestResult:
    """Run an event-driven backtest over ``bars`` (ascending) for ``symbol``."""
    _validate_inputs(bars, config)

    cash = float(config.initial_cash)
    shares = 0.0
    rate = (
        config.commission_bps + config.spread_bps / 2 + config.slippage_bps
    ) / 10_000
    trades: list[Trade] = []
    equity_curve: list[dict[str, object]] = []

    for index in range(len(bars) - 1):
        history = bars[: index + 1]
        raw_target = float(strategy.target_exposure(history))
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
        side = "buy" if delta > 0 else "sell"

        if side == "buy":
            # Include the per-share cost when sizing so cash never goes negative.
            affordable = cash / (fill_price * (1.0 + rate))
            quantity = min(abs(delta), max(affordable, 0.0))
        else:
            quantity = min(abs(delta), shares)

        if quantity > _EPSILON:
            notional = quantity * fill_price
            cost = notional * rate
            if side == "buy":
                cash -= notional + cost
                shares += quantity
            else:
                cash += notional - cost
                shares -= quantity
            cash = max(cash, 0.0)
            shares = max(shares, 0.0)
            trades.append(
                Trade(
                    date=next_bar["date"],
                    side=side,
                    shares=quantity,
                    price=fill_price,
                    cost=cost,
                )
            )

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
        data_hash=_data_hash(symbol, bars, strategy, config),
        strategy=strategy.name,
        params=dict(strategy.params),
    )
