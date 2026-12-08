# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Kanban-Tasks von der SQLite-`kanban.db` in PostgreSQL migrieren (Phase 2.4).

Idempotent: INSERT ... ON CONFLICT (id) DO NOTHING — ein erneuter Lauf
überspringt bereits importierte Rows. Ohne `DATABASE_URL` (PG_ENABLED=False)
bricht das Skript mit Hinweis ab (nichts zu tun).

Ausführen im Test-Container:
    docker exec aistudio-test python3 -m backend.migrate_kanban
"""
import asyncio
import sqlite3
import sys

from . import database
from .config import DATABASE_URL, PG_SCHEMA

QUELLE_HINT = ("Keine kanban.db gefunden — nichts zu migrieren "
               "(Fallback-Datei wird erst bei Bedarf angelegt).")


def _sqlite_rows() -> list[dict]:
    """Alle Tasks aus der Fallback-SQLite-Datei lesen (ohne Schemafürsorge)."""
    from .storage import KANBAN_DB
    if not KANBAN_DB.is_file():
        return []
    con = sqlite3.connect(KANBAN_DB)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name='kanban_tasks'").fetchone():
            return []
        return [dict(r) for r in con.execute(
            "SELECT id, projekt_id, objekt_id, titel, beschreibung, status, "
            "ergebnis, created_at, updated_at FROM kanban_tasks").fetchall()]
    finally:
        con.close()


async def _import_rows(rows: list[dict]) -> tuple[int, int]:
    """Rows in PG importieren. Returns (importiert, uebersprungen)."""
    import asyncpg
    from .storage import _pruefe_kanban_status

    con = await asyncpg.connect(dsn=database._dsn(), timeout=10)
    try:
        await con.execute(database._search_path_anweisung())
        importiert = uebersprungen = ungueltig = 0
        for r in rows:
            # Status-Whitelist: ungültige Fallback-Rows nicht importieren
            status = str(r.get("status") or "")
            if status not in ("todo", "ready", "running", "done"):
                print(f"  UEBERSPRUNGEN (unbekannter Status {status!r}): "
                      f"{r.get('id')} {r.get('titel')!r}")
                ungueltig += 1
                continue
            created_at = str(r.get("created_at") or "")
            updated_at = str(r.get("updated_at") or "")
            if not created_at or not updated_at:
                print(f"  UEBERSPRUNGEN (fehlender Timestamp): {r.get('id')}")
                ungueltig += 1
                continue
            # SQLite-Timestamps sind ISO-Strings ('2026-11-03T22:26:04') —
            # asyncpg TIMESTAMP will datetime: hier explizit konvertieren, damit
            # auch Sonderfälle (sekundenlose Strings) sicher sind.
            from datetime import datetime
            def _ts(v: str) -> datetime:
                return datetime.fromisoformat(v.replace(" ", "T").split(".")[0])
            importiert_flag = await con.fetchval(
                "INSERT INTO kanban_tasks "
                "(id, projekt_id, objekt_id, titel, beschreibung, status, "
                "ergebnis, created_at, updated_at) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) "
                "ON CONFLICT (id) DO NOTHING RETURNING id",
                r["id"], r["projekt_id"], r.get("objekt_id") or None,
                r.get("titel") or "(ohne Titel)", r.get("beschreibung") or "",
                status, r.get("ergebnis") or None,
                _ts(created_at), _ts(updated_at))
            if importiert_flag:
                importiert += 1
            else:
                uebersprungen += 1
        print(f"Ergebnis: {importiert} importiert, {uebersprungen} bereits "
              f"vorhanden, {ungueltig} ungueltig übersprungen")
        return importiert, uebersprungen
    finally:
        await con.close()


def main() -> int:
    print(f"DATABASE_URL: {'gesetzt' if DATABASE_URL else 'NICHT gesetzt'}")
    print(f"PG_SCHEMA: {PG_SCHEMA or '(public)'}")
    if not DATABASE_URL:
        print("PG_ENABLED=False — nichts zu migrieren. Erst DATABASE_URL setzen.")
        print("  (docker-compose.yml environment: DATABASE_URL=...)")
        return 1
    rows = _sqlite_rows()
    if not rows:
        print(QUELLE_HINT)
        print("Kanban-Tasks liegen bereits nur in PostgreSQL vor — OK.")
        return 0
    print(f"{len(rows)} Task(s) aus SQLite (kanban.db) gefunden — importiere ...")
    for r in rows:
        print(f"  - {r['id']}: {r['titel']!r} ({r['status']})")
    imported, uebersprungen = asyncio.run(_import_rows(rows))
    return 0 if (imported or uebersprungen) else 1


if __name__ == "__main__":
    sys.exit(main())
