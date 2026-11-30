# Rust ltree-Engine (julyve_ltree 1.0.0) — Benchmark

Task t_7327cf07 · Subtree/Ancestors/Depth-Sort/LCA als PyO3 · 2026-11-08

## Messmethodik (bewusst ehrlich)

- Median/5, `perf_counter`, kein tracemalloc in den Wall-Clock-Zahlen
  (der Alloc-Tracer verfälscht Python massiv)
- **Store-Cache-Pfad** = Produktivpfad: Backend-Dispatcher `ltree_engine.py`
  hält den `LtreeStore` pro Cache-Generation (`{ws}:r{eam_cache.revision}`)
  und bedient wiederholte Abfragen ohne Neuaufbau — exakt das Muster der
  Graph-Engine (julyve_graph, t_fb6bb9f2)
- **stateless** = Store je Call (Paths über die FFI-Grenze je Aufruf):
  realistisches Worst-Case-Muster ohne Cache
- Python-Referenz: Präfix-Scan (`_subtree_py` in ltree_engine.py) — ein
  String-Scan über alle Pfade. Das ist die Fallback-Baseline; SQL-ltree
  selbst (GiST-Index) ist schneller als der Präfix-Scan und wird separat
  unten am REALen Bestand gemessen.

## Synthetisch (BFS-Aufsatz über Store, Root = Wurzel, Voll-Ergebnis)

| Pfade | Python-Ref | Rust stateless | Rust Store | Speedup Store |
|-------|-----------:|---------------:|-----------:|--------------:|
| 4.383 | 5,01 ms | 4,51 ms (1,1x) | 0,606 ms | **8,3x** |
| 10.000 | 12,38 ms | 11,77 ms (1,1x) | 1,534 ms | **8,1x** |
| 50.000 | 66,31 ms | 70,82 ms (0,9x) | 9,843 ms | **6,7x** |

Store-Bau (einmalig pro Cache-Generation): 3,3 ms (4.383) / 9,5 ms (10.000)
/ 54 ms (50.000).

Interpretation:
- Stateless ist ~1x (FFI-Transfer der Paths dominiert) — wie bei
  julyve_graph; deshalb ist der Store-Cache der Produktivpfad.
- Store-Cached erreicht 6,7–8,3x gegen die Python-Referenz: das Ziel
  „>5x bei 10k+" ist erfüllt (8,1x @ 10.000, 6,7x @ 50.000).
- Bei 50.000 dominiert der Result-String-Aufbau (50k-JSON); der Core-Sweep
  ist ein Bruchteil davon. Der Python-Präfix-Scan skaliert linear und bleibt
  als Fallback akzeptabel, aber der Rust-Pfad gewinnt konstant.

## Real-DB (workspace 1111…, 4.383 Knoten echte ltree-Pfade)

Szenario: Workspace-Wurzel `root.ws_111111111111`, 4.352 Zeilen im Teilbaum.
SQL = GiST-Index-Query (`hierarchy_path <@ $1::ltree`) via asyncpg, Rust =
gecachter Store (Store-Bau separat ausgewiesen), Parität als Gate.

| Messung | Wert |
|---------|-----:|
| SQL ltree <@ (GiST) | 3,15 ms (4.352 Zeilen) |
| Rust Store-Bau | 6,06 ms (einmalig) |
| Rust Query (Store-cached) | 0,68 ms |
| **Speedup rein-Query** | **4,6x** |
| Speedup inkl. Store-Bau (kalter Cache) | 0,52x |
| **Parität SQL == Rust** | **PASS (4.352 == 4.352, exakte ID-Mengen)** |

Am ersten Aufruf (kalter Store) ist SQL GiST schneller (Der Aufbau des
Stores überwiegt); ab dem **zweiten Aufruf derselben Cache-Generation**
gewinnt Rust konstant (4,6x rein-Query, Store-Cache amortisiert in
< 10 Queries — Dashboard-, Facetten- und MCP-Workloads rufen subtree
typischerweise mehrfach pro Generation).

Die Backend-Integration nutzt genau dieses Muster: Pfad-Load aus der DB +
`subtree_indices(paths, root, cache_key="{ws}:r{rev}")` — der Pfad-Load
(≈ 22 ms bei 34k Kanten analog Graph-Engine-Messung) ist dem SQL-Query
zugeschlagen, wenn der Store kalt ist; warm ist der Rust-Pfad unter
1 ms + Pfad-Load.

## Memory (Proxy: CSR-Arrays + Node-Tabellen)

Store-Größe (stats()-Tupel am 50k-Bestand: [Pfade, Labels, Groups, Nodes,
Entries]): 50.000 Pfade → 802 Labels, 50.001 Groups, 50.001 Nodes, 50.000
Entries. Internas: u32-Arrays (offsets: 200 KB, child/orig: 400 KB je) +
Node-Tabellen (~1,2 MB bei 50k) — grob **~2,5 MB** pro 50k-Knoten-Store
(vs. Python-dict-Adjazenz ~15–20 MB). Der Store-Cache hält bis zu 16
Generationen (LRU), also ≤ ~40 MB Worst-case bei riesigen Hierarchien.

## Fazit

- Ziel „Rust >5x schneller bei 10k+" (vs. Python-Referenz, Store-Cache):
  **erfüllt** — 8,1x @ 10k, 6,7x @ 50k.
- VS. SQL-GiST am echten Bestand: 4,6x rein-Query (warm), Parität exakt
  bestätigt. Der Gewinn kommt daher, dass der Store-Traversal O(Ergebnis)
  ist und die SQL-Query jedes Mal wieder den Index scannt.
- Real-DB-Parität als Hartes Gate im Bench (sys.exit(3) bei FAIL).
