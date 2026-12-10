"""Market graph: watchlist instruments, sectors and correlations."""

from __future__ import annotations

import math

from sqlalchemy.orm import Session

from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.watchlist import WatchlistItem


def _returns(db: Session, symbol: str, days: int = 90) -> dict:
    rows = (
        db.query(Bar)
        .filter(Bar.symbol == symbol)
        .order_by(Bar.date.desc())
        .limit(days + 1)
        .all()
    )
    rows = list(reversed(rows))
    series: dict = {}
    for index in range(1, len(rows)):
        previous = rows[index - 1].close
        current = rows[index].close
        if previous and current:
            series[rows[index].date] = current / previous - 1
    return series


def _pearson(left: list[float], right: list[float]) -> float | None:
    count = len(left)
    if count < 2:
        return None
    mean_left = sum(left) / count
    mean_right = sum(right) / count
    numerator = sum(
        (x - mean_left) * (y - mean_right)
        for x, y in zip(left, right, strict=False)
    )
    left_var = math.sqrt(sum((x - mean_left) ** 2 for x in left))
    right_var = math.sqrt(sum((y - mean_right) ** 2 for y in right))
    if left_var == 0 or right_var == 0:
        return None
    return numerator / (left_var * right_var)


def market_graph(db: Session) -> dict:
    items = db.query(WatchlistItem).order_by(WatchlistItem.symbol).all()
    symbols = [item.symbol for item in items]
    instruments = {
        instrument.symbol: instrument
        for instrument in db.query(Instrument)
        .filter(Instrument.symbol.in_(symbols))
        .all()
    } if symbols else {}

    nodes: list[dict] = []
    edges: list[dict] = []
    sectors: set[str] = set()
    returns: dict[str, dict] = {}

    for item in items:
        instrument = instruments.get(item.symbol)
        sector = (instrument.sector if instrument else None) or "Unknown"
        sectors.add(sector)
        nodes.append(
            {
                "id": item.symbol,
                "label": item.symbol,
                "name": instrument.name if instrument else item.symbol,
                "type": "instrument",
                "sector": sector,
            }
        )
        edges.append(
            {
                "source": item.symbol,
                "target": f"sector:{sector}",
                "kind": "sector",
            }
        )
        returns[item.symbol] = _returns(db, item.symbol)

    for sector in sorted(sectors):
        nodes.append(
            {"id": f"sector:{sector}", "label": sector, "type": "sector"}
        )

    pairs: list[tuple[float, str, str, float]] = []
    for left_index in range(len(symbols)):
        for right_index in range(left_index + 1, len(symbols)):
            left_symbol = symbols[left_index]
            right_symbol = symbols[right_index]
            common = sorted(
                set(returns[left_symbol]) & set(returns[right_symbol])
            )
            if len(common) < 30:
                continue
            correlation = _pearson(
                [returns[left_symbol][day] for day in common],
                [returns[right_symbol][day] for day in common],
            )
            if correlation is not None and abs(correlation) >= 0.6:
                pairs.append(
                    (
                        abs(correlation),
                        left_symbol,
                        right_symbol,
                        correlation,
                    )
                )

    pairs.sort(reverse=True)
    for _, left_symbol, right_symbol, correlation in pairs[:20]:
        edges.append(
            {
                "source": left_symbol,
                "target": right_symbol,
                "kind": "correlation",
                "weight": round(correlation, 3),
            }
        )

    return {"nodes": nodes, "edges": edges}
