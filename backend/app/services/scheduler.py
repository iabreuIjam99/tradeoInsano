"""Scheduler for the daily investment cycle."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.alerts.service import process_thesis
from app.alerts.telegram import TelegramNotifier
from app.analysis.context import ContextError
from app.analysis.pipeline import AnalysisError, run_analysis
from app.core.config import settings
from app.core.timeutils import today_local
from app.data.market import sync_watchlist
from app.llm.client import LLMClient, LLMError, LLMNotConfigured
from app.models.paper import PaperPosition
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.portfolio.service import latest_price_details, mark_and_close
from app.reports.engine import generate_report
from app.reports.snapshots import snapshot_equity
from app.services.audit import record_audit

logger = logging.getLogger(__name__)

DAILY_CYCLE_JOB_ID = "daily_cycle"
_MAX_SYMBOLS = 3
_UNSET = object()

# Shared by the scheduled job and the manual endpoint so two cycles can never
# overlap in the same backend process.
cycle_lock = threading.Lock()


def _safe_error(exc: Exception) -> str:
    """Return a category/message we own; never a provider payload."""
    if isinstance(exc, (LLMError, AnalysisError, ContextError)):
        return str(exc) or type(exc).__name__
    return "unexpected error"


def _sync_watchlist_safe(db: Session) -> list:
    try:
        return sync_watchlist(db)
    except Exception:  # noqa: BLE001 - sync must not abort the whole cycle
        db.rollback()
        logger.warning("Watchlist sync failed before the daily cycle")
        return []


def _mark_positions(db: Session) -> tuple[list, list[str]]:
    """Mark/close open positions and report symbols without a price."""
    watch_symbols = [
        row[0] for row in db.query(WatchlistItem.symbol).all()
    ]
    open_symbols = [
        row[0]
        for row in db.query(PaperPosition.symbol)
        .filter(PaperPosition.status == "open")
        .all()
    ]
    symbols = sorted(set(watch_symbols) | set(open_symbols))
    if not symbols:
        return [], []
    details = latest_price_details(db, symbols)
    prices = {
        symbol: detail["price"]
        for symbol, detail in details.items()
        if not detail["stale"]
    }
    dates = {
        symbol: detail["date"]
        for symbol, detail in details.items()
        if not detail["stale"]
    }
    price_errors = [symbol for symbol in open_symbols if symbol not in prices]
    closed = mark_and_close(db, prices, dates=dates)
    return closed, price_errors


def _analyze_symbols(
    db: Session,
    llm,
    *,
    actor: str,
    trigger: str,
    ran_at: str,
    sync_results: list,
    notifier,
    price_errors: list[str] | None = None,
) -> dict:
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
            row = db.get(Thesis, thesis.thesis_id)
            processed = process_thesis(db, row, notifier=notifier)
            signal = processed["signal"]
            position = processed["position"]
            detail = {
                "symbol": symbol,
                "thesis_id": thesis.thesis_id,
                "gate_status": thesis.gate_status,
                "signal_id": signal.id if signal is not None else None,
                "position_id": (
                    position.id if position is not None else None
                ),
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - one symbol must not abort
            detail = {
                "symbol": symbol,
                "thesis_id": None,
                "gate_status": None,
                "signal_id": None,
                "position_id": None,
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
        "price_errors": price_errors or [],
        "sync_errors": [
            {"symbol": item.symbol, "error": item.error}
            for item in sync_results
            if item.error
        ],
    }


def _generate_cycle_reports(db: Session, actor: str, notifier) -> None:
    """Snapshot and generate daily (plus Friday weekly) reports."""
    try:
        snapshot_equity(db)
    except Exception:  # noqa: BLE001 - reporting must not abort the cycle
        logger.warning(
            "Could not snapshot equity after the daily cycle",
            exc_info=True,
        )

    kinds = ["daily"]
    if today_local().weekday() == 4:
        kinds.append("weekly")

    for kind in kinds:
        try:
            report = generate_report(
                db, kind, send=True, notifier=notifier
            )
        except Exception:  # noqa: BLE001 - one report must not abort
            logger.warning("Could not generate %s report", kind, exc_info=True)
            continue
        record_audit(
            db,
            actor=actor,
            action="report.generated",
            detail={
                "kind": report.kind,
                "period_end": report.period_end.isoformat(),
                "id": report.id,
            },
        )


def run_daily_cycle(
    db: Session,
    actor: str = "scheduler",
    trigger: str = "scheduled",
    llm=None,
    notifier=_UNSET,
) -> dict:
    """Mark paper positions, sync, analyze and process up to three symbols."""
    ran_at = datetime.now(UTC).isoformat()
    sync_results = _sync_watchlist_safe(db)
    _closed, price_errors = _mark_positions(db)

    owns_notifier = notifier is _UNSET
    if owns_notifier:
        notifier = TelegramNotifier.from_settings(db)

    try:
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
                summary = {
                    **detail,
                    "status": "skipped",
                    "symbols": [],
                    "analyzed": 0,
                    "errors": 0,
                    "price_errors": price_errors,
                }
            else:
                with client as active:
                    summary = _analyze_symbols(
                        db,
                        active,
                        actor=actor,
                        trigger=trigger,
                        ran_at=ran_at,
                        sync_results=sync_results,
                        notifier=notifier,
                        price_errors=price_errors,
                    )
        else:
            summary = _analyze_symbols(
                db,
                llm,
                actor=actor,
                trigger=trigger,
                ran_at=ran_at,
                sync_results=sync_results,
                notifier=notifier,
                price_errors=price_errors,
            )

        _generate_cycle_reports(db, actor, notifier)
        return summary
    finally:
        if owns_notifier and notifier is not None:
            notifier.close()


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
