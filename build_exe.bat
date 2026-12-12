@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (set "PY=python") else (set "PY=py -3")
%PY% -m venv .buildenv || goto fail
".buildenv\Scripts\python.exe" -m pip install pyinstaller==6.16.0 "Pillow>=12,<13" || goto fail
".buildenv\Scripts\python.exe" -m unittest discover -s tests -v || goto fail
".buildenv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --name RoBoRemotePC --add-data "web;web" agent.py || goto fail
echo EXE: %CD%\dist\RoBoRemotePC.exe
pause
exit /b 0
:fail
echo Build failed. See the error above.
pause
exit /b 1
