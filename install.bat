@echo off
setlocal
title TypeFix Installer

set "APP_DIR=%LOCALAPPDATA%\TypeFix"
set "SRC_DIR=%~dp0"

echo ============================================
echo   Installing TypeFix to %APP_DIR%
echo ============================================
echo.

where py >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [ERROR] Python 3.10+ was not found on PATH.
        echo Install Python from https://www.python.org/downloads/ and try again.
        pause
        exit /b 1
    )
)

if not exist "%APP_DIR%" mkdir "%APP_DIR%"
copy /Y "%SRC_DIR%typefix.py" "%APP_DIR%\typefix.py" >nul

echo [1/4] Creating isolated Python virtual environment...
%PY_CMD% -m venv "%APP_DIR%\venv"
if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)

echo [2/4] Installing dependencies...
"%APP_DIR%\venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
"%APP_DIR%\venv\Scripts\python.exe" -m pip install -r "%SRC_DIR%requirements.txt" --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install Python dependencies.
    pause
    exit /b 1
)

echo [3/4] Generating icon and Windows Startup / Start Menu shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$appDir = $env:LOCALAPPDATA + '\TypeFix';" ^
  "$python = $appDir + '\venv\Scripts\python.exe';" ^
  "$pythonw = $appDir + '\venv\Scripts\pythonw.exe';" ^
  "$script = $appDir + '\typefix.py';" ^
  "$ico = $appDir + '\typefix.ico';" ^
  "& $python -c \"import sys; sys.path.insert(0, r'$appDir'); import typefix; typefix.make_tray_icon('active').save(r'$ico', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64)])\";" ^
  "$shell = New-Object -ComObject WScript.Shell;" ^
  "foreach ($dir in @([Environment]::GetFolderPath('Startup'), [Environment]::GetFolderPath('Programs'))) {" ^
  "  $s = $shell.CreateShortcut((Join-Path $dir 'TypeFix.lnk'));" ^
  "  $s.TargetPath = $pythonw;" ^
  "  $s.Arguments = '\"' + $script + '\"';" ^
  "  $s.WorkingDirectory = $appDir;" ^
  "  $s.IconLocation = $ico;" ^
  "  $s.Description = 'TypeFix System-Wide Spelling & Grammar Auto-Correct';" ^
  "  $s.Save();" ^
  "}"

echo [4/4] Launching TypeFix in your system tray...
start "" "%APP_DIR%\venv\Scripts\pythonw.exe" "%APP_DIR%\typefix.py"

echo.
echo [DONE] TypeFix is installed and running in your system tray!
echo Press Ctrl+Alt+G anywhere to fix grammar, or right-click the green A icon.
pause
