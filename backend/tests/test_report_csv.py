"""Tests for report CSV exports and the report CLI."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

import app.core.db as core_db
from app.core.timeutils import today_local
from app.models.paper import PaperPosition
from app.models.report import Report
from app.models.signal import Signal
from app.reports import cli
from app.reports.csv_export import export_signals_csv, export_trades_csv
from app.reports.engine import generate_report

TRADE_HEADER = [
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
]
SIGNAL_HEADER = [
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
]


def add_closed(
    db,
    symbol: str,
    exit_date: date,
    realized: float = 10.0,
) -> None:
    db.add(
        PaperPosition(
            symbol=symbol,
            quantity=2.0,
            entry_price=100.0,
            entry_date=exit_date - timedelta(days=1),
            stop=90.0,
            target=120.0,
            thesis_id=3,
            signal_id=None,
            status="closed",
            exit_price=105.0,
            exit_date=exit_date,
            realized_pnl=realized,
        )
    )
    db.commit()


def test_trades_csv_headers_and_rows(db_session):
    add_closed(db_session, "AAPL", date(2025, 1, 1), 10.0)
    add_closed(db_session, "MSFT", date(2025, 1, 5), 20.0)
    add_closed(db_session, "OUT", date(2025, 1, 10), 30.0)

    text = export_trades_csv(
        db_session, start=date(2025, 1, 1), end=date(2025, 1, 5)
    )
    rows = list(csv.reader(io.StringIO(text)))

    assert rows[0] == TRADE_HEADER
    assert len(rows) == 3
    assert rows[1][0] == "AAPL"
    assert rows[2][0] == "MSFT"
    assert rows[1][1] == "2.0"
    assert rows[1][2] == "2024-12-31"
    assert rows[1][3] == "100.0"
    assert rows[1][6] == "2025-01-01"
    assert rows[1][7] == "105.0"
    assert rows[1][8] == "10.0"
    assert rows[1][9] == "3"
    assert rows[1][10] == ""
    assert rows[1][11] == "closed"
    assert "2025-01-01" in text
    assert "2025-01-05" in text
    assert "OUT" not in text
    assert "$" not in text
    assert "\r" not in text


def test_signals_csv(db_session):
    db_session.add(
        Signal(
            thesis_id=4,
            symbol="AAPL",
            action="buy",
            entry=100.0,
            stop=90.0,
            target=120.0,
            confidence=0.7,
            size_qty=2.5,
            risk_dollars=25.0,
            dedupe_key="AAPL:buy:2025-01-03",
            status="created",
            created_at=datetime(2025, 1, 3, 12, 0),
        )
    )
    db_session.commit()

    text = export_signals_csv(db_session)
    rows = list(csv.reader(io.StringIO(text)))

    assert rows[0] == SIGNAL_HEADER
    assert len(rows) == 2
    assert rows[1][1] == "4"
    assert rows[1][2] == "AAPL"
    assert rows[1][8] == "2.5"
    assert rows[1][9] == "25.0"
    assert rows[1][11].startswith("2025-01-03T12:00:00")
    assert rows[1][11].endswith("+00:00")
    assert "$" not in text


def test_signals_csv_local_day_matches_report_count(db_session):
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
            dedupe_key="AAPL:buy:local",
            status="created",
            created_at=datetime(2025, 1, 3, 1, 0),
        )
    )
    db_session.commit()

    local_day = export_signals_csv(
        db_session, start=date(2025, 1, 2), end=date(2025, 1, 2)
    )
    next_day = export_signals_csv(
        db_session, start=date(2025, 1, 3), end=date(2025, 1, 3)
    )
    report = generate_report(db_session, "daily", as_of=date(2025, 1, 2))
    summary = json.loads(report.summary_json)

    assert len(list(csv.reader(io.StringIO(local_day)))) == 2
    assert len(list(csv.reader(io.StringIO(next_day)))) == 1
    assert summary["signals"] == 1


def test_csv_empty(db_session):
    trades = export_trades_csv(db_session)
    signals = export_signals_csv(db_session)

    assert trades == ",".join(TRADE_HEADER) + "\n"
    assert signals == ",".join(SIGNAL_HEADER) + "\n"


def test_cli_invalid_kind():
    with pytest.raises(SystemExit) as exc:
        cli.main(["report", "--kind", "bad"])

    assert exc.value.code == 2


class _NoCloseSession:
    def __init__(self, session):
        self._session = session

    def __getattr__(self, name):
        return getattr(self._session, name)

    def close(self):
        pass


def test_cli_generates_report(db_session, monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "SessionLocal", lambda: _NoCloseSession(db_session)
    )

    code = cli.main(["report", "--kind", "daily"])

    assert code == 0
    assert db_session.query(Report).count() == 1
    assert "Reporte daily" in capsys.readouterr().out


def test_cli_initializes_missing_schema(tmp_path, monkeypatch):
    db_path = tmp_path / "cli.db"
    temp_engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    session_factory = sessionmaker(bind=temp_engine)
    monkeypatch.setattr(core_db, "engine", temp_engine)
    monkeypatch.setattr(cli, "SessionLocal", session_factory)

    code = cli.main(["report", "--kind", "daily"])

    assert code == 0
    assert inspect(temp_engine).has_table("reports")
    with session_factory() as session:
        assert session.query(Report).count() == 1


def test_cli_rejects_future_as_of(monkeypatch, capsys):
    future = today_local() + timedelta(days=3)
    monkeypatch.setattr(
        cli,
        "init_db",
        lambda: (_ for _ in ()).throw(AssertionError("must not init")),
    )

    code = cli.main(
        ["report", "--kind", "daily", "--as-of", future.isoformat()]
    )

    assert code == 1
    assert "futura" in capsys.readouterr().err

