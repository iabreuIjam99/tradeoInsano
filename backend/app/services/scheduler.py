"""Scheduler for the daily investment cycle."""

from __future__ import annotations

import logging
import math
import threading
from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.alerts.service import (
    get_alert_settings,
    process_thesis,
    retry_pending_notifications,
)
from app.alerts.telegram import TelegramNotifier
from app.analysis.context import ContextError
from app.analysis.pipeline import AnalysisError, run_analysis
from app.core import locks
from app.core.config import settings
from app.core.locks import LockBusy
from app.core.timeutils import today_local
from app.data.market import sync_watchlist
from app.llm.client import LLMClient, LLMError, LLMNotConfigured
from app.llm.usage import (
    get_analysis_settings,
    get_llm_cost_settings,
    usage_cost,
    usage_totals,
)
from app.mission.service import mission_universe
from app.models.paper import PaperPosition
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.portfolio.service import latest_price_details, mark_and_close
from app.reports.engine import dispatch_report, generate_report
from app.reports.snapshots import snapshot_equity
from app.services.audit import record_audit
from app.vision.service import (
    VisionSession,
    vision_audit_event,
    vision_gate_required,
)

logger = logging.getLogger(__name__)

DAILY_CYCLE_JOB_ID = "daily_cycle"
_UNSET = object()
_USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")

# Shared by the scheduled job and the manual endpoint so two cycles can never
# overlap in the same backend process.
cycle_lock = threading.Lock()


def _safe_error(exc: Exception) -> str:
    """Return a category/message we own; never a provider payload."""
    if isinstance(exc, (LLMError, AnalysisError, ContextError)):
        return str(exc) or type(exc).__name__
    return "unexpected error"


def _zero_usage() -> dict:
    return {key: 0 for key in _USAGE_KEYS}


def _add_usage(total: dict, usage: object) -> None:
    """Accumulate a ThesisResult usage dict, ignoring unsafe values."""
    if not isinstance(usage, dict):
        return
    for key in _USAGE_KEYS:
        value = usage.get(key)
        if isinstance(value, bool):
            continue
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(number) and number >= 0:
            total[key] += int(number)


def _elapsed_ms(started_at: datetime) -> int:
    return max(0, int((datetime.now(UTC) - started_at).total_seconds() * 1000))


def _finalize_summary(
    summary: dict,
    *,
    cycle_id: str,
    duration_ms: int,
    usage: dict,
    cost_settings: dict,
) -> dict:
    """Attach cycle identity, duration, usage and optional cost in place."""
    summary["cycle_id"] = cycle_id
    summary["duration_ms"] = duration_ms
    summary["usage"] = dict(usage)
    summary["cost"] = usage_cost(
        usage,
        cost_settings.get("price_input_per_1k", 0.0),
        cost_settings.get("price_output_per_1k", 0.0),
    )
    return summary


def _finished_detail(
    summary: dict,
    *,
    cycle_id: str,
    ran_at: str,
    duration_ms: int,
    usage: dict,
    cost_settings: dict,
    actor: str,
) -> dict:
    """Build the cycle.finished audit detail from the run summary."""
    symbols = [
        str(item.get("symbol"))
        for item in summary.get("symbols") or []
        if isinstance(item, dict) and item.get("symbol")
    ]
    return {
        "cycle_id": cycle_id,
        "ran_at": ran_at,
        "duration_ms": duration_ms,
        "trigger": summary.get("trigger"),
        "status": summary.get("status") or "completed",
        "analyzed": int(summary.get("analyzed") or 0),
        "errors": int(summary.get("errors") or 0),
        "symbols": symbols,
        "usage": dict(usage),
        "cost": usage_cost(
            usage,
            cost_settings.get("price_input_per_1k", 0.0),
            cost_settings.get("price_output_per_1k", 0.0),
        ),
        "vision": summary.get("vision") or _zero_vision_summary(),
        "actor": actor,
        "reason": summary.get("reason"),
    }


def _zero_vision_summary(reason: str | None = None) -> dict:
    return {
        "configured": False,
        "images": 0,
        "cached": 0,
        "skipped": 0,
        "failed": 0,
        "reason": reason,
    }


def _vision_summary(vision) -> dict:
    """Summarize a VisionSession; an absent config counts as one skip."""
    if vision is None:
        return _zero_vision_summary("not_configured")
    stats = vision.stats
    configured = bool(stats.get("configured"))
    skipped = int(stats.get("skipped", 0))
    if not configured:
        # Exactly one cycle-level skip is recorded when vision is absent.
        skipped = max(skipped, 1)
    return {
        "configured": configured,
        "images": int(stats.get("images", 0)),
        "cached": int(stats.get("cached", 0)),
        "skipped": skipped,
        "failed": int(stats.get("failed", 0)),
        "reason": None if configured else "not_configured",
    }


def _vision_requires_gate(vision) -> bool:
    """Only a configured vision that can actually send images gates buys."""
    return vision_gate_required(vision)


def _record_vision_audit(
    db: Session, actor: str, vision, symbol: str, result: dict | None
) -> None:
    """Add one per-symbol observation audit; skips are not audited per symbol."""
    event = vision_audit_event(vision, result, symbol=symbol)
    if event is None:
        return
    action, detail = event
    record_audit(db, actor=actor, action=action, detail=detail)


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


def _analysis_symbols(
    db: Session, limit: int | None = None
) -> list[str]:
    """Pick the least recently analyzed symbols from the mission universe.

    When the mission defines an explicit universe only those symbols are
    considered; ``[]``/no mission means the whole watchlist. Symbols without
    any thesis come first, then the oldest ``Thesis.created_at``. Ties are
    stable by symbol. Without an explicit ``limit`` the configured
    ``analysis.symbols_per_cycle`` (1..50, default 5) is used.
    """
    if limit is None:
        resolved = int(get_analysis_settings(db)["symbols_per_cycle"])
    else:
        resolved = int(limit)
    if resolved < 1:
        return []

    last_seen = func.max(Thesis.created_at)
    query = (
        db.query(WatchlistItem.symbol)
        .outerjoin(Thesis, Thesis.symbol == WatchlistItem.symbol)
        .group_by(WatchlistItem.symbol)
    )
    universe = mission_universe(db)
    if universe:
        # Symbols are normalized to upper-case in the mission, while legacy
        # watchlist rows may still be mixed case.
        query = query.filter(func.upper(WatchlistItem.symbol).in_(universe))
    rows = (
        query.order_by(
            last_seen.is_(None).desc(),
            last_seen.asc(),
            WatchlistItem.symbol.asc(),
        )
        .limit(resolved)
        .all()
    )
    return [row[0] for row in rows]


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
    vision=None,
    usage_total: dict | None = None,
) -> dict:
    settings = get_analysis_settings(db)
    symbols = _analysis_symbols(
        db, limit=settings["symbols_per_cycle"]
    )

    vision_active = vision is not None and bool(
        vision.stats.get("configured")
    )
    vision_required = (
        _vision_requires_gate(vision) if vision_active else False
    )
    observed: dict[str, dict] = {}

    def observe(db_, symbol_):
        result = vision.observe(db_, symbol_)
        if isinstance(result, dict):
            # run_analysis calls back with the normalized symbol; normalize
            # here too so mixed-case watchlist rows still match.
            observed[str(symbol_).strip().upper()] = result
        return result

    if not vision_active:
        # One cycle-level event, not one per symbol, when vision is absent.
        record_audit(
            db,
            actor=actor,
            action="vision.skipped",
            detail={"reason": "not_configured"},
        )

    results: list[dict] = []
    cached_count = 0
    for symbol in symbols:
        try:
            thesis = run_analysis(
                db,
                symbol,
                llm,
                vision=observe if vision_active else None,
                vision_required=vision_required,
            )
            if usage_total is not None:
                _add_usage(usage_total, thesis.usage)
            if thesis.cached:
                # The first run already created/processed this thesis; do not
                # emit a new signal at a stale reference close.
                cached_count += 1
                detail = {
                    "symbol": symbol,
                    "thesis_id": thesis.thesis_id,
                    "gate_status": thesis.gate_status,
                    "signal_id": None,
                    "position_id": None,
                    "error": None,
                }
            else:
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
        _record_vision_audit(
            db,
            actor,
            vision,
            symbol,
            observed.get(str(symbol).strip().upper()),
        )
        results.append(detail)

    return {
        "ran_at": ran_at,
        "status": "completed",
        "trigger": trigger,
        "symbols": results,
        "analyzed": sum(1 for item in results if item["thesis_id"] is not None),
        "errors": sum(1 for item in results if item["error"] is not None),
        "price_errors": price_errors or [],
        "cached": cached_count,
        "vision": _vision_summary(vision),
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
                db, kind, send=False, notifier=notifier
            )
        except Exception:  # noqa: BLE001 - one report must not abort
            logger.warning("Could not generate %s report", kind, exc_info=True)
            continue
        created = bool(getattr(report, "_was_created", False))
        if created:
            try:
                dispatch_report(db, report, notifier)
            except Exception:  # noqa: BLE001 - send must not abort
                logger.warning(
                    "Could not send %s report", kind, exc_info=True
                )
        record_audit(
            db,
            actor=actor,
            action="report.generated",
            detail={
                "kind": report.kind,
                "period_end": report.period_end.isoformat(),
                "id": report.id,
                "created": created,
            },
        )


def _run_symbols(
    db: Session,
    llm,
    *,
    actor: str,
    trigger: str,
    ran_at: str,
    sync_results: list,
    notifier,
    price_errors,
    vision,
    usage_total: dict | None = None,
) -> dict:
    """Build (or reuse) one vision session per cycle and close it if owned."""
    owns_vision = vision is None
    session = vision if vision is not None else VisionSession(db)
    try:
        return _analyze_symbols(
            db,
            llm,
            actor=actor,
            trigger=trigger,
            ran_at=ran_at,
            sync_results=sync_results,
            notifier=notifier,
            price_errors=price_errors,
            vision=session,
            usage_total=usage_total,
        )
    finally:
        if owns_vision:
            session.close()


def _skip_cycle(
    db: Session,
    *,
    actor: str,
    ran_at: str,
    trigger: str,
    reason: str,
    price_errors: list[str],
) -> dict:
    """Record cycle.skipped and return the matching summary."""
    detail = {"ran_at": ran_at, "trigger": trigger, "reason": reason}
    record_audit(db, actor=actor, action="cycle.skipped", detail=detail)
    return {
        **detail,
        "status": "skipped",
        "symbols": [],
        "analyzed": 0,
        "errors": 0,
        "price_errors": price_errors,
        "vision": _zero_vision_summary(),
    }


def run_daily_cycle(
    db: Session,
    actor: str = "scheduler",
    trigger: str = "scheduled",
    llm=None,
    notifier=_UNSET,
    vision=None,
) -> dict:
    """Run the daily cycle under the shared ``state`` and ``cycle`` locks.

    ``state`` serialises every top-level portfolio mutation (cycle, reset and
    reports) across processes; ``cycle`` keeps the existing 409 semantics for
    concurrent cycles. Raises :class:`LockBusy` when another process (API or
    CLI) already holds either lock; the intra-process ``cycle_lock`` still
    serialises threads.
    """
    with locks.file_lock("state", timeout=0.0):
        with locks.file_lock("cycle", timeout=0.0):
            return _run_cycle(
                db,
                actor=actor,
                trigger=trigger,
                llm=llm,
                notifier=notifier,
                vision=vision,
            )


def _run_cycle(
    db: Session,
    *,
    actor: str,
    trigger: str,
    llm,
    notifier,
    vision,
) -> dict:
    """Mark paper positions, sync, analyze and process the configured symbols.

    ``vision`` may be an injected VisionSession-like object (tests); when it
    is omitted the cycle builds and owns one for the whole run.
    """
    cycle_id = uuid4().hex
    started_at = datetime.now(UTC)
    ran_at = started_at.isoformat()
    usage = _zero_usage()
    cost_settings = {
        "price_input_per_1k": 0.0,
        "price_output_per_1k": 0.0,
        "daily_token_limit": 0,
    }
    summary: dict = {
        "ran_at": ran_at,
        "status": "failed",
        "trigger": trigger,
        "symbols": [],
        "analyzed": 0,
        "errors": 0,
        "price_errors": [],
        "vision": _zero_vision_summary(),
    }
    record_audit(
        db,
        actor=actor,
        action="cycle.started",
        detail={
            "cycle_id": cycle_id,
            "ran_at": ran_at,
            "trigger": trigger,
            "actor": actor,
        },
    )

    owns_notifier = notifier is _UNSET
    active_notifier = None
    try:
        sync_results = _sync_watchlist_safe(db)
        _closed, price_errors = _mark_positions(db)
        summary["price_errors"] = price_errors

        if owns_notifier:
            active_notifier = TelegramNotifier.from_settings(db)
        else:
            active_notifier = notifier

        try:
            retry_pending_notifications(db, active_notifier)
        except Exception:  # noqa: BLE001 - retry must not abort
            db.rollback()
            logger.warning(
                "Could not retry pending notifications", exc_info=True
            )

        cost_settings = get_llm_cost_settings(db)
        limit = cost_settings["daily_token_limit"]
        if not get_alert_settings(db)["analysis_enabled"]:
            summary = _skip_cycle(
                db,
                actor=actor,
                ran_at=ran_at,
                trigger=trigger,
                reason="analysis_disabled",
                price_errors=price_errors,
            )
        elif limit > 0 and usage_totals(db)["total_tokens"] >= limit:
            # Budget exhausted before analysis: no LLM and no vision calls.
            summary = _skip_cycle(
                db,
                actor=actor,
                ran_at=ran_at,
                trigger=trigger,
                reason="daily_token_limit",
                price_errors=price_errors,
            )
        elif llm is None:
            try:
                client = LLMClient.from_settings(db)
            except LLMNotConfigured:
                summary = _skip_cycle(
                    db,
                    actor=actor,
                    ran_at=ran_at,
                    trigger=trigger,
                    reason="llm_not_configured",
                    price_errors=price_errors,
                )
            else:
                with client as active:
                    summary = _run_symbols(
                        db,
                        active,
                        actor=actor,
                        trigger=trigger,
                        ran_at=ran_at,
                        sync_results=sync_results,
                        notifier=active_notifier,
                        price_errors=price_errors,
                        vision=vision,
                        usage_total=usage,
                    )
        else:
            summary = _run_symbols(
                db,
                llm,
                actor=actor,
                trigger=trigger,
                ran_at=ran_at,
                sync_results=sync_results,
                notifier=active_notifier,
                price_errors=price_errors,
                vision=vision,
                usage_total=usage,
            )

        _generate_cycle_reports(db, actor, active_notifier)
        return summary
    except Exception:
        summary["status"] = "failed"
        try:
            db.rollback()
        except Exception:  # noqa: BLE001 - never mask the original failure
            logger.warning("Could not roll back the failed cycle")
        raise
    finally:
        if owns_notifier and active_notifier is not None:
            try:
                active_notifier.close()
            except Exception:  # noqa: BLE001 - closing must not mask errors
                logger.warning("Could not close the notifier", exc_info=True)
        duration_ms = _elapsed_ms(started_at)
        _finalize_summary(
            summary,
            cycle_id=cycle_id,
            duration_ms=duration_ms,
            usage=usage,
            cost_settings=cost_settings,
        )
        try:
            record_audit(
                db,
                actor=actor,
                action="cycle.finished",
                detail=_finished_detail(
                    summary,
                    cycle_id=cycle_id,
                    ran_at=ran_at,
                    duration_ms=duration_ms,
                    usage=usage,
                    cost_settings=cost_settings,
                    actor=actor,
                ),
            )
        except Exception:  # noqa: BLE001 - finished audit is best effort
            try:
                db.rollback()
            except Exception:  # noqa: BLE001 - never mask the result
                logger.warning("Could not roll back the audit failure")
            logger.warning("Could not record cycle.finished", exc_info=True)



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
        except LockBusy:
            logger.warning(
                "Skipping scheduled cycle: another process holds the "
                "cycle lock"
            )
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
