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


def evaluate_thesis(
    thesis: dict, evidence: list[dict]
) -> tuple[str, list[str]]:
    """Return ``(gate_status, reasons)`` for a proposed thesis."""
    if not isinstance(evidence, list):
        evidence = []
    action = thesis.get("action")
    if not isinstance(action, str):
        return "rejected", ["Acción inválida"]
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

    if hard:
        return "rejected", hard
    if soft:
        return "needs_review", soft
    return "approved", []
