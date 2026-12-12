# 18. Problemas comunes

## Tabla rápida

| Síntoma | Causa probable | Solución |
|---|---|---|
| "No se pudo conectar con la API" | Backend apagado | Arranca `dev-backend.ps1` |
| "Panel degradado" | La base no responde | Reinicia el backend; revisa disco |
| "Ya hay un ciclo en ejecución" (409) | Ciclo en curso | Espera; no dupliques |
| "Contraseña incorrecta" | Clave equivocada | Vuelve a escribirla |
| "Demasiados intentos. Espera un minuto." | Rate limit del login | Espera 60 s |
| El ciclo dice `skipped` | Sin LLM, análisis desactivado o límite de tokens | Mira el motivo en Mesa |
| El ciclo dice `failed` | Error del proveedor o de datos | Mira el detalle en Mesa |
| "Datos stale" | Último cierre viejo | Sincroniza en Mercado |
| No aparecen noticias | Símbolo sin noticias o sin sync | Sincroniza el símbolo |
| La visión dice `failed` | Proveedor caído o clave inválida | Prueba sin visión |
| El backtest dice "No hay datos suficientes" | Menos de 250 velas | Sincroniza más historia |
| El reporte dice PROVISIONAL | Faltan snapshots exactos | Es informativo; no hay alpha |
| El puerto 3000 u 8000 está ocupado | Proceso viejo | Cierra el proceso |

## El panel no conecta

1. Comprueba `http://127.0.0.1:8000/api/health`.
2. Si responde, revisa `NEXT_PUBLIC_API_URL` en `frontend\.env.local`: debe ser
   `http://127.0.0.1:8000`.
3. Si cambiaste el origen de la API, actualiza `connect-src` en
   `frontend\next.config.ts` o el navegador bloqueará las llamadas por CSP.
4. Recarga el panel.

## El ciclo no genera tesis

- ¿Hay LLM configurado? **Configuración → Estado actual**.
- ¿El proveedor responde? Usa **Probar conexión**.
- ¿El análisis automático está activado? **Alertas → Preferencias**.
- ¿Hay símbolos en la watchlist? **Mercado**.
- ¿El universo de la Misión excluye los símbolos? **Misión**.
- ¿Se alcanzó el límite diario de tokens? **Mesa → Ajustes**.

## Ollama no responde

- Comprueba que esté corriendo: `ollama serve`.
- Comprueba el modelo: `ollama list` debe mostrar el que configuraste.
- La URL debe ser `http://127.0.0.1:11434/v1`.
- Un modelo grande puede tardar más que el timeout del proveedor.

## Telegram no envía

- El token y el chat ID deben estar guardados.
- Debes haber escrito al bot al menos una vez.
- Si el bot fue bloqueado o el token revocado, genera otro en `@BotFather`.
- Las alertas in-app funcionan aunque Telegram falle.

## Datos viejos

La app calcula `stale` comparando la fecha del último cierre con hoy. Si el
mercado estuvo cerrado (feriado, fin de semana), un dato de hace 2 o 3 días es
normal. Si pasan más de 5 días:

1. **Mercado → Sincronizar**.
2. Revisa que el símbolo exista y tenga barras.
3. Si el proveedor falla, la app no inventa: deja el símbolo sin recomendar.

## Reportes provisionales

Si el reporte no encuentra snapshots exactos del inicio y del fin del periodo,
se marca **PROVISIONAL**, muestra las fechas reales y no publica alpha. Es una
protección, no un error: prefiere no decir nada antes que inventar una
comparación.

## La app va lenta

- El análisis con LLM local consume CPU y RAM.
- Baja `Símbolos por ciclo`.
- Sube `Días de caché` para repetir menos llamadas.
- Cierra otras aplicaciones pesadas.

## No puedo entrar y olvidé la contraseña

No hay recuperación. La opción es recrear la base de datos, lo que borra la
cartera paper, las tesis y los reportes. Antes de hacerlo, copia `data/` y
`keys/` por si quieres intentar recuperarla más adelante.
