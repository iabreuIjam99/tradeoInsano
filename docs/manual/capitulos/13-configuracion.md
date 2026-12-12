# 3. Configuración

Todo lo que la app necesita para hablar con el mundo exterior está en
**Configuración**: el modelo de lenguaje, el bot de Telegram y, si quieres, la
visión de gráficos.

Las claves se guardan **cifradas** y el panel solo muestra los últimos cuatro
caracteres (`••••0001`). Si dejas el campo vacío al guardar, la clave actual se
conserva. El botón **Quitar** la borra.

## 3.1 Proveedor LLM

El LLM es el que escribe las tesis: lee los números, las noticias y el gráfico,
y propone una acción con entrada, stop y objetivo. El código después valida.

Hay tres opciones:

| Proveedor | URL base | Modelo de ejemplo | Clave |
|---|---|---|---|
| **Ollama (local)** | `http://127.0.0.1:11434/v1` | `llama3.1` | No necesita |
| **DeepSeek** | `https://api.deepseek.com/v1` | `deepseek-chat` o `deepseek-reasoner` | Sí |
| **OpenAI o compatible** | `https://api.openai.com/v1` | `gpt-4o-mini` | Sí |

- **Ollama** corre en tu PC: no pagas por token, pero consume RAM y es más
  lento. Tiene que estar corriendo (`ollama serve`) antes de probar.
- **DeepSeek** es la opción más barata en la nube y la que usa la instancia de
  ejemplo de este manual.
- **OpenAI o compatible** sirve para cualquier API que hable el mismo formato.

![Ajustes del proveedor LLM con la clave enmascarada.](assets/capturas/configuracion-llm.png){width=100%}

Pasos:

1. Elige el proveedor. La URL base se rellena sola.
2. Escribe el modelo o pulsa **Cargar modelos** para ver la lista del proveedor.
3. Pega la API key (salvo Ollama).
4. Pulsa **Probar conexión**. Si el proveedor responde, verás un mensaje de
   éxito del tipo "Models retrieved successfully" (modelos recuperados).
5. Pulsa **Guardar**.

> **Si la prueba falla.** Revisa la URL (debe terminar en `/v1`), el nombre
> exacto del modelo y que la clave tenga saldo. Una clave válida sin crédito
> también falla, y el mensaje no siempre lo dice.

## 3.2 Telegram

Telegram es el canal de avisos fuera del panel: la señal llega al móvil con la
entrada, el stop, el objetivo y el aviso de que es simulado.

1. En Telegram, habla con `@BotFather`, envía `/newbot` y sigue los pasos.
   Te dará un **token** como `1234567890:AAF...`.
2. Habla con `@userinfobot` y te dirá tu **chat ID** numérico.
3. Pega ambos en Configuración y guarda.
4. Envía un mensaje cualquiera a tu bot para que pueda responderte (Telegram no
   deja que un bot escriba primero).

![Token del bot y chat ID.](assets/capturas/configuracion-telegram.png){width=100%}

> **El token es una contraseña.** Quien lo tenga puede escribir como tu bot.
> No lo pegues en capturas, chats ni repositorios. Si se filtra, revócalo en
> BotFather y genera otro.

## 3.3 Visión de gráficos (opcional)

La visión manda un PNG del gráfico a un modelo que entiende imágenes y añade una
observación a la evidencia. Es opcional: si no está configurada, el ciclo sigue
igual.

Campos:

- **Activar visión de gráficos**: interruptor general.
- **Proveedor / URL / Modelo / API key**: el modelo con visión.
- **El modelo admite imágenes**: si lo desactivas, la imagen no se envía.
- **Exigir visión para aprobar compras**: solo aplica si la visión está
  configurada. Úsalo solo si confías en el proveedor.
- **Máximo de imágenes por ciclo**: 3 por defecto (1 a 10).
- **Timeout**: 60 segundos por defecto (5 a 180).
- **Días de caché**: 7 por defecto (0 a 30). Evita pagar dos veces por el mismo
  gráfico.

![Ajustes de visión de gráficos.](assets/capturas/configuracion-vision.png){width=100%}

La observación de visión aparece en **Tesis → detalle**, dentro de la evidencia,
y en **Mesa → Agentes**. Si el proveedor falla, verás `vision.failed` y la tesis
sigue sin esa evidencia; el ciclo no se cae.

## 3.4 Estado actual

Al pie de Configuración hay un resumen: LLM configurado, Telegram configurado y
visión configurada. Es la forma más rápida de saber si falta algo antes de
lanzar un ciclo.
