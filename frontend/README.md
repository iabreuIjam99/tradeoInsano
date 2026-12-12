# TradeoInsano — Frontend

Guía de inversión autónoma. Interfaz web con tema oscuro, acento violeta y sidebar fija tipo panel de operaciones de ARTEX. Copy en español.

## Stack

- Next.js 16 (App Router) + TypeScript strict
- Tailwind CSS v4
- ESLint (eslint-config-next)
- lucide-react (iconos)

## Estructura

```
frontend/
  app/
    layout.tsx            # Raíz (metadatos, fuentes)
    page.tsx              # Redirección /login o /dashboard
    login/page.tsx        # Setup (POST /api/auth/setup) y login (POST /api/auth/login)
    (app)/
      layout.tsx          # Shell protegido (sidebar + barra superior móvil)
      dashboard/page.tsx  # Health, settings LLM/Telegram, placeholders
      settings/page.tsx   # LLM y Telegram (PUT + test de conexión)
  components/
    button.tsx, card.tsx, field.tsx, sidebar.tsx, logout-button.tsx
  lib/
    auth.ts               # getToken/setToken/clearToken (clave: tradeo_token)
    api.ts                # api<T>(path, init) con Bearer, manejo 401/422/red
  .env.local.example      # NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

## Endpoints de la API (backend FastAPI en `http://127.0.0.1:8000`)

- `GET /api/health` → `{ status: "ok" }`
- `POST /api/auth/setup` `{ password }` → 201 token; 409 si ya existe
- `POST /api/auth/login` `{ password }` → 200 token; 401
- `GET /api/auth/me` (Bearer) → `{ username: "owner" }`
- `GET /api/settings/llm` (Bearer) → LLM settings
- `PUT /api/settings/llm` (Bearer) → actualiza LLM (claves vacías no se envían)
- `GET /api/settings/telegram` (Bearer) → Telegram settings
- `PUT /api/settings/telegram` (Bearer) → actualiza Telegram
- `POST /api/settings/llm/test` (Bearer) → `{ ok, detail }`

## Variables de entorno

Copiar `frontend/.env.local.example` a `frontend/.env.local` y ajustar `NEXT_PUBLIC_API_URL` si el backend no está en `http://127.0.0.1:8000`.

## Comandos

```bash
cd frontend
npm install          # o ya instalado
npm run dev          # servidor de desarrollo
npm run build        # build de producción (gate: debe pasar sin errores TS)
npm run lint         # ESLint (debe estar limpio)
```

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
- En settings, los campos secretos solo se envían al backend si el usuario escribe un valor nuevo (vacío = conservar el actual).
- Sidebar fija de 240 px (`w-60`) en desktop; ocultada en móvil con barra superior y drawer.
