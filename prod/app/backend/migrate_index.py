# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Objekt-Index von der SQLite-`index.db` in PostgreSQL migrieren (Phase 2.5).

Liest alle `objekt.json`-Flat-Files und baut die PG-Tabelle `objekte_index`
neu auf (DELETE + INSERT in einer Transaktion) — idempotent: ein erneuter
Lauf liefert dasselbe Ergebnis. Es werden KEINE Primärdaten angefasst: die
Flat-Files bleiben Quelle der Wahrheit, der Index ist abgeleitet (Konzept §8).

Ohne `DATABASE_URL` (PG_ENABLED=False) bricht das Skript mit Hinweis ab
(nichts zu tun).

Ausführen im Test-Container:
    docker exec aistudio-test python3 -m backend.migrate_index

Alternativ (mit laufendem Backend): POST /api/index/rebuild — der Endpoint
ruft storage.reindex(), das im PG-Modus denselben Neuaufbau macht.
"""
import asyncio
import json
import sys
from pathlib import Path

from . import database
from .config import DATABASE_URL, PG_SCHEMA
from .storage import OBJEKTE_DIR


def _flat_file_objs() -> list[dict]:
    """Alle Objekt-Dicts aus den Flat-Files lesen (Quelle der Wahrheit)."""
    out: list[dict] = []
    if not OBJEKTE_DIR.is_dir():
        return out
    for verz in sorted(OBJEKTE_DIR.iterdir()):
        p = verz / "objekt.json"
        if verz.is_dir() and p.is_file():
            out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


async def _import_rows(objs: list[dict]) -> int:
    """objekte_index neu aufbauen (DELETE + executemany, eine Transaktion)."""
    import asyncpg

    con = await asyncpg.connect(dsn=database._dsn(), timeout=10)
    try:
        await con.execute(database._search_path_anweisung())
        async with con.transaction():
            await con.execute("DELETE FROM objekte_index")
            await con.executemany(
                "INSERT INTO objekte_index "
                "(id, type, title, status, parent, beschreibung, data_json, "
                "modified, workspace_id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
                [(o["id"], o["type"], o["title"], o["status"], o.get("parent"),
                  o.get("beschreibung"),
                  json.dumps(o.get("data") or {}, ensure_ascii=False),
                  o.get("modified"), o.get("workspace_id")) for o in objs])
    finally:
        await con.close()
    return len(objs)


def main() -> int:
    print(f"DATABASE_URL: {'gesetzt' if DATABASE_URL else 'NICHT gesetzt'}")
    print(f"PG_SCHEMA: {PG_SCHEMA or '(public)'}")
    if not DATABASE_URL:
        print("PG_ENABLED=False — nichts zu migrieren. Erst DATABASE_URL setzen.")
        print("  (docker-compose.yml environment: DATABASE_URL=...)")
        return 1
    objs = _flat_file_objs()
    if not objs:
        print("Keine objekt.json-Flat-Files gefunden — nichts zu migrieren.")
        print("(Index ist abgeleitet; er wird beim ersten CRUD-Schreibvorgang")
        print(" inkrementell befüllt bzw. per reindex() aufgebaut.)")
        return 0
    print(f"{len(objs)} Objekt(e) aus den Flat-Files gefunden — baue Index ...")
    for o in objs:
        print(f"  - {o['id']}: {o['title']!r} ({o['type']})")
    n = asyncio.run(_import_rows(objs))
    print(f"Ergebnis: {n} Objekt(e) in objekte_index geschrieben")
    return 0


if __name__ == "__main__":
    sys.exit(main())
