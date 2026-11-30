#!/usr/bin/env bash
# julyve_pii: dockerisierter Wheel-Build (Muster: rust-graph-engine / rust-mcp-server).
#
# Nutzt das offizielle maturin-Image (Rust + Python in einem Container) und
# baut ein abi3-Wheel (cp39-abi3) — läuft im Container (python:3.11-slim)
# und auf dem Host (Python 3.9+). Keine Rust-Installation auf dem Host nötig.
#
# Lauf:  bash rust-pii-scrubber/build-wheel.sh
set -euo pipefail
cd "$(dirname "$0")"

OUT="$(pwd)/wheels"
mkdir -p "$OUT"

echo "[i] Build Wheel (abi3) via ghcr.io/pyo3/maturin..."
# CARGO_HOME als Named Volume: Crates werden zwischen Builds nicht neu geladen.
docker run --rm \
  -v "$(pwd):/io" \
  -v julyve_pii_cargo_home:/cargo-home \
  -e CARGO_HOME=/cargo-home \
  -e CARGO_TARGET_DIR=/io/target \
  ghcr.io/pyo3/maturin:latest build --release --features pyo3 --out /io/wheels

WHEEL=$(ls -t "$OUT"/julyve_pii-*.whl 2>/dev/null | head -1 || true)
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
import julyve_pii as jp

# Roundtrips (Akzeptanzkriterien):
m = jp.PiiMap(['Max Müller'])
out = m.scrub('Max Müller schreibt von max@x.de und ruft +49 170 1234567 an, seit 2023')
assert 'Max Müller' not in out and 'max@x.de' not in out and '1234567' not in out
assert '<PERSON_01>' in out and '<EMAIL_01>' in out and '2023' in out
assert m.rehydrate(out) == 'Max Müller schreibt von max@x.de und ruft +49 170 1234567 an, seit 2023'

m2 = jp.PiiMap()
s = m2.scrub('sk-aaaaaaaaaaaaaaaa und AKIAIOSFODNN7EXAMPLE und key=jve_pat_x1y2z3w4v5')
assert 'sk-aa' not in s and 'AKIA' not in s and 'jve_pat_x1' not in s
assert m2.rehydrate(s) == s  # Secrets kommen nie zurück

print('Smoke-Test OK: julyve_pii', jp.__version__)
PY
"
echo "[+] Fertig."
