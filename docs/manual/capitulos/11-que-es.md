# 1. Qué es TradeoInsano

TradeoInsano es un asistente de investigación que corre en tu computadora. Cada
día de mercado, después del cierre de Estados Unidos, hace un ciclo:

1. Sincroniza los precios y las noticias de tu lista de símbolos.
2. Analiza unos pocos símbolos por día con dos agentes (técnico y noticias) y,
   si lo configuras, con visión de gráficos.
3. Sintetiza una **tesis** por símbolo: comprar, mantener o evitar, con entrada,
   stop, objetivo y confianza.
4. Pasa la tesis por un **gate** determinista: sin evidencia suficiente o sin
   backtest, no se convierte en señal.
5. Si pasa, crea una **señal** y te avisa por el panel y por Telegram.
6. Actualiza una cartera **simulada** y escribe un reporte del día.

## Qué significa "asesor autónomo"

| Hace | No hace |
|---|---|
| Investiga solo, sin que preguntes | No compra ni vende por ti |
| Guarda la evidencia de cada tesis | No se conecta a tu bróker |
| Mide el acierto de sus señales | No garantiza resultados |
| Te avisa con prioridades | No usa dinero real |
| Te explica el porqué | No es asesoría financiera regulada |

## Las dos carteras

- **Paper (simulada).** Es la cartera de la app. Empieza con el capital de
  referencia de tu Misión, compra y vende en papel y mide el acierto. **No hay
  dinero real.**
- **Real (solo lectura).** Es tu registro manual de lo que tienes en el bróker.
  Sirve para que la app opine sobre concentración, stop y riesgo. La app **no la
  modifica automáticamente ni la usa para operar**: tú la mantienes a mano
  (alta, edición o CSV). "Solo lectura" aquí significa que no se envían órdenes
  y que la app no se conecta a ningún bróker.

> **La etiqueta manda.** Si una cifra dice `SIMULADO`, es dinero de mentira. Si
> una pantalla dice `SOLO LECTURA · NO SE OPERA`, es tu registro y la app no
> puede tocarlo.

## Qué esperar las primeras semanas

- El ciclo analiza **5 símbolos por ciclo** por defecto. Si no defines universo y
  tu watchlist tiene 13 símbolos, la cobertura completa tarda unos días.
- La app prefiere **no recomendar** antes que recomendar sin backtest. Verás
  tesis en `En revisión` con el motivo escrito.
- La cartera simulada se mueve con precios reales, pero el dinero sigue siendo
  ficticio.
- Los primeros reportes son aburridos. Eso es bueno: significa que el sistema
  no está inventando historias.

## Cuándo este manual no sirve

- Si quieres órdenes automáticas, esta app no las hace.
- Si quieres intradía, opciones, cortos o apalancamiento, está fuera de su
  alcance por diseño.
- Si quieres una recomendación personalizada para tu situación fiscal o legal,
  necesitas un profesional.
