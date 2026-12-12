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

## Flujo de ramas (obligatorio)

- **Todo cambio nuevo se hace en la rama `prueba`.** Si no existe, crearla desde
  la rama principal (`master`).
- **No commitear cambios directamente en `master`** ni mergear/pushear a la rama
  principal sin permiso. El usuario llama "main" a la rama principal; en este
  repositorio esa rama es `master`.
- Al terminar un cambio: dejarlo **commiteado en `prueba`**, indicar qué se probó
  y **esperar validación**. No hacer `git push` de `prueba` salvo que el usuario
  lo pida.
- Solo cuando el usuario **valide y confirme explícitamente** ("push a main",
  "mergea", "sube los cambios"): integrar `prueba` en `master` y ejecutar
  `git push origin master`.
- Para saltarse esta regla hace falta una instrucción explícita del usuario en
  ese momento; no se asume por urgencia ni por costumbre.

## Skills de trading (método + proceso)

Hay dos fuentes vendorizadas, indexadas en `skills/index.json`:

- **ML4T** (`skills/ml4t/`, Apache-2.0): método quant y validación.
- **Monty** (`skills/monty/`, MIT): proceso de trader, sizing, disciplina y riesgo.

**Antes de implementar una tarea de F2–F5, lee la skill correspondiente y cita en el
plan/test qué regla aplicaste.** No se ejecutan: son guía; las garantías viven en
código y tests. Mapa completo: `docs/skills/ml4t-mapping.md` y
`docs/skills/monty-mapping.md`.

| Fase | Skills obligatorias |
|---|---|
| **F2 Backtest** | `ml4t-run-backtest`, `ml4t-cost-model`, `ml4t-walk-forward-cv`, `ml4t-purging-embargo`, `ml4t-deflated-sharpe`, `ml4t-backtest-overfitting`, `ml4t-lookahead-bias`, `ml4t-survivorship-bias`, `ml4t-transaction-costs`, `backtest-expert` |
| **F3 Agentes** | `ml4t-data-leakage`, `ml4t-point-in-time`, `ml4t-feature-validation`, `ml4t-multi-agent-forecasting`, `ml4t-agent-tool-contracts` |
| **F4 Riesgo/alertas** | `ml4t-position-sizing`, `ml4t-risk-metrics`, `ml4t-stress-test`, `ml4t-kill-switch`, `ml4t-monitoring-alerting`, `position-sizer`, `pre-trade-discipline-gate`, `drawdown-circuit-breaker` |
| **Datos** | `ml4t-fetch-data`, `ml4t-validate-data`, `ml4t-build-bars`, `ml4t-define-universe`, `data-quality-checker` |

Mapa completo y qué se traduce a código: `docs/skills/ml4t-mapping.md`.

## Arquitectura rápida

- `backend/` FastAPI + SQLAlchemy + SQLite; datos en `data/`, claves en `keys/`.
- `frontend/` Next.js App Router + Tailwind (tema oscuro).
- `docs/superpowers/specs/` diseño; `docs/superpowers/plans/` planes por fase.
- `backend/app/data/` Yahoo + sync; `backend/app/analytics/` indicadores, gráficos, grafo.
- `scripts/` instalación de skills y utilidades de desarrollo.
