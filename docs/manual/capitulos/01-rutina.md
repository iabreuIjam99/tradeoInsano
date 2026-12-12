# Rutina diaria (para imprimir)

**Todos los días de mercado, después de las 18:15 (hora de Santo Domingo).**

## 1. Abre el panel

- `http://127.0.0.1:3000` → entra con tu contraseña.
- Mira el **Dashboard**: API conectada, LLM configurado, última ejecución de hoy.
- Si la última ejecución no es de hoy, abre **Mesa** y revisa si el ciclo falló.

## 2. Revisa lo nuevo

- **Alertas**: lee lo que llegó. Una alerta es una idea, no una orden.
- **Tesis**: abre la tesis de la señal. Comprueba gate, confianza y backtest.
- **Reportes**: mira el retorno de la cartera paper y compáralo con SPY.

## 3. Decide (solo si hay señal)

| Comprobación | Sí | No |
|---|---|---|
| ¿Datos del día, sin `stale`? | Sigue | No operes |
| ¿Gate **Aprobada**? | Sigue | No operes |
| ¿Confianza ≥ 60 %? | Sigue | No operes |
| ¿Ya tienes esa posición? | No dupliques | Mantén o revisa |
| ¿Cabe en 25 % y en tus 5 posiciones? | Calcula tamaño | Elige otra |

## 4. Si compras

1. Calcula acciones con la fórmula del capítulo 10.
2. Deja la orden **límite** en la entrada o por debajo; no persigas el precio.
3. Coloca el stop el mismo día.
4. Anota en tu diario: símbolo, fecha, precio, tamaño, stop y por qué.

## 5. Si no hay nada

- No operes por aburrimiento. No hay señal, no hay operación.
- Revisa una vez por semana las posiciones abiertas y el diario.

> **Nunca.** No operes una tesis con gate **En revisión**. No promedies a la
> baja sin plan. No muevas el stop para evitar la pérdida. No uses dinero
> prestado.
