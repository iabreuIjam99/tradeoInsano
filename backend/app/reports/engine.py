"""Daily/weekly report generation."""

from __future__ import annotations

import json
import logging
import math
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from app.alerts.telegram import TelegramNotifier
from app.core.config import settings
from app.core.timeutils import today_local
from app.models.bar import Bar
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.report import Report
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.portfolio.service import (
    get_account,
    latest_price_details,
)
from app.reports.snapshots import snapshot_equity

logger = logging.getLogger(__name__)

_KINDS = {"daily", "weekly"}


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _close_on_or_before(db, symbol: str, day: date) -> float | None:
    row = (
        db.query(Bar)
        .filter(Bar.symbol == symbol, Bar.date <= day)
        .order_by(Bar.date.desc())
        .first()
    )
    if row is None:
        return None
    close = _as_float(row.close)
    return close if close is not None and close > 0 else None


def _local_range(start: date, end: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(settings.app_tz)
    local_start = datetime.combine(start, time.min, tzinfo=tz)
    local_end = datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)
    return (
        local_start.astimezone(UTC).replace(tzinfo=None),
        local_end.astimezone(UTC).replace(tzinfo=None),
    )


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
        f"Equity: ${summary['equity_start']:,.2f} → "
        f"${summary['equity_end']:,.2f}",
        f"Retorno: {ret_text} | "
        f"P&L bruto: ${summary['pnl']:,.2f}",
    ]
    if spy is None:
        lines.append(
            f"SPY: no disponible ({spy_reason or 'sin datos suficientes'})"
        )
    else:
        alpha_text = (
            f"{alpha * 100:.2f}%" if alpha is not None else "—"
        )
        lines.append(
            f"SPY: {spy * 100:.2f}% | Alpha: {alpha_text}"
        )
    win_text = f"{win * 100:.2f}%" if win is not None else "n/d"
    lines.append(
        f"Trades cerrados: {summary['closed_trades']} | "
        f"Win rate: {win_text} | "
        f"P&L realizado: ${summary['realized_pnl']:,.2f}"
    )
    lines.append(
        f"Señales: {summary['signals']} | Tesis: {summary['theses']} | "
        f"Alertas: {summary['alerts']} | "
        f"Posiciones abiertas: {summary['positions_open']} | "
        f"Cash: ${summary['cash']:,.2f}"
    )
    return "\n".join(lines)


def _notify_report(db, report: Report, notifier) -> None:
    inapp_key = f"report:inapp:{report.kind}:{report.period_end.isoformat()}"
    rows: list[Notification] = []
    if (
        db.query(Notification)
        .filter(Notification.dedupe_key == inapp_key)
        .first()
        is None
    ):
        inapp = Notification(
            signal_id=0,
            channel="inapp",
            title=f"Reporte {report.kind} {report.period_end.isoformat()}",
            body=report.body_text,
            priority="normal",
            dedupe_key=inapp_key,
            status="sent",
        )
        db.add(inapp)
        rows.append(inapp)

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
            status = "sent"
            try:
                notifier.send(report.body_text)
            except Exception:
                logger.warning("Telegram report notification failed")
                status = "failed"
            telegram = Notification(
                signal_id=0,
                channel="telegram",
                title=f"Reporte {report.kind} {report.period_end.isoformat()}",
                body=report.body_text,
                priority="normal",
                dedupe_key=telegram_key,
                status=status,
            )
            db.add(telegram)
            rows.append(telegram)

    if rows:
        try:
            db.commit()
        except IntegrityError:
            # Another process inserted the same channel row first.
            db.rollback()


def _dispatch_report(db, report: Report, notifier) -> None:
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


def report_to_dict(report: Report) -> dict:
    try:
        summary = json.loads(report.summary_json)
    except (TypeError, ValueError):
        summary = {}
    return {
        "id": report.id,
        "kind": report.kind,
        "period_start": report.period_start.isoformat(),
        "period_end": report.period_end.isoformat(),
        "summary": summary if isinstance(summary, dict) else {},
        "body": report.body_text,
        "created_at": (
            report.created_at.isoformat()
            if report.created_at is not None
            else None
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
    if kind not in _KINDS:
        raise ValueError("kind must be 'daily' or 'weekly'")
    end = as_of or today_local()
    start = end if kind == "daily" else end - timedelta(days=6)

    existing = (
        db.query(Report)
        .filter(Report.kind == kind, Report.period_end == end)
        .first()
    )
    if existing is not None:
        if send:
            _dispatch_report(db, existing, notifier)
        return existing

    account = get_account(db)
    end_snapshot = snapshot_equity(db, as_of=end)
    start_snapshot = snapshot_equity(
        db, as_of=start - timedelta(days=1)
    )
    equity_end = (
        end_snapshot.equity
        if end_snapshot is not None
        else account.initial_cash
    )
    equity_start = (
        start_snapshot.equity
        if start_snapshot is not None
        else account.initial_cash
    )
    cash = (
        end_snapshot.cash
        if end_snapshot is not None
        else account.initial_cash
    )
    return_pct = (
        (equity_end / equity_start - 1.0)
        if equity_start > 0
        else None
    )
    pnl = equity_end - equity_start

    spy_start = _close_on_or_before(
        db, "SPY", start - timedelta(days=1)
    )
    spy_end = _close_on_or_before(db, "SPY", end)
    spy_reason = None
    if spy_start is None or spy_end is None:
        spy_return = None
        spy_reason = "sin barras SPY para inicio/fin"
    else:
        spy_return = spy_end / spy_start - 1.0
    alpha = (
        return_pct - spy_return
        if return_pct is not None and spy_return is not None
        else None
    )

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
    alerts = _count_between(db, Notification, start, end)
    open_positions = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .count()
    )
    top_positions = _top_positions(db)

    summary = {
        "kind": kind,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "equity_start": equity_start,
        "equity_end": equity_end,
        "return_pct": return_pct,
        "pnl": pnl,
        "spy_return_pct": spy_return,
        "alpha_pct": alpha,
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
        if send:
            _dispatch_report(db, existing, notifier)
        return existing
    db.refresh(report)

    if send:
        _dispatch_report(db, report, notifier)
    return report
