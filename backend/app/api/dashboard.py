"""Dashboard summary and manual scheduler endpoints."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.core.locks import LockBusy
from app.models.audit import AuditEvent
from app.models.notification import Notification
from app.models.user import User
from app.models.watchlist import WatchlistItem
from app.services.scheduler import DAILY_CYCLE_JOB_ID, cycle_lock, run_daily_cycle
from app.services.secrets_store import SecretsStore
from app.services.settings_status import llm_configured

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
scheduler_router = APIRouter(prefix="/scheduler", tags=["scheduler"])


def _as_utc_iso(value: datetime | None) -> str | None:
    """Serialize a datetime, assuming UTC when SQLite drops the timezone."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


_CYCLE_ACTIONS = ("cycle.run", "cycle.skipped", "cycle.stub")


def _last_cycle_at(last_cycle: AuditEvent | None) -> str | None:
    """Prefer the exact ISO timestamp stored in the audit detail."""
    if last_cycle is None:
        return None
    try:
        detail = json.loads(last_cycle.detail_json or "{}")
        ran_at = detail.get("ran_at") if isinstance(detail, dict) else None
        if isinstance(ran_at, str):
            return _as_utc_iso(datetime.fromisoformat(ran_at))
    except (TypeError, ValueError):
        logger.warning("Could not parse cycle audit detail", exc_info=True)
    return _as_utc_iso(last_cycle.created_at)


def _check_db(db: Session) -> None:
    """Fail fast when the database is unreachable (degraded mode)."""
    db.execute(text("SELECT 1"))


@router.get("/summary", response_model=dict)
def get_summary(
    request: Request,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict | JSONResponse:
    try:
        _check_db(db)
    except Exception:  # noqa: BLE001 - degrade, never report fake healthy zeros
        logger.exception("Database check failed for the dashboard summary")
        return JSONResponse(
            status_code=503,
            content={
                "api": "degraded",
                "db": "error",
                "detail": "La base de datos no respondió.",
            },
        )

    store = SecretsStore(db)

    provider = base_url = model = api_key = None
    telegram_token = telegram_chat_id = None
    try:
        provider = store.get("llm.provider")
        base_url = store.get("llm.base_url")
        model = store.get("llm.model")
        api_key = store.get("llm.api_key")
        telegram_token = store.get("telegram.token")
        telegram_chat_id = store.get("telegram.chat_id")
    except SQLAlchemyError:
        logger.exception("Could not read settings for the dashboard summary")
        provider = base_url = model = api_key = None
        telegram_token = telegram_chat_id = None

    last_cycle = None
    try:
        last_cycle = (
            db.query(AuditEvent)
            .filter(AuditEvent.action.in_(_CYCLE_ACTIONS))
            .order_by(AuditEvent.id.desc())
            .first()
        )
    except SQLAlchemyError:
        logger.exception("Could not read the audit log for the dashboard summary")

    next_run_at: str | None = None
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None and scheduler.running:
        job = scheduler.get_job(DAILY_CYCLE_JOB_ID)
        if job is not None and job.next_run_time is not None:
            next_run_at = job.next_run_time.isoformat()

    watchlist_count = 0
    try:
        watchlist_count = db.query(WatchlistItem).count()
    except SQLAlchemyError:
        logger.exception("Could not count the watchlist for the dashboard")

    alerts_today = 0
    unread_alerts = 0
    try:
        tz = ZoneInfo(settings.app_tz)
        local_today = datetime.now(tz).date()
        local_start = datetime.combine(local_today, time.min, tzinfo=tz)
        local_end = local_start + timedelta(days=1)
        start = local_start.astimezone(UTC).replace(tzinfo=None)
        end = local_end.astimezone(UTC).replace(tzinfo=None)
        alerts_today = int(
            db.query(func.count(func.distinct(Notification.signal_id)))
            .filter(
                Notification.channel == "inapp",
                Notification.signal_id > 0,
                ~Notification.dedupe_key.like("report:%"),
                Notification.created_at >= start,
                Notification.created_at < end,
            )
            .scalar()
            or 0
        )
        unread_alerts = int(
            db.query(func.count(func.distinct(Notification.signal_id)))
            .filter(
                Notification.channel == "inapp",
                Notification.signal_id > 0,
                ~Notification.dedupe_key.like("report:%"),
                Notification.read_at.is_(None),
            )
            .scalar()
            or 0
        )
    except SQLAlchemyError:
        logger.exception("Could not count alerts for the dashboard")

    return {
        "api": "ok",
        "llm_configured": llm_configured(provider, base_url, model, api_key),
        "telegram_configured": bool(telegram_token and telegram_chat_id),
        "watchlist_count": watchlist_count,
        "last_cycle_at": _last_cycle_at(last_cycle),
        "alerts_today": alerts_today,
        "unread_alerts": unread_alerts,
        "next_run_at": next_run_at,
    }


@scheduler_router.post("/run-now", response_model=dict)
def run_now(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not cycle_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A cycle is already running")
    try:
        return run_daily_cycle(db, actor=h.username, trigger="manual")
    except LockBusy as exc:
        raise HTTPException(
            status_code=409, detail="A cycle is already running"
        ) from exc
    finally:
        cycle_lock.release()
