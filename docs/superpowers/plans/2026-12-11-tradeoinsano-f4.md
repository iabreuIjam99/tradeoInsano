# TradeoInsano — Plan de implementación Fase 4 (señales, cartera y alertas)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`).

**Goal:** Convertir las tesis aprobadas en **señales accionables**, gestionar una **cartera guiada 100% simulada** con sizing por riesgo, y enviar **alertas** por Telegram + panel con anti-spam. Sin órdenes reales.

**Architecture:** Un servicio de cartera abre/cierra posiciones paper con reglas deterministas de sizing y stop/target. Un servicio de señales convierte una tesis `approved` con acción `buy` en una señal única (dedupe, cooldown, máximo diario) y, al procesarla, abre la posición paper y crea notificaciones (in-app + Telegram). La API y el ciclo diario comparten `process_thesis`.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy, httpx (Telegram), pytest, ruff; Next.js + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- **Nunca órdenes reales.** La cartera es papel; la UI dice “simulado”.
- Solo señales de tesis `action="buy"` y `gate_status="approved"`.
- Sizing: riesgo por operación = equity × `risk_per_trade_pct` (1%); qty = riesgo / (entry−stop); cap por posición = equity × `max_position_pct` (25%); cap por cash; máx. 5 posiciones.
- Stop y target obligatorios; sin stop válido no hay señal.
- Anti-spam: máx. 3 señales/día, cooldown 3 días por símbolo+acción, dedupe único por símbolo+acción+fecha.
- Telegram: token/chat desde settings cifrados; jamás en logs, errores ni respuestas; timeout 10 s.
- Precios: último cierre de `bars`; si no hay precio, no se abre/cierra y se marca error.
- Tests sin red (LLM, Telegram y precios mockeados); `pytest`, `ruff`, build/lint, `git status` limpio.
- Skills: `ml4t-position-sizing`, `ml4t-risk-metrics`, `ml4t-kill-switch`, `ml4t-monitoring-alerting`, `monty/position-sizer`, `monty/pre-trade-discipline-gate`, `monty/drawdown-circuit-breaker`.

## Review Focus

- **Sizing:** nunca excede cash, cap por posición ni posiciones abiertas; stop≥entry o qty≤0 no genera señal.
- **Anti-spam:** el cooldown y el máximo diario no se saltan con reintentos ni con el ciclo + manual.
- **Doble alerta:** un mismo evento no genera dos notificaciones (dedupe único).
- **Telegram caído:** la señal y la notificación in-app sobreviven; el fallo no rompe el ciclo.
- **P&L:** posiciones cerradas por stop/target calculan realizado exacto (sin doble conteo).
- **Simulado:** la UI y los mensajes dejan claro que no hay dinero real.

---

## File Structure

```
backend/app/portfolio/{__init__,service}.py
backend/app/alerts/{__init__,telegram,service}.py
backend/app/models/{paper,signal,notification}.py
backend/app/api/{portfolio,signals,alerts}.py
backend/tests/{test_portfolio,test_signals,test_telegram,test_f4_api}.py
frontend/app/(app)/portfolio/page.tsx
frontend/app/(app)/alerts/page.tsx
```

---

### Task 1: Cartera paper, sizing y P&L

**Files:** `app/portfolio/{__init__,service}.py`, `app/models/paper.py`, `tests/test_portfolio.py`, `app/models/__init__.py`.
**Interfaces:**
- `PaperAccount(id=1, initial_cash, cash, created_at, updated_at)`.
- `PaperPosition(id, symbol, quantity, entry_price, entry_date, stop, target, thesis_id, signal_id, status, exit_price, exit_date, realized_pnl, created_at)`.
- `get_account(db) -> PaperAccount` (crea con cash 10.000 si falta).
- `suggest_size(equity, cash, entry, stop, *, risk_pct, max_position_pct, max_positions, open_positions) -> tuple[float, float]` → `(qty, risk_dollars)`; `(0.0, 0.0)` si inválido.
- `open_position(db, *, symbol, entry, stop, target, thesis_id, signal_id=None) -> PaperPosition | None`.
- `mark_and_close(db, prices: dict[str, float]) -> list[PaperPosition]` (cierra si close ≤ stop o ≥ target; P&L realizado).
- `portfolio_snapshot(db, prices) -> dict` con cash, equity, posiciones (market value, unrealized), realized, pnl total.
- `reset_portfolio(db, initial_cash)`.
- `latest_prices(db, symbols) -> dict[str,float]` (último close por símbolo).
**Steps:** tests de sizing/caps, apertura, stop/target, reset y snapshot; implementación; commit.

### Task 2: Señales, notificaciones y Telegram

**Files:** `app/models/{signal,notification}.py`, `app/alerts/{__init__,telegram,service}.py`, `tests/{test_signals,test_telegram}.py`.
**Interfaces:**
- `Signal(id, thesis_id, symbol, action, entry, stop, target, confidence, size_qty, risk_dollars, dedupe_key unique, status, created_at)`.
- `Notification(id, signal_id, channel, title, body, priority, dedupe_key unique, status, created_at, read_at)`.
- `get_alert_settings(db) -> dict` y `set_alert_settings(db, values)` (enabled, max_per_day, cooldown_days) persistidos en `app_settings`.
- `create_signal(db, thesis, *, prices=None) -> Signal | None` (solo approved+buy; anti-spam; sizing vía Task 1).
- `TelegramNotifier(token, chat_id, client=None)` con `send(text) -> None`; `from_settings(db)`; `TelegramError`.
- `notify_signal(db, signal, thesis, notifier=None) -> list[Notification]` (in-app siempre; Telegram si configurado; fallo Telegram no rompe).
- `process_thesis(db, thesis, *, notifier=None, prices=None) -> dict` → `{signal, position, notifications}`; abre posición con `open_position`.
**Steps:** tests de señal aprobada, cooldown/máximo/dedupe, sizing, Telegram mock (éxito/fallo), in-app y no fuga de token; implementación; commit.

### Task 3: API e integración

**Files:** `app/api/{portfolio,signals,alerts}.py`, `app/main.py`, `app/api/analysis.py`, `app/services/scheduler.py`, `tests/test_f4_api.py`.
**Endpoints (Bearer):**
- `GET /api/portfolio` (snapshot), `POST /api/portfolio/reset {initial_cash}`.
- `GET /api/signals?limit=20`.
- `GET /api/alerts?limit=50`, `POST /api/alerts/{id}/read`, `POST /api/alerts/read-all`.
- `GET/PUT /api/alerts/settings`.
- `POST /api/analysis/run` devuelve además `signal`, `position`, `notifications` (procesa la tesis).
- Ciclo diario: tras analizar, `process_thesis` para cada tesis aprobada; antes, `mark_and_close` con precios.
- Dashboard: `alerts_today` y `unread_alerts` reales.
**Steps:** tests de auth, portfolio/reset, señales, alertas/read/settings, analysis con processing, ciclo con notificaciones; implementación; commit.

### Task 4: UI Alertas y Portafolio

**Files:** `frontend/app/(app)/alerts/page.tsx`, `frontend/app/(app)/portfolio/page.tsx`, `frontend/components/sidebar.tsx`, `frontend/app/(app)/dashboard/page.tsx`.
**Steps:** Portafolio (cash/equity/P&L, posiciones, reset con capital, etiqueta “simulado”); Alertas (lista, marcar leída/todas, preferencias enabled/max/cooldown); sidebar activo; dashboard con alertas reales; build/lint; commit.

---

## Verificación final

- [ ] `pytest` verde, `ruff` limpio; build/lint frontend limpios.
- [ ] Smoke real: backtest + análisis aprobado → señal, posición paper y alerta in-app/Telegram (si configurado), con sizing correcto.
- [ ] Reiniciar y ejecutar el ciclo: no duplica señales por cooldown.
- [ ] `git status` vacío.
