<#
.SYNOPSIS
  One-time setup: venv, python deps, frontend deps, .env, data dirs.

.EXAMPLE
  .\scripts\setup.ps1
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== 1/5 python venv" -ForegroundColor Cyan
if (-not (Test-Path ".venv")) {
  python -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip -q
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt -q

Write-Host "== 2/5 env file" -ForegroundColor Cyan
if (-not (Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  Write-Host "Created .env from example — add your DEEPSEEK_API_KEY." -ForegroundColor Yellow
}

Write-Host "== 3/5 data dirs" -ForegroundColor Cyan
foreach ($d in @("data", "data\artifacts", "data\exports", "logs")) {
  New-Item -ItemType Directory -Force -Path $d | Out-Null
}

Write-Host "== 4/5 database" -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -c "import sys; sys.path.insert(0,'.'); from apps.api.db import init_db; init_db(); print('db ready')"

Write-Host "== 5/5 frontend" -ForegroundColor Cyan
Push-Location "apps\web"
npm install --no-fund --no-audit
npm run build
Pop-Location

Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "Next:" -ForegroundColor Yellow
Write-Host "  .\scripts\launch-chrome.ps1     # then log into Instagram once"
Write-Host "  .\scripts\start.ps1             # http://127.0.0.1:8000"
