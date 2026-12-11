"""Tests for the point-in-time market context builder."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from app.analysis.context import ContextError, build_context
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
from app.services.secrets_store import SecretsStore


def insert_market(db, symbol: str = "AAPL", days: int = 120) -> None:
    db.add(
        Instrument(symbol=symbol, name="Apple Inc.", sector="Technology")
    )
    start = date.today() - timedelta(days=days - 1)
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
    db.add(
        NewsItem(
            symbol=symbol,
            title="No date",
            publisher="Wire",
            link="https://example.com/no-date",
            published_at=None,
        )
    )
    db.add(
        NewsItem(
            symbol=symbol,
            title="Future headline",
            publisher="Wire",
            link="https://example.com/future",
            published_at=datetime.now(UTC) + timedelta(days=2),
        )
    )
    db.commit()


def test_build_context(client, db_session):
    insert_market(db_session)
    SecretsStore(db_session).set("llm.api_key", "sk-canary")

    context = build_context(db_session, "aapl")

    assert context["symbol"] == "AAPL"
    assert context["name"] == "Apple Inc."
    assert context["sector"] == "Technology"
    today = date.today().isoformat()
    assert context["as_of"] == today
    assert context["stale"] is False
    assert context["reference_close"] == 159.5
    assert context["atr14"] is not None
    assert len(context["bars"]) == 90
    assert set(context["bars"][0]) == {"date", "close", "volume"}
    assert context["bars"][-1]["date"] == today
    assert context["indicators"]["sma20"] is not None
    assert len(context["news"]) == 8
    assert context["news"][0]["title"] == "News 9"
    assert all(item["published_at"] is not None for item in context["news"])
    assert "Future headline" not in {
        item["title"] for item in context["news"]
    }
    assert set(context["news"][0]) == {
        "title",
        "publisher",
        "published_at",
    }
    serialized = json.dumps(context)
    assert "api_key" not in serialized
    assert "sk-canary" not in serialized


def test_build_context_uses_long_indicator_window(client, db_session):
    insert_market(db_session, days=320)

    context = build_context(db_session, "AAPL")

    assert len(context["bars"]) == 90
    assert context["indicators"]["sma200"] is not None


def test_build_context_unknown_symbol(client, db_session):
    with pytest.raises(ContextError) as exc:
        build_context(db_session, "NOPE")

    assert "No market data for NOPE" in str(exc.value)


def test_build_context_marks_stale_market(client, db_session):
    db_session.add(
        Instrument(symbol="OLD", name="Old Co.", sector="Technology")
    )
    db_session.add(
        Bar(
            symbol="OLD",
            date=date.today() - timedelta(days=30),
            open=10.0,
            high=10.5,
            low=9.5,
            close=10.0,
            volume=100,
        )
    )
    db_session.commit()

    context = build_context(db_session, "OLD")

    assert context["stale"] is True
    assert context["reference_close"] == 10.0
    assert context["atr14"] is None


def test_build_context_without_bars(client, db_session):
    db_session.add(
        Instrument(symbol="AAPL", name="Apple Inc.", sector="Technology")
    )
    db_session.commit()

    with pytest.raises(ContextError) as exc:
        build_context(db_session, "AAPL")

    assert "No market data for AAPL" in str(exc.value)
