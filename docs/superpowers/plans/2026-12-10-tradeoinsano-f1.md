# TradeoInsano — Plan de implementación Fase 1

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Datos de mercado diarios, watchlist, indicadores, gráficos PNG y grafo de mercado, con sus pantallas, listos para que F2 (backtest) y F3 (agentes) construyan encima.

**Architecture:** El backend sincroniza barras diarias desde la API pública de Yahoo Finance con `httpx` (sin llaves), las guarda en SQLite de forma idempotente y calcula indicadores con pandas. Un servicio de gráficos genera PNG (matplotlib Agg) y un endpoint de grafo devuelve nodos/aristas para el panel. El frontend añade Mercado (lista, detalle y grafo).

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2, pandas, numpy, matplotlib, httpx, pytest, ruff. Next.js + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- Sin llaves ni servicios de pago; fuente Yahoo Finance pública con `User-Agent` propio.
- La app NO ejecuta órdenes; solo datos y análisis.
- Barras diarias en SQLite (`bars`), upsert idempotente por `(symbol, date)`.
- Frescura: una serie es stale si su última barra tiene más de 5 días calendario.
- Rutas `data/` y `keys/` en la raíz del repo. Gráficos en `data/charts/` (gitignored).
- Secretos nunca en logs; endpoints de mercado requieren Bearer salvo `GET /api/health`.
- Zona `America/Santo_Domingo` para mostrar; fechas de barras en UTC/date.
- Copy UI en español; identificadores en inglés.
- Tests con proveedor falso (sin red); un test de integración real opcional marcado `network`.
- Gate: `pytest`, `ruff`, `npm run build`, `npm run lint` limpios; `git status` vacío.

## Review Focus

- Barras duplicadas o parciales: re-sync no debe duplicar ni perder histórico.
- Datos stale: no mostrar como actuales; marcar `stale`.
- Indicadores: valores verificables contra una serie conocida (RSI/SMA), sin NaN silenciosos.
- Gráfico: PNG válido, con la misma fecha/serie que el snapshot; sin fugas de rutas absolutas.
- Grafo: nodos/aristas coherentes; sin símbolos fuera de la watchlist.
- Auth: watchlist y mercado exigen Bearer; 401 sin token.

---

## File Structure

```
backend/app/
  data/
    yahoo.py          # fetch_bars, fetch_instrument, fetch_news (httpx)
    market.py         # sync_symbol, sync_watchlist, freshness
  analytics/
    indicators.py     # sma/ema/rsi/macd/atr/trend
    charts.py         # render_chart_png -> bytes
    market_graph.py   # graph nodes/edges
  models/
    instrument.py, watchlist.py, bar.py, news.py
  api/
    market.py         # instruments, bars, indicators, chart, news, graph, seed/sync
    watchlist.py      # CRUD watchlist
  tests/
    test_yahoo.py, test_market_sync.py, test_indicators.py,
    test_charts.py, test_market_api.py
frontend/app/(app)/
  market/page.tsx
  market/[symbol]/page.tsx
  market/graph/page.tsx
```

---

### Task 1: Modelos, proveedor Yahoo y sincronización

**Files:**
- Create: `backend/app/models/{instrument,watchlist,bar,news}.py`
- Create: `backend/app/data/{__init__,yahoo,market}.py`
- Create: `backend/tests/{test_yahoo,test_market_sync}.py`
- Modify: `backend/tests/conftest.py` (importar modelos en `Base.metadata`)

**Interfaces:**
- `YahooProvider` con `fetch_bars(symbol, range_="2y", interval="1d") -> list[dict]` (date, open, high, low, close, volume), `fetch_instrument(symbol) -> dict` (symbol, name, sector, exchange, currency), `fetch_news(symbol, count=8) -> list[dict]` (title, publisher, link, published_at).
- `sync_symbol(db, symbol, provider=None) -> SyncResult` (instrument, bars_upserted, news_inserted, last_bar, stale).
- `sync_watchlist(db, limit=15) -> list[SyncResult]`.
- `DEFAULT_UNIVERSE` con 12 símbolos y sector conocido.
- Tablas: `instruments(symbol PK, name, sector, exchange, currency, updated_at)`, `watchlist_items(symbol PK, added_at)`, `bars(symbol, date, open, high, low, close, volume, source, PK(symbol,date))`, `news_items(id, symbol, title, publisher, link, published_at, fetched_at, UNIQUE(symbol, link))`.
- `freshness(last_bar_date, today) -> bool`.

**Steps:** tests de parseo con JSON de Yahoo (fixtures), upsert idempotente (2 syncs = mismas filas), stale a 6 días, dedupe de noticias, seed sin duplicados; implementación; commit.

---

### Task 2: Indicadores, gráficos, grafo y API

**Files:**
- Create: `backend/app/analytics/{__init__,indicators,charts,market_graph}.py`
- Create: `backend/app/api/{market,watchlist}.py`
- Create: `backend/tests/{test_indicators,test_charts,test_market_api}.py`
- Modify: `backend/app/main.py` (routers)

**Interfaces:**
- `compute_indicators(bars: list[dict]) -> dict` con `sma20, sma50, sma200, ema20, ema50, rsi14, macd, macd_signal, macd_hist, atr14, avg_volume20, high_52w, low_52w, day_change_pct, trend`.
- `render_chart_png(symbol, bars, indicators) -> bytes` (PNG 1200x700, velas + EMA20/50 + volumen).
- `market_graph(db) -> {"nodes": [...], "edges": [...]}` (instrumentos + sectores + correlaciones top).
- Endpoints (Bearer salvo health):
  - `GET /api/market/instruments?q=`
  - `GET /api/watchlist`
  - `POST /api/watchlist {symbol}` (valida y sincroniza)
  - `DELETE /api/watchlist/{symbol}`
  - `POST /api/market/seed`
  - `POST /api/market/sync` y `POST /api/market/sync/{symbol}`
  - `GET /api/market/instruments/{symbol}/bars?range=2y`
  - `GET /api/market/instruments/{symbol}/indicators`
  - `GET /api/market/instruments/{symbol}/chart` → `{image_base64, data_hash, asof, indicators}`
  - `GET /api/market/instruments/{symbol}/news`
  - `GET /api/market/graph`
  - `GET /api/market/status`

**Steps:** indicadores contra serie conocida; PNG con firma `\x89PNG`; grafo con nodos de watchlist; CRUD/auth; commit.

---

### Task 3: Frontend Mercado

**Files:**
- Create: `frontend/app/(app)/market/page.tsx`, `frontend/app/(app)/market/[symbol]/page.tsx`, `frontend/app/(app)/market/graph/page.tsx`
- Modify: `frontend/components/sidebar.tsx` (Mercado activo)
- Modify: `frontend/lib/api.ts` si hace falta tipos

**Interfaces:** usa los endpoints de Task 2. Lista con precio, cambio %, RSI, tendencia, badge stale; alta/baja de símbolos; botones Seed y Sincronizar; detalle con gráfico base64, tarjetas de indicadores y noticias; grafo SVG simple agrupado por sector con aristas de correlación.

**Steps:** implementar, `npm run build` y `npm run lint` limpios; commit.
