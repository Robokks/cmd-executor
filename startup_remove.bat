@echo off
powershell -NoProfile -Command "$p=Join-Path ([Environment]::GetFolderPath('Startup')) 'RoBoRemotePC.lnk'; if(Test-Path $p){Remove-Item -LiteralPath $p}"
pause
