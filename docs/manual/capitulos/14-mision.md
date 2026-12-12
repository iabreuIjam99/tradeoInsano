# 4. Tu Misión

La Misión es la definición de tu perfil: cuánto capital de referencia usas, qué
tolerancia tienes, qué símbolos analiza la app y qué límites aplica el código.

Se edita en **Misión** y se guarda con **Crear misión** o **Guardar cambios**.

![Perfil de la misión y límites derivados.](assets/capturas/mision.png){width=100%}

## Los campos

| Campo | Qué significa | Rango |
|---|---|---|
| **Nombre** | Etiqueta de la misión | Texto libre |
| **Capital de referencia (USD)** | Base para calcular tamaños | Mayor que 0 |
| **Tolerancia** | Conservadora, moderada o agresiva | Fija el riesgo por operación |
| **Máx. por posición (%)** | Tope de una sola posición | 0 a 100 % |
| **Pérdida diaria máx. (%)** | Aviso de freno diario | 0 a 100 % |
| **Máximo de posiciones** | Cuántas posiciones abiertas | 1 a 20 |
| **Universo** | Símbolos que se analizan | Si no marcas ninguno, toda la watchlist |

La tolerancia fija el **riesgo por operación** cuando no indicas otro: 1 % del
capital. Con 10.000 USD, eso son 100 USD de riesgo por operación.

## Los límites derivados

La tarjeta de abajo traduce los porcentajes a dinero. Con capital de 10.000,
máximo 25 % y stop del 8 %:

- **Riesgo por operación:** 100 USD.
- **Tamaño máximo por posición:** 2.500 USD.
- **Límite de pérdida diaria:** 500 USD.
- **Stop sugerido:** 8 %.
- **Máximo de posiciones:** 5.

Esos números son los que usa el motor de tamaño: nunca sugiere una posición que
supere el 25 % ni una cantidad de acciones cuyo stop arriesgue más del 1 % del
capital.

> **El capital de referencia no reescribe tu cartera.** Si ya tienes una cartera
> simulada con 10.000 USD, cambiar la Misión a 20.000 no la duplica. Solo se usa
> al crear una cartera nueva o para calcular sugerencias.

## El universo

El universo limita qué símbolos analiza el ciclo. Si marcas cinco símbolos, el
ciclo trabaja solo con esos, aunque la watchlist tenga trece.

- **Sin selección** = toda la watchlist.
- Si agregas un símbolo nuevo a la watchlist y quieres que se analice, márcalo
  en el universo o deja el universo vacío.

## Cuándo cambiarla

- Cuando cambies de estrategia o de capital de referencia.
- Cuando quieras concentrarte en menos símbolos.
- **No** la cambies para "forzar" una señal que no pasó el gate. El gate no
  depende de la Misión.
