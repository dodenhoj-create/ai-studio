#!/usr/bin/env bash
# Rust-ltree-Engine: dockerisierter Wheel-Build.
#
# Nutzt das offizielle maturin-Image (Rust + Python in einem Container) und
# baut ein abi3-Wheel (cp39-abi3) — laeuft im App-Container (python:3.11) und
# auf dem Host. Keine Rust-Installation auf dem Host noetig.
#
# Lauf:  bash rust-ltree-engine/build-wheel.sh
set -euo pipefail
cd "$(dirname "$0")"

OUT="$(pwd)/wheels"
mkdir -p "$OUT"

echo "[i] Build Wheel (abi3) via ghcr.io/pyo3/maturin... (mit cargo-Tests)"
# Tests laufen im selben Container-Image vor dem Wheel-Build (Gate).
docker run --rm --entrypoint bash \
  -v "$(pwd -W 2>/dev/null || pwd):/io" -w /io \
  ghcr.io/pyo3/maturin:latest -c "cargo test 2>&1 | tail -4" \
  || { echo "[!] cargo-Tests fehlgeschlagen — kein Wheel-Build." >&2; exit 1; }

docker run --rm \
  -v "$(pwd -W 2>/dev/null || pwd):/io" \
  ghcr.io/pyo3/maturin:latest build --release --features pyo3 --out /io/wheels

WHEEL=$(ls -t "$OUT"/julyve_ltree-*.whl 2>/dev/null | head -1 || true)
if [ -z "$WHEEL" ]; then
  echo "[!] Kein Wheel erzeugt!" >&2
  exit 1
fi

echo "[i] Wheel gebaut: $WHEEL"

# 2) Wheel ins Backend-Verzeichnis kopieren (wird ins App-Image gebacken).
cp -f "$WHEEL" ../app/backend/wheels/
echo "[i] Kopiert nach ../app/backend/wheels/ ($(basename "$WHEEL"))"

# 3) Smoke-Test im Ziel-Image (python:3.11-slim).
docker run --rm \
  -v "$(pwd)/../app/backend/wheels:/w:ro" \
  python:3.11-slim sh -c "
    pip install --no-cache-dir -q /w/$(basename "$WHEEL") && \
    python - <<'PY'
import julyve_ltree as lt
assert lt.engine_version() == '1.0.0', lt.engine_version()
paths = ['root', 'root.a', 'root.a.b', 'root.a.b.c', 'anderes']
r = lt.subtree(paths, 'root.a')
assert r['count'] == 3, r
assert r['indices'] == [1, 2, 3], r
assert r['rel_depths'] == [0, 1, 2], r
assert lt.lca('r.a.b', 'r.a.x') == 'r.a'
assert lt.is_descendant('a.b.c', 'a.b') is True
assert lt.is_descendant('a.b.c', 'a.b.c') is True  # SQL-<@: selbst zählt
d = lt.depth_sort(paths)
assert d['items'] == ['anderes', 'root', 'root.a', 'root.a.b', 'root.a.b.c'], d['items']
assert d['depths'] == [1, 1, 2, 3, 4], d['depths']
assert d['orig_indices'] == [4, 0, 1, 2, 3], d['orig_indices']
a = lt.ancestors(paths, 'root.a.b.c')
assert a['texts'] == ['root', 'root.a', 'root.a.b'], a
assert a['indices'][0] == [0] and a['indices'][1] == [1] and a['indices'][2] == [2], a['indices']
s = lt.LtreeStore(paths)
sj = lt.subtree_json(paths, 'root')
assert sj.index('"count"') > 0
assert s.stats() == (5, 5, 5, 5, 3), s.stats()
rj = s.subtree_json('root')
import json as _j
pars = _j.loads(rj)
assert pars['count'] == 4 and pars['indices'] == [0, 1, 2, 3], pars
print('Smoke-Test OK:', r)
PY
"
echo "[+] Fertig."
