"""Daily/weekly report generation."""

from __future__ import annotations

import json
import logging
import math
import threading
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.alerts.telegram import TelegramNotifier
from app.core import locks
from app.core.timeutils import (
    local_day_range_utc,
    previous_business_day,
    today_local,
)
from app.models.bar import Bar
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.report import Report
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.portfolio.service import latest_price_details
from app.reports.snapshots import snapshot_equity

logger = logging.getLogger(__name__)

_KINDS = {"daily", "weekly"}
_REPORT_NOTIFY_LOCK = threading.Lock()


def _count_alerts(db, start: date, end: date) -> int:
    """Count alert events (in-app signal notifications), not report rows."""
    lower, upper = _local_range(start, end)
    value = (
        db.query(func.count(func.distinct(Notification.signal_id)))
        .filter(
            Notification.channel == "inapp",
            Notification.signal_id > 0,
            ~Notification.dedupe_key.like("report:%"),
            Notification.created_at >= lower,
            Notification.created_at < upper,
        )
        .scalar()
    )
    return int(value or 0)


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _close_on(db, symbol: str, day: date) -> float | None:
    row = (
        db.query(Bar)
        .filter(Bar.symbol == symbol, Bar.date == day)
        .first()
    )
    if row is None:
        return None
    close = _as_float(row.close)
    return close if close is not None and close > 0 else None


def _local_range(start: date, end: date) -> tuple[datetime, datetime]:
    return local_day_range_utc(start, end)


def _count_between(db, model, start: date, end: date) -> int:
    lower, upper = _local_range(start, end)
    return (
        db.query(model)
        .filter(model.created_at >= lower, model.created_at < upper)
        .count()
    )


def _top_positions(db) -> list[dict]:
    """Top open positions using current latest prices (not end-snapshot state)."""
    rows = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .all()
    )
    details = latest_price_details(db, [row.symbol for row in rows])
    positions: list[dict] = []
    for row in rows:
        detail = details.get(row.symbol)
        price = detail["price"] if detail is not None else None
        value = row.quantity * (
            price if price is not None else row.entry_price
        )
        pnl = (
            (price - row.entry_price) * row.quantity
            if price is not None
            else 0.0
        )
        positions.append(
            {
                "symbol": row.symbol,
                "quantity": row.quantity,
                "price": price,
                "market_value": value,
                "pnl": pnl,
            }
        )
    positions.sort(key=lambda item: item["market_value"], reverse=True)
    return positions[:5]


def _money(value: object) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"${float(value):,.2f}"
    return "n/d"


def _body(summary: dict, spy_reason: str | None) -> str:
    ret = summary["return_pct"]
    spy = summary["spy_return_pct"]
    alpha = summary["alpha_pct"]
    win = summary["win_rate"]
    kind_label = "diario" if summary["kind"] == "daily" else "semanal"
    ret_text = f"{ret * 100:.2f}%" if ret is not None else "n/d"
    lines = [
        f"SIMULADO · Reporte {kind_label} "
        f"{summary['period_start']} → {summary['period_end']}",
        f"Equity: {_money(summary['equity_start'])} → "
        f"{_money(summary['equity_end'])}",
        f"Retorno: {ret_text} | "
        f"P&L bruto (sin comisiones): {_money(summary['pnl'])}",
    ]
    if summary.get("provisional"):
        reason = summary.get("provisional_reason") or "snapshots no exactos"
        lines.append(f"Reporte provisional: {reason}")
    alpha_reason = summary.get("alpha_reason")
    alpha_suffix = f" ({alpha_reason})" if alpha_reason else ""
    if spy is None:
        lines.append(
            f"SPY: no disponible ({spy_reason or 'sin datos suficientes'})"
        )
        lines.append(f"Alpha: no disponible{alpha_suffix}")
    else:
        lines.append(f"SPY: {spy * 100:.2f}%")
        if alpha is not None:
            lines.append(f"Alpha: {alpha * 100:.2f}%")
        else:
            lines.append(f"Alpha: no disponible{alpha_suffix}")
    win_text = f"{win * 100:.2f}%" if win is not None else "n/d"
    lines.append(
        f"Trades cerrados: {summary['closed_trades']} | "
        f"Win rate: {win_text} | "
        f"P&L realizado: {_money(summary['realized_pnl'])}"
    )
    positions = summary["positions_open"]
    positions_text = (
        str(positions) if positions is not None else "n/d (histórico)"
    )
    lines.append(
        f"Señales: {summary['signals']} | Tesis: {summary['theses']} | "
        f"Alertas: {summary['alerts']} | "
        f"Posiciones abiertas: {positions_text} | "
        f"Cash: {_money(summary['cash'])}"
    )
    return "\n".join(lines)


def _notify_report(db, report: Report, notifier) -> None:
    title_kind = "diario" if report.kind == "daily" else "semanal"
    title = f"Reporte {title_kind} {report.period_end.isoformat()}"
    with _REPORT_NOTIFY_LOCK:
        pending: list[Notification] = []
        inapp_key = (
            f"report:inapp:{report.kind}:{report.period_end.isoformat()}"
        )
        inapp: Notification | None = None
        if (
            db.query(Notification)
            .filter(Notification.dedupe_key == inapp_key)
            .first()
            is None
        ):
            inapp = Notification(
                signal_id=0,
                channel="inapp",
                title=title,
                body=report.body_text,
                priority="normal",
                dedupe_key=inapp_key,
                status="pending",
            )
            db.add(inapp)
            pending.append(inapp)

        telegram: Notification | None = None
        if notifier is not None:
            telegram_key = (
                f"report:telegram:{report.kind}:"
                f"{report.period_end.isoformat()}"
            )
            if (
                db.query(Notification)
                .filter(Notification.dedupe_key == telegram_key)
                .first()
                is None
            ):
                telegram = Notification(
                    signal_id=0,
                    channel="telegram",
                    title=title,
                    body=report.body_text,
                    priority="normal",
                    dedupe_key=telegram_key,
                    status="pending",
                )
                db.add(telegram)
                pending.append(telegram)

        if not pending:
            return

        try:
            db.commit()
        except IntegrityError:
            # Another process inserted the same channel row first.
            db.rollback()
            return

        if inapp is not None:
            inapp.status = "sent"
        if telegram is not None:
            try:
                notifier.send(report.body_text)
            except Exception:
                logger.warning("Telegram report notification failed")
                telegram.status = "failed"
            else:
                telegram.status = "sent"
        db.commit()


def dispatch_report(db, report: Report, notifier) -> None:
    own_notifier = False
    active = notifier
    if active is None:
        active = TelegramNotifier.from_settings(db)
        own_notifier = True
    try:
        _notify_report(db, report, active)
    finally:
        if own_notifier and active is not None:
            active.close()


def report_to_dict(report: Report, *, created: bool = False) -> dict:
    try:
        summary = json.loads(report.summary_json)
    except (TypeError, ValueError):
        summary = {}
    created_at = report.created_at
    if created_at is not None and created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return {
        "id": report.id,
        "kind": report.kind,
        "period_start": report.period_start.isoformat(),
        "period_end": report.period_end.isoformat(),
        "summary": summary if isinstance(summary, dict) else {},
        "body": report.body_text,
        "gross": True,
        "created": created,
        "created_at": (
            created_at.isoformat() if created_at is not None else None
        ),
    }


def generate_report(
    db,
    kind: str,
    *,
    as_of: date | None = None,
    send: bool = False,
    notifier=None,
) -> Report:
    """Generate (or return) a report under the shared ``state``/``reports`` locks.

    Raises :class:`LockBusy` when another process is already generating
    reports; existing reports remain immutable and are returned unchanged.
    """
    if kind not in _KINDS:
        raise ValueError("kind must be 'daily' or 'weekly'")
    with locks.file_lock("state", timeout=0.0):
        with locks.file_lock("reports", timeout=0.0):
            return _generate_report_locked(
                db,
                kind,
                as_of=as_of,
                send=send,
                notifier=notifier,
            )


def _generate_report_locked(
    db,
    kind: str,
    *,
    as_of: date | None,
    send: bool,
    notifier,
) -> Report:
    end = as_of or today_local()
    start = end if kind == "daily" else end - timedelta(days=6)

    existing = (
        db.query(Report)
        .filter(Report.kind == kind, Report.period_end == end)
        .first()
    )
    if existing is not None:
        # Existing reports are immutable and must never be re-sent by a
        # later generate call (scheduler or manual) with send=True.
        existing._was_created = False
        return existing

    expected_equity_start_date = previous_business_day(start)
    expected_equity_end_date = end
    # Read the nominal business-day snapshots, not calendar neighbours: a
    # weekend snapshot must never shadow the Friday baseline of a Monday
    # report (and vice versa).
    end_snapshot = snapshot_equity(db, as_of=expected_equity_end_date)
    start_snapshot = snapshot_equity(
        db, as_of=expected_equity_start_date
    )
    equity_start_date = (
        start_snapshot.date if start_snapshot is not None else None
    )
    equity_end_date = (
        end_snapshot.date if end_snapshot is not None else None
    )
    equity_end = (
        end_snapshot.equity if end_snapshot is not None else None
    )
    equity_start = (
        start_snapshot.equity if start_snapshot is not None else None
    )
    cash = end_snapshot.cash if end_snapshot is not None else None
    return_pct = (
        (equity_end / equity_start - 1.0)
        if equity_start is not None
        and equity_end is not None
        and equity_start > 0
        else None
    )
    pnl = (
        equity_end - equity_start
        if equity_start is not None and equity_end is not None
        else None
    )

    spy_reason = None
    if equity_start_date is None or equity_end_date is None:
        spy_return = None
        spy_reason = "sin snapshots de inicio/fin para alinear SPY"
    else:
        spy_start = _close_on(db, "SPY", equity_start_date)
        spy_end = _close_on(db, "SPY", equity_end_date)
        if spy_start is None or spy_end is None:
            spy_return = None
            spy_reason = "sin cierre SPY exacto en las fechas alineadas"
        else:
            spy_return = spy_end / spy_start - 1.0
    spy_as_of = (
        equity_end_date.isoformat()
        if equity_end_date is not None
        else None
    )
    provisional = (
        equity_start_date != expected_equity_start_date
        or equity_end_date != expected_equity_end_date
    )
    provisional_reason = None
    if provisional:
        mismatches: list[str] = []
        if equity_start_date != expected_equity_start_date:
            actual_start = (
                equity_start_date.isoformat()
                if equity_start_date is not None
                else "sin snapshot exacto"
            )
            mismatches.append(
                f"inicio {actual_start} "
                f"(esperado {expected_equity_start_date.isoformat()})"
            )
        if equity_end_date != expected_equity_end_date:
            actual_end = (
                equity_end_date.isoformat()
                if equity_end_date is not None
                else "sin snapshot exacto"
            )
            mismatches.append(
                f"fin {actual_end} "
                f"(esperado {expected_equity_end_date.isoformat()})"
            )
        provisional_reason = "snapshots no exactos: " + ", ".join(
            mismatches
        )

    alpha_reason = None
    if provisional:
        # Never assert alpha against a period that is not the nominal one.
        alpha = None
        alpha_reason = provisional_reason
    else:
        alpha = (
            return_pct - spy_return
            if return_pct is not None and spy_return is not None
            else None
        )
        if alpha is None:
            if return_pct is None:
                alpha_reason = "equity inicial no válida"
            else:
                alpha_reason = spy_reason or "sin datos de SPY"

    closed = (
        db.query(PaperPosition)
        .filter(
            PaperPosition.status == "closed",
            PaperPosition.exit_date >= start,
            PaperPosition.exit_date <= end,
        )
        .all()
    )
    realized = sum(float(row.realized_pnl or 0.0) for row in closed)
    wins = sum(1 for row in closed if (row.realized_pnl or 0) > 0)
    win_rate = wins / len(closed) if closed else None

    signals = _count_between(db, Signal, start, end)
    theses = _count_between(db, Thesis, start, end)
    alerts = _count_alerts(db, start, end)
    if end == today_local():
        open_positions = (
            db.query(PaperPosition)
            .filter(PaperPosition.status == "open")
            .count()
        )
        top_positions = _top_positions(db)
    else:
        open_positions = None
        top_positions = []

    summary = {
        "kind": kind,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "equity_start": equity_start,
        "equity_end": equity_end,
        "equity_start_date": (
            equity_start_date.isoformat()
            if equity_start_date is not None
            else None
        ),
        "equity_end_date": (
            equity_end_date.isoformat()
            if equity_end_date is not None
            else None
        ),
        "expected_equity_start_date": (
            expected_equity_start_date.isoformat()
        ),
        "expected_equity_end_date": expected_equity_end_date.isoformat(),
        "provisional": provisional,
        "provisional_reason": provisional_reason,
        "spy_as_of": spy_as_of,
        "spy_reason": spy_reason,
        "return_pct": return_pct,
        "pnl": pnl,
        "gross": True,
        "spy_return_pct": spy_return,
        "alpha_pct": alpha,
        "alpha_reason": alpha_reason,
        "realized_pnl": realized,
        "closed_trades": len(closed),
        "win_rate": win_rate,
        "signals": signals,
        "alerts": alerts,
        "theses": theses,
        "positions_open": open_positions,
        "cash": cash,
        "top_positions": top_positions,
    }
    body = _body(summary, spy_reason)

    report = Report(
        kind=kind,
        period_start=start,
        period_end=end,
        summary_json=json.dumps(
            summary, ensure_ascii=False, allow_nan=False, default=str
        ),
        body_text=body,
    )
    db.add(report)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(Report)
            .filter(Report.kind == kind, Report.period_end == end)
            .one()
        )
        existing._was_created = False
        return existing
    db.refresh(report)
    report._was_created = True

    if send:
        dispatch_report(db, report, notifier)
    return report
