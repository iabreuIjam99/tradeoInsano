"""Deterministic pre-trade gate. The LLM proposes; this module decides."""

from __future__ import annotations

import math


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


def _backtest_ok(backtest: object) -> bool:
    """A gate-eligible backtest exposes finite metrics and at least one fold."""
    if not isinstance(backtest, dict):
        return False
    if not _metrics_finite(backtest.get("metrics"), require_values=True):
        return False
    for key in ("is_metrics", "oos_metrics"):
        value = backtest.get(key, {})
        if value is None:
            value = {}
        if not isinstance(value, dict):
            return False
        if not _metrics_finite(value, require_values=False):
            return False
    folds = backtest.get("folds")
    if isinstance(folds, bool) or not isinstance(folds, int) or folds < 1:
        return False
    return True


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


def evaluate_thesis(
    thesis: dict,
    evidence: list[dict],
    *,
    context: dict | None = None,
    agents: dict | None = None,
    backtest: dict | None = None,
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
        hard.append("Backtest inválido: métricas no finitas o sin folds")

    if hard:
        return "rejected", hard
    if soft:
        return "needs_review", soft
    return "approved", []
