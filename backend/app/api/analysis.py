"""Thesis analysis API endpoints."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.analysis.context import ContextError
from app.analysis.pipeline import AnalysisError, run_analysis
from app.api.deps import get_current_user, get_db
from app.llm.client import LLMClient, LLMError, LLMNotConfigured
from app.models.thesis import Thesis
from app.models.user import User
from app.services.audit import record_audit

router = APIRouter(
    prefix="/analysis",
    tags=["analysis"],
    dependencies=[Depends(get_current_user)],
)


class RunIn(BaseModel):
    symbol: str


def get_llm(db: Session = Depends(get_db)) -> LLMClient:
    return LLMClient.from_settings(db)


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
        reward_risk = (target - entry) / (entry - stop)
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


@router.post("/run")
def run_analysis_endpoint(
    body: RunIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
) -> dict:
    symbol = body.symbol.strip().upper()
    if not symbol:
        raise HTTPException(status_code=422, detail="Symbol is required")

    try:
        with llm as active:
            result = run_analysis(db, symbol, active)
    except LLMNotConfigured as exc:
        raise HTTPException(
            status_code=422, detail="LLM not configured"
        ) from exc
    except ContextError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (AnalysisError, LLMError) as exc:
        raise HTTPException(
            status_code=502, detail="Analysis failed"
        ) from exc

    row = db.get(Thesis, result.thesis_id)
    if row is None:
        raise HTTPException(status_code=502, detail="Analysis failed")
    detail = _detail(row)
    record_audit(
        db,
        actor=h.username,
        action="analysis.run",
        detail={
            "thesis_id": row.id,
            "symbol": row.symbol,
            "action": row.action,
            "gate_status": row.gate_status,
        },
    )
    return detail


@router.get("/theses")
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


@router.get("/theses/{thesis_id}")
def get_thesis(
    thesis_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.get(Thesis, thesis_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Thesis not found")
    return _detail(row)
