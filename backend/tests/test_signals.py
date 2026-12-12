"""Tests for signals, notifications and thesis processing."""

from __future__ import annotations

import threading
from datetime import date
from types import SimpleNamespace

import pytest

from app.alerts.service import (
    create_signal,
    get_alert_settings,
    notify_signal,
    process_thesis,
    retry_pending_notifications,
    set_alert_settings,
)
from app.alerts.telegram import TelegramError
from app.core.db import SessionLocal
from app.core.timeutils import today_local
from app.models.bar import Bar
from app.models.notification import Notification
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.portfolio.service import (
    get_account,
    get_portfolio_settings,
    open_position,
    portfolio_snapshot,
    suggest_size,
)
from app.services.secrets_store import SecretsStore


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
    reference_close: float | None = None,
) -> Thesis:
    if reference_close is None:
        reference_close = entry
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
        reference_close=reference_close,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


class FailingNotifier:
    def send(self, text: str) -> None:
        raise TelegramError("boom")


class RuntimeNotifier:
    def send(self, text: str) -> None:
        raise RuntimeError("unexpected secret-token")


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)


class FlakyNotifier:
    def __init__(self) -> None:
        self.calls = 0
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("boom")
        self.sent.append(text)


def test_alert_settings_roundtrip(db_session):
    assert get_alert_settings(db_session) == {
        "enabled": True,
        "max_per_day": 3,
        "cooldown_days": 3,
        "analysis_enabled": True,
        "signals_enabled": True,
    }

    updated = set_alert_settings(
        db_session,
        {
            "enabled": False,
            "max_per_day": 1,
            "cooldown_days": 7,
            "analysis_enabled": False,
            "signals_enabled": False,
        },
    )

    assert updated == {
        "enabled": False,
        "max_per_day": 1,
        "cooldown_days": 7,
        "analysis_enabled": False,
        "signals_enabled": False,
    }
    assert get_alert_settings(db_session) == updated


def test_create_signal_disabled_by_settings(db_session):
    thesis = add_thesis(db_session)
    set_alert_settings(db_session, {"signals_enabled": False})

    assert (
        create_signal(db_session, thesis, today=date(2025, 1, 2))
        is None
    )
    assert db_session.query(Signal).count() == 0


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
    assert signal.entry == 100.0
    assert signal.dedupe_key == "AAPL:buy:2025-01-02"
    assert signal.status == "created"


def test_signal_fill_uses_reference_close(db_session):
    thesis = add_thesis(
        db_session,
        entry=90.1,
        stop=90.0,
        target=120.0,
        reference_close=100.0,
    )

    result = process_thesis(db_session, thesis)

    assert result["signal"] is not None
    assert result["signal"].entry == 100.0
    assert result["position"] is not None
    assert result["position"].entry_price == 100.0
    snapshot = portfolio_snapshot(db_session, {"AAPL": 100.0})
    assert snapshot["positions"][0]["pnl"] == pytest.approx(0.0)


def test_create_signal_rejects_fill_at_or_above_target(db_session):
    thesis = add_thesis(
        db_session,
        entry=100.0,
        stop=98.0,
        target=103.0,
        reference_close=110.0,
    )

    assert create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    ) is None


def test_create_signal_rejects_poor_reward_risk_after_fill(db_session):
    thesis = add_thesis(
        db_session,
        entry=90.0,
        stop=88.0,
        target=110.0,
        reference_close=100.0,
    )

    assert create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    ) is None


def test_create_signal_uses_mark_to_market_for_kill_switch(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.initial_cash", "10000")
    store.set("portfolio.max_daily_loss_pct", "0.05")
    get_account(db_session)
    position = open_position(
        db_session,
        symbol="MSFT",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )
    assert position is not None
    db_session.add(
        Bar(
            symbol="MSFT",
            date=today_local(),
            open=40.0,
            high=40.0,
            low=40.0,
            close=40.0,
            volume=1_000,
        )
    )
    db_session.commit()
    thesis = add_thesis(db_session)

    assert create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    ) is None


def test_create_signal_uses_local_day(db_session, monkeypatch):
    monkeypatch.setattr(
        "app.alerts.service.today_local",
        lambda: date(2030, 1, 2),
    )
    thesis = add_thesis(db_session)

    signal = create_signal(db_session, thesis)

    assert signal is not None
    assert signal.dedupe_key == "AAPL:buy:2030-01-02"


def test_create_signal_rejects_invalid_schema(db_session):
    bad_target = add_thesis(db_session, entry=100.0, target=100.0)
    bad_confidence = add_thesis(db_session, confidence=1.2)
    empty_symbol = add_thesis(db_session, symbol="")

    assert create_signal(
        db_session, bad_target, today=date(2025, 1, 2)
    ) is None
    assert create_signal(
        db_session, bad_confidence, today=date(2025, 1, 2)
    ) is None
    assert create_signal(
        db_session, empty_symbol, today=date(2025, 1, 2)
    ) is None


def test_create_signal_blocks_after_daily_loss(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.initial_cash", "10000")
    store.set("portfolio.max_daily_loss_pct", "0.05")
    account = get_account(db_session)
    account.cash = 9_000.0
    db_session.commit()
    thesis = add_thesis(db_session)

    assert create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    ) is None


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


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2025, 1, 2), False),
        (date(2025, 1, 3), False),
        (date(2025, 1, 4), True),
        (date(2025, 1, 5), True),
    ],
)
def test_cooldown_boundary(db_session, day, expected):
    seeded = add_thesis(db_session)
    candidate = add_thesis(db_session)
    assert create_signal(
        db_session, seeded, today=date(2025, 1, 1)
    ) is not None

    signal = create_signal(db_session, candidate, today=day)

    assert (signal is not None) is expected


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


def test_sizing_with_non_default_settings_matches_suggest_size(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.initial_cash", "20000")
    store.set("portfolio.risk_per_trade_pct", "0.02")
    store.set("portfolio.max_position_pct", "0.1")
    store.set("portfolio.max_positions", "2")
    thesis = add_thesis(db_session)

    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )

    account = get_account(db_session)
    settings = get_portfolio_settings(db_session)
    expected_qty, expected_risk = suggest_size(
        account.cash,
        account.cash,
        100.0,
        90.0,
        risk_pct=settings["risk_per_trade_pct"],
        max_position_pct=settings["max_position_pct"],
        max_positions=settings["max_positions"],
        open_positions=0,
    )
    assert signal is not None
    assert signal.size_qty == expected_qty == 20.0
    assert signal.risk_dollars == expected_risk == 400.0


def test_signal_rejects_invalid_prices(db_session):
    equal = add_thesis(db_session, stop=100.0)
    nan = SimpleNamespace(
        id=999,
        symbol="AAPL",
        action="buy",
        gate_status="approved",
        entry=float("nan"),
        stop=90.0,
        target=120.0,
        confidence=0.7,
        thesis_text="x",
    )

    assert create_signal(
        db_session, equal, today=date(2025, 1, 2)
    ) is None
    assert create_signal(
        db_session, nan, today=date(2025, 1, 2)
    ) is None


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
    notifier = FakeNotifier()

    assert notify_signal(db_session, signal, thesis, notifier=notifier) == []
    assert notifier.sent == []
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


def test_notify_generic_telegram_exception_keeps_inapp(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None

    notifications = notify_signal(
        db_session, signal, thesis, notifier=RuntimeNotifier()
    )

    by_channel = {item.channel: item for item in notifications}
    assert by_channel["inapp"].status == "sent"
    assert by_channel["telegram"].status == "failed"
    assert db_session.query(Notification).count() == 2


def test_failed_telegram_is_retried_by_notify_signal(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None
    flaky = FlakyNotifier()

    first = notify_signal(
        db_session, signal, thesis, notifier=flaky
    )
    by_channel = {item.channel: item for item in first}
    assert by_channel["inapp"].status == "sent"
    assert by_channel["telegram"].status == "failed"

    retry = FakeNotifier()
    second = notify_signal(
        db_session, signal, thesis, notifier=retry
    )

    assert [item.channel for item in second] == ["telegram"]
    assert second[0].status == "sent"
    assert len(retry.sent) == 1
    assert db_session.query(Notification).count() == 2
    assert (
        db_session.query(Notification)
        .filter(Notification.channel == "inapp")
        .count()
        == 1
    )


def test_retry_pending_notifications_skips_reports(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None
    notify_signal(
        db_session, signal, thesis, notifier=FailingNotifier()
    )
    db_session.add(
        Notification(
            signal_id=0,
            channel="telegram",
            title="old report",
            body="old report",
            priority="normal",
            dedupe_key="report:telegram:daily:2025-01-01",
            status="pending",
        )
    )
    db_session.commit()
    retry = FakeNotifier()

    retried = retry_pending_notifications(db_session, retry)

    assert len(retried) == 1
    assert retried[0].channel == "telegram"
    assert retried[0].status == "sent"
    assert len(retry.sent) == 1
    assert (
        db_session.query(Notification)
        .filter(Notification.channel == "inapp")
        .count()
        == 1
    )
    report_row = (
        db_session.query(Notification)
        .filter(Notification.dedupe_key.like("report:%"))
        .one()
    )
    assert report_row.status == "pending"


def test_retry_pending_marks_inapp_sent_without_sending(db_session):
    db_session.add_all(
        [
            Notification(
                signal_id=1,
                channel="inapp",
                title="orphan",
                body="orphan",
                dedupe_key="inapp:orphan",
                status="pending",
            ),
            Notification(
                signal_id=0,
                channel="inapp",
                title="old report",
                body="old report",
                dedupe_key="report:inapp:daily:2025-01-01",
                status="pending",
            ),
        ]
    )
    db_session.commit()
    notifier = FakeNotifier()

    retried = retry_pending_notifications(db_session, notifier)

    assert len(retried) == 1
    assert retried[0].channel == "inapp"
    assert retried[0].status == "sent"
    assert notifier.sent == []
    report_row = (
        db_session.query(Notification)
        .filter(Notification.dedupe_key.like("report:%"))
        .one()
    )
    assert report_row.status == "pending"


def test_retry_pending_without_notifier_leaves_telegram(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None
    notify_signal(
        db_session, signal, thesis, notifier=FailingNotifier()
    )

    assert retry_pending_notifications(db_session) == []
    row = (
        db_session.query(Notification)
        .filter(Notification.channel == "telegram")
        .one()
    )
    assert row.status == "failed"


def test_preexisting_notification_is_not_sent_again(db_session):
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None
    db_session.add(
        Notification(
            signal_id=signal.id,
            channel="telegram",
            title="existing",
            body="existing",
            priority="high",
            dedupe_key=f"telegram:{signal.dedupe_key}",
            status="pending",
        )
    )
    db_session.commit()
    notifier = FakeNotifier()

    notifications = notify_signal(
        db_session, signal, thesis, notifier=notifier
    )

    assert notifier.sent == []
    assert [item.channel for item in notifications] == ["inapp"]
    assert db_session.query(Notification).count() == 2


def test_notify_sends_telegram_message(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.risk_per_trade_pct", "0.05")
    thesis = add_thesis(db_session)
    signal = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert signal is not None
    assert signal.size_qty == 25.0
    assert signal.risk_dollars == 500.0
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
        "compra",
        "entrada",
        "stop",
        "objetivo",
        "confianza",
        "riesgo",
        "tesis",
    ):
        assert fragment in message
    assert "riesgo $250.00" in message
    assert "$500.00" not in message
    assert " buy" not in message


def test_process_thesis_opens_position_and_notifies(db_session):
    thesis = add_thesis(db_session)

    result = process_thesis(db_session, thesis)

    assert result["signal"] is not None
    assert result["position"] is not None
    assert result["position"].quantity == 10.0
    assert result["position"].signal_id == result["signal"].id
    assert len(result["notifications"]) == 1
    assert result["notifications"][0].channel == "inapp"


def test_process_reconciles_signal_with_position(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.initial_cash", "1000")
    store.set("portfolio.risk_per_trade_pct", "1.0")
    store.set("portfolio.max_position_pct", "1.0")
    store.set("portfolio.max_daily_loss_pct", "0.99")
    account = get_account(db_session)
    account.cash = 100.0
    open_position(
        db_session,
        symbol="MSFT",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=99,
    )
    account = get_account(db_session)
    account.cash = 100.0
    db_session.commit()
    thesis = add_thesis(
        db_session,
        entry=100.0,
        stop=90.0,
        target=120.0,
        reference_close=100.0,
    )
    notifier = FakeNotifier()

    result = process_thesis(db_session, thesis, notifier=notifier)

    assert result["signal"] is not None
    assert result["position"] is not None
    assert result["position"].quantity == pytest.approx(1.0)
    assert result["signal"].size_qty == pytest.approx(1.0)
    assert result["signal"].risk_dollars == pytest.approx(10.0)
    assert "riesgo $10.00" in notifier.sent[0]


def test_process_thesis_uses_m2m_signal_quantity(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.initial_cash", "10000")
    store.set("portfolio.risk_per_trade_pct", "0.01")
    store.set("portfolio.max_position_pct", "0.25")
    store.set("portfolio.max_positions", "5")
    store.set("portfolio.max_daily_loss_pct", "0.9")
    get_account(db_session)
    losing = open_position(
        db_session,
        symbol="MSFT",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=99,
        quantity=20.0,
    )
    assert losing is not None
    db_session.add(
        Bar(
            symbol="MSFT",
            date=today_local(),
            open=50.0,
            high=50.0,
            low=50.0,
            close=50.0,
            volume=1_000,
        )
    )
    db_session.commit()
    thesis = add_thesis(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=95.0,
        target=120.0,
        reference_close=100.0,
    )

    result = process_thesis(db_session, thesis)

    assert result["signal"] is not None
    assert result["position"] is not None
    # M2M equity is 8_000 cash + 20 * 50 = 9_000. Risk sizing: 90 / 5 = 18.
    # A cost-based recomputation would produce 20 and must not be used.
    assert result["signal"].size_qty == pytest.approx(18.0)
    assert result["position"].quantity == pytest.approx(18.0)
    assert result["position"].signal_id == result["signal"].id


def test_process_deletes_signal_if_position_not_opened(
    db_session, monkeypatch
):
    thesis = add_thesis(db_session)
    monkeypatch.setattr(
        "app.alerts.service.open_position",
        lambda *args, **kwargs: None,
    )

    result = process_thesis(db_session, thesis)

    assert result["signal"] is None
    assert result["position"] is None
    assert result["notifications"] == []
    assert db_session.query(Signal).count() == 0


def test_create_signal_replaces_legacy_skipped_signal(db_session):
    thesis = add_thesis(db_session)
    first = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )
    assert first is not None
    first.status = "skipped"
    db_session.commit()

    second = create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    )

    assert second is not None
    assert second.status == "created"
    assert db_session.query(Signal).count() == 1


def test_create_signal_skips_when_symbol_already_open(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )
    thesis = add_thesis(db_session)

    assert create_signal(
        db_session, thesis, today=date(2025, 1, 2)
    ) is None

    result = process_thesis(db_session, thesis)

    assert result["signal"] is None
    assert result["position"] is None
    assert result["notifications"] == []
    assert db_session.query(Notification).count() == 0


def test_create_signal_is_atomic_for_max_per_day(client, db_session):
    set_alert_settings(
        db_session, {"max_per_day": 1, "cooldown_days": 0}
    )
    thesis_a = add_thesis(db_session, "A")
    thesis_b = add_thesis(db_session, "B")
    barrier = threading.Barrier(2)
    results: list[int | None] = []

    def worker(thesis_id: int) -> None:
        session = SessionLocal()
        try:
            thesis = session.get(Thesis, thesis_id)
            barrier.wait()
            signal = create_signal(
                session, thesis, today=date(2025, 1, 2)
            )
            results.append(signal.id if signal is not None else None)
        finally:
            session.close()

    threads = [
        threading.Thread(target=worker, args=(thesis_a.id,)),
        threading.Thread(target=worker, args=(thesis_b.id,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(result is not None for result in results) == 1
    assert db_session.query(Signal).count() == 1
