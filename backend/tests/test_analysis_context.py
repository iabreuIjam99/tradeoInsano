"""Tests for the point-in-time market context builder."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from app.analysis.context import ContextError, build_context
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem


def insert_market(db, symbol: str = "AAPL", days: int = 120) -> None:
    db.add(
        Instrument(symbol=symbol, name="Apple Inc.", sector="Technology")
    )
    start = date(2024, 1, 1)
    for index in range(days):
        close = 100.0 + index * 0.5
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=close - 0.2,
                high=close + 0.5,
                low=close - 0.5,
                close=close,
                volume=1_000_000 + index,
            )
        )
    for index in range(10):
        db.add(
            NewsItem(
                symbol=symbol,
                title=f"News {index}",
                publisher="Wire",
                link=f"https://example.com/{index}",
                published_at=datetime(2024, 1, 1) + timedelta(days=index),
            )
        )
    db.commit()


def test_build_context(client, db_session):
    insert_market(db_session)

    context = build_context(db_session, "aapl")

    assert context["symbol"] == "AAPL"
    assert context["name"] == "Apple Inc."
    assert context["sector"] == "Technology"
    assert context["as_of"] == "2024-04-29"
    assert len(context["bars"]) == 90
    assert set(context["bars"][0]) == {"date", "close", "volume"}
    assert context["bars"][-1]["date"] == "2024-04-29"
    assert context["indicators"]["sma20"] is not None
    assert len(context["news"]) == 8
    assert context["news"][0]["title"] == "News 9"
    assert set(context["news"][0]) == {
        "title",
        "publisher",
        "published_at",
    }
    assert "api_key" not in json.dumps(context)


def test_build_context_without_bars(client, db_session):
    db_session.add(
        Instrument(symbol="AAPL", name="Apple Inc.", sector="Technology")
    )
    db_session.commit()

    with pytest.raises(ContextError) as exc:
        build_context(db_session, "AAPL")

    assert "No market data for AAPL" in str(exc.value)
