# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: Soft-Delete statt Hard-Delete (Konzept §16.7).

Ersetzt das Access/VBA-Pattern (boolActive): Datensätze werden nicht
physisch gelöscht (DELETE FROM), sondern inaktiv markiert
(`boolActive = 0`). Listenabfragen (Access: qryCurrent*) zeigen nur
aktive Zeilen; mit `active_only=false` bleiben gelöschte Sätze sichtbar
(Revisionsprüfung, Archiv).

Provenienz: AVS tblRequest/tblRealisationPart — DELETE-Endpoints setzen
`boolActive = 0` per UPDATE, Listen-Endpoints filtern über die OR-Kette
aller Legacy-Speicherformen.

**Generator-Instanziierung (Konzept.md §16.7):**

- Datenschema: jede Entität mit Lösch-Operation bekommt automatisch ein
  `boolActive`-Feld — neue Schemas INTEGER 0/1 (Default 1), Legacy-
  Migration deckt das Where-Fragment alle Speicherformen ab ("True", 1, -1).
- Delete-Endpoint (Beispiel, konkretes Generat ersetzt tblBeispiel):

      @router.delete("/{item_id}")
      def delete_item(item_id: int):
          sql, params = sql_soft_delete("tblBeispiel", "id", item_id)
          count = execute(sql, params)
          if count == 0:
              raise HTTPException(404, "nicht gefunden")
          return {"status": "deaktiviert"}

- List-Endpoint: `active_only: bool = True` (Default!) als Query-Parameter,
  Where-Fragment via `sql_liste_where()` einsetzen.

**Test-Vertrag (gehört in die instanziierte Regression-Suite, §16.6):**

1. Neu angelegter Satz ist in der Liste (`active_only=true`) sichtbar.
2. DELETE liefert "deaktiviert"; im SQL-Log steht kein `DELETE FROM`.
3. Liste mit `active_only=true` enthält ihn nicht mehr; mit
   `active_only=false` ist er sichtbar und als inaktiv geführt.
4. Zweiter DELETE desselben Satzes / DELETE unbekannter ID → 404.
"""
from __future__ import annotations

from typing import Any

# ------------------------------------------------- Boolean-Speicherformen
# Die Legacy-Migration (Access→SQLite) speichert Booleans inkonsistent:
# "True"/"False" (Strings), 1/-1 (VBA True = -1), 0. Neue generierte
# Schemas erzwingen INTEGER 0/1. Konvention repo-weit:
# app/docs/db_antipatterns.md → AP-03.

BOOL_AKTIV: tuple[Any, ...] = ("True", 1, -1)
BOOL_INAKTIV: tuple[Any, ...] = ("False", 0)


def normalisiere_boolean(wert: Any) -> bool:
    """Alle Legacy-Speicherformen → Python-bool (None/leer → False).

    Akzeptiert "True"/"False" (Strings), 1/-1/0 (Integers), "1"/"0",
    True/False (bool) und None.
    """
    if wert is None:
        return False
    if isinstance(wert, bool):
        return wert
    text = str(wert).strip().lower()
    return text in ("true", "1", "-1")


def bool_speicherwert(aktiv: bool, stil: str = "int") -> Any:
    """Python-bool → Speicherwert: stil='int' → 1/0 (neue Schemas),
    stil='legacy_str' → 'True'/'False' (Access-Migrations-Schemas)."""
    if stil == "legacy_str":
        return "True" if aktiv else "False"
    return 1 if aktiv else 0


def sql_bool_spalte(stil: str = "int") -> str:
    """DDL-Fragment für die boolActive-Spalte bei neu generierten Schemas."""
    if stil == "legacy_str":
        return '"boolActive" TEXT NOT NULL DEFAULT \'False\''
    return '"boolActive" INTEGER NOT NULL DEFAULT 1'


# ----------------------------------------------------------- SQL-Bausteine

def sql_soft_delete(
    tabelle: str, pk_spalte: str, pk_wert: Any,
    bool_spalte: str = "boolActive",
) -> tuple[str, tuple[Any, ...]]:
    """Soft-Delete-Statement: UPDATE … SET boolActive = 0 — kein DELETE FROM.

    0 ist die kanonische "inaktiv"-Schreibung auch auf Legacy-Schemas
    (das aktive Where-Fragment matcht nur "True"/1/-1).
    Liefert (sql, params); Rückgabezeilen 0 = nicht gefunden → 404.
    """
    sql = f'UPDATE "{tabelle}" SET "{bool_spalte}" = 0 WHERE "{pk_spalte}" = ?'
    return sql, (pk_wert,)


def sql_liste_where(
    active_only: bool = True, bool_spalte: str = "boolActive"
) -> str:
    """WHERE-Fragment für List-Endpoints.

    active_only=True → Satz gilt in allen Speicherformen als aktiv
    (legacy-kompatible OR-Kette); active_only=False → "" (alle Zeilen
    inkl. inaktiver/soft-gelöschter Sätze).
    """
    if not active_only:
        return ""
    teile = [
        f'"{bool_spalte}" = \'{w}\'' if isinstance(w, str)
        else f'"{bool_spalte}" = {w}'
        for w in BOOL_AKTIV
    ]
    return "(" + " OR ".join(teile) + ")"


# ----------------------------------------------------- Ausführen (Fallback)

def _execute(sql: str, params: tuple) -> int:
    """DB-Schreibzugriff mit Fallback (Template-testbar ohne App-DB)."""
    try:
        from database import execute  # noqa: PLC0415
        return execute(sql, params)
    except ImportError:
        return 0  # kein importierbares database-Modul → no-op


def soft_delete(
    tabelle: str, pk_spalte: str, pk_wert: Any,
    bool_spalte: str = "boolActive",
) -> int:
    """Führt das Soft-Delete aus; Rückgabe = betroffene Zeilen
    (0 = nicht gefunden → Endpoint mappt auf 404)."""
    sql, params = sql_soft_delete(tabelle, pk_spalte, pk_wert, bool_spalte)
    return _execute(sql, params)