@echo off
setlocal
echo Launching AiP Clinical Studio Installer...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-AiP.ps1" %*
if %errorlevel% neq 0 (
    echo.
    echo Installation failed with exit code %errorlevel%.
    pause
    exit /b %errorlevel%
)
echo.
pause
