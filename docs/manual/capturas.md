# Capturas del manual

Todas salen de la instancia demo aislada (`%TEMP%\tradeo-manual-demo`), sembrada
con `scripts/seed_manual_demo.py`. **Ninguna sale de `data/` ni de `keys/`
reales**, y la watchlist es el universo por defecto de la app, no la del usuario.
Los precios y noticias son reales (Yahoo Finance, cierre del 2026-12-11); el
dinero, las posiciones, las tesis, las señales y los reportes son de ejemplo.

| Archivo | Pantalla | Qué muestra |
|---|---|---|
| `login.png` | `/login` | Acceso con contraseña, sin usuario por defecto |
| `dashboard.png` | `/dashboard` | Estado de API, LLM, Telegram, watchlist y ciclo |
| `mision.png` | `/mision` | Perfil, límites derivados, universo y sizing |
| `mesa.png` | `/mesa` | Agentes, corridas, cobertura y ajustes |
| `portfolio-paper.png` | `/portfolio` · Paper | Cartera simulada con 4 posiciones |
| `portfolio-real.png` | `/portfolio` · Real | Registro real de solo lectura con avisos |
| `tesis-grafo.png` | `/tesis` | Grafo misión → tesis → evidencia → señal → posición → resultado |
| `tesis-detalle.png` | `/tesis` detalle | Gate, backtest, evidencia, señal, posición y resultado |
| `tesis-detalle-2.png` | `/tesis` detalle | Evidencia, señal y posición paper |
| `mercado.png` | `/market` | Watchlist con precio, RSI y tendencia |
| `mercado-detalle.png` | `/market/META` | Velas, indicadores, noticias y frescura |
| `mercado-grafo.png` | `/market/graph` | Grafo instrumento → sector → correlaciones |
| `backtest.png` | `/backtest` | Formulario e historial de ejecuciones |
| `backtest-detalle.png` | `/backtest` detalle | Métricas, folds, benchmark y curva |
| `alertas.png` | `/alerts` | Bandeja y preferencias de alertas |
| `reportes.png` | `/reports` | Generador, historial y exportación CSV |
| `reporte-detalle.png` | `/reports` detalle | Reporte semanal con SPY y alpha |
| `analisis.png` | `/analysis` | Análisis manual y tesis |
| `configuracion-llm.png` | `/settings` | Proveedor LLM, modelo y clave enmascarada |
| `configuracion-telegram.png` | `/settings` | Token del bot y chat ID |
| `configuracion-vision.png` | `/settings` | Visión de gráficos (opcional) |
| `movil-dashboard.png` | `/dashboard` móvil | Panel en 390 px de ancho |

## Regenerar

```powershell
backend\.venv\Scripts\python.exe scripts\seed_manual_demo.py
```

Arranca la API con `TRADEO_DATA_DIR`, `TRADEO_KEYS_DIR` y `TRADEO_DATABASE_URL`
apuntando a la demo (ver `docs/manual/demo/README.md`) y el panel en
`http://127.0.0.1:3000`.

La receta de navegador (viewport 1440×900 a 2×, captura por página) está
descrita en el plan del manual.
