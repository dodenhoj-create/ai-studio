# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: Legacy-Schema-Workarounds (Konzept §18.10.1).

Verhindert die Falle, dass Access-Portierungen bizarre Primärschlüssel
haben (Provenienz: AVS tblCountry mit strAfoId als ALLEINIGEM PK — nur
ein Land pro AFo möglich). Der sequenzielle Datenbank-Import (§18.10)
läuft auf INSERT-Konflikten auf, wenn er blind INSERT fährt.

**Regeln (Konzept.md §18.10.1):**

- Erkennung: einspaltiger PK, der nicht AutoNumber/Integer ist
  (Access-Präfix str/mem/bool/date/txt oder SQL-Typ TEXT) →
  Legacy-PK-Verdacht (`erkenne_legacy_pk()` → True). Komposite PKs sind
  legitim (Junction-Tabellen) und werden nicht markiert.
- Strategie: Upsert statt INSERT — Existenzcheck auf dem PK, dann
  UPDATE, sonst INSERT (`upsert()`). Kein `INSERT OR REPLACE`: das
  löscht die bestehende Zeile und vergibt eine neue Rowid — Foreign
  Keys auf die alte Rowid brechen (SQLite REPLACE = DELETE + INSERT).
- Warning im Import: je betroffener Tabelle gibt der Importlauf
  "Legacy PK detected — single-row tables may lose data" aus
  (`import_warnung()`), damit der Import bewusst entschieden wird —
  das Ziel-Datenmodell (§18.9.2) sollte solche PKs normalisieren;
  der Upsert bleibt Workaround für die Migration selbst.

Die Funktionen nehmen die sqlite3-Connection als Parameter — bewusst
generisch, damit sie ohne App-DB (in-memory) testbar sind. Commit-
Verantwortung liegt beim Aufrufer.
"""
from __future__ import annotations

import sqlite3
from typing import Any, Iterable, Sequence

# Access-Namenskonventionen: Präfixe, die NICHT AutoNumber-PKs sein können.
KEINE_AUTO_PK_PRAEFIXE: tuple[str, ...] = ("str", "mem", "bool", "date", "txt", "dbl")
# AutoNumber-PK-Konvention:
AUTO_PK_PRAEFIXE: tuple[str, ...] = ("lng",)

WARNUNG_LEGACY_PK = "Legacy PK detected — single-row tables may lose data"


def pk_ist_ganzzahl(sqlite_typ: str | None) -> bool:
    """SQLite-Dekl-Typ → AutoNumber-PK möglich (nur 'INTEGER')."""
    return bool(sqlite_typ) and str(sqlite_typ).upper() == "INTEGER"


def erkenne_legacy_pk(
    pk_spalten: Sequence[str], sqlite_typ: str | None = None
) -> bool:
    """True = Legacy-PK-Verdacht: einspaltiger PK, der nicht
    AutoNumber/Integer ist — entweder SQL-Typ ungleich INTEGER oder
    Access-Namenspräfix aus KEINE_AUTO_PK_PRAEFIXE.

    Komposite PKs → False (legitim, Junction-Tabellen)."""
    if len(pk_spalten) != 1:
        return False
    spalte = pk_spalten[0]
    if sqlite_typ and not pk_ist_ganzzahl(sqlite_typ):
        return True
    return spalte[:3].lower() in KEINE_AUTO_PK_PRAEFIXE


def upsert(
    conn: sqlite3.Connection,
    tabelle: str,
    pk_spalten: Sequence[str],
    werte: dict[str, Any],
) -> str:
    """Existenzcheck auf dem PK → UPDATE, sonst INSERT.

    Liefert 'updated' | 'inserted' | 'unchanged'. Bewusst NICHT
    INSERT OR REPLACE: das löscht die bestehende Zeile (DELETE + INSERT
    in SQLite) und vergibt eine neue Rowid — Foreign Keys auf die alte
    Rowid brechen, History-Zuordnungen verreißen. Commit macht der
    Aufrufer. ValueError, wenn PK-Werte fehlen.
    """
    fehlend = [p for p in pk_spalten if p not in werte]
    if fehlend:
        raise ValueError(f"PK-Werte fehlen: {fehlend}")

    where = " AND ".join(f'"{s}" = ?' for s in pk_spalten)
    pk_params = tuple(werte[s] for s in pk_spalten)

    exists = conn.execute(
        f'SELECT 1 FROM "{tabelle}" WHERE {where}', pk_params
    ).fetchone()
    if exists:
        set_spalten = [s for s in werte if s not in pk_spalten]
        if not set_spalten:
            return "unchanged"
        set_sql = ", ".join(f'"{s}" = ?' for s in set_spalten)
        conn.execute(
            f'UPDATE "{tabelle}" SET {set_sql} WHERE {where}',
            tuple(werte[s] for s in set_spalten) + pk_params,
        )
        return "updated"

    spalten_sql = ", ".join(f'"{s}"' for s in werte)
    platzhalter = ", ".join("?" for _ in werte)
    conn.execute(
        f'INSERT INTO "{tabelle}" ({spalten_sql}) VALUES ({platzhalter})',
        tuple(werte.values()),
    )
    return "inserted"


def import_warnung(
    tabellen: Iterable[tuple[str, Sequence[str], str | None]],
) -> list[str]:
    """Import-Warnung je Tabelle mit Legacy-PK.

    Erwartet Schema-Tupel (tabellenname, pk_spalten, sqlite_typ) — etwa
    aus der Schema-Extraktion des Importlaufs. Liefert je Treffer
    '<WARNUNG_LEGACY_PK>: <tabelle> (PK: <spalten>)'."""
    warnungen: list[str] = []
    for name, pk_spalten, sqlite_typ in tabellen:
        if erkenne_legacy_pk(pk_spalten, sqlite_typ):
            warnungen.append(
                f"{WARNUNG_LEGACY_PK}: {name} (PK: {', '.join(pk_spalten)})"
            )
    return warnungen


if __name__ == "__main__":
    # Smoke: in-memory, keine App-DB nötig
    verbindung = sqlite3.connect(":memory:")
    verbindung.execute(
        'CREATE TABLE "tblBeispielLand" ("strId" TEXT PRIMARY KEY, "strName" TEXT)'
    )
    print(import_warnung([("tblBeispielLand", ("strId",), "TEXT")]))
    print(upsert(verbindung, "tblBeispielLand", ("strId",),
                 {"strId": "A1", "strName": "Erster"}))   # inserted
    print(upsert(verbindung, "tblBeispielLand", ("strId",),
                 {"strId": "A1", "strName": "Zweiter"}))  # updated
    verbindung.commit()
    print(verbindung.execute(
        'SELECT "strId", "strName" FROM "tblBeispielLand"').fetchall())