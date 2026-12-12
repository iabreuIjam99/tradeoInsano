"""Deterministic pre-trade gate. The LLM proposes; this module decides."""

from __future__ import annotations

import math
from datetime import date, datetime

from app.core.timeutils import today_local


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(numeric):
        return None
    return numeric


def _has_role_observations(evidence: list[dict], role: str) -> bool:
    for item in evidence:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind == role:
            return True
        if kind != "observation":
            continue
        ref = item.get("ref")
        if not isinstance(ref, str):
            continue
        if ref == role or ref.startswith(f"{role}:") or ref.startswith(
            f"{role} "
        ):
            return True
    return False


def _metrics_finite(metrics: object, *, require_values: bool) -> bool:
    """True when a metric mapping contains only finite numeric/None values."""
    if not isinstance(metrics, dict):
        return False
    if require_values and not metrics:
        return False
    found = False
    for value in metrics.values():
        if value is None:
            continue
        if isinstance(value, bool):
            return False
        if not isinstance(value, (int, float)):
            return False
        if not math.isfinite(float(value)):
            return False
        found = True
    return found or not require_values


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            return None
    return None


def _backtest_ok(backtest: object) -> bool:
    """Require a recent, multi-fold, traded backtest with provenance."""
    if not isinstance(backtest, dict):
        return False
    metrics = backtest.get("metrics")
    if not _metrics_finite(metrics, require_values=True):
        return False
    n_trades = _as_float(metrics.get("n_trades"))
    if n_trades is None or n_trades < 5:
        return False
    segments = backtest.get("segments")
    if not isinstance(segments, list) or len(segments) < 3:
        return False
    valid_segments = 0
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        if _metrics_finite(segment.get("metrics"), require_values=True):
            valid_segments += 1
    if valid_segments < 3:
        return False
    data_hash = backtest.get("data_hash")
    strategy = backtest.get("strategy")
    if not isinstance(data_hash, str) or not data_hash.strip():
        return False
    if not isinstance(strategy, str) or not strategy.strip():
        return False
    created = _as_date(backtest.get("created_at"))
    if created is None:
        return False
    return (today_local() - created).days <= 30


def _anchor_reasons(
    thesis: dict,
    context: dict,
    entry: float,
    stop: float,
    target: float,
) -> list[str]:
    """Hard reasons for a long entry that is not anchored to market data."""
    reasons: list[str] = []
    reference_close = _as_float(context.get("reference_close"))
    atr14 = _as_float(context.get("atr14"))
    if reference_close is None or reference_close <= 0:
        reasons.append("Cierre de referencia inválido")
        return reasons

    distance = abs(entry / reference_close - 1.0)
    if distance > 0.10 + 1e-9:
        reasons.append(
            "Entrada fuera de ±10% del cierre de referencia "
            f"({reference_close:g})"
        )

    stop_distance = entry - stop
    minimum = max(atr14 if atr14 is not None else 0.0, 0.02 * entry)
    if stop_distance < minimum - 1e-9:
        reasons.append(
            "Stop demasiado cerca: distancia menor que "
            f"max(ATR14, 2% de entry) = {minimum:g}"
        )

    max_target = reference_close * 1.5
    if target > max_target + 1e-9:
        reasons.append(
            "Objetivo fuera de rango: supera 1.5x el cierre de referencia "
            f"({max_target:g})"
        )
    return reasons


def _has_chart_vision(evidence: list[dict]) -> bool:
    for item in evidence:
        if isinstance(item, dict) and item.get("kind") == "chart_vision":
            return True
    return False


def evaluate_thesis(
    thesis: dict,
    evidence: list[dict],
    *,
    context: dict | None = None,
    agents: dict | None = None,
    backtest: dict | None = None,
    vision_required: bool = False,
) -> tuple[str, list[str]]:
    """Return ``(gate_status, reasons)`` for a proposed thesis."""
    if not isinstance(evidence, list):
        evidence = []
    action = thesis.get("action")
    if not isinstance(action, str):
        return "rejected", ["Acción inválida"]
    if context is not None and context.get("stale"):
        return "rejected", ["Datos stale"]
    if action in ("hold", "avoid"):
        return "not_applicable", [f"No aplica: acción {action}"]
    if action != "buy":
        return "rejected", ["Acción inválida"]

    hard: list[str] = []
    soft: list[str] = []

    # Only enforce vision when the caller says it is configured and required.
    if vision_required and not _has_chart_vision(evidence):
        hard.append("Falta visión del gráfico")

    confidence = _as_float(thesis.get("confidence"))
    if confidence is None or not 0 <= confidence <= 1:
        hard.append("Confianza inválida (0..1)")
    elif confidence < 0.5:
        hard.append("Confianza insuficiente (<0.5)")
    elif confidence < 0.6:
        soft.append("Confianza en revisión (0.5-0.6)")

    if len(evidence) < 3:
        hard.append("Evidencia insuficiente (<3)")

    entry = _as_float(thesis.get("entry"))
    stop = _as_float(thesis.get("stop"))
    target = _as_float(thesis.get("target"))
    prices_valid = (
        entry is not None
        and stop is not None
        and target is not None
        and 0 < stop < entry < target
    )
    if not prices_valid:
        hard.append(
            "Precios inválidos: se requiere 0 < stop < entry < target"
        )
    elif context is not None:
        hard.extend(_anchor_reasons(thesis, context, entry, stop, target))

    horizon = _as_float(thesis.get("horizon_days"))
    if (
        horizon is None
        or not horizon.is_integer()
        or not 5 <= horizon <= 120
    ):
        hard.append("Horizonte fuera de rango (5-120)")

    if prices_valid:
        reward = target - entry
        risk = entry - stop
        if reward / risk < 1.5 - 1e-9:
            soft.append("R:R insuficiente (<1.5)")

    if not _has_role_observations(evidence, "technical"):
        soft.append("Faltan observaciones técnicas")
    if not _has_role_observations(evidence, "news"):
        soft.append("Faltan observaciones de noticias")

    if isinstance(agents, dict):
        technical = agents.get("technical")
        news = agents.get("news")
        if (
            isinstance(technical, dict)
            and technical.get("stance") == "bearish"
            and isinstance(news, dict)
            and news.get("stance") == "bearish"
        ):
            soft.append("Agentes en contra")

    if backtest is None:
        soft.append("Sin backtest")
    elif not _backtest_ok(backtest):
        soft.append(
            "Backtest insuficiente: requiere n_trades>=5, >=3 folds OOS "
            "con métricas, data_hash/estrategia y antigüedad <=30 días"
        )

    if hard:
        return "rejected", hard
    if soft:
        return "needs_review", soft
    return "approved", []
