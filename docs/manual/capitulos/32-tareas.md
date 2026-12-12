# 16. Tareas programadas de Windows

El ciclo necesita el backend encendido. Los **reportes**, en cambio, se pueden
generar con una tarea de Windows que abre Python directamente, sin el panel.

## Registrar las tareas

```powershell
.\scripts\register_daily_report_task.ps1
```

Crea dos tareas:

| Tarea | Cuándo | Qué hace |
|---|---|---|
| `TradeoInsano-DailyReport` | Lun–vie 18:30 | Reporte diario |
| `TradeoInsano-WeeklyReport` | Vie 18:35 | Reporte semanal |

Ambas corren `scripts\daily_report.bat` o `weekly_report.bat`, que ejecutan el
CLI de reportes y guardan la salida en `logs\daily_report.log` y
`logs\weekly_report.log`.

## Verificar que existen

```powershell
schtasks /Query /TN "TradeoInsano-DailyReport"
schtasks /Query /TN "TradeoInsano-WeeklyReport"
```

O abre el **Programador de tareas** de Windows y búscalas por nombre.

## Ejecutar a mano

```powershell
schtasks /Run /TN "TradeoInsano-DailyReport"
```

Después revisa el log:

```powershell
Get-Content .\logs\daily_report.log -Tail 20
```

## Si fallan

- **No encuentra Python**: la tarea usa la ruta de `backend\.venv`. Si moviste el
  repositorio, vuelve a registrar las tareas.
- **Código de salida 1 con mensaje de lock ocupado**: otro proceso está
  generando reportes. Espera y reintenta. (El 409 es solo de la API:
  `POST /api/reports/{kind}`.)
- **Permisos**: si el script avisa que no puede crear la tarea, ejecuta
  PowerShell como administrador.

> **No dupliques el trabajo.** Si el ciclo diario ya genera el reporte con el
> backend encendido, la tarea de Windows es un respaldo para cuando el backend
> está apagado. Tener ambas no rompe nada: el reporte ya existente se devuelve
> sin reescribirse.
