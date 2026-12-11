"""Tests for the paper portfolio, sizing and P&L."""

from __future__ import annotations

from datetime import date

import pytest

from app.models.bar import Bar
from app.models.paper import PaperPosition
from app.portfolio.service import (
    analyze_position,
    get_account,
    get_portfolio_settings,
    latest_prices,
    mark_and_close,
    open_position,
    portfolio_snapshot,
    reset_portfolio,
    suggest_size,
)
from app.services.secrets_store import SecretsStore


def add_bar(db, symbol: str, close: float, day: date) -> None:
    db.add(
        Bar(
            symbol=symbol,
            date=day,
            open=close,
            high=close,
            low=close,
            close=close,
            volume=1_000_000,
        )
    )
    db.commit()


def test_portfolio_settings_defaults_and_overrides(db_session):
    defaults = get_portfolio_settings(db_session)
    assert defaults == {
        "initial_cash": 10_000.0,
        "risk_per_trade_pct": 0.01,
        "max_position_pct": 0.25,
        "max_positions": 5,
        "max_daily_loss_pct": 0.05,
    }

    store = SecretsStore(db_session)
    store.set("portfolio.initial_cash", "25000")
    store.set("portfolio.risk_per_trade_pct", "0.02")
    store.set("portfolio.max_position_pct", "0.1")
    store.set("portfolio.max_positions", "3")
    store.set("portfolio.max_daily_loss_pct", "0.03")

    assert get_portfolio_settings(db_session) == {
        "initial_cash": 25_000.0,
        "risk_per_trade_pct": 0.02,
        "max_position_pct": 0.1,
        "max_positions": 3,
        "max_daily_loss_pct": 0.03,
    }


def test_suggest_size_risk_cap():
    qty, risk = suggest_size(
        10_000.0,
        10_000.0,
        100.0,
        90.0,
        risk_pct=0.01,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=0,
    )

    assert qty == pytest.approx(10.0)
    assert risk == pytest.approx(100.0)


def test_suggest_size_cap_position():
    qty, risk = suggest_size(
        10_000.0,
        10_000.0,
        100.0,
        90.0,
        risk_pct=0.5,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=0,
    )

    assert qty == pytest.approx(25.0)
    assert risk == pytest.approx(5_000.0)


def test_suggest_size_cash_and_max_positions():
    assert suggest_size(
        10_000.0,
        0.0,
        100.0,
        90.0,
        risk_pct=0.01,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=0,
    ) == (0.0, 0.0)

    assert suggest_size(
        10_000.0,
        10_000.0,
        100.0,
        90.0,
        risk_pct=0.01,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=5,
    ) == (0.0, 0.0)


def test_suggest_size_cash_constraint():
    qty, _ = suggest_size(
        10_000.0,
        500.0,
        100.0,
        90.0,
        risk_pct=0.01,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=0,
    )

    assert qty == pytest.approx(5.0)


@pytest.mark.parametrize(
    ("entry", "stop"),
    [(0.0, 90.0), (100.0, 0.0), (100.0, 100.0), (100.0, 110.0)],
)
def test_suggest_size_invalid_stop(entry, stop):
    assert suggest_size(
        10_000.0,
        10_000.0,
        entry,
        stop,
        risk_pct=0.01,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=0,
    ) == (0.0, 0.0)


def test_open_position_updates_cash_and_rejects_duplicate(db_session):
    position = open_position(
        db_session,
        symbol="aapl",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=date(2025, 1, 2),
    )

    assert position is not None
    assert position.symbol == "AAPL"
    assert position.quantity == pytest.approx(10.0)
    assert position.status == "open"
    account = get_account(db_session)
    assert account.cash == pytest.approx(9_000.0)

    duplicate = open_position(
        db_session,
        symbol="AAPL",
        entry=101.0,
        stop=91.0,
        target=121.0,
        thesis_id=2,
    )

    assert duplicate is None
    assert db_session.query(PaperPosition).count() == 1
    assert get_account(db_session).cash == pytest.approx(9_000.0)


def test_mark_and_close_stop_and_target(db_session):
    first = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=date(2025, 1, 2),
    )
    second = open_position(
        db_session,
        symbol="MSFT",
        entry=200.0,
        stop=180.0,
        target=240.0,
        thesis_id=2,
        entry_date=date(2025, 1, 2),
    )
    assert first is not None and second is not None
    assert first.quantity == pytest.approx(10.0)
    assert second.quantity == pytest.approx(5.0)

    closed = mark_and_close(
        db_session,
        {"AAPL": 85.0, "MSFT": 250.0},
        dates={"AAPL": date(2025, 1, 3), "MSFT": date(2025, 1, 4)},
    )

    assert len(closed) == 2
    assert first.status == "closed"
    assert first.exit_price == pytest.approx(90.0)
    assert first.realized_pnl == pytest.approx(-100.0)
    assert first.exit_date == date(2025, 1, 3)
    assert second.exit_price == pytest.approx(240.0)
    assert second.realized_pnl == pytest.approx(200.0)
    assert second.exit_date == date(2025, 1, 4)
    assert get_account(db_session).cash == pytest.approx(10_100.0)

    assert mark_and_close(
        db_session, {"AAPL": 85.0, "MSFT": 250.0}
    ) == []
    assert get_account(db_session).cash == pytest.approx(10_100.0)


def test_snapshot_pnl(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=date(2025, 1, 2),
    )

    snapshot = portfolio_snapshot(db_session, {"AAPL": 110.0})

    assert snapshot["simulated"] is True
    assert snapshot["cash"] == pytest.approx(9_000.0)
    assert snapshot["equity"] == pytest.approx(10_100.0)
    assert snapshot["unrealized"] == pytest.approx(100.0)
    assert snapshot["realized"] == pytest.approx(0.0)
    assert snapshot["pnl_total"] == pytest.approx(100.0)
    assert snapshot["return_pct"] == pytest.approx(0.01)
    assert snapshot["positions"][0]["symbol"] == "AAPL"
    assert snapshot["positions"][0]["price"] == pytest.approx(110.0)
    assert snapshot["positions"][0]["market_value"] == pytest.approx(1_100.0)
    assert snapshot["positions"][0]["pnl"] == pytest.approx(100.0)

    mark_and_close(
        db_session, {"AAPL": 120.0}, dates={"AAPL": date(2025, 1, 3)}
    )
    after = portfolio_snapshot(db_session, {"AAPL": 120.0})

    assert after["realized"] == pytest.approx(200.0)
    assert after["equity"] == pytest.approx(10_200.0)
    assert after["pnl_total"] == pytest.approx(200.0)
    assert after["positions"] == []


def test_snapshot_uses_entry_without_price(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    snapshot = portfolio_snapshot(db_session, {})

    assert snapshot["positions"][0]["price"] == pytest.approx(100.0)
    assert snapshot["equity"] == pytest.approx(10_000.0)
    assert snapshot["unrealized"] == pytest.approx(0.0)


def test_reset_portfolio(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    account = reset_portfolio(db_session, 5_000.0)

    assert account.initial_cash == pytest.approx(5_000.0)
    assert account.cash == pytest.approx(5_000.0)
    assert db_session.query(PaperPosition).count() == 0


def test_latest_prices(db_session):
    add_bar(db_session, "AAPL", 100.0, date(2025, 1, 2))
    add_bar(db_session, "AAPL", 105.0, date(2025, 1, 3))
    add_bar(db_session, "MSFT", 200.0, date(2025, 1, 3))

    prices = latest_prices(db_session, ["aapl", "MSFT", "NOPE"])

    assert prices == {"AAPL": 105.0, "MSFT": 200.0}


def test_analyze_position_boundaries():
    assert analyze_position(110.0, 100.0, 90.0, 120.0) == "hold"
    assert analyze_position(90.0, 100.0, 90.0, 120.0) == "stop"
    assert analyze_position(85.0, 100.0, 90.0, 120.0) == "stop"
    assert analyze_position(120.0, 100.0, 90.0, 120.0) == "target"
    assert analyze_position(125.0, 100.0, 90.0, 120.0) == "target"
