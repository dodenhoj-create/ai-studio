#requires -Version 7
<#
.SYNOPSIS
    KI-Entwicklung: Setup from DockerHub Image (Pull + Run)
.DESCRIPTION
    Pullt das neueste Image von DockerHub und startet den Container.
    Für Deploy auf Ziel-Hosts.
#>

param(
    [string]$ImageName = "juliandodenhoff/aistudio-prod",
    [string]$Version = "latest"
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

function Write-Log {
    param([string]$Message, [string]$Level = "Info")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $colorMap = @{ "Info" = "White"; "Success" = "Green"; "Warning" = "Yellow"; "Error" = "Red" }
    Write-Host "[$timestamp] [$Level] $Message" -ForegroundColor $colorMap[$Level]
}

# ============================================================================
# 0. PRUEFUNGEN
# ============================================================================
if (-not (Test-Path ".env")) {
    Write-Log "Keine .env gefunden! Benoetigt OLLAMA_API_KEY" -Level Error
    pause; exit 1
}

# ============================================================================
# 1. PULL
# ============================================================================
Write-Log "Pull ${ImageName}:${Version}..." -Level Info
docker pull "${ImageName}:${Version}"
if ($LASTEXITCODE -ne 0) { throw "Pull fehlgeschlagen" }

# ============================================================================
# 2. STOP OLD CONTAINER
# ============================================================================
Write-Log "Stoppe alten Container falls vorhanden..." -Level Info
docker stop aistudio-prod 2>$null
docker rm aistudio-prod 2>$null

# ============================================================================
# 3. UP
# ============================================================================
Write-Log "Starte Container..." -Level Info
docker compose -f docker-compose.yml up -d
if ($LASTEXITCODE -ne 0) { throw "Container-Start fehlgeschlagen" }

# ============================================================================
# 4. HEALTH CHECK
# ============================================================================
Write-Log "Warte auf Health-Check..." -Level Info
$healthy = $false
for ($i = 0; $i -lt 10; $i++) {
    Start-Sleep -Seconds 3
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/health" -TimeoutSec 5
        if ($resp.status -eq "ok") {
            $healthy = $true
            Write-Log "Health-Check OK: $($resp.status), Modell: $($resp.modell)" -Level Success
            break
        }
    } catch {
        Write-Log "Warte... (Versuch $($i+1)/10)" -Level Info
    }
}
if (-not $healthy) {
    Write-Log "Health-Check fehlgeschlagen nach 30s" -Level Error
    Write-Log "Pruefe Logs: docker logs aistudio-prod" -Level Warning
    pause; exit 1
}

# ============================================================================
# 5. ABSCHLUSS
# ============================================================================
Write-Log "KI-Entwicklung laeuft auf http://127.0.0.1:8080" -Level Success
Write-Log "Container: aistudio-prod (shared-ai-net)" -Level Info
Write-Log "Cloudflare Tunnel: ki-entwicklung.julyve.de -> http://aistudio-prod:80" -Level Info