"""Tests for backtest metrics, deflated Sharpe and temporal splits."""

from __future__ import annotations

import math
import statistics
from datetime import date, timedelta

import pytest

from app.backtest.engine import Trade, run_backtest
from app.backtest.metrics import (
    compute_metrics,
    deflated_sharpe,
    is_oos_split,
    segment_indices,
)
from app.backtest.strategies import SmaCross

METRIC_KEYS = {
    "total_return",
    "cagr",
    "volatility",
    "sharpe",
    "sortino",
    "max_drawdown",
    "win_rate",
    "positive_days",
    "exposure",
    "turnover",
    "n_trades",
    "deflated_sharpe",
}


def equity_curve(
    values: list[float], shares: list[float] | None = None
) -> list[dict]:
    start = date(2025, 1, 1)
    holdings = [0.0] * len(values) if shares is None else shares
    return [
        {
            "date": start + timedelta(days=index),
            "equity": value,
            "cash": value,
            "shares": holdings[index],
            "close": value,
        }
        for index, value in enumerate(values)
    ]


def test_two_point_curve_has_all_keys_without_nan():
    metrics = compute_metrics(equity_curve([100.0, 110.0]), [], n_trials=1)

    assert set(metrics) == METRIC_KEYS
    assert metrics["total_return"] == pytest.approx(0.10)
    assert metrics["max_drawdown"] == pytest.approx(0.0)
    assert metrics["win_rate"] is None
    assert metrics["positive_days"] == pytest.approx(1.0)
    assert metrics["n_trades"] == 0
    for value in metrics.values():
        if isinstance(value, float):
            assert math.isfinite(value)


def test_max_drawdown_and_positive_days():
    metrics = compute_metrics(
        equity_curve([100.0, 120.0, 90.0]), [], n_trials=1
    )

    assert metrics["max_drawdown"] == pytest.approx(0.25)
    assert metrics["total_return"] == pytest.approx(-0.10)
    assert metrics["win_rate"] is None
    assert metrics["positive_days"] == pytest.approx(0.5)


def test_win_rate_from_closed_round_trips():
    start = date(2025, 1, 1)
    trades = [
        # Winner: basis 100, proceeds 120 -> +20 (costs included in both).
        Trade(start, "buy", 10.0, 10.0, 0.0),
        Trade(start, "sell", 10.0, 12.0, 0.0),
        # Loser: basis 100, proceeds 90 -> -10.
        Trade(start, "buy", 10.0, 10.0, 0.0),
        Trade(start, "sell", 10.0, 9.0, 0.0),
    ]

    metrics = compute_metrics(equity_curve([100.0, 100.0]), trades)

    assert metrics["win_rate"] == pytest.approx(0.5)
    assert metrics["n_trades"] == 4


def test_win_rate_nets_costs_and_ignores_open_positions():
    start = date(2025, 1, 1)
    closed = compute_metrics(
        equity_curve([100.0, 100.0]),
        [
            Trade(start, "buy", 10.0, 10.0, 5.0),
            Trade(start, "sell", 10.0, 10.0, 5.0),
        ],
    )
    open_only = compute_metrics(
        equity_curve([100.0, 100.0]),
        [Trade(start, "buy", 10.0, 10.0, 1.0)],
    )

    # 105 paid, 95 received: the round-trip loses 10 even at a flat price.
    assert closed["win_rate"] == pytest.approx(0.0)
    assert open_only["win_rate"] is None


def test_cagr_and_annualisation_match_known_curve():
    metrics = compute_metrics(
        equity_curve([100.0, 110.0, 99.0]), [], n_trials=1
    )
    expected_volatility = statistics.stdev([0.1, -0.1]) * math.sqrt(252)

    assert metrics["total_return"] == pytest.approx(-0.01)
    assert metrics["cagr"] == pytest.approx(0.99 ** (252 / 2) - 1.0)
    assert metrics["volatility"] == pytest.approx(expected_volatility)
    assert metrics["sharpe"] == pytest.approx(0.0)
    assert metrics["sortino"] == pytest.approx(0.0)


def test_constant_curve_has_no_sharpe_or_sortino():
    metrics = compute_metrics(
        equity_curve([100.0] * 5), [], n_trials=1
    )

    assert metrics["volatility"] == pytest.approx(0.0)
    assert metrics["sharpe"] is None
    assert metrics["sortino"] is None
    assert metrics["total_return"] == pytest.approx(0.0)
    assert metrics["max_drawdown"] == pytest.approx(0.0)


def test_base_equity_prepends_returns_and_drawdown():
    metrics = compute_metrics(
        equity_curve([90.0, 99.0]), [], base_equity=100.0
    )

    assert metrics["total_return"] == pytest.approx(-0.01)
    assert metrics["max_drawdown"] == pytest.approx(0.10)
    assert metrics["positive_days"] == pytest.approx(0.5)


def test_base_equity_reconciles_split_returns():
    values = [100.0, 105.0, 99.0, 120.0]
    split = 2
    full = compute_metrics(equity_curve(values), [])
    head = compute_metrics(equity_curve(values[:split]), [])
    tail = compute_metrics(
        equity_curve(values[split:]), [], base_equity=values[split - 1]
    )

    assert (1.0 + head["total_return"]) * (1.0 + tail["total_return"]) == (
        pytest.approx(1.0 + full["total_return"])
    )


def test_non_finite_equity_returns_none_instead_of_nan():
    metrics = compute_metrics(
        equity_curve([100.0, float("inf"), 90.0]), [], n_trials=1
    )

    for key in (
        "total_return",
        "cagr",
        "volatility",
        "sharpe",
        "sortino",
        "max_drawdown",
        "win_rate",
        "positive_days",
        "turnover",
        "deflated_sharpe",
    ):
        assert metrics[key] is None
    assert metrics["n_trades"] == 0


def test_volatility_sharpe_and_sortino():
    metrics = compute_metrics(
        equity_curve([100.0, 101.0, 99.0, 102.0, 103.0]), [], n_trials=1
    )

    assert metrics["volatility"] is not None
    assert metrics["volatility"] > 0
    assert metrics["sharpe"] is not None
    assert metrics["sortino"] is not None
    assert math.isfinite(metrics["sharpe"])


def test_exposure_and_turnover():
    rows = equity_curve([100.0, 100.0, 110.0], shares=[0.0, 5.0, 5.0])
    trades = [
        Trade(
            date=date(2025, 1, 2),
            side="buy",
            shares=2.0,
            price=10.0,
            cost=0.0,
        )
    ]

    metrics = compute_metrics(rows, trades, n_trials=1)

    assert metrics["exposure"] == pytest.approx(2.0 / 3.0)
    assert metrics["n_trades"] == 1
    mean_equity = (100.0 + 100.0 + 110.0) / 3.0
    assert metrics["turnover"] == pytest.approx(20.0 / mean_equity)


def test_empty_equity_returns_none_metrics():
    metrics = compute_metrics([], [], n_trials=1)

    assert metrics["n_trades"] == 0
    for key in METRIC_KEYS - {"n_trades"}:
        assert metrics[key] is None


def test_deflated_sharpe_decreases_with_trials_and_stays_in_range():
    few = deflated_sharpe(1.5, 1, 500)
    many = deflated_sharpe(1.5, 100, 500)

    assert 0.0 <= few <= 1.0
    assert 0.0 <= many <= 1.0
    assert many < few
    assert deflated_sharpe(3.0, 1, 252) > 0.95
    assert deflated_sharpe(1.5, 1, 1) == 0.0


def test_segment_indices_expand_with_embargo_and_no_overlap():
    folds = segment_indices(1000, n_splits=5, embargo=5, min_train=120)

    assert len(folds) == 5
    previous_train_end = 0
    previous_test_end = 0
    for train_end, test_start, test_end in folds:
        assert test_start == train_end + 5
        assert test_start < test_end
        assert test_end <= 1000
        assert train_end > previous_train_end
        assert test_start >= previous_test_end
        previous_train_end = train_end
        previous_test_end = test_end
    assert folds[-1][2] == 1000


def test_segment_indices_rejects_insufficient_data():
    with pytest.raises(ValueError):
        segment_indices(130, n_splits=5, embargo=5, min_train=120)


def test_segment_indices_last_fold_covers_remainder():
    folds = segment_indices(1003, n_splits=5, embargo=5, min_train=120)

    assert len(folds) == 5
    assert folds[-1][2] == 1003
    previous_test_end = 0
    for _train_end, test_start, test_end in folds:
        assert test_start >= previous_test_end
        assert test_end <= 1003
        previous_test_end = test_end


def test_is_oos_split_returns_indices():
    assert is_oos_split(100) == (70, 70)
    assert is_oos_split(100, ratio=0.8) == (80, 80)
    with pytest.raises(ValueError):
        is_oos_split(100, ratio=1.5)
    with pytest.raises(ValueError):
        is_oos_split(1)


def test_integration_engine_and_metrics():
    start = date(2025, 1, 1)
    bars = [
        {
            "date": start + timedelta(days=index),
            "open": 10.0 + 0.1 * index,
            "high": 10.2 + 0.1 * index,
            "low": 9.8 + 0.1 * index,
            "close": 10.0 + 0.1 * index,
            "volume": 1_000_000 + index,
        }
        for index in range(160)
    ]
    result = run_backtest("TEST", bars, SmaCross(fast=5, slow=20))

    metrics = compute_metrics(result.equity, result.trades, n_trials=3)

    assert set(metrics) == METRIC_KEYS
    assert metrics["n_trades"] == len(result.trades)
    assert metrics["n_trades"] > 0
    assert metrics["exposure"] > 0
    assert metrics["max_drawdown"] is not None
    assert metrics["max_drawdown"] >= 0
    for value in metrics.values():
        if isinstance(value, float):
            assert math.isfinite(value)
