# Monty skills → TradeoInsano (subconjunto curado)

Fuente: [`tradermonty/claude-trading-skills`](https://github.com/tradermonty/claude-trading-skills)
(MIT, commit `232755f8bfd81c342522623d1bd2bb48a295811c`).
Vendorizado en `vendor/monty-skills`; instalado en `skills/monty/<name>/` e indexado
en `skills/index.json` con `source: "monty"`.

## Por qué solo 5

El repo completo tiene 146 skills, 18,7 MB y dependencias de FMP/finviz/opciones/
futuros. Para la guía v1 solo aportamos las skills **offline** que endurecen el
proceso y el riesgo. Los screeners quedan para F6, cuando haya proveedor de datos.

## Skills y uso

| Skill | Fase | Qué se toma | Qué se ignora |
|---|---|---|---|
| `position-sizer` | F4 | fixed-fractional, ATR, Kelly, topes por posición/sector; tests de referencia | shares/fractional propios del broker |
| `pre-trade-discipline-gate` | F4 | checklist de plan, stop, tamaño, cooldown, circuito; salida JSON | entrada manual de órdenes/broker |
| `drawdown-circuit-breaker` | F4 | umbral de drawdown, pausa y reanudación | calendario de mercado propio |
| `backtest-expert` | F2 | “break the least”, fricción, sensibilidad, mínimo 5–10 años | script de métricas se porta a nuestro motor |
| `data-quality-checker` | F1/F2 | esquema, nulos, duplicados, gaps, notación | checks de proveedores concretos |

## Cómo se integra en código

- **No** ejecutamos los scripts en runtime: son especificación y checklist.
- La lógica de sizing y circuit breaker se porta a `backend/app/risk/` con tests
  propios en F4; la atribución queda en `NOTICE` y en este documento.
- El gate de disciplina se adapta a **gate de recomendación**: antes de emitir una
  señal, exige tesis, stop, tamaño, riesgo en dólares y que no haya cooldown.
- `backtest-expert` complementa a `ml4t-run-backtest`: ml4t define el motor y la
  validación; Monty aporta la mentalidad de robustez y sensibilidad.

## Licencia

MIT. `vendor/monty-skills/LICENSE` y `vendor/monty-skills/NOTICE` conservan la
atribución. Al portar lógica, mantener el aviso de copyright en el módulo.
