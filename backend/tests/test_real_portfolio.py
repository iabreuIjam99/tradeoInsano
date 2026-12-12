"""Tests for the read-only real portfolio and its per-position opinion."""

from __future__ import annotations

import re
import sys
from datetime import date, datetime, timedelta

import pytest

from app.core.timeutils import today_local
from app.models.audit import AuditEvent
from app.models.bar import Bar
from app.models.paper import PaperAccount, PaperPosition
from app.models.real import RealPosition
from app.portfolio.real import (
    DuplicateSymbolError,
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


def test_duplicate_symbol_error_is_cause_specific(db_session):
    create_real_position(db_session, symbol="AAPL", quantity=1, avg_cost=10)
    msft = create_real_position(db_session, symbol="MSFT", quantity=1, avg_cost=20)

    with pytest.raises(DuplicateSymbolError):
        create_real_position(db_session, symbol="aapl", quantity=1, avg_cost=10)
    with pytest.raises(DuplicateSymbolError):
        update_real_position(db_session, msft.id, symbol="aapl")

    with pytest.raises(ValueError) as invalid_create:
        create_real_position(db_session, symbol="AAPL", quantity=0, avg_cost=10)
    assert not isinstance(invalid_create.value, DuplicateSymbolError)

    with pytest.raises(ValueError) as invalid_update:
        update_real_position(db_session, msft.id, quantity=0)
    assert not isinstance(invalid_update.value, DuplicateSymbolError)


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


# --- API: authenticated read-only CRUD and CSV import ---------------------


def _auth(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


_REAL_ROUTES = (
    ("get", "/api/real-portfolio", {}),
    (
        "post",
        "/api/real-portfolio",
        {"json": {"symbol": "AAPL", "quantity": 1, "avg_cost": 10}},
    ),
    ("put", "/api/real-portfolio/1", {"json": {"quantity": 2}}),
    ("delete", "/api/real-portfolio/1", {}),
    (
        "post",
        "/api/real-portfolio/import",
        {"json": {"csv": "symbol,quantity,avg_cost\nAAPL,1,10\n"}},
    ),
)


@pytest.mark.parametrize(("method", "path", "kwargs"), _REAL_ROUTES)
def test_real_routes_require_auth(client, method, path, kwargs):
    response = getattr(client, method)(path, **kwargs)

    assert response.status_code == 401


def test_real_crud_round_trip(client):
    auth = _auth(client)

    created = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={
            "symbol": "  aapl  ",
            "quantity": 2,
            "avg_cost": 150.5,
            "opened_at": "2025-01-02",
            "notes": "manual",
        },
    )

    assert created.status_code == 201
    row = created.json()
    assert row["symbol"] == "AAPL"
    assert row["opened_at"] == "2025-01-02"
    position_id = row["id"]

    listing = client.get("/api/real-portfolio", headers=auth)

    assert listing.status_code == 200
    snapshot = listing.json()
    assert snapshot["read_only"] is True
    assert snapshot["simulated"] is False
    assert [item["symbol"] for item in snapshot["positions"]] == ["AAPL"]
    assert snapshot["positions"][0]["id"] == position_id

    updated = client.put(
        f"/api/real-portfolio/{position_id}",
        headers=auth,
        json={"quantity": 3.5},
    )

    assert updated.status_code == 200
    assert updated.json()["quantity"] == pytest.approx(3.5)
    assert updated.json()["avg_cost"] == pytest.approx(150.5)
    assert updated.json()["notes"] == "manual"

    deleted = client.delete(f"/api/real-portfolio/{position_id}", headers=auth)

    assert deleted.status_code == 204
    assert client.get("/api/real-portfolio", headers=auth).json()["positions"] == []
    assert (
        client.delete(f"/api/real-portfolio/{position_id}", headers=auth).status_code
        == 404
    )


def test_real_create_rejects_duplicate_and_invalid(client):
    auth = _auth(client)
    body = {"symbol": "AAPL", "quantity": 1, "avg_cost": 10}

    assert (
        client.post("/api/real-portfolio", headers=auth, json=body).status_code
        == 201
    )
    assert (
        client.post("/api/real-portfolio", headers=auth, json=body).status_code
        == 409
    )

    for bad in (
        {"symbol": "BRK/B", "quantity": 1, "avg_cost": 10},
        {"symbol": "MSFT", "quantity": 0, "avg_cost": 10},
        {"symbol": "MSFT", "quantity": 1, "avg_cost": -1},
        {"symbol": "MSFT", "quantity": "nan", "avg_cost": 10},
        {"symbol": "MSFT", "quantity": "inf", "avg_cost": 10},
        {"symbol": "MSFT", "quantity": True, "avg_cost": 10},
        {"symbol": "MSFT", "quantity": 1, "avg_cost": 10, "notes": "x" * 501},
        {"symbol": "MSFT", "quantity": 1, "avg_cost": 10, "extra": 1},
        {
            "symbol": "MSFT",
            "quantity": 1,
            "avg_cost": 10,
            "opened_at": (today_local() + timedelta(days=1)).isoformat(),
        },
    ):
        response = client.post("/api/real-portfolio", headers=auth, json=bad)
        assert response.status_code == 422, bad

    assert len(client.get("/api/real-portfolio", headers=auth).json()["positions"]) == 1


def test_real_update_partial_and_errors(client):
    auth = _auth(client)
    first = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={"symbol": "AAPL", "quantity": 1, "avg_cost": 10, "notes": "core"},
    ).json()
    second = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={"symbol": "MSFT", "quantity": 1, "avg_cost": 20},
    ).json()

    path = f"/api/real-portfolio/{first['id']}"
    assert client.put(path, headers=auth, json={}).status_code == 422
    assert client.put(path, headers=auth, json={"unknown": 1}).status_code == 422
    assert client.put(path, headers=auth, json={"quantity": 0}).status_code == 422
    assert client.put(path, headers=auth, json={"symbol": "AAPL!"}).status_code == 422
    assert (
        client.put(
            path,
            headers=auth,
            json={
                "opened_at": (today_local() + timedelta(days=1)).isoformat()
            },
        ).status_code
        == 422
    )
    assert (
        client.put(path, headers=auth, json={"symbol": "MSFT"}).status_code == 409
    )
    assert (
        client.put("/api/real-portfolio/99999", headers=auth, json={"quantity": 2})
        .status_code
        == 404
    )

    normalized = client.put(path, headers=auth, json={"symbol": "aapl"})
    assert normalized.status_code == 200
    assert normalized.json()["symbol"] == "AAPL"
    assert second["id"] != first["id"]


def test_real_conflict_only_for_duplicate_symbols(client):
    auth = _auth(client)
    aapl = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={"symbol": "AAPL", "quantity": 1, "avg_cost": 10},
    ).json()
    msft = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={"symbol": "MSFT", "quantity": 1, "avg_cost": 20},
    ).json()
    tomorrow = (today_local() + timedelta(days=1)).isoformat()

    # Validation errors must never masquerade as conflicts, even when the
    # symbol already exists or is the row's own symbol.
    invalid_create = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={
            "symbol": "AAPL",
            "quantity": 1,
            "avg_cost": 10,
            "opened_at": tomorrow,
        },
    )
    assert invalid_create.status_code == 422
    assert "futuro" in invalid_create.json()["detail"]

    own_symbol = client.put(
        f"/api/real-portfolio/{aapl['id']}",
        headers=auth,
        json={"symbol": "AAPL", "opened_at": tomorrow},
    )
    assert own_symbol.status_code == 422
    assert "futuro" in own_symbol.json()["detail"]

    # A symbol owned by another row is a real conflict.
    other_symbol = client.put(
        f"/api/real-portfolio/{msft['id']}",
        headers=auth,
        json={"symbol": "aapl"},
    )
    assert other_symbol.status_code == 409
    assert "AAPL" in other_symbol.json()["detail"]

    # Invalid quantities, nulls and notes are 422, never 409.
    for payload in (
        {"quantity": 0},
        {"quantity": None},
        {"symbol": None},
        {"notes": "x" * 501},
    ):
        response = client.put(
            f"/api/real-portfolio/{msft['id']}", headers=auth, json=payload
        )
        assert response.status_code == 422, payload

    positions = {
        item["symbol"]: item
        for item in client.get("/api/real-portfolio", headers=auth).json()[
            "positions"
        ]
    }
    assert set(positions) == {"AAPL", "MSFT"}
    assert positions["AAPL"]["id"] == aapl["id"]
    assert positions["MSFT"]["id"] == msft["id"]


def test_real_import_csv_partial(client):
    auth = _auth(client)
    body = (
        "symbol,quantity,avg_cost\n"
        "AAPL,2,150\n"
        "BAD,0,10\n"
        "MSFT,5,200\n"
    )

    first = client.post(
        "/api/real-portfolio/import", headers=auth, json={"csv": body}
    )

    assert first.status_code == 200
    payload = first.json()
    assert payload["imported"] == 2
    assert payload["updated"] == 0
    assert len(payload["errors"]) == 1
    assert payload["errors"][0]["line"] == 3

    second = client.post(
        "/api/real-portfolio/import",
        headers=auth,
        json={"csv": "symbol,quantity,avg_cost\nAAPL,3,151\n"},
    )

    assert second.status_code == 200
    assert second.json() == {"imported": 0, "updated": 1, "errors": []}
    positions = client.get("/api/real-portfolio", headers=auth).json()["positions"]
    assert [item["symbol"] for item in positions] == ["AAPL", "MSFT"]
    assert positions[0]["quantity"] == pytest.approx(3.0)


def test_real_import_csv_rejects_bad_payload(client):
    auth = _auth(client)

    assert (
        client.post(
            "/api/real-portfolio/import",
            headers=auth,
            json={"csv": "symbol\nAAPL\n"},
        ).status_code
        == 422
    )

    too_many = "\n".join(
        ["symbol,quantity,avg_cost"]
        + [f"S{index},1,10" for index in range(201)]
    )
    too_many_response = client.post(
        "/api/real-portfolio/import", headers=auth, json={"csv": too_many}
    )

    assert too_many_response.status_code == 422
    assert "200" in too_many_response.json()["detail"]
    assert client.post(
        "/api/real-portfolio/import", headers=auth, json={}
    ).status_code == 422
    assert client.get("/api/real-portfolio", headers=auth).json()["positions"] == []


def test_real_snapshot_does_not_create_paper_account(client, db):
    auth = _auth(client)
    client.post(
        "/api/real-portfolio",
        headers=auth,
        json={"symbol": "AAPL", "quantity": 2, "avg_cost": 100},
    )

    client.get("/api/real-portfolio", headers=auth)
    client.post(
        "/api/real-portfolio/import",
        headers=auth,
        json={"csv": "symbol,quantity,avg_cost\nMSFT,1,20\n"},
    )

    assert db.query(PaperAccount).count() == 0
    assert db.query(PaperPosition).count() == 0


def test_real_audit_detail_has_no_notes(client, db):
    auth = _auth(client)
    secret_note = "nota-privada-de-cartera"
    created = client.post(
        "/api/real-portfolio",
        headers=auth,
        json={
            "symbol": "AAPL",
            "quantity": 1,
            "avg_cost": 10,
            "notes": secret_note,
        },
    ).json()
    client.put(
        f"/api/real-portfolio/{created['id']}",
        headers=auth,
        json={"notes": f"{secret_note}-2"},
    )
    client.post(
        "/api/real-portfolio/import",
        headers=auth,
        json={"csv": "symbol,quantity,avg_cost\nMSFT,1,20\n"},
    )
    client.delete(f"/api/real-portfolio/{created['id']}", headers=auth)

    actions = {
        row.action: row.detail_json
        for row in db.query(AuditEvent)
        .filter(AuditEvent.action.like("real_portfolio.%"))
        .all()
    }

    assert set(actions) == {
        "real_portfolio.created",
        "real_portfolio.updated",
        "real_portfolio.deleted",
        "real_portfolio.imported",
    }
    assert "AAPL" in actions["real_portfolio.created"]
    assert "AAPL" in actions["real_portfolio.deleted"]
    assert '"imported": 1' in actions["real_portfolio.imported"]
    assert all(secret_note not in detail for detail in actions.values())


def test_real_router_has_no_trading_routes(client):
    """Route safety via the public OpenAPI schema (no FastAPI internals).

    Every real-portfolio path must expose only read/create/update/delete
    operations; nothing can submit an order or reach a broker.
    """
    paths = client.app.openapi()["paths"]
    real_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith("/api/real-portfolio")
    }

    assert set(real_paths) == {
        "/api/real-portfolio",
        "/api/real-portfolio/import",
        "/api/real-portfolio/{position_id}",
    }
    for path, operations in real_paths.items():
        assert set(operations) <= {"get", "post", "put", "delete"}, (
            path,
            operations,
        )
    assert set(real_paths["/api/real-portfolio"]) == {"get", "post"}
    assert set(real_paths["/api/real-portfolio/import"]) == {"post"}
    assert set(real_paths["/api/real-portfolio/{position_id}"]) == {
        "put",
        "delete",
    }


_EXPORT_PATHS = frozenset({"/api/export/signals.csv", "/api/export/trades.csv"})
_FORBIDDEN_ROUTE_RE = re.compile(
    r"(?<![a-z0-9])(?:order|trade|execute|broker)s?(?![a-z0-9])"
)


def test_forbidden_route_pattern_avoids_substring_false_positives():
    for path in ("/api/reorder", "/api/border", "/api/recorder"):
        assert _FORBIDDEN_ROUTE_RE.search(path) is None, path
    for path in (
        "/api/order",
        "/api/orders",
        "/api/trade",
        "/api/execute",
        "/api/brokers",
    ):
        assert _FORBIDDEN_ROUTE_RE.search(path) is not None, path


def test_openapi_has_no_order_trade_execute_or_broker_route(client):
    """No app route can trade, execute, place an order or reach a broker.

    ``/api/export/*`` are pre-existing read-only GET CSV exports of paper
    activity, not order routes. They are allowlisted explicitly and pinned to
    GET so the exception cannot hide a write endpoint; every other path must
    not contain an order/trade/execute/broker word (word-boundary-ish, so
    ``reorder``/``border`` do not trip the check).
    """
    paths = client.app.openapi()["paths"]

    for path, operations in paths.items():
        if path in _EXPORT_PATHS:
            assert set(operations) <= {"get"}, (path, operations)
            continue
        assert _FORBIDDEN_ROUTE_RE.search(path.lower()) is None, path

    exported = {path for path in paths if path.startswith("/api/export/")}
    assert exported == _EXPORT_PATHS


def test_app_imports_no_broker_or_order_module():
    offenders = [
        name
        for name in sys.modules
        if (name == "app" or name.startswith("app."))
        and ("broker" in name or "order" in name)
    ]

    assert offenders == []
