"""Signal list API."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.signal import Signal

router = APIRouter(
    prefix="/signals",
    tags=["signals"],
    dependencies=[Depends(get_current_user)],
)


def _as_utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _summary(row: Signal) -> dict:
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


@router.get("")
def list_signals(
    limit: int = Query(default=20, ge=1, le=100),
    h=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = (
        db.query(Signal)
        .order_by(Signal.created_at.desc(), Signal.id.desc())
        .limit(limit)
        .all()
    )
    return {"signals": [_summary(row) for row in rows]}
