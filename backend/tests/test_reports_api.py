"""Tests for the reports API and scheduler report integration."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.core.timeutils import today_local
from app.models.audit import AuditEvent
from app.models.bar import Bar
from app.models.equity_snapshot import EquitySnapshot
from app.models.paper import PaperPosition
from app.models.report import Report
from app.models.signal import Signal
from app.services import scheduler
from app.services.scheduler import run_daily_cycle


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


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


def add_closed(db, day: date) -> None:
    db.add(
        PaperPosition(
            symbol="AAPL",
            quantity=2.0,
            entry_price=100.0,
            entry_date=day - timedelta(days=1),
            stop=90.0,
            target=120.0,
            thesis_id=1,
            status="closed",
            exit_price=105.0,
            exit_date=day,
            realized_pnl=10.0,
        )
    )
    db.commit()


def add_signal(db, day: date) -> None:
    db.add(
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
            dedupe_key=f"AAPL:buy:{day.isoformat()}",
            status="created",
            created_at=datetime.combine(day, datetime.min.time()),
        )
    )
    db.commit()


def test_reports_require_auth(client):
    assert client.get("/api/reports").status_code == 401
    assert client.get("/api/reports/1").status_code == 401
    assert client.get("/api/reports/1/csv").status_code == 401
    assert client.post("/api/reports/daily").status_code == 401
    assert client.get("/api/export/trades.csv").status_code == 401
    assert client.get("/api/export/signals.csv").status_code == 401


def test_generate_list_detail_and_csv(client, db):
    headers = auth_headers(client)
    day = today_local()
    add_bar(db, "SPY", day - timedelta(days=1), 100.0)
    add_bar(db, "SPY", day, 101.0)
    db.add(
        EquitySnapshot(
            date=day - timedelta(days=1),
            cash=10_000.0,
            equity=10_000.0,
            pnl_total=0.0,
        )
    )
    db.commit()
    add_closed(db, day)
    add_signal(db, day)

    created = client.post(
        "/api/reports/daily", headers=headers, json={"send": False}
    )

    assert created.status_code == 200
    body = created.json()
    assert body["kind"] == "daily"
    assert body["created"] is True
    assert body["body"]
    assert body["summary"]["spy_return_pct"] == pytest.approx(0.01)
    report_id = body["id"]
    assert db.get(Report, report_id) is not None

    again = client.post(
        "/api/reports/daily", headers=headers, json={"send": True}
    )
    assert again.status_code == 200
    assert again.json()["id"] == report_id
    assert again.json()["created"] is False

    listing = client.get("/api/reports?limit=20", headers=headers)
    assert listing.status_code == 200
    items = listing.json()["reports"]
    assert any(item["id"] == report_id for item in items)
    item = next(item for item in items if item["id"] == report_id)
    assert "body" not in item
    assert item["summary"]["kind"] == "daily"

    detail = client.get(
        f"/api/reports/{report_id}", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["body"] == body["body"]

    csv_response = client.get(
        f"/api/reports/{report_id}/csv", headers=headers
    )
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv_response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(csv_response.text)))
    assert rows[0][0] == "symbol"
    assert rows[1][0] == "AAPL"

    audit = client.get("/api/audit", headers=headers).json()
    assert any(item["action"] == "report.generated" for item in audit)


def test_invalid_kind_and_missing_report(client, db):
    headers = auth_headers(client)

    invalid = client.post(
        "/api/reports/monthly", headers=headers, json={"send": False}
    )
    assert invalid.status_code == 422
    assert (
        client.get("/api/reports/999", headers=headers).status_code
        == 404
    )
    assert (
        client.get("/api/reports/999/csv", headers=headers).status_code
        == 404
    )


def test_export_csv_endpoints_with_ranges(client, db):
    headers = auth_headers(client)
    day = date(2025, 1, 3)
    add_closed(db, day)
    add_signal(db, day)

    trades = client.get(
        "/api/export/trades.csv",
        headers=headers,
        params={"start": "2025-01-01", "end": "2025-01-05"},
    )
    signals = client.get(
        "/api/export/signals.csv",
        headers=headers,
        params={"start": "2025-01-01", "end": "2025-01-05"},
    )

    assert trades.status_code == 200
    assert trades.headers["content-type"].startswith("text/csv")
    assert "attachment" in trades.headers["content-disposition"]
    trade_rows = list(csv.reader(io.StringIO(trades.text)))
    assert trade_rows[0][0] == "symbol"
    assert trade_rows[1][0] == "AAPL"

    assert signals.status_code == 200
    signal_rows = list(csv.reader(io.StringIO(signals.text)))
    assert signal_rows[0][0] == "id"
    assert signal_rows[1][2] == "AAPL"


def _fake_report(kind: str, end: date, report_id: int = 1):
    return SimpleNamespace(
        kind=kind, period_end=end, id=report_id
    )


def test_scheduler_generates_daily_and_friday_weekly(
    client, db_session, monkeypatch
):
    calls: list[str] = []
    friday = date(2025, 1, 3)
    monkeypatch.setattr(scheduler, "today_local", lambda: friday)
    monkeypatch.setattr(
        scheduler, "snapshot_equity", lambda db: None
    )
    monkeypatch.setattr(
        scheduler, "sync_watchlist", lambda db: []
    )

    def fake_generate(db, kind, *, send=False, notifier=None):
        calls.append(kind)
        return _fake_report(kind, friday, len(calls))

    monkeypatch.setattr(scheduler, "generate_report", fake_generate)

    summary = run_daily_cycle(db_session, llm=object())

    assert summary["status"] == "completed"
    assert calls == ["daily", "weekly"]


def test_scheduler_weekly_only_on_friday(
    client, db_session, monkeypatch
):
    calls: list[str] = []
    thursday = date(2025, 1, 2)
    monkeypatch.setattr(scheduler, "today_local", lambda: thursday)
    monkeypatch.setattr(
        scheduler, "snapshot_equity", lambda db: None
    )
    monkeypatch.setattr(
        scheduler, "sync_watchlist", lambda db: []
    )
    monkeypatch.setattr(
        scheduler,
        "generate_report",
        lambda db, kind, *, send=False, notifier=None: (
            calls.append(kind)
            or _fake_report(kind, thursday, len(calls))
        ),
    )

    run_daily_cycle(db_session, llm=object())

    assert calls == ["daily"]


def test_scheduler_only_sends_created_reports(
    client, db_session, monkeypatch
):
    sent: list[str] = []
    friday = date(2025, 1, 3)
    monkeypatch.setattr(scheduler, "today_local", lambda: friday)
    monkeypatch.setattr(
        scheduler, "snapshot_equity", lambda db: None
    )
    monkeypatch.setattr(
        scheduler, "sync_watchlist", lambda db: []
    )

    def fake_generate(db, kind, *, send=False, notifier=None):
        report = _fake_report(kind, friday, 1)
        report._was_created = kind == "weekly"
        return report

    monkeypatch.setattr(scheduler, "generate_report", fake_generate)
    monkeypatch.setattr(
        scheduler,
        "dispatch_report",
        lambda db, report, notifier: sent.append(report.kind),
    )

    run_daily_cycle(db_session, llm=object())

    assert sent == ["weekly"]


def test_scheduler_report_error_does_not_abort(
    client, db_session, monkeypatch
):
    calls: list[str] = []
    friday = date(2025, 1, 3)
    monkeypatch.setattr(scheduler, "today_local", lambda: friday)
    monkeypatch.setattr(
        scheduler, "snapshot_equity", lambda db: None
    )
    monkeypatch.setattr(
        scheduler, "sync_watchlist", lambda db: []
    )

    def flaky(db, kind, *, send=False, notifier=None):
        calls.append(kind)
        if kind == "daily":
            raise RuntimeError("report failed")
        return _fake_report(kind, friday, len(calls))

    monkeypatch.setattr(scheduler, "generate_report", flaky)

    summary = run_daily_cycle(db_session, llm=object())

    assert summary["status"] == "completed"
    assert calls == ["daily", "weekly"]
    events = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "report.generated")
        .all()
    )
    assert len(events) == 1
    detail = json.loads(events[0].detail_json)
    assert detail["kind"] == "weekly"
