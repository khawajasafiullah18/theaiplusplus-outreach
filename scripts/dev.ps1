<#
.SYNOPSIS
  Dev mode: FastAPI with reload + Vite HMR on :5173, in two windows.

  .\scripts\dev.ps1
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Start-Process powershell -ArgumentList @(
  "-NoExit", "-Command",
  "Set-Location '$root'; .\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload --host 127.0.0.1 --port 8000"
)

Start-Process powershell -ArgumentList @(
  "-NoExit", "-Command",
  "Set-Location '$root\apps\web'; npm run dev"
)

Write-Host "API  -> http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "UI   -> http://localhost:5173" -ForegroundColor Green
Write-Host "Two windows opened. Close them to stop."
