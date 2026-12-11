$dailyBat = Join-Path $PSScriptRoot "daily_report.bat"
$weeklyBat = Join-Path $PSScriptRoot "weekly_report.bat"
$dailyAction = "`"$dailyBat`""
$weeklyAction = "`"$weeklyBat`""

$output = schtasks.exe /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI `
    /TN "TradeoInsano-DailyReport" /TR $dailyAction /ST 18:30 /F 2>&1
$output | Write-Host
if ($LASTEXITCODE -ne 0) {
    Write-Warning "No se pudo crear la tarea diaria. Ejecuta PowerShell como administrador."
    exit 1
}

$output = schtasks.exe /Create /SC WEEKLY /D FRI `
    /TN "TradeoInsano-WeeklyReport" /TR $weeklyAction /ST 18:35 /F 2>&1
$output | Write-Host
if ($LASTEXITCODE -ne 0) {
    Write-Warning "No se pudo crear la tarea semanal. Ejecuta PowerShell como administrador."
    exit 1
}

Write-Host "Tareas creadas: diaria lun-vie 18:30 y semanal vie 18:35."
