@echo off
chcp 65001 > nul
cd /d "%~dp0"

:: Check Docker
docker info >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] Docker Desktop not running! Please start it first.
    pause
    exit /b 1
)

echo [i] KI-Entwicklung: Setup from Image
echo [i] Pulling latest image and starting container...
echo.

pwsh -NoProfile -ExecutionPolicy Bypass -File "setup-from-image.ps1" %*
if %errorlevel% neq 0 (
    echo.
    echo [!] Setup failed! Check output above.
    pause
    exit /b 1
)

echo.
echo [i] Setup successful!
echo [i] Container running on http://127.0.0.1:8080
pause