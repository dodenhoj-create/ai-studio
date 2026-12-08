#requires -Version 7
<#
.SYNOPSIS
    KI-Entwicklung: Build + Push zu DockerHub
.DESCRIPTION
    Baut das Multi-Stage Image (Frontend + Backend) und pusht es zu DockerHub.
    Startet KEINE Container lokal — das ist Aufgabe von setup-from-image.ps1.
    Nutzt docker-compose.build.yml.
.PARAMETER Version
    Version-Tag fuer das Image (Default: YYYY.MM.DD)
.PARAMETER ImageName
    Docker-Image-Name (Default: juliandodenhoff/aistudio-prod)
.PARAMETER PushLatest
    Latest-Tag pushen (Default: $true)
.PARAMETER PushVersion
    Versions-Tag pushen (Default: $true)
.PARAMETER MaxRetries
    Maximale Retry-Versuche (Default: 3)
.PARAMETER BuildLogDir
    Verzeichnis fuer Build-Logs (Default: ./logs/build)
#>

param(
    [string]$Version = (Get-Date -Format "yyyy.MM.dd"),
    [string]$ImageName = "juliandodenhoff/aistudio-prod",
    [switch]$PushLatest = $true,
    [switch]$PushVersion = $true,
    [int]$MaxRetries = 3,
    [string]$BuildLogDir = (Join-Path $PSScriptRoot "logs" "build")
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$StartTime = Get-Date
$BuildId = $StartTime.ToString("yyyyMMdd-HHmmss")
$LogFile = Join-Path $BuildLogDir "build-$BuildId.log"

if (-not (Test-Path $BuildLogDir)) {
    New-Item -ItemType Directory -Path $BuildLogDir -Force | Out-Null
}

function Write-Log {
    param(
        [Parameter(Mandatory)]
        [string]$Message,
        [ValidateSet("Info", "Success", "Warning", "Error", "Fatal")]
        [string]$Level = "Info"
    )
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $colorMap = @{ "Info" = "White"; "Success" = "Green"; "Warning" = "Yellow"; "Error" = "Red"; "Fatal" = "Magenta" }
    $logEntry = "[$timestamp] [$Level] $Message"
    Add-Content -Path $LogFile -Value $logEntry -ErrorAction SilentlyContinue
    Write-Host $logEntry -ForegroundColor $colorMap[$Level]
}

function Invoke-WithRetry {
    param(
        [Parameter(Mandatory)]
        [string]$Activity,
        [Parameter(Mandatory)]
        [scriptblock]$ScriptBlock,
        [int]$MaxAttempts = 3,
        [int]$InitialDelaySeconds = 5
    )
    $delay = $InitialDelaySeconds
    for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
        Write-Log "[$Activity] Versuch $attempt von $MaxAttempts..." -Level Info
        try {
            & $ScriptBlock
            if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq $null) {
                Write-Log "[$Activity] Erfolg nach $attempt Versuch(en)" -Level Success
                return
            }
            throw "Exit-Code: $LASTEXITCODE"
        } catch {
            Write-Log "[$Activity] Fehler bei Versuch $attempt`: $_" -Level Error
            if ($attempt -lt $MaxAttempts) {
                Write-Log "[$Activity] Warte $delay Sekunden vor Retry..." -Level Warning
                Start-Sleep -Seconds $delay
                $delay = [int]($delay * 1.5)
            }
        }
    }
    Write-Log "[$Activity] Nach $MaxAttempts Versuchen abgebrochen" -Level Fatal
    throw "Build fehlgeschlagen: $Activity"
}

# ============================================================================
# 0. PRUEFUNGEN
# ============================================================================
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  KI-Entwicklung: Build + Push" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Image: $ImageName" -ForegroundColor Gray
Write-Host " Version: $Version" -ForegroundColor Gray
Write-Host " Compose-File: docker-compose.build.yml" -ForegroundColor Gray
Write-Host ""

if (-not (Test-Path "docker-compose.build.yml")) {
    Write-Log "Keine docker-compose.build.yml gefunden!" -Level Fatal
    pause; exit 1
}

if (-not (Test-Path ".env")) {
    Write-Log "Keine .env gefunden! Benoetigt OLLAMA_API_KEY" -Level Fatal
    pause; exit 1
}

# ============================================================================
# 1. BUILD
# ============================================================================
Write-Log "Starte Docker Build (Multi-Stage: Frontend + Backend)..." -Level Info

Invoke-WithRetry -Activity "Docker Build" -MaxAttempts $MaxRetries -ScriptBlock {
    docker compose -f docker-compose.build.yml build --no-cache aistudio-prod
}

# ============================================================================
# 2. TAG VERSION
# ============================================================================
if ($PushVersion) {
    Write-Log "Tagge Version $Version..." -Level Info
    docker tag "${ImageName}:latest" "${ImageName}:${Version}"
    if ($LASTEXITCODE -ne 0) { throw "Tag fehlgeschlagen" }
}

# ============================================================================
# 3. PUSH
# ============================================================================
if ($PushLatest) {
    Invoke-WithRetry -Activity "Push Latest" -MaxAttempts $MaxRetries -ScriptBlock {
        docker push "${ImageName}:latest"
    }
}

if ($PushVersion) {
    Invoke-WithRetry -Activity "Push Version" -MaxAttempts $MaxRetries -ScriptBlock {
        docker push "${ImageName}:${Version}"
    }
}

# ============================================================================
# 4. ABSCHLUSS
# ============================================================================
$Duration = (Get-Date) - $StartTime
Write-Log "Build + Push erfolgreich in $([int]$Duration.TotalMinutes) Min $([int]$Duration.Seconds) Sek" -Level Success
Write-Log "Image: ${ImageName}:latest + ${ImageName}:${Version}" -Level Info
Write-Log "Logs: $LogFile" -Level Info