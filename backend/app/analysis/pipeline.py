"""Multi-role analysis pipeline with a deterministic gate and persistence."""

from __future__ import annotations

import hashlib
import json
import logging
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func

from app.analysis.context import build_context
from app.analysis.gate import evaluate_thesis
from app.analysis.prompts import ROLE_PROMPTS
from app.llm.client import LLMError
from app.llm.usage import get_analysis_settings
from app.models.backtest import BacktestRun
from app.models.thesis import Thesis
from app.vision.service import vision_evidence

logger = logging.getLogger(__name__)

_USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")
_STANCES = {"bullish", "bearish", "neutral"}
_ACTIONS = {"buy", "hold", "avoid"}
_SYNTHESIS_SYSTEM = (
    "Eres el gestor de riesgo. Sintetizas los informes técnico y de noticias "
    "en una sola tesis operativa. Devuelve SOLO un objeto JSON con "
    '"action" ("buy"|"hold"|"avoid"), "confidence" (0..1), "entry", "stop", '
    '"target" (números positivos), "horizon_days" (5..120), "thesis" (texto) '
    'y "risks" (lista de strings). No inventes datos.'
)


class AnalysisError(Exception):
    """Raised when the analysis pipeline cannot produce a valid thesis."""


@dataclass
class ThesisResult:
    thesis: dict
    evidence: list[dict]
    gate_status: str
    gate_reasons: list[str]
    agent_outputs: dict
    usage: dict
    model: str
    thesis_id: int
    created_at: datetime
    as_of: str | None
    stale: bool | None
    backtest: dict | None
    context_hash: str
    cached: bool = False


def parse_json_response(text: str) -> dict:
    """Parse a JSON object, tolerating markdown fences and trailing prose."""
    if not isinstance(text, str):
        raise ValueError("Invalid JSON response")
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text, index)
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("Invalid JSON response")


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _confidence(value: object) -> float:
    numeric = _as_float(value)
    if numeric is None or not 0 <= numeric <= 1:
        raise AnalysisError("Invalid confidence")
    return numeric


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) for item in value
    ):
        raise AnalysisError("Invalid string list")
    return list(value)


def _validate_role(data: dict) -> dict:
    stance = data.get("stance")
    if not isinstance(stance, str) or stance not in _STANCES:
        raise AnalysisError("Invalid role stance")
    return {
        "stance": stance,
        "confidence": _confidence(data.get("confidence")),
        "observations": _string_list(data.get("observations")),
        "risks": _string_list(data.get("risks")),
    }


def _validate_thesis(data: dict) -> dict:
    action = data.get("action")
    if not isinstance(action, str) or action not in _ACTIONS:
        raise AnalysisError("Invalid thesis action")
    confidence = _confidence(data.get("confidence"))

    entry = _as_float(data.get("entry"))
    stop = _as_float(data.get("stop"))
    target = _as_float(data.get("target"))
    if entry is None or stop is None or target is None:
        raise AnalysisError("Invalid thesis prices")
    if entry < 0 or stop < 0 or target < 0:
        raise AnalysisError("Invalid thesis prices")
    if action == "buy" and not (entry > 0 and stop > 0 and target > 0):
        raise AnalysisError("Invalid thesis prices")

    horizon = _as_float(data.get("horizon_days"))
    if (
        horizon is None
        or not horizon.is_integer()
        or not 5 <= horizon <= 120
    ):
        raise AnalysisError("Invalid horizon_days")

    thesis_text = data.get("thesis")
    if not isinstance(thesis_text, str) or not thesis_text.strip():
        raise AnalysisError("Invalid thesis text")
    risks = _string_list(data.get("risks"))

    return {
        "action": action,
        "confidence": confidence,
        "entry": entry,
        "stop": stop,
        "target": target,
        "horizon_days": int(horizon),
        "thesis": thesis_text.strip(),
        "risks": risks,
    }


def _accumulate_usage(total: dict, usage: object) -> None:
    if not isinstance(usage, dict):
        return
    for key in _USAGE_KEYS:
        value = usage.get(key, 0)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            total[key] += int(value)


def _chat(llm, messages: list[dict]):
    try:
        return llm.chat(messages)
    except LLMError as exc:
        # Already sanitized/categorized by the client (timeout/network/auth/
        # model response); never expose provider payloads here.
        raise AnalysisError(str(exc) or "LLM request failed") from exc


def _parse_or_error(content: object) -> dict:
    if not isinstance(content, str):
        raise AnalysisError("Invalid LLM response")
    try:
        return parse_json_response(content)
    except ValueError as exc:
        raise AnalysisError("Invalid LLM response") from exc


def _synthesis_user(
    context: dict, agents: dict, chart_analysis: str | None = None
) -> str:
    context_json = json.dumps(
        context, ensure_ascii=False, sort_keys=True, default=str
    )
    agents_json = json.dumps(
        agents, ensure_ascii=False, sort_keys=True, default=str
    )
    parts = [
        f"Símbolo: {context.get('symbol', '')}\n"
        f"Contexto:\n{context_json}\n"
        f"Informes de agentes:\n{agents_json}\n"
    ]
    if chart_analysis:
        parts.append(
            "Observación de visión del gráfico (evidencia opcional; no "
            f"sustituye al backtest ni a los datos numéricos):\n"
            f"{chart_analysis}\n"
        )
    parts.append("Devuelve la tesis operativa en el JSON indicado.")
    return "\n".join(parts)


def _build_evidence(context: dict, agents: dict) -> list[dict]:
    evidence: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, ref: str, detail: str) -> None:
        key = (kind, ref)
        if key in seen:
            return
        seen.add(key)
        evidence.append({"kind": kind, "ref": ref, "detail": detail})

    symbol = str(context.get("symbol", ""))
    as_of = str(context.get("as_of", ""))
    bars = context.get("bars") or []
    if bars:
        last = bars[-1]
        add("price", f"{symbol}@{as_of}", f"Cierre {last['close']} el {as_of}")
        add(
            "indicator",
            "volume",
            f"Volumen {last.get('volume', 0)} el {as_of}",
        )

    indicators = context.get("indicators") or {}
    if indicators.get("rsi14") is not None:
        add("indicator", "rsi14", f"RSI14 {indicators['rsi14']}")
    if indicators.get("trend") is not None:
        add("indicator", "trend", f"Tendencia {indicators['trend']}")
    if indicators.get("day_change_pct") is not None:
        add(
            "indicator",
            "day_change_pct",
            f"Cambio diario {indicators['day_change_pct']}%",
        )

    for item in (context.get("news") or [])[:2]:
        title = item.get("title") or "Noticia"
        publisher = item.get("publisher") or ""
        add("news", str(title), f"{publisher}: {title}".strip(": "))

    for role, output in agents.items():
        for observation in (output.get("observations") or [])[:2]:
            text = observation.strip()
            if text:
                add("observation", f"{role}:{text}", text)

    return evidence


def _dump(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, default=str
    )


def _context_hash(context: dict) -> str:
    payload = _dump(context).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _json_obj(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _finite_json(value: object) -> object:
    """Replace non-finite floats recursively so strict JSON never fails."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _finite_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_json(item) for item in value]
    return value


def _backtest_snapshot(row: BacktestRun) -> tuple[dict, int]:
    """Return the persisted snapshot and the number of walk-forward folds."""
    blob = _json_obj(row.metrics_json)
    metrics = blob.get("metrics")
    is_metrics = blob.get("is_metrics")
    oos_metrics = blob.get("oos_metrics")
    raw_segments = _json_list(row.segments_json)
    segments = [item for item in raw_segments if isinstance(item, dict)]
    snapshot = _finite_json(
        {
            "metrics": metrics if isinstance(metrics, dict) else {},
            "is_metrics": is_metrics if isinstance(is_metrics, dict) else {},
            "oos_metrics": oos_metrics if isinstance(oos_metrics, dict) else {},
            "data_hash": row.data_hash,
            "strategy": row.strategy,
            "segments": segments,
            "n_trials": blob.get("n_trials"),
            "folds_kind": "oos_fixed_strategy",
            "created_at": (
                row.created_at.isoformat()
                if row.created_at is not None
                else None
            ),
        }
    )
    assert isinstance(snapshot, dict)
    return snapshot, len(segments)


def _load_backtest(
    db, symbol: str, backtest_run_id: int | None
) -> tuple[BacktestRun | None, dict | None, int]:
    """Resolve the requested backtest or the latest one for ``symbol``."""
    if backtest_run_id is not None:
        row = db.get(BacktestRun, int(backtest_run_id))
        if row is None:
            raise AnalysisError("Backtest not found")
        if row.symbol != symbol:
            # A run from another symbol is not evidence for this thesis.
            return None, None, 0
    else:
        row = (
            db.query(BacktestRun)
            .filter(BacktestRun.symbol == symbol)
            .order_by(BacktestRun.created_at.desc(), BacktestRun.id.desc())
            .first()
        )
    if row is None:
        return None, None, 0
    snapshot, folds = _backtest_snapshot(row)
    return row, snapshot, folds


def _find_cached_thesis(
    db, symbol: str, context_hash: str, cache_days: int
) -> Thesis | None:
    """Return the newest thesis for the same symbol/context inside the window."""
    if cache_days <= 0:
        return None
    cutoff = datetime.now(UTC) - timedelta(days=cache_days)
    return (
        db.query(Thesis)
        .filter(
            func.upper(Thesis.symbol) == symbol,
            Thesis.context_hash == context_hash,
            Thesis.created_at >= cutoff,
        )
        .order_by(Thesis.created_at.desc(), Thesis.id.desc())
        .first()
    )


def _has_chart_vision(row: Thesis) -> bool:
    return any(
        isinstance(item, dict) and item.get("kind") == "chart_vision"
        for item in _json_list(row.evidence_json)
    )


def _result_from_row(
    row: Thesis,
    *,
    usage: dict | None = None,
    cached: bool = False,
) -> ThesisResult:
    """Rebuild a ThesisResult from a persisted row without any provider call."""
    if usage is None:
        usage = {key: 0 for key in _USAGE_KEYS}
        _accumulate_usage(usage, _json_obj(row.usage_json))
    backtest = (
        _json_obj(row.backtest_metrics_json)
        if row.backtest_metrics_json
        else None
    )
    return ThesisResult(
        thesis={
            "action": row.action,
            "confidence": float(row.confidence),
            "entry": float(row.entry),
            "stop": float(row.stop),
            "target": float(row.target),
            "horizon_days": int(row.horizon_days),
            "thesis": row.thesis_text,
            "risks": [
                item
                for item in _json_list(row.risks_json)
                if isinstance(item, str)
            ],
        },
        evidence=[
            item
            for item in _json_list(row.evidence_json)
            if isinstance(item, dict)
        ],
        gate_status=row.gate_status,
        gate_reasons=[
            item
            for item in _json_list(row.gate_reasons_json)
            if isinstance(item, str)
        ],
        agent_outputs=_json_obj(row.agent_outputs_json),
        usage=usage,
        model=row.model or "",
        thesis_id=row.id,
        created_at=row.created_at,
        as_of=row.as_of,
        stale=row.stale,
        backtest=backtest,
        context_hash=row.context_hash or "",
        cached=cached,
    )


def run_analysis(
    db,
    symbol: str,
    llm,
    backtest_run_id: int | None = None,
    *,
    vision=None,
    vision_required: bool = False,
) -> ThesisResult:
    """Run two role calls plus synthesis, gate, persist and return the thesis."""
    # Never require what is absent: the caller only sets this flag when a
    # vision callable (a configured VisionSession) is actually supplied.
    if vision is None:
        vision_required = False

    context = build_context(db, symbol)
    normalized = str(context["symbol"])
    context_hash = _context_hash(context)
    backtest_row, backtest_snapshot, folds = _load_backtest(
        db, normalized, backtest_run_id
    )
    gate_backtest = (
        None
        if backtest_snapshot is None
        else {**backtest_snapshot, "folds": folds}
    )

    # Analysis cache: reuse a stored thesis for the same context without any
    # LLM or vision call. An explicit backtest always wins, and a required
    # vision gate only accepts rows that already carry chart_vision evidence.
    cache_days = get_analysis_settings(db)["cache_days"]
    cached_row = (
        None
        if backtest_run_id is not None
        else _find_cached_thesis(db, normalized, context_hash, cache_days)
    )
    if cached_row is not None and (
        not vision_required or _has_chart_vision(cached_row)
    ):
        return _result_from_row(
            cached_row,
            usage={key: 0 for key in _USAGE_KEYS},
            cached=True,
        )

    usage = {key: 0 for key in _USAGE_KEYS}
    model = ""
    agent_outputs: dict[str, dict] = {}

    for role in ("technical", "news"):
        prompt = ROLE_PROMPTS[role]
        messages = [
            {"role": "system", "content": prompt["system"]},
            {
                "role": "user",
                "content": prompt["build_user"](context),
            },
        ]
        result = _chat(llm, messages)
        _accumulate_usage(usage, result.usage)
        if result.model:
            model = result.model
        data = _parse_or_error(result.content)
        agent_outputs[role] = _validate_role(data)

    vision_result: dict | None = None
    if vision is not None:
        try:
            vision_result = vision(db, normalized)
        except Exception as exc:  # noqa: BLE001 - vision must never abort
            logger.warning(
                "Vision observation failed for %s: %s",
                normalized,
                type(exc).__name__,
            )
            vision_result = None

    chart_analysis: str | None = None
    if isinstance(vision_result, dict) and vision_result.get("status") in (
        "ok",
        "cached",
    ):
        summary = vision_result.get("summary")
        if isinstance(summary, str) and summary.strip():
            chart_analysis = summary.strip()

    messages = [
        {"role": "system", "content": _SYNTHESIS_SYSTEM},
        {
            "role": "user",
            "content": _synthesis_user(
                context, agent_outputs, chart_analysis
            ),
        },
    ]
    result = _chat(llm, messages)
    _accumulate_usage(usage, result.usage)
    if result.model:
        model = result.model
    data = _parse_or_error(result.content)
    thesis = _validate_thesis(data)

    evidence = _build_evidence(context, agent_outputs)
    if isinstance(vision_result, dict):
        item = vision_evidence(vision_result, normalized)
        if item is not None:
            seen = {
                (entry.get("kind"), entry.get("ref"))
                for entry in evidence
                if isinstance(entry, dict)
            }
            if (item["kind"], item["ref"]) not in seen:
                evidence.append(item)

    gate_status, gate_reasons = evaluate_thesis(
        thesis,
        evidence,
        context=context,
        agents=agent_outputs,
        backtest=gate_backtest,
        vision_required=vision_required,
    )

    row = Thesis(
        symbol=normalized,
        action=thesis["action"],
        confidence=thesis["confidence"],
        entry=thesis["entry"],
        stop=thesis["stop"],
        target=thesis["target"],
        horizon_days=thesis["horizon_days"],
        thesis_text=thesis["thesis"],
        evidence_json=_dump(evidence),
        risks_json=_dump(thesis["risks"]),
        agent_outputs_json=_dump(agent_outputs),
        gate_status=gate_status,
        gate_reasons_json=_dump(gate_reasons),
        model=model,
        usage_json=_dump(usage),
        backtest_run_id=backtest_row.id if backtest_row is not None else None,
        backtest_metrics_json=(
            _dump(backtest_snapshot)
            if backtest_snapshot is not None
            else None
        ),
        as_of=context.get("as_of"),
        stale=bool(context.get("stale")),
        reference_close=context.get("reference_close"),
        atr14=context.get("atr14"),
        context_hash=context_hash,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return ThesisResult(
        thesis=thesis,
        evidence=evidence,
        gate_status=gate_status,
        gate_reasons=gate_reasons,
        agent_outputs=agent_outputs,
        usage=usage,
        model=model,
        thesis_id=row.id,
        created_at=row.created_at,
        as_of=row.as_of,
        stale=row.stale,
        backtest=backtest_snapshot,
        context_hash=context_hash,
        # ``cached`` means the analysis reused a stored thesis by
        # context_hash (Task 11); a vision cache hit is not that. Leave the
        # default False until the analysis-cache path sets it.
    )
