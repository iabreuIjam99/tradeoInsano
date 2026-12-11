"""Multi-role analysis pipeline with a deterministic gate and persistence."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime

from app.analysis.context import ContextError, build_context
from app.analysis.gate import evaluate_thesis
from app.analysis.prompts import ROLE_PROMPTS
from app.llm.client import LLMError
from app.models.thesis import Thesis

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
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


def _loads_dict(source: str) -> dict | None:
    try:
        value = json.loads(source)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def parse_json_response(text: str) -> dict:
    """Parse a JSON object, tolerating markdown fences and surrounding text."""
    if not isinstance(text, str):
        raise ValueError("Invalid JSON response")
    stripped = text.strip()
    candidates = [stripped]
    match = _FENCE_RE.search(stripped)
    if match:
        candidates.insert(0, match.group(1).strip())
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        candidates.append(stripped[start : end + 1])
    for candidate in candidates:
        data = _loads_dict(candidate)
        if data is not None:
            return data
    raise ValueError("Invalid JSON response")


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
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
    if stance not in _STANCES:
        raise AnalysisError("Invalid role stance")
    return {
        "stance": stance,
        "confidence": _confidence(data.get("confidence")),
        "observations": _string_list(data.get("observations")),
        "risks": _string_list(data.get("risks")),
    }


def _validate_thesis(data: dict) -> dict:
    action = data.get("action")
    if action not in _ACTIONS:
        raise AnalysisError("Invalid thesis action")
    confidence = _confidence(data.get("confidence"))

    entry = _as_float(data.get("entry"))
    stop = _as_float(data.get("stop"))
    target = _as_float(data.get("target"))
    if entry is None or stop is None or target is None:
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
        raise AnalysisError("LLM request failed") from exc


def _parse_or_error(content: object) -> dict:
    if not isinstance(content, str):
        raise AnalysisError("Invalid LLM response")
    try:
        return parse_json_response(content)
    except ValueError as exc:
        raise AnalysisError("Invalid LLM response") from exc


def _synthesis_user(context: dict, agents: dict) -> str:
    context_json = json.dumps(
        context, ensure_ascii=False, sort_keys=True, default=str
    )
    agents_json = json.dumps(
        agents, ensure_ascii=False, sort_keys=True, default=str
    )
    return (
        f"Símbolo: {context.get('symbol', '')}\n"
        f"Contexto:\n{context_json}\n"
        f"Informes de agentes:\n{agents_json}\n\n"
        "Devuelve la tesis operativa en el JSON indicado."
    )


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
            add("observation", f"{role}:{observation}", observation)

    if len(evidence) < 3:
        add("bar", as_of, "Datos de mercado disponibles")
    return evidence


def _dump(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, default=str
    )


def run_analysis(db, symbol: str, llm) -> ThesisResult:
    """Run two role calls plus synthesis, gate, persist and return the thesis."""
    try:
        context = build_context(db, symbol)
    except ContextError as exc:
        raise AnalysisError(str(exc)) from exc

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

    messages = [
        {"role": "system", "content": _SYNTHESIS_SYSTEM},
        {"role": "user", "content": _synthesis_user(context, agent_outputs)},
    ]
    result = _chat(llm, messages)
    _accumulate_usage(usage, result.usage)
    if result.model:
        model = result.model
    data = _parse_or_error(result.content)
    thesis = _validate_thesis(data)

    evidence = _build_evidence(context, agent_outputs)
    gate_status, gate_reasons = evaluate_thesis(thesis, evidence)

    row = Thesis(
        symbol=str(context["symbol"]),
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
    )
