[CmdletBinding()]
param(
    [switch]$Pages,
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Resolve-Tool {
    param([string]$Name, [string[]]$Fallbacks = @())
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($fallback in $Fallbacks) {
        if (Test-Path $fallback) { return $fallback }
    }
    throw "No se encontro '$Name'. Instalalo con: winget install --id Typst.Typst -e"
}

$pandoc = Resolve-Tool -Name "pandoc"
$typst = Resolve-Tool -Name "typst" -Fallbacks @(
    (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\typst.exe")
)

$chapters = @(Get-ChildItem -Path "capitulos" -Filter "*.md" -ErrorAction SilentlyContinue | Sort-Object Name)
if ($chapters.Count -eq 0) { throw "No hay capitulos en docs/manual/capitulos." }

$version = "1.0"
if (Test-Path "VERSION") { $version = (Get-Content "VERSION" -Raw).Trim() }
$fecha = Get-Date -Format "dd/MM/yyyy"

New-Item -ItemType Directory -Force -Path "dist" | Out-Null
if ($Clean) {
    Remove-Item -Path "dist\*" -Force -ErrorAction SilentlyContinue
    Remove-Item -Path "manual.typ" -Force -ErrorAction SilentlyContinue
}

$pandocArgs = @(
    ($chapters | ForEach-Object { $_.FullName })
    "--from=markdown+smart"
    "--to=typst"
    "--template=./plantilla.typ"
    "--toc"
    "--toc-depth=2"
    "--metadata=title=TradeoInsano"
    "--metadata=subtitle=Manual de uso y operacion"
    "--metadata=version=$version"
    "--metadata=date=$fecha"
    "--resource-path=."
    "-o"
    "manual.typ"
)

& $pandoc @pandocArgs
if ($LASTEXITCODE -ne 0) { throw "pandoc fallo con codigo $LASTEXITCODE" }

# Pandoc centra las tablas; el manual las quiere a la izquierda y a ancho util.
$typstSource = Get-Content -Path "manual.typ" -Raw -Encoding UTF8
$typstSource = $typstSource -replace 'align\(center\)\[#table', '[#table'
[System.IO.File]::WriteAllText(
    (Join-Path $root "manual.typ"),
    $typstSource,
    (New-Object System.Text.UTF8Encoding($false))
)

$pdf = "dist\tradeoinsano-manual.pdf"
& $typst compile --root . "manual.typ" $pdf
if ($LASTEXITCODE -ne 0) { throw "typst fallo con codigo $LASTEXITCODE" }

if ($Pages) {
    Remove-Item -Path "dist\pagina-*.png" -Force -ErrorAction SilentlyContinue
    & $typst compile --root . --format png --ppi 110 "manual.typ" "dist/pagina-{p}.png"
    if ($LASTEXITCODE -ne 0) { throw "typst (png) fallo con codigo $LASTEXITCODE" }
    $pngs = @(Get-ChildItem -Path "dist" -Filter "pagina-*.png")
    Write-Host ("Paginas renderizadas: {0}" -f $pngs.Count)
}

if (-not (Test-Path $pdf)) { throw "No se genero el PDF." }
$info = Get-Item $pdf
Write-Host ("PDF: {0} ({1:N0} KB)" -f $info.FullName, ($info.Length / 1KB))
