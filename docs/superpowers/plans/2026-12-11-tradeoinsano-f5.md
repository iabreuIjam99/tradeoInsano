# TradeoInsano — Plan de implementación Fase 5 (reportes y export)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`).

**Goal:** Generar **reportes diarios y semanales** (P&L vs SPY, aciertos, alertas), enviarlos por Telegram/panel, exportar **CSV** verificable y programar la generación en Windows.

**Architecture:** Un servicio de snapshots guarda el equity diario; el motor de reportes compara el periodo contra SPY, agrega trades cerrados/señales/alertas, produce un `summary_json` + cuerpo de texto, lo persiste y opcionalmente lo envía. Un CLI permite ejecutarlo desde el Programador de tareas de Windows sin depender de la API. La UI lista/ve/descarga reportes.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy, Telegram, pytest, ruff; Next.js + Tailwind; PowerShell para la tarea de Windows.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- Reportes honestos: P&L **bruto** (sin comisiones no modeladas), etiqueta “simulado”, sin promesas.
- VS SPY: mismo rango de fechas; si falta SPY, `null` y motivo.
- Snapshots diarios idempotentes por fecha local (`settings.app_tz`).
- CSV: UTF-8, cabecera, fechas ISO, importes sin símbolo de moneda; cuadra con la DB.
- Telegram: token cifrado; fallo no rompe el reporte; sin fugas en logs.
- Windows: tarea programada lunes–viernes 18:30 vía script; no depende de la API.
- Tests sin red (Telegram/LLM mockeados); `pytest`, `ruff`, build/lint, `git status` limpio.
- Skills: `ml4t-tearsheet`, `ml4t-risk-metrics`, `ml4t-monitoring-alerting`.

## Review Focus

- **Datos del reporte:** equity/retorno/SPY/alpha cuadran con snapshots y barras; sin doble conteo.
- **Snapshots:** idempotentes por día; no pisan días pasados; zona horaria local.
- **CSV:** columnas y filas exactas; apertura en Excel (UTF-8/BOM opcional); no incluye secretos.
- **Telegram caído:** reporte persistido y visible en panel; fallo aislado.
- **Scheduler/CLI:** no duplica reportes del mismo día; errores no rompen el ciclo.
- **Etiquetas:** “simulado”, P&L bruto, sin promesas de rentabilidad.

---

## File Structure

```
backend/app/reports/{__init__,snapshots,engine,csv_export,cli}.py
backend/app/models/{equity_snapshot,report}.py
backend/app/api/reports.py
backend/tests/{test_reports,test_report_csv,test_reports_api}.py
scripts/register_daily_report_task.ps1
frontend/app/(app)/reports/page.tsx
```

---

### Task 1: Snapshots y motor de reportes

**Files:** `app/models/{equity_snapshot,report}.py`, `app/reports/{__init__,snapshots,engine}.py`, `tests/test_reports.py`, `app/models/__init__.py`.
**Interfaces:**
- `EquitySnapshot(id, date unique, cash, equity, pnl_total, created_at)`.
- `Report(id, kind, period_start, period_end, summary_json, body_text, created_at)`.
- `snapshot_equity(db, *, as_of: date | None = None, prices=None) -> EquitySnapshot` (upsert por fecha local; no toca días pasados).
- `generate_report(db, kind: str, *, as_of=None, send=False, notifier=None) -> Report`.
- `report_to_dict(report) -> dict`.
- Summary: `{kind, period_start, period_end, equity_start, equity_end, return_pct, pnl, spy_return_pct, alpha_pct, realized_pnl, closed_trades, win_rate, signals, alerts, theses, positions_open, cash, top_positions}`.
- Cuerpo de texto en español con “SIMULADO” y “P&L bruto”.
**Steps:** tests de snapshot idempotente, daily con SPY, weekly, sin SPY, win rate/trades; implementación; commit.

### Task 2: CSV, CLI y tarea de Windows

**Files:** `app/reports/csv_export.py`, `app/reports/cli.py`, `scripts/register_daily_report_task.ps1`, `tests/test_report_csv.py`.
**Interfaces:**
- `export_trades_csv(db, start=None, end=None) -> str` (posiciones cerradas).
- `export_signals_csv(db, start=None, end=None) -> str`.
- `python -m app.reports.cli report --kind daily|weekly [--send]` (trabaja contra la DB local; usa Telegram si `--send`).
- `register_daily_report_task.ps1`: crea tarea Windows lunes–viernes 18:30 que ejecuta el CLI con `backend\.venv\Scripts\python.exe` y `workdir backend`.
**Steps:** tests de cabeceras/filas/fechas; CLI con DB de test; script documentado; commit.

### Task 3: API y scheduler

**Files:** `app/api/reports.py`, `app/main.py`, `app/services/scheduler.py`, `tests/test_reports_api.py`.
**Endpoints (Bearer):**
- `GET /api/reports?limit=20`, `GET /api/reports/{id}`.
- `POST /api/reports/{kind}` (`daily`|`weekly`) → genera (body `{send?: bool}`); 422 kind inválido.
- `GET /api/reports/{id}/csv`, `GET /api/export/trades.csv`, `GET /api/export/signals.csv` (text/csv).
- 401.
**Scheduler:** tras el ciclo diario, `snapshot_equity` + `generate_report("daily", send=True)`; los viernes también weekly. Errores aislados; no duplicar reporte del mismo día/kind.
**Steps:** tests auth, generate/list/detail, CSV, scheduler con fake; commit.

### Task 4: UI Reportes

**Files:** `frontend/app/(app)/reports/page.tsx`, `frontend/components/sidebar.tsx`.
**Steps:** lista de reportes (kind/fecha/resumen), detalle con tarjetas (retorno, SPY, alpha, win rate, trades, alerts), cuerpo, botones “Generar diario/semanal”, descargar CSV (trades/signals), estado vacío/error, sidebar Reportes activo; build/lint; commit.

---

## Verificación final

- [ ] `pytest` verde; `ruff` limpio; build/lint frontend limpios.
- [ ] Smoke: generar diario y semanal con datos reales; CSV cuadra con DB; Telegram recibe el reporte (si configurado).
- [ ] CLI ejecuta sin API y crea el reporte; script de Windows documentado.
- [ ] `git status` vacío.
