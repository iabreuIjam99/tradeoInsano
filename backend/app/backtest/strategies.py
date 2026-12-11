"""Fixed, parameterised strategy catalog.

Strategies only ever look at the ``history`` prefix they are given, so the
engine can call them at bar ``t`` with ``bars[:t+1]`` without leaking future
bars. All windows are plain Python: no pandas or numpy.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from app.backtest.engine import Strategy


@dataclass(frozen=True)
class ParamSpec:
    name: str
    default: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class StrategySpec:
    name: str
    label: str
    params: tuple[ParamSpec, ...]
    factory: Callable[[dict[str, int | float]], Strategy]


_INTEGER_PARAMS = frozenset({"fast", "slow", "lookback"})


def validate_params(
    name: str, params: dict[str, object] | None
) -> dict[str, int | float]:
    """Merge defaults, reject unknown keys, NaN/inf and out-of-range values.

    Window parameters (``fast``, ``slow``, ``lookback``) must be whole
    numbers and are normalised to ``int``. Booleans, non-numeric strings and
    non-string parameter names are rejected with ``ValueError``.
    """
    spec = STRATEGIES.get(name)
    if spec is None:
        raise ValueError(f"unknown strategy: {name}")
    if params is None:
        provided: dict[str, object] = {}
    elif isinstance(params, dict):
        provided = dict(params)
    else:
        raise ValueError("params must be a mapping")

    if any(not isinstance(key, str) for key in provided):
        raise ValueError("param names must be strings")

    known = {param.name for param in spec.params}
    unknown = set(provided) - known
    if unknown:
        names = ", ".join(sorted(str(key) for key in unknown))
        raise ValueError(f"unknown params for {name}: {names}")

    values: dict[str, int | float] = {}
    for param in spec.params:
        raw = provided.get(param.name, param.default)
        if isinstance(raw, bool):
            raise ValueError(f"{param.name} must be a finite number")
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"{param.name} must be a finite number"
            ) from exc
        if not math.isfinite(value):
            raise ValueError(f"{param.name} must be a finite number")
        if not param.minimum <= value <= param.maximum:
            raise ValueError(
                f"{param.name} must be in "
                f"[{param.minimum}, {param.maximum}]"
            )
        if param.name in _INTEGER_PARAMS:
            if not value.is_integer():
                raise ValueError(f"{param.name} must be an integer")
            values[param.name] = int(value)
        else:
            values[param.name] = value

    if name == "sma_cross" and values["fast"] >= values["slow"]:
        raise ValueError("fast must be < slow")
    return values


class SmaCross:
    """Long when the fast simple moving average is above the slow one."""

    name = "sma_cross"

    def __init__(self, fast: float = 20.0, slow: float = 50.0) -> None:
        self.params: dict[str, object] = validate_params(
            self.name, {"fast": fast, "slow": slow}
        )

    def target_exposure(self, history: list[dict]) -> float:
        fast = int(float(self.params["fast"]))
        slow = int(float(self.params["slow"]))
        if len(history) < slow:
            return 0.0
        window = [float(bar["close"]) for bar in history[-slow:]]
        fast_mean = sum(window[-fast:]) / fast
        slow_mean = sum(window) / slow
        return 1.0 if fast_mean > slow_mean else 0.0


class Momentum:
    """Long when the lookback return is above a threshold."""

    name = "momentum"

    def __init__(
        self, lookback: float = 60.0, threshold: float = 0.0
    ) -> None:
        self.params: dict[str, object] = validate_params(
            self.name, {"lookback": lookback, "threshold": threshold}
        )

    def target_exposure(self, history: list[dict]) -> float:
        lookback = int(float(self.params["lookback"]))
        threshold = float(self.params["threshold"])
        if len(history) < lookback + 1:
            return 0.0
        window = [
            float(bar["close"]) for bar in history[-lookback - 1:]
        ]
        base = window[0]
        if base <= 0:
            return 0.0
        momentum = window[-1] / base - 1.0
        return 1.0 if momentum > threshold else 0.0


class MeanReversion:
    """Enter below ``mean - z*std``; hold until price returns to the mean."""

    name = "mean_reversion"

    def __init__(self, lookback: float = 20.0, z: float = 2.0) -> None:
        self.params: dict[str, object] = validate_params(
            self.name, {"lookback": lookback, "z": z}
        )
        self._invested = False

    def reset(self) -> None:
        """Clear the long/flat state so a new engine run starts fresh."""
        self._invested = False

    def target_exposure(self, history: list[dict]) -> float:
        lookback = int(float(self.params["lookback"]))
        z = float(self.params["z"])
        if len(history) < lookback:
            return 0.0
        closes = [
            float(bar["close"]) for bar in history[-lookback:]
        ]
        mean = sum(closes) / lookback
        variance = sum((close - mean) ** 2 for close in closes) / lookback
        std = math.sqrt(variance)
        last = closes[-1]

        if self._invested:
            if last >= mean:
                self._invested = False
                return 0.0
            return 1.0

        if last < mean - z * std:
            self._invested = True
            return 1.0
        return 0.0


class BuyAndHold:
    """Always fully exposed."""

    name = "buy_and_hold"

    def __init__(self) -> None:
        self.params: dict[str, object] = {}

    def target_exposure(self, history: list[dict]) -> float:
        return 1.0


STRATEGIES: dict[str, StrategySpec] = {
    "sma_cross": StrategySpec(
        name="sma_cross",
        label="SMA Cross",
        params=(
            ParamSpec("fast", 20.0, 2.0, 250.0),
            ParamSpec("slow", 50.0, 2.0, 250.0),
        ),
        factory=lambda values: SmaCross(
            values["fast"], values["slow"]
        ),
    ),
    "momentum": StrategySpec(
        name="momentum",
        label="Momentum",
        params=(
            ParamSpec("lookback", 60.0, 5.0, 252.0),
            ParamSpec("threshold", 0.0, -0.5, 0.5),
        ),
        factory=lambda values: Momentum(
            values["lookback"], values["threshold"]
        ),
    ),
    "mean_reversion": StrategySpec(
        name="mean_reversion",
        label="Mean Reversion",
        params=(
            ParamSpec("lookback", 20.0, 5.0, 252.0),
            ParamSpec("z", 2.0, 0.5, 3.0),
        ),
        factory=lambda values: MeanReversion(
            values["lookback"], values["z"]
        ),
    ),
    "buy_and_hold": StrategySpec(
        name="buy_and_hold",
        label="Buy and Hold",
        params=(),
        factory=lambda values: BuyAndHold(),
    ),
}


def get_strategy(
    name: str, params: dict[str, object] | None = None
) -> Strategy:
    """Build a strategy from the catalog after validating/merging params."""
    spec = STRATEGIES.get(name)
    if spec is None:
        raise ValueError(f"unknown strategy: {name}")
    return spec.factory(validate_params(name, params))


def required_bars(
    name: str, params: dict[str, object] | None = None
) -> int:
    """Minimum number of bars for the strategy to make at least one decision.

    Decisions run on bar ``t`` and fill at ``t+1``, so a strategy that needs
    ``n`` closes in ``history`` needs ``n + 1`` bars to produce its first
    actionable signal. Windows: SMA ``slow + 1``, momentum ``lookback + 2``
    (it compares ``lookback + 1`` closes) and mean reversion ``lookback + 1``.
    """
    values = validate_params(name, params)
    if name == "sma_cross":
        return int(values["slow"]) + 1
    if name == "momentum":
        return int(values["lookback"]) + 2
    if name == "mean_reversion":
        return int(values["lookback"]) + 1
    return 2



def describe_strategies() -> list[dict[str, object]]:
    """Return the catalog metadata with param defaults and bounds."""
    return [
        {
            "name": spec.name,
            "label": spec.label,
            "params": [
                {
                    "name": param.name,
                    "default": param.default,
                    "minimum": param.minimum,
                    "maximum": param.maximum,
                }
                for param in spec.params
            ],
        }
        for spec in STRATEGIES.values()
    ]
