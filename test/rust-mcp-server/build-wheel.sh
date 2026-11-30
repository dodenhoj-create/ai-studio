#!/usr/bin/env bash
# Rust-MCP-Server: dockerisierter Wheel-Build (Muster: rust-graph-engine).
#
# Nutzt das offizielle maturin-Image (Rust + Python in einem Container) und
# baut ein abi3-Wheel (cp39-abi3) — laeuft im Container (python:3.11-slim)
# und auf dem Host (Python 3.9+). Keine Rust-Installation auf dem Host noetig.
#
# Lauf:  bash rust-mcp-server/build-wheel.sh
set -euo pipefail
cd "$(dirname "$0")"

OUT="$(pwd)/wheels"
mkdir -p "$OUT"

echo "[i] Build Wheel (abi3) via ghcr.io/pyo3/maturin..."
# CARGO_HOME als Named Volume: Crates werden zwischen Builds nicht neu geladen.
docker run --rm \
  -v "$(pwd):/io" \
  -v julyve_mcp_cargo_home:/cargo-home \
  -e CARGO_HOME=/cargo-home \
  -e CARGO_TARGET_DIR=/io/target \
  ghcr.io/pyo3/maturin:latest build --release --features pyo3 --out /io/wheels

WHEEL=$(ls -t "$OUT"/julyve_mcp-*.whl 2>/dev/null | head -1 || true)
if [ -z "$WHEEL" ]; then
  echo "[!] Kein Wheel erzeugt!" >&2
  exit 1
fi

echo "[i] Wheel gebaut: $WHEEL"

# Wheel ins Backend-Verzeichnis kopieren (wird ins App-Image gebacken).
cp -f "$WHEEL" ../app/backend/wheels/
echo "[i] Kopiert nach ../app/backend/wheels/ ($(basename "$WHEEL"))"

# Smoke-Test im Ziel-Container-Image (python:3.11-slim).
docker run --rm \
  -v "$(pwd)/../app/backend/wheels:/w:ro" \
  python:3.11-slim sh -c "
    pip install --no-cache-dir -q /w/$(basename "$WHEEL") && \
    python - <<'PY'
import json
import julyve_mcp as jm

# Protokoll: Request-Decodierung
ist_err, frame = jm.decode_request('{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}')
assert ist_err == 0 and json.loads(frame)['method'] == 'tools/list'

# Protokoll: Batch mit ungültigem Eintrag
frames = jm.decode_requests('[{\"jsonrpc\":\"1.0\"},{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"ping\"}]')
assert frames[0][0] == 1 and json.loads(frames[0][1])['error']['code'] == -32600

# Init: Versions-Negotiation
init = json.loads(jm.initialize('2025-03-26'))
assert init['protocolVersion'] == '2025-03-26', init

# Gate: agentic + APPROVED => Draft-Zwang
erlaubt, zu_draft, grund = jm.gate_evaluate(True, 'APPROVED')
assert not erlaubt and zu_draft and 'APPROVED' in grund

# Gate: fail-closed is_agentic
assert jm.is_agentic_from_user('{}') is True
assert jm.is_agentic_from_user('{\"is_agent\": false}') is False

# HTTP-Plan: Notification => 202, SSE-Upgrade-Framing
assert jm.http_plan('application/json', False, None, False, '') == (202, 'application/json', None)
status, ctype, body = jm.http_plan('application/json, text/event-stream', False, None, True, '{\"x\":1}')
assert status == 200 and ctype == 'text/event-stream' and body.startswith('event: message\\ndata: ')

# Draft + Gate-Response Schema
d = json.loads(jm.draft_json('draft-1', 'agent', 'Begr', 'Grund', '{}', '2026-01-01'))
assert d['status'] == 'PENDING' and d['typ'] == 'MCP_MUTATION'
g = json.loads(jm.gate_response_json('node-9', 'draft-1'))
assert g['gate'] == 'ZERO_TRUST_MUTATION'
print('Smoke-Test OK: julyve_mcp', jm.__version__)
PY
"
echo "[+] Fertig."
