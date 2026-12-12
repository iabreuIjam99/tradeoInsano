# 7. Leer una tesis y una señal

Esta es la pantalla que decide si operas o no. Vale la pena leerla completa la
primera vez.

![Anatomía de una señal: qué mira el gate y qué decide la confianza.](assets/diagramas/anatomia-senal.svg){width=100%}

![Detalle de una tesis aprobada.](assets/capturas/tesis-detalle.png){width=100%}

## La cabecera

| Campo | Qué es | Cómo leerlo |
|---|---|---|
| **Acción** | Comprar, Mantener o Evitar | Es una idea, no una orden |
| **Gate** | Aprobada, En revisión o No aplica | Solo se opera **Aprobada** |
| **Confianza** | 0 a 100 % | Bajo 60 % no se alerta |
| **Entrada** | Precio de referencia | Zona, no un precio mágico |
| **Stop** | Salida si se rompe la tesis | Tu pérdida máxima por acción |
| **Objetivo** | Zona de salida esperada | No es una promesa |
| **R:R** | (Objetivo − Entrada) / (Entrada − Stop) | Menos de 1,5 es ajustado |

**Motivos del gate.** Si dice "Sin motivos de bloqueo", la tesis pasó. Si dice
"Sin backtest" o "Confianza 57 % por debajo del mínimo 60 %", la app te está
diciendo exactamente qué falta.

> **En revisión no se opera.** Es la regla más importante del manual. Una tesis
> en revisión puede ser perfectamente razonable y aun así no ser operables: le
> falta la prueba que el sistema exige.

## La tesis

Un párrafo que explica qué ve el modelo y por qué propone esa acción. Busca tres
cosas: la tendencia, el nivel que invalida la idea y el catalizador.

Si la tesis no menciona el stop o el objetivo, desconfía: puede ser texto
genérico.

## El backtest

La app solo aprueba compras con un backtest registrado. El bloque muestra:

- **Muestra completa**: retorno, Sharpe, máximo drawdown y Sharpe deflactado.
- **Fuera de muestra (walk-forward)**: el resultado en periodos que el modelo
  no vio. Es la parte más honesta.
- **Folds**: cuántos pliegues se probaron.
- **Operaciones**: cuántas hizo la estrategia.

Un backtest malo no es una prohibición: es información. Si la muestra completa
pierde y fuera de muestra gana por poco, la ventaja es frágil. Ese contexto es
justo el que un principiante necesita ver.

## La evidencia

Cada elemento lleva un tipo y una referencia:

- **Precio**: cierre del día y fecha.
- **Indicador**: tendencia, RSI, volumen, MACD.
- **Noticia**: titular y medio.
- **Observación**: lectura del agente técnico o de noticias.
- **Visión**: observación del gráfico, con el modelo que la generó.

La evidencia no es decoración: el gate cuenta cuántos elementos hay y de qué
tipo. Una tesis con una sola noticia no pasa.

## La señal

![Evidencia, señal y posición paper de la misma tesis.](assets/capturas/tesis-detalle-2.png){width=100%}

Si la tesis pasó, aparece la señal con entrada, stop, objetivo, cantidad
sugerida, riesgo en dólares y confianza. La cantidad sale del motor de tamaño
(capítulo 10): respeta el 1 % de riesgo, el 25 % por posición y el máximo de
posiciones.

Una tesis aprobada puede no tener señal si:

- la acción no es "comprar",
- ya existe una posición abierta del mismo símbolo,
- la señal se repitió dentro del cooldown de 3 días.

## La posición y el resultado hipotético

Si la cartera paper abrió la posición, verás cantidad, precio de entrada, stop,
objetivo y el P&L actual marcado a mercado. El resultado es **hipotético**: no
hay dinero real.

Si el precio tocó el stop o el objetivo, la posición aparece cerrada con su
resultado realizado. Ese número alimenta el reporte y el win rate.

## Los riesgos

Una lista de lo que puede salir mal. Léela antes de operar: muchas veces el
riesgo que importa está ahí y no en la tesis.

## Lista de comprobación antes de operar

- [ ] El gate dice **Aprobada**.
- [ ] La confianza es **≥ 60 %**.
- [ ] La tesis nombra el stop y el objetivo.
- [ ] El backtest tiene resultados fuera de muestra.
- [ ] Los datos son del último cierre (`as_of`, sin `stale`).
- [ ] La posición cabe en tu 25 % y en tus 5 posiciones.
- [ ] Sabes exactamente a qué precio y con qué stop entrarías.
