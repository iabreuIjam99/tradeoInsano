"""Tests for the persisted backtest API."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from app.api.backtest import _json_safe
from app.models.audit import AuditEvent
from app.models.bar import Bar


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def insert_bars(
    db,
    symbol: str,
    days: int = 300,
    base: float = 100.0,
    step: float = 0.4,
) -> None:
    start = date(2024, 1, 1)
    for index in range(days):
        close = base + step * index + ((index % 10) - 5) * 0.3
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=close - 0.1,
                high=close + 0.4,
                low=close - 0.4,
                close=close,
                volume=1_000_000 + index,
            )
        )
    db.commit()


def run_body(**overrides) -> dict:
    body = {
        "symbol": "AAPL",
        "strategy": "sma_cross",
        "params": {"fast": 20, "slow": 50},
        "initial_cash": 25_000.0,
    }
    body.update(overrides)
    return body


def test_requires_auth(client):
    assert client.get("/api/backtest/strategies").status_code == 401
    assert client.get("/api/backtest/runs").status_code == 401
    assert client.get("/api/backtest/runs/1").status_code == 401
    assert (
        client.post("/api/backtest/run", json=run_body()).status_code == 401
    )
    assert client.delete("/api/backtest/runs/1").status_code == 401


def test_strategies_endpoint(client):
    headers = auth_headers(client)

    response = client.get("/api/backtest/strategies", headers=headers)

    assert response.status_code == 200
    strategies = response.json()["strategies"]
    by_name = {item["name"]: item for item in strategies}
    assert set(by_name) == {
        "sma_cross",
        "momentum",
        "mean_reversion",
        "buy_and_hold",
    }
    for item in strategies:
        assert item["label"]
        for param in item["params"]:
            assert set(param) == {
                "name",
                "default",
                "minimum",
                "maximum",
            }
    assert {p["name"] for p in by_name["sma_cross"]["params"]} == {
        "fast",
        "slow",
    }


def test_run_persists_and_is_reproducible(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")
    insert_bars(db, "SPY", base=400.0, step=0.2)

    first = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    )
    second = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    )

    assert first.status_code == 200
    assert second.status_code == 200
    payload = first.json()
    assert set(payload) >= {
        "id",
        "symbol",
        "strategy",
        "params",
        "initial_cash",
        "data_hash",
        "created_at",
        "config",
        "n_trials",
        "engine_version",
        "metrics",
        "is_metrics",
        "oos_metrics",
        "segments",
        "benchmark",
        "equity",
        "trades_count",
    }
    assert payload["symbol"] == "AAPL"
    assert payload["strategy"] == "sma_cross"
    assert payload["params"] == {"fast": 20, "slow": 50}
    assert len(payload["data_hash"]) == 64
    assert payload["equity"]
    assert payload["segments"]
    assert payload["benchmark"] is not None
    assert payload["benchmark"]["strategy"] == "buy_and_hold"
    assert payload["benchmark"]["max_position_pct"] == 1.0
    assert payload["benchmark"]["rebalance_threshold_pct"] == 1.0
    assert "metrics" in payload["benchmark"]
    assert payload["benchmark"]["metrics"]["n_trades"] == 1
    assert payload["trades_count"] == payload["metrics"]["n_trades"]
    assert payload["initial_cash"] == 25_000.0
    assert payload["config"]["max_position_pct"] == 0.25
    assert payload["config"]["commission_bps"] == 1.0
    assert payload["n_trials"] == 4
    assert payload["engine_version"]
    assert datetime.fromisoformat(payload["created_at"])
    assert payload["equity"][0]["equity"] == payload["initial_cash"]
    assert payload["equity"][0]["shares"] == 0.0
    for row in payload["equity"]:
        assert date.fromisoformat(row["date"])
        assert set(row) == {"date", "equity", "cash", "shares", "close"}

    equity_len = len(payload["equity"])
    segments = payload["segments"]
    assert len(segments) == 5
    previous_end = 0
    for segment in segments:
        assert segment["start"] == segment["train_end"] + 5
        assert segment["start"] < segment["end"]
        assert segment["start"] >= previous_end
        assert segment["end"] <= equity_len
        previous_end = segment["end"]
    assert payload["is_metrics"]
    assert payload["oos_metrics"]
    assert sum(
        segment["metrics"]["n_trades"] for segment in segments
    ) <= payload["metrics"]["n_trades"]

    twin = second.json()
    assert twin["data_hash"] == payload["data_hash"]
    assert twin["metrics"] == payload["metrics"]
    assert twin["equity"] == payload["equity"]
    assert twin["initial_cash"] == 25_000.0

    listing = client.get("/api/backtest/runs", headers=headers)
    assert listing.status_code == 200
    runs = listing.json()["runs"]
    assert {run["id"] for run in runs} >= {payload["id"], twin["id"]}
    summary = next(run for run in runs if run["id"] == payload["id"])
    assert set(summary["metrics"]) == {
        "total_return",
        "sharpe",
        "max_drawdown",
    }
    limited = client.get(
        "/api/backtest/runs?limit=1", headers=headers
    )
    assert limited.status_code == 200
    assert len(limited.json()["runs"]) == 1

    detail = client.get(
        f"/api/backtest/runs/{payload['id']}", headers=headers
    )
    assert detail.status_code == 200
    detail_payload = detail.json()
    assert detail_payload["data_hash"] == payload["data_hash"]
    assert detail_payload["initial_cash"] == 25_000.0
    assert datetime.fromisoformat(detail_payload["created_at"])

    deleted = client.delete(
        f"/api/backtest/runs/{payload['id']}", headers=headers
    )
    assert deleted.status_code == 204
    assert (
        client.get(
            f"/api/backtest/runs/{payload['id']}", headers=headers
        ).status_code
        == 404
    )
    assert (
        client.delete("/api/backtest/runs/999", headers=headers).status_code
        == 404
    )

    events = db.query(AuditEvent).filter(
        AuditEvent.action == "backtest.run"
    ).all()
    details = [json.loads(event.detail_json) for event in events]
    run_details = [
        detail for detail in details if detail.get("id") == payload["id"]
    ]
    assert run_details
    assert run_details[0]["symbol"] == "AAPL"


def test_invalid_strategy_and_params_422(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")

    unknown = client.post(
        "/api/backtest/run",
        headers=headers,
        json=run_body(strategy="nope"),
    )
    bad_params = client.post(
        "/api/backtest/run",
        headers=headers,
        json=run_body(params={"fast": 50, "slow": 20}),
    )
    unknown_key = client.post(
        "/api/backtest/run",
        headers=headers,
        json=run_body(params={"fast": 20, "slow": 50, "extra": 1}),
    )
    fractional = client.post(
        "/api/backtest/run",
        headers=headers,
        json=run_body(params={"fast": 20.5}),
    )

    assert unknown.status_code == 422
    assert bad_params.status_code == 422
    assert unknown_key.status_code == 422
    assert fractional.status_code == 422


@pytest.mark.parametrize("days", [0, 249])
def test_not_enough_bars_404(client, db, days):
    headers = auth_headers(client)
    if days:
        insert_bars(db, "AAPL", days=days)

    response = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    )

    assert response.status_code == 404
    assert "Not enough bars" in response.json()["detail"]


@pytest.mark.parametrize(
    "initial_cash", [0.0, -1.0, float("nan"), float("inf")]
)
def test_invalid_initial_cash_422(client, db, initial_cash):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")
    raw = json.dumps(run_body(initial_cash=initial_cash))

    response = client.post(
        "/api/backtest/run",
        headers={**headers, "Content-Type": "application/json"},
        content=raw,
    )

    assert response.status_code == 422


def test_params_omitted_or_empty_use_defaults(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")
    body = run_body()
    body.pop("params")

    omitted = client.post("/api/backtest/run", headers=headers, json=body)
    empty = client.post(
        "/api/backtest/run",
        headers=headers,
        json={**body, "params": {}},
    )

    assert omitted.status_code == 200
    assert empty.status_code == 200
    expected = {"fast": 20, "slow": 50}
    assert omitted.json()["params"] == expected
    assert empty.json()["params"] == expected
    assert omitted.json()["initial_cash"] == 25_000.0


def test_is_oos_returns_reconcile_with_full(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")

    payload = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    ).json()

    full = payload["metrics"]["total_return"]
    is_return = payload["is_metrics"]["total_return"]
    oos_return = payload["oos_metrics"]["total_return"]

    assert is_return is not None
    assert oos_return is not None
    assert (1.0 + is_return) * (1.0 + oos_return) == pytest.approx(
        1.0 + full, rel=1e-9
    )


def test_warmup_not_covered_returns_422(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL", days=250)

    response = client.post(
        "/api/backtest/run",
        headers=headers,
        json=run_body(params={"fast": 20, "slow": 250}),
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "warmup" in detail
    assert "251" in detail


def test_warmup_covered_runs(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL", days=251)

    response = client.post(
        "/api/backtest/run",
        headers=headers,
        json=run_body(params={"fast": 20, "slow": 250}),
    )

    assert response.status_code == 200


def test_benchmark_null_without_spy(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")

    response = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    )

    assert response.status_code == 200
    assert response.json()["benchmark"] is None


def test_benchmark_clipped_to_symbol_range(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")
    insert_bars(db, "SPY", base=400.0, step=0.2)

    baseline = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    ).json()["benchmark"]
    assert baseline is not None

    start = date(2024, 1, 1)
    for offset, close in ((-10, 900.0), (320, 50.0)):
        db.add(
            Bar(
                symbol="SPY",
                date=start + timedelta(days=offset),
                open=close,
                high=close + 1.0,
                low=close - 1.0,
                close=close,
                volume=1_000_000,
            )
        )
    db.commit()

    after = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    ).json()["benchmark"]

    assert after == baseline


def test_json_safe_replaces_non_finite_values():
    safe = _json_safe(
        {
            "nan": float("nan"),
            "values": [float("inf"), -float("inf"), 1.5],
            "label": "ok",
        }
    )

    assert safe == {
        "nan": None,
        "values": [None, None, 1.5],
        "label": "ok",
    }
    json.dumps(safe, allow_nan=False)
