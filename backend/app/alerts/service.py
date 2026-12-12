"""Signals, anti-spam, notifications and thesis processing."""

from __future__ import annotations

import logging
import math
import threading
from datetime import date, timedelta
from functools import wraps

from sqlalchemy.exc import IntegrityError

from app.core.timeutils import today_local
from app.models.equity_snapshot import EquitySnapshot
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.portfolio.service import (
    get_account,
    get_portfolio_settings,
    latest_price_details,
    latest_prices,
    open_position,
    portfolio_snapshot,
    suggest_size,
)
from app.services.secrets_store import SecretsStore

logger = logging.getLogger(__name__)

_ALERT_DEFAULTS = {
    "enabled": True,
    "max_per_day": 3,
    "cooldown_days": 3,
    "analysis_enabled": True,
    "signals_enabled": True,
}
_ACTIVE_SIGNAL_STATUSES = ("created", "active")

# Anti-spam and outbox are separate critical sections from the portfolio lock.
_SIGNAL_LOCK = threading.Lock()
_NOTIFY_LOCK = threading.Lock()


def _with_lock(lock: threading.Lock):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            with lock:
                return func(*args, **kwargs)

        return wrapper

    return decorator


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _as_int(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        numeric = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return numeric if numeric >= 0 else default


def _as_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ("1", "true", "yes", "on"):
            return True
        if normalized in ("0", "false", "no", "off"):
            return False
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    return default


def get_alert_settings(db) -> dict:
    store = SecretsStore(db)
    enabled_raw = store.get("alerts.enabled")
    enabled = (
        _ALERT_DEFAULTS["enabled"]
        if enabled_raw is None
        else _as_bool(enabled_raw, _ALERT_DEFAULTS["enabled"])
    )
    max_per_day = _as_int(
        store.get("alerts.max_per_day"),
        _ALERT_DEFAULTS["max_per_day"],
    )
    cooldown_days = _as_int(
        store.get("alerts.cooldown_days"),
        _ALERT_DEFAULTS["cooldown_days"],
    )
    return {
        "enabled": enabled,
        "max_per_day": max_per_day,
        "cooldown_days": cooldown_days,
        "analysis_enabled": _as_bool(
            store.get("analysis.enabled"),
            _ALERT_DEFAULTS["analysis_enabled"],
        ),
        "signals_enabled": _as_bool(
            store.get("signals.enabled"),
            _ALERT_DEFAULTS["signals_enabled"],
        ),
    }


def set_alert_settings(db, values: dict) -> dict:
    store = SecretsStore(db)
    if "enabled" in values:
        enabled = _as_bool(
            values["enabled"], _ALERT_DEFAULTS["enabled"]
        )
        store.set("alerts.enabled", "1" if enabled else "0")
    if "max_per_day" in values:
        store.set(
            "alerts.max_per_day",
            str(
                _as_int(
                    values["max_per_day"],
                    _ALERT_DEFAULTS["max_per_day"],
                )
            ),
        )
    if "cooldown_days" in values:
        store.set(
            "alerts.cooldown_days",
            str(
                _as_int(
                    values["cooldown_days"],
                    _ALERT_DEFAULTS["cooldown_days"],
                )
            ),
        )
    if "analysis_enabled" in values:
        enabled = _as_bool(
            values["analysis_enabled"],
            _ALERT_DEFAULTS["analysis_enabled"],
        )
        store.set("analysis.enabled", "1" if enabled else "0")
    if "signals_enabled" in values:
        enabled = _as_bool(
            values["signals_enabled"],
            _ALERT_DEFAULTS["signals_enabled"],
        )
        store.set("signals.enabled", "1" if enabled else "0")
    return get_alert_settings(db)


def _signal_day(signal: Signal) -> date | None:
    try:
        return date.fromisoformat(signal.dedupe_key.rsplit(":", 1)[-1])
    except (AttributeError, ValueError):
        if signal.created_at is None:
            return None
        return signal.created_at.date()


@_with_lock(_SIGNAL_LOCK)
def create_signal(
    db, thesis, *, today: date | None = None
) -> Signal | None:
    if thesis.action != "buy" or thesis.gate_status != "approved":
        return None

    entry = _finite_number(thesis.entry)
    stop = _finite_number(thesis.stop)
    target = _finite_number(thesis.target)
    confidence = _finite_number(thesis.confidence)
    symbol = str(thesis.symbol).strip().upper()
    if (
        not symbol
        or entry is None
        or stop is None
        or target is None
        or confidence is None
        or entry <= stop
        or target <= entry
        or not 0 <= confidence <= 1
    ):
        return None

    settings = get_alert_settings(db)
    if not settings["signals_enabled"]:
        return None
    day = today or today_local()

    reference = _finite_number(thesis.reference_close)
    if reference is None or reference <= 0:
        detail = latest_price_details(db, [symbol]).get(symbol)
        reference = detail["price"] if detail is not None else None
    if reference is None or reference <= 0:
        return None
    fill = reference
    if not (stop < fill < target):
        return None
    risk_per_share = fill - stop
    reward_per_share = target - fill
    if risk_per_share <= 0 or reward_per_share / risk_per_share < (
        1.5 - 1e-9
    ):
        return None

    open_position_exists = (
        db.query(PaperPosition)
        .filter(
            PaperPosition.symbol == symbol,
            PaperPosition.status == "open",
        )
        .first()
    )
    if open_position_exists is not None:
        return None

    dedupe_key = f"{symbol}:buy:{day.isoformat()}"

    if (
        db.query(Signal)
        .filter(
            Signal.dedupe_key == dedupe_key,
            Signal.status.in_(_ACTIVE_SIGNAL_STATUSES),
        )
        .first()
        is not None
    ):
        return None

    count = (
        db.query(Signal)
        .filter(
            Signal.dedupe_key.like(f"%:buy:{day.isoformat()}"),
            Signal.status.in_(_ACTIVE_SIGNAL_STATUSES),
        )
        .count()
    )
    if count >= settings["max_per_day"]:
        return None

    last = (
        db.query(Signal)
        .filter(
            Signal.symbol == symbol,
            Signal.action == "buy",
            Signal.status.in_(_ACTIVE_SIGNAL_STATUSES),
        )
        .order_by(Signal.id.desc())
        .first()
    )
    if last is not None:
        last_day = _signal_day(last)
        if (
            last_day is not None
            and (day - last_day).days < settings["cooldown_days"]
        ):
            return None

    account = get_account(db)
    portfolio = get_portfolio_settings(db)
    open_rows = (
        db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .all()
    )
    prices = latest_prices(db, [row.symbol for row in open_rows])
    snapshot = portfolio_snapshot(db, prices)
    equity = float(snapshot["equity"])
    prior = (
        db.query(EquitySnapshot)
        .filter(EquitySnapshot.date == day - timedelta(days=1))
        .first()
    )
    day_start = (
        prior.equity if prior is not None else account.initial_cash
    )
    if equity <= day_start * (
        1 - portfolio["max_daily_loss_pct"]
    ) + 1e-9:
        return None
    quantity, risk_dollars = suggest_size(
        equity,
        account.cash,
        fill,
        stop,
        risk_pct=portfolio["risk_per_trade_pct"],
        max_position_pct=portfolio["max_position_pct"],
        max_positions=portfolio["max_positions"],
        open_positions=len(open_rows),
    )
    if quantity <= 0:
        return None

    # Legacy skipped rows must not consume the unique dedupe key.
    (
        db.query(Signal)
        .filter(
            Signal.dedupe_key == dedupe_key,
            Signal.status.notin_(_ACTIVE_SIGNAL_STATUSES),
        )
        .delete(synchronize_session=False)
    )

    signal = Signal(
        thesis_id=thesis.id,
        symbol=symbol,
        action="buy",
        entry=fill,
        stop=stop,
        target=target,
        confidence=confidence,
        size_qty=quantity,
        risk_dollars=risk_dollars,
        dedupe_key=dedupe_key,
        status="created",
    )
    db.add(signal)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(signal)
    return signal


def _telegram_message(signal: Signal, thesis) -> str:
    short = str(thesis.thesis_text or "").strip()
    if len(short) > 180:
        short = short[:177] + "..."
    action_label = "compra" if signal.action == "buy" else signal.action
    effective_risk = signal.size_qty * (signal.entry - signal.stop)
    recommended = _finite_number(getattr(thesis, "entry", None))
    recommended_text = (
        f"{recommended:.2f}" if recommended is not None else "n/d"
    )
    return (
        f"SIMULADO · {signal.symbol} {action_label}\n"
        f"entrada recomendada {recommended_text} | fill {signal.entry:.2f} | "
        f"stop {signal.stop:.2f} | objetivo {signal.target:.2f}\n"
        f"confianza {signal.confidence:.2f} | "
        f"riesgo ${effective_risk:.2f}\n"
        f"tesis: {short}"
    )


def _notification_exists(db, dedupe_key: str) -> bool:
    return (
        db.query(Notification)
        .filter(Notification.dedupe_key == dedupe_key)
        .first()
        is not None
    )


@_with_lock(_NOTIFY_LOCK)
def notify_signal(
    db, signal: Signal, thesis, notifier=None
) -> list[Notification]:
    settings = get_alert_settings(db)
    if not settings["enabled"]:
        return []

    message = _telegram_message(signal, thesis)
    action_label = "compra" if signal.action == "buy" else signal.action
    title = f"Señal {signal.symbol} {action_label}"
    pending: list[Notification] = []

    inapp_key = f"inapp:{signal.dedupe_key}"
    inapp: Notification | None = None
    if not _notification_exists(db, inapp_key):
        inapp = Notification(
            signal_id=signal.id,
            channel="inapp",
            title=title,
            body=message,
            priority="high",
            dedupe_key=inapp_key,
            status="pending",
        )
        db.add(inapp)
        pending.append(inapp)

    telegram_key = f"telegram:{signal.dedupe_key}"
    telegram: Notification | None = (
        db.query(Notification)
        .filter(Notification.dedupe_key == telegram_key)
        .first()
    )
    created_telegram = False
    if telegram is None and notifier is not None:
        telegram = Notification(
            signal_id=signal.id,
            channel="telegram",
            title=title,
            body=message,
            priority="high",
            dedupe_key=telegram_key,
            status="pending",
        )
        db.add(telegram)
        pending.append(telegram)
        created_telegram = True

    # A failed Telegram row is retried instead of being treated as delivered.
    retry_telegram = (
        notifier is not None
        and telegram is not None
        and not created_telegram
        and telegram.status == "failed"
    )

    if not pending and not retry_telegram:
        return []
    if pending:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return []

    if inapp is not None:
        inapp.status = "sent"
    if retry_telegram or created_telegram:
        assert telegram is not None and notifier is not None
        try:
            notifier.send(message)
        except Exception:
            logger.warning("Telegram notification failed")
            telegram.status = "failed"
        else:
            telegram.status = "sent"
    db.commit()
    result = list(pending)
    if retry_telegram and telegram is not None:
        result.append(telegram)
    for notification in result:
        db.refresh(notification)
    return result


@_with_lock(_NOTIFY_LOCK)
def retry_pending_notifications(db, notifier=None) -> list[Notification]:
    """Retry signal notifications left ``pending``/``failed``.

    Telegram rows are retried externally. In-app rows only need their status
    reconciled to ``sent`` (there is no external delivery). Report
    notifications (``report:*``) are intentionally excluded: an old report
    must never be re-sent by the cycle retry.
    """
    if not get_alert_settings(db)["enabled"]:
        return []
    telegram_rows = []
    if notifier is not None:
        telegram_rows = (
            db.query(Notification)
            .filter(
                Notification.channel == "telegram",
                Notification.status.in_(("pending", "failed")),
                Notification.signal_id > 0,
                ~Notification.dedupe_key.like("report:%"),
            )
            .order_by(Notification.created_at.asc(), Notification.id.asc())
            .all()
        )
    inapp_rows = (
        db.query(Notification)
        .filter(
            Notification.channel == "inapp",
            Notification.status == "pending",
            Notification.signal_id > 0,
            ~Notification.dedupe_key.like("report:%"),
        )
        .order_by(Notification.created_at.asc(), Notification.id.asc())
        .all()
    )
    retried: list[Notification] = []
    for row in telegram_rows:
        try:
            notifier.send(row.body)
        except Exception:
            logger.warning("Telegram retry failed")
            row.status = "failed"
        else:
            row.status = "sent"
        retried.append(row)
    for row in inapp_rows:
        row.status = "sent"
        retried.append(row)
    if retried:
        db.commit()
    return retried


def process_thesis(
    db, thesis, *, notifier=None, prices=None
) -> dict:
    """Create signal, open the paper position and notify.

    The position uses ``signal.size_qty`` (already sized mark-to-market by
    ``create_signal``); ``prices`` is accepted for API-cycle compatibility.
    """
    signal = create_signal(db, thesis)
    if signal is None:
        return {
            "signal": None,
            "position": None,
            "notifications": [],
        }

    position = open_position(
        db,
        symbol=signal.symbol,
        entry=signal.entry,
        stop=signal.stop,
        target=signal.target,
        thesis_id=thesis.id,
        signal_id=signal.id,
        quantity=signal.size_qty,
    )
    if position is None:
        db.delete(signal)
        db.commit()
        return {
            "signal": None,
            "position": None,
            "notifications": [],
        }
    # The explicit quantity is authoritative. open_position can only reduce it
    # for cash/position-cap limits; reconcile the signal in that case instead
    # of silently replacing it with a cost-based recomputation.
    if position.quantity != signal.size_qty:
        signal.size_qty = position.quantity
    signal.risk_dollars = signal.size_qty * (
        signal.entry - signal.stop
    )
    db.commit()
    db.refresh(signal)
    notifications = notify_signal(
        db, signal, thesis, notifier=notifier
    )
    return {
        "signal": signal,
        "position": position,
        "notifications": notifications,
    }
