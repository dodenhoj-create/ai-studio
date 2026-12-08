# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: History-Browser-Router (Konzept §18.9.2).

Ersetzt die Access-Forms (frmAfoHistoryBrowser, frmReaHistoryBrowser):
paginierte, filterbare Durchsuchung der `*History`-Tabellen plus Aggregat-
Sicht. Der Schreibmechanismus ist `history_template.py` (HISTORY_MAP).

    GET /api/history/summary              → Counts je Tabelle, Top-User,
                                            neueste Änderungen
    GET /api/history/{entity}             → Browse/Filter/Pagination
    GET /api/history/{entity}/{entity_id} → Detail-History pro Entität

Instanziierung (Code-Generator, Access-Import §18.9): Der Generator leitet
die HISTORY_MAP aus dem erkannten Schema ab — jede Tabelle mit Suffix
`History` definiert ein Paar (Quelltabelle, PK-Spalte der Quelle):

    HISTORY_MAP = {
        "tblRequest": ("tblRequestHistory", "strAfoId"),
    }

`{entity}` ist ein Slug je Quelltabelle ("afo" für tblRequest), abgeleitet
aus den Objekttiteln ("AFo" → "afo"). Der konkrete generierte Router
`history_browser.py` ersetzt:

1. HISTORY_MAP durch die aus dem Access-Schema abgeleitete Map.
2. _ENDPOINT_SLUGS durch Slugs aus den Objekttiteln ("AFo" → "afo").
3. Optional die dynamischen /{entity}-Endpoints durch statische je Entität
   (explizites OpenAPI-Schema, genau wie AVS /afo + /rea).
4. _query_all/_query_one durch `from database import query_all, query_one`.

Grenzen/Konventionen: Entitäts-IDs als String (Access-PKs teils Text, teils
Zahl); leere Details (Entität existiert, 0 Einträge) = 200 mit leerer Liste,
404 nur wenn die Quelle selbst nicht existiert; /summary nutzt die erste
Map-Tabelle für Top-User/Recent (AVS-Verhalten); fehlende DB (kein
importierbares `database`) → leere Ergebnisse statt Crash.
"""
from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/history", tags=["history-browser"])

# History-Map: Generator ersetzt dieses Beispiel (Schema-Regel: jede
# Tabelle mit Suffix "History" → Paar Quelle, PK-Spalte).
HISTORY_MAP: dict[str, tuple[str, str]] = {
    "tblBeispiel": ("tblBeispielHistory", "id"),
}

_ENDPOINT_SLUGS: dict[str, str] = {
    "tblBeispiel": "beispiel",
}


def _query_all(sql: str, params: tuple) -> list[dict]:
    try:
        from database import query_all  # konkretes Generat: direkter Import
        return query_all(sql, params)
    except ImportError:
        return []


def _query_one(sql: str, params: tuple) -> Optional[dict]:
    rows = _query_all(sql, params)
    return rows[0] if rows else None


def db_schema_history_map() -> dict[str, tuple[str, str]]:
    """History-Map live aus dem DB-Schema ableiten (Regel: *History-Suffix).

    Fällt auf HISTORY_MAP zurück, wenn kein Schema lesbar ist — das
    konkrete Generat ersetzt diese Live-Ableitung durch die aus dem
    datenmodell abgeleitete Map.
    """
    try:
        tabellen = [r["name"] for r in _query_all(
            "SELECT name FROM sqlite_master WHERE type='table'", ())]
        if not tabellen:
            return dict(HISTORY_MAP)
    except Exception:
        return dict(HISTORY_MAP)
    out: dict[str, tuple[str, str]] = {}
    for name in tabellen:
        if not name.endswith("History"):
            continue
        quelle = name[: -len("History")]
        if quelle not in tabellen:
            continue  # History-Tabelle ohne Quelle → überspringen
        spalten = _query_all(f'PRAGMA table_info("{name}")', ())
        # Access-Konvention: Entitäts-ID steht als erste Spalte vorne.
        out[quelle] = (name, spalten[0]["name"] if spalten else "id")
    return out if out else dict(HISTORY_MAP)


def _slug_fallback(quelle: str) -> str:
    """tblRealisationPart → realisation-part (KamelCase → Bindestrich)."""
    stamm = quelle[3:] if quelle.startswith("tbl") else quelle
    return re.sub(r"(?<=[a-z0-9])([A-Z])", r"-\1", stamm).lower()


def _aufloesen(entity_slug: str) -> Optional[tuple[str, str, str]]:
    """Slug → (Quelltabelle, History-Tabelle, ID-Spalte) oder None."""
    for quelle, (hist_table, id_col) in db_schema_history_map().items():
        slug = _ENDPOINT_SLUGS.get(quelle) or _slug_fallback(quelle)
        if slug == entity_slug:
            return quelle, hist_table, id_col
    return None


# /summary MUSS vor /{entity} registriert werden (FastAPI matcht in
# Registrierungsreihenfolge — sonst fischt die catch-all-Route "summary"
# als Entitäts-Slug).
@router.get("/summary")
def history_summary():
    """Aggregat: Counts je Tabelle, Top-User, neueste Änderungen."""
    hist_map = db_schema_history_map()
    tables: dict[str, int] = {}
    for quelle, (hist_table, _id_col) in hist_map.items():
        row = _query_one(f'SELECT COUNT(*) AS cnt FROM "{hist_table}"', ())
        tables[quelle] = row["cnt"] if row else 0
    total = sum(tables.values())

    erste = next(iter(hist_map.values()), None)
    top_users: list[dict] = []
    recent: list[dict] = []
    if erste:
        top_users = _query_all(
            'SELECT "strWho" AS who, COUNT(*) AS cnt FROM "'
            + erste[0] + '" WHERE "strWho" IS NOT NULL GROUP BY "strWho"'
            ' ORDER BY cnt DESC LIMIT 10', ())
        recent = _query_all(
            'SELECT "strField", "strDescription", "strWho", '
            '"dateModification" FROM "' + erste[0] + '"'
            ' ORDER BY "dateModification" DESC LIMIT 20', ())
    return {"table_counts": tables, "total_entries": total,
            "top_users": top_users, "recent_changes": recent}


@router.get("/{entity}")
def browse_history(
    entity: str,
    entity_id: str = Query(None, description="Filter: Entitäts-ID"),
    field: str = Query(None, description="Filter: geändertes Feld"),
    who: str = Query(None, description="Filter: Benutzer"),
    date_from: str = Query(None, description="ISO-Datum, inklusiv"),
    date_to: str = Query(None, description="ISO-Datum, inklusiv"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
):
    """Änderungshistorie browsen — ersetzt frmXxxHistoryBrowser."""
    aufg = _aufloesen(entity)
    if not aufg:
        raise HTTPException(404, f"Unbekannte History-Entität: {entity}")
    quelle, hist_table, id_col = aufg

    where: list[str] = []
    params: list[str] = []
    if entity_id:
        where.append(f'"{id_col}" = ?')
        params.append(entity_id)
    if field:
        where.append('"strField" = ?')
        params.append(field)
    if who:
        where.append('"strWho" = ?')
        params.append(who)
    if date_from:
        where.append('"dateModification" >= ?')
        params.append(date_from)
    if date_to:
        where.append('"dateModification" <= ?')
        params.append(date_to)
    where_clause = " AND ".join(where) if where else "1=1"

    count_row = _query_one(
        f'SELECT COUNT(*) AS cnt FROM "{hist_table}" WHERE {where_clause}',
        tuple(params))
    total = count_row["cnt"] if count_row else 0
    offset = (page - 1) * page_size
    items = _query_all(
        f'SELECT * FROM "{hist_table}" WHERE {where_clause} '
        f'ORDER BY "dateModification" DESC LIMIT ? OFFSET ?',
        tuple(params) + (page_size, offset))
    ids = sorted({str(r.get(id_col)) for r in items
                  if r.get(id_col) is not None})
    return {"total": total, "page": page, "page_size": page_size,
            "items": items, "entity": quelle, "entity_ids": ids}


@router.get("/{entity}/{entity_id}")
def entity_history_detail(entity: str, entity_id: str):
    """Volle Änderungshistorie einer Entität — ersetzt sfrXxxHistory."""
    aufg = _aufloesen(entity)
    if not aufg:
        raise HTTPException(404, f"Unbekannte History-Entität: {entity}")
    quelle, hist_table, id_col = aufg

    rows = _query_all(
        f'SELECT * FROM "{hist_table}" WHERE "{id_col}" = ? '
        f'ORDER BY "dateModification" DESC', (entity_id,))
    if not rows:
        existiert = _query_one(
            f'SELECT 1 AS x FROM "{quelle}" WHERE "{id_col}" = ?',
            (entity_id,))
        if not existiert:
            raise HTTPException(404, f"{quelle} {entity_id!r} nicht gefunden")
    return {"entity": quelle, "entity_id": entity_id,
            "entries": rows, "total": len(rows)}
