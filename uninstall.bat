@echo off
setlocal
title TypeFix Uninstaller

set "APP_DIR=%LOCALAPPDATA%\TypeFix"

echo Stopping TypeFix...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name = 'pythonw.exe'\" | Where-Object { $_.CommandLine -like '*typefix.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Removing Start Menu and Startup shortcuts...
del /F /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\TypeFix.lnk" 2>nul
del /F /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\TypeFix.lnk" 2>nul

echo Removing %APP_DIR%...
if exist "%APP_DIR%" rmdir /S /Q "%APP_DIR%"

echo.
echo TypeFix has been completely uninstalled.
pause
