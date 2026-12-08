# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""End-to-End-Test: Reverse-Engineering-Workflow (§18.21–§18.23).

Simuliert den kompletten Flow: Upload → Schema → Phasen → Analyse → Status.
Nutzt FastAPI TestClient mit gemockten externen Abhängigkeiten (mdbtools,
LLM, A2A, Threading).
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import import_handler, storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    return tmp_path


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    return tmp_path


def mock_mdbtools(cmd, **kw):
    """Realistische mdbtools-Antworten für die Test-DB."""
    if "mdb-tables" in cmd:
        return "tblSelectionLand\ntblSelectionStatus\ntblRequest\ntblRequestHistory\nqryUebersicht"
    if "mdb-schema" in cmd:
        return (
            "CREATE TABLE [tblSelectionLand] (\n"
            "\t[ID]\tLong Integer,\n"
            "\t[Land]\tText (50)\n"
            ");\n"
            "CREATE TABLE [tblSelectionStatus] (\n"
            "\t[ID]\tLong Integer,\n"
            "\t[Status]\tText (20)\n"
            ");\n"
            "CREATE TABLE [tblRequest] (\n"
            "\t[ID]\tLong Integer,\n"
            "\t[Titel]\tText (100),\n"
            "\t[StatusID]\tLong Integer\n"
            ");\n"
            "CREATE TABLE [tblRequestHistory] (\n"
            "\t[ID]\tLong Integer,\n"
            "\t[RequestID]\tLong Integer\n"
            ");\n"
            "CREATE TABLE [qryUebersicht] (\n"
            "\t[X]\tText (50)\n"
            ");\n"
        )
    if "mdb-export" in cmd:
        return "42"
    return ""


def mock_llm_chat(msgs, **kw):
    """LLM gibt eine statische Analyse zurück."""
    prompt = msgs[0]["content"] if msgs else ""
    assert "Analysiere" in prompt
    return "Diese Tabelle speichert Stammdaten für das AVS-System."


class TestReWorkflowEndToEnd:
    """End-to-End: Upload → Schema → Phasen → Analyse → Status."""

    def test_kompletter_workflow_sync(self, temp_dir, monkeypatch):
        """Synchroner Durchlauf ohne Threading (direkte Calls)."""
        # Setup
        pfad = temp_dir / "AVS.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Reverse Engineering: AVS", data={
            "import_pfad": str(pfad), "import_quelle": "AVS.accdb"})

        monkeypatch.setattr(import_handler, "_mdbtools_call", mock_mdbtools)
        from backend import llm
        monkeypatch.setattr(llm, "chat", mock_llm_chat)

        # Phase 2: Schema extrahieren
        schema = import_handler.extrahiere_schema(pfad)
        assert schema is not None
        assert len(schema["tabellen"]) == 5
        assert "qryUebersicht" in schema["queries"]

        # Schema am Wurzel-Objekt speichern (wie im Endpoint)
        data = dict(storage.lade_objekt(wurzel["id"]).get("data") or {})
        data["schema"] = schema
        storage.update_objekt(wurzel["id"], {"data": data}, user="ki")

        # Phase 3: Theme-Kinder anlegen
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], schema)
        assert len(kinder) >= 3  # Datenbankschema + Stammdaten + Auswertungen + Kern
        namen = {k["title"] for k in kinder}
        assert "Datenbankschema" in namen
        assert "Stammdaten & Domänenmodell" in namen
        assert "Auswertungen & Reporting" in namen

        # Phase 5: Analyse aller Kinder (synchron, ohne Threading)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)
        for k in kinder:
            obj = storage.lade_objekt(k["id"])
            assert obj["data"]["import_status"] == "fertig"
            assert "analyse_ergebnis" in obj["data"]

        # Status-Matrix abfragen (simuliert API-Call)
        obj = storage.lade_objekt(wurzel["id"])
        data = obj.get("data") or {}
        kinder_liste = []
        for kind_id in obj.get("children") or []:
            try:
                kind = storage.lade_objekt(kind_id)
                kind_data = kind.get("data") or {}
                kinder_liste.append({
                    "id": kind["id"],
                    "title": kind["title"],
                    "status": kind_data.get("import_status", "unbekannt"),
                })
            except storage.ObjektNichtGefunden:
                continue

        assert data.get("schema") is not None
        assert len(kinder_liste) == len(kinder)
        assert all(k["status"] == "fertig" for k in kinder_liste)

    def test_workflow_mit_api_endpoints(self, temp_dir, monkeypatch):
        """Workflow über die REST-Endpoints (mit gemocktem Threading)."""
        from fastapi.testclient import TestClient
        from backend import main

        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "RE-API-Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})

        monkeypatch.setattr(import_handler, "_mdbtools_call", mock_mdbtools)
        from backend import llm
        monkeypatch.setattr(llm, "chat", mock_llm_chat)

        # Threading-Targets stilllegen - NICHT threading.Thread global
        # mocken (zerstoert anyios WorkerThread-Infrastruktur im
        # TestClient-Portal -> Client-Teardown haengt in thread.join()).
        # Die Background-Logik rufen wir Synchron im Test auf (deterministisch).
        _orig_phase = import_handler.erstelle_phase_kinder
        _orig_seq = import_handler.sequenzielle_sidecar_calls
        monkeypatch.setattr(import_handler, "erstelle_phase_kinder",
                            lambda *a, **kw: [])
        monkeypatch.setattr(import_handler, "sequenzielle_sidecar_calls",
                            lambda *a, **kw: None)

        with TestClient(main.app) as client:
            # Phase 2: Schema
            r = client.post(f"/api/import/{wurzel['id']}/schema")
            assert r.status_code == 200
            assert r.json()["tabellen"] == 5

            # Phase 3: Phasen (202 async; Logik synchron nachziehen)
            r = client.post(f"/api/import/{wurzel['id']}/phasen")
            assert r.status_code == 202
            schema_now = (storage.lade_objekt(wurzel["id"]).get("data") or {}
                          ).get("schema")
            kinder = _orig_phase(wurzel["id"], schema_now)

            # Phase 5: Analyse (202 async; Logik synchron nachziehen)
            r = client.post(f"/api/import/{wurzel['id']}/analyse")
            assert r.status_code == 202
            assert r.json()["kinder"] >= 3
            _orig_seq(wurzel["id"], kinder, pfad)

            # Status abfragen
            r = client.get(f"/api/import/{wurzel['id']}/status-matrix")
            assert r.status_code == 200
            data = r.json()
            assert data["phasen"]["schema"]["status"] == "fertig"
            assert data["phasen"]["phasen"]["status"] == "fertig"
            assert data["phasen"]["analyse"]["fertig"] >= 3

    def test_retrigger_nach_fehler(self, temp_dir, monkeypatch):
        """Re-Trigger: Einzelnes Kind nach Fehler erneut analysieren."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Re-Trigger-Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})
        schema = {
            "tabellen": ["tblA", "tblB"],
            "spalten": {"tblA": [], "tblB": []},
            "zeilenzahlen": {},
            "queries": [],
        }
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], schema)
        fehler_kind = kinder[1]  # zweites Kind als "Fehler" markieren

        # Fehler simulieren
        storage.update_objekt(fehler_kind["id"], {"data": {
            **fehler_kind["data"],
            "import_status": "fehler",
            "import_fehler": "Simulierter Fehler",
        }}, user="ki")

        # Re-Trigger nur für dieses Kind
        monkeypatch.setattr(import_handler, "_mdbtools_call", mock_mdbtools)
        from backend import llm
        monkeypatch.setattr(llm, "chat", mock_llm_chat)

        import_handler.sequenzielle_sidecar_calls(wurzel["id"], [fehler_kind], pfad)

        obj = storage.lade_objekt(fehler_kind["id"])
        assert obj["data"]["import_status"] == "fertig"
        assert "import_fehler" not in obj["data"]  # Fehler wurde überschrieben
