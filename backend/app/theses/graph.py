"""Thesis graph and paper-position outcome helpers (read-only).

The graph is built only from persisted rows: a mission, the latest theses,
their evidence items, signals and paper positions. No node is invented for a
row that does not exist and nothing here mutates the database.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.mission.service import get_mission
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.portfolio.service import latest_price_details

NO_PRICE_REASON = "Sin precio de cierre disponible"
NO_ENTRY_PRICE_REASON = "Sin precio de entrada registrado"
NO_EXIT_PRICE_REASON = "Sin precio de salida disponible"
PRE_ENTRY_PRICE_REASON = "Sin precio posterior a la entrada"


def _json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _iso_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _finite(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def position_outcome(db: Session, position: PaperPosition) -> dict:
    """Return the hypothetical result of one paper position.

    A closed position uses its exit price/date; an open one uses the latest
    stored close only when that bar is dated on/after ``entry_date`` (the same
    guard ``portfolio_snapshot`` applies). Without a usable price ``pnl`` is
    ``None`` and a specific ``reason`` explains why, so callers never display
    a fake zero or a P&L for a period before the trade existed.
    """
    quantity = _finite(position.quantity) or 0.0
    entry = _finite(position.entry_price)
    status = position.status or "open"
    as_of: str | None = None
    price: float | None = None
    pnl: float | None = None
    reason: str | None = None

    if status == "closed":
        price = _finite(position.exit_price)
        if position.exit_date is not None:
            as_of = position.exit_date.isoformat()
        if price is None:
            reason = NO_EXIT_PRICE_REASON
        elif entry is None:
            reason = NO_ENTRY_PRICE_REASON
        else:
            realized = _finite(position.realized_pnl)
            pnl = (
                realized
                if realized is not None
                else (price - entry) * quantity
            )
    else:
        if position.entry_date is None:
            reason = PRE_ENTRY_PRICE_REASON
        else:
            symbol = str(position.symbol).strip().upper()
            detail = latest_price_details(db, [symbol]).get(symbol)
            if detail is None:
                reason = NO_PRICE_REASON
            else:
                day = detail.get("date")
                if day is None or day < position.entry_date:
                    reason = PRE_ENTRY_PRICE_REASON
                else:
                    price = _finite(detail.get("price"))
                    if price is None:
                        reason = NO_PRICE_REASON
                    elif entry is None:
                        reason = NO_ENTRY_PRICE_REASON
                    else:
                        as_of = day.isoformat()
                        pnl = (price - entry) * quantity

    cost = (entry or 0.0) * quantity
    pnl_pct = pnl / cost if pnl is not None and cost > 0 else None

    outcome = {
        "symbol": position.symbol,
        "status": status,
        "current_price": price,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
        "as_of": as_of,
    }
    if reason is None and (price is None or pnl is None):
        reason = NO_PRICE_REASON
    if reason is not None:
        outcome["reason"] = reason
    return outcome


def _mission_node(mission) -> dict:
    return {
        "id": "mission:1",
        "label": mission.name or "Misión",
        "type": "mission",
        "name": mission.name,
        "tolerance": mission.tolerance,
        "reference_capital": mission.reference_capital,
    }


def _thesis_node(thesis: Thesis) -> dict:
    return {
        "id": f"thesis:{thesis.id}",
        "label": thesis.symbol,
        "type": "thesis",
        "symbol": thesis.symbol,
        "action": thesis.action,
        "gate_status": thesis.gate_status,
        "confidence": thesis.confidence,
        "created_at": _iso_datetime(thesis.created_at),
    }


def _evidence_nodes(thesis: Thesis) -> tuple[list[dict], list[dict]]:
    nodes: list[dict] = []
    edges: list[dict] = []
    for index, item in enumerate(_json_list(thesis.evidence_json)):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "evidence")
        node_id = f"evidence:{thesis.id}:{index}"
        nodes.append(
            {
                "id": node_id,
                "label": kind,
                "type": "evidence",
                "thesis_id": thesis.id,
                "kind": kind,
                "ref": item.get("ref"),
                "detail": item.get("detail"),
            }
        )
        edges.append(
            {
                "source": node_id,
                "target": f"thesis:{thesis.id}",
                "kind": "proves",
            }
        )
    return nodes, edges


def _signal_node(signal: Signal) -> dict:
    return {
        "id": f"signal:{signal.id}",
        "label": signal.symbol,
        "type": "signal",
        "thesis_id": signal.thesis_id,
        "symbol": signal.symbol,
        "action": signal.action,
        "status": signal.status,
        "entry": signal.entry,
        "stop": signal.stop,
        "target": signal.target,
        "confidence": signal.confidence,
        "created_at": _iso_datetime(signal.created_at),
    }


def _position_node(position: PaperPosition) -> dict:
    return {
        "id": f"position:{position.id}",
        "label": position.symbol,
        "type": "position",
        "thesis_id": position.thesis_id,
        "signal_id": position.signal_id,
        "symbol": position.symbol,
        "quantity": position.quantity,
        "entry_price": position.entry_price,
        "status": position.status,
        "entry_date": (
            position.entry_date.isoformat()
            if position.entry_date is not None
            else None
        ),
    }


def thesis_graph(db: Session, limit: int = 20) -> dict:
    """Return ``{"nodes": [...], "edges": [...]}`` for the latest theses."""
    limit = max(1, min(int(limit), 100))
    theses = (
        db.query(Thesis)
        .order_by(Thesis.created_at.desc(), Thesis.id.desc())
        .limit(limit)
        .all()
    )
    mission = get_mission(db)
    nodes: list[dict] = []
    edges: list[dict] = []
    if mission is not None:
        nodes.append(_mission_node(mission))
    if not theses:
        return {"nodes": nodes, "edges": edges}

    thesis_ids = [thesis.id for thesis in theses]
    signals = (
        db.query(Signal)
        .filter(Signal.thesis_id.in_(thesis_ids))
        .order_by(Signal.id)
        .all()
    )
    positions = (
        db.query(PaperPosition)
        .filter(PaperPosition.thesis_id.in_(thesis_ids))
        .order_by(PaperPosition.id)
        .all()
    )
    signal_ids = {signal.id for signal in signals}
    signals_by_thesis: dict[int, list[Signal]] = {}
    for signal in signals:
        signals_by_thesis.setdefault(signal.thesis_id, []).append(signal)
    positions_by_thesis: dict[int, list[PaperPosition]] = {}
    for position in positions:
        positions_by_thesis.setdefault(position.thesis_id, []).append(
            position
        )

    for thesis in theses:
        nodes.append(_thesis_node(thesis))
        thesis_node_id = f"thesis:{thesis.id}"
        if mission is not None:
            edges.append(
                {
                    "source": "mission:1",
                    "target": thesis_node_id,
                    "kind": "spawns",
                }
            )

        evidence_nodes, evidence_edges = _evidence_nodes(thesis)
        nodes.extend(evidence_nodes)
        edges.extend(evidence_edges)

        for signal in signals_by_thesis.get(thesis.id, []):
            nodes.append(_signal_node(signal))
            edges.append(
                {
                    "source": thesis_node_id,
                    "target": f"signal:{signal.id}",
                    "kind": "yields",
                }
            )

        for position in positions_by_thesis.get(thesis.id, []):
            nodes.append(_position_node(position))
            if (
                position.signal_id is not None
                and position.signal_id in signal_ids
            ):
                edges.append(
                    {
                        "source": f"signal:{position.signal_id}",
                        "target": f"position:{position.id}",
                        "kind": "yields",
                    }
                )
            outcome = position_outcome(db, position)
            nodes.append(
                {
                    "id": f"result:{position.id}",
                    "label": position.symbol,
                    "type": "result",
                    "position_id": position.id,
                    **outcome,
                }
            )
            edges.append(
                {
                    "source": f"position:{position.id}",
                    "target": f"result:{position.id}",
                    "kind": "yields",
                }
            )

    return {"nodes": nodes, "edges": edges}
