<#
.SYNOPSIS
  Launches Chrome with remote debugging enabled so the agent can attach over CDP.

.DESCRIPTION
  Uses a dedicated persistent profile directory (data/chrome-profile) so the
  Instagram login survives across restarts, and so we never touch your day-to-day
  Chrome profile. Log into Instagram ONCE inside this window.

  If port 9222 is already serving, the script just reports that and exits.

.EXAMPLE
  .\scripts\launch-chrome.ps1
  .\scripts\launch-chrome.ps1 -Port 9222 -ProfileDir data\chrome-profile
#>
param(
  [int]$Port = 9222,
  [string]$ProfileDir = "data\chrome-profile",
  [switch]$UseDefaultProfile
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Test-CdpPort {
  param([int]$P)
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:$P/json/version" -TimeoutSec 2 -UseBasicParsing
    return $r.StatusCode -eq 200
  } catch { return $false }
}

if (Test-CdpPort -P $Port) {
  Write-Host "CDP already listening on port $Port." -ForegroundColor Green
  Write-Host "Attach with CDP_URL=http://127.0.0.1:$Port" -ForegroundColor DarkGray
  exit 0
}

$chrome = @(
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
  "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
  "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $chrome) {
  Write-Error "Could not find Chrome or Edge. Install Chrome, or pass a browser path manually."
}

if ($UseDefaultProfile) {
  $profileArg = "--profile-directory=Default"
  Write-Host "WARNING: using your default Chrome profile." -ForegroundColor Yellow
} else {
  $prof = Join-Path $root $ProfileDir
  New-Item -ItemType Directory -Force -Path $prof | Out-Null
  $profileArg = "--user-data-dir=$prof"
  Write-Host "Profile dir: $prof" -ForegroundColor DarkGray
}

$args = @(
  "--remote-debugging-port=$Port"
  $profileArg
  "--no-first-run"
  "--no-default-browser-check"
  "--disable-blink-features=AutomationControlled"
  "https://www.instagram.com/"
)

Write-Host "Launching: $chrome" -ForegroundColor Cyan
Start-Process -FilePath $chrome -ArgumentList $args | Out-Null

for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Milliseconds 500
  if (Test-CdpPort -P $Port) {
    Write-Host "CDP ready at http://127.0.0.1:$Port" -ForegroundColor Green
    Write-Host "Log into Instagram in the window that just opened, then run:" -ForegroundColor Yellow
    Write-Host "  .\.venv\Scripts\python.exe scripts\smoke_browser.py" -ForegroundColor DarkGray
    exit 0
  }
}

Write-Error "Chrome launched but CDP did not come up on port $Port after 15s."
