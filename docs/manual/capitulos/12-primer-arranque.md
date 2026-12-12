# 2. Primer arranque

La app son dos procesos: la **API** (datos, análisis, base de datos) y el
**panel** (la interfaz que ves). Los dos corren en tu computadora y solo
escuchan en `127.0.0.1`: nadie de fuera puede entrar.

## Requisitos

- Windows 11 con PowerShell.
- Python 3.14 con el launcher `py`.
- Node.js 24 con `npm`.

Si ya usaste la app antes, los requisitos están instalados y puedes saltar a
"Arrancar".

## Arrancar

Abre **dos terminales PowerShell** en la carpeta del repositorio
(`D:\PROYECT\TradeoInsano`).

En la primera, el backend:

```powershell
.\scripts\dev-backend.ps1
```

La primera vez crea `backend\.venv` e instala dependencias; puede tardar varios
minutos. Cuando termine verás la API escuchando en `http://127.0.0.1:8000`.

En la segunda, el panel:

```powershell
.\scripts\dev-frontend.ps1
```

Cuando termine, abre el navegador en **http://127.0.0.1:3000**. No abras el
puerto 8000 en el navegador: ese es la API, no el panel.

> **Orden.** Arranca primero el backend y espera a que diga que está escuchando.
> Si el panel abre antes, verás "No se pudo conectar con la API" hasta que
> recargues.

## El primer acceso

La primera vez no hay usuario. La pantalla de acceso lo detecta y te pide
**crear** la contraseña:

1. Escribe una contraseña de al menos 8 caracteres y confírmala.
2. La app crea el usuario `owner` y entra.
3. En arranques siguientes la misma pantalla te pide la contraseña.

![Pantalla de acceso con contraseña.](assets/capturas/login.png){width=82%}

No hay registro público, no hay recuperación de contraseña y no hay segundo
usuario. Si la olvidas, tendrás que recrear la base de datos (y perderás la
cartera simulada, las tesis y los reportes).

## Comprobar que todo está bien

En el panel, **Dashboard** debe mostrar:

- **API: Conectada**.
- **LLM** y **Telegram** en "Configurado" (si ya los configuraste).
- **Última ejecución** con fecha, si el ciclo ya corrió alguna vez.

Si API dice "Sin respuesta", el backend no está corriendo o se cayó. Vuelve a la
primera terminal y mira el error.

## Primeros ajustes, en orden

1. **Configuración → Proveedor LLM.** Sin LLM no hay análisis.
2. **Configuración → Telegram** (opcional). Sin Telegram, las alertas quedan
   solo en el panel.
3. **Misión.** Capital de referencia, tolerancia y universo.
4. **Mercado → Sincronizar** para bajar barras y noticias.
5. **Dashboard → Ejecutar ciclo ahora** para probar el ciclo completo.

## Si un puerto está ocupado

El síntoma es un error al arrancar que menciona `8000` o `3000`. Casi siempre
hay un proceso viejo de la app. Ciérralo y vuelve a intentar:

```powershell
Get-NetTCPConnection -LocalPort 3000,8000 -State Listen |
  Select-Object LocalPort, OwningProcess
```

Con el número de proceso de la última columna:

```powershell
Stop-Process -Id <PID>
```

> **Un solo backend.** No arranques dos backends sobre la misma base de datos:
> los locks protegen el ciclo, pero el diseño es de un proceso y un usuario.
