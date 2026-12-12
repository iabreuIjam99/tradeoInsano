"""Optional chart vision: settings, provider calls and a hash-based cache."""

from __future__ import annotations

import base64
import hashlib
import json
import math
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.analytics.charts import render_chart_png
from app.analytics.indicators import compute_indicators
from app.llm.client import LLMClient, LLMError, _valid_base_url
from app.models.bar import Bar
from app.models.chart_observation import ChartObservation
from app.services.secrets_store import SecretsStore

_BARS_FOR_CHART = 180
_SUMMARY_MAX = 800
_TEXT_MAX = 800
_USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}

_VISION_SYSTEM = (
    "Eres un analista técnico. Observas el gráfico adjunto y devuelves SOLO "
    "un objeto JSON con \"summary\" (texto breve), \"observations\" (lista "
    "de strings), \"risks\" (lista de strings) y \"confidence\" (0..1). "
    "No inventes datos que no estén en la imagen. Responde en español."
)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def _as_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in _TRUE_VALUES:
        return True
    if text in _FALSE_VALUES:
        return False
    return default


def _as_int(
    value: object, default: int, minimum: int, maximum: int
) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return default
    return max(minimum, min(maximum, number))


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    return None


def _is_configured(settings: dict) -> bool:
    if not settings.get("enabled"):
        return False
    provider = settings.get("provider")
    if not (provider and settings.get("base_url") and settings.get("model")):
        return False
    if str(provider).lower() == "ollama":
        return True
    return bool(settings.get("api_key"))


def get_vision_settings(db: Session) -> dict:
    """Return the vision configuration, clamped to safe ranges."""
    store = SecretsStore(db)
    settings = {
        "enabled": _as_bool(store.get("vision.enabled"), False),
        "provider": _text(store.get("vision.provider")),
        "base_url": _text(store.get("vision.base_url")),
        "model": _text(store.get("vision.model")),
        "api_key": _text(store.get("vision.api_key")),
        "max_images_per_cycle": _as_int(
            store.get("vision.max_images_per_cycle"), 3, 1, 10
        ),
        "timeout_seconds": _as_int(
            store.get("vision.timeout_seconds"), 60, 5, 180
        ),
        "supports_images": _as_bool(
            store.get("vision.supports_images"), True
        ),
        "gate_required": _as_bool(
            store.get("vision.gate_required"), False
        ),
        "cache_days": _as_int(store.get("vision.cache_days"), 7, 0, 30),
    }
    settings["configured"] = _is_configured(settings)
    return settings


def _merge_settings(db: Session, override: dict | None) -> dict:
    """Merge a partial override over the stored settings (ruling R2)."""
    merged = get_vision_settings(db)
    if override:
        merged.update(override)
    merged["enabled"] = _as_bool(merged.get("enabled"), False)
    merged["provider"] = _text(merged.get("provider"))
    merged["base_url"] = _text(merged.get("base_url"))
    merged["model"] = _text(merged.get("model"))
    merged["api_key"] = _text(merged.get("api_key"))
    merged["max_images_per_cycle"] = _as_int(
        merged.get("max_images_per_cycle"), 3, 1, 10
    )
    merged["timeout_seconds"] = _as_int(
        merged.get("timeout_seconds"), 60, 5, 180
    )
    merged["supports_images"] = _as_bool(
        merged.get("supports_images"), True
    )
    merged["gate_required"] = _as_bool(
        merged.get("gate_required"), False
    )
    merged["cache_days"] = _as_int(merged.get("cache_days"), 7, 0, 30)
    merged["configured"] = _is_configured(merged)
    return merged


def _client_from_settings_dict(settings: dict) -> LLMClient | None:
    """Build a client from an already merged settings dict."""
    if not settings.get("configured"):
        return None
    base_url = settings.get("base_url") or ""
    if not _valid_base_url(base_url):
        return None
    return LLMClient(
        base_url=base_url,
        api_key=settings.get("api_key") or "",
        model=settings.get("model") or "",
        timeout=float(settings.get("timeout_seconds") or 60),
    )


def vision_client_from_settings(db: Session) -> LLMClient | None:
    """Build the vision client from ``vision.*`` settings, or return None."""
    return _client_from_settings_dict(get_vision_settings(db))


# ---------------------------------------------------------------------------
# Bars, prompt and response normalization
# ---------------------------------------------------------------------------


def _bar_text(row: dict) -> str:
    value = row.get("date")
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return str(isoformat())
    return "" if value is None else str(value)


def _load_bars(db: Session, symbol: str) -> list[dict]:
    rows = (
        db.query(Bar)
        .filter(Bar.symbol == symbol)
        .order_by(Bar.date.desc())
        .limit(_BARS_FOR_CHART)
        .all()
    )
    bars: list[dict] = []
    for row in reversed(rows):
        close = float(row.close)
        bars.append(
            {
                "date": row.date.isoformat(),
                "open": float(
                    row.open if row.open is not None else row.close
                ),
                "high": float(
                    row.high if row.high is not None else row.close
                ),
                "low": float(row.low if row.low is not None else row.close),
                "close": close,
                "volume": int(row.volume or 0),
            }
        )
    return bars


def _build_image(
    db: Session, symbol: str
) -> tuple[bytes | None, dict, str | None]:
    bars = _load_bars(db, symbol)
    if not bars:
        return None, {}, None
    indicators = compute_indicators(bars)
    image = render_chart_png(symbol, bars, indicators)
    return image, indicators, _bar_text(bars[-1])


def _last_bar_date(db: Session, symbol: str) -> str:
    row = (
        db.query(Bar)
        .filter(Bar.symbol == symbol)
        .order_by(Bar.date.desc())
        .first()
    )
    if row is None:
        return datetime.now(UTC).date().isoformat()
    return row.date.isoformat()


def _vision_prompt(symbol: str, as_of: str, indicators: dict) -> str:
    indicator_text = json.dumps(
        indicators, ensure_ascii=False, sort_keys=True, default=str
    )
    if len(indicator_text) > 1200:
        indicator_text = indicator_text[:1200]
    return (
        f"Símbolo: {symbol}\n"
        f"Última vela: {as_of}\n"
        f"Indicadores: {indicator_text}\n\n"
        "Analiza el gráfico adjunto y responde con el JSON indicado."
    )


def _parse_payload(content: str) -> dict | None:
    # Lazy import: app.analysis.pipeline will import this module in F6 task 2.
    from app.analysis.pipeline import parse_json_response

    try:
        data = parse_json_response(content)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _summary(data: dict | None, content: str) -> str:
    if data is not None:
        value = data.get("summary")
        if isinstance(value, str) and value.strip():
            return value.strip()[:_SUMMARY_MAX]
    return content.strip()[:_SUMMARY_MAX]


def _string_items(value: object, limit: int = 20) -> list[str]:
    if not isinstance(value, list):
        return []
    items = [
        item.strip()[:300]
        for item in value
        if isinstance(item, str) and item.strip()
    ]
    return items[:limit]


def _confidence(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or not 0 <= number <= 1:
        return None
    return number


def _observation_json(data: dict | None, content: str) -> str:
    if data is None:
        return content.strip()[:_TEXT_MAX]
    payload = {
        "summary": _summary(data, content),
        "observations": _string_items(data.get("observations")),
        "risks": _string_items(data.get("risks")),
        "confidence": _confidence(data.get("confidence")),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _usage_totals(usage: object) -> dict:
    totals = {key: 0 for key in _USAGE_KEYS}
    if not isinstance(usage, dict):
        return totals
    for key in _USAGE_KEYS:
        value = usage.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            totals[key] = max(0, int(value))
    return totals


def _redact(text: str, settings: dict) -> str:
    """Strip the configured API key from any text that may be persisted."""
    secret = settings.get("api_key")
    if isinstance(secret, str) and secret:
        return text.replace(secret, "***")
    return text


def _sanitize(reason: object, settings: dict) -> str:
    return _redact(str(reason or "vision error"), settings)[:200]


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


def _cache_query(db: Session, symbol: str, as_of: str, image_hash: str):
    return db.query(ChartObservation).filter(
        ChartObservation.symbol == symbol,
        ChartObservation.as_of == as_of,
        ChartObservation.image_hash == image_hash,
    )


def _cache_get(
    db: Session,
    symbol: str,
    as_of: str,
    image_hash: str,
    cache_days: int,
) -> ChartObservation | None:
    if cache_days <= 0:
        return None
    cutoff = datetime.now(UTC) - timedelta(days=cache_days)
    return (
        _cache_query(db, symbol, as_of, image_hash)
        .filter(ChartObservation.created_at >= cutoff)
        .first()
    )


def _apply_cache_values(
    row: ChartObservation,
    *,
    symbol: str,
    as_of: str,
    model: str,
    summary: str,
    observation: str,
    usage: dict,
) -> None:
    row.symbol = symbol
    row.as_of = as_of
    row.model = model[:100]
    row.summary = summary
    row.observation = observation
    row.usage_json = json.dumps(usage, ensure_ascii=False, sort_keys=True)
    row.created_at = datetime.now(UTC)


def _cache_store(
    db: Session,
    *,
    symbol: str,
    as_of: str,
    image_hash: str,
    model: str,
    summary: str,
    observation: str,
    usage: dict,
) -> None:
    """Insert or refresh the row for (symbol, as_of, image_hash).

    The write runs inside a savepoint so a unique-constraint conflict only
    rolls back the cache row, never the caller's uncommitted work.
    """
    try:
        with db.begin_nested():
            row = _cache_query(db, symbol, as_of, image_hash).first()
            if row is None:
                row = ChartObservation(image_hash=image_hash)
                db.add(row)
            _apply_cache_values(
                row,
                symbol=symbol,
                as_of=as_of,
                model=model,
                summary=summary,
                observation=observation,
                usage=usage,
            )
            db.flush()
    except IntegrityError:
        # Another writer stored the same logical key; refresh that row.
        db.expire_all()
        row = _cache_query(db, symbol, as_of, image_hash).first()
        if row is None:
            return
        with db.begin_nested():
            _apply_cache_values(
                row,
                symbol=symbol,
                as_of=as_of,
                model=model,
                summary=summary,
                observation=observation,
                usage=usage,
            )
            db.flush()
    db.commit()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def observe_chart(
    db: Session,
    symbol: str,
    client: LLMClient | None,
    *,
    settings: dict | None = None,
    image: bytes | None = None,
    indicators: dict | None = None,
    as_of: str | None = None,
) -> dict:
    """Observe one chart image, with cache and sanitized failures.

    A caller-supplied ``client`` implies enough configuration to call the
    provider (``vision_client_from_settings`` or a test fake). ``image`` may
    be supplied together with the ``indicators``/``as_of`` already computed by
    the caller (``VisionSession``); when it is omitted the chart, indicators
    and last bar date are built from stored bars. Returns a dict with
    ``status`` (ok|cached|skipped|failed) and never raises for provider, parse
    or persistence errors.
    """
    normalized = str(symbol or "").strip().upper()
    merged = _merge_settings(db, settings)

    if client is None:
        return {
            "status": "skipped",
            "reason": "not_configured",
            "symbol": normalized,
        }
    # Never build an image_url payload for a text-only model.
    if not merged["supports_images"]:
        return {
            "status": "skipped",
            "reason": "model_without_vision",
            "symbol": normalized,
        }

    if image is None:
        image, built_indicators, built_as_of = _build_image(db, normalized)
        if image is None:
            return {
                "status": "skipped",
                "reason": "no_data",
                "symbol": normalized,
            }
        if indicators is None:
            indicators = built_indicators
        if as_of is None:
            as_of = built_as_of
    else:
        if indicators is None:
            indicators = {}
        if as_of is None:
            as_of = _last_bar_date(db, normalized)

    image_hash = hashlib.sha256(image).hexdigest()
    cached = _cache_get(
        db,
        normalized,
        as_of,
        image_hash,
        int(merged["cache_days"]),
    )
    if cached is not None:
        return {
            "status": "cached",
            "symbol": normalized,
            "observation": cached.observation,
            "summary": cached.summary,
            "as_of": cached.as_of,
            "image_hash": cached.image_hash,
            "model": cached.model,
        }

    encoded = base64.b64encode(image).decode("ascii")
    messages = [
        {"role": "system", "content": _VISION_SYSTEM},
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": _vision_prompt(normalized, as_of, indicators),
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{encoded}"
                    },
                },
            ],
        },
    ]

    try:
        # Vision models can spend tokens on reasoning before the JSON answer;
        # 800 (the text default) truncates reasoning models mid-JSON.
        result = client.chat(messages, max_tokens=3000)
    except LLMError as exc:
        return {
            "status": "failed",
            "reason": _sanitize(exc, merged),
            "symbol": normalized,
        }
    except Exception as exc:  # noqa: BLE001 - vision must never break analysis
        return {
            "status": "failed",
            "reason": _sanitize(exc, merged),
            "symbol": normalized,
        }

    content = result.content if isinstance(result.content, str) else ""
    data = _parse_payload(content)
    summary = _redact(_summary(data, content), merged)
    observation = _redact(_observation_json(data, content), merged)
    usage = _usage_totals(result.usage)
    model = (
        result.model
        if isinstance(result.model, str) and result.model
        else merged["model"] or ""
    )
    # The provider controls this field: never persist a secret it echoes.
    model = _redact(model, merged)[:100]

    if int(merged["cache_days"]) > 0:
        try:
            _cache_store(
                db,
                symbol=normalized,
                as_of=as_of,
                image_hash=image_hash,
                model=model,
                summary=summary,
                observation=observation,
                usage=usage,
            )
        except SQLAlchemyError:
            # Best effort: the cache savepoint already rolled back its own
            # write, so never roll back the caller's transaction here.
            db.expire_all()

    return {
        "status": "ok",
        "symbol": normalized,
        "observation": observation,
        "summary": summary,
        "as_of": as_of,
        "image_hash": image_hash,
        "model": model,
    }


def vision_evidence(result: dict, symbol: str) -> dict | None:
    """Convert an ok/cached observation into deterministic gate evidence."""
    if not isinstance(result, dict):
        return None
    if result.get("status") not in ("ok", "cached"):
        return None
    as_of = result.get("as_of")
    image_hash = result.get("image_hash")
    model = result.get("model")
    detail = result.get("summary")
    if not (as_of and image_hash and model and detail):
        return None
    return {
        "kind": "chart_vision",
        "ref": f"{str(symbol).strip().upper()}@{as_of}",
        "detail": str(detail)[:_SUMMARY_MAX],
        "model": str(model),
        "image_hash": str(image_hash),
    }


def _session_secret(session: object) -> str:
    """Read the session's configured key without exposing it in public API."""
    settings = getattr(session, "_settings", None)
    if isinstance(settings, dict):
        secret = settings.get("api_key")
        if isinstance(secret, str):
            return secret
    return ""


def _sanitized_text(value: object, secret: str, limit: int) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    return _redact(value, {"api_key": secret})[:limit]


def vision_gate_required(session: object) -> bool:
    """Gate on vision only when a configured session can actually send images."""
    stats = getattr(session, "stats", None) or {}
    if not stats.get("configured"):
        return False
    if not getattr(session, "supports_images", True):
        return False
    return bool(getattr(session, "gate_required", False))


def vision_audit_event(
    session: object, result: object, *, symbol: str | None = None
) -> tuple[str, dict] | None:
    """Return the audit action and sanitized detail for one observation.

    A provider-echoed secret in ``model``/``reason`` is redacted before it can
    reach the audit trail. ``None`` means there is nothing to audit (skipped).
    """
    if not isinstance(result, dict):
        return None
    secret = _session_secret(session)
    raw_symbol = result.get("symbol") or symbol or ""
    name = str(raw_symbol)[:40]
    status = result.get("status")
    if status in ("ok", "cached"):
        return "vision.observed", {
            "symbol": name,
            "status": status,
            "model": _sanitized_text(result.get("model"), secret, 100),
            "image_hash": _sanitized_text(
                result.get("image_hash"), secret, 100
            ),
            "as_of": _sanitized_text(result.get("as_of"), secret, 40),
        }
    if status == "failed":
        return "vision.failed", {
            "symbol": name,
            "reason": _sanitized_text(result.get("reason"), secret, 200)
            or "vision error",
        }
    return None


class VisionSession:
    """Per-cycle vision budget and cache-aware observation helper."""

    def __init__(
        self,
        db: Session,
        *,
        client: LLMClient | None = None,
        settings: dict | None = None,
    ) -> None:
        self.db = db
        self._settings = _merge_settings(db, settings)
        self._client = client
        self._owns_client = False
        if self._client is None:
            # Honor the merged settings override, not only the DB values.
            self._client = _client_from_settings_dict(self._settings)
            self._owns_client = self._client is not None
        self._stats = {
            "configured": self._client is not None,
            "images": 0,
            "cached": 0,
            "skipped": 0,
            "failed": 0,
            "limit": int(self._settings["max_images_per_cycle"]),
        }

    @property
    def stats(self) -> dict:
        return dict(self._stats)

    @property
    def supports_images(self) -> bool:
        return bool(self._settings["supports_images"])

    @property
    def gate_required(self) -> bool:
        return bool(self._settings["gate_required"])

    def _sanitize_result(self, result: dict) -> dict:
        """Redact provider-controlled text before it leaves the session."""
        if not isinstance(result, dict):
            return result
        sanitized = dict(result)
        for key in ("model", "summary", "observation", "reason"):
            value = sanitized.get(key)
            if isinstance(value, str):
                sanitized[key] = _redact(value, self._settings)
        return sanitized

    def observe(self, db: Session, symbol: str) -> dict:
        """Observe one symbol; cap real provider calls, not cache hits."""
        db = db if db is not None else self.db
        normalized = str(symbol or "").strip().upper()

        if self._client is None:
            self._stats["skipped"] += 1
            return observe_chart(
                db, normalized, None, settings=self._settings
            )
        if not self._settings["supports_images"]:
            self._stats["skipped"] += 1
            return observe_chart(
                db,
                normalized,
                self._client,
                settings=self._settings,
            )

        image, indicators, as_of = _build_image(db, normalized)
        if image is None or as_of is None:
            self._stats["skipped"] += 1
            return {
                "status": "skipped",
                "reason": "no_data",
                "symbol": normalized,
            }

        image_hash = hashlib.sha256(image).hexdigest()
        has_cache = (
            _cache_get(
                db,
                normalized,
                as_of,
                image_hash,
                int(self._settings["cache_days"]),
            )
            is not None
        )
        if has_cache:
            result = observe_chart(
                db,
                normalized,
                self._client,
                settings=self._settings,
                image=image,
                indicators=indicators,
                as_of=as_of,
            )
            self._stats["cached"] += 1
            return self._sanitize_result(result)

        if self._stats["images"] >= self._stats["limit"]:
            self._stats["skipped"] += 1
            return {
                "status": "skipped",
                "reason": "cycle_limit",
                "symbol": normalized,
            }

        # Count the attempt before the call: a timeout still sent the image.
        self._stats["images"] += 1
        result = observe_chart(
            db,
            normalized,
            self._client,
            settings=self._settings,
            image=image,
            indicators=indicators,
            as_of=as_of,
        )
        if result["status"] == "failed":
            self._stats["failed"] += 1
        elif result["status"] == "skipped":
            self._stats["skipped"] += 1
        return self._sanitize_result(result)

    def close(self) -> None:
        """Close the internally created client; injected clients stay open."""
        if self._owns_client and self._client is not None:
            self._client.close()

    def __enter__(self) -> VisionSession:
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        self.close()
        return False
