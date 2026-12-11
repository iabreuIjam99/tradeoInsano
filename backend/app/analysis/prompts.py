"""Prompts for the technical and news analysis roles."""

from __future__ import annotations

import json

_ROLE_SCHEMA = (
    'Devuelve SOLO un objeto JSON con las claves "stance" '
    '("bullish"|"bearish"|"neutral"), "confidence" (0..1), '
    '"observations" (lista de strings) y "risks" (lista de strings). '
    "No añadas texto fuera del JSON ni datos que no estén en el contexto."
)


def _context_json(context: dict) -> str:
    return json.dumps(context, ensure_ascii=False, default=str, sort_keys=True)


def _technical_user(context: dict) -> str:
    return (
        f"Analiza el contexto técnico de {context.get('symbol', '')}:\n"
        f"{_context_json(context)}\n\n{_ROLE_SCHEMA}"
    )


def _news_user(context: dict) -> str:
    return (
        f"Analiza el contexto de noticias de {context.get('symbol', '')}:\n"
        f"{_context_json(context)}\n\n{_ROLE_SCHEMA}"
    )


ROLE_PROMPTS: dict[str, dict] = {
    "technical": {
        "system": (
            "Eres un analista técnico disciplinado. Evalúas tendencia, "
            "momentum y niveles usando solo el contexto recibido. "
            "No inventes precios ni noticias."
        ),
        "build_user": _technical_user,
    },
    "news": {
        "system": (
            "Eres un analista de noticias y catalizadores. Evalúas el tono "
            "y los riesgos usando solo los titulares del contexto. "
            "No inventes hechos."
        ),
        "build_user": _news_user,
    },
}
