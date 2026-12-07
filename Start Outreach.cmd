@echo off
setlocal
title Outreach
cd /d "%~dp0"

rem One click: frees the app's port (whatever is holding it), then serves the
rem dashboard on that port and opens the browser.
rem
rem Extra flags are passed straight through, e.g.:
rem   "Start Outreach.cmd" -Port 8100
rem   "Start Outreach.cmd" -Rebuild

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-fresh.ps1" %*
set "rc=%ERRORLEVEL%"

if not "%rc%"=="0" (
  echo.
  echo   Launcher exited with code %rc%.
  echo   Press any key to close this window.
  pause >nul
)

endlocal
