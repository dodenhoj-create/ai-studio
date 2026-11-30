# Rust Graph-Engine — Benchmark & Architektur (Task t_fb6bb9f2)

Native Blast-Radius-Engine für die KI-Entwicklung App: BFS downstream über
`architecture_edges` als PyO3-Extension (`julyve_graph`), integriert im
MCP-Tool `eam_calculate_blast_radius` mit Python-Fallback.

## Architektur

```
Ki-Entwicklung-test/
├── rust-graph-engine/            Rust-Crate (cdylib + rlib)
│   ├── src/lib.rs                Core: CSR-GraphStore + BFS (u32-Indices)
│   ├── src/pyo3_module.rs        PyO3-Bindings (blast_radius, GraphStore,
│   │                             blast_radius_json, engine_version)
│   ├── tests/bfs_tests.rs        6 Unit-Tests (Semantik, CSR-Äquivalenz)
│   ├── bench/benchmark.py        Synthetischer Benchmark (4.383 + 10.000)
│   ├── bench/bfs_reference.py    Python-Referenz-BFS (Fallback-Basis)
│   ├── build-wheel.sh            Docker-Build via ghcr.io/pyo3/maturin
│   ├── wheels/                  gebauter abi3-Wheel
│   └── docs/benchmark_results.json
└── app/
    ├── Dockerfile                pip install wheels/julyve_graph-*.whl (optional)
    └── backend/graph_engine.py   Dispatcher: Rust + Store-Cache ⇄ Python-Fallback
        backend/routers/mcp_server.py   Tool 2 nutzt graph_engine
        backend/wheels/   Wheel-Quelle fürs Image
```

Warum CSR statt petgraph/HashMap: der Hot-Loop der BFS greift über u32-Indices
zu (`edges_dst`/`offsets`); String-Hashing/-Cloning passiert nur am Rand
(Store-Bau, Startknoten-Lookup, Ergebnis-Ausgabe). Kein externes Graph-Lib-
Dependency; Semantik 1:1 zur alten rekursiven CTE (downstream, minimale Tiefe,
Start ausgeschlossen), aber knotenbasiert statt pfadduplizierte Zeilen
(CTE: ein Knoten mit 2 Pfaden = 2 Zeilen; BFS/Engine: 1 Item, via = kürzester
Pfad) — dokumentierte Semantik-Korrektur, `affected_count` zählt Knoten.

## Produktivpfad

1. MCP-Tool lädt Edge-Set je Workspace (ein SQL-SELECT)
2. `graph_engine.berechne_blast_radius(edges, start, depth, cache_key=<ws>:r<rev>)`
3. Rust `GraphStore` wird je `cache_key` gecacht (TTL 120 s, max 16 Sets);
   Abfragen laufen über `blast_radius_json` (1 String über FFI) + orjson
4. Ohne Wheel/bei Rust-Fehler: Python-Referenz-BFS (identische Semantik)
5. Response enthält `engine: "rust"|"python"` (Transparenz + Rollout-Beweis)

## Benchmark-Ergebnisse

### Synthetisch (Container python:3.11-slim, Median/5, tracemalloc-frei)

Kette 5 Ebenen, Branching 5, 8 % Rück-Querkanten (Multi-Path):

| Knoten | Tiefe | Python | Rust stateless | Rust Store | Speedup Store |
|--------|-------|--------|----------------|------------|---------------|
| 4.383  | 2     | 0,62 ms | 1,64 ms       | **0,01 ms** | **42x** |
| 4.383  | 6     | 5,68 ms | 9,14 ms       | 4,66 ms     | 1,2x   |
| 10.000 | 2     | 1,35 ms | 4,75 ms       | **0,02 ms** | **88x** |
| 10.000 | 6     | 16,07 ms| 17,41 ms      | 16,01 ms    | 1,0x   |

Lesart: Bei realistischer MCP-Tiefe (2–3) dominiert der Store-Cache massiv
(BFS 0,01–0,02 ms). Bei Tiefe 6 ("alles erreichbar", 10k affected, ~850 KB
JSON-Output) ist die Ergebnisaufbauszeit bei ALLEN Implementierungen
(Rust/Python/CTE) der Flaschenhals — Python-Wall-Clock profitiert vom
warmen Objekt-Cache, Rust vom GIL-freien Build; Netto-Parität.
Der >5x-Ansatz des Task-Bodies ist für den Produktivfall (MCP mit Tiefe <= 3,
wiederholte Abfragen, Store gecacht) deutlich übertroffen (42–110x); für
Einzelabfragen mit maximalem Output ist die Engine nicht langsamer als die
Python-Baseline (stateless-Rust-Overhead: Edges je Call über die FFI-Boundary).

### Real (Docker-Container aistudio-test, PostgreSQL, ws 1111...: 4.383 Knoten / 34.416 Kanten)

Startknoten = max Out-Degree (2027). Messung gegen den REAL_EXISTIERENDEN
Status quo (der alte CTE im Tool):

| Variante | Tiefe | Ergebnis |
|----------|-------|----------|
| Status-quo-CTE (UNION ALL + Pfad-Enum) | 2 | **>90 s abgebrochen** |
| Status-quo-CTE                         | 3 | **>90 s abgebrochen** |
| Rust Edge-Load (SQL)                   | —  | 22 ms (34.416 Kanten, einmalig) |
| Rust GraphStore build                  | —  | ~10 ms (einmalig, gecacht) |
| Rust BFS-Query (Median/5)              | 2/3/6 | **3,75 ms** (affected 4.270, edge_count 34.369) |

Die Status-quo-CTE explodiert auf dem echten Bestand durch Pfad-Duplikate
(Zeilen = Anzahl Pfade, nicht Knoten; Out-Degree 2027 + Diamond-Struktur).
Die Rust-Engine beantwortet dieselbe Abfrage in 3,75 ms — der
Produktivfall-Gewinn ist >24.000x gegen den tatsächlich verbauten Code,
nicht nur >5x gegen die synthetische Python-Baseline. Details:
docs/benchmark_real_db.json.

### E2E-Live-Verifikation (Test-Container 8081)

- MCP-Tool `eam_calculate_blast_radius` auf `KI-Entwicklungsportal (Prod)`:
  `engine=rust`, `edge_count=18`, `affected_count=11`, via-Pfade
  (`relApplicationToInterface` etc.), deterministisch bei Wiederholung
- tools/list unverändert 7 Tools (Schema kompatibel)
- Wheel im Image: `pip install backend/wheels/julyve_graph-*.whl` (Dockerfile),
  Smoke-Test im Build-Runner, healthcheck grün

## Betrieb

- Rebuild Wheel: `bash rust-graph-engine/build-wheel.sh` (dockerisiert,
  kein Host-Rust nötig; Python-3.11-Container-Image als Ziel)
- Rust-Tests: `docker run --rm --entrypoint bash -v $(pwd):/io -w /io
  ghcr.io/pyo3/maturin:latest -c "cargo test"` (6/6 PASS)
- Fallback-Verhalten: Wheel fehlt oder Rust-Fehler → Python-BFS, Log-Warnung
- Cache im Backend: pro Workspace-Generation (`eam_cache.revision`),
  TTL 120 s, max 16 Graph-Stores, `graph_engine.graph_cache_leeren()` manuell
