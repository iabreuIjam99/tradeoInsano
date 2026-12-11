"""Backtest persistence and API endpoints."""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.backtest import (
    ENGINE_VERSION,
    STRATEGIES,
    BacktestConfig,
    BuyAndHold,
    compute_metrics,
    describe_strategies,
    get_strategy,
    is_oos_split,
    required_bars,
    run_backtest,
    segment_indices,
)
from app.models.backtest import BacktestRun
from app.models.bar import Bar
from app.models.user import User
from app.services.audit import record_audit

router = APIRouter(prefix="/backtest", tags=["backtest"])

_MIN_BARS = 250
_SUMMARY_METRICS = ("total_return", "sharpe", "max_drawdown")


class RunIn(BaseModel):
    symbol: str
    strategy: str
    params: dict[str, object] | None = None
    initial_cash: float = 10_000.0


def _json_obj(raw: str | None) -> dict[str, object]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(raw: str | None) -> list[object]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _as_utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _json_safe(value: object) -> object:
    """Recursively replace non-finite floats with None for strict JSON."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _load_bars(db: Session, symbol: str) -> list[dict]:
    rows = (
        db.query(Bar)
        .filter(Bar.symbol == symbol)
        .order_by(Bar.date.asc())
        .all()
    )
    return [
        {
            "date": row.date,
            "open": row.open,
            "high": row.high,
            "low": row.low,
            "close": row.close,
            "volume": row.volume,
        }
        for row in rows
    ]


def _equity_payload(equity: list[dict]) -> list[dict]:
    payload: list[dict] = []
    for row in equity:
        value = row["date"]
        serialized = value.isoformat() if isinstance(value, date) else str(value)
        payload.append(
            {
                "date": serialized,
                "equity": float(row["equity"]),
                "cash": float(row["cash"]),
                "shares": float(row["shares"]),
                "close": float(row["close"]),
            }
        )
    return payload


def _trades_for(rows: list[dict], trades: list) -> list:
    dates = {row["date"] for row in rows}
    return [trade for trade in trades if trade.date in dates]


def _metrics_from_blob(blob: dict[str, object]) -> dict:
    metrics = blob.get("metrics")
    return metrics if isinstance(metrics, dict) else {}


def _detail(row: BacktestRun) -> dict:
    blob = _json_obj(row.metrics_json)
    metrics = _metrics_from_blob(blob)
    is_metrics = blob.get("is_metrics")
    oos_metrics = blob.get("oos_metrics")
    config = blob.get("config")
    benchmark = (
        _json_obj(row.benchmark_json) if row.benchmark_json else None
    )
    return {
        "id": row.id,
        "symbol": row.symbol,
        "strategy": row.strategy,
        "params": _json_obj(row.params_json),
        "initial_cash": row.initial_cash,
        "data_hash": row.data_hash,
        "created_at": _as_utc_iso(row.created_at),
        "config": config if isinstance(config, dict) else {},
        "n_trials": blob.get("n_trials"),
        "engine_version": blob.get("engine_version"),
        "metrics": metrics,
        "is_metrics": is_metrics if isinstance(is_metrics, dict) else {},
        "oos_metrics": oos_metrics if isinstance(oos_metrics, dict) else {},
        "segments": _json_list(row.segments_json),
        "benchmark": benchmark,
        "equity": _json_list(row.equity_json),
        "trades_count": int(metrics.get("n_trades", 0) or 0),
    }


def _summary(row: BacktestRun) -> dict:
    metrics = _metrics_from_blob(_json_obj(row.metrics_json))
    return {
        "id": row.id,
        "symbol": row.symbol,
        "strategy": row.strategy,
        "params": _json_obj(row.params_json),
        "created_at": _as_utc_iso(row.created_at),
        "data_hash": row.data_hash,
        "metrics": {
            key: metrics.get(key) for key in _SUMMARY_METRICS
        },
    }


def _get_run_or_404(db: Session, run_id: int) -> BacktestRun:
    row = db.get(BacktestRun, run_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Backtest run not found")
    return row


@router.get("/strategies")
def get_strategies(
    h: User = Depends(get_current_user),
) -> dict:
    return {"strategies": describe_strategies()}


@router.post("/run")
def run_new_backtest(
    body: RunIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    symbol = body.symbol.strip().upper()
    if not symbol:
        raise HTTPException(status_code=422, detail="Symbol is required")

    bars = _load_bars(db, symbol)
    if len(bars) < _MIN_BARS:
        raise HTTPException(
            status_code=404,
            detail=f"Not enough bars for {symbol} (need {_MIN_BARS})",
        )

    try:
        strategy = get_strategy(body.strategy, body.params)
        params = dict(strategy.params)
        needed = required_bars(body.strategy, params)
        if len(bars) < needed:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Not enough bars for {symbol}: {body.strategy} needs "
                    f"at least {needed} bars to cover its warmup"
                ),
            )
        config = BacktestConfig(initial_cash=body.initial_cash)
        result = run_backtest(symbol, bars, strategy, config)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    n_trials = len(STRATEGIES)
    equity = result.equity
    trades = result.trades
    metrics = compute_metrics(equity, trades, n_trials=n_trials)

    in_sample_end, oos_start = is_oos_split(len(equity))
    is_rows = equity[:in_sample_end]
    oos_rows = equity[oos_start:]
    is_metrics = compute_metrics(
        is_rows, _trades_for(is_rows, trades), n_trials=n_trials
    )
    oos_base = (
        float(equity[oos_start - 1]["equity"]) if oos_start > 0 else None
    )
    oos_metrics = compute_metrics(
        oos_rows,
        _trades_for(oos_rows, trades),
        n_trials=n_trials,
        base_equity=oos_base,
    )

    segments: list[dict] = []
    for train_end, test_start, test_end in segment_indices(len(equity)):
        rows = equity[test_start:test_end]
        base = (
            float(equity[test_start - 1]["equity"])
            if test_start > 0
            else None
        )
        segments.append(
            {
                "train_end": train_end,
                "start": test_start,
                "end": test_end,
                "metrics": compute_metrics(
                    rows,
                    _trades_for(rows, trades),
                    n_trials=n_trials,
                    base_equity=base,
                ),
            }
        )

    benchmark = None
    spy_bars = _load_bars(db, "SPY")
    first_date = bars[0]["date"]
    last_date = bars[-1]["date"]
    spy_bars = [
        bar for bar in spy_bars if first_date <= bar["date"] <= last_date
    ]
    if len(spy_bars) >= 2:
        benchmark_config = BacktestConfig(
            initial_cash=float(config.initial_cash),
            commission_bps=config.commission_bps,
            spread_bps=config.spread_bps,
            slippage_bps=config.slippage_bps,
            max_position_pct=1.0,
            rebalance_threshold_pct=1.0,
        )
        try:
            spy_result = run_backtest(
                "SPY", spy_bars, BuyAndHold(), benchmark_config
            )
            benchmark = {
                "strategy": "buy_and_hold",
                "max_position_pct": benchmark_config.max_position_pct,
                "rebalance_threshold_pct": (
                    benchmark_config.rebalance_threshold_pct
                ),
                "metrics": compute_metrics(
                    spy_result.equity,
                    spy_result.trades,
                    n_trials=n_trials,
                ),
            }
        except ValueError:
            benchmark = None

    safe_metrics = _json_safe(
        {
            "metrics": metrics,
            "is_metrics": is_metrics,
            "oos_metrics": oos_metrics,
            # Metadata lives inside metrics_json so the persisted schema is
            # unchanged: the config used for the run, the trial count for the
            # deflated Sharpe and the engine generation behind the hash.
            "config": asdict(config),
            "n_trials": n_trials,
            "engine_version": ENGINE_VERSION,
        }
    )
    safe_segments = _json_safe(segments)
    safe_equity = _json_safe(_equity_payload(equity))
    safe_benchmark = _json_safe(benchmark)
    row = BacktestRun(
        symbol=symbol,
        strategy=body.strategy,
        params_json=json.dumps(
            _json_safe(params), sort_keys=True, allow_nan=False, default=str
        ),
        initial_cash=float(config.initial_cash),
        data_hash=result.data_hash,
        metrics_json=json.dumps(
            safe_metrics, allow_nan=False, default=str
        ),
        segments_json=json.dumps(
            safe_segments, allow_nan=False, default=str
        ),
        equity_json=json.dumps(
            safe_equity, allow_nan=False, default=str
        ),
        benchmark_json=(
            json.dumps(safe_benchmark, allow_nan=False, default=str)
            if safe_benchmark is not None
            else None
        ),
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    detail = _detail(row)
    record_audit(
        db,
        actor=h.username,
        action="backtest.run",
        detail={
            "id": row.id,
            "symbol": symbol,
            "strategy": body.strategy,
            "data_hash": result.data_hash,
        },
    )
    return detail


@router.get("/runs")
def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = (
        db.query(BacktestRun)
        .order_by(BacktestRun.id.desc())
        .limit(limit)
        .all()
    )
    return {"runs": [_summary(row) for row in rows]}


@router.get("/runs/{run_id}")
def get_run(
    run_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _detail(_get_run_or_404(db, run_id))


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(
    run_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    row = _get_run_or_404(db, run_id)
    symbol = row.symbol
    db.delete(row)
    db.commit()
    record_audit(
        db,
        actor=h.username,
        action="backtest.deleted",
        detail={"id": run_id, "symbol": symbol},
    )
