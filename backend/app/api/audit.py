import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.audit import AuditEvent
from app.models.user import User

router = APIRouter(prefix="/api/audit", tags=["audit"])


class AuditEventOut(BaseModel):
    id: int
    actor: str
    action: str
    detail: dict
    created_at: str | None


def _as_utc_iso(value: datetime | None) -> str | None:
    """Serialize a datetime, assuming UTC when SQLite drops the timezone."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _parse_detail(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


@router.get("", response_model=list[AuditEventOut])
def get_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditEventOut]:
    items = db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit).all()
    return [
        AuditEventOut(
            id=item.id,
            actor=item.actor,
            action=item.action,
            detail=_parse_detail(item.detail_json),
            created_at=_as_utc_iso(item.created_at),
        )
        for item in items
    ]
