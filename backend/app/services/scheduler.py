"""Scheduler for the daily investment cycle."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.analysis.context import ContextError
from app.analysis.pipeline import AnalysisError, run_analysis
from app.core.config import settings
from app.data.market import sync_watchlist
from app.llm.client import LLMClient, LLMError, LLMNotConfigured
from app.models.watchlist import WatchlistItem
from app.services.audit import record_audit

logger = logging.getLogger(__name__)

DAILY_CYCLE_JOB_ID = "daily_cycle"
_MAX_SYMBOLS = 3

# Shared by the scheduled job and the manual endpoint so two cycles can never
# overlap in the same backend process.
cycle_lock = threading.Lock()


def _safe_error(exc: Exception) -> str:
    """Return a category/message we own; never a provider payload."""
    if isinstance(exc, (LLMError, AnalysisError, ContextError)):
        return str(exc) or type(exc).__name__
    return "unexpected error"


def _analyze_symbols(
    db: Session,
    llm,
    *,
    actor: str,
    trigger: str,
    ran_at: str,
) -> dict:
    try:
        sync_results = sync_watchlist(db)
    except Exception:  # noqa: BLE001 - sync must not abort the whole cycle
        logger.warning("Watchlist sync failed before the daily cycle")
        sync_results = []

    symbols = [
        row[0]
        for row in db.query(WatchlistItem.symbol)
        .order_by(WatchlistItem.symbol)
        .limit(_MAX_SYMBOLS)
        .all()
    ]

    results: list[dict] = []
    for symbol in symbols:
        try:
            thesis = run_analysis(db, symbol, llm)
            detail = {
                "symbol": symbol,
                "thesis_id": thesis.thesis_id,
                "gate_status": thesis.gate_status,
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - one symbol must not abort
            detail = {
                "symbol": symbol,
                "thesis_id": None,
                "gate_status": None,
                "error": _safe_error(exc),
            }
        record_audit(db, actor=actor, action="cycle.run", detail=detail)
        results.append(detail)

    return {
        "ran_at": ran_at,
        "status": "completed",
        "trigger": trigger,
        "symbols": results,
        "analyzed": sum(1 for item in results if item["thesis_id"] is not None),
        "errors": sum(1 for item in results if item["error"] is not None),
        "sync_errors": [
            {"symbol": item.symbol, "error": item.error}
            for item in sync_results
            if item.error
        ],
    }


def run_daily_cycle(
    db: Session,
    actor: str = "scheduler",
    trigger: str = "scheduled",
    llm=None,
) -> dict:
    """Sync the watchlist, analyze up to three symbols and audit the outcome."""
    ran_at = datetime.now(UTC).isoformat()

    if llm is None:
        try:
            client = LLMClient.from_settings(db)
        except LLMNotConfigured:
            detail = {
                "ran_at": ran_at,
                "trigger": trigger,
                "reason": "llm_not_configured",
            }
            record_audit(
                db, actor=actor, action="cycle.skipped", detail=detail
            )
            return {
                **detail,
                "status": "skipped",
                "symbols": [],
                "analyzed": 0,
                "errors": 0,
            }
        with client as active:
            return _analyze_symbols(
                db,
                active,
                actor=actor,
                trigger=trigger,
                ran_at=ran_at,
            )

    return _analyze_symbols(
        db, llm, actor=actor, trigger=trigger, ran_at=ran_at
    )


def _scheduled_cycle() -> None:
    """Entry point used by APScheduler; owns its own DB session."""
    if not cycle_lock.acquire(blocking=False):
        logger.warning("Skipping scheduled cycle: another cycle is running")
        return

    try:
        from app.core.db import SessionLocal

        db = SessionLocal()
        try:
            run_daily_cycle(db, actor="scheduler", trigger="scheduled")
        except Exception:  # noqa: BLE001 - a failed cycle must not kill the scheduler
            logger.exception("Scheduled daily cycle failed")
        finally:
            db.close()
    finally:
        cycle_lock.release()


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
        misfire_grace_time=3600,
        coalesce=True,
    )
    return scheduler
