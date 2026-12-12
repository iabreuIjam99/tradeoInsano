import base64
from datetime import UTC, date, datetime, timedelta

import pytest

from app.api.market import get_provider, safe_http_url
from app.data.yahoo import YahooError
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def seed(client, headers: dict) -> None:
    assert client.post("/api/market/seed", headers=headers).status_code == 200


def insert_bars(
    db, symbol: str, days: int = 300, base: float = 100.0, step: float = 0.1
) -> None:
    start = date.today() - timedelta(days=days)
    for index in range(days):
        close = base + index * step
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=close - 0.5,
                high=close + 1,
                low=close - 1,
                close=close,
                volume=1_000_000 + index,
            )
        )
    db.commit()


class BadProvider:
    def fetch_instrument(self, symbol):
        raise YahooError("Symbol not found")


class FakeProvider:
    def fetch_instrument(self, symbol):
        return {
            "symbol": symbol,
            "name": f"{symbol} Inc.",
            "sector": "Technology",
            "exchange": "NASDAQ",
            "currency": "USD",
        }

    def fetch_bars(self, symbol):
        start = date.today() - timedelta(days=10)
        return [
            {
                "date": start + timedelta(days=index),
                "open": 1.0,
                "high": 2.0,
                "low": 0.5,
                "close": 1.5,
                "volume": 100,
            }
            for index in range(10)
        ]

    def fetch_news(self, symbol):
        return []


def test_seed_and_watchlist(client):
    headers = auth_headers(client)
    seed(client, headers)

    response = client.get("/api/watchlist", headers=headers)

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 12
    assert {item["symbol"] for item in items} >= {"AAPL", "SPY", "QQQ"}
    aapl = next(item for item in items if item["symbol"] == "AAPL")
    assert aapl["stale"] is True

    summary = client.get("/api/dashboard/summary", headers=headers).json()
    assert summary["watchlist_count"] == 12


def test_bars_indicators_and_chart(client, db):
    headers = auth_headers(client)
    seed(client, headers)
    insert_bars(db, "AAPL", days=300)

    bars = client.get(
        "/api/market/instruments/AAPL/bars?range=1y", headers=headers
    )
    assert bars.status_code == 200
    assert len(bars.json()["bars"]) == 252

    indicators = client.get(
        "/api/market/instruments/AAPL/indicators", headers=headers
    )
    assert indicators.status_code == 200
    body = indicators.json()
    assert body["sma20"] is not None
    assert body["trend"] == "up"

    chart = client.get(
        "/api/market/instruments/AAPL/chart", headers=headers
    )
    assert chart.status_code == 200
    payload = chart.json()
    assert payload["asof"]
    assert payload["data_hash"]
    decoded = base64.b64decode(payload["image_base64"])
    assert decoded.startswith(b"<svg")
    assert payload["image_mime"] == "image/svg+xml"


def test_market_requires_auth(client):
    assert client.get("/api/watchlist").status_code == 401
    assert client.get("/api/market/status").status_code == 401
    assert client.get("/api/market/graph").status_code == 401
    assert client.post("/api/market/seed").status_code == 401


def test_add_unknown_symbol(client):
    headers = auth_headers(client)
    client.app.dependency_overrides[get_provider] = lambda: BadProvider()

    response = client.post(
        "/api/watchlist", headers=headers, json={"symbol": "ZZZZ"}
    )

    client.app.dependency_overrides.clear()
    assert response.status_code == 422


def test_remove_symbol(client):
    headers = auth_headers(client)
    seed(client, headers)

    response = client.delete("/api/watchlist/AAPL", headers=headers)

    assert response.status_code == 204
    items = client.get("/api/watchlist", headers=headers).json()["items"]
    assert "AAPL" not in {item["symbol"] for item in items}


def test_graph_correlated_series(client, db):
    headers = auth_headers(client)
    seed(client, headers)
    insert_bars(db, "AAPL", days=120)
    insert_bars(db, "MSFT", days=120)

    response = client.get("/api/market/graph", headers=headers)

    assert response.status_code == 200
    graph = response.json()
    assert any(node["type"] == "instrument" for node in graph["nodes"])
    assert any(node["type"] == "sector" for node in graph["nodes"])
    correlations = [
        edge for edge in graph["edges"] if edge["kind"] == "correlation"
    ]
    assert any(
        {edge["source"], edge["target"]} == {"AAPL", "MSFT"}
        for edge in correlations
    )


def test_sync_with_fake_provider(client):
    headers = auth_headers(client)
    seed(client, headers)
    client.app.dependency_overrides[get_provider] = lambda: FakeProvider()

    response = client.post("/api/market/sync", headers=headers)

    client.app.dependency_overrides.clear()
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 12
    assert all(result["error"] is None for result in results)

    status = client.get("/api/market/status", headers=headers).json()
    assert status["last_sync_at"] is not None
    assert status["watchlist_count"] == 12


@pytest.mark.parametrize(
    "unsafe",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "ftp://example.com/file",
        "//example.com/path",
        "/relative/path",
        "relative/path",
        "http://user:pass@example.com/path",
        "http://@example.com/path",
        "http://example.com:not-a-port/path",
        "https://example.com/a b",
        "   ",
    ],
)
def test_news_rejects_unsafe_links(client, db, unsafe):
    headers = auth_headers(client)
    db.add(Instrument(symbol="AAPL", name="Apple Inc.", sector="Technology"))
    db.add(
        NewsItem(
            symbol="AAPL",
            title="Unsafe headline",
            publisher="Wire",
            link=unsafe,
            published_at=datetime.now(UTC),
        )
    )
    db.commit()

    response = client.get("/api/market/instruments/AAPL/news", headers=headers)

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["link"] is None


def test_news_preserves_safe_http_links(client, db):
    headers = auth_headers(client)
    db.add(Instrument(symbol="MSFT", name="Microsoft", sector="Technology"))
    db.add(
        NewsItem(
            symbol="MSFT",
            title="Safe headline",
            publisher="Wire",
            link="https://example.com/news/1",
            published_at=datetime.now(UTC),
        )
    )
    db.commit()

    response = client.get("/api/market/instruments/MSFT/news", headers=headers)

    assert response.status_code == 200
    assert response.json()["items"][0]["link"] == "https://example.com/news/1"


def test_safe_http_url_strips_and_validates():
    assert safe_http_url("  https://example.com/x  ") == "https://example.com/x"
    assert safe_http_url("HTTP://example.com") == "HTTP://example.com"
    assert safe_http_url(None) is None
    assert safe_http_url("") is None
    assert safe_http_url("http://@example.com") is None
    assert safe_http_url("https://example.com/a b") is None
