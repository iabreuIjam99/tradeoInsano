# Arranca el backend FastAPI de TradeoInsano.
# Crea backend\.venv si falta e instala dependencias de runtime + desarrollo.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venv = Join-Path $backend ".venv"
$python = Join-Path $venv "Scripts\python.exe"

$launcher = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }

if (-not (Test-Path $python)) {
    Write-Host "Creando entorno virtual en $venv ..."
    & $launcher -m venv $venv
}

Push-Location $backend
try {
    & $python -m pip install -r requirements-dev.txt
    & $python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
}
finally {
    Pop-Location
}
