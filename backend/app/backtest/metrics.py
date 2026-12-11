"""Performance metrics and temporal validation helpers.

All calculations are pure Python. Series with too few observations return
``None`` instead of ``NaN``/``inf`` so JSON responses stay valid.
"""

from __future__ import annotations

import math
import statistics
from statistics import NormalDist

from app.backtest.engine import Trade

_TRADING_DAYS = 252
_EULER_MASCHERONI = 0.5772156649015329


def _expected_max_sharpe(n_trials: int) -> float:
    """Bailey/López de Prado expected max of N null Sharpes, in std units."""
    normal = NormalDist()
    upper = 1.0 - 1.0 / n_trials
    lower = 1.0 - 1.0 / (n_trials * math.e)
    return (1.0 - _EULER_MASCHERONI) * normal.inv_cdf(
        upper
    ) + _EULER_MASCHERONI * normal.inv_cdf(lower)


def deflated_sharpe(sharpe: float, n_trials: int, n_obs: int) -> float:
    """Probability the Sharpe is real after correcting for N trials.

    ``sharpe`` is annualised (as returned by :func:`compute_metrics`); it is
    converted to a per-period Sharpe before the Bailey/López de Prado test.
    The null standard error is ``1/sqrt(n_obs - 1)`` and the expected maximum
    under the null is that error times the Euler-Mascheroni approximation, so
    the result is a probability in ``[0, 1]`` (not a p-value).

    This is the simplified normal variant: it assumes zero skew, kurtosis 3
    and unit cross-trial Sharpe dispersion because the signature carries no
    skew/kurtosis/``sr_std`` inputs. The full Bailey–López de Prado correction
    adds ``-skew*SR + (kurtosis-1)/4*SR^2`` to the variance and a cross-trial
    ``sr_std`` to ``E[max]``; for fat-tailed or highly correlated trials this
    simplified probability can be optimistic, so treat it as a lower bound on
    the multiple-testing haircut.
    """
    if not isinstance(sharpe, (int, float)) or not math.isfinite(sharpe):
        return 0.0
    if n_obs < 2:
        return 0.0
    trials = max(1, int(n_trials))
    standard_error = 1.0 / math.sqrt(n_obs - 1)
    per_period = float(sharpe) / math.sqrt(_TRADING_DAYS)
    expected_max = 0.0
    if trials > 1:
        expected_max = standard_error * _expected_max_sharpe(trials)
    probability = NormalDist().cdf(
        (per_period - expected_max) / standard_error
    )
    return min(1.0, max(0.0, probability))


def compute_metrics(
    equity: list[dict], trades: list[Trade], n_trials: int = 1
) -> dict:
    """Compute return/risk metrics from an equity curve and its trades.

    If the equity series or any derived return is non-finite, the affected
    metrics are returned as ``None`` instead of propagating ``NaN``/``inf``.
    """
    values = [float(row["equity"]) for row in equity]
    finite_series = all(math.isfinite(value) for value in values)
    returns: list[float] = []
    if finite_series:
        for previous, current in zip(values, values[1:], strict=False):
            if previous > 0:
                daily = current / previous - 1.0
                if not math.isfinite(daily):
                    finite_series = False
                    break
                returns.append(daily)

    total_return: float | None = None
    if finite_series and len(values) >= 2 and values[0] > 0:
        total_return = values[-1] / values[0] - 1.0

    cagr: float | None = None
    if total_return is not None:
        periods = len(values) - 1
        ratio = values[-1] / values[0]
        if ratio > 0:
            try:
                cagr = ratio ** (_TRADING_DAYS / periods) - 1.0
            except OverflowError:
                cagr = None
        elif ratio == 0:
            cagr = -1.0
        if cagr is not None and not math.isfinite(cagr):
            cagr = None

    volatility: float | None = None
    sharpe: float | None = None
    sortino: float | None = None
    mean_return: float | None = None
    if finite_series and returns:
        mean_return = statistics.fmean(returns)
    if finite_series and len(returns) >= 2:
        dispersion = statistics.stdev(returns)
        volatility = dispersion * math.sqrt(_TRADING_DAYS)
        if dispersion > 0:
            sharpe = mean_return / dispersion * math.sqrt(_TRADING_DAYS)
    if finite_series and returns and mean_return is not None:
        downside = math.sqrt(
            sum(min(value, 0.0) ** 2 for value in returns) / len(returns)
        )
        if downside > 0:
            sortino = mean_return / downside * math.sqrt(_TRADING_DAYS)

    max_drawdown: float | None = None
    if finite_series and values:
        peak: float | None = None
        drawdown = 0.0
        for value in values:
            if peak is None or value > peak:
                peak = value
            if peak is not None and peak > 0:
                drawdown = max(drawdown, (peak - value) / peak)
        max_drawdown = drawdown

    win_rate: float | None = None
    if finite_series and returns:
        win_rate = sum(1 for value in returns if value > 0) / len(returns)

    exposure: float | None = None
    if equity:
        held = sum(
            1 for row in equity if float(row.get("shares", 0.0)) > 0
        )
        exposure = held / len(equity)

    turnover: float | None = None
    if finite_series and values:
        mean_equity = statistics.fmean(values)
        traded = sum(
            abs(trade.shares * trade.price) for trade in trades
        )
        if mean_equity > 0 and math.isfinite(traded):
            turnover = traded / mean_equity
            if not math.isfinite(turnover):
                turnover = None

    deflated: float | None = None
    if finite_series and sharpe is not None and len(returns) >= 2:
        deflated = deflated_sharpe(sharpe, n_trials, len(returns))

    return {
        "total_return": total_return,
        "cagr": cagr,
        "volatility": volatility,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "exposure": exposure,
        "turnover": turnover,
        "n_trades": len(trades),
        "deflated_sharpe": deflated,
    }


def segment_indices(
    n: int, n_splits: int = 5, embargo: int = 5, min_train: int = 120
) -> list[tuple[int, int, int]]:
    """Expanding walk-forward folds as ``(train_end, test_start, test_end)``.

    Train is always ``[0, train_end)`` and grows each fold; test is
    ``[test_start, test_end)`` and starts exactly ``embargo`` bars after the
    training window. Folds never overlap and leave the embargo untouched; the
    last fold extends to ``n`` so no trailing bars are dropped.
    """
    if n_splits < 1:
        raise ValueError("n_splits must be >= 1")
    if embargo < 0 or min_train < 0:
        raise ValueError("embargo and min_train must be >= 0")
    if n <= min_train:
        raise ValueError("not enough bars for the requested min_train")

    step = (n - min_train) // n_splits
    if step <= embargo:
        raise ValueError("not enough bars per fold after the embargo")

    folds: list[tuple[int, int, int]] = []
    for index in range(n_splits):
        train_end = min_train + index * step
        test_start = train_end + embargo
        if index == n_splits - 1:
            test_end = n
        else:
            test_end = min(n, train_end + step)
        if test_start >= test_end:
            raise ValueError("embargo leaves no test bars in a fold")
        folds.append((train_end, test_start, test_end))
    return folds


def is_oos_split(n: int, ratio: float = 0.7) -> tuple[int, int]:
    """Return ``(in_sample_end, oos_start)`` for a simple chronological split.

    No embargo is applied here; ``segment_indices`` handles the purged/embargoed
    walk-forward case. ``oos_start`` equals ``in_sample_end`` so callers can
    slice ``[:in_sample_end]`` and ``[oos_start:]`` directly.
    """
    if n < 2:
        raise ValueError("n must be >= 2")
    if not 0 < ratio < 1:
        raise ValueError("ratio must be in (0, 1)")
    split = int(n * ratio)
    split = min(max(split, 1), n - 1)
    return (split, split)
