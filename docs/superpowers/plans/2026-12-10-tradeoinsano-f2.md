# TradeoInsano — Plan de implementación Fase 2 (backtest)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`).

**Goal:** Motor de backtest event-driven con costos, estrategias parametrizadas, validación temporal (walk-forward + embargo), métricas vs SPY y persistencia/API/UI para comparar estrategias.

**Architecture:** El motor procesa barras diarias en orden, decide con el cierre de *t* y llena en el open de *t+1*; aplica comisión, spread y slippage; solo long y sin apalancamiento. Las estrategias viven en un catálogo fijo y parametrizado (nada de código generado por LLM). La validación divide IS/OOS y folds con embargo; el Sharpe se ajusta por número de pruebas (deflated Sharpe). Todo se persiste con `data_hash` para reproducibilidad.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy, pytest, ruff; Next.js + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- **Fill en t+1 open**; la señal solo ve `bars[:t+1]`. Nunca se llena al precio de decisión.
- **Long-only, sin apalancamiento, sin shorts**; cash nunca negativo.
- Costos por operación: `commission_bps + spread_bps/2 + slippage_bps` sobre el notional.
- Estrategias de catálogo fijo, parametrizadas y validadas; el LLM no genera reglas.
- Validación temporal sin shuffle; folds con embargo; reporte IS/OOS y vs SPY.
- `data_hash = sha256(symbol|date|close... + strategy + params)`; mismo hash ⇒ mismo resultado.
- Skills obligatorias (leer y citar): `ml4t-run-backtest`, `ml4t-cost-model`, `ml4t-walk-forward-cv`, `ml4t-purging-embargo`, `ml4t-deflated-sharpe`, `ml4t-lookahead-bias`, `ml4t-survivorship-bias`, `ml4t-transaction-costs`, `backtest-expert`.
- Sin red en tests; barras sintéticas. Python 3.14; `pytest`; `ruff`; `git status` limpio.

## Review Focus

- **Fill timing:** una estrategia que compra en t debe llenar al open de t+1, no al close de t.
- **Lookahead:** perturbar barras futuras no cambia señales pasadas.
- **Costos:** una ida y vuelta descuenta exactamente los bps configurados.
- **Embargo:** ningún fold de test empieza antes de `train_end + embargo`.
- **Métricas:** max drawdown y Sharpe verificables con una curva conocida; sin NaN.
- **Reproducibilidad:** mismo `data_hash` produce el mismo resultado; corridas persistidas.

---

## File Structure

```
backend/app/backtest/
  __init__.py
  engine.py        # BacktestConfig, Trade, BacktestResult, run_backtest
  strategies.py    # catálogo + validación de parámetros
  metrics.py       # métricas, deflated Sharpe, segmentos
  persistence.py   # guardar/cargar corridas (o en api)
backend/app/models/backtest.py
backend/app/api/backtest.py
backend/tests/test_backtest_engine.py
backend/tests/test_backtest_strategies.py
backend/tests/test_backtest_metrics.py
backend/tests/test_backtest_api.py
frontend/app/(app)/backtest/page.tsx
```

---

### Task 1: Motor event-driven y costos

**Files:** `backend/app/backtest/{__init__,engine}.py`, `backend/tests/test_backtest_engine.py`.
**Interfaces:**
- `BacktestConfig(initial_cash=10000.0, commission_bps=1.0, spread_bps=2.0, slippage_bps=3.0, max_position_pct=0.25)`.
- `Trade(date, side, shares, price, cost)`.
- `BacktestResult(equity: list[dict], trades: list[Trade], data_hash: str, strategy: str, params: dict)`.
- `Strategy` con `name`, `target_exposure(history: list[dict]) -> float` (0..1).
- `run_backtest(symbol, bars, strategy, config=BacktestConfig()) -> BacktestResult`.

**Steps:**
- [ ] Test: estrategia que retorna 1.0 desde t=0; con barras open/close conocidas, la compra ocurre en `bars[1].open` y `trades[0].date == bars[1].date`.
- [ ] Test: costos = notional * (1+2/2+3)/10000; equidad final refleja el costo.
- [ ] Test: nunca cash negativo ni shares negativas; max_position_pct limita el notional.
- [ ] Implementar el loop (decidir en t, llenar en t+1 open, marcar a close) y el hash de datos.
- [ ] `pytest` + `ruff`; commit `feat(backtest): motor event-driven con costos`.

### Task 2: Estrategias, métricas y validación

**Files:** `backend/app/backtest/{strategies,metrics}.py`, `backend/tests/test_backtest_{strategies,metrics}.py`.
**Interfaces:**
- `STRATEGIES: dict[str, StrategySpec]` con `sma_cross(fast,slow)`, `momentum(lookback,threshold)`, `mean_reversion(lookback,z)`, `buy_and_hold`.
- `validate_params(name, params) -> dict` (422 si fuera de rango; `fast < slow`).
- `compute_metrics(equity, trades, n_trials=1) -> dict` con `total_return, cagr, volatility, sharpe, sortino, max_drawdown, win_rate, exposure, turnover, n_trades, deflated_sharpe`.
- `segment_indices(n, n_splits=5, embargo=5, min_train=120) -> list[tuple[int,int]]`.
- `deflated_sharpe(sharpe, n_trials, n_obs) -> float` (0..1).

**Steps:**
- [ ] Tests de señales: sma_cross long cuando fast>slow; momentum; mean reversion; parámetros inválidos.
- [ ] Tests de métricas: serie que sube 10% ⇒ total_return≈0.10; drawdown conocido; Sharpe finito; deflated baja al subir `n_trials`.
- [ ] Test de embargo: cada test start ≥ train_end + embargo; sin solapamiento.
- [ ] Test de lookahead: cambiar barras futuras no altera `target_exposure` pasadas.
- [ ] Implementar; `pytest` + `ruff`; commit `feat(backtest): estrategias, metricas y validacion`.

### Task 3: Persistencia y API

**Files:** `backend/app/models/backtest.py`, `backend/app/api/backtest.py`, `backend/tests/test_backtest_api.py`, `backend/app/main.py`.
**Interfaces:**
- Tabla `backtest_runs(id, symbol, strategy, params_json, data_hash, metrics_json, segments_json, equity_json, benchmark_json, created_at)`.
- `GET /api/backtest/strategies` → catálogo con defaults y rangos.
- `POST /api/backtest/run` body `{symbol, strategy, params?, initial_cash?}` → corre, persiste y devuelve `{id, metrics, benchmark, segments, equity, trades_count, data_hash}`.
- `GET /api/backtest/runs?limit=20`, `GET /api/backtest/runs/{id}`, `DELETE /api/backtest/runs/{id}`.
- Requiere Bearer; 422 parámetros/estrategia; 404 sin barras.

**Steps:**
- [ ] Tests: catálogo; run con barras sembradas y benchmark SPY; persistencia; hash estable; 401; 422; 404.
- [ ] Implementar modelo, endpoints, auditoría `backtest.run` y registro en `main.py`.
- [ ] `pytest` + `ruff`; commit `feat(backtest): persistencia y API`.

### Task 4: UI de backtest

**Files:** `frontend/app/(app)/backtest/page.tsx`, `frontend/components/sidebar.tsx`.
**Steps:**
- [ ] Formulario: símbolo, estrategia (catálogo), parámetros, cash inicial; botón Ejecutar.
- [ ] Resultados: tarjetas (CAGR, Sharpe, maxDD, win rate, deflated Sharpe), comparación vs SPY, tabla de folds OOS, curva de equity SVG.
- [ ] Historial de corridas y carga de una corrida.
- [ ] Sidebar con “Backtest” activo.
- [ ] `npm run build` y `npm run lint`; commit `feat(frontend): pantalla de backtest`.

---

## Verificación final

- [ ] `pytest` verde (engine, estrategias, métricas, API + suite previa).
- [ ] `ruff` limpio; build/lint del frontend limpios.
- [ ] Un run real con AAPL y `sma_cross` devuelve métricas, OOS y benchmark SPY.
- [ ] El mismo `data_hash` reproduce el mismo resultado.
- [ ] `git status` vacío.
