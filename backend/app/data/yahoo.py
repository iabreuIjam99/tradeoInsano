"""Yahoo Finance public endpoints (no API key) via httpx."""

from __future__ import annotations

from datetime import UTC, date, datetime

import httpx

from app.core.symbols import normalize_symbol

# `normalize_symbol` re-exported so the provider and the mission share one
# canonicalizer and one alphabet.


class YahooError(Exception):
    """A Yahoo request or payload failed; message never contains the URL."""


class YahooProvider:
    BASE = "https://query1.finance.yahoo.com"
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
        ),
        "Accept": "application/json",
    }

    def __init__(self, client: httpx.Client | None = None, timeout: float = 10.0):
        self._client = client
        self.timeout = timeout

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.BASE}{path}"
        try:
            if self._client is not None:
                resp = self._client.get(
                    url, params=params, headers=self.HEADERS, timeout=self.timeout
                )
            else:
                with httpx.Client(
                    timeout=self.timeout, headers=self.HEADERS
                ) as client:
                    resp = client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise YahooError("Yahoo request failed") from exc

        if resp.status_code != 200:
            raise YahooError(f"Yahoo HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise YahooError("Yahoo returned invalid JSON") from exc

    @staticmethod
    def _clean_symbol(symbol: str) -> str:
        try:
            return normalize_symbol(symbol)
        except ValueError as exc:
            raise YahooError("Invalid symbol") from exc

    @staticmethod
    def _num(values: list | None, index: int) -> float | None:
        if not values or index >= len(values):
            return None
        value = values[index]
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def fetch_bars(
        self, symbol: str, range_: str = "2y", interval: str = "1d"
    ) -> list[dict]:
        symbol = self._clean_symbol(symbol)
        payload = self._get(
            f"/v8/finance/chart/{symbol}",
            {"range": range_, "interval": interval, "events": "div,splits"},
        )
        results = (payload.get("chart") or {}).get("result") or []
        if not results:
            raise YahooError("No chart data")

        result = results[0]
        timestamps = result.get("timestamp") or []
        quotes = ((result.get("indicators") or {}).get("quote") or [{}])[0]

        bars: list[dict] = []
        for index, stamp in enumerate(timestamps):
            close = self._num(quotes.get("close"), index)
            if close is None:
                continue
            day = datetime.fromtimestamp(stamp, tz=UTC).date()
            bars.append(
                {
                    "date": day,
                    "open": self._num(quotes.get("open"), index) or close,
                    "high": self._num(quotes.get("high"), index) or close,
                    "low": self._num(quotes.get("low"), index) or close,
                    "close": close,
                    "volume": int(self._num(quotes.get("volume"), index) or 0),
                }
            )
        bars.sort(key=lambda item: item["date"])
        return bars

    def fetch_instrument(self, symbol: str) -> dict:
        symbol = self._clean_symbol(symbol)
        payload = self._get(
            "/v1/finance/search",
            {"q": symbol, "quotesCount": 1, "newsCount": 0},
        )
        quotes = payload.get("quotes") or []
        if not quotes:
            raise YahooError("Symbol not found")
        quote = quotes[0]
        if (quote.get("symbol") or "").upper() != symbol:
            raise YahooError("Symbol not found")
        quote_type = quote.get("quoteType") or ""
        sector = quote.get("sector")
        if not sector:
            sector = "ETF" if quote_type == "ETF" else "Unknown"
        return {
            "symbol": symbol,
            "name": quote.get("longname") or quote.get("shortname") or symbol,
            "sector": sector,
            "exchange": quote.get("exchDisp") or quote.get("exchange") or "",
            "currency": quote.get("currency") or "USD",
        }

    def fetch_news(self, symbol: str, count: int = 8) -> list[dict]:
        symbol = self._clean_symbol(symbol)
        payload = self._get(
            "/v1/finance/search",
            {"q": symbol, "quotesCount": 0, "newsCount": count},
        )
        items: list[dict] = []
        seen: set[str] = set()
        for entry in payload.get("news") or []:
            link = entry.get("link")
            title = entry.get("title")
            if not link or not title or link in seen:
                continue
            seen.add(link)
            published = entry.get("providerPublishTime")
            published_at = (
                datetime.fromtimestamp(published, tz=UTC)
                if isinstance(published, (int, float))
                else None
            )
            items.append(
                {
                    "title": title,
                    "publisher": entry.get("publisher") or "",
                    "link": link,
                    "published_at": published_at,
                }
            )
        return items
