"""Paper portfolio API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.locks import LockBusy
from app.models.paper import PaperPosition
from app.portfolio.service import (
    get_account,
    latest_prices,
    portfolio_snapshot,
    reset_portfolio,
)
from app.services.audit import record_audit

router = APIRouter(
    prefix="/portfolio",
    tags=["portfolio"],
    dependencies=[Depends(get_current_user)],
)


class ResetIn(BaseModel):
    initial_cash: float

    @field_validator("initial_cash", mode="before")
    @classmethod
    def _reject_bool(cls, value):
        if isinstance(value, bool):
            raise ValueError("initial_cash must be a number")
        return value


def _snapshot(db: Session) -> dict:
    account = get_account(db)
    symbols = [
        row.symbol
        for row in db.query(PaperPosition)
        .filter(PaperPosition.status == "open")
        .all()
    ]
    prices = latest_prices(db, symbols)
    snapshot = portfolio_snapshot(db, prices)
    positions = [
        {
            "symbol": row["symbol"],
            "quantity": row["quantity"],
            "entry_price": row["entry_price"],
            "current_price": row["price"],
            "price_available": row["price_available"],
            "price_as_of": row["price_as_of"],
            "stale": row["stale"],
            "market_value": row["market_value"],
            "unrealized_pnl": row["pnl"],
            "stop": row["stop"],
            "target": row["target"],
            "thesis_id": row["thesis_id"],
            "status": "open",
        }
        for row in snapshot["positions"]
    ]
    return {
        "simulated": True,
        "account": {
            "initial_cash": account.initial_cash,
            "cash": account.cash,
        },
        "equity": snapshot["equity"],
        "pnl_total": snapshot["pnl_total"],
        "return_pct": snapshot["return_pct"],
        "realized_pnl": snapshot["realized"],
        "unrealized_pnl": snapshot["unrealized"],
        "positions": positions,
    }


@router.get("")
def get_portfolio(
    h=Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return _snapshot(db)


@router.post("/reset")
def reset(
    body: ResetIn,
    h=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        account = reset_portfolio(db, body.initial_cash)
    except LockBusy as exc:
        raise HTTPException(
            status_code=409,
            detail="Otra operación de cartera está en curso",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_audit(
        db,
        actor=h.username,
        action="portfolio.reset",
        detail={"initial_cash": account.initial_cash},
    )
    return _snapshot(db)
