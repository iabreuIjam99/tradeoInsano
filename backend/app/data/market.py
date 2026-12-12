"""Market data synchronization and watchlist helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.timeutils import today_local
from app.data.yahoo import YahooError, YahooProvider
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
from app.models.watchlist import WatchlistItem

STALE_DAYS = 5

DEFAULT_UNIVERSE: list[tuple[str, str, str]] = [
    ("AAPL", "Apple Inc.", "Technology"),
    ("MSFT", "Microsoft Corporation", "Technology"),
    ("NVDA", "NVIDIA Corporation", "Technology"),
    ("AMZN", "Amazon.com Inc.", "Consumer Cyclical"),
    ("GOOGL", "Alphabet Inc.", "Communication Services"),
    ("META", "Meta Platforms Inc.", "Communication Services"),
    ("TSLA", "Tesla Inc.", "Consumer Cyclical"),
    ("JPM", "JPMorgan Chase & Co.", "Financial Services"),
    ("V", "Visa Inc.", "Financial Services"),
    ("SPY", "SPDR S&P 500 ETF Trust", "ETF"),
    ("QQQ", "Invesco QQQ Trust", "ETF"),
    ("VOO", "Vanguard S&P 500 ETF", "ETF"),
]


@dataclass
class SyncResult:
    symbol: str
    instrument_created: bool
    bars_upserted: int
    news_inserted: int
    last_bar: date | None
    stale: bool
    error: str | None = None


def freshness(last_bar: date | None, today: date | None = None) -> bool:
    """True when the series is stale (no bars, or older than STALE_DAYS)."""
    if last_bar is None:
        return True
    today = today or today_local()
    return (today - last_bar).days > STALE_DAYS


def _last_bar(db: Session, symbol: str) -> date | None:
    return (
        db.query(func.max(Bar.date)).filter(Bar.symbol == symbol).scalar()
    )


def seed_watchlist(db: Session) -> int:
    """Insert the default universe without duplicating existing rows."""
    for symbol, name, sector in DEFAULT_UNIVERSE:
        instrument = db.get(Instrument, symbol)
        if instrument is None:
            db.add(
                Instrument(
                    symbol=symbol,
                    name=name,
                    sector=sector,
                    currency="USD",
                )
            )
        if db.get(WatchlistItem, symbol) is None:
            db.add(WatchlistItem(symbol=symbol))
    db.commit()
    return len(DEFAULT_UNIVERSE)


def sync_symbol(
    db: Session, symbol: str, provider: YahooProvider | None = None
) -> SyncResult:
    """Fetch and upsert instrument, bars and news for one symbol."""
    provider = provider or YahooProvider()
    symbol = (symbol or "").strip().upper()

    meta = provider.fetch_instrument(symbol)
    instrument = db.get(Instrument, symbol)
    instrument_created = instrument is None
    if instrument is None:
        instrument = Instrument(symbol=symbol)
        db.add(instrument)
    instrument.name = meta.get("name") or symbol
    instrument.sector = meta.get("sector") or "Unknown"
    instrument.exchange = meta.get("exchange") or ""
    instrument.currency = meta.get("currency") or "USD"
    instrument.updated_at = datetime.now(UTC)
    db.commit()

    bars = provider.fetch_bars(symbol)
    existing_bars = {
        row.date: row
        for row in db.query(Bar).filter(Bar.symbol == symbol).all()
    }
    for item in bars:
        row = existing_bars.get(item["date"])
        if row is None:
            db.add(Bar(symbol=symbol, source="yahoo", **item))
        else:
            row.open = item["open"]
            row.high = item["high"]
            row.low = item["low"]
            row.close = item["close"]
            row.volume = item["volume"]
    db.commit()

    news_inserted = 0
    try:
        news = provider.fetch_news(symbol)
    except YahooError:
        news = []
    existing_links = {
        link
        for (link,) in db.query(NewsItem.link)
        .filter(NewsItem.symbol == symbol)
        .all()
    }
    for item in news:
        if item["link"] in existing_links:
            continue
        db.add(
            NewsItem(
                symbol=symbol,
                title=item["title"],
                publisher=item.get("publisher") or "",
                link=item["link"],
                published_at=item.get("published_at"),
            )
        )
        news_inserted += 1
    db.commit()

    last_bar = _last_bar(db, symbol)
    return SyncResult(
        symbol=symbol,
        instrument_created=instrument_created,
        bars_upserted=len(bars),
        news_inserted=news_inserted,
        last_bar=last_bar,
        stale=freshness(last_bar),
    )


def add_to_watchlist(
    db: Session, symbol: str, provider: YahooProvider | None = None
) -> SyncResult:
    """Validate, sync and add a symbol to the watchlist."""
    result = sync_symbol(db, symbol, provider)
    if db.get(WatchlistItem, result.symbol) is None:
        db.add(WatchlistItem(symbol=result.symbol))
        db.commit()
    return result


def sync_watchlist(
    db: Session, limit: int = 50, provider: YahooProvider | None = None
) -> list[SyncResult]:
    """Sync the watchlist sequentially; a bad symbol does not abort the rest."""
    provider = provider or YahooProvider()
    symbols = [
        row[0]
        for row in db.query(WatchlistItem.symbol)
        .order_by(WatchlistItem.symbol)
        .limit(limit)
        .all()
    ]
    results: list[SyncResult] = []
    for symbol in symbols:
        try:
            results.append(sync_symbol(db, symbol, provider))
        except YahooError as exc:
            last_bar = _last_bar(db, symbol)
            results.append(
                SyncResult(
                    symbol=symbol,
                    instrument_created=False,
                    bars_upserted=0,
                    news_inserted=0,
                    last_bar=last_bar,
                    stale=freshness(last_bar),
                    error=str(exc),
                )
            )
    return results
