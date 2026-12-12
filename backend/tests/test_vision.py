"""Tests for the optional chart-vision service and the pure-Python PNG."""

from __future__ import annotations

import base64
import json
import zlib
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.analytics.charts import render_chart_png
from app.analytics.indicators import compute_indicators
from app.llm.client import LLMError, LLMResult
from app.models.bar import Bar
from app.models.chart_observation import ChartObservation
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


def test_vision_session_unconfigured_reports_skipped(db_session):
    session = VisionSession(db_session)
    result = session.observe(db_session, "AAPL")
    session.close()

    assert result["status"] == "skipped"
    assert result["reason"] == "not_configured"
    assert session.stats["configured"] is False
    assert session.stats["skipped"] == 1
