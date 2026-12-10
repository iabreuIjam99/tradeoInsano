# TradeoInsano

Guía de inversión autónoma (research assistant) para acciones y ETFs. Analiza,
explica y avisa por Telegram y en el panel.

**TradeoInsano NO ejecuta órdenes.** No está conectado a ningún bróker ni envía
operaciones al mercado. En esta fase (Fase 0) el ciclo diario es un stub.

## Requisitos

- Python 3.14 o superior.
- Node.js 20 o superior (con `npm`).
- PowerShell 5.1 o superior para los scripts de arranque.

## Arranque

Abre dos terminales PowerShell en la raíz del repositorio.

Backend (crea `backend\.venv` e instala dependencias la primera vez):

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
- Panel web: http://localhost:3000

## Primer acceso

1. Abre http://localhost:3000. La app redirige a `/login`.
2. La primera vez el formulario pide **crear** la contraseña de acceso (mínimo
   8 caracteres). Se guarda para el usuario `owner`.
3. En adelante, la misma pantalla pide la contraseña para iniciar sesión.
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
- Se puede cambiar la ubicación con variables de entorno `TRADEO_DATA_DIR` y
  `TRADEO_KEYS_DIR`, o la base con `TRADEO_DATABASE_URL`.

## Scheduler

Con el backend arrancado, APScheduler programa el ciclo diario de lunes a
viernes a las 18:15 en `America/Santo_Domingo`. En Fase 0 solo escribe un
evento de auditoría `cycle.stub`; el botón **Ejecutar ciclo ahora** del panel
lanza ese mismo stub manualmente.

Para arrancar el backend sin el scheduler (por ejemplo en tests o desarrollo):

```powershell
$env:TRADEO_ENABLE_SCHEDULER = "0"
.\scripts\dev-backend.ps1
```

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
