# Mapa de skills ML4T → TradeoInsano

Fuente: [`ml4t/skills`](https://github.com/ml4t/skills) (Apache-2.0), vendorizado en
`vendor/ml4t-skills` commit `d15f42f23df7a372f241aafe3ad54fda61ada0de`.
Las skills aplanadas viven en `skills/ml4t/<name>/SKILL.md`; el índice con
`name/description/when_to_use/dependencies/category` está en `skills/index.json`.

**Uso:** son guía de método para quien implementa (dev-time). No se ejecutan en runtime
en esta fase. Cada tarea de F2+ debe leer su skill y demostrar la regla con un test.

## Cómo se traduce cada grupo a código

| Skill | Regla que se vuelve código/test | Fase |
|---|---|---|
| `ml4t-run-backtest` | Decidir en barra *t*, llenar en *t+1*; cash/shares explícitos; nunca usar el precio de decisión para el fill. Test: serie sintética donde el fill usa el open siguiente. | F2 |
| `ml4t-cost-model` | Comisión + spread + slippage por operación; bps configurables. Test: una ida y vuelta descuenta el costo esperado. | F2 |
| `ml4t-transaction-costs` | Costos proporcionales al notional y sensibilidad al parámetro. Test: duplicar bps duplica el costo. | F2 |
| `ml4t-walk-forward-cv` | Ventanas expanding/rolling secuenciales, sin shuffle. Test: `train_idx.max() < test_idx.min()`. | F2 |
| `ml4t-purging-embargo` | Gap de purga y embargo entre train/test igual al horizonte de etiqueta. Test: ningún índice de test cae dentro del gap. | F2 |
| `ml4t-deflated-sharpe` | Sharpe ajustado por número de pruebas; registrar intentos. Test: mismo Sharpe con más pruebas → menor deflated. | F2 |
| `ml4t-backtest-overfitting` | Reportar in-sample vs out-of-sample; rechazar estrategia si el OOS colapsa. Test: estrategia aleatoria no pasa el gate. | F2 |
| `ml4t-lookahead-bias` | Toda feature usa datos ≤ t; test de perturbación del futuro no cambia la señal pasada. | F2/F3 |
| `ml4t-survivorship-bias` | Universo point-in-time; documentar sesgo si no hay delistings. Test: universo no depende del precio futuro. | F2 |
| `ml4t-point-in-time` | Joins por fecha de disponibilidad, no por fecha de reporte. Test: dato publicado después de *t* no aparece en *t*. | F3 |
| `ml4t-data-leakage` | Separar features/labels por tiempo y símbolo; test de fuga con etiqueta futura. | F3 |
| `ml4t-feature-validation` | Features estacionarias/estables; rechazar NaN/inf; test de rango. | F3 |
| `ml4t-agent-tool-contracts` | Herramientas con esquema, límites y errores tipados; el LLM no calcula niveles. | F3 |
| `ml4t-multi-agent-forecasting` | Roles separados (técnico/fundamental/noticias) y síntesis con evidencia; no duplicar la misma llamada. | F3 |
| `ml4t-position-sizing` | Vol targeting + tope por posición; half-Kelly como techo. Test: activo volátil recibe menos peso. | F4 |
| `ml4t-risk-metrics` | Sharpe, max drawdown, VaR/vol, exposición; mismas métricas en panel y reporte. | F4 |
| `ml4t-stress-test` | Shocks de precio/vol y peor caso; test con shock −20%. | F4 |
| `ml4t-kill-switch` | Pérdida diaria máxima y bloqueo de nuevas señales; test de umbral. | F4 |
| `ml4t-monitoring-alerting` | Frescura, errores de sync y alertas con anti-spam; test de stale. | F4 |
| `ml4t-fetch-data` | Validar esquema, rangos y gaps al ingerir; reintentos con backoff. | F1 (hecho parcial) |
| `ml4t-validate-data` | Filas duplicadas, nulos, precios ≤ 0 y fechas fuera de orden. | F1/F2 |

## F2 — qué leer antes de escribir

1. `ml4t-run-backtest` y `ml4t-cost-model`: motor event-driven y costos.
2. `ml4t-walk-forward-cv` y `ml4t-purging-embargo`: validación temporal.
3. `ml4t-deflated-sharpe` y `ml4t-backtest-overfitting`: no autoengañarse.
4. `ml4t-lookahead-bias` y `ml4t-survivorship-bias`: sesgos del universo.

Criterio de aceptación adicional de F2: cada estrategia declara su skill de referencia,
su supuesto de fill, sus costos y su ventana de validación; el reporte muestra IS/OOS.

## Licencia y actualización

- `NOTICE` raíz + `vendor/ml4t-skills/LICENSE` (Apache-2.0).
- Para actualizar: reemplazar `vendor/ml4t-skills`, actualizar `COMMIT` y `NOTICE`, y
  correr `python scripts/install_ml4t_skills.py`; los tests de manifiesto avisan si falta
  una skill requerida.
