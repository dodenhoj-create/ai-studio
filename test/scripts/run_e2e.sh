#!/usr/bin/env bash
# scripts/run_e2e.sh
# LeanAI v006 E2E Orchestrator (Phase 1 MVP)
#
# Ablauf:
#   1. Prod-Guard:   Abbruch wenn Ziel-URL Port :8080 oder 'prod' enthaelt
#   2. Clone:        SQL-Skript kopiert Golden Master -> ws_e2e_sandbox
#   3. Playwright:   npx playwright test --reporter=json (0 LLM Tokens)
#   4. Cleanup:      trap EXIT/ERR/INT/TERM -> DROP SCHEMA ws_e2e_sandbox CASCADE
#
# Aufruf (vom Repo-Root):
#   bash scripts/run_e2e.sh
#
# Optionale Umgebungsvariablen:
#   E2E_BASE_URL       (default: http://localhost:8081)
#   E2E_WORKSPACE_ID   (default: 00000000-0000-0000-0000-000000000001)
#   E2E_USER_EMAIL     (default: admin@test.com)
#   E2E_USER_PASSWORD  (default: test123)
#   E2E_GREP           (z.B. "01_auth_search" um nur eine Journey zu laufen)

set -euo pipefail

# ------------------------------------------------------------------ Konfiguration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
E2E_DIR="${REPO_ROOT}/e2e"
RESULTS_DIR="${E2E_DIR}/results"
REPORT_FILE="${RESULTS_DIR}/latest_report.json"
SANDBOX_SCHEMA="ws_e2e_sandbox"

TARGET_URL="${E2E_BASE_URL:-http://localhost:8081}"
DB_CONTAINER="postgres_db"
DB_NAME="postgresdb_prod"
DB_USER="postgres"

# ------------------------------------------------------------------ Prod-Guard (Schicht 1)
# Hart abbrechen, wenn die Ziel-URL Port :8080 oder das Wort 'prod' enthaelt.
# Der Test-Container laeuft auf :8081.
if echo "${TARGET_URL}" | grep -qiE '(:8080|prod)'; then
  echo "[E2E] FATAL: Ziel-URL '${TARGET_URL}' enthaelt :8080 oder 'prod'." >&2
  echo "[E2E] Abbruch (Exit 99). Niemals gegen Production laufen!" >&2
  exit 99
fi

echo "[E2E] Prod-Guard bestanden: Ziel=${TARGET_URL}"

# ------------------------------------------------------------------ Cleanup-Trap (Schicht 3)
cleanup() {
  local exit_code=$?
  echo ""
  echo "[E2E] Starte Auto-Cleanup (DROP SCHEMA ${SANDBOX_SCHEMA} CASCADE)..."
  docker exec -i "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${DB_NAME}" \
    -c "DROP SCHEMA IF EXISTS ${SANDBOX_SCHEMA} CASCADE;" >/dev/null 2>&1 || true
  echo "[E2E] Cleanup abgeschlossen. Keine Testdaten verblieben."
  # Exit-Code des urspruenglichen Kommandos weitergeben
  exit "${exit_code}"
}
trap cleanup EXIT ERR INT TERM

# ------------------------------------------------------------------ 1. Clone Golden Master
echo "[E2E] 1/3 Klone Golden Master in isoliertes Schema ${SANDBOX_SCHEMA}..."
mkdir -p "${RESULTS_DIR}"

# Docker exec auf Windows/MSYS benoetigt -i fuer stdin
docker exec -i "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${DB_NAME}" \
  < "${E2E_DIR}/sql/clone_sandbox.sql"

# Verifiziere Node-Count
NODE_COUNT=$(docker exec -i "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${DB_NAME}" \
  -t -A -c "SELECT count(*) FROM ${SANDBOX_SCHEMA}.architecture_nodes;" 2>/dev/null || echo "0")
echo "[E2E] Sandbox bereit: ${NODE_COUNT} Nodes kopiert."

if [ "${NODE_COUNT}" -lt 10000 ]; then
  echo "[E2E] WARNUNG: Erwartete ~14.486 Nodes, aber nur ${NODE_COUNT} gefunden." >&2
fi

# ------------------------------------------------------------------ 2. Playwright-Lauf
echo "[E2E] 2/3 Starte deterministischen Playwright-Lauf (0 Tokens)..."
echo "[E2E]    BaseURL=${TARGET_URL}"
echo "[E2E]    Workspace=${E2E_WORKSPACE_ID:-00000000-0000-0000-0000-000000000001}"

PW_GREP="${E2E_GREP:-}"
if [ -n "${PW_GREP}" ]; then
  echo "[E2E]    Grep=${PW_GREP}"
fi

# Playwright ausfuehren; Exit-Code merken, aber trotzdem Cleanup laufen lassen
set +e
cd "${E2E_DIR}"
E2E_BASE_URL="${TARGET_URL}" \
E2E_WORKSPACE_ID="${E2E_WORKSPACE_ID:-00000000-0000-0000-0000-000000000001}" \
E2E_USER_EMAIL="${E2E_USER_EMAIL:-admin@test.com}" \
E2E_USER_PASSWORD="${E2E_USER_PASSWORD:-test123}" \
  npx playwright test --config=playwright.config.ts --reporter=json ${PW_GREP:+--grep="${PW_GREP}"} > "${REPORT_FILE}" 2>&1
PW_EXIT=$?
set -e

echo "[E2E] Playwright abgeschlossen (Exit=${PW_EXIT}). Report: ${REPORT_FILE}"

# ------------------------------------------------------------------ 3. Kurz-Summary ausgeben
if [ -f "${REPORT_FILE}" ]; then
  echo ""
  echo "[E2E] 3/3 Kurz-Summary:"
  if command -v node >/dev/null 2>&1; then
    SUMMARY_JS="${RESULTS_DIR}/_summary.js"
    cat > "${SUMMARY_JS}" <<'EOF'
const fs = require('fs');
const filePath = process.argv[2];
try {
  const r = JSON.parse(fs.readFileSync(filePath, 'utf8'));
  const stats = r.stats || {};
  const total = stats.expected ?? 0;
  const unexpected = stats.unexpected ?? 0;
  const skipped = stats.skipped ?? 0;
  const flaky = stats.flaky ?? 0;
  const duration = stats.duration ? Math.round(stats.duration/1000) + 's' : '?';
  let failed = 0, expectedFailures = 0;
  function walk(suites) {
    for (const s of suites || []) {
      for (const t of s.tests || []) {
        if (t.status === 'failed') {
          if (t.expected === false) failed++;
          else expectedFailures++;
        }
      }
      walk(s.suites);
    }
  }
  walk(r.suites || []);
  console.log('    Tests: ' + total + ' | Pass: ' + (total - unexpected - skipped) + ' | Fail: ' + unexpected + ' | Known-Bugs: ' + expectedFailures + ' | Flaky: ' + flaky + ' | Duration: ' + duration);
  if (unexpected > 0) {
    console.log('    FEHLER: Es gibt nicht-erwartete Fehlschlaege!');
    process.exit(1);
  }
} catch(e) { console.log('    (Parse fehlgeschlagen: ' + e.message + ')'); }
EOF
    # MSYS-Pfade koennen von Windows-nativen Tools wie node nicht direkt
    # gelesen werden — konvertiere nach C:/...-Stil via cygpath.
    SUMMARY_JS_NATIVE=$(cygpath -w "${SUMMARY_JS}" 2>/dev/null || echo "${SUMMARY_JS}")
    REPORT_FILE_NATIVE=$(cygpath -w "${REPORT_FILE}" 2>/dev/null || echo "${REPORT_FILE}")
    node "${SUMMARY_JS_NATIVE}" "${REPORT_FILE_NATIVE}" || true
    rm -f "${SUMMARY_JS}"
  fi
fi

echo ""
exit "${PW_EXIT}"
