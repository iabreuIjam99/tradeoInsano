$ErrorActionPreference = "Stop"

$taskName = "TradeoInsano-DailyReport"
$batPath = Join-Path $PSScriptRoot "daily_report.bat"
$action = "`"$batPath`""

try {
    schtasks.exe /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI `
        /TN $taskName /TR $action /ST 18:30 /F | Out-String | Write-Host
    if ($LASTEXITCODE -ne 0) {
        throw "schtasks falló con código $LASTEXITCODE"
    }
    Write-Host "Tarea '$taskName' creada: lunes-viernes 18:30."
}
catch {
    Write-Error "No se pudo crear la tarea. Ejecuta PowerShell como administrador. $_"
    exit 1
}
