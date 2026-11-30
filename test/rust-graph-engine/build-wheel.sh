#!/usr/bin/env bash
# Rust-Graph-Engine: dockerisierter Wheel-Build.
#
# Nutzt das offizielle maturin-Image (Rust + Python in einem Container) und
# baut ein abi3-Wheel (cp39-abi3) — laeuft im Container (python:3.11-slim)
# und auf dem Host (Python 3.9+). Keine Rust-Installation auf dem Host noetig.
#
# Lauf:  bash rust-graph-engine/build-wheel.sh
set -euo pipefail
cd "$(dirname "$0")"

OUT="$(pwd)/wheels"
mkdir -p "$OUT"

echo "[i] Build python:3.11-slim Wheel (abi3) via ghcr.io/pyo3/maturin..."
docker run --rm \
  -v "$(pwd):/io" \
  ghcr.io/pyo3/maturin:latest build --release --features pyo3 --out /io/wheels

WHEEL=$(ls -t "$OUT"/julyve_graph-*.whl 2>/dev/null | head -1 || true)
if [ -z "$WHEEL" ]; then
  echo "[!] Kein Wheel erzeugt!" >&2
  exit 1
fi

echo "[i] Wheel gebaut: $WHEEL"

# 2) Wheel ins Backend-Verzeichnis kopieren (wird ins App-Image gebacken).
cp -f "$WHEEL" ../app/backend/wheels/
echo "[i] Kopiert nach ../app/backend/wheels/ ($(basename "$WHEEL"))"

# 3) Smoke-Test im Ziel-Container-Image (python:3.11-slim).
docker run --rm \
  -v "$(pwd)/../app/backend/wheels:/w:ro" \
  python:3.11-slim sh -c "
    pip install --no-cache-dir -q /w/$(basename "$WHEEL") && \
    python - <<'PY'
import julyve_graph as jg
r = jg.blast_radius([('a','b'),('b','c'),('c','d')], 'a', 6, ['e1','e2','e3'])
assert r['affected_count'] == 3, r
assert r['items'][0]['via'] == ['e1'], r
s = jg.GraphStore([('a','b'),('b','c')], None)
assert s.blast_radius('a', 0)['affected_count'] == 2
print('Smoke-Test OK:', r)
PY
"
echo "[+] Fertig."
