# Manual PDF de TradeoInsano — Plan de implementación

> **Para el agente:** sub-skill obligatoria `superpowers:executing-plans` (o `subagent-driven-development`). Pasos con casillas `- [ ]`.

**Objetivo:** un PDF único, en español, de ~50 páginas, que enseñe a usar el panel de TradeoInsano y a operar en un bróker a partir de sus señales, más un apéndice de mantenimiento.

**Arquitectura:** capítulos en Markdown dentro de `docs/manual/capitulos/`, plantilla Typst propia y compilación `pandoc → .typ → typst`. Capturas reales de una **instancia aislada** con datos sembrados (nunca de `data/` ni `keys/` reales). El PDF final se versiona en `docs/manual/dist/`.

**Stack:** Pandoc 3.x (ya instalado), Typst 0.15 (instalar en el perfil), Python 3.14 + Playwright (venv temporal fuera del repo), PowerShell.

**Spec:** `docs/superpowers/specs/2026-12-12-manual-pdf-design.md` (se crea en la Tarea 1 con el diseño aprobado en conversación).

## Restricciones globales

- Rama de trabajo **`prueba`**; commits con `git commit -F <archivo>`; nunca `master`, nunca `push`.
- No tocar `data/` ni `keys/` reales. La demo vive en `%TEMP%\tradeo-manual-demo\`.
- Español neutro con «tú», sin jerga sin explicar.
- Cifras canónicas (copiadas del código, no inventadas): ciclo lun–vie **18:15** `America/Santo_Domingo`; stop **−8%**; máximo por posición **25%**; máximo **5** posiciones; confianza mínima **60%**; anti-spam **3 días**; cobertura por defecto **5 símbolos** (1–50); API `127.0.0.1:8000`, panel `127.0.0.1:3000`.
- Toda captura con datos sembrados lleva el rótulo «Ejemplo con datos simulados».
- A4, interior claro, portada oscura, numeración al pie, índice con enlaces.
- No prometer rentabilidad ni presentar la cartera paper como dinero real.

## Review Focus

1. **Tablas anchas fuera de A4.** Una tabla de 5+ columnas (indicadores, backtest) se sale del margen y se corta al imprimir. Esperado: cabe o se reflows a fichas. Test en Tarea 2 y Tarea 9.
2. **Acentos y signos españoles corruptos** (`Ã¡`, `?`) por codificación. Esperado: UTF-8 en todo el texto y visible en el PDF. Test en Tarea 1 (validación de encoding) y Tarea 9 (revisión visual).
3. **Capturas con datos reales del usuario.** Esperado: todas salen de la demo aislada. Test en Tarea 4 (aserción de entorno + revisión de cada PNG).
4. **Números del manual que contradicen la app.** Esperado: coinciden con el código. Test `check_facts.py` en Tareas 5–7.
5. **Enlaces internos del índice rotos o números de página mal.** Esperado: cada entrada abre su capítulo. Test en Tarea 10.

---

### Tarea 1: Spec, andamiaje y compilación de humo

**Archivos:**
- Crear: `docs/superpowers/specs/2026-12-12-manual-pdf-design.md`
- Crear: `docs/manual/README.md`
- Crear: `docs/manual/capitulos/00-prueba.md`
- Crear: `docs/manual/build.ps1`
- Crear: `docs/manual/.gitignore`
- Modificar: `.gitignore` (raíz) para `docs/manual/manual.typ`
- Test: `docs/manual/build.ps1` (él mismo es la verificación)

**Interfaces:**
- Produce: `build.ps1` invocable como `.\docs\manual\build.ps1`; salida `docs/manual/dist/tradeoinsano-manual.pdf`; intermedio `docs/manual/manual.typ`.
- Produce: convención de capítulos `capitulos/NN-slug.md`, imágenes `assets/capturas/<slug>.png`.

- [ ] **Paso 1:** escribir el spec con el diseño aprobado (índice de 20 capítulos, decisiones de formato, capturas de demo).
- [ ] **Paso 2:** instalar Typst: `winget install --id Typst.Typst -e --accept-package-agreements --accept-source-agreements`; verificar `typst --version` → `typst 0.15.1`.
- [ ] **Paso 3:** crear `build.ps1` que: resuelva `typst` en PATH o `%LOCALAPPDATA%\Microsoft\WinGet\Links\typst.exe`; falle con mensaje claro si falta pandoc o typst; ejecute desde `docs/manual`:
  `pandoc capitulos/*.md -f markdown -t typst --template plantilla.typ --toc --metadata title=... -o manual.typ`
  y luego `typst compile manual.typ dist/tradeoinsano-manual.pdf`.
- [ ] **Paso 4:** capítulo de prueba con una tabla ancha, un bloque de código, una imagen de relleno y acentos (`ñ`, `¿`, `¡`, `→`, `−`).
- [ ] **Paso 5:** ejecutar `.\docs\manual\build.ps1`. Esperado: `dist/tradeoinsano-manual.pdf` existe y pesa > 20 KB.
- [ ] **Paso 6:** renderizar a PNG para contar páginas:
  `typst compile --root . manual.typ dist/pagina-{p}.png` → contar archivos. Esperado: ≥ 2 páginas.
- [ ] **Paso 7:** validar encoding: script que lea cada `.md` como UTF-8 estricto y falle si encuentra `Ã`, `Â` o `?` en palabras acentuadas. Esperado: sin hallazgos.
- [ ] **Paso 8:** commit con `git commit -F` (mensaje: `docs: andamiaje del manual PDF`).

### Tarea 2: Plantilla tipográfica

**Archivos:**
- Crear: `docs/manual/plantilla.typ`
- Modificar: `docs/manual/capitulos/00-prueba.md`
- Test: render visual de las páginas 1–4

**Interfaces:**
- Produce: variables de plantilla `$title$`, `$date$`, `$version$`, `$body$`, `$toc$`.
- Produce: clases usables desde Markdown: `> ` (blockquote) = caja de aviso; `#pagebreak` no se usa; los `h1` cortan página.

- [ ] **Paso 1:** plantilla con A4, márgenes 22/18 mm, fuente de cuerpo `Georgia` 10.5 pt, títulos `Segoe UI` semibold, pie con `1 / N`, portada oscura (`#0b0b0f` con acento `#a78bfa`) y página de créditos.
- [ ] **Paso 2:** `#show heading.where(level: 1)` con `pagebreak(weak: true)` y regla inferior; `#show quote` como caja con borde izquierdo del acento; `#show table` con `text(size: 9pt)` e `inset: 5pt`.
- [ ] **Paso 3:** `$toc$` dentro de `#outline(title: [Índice], depth: 2)`.
- [ ] **Paso 4:** compilar y renderizar a PNG. Esperado: portada oscura, índice en página 2, salto de página en cada `h1`.
- [ ] **Paso 5:** revisar a ojo los PNG: la tabla ancha no se sale del área imprimible. Si se sale, reducir a 8.5 pt y permitir `columns: (auto,)*n`; repetir.
- [ ] **Paso 6:** commit.

### Tarea 3: Instancia demo aislada

**Archivos:**
- Crear: `scripts/seed_manual_demo.py`
- Crear: `docs/manual/demo/README.md`
- Test: `scripts/seed_manual_demo.py --verify`

**Interfaces:**
- Produce: `%TEMP%\tradeo-manual-demo\{data,keys}\` con DB completa y usuario `owner` / clave `manual-demo-2026`.
- Produce: `--verify` imprime y valida: 1 misión, ≥4 posiciones paper, 2 reales, 3 tesis, 3 señales, ≥8 alertas, 2 reportes, ≥30 snapshots de equity, barras copiadas.

- [ ] **Paso 1:** script que copie solo lectura de `data/tradeoinsano.db` (a una copia en `%TEMP%`) e importe `instruments`, `bars`, `news_items` de los símbolos del universo por defecto (la watchlist demo es fija, no la del usuario) a la DB demo nueva.
- [ ] **Paso 2:** sembrar cartera paper coherente: capital 10.000, 4 posiciones con precios de cierre reales de la última barra, P&L calculado, 30 snapshots de equity con curva suave y drawdown.
- [ ] **Paso 3:** sembrar 2 posiciones reales (solo lectura) con concentración alta y una bajo el stop, para que se vean los avisos.
- [ ] **Paso 4:** sembrar 1 backtest aprobado y 3 tesis (una `buy` con gate `approved`, una `hold`, una `avoid`), 3 señales y 8 notificaciones leídas/no leídas.
- [ ] **Paso 5:** sembrar 1 reporte diario y 1 semanal con `body_text` realista; generar `equity_snapshots` que cuadren con la cartera.
- [ ] **Paso 6:** `--verify`: falla si falta cualquier conteo o si `TRADEO_DATA_DIR` no contiene `tradeo-manual-demo`. Esperado: PASS.
- [ ] **Paso 7:** commit.

### Tarea 4: Capturas

**Archivos:**
- Crear: `scripts/manual_screenshots.py`
- Crear: `docs/manual/assets/capturas/*.png` (≈25)
- Crear: `docs/manual/capturas.md` (índice nombre → pantalla → qué muestra)

**Interfaces:**
- Produce: PNG 1440×900 (o 390×844 para móvil), tema oscuro, sin barra del navegador, nombres `<seccion>-<estado>.png`.
- Consume: demo de Tarea 3 en `127.0.0.1:8000` (API) y `127.0.0.1:3000` (panel).

- [ ] **Paso 1:** venv temporal `%LOCALAPPDATA%\tradeo-manual-tools`; `pip install playwright`; `playwright install chromium`.
- [ ] **Paso 2:** script que arranque API y panel con `TRADEO_DATA_DIR`, `TRADEO_KEYS_DIR`, `TRADEO_DATABASE_URL` de la demo y `TRADEO_ENABLE_SCHEDULER=0`; espere `/api/health`; haga login; navegue y capture. Si el puerto 8000 está ocupado por el backend real, pedir al usuario que lo cierre (la CSP del panel solo permite ese origen) y no modificarla.
- [ ] **Paso 3:** capturar: login, dashboard, misión, mesa, mercado, mercado-detalle, mercado-grafo, tesis-grafo, tesis-detalle, portfolio-paper, portfolio-real, backtest, alertas, alertas-ajustes, reportes, análisis, configuración-llm, configuración-telegram, configuración-visión, móvil-dashboard.
- [ ] **Paso 4:** aserción en el script: el host de la API es `127.0.0.1:8000` y `TRADEO_DATA_DIR` contiene `manual-demo`; si no, abortar sin capturar.
- [ ] **Paso 5:** revisar cada PNG: legible a 100 %, sin datos personales, sin spinners ni mensajes de error. Re-capturar los que fallen.
- [ ] **Paso 6:** commit de PNG + script + índice.

### Tarea 5: Parte I — Usar el panel (capítulos 1–7)

**Archivos:**
- Crear: `docs/manual/capitulos/10-parte1.md` … `17-leer-tesis.md`
- Crear: `scripts/check_manual.py` (encoding, imágenes referenciadas, `TODO`, hechos)
- Test: `python scripts/check_manual.py`

**Interfaces:**
- Consume: capturas de Tarea 4 por nombre exacto.
- Produce: `check_manual.py` con `--facts` que verifica literales obligatorios.

- [ ] **Paso 0:** portada, página de aviso («no ejecuta órdenes, no es asesoría, datos con retraso, dinero paper») y **hoja de rutina de una página** para imprimir (18:20 → qué mirar → si hay señal → si no → qué no hacer).
- [ ] **Paso 1:** capítulo 1 «Qué es TradeoInsano»: promesa, no-órdenes, paper vs real, retraso de datos, qué esperar.
- [ ] **Paso 2:** capítulo 2 «Primer arranque»: dos terminales, URLs, crear contraseña, login, puerto ocupado.
- [ ] **Paso 3:** capítulo 3 «Configuración»: proveedores (Ollama/DeepSeek/OpenAI), probar conexión, modelos, Telegram (token + chat id), visión opcional y su coste.
- [ ] **Paso 4:** capítulo 4 «Tu Misión»: capital, tolerancia, universo, límites y su efecto en el sizing.
- [ ] **Paso 5:** capítulo 5 «Tour de pantallas»: una subsección por pantalla con captura y «qué mirar / qué ignorar».
- [ ] **Paso 6:** capítulo 6 «El ciclo diario»: 18:15, «Ejecutar ahora», `skipped`/`failed`/409, tokens y costo, qué hacer si no corrió.
- [ ] **Paso 7:** capítulo 7 «Leer una tesis y una señal»: anatomía campo por campo, gate `needs_review` vs `approved`, evidencia y riesgos, por qué una tesis sin backtest no se opera.
- [ ] **Paso 8:** `check_manual.py --facts` debe encontrar: `18:15`, `−8%`, `25%`, `60%`, `3 días`, `5 símbolos`. Esperado: PASS.
- [ ] **Paso 9:** compilar; renderizar páginas 1–22; revisar que ninguna tabla se corte y que cada captura esté nítida.
- [ ] **Paso 10:** commit.

### Tarea 6: Parte II — Operar (capítulos 8–14)

**Archivos:**
- Crear: `docs/manual/capitulos/20-parte2.md` … `28-elegir-broker.md`
- Test: `scripts/check_manual.py --facts`

**Interfaces:**
- Consume: cifras canónicas de Restricciones globales.
- Produce: ejemplos numéricos cerrados y verificables (fórmula de sizing).

- [ ] **Paso 1:** capítulo 8 «Las reglas de tu dinero»: dinero que puedas perder, sin apalancamiento, 25 %, 5 posiciones, stop −8 %, diario de operaciones.
- [ ] **Paso 2:** capítulo 9 «Del panel a la orden: 7 pasos»: frescura de datos → gate → tamaño → tipo de orden → stop → registro → revisión semanal.
- [ ] **Paso 3:** capítulo 10 «Cuántas acciones comprar»: `riesgo$ = capital × 1–2 %`; `acciones = floor(riesgo$ / (entrada − stop))`; tope `capital × 25 %`; ejemplo completo con 10.000, entrada 100, stop 92 → 12 acciones máx por riesgo y 25 por tope → 12.
- [ ] **Paso 4:** capítulo 11 «Tipos de orden»: mercado vs límite, stop-loss vs stop-limit, GTC, huecos, pre/post mercado, fracciones.
- [ ] **Paso 5:** capítulo 12 «Los cinco escenarios»: comprar al día siguiente, mantener, salta el stop, abre con hueco y la tesis se rompe antes del stop; árbol de decisión.
- [ ] **Paso 6:** capítulo 13 «Elegir bróker»: 8 preguntas (mercado, comisiones, fracciones, tipos de orden, mínimos, divisa/FX, retiros, regulación) y banderas rojas.
- [ ] **Paso 7:** capítulo 14 «Errores del principiante»: FOMO, venganza, sobredimensionar, ignorar el stop, operar de más, obedecer al LLM a ciegas.
- [ ] **Paso 8:** `check_manual.py --facts`: verificar el ejemplo numérico (12 acciones) presente y coherente.
- [ ] **Paso 9:** compilar y revisar páginas 23–38; corregir cortes y viudas/huérfanas.
- [ ] **Paso 10:** commit.

### Tarea 7: Parte III y cierre (capítulos 15–20)

**Archivos:**
- Crear: `docs/manual/capitulos/30-parte3.md` … `40-glosario.md`
- Crear: `docs/manual/capitulos/99-anexos.md`
- Test: `scripts/check_manual.py --facts`

**Interfaces:**
- Consume: comandos reales de `scripts/` y `README.md`.
- Produce: referencia de comandos copiables y formatos CSV.

- [ ] **Paso 1:** capítulo 15 «Arranque y parada»: `dev-backend.ps1`, `dev-frontend.ps1`, scheduler sí/no, un solo backend.
- [ ] **Paso 2:** capítulo 16 «Tareas programadas»: `register_daily_report_task.ps1`, `daily_report.bat`, `weekly_report.bat`.
- [ ] **Paso 3:** capítulo 17 «Respaldos»: copiar `data/` y `keys/`; `secret.key` irrecuperable; reset borra posiciones, snapshots y reportes.
- [ ] **Paso 4:** capítulo 18 «Problemas comunes»: 503 degradado, 409 ocupado, API inalcanzable/CSP, login, Ollama caído, datos *stale*, disco.
- [ ] **Paso 5:** capítulo 19 «Actualizar y verificar»: tests, ruff, build, lint, `/health`, rama `prueba`.
- [ ] **Paso 6:** capítulo 20 «Glosario» + anexos: formatos CSV (`symbol,quantity,avg_cost[,opened_at,notes]`), tabla de endpoints, atajos.
- [ ] **Paso 7:** `check_manual.py --facts` y `--links` (toda ruta `/api/...` citada existe en `frontend/README.md`).
- [ ] **Paso 8:** compilar y revisar páginas 39–50.
- [ ] **Paso 9:** commit.

### Tarea 8: Diagramas

**Archivos:**
- Crear: `docs/manual/assets/diagramas/*.svg` (ciclo, anatomía de señal, árbol de decisión, mapa de pantallas)
- Modificar: capítulos 6, 7, 12, 5

**Interfaces:**
- Produce: SVG con fondo transparente, trazo 1.5 px, tipografía Segoe UI, ancho ≤ 160 mm.

- [ ] **Paso 1:** diagrama del ciclo diario (9 pasos → 6 cajas + decisión de gate).
- [ ] **Paso 2:** anatomía de una señal (entrada, stop, objetivo, confianza, gate, evidencia).
- [ ] **Paso 3:** árbol de decisión de los cinco escenarios.
- [ ] **Paso 4:** mapa de las 10 pantallas y qué alimenta a qué.
- [ ] **Paso 5:** insertar con pie de figura numerado; compilar; verificar que SVG escala sin pixelarse.
- [ ] **Paso 6:** commit.

### Tarea 9: Pulido editorial y revisión página por página

**Archivos:**
- Modificar: todos los capítulos y `plantilla.typ`
- Test: render completo a PNG

- [ ] **Paso 1:** renderizar todas las páginas a PNG y revisarlas en orden.
- [ ] **Paso 2:** corregir: tablas cortadas, títulos huérfanos al pie, capturas pequeñas, cajas de aviso partidas entre páginas, saltos en blanco.
- [ ] **Paso 3:** verificar índice: cada capítulo aparece, con la página correcta.
- [ ] **Paso 4:** pasada de estilo: voz consistente, sin anglicismos sin explicar, sin promesas de rentabilidad.
- [ ] **Paso 5:** verificar que toda captura lleve rótulo «datos simulados» en el pie o en el texto.
- [ ] **Paso 6:** compilar de cero (`Remove-Item dist\*`) y confirmar que el PDF se regenera idéntico en tamaño.
- [ ] **Paso 7:** commit.

### Tarea 10: Verificación final y entrega

**Archivos:**
- Modificar: `README.md` (sección «Manual de uso»)
- Modificar: `docs/manual/README.md`

- [ ] **Paso 1:** `pytest backend\tests -q`, `ruff check backend scripts`, `npm --prefix frontend run build`, `npm --prefix frontend run lint`. Esperado: todo verde.
- [ ] **Paso 2:** `python scripts/check_manual.py --all` (encoding, imágenes, links, facts, TODOs). Esperado: 0 hallazgos.
- [ ] **Paso 3:** verificar PDF: abre, ≥ 45 páginas, índice clicable (contar los enlaces del índice con `pypdf` en el venv temporal: ≥ 20), texto seleccionable y acentos correctos tras extraer una página.
- [ ] **Paso 4:** revisar que no haya ni una captura del `data/` real: `git log -p` solo debe mostrar rutas de demo.
- [ ] **Paso 5:** añadir enlace al PDF en `README.md`.
- [ ] **Paso 6:** commit final en `prueba` con `git commit -F`; informar qué se probó y esperar validación. No `push`.
