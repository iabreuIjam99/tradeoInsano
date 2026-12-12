"""Alert notifications and settings API."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.alerts.service import get_alert_settings, set_alert_settings
from app.api.deps import get_current_user, get_db
from app.models.notification import Notification
from app.services.audit import record_audit

router = APIRouter(
    prefix="/alerts",
    tags=["alerts"],
    dependencies=[Depends(get_current_user)],
)


class AlertSettingsIn(BaseModel):
    enabled: bool | None = None
    max_per_day: int | None = Field(default=None, ge=0, le=100)
    cooldown_days: int | None = Field(default=None, ge=0, le=365)
    analysis_enabled: bool | None = None
    signals_enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


def _as_utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _summary(row: Notification) -> dict:
    return {
        "id": row.id,
        "signal_id": row.signal_id,
        "channel": row.channel,
        "title": row.title,
        "body": row.body,
        "priority": row.priority,
        "dedupe_key": row.dedupe_key,
        "status": row.status,
        "created_at": _as_utc_iso(row.created_at),
        "read_at": _as_utc_iso(row.read_at),
    }


@router.get("")
def list_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    h=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = (
        db.query(Notification)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .all()
    )
    return {"notifications": [_summary(row) for row in rows]}


@router.post("/read-all")
def read_all(
    h=Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    rows = (
        db.query(Notification)
        .filter(Notification.read_at.is_(None))
        .all()
    )
    now = datetime.now(UTC)
    for row in rows:
        row.read_at = now
    if rows:
        db.commit()
    return {"updated": len(rows)}


@router.post("/{notification_id}/read")
def read_notification(
    notification_id: int,
    h=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.get(Notification, notification_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if row.read_at is None:
        row.read_at = datetime.now(UTC)
        db.commit()
    return {"ok": True}


@router.get("/settings")
def get_settings(
    h=Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return get_alert_settings(db)


@router.put("/settings")
def put_settings(
    body: AlertSettingsIn,
    h=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    values = body.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(
            status_code=422, detail="At least one setting is required"
        )
    settings = set_alert_settings(db, values)
    record_audit(
        db,
        actor=h.username,
        action="alerts.settings.updated",
        detail=values,
    )
    return settings
