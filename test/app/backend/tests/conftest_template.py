# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: pytest-conftest für generierte Backends (Konzept §16.6).

Entstanden aus den AVS-Learnings (105+ Regression-Tests): das generierte
Backend wird gegen einer KOPIE der echten Datenbank getestet — realistische
Datenmengen, isolierte Schreibzugriffe.

    REAL_DB  → tmp-Verzeichnis-Kopie (session-scoped)
    ENV      → <PREFIX>_DB_PATH + <PREFIX>_DEV_MODE=Wahr vor App-Import
    Reload   → importlib je Modul, das DB_PATH beim Binden einfriert
    Client   → fastapi.testclient.TestClient

Konkretes Generat: Der Code-Generator schreibt daraus ein `tests/conftest.py`
und ersetzt die Platzhalter am Dateianfang (NEXT: Konstantenblock).

Grenzen/Konventionen:

- Session-scoped DB-Kopie: alle Tests teilen EINE Kopie — Test-Reihenfolge
  kann Daten verändern. Tests mit eigenen Schreib-Assertion nutzen je-Test-
  Fixture `fresh_db` (Frischkopie je Test) oder löschen selbst auf.
- Env-Variablen werden vor dem ERSTEN App-Import gesetzt; module-level
  Konstanten in den Backend-Modulen (z.B. DB_PATH = os.environ[...]) lesen
  die Env beim Import — deshalb importlib.reload.
- users.json wird mitkopiert (Auth-Modul sucht sie neben der DB); fehlt es,
  wird ein leeres angelegt.
"""
from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
from pathlib import Path

import pytest

# ------------------------------------------------------------------ Platz-
# ------------------------------------------------------------ halter-Block
# Generator ersetzt je Projekt:
#   APP_PREFIX  : ENV-Präfix des generierten Backends ("AVS", "KREDIT", ...)
#   _SRC_DB     : Pfad zur echten SQLite-Datenbank, aus der kopiert wird
#   _USERS_FILE : users.json neben der DB (Auth-Modul) — leer = Dev-Modus
#   _MODULES    : zu reloadende Module in Reihenfolge; das letzte MUSS
#                 `app` als Attribut tragen (FastAPI-Instanz)
APP_PREFIX: str = "BEISPIEL"
_SRC_DB: Path = Path("C:/Daten/beispiel/beispiel.sqlite")
_USERS_FILE: Path = Path("C:/Daten/beispiel/users.json")
_MODULES: list[str] = ["database", "history", "auth", "main"]

_DEV = os.environ.get(f"{APP_PREFIX}_DEV_MODE", "").lower() in ("1", "true")


# ----------------------------------------------------------------- fixtures

@pytest.fixture(scope="session")
def test_db_path(tmp_path_factory) -> str:
    """Echte DB in ein session-scoped Temp-Verzeichnis kopieren."""
    db_dir = tmp_path_factory.mktemp("test_db")
    dst = db_dir / "test.sqlite"
    shutil.copy2(_SRC_DB, dst)

    if _USERS_FILE.exists():
        shutil.copy2(_USERS_FILE, db_dir / "users.json")
    else:
        (db_dir / "users.json").write_text('{"users": []}', encoding="utf-8")
    return str(dst)


@pytest.fixture(scope="session")
def app(test_db_path):
    """FastAPI-App mit Test-Konfiguration: Env + Reloads VOR Import."""
    os.environ[f"{APP_PREFIX}_DB_PATH"] = test_db_path
    os.environ[f"{APP_PREFIX}_DEV_MODE"] = "true"

    for mod_name in _MODULES:
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            continue  # optionales Modul (z.B. history) — überspringen
        importlib.reload(mod)

    main_mod = importlib.import_module(_MODULES[-1])
    return getattr(main_mod, "app")


@pytest.fixture(scope="session")
def client(app):
    """FastAPI TestClient (nutzt httpx under the hood)."""
    from fastapi.testclient import TestClient
    return TestClient(app)


@pytest.fixture()
def fresh_db(test_db_path, tmp_path) -> str:
    """Frischkopie der DB je Test — für Schreib-Tests mit Isolation."""
    dst = tmp_path / "fresh.sqlite"
    shutil.copy2(test_db_path, dst)
    return str(dst)


# ------------------------------------------------------------ Datenauszug

@pytest.fixture(scope="session")
def sample_data(test_db_path) -> dict:
    """Bekannte IDs/Counts aus der Test-DB für assertions übergreifend."""
    conn = sqlite3.connect(test_db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    tables = [r["name"] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    counts = {}
    for t in tables:
        try:
            counts[t] = cur.execute(f'SELECT COUNT(*) FROM "{t}"'
                                    ).fetchone()[0]
        except sqlite3.Error:
            continue

    # Erstes Beispiel-Entity mit id-Spalte (falls vorhanden)
    erstes = None
    for t in tables:
        if "History" in t:
            continue
        try:
            row = cur.execute(f'SELECT ROWID FROM "{t}" LIMIT 1').fetchone()
            if row:
                erstes = {"tabelle": t, "rowid": row[0]}
                break
        except sqlite3.Error:
            continue

    conn.close()
    return {"tabellen": tables, "counts": counts, "erstes_entity": erstes}
