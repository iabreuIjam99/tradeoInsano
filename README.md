# TradeoInsano

Guía de inversión autónoma (research assistant) para acciones y ETFs. Analiza,
explica y avisa por Telegram y en el panel.

**TradeoInsano NO ejecuta órdenes.** No está conectado a ningún bróker ni envía
operaciones al mercado. En esta fase (Fase 0) el ciclo diario es un stub.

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
4. Configura LLM y Telegram en la sección **Configuración**.

El token de sesión se guarda en el `localStorage` del navegador
(`tradeo_token`). No hay registro público ni recuperación de contraseña.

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

## Scheduler

Con el backend arrancado, APScheduler programa el ciclo diario de lunes a
viernes a las 18:15 en `America/Santo_Domingo`. El ciclo sincroniza la
watchlist, analiza hasta tres símbolos y registra un evento `cycle.run` por
símbolo; si no hay LLM configurado registra `cycle.skipped` sin fallar. El
botón **Ejecutar ciclo ahora** del panel lanza el mismo ciclo manualmente.

Para arrancar el backend sin el scheduler (por ejemplo en tests o desarrollo):

```powershell
$env:TRADEO_ENABLE_SCHEDULER = "0"
.\scripts\dev-backend.ps1
```

## Dependencias

- `backend/requirements.txt`: rangos compatibles de runtime (fuente única).
- `backend/requirements.lock`: versiones exactas instaladas y probadas. Úsalo
  para reproducir el entorno (`pip install -r requirements.lock`).
- `backend/requirements-dev.txt`: runtime + `pytest` + `ruff`; es lo que instala
  `scripts/dev-backend.ps1`.

## Comprobaciones

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
backend\.venv\Scripts\python.exe -m ruff check backend
```

En `frontend/`:

```powershell
npm run build
npm run lint
```
