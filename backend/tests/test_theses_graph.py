"""Tests for the thesis graph and the thesis detail outcome."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from app.models.bar import Bar
from app.models.mission import Mission
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.theses.graph import (
    NO_EXIT_PRICE_REASON,
    PRE_ENTRY_PRICE_REASON,
    thesis_graph,
)

EVIDENCE = [
    {
        "kind": "price",
        "ref": "AAPL@2024-01-02",
        "detail": "Cierre 100.0 el 2024-01-02",
    },
    {
        "kind": "chart_vision",
        "ref": "AAPL@2024-01-02",
        "detail": "Canal alcista con soporte en la media.",
        "model": "vision-model",
        "image_hash": "a" * 64,
    },
]

PLAIN_EVIDENCE = [
    {"kind": "indicator", "ref": "rsi14", "detail": "RSI14 62"},
]


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def add_mission(db) -> Mission:
    row = Mission(
        id=1,
        name="Misión principal",
        reference_capital=10_000.0,
        tolerance="moderada",
        universe_json="[]",
        max_position_pct=0.25,
        max_daily_loss_pct=0.05,
        max_positions=5,
    )
    db.add(row)
    db.commit()
    return row


def add_thesis(
    db,
    *,
    created_at: datetime = datetime(2024, 1, 2, tzinfo=UTC),
    evidence: list[dict] | None = None,
    symbol: str = "AAPL",
) -> Thesis:
    row = Thesis(
        symbol=symbol,
        action="buy",
        confidence=0.7,
        entry=100.0,
        stop=95.0,
        target=110.0,
        horizon_days=30,
        thesis_text="texto",
        evidence_json=json.dumps(evidence or PLAIN_EVIDENCE),
        risks_json="[]",
        agent_outputs_json="{}",
        gate_status="approved",
        gate_reasons_json="[]",
        model="fake-model",
        usage_json='{"total_tokens": 15}',
        created_at=created_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def add_signal(
    db, thesis: Thesis, *, dedupe_key: str = "thesis-signal", side: str = "buy"
) -> Signal:
    row = Signal(
        thesis_id=thesis.id,
        symbol=thesis.symbol,
        action=side,
        entry=100.0,
        stop=95.0,
        target=110.0,
        confidence=0.7,
        size_qty=10.0,
        risk_dollars=50.0,
        dedupe_key=dedupe_key,
        status="created",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def add_position(
    db,
    thesis: Thesis,
    signal: Signal | None,
    *,
    status: str = "open",
    exit_price: float | None = None,
    exit_date: date | None = None,
    realized_pnl: float | None = None,
    entry_date: date = date(2024, 1, 2),
) -> PaperPosition:
    row = PaperPosition(
        symbol=thesis.symbol,
        quantity=10.0,
        entry_price=100.0,
        entry_date=entry_date,
        stop=95.0,
        target=110.0,
        thesis_id=thesis.id,
        signal_id=signal.id if signal is not None else None,
        status=status,
        exit_price=exit_price,
        exit_date=exit_date,
        realized_pnl=realized_pnl,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def add_bar(
    db,
    *,
    symbol: str = "AAPL",
    day: date = date(2024, 1, 5),
    close: float = 105.0,
) -> Bar:
    row = Bar(
        symbol=symbol,
        date=day,
        open=close - 0.5,
        high=close + 0.5,
        low=close - 0.5,
        close=close,
        volume=1_000,
    )
    db.add(row)
    db.commit()
    return row


def nodes_by_id(graph: dict) -> dict[str, dict]:
    return {node["id"]: node for node in graph["nodes"]}


def edge_set(graph: dict) -> set[tuple[str, str, str]]:
    return {
        (edge["source"], edge["target"], edge["kind"])
        for edge in graph["edges"]
    }


def test_graph_links_mission_thesis_signal_position(client, db):
    add_mission(db)
    thesis = add_thesis(db, evidence=EVIDENCE)
    signal = add_signal(db, thesis)
    position = add_position(db, thesis, signal)
    add_bar(db)

    graph = thesis_graph(db)
    nodes = nodes_by_id(graph)

    assert len(nodes) == len(graph["nodes"])
    assert set(nodes) == {
        "mission:1",
        f"thesis:{thesis.id}",
        f"evidence:{thesis.id}:0",
        f"evidence:{thesis.id}:1",
        f"signal:{signal.id}",
        f"position:{position.id}",
        f"result:{position.id}",
    }

    edges = edge_set(graph)
    assert len(edges) == len(graph["edges"])
    assert ("mission:1", f"thesis:{thesis.id}", "spawns") in edges
    assert (
        f"evidence:{thesis.id}:0",
        f"thesis:{thesis.id}",
        "proves",
    ) in edges
    assert (
        f"evidence:{thesis.id}:1",
        f"thesis:{thesis.id}",
        "proves",
    ) in edges
    assert (
        f"thesis:{thesis.id}",
        f"signal:{signal.id}",
        "yields",
    ) in edges
    assert (
        f"signal:{signal.id}",
        f"position:{position.id}",
        "yields",
    ) in edges
    assert (
        f"position:{position.id}",
        f"result:{position.id}",
        "yields",
    ) in edges

    thesis_node = nodes[f"thesis:{thesis.id}"]
    assert thesis_node["type"] == "thesis"
    assert thesis_node["symbol"] == "AAPL"
    assert thesis_node["action"] == "buy"
    assert thesis_node["gate_status"] == "approved"
    assert thesis_node["confidence"] == pytest.approx(0.7)
    assert thesis_node["created_at"].startswith("2024-01-02")

    vision_node = nodes[f"evidence:{thesis.id}:1"]
    assert vision_node["type"] == "evidence"
    assert vision_node["kind"] == "chart_vision"
    assert vision_node["ref"] == "AAPL@2024-01-02"
    assert vision_node["label"] == "chart_vision"

    signal_node = nodes[f"signal:{signal.id}"]
    assert signal_node["type"] == "signal"
    assert signal_node["status"] == "created"
    assert signal_node["entry"] == pytest.approx(100.0)
    assert signal_node["stop"] == pytest.approx(95.0)
    assert signal_node["target"] == pytest.approx(110.0)

    position_node = nodes[f"position:{position.id}"]
    assert position_node["type"] == "position"
    assert position_node["quantity"] == pytest.approx(10.0)
    assert position_node["entry_price"] == pytest.approx(100.0)
    assert position_node["status"] == "open"

    result_node = nodes[f"result:{position.id}"]
    assert result_node["type"] == "result"
    assert result_node["symbol"] == "AAPL"
    assert result_node["status"] == "open"
    assert result_node["current_price"] == pytest.approx(105.0)
    assert result_node["pnl"] == pytest.approx(50.0)
    assert result_node["pnl_pct"] == pytest.approx(0.05)
    assert result_node["as_of"] == "2024-01-05"


def test_graph_closed_result_uses_exit_price(client, db):
    add_mission(db)
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    position = add_position(
        db,
        thesis,
        signal,
        status="closed",
        exit_price=110.0,
        exit_date=date(2024, 1, 10),
        realized_pnl=100.0,
    )
    # A newer bar must not override the realised exit.
    add_bar(db, day=date(2024, 1, 12), close=99.0)

    graph = thesis_graph(db)
    result = nodes_by_id(graph)[f"result:{position.id}"]

    assert result["status"] == "closed"
    assert result["current_price"] == pytest.approx(110.0)
    assert result["pnl"] == pytest.approx(100.0)
    assert result["pnl_pct"] == pytest.approx(0.1)
    assert result["as_of"] == "2024-01-10"


def test_graph_without_price_has_null_pnl_and_reason(client, db):
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    position = add_position(db, thesis, signal)

    graph = thesis_graph(db)
    result = nodes_by_id(graph)[f"result:{position.id}"]

    assert result["current_price"] is None
    assert result["pnl"] is None
    assert result["pnl_pct"] is None
    assert result["as_of"] is None
    assert result["reason"]


def test_graph_open_result_ignores_bar_before_entry(client, db):
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    position = add_position(db, thesis, signal)
    add_bar(db, day=date(2024, 1, 1), close=99.0)

    graph = thesis_graph(db)
    result = nodes_by_id(graph)[f"result:{position.id}"]

    assert result["current_price"] is None
    assert result["pnl"] is None
    assert result["pnl_pct"] is None
    assert result["as_of"] is None
    assert result["reason"] == PRE_ENTRY_PRICE_REASON


def test_graph_closed_result_without_exit_price_has_null_pnl(client, db):
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    position = add_position(
        db,
        thesis,
        signal,
        status="closed",
        exit_date=date(2024, 1, 10),
        realized_pnl=100.0,
    )
    add_bar(db)

    graph = thesis_graph(db)
    result = nodes_by_id(graph)[f"result:{position.id}"]

    assert result["current_price"] is None
    assert result["pnl"] is None
    assert result["pnl_pct"] is None
    assert result["reason"] == NO_EXIT_PRICE_REASON
    assert NO_EXIT_PRICE_REASON != PRE_ENTRY_PRICE_REASON


def test_graph_includes_every_signal_and_position(client, db):
    thesis = add_thesis(db)
    first_signal = add_signal(db, thesis, dedupe_key="first")
    second_signal = add_signal(db, thesis, dedupe_key="second")
    first_position = add_position(db, thesis, first_signal)
    second_position = add_position(
        db,
        thesis,
        second_signal,
        status="closed",
        exit_price=110.0,
        exit_date=date(2024, 1, 10),
    )

    graph = thesis_graph(db)
    nodes = nodes_by_id(graph)

    for signal in (first_signal, second_signal):
        assert f"signal:{signal.id}" in nodes
    for position in (first_position, second_position):
        assert f"position:{position.id}" in nodes
        assert f"result:{position.id}" in nodes


def test_graph_limit_uses_latest_theses(client, db):
    older = add_thesis(
        db, created_at=datetime(2024, 1, 1, tzinfo=UTC), symbol="MSFT"
    )
    newer = add_thesis(
        db, created_at=datetime(2024, 1, 3, tzinfo=UTC), symbol="AAPL"
    )

    graph = thesis_graph(db, limit=1)
    nodes = nodes_by_id(graph)

    assert f"thesis:{newer.id}" in nodes
    assert f"thesis:{older.id}" not in nodes
    assert not any(
        node_id.startswith(f"evidence:{older.id}:")
        for node_id in nodes
    )


def test_graph_does_not_invent_rows(client, db):
    assert thesis_graph(db) == {"nodes": [], "edges": []}

    thesis = add_thesis(db)
    graph = thesis_graph(db)
    nodes = nodes_by_id(graph)
    edges = edge_set(graph)

    assert set(nodes) == {
        f"thesis:{thesis.id}",
        f"evidence:{thesis.id}:0",
    }
    assert "mission:1" not in nodes
    assert edges == {
        (
            f"evidence:{thesis.id}:0",
            f"thesis:{thesis.id}",
            "proves",
        )
    }


def test_graph_keeps_mission_node_without_theses(client, db):
    add_mission(db)

    graph = thesis_graph(db)

    assert [node["id"] for node in graph["nodes"]] == ["mission:1"]
    assert graph["edges"] == []


def test_graph_routes_are_not_thesis_ids(client):
    headers = auth_headers(client)

    assert client.get("/api/theses/graph", headers=headers).status_code == 200
    assert (
        client.get("/api/analysis/theses/graph", headers=headers).status_code
        == 200
    )


def test_graph_routes_require_auth(client):
    assert client.get("/api/theses/graph").status_code == 401
    assert client.get("/api/analysis/theses/graph").status_code == 401


def test_graph_route_limit_validation(client):
    headers = auth_headers(client)

    assert (
        client.get("/api/theses/graph?limit=0", headers=headers).status_code
        == 422
    )
    assert (
        client.get(
            "/api/theses/graph?limit=101", headers=headers
        ).status_code
        == 422
    )


def test_detail_adds_signal_position_outcome_and_chart_vision(client, db):
    headers = auth_headers(client)
    thesis = add_thesis(db, evidence=EVIDENCE)
    signal = add_signal(db, thesis)
    position = add_position(db, thesis, signal)
    add_bar(db)

    response = client.get(
        f"/api/analysis/theses/{thesis.id}", headers=headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == thesis.id
    assert body["thesis"] == "texto"
    assert body["evidence"] == EVIDENCE
    assert body["signal"]["id"] == signal.id
    assert body["signal"]["status"] == "created"
    assert body["position"]["id"] == position.id
    assert body["position"]["quantity"] == pytest.approx(10.0)
    assert body["outcome"]["status"] == "open"
    assert body["outcome"]["current_price"] == pytest.approx(105.0)
    assert body["outcome"]["pnl"] == pytest.approx(50.0)
    assert body["outcome"]["pnl_pct"] == pytest.approx(0.05)
    assert body["outcome"]["as_of"] == "2024-01-05"
    assert body["chart_vision"]["kind"] == "chart_vision"
    assert body["chart_vision"]["ref"] == "AAPL@2024-01-02"


def test_detail_closed_outcome_uses_exit(client, db):
    headers = auth_headers(client)
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    add_position(
        db,
        thesis,
        signal,
        status="closed",
        exit_price=110.0,
        exit_date=date(2024, 1, 10),
        realized_pnl=100.0,
    )
    add_bar(db, day=date(2024, 1, 12), close=99.0)

    body = client.get(
        f"/api/analysis/theses/{thesis.id}", headers=headers
    ).json()

    assert body["outcome"]["status"] == "closed"
    assert body["outcome"]["current_price"] == pytest.approx(110.0)
    assert body["outcome"]["pnl"] == pytest.approx(100.0)
    assert body["outcome"]["pnl_pct"] == pytest.approx(0.1)
    assert body["outcome"]["as_of"] == "2024-01-10"
    assert body["chart_vision"] is None


def test_detail_without_position_has_empty_extras(client, db):
    headers = auth_headers(client)
    thesis = add_thesis(db)

    body = client.get(
        f"/api/analysis/theses/{thesis.id}", headers=headers
    ).json()

    assert body["signal"] is None
    assert body["position"] is None
    assert body["outcome"] is None
    assert body["chart_vision"] is None


def test_detail_outcome_without_price_has_reason(client, db):
    headers = auth_headers(client)
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    add_position(db, thesis, signal)

    body = client.get(
        f"/api/analysis/theses/{thesis.id}", headers=headers
    ).json()

    assert body["outcome"]["status"] == "open"
    assert body["outcome"]["current_price"] is None
    assert body["outcome"]["pnl"] is None
    assert body["outcome"]["pnl_pct"] is None
    assert body["outcome"]["reason"]


def test_detail_open_outcome_ignores_bar_before_entry(client, db):
    headers = auth_headers(client)
    thesis = add_thesis(db)
    signal = add_signal(db, thesis)
    add_position(db, thesis, signal)
    add_bar(db, day=date(2024, 1, 1), close=99.0)

    body = client.get(
        f"/api/analysis/theses/{thesis.id}", headers=headers
    ).json()

    assert body["outcome"]["current_price"] is None
    assert body["outcome"]["pnl"] is None
    assert body["outcome"]["pnl_pct"] is None
    assert body["outcome"]["as_of"] is None
    assert body["outcome"]["reason"] == PRE_ENTRY_PRICE_REASON


def test_detail_signal_follows_position_signal_id(client, db):
    headers = auth_headers(client)
    thesis = add_thesis(db)
    first = add_signal(db, thesis, dedupe_key="first")
    add_signal(db, thesis, dedupe_key="second")
    add_position(db, thesis, first)

    body = client.get(
        f"/api/analysis/theses/{thesis.id}", headers=headers
    ).json()

    assert body["signal"]["id"] == first.id
