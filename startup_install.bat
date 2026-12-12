@echo off
setlocal
cd /d "%~dp0"
if not exist "%CD%\dist\RoBoRemotePC.exe" (
  echo Build the EXE first.
  pause
  exit /b 1
)
set "ROBO_EXE=%CD%\dist\RoBoRemotePC.exe"
powershell -NoProfile -Command "$s=New-Object -ComObject WScript.Shell; $p=Join-Path ([Environment]::GetFolderPath('Startup')) 'RoBoRemotePC.lnk'; $l=$s.CreateShortcut($p); $l.TargetPath=$env:ROBO_EXE; $l.WorkingDirectory=Split-Path $env:ROBO_EXE; $l.Save()"
if errorlevel 1 (echo Failed to create startup shortcut.) else (echo Startup shortcut created for your Windows user.)
pause
