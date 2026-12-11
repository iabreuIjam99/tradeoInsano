"""Tests for prompts, the analysis pipeline and the deterministic gate."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from app.analysis.gate import evaluate_thesis
from app.analysis.pipeline import AnalysisError, parse_json_response, run_analysis
from app.llm.client import LLMError, LLMResult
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
    start = date(2024, 1, 1)
    for index in range(days):
        close = 100.0 + index * 0.5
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

    status, _ = evaluate_thesis(thesis, gate_evidence())

    assert status == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [(107.5, "approved"), (107.49, "needs_review")],
)
def test_gate_reward_risk_boundary(target, expected):
    thesis = dict(SYNTHESIS, target=target)

    status, _ = evaluate_thesis(thesis, gate_evidence())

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

    status, _ = evaluate_thesis(thesis, gate_evidence())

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
