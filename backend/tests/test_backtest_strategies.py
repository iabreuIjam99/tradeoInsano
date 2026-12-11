"""Tests for the strategy catalog and parameter validation."""

from __future__ import annotations

import copy
import math
from datetime import date, timedelta

import pytest

from app.backtest.strategies import (
    STRATEGIES,
    BuyAndHold,
    MeanReversion,
    Momentum,
    SmaCross,
    describe_strategies,
    get_strategy,
    validate_params,
)


def bars_from_closes(closes: list[float]) -> list[dict]:
    start = date(2025, 1, 1)
    return [
        {
            "date": start + timedelta(days=index),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1_000_000 + index,
        }
        for index, close in enumerate(closes)
    ]


def test_sma_cross_trends():
    up = bars_from_closes([float(value) for value in range(1, 31)])
    down = bars_from_closes([float(value) for value in range(30, 0, -1)])
    strategy = SmaCross(fast=5, slow=10)

    assert strategy.target_exposure(up) == 1.0
    assert strategy.target_exposure(down) == 0.0
    assert strategy.target_exposure(up[:9]) == 0.0


def test_momentum_positive_negative_and_missing_bars():
    strategy = Momentum(lookback=5, threshold=0.0)
    positive = bars_from_closes([10.0] * 5 + [11.0])
    negative = bars_from_closes([10.0] * 5 + [9.0])

    assert strategy.target_exposure(positive) == 1.0
    assert strategy.target_exposure(negative) == 0.0
    assert strategy.target_exposure(positive[:5]) == 0.0

    strict = Momentum(lookback=5, threshold=0.05)
    small_gain = bars_from_closes([10.0] * 5 + [10.1])
    assert strict.target_exposure(small_gain) == 0.0


def test_mean_reversion_enters_holds_and_exits():
    strategy = MeanReversion(lookback=5, z=1.0)
    entered = bars_from_closes([10.0, 10.0, 10.0, 10.0, 5.0])
    held = bars_from_closes([10.0, 10.0, 10.0, 10.0, 5.0, 8.0])
    recovered = bars_from_closes(
        [10.0, 10.0, 10.0, 10.0, 5.0, 8.0, 10.0]
    )

    assert strategy.target_exposure(entered) == 1.0
    assert strategy.target_exposure(held) == 1.0
    assert strategy.target_exposure(recovered) == 0.0
    assert strategy.target_exposure(recovered) == 0.0


def test_buy_and_hold_is_always_long():
    strategy = BuyAndHold()

    assert strategy.name == "buy_and_hold"
    assert strategy.params == {}
    assert strategy.target_exposure([]) == 1.0


def test_validate_params_fills_defaults():
    assert validate_params("sma_cross", None) == {
        "fast": 20.0,
        "slow": 50.0,
    }
    assert validate_params("momentum", {}) == {
        "lookback": 60.0,
        "threshold": 0.0,
    }
    assert validate_params("mean_reversion", None) == {
        "lookback": 20.0,
        "z": 2.0,
    }
    assert validate_params("buy_and_hold", {}) == {}


def test_validate_params_accepts_bounds():
    assert validate_params("sma_cross", {"fast": 2, "slow": 250}) == {
        "fast": 2.0,
        "slow": 250.0,
    }
    assert validate_params(
        "momentum", {"lookback": 5, "threshold": -0.5}
    )["threshold"] == -0.5
    assert validate_params(
        "mean_reversion", {"lookback": 252, "z": 3.0}
    )["z"] == 3.0


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("sma_cross", {"fast": 50, "slow": 20}),
        ("sma_cross", {"fast": 10, "slow": 10}),
        ("sma_cross", {"fast": 1}),
        ("sma_cross", {"slow": 251}),
        ("sma_cross", {"fast": 20, "slow": 50, "extra": 1}),
        ("momentum", {"lookback": 4}),
        ("momentum", {"lookback": 253}),
        ("momentum", {"threshold": 0.51}),
        ("momentum", {"threshold": -0.51}),
        ("mean_reversion", {"lookback": 5, "z": 3.1}),
        ("mean_reversion", {"z": 0.4}),
        ("mean_reversion", {"lookback": math.nan}),
        ("sma_cross", {"fast": math.inf}),
        ("buy_and_hold", {"unexpected": 1}),
        ("unknown", {}),
    ],
)
def test_validate_params_rejects(name: str, params: dict):
    with pytest.raises(ValueError):
        validate_params(name, params)


def test_constructors_validate_params():
    with pytest.raises(ValueError):
        SmaCross(fast=50, slow=20)
    with pytest.raises(ValueError):
        Momentum(lookback=1)
    with pytest.raises(ValueError):
        MeanReversion(lookback=20, z=5.0)


def test_get_strategy_merges_defaults():
    strategy = get_strategy("sma_cross", {"fast": 5})

    assert isinstance(strategy, SmaCross)
    assert strategy.name == "sma_cross"
    assert strategy.params == {"fast": 5.0, "slow": 50.0}
    assert get_strategy("buy_and_hold").name == "buy_and_hold"
    with pytest.raises(ValueError):
        get_strategy("does_not_exist")


def test_describe_strategies():
    descriptions = describe_strategies()
    by_name = {item["name"]: item for item in descriptions}

    assert set(by_name) == set(STRATEGIES)
    assert set(by_name) == {
        "sma_cross",
        "momentum",
        "mean_reversion",
        "buy_and_hold",
    }
    for item in descriptions:
        assert item["label"]
        for param in item["params"]:
            assert set(param) == {
                "name",
                "default",
                "minimum",
                "maximum",
            }
    sma_params = {p["name"] for p in by_name["sma_cross"]["params"]}
    assert sma_params == {"fast", "slow"}
    assert by_name["buy_and_hold"]["params"] == []


def test_target_exposure_stays_in_unit_interval():
    strategies = [
        SmaCross(fast=5, slow=10),
        Momentum(lookback=5),
        MeanReversion(lookback=5, z=1.0),
        BuyAndHold(),
    ]
    closes = [10.0 + (index % 7) for index in range(40)]
    bars = bars_from_closes(closes)

    for strategy in strategies:
        for length in (0, 1, 5, 10, 20, 40):
            target = strategy.target_exposure(bars[:length])
            assert isinstance(target, float)
            assert 0.0 <= target <= 1.0


@pytest.mark.parametrize(
    "factory",
    [
        lambda: SmaCross(fast=5, slow=10),
        lambda: Momentum(lookback=5, threshold=0.0),
        lambda: MeanReversion(lookback=5, z=1.0),
        lambda: BuyAndHold(),
    ],
)
def test_no_lookahead_from_future_bars(factory):
    closes = [10.0 + (index % 7) for index in range(40)]
    full = bars_from_closes(closes)
    prefix_length = 20

    first = factory().target_exposure(full[:prefix_length])

    mutated = copy.deepcopy(full)
    for bar in mutated[prefix_length:]:
        bar["open"] = 1_000.0
        bar["close"] = 1_000.0
    second = factory().target_exposure(mutated[:prefix_length])

    assert first == second
