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

:: Check PowerShell 7
pwsh -Command "Write-Host 'PS7 OK'" >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] PowerShell 7 not found!
    echo     Download from: https://github.com/PowerShell/PowerShell/releases
    pause
    exit /b 1
)

echo [i] KI-Entwicklung: Build + Push
echo [i] Starting setup-and-push.ps1...
echo.

pwsh -NoProfile -ExecutionPolicy Bypass -File "setup-and-push.ps1" %*
if %errorlevel% neq 0 (
    echo.
    echo [!] Build failed! Check output above.
    pause
    exit /b 1
)

echo.
echo [i] Build + Push successful!
pause