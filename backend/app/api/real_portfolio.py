"""Read-only real portfolio API: CRUD and CSV import, never an order.

The real portfolio is a manual record of the user's holdings. These endpoints
can only read, create, update or delete that record; there is no route to
trade, execute, submit an order or reach a broker, and none is ever added.
"""

from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.real import RealPosition
from app.models.user import User
from app.portfolio.real import (
    create_real_position,
    delete_real_position,
    import_real_positions_csv,
    real_portfolio_snapshot,
    update_real_position,
)
from app.services.audit import record_audit

_SYMBOL_RE = re.compile(r"[A-Z0-9.\-]{1,20}")
_MAX_NOTES = 500
_MAX_CSV_CHARS = 200_000

router = APIRouter(
    prefix="/real-portfolio",
    tags=["real-portfolio"],
    dependencies=[Depends(get_current_user)],
)


class _RealPositionFields(BaseModel):
    """Shared validation for create/update payloads."""

    model_config = ConfigDict(extra="forbid")

    symbol: str | None = None
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    avg_cost: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    opened_at: date | None = None
    notes: str | None = Field(default=None, max_length=_MAX_NOTES)

    @field_validator("symbol", mode="before")
    @classmethod
    def _normalize_symbol(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("símbolo inválido")
        symbol = value.strip().upper()
        if not _SYMBOL_RE.fullmatch(symbol):
            raise ValueError(
                "símbolo inválido: usa 1-20 caracteres A-Z, 0-9, '.' o '-'"
            )
        return symbol

    @field_validator("quantity", "avg_cost", mode="before")
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("debe ser un número finito mayor que 0")
        return value


class RealPositionIn(_RealPositionFields):
    """Full payload for creating a real position."""

    symbol: str
    quantity: float
    avg_cost: float
    notes: str | None = ""


class RealPositionPatch(_RealPositionFields):
    """Partial payload: only the provided fields change."""


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv: str = Field(min_length=1, max_length=_MAX_CSV_CHARS)


def _serialize(position: RealPosition) -> dict:
    return {
        "id": position.id,
        "symbol": position.symbol,
        "quantity": position.quantity,
        "avg_cost": position.avg_cost,
        "opened_at": (
            position.opened_at.isoformat()
            if position.opened_at is not None
            else None
        ),
        "notes": position.notes or "",
    }


def _symbol_exists(db: Session, symbol: str) -> bool:
    return (
        db.query(RealPosition).filter(RealPosition.symbol == symbol).first()
        is not None
    )


def _duplicate_error(symbol: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"ya existe una posición real para {symbol}",
    )


@router.get("")
def get_real_portfolio(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return the read-only real portfolio marked to market."""
    return real_portfolio_snapshot(db)


@router.post("", status_code=status.HTTP_201_CREATED)
def add_real_position(
    body: RealPositionIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Create one manually entered real position."""
    try:
        position = create_real_position(
            db,
            symbol=body.symbol,
            quantity=body.quantity,
            avg_cost=body.avg_cost,
            opened_at=body.opened_at,
            notes=body.notes or "",
        )
    except ValueError as exc:
        if _symbol_exists(db, body.symbol):
            raise _duplicate_error(body.symbol) from exc
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    record_audit(
        db,
        actor=h.username,
        action="real_portfolio.created",
        detail={"id": position.id, "symbol": position.symbol},
    )
    return _serialize(position)


@router.put("/{position_id}")
def edit_real_position(
    position_id: int,
    body: RealPositionPatch,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Update only the provided fields of a real position."""
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="no hay campos para actualizar",
        )
    try:
        position = update_real_position(db, position_id, **fields)
    except ValueError as exc:
        symbol = fields.get("symbol")
        if isinstance(symbol, str) and _symbol_exists(db, symbol):
            raise _duplicate_error(symbol) from exc
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    if position is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="posición real no encontrada",
        )
    record_audit(
        db,
        actor=h.username,
        action="real_portfolio.updated",
        detail={
            "id": position.id,
            "symbol": position.symbol,
            "fields": sorted(fields),
        },
    )
    return _serialize(position)


@router.delete("/{position_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_real_position(
    position_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a real position; nothing is sent to any broker."""
    position = db.get(RealPosition, position_id)
    if position is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="posición real no encontrada",
        )
    symbol = position.symbol
    delete_real_position(db, position_id)
    record_audit(
        db,
        actor=h.username,
        action="real_portfolio.deleted",
        detail={"id": position_id, "symbol": symbol},
    )


@router.post("/import")
def import_real_portfolio(
    body: ImportIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Upsert real positions from CSV; per-row errors do not abort."""
    try:
        result = import_real_positions_csv(db, body.csv)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    record_audit(
        db,
        actor=h.username,
        action="real_portfolio.imported",
        detail={
            "imported": result["imported"],
            "updated": result["updated"],
            "errors": len(result["errors"]),
        },
    )
    return result
