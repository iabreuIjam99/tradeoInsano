"""Tests for the thesis analysis API."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from app.api.analysis import get_llm, get_notifier
from app.llm.client import LLMError, LLMNotConfigured, LLMResult
from app.models.audit import AuditEvent
from app.models.backtest import BacktestRun
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.models.thesis import Thesis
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


class FakeLLM:
    def __init__(self, responses=None, error=None) -> None:
        self.responses = list(responses or [])
        self.error = error
        self.calls = []
        self.closed = False

    def chat(self, messages):
        self.calls.append(messages)
        if self.error is not None:
            raise self.error
        content = self.responses.pop(0)
        return LLMResult(
            content=content,
            model="fake-model",
            usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
            },
        )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.closed = True
        return False


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)

    def close(self) -> None:
        pass


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def seed_market(db, symbol: str = "AAPL", days: int = 120) -> None:
    db.add(Instrument(symbol=symbol, name="Apple Inc.", sector="Technology"))
    start = date.today() - timedelta(days=days - 1)
    for index in range(days):
        close = 100.0
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=close - 0.2,
                high=close + 0.5,
                low=close - 0.5,
                close=close,
                volume=1_000_000 + index,
            )
        )
    for index in range(3):
        db.add(
            NewsItem(
                symbol=symbol,
                title=f"News {index}",
                publisher="Wire",
                link=f"https://example.com/{index}",
                published_at=datetime(2024, 1, 1) + timedelta(days=index),
            )
        )
    db.commit()


def metrics_payload() -> dict:
    return {
        "total_return": 0.12,
        "sharpe": 1.1,
        "max_drawdown": 0.08,
        "n_trades": 12,
    }


def seed_backtest(db, symbol: str = "AAPL") -> BacktestRun:
    blob = {
        "metrics": metrics_payload(),
        "is_metrics": metrics_payload(),
        "oos_metrics": metrics_payload(),
        "config": {},
        "n_trials": 4,
        "engine_version": "2",
    }
    row = BacktestRun(
        symbol=symbol,
        strategy="sma_cross",
        params_json="{}",
        initial_cash=10_000.0,
        data_hash="a" * 64,
        metrics_json=json.dumps(blob),
        segments_json=json.dumps(
            [
                {
                    "train_end": 90,
                    "start": 95,
                    "end": 120,
                    "metrics": metrics_payload(),
                },
                {
                    "train_end": 120,
                    "start": 125,
                    "end": 150,
                    "metrics": metrics_payload(),
                },
                {
                    "train_end": 150,
                    "start": 155,
                    "end": 180,
                    "metrics": metrics_payload(),
                },
            ]
        ),
        equity_json="[]",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def override_llm(client, llm) -> None:
    client.app.dependency_overrides[get_llm] = lambda: llm


def valid_fake() -> FakeLLM:
    return FakeLLM(
        [
            json.dumps(TECHNICAL),
            json.dumps(NEWS),
            json.dumps(SYNTHESIS),
        ]
    )


def add_thesis(db, created_at: datetime, symbol: str = "AAPL") -> Thesis:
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
        agent_outputs_json="{}",
        gate_status="approved",
        gate_reasons_json="[]",
        model="fake-model",
        usage_json='{"total_tokens": 15}',
        created_at=created_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_requires_auth(client):
    assert (
        client.post("/api/analysis/run", json={"symbol": "AAPL"}).status_code
        == 401
    )
    assert client.get("/api/analysis/theses").status_code == 401
    assert client.get("/api/analysis/theses/1").status_code == 401
    assert client.get("/api/theses").status_code == 401
    assert client.get("/api/theses/1").status_code == 401


def test_run_success_persists_and_audits(client, db):
    headers = auth_headers(client)
    seed_market(db)
    backtest = seed_backtest(db)
    SecretsStore(db).set("llm.api_key", "sk-canary")
    fake = valid_fake()
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "aapl"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "AAPL"
    assert body["action"] == "buy"
    assert body["gate_status"] == "approved"
    assert body["rr"] == 2.0
    assert body["as_of"] == date.today().isoformat()
    assert body["stale"] is False
    assert body["backtest_run_id"] == backtest.id
    assert body["backtest"]["strategy"] == "sma_cross"
    assert body["reference_close"] == 100.0
    assert len(body["context_hash"]) == 64
    assert len(body["evidence"]) >= 3
    assert body["usage"]["total_tokens"] > 0
    assert datetime.fromisoformat(body["created_at"])
    assert "sk-canary" not in response.text

    row = db.get(Thesis, body["id"])
    assert row is not None
    assert row.symbol == "AAPL"
    assert row.gate_status == "approved"
    assert row.backtest_run_id == backtest.id
    assert row.as_of == date.today().isoformat()
    assert len(fake.calls) == 3

    listing = client.get("/api/analysis/theses", headers=headers)
    assert listing.status_code == 200
    theses = listing.json()["theses"]
    assert len(theses) == 1
    summary = theses[0]
    assert set(summary) == {
        "id",
        "symbol",
        "action",
        "confidence",
        "gate_status",
        "created_at",
        "entry",
        "stop",
        "target",
    }

    detail = client.get(
        f"/api/analysis/theses/{body['id']}", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == body["id"]
    assert detail.json()["evidence"] == body["evidence"]

    audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "analysis.run")
        .one()
    )
    audit_detail = json.loads(audit.detail_json)
    assert audit_detail["thesis_id"] == body["id"]
    assert audit_detail["symbol"] == "AAPL"
    assert audit_detail["action"] == "buy"
    assert audit_detail["gate_status"] == "approved"


def test_run_without_backtest_needs_review(client, db):
    headers = auth_headers(client)
    seed_market(db)
    fake = valid_fake()
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["gate_status"] == "needs_review"
    assert "Sin backtest" in body["gate_reasons"]
    assert body["backtest"] is None
    assert body["as_of"] == date.today().isoformat()


def test_run_rejects_backtest_from_another_symbol(client, db):
    headers = auth_headers(client)
    seed_market(db)
    other = seed_backtest(db, symbol="MSFT")
    fake = valid_fake()
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run",
        headers=headers,
        json={"symbol": "AAPL", "backtest_run_id": other.id},
    )

    assert response.status_code == 422
    assert "does not match" in response.json()["detail"]
    assert db.query(Thesis).count() == 0
    assert fake.calls == []


def test_run_missing_backtest_returns_422(client, db):
    headers = auth_headers(client)
    seed_market(db)
    fake = valid_fake()
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run",
        headers=headers,
        json={"symbol": "AAPL", "backtest_run_id": 9999},
    )

    assert response.status_code == 422
    assert db.query(Thesis).count() == 0


def test_run_explicit_valid_backtest(client, db):
    headers = auth_headers(client)
    seed_market(db)
    backtest = seed_backtest(db)
    fake = valid_fake()
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run",
        headers=headers,
        json={"symbol": "AAPL", "backtest_run_id": backtest.id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["gate_status"] == "approved"
    assert body["backtest_run_id"] == backtest.id


def test_cached_run_does_not_reprocess_thesis(client, db):
    headers = auth_headers(client)
    seed_market(db)
    seed_backtest(db)
    SecretsStore(db).set("llm.api_key", "sk-canary")
    fake = valid_fake()
    override_llm(client, fake)
    notifier = FakeNotifier()
    client.app.dependency_overrides[get_notifier] = lambda: notifier
    payload = {"symbol": "AAPL"}

    first = client.post(
        "/api/analysis/run", headers=headers, json=payload
    )
    assert first.status_code == 200
    body = first.json()
    assert body["cached"] is False
    assert body["gate_status"] == "approved"
    assert body["signal"] is not None
    assert body["position"] is not None
    assert len(body["notifications"]) == 2
    assert len(notifier.sent) == 1
    signal_id = body["signal"]["id"]
    position_id = body["position"]["id"]

    counts = (
        db.query(Signal).count(),
        db.query(PaperPosition).count(),
        db.query(Notification).count(),
    )

    second = client.post(
        "/api/analysis/run", headers=headers, json=payload
    )
    assert second.status_code == 200
    cached = second.json()
    assert cached["cached"] is True
    assert cached["id"] == body["id"]
    assert cached["signal"] is not None
    assert cached["signal"]["id"] == signal_id
    assert cached["position"] is not None
    assert cached["position"]["id"] == position_id
    assert cached["notifications"] == []

    # No extra LLM calls, notifications, signals or positions.
    assert len(fake.calls) == 3
    assert len(notifier.sent) == 1
    assert (
        db.query(Signal).count(),
        db.query(PaperPosition).count(),
        db.query(Notification).count(),
    ) == counts

    actions = [
        row.action
        for row in db.query(AuditEvent)
        .filter(AuditEvent.action.in_(["analysis.run", "signal.created"]))
        .all()
    ]
    assert actions.count("analysis.run") == 2
    assert actions.count("signal.created") == 1


def test_theses_alias_matches_analysis_routes(client, db):
    headers = auth_headers(client)
    row = add_thesis(db, datetime(2024, 1, 1, tzinfo=UTC))

    listing = client.get("/api/theses", headers=headers)
    detail = client.get(f"/api/theses/{row.id}", headers=headers)

    assert listing.status_code == 200
    assert listing.json()["theses"][0]["id"] == row.id
    assert detail.status_code == 200
    assert detail.json()["id"] == row.id


def test_run_no_llm_config(client):
    headers = auth_headers(client)

    def not_configured():
        raise LLMNotConfigured("missing")

    client.app.dependency_overrides[get_llm] = not_configured

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "LLM not configured"


def test_run_no_bars(client, db):
    headers = auth_headers(client)
    fake = valid_fake()
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 404
    assert "No market data for AAPL" in response.json()["detail"]
    assert db.query(Thesis).count() == 0


def test_run_llm_error_returns_502_without_persisting(client, db):
    headers = auth_headers(client)
    seed_market(db)
    fake = FakeLLM(error=LLMError("boom"))
    override_llm(client, fake)

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "Analysis failed"
    assert db.query(Thesis).count() == 0


def test_list_limit(client, db):
    headers = auth_headers(client)
    older = add_thesis(db, datetime(2024, 1, 1, tzinfo=UTC))
    newer = add_thesis(db, datetime(2024, 1, 2, tzinfo=UTC))

    response = client.get(
        "/api/analysis/theses?limit=1", headers=headers
    )

    assert response.status_code == 200
    theses = response.json()["theses"]
    assert len(theses) == 1
    assert theses[0]["id"] == newer.id
    assert older.id != newer.id

    invalid = client.get(
        "/api/analysis/theses?limit=101", headers=headers
    )
    assert invalid.status_code == 422


def test_detail_404(client):
    headers = auth_headers(client)

    response = client.get("/api/analysis/theses/999", headers=headers)

    assert response.status_code == 404
