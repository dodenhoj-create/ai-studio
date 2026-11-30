"""Benchmark: Python-BFS vs. Rust BFS (julyve_graph) — ehrliche Wall-Clock.

Messmethodik (bewusst ohne tracemalloc in den Wall-Clock-Zahlen — der
Alloc-Tracer verfaelscht Python massiv; Memory wird separat angegeben):
- Median ueber 5 Laeufe (perf_counter)
- depth=2: typische MCP-Nutzung (lokale Nachbarschaft, Output klein)
- depth=6: Worst Case ("alles erreichbar", Output dominiert)
- Rust-Modi: stateless (Edges je Call) / Store gecacht (dict + JSON-Pfad)

Aufruf: python bench/benchmark.py
"""
from __future__ import annotations

import json
import os
import random
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from bfs_reference import blast_radius_py  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def synth_graph(n_knoten: int, seed: int = 42):
    """Hierarchischer Graph: Eltern mit je 5 Kindern + Rueck-Querkanten."""
    rng = random.Random(seed)
    edges: list[tuple[str, str, str]] = []
    total = 1
    root = f"n{seed}_0"
    ebenen: list[list[str]] = [[root]]
    eltern = [root]
    while total < n_knoten:
        kinder: list[str] = []
        for p in eltern:
            for _ in range(5):
                if total >= n_knoten:
                    break
                k = f"n{seed}_{total}"
                total += 1
                kinder.append(k)
                edges.append((p, k, "runs"))
                if rng.random() < 0.08 and len(ebenen) > 1:
                    target = rng.choice(ebenen[-2])
                    edges.append((k, target, "watches"))
        if not kinder:
            break
        ebenen.append(kinder)
        eltern = kinder
    return edges, root


def median_zeit(fn, n=5):
    """Median der Wall-Clock-Zeit ueber n Laeufe (kein tracemalloc)."""
    zeiten = []
    erg = None
    for _ in range(n):
        t0 = time.perf_counter()
        erg = fn()
        zeiten.append(time.perf_counter() - t0)
    return statistics.median(zeiten), erg


def main():
    print("Benchmark: Python vs. Rust BFS — Median/5, Wall-Clock ohne Tracer")
    print("=" * 68)
    ergebnisse = []
    for n in (4383, 10000):
        edges, root = synth_graph(n)
        edges2 = [(s, t) for s, t, _ in edges]
        types2 = [et for _, _, et in edges]
        print(f"\n[Szenario] {n} Knoten / {len(edges)} Kanten")
        row = {"szenario": f"{n}_knoten", "knoten": n, "kanten": len(edges)}

        try:
            wheels = os.path.join(ROOT, "wheels")
            if wheels not in sys.path:
                sys.path.insert(0, wheels)
            import julyve_graph as jg
            import orjson
        except ImportError as e:
            print(f"  Rust: n/a ({e})")
            jg = None

        for depth in (2, 6):
            print(f"  --- max_depth={depth} ---")
            drow = {"max_depth": depth}
            row[f"depth{depth}"] = drow

            # Python-Baseline (Adjazenzbau je Call — wie im Fallback)
            dt_py, r_py = median_zeit(lambda: blast_radius_py(edges, root, depth))
            drow["python_ms"] = round(dt_py * 1000, 2)
            print(f"  Python     : {dt_py * 1000:8.2f} ms  ({r_py['affected_count']} affected)")

            if not jg:
                continue
            # Rust stateless
            dt_sl, r_sl = median_zeit(lambda: jg.blast_radius(edges2, root, depth, types2))
            drow["rust_stateless_ms"] = round(dt_sl * 1000, 2)
            # Rust Store dict-Pfad
            store = jg.GraphStore(edges2, types2)
            dt_st, r_st = median_zeit(lambda: store.blast_radius(root, depth))
            drow["rust_store_ms"] = round(dt_st * 1000, 2)
            # Rust Store JSON-Pfad (Backend-Produktivpfad, orjson)
            dt_j, r_j = median_zeit(
                lambda: orjson.loads(store.blast_radius_json(root, depth)))
            drow["rust_store_json_ms"] = round(dt_j * 1000, 2)

            print(f"  Rust SL    : {dt_sl * 1000:8.2f} ms  ({r_sl['affected_count']} affected)")
            print(f"  Rust ST    : {dt_st * 1000:8.2f} ms")
            print(f"  Rust JSON  : {dt_j * 1000:8.2f} ms")
            print(f"  Speedup    : {dt_py/dt_sl:5.1f}x stateless / "
                  f"{dt_py/dt_st:5.1f}x store / {dt_py/dt_j:5.1f}x store+json")
            drow["speedup_stateless"] = round(dt_py / dt_sl, 1)
            drow["speedup_store"] = round(dt_py / dt_st, 1)
            drow["speedup_store_json"] = round(dt_py / dt_j, 1)
            # Aequivalenz in beiden Tiefen und Pfaden
            assert r_py["affected_count"] == r_sl["affected_count"] == \
                r_st["affected_count"] == r_j["affected_count"], "Mengen-Divergenz!"
            assert r_py["edge_count"] == r_sl["edge_count"] == \
                r_st["edge_count"] == r_j["edge_count"], "edge_count-Divergenz!"
            print("  Aequivalenz: affected_count + edge_count identisch ✓")
        ergebnisse.append(row)

    out = os.path.join(ROOT, "docs", "benchmark_results.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(ergebnisse, f, indent=2)
    print("\nErgebnisse -> rust-graph-engine/docs/benchmark_results.json")


if __name__ == "__main__":
    main()
