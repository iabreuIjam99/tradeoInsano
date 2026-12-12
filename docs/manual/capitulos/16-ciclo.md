# 6. El ciclo diario

El ciclo es el corazón de la app: investiga una vez al día y deja todo escrito
para que puedas revisarlo con calma.

## Cuándo corre

- **Lunes a viernes a las 18:15** hora de `America/Santo_Domingo`, después del
  cierre de Estados Unidos.
- Si el backend está apagado a esa hora, **no hay ciclo**. La app corre en tu PC;
  no hay servidor en la nube.
- Puedes lanzarlo a mano desde **Dashboard → Ejecutar ciclo ahora**.

## Qué hace, paso a paso

![Las diez etapas del ciclo diario.](assets/diagramas/ciclo-diario.svg){width=100%}

1. **Sincroniza** la watchlist (hasta 50 símbolos): barras diarias y noticias.
2. **Valida frescura**: si el último cierre es viejo, el símbolo no se
   recomienda y se avisa.
3. **Elige símbolos**: hasta `analysis.symbols_per_cycle` (5 por defecto),
   priorizando los que no tienen tesis y luego los menos recientes.
4. **Aplica la Misión**: si hay universo, solo analiza esos símbolos.
5. **Analiza** con los agentes técnico y de noticias; si hay visión, añade una
   imagen del gráfico al análisis.
6. **Sintetiza** una tesis con acción, confianza, entrada, stop, objetivo y
   horizonte.
7. **Pasa el gate**: evidencia mínima, datos frescos y backtest registrado. Si
   falla algo duro, queda `Rechazada`; si solo falta algo blando, `En revisión`.
   El motivo exacto se guarda con la tesis.
8. **Crea la señal** solo si la tesis es de compra, está aprobada y supera el
   60 % de confianza.
9. **Actualiza la cartera paper** y marca stops y objetivos alcanzados.
10. **Guarda el snapshot de equity** y genera el **reporte diario** (y el
    semanal los viernes).

## Qué ves después

- **Mesa → Corridas recientes**: una fila por ciclo con duración, símbolos,
  tokens, costo y errores.
- **Tesis**: las nuevas tesis del día.
- **Alertas**: solo si hubo una señal nueva o un reporte.
- **Reportes**: el reporte del día.

## Estados que pueden aparecer

| Estado | Qué significa | Qué hacer |
|---|---|---|
| `completed` | Terminó bien | Nada |
| `skipped` | El ciclo no analizó: sin LLM, análisis desactivado o límite de tokens | Mira el motivo en Mesa |
| `failed` | Un error cortó el ciclo | Revisa el detalle y los logs |
| `409` al ejecutar | Ya hay un ciclo en curso | Espera a que termine |

> **Un ciclo a la vez.** Si pulsas "Ejecutar ciclo ahora" mientras corre el
> automático, la app responde 409 y no duplica el trabajo. Es correcto.

## Tokens y costo

Cada corrida registra prompt, completion y total de tokens. El costo se estima
solo si configuras las tarifas en **Mesa → Ajustes de análisis**; si no, muestra
0 y no inventa.

Para controlar el gasto:

- `Límite diario de tokens`: frena el ciclo cuando se alcanza.
- `Días de caché`: evita repetir el análisis del mismo contexto.
- `Símbolos por ciclo`: baja el número si quieres menos llamadas.

## Si el ciclo no corrió

1. Mira la hora del sistema y la zona horaria.
2. Comprueba que el backend sigue vivo (Dashboard → API).
3. Revisa **Mesa** por un `skipped` o `failed`.
4. Lanza un ciclo manual para confirmar que la configuración funciona.
