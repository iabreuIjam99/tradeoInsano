"""Scheduler stub for the daily investment cycle."""

import logging
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.audit import record_audit

logger = logging.getLogger(__name__)

DAILY_CYCLE_JOB_ID = "daily_cycle"


def run_daily_cycle(db: Session) -> dict:
    """Run the (stubbed) daily cycle and record it in the audit log."""
    ran_at = datetime.now(UTC).isoformat()
    record_audit(
        db,
        actor="scheduler",
        action="cycle.stub",
        detail={"ran_at": ran_at, "status": "stub"},
    )
    return {"ran_at": ran_at, "status": "stub"}


def _scheduled_cycle() -> None:
    """Entry point used by APScheduler; owns its own DB session."""
    from app.core.db import SessionLocal

    db = SessionLocal()
    try:
        run_daily_cycle(db)
    except Exception:  # noqa: BLE001 - a failed cycle must not kill the scheduler
        logger.exception("Scheduled daily cycle failed")
    finally:
        db.close()


def build_scheduler() -> BackgroundScheduler:
    """Build the scheduler with the Mon-Fri 18:15 daily cycle job."""
    scheduler = BackgroundScheduler(timezone=ZoneInfo(settings.app_tz))
    scheduler.add_job(
        _scheduled_cycle,
        trigger="cron",
        day_of_week="mon-fri",
        hour=18,
        minute=15,
        id=DAILY_CYCLE_JOB_ID,
        replace_existing=True,
    )
    return scheduler
