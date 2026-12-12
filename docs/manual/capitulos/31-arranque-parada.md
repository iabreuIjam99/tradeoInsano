# 15. Arranque y parada

## Arrancar

Dos terminales, en este orden:

1. `.\scripts\dev-backend.ps1` — API en `http://127.0.0.1:8000`.
2. `.\scripts\dev-frontend.ps1` — panel en `http://127.0.0.1:3000`.

El primero tarda más la primera vez porque crea `backend\.venv` e instala
dependencias. El segundo instala `node_modules` si falta.

## Parar

- **Panel**: cierra la terminal del frontend o pulsa `Ctrl+C`.
- **Backend**: `Ctrl+C` en su terminal.

El backend escribe en SQLite con WAL; `Ctrl+C` es seguro. No cierres la terminal
con la ventana a la fuerza mientras un ciclo está corriendo: espera a que
termine.

## El scheduler

Con el backend arrancado, el ciclo corre de lunes a viernes a las 18:15. Para
arrancar sin scheduler (por ejemplo, para probar):

```powershell
$env:TRADEO_ENABLE_SCHEDULER = "0"
.\scripts\dev-backend.ps1
```

Para volver a activarlo, cierra esa terminal y arranca sin la variable.

## Un solo backend

El diseño es **un proceso y un usuario**. Los locks de archivo protegen el ciclo,
el reset de cartera y los reportes entre la API y el CLI, pero no habilitan dos
backends concurrentes sobre la misma base.

- Si el ciclo está ocupado, `POST /api/scheduler/run-now` responde **409**.
- Si la cartera está ocupada, el reset responde **409**.
- Si los reportes están ocupados, la generación responde **409**.

## Comprobar la salud

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Debe responder `{"status":"ok"}`. Desde el panel, **Dashboard → API: Conectada**
es la misma comprobación.

## Dónde está todo

| Ruta | Contenido |
|---|---|
| `data/tradeoinsano.db` | Base SQLite (cartera, tesis, señales, reportes) |
| `data/locks/` | Locks de coordinación entre procesos |
| `keys/secret.key` | Clave que cifra los secretos |
| `keys/jwt.key` | Clave que firma las sesiones |
| `logs/` | Logs de las tareas programadas |
| `backend\.venv` | Entorno de Python |
| `frontend\node_modules` | Dependencias del panel |
