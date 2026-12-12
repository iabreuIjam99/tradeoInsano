from datetime import date, timedelta

from app.data.market import (
    DEFAULT_UNIVERSE,
    freshness,
    seed_watchlist,
    sync_symbol,
)
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
from app.models.watchlist import WatchlistItem


class FakeProvider:
    def __init__(self, bars=None, news=None):
        self.bars = bars or []
        self.news = news or []

    def fetch_instrument(self, symbol):
        return {
            "symbol": symbol,
            "name": f"{symbol} Inc.",
            "sector": "Technology",
            "exchange": "NASDAQ",
            "currency": "USD",
        }

    def fetch_bars(self, symbol):
        return self.bars

    def fetch_news(self, symbol):
        return self.news


def make_bars(days: int = 3, age_days: int = 0) -> list[dict]:
    today = date.today() - timedelta(days=age_days)
    rows = []
    for offset in range(days):
        rows.append(
            {
                "date": today - timedelta(days=offset),
                "open": 100.0 + offset,
                "high": 101.0 + offset,
                "low": 99.0 + offset,
                "close": 100.5 + offset,
                "volume": 1_000_000 + offset,
            }
        )
    rows.sort(key=lambda row: row["date"])
    return rows


def make_news(link: str = "https://example.com/n1") -> list[dict]:
    return [
        {
            "title": "Headline",
            "publisher": "Reuters",
            "link": link,
            "published_at": None,
        }
    ]


def test_sync_idempotent(db_session):
    provider = FakeProvider(bars=make_bars(3), news=make_news())

    first = sync_symbol(db_session, "AAPL", provider)
    second = sync_symbol(db_session, "AAPL", provider)

    assert first.instrument_created is True
    assert second.instrument_created is False
    assert first.bars_upserted == 3
    assert second.bars_upserted == 3
    assert db_session.query(Bar).count() == 3
    assert db_session.query(NewsItem).count() == 1
    assert second.news_inserted == 0


def test_sync_updates_existing_bar(db_session):
    provider = FakeProvider(bars=make_bars(1))
    sync_symbol(db_session, "AAPL", provider)

    provider.bars[0]["close"] = 999.0
    sync_symbol(db_session, "AAPL", provider)

    row = db_session.query(Bar).filter_by(symbol="AAPL").one()
    assert row.close == 999.0
    assert db_session.query(Bar).count() == 1


def test_news_dedupe_by_link(db_session):
    provider = FakeProvider(bars=make_bars(1), news=make_news("https://example.com/x"))
    sync_symbol(db_session, "AAPL", provider)
    sync_symbol(db_session, "AAPL", provider)

    assert db_session.query(NewsItem).count() == 1


def test_freshness_thresholds():
    today = date(2026, 12, 10)

    assert freshness(None, today) is True
    assert freshness(today - timedelta(days=5), today) is False
    assert freshness(today - timedelta(days=6), today) is True


def test_freshness_uses_local_today(monkeypatch):
    monkeypatch.setattr(
        "app.data.market.today_local", lambda: date(2026, 12, 10)
    )

    assert freshness(date(2026, 12, 5)) is False
    assert freshness(date(2026, 12, 4)) is True


def test_stale_flag_on_sync(db_session):
    result = sync_symbol(
        db_session, "AAPL", FakeProvider(bars=make_bars(2, age_days=6))
    )

    assert result.stale is True


def test_seed_watchlist_is_idempotent(db_session):
    seed_watchlist(db_session)
    seed_watchlist(db_session)

    assert db_session.query(Instrument).count() == len(DEFAULT_UNIVERSE)
    assert db_session.query(WatchlistItem).count() == len(DEFAULT_UNIVERSE)
    assert db_session.query(Bar).count() == 0
