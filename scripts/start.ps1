<#
.SYNOPSIS
  Start the production server (built UI served by FastAPI on one port).

  .\scripts\start.ps1
  .\scripts\start.ps1 -Port 8000 -Rebuild
#>
param(
  [int]$Port = 8000,
  [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  Write-Error "No venv. Run .\scripts\setup.ps1 first."
}

if ($Rebuild -or -not (Test-Path "apps\web\dist\index.html")) {
  Write-Host "Building UI..." -ForegroundColor Cyan
  Push-Location "apps\web"
  npm run build
  Pop-Location
}

Write-Host "API + UI -> http://127.0.0.1:$Port" -ForegroundColor Green
& ".\.venv\Scripts\python.exe" -m uvicorn apps.api.main:app --host 127.0.0.1 --port $Port
