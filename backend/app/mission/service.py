"""Mission service: validated singleton, sizing profile and universe.

The mission is the product-level source of the paper account limits (G6).
``get_portfolio_settings`` overlays it over the existing ``portfolio.*``
settings; when there is no mission (or the stored row is corrupt) those
settings remain the fallback. The mission is never allowed to rewrite an
existing ``PaperAccount``: ``reference_capital`` only funds a *new* account
(and is the suggested value for a reset).
"""

from __future__ import annotations

import json
import math

from sqlalchemy.orm import Session

from app.core.symbols import normalize_symbol as normalize_canonical_symbol
from app.models.mission import Mission
from app.models.watchlist import WatchlistItem

# Tolerance -> defaults. ``risk_per_trade_pct`` is always derived from the
# tolerance because the Mission table stores only the explicit limits.
TOLERANCE_DEFAULTS: dict[str, dict[str, float | int]] = {
    "conservadora": {
        "risk_per_trade_pct": 0.005,
        "max_position_pct": 0.20,
        "max_daily_loss_pct": 0.03,
        "max_positions": 5,
    },
    "moderada": {
        "risk_per_trade_pct": 0.01,
        "max_position_pct": 0.25,
        "max_daily_loss_pct": 0.05,
        "max_positions": 5,
    },
    "agresiva": {
        "risk_per_trade_pct": 0.02,
        "max_position_pct": 0.35,
        "max_daily_loss_pct": 0.08,
        "max_positions": 8,
    },
}

_DEFAULT_TOLERANCE = "moderada"
_DEFAULT_NAME = "Misión principal"
_DEFAULT_REFERENCE_CAPITAL = 10_000.0
_MAX_NAME = 200
_MAX_POSITIONS = 20
_MISSION_FIELDS = frozenset(
    {
        "name",
        "reference_capital",
        "tolerance",
        "universe",
        "max_position_pct",
        "max_daily_loss_pct",
        "max_positions",
    }
)


def _positive_float(value: object, field: str) -> float:
    """Return a finite float > 0 or raise ``ValueError``."""
    if isinstance(value, bool):
        raise ValueError(f"{field} debe ser un número finito mayor que 0")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{field} debe ser un número finito mayor que 0"
        ) from exc
    if not math.isfinite(numeric) or numeric <= 0:
        raise ValueError(f"{field} debe ser un número finito mayor que 0")
    return numeric


def _bounded_pct(value: object, field: str) -> float:
    """Return a finite fraction in (0, 1] or raise ``ValueError``."""
    if isinstance(value, bool):
        raise ValueError(f"{field} debe estar entre 0 (exclusivo) y 1")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{field} debe estar entre 0 (exclusivo) y 1"
        ) from exc
    if not math.isfinite(numeric) or not 0 < numeric <= 1:
        raise ValueError(f"{field} debe estar entre 0 (exclusivo) y 1")
    return numeric


def _bounded_positions(value: object, field: str) -> int:
    """Return an integer in 1..20 or raise ``ValueError``."""
    if isinstance(value, bool):
        raise ValueError(f"{field} debe ser un entero entre 1 y {_MAX_POSITIONS}")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{field} debe ser un entero entre 1 y {_MAX_POSITIONS}"
        ) from exc
    if not math.isfinite(numeric) or not numeric.is_integer():
        raise ValueError(f"{field} debe ser un entero entre 1 y {_MAX_POSITIONS}")
    positions = int(numeric)
    if not 1 <= positions <= _MAX_POSITIONS:
        raise ValueError(f"{field} debe ser un entero entre 1 y {_MAX_POSITIONS}")
    return positions


def _validate_tolerance(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("tolerancia inválida")
    tolerance = value.strip().lower()
    if tolerance not in TOLERANCE_DEFAULTS:
        raise ValueError(
            "tolerancia inválida: usa "
            + ", ".join(TOLERANCE_DEFAULTS)
        )
    return tolerance


def _validate_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("name debe ser texto")
    name = value.strip()
    if not name:
        raise ValueError("name no puede estar vacío")
    if len(name) > _MAX_NAME:
        raise ValueError(f"name no puede superar {_MAX_NAME} caracteres")
    return name


def _normalize_symbol(value: object) -> str:
    """Canonicalize with the shared symbol helper (indices/FX included)."""
    try:
        return normalize_canonical_symbol(value)
    except ValueError as exc:
        raise ValueError(
            "símbolo inválido: usa 1-15 caracteres A-Z, 0-9, '.', '-', '^' o '='"
        ) from exc


def _normalize_symbols(values: list[object]) -> list[str]:
    """Normalize, validate and de-duplicate preserving the first occurrence."""
    seen: set[str] = set()
    symbols: list[str] = []
    for value in values:
        symbol = _normalize_symbol(value)
        if symbol not in seen:
            seen.add(symbol)
            symbols.append(symbol)
    return symbols


def _parse_universe_json(raw: object) -> list[str]:
    """Read a stored universe; raise ``ValueError`` when it is corrupt."""
    if not isinstance(raw, str):
        raise ValueError("universe_json inválido")
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("universe_json inválido") from exc
    if not isinstance(parsed, list):
        raise ValueError("universe_json debe ser una lista")
    return _normalize_symbols(parsed)


def _validate_universe(db: Session, value: object) -> list[str]:
    """Normalize and require every symbol to exist in the watchlist."""
    if not isinstance(value, list):
        raise ValueError("universe debe ser una lista de símbolos")
    symbols = _normalize_symbols(value)
    known = {
        str(row[0]).strip().upper()
        for row in db.query(WatchlistItem.symbol).all()
    }
    unknown = [symbol for symbol in symbols if symbol not in known]
    if unknown:
        raise ValueError(
            "símbolos fuera de la watchlist: " + ", ".join(unknown)
        )
    return symbols


def _existing_universe(mission: Mission) -> list[str]:
    """Best-effort read of the stored universe for partial updates."""
    try:
        return _parse_universe_json(mission.universe_json)
    except ValueError:
        return []


def get_mission(db: Session) -> Mission | None:
    """Return the singleton mission, or ``None`` when it was never created."""
    return db.get(Mission, 1)


def mission_settings(db: Session) -> dict | None:
    """Return the validated mission values, or ``None`` when absent/corrupt.

    Never raises: a corrupt row falls back to the ``portfolio.*`` settings.
    """
    mission = get_mission(db)
    if mission is None:
        return None
    try:
        tolerance = _validate_tolerance(mission.tolerance)
        reference_capital = _positive_float(
            mission.reference_capital, "reference_capital"
        )
        max_position_pct = _bounded_pct(
            mission.max_position_pct, "max_position_pct"
        )
        max_daily_loss_pct = _bounded_pct(
            mission.max_daily_loss_pct, "max_daily_loss_pct"
        )
        max_positions = _bounded_positions(
            mission.max_positions, "max_positions"
        )
        universe = _parse_universe_json(mission.universe_json)
    except (TypeError, ValueError):
        return None

    profile = TOLERANCE_DEFAULTS[tolerance]
    return {
        "reference_capital": reference_capital,
        "tolerance": tolerance,
        "risk_per_trade_pct": float(profile["risk_per_trade_pct"]),
        "max_position_pct": max_position_pct,
        "max_daily_loss_pct": max_daily_loss_pct,
        "max_positions": max_positions,
        "universe": universe,
    }


def mission_universe(db: Session) -> list[str]:
    """Return the normalized mission universe; ``[]`` means the whole list."""
    settings = mission_settings(db)
    if settings is None:
        return []
    return list(settings["universe"])


def upsert_mission(db: Session, values: dict[str, object]) -> Mission:
    """Create or update the singleton mission, validating the merged row.

    Partial updates merge over the stored values. When the tolerance changes,
    limits that were not passed explicitly move to the new tolerance defaults;
    an explicit value always wins. Creating with partial values fills the
    missing sizing fields from the tolerance defaults and the reference
    capital defaults to 10,000. A corrupt stored row is rebuilt from those
    defaults. Raises ``ValueError`` on invalid input.
    """
    if not isinstance(values, dict):
        raise ValueError("la misión debe ser un objeto")
    unknown = set(values) - _MISSION_FIELDS
    if unknown:
        raise ValueError(
            "campos no editables: " + ", ".join(sorted(unknown))
        )

    existing = get_mission(db)
    current = mission_settings(db)
    if current is not None:
        base_tolerance = current["tolerance"]
    elif existing is not None:
        try:
            base_tolerance = _validate_tolerance(existing.tolerance)
        except ValueError:
            base_tolerance = _DEFAULT_TOLERANCE
    else:
        base_tolerance = _DEFAULT_TOLERANCE
    tolerance = _validate_tolerance(values.get("tolerance", base_tolerance))
    defaults = TOLERANCE_DEFAULTS[tolerance]
    same_profile = current is not None and current["tolerance"] == tolerance

    def merged_pct(field: str) -> float:
        if field in values:
            return _bounded_pct(values[field], field)
        if same_profile and current is not None:
            return float(current[field])
        return float(defaults[field])

    if "reference_capital" in values:
        reference_capital = _positive_float(
            values["reference_capital"], "reference_capital"
        )
    elif current is not None:
        reference_capital = float(current["reference_capital"])
    else:
        reference_capital = _DEFAULT_REFERENCE_CAPITAL

    if "max_positions" in values:
        max_positions = _bounded_positions(
            values["max_positions"], "max_positions"
        )
    elif same_profile and current is not None:
        max_positions = int(current["max_positions"])
    else:
        max_positions = int(defaults["max_positions"])

    if "name" in values:
        name = _validate_name(values["name"])
    elif existing is not None and existing.name:
        name = existing.name
    else:
        name = _DEFAULT_NAME

    if "universe" in values:
        universe = _validate_universe(db, values["universe"])
    elif current is not None:
        # Revalidate the merged (stored) universe on every upsert: a symbol
        # removed from the watchlist must not survive a partial update.
        universe = _validate_universe(db, current["universe"])
    elif existing is not None:
        universe = _validate_universe(db, _existing_universe(existing))
    else:
        universe = []

    mission = existing if existing is not None else Mission(id=1)
    mission.name = name
    mission.reference_capital = reference_capital
    mission.tolerance = tolerance
    mission.universe_json = json.dumps(universe)
    mission.max_position_pct = merged_pct("max_position_pct")
    mission.max_daily_loss_pct = merged_pct("max_daily_loss_pct")
    mission.max_positions = max_positions
    if existing is None:
        db.add(mission)
    db.commit()
    db.refresh(mission)
    return mission
