"""Tests for the real daily cycle: sync, analyze, audit and skip."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from app.alerts.service import set_alert_settings
from app.llm.client import LLMError, LLMResult
from app.models.audit import AuditEvent
from app.models.backtest import BacktestRun
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.services.scheduler import _analysis_symbols, run_daily_cycle
from app.vision.service import VisionSession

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

METRICS = {
    "total_return": 0.12,
    "sharpe": 1.1,
    "max_drawdown": 0.08,
    "n_trades": 12,
}


def seed_symbol(db, symbol: str, days: int = 120) -> None:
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
    db.add(WatchlistItem(symbol=symbol))
    blob = {
        "metrics": METRICS,
        "is_metrics": METRICS,
        "oos_metrics": METRICS,
        "config": {},
        "n_trials": 4,
        "engine_version": "2",
    }
    db.add(
        BacktestRun(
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
                        "metrics": METRICS,
                    },
                    {
                        "train_end": 120,
                        "start": 125,
                        "end": 150,
                        "metrics": METRICS,
                    },
                    {
                        "train_end": 150,
                        "start": 155,
                        "end": 180,
                        "metrics": METRICS,
                    },
                ]
            ),
            equity_json="[]",
        )
    )
    db.commit()


def _symbol(messages: list[dict]) -> str:
    text = " ".join(str(item.get("content", "")) for item in messages)
    for candidate in ("AAPL", "MSFT", "NVDA"):
        if candidate in text:
            return candidate
    return ""


class CycleFakeLLM:
    def __init__(self, fail_symbol: str | None = None) -> None:
        self.fail_symbol = fail_symbol
        self.counts: dict[str, int] = {}
        self.calls: list[list[dict]] = []

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 800,
        temperature: float = 0.2,
    ) -> LLMResult:
        self.calls.append(messages)
        symbol = _symbol(messages)
        count = self.counts.get(symbol, 0)
        system = str(messages[0].get("content", ""))
        if count == 0 and symbol == self.fail_symbol:
            raise LLMError("LLM timeout")
        self.counts[symbol] = count + 1
        if "analista técnico" in system:
            payload = TECHNICAL
        elif "analista de noticias" in system:
            payload = NEWS
        else:
            payload = SYNTHESIS
        return LLMResult(
            content=json.dumps(payload),
            model="fake-model",
            usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
            },
        )


VISION_PAYLOAD = {
    "summary": "Canal alcista con soporte en la EMA20.",
    "observations": ["EMA20 > EMA50", "Volumen creciente"],
    "risks": ["RSI cerca de sobrecompra"],
    "confidence": 0.72,
}

VISION_SETTINGS = {
    "enabled": True,
    "provider": "openai",
    "base_url": "https://api.example.com/v1",
    "model": "vision-x",
    "api_key": "sk-canary",
    "supports_images": True,
    "max_images_per_cycle": 2,
    "timeout_seconds": 60,
    "gate_required": False,
    "cache_days": 7,
}


class CycleFakeVisionClient:
    """Deterministic vision client for the daily cycle."""

    def __init__(self) -> None:
        self.calls = 0
        self.closed = False

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 800,
        temperature: float = 0.2,
    ) -> LLMResult:
        self.calls += 1
        return LLMResult(
            content=json.dumps(VISION_PAYLOAD),
            model="fake-vision",
            usage={
                "prompt_tokens": 20,
                "completion_tokens": 8,
                "total_tokens": 28,
            },
        )

    def close(self) -> None:
        self.closed = True


def test_cycle_analyzes_three_and_isolates_one_failure(
    client, db_session, monkeypatch
):
    for symbol in ("AAPL", "MSFT", "NVDA"):
        seed_symbol(db_session, symbol)
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = CycleFakeLLM(fail_symbol="MSFT")

    summary = run_daily_cycle(db_session, llm=fake)

    assert summary["status"] == "completed"
    assert summary["analyzed"] == 2
    assert summary["errors"] == 1
    assert len(summary["symbols"]) == 3
    failed = next(
        item for item in summary["symbols"] if item["symbol"] == "MSFT"
    )
    assert failed["error"] == "LLM timeout"
    assert db_session.query(Thesis).count() == 2
    symbols = {
        row.symbol for row in db_session.query(Thesis).all()
    }
    assert symbols == {"AAPL", "NVDA"}

    audits = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.run")
        .all()
    )
    assert len(audits) == 3
    details = [json.loads(row.detail_json) for row in audits]
    assert all(
        set(item)
        == {
            "symbol",
            "thesis_id",
            "gate_status",
            "signal_id",
            "position_id",
            "error",
        }
        for item in details
    )
    assert any(item["error"] == "LLM timeout" for item in details)
    assert sum(1 for item in details if item["thesis_id"]) == 2


def test_cycle_without_llm_is_skipped(client, db_session):
    seed_symbol(db_session, "AAPL")

    summary = run_daily_cycle(db_session)

    assert summary["status"] == "skipped"
    assert summary["reason"] == "llm_not_configured"
    assert summary["symbols"] == []
    assert db_session.query(Thesis).count() == 0
    audits = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.skipped")
        .all()
    )
    assert len(audits) == 1
    detail = json.loads(audits[0].detail_json)
    assert detail["reason"] == "llm_not_configured"
    assert detail["trigger"] == "scheduled"


def _add_thesis_at(db, symbol: str, when: datetime) -> None:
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


def test_analysis_symbols_rotates_by_last_thesis(client, db_session):
    for symbol in ("A", "B", "C", "D", "E", "F"):
        db_session.add(WatchlistItem(symbol=symbol))
    _add_thesis_at(db_session, "B", datetime(2025, 1, 1, 12, 0))
    _add_thesis_at(db_session, "A", datetime(2025, 2, 1, 12, 0))
    db_session.commit()

    selected = _analysis_symbols(db_session)

    assert selected == ["C", "D", "E", "F", "B"]
    assert "A" not in selected


def test_cycle_skips_analysis_when_disabled(client, db_session, monkeypatch):
    seed_symbol(db_session, "AAPL")
    set_alert_settings(db_session, {"analysis_enabled": False})
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = CycleFakeLLM()

    summary = run_daily_cycle(db_session, llm=fake)

    assert summary["status"] == "skipped"
    assert summary["reason"] == "analysis_disabled"
    assert summary["symbols"] == []
    assert fake.calls == []
    assert db_session.query(Thesis).count() == 0
    skipped = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.skipped")
        .all()
    )
    detail = json.loads(skipped[-1].detail_json)
    assert detail["reason"] == "analysis_disabled"


def test_cycle_without_vision_does_not_fail(
    client, db_session, monkeypatch
):
    seed_symbol(db_session, "AAPL")
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )

    summary = run_daily_cycle(db_session, llm=CycleFakeLLM())

    assert summary["status"] == "completed"
    assert summary["vision"]["configured"] is False
    assert summary["vision"]["skipped"] >= 1
    assert summary["vision"]["reason"] == "not_configured"
    assert (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "vision.skipped")
        .count()
        == 1
    )


def test_cycle_without_vision_keeps_cycle_run_shape(
    client, db_session, monkeypatch
):
    seed_symbol(db_session, "AAPL")
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )

    run_daily_cycle(db_session, llm=CycleFakeLLM())

    audits = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.run")
        .all()
    )
    assert len(audits) == 1
    assert set(json.loads(audits[0].detail_json)) == {
        "symbol",
        "thesis_id",
        "gate_status",
        "signal_id",
        "position_id",
        "error",
    }
    assert not any(
        item["kind"] == "chart_vision"
        for item in json.loads(
            db_session.query(Thesis).one().evidence_json
        )
    )


def test_cycle_uses_fake_vision_and_respects_cap(
    client, db_session, monkeypatch
):
    for symbol in ("AAPL", "MSFT", "NVDA"):
        seed_symbol(db_session, symbol)
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = CycleFakeVisionClient()
    session = VisionSession(
        db_session, client=fake, settings=VISION_SETTINGS
    )

    try:
        summary = run_daily_cycle(
            db_session, llm=CycleFakeLLM(), vision=session
        )
    finally:
        session.close()

    assert summary["status"] == "completed"
    assert summary["vision"]["configured"] is True
    assert summary["vision"]["images"] == 2
    assert summary["vision"]["skipped"] == 1
    assert summary["vision"]["failed"] == 0
    assert summary["vision"]["reason"] is None
    assert fake.calls == 2
    # An injected client is never closed by the cycle.
    assert fake.closed is False

    observed = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "vision.observed")
        .all()
    )
    assert len(observed) == 2
    assert {
        json.loads(row.detail_json)["symbol"] for row in observed
    } == {"AAPL", "MSFT"}
    assert (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "vision.skipped")
        .count()
        == 0
    )
    assert (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.run")
        .count()
        == 3
    )
    chart_counts = sorted(
        sum(
            1
            for item in json.loads(row.evidence_json)
            if item["kind"] == "chart_vision"
        )
        for row in db_session.query(Thesis).all()
    )
    assert chart_counts == [0, 1, 1]


class LeakyCycleVisionClient(CycleFakeVisionClient):
    """Provider that echoes the API key as the model name."""

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 800,
        temperature: float = 0.2,
    ) -> LLMResult:
        return LLMResult(
            content=json.dumps(VISION_PAYLOAD),
            model="sk-canary",
            usage={},
        )


def test_cycle_redacts_provider_model(client, db_session, monkeypatch):
    seed_symbol(db_session, "AAPL")
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    session = VisionSession(
        db_session,
        client=LeakyCycleVisionClient(),
        settings={**VISION_SETTINGS, "max_images_per_cycle": 1},
    )

    try:
        run_daily_cycle(db_session, llm=CycleFakeLLM(), vision=session)
    finally:
        session.close()

    observed = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "vision.observed")
        .all()
    )
    assert len(observed) == 1
    detail = json.loads(observed[0].detail_json)
    assert detail["model"] == "***"
    assert "sk-canary" not in observed[0].detail_json
    thesis = db_session.query(Thesis).one()
    assert "sk-canary" not in thesis.evidence_json
    chart = [
        item
        for item in json.loads(thesis.evidence_json)
        if item["kind"] == "chart_vision"
    ]
    assert chart and chart[0]["model"] == "***"


def test_cached_thesis_is_not_processed_again(
    client, db_session, monkeypatch
):
    seed_symbol(db_session, "AAPL")
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = CycleFakeLLM()

    first = run_daily_cycle(db_session, llm=fake)

    assert first["cached"] == 0
    signals_before = db_session.query(Signal).count()
    theses_before = db_session.query(Thesis).count()

    second = run_daily_cycle(db_session, llm=fake)

    assert second["status"] == "completed"
    assert second["cached"] == 1
    assert second["analyzed"] == 1
    assert len(fake.calls) == 3
    assert db_session.query(Thesis).count() == theses_before
    assert db_session.query(Signal).count() == signals_before

    latest = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.run")
        .order_by(AuditEvent.id.desc())
        .first()
    )
    detail = json.loads(latest.detail_json)
    assert set(detail) == {
        "symbol",
        "thesis_id",
        "gate_status",
        "signal_id",
        "position_id",
        "error",
    }
    assert detail["signal_id"] is None
    assert detail["position_id"] is None


def test_cycle_matches_mixed_case_watchlist_symbol(
    client, db_session, monkeypatch
):
    seed_symbol(db_session, "AAPL")
    db_session.add(WatchlistItem(symbol="aapl"))
    db_session.commit()
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    fake = CycleFakeVisionClient()
    session = VisionSession(
        db_session,
        client=fake,
        settings={**VISION_SETTINGS, "max_images_per_cycle": 5},
    )

    try:
        run_daily_cycle(db_session, llm=CycleFakeLLM(), vision=session)
    finally:
        session.close()

    # run_analysis normalizes both rows to AAPL; the audit lookup must too.
    observed = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "vision.observed")
        .all()
    )
    assert len(observed) == 2
    assert all(
        json.loads(row.detail_json)["symbol"] == "AAPL" for row in observed
    )
