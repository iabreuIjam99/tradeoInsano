"""Market data, indicators, charts, news and graph endpoints."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.analytics.charts import render_chart_svg
from app.analytics.indicators import compute_indicators
from app.analytics.market_graph import market_graph
from app.api.deps import get_current_user, get_db
from app.data.market import (
    freshness,
    seed_watchlist,
    sync_symbol,
    sync_watchlist,
)
from app.data.yahoo import YahooError, YahooProvider
from app.models.audit import AuditEvent
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
from app.models.user import User
from app.models.watchlist import WatchlistItem
from app.services.audit import record_audit

router = APIRouter(prefix="/market", tags=["market"])

_RANGE_LIMITS = {
    "1m": 22,
    "3m": 66,
    "6m": 126,
    "1y": 252,
    "2y": 504,
    "5y": 1260,
}

_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})


def safe_http_url(value: str | None) -> str | None:
    """Return a stripped absolute http(s) URL, or None when it is unsafe.

    Rejects relative links, non-http schemes (``javascript:``, ``data:``,
    ``ftp:``), URLs without a host, embedded credentials and malformed ports.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return None
    if parts.scheme.lower() not in _ALLOWED_URL_SCHEMES:
        return None
    if not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    try:
        parts.port  # noqa: B018 - validates the port, raising on malformed values
    except ValueError:
        return None
    return candidate


def get_provider() -> YahooProvider:
    return YahooProvider()


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _bar_rows(db: Session, symbol: str, limit: int = 504) -> list[dict]:
    rows = (
        db.query(Bar)
        .filter(Bar.symbol == symbol)
        .order_by(Bar.date.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "date": row.date,
            "open": row.open,
            "high": row.high,
            "low": row.low,
            "close": row.close,
            "volume": row.volume,
        }
        for row in reversed(rows)
    ]


def _instrument(db: Session, symbol: str) -> Instrument:
    instrument = db.get(Instrument, symbol)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Instrument not found")
    return instrument


def _snapshot(db: Session, symbol: str) -> dict:
    instrument = _instrument(db, symbol)
    bars = _bar_rows(db, symbol)
    indicators = compute_indicators(bars)
    last = bars[-1] if bars else None
    return {
        "symbol": symbol,
        "name": instrument.name,
        "sector": instrument.sector,
        "exchange": instrument.exchange,
        "last_bar": str(last["date"]) if last else None,
        "close": last["close"] if last else None,
        "day_change_pct": indicators["day_change_pct"],
        "rsi14": indicators["rsi14"],
        "trend": indicators["trend"],
        "stale": freshness(last["date"] if last else None),
    }


def watchlist_snapshot(db: Session) -> list[dict]:
    symbols = [
        row[0]
        for row in db.query(WatchlistItem.symbol)
        .order_by(WatchlistItem.symbol)
        .all()
    ]
    return [_snapshot(db, symbol) for symbol in symbols]


@router.get("/instruments")
def list_instruments(
    q: str = Query(default="", max_length=40),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(Instrument)
    if q.strip():
        needle = f"%{q.strip()}%"
        query = query.filter(
            (Instrument.symbol.ilike(needle)) | (Instrument.name.ilike(needle))
        )
    rows = query.order_by(Instrument.symbol).limit(50).all()
    return {
        "items": [
            {
                "symbol": row.symbol,
                "name": row.name,
                "sector": row.sector,
                "exchange": row.exchange,
            }
            for row in rows
        ]
    }


@router.post("/seed")
def seed(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    count = seed_watchlist(db)
    record_audit(
        db, actor=h.username, action="market.seeded", detail={"count": count}
    )
    return {"seeded": count}


@router.post("/sync")
def sync_all(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: YahooProvider = Depends(get_provider),
) -> dict:
    results = sync_watchlist(db, provider=provider)
    for result in results:
        record_audit(
            db,
            actor=h.username,
            action="market.synced",
            detail={
                "symbol": result.symbol,
                "bars": result.bars_upserted,
                "news": result.news_inserted,
                "error": result.error,
            },
        )
    return {
        "results": [
            {
                "symbol": result.symbol,
                "bars": result.bars_upserted,
                "news": result.news_inserted,
                "last_bar": str(result.last_bar) if result.last_bar else None,
                "stale": result.stale,
                "error": result.error,
            }
            for result in results
        ]
    }


@router.post("/sync/{symbol}")
def sync_one(
    symbol: str,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: YahooProvider = Depends(get_provider),
) -> dict:
    try:
        result = sync_symbol(db, symbol, provider)
    except YahooError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_audit(
        db,
        actor=h.username,
        action="market.synced",
        detail={
            "symbol": result.symbol,
            "bars": result.bars_upserted,
            "news": result.news_inserted,
        },
    )
    return {
        "symbol": result.symbol,
        "bars": result.bars_upserted,
        "news": result.news_inserted,
        "last_bar": str(result.last_bar) if result.last_bar else None,
        "stale": result.stale,
    }


@router.get("/instruments/{symbol}/bars")
def get_bars(
    symbol: str,
    range_: str = Query(default="2y", alias="range"),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _instrument(db, symbol)
    limit = _RANGE_LIMITS.get(range_, 504)
    return {"symbol": symbol, "bars": _bar_rows(db, symbol, limit)}


@router.get("/instruments/{symbol}/indicators")
def get_indicators(
    symbol: str,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _instrument(db, symbol)
    return compute_indicators(_bar_rows(db, symbol))


@router.get("/instruments/{symbol}/chart")
def get_chart(
    symbol: str,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _instrument(db, symbol)
    bars = _bar_rows(db, symbol, 252)
    if not bars:
        raise HTTPException(status_code=404, detail="No bars for chart")
    indicators = compute_indicators(_bar_rows(db, symbol))
    png = render_chart_svg(symbol, bars, indicators)
    asof = str(bars[-1]["date"])
    digest = hashlib.sha256(
        (json.dumps(indicators, sort_keys=True) + asof).encode()
    ).hexdigest()[:16]
    return {
        "symbol": symbol,
        "asof": asof,
        "image_base64": base64.b64encode(png).decode(),
        "image_mime": "image/svg+xml",
        "data_hash": digest,
        "indicators": indicators,
    }


@router.get("/instruments/{symbol}/news")
def get_news(
    symbol: str,
    limit: int = Query(default=8, ge=1, le=50),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _instrument(db, symbol)
    rows = (
        db.query(NewsItem)
        .filter(NewsItem.symbol == symbol)
        .order_by(NewsItem.published_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "symbol": symbol,
        "items": [
            {
                "title": row.title,
                "publisher": row.publisher,
                "link": safe_http_url(row.link),
                "published_at": _iso(row.published_at),
            }
            for row in rows
        ],
    }


@router.get("/graph")
def get_graph(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return market_graph(db)


@router.get("/status")
def get_status(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    symbols = [
        row[0] for row in db.query(WatchlistItem.symbol).all()
    ]
    stale_count = 0
    last_dates: list = []
    for symbol in symbols:
        last = _bar_rows(db, symbol, 1)
        last_date = last[-1]["date"] if last else None
        if last_date is not None:
            last_dates.append(last_date)
        if freshness(last_date):
            stale_count += 1
    latest_sync = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "market.synced")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    return {
        "watchlist_count": len(symbols),
        "stale_count": stale_count,
        "last_bar": str(max(last_dates)) if last_dates else None,
        "last_sync_at": _iso(latest_sync.created_at) if latest_sync else None,
    }

