# Arranca el frontend Next.js de TradeoInsano.
# Instala node_modules si no existe.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root "frontend"

if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Instalando dependencias del frontend ..."
    Push-Location $frontend
    try {
        npm install
    }
    finally {
        Pop-Location
    }
}

Push-Location $frontend
try {
    npm run dev
}
finally {
    Pop-Location
}
