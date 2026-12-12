"""Read-only Mesa endpoints for agents, usage and recent cycles."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.mesa.service import mesa_runs, mesa_status
from app.models.user import User

router = APIRouter(prefix="/mesa", tags=["mesa"])


@router.get("/status")
def get_mesa_status(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return mesa_status(db)


@router.get("/runs")
def get_mesa_runs(
    limit: int = Query(default=20, ge=1, le=100),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return mesa_runs(db, limit=limit)
