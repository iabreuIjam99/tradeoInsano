from types import SimpleNamespace

import pytest

from app.data.yahoo import YahooError, YahooProvider


class FakeClient:
    def __init__(self, payload: dict):
        self.payload = payload
        self.requests: list[tuple[str, dict | None]] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append((url, params))
        return SimpleNamespace(status_code=200, json=lambda: self.payload)


def test_parse_bars_drops_null_close():
    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": [1700000000, 1700086400, 1700172800],
                    "indicators": {
                        "quote": [
                            {
                                "open": [1.0, 2.0, None],
                                "high": [2.0, 3.0, None],
                                "low": [0.5, 1.5, None],
                                "close": [1.5, 2.5, None],
                                "volume": [100, 200, 300],
                            }
                        ]
                    },
                }
            ]
        }
    }
    client = FakeClient(payload)
    provider = YahooProvider(client=client)

    bars = provider.fetch_bars("AAPL")

    assert len(bars) == 2
    assert bars[0]["close"] == 1.5
    assert bars[1]["volume"] == 200
    url, params = client.requests[0]
    assert url.endswith("/v8/finance/chart/AAPL")
    assert params["interval"] == "1d"
    assert params["range"] == "2y"


def test_fetch_instrument_etf_sector_fallback():
    payload = {
        "quotes": [
            {
                "symbol": "SPY",
                "shortname": "SPDR S&P 500 ETF Trust",
                "quoteType": "ETF",
                "exchDisp": "NYSEArca",
            }
        ]
    }
    provider = YahooProvider(client=FakeClient(payload))

    meta = provider.fetch_instrument("spy")

    assert meta == {
        "symbol": "SPY",
        "name": "SPDR S&P 500 ETF Trust",
        "sector": "ETF",
        "exchange": "NYSEArca",
        "currency": "USD",
    }


def test_fetch_news_dedupes_links():
    payload = {
        "news": [
            {
                "title": "Apple hits record",
                "publisher": "Reuters",
                "link": "https://example.com/a",
                "providerPublishTime": 1700000000,
            },
            {
                "title": "Duplicate",
                "publisher": "Reuters",
                "link": "https://example.com/a",
                "providerPublishTime": 1700000001,
            },
        ]
    }
    provider = YahooProvider(client=FakeClient(payload))

    news = provider.fetch_news("AAPL")

    assert len(news) == 1
    assert news[0]["publisher"] == "Reuters"
    assert news[0]["published_at"].tzinfo is not None


def test_invalid_symbol_rejected():
    provider = YahooProvider(client=FakeClient({}))

    with pytest.raises(YahooError):
        provider.fetch_bars("../etc/passwd")
