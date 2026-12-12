# Instancia demo del manual

Los datos de las capturas se generan con `scripts/seed_manual_demo.py`. Escribe
en `%TEMP%\tradeo-manual-demo\{data,keys}` y **nunca** toca `data/` ni `keys/`
del repositorio.

## Qué copia de la instalación real

Solo lectura: `instruments`, `watchlist_items`, `bars` y `news_items`. Así los
gráficos y las noticias son los reales (Yahoo Finance) y las capturas no
mezclan datos inventados con precios falsos.

## Qué inventa

- Cuenta paper con $10.000 y cuatro posiciones.
- Tres posiciones reales de solo lectura, con avisos de concentración y stop.
- Cinco tesis (una aprobada con backtest, tres en revisión, una de evitar).
- Una señal de compra y cuatro notificaciones.
- 33 snapshots de equity y dos reportes (diario y semanal).
- Cinco corridas de ciclo en la auditoría.
- Proveedores LLM, Telegram y visión con claves de ejemplo enmascaradas.

## Uso

```powershell
backend\.venv\Scripts\python.exe scripts\seed_manual_demo.py
backend\.venv\Scripts\python.exe scripts\seed_manual_demo.py --verify
```

Usuario `owner`, contraseña `manual-demo-2026`. Para levantar la API contra la
demo, define antes:

```powershell
$env:TRADEO_DATA_DIR = "$env:TEMP\tradeo-manual-demo\data"
$env:TRADEO_KEYS_DIR = "$env:TEMP\tradeo-manual-demo\keys"
$env:TRADEO_DATABASE_URL = "sqlite:///$env:TEMP/tradeo-manual-demo/data/tradeoinsano.db"
```
