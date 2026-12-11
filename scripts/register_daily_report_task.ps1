$taskName = "TradeoInsano-DailyReport"
$batPath = Join-Path $PSScriptRoot "daily_report.bat"
$action = "`"$batPath`""

$output = schtasks.exe /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI `
    /TN $taskName /TR $action /ST 18:30 /F 2>&1
$output | Write-Host

if ($LASTEXITCODE -ne 0) {
    Write-Warning "No se pudo crear la tarea. Ejecuta PowerShell como administrador."
    exit 1
}

Write-Host "Tarea '$taskName' creada: lunes-viernes 18:30."
