# Capturas del manual

Todas salen de la instancia demo aislada (`%TEMP%\tradeo-manual-demo`), sembrada
con `scripts/seed_manual_demo.py`. **Ninguna sale de `data/` ni de `keys/`
reales.** Los precios y noticias son reales (Yahoo Finance, cierre del
2026-12-11); el dinero, las posiciones, las tesis, las señales y los reportes
son de ejemplo.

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
| `backtest-detalle.png` | `/backtest` detalle | Métricas y comparación contra SPY |
| `backtest-detalle-2.png` | `/backtest` detalle | Folds walk-forward y curva de equity |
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
.\scripts\dev-backend.ps1        # con TRADEO_DATA_DIR apuntando a la demo
.\scripts\dev-frontend.ps1
```

La receta exacta de navegador (viewport 1440×900 a 2×, captura por página) está
descrita en el plan del manual.
