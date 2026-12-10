# Arranca el backend FastAPI de TradeoInsano.
# Crea backend\.venv e instala dependencias la primera vez.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venv = Join-Path $backend ".venv"
$python = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Creando entorno virtual en $venv ..."
    python -m venv $venv
    Push-Location $backend
    try {
        & $python -m pip install --upgrade pip
        & $python -m pip install -r requirements.txt
    }
    finally {
        Pop-Location
    }
}

Push-Location $backend
try {
    & $python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
}
finally {
    Pop-Location
}
