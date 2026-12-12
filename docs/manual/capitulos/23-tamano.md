# 10. Cuántas acciones comprar

Esta es la cuenta más importante del manual. La app la hace igual, pero
necesitas saber hacerla para entender la señal y para operar en tu bróker.

## La fórmula

```
riesgo_en_dólares = capital × riesgo_por_operación
riesgo_por_accion = entrada − stop
acciones_por_riesgo = riesgo_en_dólares / riesgo_por_accion
acciones_por_tope   = (capital × 25 %) / entrada
acciones            = mínimo(acciones_por_riesgo, acciones_por_tope)
```

Redondea **hacia abajo**: nunca compras 12,7 acciones si tu bróker no acepta
fracciones.

## Ejemplo completo

Capital: **10.000 USD**. Riesgo por operación: **1 %** = 100 USD.
Entrada: **100 USD**. Stop: **92 USD** (−8 %).

- Riesgo por acción: `100 − 92 = 8 USD`.
- Por riesgo: `100 / 8 = 12,5 → 12 acciones`.
- Por tope del 25 %: `2.500 / 100 = 25 acciones`.
- Decisión: **12 acciones**, porque el riesgo manda sobre el tope.

Si compras 12 acciones a 100 USD, inviertes 1.200 USD (12 % del capital) y, si
salta el stop en 92, pierdes 96 USD (0,96 % del capital). El stop y el tamaño
trabajan juntos.

## Qué pasa si el stop es más ajustado

Entrada 100, stop 96 (−4 %):

- Riesgo por acción: 4 USD.
- Por riesgo: `100 / 4 = 25 acciones`.
- Por tope: 25 acciones.
- Decisión: **25 acciones** (2.500 USD, justo el 25 %).

El mismo riesgo permite más acciones porque el stop está más cerca. Pero un stop
más ajustado se toca con más facilidad: no es gratis.

## Qué pasa si la señal trae cantidad

La señal de la app ya viene con `size_qty` calculado con las reglas de tu Misión.
Puedes usarla directamente. Si cambias el capital o el stop, recalcula.

## Cuando el resultado es cero

- `acciones = 0` cuando el precio ya subió tanto que el stop está por encima de
  la entrada, o cuando no hay capital.
- Si el precio está por debajo del stop de la tesis, la idea ya se rompió: no se
  compra.

## Con fractional shares

Si tu bróker permite fracciones, puedes usar el número con decimales (12,5). La
app redondea a cuatro decimales en su cartera simulada. En la real, respeta el
mínimo y las fracciones que permita tu corredor.

> **Nunca empieces por la cantidad.** "Voy a comprar 10 acciones" es la forma
> equivocada. Primero el riesgo, después la cantidad.
