"""Tests for the paper portfolio, sizing and P&L."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.timeutils import today_local
from app.models.bar import Bar
from app.models.paper import PaperPosition
from app.portfolio.service import (
    analyze_position,
    get_account,
    get_portfolio_settings,
    latest_price_details,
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


def test_open_position_uses_explicit_quantity(db_session):
    position = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        quantity=4.5,
    )

    assert position is not None
    assert position.quantity == pytest.approx(4.5)
    assert get_account(db_session).cash == pytest.approx(9_550.0)


def test_open_position_validates_explicit_quantity(db_session):
    base = {
        "symbol": "AAPL",
        "entry": 100.0,
        "stop": 90.0,
        "target": 120.0,
        "thesis_id": 1,
    }

    for bad in (0.0, -1.0, float("nan"), float("inf")):
        assert open_position(db_session, quantity=bad, **base) is None

    # Default max_position_pct is 0.25 of 10_000 => 2_500; 30 * 100 = 3_000.
    assert open_position(db_session, quantity=30.0, **base) is None

    account = get_account(db_session)
    account.cash = 500.0
    db_session.commit()
    assert open_position(db_session, quantity=10.0, **base) is None


def test_open_position_explicit_quantity_respects_max_positions(
    db_session,
):
    for index, symbol in enumerate(["A", "B", "C", "D", "E"]):
        assert open_position(
            db_session,
            symbol=symbol,
            entry=100.0,
            stop=90.0,
            target=120.0,
            thesis_id=index,
            quantity=1.0,
        ) is not None

    assert open_position(
        db_session,
        symbol="F",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=6,
        quantity=1.0,
    ) is None


def test_open_position_uses_local_today(db_session, monkeypatch):
    monkeypatch.setattr(
        "app.portfolio.service.today_local",
        lambda: date(2030, 1, 2),
    )

    position = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    assert position is not None
    assert position.entry_date == date(2030, 1, 2)


def test_mark_and_close_uses_local_today(db_session, monkeypatch):
    position = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=date(2030, 1, 2),
    )
    assert position is not None
    monkeypatch.setattr(
        "app.portfolio.service.today_local",
        lambda: date(2030, 1, 3),
    )

    mark_and_close(db_session, {"AAPL": 85.0})

    assert position.exit_date == date(2030, 1, 3)


def test_mark_and_close_stop_and_target(db_session):
    today = today_local()
    first = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=today - timedelta(days=2),
    )
    second = open_position(
        db_session,
        symbol="MSFT",
        entry=200.0,
        stop=180.0,
        target=240.0,
        thesis_id=2,
        entry_date=today - timedelta(days=2),
    )
    assert first is not None and second is not None
    assert first.quantity == pytest.approx(10.0)
    assert second.quantity == pytest.approx(5.0)

    closed = mark_and_close(
        db_session,
        {"AAPL": 85.0, "MSFT": 250.0},
        dates={
            "AAPL": today - timedelta(days=1),
            "MSFT": today,
        },
    )

    assert len(closed) == 2
    assert first.status == "closed"
    assert first.exit_price == pytest.approx(85.0)
    assert first.realized_pnl == pytest.approx(-150.0)
    assert first.exit_date == today - timedelta(days=1)
    assert second.exit_price == pytest.approx(250.0)
    assert second.realized_pnl == pytest.approx(250.0)
    assert second.exit_date == today
    assert get_account(db_session).cash == pytest.approx(10_100.0)

    assert mark_and_close(
        db_session, {"AAPL": 85.0, "MSFT": 250.0}
    ) == []
    assert get_account(db_session).cash == pytest.approx(10_100.0)


def test_mark_and_close_uses_bar_date_and_ignores_stale_or_zero(
    db_session,
):
    today = today_local()
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=today - timedelta(days=20),
    )
    add_bar(db_session, "AAPL", 80.0, today - timedelta(days=10))

    assert mark_and_close(db_session, {"AAPL": 80.0}) == []
    assert mark_and_close(db_session, {"AAPL": 0.0}) == []

    add_bar(db_session, "AAPL", 85.0, today - timedelta(days=1))
    closed = mark_and_close(db_session, {"AAPL": 85.0})

    assert len(closed) == 1
    assert closed[0].exit_date == today - timedelta(days=1)
    assert closed[0].exit_price == pytest.approx(85.0)


def test_mark_and_close_ignores_bars_before_entry_or_after_today(
    db_session,
):
    today = today_local()
    position = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=today,
    )
    assert position is not None

    add_bar(db_session, "AAPL", 80.0, today - timedelta(days=1))
    assert mark_and_close(db_session, {"AAPL": 80.0}) == []
    assert position.status == "open"

    add_bar(db_session, "AAPL", 80.0, today + timedelta(days=1))
    assert mark_and_close(db_session, {"AAPL": 80.0}) == []
    assert position.status == "open"

    add_bar(db_session, "AAPL", 85.0, today)
    closed = mark_and_close(
        db_session, {"AAPL": 85.0}, dates={"AAPL": today}
    )

    assert len(closed) == 1
    assert closed[0].exit_date == today


def test_snapshot_pnl(db_session):
    today = today_local()
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=today - timedelta(days=2),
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
        db_session,
        {"AAPL": 120.0},
        dates={"AAPL": today_local() - timedelta(days=1)},
    )
    after = portfolio_snapshot(db_session, {"AAPL": 120.0})

    assert after["realized"] == pytest.approx(200.0)
    assert after["equity"] == pytest.approx(10_200.0)
    assert after["pnl_total"] == pytest.approx(200.0)
    assert after["positions"] == []


def test_snapshot_without_price_marks_at_cost(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    snapshot = portfolio_snapshot(db_session, {})

    row = snapshot["positions"][0]
    assert row["price"] is None
    assert row["price_available"] is False
    assert row["price_as_of"] is None
    assert row["stale"] is True
    assert row["market_value"] == pytest.approx(1_000.0)
    assert row["pnl"] == pytest.approx(0.0)
    assert snapshot["equity"] == pytest.approx(10_000.0)
    assert snapshot["unrealized"] == pytest.approx(0.0)


def test_latest_price_details_flags_stale_and_missing(db_session):
    today = today_local()
    add_bar(db_session, "AAPL", 100.0, today - timedelta(days=10))
    add_bar(db_session, "MSFT", 200.0, today)

    details = latest_price_details(
        db_session, ["AAPL", "MSFT", "NOPE"]
    )

    assert details["AAPL"]["price"] == 100.0
    assert details["AAPL"]["date"] == today - timedelta(days=10)
    assert details["AAPL"]["stale"] is True
    assert details["MSFT"]["stale"] is False
    assert "NOPE" not in details


def test_snapshot_bar_before_entry_is_unavailable(db_session):
    today = today_local()
    add_bar(db_session, "AAPL", 110.0, today - timedelta(days=2))
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=today - timedelta(days=1),
    )

    snapshot = portfolio_snapshot(db_session)

    row = snapshot["positions"][0]
    assert row["price_available"] is False
    assert row["price"] is None
    assert row["market_value"] == pytest.approx(1_000.0)


def test_snapshot_old_bar_is_available_but_stale(db_session):
    today = today_local()
    add_bar(db_session, "AAPL", 110.0, today - timedelta(days=10))
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=today - timedelta(days=20),
    )

    snapshot = portfolio_snapshot(db_session)

    row = snapshot["positions"][0]
    assert row["price_available"] is True
    assert row["price"] == 110.0
    assert row["price_as_of"] == (today - timedelta(days=10)).isoformat()
    assert row["stale"] is True
    assert row["market_value"] == pytest.approx(1_100.0)


def test_suggest_size_floors_fractional_quantity():
    qty, _ = suggest_size(
        10_000.0,
        10_000.0,
        750.0,
        650.0,
        risk_pct=0.05,
        max_position_pct=0.25,
        max_positions=5,
        open_positions=0,
    )

    assert qty == pytest.approx(3.3333)


def test_mark_and_close_holds_and_ignores_missing_price(db_session):
    position = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    assert mark_and_close(db_session, {"AAPL": 110.0}) == []
    assert mark_and_close(db_session, {"OTHER": 80.0}) == []
    assert position is not None
    assert position.status == "open"


def test_mark_and_close_ignores_non_finite_prices(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    assert mark_and_close(db_session, {"AAPL": float("nan")}) == []
    snapshot = portfolio_snapshot(db_session, {"AAPL": float("inf")})

    row = snapshot["positions"][0]
    assert row["price"] is None
    assert row["price_available"] is False
    assert snapshot["equity"] == pytest.approx(10_000.0)


def test_open_position_max_positions_and_cash_exhaustion(db_session):
    for index, symbol in enumerate(["A", "B", "C", "D", "E"]):
        assert open_position(
            db_session,
            symbol=symbol,
            entry=100.0,
            stop=90.0,
            target=120.0,
            thesis_id=index,
        ) is not None

    assert open_position(
        db_session,
        symbol="F",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=6,
    ) is None

    reset_portfolio(db_session, 1_000.0)
    account = get_account(db_session)
    account.cash = 0.001
    db_session.commit()

    assert open_position(
        db_session,
        symbol="G",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=7,
    ) is None


def test_open_position_rejects_invalid_target(db_session):
    assert open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=100.0,
        thesis_id=1,
    ) is None
    assert open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=float("nan"),
        thesis_id=1,
    ) is None
    assert db_session.query(PaperPosition).count() == 0


def test_get_account_uses_configured_initial_cash(db_session):
    SecretsStore(db_session).set("portfolio.initial_cash", "12345")

    account = get_account(db_session)

    assert account.initial_cash == pytest.approx(12_345.0)
    assert account.cash == pytest.approx(12_345.0)


def test_reset_rejects_invalid_initial_cash(db_session):
    with pytest.raises(ValueError):
        reset_portfolio(db_session, 0.0)
    with pytest.raises(ValueError):
        reset_portfolio(db_session, float("nan"))


def test_reset_deletes_closed_positions_and_keeps_other_tables(db_session):
    open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )
    mark_and_close(
        db_session,
        {"AAPL": 120.0},
        dates={"AAPL": today_local() - timedelta(days=1)},
    )
    add_bar(db_session, "AAPL", 120.0, date(2025, 1, 3))

    reset_portfolio(db_session, 5_000.0)

    assert db_session.query(PaperPosition).count() == 0
    assert db_session.query(Bar).count() == 1


def test_open_position_partial_unique_index(db_session):
    def make(status: str) -> PaperPosition:
        return PaperPosition(
            symbol="AAPL",
            quantity=1.0,
            entry_price=100.0,
            entry_date=date(2025, 1, 2),
            stop=90.0,
            target=120.0,
            thesis_id=1,
            status=status,
        )

    db_session.add(make("open"))
    db_session.commit()
    db_session.add(make("closed"))
    db_session.commit()

    db_session.add(make("open"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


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
