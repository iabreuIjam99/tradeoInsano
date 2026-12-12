# Anexos

## A. Formatos CSV

**Cartera real** (`Portafolio → Real → Importar CSV`). Máximo 200 filas.

```csv
symbol,quantity,avg_cost,opened_at,notes
AAPL,5,240.00,2026-09-13,Compra inicial
TSLA,6,420.00,2026-08-24,Entrada por la fusión
```

Solo `symbol`, `quantity` y `avg_cost` son obligatorios. `opened_at` admite
`YYYY-MM-DD`.

**Exportaciones del panel**: `Trades CSV` y `Señales CSV` en **Reportes**.

## B. Rutas de la API

Todas salvo salud y autenticación piden `Authorization: Bearer <token>`.

| Grupo | Rutas |
|---|---|
| Salud | `GET /api/health` |
| Auth | `GET /api/auth/status`, `POST /api/auth/setup`, `POST /api/auth/login`, `GET /api/auth/me` |
| Dashboard | `GET /api/dashboard/summary`, `POST /api/scheduler/run-now` |
| Mercado | `/api/market/...` (instrumentos, barras, indicadores, chart, noticias, grafo, sync) |
| Watchlist | `GET/POST /api/watchlist`, `DELETE /api/watchlist/{symbol}` |
| Misión | `GET/PUT /api/mission` |
| Análisis | `POST /api/analysis/run`, `GET /api/analysis/theses`, `GET /api/analysis/theses/graph`, `GET/PUT /api/analysis/settings`, `GET /api/analysis/coverage` |
| Tesis | `GET /api/theses`, `GET /api/theses/graph` |
| Mesa | `GET /api/mesa/status`, `GET /api/mesa/runs` |
| Cartera paper | `GET /api/portfolio`, `POST /api/portfolio/reset` |
| Cartera real | `GET/POST /api/real-portfolio`, `PUT/DELETE /api/real-portfolio/{id}`, `POST /api/real-portfolio/import` |
| Señales y alertas | `GET /api/signals`, `GET /api/alerts`, `POST /api/alerts/{id}/read`, `POST /api/alerts/read-all`, `GET/PUT /api/alerts/settings` |
| Reportes | `GET /api/reports`, `GET /api/reports/{id}`, `POST /api/reports/{kind}`, `GET /api/reports/{id}/csv`, `GET /api/export/trades.csv`, `GET /api/export/signals.csv` |
| Backtest | `GET /api/backtest/strategies`, `POST /api/backtest/run`, `GET /api/backtest/runs`, `GET /api/backtest/runs/{id}`, `DELETE /api/backtest/runs/{id}` |
| Configuración | `GET/PUT /api/settings/llm`, `POST /api/settings/llm/test`, `POST /api/settings/llm/models`, `GET/PUT /api/settings/telegram`, `GET/PUT /api/settings/vision` |

La documentación interactiva está en `http://127.0.0.1:8000/docs` con el backend
encendido.

## C. Comandos de referencia

**Arranque y scheduler:**

```powershell
.\scripts\dev-backend.ps1
.\scripts\dev-frontend.ps1

$env:TRADEO_ENABLE_SCHEDULER = "0"
.\scripts\dev-backend.ps1
```

**Reportes por CLI y tareas de Windows:**

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.reports.cli report --kind daily
.\.venv\Scripts\python.exe -m app.reports.cli report --kind weekly
.\scripts\register_daily_report_task.ps1
```

**Calidad y manual:**

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
backend\.venv\Scripts\python.exe -m ruff check backend scripts
npm --prefix frontend run build
npm --prefix frontend run lint
.\docs\manual\build.ps1
backend\.venv\Scripts\python.exe scripts\check_manual.py --all
```

## D. Variables de entorno

| Variable | Para qué | Por defecto |
|---|---|---|
| `TRADEO_DATA_DIR` | Carpeta de datos | `data/` |
| `TRADEO_KEYS_DIR` | Carpeta de claves | `keys/` |
| `TRADEO_DATABASE_URL` | URL de SQLite | derivada de `data_dir` |
| `TRADEO_ENABLE_SCHEDULER` | `0` apaga el ciclo automático | activo |
| `TRADEO_SECRET_KEY` | Clave Fernet externa | `keys/secret.key` |
| `TRADEO_JWT_KEY` | Clave de firma JWT externa | `keys/jwt.key` |
| `NEXT_PUBLIC_API_URL` | URL de la API que usa el panel | `http://127.0.0.1:8000` |

## E. Dónde pedir ayuda

- `README.md` del repositorio: instalación, seguridad, CI y decisiones.
- `docs/superpowers/specs/` y `docs/superpowers/plans/`: diseño y planes por
  fase.
- `http://127.0.0.1:8000/docs`: la API completa.
