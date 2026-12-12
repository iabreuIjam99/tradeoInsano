# 5. Tour de las pantallas

Hay diez pantallas en el menú y una más (`/analysis`) que se abre desde enlaces
del panel. No necesitas todas todos los días: el capítulo 1 te dio la rutina.

> **Datos simulados.** Las capturas de este manual salen de una instancia de
> ejemplo: precios y noticias reales, dinero y tesis ficticios.

![Cómo se conectan las pantallas: datos, análisis y decisión.](assets/diagramas/mapa-pantallas.svg){width=100%}

## 5.1 Dashboard

![Panel de operaciones.](assets/capturas/dashboard.png){width=100%}

Es el tablero de salud y el botón de arranque manual.

- **API / LLM / Telegram**: si la API no responde o el LLM no está configurado,
  el ciclo no producirá análisis. Sin Telegram solo se pierden los avisos
  externos; el panel sigue funcionando.
- **Watchlist**: cuántos símbolos tienes.
- **Última ejecución**: cuándo corrió el ciclo por última vez.
- **Alertas hoy / Sin leer**: dos atajos a la bandeja.
- **Próxima ejecución**: el próximo lunes a viernes a las 18:15.
- **Ejecutar ciclo ahora**: lanza el mismo ciclo sin esperar la hora.

> **Ojo con el botón.** Tarda decenas de segundos y gasta tokens. Úsalo para
> probar la configuración o después de agregar símbolos, no cada hora.

## 5.2 Misión

El capítulo 4 la explica. En corto: capital, tolerancia, universo y límites.

## 5.3 Mesa

![Mesa de agentes, corridas y cobertura.](assets/capturas/mesa.png){width=100%}

La mesa de trabajo del sistema.

- **Agentes**: técnico, noticias y visión, con su última postura y confianza.
- **Corridas recientes**: fecha, duración, disparo (scheduler o manual),
  símbolos, errores, tokens y costo estimado.
- **Cobertura de watchlist**: qué porcentaje de símbolos tiene al menos una
  tesis y cuáles son los próximos en la rotación.
- **Ajustes de análisis**: símbolos por ciclo, días de caché, límite diario de
  tokens y tarifas para estimar costo.

Si una corrida muestra errores, revisa el detalle: casi siempre es el LLM o un
símbolo sin datos.

## 5.4 Portafolio

![Cartera simulada con cuatro posiciones.](assets/capturas/portfolio-paper.png){width=100%}

Dos pestañas:

- **Paper (simulada)**: efectivo, equity, P&L total, realizado y no realizado,
  posiciones abiertas con stop, objetivo y estado. Es dinero de mentira.
- **Real (solo lectura)**: tu registro manual.

![Cartera real con avisos de concentración y stop.](assets/capturas/portfolio-real.png){width=100%}

En la pestaña real puedes añadir posiciones a mano o importar un CSV con cabecera
`symbol,quantity,avg_cost[,opened_at,notes]`. La app calcula valor, P&L
estimado, concentración y un stop sugerido del 8 %, y marca avisos cuando:

- falta el precio,
- el precio está viejo,
- la concentración supera el máximo de la Misión,
- el precio cae bajo el stop sugerido.

> **No hay botones de compra ni de venta.** Ni en paper ni en real. Si ves una
> posición en pérdida, la app te avisa; la decisión y la orden son tuyas.

## 5.5 Tesis

![Grafo de tesis.](assets/capturas/tesis-grafo.png){width=100%}

El grafo muestra la cadena completa: **misión → tesis → evidencia → señal →
posición → resultado**. Cada nodo es una fila real de la base; si no hay señal,
no aparece el nodo de señal.

A la derecha, la lista de tesis recientes. Al hacer clic en una, se abre el
detalle con gate, backtest, evidencia, señal, posición y resultado hipotético.
El capítulo 7 lo explica campo por campo.

## 5.6 Mercado

![Watchlist con precio, RSI y tendencia.](assets/capturas/mercado.png){width=100%}

La watchlist con datos diarios. **Sincronizar** baja barras y noticias de todos
los símbolos. La columna de tendencia resume la estructura (up, down, flat).

Al abrir un símbolo ves velas, EMA20/50, volumen, indicadores, noticias y la
fecha del último dato.

![Detalle de META con velas, indicadores y noticias.](assets/capturas/mercado-detalle.png){width=100%}

**Ver grafo** abre el mapa instrumento → sector → correlaciones.

![Grafo de mercado.](assets/capturas/mercado-grafo.png){width=100%}

## 5.7 Backtest

![Formulario e historial de backtest.](assets/capturas/backtest.png){width=100%}

Simula una estrategia sobre el histórico del símbolo. Eliges símbolo, estrategia
(SMA Cross, Momentum, Mean Reversion, Buy and Hold), cash inicial y parámetros.

![Detalle de una ejecución: métricas, comparación con SPY, folds y curva de equity.](assets/capturas/backtest-detalle.png){width=100%}

El detalle muestra la muestra completa, fuera de muestra, folds walk-forward,
comparación contra SPY y curva de equity. El backtest es la prueba que el gate
exige para aprobar una compra.

## 5.8 Alertas

![Bandeja de alertas y preferencias.](assets/capturas/alertas.png){width=100%}

Las notificaciones in-app y de Telegram, con su estado de lectura. A la derecha,
las preferencias: alertas activadas, análisis automático, señales automáticas,
máximo por día y cooldown en días.

## 5.9 Reportes

![Generador e historial de reportes.](assets/capturas/reportes.png){width=100%}

Genera el reporte diario o semanal, envía por Telegram si está configurado y
exporta CSV de trades y señales.

![Reporte semanal con SPY, alpha y cuerpo de texto.](assets/capturas/reporte-detalle.png){width=100%}

El reporte compara la cartera paper con SPY. Si no hay snapshots exactos del
periodo, se marca **PROVISIONAL** y no publica alpha: es una regla anti-invención.

## 5.10 Análisis manual

![Mesa de análisis manual.](assets/capturas/analisis.png){width=100%}

Se abre desde el Dashboard, la Mesa o el Portafolio. El título de la pantalla es
**Mesa de análisis**: sirve para analizar un símbolo fuera del ciclo, ver las
tesis recientes y ejecutar el pipeline a mano. Consume tokens: úsalo para
revisar algo concreto.

## 5.11 En el móvil

![Dashboard en 390 px.](assets/capturas/movil-dashboard.png){width=48%}

El panel es responsive: la barra lateral se convierte en un menú desplegable y
las tarjetas se apilan. El botón de cerrar sesión está al pie del menú.
