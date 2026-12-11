"""Tests for signals, notifications and thesis processing."""

from __future__ import annotations

from datetime import date

from app.alerts.service import (
    create_signal,
    get_alert_settings,
    notify_signal,
    process_thesis,
    set_alert_settings,
)
from app.alerts.telegram import TelegramError
from app.models.notification import Notification
from app.models.signal import Signal
from app.models.thesis import Thesis


def add_thesis(
    db,
    symbol: str = "AAPL",
    *,
    action: str = "buy",
    gate_status: str = "approved",
    entry: float = 100.0,
    stop: float = 90.0,
    target: float = 120.0,
    confidence: float = 0.7,
) -> Thesis:
    row = Thesis(
        symbol=symbol,
        action=action,
        confidence=confidence,
        entry=entry,
        stop=stop,
        target=target,
        horizon_days=30,
        thesis_text="Ruptura con volumen.",
        evidence_json="[]",
        risks_json="[]",
        agent_outputs_json="{}",
        gate_status=gate_status,
        gate_reasons_json="[]",
        model="fake-model",
        usage_json="{}",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


class FailingNotifier:
    def send(self, text: str) -> None:
        raise TelegramError("boom")


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)


def test_alert_settings_roundtrip(db_session):
    assert get_alert_settings(db_session) == {
        "enabled": True,
        "max_per_day": 3,
        "cooldown_days": 3,
    }

    updated = set_alert_settings(
        db_session,
        {"enabled": False, "max_per_day": 1, "cooldown_days": 7},
    )

    assert updated == {
        "enabled": False,
        "max_per_day": 1,
        "cooldown_days": 7,
    }
    assert get_alert_settings(db_session) == updated


def test_signal_from_approved_buy(db_session):
    thesis = add_thesis(db_session)

    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )

    assert signal is not None
    assert signal.thesis_id == thesis.id
    assert signal.symbol == "AAPL"
    assert signal.action == "buy"
    assert signal.size_qty == 10.0
    assert signal.risk_dollars == 100.0
    assert signal.dedupe_key == "AAPL:buy:2025-01-02"
    assert signal.status == "created"


def test_signal_skips_not_approved_or_hold(db_session):
    pending = add_thesis(db_session, gate_status="needs_review")
    hold = add_thesis(db_session, action="hold")

    assert create_signal(
        db_session, pending, today=date(2025, 1, 2)
    ) is None
    assert create_signal(
        db_session, hold, today=date(2025, 1, 3)
    ) is None


def test_cooldown_blocks_same_symbol(db_session):
    first = add_thesis(db_session)
    second = add_thesis(db_session)
    third = add_thesis(db_session)

    assert create_signal(
        db_session, first, today=date(2025, 1, 1)
    ) is not None
    assert create_signal(
        db_session, second, today=date(2025, 1, 1)
    ) is None
    assert create_signal(
        db_session, third, today=date(2025, 1, 5)
    ) is not None


def test_max_per_day_blocks_fourth(db_session):
    set_alert_settings(
        db_session, {"max_per_day": 3, "cooldown_days": 0}
    )
    symbols = ["A", "B", "C", "D"]
    theses = [add_thesis(db_session, symbol) for symbol in symbols]

    created = [
        create_signal(db_session, thesis, today=date(2025, 1, 2))
        for thesis in theses[:3]
    ]
    fourth = create_signal(
        db_session, theses[3], today=date(2025, 1, 2)
    )

    assert all(signal is not None for signal in created)
    assert fourth is None
    assert db_session.query(Signal).count() == 3


def test_sizing_uses_portfolio(db_session):
    thesis = add_thesis(db_session)

    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )

    assert signal is not None
    assert signal.size_qty == 10.0
    assert signal.risk_dollars == 100.0


def test_notify_inapp_and_dedupe(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None

    first = notify_signal(db_session, signal, thesis)
    second = notify_signal(db_session, signal, thesis)

    assert len(first) == 1
    assert first[0].channel == "inapp"
    assert first[0].status == "sent"
    assert first[0].dedupe_key == f"inapp:{signal.dedupe_key}"
    assert second == []
    assert db_session.query(Notification).count() == 1


def test_notify_respects_alerts_enabled(db_session):
    set_alert_settings(db_session, {"enabled": False})
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None

    assert notify_signal(db_session, signal, thesis) == []
    assert db_session.query(Notification).count() == 0


def test_notify_telegram_failure_keeps_inapp(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None

    notifications = notify_signal(
        db_session, signal, thesis, notifier=FailingNotifier()
    )

    by_channel = {item.channel: item for item in notifications}
    assert by_channel["inapp"].status == "sent"
    assert by_channel["telegram"].status == "failed"
    assert db_session.query(Notification).count() == 2


def test_notify_sends_telegram_message(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None
    notifier = FakeNotifier()

    notifications = notify_signal(
        db_session, signal, thesis, notifier=notifier
    )

    assert {item.channel for item in notifications} == {
        "inapp",
        "telegram",
    }
    assert len(notifier.sent) == 1
    message = notifier.sent[0]
    for fragment in (
        "SIMULADO",
        "AAPL",
        "entrada",
        "stop",
        "objetivo",
        "confianza",
        "riesgo",
        "tesis",
    ):
        assert fragment in message


def test_process_thesis_opens_position_and_notifies(db_session):
    thesis = add_thesis(db_session)

    result = process_thesis(db_session, thesis)

    assert result["signal"] is not None
    assert result["position"] is not None
    assert result["position"].quantity == 10.0
    assert result["position"].signal_id == result["signal"].id
    assert len(result["notifications"]) == 1
    assert result["notifications"][0].channel == "inapp"
