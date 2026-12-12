"""Tests for the read-only real portfolio and its per-position opinion."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from app.core.timeutils import today_local
from app.models.bar import Bar
from app.models.paper import PaperAccount, PaperPosition
from app.models.real import RealPosition
from app.portfolio.real import (
    create_real_position,
    delete_real_position,
    import_real_positions_csv,
    real_portfolio_snapshot,
    update_real_position,
)
from app.portfolio.service import portfolio_snapshot
from app.services.secrets_store import SecretsStore

POSITION_KEYS = {
    "id",
    "symbol",
    "quantity",
    "avg_cost",
    "opened_at",
    "notes",
    "current_price",
    "price_as_of",
    "stale",
    "market_value",
    "cost_basis",
    "pnl",
    "pnl_pct",
    "concentration_pct",
    "stop_suggested",
    "warnings",
}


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


def test_real_snapshot_is_read_only_and_weights(db_session):
    create_real_position(db_session, symbol="AAPL", quantity=10, avg_cost=100)
    create_real_position(db_session, symbol="MSFT", quantity=5, avg_cost=200)

    snap = real_portfolio_snapshot(db_session)

    assert snap["read_only"] is True
    assert snap["simulated"] is False
    assert snap["label"] == "solo lectura, no se opera"
    assert snap["total_value"] == pytest.approx(2_000.0)
    assert snap["total_cost"] == pytest.approx(2_000.0)
    assert snap["pnl"] == pytest.approx(0.0)
    assert snap["pnl_pct"] == pytest.approx(0.0)
    assert [row["symbol"] for row in snap["positions"]] == ["AAPL", "MSFT"]
    assert snap["positions"][0]["concentration_pct"] == pytest.approx(0.5)
    assert set(snap["positions"][0]) == POSITION_KEYS


def test_real_position_validation(db_session):
    with pytest.raises(ValueError):
        create_real_position(db_session, symbol="AAPL", quantity=0, avg_cost=100)


@pytest.mark.parametrize(
    "quantity", [0, -1, float("nan"), float("inf"), None, "x", True]
)
def test_create_rejects_invalid_quantity(db_session, quantity):
    with pytest.raises(ValueError):
        create_real_position(
            db_session, symbol="AAPL", quantity=quantity, avg_cost=100
        )
    assert db_session.query(RealPosition).count() == 0


@pytest.mark.parametrize(
    "avg_cost", [0, -5, float("nan"), float("inf"), None, "x", False]
)
def test_create_rejects_invalid_avg_cost(db_session, avg_cost):
    with pytest.raises(ValueError):
        create_real_position(
            db_session, symbol="AAPL", quantity=1, avg_cost=avg_cost
        )
    assert db_session.query(RealPosition).count() == 0


@pytest.mark.parametrize(
    "symbol",
    ["", "   ", "BRK/B", "AAPL$", "TOOLONGSYMBOL12345678", None, 123],
)
def test_create_rejects_invalid_symbol(db_session, symbol):
    with pytest.raises(ValueError):
        create_real_position(db_session, symbol=symbol, quantity=1, avg_cost=10)
    assert db_session.query(RealPosition).count() == 0


def test_symbol_is_normalized(db_session):
    position = create_real_position(
        db_session, symbol="  aapl  ", quantity=1, avg_cost=10
    )
    assert position.symbol == "AAPL"


def test_opened_at_rules(db_session):
    with pytest.raises(ValueError):
        create_real_position(
            db_session,
            symbol="AAPL",
            quantity=1,
            avg_cost=10,
            opened_at=today_local() + timedelta(days=1),
        )
    with pytest.raises(ValueError):
        create_real_position(
            db_session,
            symbol="AAPL",
            quantity=1,
            avg_cost=10,
            opened_at=datetime(2025, 1, 2, 10, 30),
        )

    position = create_real_position(
        db_session,
        symbol="AAPL",
        quantity=1,
        avg_cost=10,
        opened_at=today_local(),
    )
    assert position.opened_at == today_local()


def test_notes_length_limit(db_session):
    with pytest.raises(ValueError):
        create_real_position(
            db_session, symbol="AAPL", quantity=1, avg_cost=10, notes="x" * 501
        )

    position = create_real_position(
        db_session, symbol="AAPL", quantity=1, avg_cost=10, notes="x" * 500
    )
    assert len(position.notes) == 500
    assert position.notes == "x" * 500


def test_duplicate_symbol_raises_value_error(db_session):
    create_real_position(db_session, symbol="aapl", quantity=1, avg_cost=10)

    with pytest.raises(ValueError):
        create_real_position(db_session, symbol="AAPL", quantity=2, avg_cost=20)

    assert db_session.query(RealPosition).count() == 1


def test_update_and_delete_position(db_session):
    created = create_real_position(
        db_session, symbol="AAPL", quantity=1, avg_cost=10
    )

    updated = update_real_position(
        db_session, created.id, quantity=4.5, avg_cost=12.0, notes="core"
    )

    assert updated is not None
    assert updated.quantity == pytest.approx(4.5)
    assert updated.avg_cost == pytest.approx(12.0)
    assert updated.notes == "core"
    assert updated.symbol == "AAPL"
    assert update_real_position(db_session, 9_999, quantity=1) is None

    with pytest.raises(ValueError):
        update_real_position(db_session, created.id, quantity=0)
    with pytest.raises(ValueError):
        update_real_position(db_session, created.id, unknown_field=1)
    with pytest.raises(ValueError):
        update_real_position(db_session, created.id, symbol="BAD SYMBOL")

    assert delete_real_position(db_session, created.id) is True
    assert delete_real_position(db_session, created.id) is False
    assert db_session.query(RealPosition).count() == 0


def test_update_rejects_duplicate_symbol(db_session):
    create_real_position(db_session, symbol="AAPL", quantity=1, avg_cost=10)
    msft = create_real_position(db_session, symbol="MSFT", quantity=1, avg_cost=20)

    with pytest.raises(ValueError):
        update_real_position(db_session, msft.id, symbol="AAPL")

    db_session.expire_all()
    assert db_session.get(RealPosition, msft.id).symbol == "MSFT"


def test_snapshot_without_price_marks_at_cost(db_session):
    SecretsStore(db_session).set("portfolio.max_position_pct", "1")
    create_real_position(db_session, symbol="AAPL", quantity=10, avg_cost=100)

    row = real_portfolio_snapshot(db_session)["positions"][0]

    assert row["current_price"] is None
    assert row["price_as_of"] is None
    assert row["stale"] is True
    assert row["market_value"] == pytest.approx(1_000.0)
    assert row["cost_basis"] == pytest.approx(1_000.0)
    assert row["pnl"] == pytest.approx(0.0)
    assert row["pnl_pct"] == pytest.approx(0.0)
    assert row["stop_suggested"] == pytest.approx(92.0)
    assert row["warnings"] == ["sin precio"]


def test_snapshot_flags_stale_and_stop(db_session):
    SecretsStore(db_session).set("portfolio.max_position_pct", "1")
    today = today_local()
    add_bar(db_session, "AAPL", 90.0, today - timedelta(days=10))
    create_real_position(db_session, symbol="AAPL", quantity=10, avg_cost=100)

    row = real_portfolio_snapshot(db_session)["positions"][0]

    assert row["current_price"] == pytest.approx(90.0)
    assert row["price_as_of"] == (today - timedelta(days=10)).isoformat()
    assert row["stale"] is True
    assert row["market_value"] == pytest.approx(900.0)
    assert row["pnl"] == pytest.approx(-100.0)
    assert row["pnl_pct"] == pytest.approx(-0.1)
    assert row["stop_suggested"] == pytest.approx(92.0)
    assert row["warnings"] == ["precio stale", "precio bajo el stop sugerido"]


def test_snapshot_fresh_price_has_no_stop_warning(db_session):
    SecretsStore(db_session).set("portfolio.max_position_pct", "1")
    add_bar(db_session, "AAPL", 93.0, today_local())
    create_real_position(db_session, symbol="AAPL", quantity=10, avg_cost=100)

    row = real_portfolio_snapshot(db_session)["positions"][0]

    assert row["stale"] is False
    assert row["warnings"] == []


def test_snapshot_concentration_warning_uses_settings(db_session):
    SecretsStore(db_session).set("portfolio.max_position_pct", "0.4")
    create_real_position(db_session, symbol="AAPL", quantity=10, avg_cost=100)
    create_real_position(db_session, symbol="MSFT", quantity=10, avg_cost=100)

    snap = real_portfolio_snapshot(db_session)

    assert snap["positions"][0]["concentration_pct"] == pytest.approx(0.5)
    assert snap["positions"][0]["warnings"] == [
        "sin precio",
        "concentración 50% supera el máximo 40%",
    ]
    assert snap["positions"][1]["warnings"] == [
        "sin precio",
        "concentración 50% supera el máximo 40%",
    ]


def test_real_snapshot_does_not_touch_paper_portfolio(db_session):
    create_real_position(db_session, symbol="AAPL", quantity=2, avg_cost=100)

    real = real_portfolio_snapshot(db_session)

    assert real["simulated"] is False
    assert db_session.query(PaperAccount).count() == 0
    assert db_session.query(PaperPosition).count() == 0
    assert portfolio_snapshot(db_session)["positions"] == []
    assert portfolio_snapshot(db_session)["simulated"] is True
    assert db_session.query(RealPosition).count() == 1


def test_import_csv_partial_rows_and_upsert(db_session):
    body = (
        "symbol,quantity,avg_cost\n"
        "AAPL,2,150\n"
        "BAD,0,10\n"
        "MSFT,5,200\n"
    )

    result = import_real_positions_csv(db_session, body)

    assert result["imported"] == 2
    assert result["updated"] == 0
    assert len(result["errors"]) == 1
    assert result["errors"][0]["line"] == 3
    assert "quantity" in result["errors"][0]["error"]
    assert db_session.query(RealPosition).count() == 2

    second = import_real_positions_csv(
        db_session, "symbol,quantity,avg_cost\nAAPL,3,151\n"
    )

    assert second == {"imported": 0, "updated": 1, "errors": []}
    aapl = db_session.query(RealPosition).filter_by(symbol="AAPL").one()
    assert aapl.quantity == pytest.approx(3.0)
    assert aapl.avg_cost == pytest.approx(151.0)


def test_import_csv_optional_columns_and_bom(db_session):
    body = (
        "\ufeffsymbol,quantity,avg_cost,opened_at,notes\n"
        "AAPL,2,150,2025-01-02,core\n"
    )

    result = import_real_positions_csv(db_session, body)

    assert result == {"imported": 1, "updated": 0, "errors": []}
    row = db_session.query(RealPosition).one()
    assert row.opened_at == date(2025, 1, 2)
    assert row.notes == "core"


def test_import_csv_keeps_notes_when_column_absent(db_session):
    create_real_position(
        db_session, symbol="AAPL", quantity=1, avg_cost=10, notes="manual"
    )

    import_real_positions_csv(db_session, "symbol,quantity,avg_cost\nAAPL,2,11\n")

    db_session.expire_all()
    row = db_session.query(RealPosition).one()
    assert row.notes == "manual"
    assert row.quantity == pytest.approx(2.0)


def test_import_csv_rejects_bad_header(db_session):
    with pytest.raises(ValueError):
        import_real_positions_csv(db_session, "symbol\nAAPL\n")


def test_import_csv_rejects_more_than_200_rows(db_session):
    lines = ["symbol,quantity,avg_cost"]
    lines.extend(f"S{index},1,10" for index in range(201))

    with pytest.raises(ValueError):
        import_real_positions_csv(db_session, "\n".join(lines))

    assert db_session.query(RealPosition).count() == 0
