"""Paper portfolio sizing, positions, mark-to-market and P&L.

No broker is involved: all positions and cash movements are local paper
records. Sizing follows fixed-fractional risk with position and cash caps.
"""

from __future__ import annotations

import math
import threading
from datetime import date
from functools import wraps

from sqlalchemy.exc import IntegrityError

from app.core import locks
from app.core.timeutils import today_local
from app.mission.service import mission_settings
from app.models.bar import Bar
from app.models.equity_snapshot import EquitySnapshot
from app.models.paper import PaperAccount, PaperPosition
from app.models.report import Report
from app.services.secrets_store import SecretsStore

_DEFAULTS = {
    "initial_cash": 10_000.0,
    "risk_per_trade_pct": 0.01,
    "max_position_pct": 0.25,
    "max_positions": 5,
    "max_daily_loss_pct": 0.05,
}

# Single-user local app: serialise mutations inside this process. The partial
# unique index on (symbol) WHERE status='open' is the database-level guard for
# any multi-process access.
_LOCK = threading.Lock()


def _serialized(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        with _LOCK:
            return func(*args, **kwargs)

    return wrapper


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _setting_float(store: SecretsStore, key: str, default: float) -> float:
    raw = store.get(key)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return default
    return value if math.isfinite(value) else default


def get_portfolio_settings(db) -> dict:
    """Read ``portfolio.*`` settings with safe defaults.

    A valid mission overlays every sizing value (and its ``reference_capital``
    becomes ``initial_cash``); without a mission, or when the stored mission is
    corrupt, the ``portfolio.*`` values keep working as the fallback.
    """
    store = SecretsStore(db)
    initial_cash = _setting_float(
        store, "portfolio.initial_cash", _DEFAULTS["initial_cash"]
    )
    if initial_cash <= 0:
        initial_cash = _DEFAULTS["initial_cash"]

    risk_pct = _setting_float(
        store,
        "portfolio.risk_per_trade_pct",
        _DEFAULTS["risk_per_trade_pct"],
    )
    if not 0 < risk_pct <= 1:
        risk_pct = _DEFAULTS["risk_per_trade_pct"]

    max_position_pct = _setting_float(
        store,
        "portfolio.max_position_pct",
        _DEFAULTS["max_position_pct"],
    )
    if not 0 < max_position_pct <= 1:
        max_position_pct = _DEFAULTS["max_position_pct"]

    max_positions_raw = _setting_float(
        store,
        "portfolio.max_positions",
        float(_DEFAULTS["max_positions"]),
    )
    max_positions = int(max_positions_raw)
    if max_positions < 1:
        max_positions = _DEFAULTS["max_positions"]

    max_daily_loss_pct = _setting_float(
        store,
        "portfolio.max_daily_loss_pct",
        _DEFAULTS["max_daily_loss_pct"],
    )
    if not 0 < max_daily_loss_pct <= 1:
        max_daily_loss_pct = _DEFAULTS["max_daily_loss_pct"]

    settings = {
        "initial_cash": initial_cash,
        "risk_per_trade_pct": risk_pct,
        "max_position_pct": max_position_pct,
        "max_positions": max_positions,
        "max_daily_loss_pct": max_daily_loss_pct,
    }

    mission = mission_settings(db)
    if mission is not None:
        settings["initial_cash"] = mission["reference_capital"]
        settings["risk_per_trade_pct"] = mission["risk_per_trade_pct"]
        settings["max_position_pct"] = mission["max_position_pct"]
        settings["max_positions"] = mission["max_positions"]
        settings["max_daily_loss_pct"] = mission["max_daily_loss_pct"]
    return settings


def get_account(db) -> PaperAccount:
    """Return the singleton paper account, creating it when missing."""
    account = db.get(PaperAccount, 1)
    if account is None:
        settings = get_portfolio_settings(db)
        account = PaperAccount(
            id=1,
            initial_cash=settings["initial_cash"],
            cash=settings["initial_cash"],
        )
        db.add(account)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            account = db.get(PaperAccount, 1)
            if account is None:
                raise
            return account
        db.refresh(account)
    return account


def suggest_size(
    equity: float,
    cash: float,
    entry: float,
    stop: float,
    *,
    risk_pct: float,
    max_position_pct: float,
    max_positions: int,
    open_positions: int,
) -> tuple[float, float]:
    """Return ``(quantity, risk_dollars)`` under risk/position/cash caps."""
    if entry <= 0 or stop <= 0 or entry <= stop or cash <= 0:
        return 0.0, 0.0
    if open_positions >= max_positions:
        return 0.0, 0.0

    risk_dollars = equity * risk_pct
    per_share = entry - stop
    risk_qty = risk_dollars / per_share
    position_qty = equity * max_position_pct / entry
    cash_qty = cash / entry

    qty = min(risk_qty, position_qty, cash_qty)
    qty = math.floor(qty * 10_000) / 10_000
    if qty <= 0:
        return 0.0, 0.0
    return qty, risk_dollars


@_serialized
def open_position(
    db,
    *,
    symbol: str,
    entry: float,
    stop: float,
    target: float,
    thesis_id: int,
    signal_id: int | None = None,
    entry_date: date | None = None,
    quantity: float | None = None,
) -> PaperPosition | None:
    """Open a long paper position unless the symbol is already open or unfunded.

    ``quantity`` lets the signal sizing (already mark-to-market in
    ``create_signal``) drive the position instead of recomputing it from an
    entry-cost equity. It is still checked against cash, the position cap and
    the max-open-positions limit.
    """
    normalized = symbol.strip().upper()
    entry_value = _finite_number(entry)
    stop_value = _finite_number(stop)
    target_value = _finite_number(target)
    if (
        entry_value is None
        or stop_value is None
        or target_value is None
        or entry_value <= 0
        or stop_value <= 0
        or stop_value >= entry_value
    ):
        return None
    if target_value <= entry_value:
        return None

    existing = (
        db.query(PaperPosition)
        .filter(
            PaperPosition.symbol == normalized,
            PaperPosition.status == "open",
        )
        .first()
    )
    if existing is not None:
        return None

    account = get_account(db)
    settings = get_portfolio_settings(db)
    open_rows = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .all()
    )
    if len(open_rows) >= settings["max_positions"]:
        return None

    # Equity is marked to market so an explicit (already M2M) signal quantity
    # is validated against the same equity the sizing used.
    equity = float(portfolio_snapshot(db)["equity"])
    if quantity is not None:
        requested = _finite_number(quantity)
        if requested is None or requested <= 0:
            return None
        cost = requested * entry_value
        if cost > equity * settings["max_position_pct"] + 1e-9:
            return None
        if cost > account.cash + 1e-9:
            return None
        quantity_value = requested
    else:
        quantity_value, _ = suggest_size(
            equity,
            account.cash,
            entry_value,
            stop_value,
            risk_pct=settings["risk_per_trade_pct"],
            max_position_pct=settings["max_position_pct"],
            max_positions=settings["max_positions"],
            open_positions=len(open_rows),
        )
    if quantity_value <= 0:
        return None

    cost = quantity_value * entry_value
    if cost > account.cash + 1e-9:
        return None
    account.cash -= cost
    position = PaperPosition(
        symbol=normalized,
        quantity=quantity_value,
        entry_price=entry_value,
        entry_date=entry_date or today_local(),
        stop=stop_value,
        target=target_value,
        thesis_id=thesis_id,
        signal_id=signal_id,
        status="open",
    )
    db.add(position)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(position)
    return position


def latest_price_details(db, symbols: list[str]) -> dict[str, dict]:
    """Return latest price/date/stale for each symbol with a finite close."""
    today = today_local()
    details: dict[str, dict] = {}
    for symbol in symbols:
        normalized = str(symbol).strip().upper()
        row = (
            db.query(Bar)
            .filter(Bar.symbol == normalized)
            .order_by(Bar.date.desc())
            .first()
        )
        if row is None:
            continue
        close = float(row.close)
        if not math.isfinite(close):
            continue
        details[normalized] = {
            "price": close,
            "date": row.date,
            "stale": (today - row.date).days > 5,
        }
    return details


def latest_prices(db, symbols: list[str]) -> dict[str, float]:
    """Return the latest stored close for each symbol that has bars."""
    return {
        symbol: detail["price"]
        for symbol, detail in latest_price_details(db, symbols).items()
    }


def analyze_position(price: float, entry: float, stop: float, target: float) -> str:
    """Classify a marked price as ``hold``, ``stop`` or ``target``."""
    if price <= stop:
        return "stop"
    if price >= target:
        return "target"
    return "hold"


def _normalized_prices(prices: dict[str, float]) -> dict[str, float]:
    normalized: dict[str, float] = {}
    for symbol, price in prices.items():
        value = _finite_number(price)
        if value is not None and value > 0:
            normalized[str(symbol).strip().upper()] = value
    return normalized


@_serialized
def mark_and_close(
    db, prices: dict[str, float], *, dates: dict[str, date] | None = None
) -> list[PaperPosition]:
    """Close open positions whose marked price hit their stop or target.

    Returned rows are refreshed after the commit, so callers can read their
    status/exit fields without relying on session expiry behavior.
    """
    marked = _normalized_prices(prices)
    date_map = {
        str(symbol).strip().upper(): value
        for symbol, value in (dates or {}).items()
    }
    today = today_local()
    account = get_account(db)
    positions = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .all()
    )
    closed: list[PaperPosition] = []
    for position in positions:
        price = marked.get(position.symbol)
        if price is None:
            continue
        exit_day = date_map.get(position.symbol)
        if exit_day is None:
            last_bar = (
                db.query(Bar)
                .filter(Bar.symbol == position.symbol)
                .order_by(Bar.date.desc())
                .first()
            )
            exit_day = last_bar.date if last_bar is not None else today
        if exit_day < position.entry_date or exit_day > today:
            continue
        if (today - exit_day).days > 5:
            continue
        signal = analyze_position(
            price,
            position.entry_price,
            position.stop,
            position.target,
        )
        if signal == "hold":
            continue
        if signal == "stop":
            exit_price = min(price, position.stop)
        else:
            exit_price = max(price, position.target)
        position.exit_price = float(exit_price)
        position.exit_date = exit_day
        position.realized_pnl = (
            position.exit_price - position.entry_price
        ) * position.quantity
        position.status = "closed"
        account.cash += position.quantity * position.exit_price
        closed.append(position)

    if closed:
        db.commit()
        for position in closed:
            db.refresh(position)
    return closed


def portfolio_snapshot(
    db, prices: dict[str, float] | None = None
) -> dict:
    """Return paper cash/equity/P&L and open positions marked to market.

    When a position has no usable price (no bar, or only a bar before its
    entry date), ``current_price`` is ``None``, ``price_available`` is False
    and equity/market value use the entry cost.
    """
    account = get_account(db)
    positions = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .all()
    )
    marked = _normalized_prices(prices or {})
    details = latest_price_details(
        db, [position.symbol for position in positions]
    )
    rows: list[dict] = []
    market_value = 0.0
    unrealized = 0.0
    for position in positions:
        detail = details.get(position.symbol)
        provided = marked.get(position.symbol)
        price = None
        price_as_of = None
        stale = True
        available = False
        if detail is not None:
            if (
                position.entry_date is None
                or detail["date"] >= position.entry_date
            ):
                price = (
                    provided
                    if provided is not None
                    else detail["price"]
                )
                price_as_of = detail["date"].isoformat()
                stale = detail["stale"]
                available = True
        elif provided is not None:
            price = provided
            stale = False
            available = True

        if available and price is not None:
            value = position.quantity * price
            pnl = (price - position.entry_price) * position.quantity
        else:
            price = None
            value = position.quantity * position.entry_price
            pnl = 0.0
        market_value += value
        unrealized += pnl
        rows.append(
            {
                "symbol": position.symbol,
                "quantity": position.quantity,
                "entry_price": position.entry_price,
                "entry_date": (
                    position.entry_date.isoformat()
                    if position.entry_date is not None
                    else None
                ),
                "stop": position.stop,
                "target": position.target,
                "price": price,
                "price_available": available,
                "price_as_of": price_as_of,
                "stale": stale,
                "market_value": value,
                "pnl": pnl,
                "thesis_id": position.thesis_id,
                "signal_id": position.signal_id,
            }
        )

    closed_rows = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "closed")
        .all()
    )
    realized = sum(float(row.realized_pnl or 0.0) for row in closed_rows)
    equity = account.cash + market_value
    pnl_total = equity - account.initial_cash
    return_pct = (
        pnl_total / account.initial_cash if account.initial_cash else 0.0
    )
    return {
        "cash": account.cash,
        "equity": equity,
        "unrealized": unrealized,
        "realized": realized,
        "pnl_total": pnl_total,
        "return_pct": return_pct,
        "positions": rows,
        "simulated": True,
    }


def reset_portfolio(db, initial_cash: float) -> PaperAccount:
    """Delete every paper position and reset the singleton account cash.

    Validates the cash value first, then takes the shared ``state`` lock and
    the cross-process ``portfolio`` lock so a CLI/API reset cannot interleave
    with a cycle or a report. Raises :class:`LockBusy` when either lock is
    already held. The in-process lock is acquired *after* the file locks to
    keep the same ordering as the cycle (state -> portfolio mutex).
    """
    value = _finite_number(initial_cash)
    if value is None or value <= 0:
        raise ValueError("initial_cash must be finite and > 0")
    with locks.file_lock("state", timeout=0.0):
        with locks.file_lock("portfolio", timeout=0.0):
            with _LOCK:
                return _reset_portfolio_locked(db, value)


def _reset_portfolio_locked(db, value: float) -> PaperAccount:
    account = get_account(db)
    db.query(PaperPosition).delete()
    db.query(EquitySnapshot).delete()
    db.query(Report).delete()
    account.initial_cash = value
    account.cash = value
    db.commit()
    db.refresh(account)
    return account
