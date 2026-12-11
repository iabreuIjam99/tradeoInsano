"""CSV exports for closed paper trades and signals."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date

from app.core.timeutils import local_day_range_utc
from app.models.paper import PaperPosition
from app.models.signal import Signal

TRADE_COLUMNS = (
    "symbol",
    "quantity",
    "entry_date",
    "entry_price",
    "stop",
    "target",
    "exit_date",
    "exit_price",
    "realized_pnl",
    "thesis_id",
    "signal_id",
    "status",
)
SIGNAL_COLUMNS = (
    "id",
    "thesis_id",
    "symbol",
    "action",
    "entry",
    "stop",
    "target",
    "confidence",
    "size_qty",
    "risk_dollars",
    "status",
    "created_at",
)


def _date(value: date | None) -> str:
    return value.isoformat() if value else ""


def _number(value: object) -> str:
    return "" if value is None else str(value)


def _datetime(value: object) -> str:
    if value is None:
        return ""
    if not hasattr(value, "isoformat"):
        return str(value)
    if getattr(value, "tzinfo", None) is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _writer() -> tuple[io.StringIO, csv.writer]:
    buffer = io.StringIO(newline="")
    return buffer, csv.writer(buffer, lineterminator="\n")


def export_trades_csv(
    db, start: date | None = None, end: date | None = None
) -> str:
    query = db.query(PaperPosition).filter(
        PaperPosition.status == "closed"
    )
    if start is not None:
        query = query.filter(PaperPosition.exit_date >= start)
    if end is not None:
        query = query.filter(PaperPosition.exit_date <= end)
    rows = query.order_by(
        PaperPosition.exit_date.asc(), PaperPosition.id.asc()
    ).all()

    buffer, writer = _writer()
    writer.writerow(TRADE_COLUMNS)
    for row in rows:
        writer.writerow(
            (
                row.symbol,
                _number(row.quantity),
                _date(row.entry_date),
                _number(row.entry_price),
                _number(row.stop),
                _number(row.target),
                _date(row.exit_date),
                _number(row.exit_price),
                _number(row.realized_pnl),
                _number(row.thesis_id),
                _number(row.signal_id),
                row.status,
            )
        )
    return buffer.getvalue()


def export_signals_csv(
    db, start: date | None = None, end: date | None = None
) -> str:
    query = db.query(Signal)
    if start is not None:
        lower, _ = local_day_range_utc(start, start)
        query = query.filter(Signal.created_at >= lower)
    if end is not None:
        _, upper = local_day_range_utc(end, end)
        query = query.filter(Signal.created_at < upper)
    rows = query.order_by(
        Signal.created_at.asc(), Signal.id.asc()
    ).all()

    buffer, writer = _writer()
    writer.writerow(SIGNAL_COLUMNS)
    for row in rows:
        writer.writerow(
            (
                row.id,
                row.thesis_id,
                row.symbol,
                row.action,
                _number(row.entry),
                _number(row.stop),
                _number(row.target),
                _number(row.confidence),
                _number(row.size_qty),
                _number(row.risk_dollars),
                row.status,
                _datetime(row.created_at),
            )
        )
    return buffer.getvalue()
