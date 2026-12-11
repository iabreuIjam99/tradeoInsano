"""Tests for the event-driven backtest engine (fill t+1, costs, no lookahead)."""

from __future__ import annotations

import copy
from datetime import date, timedelta

import pytest

from app.backtest.engine import (
    BacktestConfig,
    BacktestResult,
    _clamp_non_negative,
    run_backtest,
)
from app.backtest.metrics import compute_metrics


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


class FixedTarget:
    """Strategy with a configurable (possibly invalid) target exposure."""

    def __init__(
        self,
        target: float,
        name: str = "fixed",
        params: dict[str, object] | None = None,
    ) -> None:
        self.name = name
        self.params = {"target": target} if params is None else params
        self._target = target

    def target_exposure(self, history: list[dict]) -> float:
        return self._target


class SpyStrategy:
    """Records exactly what history each decision saw."""

    name = "spy"
    params: dict[str, object] = {}

    def __init__(self) -> None:
        self.lengths: list[int] = []
        self.last_dates: list[object] = []

    def target_exposure(self, history: list[dict]) -> float:
        self.lengths.append(len(history))
        self.last_dates.append(history[-1]["date"])
        return 1.0


class PlainStateful:
    """Innocent twin used to compare hashes of a mutating strategy."""

    name = "stateful"
    params: dict[str, object] = {"calls": 0}

    def target_exposure(self, history: list[dict]) -> float:
        return 1.0


class MutatingStrategy:
    """Mutates its own metadata while the backtest is running."""

    name = "stateful"

    def __init__(self) -> None:
        self.params: dict[str, object] = {"calls": 0}

    def target_exposure(self, history: list[dict]) -> float:
        self.name = "mutated"
        self.params["calls"] = int(self.params["calls"]) + 1
        return 1.0


class NestedPlain:
    """Twin with nested params, used to check deep-copy snapshots."""

    name = "nested"
    params: dict[str, object] = {"config": {"calls": 0}}

    def target_exposure(self, history: list[dict]) -> float:
        return 1.0


class NestedMutating:
    """Mutates a nested params entry while the backtest is running."""

    name = "nested"

    def __init__(self) -> None:
        self.params: dict[str, object] = {"config": {"calls": 0}}

    def target_exposure(self, history: list[dict]) -> float:
        nested = self.params["config"]
        nested["calls"] = int(nested["calls"]) + 1
        return 1.0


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


def ohlc_bars(rows: list[tuple[float, float]]) -> list[dict]:
    start = date(2025, 1, 1)
    return [
        {
            "date": start + timedelta(days=index),
            "open": open_price,
            "high": max(open_price, close_price),
            "low": min(open_price, close_price),
            "close": close_price,
            "volume": 1_000_000 + index,
        }
        for index, (open_price, close_price) in enumerate(rows)
    ]


def zero_cost_config(**overrides: float) -> BacktestConfig:
    values: dict[str, float] = {
        "initial_cash": 1_000.0,
        "commission_bps": 0.0,
        "spread_bps": 0.0,
        "slippage_bps": 0.0,
        "max_position_pct": 1.0,
    }
    values.update(overrides)
    return BacktestConfig(**values)


def assert_target_sizing(
    result: BacktestResult,
    bars: list[dict],
    target: float,
    max_position_pct: float,
    initial_cash: float,
) -> None:
    base = result.equity[0]
    assert base["cash"] == pytest.approx(initial_cash)
    assert base["shares"] == 0.0
    for index in range(1, len(result.equity)):
        previous = result.equity[index - 1]
        row = result.equity[index]
        equity_before = (
            previous["cash"]
            + previous["shares"] * bars[index - 1]["close"]
        )
        expected = (
            equity_before
            * min(target, max_position_pct)
            / bars[index]["open"]
        )
        assert row["shares"] == pytest.approx(expected)


def test_fill_at_next_open():
    bars = flat_bars([10.0, 20.0, 30.0])

    result = run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())

    assert result.trades
    assert result.trades[0].date == bars[1]["date"]
    assert result.trades[0].price == pytest.approx(20.0)
    assert result.equity[0]["date"] == bars[0]["date"]
    assert result.equity[1]["date"] == bars[1]["date"]


def test_fill_uses_open_and_equity_marks_close():
    bars = ohlc_bars([(10.0, 10.0), (20.0, 18.0), (30.0, 25.0)])
    spy = SpyStrategy()

    result = run_backtest("TEST", bars, spy, zero_cost_config())

    assert result.trades[0].price == pytest.approx(20.0)
    assert result.trades[0].date == bars[1]["date"]
    assert result.equity[0]["close"] == 10.0
    assert result.equity[0]["equity"] == pytest.approx(1_000.0)
    assert result.equity[1]["close"] == 18.0
    assert result.equity[1]["equity"] == pytest.approx(50.0 * 18.0)
    assert spy.lengths == [1, 2]
    assert spy.last_dates == [bars[0]["date"], bars[1]["date"]]
    assert bars[2]["date"] not in spy.last_dates


def test_sizing_respects_min_and_fill_price():
    bars = ohlc_bars([(10.0, 10.0), (20.0, 18.0), (15.0, 14.0)])
    config = zero_cost_config(max_position_pct=0.25)

    result = run_backtest("TEST", bars, FixedTarget(0.5), config)

    assert_target_sizing(result, bars, 0.5, 0.25, 1_000.0)
    assert result.equity[1]["shares"] == pytest.approx(12.5)
    assert result.equity[2]["shares"] == pytest.approx(16.25)


def test_sizing_uses_target_when_below_max():
    bars = ohlc_bars([(10.0, 10.0), (20.0, 18.0), (15.0, 14.0)])
    config = zero_cost_config(max_position_pct=0.25)

    result = run_backtest("TEST", bars, FixedTarget(0.1), config)

    assert_target_sizing(result, bars, 0.1, 0.25, 1_000.0)
    assert result.equity[1]["shares"] == pytest.approx(5.0)


def test_return_and_drawdown_use_initial_cash_base():
    """The first day's P&L counts: buy at 20, close at 18 is a 10% loss."""
    bars = ohlc_bars([(10.0, 10.0), (20.0, 18.0)])

    result = run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())
    metrics = compute_metrics(result.equity, result.trades)

    assert result.equity[0]["equity"] == pytest.approx(1_000.0)
    assert result.equity[0]["shares"] == 0.0
    assert result.equity[-1]["equity"] == pytest.approx(900.0)
    assert metrics["total_return"] == pytest.approx(-0.10)
    assert metrics["max_drawdown"] == pytest.approx(0.10)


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
    for row in result.equity:
        assert row["cash"] >= -1e-9
        marked = row["cash"] + row["shares"] * row["close"]
        assert row["equity"] == pytest.approx(marked)


def test_high_costs_cannot_overdraw_cash():
    bars = flat_bars([10.0] * 4)
    config = zero_cost_config(commission_bps=100.0)

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    total_cost = sum(trade.cost for trade in result.trades)
    assert result.equity[-1]["cash"] == pytest.approx(0.0, abs=1e-9)
    assert result.equity[-1]["equity"] == pytest.approx(
        1_000.0 - total_cost, abs=1e-6
    )
    assert total_cost > 0


def test_always_long_flat_prices_trades_once():
    bars = flat_bars([10.0] * 100)
    config = BacktestConfig(
        initial_cash=1_000.0,
        max_position_pct=1.0,
    )

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    assert len(result.trades) == 1
    assert result.trades[0].side == "buy"


def test_smooth_uptrend_does_not_rebalance_daily():
    prices = [10.0 * (1.002 ** index) for index in range(100)]
    bars = flat_bars(prices)

    result = run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())

    assert len(result.trades) < 10
    for row in result.equity:
        marked = row["cash"] + row["shares"] * row["close"]
        assert row["equity"] == pytest.approx(marked)


def test_target_changes_buy_sell_buy():
    bars = flat_bars([10.0] * 4)

    result = run_backtest(
        "TEST", bars, Alternating(), zero_cost_config()
    )

    assert [trade.side for trade in result.trades] == [
        "buy",
        "sell",
        "buy",
    ]
    assert len(result.trades) == 3


@pytest.mark.parametrize(
    ("next_price", "expected_trades"),
    [(10.05, 1), (10.5, 2)],
)
def test_drift_below_and_above_threshold(
    next_price: float, expected_trades: int
):
    bars = ohlc_bars(
        [(10.0, 10.0), (10.0, 10.0), (next_price, next_price)]
    )

    result = run_backtest(
        "TEST", bars, AlwaysLong(), zero_cost_config()
    )

    assert len(result.trades) == expected_trades
    if expected_trades == 2:
        assert result.trades[1].side == "sell"


def test_target_zero_exits_even_below_threshold():
    bars = flat_bars([10.0] * 3)
    config = zero_cost_config(
        max_position_pct=0.001,
        rebalance_threshold_pct=0.1,
    )

    result = run_backtest("TEST", bars, Alternating(), config)

    assert [trade.side for trade in result.trades] == ["buy", "sell"]
    assert result.equity[-1]["shares"] == 0.0


def test_sell_charges_cost_and_raises_cash():
    bars = flat_bars([10.0, 10.0, 12.0, 12.0])
    config = BacktestConfig(
        initial_cash=1_000.0,
        commission_bps=10.0,
        spread_bps=0.0,
        slippage_bps=0.0,
        max_position_pct=1.0,
    )

    result = run_backtest("TEST", bars, Alternating(), config)

    assert [trade.side for trade in result.trades[:2]] == ["buy", "sell"]
    sell = result.trades[1]
    notional = sell.shares * sell.price
    assert sell.cost == pytest.approx(notional * 0.001)
    cash_before = result.equity[1]["cash"]
    assert result.equity[2]["cash"] == pytest.approx(
        cash_before + notional - sell.cost
    )
    assert result.equity[2]["shares"] == pytest.approx(0.0, abs=1e-9)


def test_spread_only_uses_half_spread():
    bars = flat_bars([10.0] * 3)
    config = zero_cost_config(spread_bps=10.0)

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    trade = result.trades[0]
    expected_cost = trade.shares * trade.price * (10.0 / 2 / 10_000)
    assert trade.cost == pytest.approx(expected_cost)
    assert result.equity[-1]["equity"] == pytest.approx(
        1_000.0 - trade.cost
    )


def test_never_negative_cash_or_shares():
    bars = flat_bars([10.0, 12.0, 8.0, 15.0, 7.0, 20.0, 5.0, 25.0])

    result = run_backtest("TEST", bars, Alternating(), BacktestConfig())

    for row in result.equity:
        assert row["cash"] >= -1e-9
        assert row["shares"] >= 0
        marked = row["cash"] + row["shares"] * row["close"]
        assert row["equity"] == pytest.approx(marked)
    sides = {trade.side for trade in result.trades}
    assert sides == {"buy", "sell"}


def test_max_position_pct_caps_size():
    bars = flat_bars([10.0] * 5)
    config = zero_cost_config(max_position_pct=0.25)

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    assert result.equity[-1]["shares"] == pytest.approx(25.0)
    assert result.equity[-1]["cash"] == pytest.approx(750.0)


def test_data_hash_includes_open_costs_and_metadata():
    bars = flat_bars([10.0, 11.0, 12.0, 13.0])
    base_config = zero_cost_config()

    base = run_backtest("TEST", bars, AlwaysLong(), base_config)
    same = run_backtest("TEST", bars, AlwaysLong(), base_config)
    assert base.data_hash == same.data_hash

    changed_open = copy.deepcopy(bars)
    changed_open[1]["open"] = 11.5
    assert changed_open[1]["close"] == bars[1]["close"]
    open_result = run_backtest(
        "TEST", changed_open, AlwaysLong(), base_config
    )
    assert open_result.data_hash != base.data_hash

    changed_close = copy.deepcopy(bars)
    changed_close[1]["close"] = 11.5
    close_result = run_backtest(
        "TEST", changed_close, AlwaysLong(), base_config
    )
    assert close_result.data_hash != base.data_hash

    bps_result = run_backtest(
        "TEST", bars, AlwaysLong(), zero_cost_config(commission_bps=5.0)
    )
    assert bps_result.data_hash != base.data_hash

    cash_result = run_backtest(
        "TEST", bars, AlwaysLong(), zero_cost_config(initial_cash=2_000.0)
    )
    assert cash_result.data_hash != base.data_hash

    rebalance_result = run_backtest(
        "TEST",
        bars,
        AlwaysLong(),
        zero_cost_config(rebalance_threshold_pct=0.05),
    )
    assert rebalance_result.data_hash != base.data_hash

    renamed = FixedTarget(1.0, name="renamed", params={"target": 1.0})
    name_result = run_backtest("TEST", bars, renamed, base_config)
    assert name_result.data_hash != base.data_hash

    reparametrized = FixedTarget(
        1.0, name="always_long", params={"target": 0.5}
    )
    params_result = run_backtest("TEST", bars, reparametrized, base_config)
    assert params_result.data_hash != base.data_hash


def test_data_hash_includes_engine_version(monkeypatch):
    bars = flat_bars([10.0, 11.0, 12.0])
    config = zero_cost_config()

    base = run_backtest("TEST", bars, AlwaysLong(), config).data_hash
    monkeypatch.setattr("app.backtest.engine.ENGINE_VERSION", "999")
    changed = run_backtest("TEST", bars, AlwaysLong(), config).data_hash

    assert changed != base


def test_data_hash_snapshots_stateful_strategy():
    bars = flat_bars([10.0, 11.0, 12.0])
    config = zero_cost_config()

    mutating = run_backtest("TEST", bars, MutatingStrategy(), config)
    plain = run_backtest("TEST", bars, PlainStateful(), config)

    assert mutating.data_hash == plain.data_hash
    assert mutating.strategy == "stateful"
    assert mutating.params == {"calls": 0}
    assert plain.params == {"calls": 0}


def test_data_hash_snapshots_nested_params():
    bars = flat_bars([10.0, 11.0, 12.0])
    config = zero_cost_config()

    mutating = run_backtest("TEST", bars, NestedMutating(), config)
    plain = run_backtest("TEST", bars, NestedPlain(), config)

    assert mutating.data_hash == plain.data_hash
    assert mutating.params == {"config": {"calls": 0}}
    assert plain.params == {"config": {"calls": 0}}


def test_two_bars_and_result_shape():
    bars = flat_bars([10.0, 12.0])

    result = run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())

    assert len(result.equity) == 2
    base = result.equity[0]
    assert set(base) == {"date", "equity", "cash", "shares", "close"}
    assert base["date"] == bars[0]["date"]
    assert base["equity"] == pytest.approx(1_000.0)
    row = result.equity[1]
    assert set(row) == {"date", "equity", "cash", "shares", "close"}
    assert row["date"] == bars[1]["date"]
    assert row["shares"] == pytest.approx(1_000.0 / 12.0)
    assert len(result.trades) == 1
    assert result.strategy == "always_long"
    assert result.params == {"target": 1.0}
    assert len(result.data_hash) == 64


def test_target_is_clamped_to_unit_interval():
    bars = flat_bars([10.0, 20.0, 20.0])

    high = run_backtest(
        "TEST", bars, FixedTarget(5.0), zero_cost_config()
    )
    assert high.equity[1]["shares"] == pytest.approx(50.0)

    low = run_backtest(
        "TEST", bars, FixedTarget(-2.0), zero_cost_config()
    )
    assert low.trades == []
    assert low.equity[-1]["shares"] == 0.0
    assert low.equity[-1]["cash"] == pytest.approx(1_000.0)


def test_target_nan_raises():
    with pytest.raises(ValueError):
        run_backtest(
            "TEST",
            flat_bars([10.0, 11.0, 12.0]),
            FixedTarget(float("nan")),
            zero_cost_config(),
        )


def test_large_notional_float_noise_is_not_overspend():
    initial_cash = 10_000_000.0
    bars = flat_bars([10.0] * 4)
    config = BacktestConfig(
        initial_cash=initial_cash,
        commission_bps=1.0,
        spread_bps=2.0,
        slippage_bps=3.0,
        max_position_pct=1.0,
    )

    result = run_backtest("TEST", bars, AlwaysLong(), config)

    tolerance = max(1e-9, initial_cash * 1e-12)
    total_cost = sum(trade.cost for trade in result.trades)
    assert result.equity[-1]["cash"] >= -tolerance
    assert result.equity[-1]["equity"] == pytest.approx(
        initial_cash - total_cost, abs=1e-6
    )


def test_clamp_non_negative_guard():
    assert _clamp_non_negative(-1e-12, 1_000.0) == 0.0
    assert _clamp_non_negative(-1.862645149230957e-09, 1e7) == 0.0
    with pytest.raises(ValueError):
        _clamp_non_negative(-1.0, 1_000.0)


@pytest.mark.parametrize("field", ["open", "close", "high", "low"])
@pytest.mark.parametrize(
    "bad_price",
    [float("nan"), float("inf"), -float("inf"), 0.0, -1.0],
)
def test_rejects_invalid_prices(field: str, bad_price: float):
    bars = flat_bars([10.0, 10.0])
    bars[1][field] = bad_price

    with pytest.raises(ValueError):
        run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("initial_cash", float("nan")),
        ("initial_cash", float("inf")),
        ("commission_bps", float("nan")),
        ("commission_bps", float("inf")),
        ("spread_bps", float("nan")),
        ("slippage_bps", float("inf")),
        ("max_position_pct", float("nan")),
        ("max_position_pct", float("inf")),
        ("rebalance_threshold_pct", float("nan")),
        ("rebalance_threshold_pct", float("inf")),
    ],
)
def test_rejects_non_finite_config(field: str, bad_value: float):
    config = zero_cost_config(**{field: bad_value})

    with pytest.raises(ValueError):
        run_backtest(
            "TEST", flat_bars([10.0, 11.0]), AlwaysLong(), config
        )


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("initial_cash", 0.0),
        ("initial_cash", -1.0),
        ("commission_bps", -1.0),
        ("spread_bps", -0.5),
        ("slippage_bps", -1.0),
        ("max_position_pct", 0.0),
        ("max_position_pct", -0.1),
        ("max_position_pct", 1.01),
        ("rebalance_threshold_pct", -0.01),
        ("rebalance_threshold_pct", 1.01),
        ("commission_bps", 10_000.0),
    ],
)
def test_rejects_out_of_range_config(field: str, bad_value: float):
    config = zero_cost_config(**{field: bad_value})

    with pytest.raises(ValueError):
        run_backtest(
            "TEST", flat_bars([10.0, 11.0]), AlwaysLong(), config
        )


def test_rejects_none_date_on_first_bar():
    bars = flat_bars([10.0, 11.0])
    bars[0]["date"] = None

    with pytest.raises(ValueError):
        run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())


def test_rejects_duplicate_dates():
    bars = flat_bars([10.0, 11.0, 12.0])
    bars[1]["date"] = bars[0]["date"]

    with pytest.raises(ValueError):
        run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())


def test_rejects_descending_dates():
    bars = flat_bars([10.0, 11.0, 12.0])
    bars[2]["date"] = bars[0]["date"] - timedelta(days=1)

    with pytest.raises(ValueError):
        run_backtest("TEST", bars, AlwaysLong(), zero_cost_config())


def test_too_few_bars_raises():
    with pytest.raises(ValueError):
        run_backtest("TEST", flat_bars([10.0]), AlwaysLong())
