"""Tests for the mission singleton: sizing overlay, universe and validation.

The mission (G6) is the product-level source of the paper account limits. It
must overlay ``portfolio.*`` settings when present, fall back to them when the
mission is absent or corrupt, and restrict the daily cycle to its universe.
"""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from app.mission.service import (
    TOLERANCE_DEFAULTS,
    get_mission,
    mission_settings,
    mission_universe,
    upsert_mission,
)
from app.models.mission import Mission
from app.models.paper import PaperAccount
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.portfolio.service import get_account, get_portfolio_settings
from app.services.scheduler import _analysis_symbols
from app.services.secrets_store import SecretsStore

DEFAULT_SETTINGS = {
    "initial_cash": 10_000.0,
    "risk_per_trade_pct": 0.01,
    "max_position_pct": 0.25,
    "max_positions": 5,
    "max_daily_loss_pct": 0.05,
}


def seed_watchlist(db, *symbols: str) -> None:
    for symbol in symbols:
        db.add(WatchlistItem(symbol=symbol))
    db.commit()


def add_thesis_at(db, symbol: str, when: datetime) -> None:
    db.add(
        Thesis(
            symbol=symbol,
            action="hold",
            confidence=0.5,
            entry=100.0,
            stop=95.0,
            target=110.0,
            horizon_days=30,
            thesis_text="histórica",
            evidence_json="[]",
            risks_json="[]",
            agent_outputs_json="{}",
            gate_status="not_applicable",
            gate_reasons_json="[]",
            model="fake",
            usage_json="{}",
            created_at=when,
        )
    )


def test_tolerance_catalog_matches_design():
    assert TOLERANCE_DEFAULTS == {
        "conservadora": {
            "risk_per_trade_pct": 0.005,
            "max_position_pct": 0.20,
            "max_daily_loss_pct": 0.03,
            "max_positions": 5,
        },
        "moderada": {
            "risk_per_trade_pct": 0.01,
            "max_position_pct": 0.25,
            "max_daily_loss_pct": 0.05,
            "max_positions": 5,
        },
        "agresiva": {
            "risk_per_trade_pct": 0.02,
            "max_position_pct": 0.35,
            "max_daily_loss_pct": 0.08,
            "max_positions": 8,
        },
    }


def test_without_mission_falls_back(db_session):
    assert get_mission(db_session) is None
    assert mission_settings(db_session) is None
    assert mission_universe(db_session) == []
    assert get_portfolio_settings(db_session) == DEFAULT_SETTINGS


def test_mission_overrides_portfolio_settings(db_session):
    seed_watchlist(db_session, "AAPL")
    upsert_mission(
        db_session,
        {
            "reference_capital": 20_000.0,
            "tolerance": "conservadora",
            "max_position_pct": 0.15,
            "max_daily_loss_pct": 0.02,
            "max_positions": 3,
        },
    )

    settings = get_portfolio_settings(db_session)

    assert settings == {
        "initial_cash": 20_000.0,
        "risk_per_trade_pct": 0.005,
        "max_position_pct": 0.15,
        "max_positions": 3,
        "max_daily_loss_pct": 0.02,
    }


def test_mission_settings_shape(db_session):
    seed_watchlist(db_session, "AAPL", "MSFT")
    upsert_mission(
        db_session,
        {
            "name": "Misión de prueba",
            "reference_capital": 12_500.0,
            "tolerance": "moderada",
            "universe": ["aapl", " MSFT ", "AAPL"],
        },
    )

    settings = mission_settings(db_session)

    assert settings == {
        "reference_capital": 12_500.0,
        "tolerance": "moderada",
        "risk_per_trade_pct": 0.01,
        "max_position_pct": 0.25,
        "max_daily_loss_pct": 0.05,
        "max_positions": 5,
        "universe": ["AAPL", "MSFT"],
    }
    assert get_mission(db_session) is not None
    assert get_mission(db_session).id == 1
    assert get_mission(db_session).name == "Misión de prueba"


def test_upsert_fills_limits_from_tolerance_defaults(db_session):
    upsert_mission(
        db_session,
        {
            "reference_capital": 5_000.0,
            "tolerance": "agresiva",
        },
    )

    mission = get_mission(db_session)

    assert mission is not None
    assert mission.max_position_pct == pytest.approx(0.35)
    assert mission.max_daily_loss_pct == pytest.approx(0.08)
    assert mission.max_positions == 8
    assert mission.universe_json == "[]"


def test_upsert_partial_update_merges_existing(db_session):
    seed_watchlist(db_session, "AAPL", "MSFT")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "max_position_pct": 0.10,
            "max_daily_loss_pct": 0.02,
            "max_positions": 2,
            "universe": ["AAPL", "MSFT"],
        },
    )

    mission = upsert_mission(db_session, {"max_positions": 7})

    assert mission.max_positions == 7
    assert mission.reference_capital == pytest.approx(10_000.0)
    assert mission.tolerance == "moderada"
    assert mission.max_position_pct == pytest.approx(0.10)
    assert mission.max_daily_loss_pct == pytest.approx(0.02)
    assert mission_settings(db_session)["universe"] == ["AAPL", "MSFT"]

    # Changing tolerance without explicit limits moves them to its defaults.
    mission = upsert_mission(db_session, {"tolerance": "conservadora"})

    assert mission.max_position_pct == pytest.approx(0.20)
    assert mission.max_daily_loss_pct == pytest.approx(0.03)
    assert mission.max_positions == 5
    assert get_portfolio_settings(db_session)["risk_per_trade_pct"] == 0.005
    # The universe is not tied to the tolerance and must survive.
    assert mission_settings(db_session)["universe"] == ["AAPL", "MSFT"]


def test_upsert_rejects_unknown_field(db_session):
    with pytest.raises(ValueError):
        upsert_mission(
            db_session,
            {"reference_capital": 10_000.0, "tolerance": "moderada", "bogus": 1},
        )
    assert get_mission(db_session) is None


@pytest.mark.parametrize(
    "capital",
    [0, -1, -0.01, float("nan"), float("inf"), "no-numero", None],
)
def test_upsert_rejects_invalid_reference_capital(db_session, capital):
    with pytest.raises(ValueError):
        upsert_mission(
            db_session,
            {"reference_capital": capital, "tolerance": "moderada"},
        )


def test_upsert_rejects_invalid_tolerance(db_session):
    with pytest.raises(ValueError):
        upsert_mission(
            db_session,
            {"reference_capital": 10_000.0, "tolerance": "temeraria"},
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_position_pct", 0),
        ("max_position_pct", -0.1),
        ("max_position_pct", 1.01),
        ("max_position_pct", float("nan")),
        ("max_daily_loss_pct", 0),
        ("max_daily_loss_pct", 1.5),
        ("max_daily_loss_pct", float("inf")),
    ],
)
def test_upsert_rejects_invalid_limits(db_session, field, value):
    with pytest.raises(ValueError):
        upsert_mission(
            db_session,
            {
                "reference_capital": 10_000.0,
                "tolerance": "moderada",
                field: value,
            },
        )


@pytest.mark.parametrize("value", [0, 21, -1, 2.5, True, "cinco"])
def test_upsert_rejects_invalid_max_positions(db_session, value):
    with pytest.raises(ValueError):
        upsert_mission(
            db_session,
            {
                "reference_capital": 10_000.0,
                "tolerance": "moderada",
                "max_positions": value,
            },
        )


@pytest.mark.parametrize("value", [1, 20])
def test_upsert_accepts_max_positions_bounds(db_session, value):
    mission = upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "max_positions": value,
        },
    )
    assert mission.max_positions == value


def test_upsert_rejects_symbol_outside_watchlist(db_session):
    seed_watchlist(db_session, "AAPL")

    with pytest.raises(ValueError, match="ZZZZ"):
        upsert_mission(
            db_session,
            {
                "reference_capital": 10_000.0,
                "tolerance": "moderada",
                "universe": ["AAPL", "ZZZZ"],
            },
        )

    assert get_mission(db_session) is None


def test_upsert_normalizes_and_dedupes_universe(db_session):
    seed_watchlist(db_session, "aapl", "msft", "BRK.B")

    mission = upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": [" aapl ", "AAPL", "msft", "brk.b"],
        },
    )

    assert mission.universe_json == '["AAPL", "MSFT", "BRK.B"]'
    assert mission_universe(db_session) == ["AAPL", "MSFT", "BRK.B"]


def test_mission_accepts_yahoo_index_and_fx_symbols(db_session):
    seed_watchlist(db_session, "^GSPC", "EURUSD=X", "AAPL")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": ["^gspc", " eurusd=x ", "aapl"],
        },
    )

    assert mission_universe(db_session) == ["^GSPC", "EURUSD=X", "AAPL"]
    assert _analysis_symbols(db_session) == ["AAPL", "EURUSD=X", "^GSPC"]


def test_shared_symbol_normalizer_is_used_by_yahoo():
    from app.core.symbols import normalize_symbol
    from app.data import yahoo

    assert normalize_symbol(" ^gspc ") == "^GSPC"
    assert normalize_symbol("eurusd=x") == "EURUSD=X"
    assert yahoo.normalize_symbol is normalize_symbol
    with pytest.raises(ValueError):
        normalize_symbol("bad symbol!")


def test_mission_accepts_fifteen_character_symbol(db_session):
    symbol = "ABCDEFGHIJKLMNO"
    assert len(symbol) == 15
    seed_watchlist(db_session, symbol)
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": [symbol],
        },
    )

    assert mission_universe(db_session) == [symbol]


@pytest.mark.parametrize(
    "universe",
    ["AAPL", [""], ["AA PL"], ["AAPL!"], ["X" * 16], [123], [None], ["AAPL", 7]],
)
def test_upsert_rejects_invalid_universe(db_session, universe):
    seed_watchlist(db_session, "AAPL")

    with pytest.raises(ValueError):
        upsert_mission(
            db_session,
            {
                "reference_capital": 10_000.0,
                "tolerance": "moderada",
                "universe": universe,
            },
        )


def test_empty_universe_means_whole_watchlist(db_session):
    seed_watchlist(db_session, "AAPL", "MSFT")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": [],
        },
    )

    assert mission_universe(db_session) == []
    assert _analysis_symbols(db_session) == ["AAPL", "MSFT"]


def test_mission_universe_limits_cycle(db_session):
    seed_watchlist(db_session, "AAPL", "MSFT", "NVDA")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": ["AAPL"],
        },
    )

    assert _analysis_symbols(db_session) == ["AAPL"]


def test_mission_universe_keeps_rotation_and_limit(db_session):
    seed_watchlist(db_session, "A", "B", "C", "D", "E", "F")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": ["C", "D", "E"],
        },
    )
    add_thesis_at(db_session, "C", datetime(2025, 1, 1, 12, 0))
    add_thesis_at(db_session, "D", datetime(2025, 2, 1, 12, 0))
    db_session.commit()

    assert _analysis_symbols(db_session) == ["E", "C", "D"]
    assert _analysis_symbols(db_session, limit=2) == ["E", "C"]


def test_mission_universe_matches_mixed_case_watchlist(db_session):
    seed_watchlist(db_session, "aapl")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": ["AAPL"],
        },
    )

    assert _analysis_symbols(db_session) == ["aapl"]


def test_partial_update_rejects_symbol_removed_from_watchlist(db_session):
    seed_watchlist(db_session, "AAPL", "MSFT")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": ["AAPL", "MSFT"],
        },
    )
    db_session.query(WatchlistItem).filter(
        WatchlistItem.symbol == "MSFT"
    ).delete()
    db_session.commit()

    with pytest.raises(ValueError, match="MSFT"):
        upsert_mission(db_session, {"max_positions": 7})

    mission = get_mission(db_session)
    assert mission is not None
    assert mission.max_positions == 5
    assert mission_settings(db_session)["universe"] == ["AAPL", "MSFT"]

    # An explicit, clean universe fixes the stored payload.
    upsert_mission(db_session, {"universe": ["AAPL"]})
    assert mission_universe(db_session) == ["AAPL"]


def test_partial_update_accepts_unchanged_valid_universe(db_session):
    seed_watchlist(db_session, "AAPL", "MSFT")
    upsert_mission(
        db_session,
        {
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
            "universe": ["AAPL", "MSFT"],
        },
    )

    mission = upsert_mission(db_session, {"max_positions": 7})

    assert mission.max_positions == 7
    assert mission_universe(db_session) == ["AAPL", "MSFT"]


def test_reference_capital_funds_a_new_account(db_session):
    upsert_mission(
        db_session,
        {
            "reference_capital": 25_000.0,
            "tolerance": "moderada",
        },
    )

    account = get_account(db_session)

    assert account.initial_cash == pytest.approx(25_000.0)
    assert account.cash == pytest.approx(25_000.0)


def test_mission_does_not_rewrite_existing_account(db_session):
    account = get_account(db_session)
    assert account.initial_cash == pytest.approx(10_000.0)

    upsert_mission(
        db_session,
        {
            "reference_capital": 25_000.0,
            "tolerance": "moderada",
        },
    )

    again = get_account(db_session)

    assert again.initial_cash == pytest.approx(10_000.0)
    assert again.cash == pytest.approx(10_000.0)
    assert db_session.query(PaperAccount).count() == 1
    # The mission still drives sizing for the existing account.
    assert get_portfolio_settings(db_session)["initial_cash"] == pytest.approx(
        25_000.0
    )


def test_portfolio_settings_and_mission_precedence(db_session):
    store = SecretsStore(db_session)
    store.set("portfolio.max_position_pct", "0.9")
    store.set("portfolio.initial_cash", "50000")

    upsert_mission(
        db_session,
        {
            "reference_capital": 8_000.0,
            "tolerance": "conservadora",
            "max_position_pct": 0.12,
        },
    )

    settings = get_portfolio_settings(db_session)
    assert settings["initial_cash"] == pytest.approx(8_000.0)
    assert settings["max_position_pct"] == pytest.approx(0.12)


def _raw_mission(db, **overrides) -> Mission:
    values = {
        "id": 1,
        "name": "corrupta",
        "reference_capital": 10_000.0,
        "tolerance": "moderada",
        "universe_json": "[]",
        "max_position_pct": 0.25,
        "max_daily_loss_pct": 0.05,
        "max_positions": 5,
    }
    values.update(overrides)
    mission = Mission(**values)
    db.add(mission)
    db.commit()
    return mission


@pytest.mark.parametrize(
    "overrides",
    [
        {"tolerance": "temeraria"},
        {"reference_capital": 0.0},
        {"reference_capital": -5.0},
        {"max_position_pct": 1.5},
        {"max_daily_loss_pct": 0.0},
        {"max_positions": 0},
        {"max_positions": 99},
        {"universe_json": "{not json"},
        {"universe_json": '["AAPL", 7]'},
        {"universe_json": '["bad symbol!"]'},
    ],
)
def test_corrupt_mission_falls_back_to_portfolio_settings(db_session, overrides):
    _raw_mission(db_session, **overrides)

    assert mission_settings(db_session) is None
    assert mission_universe(db_session) == []
    assert get_portfolio_settings(db_session) == DEFAULT_SETTINGS


def test_corrupt_mission_does_not_break_new_account(db_session):
    _raw_mission(db_session, max_positions=99)

    account = get_account(db_session)

    assert account.initial_cash == pytest.approx(10_000.0)


# ---------------------------------------------------------------------------
# API /api/mission
# ---------------------------------------------------------------------------

DEFAULT_API_PAYLOAD = {
    "name": "Misión principal",
    "reference_capital": 10_000.0,
    "tolerance": "moderada",
    "universe": [],
    "max_position_pct": 0.25,
    "max_daily_loss_pct": 0.05,
    "max_positions": 5,
    "risk_per_trade_pct": 0.01,
}

DEFAULT_API_LIMITS = {
    "reference_capital": 10_000.0,
    "risk_per_trade_pct": 0.01,
    "risk_per_trade_dollars": 100.0,
    "max_position_pct": 0.25,
    "max_position_dollars": 2_500.0,
    "max_daily_loss_pct": 0.05,
    "max_daily_loss_dollars": 500.0,
    "max_positions": 5,
    "stop_loss_pct": 0.08,
}


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def seed_api_watchlist(db, *symbols: str) -> None:
    for symbol in symbols:
        db.add(WatchlistItem(symbol=symbol))
    db.commit()


def test_api_requires_auth(client):
    assert client.get("/api/mission").status_code == 401
    assert (
        client.put(
            "/api/mission", json={"reference_capital": 10_000.0}
        ).status_code
        == 401
    )


def test_get_without_mission_returns_defaults(client):
    headers = auth_headers(client)

    body = client.get("/api/mission", headers=headers).json()

    assert body == {
        "mission": None,
        "defaults": DEFAULT_API_PAYLOAD,
        "universe": [],
        "limits": DEFAULT_API_LIMITS,
    }


def test_put_creates_mission_and_get_reflects_it(client, db):
    seed_api_watchlist(db, "AAPL", "MSFT")
    headers = auth_headers(client)

    response = client.put(
        "/api/mission",
        headers=headers,
        json={
            "name": "Misión de prueba",
            "reference_capital": 20_000.0,
            "tolerance": "conservadora",
            "universe": ["aapl"],
            "max_position_pct": 0.15,
            "max_daily_loss_pct": 0.02,
            "max_positions": 3,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["mission"] == {
        "name": "Misión de prueba",
        "reference_capital": 20_000.0,
        "tolerance": "conservadora",
        "universe": ["AAPL"],
        "max_position_pct": 0.15,
        "max_daily_loss_pct": 0.02,
        "max_positions": 3,
        "risk_per_trade_pct": 0.005,
    }
    assert body["universe"] == ["AAPL", "MSFT"]
    assert body["limits"]["risk_per_trade_dollars"] == pytest.approx(100.0)
    assert body["limits"]["max_position_dollars"] == pytest.approx(3_000.0)
    assert body["limits"]["max_daily_loss_dollars"] == pytest.approx(400.0)

    again = client.get("/api/mission", headers=headers).json()
    assert again["mission"] == body["mission"]

    settings = get_portfolio_settings(db)
    assert settings == {
        "initial_cash": 20_000.0,
        "risk_per_trade_pct": 0.005,
        "max_position_pct": 0.15,
        "max_positions": 3,
        "max_daily_loss_pct": 0.02,
    }


def test_put_partial_update_merges_and_preserves_fields(client, db):
    seed_api_watchlist(db, "AAPL", "MSFT")
    headers = auth_headers(client)
    client.put(
        "/api/mission",
        headers=headers,
        json={
            "name": "Base",
            "reference_capital": 12_000.0,
            "tolerance": "moderada",
            "universe": ["AAPL", "MSFT"],
            "max_position_pct": 0.10,
            "max_daily_loss_pct": 0.02,
            "max_positions": 2,
        },
    )

    body = client.put(
        "/api/mission", headers=headers, json={"max_positions": 7}
    ).json()

    assert body["mission"]["max_positions"] == 7
    assert body["mission"]["name"] == "Base"
    assert body["mission"]["reference_capital"] == pytest.approx(12_000.0)
    assert body["mission"]["tolerance"] == "moderada"
    assert body["mission"]["max_position_pct"] == pytest.approx(0.10)
    assert body["mission"]["max_daily_loss_pct"] == pytest.approx(0.02)
    assert body["mission"]["universe"] == ["AAPL", "MSFT"]


def test_put_rejects_unknown_universe_symbol(client, db):
    seed_api_watchlist(db, "AAPL")
    headers = auth_headers(client)

    response = client.put(
        "/api/mission",
        headers=headers,
        json={"universe": ["AAPL", "ZZZZ"]},
    )

    assert response.status_code == 422
    assert "ZZZZ" in response.json()["detail"]
    assert client.get("/api/mission", headers=headers).json()["mission"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"reference_capital": 0},
        {"reference_capital": -5},
        {"tolerance": "temeraria"},
        {"max_position_pct": 0},
        {"max_position_pct": 1.5},
        {"max_daily_loss_pct": 0},
        {"max_positions": 0},
        {"max_positions": 21},
        {"name": ""},
    ],
)
def test_put_rejects_invalid_values(client, payload):
    headers = auth_headers(client)

    response = client.put("/api/mission", headers=headers, json=payload)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_limits_math_from_reference_capital(client):
    headers = auth_headers(client)

    body = client.put(
        "/api/mission",
        headers=headers,
        json={
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
        },
    ).json()

    limits = body["limits"]
    assert limits["reference_capital"] == pytest.approx(10_000.0)
    assert limits["risk_per_trade_pct"] == pytest.approx(0.01)
    assert limits["risk_per_trade_dollars"] == pytest.approx(100.0)
    assert limits["max_position_pct"] == pytest.approx(0.25)
    assert limits["max_position_dollars"] == pytest.approx(2_500.0)
    assert limits["max_daily_loss_pct"] == pytest.approx(0.05)
    assert limits["max_daily_loss_dollars"] == pytest.approx(500.0)
    assert limits["max_positions"] == 5
    assert limits["stop_loss_pct"] == pytest.approx(0.08)


def test_put_records_audit_without_secrets(client, db):
    seed_api_watchlist(db, "AAPL")
    headers = auth_headers(client)
    client.put(
        "/api/mission",
        headers=headers,
        json={
            "name": "Auditada",
            "reference_capital": 15_000.0,
            "tolerance": "agresiva",
            "universe": ["AAPL"],
        },
    )

    events = client.get("/api/audit?limit=50", headers=headers).json()
    mission_events = [
        event for event in events if event["action"] == "mission.updated"
    ]

    assert mission_events
    detail = mission_events[0]["detail"]
    assert detail["name"] == "Auditada"
    assert detail["reference_capital"] == pytest.approx(15_000.0)
    assert detail["tolerance"] == "agresiva"
    assert detail["universe"] == ["AAPL"]
    raw = json.dumps(detail).lower()
    assert "secret" not in raw
    assert "token" not in raw
    assert "api_key" not in raw


def test_put_rejects_read_only_field_and_preserves_mission(client):
    headers = auth_headers(client)
    created = client.put(
        "/api/mission",
        headers=headers,
        json={
            "name": "Original",
            "reference_capital": 10_000.0,
            "tolerance": "moderada",
        },
    ).json()["mission"]
    assert created is not None

    response = client.put(
        "/api/mission",
        headers=headers,
        json={"risk_per_trade_pct": 0.05},
    )

    assert response.status_code == 422
    unchanged = client.get("/api/mission", headers=headers).json()["mission"]
    assert unchanged == created
    assert unchanged["risk_per_trade_pct"] == pytest.approx(0.01)
