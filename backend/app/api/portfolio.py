"""Paper portfolio API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.paper import PaperPosition
from app.portfolio.service import (
    get_account,
    latest_prices,
    portfolio_snapshot,
    reset_portfolio,
)

router = APIRouter(
    prefix="/portfolio",
    tags=["portfolio"],
    dependencies=[Depends(get_current_user)],
)


class ResetIn(BaseModel):
    initial_cash: float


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
        reset_portfolio(db, body.initial_cash)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _snapshot(db)
