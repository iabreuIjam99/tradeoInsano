"""Thesis analysis API endpoints."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.alerts.service import process_thesis
from app.alerts.telegram import TelegramNotifier
from app.analysis.context import ContextError
from app.analysis.pipeline import AnalysisError, run_analysis
from app.api.deps import get_current_user, get_db
from app.llm.client import LLMClient, LLMError, LLMNotConfigured
from app.llm.usage import (
    get_analysis_settings_full,
    set_analysis_settings,
)
from app.mesa.service import analysis_coverage
from app.models.backtest import BacktestRun
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.models.user import User
from app.services.audit import record_audit
from app.theses.graph import position_outcome, thesis_graph
from app.vision.service import (
    VisionSession,
    vision_audit_event,
    vision_gate_required,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/analysis",
    tags=["analysis"],
    dependencies=[Depends(get_current_user)],
)
alias_router = APIRouter(
    tags=["analysis"],
    dependencies=[Depends(get_current_user)],
)


class RunIn(BaseModel):
    symbol: str
    backtest_run_id: int | None = None


class AnalysisSettingsIn(BaseModel):
    symbols_per_cycle: int | None = Field(default=None, ge=1, le=50)
    cache_days: int | None = Field(default=None, ge=0, le=30)
    daily_token_limit: int | None = Field(
        default=None, ge=0, le=1_000_000_000
    )
    price_input_per_1k: float | None = Field(default=None, ge=0)
    price_output_per_1k: float | None = Field(default=None, ge=0)
    model_config = ConfigDict(extra="forbid")


def get_llm(db: Session = Depends(get_db)) -> Iterator[LLMClient]:
    """Yield a configured client and always close it after the request."""
    llm = LLMClient.from_settings(db)
    try:
        yield llm
    finally:
        llm.close()


def get_notifier(db: Session = Depends(get_db)):
    """Yield the Telegram notifier (or None) and close it in finally."""
    notifier = TelegramNotifier.from_settings(db)
    try:
        yield notifier
    finally:
        if notifier is not None:
            notifier.close()


def get_vision_session(
    db: Session = Depends(get_db),
) -> Iterator[VisionSession]:
    """Yield one vision session per request and always close it."""
    session = VisionSession(db)
    try:
        yield session
    finally:
        session.close()


def _vision_gate_required(session: VisionSession) -> bool:
    """Never gate a buy on vision when the model cannot accept images."""
    return vision_gate_required(session)


def _record_vision_audit(
    db: Session,
    actor: str,
    session: VisionSession,
    configured: bool,
    symbol: str,
    result: dict | None,
) -> None:
    """Audit the manual run's vision attempt; never persists provider data."""
    if not configured:
        record_audit(
            db,
            actor=actor,
            action="vision.skipped",
            detail={"reason": "not_configured"},
        )
        return
    event = vision_audit_event(session, result, symbol=symbol)
    if event is None:
        return
    action, detail = event
    record_audit(db, actor=actor, action=action, detail=detail)


def _json_obj(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(raw: str | None) -> list:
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


def _detail(row: Thesis) -> dict:
    entry = float(row.entry)
    stop = float(row.stop)
    target = float(row.target)
    reward_risk = None
    if entry > stop:
        candidate = (target - entry) / (entry - stop)
        if math.isfinite(candidate):
            reward_risk = candidate
    backtest = (
        _json_obj(row.backtest_metrics_json)
        if row.backtest_metrics_json
        else None
    )
    return {
        "id": row.id,
        "symbol": row.symbol,
        "action": row.action,
        "confidence": row.confidence,
        "entry": entry,
        "stop": stop,
        "target": target,
        "horizon_days": row.horizon_days,
        "thesis": row.thesis_text,
        "evidence": _json_list(row.evidence_json),
        "risks": _json_list(row.risks_json),
        "agent_outputs": _json_obj(row.agent_outputs_json),
        "gate_status": row.gate_status,
        "gate_reasons": _json_list(row.gate_reasons_json),
        "model": row.model,
        "usage": _json_obj(row.usage_json),
        "created_at": _as_utc_iso(row.created_at),
        "rr": reward_risk,
        "as_of": row.as_of,
        "stale": row.stale,
        "reference_close": row.reference_close,
        "atr14": row.atr14,
        "backtest_run_id": row.backtest_run_id,
        "backtest": backtest,
        "backtest_notes": (
            "Los folds son out-of-sample de una estrategia fija (sin "
            "reentrenar); n_trials es el catálogo de estrategias, no una "
            "búsqueda del usuario."
        ),
        "context_hash": row.context_hash,
    }


def _summary(row: Thesis) -> dict:
    return {
        "id": row.id,
        "symbol": row.symbol,
        "action": row.action,
        "confidence": row.confidence,
        "gate_status": row.gate_status,
        "created_at": _as_utc_iso(row.created_at),
        "entry": row.entry,
        "stop": row.stop,
        "target": row.target,
    }


def _signal_payload(row: Signal) -> dict:
    return {
        "id": row.id,
        "thesis_id": row.thesis_id,
        "symbol": row.symbol,
        "action": row.action,
        "entry": row.entry,
        "stop": row.stop,
        "target": row.target,
        "confidence": row.confidence,
        "size_qty": row.size_qty,
        "risk_dollars": row.risk_dollars,
        "dedupe_key": row.dedupe_key,
        "status": row.status,
        "created_at": _as_utc_iso(row.created_at),
    }


def _position_payload(row: PaperPosition) -> dict:
    return {
        "id": row.id,
        "symbol": row.symbol,
        "quantity": row.quantity,
        "entry_price": row.entry_price,
        "stop": row.stop,
        "target": row.target,
        "thesis_id": row.thesis_id,
        "signal_id": row.signal_id,
        "status": row.status,
        "entry_date": (
            row.entry_date.isoformat() if row.entry_date else None
        ),
    }


def _notification_payload(row) -> dict:
    return {
        "id": row.id,
        "signal_id": row.signal_id,
        "channel": row.channel,
        "title": row.title,
        "body": row.body,
        "priority": row.priority,
        "status": row.status,
        "created_at": _as_utc_iso(row.created_at),
        "read_at": _as_utc_iso(row.read_at),
    }


def _latest_signal(db: Session, thesis_id: int) -> Signal | None:
    return (
        db.query(Signal)
        .filter(Signal.thesis_id == thesis_id)
        .order_by(Signal.created_at.desc(), Signal.id.desc())
        .first()
    )


def _latest_position(db: Session, thesis_id: int) -> PaperPosition | None:
    return (
        db.query(PaperPosition)
        .filter(PaperPosition.thesis_id == thesis_id)
        .order_by(
            PaperPosition.created_at.desc(), PaperPosition.id.desc()
        )
        .first()
    )


def _detail_signal(
    db: Session, thesis_id: int, position: PaperPosition | None
) -> Signal | None:
    """Prefer the signal that actually opened the position.

    A position can outlive later signals for the same thesis, so using the
    position's ``signal_id`` keeps the detail coherent with the outcome.
    Falls back to the latest thesis signal when the position has none.
    """
    if position is not None and position.signal_id is not None:
        signal = db.get(Signal, position.signal_id)
        if signal is not None:
            return signal
    return _latest_signal(db, thesis_id)


def _chart_vision(row: Thesis) -> dict | None:
    for item in _json_list(row.evidence_json):
        if isinstance(item, dict) and item.get("kind") == "chart_vision":
            return item
    return None


@router.get("/settings")
def get_analysis_settings_endpoint(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Current rotation/cache/cost configuration (no secrets)."""
    return get_analysis_settings_full(db)


@router.put("/settings")
def put_analysis_settings_endpoint(
    body: AnalysisSettingsIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Validate and persist a partial settings update."""
    values = body.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(
            status_code=422, detail="At least one setting is required"
        )
    try:
        settings = set_analysis_settings(db, values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_audit(
        db,
        actor=h.username,
        action="analysis.settings.updated",
        detail=dict(values),
    )
    return settings


@router.get("/coverage")
def get_analysis_coverage(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Watchlist coverage by thesis and the next symbols to analyze."""
    return analysis_coverage(db)


@router.post("/run")
def run_analysis_endpoint(
    body: RunIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
    notifier=Depends(get_notifier),
    vision_session: VisionSession = Depends(get_vision_session),
) -> dict:
    symbol = body.symbol.strip().upper()
    if not symbol:
        raise HTTPException(status_code=422, detail="Symbol is required")

    if body.backtest_run_id is not None:
        run = db.get(BacktestRun, body.backtest_run_id)
        if run is None:
            raise HTTPException(
                status_code=422, detail="Backtest run not found"
            )
        if run.symbol != symbol:
            raise HTTPException(
                status_code=422,
                detail="Backtest run does not match the analyzed symbol",
            )

    vision_configured = bool(vision_session.stats.get("configured"))
    observed: dict = {}

    def observe(db_, symbol_):
        result = vision_session.observe(db_, symbol_)
        if isinstance(result, dict):
            observed["result"] = result
        return result

    try:
        try:
            # ``get_llm`` owns the client lifecycle (yield + finally).
            result = run_analysis(
                db,
                symbol,
                llm,
                backtest_run_id=body.backtest_run_id,
                vision=observe if vision_configured else None,
                vision_required=(
                    _vision_gate_required(vision_session)
                    if vision_configured
                    else False
                ),
            )
        except LLMNotConfigured as exc:
            raise HTTPException(
                status_code=422, detail="LLM not configured"
            ) from exc
        except ContextError as exc:
            raise HTTPException(
                status_code=404, detail=str(exc)
            ) from exc
        except (AnalysisError, LLMError) as exc:
            raise HTTPException(
                status_code=502, detail="Analysis failed"
            ) from exc

        row = db.get(Thesis, result.thesis_id)
        if row is None:
            raise HTTPException(status_code=502, detail="Analysis failed")
        if result.cached:
            # The first run already processed this thesis. Reprocessing it
            # would open a paper position at a stale reference close (or send
            # a fresh alert after the original position closed), so only read
            # back the persisted signal/position for the response.
            signal = _latest_signal(db, row.id)
            position = _latest_position(db, row.id)
            notifications = []
        else:
            processed = process_thesis(db, row, notifier=notifier)
            signal = processed["signal"]
            position = processed["position"]
            notifications = processed["notifications"]

        detail = _detail(row)
        detail["cached"] = result.cached
        detail["signal"] = (
            _signal_payload(signal) if signal is not None else None
        )
        detail["position"] = (
            _position_payload(position) if position is not None else None
        )
        detail["notifications"] = [
            _notification_payload(item) for item in notifications
        ]
        record_audit(
            db,
            actor=h.username,
            action="analysis.run",
            detail={
                "thesis_id": row.id,
                "symbol": row.symbol,
                "action": row.action,
                "gate_status": row.gate_status,
                "signal_id": signal.id if signal is not None else None,
            },
        )
        if signal is not None and not result.cached:
            record_audit(
                db,
                actor=h.username,
                action="signal.created",
                detail={
                    "signal_id": signal.id,
                    "thesis_id": row.id,
                    "symbol": signal.symbol,
                },
            )
        return detail
    finally:
        # The observation already happened even if synthesis/processing failed:
        # never lose the audit event. Auditing must not mask the response.
        try:
            _record_vision_audit(
                db,
                h.username,
                vision_session,
                vision_configured,
                symbol,
                observed.get("result"),
            )
        except Exception:  # noqa: BLE001 - audit must not mask the outcome
            db.rollback()
            logger.warning("Could not record vision audit", exc_info=True)


@router.get("/theses")
@alias_router.get("/theses")
def list_theses(
    limit: int = Query(default=20, ge=1, le=100),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = (
        db.query(Thesis)
        .order_by(Thesis.created_at.desc(), Thesis.id.desc())
        .limit(limit)
        .all()
    )
    return {"theses": [_summary(row) for row in rows]}


@router.get("/theses/graph")
@alias_router.get("/theses/graph")
def get_thesis_graph(
    limit: int = Query(default=20, ge=1, le=100),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return the read-only mission -> thesis -> result graph."""
    return thesis_graph(db, limit=limit)


@router.get("/theses/{thesis_id}")
@alias_router.get("/theses/{thesis_id}")
def get_thesis(
    thesis_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.get(Thesis, thesis_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Thesis not found")
    detail = _detail(row)
    position = _latest_position(db, row.id)
    signal = _detail_signal(db, row.id, position)
    detail["signal"] = _signal_payload(signal) if signal is not None else None
    detail["position"] = (
        _position_payload(position) if position is not None else None
    )
    detail["outcome"] = (
        position_outcome(db, position) if position is not None else None
    )
    detail["chart_vision"] = _chart_vision(row)
    return detail
