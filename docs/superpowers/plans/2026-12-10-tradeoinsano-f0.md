# TradeoInsano — Plan de implementación Fase 0

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dejar funcionando la base de TradeoInsano: API FastAPI con SQLite, login de un solo usuario, configuración cifrada de LLM y Telegram, y panel Next.js con el tema oscuro, listo para la Fase 1 (datos).

**Architecture:** Monorepo con `backend/` (FastAPI + SQLAlchemy + SQLite) y `frontend/` (Next.js App Router + Tailwind). Autenticación JWT de un solo usuario. Secretos cifrados con Fernet en SQLite. Sin broker y sin ejecución de órdenes en ninguna fase.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2, Pydantic v2, PyJWT, argon2-cffi, cryptography, APScheduler, pytest, ruff. Next.js + TypeScript + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- Todo vive en `D:\PROYECT\TradeoInsano` (Windows, shell cmd; usar `workdir`).
- La aplicación escucha solo en `127.0.0.1`.
- **Nunca** se ejecutan órdenes ni se piden llaves de broker con permiso de trading.
- Secretos cifrados en reposo y siempre enmascarados en respuestas (`••••` + últimos 4).
- Zona horaria de la app: `America/Santo_Domingo`.
- Un solo usuario; el setup solo puede ejecutarse una vez.
- Python 3.14 (`py`); Node 24 (`npm`). Base de datos: SQLite en `data/tradeoinsano.db` (WAL).
- Código e identificadores en inglés; textos de UI en español.
- Pruebas backend con `pytest`; el frontend debe compilar con `npm run build`.
- Sin dependencias de servicios de pago en F0.

## Review Focus

- **Fuga de secretos:** GET de configuración nunca devuelve el valor completo; logs no imprimen llaves.
- **Doble setup:** una segunda llamada a `/api/auth/setup` responde 409 aunque haya carrera.
- **Rutas protegidas:** sin token, `/api/auth/me` y toda configuración responden 401.
- **Cifrado real:** en la fila de SQLite no aparece el texto plano del secreto.
- **CORS/origen:** solo `localhost:3000` y `127.0.0.1:3000` pueden llamar la API.

---

## File Structure

```
TradeoInsano/
  backend/
    requirements.txt
    pyproject.toml            # ruff config
    pytest.ini
    app/
      __init__.py
      main.py                 # app factory, CORS, routers, lifespan
      core/
        __init__.py
        config.py             # Settings (pydantic-settings)
        db.py                 # engine, SessionLocal, Base, get_db
        security.py           # argon2, JWT
        crypto.py             # Fernet (clave en keys/secret.key)
        paths.py              # data/, keys/ absolutos
      models/
        __init__.py
        user.py
        app_setting.py
        audit.py
      api/
        __init__.py
        deps.py               # get_current_user
        health.py
        auth.py
        settings.py
        dashboard.py
      services/
        __init__.py
        secrets_store.py      # get/set secretos cifrados
        audit.py              # append-only
        scheduler.py          # APScheduler + job stub
    tests/
      conftest.py
      test_health.py
      test_auth.py
      test_settings.py
      test_dashboard.py
  frontend/
    package.json
    app/
      layout.tsx
      globals.css
      page.tsx                # redirige a /login o /dashboard
      login/page.tsx
      (app)/
        layout.tsx            # shell con sidebar
        dashboard/page.tsx
        settings/page.tsx
    components/
      sidebar.tsx
      card.tsx
      field.tsx
      button.tsx
    lib/
      api.ts                  # fetch con Bearer, base URL
      auth.ts                 # token en localStorage
    .env.local.example
  data/                       # gitignored
  keys/                       # gitignored
  scripts/
    dev-backend.ps1
    dev-frontend.ps1
  .gitignore
  README.md
```

---

### Task 1: Backend base con health, SQLite y autenticación

**Files:**
- Create: `backend/requirements.txt`, `backend/pyproject.toml`, `backend/pytest.ini`
- Create: `backend/app/__init__.py`, `backend/app/main.py`
- Create: `backend/app/core/{__init__,config,db,security,paths}.py`
- Create: `backend/app/models/{__init__,user}.py`
- Create: `backend/app/api/{__init__,deps,health,auth}.py`
- Create: `backend/tests/{conftest,test_health,test_auth}.py`
- Create: `.gitignore`

**Interfaces:**
- Consumes: nada.
- Produces:
  - `Settings` en `app.core.config` con `data_dir: Path`, `keys_dir: Path`, `database_url: str`, `jwt_expire_minutes: int = 720`, `cors_origins: list[str]`, `app_tz: str = "America/Santo_Domingo"`.
  - `get_db()` generador de `Session`; `Base`.
  - `hash_password(str) -> str`, `verify_password(str, str) -> bool`, `create_token(subject: str) -> str`, `decode_token(str) -> str`.
  - `create_app() -> FastAPI` en `app.main`; variable `app`.
  - Endpoints: `GET /api/health` → `{"status":"ok"}`; `POST /api/auth/setup` → `{"access_token": str, "token_type": "bearer"}` (201, 409 si ya existe); `POST /api/auth/login` → token (401 si falla); `GET /api/auth/me` → `{"username": "owner"}`.

- [ ] **Step 1: Escribir el test que falla (health)**

```python
# backend/tests/test_health.py
def test_health_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `py -m pytest backend/tests/test_health.py -v`
Expected: FAIL (no existe `client` ni la app).

- [ ] **Step 3: Implementar el esqueleto**

Crear `requirements.txt` (fastapi, uvicorn[standard], sqlalchemy, pydantic-settings, pyjwt, argon2-cffi, cryptography, httpx, apscheduler, pytest, ruff), la app factory con CORS restringido a `http://localhost:3000` y `http://127.0.0.1:3000`, `create_all` en lifespan, y el router de health.

- [ ] **Step 4: Ejecutar el test y verificar que pasa**

Run: `py -m pytest backend/tests/test_health.py -v`
Expected: PASS.

- [ ] **Step 5: Escribir los tests de autenticación (fallan)**

```python
def test_setup_once(client):
    assert client.post("/api/auth/setup", json={"password": "secreto123"}).status_code == 201
    assert client.post("/api/auth/setup", json={"password": "otra"}).status_code == 409

def test_login_and_me(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    bad = client.post("/api/auth/login", json={"password": "mala"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"password": "secreto123"})
    token = ok.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["username"] == "owner"

def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401
```

- [ ] **Step 6: Ejecutar y verificar que fallan**

Run: `py -m pytest backend/tests/test_auth.py -v`
Expected: FAIL (endpoints sin implementar).

- [ ] **Step 7: Implementar autenticación**

Modelo `User(id, username="owner", password_hash, created_at)`. `argon2-cffi` `PasswordHasher`. JWT HS256 con clave en `keys/jwt.key` (generada si falta, permisos 0600) o `TRADEO_JWT_KEY`. `get_current_user` valida `Authorization: Bearer`. Setup crea el usuario solo si la tabla está vacía (usar `SELECT` + unicidad de `username` para responder 409).

- [ ] **Step 8: Ejecutar toda la suite y ruff**

Run: `py -m pytest backend/tests -v` y `py -m ruff check backend`
Expected: PASS y sin errores.

- [ ] **Step 9: Commit**

```bash
git add backend .gitignore
git commit -m "feat(backend): base FastAPI con health, SQLite y auth"
```

---

### Task 2: Configuración cifrada de LLM y Telegram, auditoría

**Files:**
- Create: `backend/app/models/{app_setting,audit}.py`
- Create: `backend/app/core/crypto.py`
- Create: `backend/app/services/{__init__,secrets_store,audit}.py`
- Create: `backend/app/api/settings.py`
- Create: `backend/tests/test_settings.py`
- Modify: `backend/app/main.py` (router de settings)

**Interfaces:**
- Consumes: `Settings`, `get_db`, `get_current_user`, `Base`.
- Produces:
  - `encrypt(str) -> str`, `decrypt(str) -> str` (Fernet, clave en `keys/secret.key` o `TRADEO_SECRET_KEY`).
  - `SecretsStore` con `get(key: str) -> str | None`, `set(key: str, value: str) -> None`, `delete(key: str) -> None`.
  - `record_audit(db, actor: str, action: str, detail: dict) -> None`.
  - `GET /api/settings/llm` → `{"provider","base_url","model","api_key_masked","configured"}`.
  - `PUT /api/settings/llm` body `{"provider","base_url","model","api_key"}` → mismo shape; guarda cifrado.
  - `GET /api/settings/telegram` → `{"chat_id","token_masked","configured"}`.
  - `PUT /api/settings/telegram` body `{"token","chat_id"}`.
  - `POST /api/settings/llm/test` → `{"ok": bool, "detail": str}` (llamada real a `{base_url}/models` con timeout 5 s; en tests se mockea).
  - `GET /api/audit?limit=50` → lista de eventos.

- [ ] **Step 1: Test de cifrado y enmascarado (falla)**

```python
def test_secret_encrypted_at_rest(client, db_session):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post("/api/auth/login", json={"password": "secreto123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    client.put("/api/settings/llm", headers=h, json={
        "provider": "ollama", "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b", "api_key": "sk-super-secreta-1234"})
    row = db_session.execute(text("select value_enc from app_settings where key='llm.api_key'")).scalar_one()
    assert "sk-super-secreta-1234" not in row
    body = client.get("/api/settings/llm", headers=h).json()
    assert body["api_key_masked"].endswith("1234")
    assert "sk-super-secreta" not in str(body)
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `py -m pytest backend/tests/test_settings.py -v`
Expected: FAIL.

- [ ] **Step 3: Implementar cifrado, store, endpoints y auditoría**

Fernet con clave en `keys/secret.key` (0600) generada si falta. `app_settings(key TEXT PRIMARY KEY, value_enc TEXT, updated_at)`. `audit_events(id, actor, action, detail_json, created_at)` append-only. Cada `PUT` registra auditoría. El mask es `"••••" + value[-4:]`.

- [ ] **Step 4: Tests de auth requerida y Telegram**

```python
def test_settings_require_auth(client):
    assert client.get("/api/settings/llm").status_code == 401
    assert client.get("/api/settings/telegram").status_code == 401

def test_telegram_masked(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    t = client.post("/api/auth/login", json={"password": "secreto123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {t}"}
    client.put("/api/settings/telegram", headers=h, json={"token": "123456:ABCdef", "chat_id": "42"})
    body = client.get("/api/settings/telegram", headers=h).json()
    assert body["chat_id"] == "42"
    assert "ABCdef" not in str(body)
```

- [ ] **Step 5: Ejecutar y verificar que pasan**

Run: `py -m pytest backend/tests -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend
git commit -m "feat(backend): settings cifrados de LLM/Telegram y auditoría"
```

---

### Task 3: Frontend Next.js con login, shell y configuración

**Files:**
- Create: `frontend/` (create-next-app manual: package.json, tsconfig, next.config, postcss, Tailwind)
- Create: `frontend/app/{layout.tsx,globals.css,page.tsx}`
- Create: `frontend/app/login/page.tsx`
- Create: `frontend/app/(app)/layout.tsx`
- Create: `frontend/app/(app)/dashboard/page.tsx`
- Create: `frontend/app/(app)/settings/page.tsx`
- Create: `frontend/components/{sidebar,card,field,button}.tsx`
- Create: `frontend/lib/{api,auth}.ts`
- Create: `frontend/.env.local.example`

**Interfaces:**
- Consumes: endpoints de Task 1 y 2.
- Produces:
  - `api<T>(path: string, init?: RequestInit): Promise<T>` con `Authorization: Bearer` desde localStorage y `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`).
  - `/login`: si no hay usuario configurado, muestra "crear contraseña" (setup); si ya hay, login. Guarda token y va a `/dashboard`.
  - `(app)/layout`: sidebar oscuro con Misión, Mesa, Portafolio, Tesis, Mercado, Alertas, Reportes, Configuración (solo Dashboard y Configuración activos en F0; el resto "próximamente").
  - `/settings`: formularios LLM (provider, base_url, model, api_key) y Telegram (token, chat_id), botón "Probar conexión", estados de carga/error.

- [ ] **Step 1: Scaffold y layout**

Crear la app Next.js (TypeScript, App Router, Tailwind), tema oscuro (`bg-neutral-950`, acento violeta tipo ARTEX), tipografía limpia y sidebar fijo. `GET /api/health` se muestra como indicador "API conectada" en el dashboard.

- [ ] **Step 2: Cliente API y auth**

`lib/api.ts` lanza `Error` con el `detail` del backend; `lib/auth.ts` con `getToken/setToken/clearToken` en `localStorage`.

- [ ] **Step 3: Login/setup**

Flujo: al montar, `POST /api/auth/login` falla 401 → mostrar modo setup si `POST /api/auth/setup` no da 409. Implementación concreta: intentar setup y, si 409, mostrar login. Validación mínima de contraseña (8 caracteres).

- [ ] **Step 4: Settings y dashboard**

Formularios controlados, mensajes de éxito/error, secretos mostrados como `••••` y campo vacío = no cambiar. Dashboard con tarjetas: estado API, LLM configurado, Telegram configurado, watchlist (0), última ejecución (—).

- [ ] **Step 5: Compilar**

Run: `npm run build` en `frontend/`
Expected: build exitoso sin errores de TypeScript.

- [ ] **Step 6: Commit**

```bash
git add frontend
git commit -m "feat(frontend): login, shell oscuro y configuración"
```

---

### Task 4: Scheduler stub, resumen de dashboard y scripts de arranque

**Files:**
- Create: `backend/app/services/scheduler.py`
- Create: `backend/app/api/dashboard.py`
- Create: `backend/tests/test_dashboard.py`
- Modify: `backend/app/main.py` (lifespan arranca/para el scheduler; router)
- Create: `scripts/dev-backend.ps1`, `scripts/dev-frontend.ps1`
- Modify: `README.md`

**Interfaces:**
- Consumes: `Settings`, `get_db`, `get_current_user`, `record_audit`.
- Produces:
  - `build_scheduler() -> BackgroundScheduler` con job `daily_cycle` a las 18:15 `America/Santo_Domingo` (lun–vie).
  - `run_daily_cycle(db) -> dict` stub que escribe auditoría `cycle.stub` y devuelve `{"ran_at": iso, "status": "stub"}`.
  - `GET /api/dashboard/summary` → `{"api":"ok","llm_configured":bool,"telegram_configured":bool,"watchlist_count":0,"last_cycle_at":str|null,"alerts_today":0,"next_run_at":str|null}`.
  - `POST /api/scheduler/run-now` (auth) → ejecuta el stub y devuelve su resultado.

- [ ] **Step 1: Test del resumen (falla)**

```python
def test_dashboard_summary(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    t = client.post("/api/auth/login", json={"password": "secreto123"}).json()["access_token"]
    r = client.get("/api/dashboard/summary", headers={"Authorization": f"Bearer {t}"})
    assert r.status_code == 200
    body = r.json()
    assert body["api"] == "ok"
    assert body["watchlist_count"] == 0
    assert body["llm_configured"] is False
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `py -m pytest backend/tests/test_dashboard.py -v`
Expected: FAIL.

- [ ] **Step 3: Implementar scheduler, endpoint y run-now**

Usar `BackgroundScheduler(timezone="America/Santo_Domingo")`; guardar `next_run_at` del job en el resumen. El scheduler se inicia en lifespan solo si `TRADEO_ENABLE_SCHEDULER=1` (default 1 en dev; en tests 0).

- [ ] **Step 4: Scripts y README**

`dev-backend.ps1`: crea/activa `backend/.venv`, instala requirements si falta y corre `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`. `dev-frontend.ps1`: `npm install` (si falta) y `npm run dev`. README con pasos exactos.

- [ ] **Step 5: Verificación completa**

Run: `py -m pytest backend/tests -v`, `py -m ruff check backend`, `npm run build` (frontend)
Expected: todo PASS, ruff limpio, build ok.

- [ ] **Step 6: Commit**

```bash
git add backend scripts README.md
git commit -m "feat: scheduler stub, resumen y scripts de desarrollo"
```

---

## Verificación de F0 (al terminar las 4 tareas)

- [ ] `py -m pytest backend/tests -v` → todo verde.
- [ ] `py -m ruff check backend` → limpio.
- [ ] `npm run build` en `frontend/` → exitoso.
- [ ] Arrancar backend y frontend; crear contraseña, entrar, guardar LLM + Telegram, recargar y ver los valores enmascarados.
- [ ] `sqlite3 data/tradeoinsano.db "select value_enc from app_settings where key='llm.api_key'"` no contiene el secreto en claro.
- [ ] Revisión final del rango completo por un revisor independiente.
