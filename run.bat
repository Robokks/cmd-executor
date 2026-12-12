@echo off
cd /d "%~dp0"
if exist "dist\RoBoRemotePC.exe" (
  "dist\RoBoRemotePC.exe"
) else (
  where py >nul 2>nul
  if errorlevel 1 (
    python agent.py
  ) else (
    py -3 agent.py
  )
)
if errorlevel 1 pause
