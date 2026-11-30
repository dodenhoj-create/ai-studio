"""Benchmark: Python-Referenz-Subtree vs. Rust ltree-Engine (julyve_ltree).

Ehrliche Wall-Clock-Messung (perf_counter, Median/5, kein tracemalloc in den
Zahlen — tracemalloc verfaelscht Python massiv; Memory wird separat
angegeben als Store-Bauzeit + Store-Größen-Proxy via stats()).

Szenarien:
- Synthetische ltree-Hierarchien: 4.383 / 10.000 / 50.000 Knoten,
  Tiefe bis 8, Label-Width 8 (realistische EAM-Verzweigung)
- Root = Store-Wurzel ("alles erreichbar", Worst Case fürs Ergebnis)
- Rust-Modi: stateless (Paths je Call) / Store gecacht (dict + JSON-Pfad)
- Python-Referenz: Präfix-Scan über alle Pfade (_subtree_py-Semantik)

Aufruf: python bench/benchmark.py  [aus rust-ltree-engine/ oder mit Wheel
installiert — sys.path zeigt auf ../wheels]
"""
from __future__ import annotations

import json
import os
import random
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHEELS = os.path.join(ROOT, "wheels")
if WHEELS not in sys.path:
    sys.path.insert(0, WHEELS)

try:
    import julyve_ltree
    RUST_OK = True
except ImportError:
    julyve_ltree = None
    RUST_OK = False

sys.path.insert(0, os.path.join(ROOT, "..", "app", "backend"))
from ltree_engine import _subtree_py  # Python-Referenz (identische Semantik)


def synth_paths(n: int, seed: int = 42, width: int = 8, max_tiefe: int = 8):
    """Hierarchische ltree-Pfade: Wurzel + width Kinder je Knoten, Tiefe
    beschränkt; Labels kollisionsfrei (seed-Präfix)."""
    rng = random.Random(seed)
    pre = f"s{seed}"
    paths: list[str] = [f"{pre}.r"]
    frontier: list[str] = [f"{pre}.r"]
    total = 1
    tiefe = 1
    while total < n and tiefe < max_tiefe:
        neue: list[str] = []
        for p in frontier:
            for k in range(width):
                if total >= n:
                    break
                kind = f"{p}.{k}{rng.randrange(100):02d}"
                neue.append(kind)
                paths.append(kind)
                total += 1
        frontier = neue
        tiefe += 1
    return paths


def median_zeit(fn, n=5):
    zeiten = []
    erg = None
    for _ in range(n):
        t0 = time.perf_counter()
        erg = fn()
        zeiten.append(time.perf_counter() - t0)
    return statistics.median(zeiten), erg


def main():
    print("Benchmark Subtree: Python-Referenz vs. Rust (julyve_ltree)")
    print("Median/5, Wall-Clock ohne Tracer; Root = Wurzel (Voll-Ergebnis)")
    print("=" * 72)
    ergebnisse = []
    for n in (4383, 10000, 50000):
        paths = synth_paths(n)
        root = paths[0]
        print(f"\n[Szenario] {n} Pfade / Tiefe <={len(paths[0].split('.')) and 8}")
        row = {"pfade": n, "root": root}

        # 1) Python-Referenz (Prefix-Scan)
        med, erg_py = median_zeit(lambda: _subtree_py(paths, root))
        row["python_ms"] = round(med * 1000, 2)
        row["python_count"] = erg_py["count"]

        if RUST_OK:
            # 2) Rust stateless (Store je Call)
            med, erg_rs = median_zeit(lambda: json.loads(julyve_ltree.subtree_json(paths, root)))
            row["rust_stateless_ms"] = round(med * 1000, 2)
            row["rust_count"] = erg_rs["count"]

            # 3) Rust Store gecacht (Store-Bau separat gemessen)
            t0 = time.perf_counter()
            store = julyve_ltree.LtreeStore(paths)
            bau_ms = (time.perf_counter() - t0) * 1000
            row["store_bau_ms"] = round(bau_ms, 3)
            med, erg_store = median_zeit(lambda: json.loads(store.subtree_json(root)))
            row["rust_store_ms"] = round(med * 1000, 3)
            row["store_stats"] = store.stats()

            # Parität als Gate
            assert sorted(erg_py["indices"]) == sorted(erg_rs["indices"]) == \
                sorted(erg_store["indices"]), f"Parität FAIL bei n={n}!"
            speedup = row["python_ms"] / max(row["rust_store_ms"], 1e-9)
            row["speedup_store"] = round(speedup, 1)
            row["speedup_stateless"] = round(row["python_ms"] / max(row["rust_stateless_ms"], 1e-9), 1)
            print(f"  Python:  {row['python_ms']:>10.2f} ms  ({erg_py['count']} Treffer)")
            print(f"  Rust SL: {row['rust_stateless_ms']:>10.2f} ms  ({erg_rs['count']} Treffer)  {row['speedup_stateless']}x")
            print(f"  Rust ST: {row['rust_store_ms']:>10.3f} ms  (Store-Bau {row['store_bau_ms']} ms)  {row['speedup_store']}x")
        else:
            print("  Wheel nicht verfügbar — nur Python-Referenz gemessen.")
        ergebnisse.append(row)

    out = os.path.join(ROOT, "docs", "benchmark_results.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"rust_ok": RUST_OK, "szenarien": ergebnisse}, f,
                  indent=2, ensure_ascii=False)
    print(f"\n[i] Geschrieben: {out}")


if __name__ == "__main__":
    main()
