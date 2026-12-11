"""Equity snapshot upsert logic."""

from __future__ import annotations

from datetime import date

from sqlalchemy.exc import IntegrityError

from app.core.timeutils import today_local
from app.models.equity_snapshot import EquitySnapshot
from app.models.paper import PaperPosition
from app.models.report import Report
from app.portfolio.service import latest_prices, portfolio_snapshot


def _open_symbols(db) -> list[str]:
    return [
        row[0]
        for row in db.query(PaperPosition.symbol)
        .filter(PaperPosition.status == "open")
        .all()
    ]


def snapshot_equity(
    db,
    *,
    as_of: date | None = None,
    prices: dict[str, float] | None = None,
) -> EquitySnapshot | None:
    """Upsert today's snapshot; past dates are read-only.

    Only today (local app date) is created/updated. For an existing past date
    the stored row is returned unchanged. For a missing past date the newest
    snapshot on or before it is returned (or ``None`` when no history exists).
    """
    today = today_local()
    target = as_of or today
    if target > today:
        target = today

    if target >= today:
        frozen = (
            db.query(Report)
            .filter(Report.kind == "daily", Report.period_end == today)
            .first()
        )
        if frozen is not None:
            existing = (
                db.query(EquitySnapshot)
                .filter(EquitySnapshot.date == today)
                .first()
            )
            if existing is not None:
                return existing

        marked = (
            prices
            if prices is not None
            else latest_prices(db, _open_symbols(db))
        )
        snapshot = portfolio_snapshot(db, marked)
        row = (
            db.query(EquitySnapshot)
            .filter(EquitySnapshot.date == today)
            .first()
        )
        if row is None:
            row = EquitySnapshot(date=today, cash=0.0, equity=0.0, pnl_total=0.0)
            db.add(row)
        row.cash = float(snapshot["cash"])
        row.equity = float(snapshot["equity"])
        row.pnl_total = float(snapshot["pnl_total"])
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = (
                db.query(EquitySnapshot)
                .filter(EquitySnapshot.date == today)
                .one()
            )
            return row
        db.refresh(row)
        return row

    exact = (
        db.query(EquitySnapshot)
        .filter(EquitySnapshot.date == target)
        .first()
    )
    if exact is not None:
        return exact
    return (
        db.query(EquitySnapshot)
        .filter(EquitySnapshot.date < target)
        .order_by(EquitySnapshot.date.desc())
        .first()
    )
