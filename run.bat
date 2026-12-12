@echo off
cd /d "%~dp0"
if exist "dist\RoBoRemotePC.exe" (
  "dist\RoBoRemotePC.exe"
) else (
  where py >nul 2>nul
  if errorlevel 1 (
    python -c "import PIL" || python -m pip install "Pillow>=12,<13"
    python agent.py
  ) else (
    py -3 -c "import PIL" || py -3 -m pip install "Pillow>=12,<13"
    py -3 agent.py
  )
)
if errorlevel 1 pause
