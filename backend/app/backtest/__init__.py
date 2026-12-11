"""Event-driven backtest package."""

from app.backtest.engine import (
    BacktestConfig,
    BacktestResult,
    Strategy,
    Trade,
    run_backtest,
)
from app.backtest.metrics import (
    compute_metrics,
    deflated_sharpe,
    is_oos_split,
    segment_indices,
)
from app.backtest.strategies import (
    STRATEGIES,
    BuyAndHold,
    MeanReversion,
    Momentum,
    ParamSpec,
    SmaCross,
    StrategySpec,
    describe_strategies,
    get_strategy,
    validate_params,
)

__all__ = [
    "STRATEGIES",
    "BacktestConfig",
    "BacktestResult",
    "BuyAndHold",
    "MeanReversion",
    "Momentum",
    "ParamSpec",
    "SmaCross",
    "Strategy",
    "StrategySpec",
    "Trade",
    "compute_metrics",
    "deflated_sharpe",
    "describe_strategies",
    "get_strategy",
    "is_oos_split",
    "run_backtest",
    "segment_indices",
    "validate_params",
]
