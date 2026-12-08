# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: History-Tracking — Schreibseite (Konzept §18.9.2).

Ersatzt das Access/VBA-Pattern (mdlUtilAddEntries2TableHistory): Jede
fachrelevante Änderung an einer Entität wird als Zeile in eine parallele
`*History`-Tabelle geschrieben (Wer/wann/was/alt/neu), ohne die Quelltabelle
anzufassen. Der Browser dazu ist `history_browser_template.py`.

**Instanziierung durch den Code-Generator (Access-Import, §18.9):**

Der Generator leitet die History-Map automatisch aus dem erkannten Schema
ab — Regel: **jede Tabelle mit Suffix `History`** im Access-Schema (z.B.
`tblRequestHistory`, `tblRealisationPartHistory`) definiert ein Paar:

    Quelltabelle:   tblRequestHistory → tblRequest
    PK-Spalte:      die PK-Spalte der Quelltabelle (aus dem datenmodell)
    History-Spalten: dateModification, strWho, strField, strDescription,
                     strValue, strOldValue (Access-Konvention, §18.9.2)

Ergebnis ist ein konkretes `history.py` mit ausgefüllter HISTORY_MAP:

    HISTORY_MAP = {
        "tblRequest": ("tblRequestHistory", "strAfoId"),
        "tblKunde": ("tblKundeHistory", "lngKundeId"),
    }

**Grenzen / Konventionen des Templates:**

- History-Einträge sind append-only (kein Update/Delete) — Audit-Charakter.
- Fehlende Map-Einträge sind still (kein Fehler): wer eine Tabelle ohne
  History-Tabelle ändert, verursacht keinen Laufzeitfehler.
- Zeitstempel als ISO-String (Access-kompatibel), nicht als datetime-Objekt.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

# ------------------------------------------------------------- History-Map
# Generator ersetzt dieses Beispiel durch die aus den *History-Tabellen
# abgeleitete Map (siehe Modul-Docstring).

HISTORY_MAP: dict[str, tuple[str, str]] = {
    "tblBeispiel": ("tblBeispielHistory", "id"),
}


def _history_ziel(table: str) -> Optional[tuple[str, str]]:
    """ (hist_table, id_col) für eine Quertabelle oder None."""
    return HISTORY_MAP.get(table)


def _execute(sql: str, params: tuple) -> None:
    """DB-Schreibzugriff mit Fallback (Template-testbar ohne App-DB)."""
    try:
        from database import execute  # noqa: PLC0415
        execute(sql, params)
    except ImportError:
        return  # kein importierbares database-Modul → no-op


def _query_all(sql: str, params: tuple) -> list[dict]:
    try:
        from database import query_all  # noqa: PLC0415
        return query_all(sql, params)
    except ImportError:
        return []


# -------------------------------------------------------------------- API

def add_history_entry(table: str, entity_id: str, field: str,
                      old_value: str, new_value: str,
                      who: str = "system") -> None:
    """History-Eintrag schreiben — Ersatzt VBA AddEntries2TableHistory()."""
    ziel = _history_ziel(table)
    if not ziel:
        return  # Tabelle ohne History-Parallele → still überspringen

    hist_table, id_col = ziel
    description = f"{field} geändert von '{old_value}' auf '{new_value}'"
    now = datetime.now().isoformat()

    _execute(
        f'INSERT INTO "{hist_table}" '
        f'("{id_col}", "dateModification", "strWho", "strField", '
        f'"strDescription", "strValue", "strOldValue") '
        f'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (entity_id, now, who, field, description, new_value, old_value),
    )


def get_history(table: str, entity_id: str) -> list[dict]:
    """History-Einträge für eine Entität, neueste zuerst."""
    ziel = _history_ziel(table)
    if not ziel:
        return []

    hist_table, id_col = ziel
    return _query_all(
        f'SELECT * FROM "{hist_table}" WHERE "{id_col}" = ? '
        f'ORDER BY "dateModification" DESC',
        (entity_id,),
    )