# 11. Tipos de orden

Cada bróker los llama un poco distinto, pero los conceptos son universales.

## Mercado

Se ejecuta al mejor precio disponible **ahora**. Garantiza la ejecución, no el
precio.

- Úsala cuando necesitas salir ya (stop roto, noticia grave).
- Evítala en acciones con poco volumen o al abrir el mercado: puedes pagar
  bastante más de lo que viste.

## Límite

Se ejecuta **solo** a tu precio o mejor. Garantiza el precio, no la ejecución.

- Úsala para entrar en la zona de la tesis: "compro a 684,90 o menos".
- Puede quedarse sin ejecutar si el precio nunca baja. Eso también es
  información.

## Stop-loss (stop de venta)

Se convierte en orden de mercado cuando el precio toca tu nivel. Es la forma
habitual de limitar la pérdida.

- Se coloca **al comprar**, no después.
- Si el precio abre con un hueco por debajo del stop, se ejecuta al precio de
  apertura, no en tu nivel.
- En algunos brókers caduca al final del día: revisa si es GTC (válida hasta
  cancelar).

## Stop-limit

Se convierte en orden **límite** cuando se toca el stop. Controla el precio,
pero puede no ejecutarse en una caída rápida.

- Útil en acciones líquidas y si aceptas el riesgo de quedarte dentro.
- Peligrosa en huecos: el precio salta tu límite y la orden queda viva.

## Válida por el día vs GTC

- **Día**: caduca al cierre de la sesión.
- **GTC** (Good Till Cancelled): sigue activa hasta que la canceles. Revisa
  periódicamente que siga teniendo sentido.

## Precio de apertura y subastas

Al abrir, el precio puede ser muy distinto del cierre anterior. Si tu orden
límite está fuera del rango de apertura, no se ejecuta. Si es a mercado, se
ejecuta al precio de apertura, que puede ser peor.

## Fracciones y mínimos

No todos los brókers permiten comprar fracciones. Si el tuyo no, redondea hacia
abajo y ajusta el tamaño: el stop manda.

## Comisiones, spread y slippage

- **Comisión**: lo que cobra el bróker por operar.
- **Spread**: diferencia entre compra y venta; se paga al entrar y al salir.
- **Slippage**: diferencia entre el precio que esperabas y el que obtuviste.

En una operación pequeña, las comisiones pueden comerse el beneficio. Súmalas
antes de decidir: si el objetivo de la tesis es +10 % y las comisiones son 1 %,
tu ganancia real es menor.

> **Regla práctica.** Entrada con límite, salida por stop-loss, nada a mercado
> en los primeros 15 minutos.
