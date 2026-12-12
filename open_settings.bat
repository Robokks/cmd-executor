@echo off
if not exist "%LOCALAPPDATA%\RoBoRemotePC\config.json" (
  echo Run the agent once to create settings.
  pause
  exit /b 1
)
notepad "%LOCALAPPDATA%\RoBoRemotePC\config.json"
