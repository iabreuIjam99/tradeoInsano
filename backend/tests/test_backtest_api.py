"""Tests for the persisted backtest API."""

from __future__ import annotations

from datetime import date, timedelta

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
        "initial_cash": 10_000.0,
    }
    body.update(overrides)
    return body


def test_requires_auth(client):
    assert client.get("/api/backtest/strategies").status_code == 401
    assert client.get("/api/backtest/runs").status_code == 401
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
    assert "metrics" in payload["benchmark"]
    assert payload["trades_count"] == payload["metrics"]["n_trades"]
    for row in payload["equity"]:
        assert date.fromisoformat(row["date"])
        assert set(row) == {"date", "equity", "cash", "shares", "close"}

    twin = second.json()
    assert twin["data_hash"] == payload["data_hash"]
    assert twin["metrics"] == payload["metrics"]
    assert twin["equity"] == payload["equity"]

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

    detail = client.get(
        f"/api/backtest/runs/{payload['id']}", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["data_hash"] == payload["data_hash"]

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

    actions = {
        row.action
        for row in db.query(AuditEvent)
        .filter(AuditEvent.action == "backtest.run")
        .all()
    }
    assert "backtest.run" in actions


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

    assert unknown.status_code == 422
    assert bad_params.status_code == 422
    assert unknown_key.status_code == 422


def test_no_bars_404(client):
    headers = auth_headers(client)

    response = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    )

    assert response.status_code == 404


def test_benchmark_null_without_spy(client, db):
    headers = auth_headers(client)
    insert_bars(db, "AAPL")

    response = client.post(
        "/api/backtest/run", headers=headers, json=run_body()
    )

    assert response.status_code == 200
    assert response.json()["benchmark"] is None
