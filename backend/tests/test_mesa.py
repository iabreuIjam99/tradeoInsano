"""Tests for Mesa runs, usage/cost, analysis cache and the daily limit."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from app.analysis.pipeline import run_analysis
from app.api.analysis import get_llm
from app.llm.client import LLMResult
from app.llm.usage import (
    get_analysis_settings,
    get_llm_cost_settings,
    usage_cost,
    usage_totals,
)
from app.models.audit import AuditEvent
from app.models.bar import Bar
from app.models.chart_observation import ChartObservation
from app.models.instrument import Instrument
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.services.audit import record_audit
from app.services.scheduler import run_daily_cycle
from app.services.secrets_store import SecretsStore

TECHNICAL = {
    "stance": "bullish",
    "confidence": 0.7,
    "observations": ["SMA20 > SMA50", "RSI14 en 62"],
    "risks": ["Volatilidad intradía"],
}
NEWS = {
    "stance": "neutral",
    "confidence": 0.6,
    "observations": ["Titular positivo", "Sin sorpresas macro"],
    "risks": ["Evento de tipos"],
}
SYNTHESIS = {
    "action": "buy",
    "confidence": 0.7,
    "entry": 100.0,
    "stop": 95.0,
    "target": 110.0,
    "horizon_days": 30,
    "thesis": "Ruptura con volumen y soporte en la media de 50.",
    "risks": ["Stop ajustado"],
}
CALL_USAGE = {
    "prompt_tokens": 10,
    "completion_tokens": 5,
    "total_tokens": 15,
}
ZERO_USAGE = {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
}


class FakeLLM:
    def __init__(self, responses: list[dict] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls = 0

    def chat(self, messages: list[dict]) -> LLMResult:
        self.calls += 1
        assert self.responses, "unexpected LLM call"
        return LLMResult(
            content=json.dumps(self.responses.pop(0)),
            model="fake-model",
            usage=dict(CALL_USAGE),
        )


def seed_market(db, symbol: str = "AAPL", days: int = 120) -> None:
    db.add(Instrument(symbol=symbol, name=symbol, sector="Technology"))
    start = date.today() - timedelta(days=days - 1)
    for index in range(days):
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=99.8,
                high=100.5,
                low=99.5,
                close=100.0,
                volume=1_000_000 + index,
            )
        )
    db.commit()


def seed_cycle_symbol(db, symbol: str = "AAPL") -> None:
    seed_market(db, symbol)
    db.add(WatchlistItem(symbol=symbol))
    db.commit()


def add_thesis(
    db,
    *,
    symbol: str = "AAPL",
    created_at: datetime | None = None,
    usage_json: str = "{}",
    agent_outputs: dict | None = None,
    context_hash: str | None = None,
) -> Thesis:
    row = Thesis(
        symbol=symbol,
        action="buy",
        confidence=0.7,
        entry=100.0,
        stop=95.0,
        target=110.0,
        horizon_days=30,
        thesis_text="texto",
        evidence_json="[]",
        risks_json="[]",
        agent_outputs_json=json.dumps(agent_outputs or {}),
        gate_status="approved",
        gate_reasons_json="[]",
        model="fake-model",
        usage_json=usage_json,
        context_hash=context_hash,
        created_at=created_at or datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Usage and cost
# ---------------------------------------------------------------------------


def test_usage_totals_sums_today_and_ignores_unsafe_values(db_session):
    now = datetime.now(UTC)
    add_thesis(
        db_session,
        usage_json=json.dumps(
            {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        ),
    )
    add_thesis(
        db_session,
        usage_json=json.dumps(
            {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}
        ),
    )
    add_thesis(db_session, usage_json="not-json")
    add_thesis(
        db_session,
        usage_json=json.dumps(
            {
                "prompt_tokens": True,
                "completion_tokens": -5,
                "total_tokens": float("nan"),
            }
        ),
    )
    add_thesis(
        db_session,
        created_at=now - timedelta(days=2),
        usage_json=json.dumps(
            {"prompt_tokens": 1000, "completion_tokens": 1000, "total_tokens": 2000}
        ),
    )

    totals = usage_totals(db_session)

    assert totals == {
        "prompt_tokens": 30,
        "completion_tokens": 15,
        "total_tokens": 45,
    }


def test_usage_totals_derives_total_when_missing_or_zero(db_session):
    add_thesis(
        db_session,
        usage_json=json.dumps(
            {"prompt_tokens": 7, "completion_tokens": 3}
        ),
    )
    add_thesis(
        db_session,
        usage_json=json.dumps(
            {
                "prompt_tokens": 2,
                "completion_tokens": 1,
                "total_tokens": 0,
            }
        ),
    )

    totals = usage_totals(db_session)

    assert totals == {
        "prompt_tokens": 9,
        "completion_tokens": 4,
        "total_tokens": 13,
    }


def test_usage_cost_is_optional_bounded_and_rounded():
    usage = {"prompt_tokens": 1000, "completion_tokens": 500}

    assert usage_cost(usage, 0.01, 0.02) == 0.02
    assert usage_cost(usage, 0.0, 0.0) == 0.0
    assert usage_cost({"prompt_tokens": "x"}, 1.0, 1.0) == 0.0
    assert usage_cost({"prompt_tokens": 100}, -1.0, float("nan")) == 0.0
    assert usage_cost({"prompt_tokens": 1}, 0.0004, 0.0) == 0.0


def test_settings_defaults_and_clamps(db_session):
    assert get_llm_cost_settings(db_session) == {
        "price_input_per_1k": 0.0,
        "price_output_per_1k": 0.0,
        "daily_token_limit": 0,
    }
    assert get_analysis_settings(db_session) == {
        "cache_days": 1,
        "symbols_per_cycle": 5,
    }

    store = SecretsStore(db_session)
    store.set("analysis.cache_days", "99")
    store.set("analysis.symbols_per_cycle", "0")
    store.set("llm.price_input_per_1k", "-3")
    store.set("llm.daily_token_limit", "abc")

    settings = get_analysis_settings(db_session)
    assert settings["cache_days"] == 30
    assert settings["symbols_per_cycle"] == 1
    costs = get_llm_cost_settings(db_session)
    assert costs["price_input_per_1k"] == 0.0
    assert costs["daily_token_limit"] == 0


# ---------------------------------------------------------------------------
# Analysis cache
# ---------------------------------------------------------------------------


def test_analysis_cache_hit_skips_llm_and_vision(db_session):
    seed_market(db_session)
    fake = FakeLLM([TECHNICAL, NEWS, SYNTHESIS])
    vision_calls: list[str] = []

    def vision(db, symbol: str) -> dict:
        vision_calls.append(symbol)
        return {"status": "failed", "reason": "not available"}

    first = run_analysis(db_session, "AAPL", fake, vision=vision)
    second = run_analysis(db_session, "aapl", fake, vision=vision)

    assert first.cached is False
    assert second.cached is True
    assert second.thesis_id == first.thesis_id
    assert second.usage == ZERO_USAGE
    assert fake.calls == 3
    assert vision_calls == ["AAPL"]
    assert db_session.query(Thesis).count() == 1


def test_analysis_cache_disabled_runs_again(db_session):
    seed_market(db_session)
    SecretsStore(db_session).set("analysis.cache_days", "0")
    fake = FakeLLM(
        [TECHNICAL, NEWS, SYNTHESIS, TECHNICAL, NEWS, SYNTHESIS]
    )

    first = run_analysis(db_session, "AAPL", fake)
    second = run_analysis(db_session, "AAPL", fake)

    assert first.cached is False
    assert second.cached is False
    assert second.thesis_id != first.thesis_id
    assert fake.calls == 6
    assert db_session.query(Thesis).count() == 2


def test_analysis_endpoint_exposes_cached(client, db):
    headers = auth_headers(client)
    seed_market(db)
    fake = FakeLLM([TECHNICAL, NEWS, SYNTHESIS])
    client.app.dependency_overrides[get_llm] = lambda: fake

    first = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )
    second = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert fake.calls == 3


# ---------------------------------------------------------------------------
# Daily limit and cycle audit
# ---------------------------------------------------------------------------


def test_daily_token_limit_skips_cycle(client, db_session, monkeypatch):
    seed_cycle_symbol(db_session)
    SecretsStore(db_session).set("llm.daily_token_limit", "10")
    add_thesis(
        db_session,
        usage_json=json.dumps(
            {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        ),
    )
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = FakeLLM([])

    summary = run_daily_cycle(db_session, llm=fake)

    assert summary["status"] == "skipped"
    assert summary["reason"] == "daily_token_limit"
    assert fake.calls == 0
    assert summary["usage"] == ZERO_USAGE
    assert summary["cost"] == 0.0
    assert summary["cycle_id"]
    assert summary["duration_ms"] >= 0

    skipped = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.skipped")
        .one()
    )
    assert json.loads(skipped.detail_json)["reason"] == "daily_token_limit"
    finished = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.finished")
        .one()
    )
    detail = json.loads(finished.detail_json)
    assert detail["cycle_id"] == summary["cycle_id"]
    assert detail["status"] == "skipped"
    assert detail["usage"] == ZERO_USAGE


def test_cycle_finished_audit_has_usage_cost_and_vision(
    client, db_session, monkeypatch
):
    seed_cycle_symbol(db_session)
    store = SecretsStore(db_session)
    store.set("llm.price_input_per_1k", "0.01")
    store.set("llm.price_output_per_1k", "0.02")
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = FakeLLM([TECHNICAL, NEWS, SYNTHESIS])

    summary = run_daily_cycle(db_session, llm=fake)

    assert summary["status"] == "completed"
    assert summary["analyzed"] == 1
    assert summary["usage"] == {
        "prompt_tokens": 30,
        "completion_tokens": 15,
        "total_tokens": 45,
    }
    assert summary["cost"] == 0.0006
    assert summary["cycle_id"]
    assert summary["duration_ms"] >= 0

    started = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.started")
        .one()
    )
    started_detail = json.loads(started.detail_json)
    assert started_detail["cycle_id"] == summary["cycle_id"]
    assert started_detail["trigger"] == "scheduled"

    finished = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.finished")
        .one()
    )
    detail = json.loads(finished.detail_json)
    assert detail["cycle_id"] == summary["cycle_id"]
    assert detail["duration_ms"] == summary["duration_ms"]
    assert detail["duration_ms"] >= 0
    assert detail["status"] == "completed"
    assert detail["analyzed"] == 1
    assert detail["errors"] == 0
    assert detail["symbols"] == ["AAPL"]
    assert detail["usage"]["total_tokens"] == 45
    assert detail["cost"] == 0.0006
    assert isinstance(detail["vision"], dict)

    run_rows = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.run")
        .all()
    )
    assert len(run_rows) == 1
    assert set(json.loads(run_rows[0].detail_json)) == {
        "symbol",
        "thesis_id",
        "gate_status",
        "signal_id",
        "position_id",
        "error",
    }


# ---------------------------------------------------------------------------
# Mesa API
# ---------------------------------------------------------------------------


def test_mesa_requires_auth(client):
    assert client.get("/api/mesa/status").status_code == 401
    assert client.get("/api/mesa/runs").status_code == 401


def test_mesa_status_and_runs(client, db):
    headers = auth_headers(client)
    store = SecretsStore(db)
    for key, value in {
        "llm.provider": "openai",
        "llm.base_url": "https://api.example.com/v1",
        "llm.model": "model-x",
        "llm.api_key": "sk-canary",
        "llm.price_input_per_1k": "1.0",
        "llm.price_output_per_1k": "2.0",
        "llm.daily_token_limit": "1000",
        "vision.enabled": "1",
        "vision.provider": "openai",
        "vision.base_url": "https://api.example.com/v1",
        "vision.model": "vision-x",
        "vision.api_key": "sk-vision-canary",
    }.items():
        store.set(key, value)

    add_thesis(
        db,
        agent_outputs={"technical": TECHNICAL, "news": NEWS},
        usage_json=json.dumps(CALL_USAGE),
    )
    db.add(
        ChartObservation(
            symbol="AAPL",
            as_of=date.today().isoformat(),
            image_hash="a" * 64,
            model="vision-x",
            summary="canal alcista",
            observation="{}",
        )
    )
    db.commit()
    record_audit(
        db,
        actor="scheduler",
        action="cycle.finished",
        detail={
            "cycle_id": "cycle-1",
            "ran_at": datetime.now(UTC).isoformat(),
            "duration_ms": 123,
            "trigger": "manual",
            "status": "completed",
            "analyzed": 1,
            "errors": 0,
            "symbols": ["AAPL"],
            "usage": dict(CALL_USAGE),
            "cost": 0.02,
            "vision": {
                "configured": True,
                "images": 1,
                "cached": 0,
                "skipped": 0,
                "failed": 0,
                "reason": None,
            },
        },
    )

    response = client.get("/api/mesa/status", headers=headers)

    assert response.status_code == 200
    body = response.json()
    agents = {item["key"]: item for item in body["agents"]}
    assert set(agents) == {"technical", "news", "vision"}
    assert agents["technical"]["configured"] is True
    assert agents["technical"]["stance"] == "bullish"
    assert agents["technical"]["confidence"] == 0.7
    assert agents["technical"]["last_run_at"] is not None
    assert agents["news"]["stance"] == "neutral"
    assert agents["vision"]["configured"] is True
    assert agents["vision"]["last_run_at"] is not None
    assert agents["vision"]["model"] == "vision-x"
    assert agents["vision"]["summary"] == "canal alcista"
    assert body["last_cycle"]["cycle_id"] == "cycle-1"
    assert body["usage_today"] == {
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
        "cost": 0.02,
    }
    assert body["limits"] == {
        "daily_token_limit": 1000,
        "price_input_per_1k": 1.0,
        "price_output_per_1k": 2.0,
    }
    assert "sk-canary" not in response.text
    assert "sk-vision-canary" not in response.text

    runs_response = client.get("/api/mesa/runs", headers=headers)

    assert runs_response.status_code == 200
    runs = runs_response.json()["runs"]
    assert len(runs) == 1
    run = runs[0]
    assert run["cycle_id"] == "cycle-1"
    assert run["duration_ms"] == 123
    assert run["trigger"] == "manual"
    assert run["status"] == "completed"
    assert run["analyzed"] == 1
    assert run["errors"] == 0
    assert run["symbols"] == ["AAPL"]
    assert run["usage"]["total_tokens"] == 15
    assert run["cost"] == 0.02
    assert run["vision"]["configured"] is True


def test_mesa_runs_limit_validation(client):
    headers = auth_headers(client)

    assert (
        client.get("/api/mesa/runs?limit=0", headers=headers).status_code
        == 422
    )
    assert (
        client.get("/api/mesa/runs?limit=101", headers=headers).status_code
        == 422
    )


def test_mesa_runs_falls_back_to_cycle_run(client, db):
    headers = auth_headers(client)
    row = add_thesis(db, usage_json=json.dumps(CALL_USAGE))
    base = datetime.now(UTC) - timedelta(hours=1)

    def add_cycle_run(
        symbol: str,
        thesis_id: int | None,
        error: str | None,
        when: datetime,
    ) -> None:
        # Real legacy rows have exactly the six cycle.run keys and no marker.
        db.add(
            AuditEvent(
                actor="scheduler",
                action="cycle.run",
                detail_json=json.dumps(
                    {
                        "symbol": symbol,
                        "thesis_id": thesis_id,
                        "gate_status": (
                            "approved" if thesis_id is not None else None
                        ),
                        "signal_id": None,
                        "position_id": None,
                        "error": error,
                    }
                ),
                created_at=when,
            )
        )

    add_cycle_run("AAPL", row.id, None, base)
    add_cycle_run("MSFT", None, "LLM timeout", base + timedelta(seconds=4))
    add_cycle_run("NVDA", None, "LLM timeout", base + timedelta(minutes=10))
    add_cycle_run(
        "TSLA",
        None,
        "LLM timeout",
        base + timedelta(minutes=10, seconds=3),
    )
    db.commit()

    response = client.get("/api/mesa/runs", headers=headers)

    assert response.status_code == 200
    runs = response.json()["runs"]
    assert len(runs) == 2

    newest = runs[0]
    assert newest["cycle_id"] is None
    assert newest["status"] == "completed"
    assert newest["symbols"] == ["NVDA", "TSLA"]
    assert newest["analyzed"] == 0
    assert newest["errors"] == 2
    assert newest["duration_ms"] == 3000

    older = runs[1]
    assert older["cycle_id"] is None
    assert older["symbols"] == ["AAPL", "MSFT"]
    assert older["analyzed"] == 1
    assert older["errors"] == 1
    assert older["duration_ms"] == 4000
    assert older["usage"]["total_tokens"] == 15


# ---------------------------------------------------------------------------
# Analysis settings
# ---------------------------------------------------------------------------


def test_analysis_settings_require_auth(client):
    assert client.get("/api/analysis/settings").status_code == 401
    assert (
        client.put(
            "/api/analysis/settings", json={"symbols_per_cycle": 3}
        ).status_code
        == 401
    )
    assert client.get("/api/analysis/coverage").status_code == 401


def test_analysis_settings_get_defaults(client):
    headers = auth_headers(client)

    response = client.get("/api/analysis/settings", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "symbols_per_cycle": 5,
        "cache_days": 1,
        "daily_token_limit": 0,
        "price_input_per_1k": 0.0,
        "price_output_per_1k": 0.0,
    }


def test_analysis_settings_put_partial_persists_and_audits(client, db):
    headers = auth_headers(client)

    first = client.put(
        "/api/analysis/settings",
        headers=headers,
        json={"symbols_per_cycle": 3},
    )
    assert first.status_code == 200
    body = first.json()
    assert body["symbols_per_cycle"] == 3
    assert body["cache_days"] == 1
    assert body["daily_token_limit"] == 0

    second = client.put(
        "/api/analysis/settings",
        headers=headers,
        json={
            "cache_days": 0,
            "daily_token_limit": 5000,
            "price_input_per_1k": 0.5,
            "price_output_per_1k": 1.25,
        },
    )
    assert second.status_code == 200
    body = second.json()
    assert body == {
        "symbols_per_cycle": 3,
        "cache_days": 0,
        "daily_token_limit": 5000,
        "price_input_per_1k": 0.5,
        "price_output_per_1k": 1.25,
    }

    store = SecretsStore(db)
    assert store.get("analysis.symbols_per_cycle") == "3"
    assert store.get("analysis.cache_days") == "0"
    assert store.get("llm.daily_token_limit") == "5000"
    assert float(store.get("llm.price_input_per_1k")) == 0.5

    audits = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "analysis.settings.updated")
        .order_by(AuditEvent.id.asc())
        .all()
    )
    assert len(audits) == 2
    first_detail = json.loads(audits[0].detail_json)
    assert first_detail == {"symbols_per_cycle": 3}
    second_detail = json.loads(audits[1].detail_json)
    assert second_detail["daily_token_limit"] == 5000
    assert second_detail["price_output_per_1k"] == 1.25
    assert "sk-" not in audits[1].detail_json


def test_analysis_settings_put_rejects_out_of_bounds(client):
    headers = auth_headers(client)

    assert (
        client.put("/api/analysis/settings", headers=headers, json={})
        .status_code
        == 422
    )
    for payload in (
        {"symbols_per_cycle": 0},
        {"symbols_per_cycle": 51},
        {"symbols_per_cycle": 2.5},
        {"cache_days": -1},
        {"cache_days": 31},
        {"daily_token_limit": -1},
        {"price_input_per_1k": -0.1},
        {"price_output_per_1k": -5},
        {"not_a_setting": 1},
    ):
        response = client.put(
            "/api/analysis/settings", headers=headers, json=payload
        )
        assert response.status_code == 422, payload

    # A rejected update must not half-apply.
    current = client.get("/api/analysis/settings", headers=headers)
    assert current.json()["symbols_per_cycle"] == 5
    assert current.json()["cache_days"] == 1


# ---------------------------------------------------------------------------
# Watchlist coverage
# ---------------------------------------------------------------------------


def add_watchlist(db, *symbols: str) -> None:
    for symbol in symbols:
        db.add(WatchlistItem(symbol=symbol))
    db.commit()


def test_analysis_coverage_empty_watchlist(client):
    headers = auth_headers(client)

    response = client.get("/api/analysis/coverage", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "total": 0,
        "covered": 0,
        "coverage_pct": 0.0,
        "next_symbols": [],
        "per_symbol": [],
    }


def test_analysis_coverage_counts_last_thesis_and_rotation(client, db):
    headers = auth_headers(client)
    add_watchlist(db, "A", "B", "C", "D")
    older = datetime(2025, 1, 1, 12, 0)
    newer = datetime(2025, 2, 1, 12, 0)
    add_thesis(db, symbol="A", created_at=older)
    add_thesis(db, symbol="A", created_at=newer)
    add_thesis(db, symbol="B", created_at=older - timedelta(days=5))

    response = client.get("/api/analysis/coverage", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 4
    assert body["covered"] == 2
    assert body["coverage_pct"] == 0.5
    per_symbol = {item["symbol"]: item for item in body["per_symbol"]}
    assert set(per_symbol) == {"A", "B", "C", "D"}
    assert per_symbol["A"]["thesis_count"] == 2
    assert per_symbol["A"]["last_thesis_at"].startswith("2025-02-01T12:00")
    assert per_symbol["B"]["thesis_count"] == 1
    assert per_symbol["B"]["last_thesis_at"].startswith("2024-12-27T12:00")
    assert per_symbol["C"] == {
        "symbol": "C",
        "last_thesis_at": None,
        "thesis_count": 0,
    }
    # Unanalyzed symbols first (stable by symbol), then oldest thesis.
    assert body["next_symbols"] == ["C", "D", "B", "A"]


def test_analysis_coverage_respects_symbols_per_cycle(client, db):
    headers = auth_headers(client)
    add_watchlist(db, "A", "B", "C")
    SecretsStore(db).set("analysis.symbols_per_cycle", "2")

    response = client.get("/api/analysis/coverage", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["covered"] == 0
    assert body["coverage_pct"] == 0.0
    assert body["next_symbols"] == ["A", "B"]


def test_analysis_coverage_respects_mission_universe(client, db):
    from app.mission.service import upsert_mission

    headers = auth_headers(client)
    add_watchlist(db, "A", "B", "C")
    upsert_mission(db, {"universe": ["A", "C"]})

    response = client.get("/api/analysis/coverage", headers=headers)

    assert response.status_code == 200
    body = response.json()
    # Coverage always describes the whole watchlist...
    assert [item["symbol"] for item in body["per_symbol"]] == [
        "A",
        "B",
        "C",
    ]
    # ...while the rotation only draws from the mission universe.
    assert body["next_symbols"] == ["A", "C"]


def test_analysis_symbols_uses_configured_limit(client, db_session):
    from app.services.scheduler import _analysis_symbols

    for symbol in ("S1", "S2", "S3", "S4", "S5", "S6"):
        db_session.add(WatchlistItem(symbol=symbol))
    db_session.commit()

    assert _analysis_symbols(db_session) == [
        "S1",
        "S2",
        "S3",
        "S4",
        "S5",
    ]

    SecretsStore(db_session).set("analysis.symbols_per_cycle", "2")
    assert _analysis_symbols(db_session) == ["S1", "S2"]

    SecretsStore(db_session).set("analysis.symbols_per_cycle", "50")
    assert _analysis_symbols(db_session) == [
        "S1",
        "S2",
        "S3",
        "S4",
        "S5",
        "S6",
    ]
