"""Tests for the event-driven backtest engine (fill t+1, costs, no lookahead)."""

from __future__ import annotations

import copy
from datetime import date, timedelta

import pytest

from app.backtest.engine import BacktestConfig, run_backtest


class AlwaysLong:
    """Reference strategy that always wants to be fully invested."""

    name = "always_long"
    params: dict[str, object] = {"target": 1.0}

    def target_exposure(self, history: list[dict]) -> float:
        return 1.0


class Alternating:
    """Reference strategy that flips between long and flat each bar."""

    name = "alternating"
    params: dict[str, object] = {}

    def target_exposure(self, history: list[dict]) -> float:
        return 1.0 if len(history) % 2 == 1 else 0.0


def flat_bars(prices: list[float]) -> list[dict]:
    start = date(2025, 1, 1)
    return [
        {
            "date": start + timedelta(days=index),
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": 1_000_000 + index,
        }
        for index, price in enumerate(prices)
    ]


def test_fill_at_next_open():
    bars = flat_bars([10.0, 20.0, 30.0])
    config = BacktestConfig(
        initial_cash=1_000.0,
        commission_bps=0.0,
        spread_bps=0.0,
        slippage_bps=0.0,
        max_position_pct=1.0,
    )

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    assert result.trades
    assert result.trades[0].date == bars[1]["date"]
    assert result.trades[0].price == pytest.approx(20.0)
    assert result.equity[0]["date"] == bars[1]["date"]


def test_costs_reduce_equity():
    bars = flat_bars([10.0] * 5)
    config = BacktestConfig(
        initial_cash=1_000.0,
        commission_bps=10.0,
        spread_bps=0.0,
        slippage_bps=0.0,
        max_position_pct=1.0,
    )

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    assert result.equity[-1]["equity"] == pytest.approx(999.0, abs=0.01)
    first_trade = result.trades[0]
    notional = first_trade.shares * first_trade.price
    assert first_trade.cost == pytest.approx(notional * 0.001)


def test_never_negative_cash_or_shares():
    bars = flat_bars([10.0, 12.0, 8.0, 15.0, 7.0, 20.0, 5.0, 25.0])

    result = run_backtest("TEST", bars, Alternating(), BacktestConfig())

    for row in result.equity:
        assert row["cash"] >= -1e-9
        assert row["shares"] >= 0
    sides = {trade.side for trade in result.trades}
    assert sides == {"buy", "sell"}


def test_max_position_pct_caps_size():
    bars = flat_bars([10.0] * 5)
    config = BacktestConfig(
        initial_cash=1_000.0,
        commission_bps=0.0,
        spread_bps=0.0,
        slippage_bps=0.0,
        max_position_pct=0.25,
    )

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    assert result.equity[-1]["shares"] == pytest.approx(25.0)


def test_data_hash_stable():
    bars = flat_bars([10.0, 11.0, 12.0, 13.0])
    config = BacktestConfig()

    first = run_backtest("TEST", bars, AlwaysLong(), config)
    second = run_backtest("TEST", bars, AlwaysLong(), config)

    assert first.data_hash == second.data_hash

    mutated = copy.deepcopy(bars)
    mutated[1]["close"] = 11.5
    third = run_backtest("TEST", mutated, AlwaysLong(), config)

    assert third.data_hash != first.data_hash


def test_too_few_bars_raises():
    with pytest.raises(ValueError):
        run_backtest("TEST", flat_bars([10.0]), AlwaysLong())
