"""Tests for the optional chart-vision service and the pure-Python PNG."""

from __future__ import annotations

import base64
import json
import zlib
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.analysis.gate import evaluate_thesis
from app.analysis.pipeline import run_analysis
from app.analytics.charts import render_chart_png
from app.analytics.indicators import compute_indicators
from app.api.analysis import get_llm, get_vision_session
from app.llm.client import LLMError, LLMResult
from app.models.audit import AuditEvent
from app.models.bar import Bar
from app.models.chart_observation import ChartObservation
from app.models.instrument import Instrument
from app.services.secrets_store import SecretsStore
from app.vision.service import (
    VisionSession,
    get_vision_settings,
    observe_chart,
    vision_client_from_settings,
    vision_evidence,
)

SETTINGS = {
    "enabled": True,
    "provider": "openai",
    "base_url": "https://api.example.com/v1",
    "model": "vision-x",
    "api_key": "sk-canary",
    "max_images_per_cycle": 3,
    "timeout_seconds": 60,
    "supports_images": True,
    "gate_required": False,
    "cache_days": 7,
}

VISION_PAYLOAD = {
    "summary": "Canal alcista con soporte en la EMA20.",
    "observations": ["EMA20 > EMA50", "Volumen creciente"],
    "risks": ["RSI cerca de sobrecompra"],
    "confidence": 0.72,
}


def make_bars(
    days: int = 120, start_price: float = 100.0
) -> list[dict]:
    start = date(2025, 1, 1)
    rows = []
    for index in range(days):
        close = start_price + index * 0.4
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": close - 0.3,
                "high": close + 1.2,
                "low": close - 1.1,
                "close": close,
                "volume": 1_000_000 + index * 1000,
            }
        )
    return rows


def seed_bars(
    db,
    symbol: str,
    days: int = 60,
    start_price: float = 100.0,
) -> None:
    start = date(2025, 1, 1)
    for index in range(days):
        close = start_price + index * 0.5
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=close - 0.2,
                high=close + 0.8,
                low=close - 1.0,
                close=close,
                volume=1_000 + index,
            )
        )
    db.commit()


def configure(store: SecretsStore, **overrides) -> None:
    values = {
        "enabled": "1",
        "provider": "openai",
        "base_url": "https://api.example.com/v1",
        "model": "vision-x",
        "api_key": "sk-canary",
        "supports_images": "1",
        "max_images_per_cycle": "3",
        "timeout_seconds": "60",
        "gate_required": "0",
        "cache_days": "7",
    }
    values.update({key: str(value) for key, value in overrides.items()})
    for key, value in values.items():
        store.set(f"vision.{key}", value)


def vision_json(payload: dict | None = None) -> str:
    return json.dumps(payload or VISION_PAYLOAD)


class FakeVisionClient:
    """Duck-typed stand-in for ``LLMClient``; records every call."""

    def __init__(self, responses: list[object] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls = 0
        self.messages: list[list[dict]] = []
        self.closed = False
        self.model = "fake-vision"

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 800,
        temperature: float = 0.2,
    ) -> LLMResult:
        self.calls += 1
        self.messages.append(messages)
        response: object
        if self.responses:
            response = self.responses.pop(0)
        else:
            response = LLMResult(
                content=vision_json(),
                model="fake-vision",
                usage={
                    "prompt_tokens": 120,
                    "completion_tokens": 40,
                    "total_tokens": 160,
                },
            )
        if isinstance(response, Exception):
            raise response
        return response  # type: ignore[return-value]

    def close(self) -> None:
        self.closed = True


@pytest.fixture()
def bars() -> list[dict]:
    return make_bars()


@pytest.fixture()
def png_bytes(bars: list[dict]) -> bytes:
    return render_chart_png("AAPL", bars, compute_indicators(bars))


@pytest.fixture()
def fake_vision_client() -> FakeVisionClient:
    return FakeVisionClient()


def png_chunks(png: bytes):
    offset = 8
    while offset < len(png):
        length = int.from_bytes(png[offset : offset + 4], "big")
        tag = png[offset + 4 : offset + 8]
        payload = png[offset + 8 : offset + 8 + length]
        crc = int.from_bytes(
            png[offset + 8 + length : offset + 12 + length], "big"
        )
        assert crc == zlib.crc32(tag + payload) & 0xFFFFFFFF
        yield tag, payload
        offset += 12 + length


# ---------------------------------------------------------------------------
# PNG renderer
# ---------------------------------------------------------------------------


def test_png_has_signature_and_ihdr(bars):
    png = render_chart_png("AAPL", bars, {"trend": "up", "rsi14": 55})

    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert png[12:16] == b"IHDR"
    assert int.from_bytes(png[16:20], "big") == 1200
    assert int.from_bytes(png[20:24], "big") == 700


def test_png_is_valid_rgba_with_filter_zero(png_bytes):
    chunks = list(png_chunks(png_bytes))
    tags = [tag for tag, _ in chunks]

    assert tags == [b"IHDR", b"IDAT", b"IEND"]
    ihdr = chunks[0][1]
    assert ihdr[8] == 8  # bit depth
    assert ihdr[9] == 6  # color type RGBA
    raw = zlib.decompress(chunks[1][1])
    stride = 1 + 1200 * 4
    assert len(raw) == 700 * stride
    assert all(raw[row * stride] == 0 for row in range(700))


def test_png_requires_bars():
    with pytest.raises(ValueError, match="No bars to render"):
        render_chart_png("AAPL", [], {})


def test_png_changes_with_price_data(bars):
    other = make_bars(days=90)

    assert render_chart_png("AAPL", bars, {}) != render_chart_png(
        "AAPL", other, {}
    )


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def test_vision_settings_defaults(db_session):
    settings = get_vision_settings(db_session)

    assert settings == {
        "enabled": False,
        "provider": None,
        "base_url": None,
        "model": None,
        "api_key": None,
        "max_images_per_cycle": 3,
        "timeout_seconds": 60,
        "supports_images": True,
        "gate_required": False,
        "cache_days": 7,
        "configured": False,
    }


def test_vision_settings_clamp_ranges(db_session):
    configure(
        SecretsStore(db_session),
        max_images_per_cycle="99",
        timeout_seconds="1",
        cache_days="99",
    )

    settings = get_vision_settings(db_session)

    assert settings["max_images_per_cycle"] == 10
    assert settings["timeout_seconds"] == 5
    assert settings["cache_days"] == 30
    assert settings["configured"] is True


def test_vision_settings_ollama_needs_no_key(db_session):
    store = SecretsStore(db_session)
    configure(store, provider="ollama")
    store.delete("vision.api_key")

    settings = get_vision_settings(db_session)

    assert settings["provider"] == "ollama"
    assert settings["api_key"] is None
    assert settings["configured"] is True


def test_vision_client_none_when_unconfigured(db_session):
    assert vision_client_from_settings(db_session) is None


def test_vision_client_built_from_settings(db_session):
    configure(SecretsStore(db_session), timeout_seconds="12")

    client = vision_client_from_settings(db_session)

    assert client is not None
    assert client.base_url == "https://api.example.com/v1"
    assert client.model == "vision-x"
    assert client.timeout == 12.0
    client.close()


# ---------------------------------------------------------------------------
# observe_chart
# ---------------------------------------------------------------------------


def test_vision_skipped_without_config(db_session):
    result = observe_chart(db_session, "AAPL", client=None)

    assert result["status"] == "skipped"
    assert result["reason"] == "not_configured"


def test_vision_skipped_without_bars(db_session, fake_vision_client):
    result = observe_chart(db_session, "AAPL", fake_vision_client)

    assert result["status"] == "skipped"
    assert result["reason"] == "no_data"
    assert fake_vision_client.calls == 0


def test_vision_cache_avoids_second_call(
    db_session, fake_vision_client, png_bytes
):
    first = observe_chart(
        db_session, "AAPL", fake_vision_client, image=png_bytes
    )
    second = observe_chart(
        db_session, "AAPL", fake_vision_client, image=png_bytes
    )

    assert first["status"] == "ok"
    assert second["status"] == "cached"
    assert fake_vision_client.calls == 1
    assert db_session.query(ChartObservation).count() == 1


def test_supports_images_false_never_sends_image(
    db_session, fake_vision_client, png_bytes
):
    result = observe_chart(
        db_session,
        "AAPL",
        fake_vision_client,
        settings={"supports_images": False},
        image=png_bytes,
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "model_without_vision"
    assert fake_vision_client.calls == 0
    assert fake_vision_client.messages == []


def test_observe_chart_sends_png_data_url(
    db_session, fake_vision_client, png_bytes
):
    result = observe_chart(
        db_session,
        "AAPL",
        fake_vision_client,
        settings=SETTINGS,
        image=png_bytes,
    )

    assert result["status"] == "ok"
    messages = fake_vision_client.messages[0]
    content = messages[1]["content"]
    image_part = next(
        part for part in content if part["type"] == "image_url"
    )
    url = image_part["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == png_bytes


def test_observe_chart_parses_json_and_stores_usage(
    db_session, fake_vision_client, png_bytes
):
    result = observe_chart(
        db_session,
        "AAPL",
        fake_vision_client,
        settings=SETTINGS,
        image=png_bytes,
    )

    row = db_session.query(ChartObservation).one()
    assert result["status"] == "ok"
    assert result["summary"] == VISION_PAYLOAD["summary"]
    assert json.loads(result["observation"])["confidence"] == 0.72
    assert result["image_hash"] == row.image_hash
    assert row.symbol == "AAPL"
    assert row.summary == VISION_PAYLOAD["summary"]
    assert json.loads(row.usage_json) == {
        "prompt_tokens": 120,
        "completion_tokens": 40,
        "total_tokens": 160,
    }
    assert "sk-canary" not in row.observation
    assert "sk-canary" not in row.usage_json


def test_observe_chart_uses_bars_from_db(
    db_session, fake_vision_client
):
    seed_bars(db_session, "AAPL", days=60)

    result = observe_chart(
        db_session, "aapl", fake_vision_client, settings=SETTINGS
    )

    assert result["status"] == "ok"
    assert result["as_of"] == "2025-03-01"
    assert result["symbol"] == "AAPL"
    assert result["image_hash"]


def test_observe_chart_plain_text_fallback(db_session, png_bytes):
    long_text = "x" * 1200
    fake = FakeVisionClient(
        [LLMResult(content=long_text, model="fake", usage={})]
    )

    result = observe_chart(
        db_session, "AAPL", fake, settings=SETTINGS, image=png_bytes
    )

    assert result["status"] == "ok"
    assert result["summary"] == "x" * 800
    assert result["observation"] == "x" * 800


def test_observe_chart_failure_is_sanitized_and_never_raises(
    db_session, png_bytes
):
    fake = FakeVisionClient([LLMError("LLM auth")])

    result = observe_chart(
        db_session, "AAPL", fake, settings=SETTINGS, image=png_bytes
    )

    assert result["status"] == "failed"
    assert result["reason"] == "LLM auth"
    assert "sk-canary" not in json.dumps(result)


def test_observe_chart_redacts_key_from_model_text(
    db_session, png_bytes
):
    payload = {**VISION_PAYLOAD, "summary": "token sk-canary filtrado"}
    fake = FakeVisionClient(
        [
            LLMResult(
                content=json.dumps(payload),
                model="fake",
                usage={},
            )
        ]
    )

    result = observe_chart(
        db_session, "AAPL", fake, settings=SETTINGS, image=png_bytes
    )

    row = db_session.query(ChartObservation).one()
    assert result["status"] == "ok"
    assert "sk-canary" not in json.dumps(result)
    assert "sk-canary" not in row.summary
    assert "sk-canary" not in row.observation


def test_observe_chart_redacts_key_from_model(
    db_session, png_bytes
):
    fake = FakeVisionClient(
        [
            LLMResult(
                content=vision_json(),
                model="sk-canary",
                usage={},
            )
        ]
    )

    result = observe_chart(
        db_session, "AAPL", fake, settings=SETTINGS, image=png_bytes
    )

    row = db_session.query(ChartObservation).one()
    evidence = vision_evidence(result, "AAPL")
    assert result["status"] == "ok"
    assert result["model"] == "***"
    assert "sk-canary" not in json.dumps(result)
    assert "sk-canary" not in row.model
    assert evidence is not None
    assert evidence["model"] == "***"
    assert "sk-canary" not in json.dumps(evidence)


def test_observe_chart_unexpected_error_is_sanitized(
    db_session, png_bytes
):
    fake = FakeVisionClient([RuntimeError("boom sk-canary")])

    result = observe_chart(
        db_session, "AAPL", fake, settings=SETTINGS, image=png_bytes
    )

    assert result["status"] == "failed"
    assert "sk-canary" not in json.dumps(result)


def test_observe_chart_cache_days_zero_disables_cache(
    db_session, fake_vision_client, png_bytes
):
    settings = {**SETTINGS, "cache_days": 0}

    first = observe_chart(
        db_session, "AAPL", fake_vision_client, settings=settings,
        image=png_bytes,
    )
    second = observe_chart(
        db_session, "AAPL", fake_vision_client, settings=settings,
        image=png_bytes,
    )

    assert first["status"] == "ok"
    assert second["status"] == "ok"
    assert fake_vision_client.calls == 2
    assert db_session.query(ChartObservation).count() == 0


def test_cache_key_includes_symbol_for_identical_images(
    db_session, png_bytes
):
    payload_aapl = {**VISION_PAYLOAD, "summary": "Lectura de AAPL"}
    payload_msft = {**VISION_PAYLOAD, "summary": "Lectura de MSFT"}
    fake = FakeVisionClient(
        [
            LLMResult(
                content=json.dumps(payload_aapl), model="fake", usage={}
            ),
            LLMResult(
                content=json.dumps(payload_msft), model="fake", usage={}
            ),
        ]
    )

    first = observe_chart(
        db_session, "AAPL", fake, settings=SETTINGS, image=png_bytes
    )
    second = observe_chart(
        db_session, "MSFT", fake, settings=SETTINGS, image=png_bytes
    )

    assert first["status"] == "ok"
    assert second["status"] == "ok"
    assert first["summary"] == "Lectura de AAPL"
    assert second["summary"] == "Lectura de MSFT"
    assert fake.calls == 2
    rows = db_session.query(ChartObservation).all()
    assert len(rows) == 2
    assert {row.symbol for row in rows} == {"AAPL", "MSFT"}


def test_cache_write_failure_keeps_caller_transaction(
    db_session, fake_vision_client, png_bytes, monkeypatch
):
    pending = Bar(
        symbol="PEND",
        date=date(2024, 1, 1),
        open=1.0,
        high=1.0,
        low=1.0,
        close=1.0,
        volume=1,
    )
    db_session.add(pending)

    def fail_cache(*args, **kwargs):
        raise SQLAlchemyError("cache down")

    monkeypatch.setattr(
        "app.vision.service._cache_store", fail_cache
    )

    result = observe_chart(
        db_session,
        "AAPL",
        fake_vision_client,
        settings=SETTINGS,
        image=png_bytes,
    )

    assert result["status"] == "ok"
    assert pending in db_session.new


def test_observe_chart_expired_cache_is_refreshed(
    db_session, fake_vision_client, png_bytes
):
    first = observe_chart(
        db_session, "AAPL", fake_vision_client, settings=SETTINGS,
        image=png_bytes,
    )
    row = db_session.query(ChartObservation).one()
    row.created_at = datetime.now(UTC) - timedelta(days=30)
    db_session.commit()

    second = observe_chart(
        db_session, "AAPL", fake_vision_client, settings=SETTINGS,
        image=png_bytes,
    )

    assert first["status"] == "ok"
    assert second["status"] == "ok"
    assert fake_vision_client.calls == 2
    assert db_session.query(ChartObservation).count() == 1


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------


def test_vision_evidence_shape(db_session, fake_vision_client, png_bytes):
    result = observe_chart(
        db_session, "AAPL", fake_vision_client, settings=SETTINGS,
        image=png_bytes,
    )

    evidence = vision_evidence(result, "AAPL")

    assert evidence == {
        "kind": "chart_vision",
        "ref": f"AAPL@{result['as_of']}",
        "detail": VISION_PAYLOAD["summary"],
        "model": "fake-vision",
        "image_hash": result["image_hash"],
    }


@pytest.mark.parametrize(
    "result",
    [
        {"status": "failed", "reason": "LLM timeout"},
        {"status": "skipped", "reason": "not_configured"},
        {"status": "ok"},
    ],
)
def test_vision_evidence_none_without_usable_result(result):
    assert vision_evidence(result, "AAPL") is None


# ---------------------------------------------------------------------------
# VisionSession
# ---------------------------------------------------------------------------


def test_vision_session_respects_image_cap(db_session):
    for symbol, base, days in (
        ("AAA", 100.0, 60),
        ("BBB", 200.0, 55),
        ("CCC", 300.0, 50),
    ):
        seed_bars(db_session, symbol, days=days, start_price=base)
    fake = FakeVisionClient()
    settings = {**SETTINGS, "max_images_per_cycle": 2}

    session = VisionSession(db_session, client=fake, settings=settings)
    results = [session.observe(db_session, s) for s in ("AAA", "BBB", "CCC")]
    session.close()

    assert [item["status"] for item in results] == [
        "ok",
        "ok",
        "skipped",
    ]
    assert results[2]["reason"] == "cycle_limit"
    assert fake.calls == 2
    assert session.stats == {
        "configured": True,
        "images": 2,
        "cached": 0,
        "skipped": 1,
        "failed": 0,
        "limit": 2,
    }


def test_vision_session_cap_counts_failed_attempts(db_session):
    for symbol, base, days in (
        ("AAA", 100.0, 60),
        ("BBB", 200.0, 55),
        ("CCC", 300.0, 50),
    ):
        seed_bars(db_session, symbol, days=days, start_price=base)
    fake = FakeVisionClient(
        [
            LLMError("LLM timeout"),
            LLMError("LLM timeout"),
            LLMError("LLM timeout"),
        ]
    )
    settings = {**SETTINGS, "max_images_per_cycle": 2}

    session = VisionSession(db_session, client=fake, settings=settings)
    results = [session.observe(db_session, s) for s in ("AAA", "BBB", "CCC")]
    stats = session.stats
    session.close()

    assert [item["status"] for item in results] == [
        "failed",
        "failed",
        "skipped",
    ]
    assert results[2]["reason"] == "cycle_limit"
    assert fake.calls == 2
    assert stats["images"] == 2
    assert stats["failed"] == 2
    assert stats["skipped"] == 1


def test_vision_session_builds_client_from_settings_override(
    db_session, monkeypatch
):
    seed_bars(db_session, "AAPL")
    built: list = []

    class SettingsClient:
        def __init__(
            self,
            base_url: str,
            api_key: str,
            model: str,
            timeout: float = 60.0,
        ) -> None:
            self.base_url = base_url
            self.api_key = api_key
            self.model = model
            self.timeout = timeout
            self.calls = 0
            self.closed = False
            built.append(self)

        def chat(self, messages, *, max_tokens=800, temperature=0.2):
            self.calls += 1
            return LLMResult(
                content=json.dumps(VISION_PAYLOAD),
                model="settings-vision",
                usage={},
            )

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(
        "app.vision.service.LLMClient", SettingsClient
    )

    session = VisionSession(db_session, settings=SETTINGS)
    result = session.observe(db_session, "AAPL")
    session.close()

    assert session.stats["configured"] is True
    assert result["status"] == "ok"
    assert result["model"] == "settings-vision"
    assert built and built[0].model == "vision-x"
    assert built[0].base_url == SETTINGS["base_url"]
    assert built[0].closed is True


def test_vision_session_cache_does_not_consume_cap(db_session):
    seed_bars(db_session, "AAPL")
    fake = FakeVisionClient()
    settings = {**SETTINGS, "max_images_per_cycle": 1}

    with VisionSession(db_session, client=fake, settings=settings) as session:
        first = session.observe(db_session, "AAPL")
        second = session.observe(db_session, "AAPL")
        stats = dict(session.stats)

    assert first["status"] == "ok"
    assert second["status"] == "cached"
    assert fake.calls == 1
    assert stats["images"] == 1
    assert stats["cached"] == 1
    assert fake.closed is False


def test_vision_session_prompt_includes_indicators(db_session):
    seed_bars(db_session, "AAPL", days=60)
    fake = FakeVisionClient()

    with VisionSession(db_session, client=fake, settings=SETTINGS) as session:
        result = session.observe(db_session, "AAPL")

    assert result["status"] == "ok"
    assert fake.calls == 1
    user_content = fake.messages[0][1]["content"]
    prompt = next(
        part["text"]
        for part in user_content
        if isinstance(part, dict) and part.get("type") == "text"
    )
    # The session supplies the image, so it must also forward the indicators
    # it already computed instead of sending an empty ``{}``.
    assert "Indicadores: {}" not in prompt
    assert '"rsi14": 100.0' in prompt
    assert '"trend": "unknown"' in prompt
    assert "Última vela: 2025-03-01" in prompt


def test_vision_session_unconfigured_reports_skipped(db_session):
    session = VisionSession(db_session)
    result = session.observe(db_session, "AAPL")
    session.close()

    assert result["status"] == "skipped"
    assert result["reason"] == "not_configured"
    assert session.stats["configured"] is False
    assert session.stats["skipped"] == 1


# ---------------------------------------------------------------------------
# Settings API (F6 task 2)
# ---------------------------------------------------------------------------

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


def _auth(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def seed_pipeline_market(
    db, symbol: str = "AAPL", days: int = 120
) -> None:
    """Fresh bars so the gate sees non-stale context."""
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
    db.commit()


class FakePipelineLLM:
    """Deterministic three-call LLM for the analysis pipeline."""

    def __init__(self) -> None:
        self.calls: list[list[dict]] = []
        self.closed = False
        self._responses: list[dict] = [TECHNICAL, NEWS, SYNTHESIS]

    def chat(self, messages: list[dict]) -> LLMResult:
        self.calls.append(messages)
        payload = (
            self._responses.pop(0) if self._responses else SYNTHESIS
        )
        return LLMResult(
            content=json.dumps(payload),
            model="fake-main",
            usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
            },
        )

    def close(self) -> None:
        self.closed = True


@pytest.fixture()
def fake_llm() -> FakePipelineLLM:
    return FakePipelineLLM()


def vision_ok(**overrides) -> dict:
    payload = {
        "status": "ok",
        "symbol": "AAPL",
        "summary": "Canal alcista con soporte en la EMA20.",
        "observation": "{}",
        "as_of": "2025-01-05",
        "image_hash": "a" * 64,
        "model": "fake-vision",
    }
    payload.update(overrides)
    return payload


def test_vision_settings_masked(client):
    auth = _auth(client)
    client.put(
        "/api/settings/vision",
        headers=auth,
        json={
            "enabled": True,
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "vision-x",
            "api_key": "sk-vision-1234",
            "supports_images": True,
        },
    )

    body = client.get("/api/settings/vision", headers=auth).json()

    assert body["api_key_masked"] == "••••1234"
    assert body["api_key_set"] is True
    assert "sk-vision" not in str(body)
    assert body["configured"] is True
    assert body["enabled"] is True
    assert body["provider"] == "openai"
    assert body["base_url"] == "https://api.example.com/v1"
    assert body["model"] == "vision-x"
    assert body["supports_images"] is True


def test_vision_settings_defaults_and_auth(client):
    assert client.get("/api/settings/vision").status_code == 401

    auth = _auth(client)
    body = client.get("/api/settings/vision", headers=auth).json()

    assert body["configured"] is False
    assert body["enabled"] is False
    assert body["api_key_masked"] == "••••"
    assert body["api_key_set"] is False
    assert body["max_images_per_cycle"] == 3
    assert body["timeout_seconds"] == 60
    assert body["cache_days"] == 7
    assert body["gate_required"] is False


def test_vision_settings_partial_put_keeps_secret(client):
    auth = _auth(client)
    client.put(
        "/api/settings/vision",
        headers=auth,
        json={
            "enabled": True,
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "vision-x",
            "api_key": "sk-vision-1234",
        },
    )

    client.put(
        "/api/settings/vision", headers=auth, json={"model": "other-vision"}
    )
    # An explicit empty secret must never erase the stored key.
    client.put(
        "/api/settings/vision", headers=auth, json={"api_key": ""}
    )

    body = client.get("/api/settings/vision", headers=auth).json()
    assert body["model"] == "other-vision"
    assert body["api_key_masked"] == "••••1234"
    assert body["configured"] is True


def test_vision_settings_empty_strings_clear_fields(client):
    auth = _auth(client)
    client.put(
        "/api/settings/vision",
        headers=auth,
        json={
            "enabled": True,
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "vision-x",
            "api_key": "sk-vision-1234",
        },
    )

    resp = client.put(
        "/api/settings/vision",
        headers=auth,
        json={"provider": "", "base_url": "", "model": ""},
    )

    assert resp.status_code == 200
    body = client.get("/api/settings/vision", headers=auth).json()
    assert body["provider"] is None
    assert body["base_url"] is None
    assert body["model"] is None
    assert body["configured"] is False


def test_vision_settings_clear_api_key(client):
    auth = _auth(client)
    client.put(
        "/api/settings/vision",
        headers=auth,
        json={
            "enabled": True,
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "vision-x",
            "api_key": "sk-vision-1234",
        },
    )

    resp = client.put(
        "/api/settings/vision", headers=auth, json={"clear_api_key": True}
    )

    assert resp.status_code == 200
    assert resp.json()["api_key_masked"] == "••••"
    assert resp.json()["configured"] is False


@pytest.mark.parametrize(
    "base_url",
    ["ftp://invalid.example.com", "http://user:pass@host"],
)
def test_vision_settings_rejects_malformed_base_url(client, base_url):
    auth = _auth(client)

    resp = client.put(
        "/api/settings/vision", headers=auth, json={"base_url": base_url}
    )

    assert resp.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"max_images_per_cycle": 0},
        {"max_images_per_cycle": 11},
        {"timeout_seconds": 4},
        {"timeout_seconds": 181},
        {"cache_days": -1},
        {"cache_days": 31},
        {"provider": "x" * 41},
    ],
)
def test_vision_settings_enforces_field_bounds(client, payload):
    auth = _auth(client)

    resp = client.put("/api/settings/vision", headers=auth, json=payload)

    assert resp.status_code == 422


def test_vision_settings_accepts_any_provider(client):
    auth = _auth(client)

    resp = client.put(
        "/api/settings/vision",
        headers=auth,
        json={"provider": "  gemini  "},
    )

    assert resp.status_code == 200
    assert resp.json()["provider"] == "gemini"


def test_vision_settings_audit_has_no_secret(client):
    auth = _auth(client)
    client.put(
        "/api/settings/vision",
        headers=auth,
        json={
            "enabled": True,
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "vision-x",
            "api_key": "sk-vision-1234",
        },
    )

    audit = client.get("/api/audit?limit=50", headers=auth).json()
    event = next(
        item
        for item in audit
        if item["action"] == "settings.vision.updated"
    )

    assert "sk-vision-1234" not in json.dumps(event)
    assert event["detail"]["provider"] == "openai"
    assert event["detail"]["model"] == "vision-x"
    assert event["detail"]["api_key_present"] is True


# ---------------------------------------------------------------------------
# Gate vision requirement
# ---------------------------------------------------------------------------

GATE_THESIS = {
    "action": "buy",
    "confidence": 0.7,
    "entry": 100.0,
    "stop": 95.0,
    "target": 110.0,
    "horizon_days": 30,
}
GATE_EVIDENCE = [
    {"kind": "price", "ref": "AAPL@2025-01-05", "detail": "close"},
    {"kind": "indicator", "ref": "rsi14", "detail": "62"},
    {"kind": "observation", "ref": "technical:0", "detail": "SMA"},
    {"kind": "observation", "ref": "news:0", "detail": "headline"},
]


def test_gate_requires_vision_when_configured():
    status, reasons = evaluate_thesis(
        GATE_THESIS, GATE_EVIDENCE, vision_required=True
    )

    assert status == "rejected"
    assert "Falta visión del gráfico" in reasons


def test_gate_vision_not_required_by_default():
    status, reasons = evaluate_thesis(GATE_THESIS, GATE_EVIDENCE)

    assert status == "needs_review"
    assert "Falta visión del gráfico" not in reasons


def test_gate_chart_vision_evidence_satisfies_requirement():
    evidence = [
        *GATE_EVIDENCE,
        {
            "kind": "chart_vision",
            "ref": "AAPL@2025-01-05",
            "detail": "Canal alcista",
            "model": "vision-x",
            "image_hash": "a" * 64,
        },
    ]

    status, reasons = evaluate_thesis(
        GATE_THESIS, evidence, vision_required=True
    )

    assert "Falta visión del gráfico" not in reasons


def test_gate_hold_does_not_require_vision():
    status, reasons = evaluate_thesis(
        dict(GATE_THESIS, action="hold"),
        GATE_EVIDENCE,
        vision_required=True,
    )

    assert status == "not_applicable"


# ---------------------------------------------------------------------------
# Pipeline vision integration
# ---------------------------------------------------------------------------


def test_analysis_keeps_working_when_vision_fails(db_session, fake_llm):
    seed_pipeline_market(db_session)
    calls: list[str] = []

    def failing_vision(db, symbol: str) -> dict:
        calls.append(symbol)
        return {"status": "failed", "reason": "LLM timeout"}

    result = run_analysis(
        db_session, "AAPL", fake_llm, vision=failing_vision
    )

    assert result.thesis_id > 0
    assert result.cached is False
    assert calls == ["AAPL"]
    assert not any(
        item["kind"] == "chart_vision" for item in result.evidence
    )
    assert len(fake_llm.calls) == 3


def test_analysis_appends_vision_evidence_and_summary(
    db_session, fake_llm
):
    seed_pipeline_market(db_session)
    summary = "Canal alcista con soporte en la EMA20."

    result = run_analysis(
        db_session,
        "AAPL",
        fake_llm,
        vision=lambda db, symbol: vision_ok(summary=summary),
    )

    chart = [
        item
        for item in result.evidence
        if item["kind"] == "chart_vision"
    ]
    assert len(chart) == 1
    assert chart[0] == {
        "kind": "chart_vision",
        "ref": "AAPL@2025-01-05",
        "detail": summary,
        "model": "fake-vision",
        "image_hash": "a" * 64,
    }
    assert result.cached is False
    synthesis_user = fake_llm.calls[2][1]["content"]
    assert summary in synthesis_user
    assert "opcional" in synthesis_user.lower()
    assert "backtest" in synthesis_user.lower()


def test_analysis_cached_vision_keeps_cached_flag_false(
    db_session, fake_llm
):
    seed_pipeline_market(db_session)

    result = run_analysis(
        db_session,
        "AAPL",
        fake_llm,
        vision=lambda db, symbol: vision_ok(status="cached"),
    )

    # ``cached`` is reserved for the analysis cache (Task 11), not vision.
    assert result.cached is False
    assert any(
        item["kind"] == "chart_vision" for item in result.evidence
    )


def test_analysis_never_requires_absent_vision(db_session, fake_llm):
    seed_pipeline_market(db_session)

    result = run_analysis(
        db_session, "AAPL", fake_llm, vision_required=True
    )

    assert result.gate_status == "needs_review"
    assert "Falta visión del gráfico" not in result.gate_reasons


def test_analysis_requires_vision_when_callable_is_present(
    db_session, fake_llm
):
    seed_pipeline_market(db_session)

    result = run_analysis(
        db_session,
        "AAPL",
        fake_llm,
        vision=lambda db, symbol: {
            "status": "failed",
            "reason": "LLM timeout",
        },
        vision_required=True,
    )

    assert result.gate_status == "rejected"
    assert "Falta visión del gráfico" in result.gate_reasons


def test_analysis_vision_callable_errors_do_not_abort(
    db_session, fake_llm
):
    seed_pipeline_market(db_session)

    def exploding_vision(db, symbol: str) -> dict:
        raise RuntimeError("vision exploded")

    result = run_analysis(
        db_session, "AAPL", fake_llm, vision=exploding_vision
    )

    assert result.thesis_id > 0
    assert not any(
        item["kind"] == "chart_vision" for item in result.evidence
    )


# ---------------------------------------------------------------------------
# Manual analysis endpoint vision wiring
# ---------------------------------------------------------------------------


class FakeVisionSession:
    """Minimal VisionSession-like object for the analysis endpoint."""

    def __init__(
        self, result: dict | None = None, *, configured: bool = True
    ) -> None:
        self.result = result or vision_ok()
        self.configured = configured
        self.calls = 0
        self.closed = False

    @property
    def stats(self) -> dict:
        return {
            "configured": self.configured,
            "images": 1 if self.configured else 0,
            "cached": 0,
            "skipped": 0,
            "failed": 0,
            "limit": 1,
        }

    @property
    def gate_required(self) -> bool:
        return False

    @property
    def supports_images(self) -> bool:
        return True

    def observe(self, db, symbol: str) -> dict:
        self.calls += 1
        return {**self.result, "symbol": symbol}

    def close(self) -> None:
        self.closed = True


def test_analysis_endpoint_uses_fake_vision(client, db):
    headers = _auth(client)
    seed_pipeline_market(db)
    fake_llm = FakePipelineLLM()
    client.app.dependency_overrides[get_llm] = lambda: fake_llm
    session = FakeVisionSession(vision_ok())
    client.app.dependency_overrides[get_vision_session] = lambda: session

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 200
    evidence = response.json()["evidence"]
    chart = [item for item in evidence if item["kind"] == "chart_vision"]
    assert len(chart) == 1
    assert chart[0]["model"] == "fake-vision"
    assert chart[0]["image_hash"] == "a" * 64
    assert session.calls == 1

    observed = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "vision.observed")
        .all()
    )
    assert len(observed) == 1
    detail = json.loads(observed[0].detail_json)
    assert detail["symbol"] == "AAPL"
    assert detail["status"] == "ok"
    assert detail["model"] == "fake-vision"


def test_analysis_endpoint_works_without_vision(client, db):
    headers = _auth(client)
    seed_pipeline_market(db)
    fake_llm = FakePipelineLLM()
    client.app.dependency_overrides[get_llm] = lambda: fake_llm

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 200
    assert not any(
        item["kind"] == "chart_vision"
        for item in response.json()["evidence"]
    )
    skipped = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "vision.skipped")
        .all()
    )
    assert len(skipped) == 1
    assert json.loads(skipped[0].detail_json)["reason"] == "not_configured"


class FailingAfterVisionLLM:
    """Two valid role calls, then a provider error on synthesis."""

    def __init__(self) -> None:
        self.calls = 0
        self.closed = False

    def chat(self, messages: list[dict]) -> LLMResult:
        self.calls += 1
        if self.calls == 1:
            payload = TECHNICAL
        elif self.calls == 2:
            payload = NEWS
        else:
            raise LLMError("LLM timeout")
        return LLMResult(
            content=json.dumps(payload), model="fake-main", usage={}
        )

    def close(self) -> None:
        self.closed = True


def test_analysis_endpoint_audits_vision_after_late_failure(client, db):
    headers = _auth(client)
    seed_pipeline_market(db)
    failing = FailingAfterVisionLLM()
    client.app.dependency_overrides[get_llm] = lambda: failing
    session = FakeVisionSession(vision_ok())
    client.app.dependency_overrides[get_vision_session] = lambda: session

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 502
    assert session.calls == 1
    observed = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "vision.observed")
        .all()
    )
    assert len(observed) == 1
    detail = json.loads(observed[0].detail_json)
    assert detail["symbol"] == "AAPL"
    assert detail["status"] == "ok"


def test_analysis_endpoint_audits_skip_after_late_failure(client, db):
    headers = _auth(client)
    seed_pipeline_market(db)
    failing = FailingAfterVisionLLM()
    client.app.dependency_overrides[get_llm] = lambda: failing

    response = client.post(
        "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
    )

    assert response.status_code == 502
    skipped = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "vision.skipped")
        .all()
    )
    assert len(skipped) == 1
    assert json.loads(skipped[0].detail_json)["reason"] == "not_configured"


def test_analysis_endpoint_redacts_provider_model(client, db):
    headers = _auth(client)
    seed_pipeline_market(db)
    fake_llm = FakePipelineLLM()
    client.app.dependency_overrides[get_llm] = lambda: fake_llm
    leaky = FakeVisionClient(
        [LLMResult(content=vision_json(), model="sk-canary", usage={})]
    )
    session = VisionSession(db, client=leaky, settings=SETTINGS)
    client.app.dependency_overrides[get_vision_session] = lambda: session

    try:
        response = client.post(
            "/api/analysis/run", headers=headers, json={"symbol": "AAPL"}
        )
    finally:
        session.close()

    assert response.status_code == 200
    assert "sk-canary" not in response.text
    chart = [
        item
        for item in response.json()["evidence"]
        if item["kind"] == "chart_vision"
    ]
    assert len(chart) == 1
    assert chart[0]["model"] == "***"

    audits = client.get("/api/audit?limit=100", headers=headers)
    assert audits.status_code == 200
    assert "sk-canary" not in audits.text
    detail = next(
        item
        for item in audits.json()
        if item["action"] == "vision.observed"
    )
    assert detail["detail"]["model"] == "***"

