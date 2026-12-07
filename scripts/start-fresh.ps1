<#
.SYNOPSIS
  One-click launcher: frees the port, then runs the app on it.

DESCRIPTION
  Whatever is holding the port is stopped first, so a stale or half-dead
  server can never block the launch. Then the built UI is served by FastAPI
  on that single port, and the browser is opened for you.

  Prefer to double-click:  "Start Outreach.cmd" in the project root.

.EXAMPLE
  .\scripts\start-fresh.ps1

.EXAMPLE
  .\scripts\start-fresh.ps1 -Port 8100 -Rebuild
#>
[CmdletBinding()]
param(
  # Leave empty to use API_PORT from .env (falling back to 8000).
  [int]$Port = 0,
  # Force a fresh UI build before serving.
  [switch]$Rebuild,
  # Don't open the dashboard in the browser.
  [switch]$NoBrowser,
  # Don't start the Chrome window the agent drives.
  [switch]$NoChrome
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Say  { param($m, $c = "Cyan") Write-Host "  $m" -ForegroundColor $c }
function Rule { Write-Host ("  " + ("-" * 62)) -ForegroundColor DarkGray }

function Read-EnvValue {
  param([string]$Key)
  $file = Join-Path $root ".env"
  if (-not (Test-Path $file)) { return $null }
  foreach ($line in Get-Content $file) {
    if ($line -match "^\s*$([regex]::Escape($Key))\s*=\s*(.+?)\s*$") {
      return $Matches[1].Trim().Trim('"').Trim("'")
    }
  }
  return $null
}

# --- resolve the port -------------------------------------------------------
if ($Port -le 0) {
  $fromEnv = Read-EnvValue "API_PORT"
  $parsed = 0
  if ($fromEnv -and [int]::TryParse($fromEnv, [ref]$parsed) -and $parsed -gt 0) {
    $Port = $parsed
  } else {
    $Port = 8000
  }
}
$hostAddr = Read-EnvValue "API_HOST"
if (-not $hostAddr) { $hostAddr = "127.0.0.1" }
$url = "http://{0}:{1}" -f $hostAddr, $Port

try { $Host.UI.RawUI.WindowTitle = "Outreach - port $Port" } catch { }

Write-Host ""
Write-Host "  OUTREACH" -ForegroundColor White -NoNewline
Write-Host "  launcher" -ForegroundColor DarkGray
Rule
Say "project  $root" DarkGray
Say "port     $Port" DarkGray
Rule

# --- 1. take the port back --------------------------------------------------
function Get-PortOwners {
  param([int]$P)
  @(
    Get-NetTCPConnection -LocalPort $P -ErrorAction SilentlyContinue |
      Where-Object { $_.State -eq "Listen" } |
      Select-Object -ExpandProperty OwningProcess -Unique |
      Where-Object { $_ -and $_ -ne 0 }
  )
}

function Stop-Tree {
  param([int]$ProcessId)
  try {
    $kids = Get-CimInstance Win32_Process -Filter "ParentProcessId=$ProcessId" -ErrorAction SilentlyContinue
    foreach ($k in $kids) { Stop-Tree -ProcessId ([int]$k.ProcessId) }
  } catch { }
  try { Stop-Process -Id $ProcessId -Force -ErrorAction Stop } catch { }
}

function Test-PortFree {
  param([int]$P)
  $listener = $null
  try {
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $P)
    $listener.Start()
    return $true
  } catch {
    return $false
  } finally {
    if ($listener) { try { $listener.Stop() } catch { } }
  }
}

Say "checking port $Port ..." DarkGray
$blocked = @()

for ($attempt = 1; $attempt -le 2; $attempt++) {
  $owners = Get-PortOwners -P $Port
  if (-not $owners -or $owners.Count -eq 0) { break }

  foreach ($procId in $owners) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue
    $name = if ($proc) { $proc.Name } else { "unknown" }

    if ($procId -eq 4 -or $name -eq "System") {
      $blocked += "Windows itself (PID 4) is holding port $Port - that is not killable."
      continue
    }

    Say "port $Port busy -> stopping $name (PID $procId)" Yellow
    Stop-Tree -ProcessId $procId

    # Wait for the socket to actually drop (children can re-bind for a moment).
    for ($i = 0; $i -lt 20; $i++) {
      if (Test-PortFree -P $Port) { break }
      Start-Sleep -Milliseconds 250
    }
  }
}

$owners = Get-PortOwners -P $Port
if ($owners -and $owners.Count -gt 0) {
  $still = ($owners | ForEach-Object {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$_" -ErrorAction SilentlyContinue
    if ($p) { "$($p.Name) (PID $_)" } else { "PID $_" }
  }) -join ", "
  $blocked += "Port $Port is still held by $still."
}

if ($blocked.Count -gt 0) {
  Write-Host ""
  foreach ($b in $blocked) { Say $b Red }
  Say "Close that program (or pick another port with -Port) and run this again." DarkGray
  Write-Host ""
  exit 1
}
Say "port $Port free" Green

# --- 2. environment ---------------------------------------------------------
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  Say "No Python environment found at .venv" Red
  Say "Run .\scripts\setup.ps1 once, then launch again." DarkGray
  Write-Host ""
  exit 1
}

$distIndex = Join-Path $root "apps\web\dist\index.html"
if ($Rebuild -or -not (Test-Path $distIndex)) {
  Say "building the dashboard ..." Cyan
  Push-Location (Join-Path $root "apps\web")
  try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "UI build failed." }
  } finally {
    Pop-Location
  }
  Say "dashboard built" Green
}

# --- 3. the Chrome window the agent drives ----------------------------------
# Real runs attach to a debuggable Chrome. Starting it here is what makes this
# a genuine one-click launch: no separate script, no remembering a port.
if (-not $NoChrome) {
  $cdpUrl = Read-EnvValue "CDP_URL"
  if (-not $cdpUrl) { $cdpUrl = "http://127.0.0.1:9222" }
  $cdpPort = 9222
  if ($cdpUrl -match ":(\d+)\s*$") { $cdpPort = [int]$Matches[1] }

  $cdpUp = $false
  try {
    $r = Invoke-WebRequest -Uri "$($cdpUrl.TrimEnd('/'))/json/version" -TimeoutSec 3 -UseBasicParsing
    $cdpUp = ($r.StatusCode -eq 200)
  } catch { $cdpUp = $false }

  if ($cdpUp) {
    Say "chrome   already attached (port $cdpPort)" Green
  } else {
    Say "chrome   starting the agent's browser (port $cdpPort) ..." Cyan
    try {
      # Run it as a child process: launch-chrome.ps1 ends with `exit`, which
      # would otherwise terminate this launcher too.
      $psExe = (Get-Process -Id $PID).Path
      & $psExe -NoProfile -ExecutionPolicy Bypass `
        -File (Join-Path $root "scripts\launch-chrome.ps1") -Port $cdpPort | Out-Null
      if ($LASTEXITCODE -eq 0) { Say "chrome   ready (port $cdpPort)" Green }
      else { Say "chrome   did not open - use Connect browser in the dashboard" Yellow }
    } catch {
      Say "chrome   did not open - use Connect browser in the dashboard" Yellow
    }
  }
}

# --- 4. serve ---------------------------------------------------------------
Rule
Say "OPEN  $url" Green
Say "stop with Ctrl+C, or close this window" DarkGray
Rule
Write-Host ""

if (-not $NoBrowser) {
  Start-Job -ScriptBlock {
    param($U)
    Start-Sleep -Seconds 2
    try { Start-Process $U } catch { }
  } -ArgumentList $url | Out-Null
}

& $python -m uvicorn apps.api.main:app --host $hostAddr --port $Port
exit $LASTEXITCODE
