#!/bin/bash
# deploy-prod.sh — AI Studio Test→Prod Deploy mit Verifikation + Rollback
# Usage: cd AI-Studio && bash deploy-prod.sh
set -euo pipefail

ENV_FILE=".env.prod"
PROJECT="aistudio-prod"

echo "=== 1. Pre-Flight: Compose Config & Pflicht-Vars ==="
set -a; source "$ENV_FILE"; set +a
docker compose -p "$PROJECT" --env-file "$ENV_FILE" config > /dev/null
echo "Compose Config & Pflicht-Vars valide ✓"

echo "=== 2. Backup aktuelles Image für Rollback ==="
docker tag "${PROJECT}-aistudio-prod:latest" "${PROJECT}-aistudio-prod:rollback" 2>/dev/null || true

echo "=== 3. Sync Code test/ → prod/ (nur app/, nicht docker-compose/.env) ==="
cp -rf test/app/backend/*.py prod/app/backend/
cp -rf test/app/backend/routers/ prod/app/backend/routers/
cp -rf test/app/backend/generators/ prod/app/backend/generators/
cp -rf test/app/backend/migrations/ prod/app/backend/migrations/
cp -rf test/app/backend/wheels/ prod/app/backend/wheels/
cp -rf test/app/frontend/src/* prod/app/frontend/src/
cp -f test/app/frontend/package.json prod/app/frontend/package.json
cp -f test/app/Dockerfile prod/app/Dockerfile
cp -f test/app/backend/requirements.txt prod/app/backend/requirements.txt
echo "Code sync test→prod ✓"

echo "=== 4. Build & Up ==="
docker compose -p "$PROJECT" --env-file "$ENV_FILE" up -d --build

echo "=== 5. Health Check ==="
sleep 15
curl -sf http://127.0.0.1:8080/api/health > /dev/null || {
  echo "AI Studio nicht healthy — starte Rollback..."
  docker tag "${PROJECT}-aistudio-prod:rollback" "${PROJECT}-aistudio-prod:latest"
  docker compose -p "$PROJECT" --env-file "$ENV_FILE" up -d --no-build
  exit 1
}
echo "Health OK ✓"

echo "=== 6. OIDC Verify ==="
OIDC_RESP=$(curl -sf https://idm.julyve.de/.well-known/openid-configuration)
echo "$OIDC_RESP" | grep -q "idm.julyve.de" || { echo "IDM OIDC issuer falsch"; exit 1; }
echo "OIDC issuer → idm.julyve.de ✓"

echo "=== AI STUDIO DEPLOY ERFOLGREICH ==="
