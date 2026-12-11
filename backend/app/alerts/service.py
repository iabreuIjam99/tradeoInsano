"""Signals, anti-spam, notifications and thesis processing."""

from __future__ import annotations

from datetime import date

from sqlalchemy.exc import IntegrityError

from app.alerts.telegram import TelegramError
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.portfolio.service import (
    get_account,
    get_portfolio_settings,
    open_position,
    suggest_size,
)
from app.services.secrets_store import SecretsStore

_ALERT_DEFAULTS = {
    "enabled": True,
    "max_per_day": 3,
    "cooldown_days": 3,
}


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
    return get_alert_settings(db)


def _signal_day(signal: Signal) -> date | None:
    try:
        return date.fromisoformat(signal.dedupe_key.rsplit(":", 1)[-1])
    except (AttributeError, ValueError):
        if signal.created_at is None:
            return None
        return signal.created_at.date()


def create_signal(
    db, thesis, *, today: date | None = None
) -> Signal | None:
    if thesis.action != "buy" or thesis.gate_status != "approved":
        return None

    settings = get_alert_settings(db)
    day = today or date.today()
    symbol = str(thesis.symbol).strip().upper()
    dedupe_key = f"{symbol}:buy:{day.isoformat()}"

    if (
        db.query(Signal)
        .filter(Signal.dedupe_key == dedupe_key)
        .first()
        is not None
    ):
        return None

    count = (
        db.query(Signal)
        .filter(Signal.dedupe_key.like(f"%:buy:{day.isoformat()}"))
        .count()
    )
    if count >= settings["max_per_day"]:
        return None

    last = (
        db.query(Signal)
        .filter(
            Signal.symbol == symbol,
            Signal.action == "buy",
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
    equity = account.cash + sum(
        row.quantity * row.entry_price for row in open_rows
    )
    quantity, risk_dollars = suggest_size(
        equity,
        account.cash,
        float(thesis.entry),
        float(thesis.stop),
        risk_pct=portfolio["risk_per_trade_pct"],
        max_position_pct=portfolio["max_position_pct"],
        max_positions=portfolio["max_positions"],
        open_positions=len(open_rows),
    )
    if quantity <= 0:
        return None

    signal = Signal(
        thesis_id=thesis.id,
        symbol=symbol,
        action="buy",
        entry=float(thesis.entry),
        stop=float(thesis.stop),
        target=float(thesis.target),
        confidence=float(thesis.confidence),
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
    return (
        f"SIMULADO · {signal.symbol} {signal.action}\n"
        f"entrada {signal.entry:.2f} | stop {signal.stop:.2f} | "
        f"objetivo {signal.target:.2f}\n"
        f"confianza {signal.confidence:.2f} | "
        f"riesgo ${signal.risk_dollars:.2f}\n"
        f"tesis: {short}"
    )


def _notification_exists(db, dedupe_key: str) -> bool:
    return (
        db.query(Notification)
        .filter(Notification.dedupe_key == dedupe_key)
        .first()
        is not None
    )


def notify_signal(
    db, signal: Signal, thesis, notifier=None
) -> list[Notification]:
    settings = get_alert_settings(db)
    if not settings["enabled"]:
        return []

    message = _telegram_message(signal, thesis)
    title = f"Señal {signal.symbol} {signal.action}"
    created: list[Notification] = []

    inapp_key = f"inapp:{signal.dedupe_key}"
    if not _notification_exists(db, inapp_key):
        inapp = Notification(
            signal_id=signal.id,
            channel="inapp",
            title=title,
            body=message,
            priority="high",
            dedupe_key=inapp_key,
            status="sent",
        )
        db.add(inapp)
        created.append(inapp)

    if notifier is not None:
        telegram_key = f"telegram:{signal.dedupe_key}"
        if not _notification_exists(db, telegram_key):
            status = "sent"
            try:
                notifier.send(message)
            except TelegramError:
                status = "failed"
            telegram = Notification(
                signal_id=signal.id,
                channel="telegram",
                title=title,
                body=message,
                priority="high",
                dedupe_key=telegram_key,
                status=status,
            )
            db.add(telegram)
            created.append(telegram)

    if not created:
        return []
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return []
    for notification in created:
        db.refresh(notification)
    return created


def process_thesis(
    db, thesis, *, notifier=None, prices=None
) -> dict:
    """Create signal, open the paper position and notify.

    ``prices`` is accepted for API-cycle compatibility; this task sizes from
    entry prices and does not mark to market here.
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
    )
    notifications = notify_signal(
        db, signal, thesis, notifier=notifier
    )
    return {
        "signal": signal,
        "position": position,
        "notifications": notifications,
    }
