# AGENTS.md — TradeoInsano

## Qué es

Guía de inversión autónoma (research assistant) para acciones y ETFs.
**No ejecuta órdenes, no pide llaves con permiso de trading y no custodia dinero.**
Analiza datos de mercado, forma tesis con evidencia y avisa por panel/Telegram.

## Comandos

Desde la raíz del repo:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
backend\.venv\Scripts\python.exe -m ruff check backend scripts
npm --prefix frontend run build
npm --prefix frontend run lint
.\scripts\dev-backend.ps1
.\scripts\dev-frontend.ps1
```

## Reglas duras

- No ejecutar `git clean` ni `git reset --hard`; no borrar `.venv`, `.superpowers`, `data/` ni `keys/`.
- Secretos (API keys, token de Telegram) cifrados y enmascarados; nunca en logs.
- La app escucha en `127.0.0.1`; un solo usuario.
- Toda recomendación exige evidencia y backtest; el LLM propone, el código decide.
- Commits con `git commit -F <archivo>` (el shell de Windows rompe comillas dobles).

## Skills ML4T (método cuantitativo)

Las skills vendorizadas están en `skills/ml4t/<name>/SKILL.md` e indexadas en
`skills/index.json` (fuente: `vendor/ml4t-skills`, Apache-2.0, ver `NOTICE`).

**Antes de implementar una tarea de F2–F5, lee la skill correspondiente y cita en el
plan/test qué regla aplicaste.** No se ejecutan: son guía; las garantías viven en
código y tests.

| Fase | Skills obligatorias |
|---|---|
| **F2 Backtest** | `ml4t-run-backtest`, `ml4t-cost-model`, `ml4t-walk-forward-cv`, `ml4t-purging-embargo`, `ml4t-deflated-sharpe`, `ml4t-backtest-overfitting`, `ml4t-lookahead-bias`, `ml4t-survivorship-bias`, `ml4t-transaction-costs` |
| **F3 Agentes** | `ml4t-data-leakage`, `ml4t-point-in-time`, `ml4t-feature-validation`, `ml4t-multi-agent-forecasting`, `ml4t-agent-tool-contracts` |
| **F4 Riesgo/alertas** | `ml4t-position-sizing`, `ml4t-risk-metrics`, `ml4t-stress-test`, `ml4t-kill-switch`, `ml4t-monitoring-alerting` |
| **Datos** | `ml4t-fetch-data`, `ml4t-validate-data`, `ml4t-build-bars`, `ml4t-define-universe` |

Mapa completo y qué se traduce a código: `docs/skills/ml4t-mapping.md`.

## Arquitectura rápida

- `backend/` FastAPI + SQLAlchemy + SQLite; datos en `data/`, claves en `keys/`.
- `frontend/` Next.js App Router + Tailwind (tema oscuro).
- `docs/superpowers/specs/` diseño; `docs/superpowers/plans/` planes por fase.
- `backend/app/data/` Yahoo + sync; `backend/app/analytics/` indicadores, gráficos, grafo.
- `scripts/` instalación de skills y utilidades de desarrollo.
