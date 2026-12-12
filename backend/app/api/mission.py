"""Mission endpoints: singleton profile, defaults, universe and derived limits.

The mission is the product-level source of the paper account limits (G6). The
API never rewrites an existing paper account: ``reference_capital`` only seeds
a new account (or a reset suggestion), while the derived limits are computed
from the reference capital and the selected percentages.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.mission.service import (
    _DEFAULT_NAME,
    _DEFAULT_TOLERANCE,
    TOLERANCE_DEFAULTS,
    get_mission,
    mission_settings,
    upsert_mission,
)
from app.models.user import User
from app.models.watchlist import WatchlistItem
from app.portfolio.service import _DEFAULTS as _PORTFOLIO_DEFAULTS
from app.services.audit import record_audit

router = APIRouter(prefix="/mission", tags=["mission"])

# Design §8.4: the suggested stop is −8% from the entry price.
_STOP_LOSS_PCT = 0.08


class MissionIn(BaseModel):
    """Partial mission payload; omitted fields are merged, not overwritten."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    reference_capital: float | None = None
    tolerance: str | None = None
    universe: list[str] | None = None
    max_position_pct: float | None = None
    max_daily_loss_pct: float | None = None
    max_positions: int | None = None


def _watchlist_symbols(db: Session) -> list[str]:
    return [
        str(row[0])
        for row in db.query(WatchlistItem.symbol)
        .order_by(WatchlistItem.symbol)
        .all()
    ]


def _defaults() -> dict:
    """Return the defaults for a new mission, derived from the catalog."""
    profile = TOLERANCE_DEFAULTS[_DEFAULT_TOLERANCE]
    return {
        "name": _DEFAULT_NAME,
        "reference_capital": float(_PORTFOLIO_DEFAULTS["initial_cash"]),
        "tolerance": _DEFAULT_TOLERANCE,
        "universe": [],
        "max_position_pct": float(profile["max_position_pct"]),
        "max_daily_loss_pct": float(profile["max_daily_loss_pct"]),
        "max_positions": int(profile["max_positions"]),
        "risk_per_trade_pct": float(profile["risk_per_trade_pct"]),
    }


def _limits(values: dict) -> dict:
    """Derive money limits from the reference capital and the percentages."""
    capital = float(values["reference_capital"])
    risk_pct = float(values["risk_per_trade_pct"])
    max_position_pct = float(values["max_position_pct"])
    max_daily_loss_pct = float(values["max_daily_loss_pct"])
    return {
        "reference_capital": capital,
        "risk_per_trade_pct": risk_pct,
        "risk_per_trade_dollars": capital * risk_pct,
        "max_position_pct": max_position_pct,
        "max_position_dollars": capital * max_position_pct,
        "max_daily_loss_pct": max_daily_loss_pct,
        "max_daily_loss_dollars": capital * max_daily_loss_pct,
        "max_positions": int(values["max_positions"]),
        "stop_loss_pct": _STOP_LOSS_PCT,
    }


def _mission_payload(db: Session) -> dict:
    """Build the GET/PUT response from the stored mission or the defaults."""
    settings = mission_settings(db)
    mission_row = get_mission(db)
    mission = None
    if settings is not None and mission_row is not None:
        mission = {
            "name": mission_row.name,
            "reference_capital": settings["reference_capital"],
            "tolerance": settings["tolerance"],
            "universe": list(settings["universe"]),
            "max_position_pct": settings["max_position_pct"],
            "max_daily_loss_pct": settings["max_daily_loss_pct"],
            "max_positions": settings["max_positions"],
            "risk_per_trade_pct": settings["risk_per_trade_pct"],
        }
    limits_values = mission if mission is not None else _defaults()
    return {
        "mission": mission,
        "defaults": _defaults(),
        "universe": _watchlist_symbols(db),
        "limits": _limits(limits_values),
    }


def _audit_detail(mission: dict) -> dict:
    """Non-secret mission values; there are no secrets in this feature."""
    return {
        "name": mission["name"],
        "reference_capital": mission["reference_capital"],
        "tolerance": mission["tolerance"],
        "universe": mission["universe"],
        "max_position_pct": mission["max_position_pct"],
        "max_daily_loss_pct": mission["max_daily_loss_pct"],
        "max_positions": mission["max_positions"],
        "risk_per_trade_pct": mission["risk_per_trade_pct"],
    }


@router.get("")
def get_mission_config(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return _mission_payload(db)


@router.put("")
def put_mission_config(
    body: MissionIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    values = body.model_dump(exclude_unset=True)
    try:
        upsert_mission(db, values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    payload = _mission_payload(db)
    mission = payload["mission"]
    if mission is not None:
        record_audit(
            db,
            actor=h.username,
            action="mission.updated",
            detail=_audit_detail(mission),
        )
    return payload
