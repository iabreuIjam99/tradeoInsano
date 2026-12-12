# 9. Del panel a la orden: siete pasos

Cada vez que decidas operar, repite la misma secuencia. Siempre. La disciplina
importa más que la idea.

## Paso 1 — Verifica los datos

En **Mercado**, abre el símbolo. Mira la fecha del último dato y el hash.

- ¿El cierre es del último día de mercado?
- ¿La tesis dice `stale: false` o no muestra aviso de datos viejos?

Si el dato es viejo, **no operes**. Un precio de hace una semana puede cambiar
por completo la conclusión.

## Paso 2 — Verifica el gate

En **Tesis → detalle**:

- **Gate: Aprobada**.
- **Confianza ≥ 60 %**.
- Sin motivos de bloqueo.

Si dice `En revisión`, no hay operación. Aunque la tesis te guste.

## Paso 3 — Verifica el backtest

- ¿Hay muestra completa y fuera de muestra?
- ¿La estrategia hizo más de unas pocas operaciones?
- ¿El retorno fuera de muestra es razonable o frágil?

No necesitas que el backtest sea espectacular. Necesitas que exista y que no
esté escondiendo un desastre.

## Paso 4 — Calcula el tamaño

Con la fórmula del capítulo 10. Siempre antes de abrir la aplicación del bróker.

- Riesgo máximo: el de tu tolerancia (0,5–2 % del capital).
- Tope por posición: el de tu Misión (20–35 %).
- Si el cálculo da cero o negativo, no hay operación.

## Paso 5 — Elige la orden y el momento

- **Compra límite** en la entrada de la tesis o por debajo. Si el precio ya
  subió más de un 2 % por encima, no persigas: espera.
- Evita los primeros 15 minutos de mercado: el spread es más ancho y el precio
  se mueve sin dirección.
- No uses órdenes a mercado en acciones poco líquidas.

## Paso 6 — Coloca el stop el mismo día

El stop no es opcional ni "para después". Si el bróker permite stop-loss, déjalo
puesto. Si no, anota el nivel y revísalo cada día.

## Paso 7 — Registra y revisa

Anota la operación en tu diario y, si quieres que la app opine, añádela en
**Portafolio → Real** con cantidad y coste medio. Una vez por semana, revisa:

- posiciones que tocaron stop,
- posiciones que llegaron al objetivo,
- tesis que cambiaron de dirección,
- operaciones que hiciste por impulso.

**Checklist corta.** Datos frescos, gate aprobado, backtest presente, tamaño
calculado, límite puesto, stop colocado, diario escrito. Si falta una, no se
opera.
