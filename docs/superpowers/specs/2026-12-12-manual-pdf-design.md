# Manual PDF de TradeoInsano — diseño

- **Fecha:** 2026-12-12
- **Estado:** aprobado por el usuario
- **Plan:** `docs/superpowers/plans/2026-12-12-manual-pdf-tradeoinsano.md`

## Intención

Un manual en PDF, en español, para el dueño de esta instalación: inversionista
principiante que todavía no eligió bróker. Debe enseñar a **usar el panel** y a
**operar** a partir de sus señales, sin prometer rentabilidad y sin dar por
sentado un bróker concreto.

## Audiencia y tono

- Una sola persona, sin formación financiera previa.
- Español neutro con «tú», sin jerga sin explicar.
- Explica el porqué antes del cómo; cada cifra que aparece es la que usa el
  código.

## Objetivos

- **O1.** Que el usuario pueda arrancar la app, entrar y configurar LLM,
  Telegram y visión sin leer el README técnico.
- **O2.** Que sepa leer una tesis, una señal, un reporte y un estado del ciclo, y
  distinguir dinero simulado de dinero real.
- **O3.** Que sepa convertir una señal en una orden real: tamaño, tipo de orden,
  stop y registro, con checklist.
- **O4.** Que sepa mantener la instalación: arranque, tareas programadas,
  respaldos y problemas comunes.
- **O5.** Que pueda elegir bróker con criterio cuando se decida.

## No-objetivos

- No es asesoría financiera ni recomendación personalizada.
- No enseña a programar ni a extender la app.
- No documenta la API completa (solo referencia).
- No incluye pasos específicos de un bróker concreto (anexo futuro cuando el
  usuario elija uno).

## Anti-objetivos

- Presentar la cartera paper como dinero real.
- Capturas con datos personales reales del usuario.
- Cifras que contradigan la app (18:15, −8 %, 25 %, 60 %, 3 días, 5 símbolos).
- Tablas que se corten al imprimir.

## Enfoques considerados

| Enfoque | Decisión |
|---|---|
| **A. Un tomo en tres partes + hoja de rutina** | **Elegido.** Uso, operación y mantenimiento en un solo PDF; la hoja de rutina se imprime y se tiene al lado. |
| B. Dos PDFs separados (uso / operar) | Descartado: duplica contexto y obliga a tener dos archivos abiertos. |
| C. Manual breve de 15 páginas | Descartado: se queda corto en dos semanas. |

## Estructura aprobada

- Portada, aviso legal y hoja de rutina de una página.
- **Parte I — Usar el panel** (caps. 1–7): qué es, primer arranque,
  configuración, Misión, tour de pantallas, ciclo diario, leer una tesis y una
  señal.
- **Parte II — Operar** (caps. 8–14): reglas del dinero, 7 pasos del panel a la
  orden, sizing con ejemplo numérico, tipos de orden, cuatro escenarios, elegir
  bróker, errores del principiante.
- **Parte III — Mantener la app** (caps. 15–20): arranque, tareas programadas,
  respaldos, problemas comunes, actualizar y verificar, glosario y anexos.

## Decisiones de producción

- **Fuente:** Markdown por capítulo en `docs/manual/capitulos/`.
- **Compilación:** Pandoc 3.10 → Typst 0.15 con plantilla propia; salida
  `docs/manual/dist/tradeoinsano-manual.pdf`.
- **Formato:** A4, interior claro, portada oscura, numeración `1 / N`, índice
  con enlaces, cajas de aviso para advertencias.
- **Capturas:** instancia aislada en `%TEMP%\tradeo-manual-demo\` con datos
  sembrados (barras y noticias reales copiadas de solo lectura; dinero, tesis y
  señales de ejemplo). Nunca se captura `data/` real. Cada captura se rotula
  como ejemplo simulado.
- **Diagramas:** SVG propios (ciclo, anatomía de señal, árbol de decisión, mapa
  de pantallas).

## Restricciones

- Rama `prueba`; sin `push` ni merge sin permiso.
- No tocar `data/` ni `keys/` reales.
- Un solo backend a la vez sobre la misma base.
- Toda cifra canónica se copia del código, no se estima.
