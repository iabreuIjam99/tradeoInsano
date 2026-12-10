"""Watchlist endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.market import _snapshot, get_provider, watchlist_snapshot
from app.data.market import add_to_watchlist
from app.data.yahoo import YahooError, YahooProvider
from app.models.user import User
from app.models.watchlist import WatchlistItem
from app.services.audit import record_audit

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


class WatchlistIn(BaseModel):
    symbol: str


@router.get("")
def list_watchlist(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return {"items": watchlist_snapshot(db)}


@router.post("", status_code=201)
def add_watchlist_symbol(
    body: WatchlistIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: YahooProvider = Depends(get_provider),
) -> dict:
    symbol = body.symbol.strip().upper()
    if not symbol:
        raise HTTPException(status_code=422, detail="Symbol is required")
    try:
        add_to_watchlist(db, symbol, provider)
    except YahooError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_audit(
        db,
        actor=h.username,
        action="watchlist.added",
        detail={"symbol": symbol},
    )
    return _snapshot(db, symbol)


@router.delete("/{symbol}", status_code=204)
def remove_watchlist_symbol(
    symbol: str,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    item = db.get(WatchlistItem, symbol.strip().upper())
    if item is None:
        raise HTTPException(status_code=404, detail="Symbol not in watchlist")
    db.delete(item)
    db.commit()
    record_audit(
        db,
        actor=h.username,
        action="watchlist.removed",
        detail={"symbol": symbol.upper()},
    )
