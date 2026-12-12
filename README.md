# TradeoInsano

Guía de inversión autónoma (research assistant) para acciones y ETFs. Analiza,
explica y avisa por panel y Telegram. La implementación cubre F0–F6: datos,
backtest, agentes y tesis con evidencia, cartera paper y cartera real de solo
lectura, Misión/Tesis/Mesa, reportes y visión opcional de gráficos.

**TradeoInsano NO ejecuta órdenes.** No está conectado a ningún bróker ni envía
operaciones al mercado. Todo el dinero, las posiciones y el P&L de la cartera
principal son **simulados**, y así se etiqueta en el panel, los reportes y
Telegram. La **cartera real** es un registro manual de **solo lectura**: sirve
para contexto y avisos, pero no se opera desde la app.

## Manual de uso y operación

Para leer sin tecnicismos: **`docs/manual/dist/tradeoinsano-manual.pdf`** (54
páginas, 53 numeradas). Cubre el uso del panel, cómo convertir una señal en una
orden real y cómo mantener la instalación. Se compila desde `docs/manual/` con
`.\docs\manual\build.ps1`.


## Qué incluye

| Fase | Entrega |
|---|---|
| **F0** | API FastAPI + SQLite, login de un solo usuario con JWT, secretos cifrados y panel oscuro. |
| **F1** | Watchlist, barras diarias, indicadores, gráficos y grafo de mercado. |
| **F2** | Backtest reproducible de estrategias con métricas frente a SPY y resultados persistidos. |
| **F3** | Agentes y tesis con evidencia; el gate exige backtest y datos frescos. |
| **F4** | Señales con entrada/objetivo/stop/confianza, cartera paper, alertas in-app y Telegram. |
| **F5** | Reportes diarios/semanales, exportación CSV, diario de aciertos y tareas programadas de Windows. |
| **F6** | Visión de gráficos opcional, cartera real de solo lectura, Misión, Tesis (grafo), Mesa, cobertura configurable, reportes provisionales, locks multi-proceso, CSP/logout y CI. |

## Visión de gráficos (opcional)

La visión está **apagada por defecto**. Se configura en **Configuración →
Visión de gráficos** (API compatible con OpenAI; Ollama no necesita clave) y
solo se usa si hay proveedor, URL y modelo configurados.

- El backend genera un PNG propio de 1200×700 (velas, EMA20/50 y volumen) y lo
  envía al modelo solo si `supports_images` está activo. Si el modelo no acepta
  imágenes, no se envía nada y el resultado es `skipped`.
- Las observaciones se cachean por hash de imagen durante 7 días por defecto
  (0–30), y cada ciclo gasta como máximo 3 imágenes (1–10).
- Si la visión no está configurada, falla o el proveedor no responde, el ciclo
  **continúa**: registra `vision.skipped`/`vision.failed` y las tesis siguen sin
  evidencia de visión.
- `gate_required` es opcional y solo aplica cuando la visión está configurada.
- La API key se guarda cifrada y enmascarada; nunca aparece en logs, auditoría
  ni respuestas.

## Cartera real (solo lectura)

La pestaña **Real (solo lectura)** de `/portfolio` guarda posiciones manuales
(símbolo, cantidad, costo medio, fecha y notas) o las importa desde CSV con
cabecera `symbol,quantity,avg_cost[,opened_at,notes]`.

- Se calcula valor, P&L estimado, concentración y un stop sugerido del −8% con
  el último precio diario disponible.
- Marca avisos cuando falta precio, el precio está *stale*, la concentración
  supera el máximo de la Misión o el precio cae bajo el stop sugerido.
- **No se mezcla con la cartera paper** y no hay rutas de compra, venta,
  órdenes ni bróker. El P&L es una estimación, no el estado de tu corredor.

## Misión, Tesis y Mesa

- **Misión** (`/mision`): capital de referencia, tolerancia (conservadora,
  moderada o agresiva), universo de la watchlist, máximo por posición, pérdida
  diaria máxima y número de posiciones. Alimenta el sizing determinista y limita
  qué símbolos analiza el ciclo. Sin Misión se usan los valores por defecto; el
  capital de referencia no reescribe una cartera paper existente.
- **Tesis** (`/tesis`): grafo de solo lectura misión → tesis → evidencia → señal
  → posición → resultado, con detalle de gate, backtest, evidencia (incluida la
  visión) y resultado hipotético. El grafo no inventa nodos sin filas.
- **Mesa** (`/mesa`): estado de los agentes, últimas corridas del ciclo,
  duración, símbolos, errores, tokens y costo, cobertura de la watchlist y
  ajustes de análisis. El costo es 0 si no configuras tarifas; no se inventa.

## Cobertura y reportes

- **Cobertura configurable**: `analysis.symbols_per_cycle` (1–50, por defecto 5)
  decide cuántos símbolos analiza cada ciclo, priorizando los que no tienen
  tesis y luego los menos recientes. `analysis.cache_days` (por defecto 1) evita
  repetir el LLM con el mismo contexto y `llm.daily_token_limit` frena el gasto.
- **Reportes**: el ciclo guarda un snapshot de equity y genera el reporte diario
  (y el semanal los viernes). También se pueden generar desde el panel o con
  `python -m app.reports.cli report --kind daily` desde `backend/`; la
  exportación CSV está disponible por reporte.
- Un reporte histórico se marca **PROVISIONAL** si no existe el snapshot exacto
  del periodo: muestra las fechas reales y **no publica alpha** en ese caso. Los
  reportes ya persistidos no se reescriben.

## Requisitos

- Python 3.14 o superior, con el launcher `py` disponible (recomendado en
  Windows). Los scripts usan `py` si existe y caen a `python` si no.
- Node.js 24 o superior (con `npm`).
- PowerShell 5.1 o superior para los scripts de arranque.

## Arranque

Abre dos terminales PowerShell en la raíz del repositorio.

Backend (crea `backend\.venv` si falta e instala runtime + dev al arrancar):

```powershell
.\scripts\dev-backend.ps1
```

Frontend (instala `node_modules` si falta):

```powershell
.\scripts\dev-frontend.ps1
```

URLs:

- API: http://127.0.0.1:8000
- Documentación de la API: http://127.0.0.1:8000/docs
- Panel web: http://127.0.0.1:3000

Abre el panel en **http://127.0.0.1:3000** (no en el puerto de la API). En el
primer arranque la base de datos está vacía y la pantalla de acceso pedirá crear
la contraseña; no hay usuario por defecto.

## Primer acceso

1. Abre http://127.0.0.1:3000. La app redirige a `/login`.
2. Si es la primera vez, la pantalla detecta que no hay acceso y pide **crear**
   la contraseña (mínimo 8 caracteres, con confirmación). Se guarda para el
   usuario `owner`.
3. Si el acceso ya existe, la misma pantalla pasa automáticamente a pedir la
   contraseña para iniciar sesión.
4. Configura LLM, Telegram y, si quieres, la visión en **Configuración**.

La sesión usa un JWT que el navegador guarda en `localStorage` bajo la clave
`tradeo_token`. No hay registro público ni recuperación de contraseña.

## Seguridad de la sesión

- El JWT viaja como `Authorization: Bearer <token>` en cada llamada a la API.
- **No hay cookies httpOnly en v1**: el token es accesible desde JavaScript, así
  que un XSS podría robarlo. Para reducirlo, el frontend envía una
  `Content-Security-Policy` estricta (definida en `frontend/next.config.ts`) que
  limita scripts, estilos, imágenes, fuentes y conexiones al propio panel y a la
  API local (`http://127.0.0.1:8000`). `unsafe-eval` solo se incluye en
  desarrollo. En v1 siguen permitidos los scripts y estilos inline
  (`'unsafe-inline'`): no hay nonces.
- Si `NEXT_PUBLIC_API_URL` apunta a otro origen, hay que añadirlo también a
  `connect-src` en `frontend/next.config.ts`; si no, el navegador bloquea las
  llamadas a la API.
- Cabeceras adicionales del panel: `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer` y `X-Frame-Options: DENY` (además de
  `frame-ancestors 'none'` en la CSP).
- **Cerrar sesión**: el botón “Cerrar sesión” está al pie del sidebar en desktop
  y al pie del menú lateral en móvil. Borra el token de `localStorage` y
  redirige a `/login`; no llama a la API. Como el JWT no tiene estado, no hay
  revocación en el servidor: el token sigue siendo válido hasta expirar, pero
  deja de estar en el cliente.

## Datos y secretos

- `data/` contiene la base SQLite (`data/tradeoinsano.db`) y sus archivos WAL.
  Es datos de ejecución: no se versiona.
- `keys/` contiene las claves locales:
  - `keys/secret.key`: clave Fernet con la que se cifran los secretos de
    configuración en la base de datos.
  - `keys/jwt.key`: clave de firma de los tokens JWT.
  Ambos directorios están excluidos de Git. **No borres `keys/` si quieres
  conservar los secretos guardados**; sin `secret.key` no se pueden descifrar.
- Se puede cambiar la ubicación con `TRADEO_DATA_DIR` y `TRADEO_KEYS_DIR`. Por
  defecto la base SQLite se deriva de `data_dir` (`<data_dir>/tradeoinsano.db`);
  `TRADEO_DATABASE_URL` tiene prioridad si se define.
- Para un smoke aislado, define las tres variables: `TRADEO_DATA_DIR` (base y
  `locks/`), `TRADEO_KEYS_DIR` (claves Fernet/JWT) y `TRADEO_DATABASE_URL`
  (SQLite temporal). Así no tocas `data/` ni `keys/` reales. Los locks viven en
  `<data_dir>/locks/`, por lo que también siguen a `TRADEO_DATA_DIR`.

## Scheduler

Con el backend arrancado, APScheduler programa el ciclo diario de lunes a
viernes a las 18:15 en `America/Santo_Domingo`. El ciclo sincroniza la
watchlist (hasta 50 símbolos), analiza hasta `analysis.symbols_per_cycle`
símbolos (5 por defecto) **menos recientemente analizados**, aplica el universo
de la Misión si existe, usa la visión si está configurada y registra un evento
`cycle.run` por símbolo. Si no hay LLM configurado registra `cycle.skipped` sin
fallar; si no hay visión, el ciclo sigue igual. Después guarda el snapshot de
equity y genera el reporte diario.

Los reportes también se pueden programar fuera del backend con las tareas de
Windows:

```powershell
.\scripts\register_daily_report_task.ps1
```

El botón **Ejecutar ciclo ahora** del panel lanza el mismo ciclo manualmente.

Para arrancar el backend sin el scheduler (por ejemplo en tests o desarrollo):

```powershell
$env:TRADEO_ENABLE_SCHEDULER = "0"
.\scripts\dev-backend.ps1
```

## Proceso único y coordinación

TradeoInsano está diseñado para **un solo proceso de backend** y **un solo
usuario**. Los locks en memoria serializan operaciones dentro del proceso y los
locks de archivo en `<data_dir>/locks/` coordinan el **ciclo diario**, el
**reset de cartera** y la **generación de reportes** entre la API y el CLI (u
otro proceso que use el mismo `data_dir`):

- Si el ciclo está ocupado, `POST /api/scheduler/run-now` responde **409** y el
  scheduler omite su ejecución sin caerse.
- Si la cartera está ocupada, `POST /api/portfolio/reset` responde **409**.
- Si los reportes están ocupados, `POST /api/reports/{kind}` responde **409** y
  `python -m app.reports.cli` termina con código 1 y un mensaje claro.

El lock coordina CLI y API; **no habilita multi-usuario ni varios backends
concurrentes**. No ejecutes dos procesos de backend apuntando a la misma base de
datos.

- El **reset** de la cartera borra posiciones, snapshots de equity y reportes
  (las señales y alertas se conservan). No hay deshacer.

## Dependencias

- `backend/requirements.txt`: rangos compatibles de runtime (fuente única).
- `backend/requirements.lock`: versiones exactas instaladas y probadas. Úsalo
  para reproducir el entorno (`pip install -r requirements.lock`).
- `backend/requirements-dev.txt`: runtime + `pytest` + `ruff` + `pyyaml`; es lo
  que instala `scripts/dev-backend.ps1` y lo que usa CI.

## Calidad y CI

Comprobaciones locales:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
backend\.venv\Scripts\python.exe -m ruff check backend scripts
npm --prefix frontend run build
npm --prefix frontend run lint
```

El workflow de GitHub Actions (`.github/workflows/ci.yml`) se ejecuta en cada
`push` y `pull_request`, con `permissions: contents: read` y sin secretos:

- **Backend** en Ubuntu con Python 3.14: instala
  `backend/requirements-dev.txt`, corre `python -m pytest tests -q` dentro de
  `backend` y `python -m ruff check backend scripts` desde la raíz.
- **Frontend** en Ubuntu con Node.js 24: `npm ci --prefix frontend`,
  `npm run build --prefix frontend` y `npm run lint --prefix frontend`.

No hay E2E ni Playwright en CI; los tests de frontend son build + lint.

## Licencia

MIT, año 2026, titulares “TradeoInsano contributors”. El texto completo está en
`LICENSE`. Las skills vendorizadas conservan sus licencias originales (ML4T,
Apache-2.0; Monty, MIT) y se detallan en `NOTICE`.

## Diferido

- Tests E2E con Playwright/Chromium y `npm run e2e` (decisión de producto).
- Configurar un proveedor real de visión en esta instalación: el flujo ya está
  implementado y probado con un cliente fake.
- Revocación de JWT en el servidor: en v1 el logout es local y el token expira
  por sí solo.
