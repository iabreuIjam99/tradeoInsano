# TradeoInsano — Documento de diseño

- **Fecha:** 2026-12-10
- **Modo:** guía/asesor autónomo (no ejecuta órdenes)
- **Repo:** `D:\PROYECT\TradeoInsano`
- **Experiencia de referencia:** ARTEX — se copia la experiencia, no el código

---

## 1. Intención y por qué

TradeoInsano es una guía de inversión autónoma con la experiencia de ARTEX: agentes que
investigan solos, forman tesis con evidencia y avisan al usuario qué comprar, mantener o vender,
por Telegram y en el panel. **No ejecuta órdenes y no toca el dinero del usuario.** El usuario
decide y opera en su broker si quiere.

La metáfora de ARTEX se conserva: **ninguna recomendación sin evidencia y sin backtest.** En
ARTEX un hallazgo necesita prueba; aquí una señal necesita datos, gráfico, tesis y backtest
aprobado por el motor de riesgo.

## 2. Usuario y caso de uso

- Inversionista principiante en República Dominicana, sin conocimientos financieros.
- Crea una *misión* (capital de referencia, universo, tolerancia), opcionalmente registra sus
  posiciones reales a mano, y recibe alertas con el porqué.
- Éxito: tras unas semanas, el panel muestra cada recomendación con su evidencia, su gráfico y su
  resultado hipotético, comparado contra el S&P 500.

## 3. Objetivos

- **G1.** Ciclo diario autónomo que investiga el mercado y genera recomendaciones accionables.
- **G2.** Cada señal con evidencia: datos, gráfico, tesis y backtest medible.
- **G3.** Alertas útiles y no invasivas: Telegram + panel, con anti-spam y prioridades.
- **G4.** Cartera guiada virtual que mide el acierto de sus propias recomendaciones.
- **G5.** Opinar sobre la cartera real del usuario (posiciones ingresadas a mano).
- **G6.** Panel con la experiencia ARTEX: misión, mesa de agentes, tesis (grafo), sesiones, reportes.
- **G7.** Multi-proveedor LLM, con Ollama local por defecto.

## 4. No-objetivos (v1)

- **No ejecuta órdenes**, no pide llaves con permiso de trading, no custodia fondos, no retira.
- Sin intradía ni alta frecuencia: un ciclo diario tras el cierre de EE.UU.
- Sin opciones, futuros, forex, apalancamiento ni short.
- Sin gestión de dinero de terceros ni asesoría financiera regulada.
- Sin mercado local (BVRD) ni multi-usuario; panel web responsive de un solo usuario.
- Sin promesas de rentabilidad.

## 5. Anti-objetivos (fracaso aunque "funcione")

- Recomendar sin backtest o sin evidencia.
- Alertas repetitivas o ruidosas que el usuario termine ignorando.
- Que una señal no se pueda explicar mirando el panel.
- Que la interfaz muestre un resultado hipotético como si fuera dinero real.
- Que los secretos (token de Telegram, API key del LLM) se filtren en logs o respuestas.

## 6. Restricciones

- **Datos v1:** `yfinance` (barras diarias y noticias, sin llaves). Adaptador preparado para
  Alpaca Market Data como fuente opcional/validada después.
- **Datos:** feed gratuito con posible retraso. Se documenta; no se opera con datos, solo se
  recomienda, así que el retraso es tolerable con validación de frescura.
- **LLM:** Ollama local por defecto (OpenAI-compatible en `127.0.0.1:11434/v1`); nube opcional.
- **Costos:** el ciclo debe ser barato: pocas llamadas, caché, modelo local.
- **Plataforma:** Windows 11, Python 3.14 (`py`), Node 24. El planificador corre en la PC del
  usuario; si está apagada, no hay ciclo ni alertas (VPS opcional después).
- **Zona horaria:** `America/Santo_Domingo`; ciclo anclado al cierre de EE.UU.
- Un solo usuario, secretos cifrados en reposo, escucha en `127.0.0.1`.

## 7. Enfoques considerados

| Enfoque | Decisión |
|---|---|
| **A. Guía de acciones/ETFs con alertas y cartera virtual** | **Elegido.** Es lo que el usuario pidió; cero riesgo de ejecución; se puede medir el acierto. |
| B. Operador autónomo con broker real | Descartado por decisión del usuario y por riesgo. |
| C. Laboratorio de backtest sin alertas | Se incorpora como compuerta dentro de A. |

## 8. Arquitectura

```
Frontend Next.js (tema oscuro tipo ARTEX)
  Misión · Mesa · Portafolio · Tesis (grafo) · Mercado · Alertas · Reportes · Config
        │ REST
API FastAPI ── Scheduler (APScheduler, ciclo diario)
  ├── Orchestrator (planner LLM + workers LLM)
  ├── MarketDataService (yfinance, caché SQLite, validación de frescura)
  ├── ChartService (indicadores + PNG del gráfico + snapshot)
  ├── BacktestEngine (pandas, métricas, walk-forward)
  ├── SignalEngine (tesis → recomendación con entrada/objetivo/stop/confianza)
  ├── RiskAdvisor (sizing y advertencias; determinista)
  ├── AlertService (Telegram + in-app, anti-spam)
  └── Audit/Evidence store (append-only)
SQLite (WAL) + data/ (caché de barras y gráficos)
```

### 8.1 Ciclo diario

1. Scheduler dispara el ciclo (18:15 AST, tras el cierre de EE.UU.).
2. Snapshot de barras, noticias y fundamentales; validación de frescura.
3. Planner lee estado (watchlist, tesis abiertas, cartera virtual/real) y crea intenciones.
4. Workers (técnico, fundamental, noticias) producen observaciones con evidencia.
5. Sintetizador crea/actualiza tesis con confianza y plan (entrada, objetivo, stop).
6. RiskAdvisor valida contra reglas y exige backtest registrado; recorta o rechaza.
7. SignalEngine genera la recomendación; AlertService la envía (Telegram + in-app).
8. Se actualiza la cartera guiada virtual y el diario de recomendaciones.
9. Reporte diario y snapshot de equity hipotético.

### 8.2 Dos grafos

- **Grafo de mercado (global):** instrumento → sector → correlaciones.
- **Grafo de tesis (por misión):** misión → tesis → evidencia → recomendación → resultado, con
  aristas `spawns`, `derived_from`, `yields`, `proves` (misma nomenclatura que ARTEX).
- **Anclas:** tesis ↔ instrumento; evidencia ↔ fuente.

### 8.3 Agentes y herramientas

- **Planner** (mesa de estrategia), **analista técnico**, **analista fundamental**, **analista de
  noticias**.
- **RiskAdvisor y SignalEngine deterministas:** el LLM propone; el código valida y calcula.
- Herramientas: `get_bars`, `get_indicators`, `get_levels`, `detect_patterns`, `get_chart`,
  `get_news`, `get_fundamentals`, `run_backtest`, `get_portfolio`, `propose_thesis`.
- **Gráficos:** el agente recibe números (velas, indicadores, niveles) y opcionalmente el PNG del
  gráfico si el modelo tiene visión; si no, una ficha estructurada del gráfico.

### 8.4 Reglas de la guía (deterministas)

| Regla | Valor por defecto |
|---|---|
| Capital de referencia | $100 (configurable; solo para sizing) |
| Máximo sugerido por posición | 25% |
| Máximo de posiciones sugeridas | 5 |
| Stop sugerido | −8% (o ATR) |
| Solo long, sin apalancamiento | obligatorio |
| Máximo de recomendaciones nuevas por día | 3 |
| Backtest mínimo para recomendar | estrategia registrada y aprobada |
| Confianza mínima para alertar | 60% |
| Anti-spam | no repetir la misma señal en 3 días salvo cambio material |
| Datos stale | no recomendar y alertar |

## 9. Stack

- **Backend:** Python 3.14, FastAPI, SQLAlchemy 2, Pydantic v2, pandas, numpy, yfinance,
  matplotlib/mplfinance, APScheduler, PyJWT, argon2-cffi, cryptography (Fernet), httpx,
  pytest, ruff.
- **Frontend:** Next.js (App Router) + TypeScript + Tailwind + Recharts + grafo ligero.
- **DB:** SQLite WAL en v1.
- **LLM:** OpenAI-compatible; Ollama local por defecto.

## 10. Seguridad

- Secretos (API keys del LLM, token de Telegram) cifrados con Fernet; clave en `keys/secret.key`
  (0600) o `TRADEO_SECRET_KEY`. Siempre enmascarados en la API.
- Login de un solo usuario con JWT y hash argon2; rate limit de login.
- Sin permisos de trading en ninguna llave. La herramienta no puede operar.
- Auditoría append-only de recomendaciones, alertas y cambios de configuración.
- Escucha solo en `127.0.0.1`; HTTPS detrás de proxy si se expone.

## 11. Fases y aceptación

| Fase | Entrega | Aceptación |
|---|---|---|
| **F0** | Repo, API, SQLite, login, config LLM/Telegram cifrada, panel base | login ok; secretos cifrados/enmascarados; `/health` ok; build del panel |
| **F1** | Datos, watchlist, indicadores, gráficos, grafo de mercado | 20 tickers con 2 años de barras; gráfico PNG con snapshot; frescura validada |
| **F2** | Backtest y estrategias con métricas vs SPY | reproducible con hash de datos; resultados persistidos |
| **F3** | Agentes y tesis con evidencia (dry-run) | toda tesis con ≥2 evidencias + backtest; ciclo completo sin alertas |
| **F4** | Señales, cartera virtual y real, alertas Telegram + in-app | señal con entrada/objetivo/stop/confianza; anti-spam; alerta llega a Telegram |
| **F5** | Reportes, diario de aciertos, tarea programada Windows | reporte diario/semanal; CSV; ejecución automática |
| **F6** | Visión de gráficos y lectura opcional de cartera (solo lectura) | modelo con visión usado en top candidatos; cartera importada sin permisos de trading |

## 12. Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Recomendaciones malas | backtest + walk-forward + benchmark + medición pública del acierto |
| Sobreajuste | out-of-sample, costos/slippage, no prometer rentabilidad |
| Datos viejos/erróneos | frescura y validación de rangos; no recomendar si stale |
| Spam de alertas | prioridad, cooldown, máximo diario, agrupación |
| Costo LLM | Ollama local, caché, modelo pequeño, top-N candidatos |
| Fuga de secretos | cifrado, enmascarado, redacción de logs |
| Expectativa irreal | aviso claro: herramienta personal, no asesoría financiera |

## 13. Lo que queda al constructor

- Nombres exactos de tablas, endpoints y firmas: los fija el plan de cada fase.
- Diseño visual fino: tema oscuro y densidad tipo ARTEX.
- Estrategias iniciales concretas: se definen en F2.
- Proveedor de fundamentales y noticias definitivo: se ajusta en F1/F3.
- VPS y multi-usuario: fuera de v1.
