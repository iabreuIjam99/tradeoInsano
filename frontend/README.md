# TradeoInsano — Frontend

Guía de inversión autónoma. Interfaz web con tema oscuro, acento violeta y
sidebar fija tipo panel de operaciones de ARTEX. Copy en español. No ejecuta
órdenes: la cartera principal es simulada y la cartera real es un registro
manual de solo lectura.

## Stack

- Next.js 16 (App Router) + TypeScript strict
- Tailwind CSS v4
- ESLint (eslint-config-next)
- lucide-react (iconos)

## Rutas

| Ruta | Contenido |
|---|---|
| `/login` | Crear la contraseña la primera vez o iniciar sesión. |
| `/dashboard` | Salud de la API, resumen, próxima ejecución y botón para lanzar el ciclo. |
| `/mision` | Capital de referencia, tolerancia, universo, límites de sizing y riesgo. |
| `/mesa` | Agentes, corridas del ciclo, tokens/costo, cobertura y ajustes de análisis. |
| `/portfolio` | Pestañas **Paper (simulada)** y **Real (solo lectura)**; alta, edición, borrado e import CSV de la cartera real. |
| `/tesis` | Grafo misión → tesis → evidencia → señal → posición → resultado y detalle de cada tesis. |
| `/market` | Instrumentos, sincronización y estado de datos. |
| `/market/[symbol]` | Barras, indicadores, gráfico, noticias y enlaces de análisis. |
| `/market/graph` | Grafo de mercado (instrumento → sector → correlaciones). |
| `/backtest` | Estrategias, ejecución y resultados persistidos. |
| `/alerts` | Alertas in-app y ajustes de notificación. |
| `/reports` | Reportes diarios/semanales, badge **PROVISIONAL** y exportación CSV. |
| `/analysis` | Análisis manual, tesis, evidencia (incluida visión) y ejecución del pipeline. |
| `/settings` | LLM, Telegram y visión de gráficos; test de conexión y modelos. |

## Estructura

```
frontend/
  app/
    layout.tsx              # Raíz (metadatos, fuentes)
    page.tsx                # Redirección /login o /dashboard
    login/page.tsx          # Setup (POST /api/auth/setup) y login (POST /api/auth/login)
    (app)/
      layout.tsx            # Shell protegido (sidebar + barra superior móvil)
      dashboard/page.tsx
      mision/page.tsx
      mesa/page.tsx
      portfolio/page.tsx    # Tabs paper/real
      portfolio/real-panel.tsx
      tesis/page.tsx        # + thesis-graph.tsx, thesis-detail.tsx, format.ts
      market/page.tsx, market/[symbol]/page.tsx, market/graph/page.tsx
      backtest/page.tsx
      alerts/page.tsx
      reports/page.tsx
      analysis/page.tsx
      settings/page.tsx
  components/
    button.tsx, card.tsx, field.tsx, sidebar.tsx, logout-button.tsx
  lib/
    auth.ts                 # getToken/setToken/clearToken (clave: tradeo_token)
    api.ts                  # api<T>(path, init) con Bearer, manejo 401/422/red
    urls.ts                 # allowlist de enlaces http/https
  .env.local.example        # NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

## Endpoints de la API

Backend FastAPI en `http://127.0.0.1:8000`; todas las rutas salvo salud y auth
piden `Authorization: Bearer <token>`.

- **Auth**: `GET /api/health`, `GET /api/auth/status`, `POST /api/auth/setup`,
  `POST /api/auth/login`, `GET /api/auth/me`.
- **Dashboard**: `GET /api/dashboard/summary` (503/degradado si la base no
  responde) y `POST /api/scheduler/run-now`.
- **Mercado**: instrumentos, barras, indicadores, chart, noticias, grafo,
  estado, seed y sync (`/api/market/...`).
- **Watchlist**: `GET/POST /api/watchlist`, `DELETE /api/watchlist/{symbol}`.
- **Misión**: `GET/PUT /api/mission`.
- **Análisis y tesis**: `POST /api/analysis/run`, `GET /api/analysis/theses`,
  `GET /api/analysis/theses/{id}`, `GET /api/analysis/theses/graph`,
  `GET/PUT /api/analysis/settings`, `GET /api/analysis/coverage`.
- **Mesa**: `GET /api/mesa/status`, `GET /api/mesa/runs?limit=20`.
- **Portafolio paper**: `GET /api/portfolio`, `POST /api/portfolio/reset`.
- **Portafolio real**: `GET/POST /api/real-portfolio`,
  `PUT/DELETE /api/real-portfolio/{id}`, `POST /api/real-portfolio/import`.
- **Señales y alertas**: `GET /api/signals`, `GET /api/alerts`,
  `POST /api/alerts/read-all`, `POST /api/alerts/{id}/read`,
  `GET/PUT /api/alerts/settings`.
- **Reportes**: `GET /api/reports`, `GET /api/reports/{id}`,
  `POST /api/reports/{kind}`, `GET /api/reports/{id}/csv`,
  `GET /api/export/trades.csv`, `GET /api/export/signals.csv`.
- **Backtest**: `GET /api/backtest/strategies`, `POST /api/backtest/run`,
  `GET /api/backtest/runs`, `GET /api/backtest/runs/{id}`,
  `DELETE /api/backtest/runs/{id}`.
- **Settings**: `GET/PUT /api/settings/llm`, `POST /api/settings/llm/test`,
  `POST /api/settings/llm/models`, `GET/PUT /api/settings/telegram`,
  `GET/PUT /api/settings/vision`.

## Variables de entorno

Copiar `frontend/.env.local.example` a `frontend/.env.local` y ajustar
`NEXT_PUBLIC_API_URL` si el backend no está en `http://127.0.0.1:8000`.

## Comandos

```bash
cd frontend
npm ci               # instalación reproducible desde package-lock.json
npm run dev          # servidor de desarrollo
npm run build        # build de producción (gate: debe pasar sin errores TS)
npm run lint         # ESLint (debe estar limpio)
```

En CI se usan `npm ci --prefix frontend`, `npm run build --prefix frontend` y
`npm run lint --prefix frontend` con Node.js 24.

## Visión de gráficos

La tarjeta **Visión de gráficos** de `/settings` configura `enabled`, proveedor,
URL, modelo, API key, `supports_images`, `gate_required`, máximo de imágenes por
ciclo (1–10, por defecto 3), timeout (5–180 s) y días de caché (0–30, por
defecto 7). La clave se muestra enmascarada y solo se envía si el usuario
escribe una nueva.

La visión es opcional: si no está configurada, el modelo no acepta imágenes o
el proveedor falla, el ciclo sigue y el panel muestra el estado
`skipped`/`failed`. La CSP permite las imágenes del propio panel y `data:`.

## Cartera real

La pestaña **Real (solo lectura)** de `/portfolio` permite alta, edición,
borrado e importación CSV (`symbol,quantity,avg_cost[,opened_at,notes]`). Muestra
valor, P&L estimado, concentración, stop sugerido del −8% y avisos de precio
faltante, *stale* o concentración alta. No hay botones de compra/venta/orden ni
llamadas a bróker: es un registro manual para contexto.

## Notas de implementación

- Autenticación: el JWT se guarda en `localStorage` bajo la clave `tradeo_token`
  y se envía como `Authorization: Bearer <token>`. No hay cookies httpOnly en
  v1: un XSS podría leer el token, y la CSP es la mitigación principal.
- Cerrar sesión: `components/logout-button.tsx` está al pie del sidebar
  (desktop) y del drawer móvil. Llama a `clearToken()` y hace
  `router.replace("/login")` sin tocar la API. El JWT es sin estado, así que no
  hay revocación en el servidor.
- Seguridad: `next.config.ts` añade `Content-Security-Policy` (con
  `unsafe-eval` solo en desarrollo; `'unsafe-inline'` sigue permitido para
  scripts y estilos en v1, sin nonces), `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer` y `X-Frame-Options: DENY`. `connect-src`
  permite el propio panel y la API local (`http://127.0.0.1:8000`). Si
  `NEXT_PUBLIC_API_URL` cambia a otro origen, actualiza `connect-src` en
  `next.config.ts`.
- `api()` añade `Authorization: Bearer <token>` y `Content-Type: application/json`. En 401 limpia el token y redirige a `/login` (salvo en llamadas de auth con `redirectOn401: false`).
- Los errores 422 de FastAPI se mapean a texto legible en español; fallos de red lanzan `ApiError(0, "No se pudo conectar con la API")`.
- En settings, los campos secretos solo se envían al backend si el usuario
  escribe un valor nuevo (vacío = conservar el actual).
- El dashboard muestra un banner **Panel degradado** cuando `/api/dashboard/summary`
  responde 503 porque la base de datos no está disponible.
- Los reportes con snapshots no exactos se muestran como **PROVISIONAL**, con
  el motivo y las fechas reales, y sin alpha inventado.
- Los enlaces de noticias solo se renderizan si son `http`/`https` seguros
  (`lib/urls.ts`); el resto se muestra como texto.
- Sidebar fija de 240 px (`w-60`) en desktop; ocultada en móvil con barra
  superior y drawer.
