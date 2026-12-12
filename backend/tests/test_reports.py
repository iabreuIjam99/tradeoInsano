"""Tests for equity snapshots and daily/weekly reports."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.alerts.telegram import TelegramError
from app.core.config import settings
from app.core.timeutils import today_local
from app.models.bar import Bar
from app.models.equity_snapshot import EquitySnapshot
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.report import Report
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.portfolio.service import get_account, open_position, reset_portfolio
from app.reports.engine import generate_report, report_to_dict
from app.reports.snapshots import snapshot_equity


class FakeNotifier:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[str] = []
        self.error = error
        self.closed = False

    def send(self, text: str) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append(text)

    def close(self) -> None:
        self.closed = True


def add_snapshot(db, day: date, equity: float, cash: float | None = None) -> None:
    db.add(
        EquitySnapshot(
            date=day,
            cash=equity if cash is None else cash,
            equity=equity,
            pnl_total=0.0,
        )
    )
    db.commit()


def add_bar(db, symbol: str, day: date, close: float) -> None:
    db.add(
        Bar(
            symbol=symbol,
            date=day,
            open=close,
            high=close,
            low=close,
            close=close,
            volume=1_000,
        )
    )
    db.commit()


def add_closed(
    db,
    symbol: str,
    exit_date: date,
    realized: float,
    *,
    quantity: float = 1.0,
) -> None:
    entry = 100.0
    db.add(
        PaperPosition(
            symbol=symbol,
            quantity=quantity,
            entry_price=entry,
            entry_date=exit_date - timedelta(days=1),
            stop=90.0,
            target=120.0,
            thesis_id=1,
            status="closed",
            exit_price=entry + realized / quantity,
            exit_date=exit_date,
            realized_pnl=realized,
        )
    )
    db.commit()


def test_snapshot_equity_idempotent_today(client, db_session):
    today = today_local()
    account = get_account(db_session)
    account.cash = 10_000.0
    db_session.commit()

    first = snapshot_equity(db_session)
    assert first is not None
    account.cash = 10_500.0
    db_session.commit()
    second = snapshot_equity(db_session)

    assert second is not None
    assert second.id == first.id
    assert db_session.query(EquitySnapshot).count() == 1
    assert second.date == today
    assert second.cash == 10_500.0
    assert second.equity == 10_500.0


def test_snapshot_past_existing_is_not_rewritten(client, db_session):
    past = date(2025, 1, 2)
    add_snapshot(db_session, past, 9_000.0)
    account = get_account(db_session)
    account.cash = 12_000.0
    db_session.commit()

    row = snapshot_equity(db_session, as_of=past, prices={"AAPL": 1.0})

    assert row is not None
    assert row.date == past
    assert row.equity == 9_000.0


def test_daily_report_vs_spy(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    add_bar(db_session, "SPY", start, 100.0)
    add_bar(db_session, "SPY", end, 101.0)

    report = generate_report(db_session, "daily", as_of=end)

    summary = json.loads(report.summary_json)
    assert summary["kind"] == "daily"
    assert summary["period_start"] == end.isoformat()
    assert summary["period_end"] == end.isoformat()
    assert summary["equity_start"] == 10_000.0
    assert summary["equity_end"] == 10_100.0
    assert summary["return_pct"] == pytest.approx(0.01)
    assert summary["pnl"] == pytest.approx(100.0)
    assert summary["spy_return_pct"] == pytest.approx(0.01)
    assert summary["alpha_pct"] == pytest.approx(0.0)
    assert "SIMULADO" in report.body_text
    assert "P&L bruto" in report.body_text
    assert "SPY" in report.body_text


def test_weekly_report_period_trades_and_counts(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    add_snapshot(db_session, start - timedelta(days=1), 10_000.0)
    add_snapshot(db_session, end, 10_500.0)
    add_closed(db_session, "AAPL", date(2025, 1, 3), 200.0)
    add_closed(db_session, "MSFT", date(2025, 1, 6), -50.0)
    add_closed(db_session, "OUT", date(2025, 1, 20), 999.0)

    db_session.add(
        Signal(
            thesis_id=1,
            symbol="AAPL",
            action="buy",
            entry=100.0,
            stop=90.0,
            target=120.0,
            confidence=0.7,
            size_qty=1.0,
            risk_dollars=10.0,
            dedupe_key="AAPL:buy:2025-01-03",
            status="created",
            created_at=datetime(2025, 1, 3, 12, 0, tzinfo=UTC),
        )
    )
    db_session.add(
        Signal(
            thesis_id=2,
            symbol="MSFT",
            action="buy",
            entry=100.0,
            stop=90.0,
            target=120.0,
            confidence=0.7,
            size_qty=1.0,
            risk_dollars=10.0,
            dedupe_key="MSFT:buy:2025-01-20",
            status="created",
            created_at=datetime(2025, 1, 20, 12, 0, tzinfo=UTC),
        )
    )
    db_session.add(
        Thesis(
            symbol="AAPL",
            action="buy",
            confidence=0.7,
            entry=100.0,
            stop=90.0,
            target=120.0,
            horizon_days=30,
            thesis_text="t",
            evidence_json="[]",
            risks_json="[]",
            agent_outputs_json="{}",
            gate_status="approved",
            gate_reasons_json="[]",
            model="m",
            usage_json="{}",
            created_at=datetime(2025, 1, 4, 12, 0, tzinfo=UTC),
        )
    )
    db_session.add(
        Notification(
            signal_id=1,
            channel="inapp",
            title="n",
            body="b",
            dedupe_key="inapp:test",
            created_at=datetime(2025, 1, 5, 12, 0, tzinfo=UTC),
        )
    )
    db_session.commit()

    report = generate_report(db_session, "weekly", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["period_start"] == start.isoformat()
    assert summary["period_end"] == end.isoformat()
    assert summary["closed_trades"] == 2
    assert summary["realized_pnl"] == pytest.approx(150.0)
    assert summary["win_rate"] == pytest.approx(0.5)
    assert summary["signals"] == 1
    assert summary["theses"] == 1
    assert summary["alerts"] == 1


def test_weekly_spy_uses_previous_close_for_alignment(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    add_snapshot(db_session, start - timedelta(days=1), 10_000.0)
    add_snapshot(db_session, end, 10_500.0)
    add_bar(db_session, "SPY", start - timedelta(days=1), 100.0)
    add_bar(db_session, "SPY", start, 101.0)
    add_bar(db_session, "SPY", end, 105.0)

    report = generate_report(db_session, "weekly", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["spy_return_pct"] == pytest.approx(0.05)
    assert summary["alpha_pct"] == pytest.approx(0.0)


def test_report_requires_exact_spy_bars(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    add_bar(db_session, "SPY", start, 100.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["spy_return_pct"] is None
    assert summary["alpha_pct"] is None
    assert summary["provisional"] is False
    assert summary["alpha_reason"] == (
        "sin cierre SPY exacto en las fechas alineadas"
    )
    assert "exacto" in report.body_text
    assert "Alpha: no disponible (sin cierre SPY exacto" in report.body_text


def test_historical_report_omits_current_positions(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    add_snapshot(db_session, start - timedelta(days=1), 10_000.0)
    add_snapshot(db_session, end, 10_000.0)
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=end - timedelta(days=1),
    )

    report = generate_report(db_session, "weekly", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["positions_open"] is None
    assert summary["top_positions"] == []
    assert "n/d (histórico)" in report.body_text


def test_report_without_spy(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["spy_return_pct"] is None
    assert summary["alpha_pct"] is None
    assert "SPY" in report.body_text
    assert "no disponible" in report.body_text


def test_report_existing_send_true_notifies_once(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    notifier = FakeNotifier()
    report = generate_report(
        db_session, "daily", as_of=end, send=True, notifier=notifier
    )

    same = generate_report(
        db_session, "daily", as_of=end, send=True, notifier=notifier
    )
    again = generate_report(
        db_session, "daily", as_of=end, send=True, notifier=notifier
    )

    assert same.id == report.id == again.id
    assert report_to_dict(report, created=True)["created"] is True
    assert report_to_dict(same)["created"] is False
    rows = (
        db_session.query(Notification)
        .filter(Notification.dedupe_key.like("report:%"))
        .all()
    )
    assert {row.channel for row in rows} == {"inapp", "telegram"}
    assert len(rows) == 2
    assert len(notifier.sent) == 1


def test_snapshot_past_missing_uses_nearest_and_future_clamps(
    client, db_session
):
    today = today_local()
    past = date(2025, 1, 1)
    add_snapshot(db_session, past, 9_000.0)

    nearest = snapshot_equity(
        db_session, as_of=past + timedelta(days=5)
    )
    future = snapshot_equity(
        db_session, as_of=today + timedelta(days=10)
    )

    assert nearest is not None
    assert nearest.date == past
    assert future is not None
    assert future.date == today


def test_body_says_alpha_unavailable_when_not_computable(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 0.0)
    add_snapshot(db_session, end, 100.0)
    add_bar(db_session, "SPY", start, 100.0)
    add_bar(db_session, "SPY", end, 101.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["alpha_pct"] is None
    assert summary["alpha_reason"] == "equity inicial no válida"
    assert "Alpha: no disponible" in report.body_text
    assert "equity inicial no válida" in report.body_text
    assert "Alpha: —" not in report.body_text


def test_monday_daily_uses_previous_friday_baseline(client, db_session):
    friday = date(2025, 1, 3)
    monday = date(2025, 1, 6)
    add_snapshot(db_session, friday, 10_000.0)
    add_snapshot(db_session, monday, 10_100.0)
    add_bar(db_session, "SPY", friday, 100.0)
    add_bar(db_session, "SPY", monday, 101.0)

    report = generate_report(db_session, "daily", as_of=monday)
    summary = json.loads(report.summary_json)

    assert summary["expected_equity_start_date"] == friday.isoformat()
    assert summary["expected_equity_end_date"] == monday.isoformat()
    assert summary["equity_start_date"] == friday.isoformat()
    assert summary["provisional"] is False
    assert summary["alpha_pct"] == pytest.approx(0.0)
    assert "Reporte provisional" not in report.body_text


def test_monday_ignores_weekend_snapshot_for_baseline(
    client, db_session
):
    friday = date(2025, 1, 3)
    saturday = date(2025, 1, 4)
    monday = date(2025, 1, 6)
    add_snapshot(db_session, friday, 10_000.0)
    add_snapshot(db_session, saturday, 9_900.0)
    add_snapshot(db_session, monday, 10_100.0)
    add_bar(db_session, "SPY", friday, 100.0)
    add_bar(db_session, "SPY", monday, 101.0)

    report = generate_report(db_session, "daily", as_of=monday)
    summary = json.loads(report.summary_json)

    assert summary["expected_equity_start_date"] == friday.isoformat()
    assert summary["equity_start_date"] == friday.isoformat()
    assert summary["equity_start"] == pytest.approx(10_000.0)
    assert summary["provisional"] is False
    assert summary["provisional_reason"] is None
    assert summary["alpha_pct"] == pytest.approx(0.0)
    assert "Reporte provisional" not in report.body_text


def test_tuesday_after_missing_monday_snapshot_is_provisional(
    client, db_session
):
    friday = date(2025, 1, 3)
    tuesday = date(2025, 1, 7)
    add_snapshot(db_session, friday, 10_000.0)
    add_snapshot(db_session, tuesday, 10_100.0)

    report = generate_report(db_session, "daily", as_of=tuesday)
    summary = json.loads(report.summary_json)

    assert summary["expected_equity_start_date"] == "2025-01-06"
    assert summary["equity_start_date"] == friday.isoformat()
    assert summary["provisional"] is True
    assert summary["alpha_pct"] is None
    assert "2025-01-06" in summary["provisional_reason"]
    assert "2025-01-03" in summary["provisional_reason"]
    assert "Reporte provisional" in report.body_text


def test_missing_exact_start_snapshot_marks_provisional(
    client, db_session
):
    end = date(2026, 1, 10)
    add_snapshot(db_session, date(2026, 1, 8), 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    add_bar(db_session, "SPY", date(2026, 1, 8), 100.0)
    add_bar(db_session, "SPY", end, 101.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["provisional"] is True
    assert summary["alpha_pct"] is None
    assert summary["alpha_reason"]
    assert summary["expected_equity_start_date"] == "2026-01-09"
    assert summary["expected_equity_end_date"] == "2026-01-10"
    assert summary["equity_start_date"] == "2026-01-08"
    assert summary["equity_end_date"] == "2026-01-10"
    # Retorno y SPY siguen calculados con las fechas reales.
    assert summary["return_pct"] == pytest.approx(0.01)
    assert summary["spy_return_pct"] == pytest.approx(0.01)
    assert summary["spy_as_of"] == "2026-01-10"
    assert "2026-01-08" in summary["provisional_reason"]
    assert "2026-01-09" in summary["provisional_reason"]
    assert "Reporte provisional" in report.body_text
    assert "Alpha: no disponible" in report.body_text
    assert "Alpha: —" not in report.body_text


def test_missing_exact_end_snapshot_marks_provisional(
    client, db_session
):
    end = date(2026, 1, 10)
    add_snapshot(db_session, date(2026, 1, 9), 10_000.0)
    add_bar(db_session, "SPY", date(2026, 1, 9), 100.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["provisional"] is True
    assert summary["alpha_pct"] is None
    assert summary["equity_start_date"] == "2026-01-09"
    assert summary["equity_end_date"] == "2026-01-09"
    assert "fin" in summary["provisional_reason"]
    assert "2026-01-10" in summary["provisional_reason"]
    assert "Reporte provisional" in report.body_text
    assert "Alpha: no disponible" in report.body_text


def test_exact_snapshots_are_not_provisional(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    add_bar(db_session, "SPY", start, 100.0)
    add_bar(db_session, "SPY", end, 101.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["provisional"] is False
    assert summary["provisional_reason"] is None
    assert summary["alpha_reason"] is None
    assert summary["expected_equity_start_date"] == start.isoformat()
    assert summary["expected_equity_end_date"] == end.isoformat()
    assert summary["alpha_pct"] == pytest.approx(0.0)
    assert "Reporte provisional" not in report.body_text


def test_weekly_expected_snapshot_window(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    add_snapshot(db_session, start - timedelta(days=1), 10_000.0)
    add_snapshot(db_session, end, 10_500.0)
    add_bar(db_session, "SPY", start - timedelta(days=1), 100.0)
    add_bar(db_session, "SPY", end, 105.0)

    report = generate_report(db_session, "weekly", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["expected_equity_start_date"] == "2024-12-31"
    assert summary["expected_equity_end_date"] == "2025-01-07"
    assert summary["provisional"] is False
    assert summary["alpha_pct"] == pytest.approx(0.0)


def test_persisted_report_is_not_rewritten(client, db_session):
    end = date(2025, 1, 2)
    legacy = Report(
        kind="daily",
        period_start=end,
        period_end=end,
        summary_json=json.dumps({"kind": "daily", "legacy": True}),
        body_text="legacy body",
    )
    db_session.add(legacy)
    db_session.commit()
    db_session.refresh(legacy)

    same = generate_report(db_session, "daily", as_of=end)
    payload = report_to_dict(same)

    assert same.id == legacy.id
    assert same.body_text == "legacy body"
    assert payload["summary"] == {"kind": "daily", "legacy": True}
    assert db_session.query(Report).count() == 1


def test_report_counts_include_range_boundaries(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    add_snapshot(db_session, start - timedelta(days=1), 10_000.0)
    add_snapshot(db_session, end, 10_000.0)
    tz = ZoneInfo(settings.app_tz)

    def local_at(day: date):
        return (
            datetime.combine(day, time(12), tzinfo=tz)
            .astimezone(UTC)
            .replace(tzinfo=None)
        )

    db_session.add(
        Signal(
            thesis_id=1,
            symbol="A",
            action="buy",
            entry=100.0,
            stop=90.0,
            target=120.0,
            confidence=0.7,
            size_qty=1.0,
            risk_dollars=10.0,
            dedupe_key="A:buy:start",
            created_at=local_at(start),
        )
    )
    db_session.add(
        Signal(
            thesis_id=2,
            symbol="B",
            action="buy",
            entry=100.0,
            stop=90.0,
            target=120.0,
            confidence=0.7,
            size_qty=1.0,
            risk_dollars=10.0,
            dedupe_key="B:buy:after",
            created_at=local_at(end + timedelta(days=1)),
        )
    )
    db_session.commit()

    report = generate_report(db_session, "weekly", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["signals"] == 1


def test_report_alerts_count_events_not_notification_rows(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    signal = Signal(
        thesis_id=1,
        symbol="AAPL",
        action="buy",
        entry=100.0,
        stop=90.0,
        target=120.0,
        confidence=0.7,
        size_qty=1.0,
        risk_dollars=10.0,
        dedupe_key="AAPL:buy:alert-count",
        status="created",
        created_at=datetime(2025, 1, 2, 12, 0, tzinfo=UTC),
    )
    db_session.add(signal)
    db_session.commit()
    db_session.refresh(signal)
    db_session.add_all(
        [
            Notification(
                signal_id=signal.id,
                channel="inapp",
                title="in",
                body="b",
                dedupe_key="inapp:alert-count",
                created_at=datetime(2025, 1, 2, 12, 0, tzinfo=UTC),
            ),
            Notification(
                signal_id=signal.id,
                channel="telegram",
                title="tg",
                body="b",
                dedupe_key="telegram:alert-count",
                created_at=datetime(2025, 1, 2, 12, 0, tzinfo=UTC),
            ),
        ]
    )
    db_session.commit()

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["alerts"] == 1


def test_report_notifications_do_not_count_as_alerts(client, db_session):
    today = today_local()
    add_snapshot(db_session, today - timedelta(days=1), 10_000.0)
    notifier = FakeNotifier()

    daily = generate_report(
        db_session, "daily", as_of=today, send=True, notifier=notifier
    )
    weekly = generate_report(
        db_session, "weekly", as_of=today, send=True, notifier=notifier
    )

    assert json.loads(daily.summary_json)["alerts"] == 0
    assert json.loads(weekly.summary_json)["alerts"] == 0


def test_report_uses_actual_snapshot_dates_for_spy(client, db_session):
    end = date(2025, 1, 2)
    add_snapshot(db_session, end, 10_100.0)
    add_bar(db_session, "SPY", end - timedelta(days=1), 100.0)
    add_bar(db_session, "SPY", end, 101.0)

    report = generate_report(db_session, "daily", as_of=end)
    summary = json.loads(report.summary_json)

    assert summary["equity_start_date"] is None
    assert summary["equity_end_date"] == end.isoformat()
    assert summary["spy_as_of"] == end.isoformat()
    assert summary["spy_return_pct"] is None
    assert summary["alpha_pct"] is None
    assert summary["provisional"] is True
    assert summary["alpha_reason"]
    assert summary["expected_equity_start_date"] == (
        end - timedelta(days=1)
    ).isoformat()
    assert "sin snapshots" in report.body_text
    assert "Reporte provisional" in report.body_text


def test_snapshot_freezes_after_daily_report(client, db_session):
    today = today_local()
    account = get_account(db_session)
    account.cash = 10_000.0
    db_session.commit()
    first = snapshot_equity(db_session)
    generate_report(db_session, "daily", as_of=today)
    account.cash = 11_000.0
    db_session.commit()

    frozen = snapshot_equity(db_session)

    assert first is not None and frozen is not None
    assert frozen.id == first.id
    assert frozen.equity == 10_000.0


def test_reset_removes_snapshots_and_reports(client, db_session):
    yesterday = today_local() - timedelta(days=1)
    add_snapshot(db_session, yesterday, 10_500.0)
    reset_portfolio(db_session, 10_000.0)

    report = generate_report(db_session, "daily")
    summary = json.loads(report.summary_json)

    assert db_session.query(EquitySnapshot).count() == 1
    assert db_session.query(Report).count() == 1
    assert summary["equity_start"] is None
    assert summary["pnl"] is None
    assert summary["equity_end"] == 10_000.0


def test_report_idempotent_same_day(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)

    first = generate_report(db_session, "daily", as_of=end)
    second = generate_report(db_session, "daily", as_of=end)

    assert second.id == first.id
    assert db_session.query(Report).count() == 1
    assert report_to_dict(first)["kind"] == "daily"
    assert report_to_dict(first)["created_at"].endswith("+00:00")
    assert report_to_dict(first)["summary"]["return_pct"] == pytest.approx(0.01)


def test_report_send_fake_notifier(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    notifier = FakeNotifier()

    report = generate_report(
        db_session, "daily", as_of=end, send=True, notifier=notifier
    )

    notifications = (
        db_session.query(Notification)
        .filter(Notification.dedupe_key.like("report:%"))
        .all()
    )
    by_channel = {row.channel: row for row in notifications}
    assert by_channel["inapp"].status == "sent"
    assert by_channel["telegram"].status == "sent"
    assert by_channel["telegram"].title.startswith("Reporte diario")
    assert notifier.sent and report.body_text in notifier.sent[0]
    assert notifier.closed is False


def test_report_send_telegram_failure_keeps_inapp(client, db_session):
    start = date(2025, 1, 1)
    end = date(2025, 1, 2)
    add_snapshot(db_session, start, 10_000.0)
    add_snapshot(db_session, end, 10_100.0)
    notifier = FakeNotifier(error=TelegramError("boom"))

    report = generate_report(
        db_session, "daily", as_of=end, send=True, notifier=notifier
    )

    notifications = (
        db_session.query(Notification)
        .filter(Notification.dedupe_key.like("report:%"))
        .all()
    )
    by_channel = {row.channel: row for row in notifications}
    assert by_channel["inapp"].status == "sent"
    assert by_channel["telegram"].status == "failed"
    assert report.body_text
