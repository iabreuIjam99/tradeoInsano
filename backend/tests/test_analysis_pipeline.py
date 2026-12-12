"""Tests for prompts, the analysis pipeline and the deterministic gate."""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta

import pytest

from app.analysis.gate import evaluate_thesis
from app.analysis.pipeline import AnalysisError, parse_json_response, run_analysis
from app.llm.client import LLMError, LLMResult
from app.models.backtest import BacktestRun
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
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
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.calls: list[list[dict]] = []

    def chat(self, messages: list[dict]) -> LLMResult:
        self.calls.append(messages)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return LLMResult(
            content=str(response),
            model="fake-model",
            usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
            },
        )


def json_text(payload: dict) -> str:
    return json.dumps(payload)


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


def gate_evidence() -> list[dict]:
    return [
        {"kind": "price", "ref": "AAPL@2024-01-01", "detail": "close"},
        {"kind": "indicator", "ref": "rsi14", "detail": "62"},
        {"kind": "observation", "ref": "technical:0", "detail": "SMA"},
        {"kind": "observation", "ref": "news:0", "detail": "headline"},
    ]


def metrics_payload() -> dict:
    return {
        "total_return": 0.12,
        "sharpe": 1.1,
        "max_drawdown": 0.08,
        "n_trades": 12,
    }


def valid_backtest() -> dict:
    segment = {"metrics": metrics_payload()}
    return {
        "metrics": metrics_payload(),
        "is_metrics": metrics_payload(),
        "oos_metrics": metrics_payload(),
        "data_hash": "a" * 64,
        "strategy": "sma_cross",
        "folds": 3,
        "segments": [segment, segment, segment],
        "created_at": datetime.now().isoformat(),
    }


def seed_backtest(
    db, symbol: str = "AAPL", strategies: str = "sma_cross"
) -> BacktestRun:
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
        strategy=strategies,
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


def test_parse_json_response_variants():
    assert parse_json_response('{"a": 1}') == {"a": 1}
    assert parse_json_response('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_response('Aquí está: {"a": 1} fin') == {"a": 1}


def test_parse_json_response_invalid():
    with pytest.raises(ValueError):
        parse_json_response("no hay json")
    with pytest.raises(ValueError):
        parse_json_response("[1, 2, 3]")


def test_parse_json_response_truncated_and_non_string():
    with pytest.raises(ValueError):
        parse_json_response('{"a": 1')
    with pytest.raises(ValueError):
        parse_json_response(None)


def test_parse_json_response_fence_with_trailing_prose():
    text = 'Antes\n```json\n{"a": 1}\n```\nDespués {"b": 2}'

    assert parse_json_response(text) == {"a": 1}


def test_pipeline_runs_three_calls_and_persists(client, db_session):
    seed_market(db_session)
    seed_backtest(db_session)
    SecretsStore(db_session).set("llm.api_key", "sk-canary")
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(SYNTHESIS)]
    )

    result = run_analysis(db_session, "aapl", fake)

    assert len(fake.calls) == 3
    assert all(call[0]["role"] == "system" for call in fake.calls)
    assert result.thesis["action"] == "buy"
    assert result.gate_status == "approved"
    assert len(result.evidence) >= 3
    assert result.usage == {
        "prompt_tokens": 30,
        "completion_tokens": 15,
        "total_tokens": 45,
    }
    assert result.model == "fake-model"
    assert isinstance(result.thesis_id, int)
    assert result.stale is False
    assert result.as_of == date.today().isoformat()
    assert result.backtest is not None
    assert result.backtest["strategy"] == "sma_cross"
    assert result.backtest["data_hash"] == "a" * 64
    assert len(result.context_hash) == 64
    assert "sk-canary" not in json.dumps(fake.calls)
    assert "AAPL" in fake.calls[0][1]["content"]
    assert "Informes de agentes" in fake.calls[2][1]["content"]
    assert "SMA20 > SMA50" in fake.calls[2][1]["content"]
    row = db_session.get(Thesis, result.thesis_id)
    assert row is not None
    assert row.symbol == "AAPL"
    assert row.gate_status == "approved"
    assert row.model == "fake-model"
    assert row.created_at is not None
    assert json.loads(row.evidence_json) == result.evidence
    assert json.loads(row.gate_reasons_json) == result.gate_reasons
    assert json.loads(row.usage_json) == result.usage
    assert "sk-canary" not in json.dumps(
        {
            "thesis": result.thesis,
            "evidence": result.evidence,
            "agents": result.agent_outputs,
        }
    )


def test_gate_low_confidence_rejected():
    thesis = dict(SYNTHESIS, confidence=0.4)

    status, reasons = evaluate_thesis(thesis, gate_evidence())

    assert status == "rejected"
    assert any("Confianza" in reason for reason in reasons)


def test_gate_low_reward_risk_needs_review():
    thesis = dict(SYNTHESIS, target=106.0)

    status, reasons = evaluate_thesis(thesis, gate_evidence())

    assert status == "needs_review"
    assert any("R:R" in reason for reason in reasons)


def test_gate_hold_is_not_applicable():
    thesis = dict(SYNTHESIS, action="hold")

    status, reasons = evaluate_thesis(thesis, gate_evidence())

    assert status == "not_applicable"
    assert reasons


def test_gate_invalid_prices_rejected():
    thesis = dict(SYNTHESIS, stop=100.0)

    status, _ = evaluate_thesis(thesis, gate_evidence())

    assert status == "rejected"


@pytest.mark.parametrize(
    ("confidence", "expected"),
    [
        (0.49, "rejected"),
        (0.5, "needs_review"),
        (0.59, "needs_review"),
        (0.6, "approved"),
        (1.0, "approved"),
        (1.01, "rejected"),
    ],
)
def test_gate_confidence_thresholds(confidence, expected):
    thesis = dict(SYNTHESIS, confidence=confidence)

    status, _ = evaluate_thesis(
        thesis, gate_evidence(), backtest=valid_backtest()
    )

    assert status == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [(107.5, "approved"), (107.49, "needs_review")],
)
def test_gate_reward_risk_boundary(target, expected):
    thesis = dict(SYNTHESIS, target=target)

    status, _ = evaluate_thesis(
        thesis, gate_evidence(), backtest=valid_backtest()
    )

    assert status == expected


def test_gate_less_than_three_evidence_rejected():
    status, reasons = evaluate_thesis(SYNTHESIS, gate_evidence()[:2])

    assert status == "rejected"
    assert any("Evidencia" in reason for reason in reasons)


def test_gate_missing_role_observations_needs_review():
    evidence = [
        {"kind": "price", "ref": "AAPL@x", "detail": "close"},
        {"kind": "indicator", "ref": "rsi14", "detail": "62"},
        {"kind": "observation", "ref": "technical:SMA", "detail": "SMA"},
    ]

    status, reasons = evaluate_thesis(SYNTHESIS, evidence)

    assert status == "needs_review"
    assert any("noticias" in reason for reason in reasons)


def test_gate_avoid_is_not_applicable():
    status, _ = evaluate_thesis(
        dict(SYNTHESIS, action="avoid"), gate_evidence()
    )

    assert status == "not_applicable"


@pytest.mark.parametrize(
    ("horizon", "expected"),
    [
        (5, "approved"),
        (120, "approved"),
        (4, "rejected"),
        (121, "rejected"),
        (30.5, "rejected"),
    ],
)
def test_gate_horizon_boundaries(horizon, expected):
    thesis = dict(SYNTHESIS, horizon_days=horizon)

    status, _ = evaluate_thesis(
        thesis, gate_evidence(), backtest=valid_backtest()
    )

    assert status == expected


def test_invalid_role_json_raises_without_persisting(client, db_session):
    seed_market(db_session)
    fake = FakeLLM(["not json", json_text(NEWS), json_text(SYNTHESIS)])

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_invalid_thesis_schema_raises_without_persisting(client, db_session):
    seed_market(db_session)
    bad = dict(SYNTHESIS, horizon_days=500)
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(bad)]
    )

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_llm_error_becomes_analysis_error(client, db_session):
    seed_market(db_session)
    fake = FakeLLM([LLMError("boom")])

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_evidence_is_deduplicated_and_includes_price_and_news(
    client, db_session
):
    seed_market(db_session)
    duplicate_obs = dict(TECHNICAL, observations=["dup", "dup"])
    fake = FakeLLM(
        [json_text(duplicate_obs), json_text(NEWS), json_text(SYNTHESIS)]
    )

    result = run_analysis(db_session, "AAPL", fake)

    keys = [(item["kind"], item["ref"]) for item in result.evidence]
    assert len(keys) == len(set(keys))
    assert any(item["kind"] == "price" for item in result.evidence)
    assert any(item["kind"] == "news" for item in result.evidence)
    assert len(result.evidence) >= 3


def test_invalid_stance_type_raises_without_persisting(client, db_session):
    seed_market(db_session)
    bad = dict(TECHNICAL, stance={})
    fake = FakeLLM([json_text(bad), json_text(NEWS), json_text(SYNTHESIS)])

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_invalid_action_type_raises_without_persisting(client, db_session):
    seed_market(db_session)
    bad = dict(SYNTHESIS, action=["buy"])
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(bad)]
    )

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_overflowing_numeric_raises_analysis_error(client, db_session):
    seed_market(db_session)
    bad = dict(SYNTHESIS, horizon_days=10**1000)
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(bad)]
    )

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_hold_negative_price_raises(client, db_session):
    seed_market(db_session)
    bad = dict(SYNTHESIS, action="hold", entry=-1.0)
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(bad)]
    )

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake)

    assert db_session.query(Thesis).count() == 0


def test_hold_zero_prices_is_not_applicable(client, db_session):
    seed_market(db_session)
    hold = dict(
        SYNTHESIS, action="hold", entry=0.0, stop=0.0, target=0.0
    )
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(hold)]
    )

    result = run_analysis(db_session, "AAPL", fake)

    assert result.gate_status == "not_applicable"


@pytest.mark.parametrize("observations", [[], ["", "   "]])
def test_empty_or_blank_observations_need_review(
    client, db_session, observations
):
    seed_market(db_session)
    seed_backtest(db_session)
    technical = dict(TECHNICAL, observations=observations)
    news = dict(NEWS, observations=observations)
    fake = FakeLLM(
        [
            json_text(technical),
            json_text(news),
            json_text(SYNTHESIS),
        ]
    )

    result = run_analysis(db_session, "AAPL", fake)

    assert result.gate_status == "needs_review"
    assert not any(
        item["kind"] == "observation" for item in result.evidence
    )


def market_context(**overrides) -> dict:
    context = {
        "symbol": "AAPL",
        "stale": False,
        "reference_close": 100.0,
        "atr14": 1.0,
    }
    context.update(overrides)
    return context


def test_gate_approved_with_anchored_context_and_backtest():
    status, reasons = evaluate_thesis(
        SYNTHESIS,
        gate_evidence(),
        context=market_context(),
        backtest=valid_backtest(),
    )

    assert status == "approved", reasons


def test_gate_insufficient_backtest_needs_review():
    backtest = copy.deepcopy(valid_backtest())
    backtest["metrics"]["n_trades"] = 0
    status, reasons = evaluate_thesis(
        SYNTHESIS,
        gate_evidence(),
        context=market_context(),
        backtest=backtest,
    )
    assert status == "needs_review"
    assert any("Backtest insuficiente" in reason for reason in reasons)

    one_fold = copy.deepcopy(valid_backtest())
    one_fold["segments"] = one_fold["segments"][:1]
    status, reasons = evaluate_thesis(
        SYNTHESIS,
        gate_evidence(),
        context=market_context(),
        backtest=one_fold,
    )
    assert status == "needs_review"
    assert any("Backtest insuficiente" in reason for reason in reasons)

    old = copy.deepcopy(valid_backtest())
    old["created_at"] = (
        datetime.now() - timedelta(days=40)
    ).isoformat()
    status, reasons = evaluate_thesis(
        SYNTHESIS,
        gate_evidence(),
        context=market_context(),
        backtest=old,
    )
    assert status == "needs_review"


def test_gate_far_entry_and_micro_stop_rejected():
    thesis = dict(
        SYNTHESIS, entry=1000.0, stop=999.99, target=1000.015
    )

    status, reasons = evaluate_thesis(
        thesis,
        gate_evidence(),
        context=market_context(),
        backtest=valid_backtest(),
    )

    assert status == "rejected"
    assert any("±10%" in reason for reason in reasons)
    assert any("Stop demasiado cerca" in reason for reason in reasons)


def test_gate_micro_stop_below_atr_rejected():
    thesis = dict(SYNTHESIS, entry=100.0, stop=99.9, target=110.0)

    status, reasons = evaluate_thesis(
        thesis,
        gate_evidence(),
        context=market_context(atr14=2.0),
        backtest=valid_backtest(),
    )

    assert status == "rejected"
    assert any("Stop demasiado cerca" in reason for reason in reasons)


def test_gate_absurd_target_rejected():
    thesis = dict(SYNTHESIS, entry=100.0, stop=95.0, target=200.0)

    status, reasons = evaluate_thesis(
        thesis,
        gate_evidence(),
        context=market_context(),
        backtest=valid_backtest(),
    )

    assert status == "rejected"
    assert any("Objetivo fuera de rango" in reason for reason in reasons)


def test_gate_bearish_agents_need_review():
    agents = {
        "technical": {"stance": "bearish"},
        "news": {"stance": "bearish"},
    }

    status, reasons = evaluate_thesis(
        SYNTHESIS,
        gate_evidence(),
        context=market_context(),
        agents=agents,
        backtest=valid_backtest(),
    )

    assert status == "needs_review"
    assert "Agentes en contra" in reasons


def test_gate_stale_context_rejected():
    status, reasons = evaluate_thesis(
        SYNTHESIS,
        gate_evidence(),
        context=market_context(stale=True),
        backtest=valid_backtest(),
    )

    assert status == "rejected"
    assert reasons == ["Datos stale"]


def test_pipeline_without_backtest_needs_review(client, db_session):
    seed_market(db_session)
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(SYNTHESIS)]
    )

    result = run_analysis(db_session, "AAPL", fake)

    assert result.gate_status == "needs_review"
    assert "Sin backtest" in result.gate_reasons
    assert result.backtest is None
    row = db_session.get(Thesis, result.thesis_id)
    assert row is not None
    assert row.backtest_run_id is None
    assert row.backtest_metrics_json is None


def test_pipeline_uses_symbol_backtest(client, db_session):
    seed_market(db_session)
    seed_backtest(db_session)
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(SYNTHESIS)]
    )

    result = run_analysis(db_session, "AAPL", fake)

    assert result.gate_status == "approved"
    assert result.backtest is not None
    row = db_session.get(Thesis, result.thesis_id)
    assert row is not None
    assert row.backtest_run_id is not None
    stored = json.loads(row.backtest_metrics_json)
    assert set(stored) == {
        "metrics",
        "is_metrics",
        "oos_metrics",
        "data_hash",
        "strategy",
        "segments",
        "n_trials",
        "folds_kind",
        "created_at",
    }
    assert stored["metrics"]["sharpe"] == 1.1


def test_pipeline_explicit_backtest_from_other_symbol_needs_review(
    client, db_session
):
    seed_market(db_session)
    other = seed_backtest(db_session, symbol="MSFT")
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(SYNTHESIS)]
    )

    result = run_analysis(
        db_session, "AAPL", fake, backtest_run_id=other.id
    )

    assert result.gate_status == "needs_review"
    assert "Sin backtest" in result.gate_reasons
    assert result.backtest is None


def test_pipeline_backtest_without_folds_needs_review(client, db_session):
    seed_market(db_session)
    row = seed_backtest(db_session)
    row.segments_json = "[]"
    db_session.commit()
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(SYNTHESIS)]
    )

    result = run_analysis(db_session, "AAPL", fake)

    assert result.gate_status == "needs_review"
    assert any(
        "Backtest insuficiente" in reason
        for reason in result.gate_reasons
    )


def test_pipeline_missing_explicit_backtest_raises(client, db_session):
    seed_market(db_session)
    fake = FakeLLM(
        [json_text(TECHNICAL), json_text(NEWS), json_text(SYNTHESIS)]
    )

    with pytest.raises(AnalysisError):
        run_analysis(db_session, "AAPL", fake, backtest_run_id=9999)

    assert db_session.query(Thesis).count() == 0


def test_cache_bypassed_for_explicit_backtest(client, db_session):
    seed_market(db_session)
    first_bt = seed_backtest(db_session)
    second_bt = seed_backtest(db_session)
    fake = FakeLLM(
        [
            json_text(TECHNICAL),
            json_text(NEWS),
            json_text(SYNTHESIS),
            json_text(TECHNICAL),
            json_text(NEWS),
            json_text(SYNTHESIS),
        ]
    )

    first = run_analysis(
        db_session, "AAPL", fake, backtest_run_id=first_bt.id
    )
    second = run_analysis(
        db_session, "AAPL", fake, backtest_run_id=second_bt.id
    )

    assert first.cached is False
    assert second.cached is False
    assert len(fake.calls) == 6
    assert (
        db_session.get(Thesis, first.thesis_id).backtest_run_id
        == first_bt.id
    )
    assert (
        db_session.get(Thesis, second.thesis_id).backtest_run_id
        == second_bt.id
    )
    assert db_session.query(Thesis).count() == 2


def test_cache_bypassed_when_vision_is_required(client, db_session):
    seed_market(db_session)
    fake = FakeLLM(
        [
            json_text(TECHNICAL),
            json_text(NEWS),
            json_text(SYNTHESIS),
            json_text(TECHNICAL),
            json_text(NEWS),
            json_text(SYNTHESIS),
        ]
    )
    first = run_analysis(db_session, "AAPL", fake)
    assert first.cached is False

    def vision(db, symbol: str) -> dict:
        return {
            "status": "ok",
            "symbol": symbol,
            "as_of": date.today().isoformat(),
            "image_hash": "b" * 64,
            "model": "fake-vision",
            "summary": "Canal alcista con soporte en la EMA20.",
        }

    second = run_analysis(
        db_session,
        "AAPL",
        fake,
        vision=vision,
        vision_required=True,
    )

    assert second.cached is False
    assert len(fake.calls) == 6
    assert any(
        item["kind"] == "chart_vision" for item in second.evidence
    )
    assert db_session.query(Thesis).count() == 2
