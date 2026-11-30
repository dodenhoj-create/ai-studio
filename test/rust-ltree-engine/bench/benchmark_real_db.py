"""Real-DB-Benchmark: SQL ltree <@ vs. Rust julyve_ltree am echten Bestand.

Verbindet via asyncpg mit der Test-DB (DATABASE_URL-Env im App-Container-
Stil — hier direkt docker exec / lokale Connection), laedt alle
hierarchy_paths des groessten Workloads und misst:
- SQL: SELECT ... WHERE hierarchy_path <@ $root (GiST-Index) — Median/5
- Rust: paths laden (einmalig) + LtreeStore-Bau + subtree_json — Median/5
- Parität: SQL-ID-Menge == Rust-ID-Menge (Verifikations-Gate!)

Aufruf per docker exec im App-Container (DATABASE_URL ist dort gesetzt):
docker exec aistudio-test sh -c 'cd /app && python backend/... ' —
bzw. gegen postgres_db via Host (asyncpg am 5432).
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHEELS = os.path.join(ROOT, "wheels")
if WHEELS not in sys.path:
    sys.path.insert(0, WHEELS)

DSN = os.environ.get(
    "BENCH_DSN",
    "postgresql://postgres:postgres@localhost:5432/postgresdb_prod",
)
SCHEMA = "julyve_enterprise"


class _Rollback(Exception):
    pass


async def main():
    import asyncpg

    try:
        import julyve_ltree
    except ImportError:
        print("FAIL: julyve_ltree nicht installiert — Wheel bauen "
              "(build-wheel.sh) und erneut laufen lassen.")
        sys.exit(2)

    conn = await asyncpg.connect(DSN)
    results = {"dsn_schema": SCHEMA}
    try:
        # Größten Workspace finden
        await conn.execute(f"SET search_path TO {SCHEMA}, public")
        row = await conn.fetchrow(
            "SELECT workspace_id::text AS ws, count(*) AS n"
            "  FROM architecture_nodes WHERE deleted_at IS NULL"
            "   AND hierarchy_path IS NOT NULL"
            " GROUP BY workspace_id ORDER BY n DESC LIMIT 1")
        ws, n_nodes = row["ws"], row["n"]
        print(f"[i] Groesster Workspace: {ws} ({n_nodes} Knoten)")

        # Pfade + zufälliger, hoch liegender Root (Knoten mit Tiefe 2)
        await conn.execute(f"SET search_path TO {SCHEMA}, public")
        rows = await conn.fetch(
            "SELECT id::text AS id, hierarchy_path::text AS path,"
            "       nlevel(hierarchy_path) AS lvl"
            "  FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            "   AND hierarchy_path IS NOT NULL", ws)
        ids = [r["id"] for r in rows]
        paths = [r["path"] for r in rows]
        if not paths:
            print("FAIL: Workspace hat keine hierarchy_paths "
                  "(Synthetic-Workspace ohne ltree-Backfill?)")
            sys.exit(4)
        # Root = Workspace-Wurzel: häufigster 2-Label-Präfix ("root.ws_<hex>")
        # => größtmöglicher Subtree (faires Worst-Case-Vergleichs-Szenario).
        from collections import Counter

        praefix_zaehler = Counter(".".join(p.split(".")[:2]) for p in paths)
        root = praefix_zaehler.most_common(1)[0][0]
        print(f"[i] Root: {root} (Workspace-Wurzel, {len(paths)} Pfade geladen)")
        results["workspace"] = ws
        results["knoten"] = n_nodes
        results["pfade_geladen"] = len(paths)
        results["root"] = root

        # ---------- SQL-Baseline ----------
        zeiten = []
        sql_ids: set[str] = set()
        for _ in range(5):
            t0 = time.perf_counter()
            sql_rows = await conn.fetch(
                "SELECT id::text FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL"
                "   AND hierarchy_path <@ $2::ltree", ws, root)
            zeiten.append(time.perf_counter() - t0)
            sql_ids = {r["id"] for r in sql_rows}
        sql_ms = round(statistics.median(zeiten) * 1000, 2)
        results["sql_ms"] = sql_ms
        results["sql_treffer"] = len(sql_ids)
        print(f"  SQL ltree <@:  {sql_ms:>10.2f} ms  ({len(sql_ids)} Zeilen)")

        # ---------- Rust: Pfad-Load (SQL, zwangsläufig) + Engine ----------
        t0 = time.perf_counter()
        store = julyve_ltree.LtreeStore(paths)
        bau_ms = (time.perf_counter() - t0) * 1000
        zeiten = []
        for _ in range(5):
            t0 = time.perf_counter()
            erg = json.loads(store.subtree_json(root))
            zeiten.append(time.perf_counter() - t0)
        rust_ms = round(statistics.median(zeiten) * 1000, 3)
        rust_ids = {ids[i] for i in erg["indices"]}
        results["rust_store_bau_ms"] = round(bau_ms, 2)
        results["rust_query_ms"] = rust_ms
        results["rust_treffer"] = erg["count"]
        print(f"  Rust Store:   Bau {bau_ms:>8.2f} ms + Query {rust_ms:>8.3f} ms"
              f"  ({erg['count']} Treffer)")

        # ---------- Paritäts-Gate ----------
        identisch = sql_ids == rust_ids
        results["paritaet"] = "PASS" if identisch else "FAIL"
        print(f"  Paritaet SQL==Rust: {'PASS' if identisch else 'FAIL'}")
        if not identisch:
            print(f"    nur-SQL: {len(sql_ids - rust_ids)}, "
                  f"nur-Rust: {len(rust_ids - sql_ids)}")
            sys.exit(3)

        results["speedup"] = round(sql_ms / max(rust_ms, 1e-9), 1)
        print(f"  Speedup (Rein-Query): {results['speedup']}x; "
              f"inkl. Store-Bau: "
              f"{round(sql_ms / max(rust_ms + bau_ms, 1e-9), 2)}x")
    finally:
        await conn.close()

    out = os.path.join(ROOT, "docs", "benchmark_real_db.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"[i] Geschrieben: {out}")


if __name__ == "__main__":
    asyncio.run(main())
