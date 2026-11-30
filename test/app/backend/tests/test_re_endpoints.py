# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: §18.23 REST-Endpoints pro RE-Schritt.

Netzwerkfrei — Storage läuft auf einem Temp-Verzeichnis. Geprüft wird:
- POST /api/import/{id}/schema (synchron, idempotent)
- POST /api/import/{id}/phasen (async 202)
- POST /api/import/{id}/analyse (async 202)
- POST /api/import/{id}/analyse/{kid} (async 202)
- GET /api/import/{id}/status-matrix (Gesamtstatus)
- POST /api/objekte/{id}/transformieren (bestehend, §18.22)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import import_handler, storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                        lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        yield c


# ---------------------------------------------------------------- Schema

class TestSchemaEndpoint:
    def test_schema_retrigger_erfolg(self, client, temp_dir, monkeypatch):
        """POST /api/import/{id}/schema extrahiert Schema erneut."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})

        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblA\ntblB"
            if "mdb-schema" in cmd:
                return ("CREATE TABLE [tblA] (\n\t[X]\tText (10)\n);\n"
                        "CREATE TABLE [tblB] (\n\t[Y]\tText (10)\n);\n")
            if "mdb-export" in cmd:
                return "1"
            return ""
        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)

        r = client.post(f"/api/import/{wurzel['id']}/schema")
        assert r.status_code == 200
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert data["tabellen"] == 2
        assert data["queries"] == 0

        # Schema ist am Objekt gespeichert
        obj = storage.lade_objekt(wurzel["id"])
        assert "schema" in obj["data"]
        assert obj["data"]["schema"]["tabellen"] == ["tblA", "tblB"]

    def test_schema_retrigger_idempotent(self, client, temp_dir, monkeypatch):
        """Schema kann mehrfach aufgerufen werden (idempotent)."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})

        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblA"
            if "mdb-schema" in cmd:
                return "CREATE TABLE [tblA] (\n\t[X]\tText (10)\n);"
            if "mdb-export" in cmd:
                return "1"
            return ""
        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)

        r1 = client.post(f"/api/import/{wurzel['id']}/schema")
        r2 = client.post(f"/api/import/{wurzel['id']}/schema")
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json()["tabellen"] == r2.json()["tabellen"]

    def test_schema_ohne_datei_404(self, client, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test")
        r = client.post(f"/api/import/{wurzel['id']}/schema")
        assert r.status_code == 404

    def test_schema_keine_access_datei_422(self, client, temp_dir):
        pfad = temp_dir / "test.zip"
        pfad.write_bytes(b"PK")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.zip"})
        r = client.post(f"/api/import/{wurzel['id']}/schema")
        assert r.status_code == 422


# ---------------------------------------------------------------- Phasen

class TestPhasenEndpoint:
    def test_phasen_retrigger_erfolg(self, client, temp_dir, monkeypatch):
        """POST /api/import/{id}/phasen legt Theme-Kinder an (202 async)."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        schema = {
            "tabellen": ["tblSelectionX", "tblRequest"],
            "spalten": {t: [] for t in ["tblSelectionX", "tblRequest"]},
            "zeilenzahlen": {},
            "queries": [],
        }
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb",
            "schema": schema})

        # Nur die Zielfunktion stilllegen - NICHT threading.Thread global
        # mocken (der globale Mock zerschiesst anyios WorkerThread-Infra-
        # struktur im TestClient-Portal: der Client-Teardown haengt an
        # thread.join()- Forever). Ein echter Thread mit No-op-Target bleibt
        # unschaedlich.
        monkeypatch.setattr(import_handler, "erstelle_phase_kinder",
                            lambda *a, **kw: None)

        r = client.post(f"/api/import/{wurzel['id']}/phasen")
        assert r.status_code == 202
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert data["status"] == "phasen_gestartet"

    def test_phasen_ohne_schema_422(self, client, temp_dir):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})
        r = client.post(f"/api/import/{wurzel['id']}/phasen")
        assert r.status_code == 422
        assert "schema" in r.json()["detail"].lower()

    def test_phasen_nicht_gefunden_404(self, client):
        r = client.post("/api/import/gibts-nicht/phasen")
        assert r.status_code == 404


# ---------------------------------------------------------------- Analyse

class TestAnalyseEndpoint:
    def test_analyse_alle_kinder_202(self, client, temp_dir, monkeypatch):
        """POST /api/import/{id}/analyse analysiert alle Kinder (202)."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})
        kind = storage.neues_objekt("konzept", "Test-Kind", parent=wurzel["id"],
                                    data={"tabellen": ["tblA"]})

        # Nur die Zielfunktion stilllegen - NICHT threading.Thread global
        # mocken (zerstoert anyios WorkerThread-Infrastruktur im
        # TestClient-Portal -> Client-Teardown haengt in thread.join()).
        monkeypatch.setattr(import_handler, "sequenzielle_sidecar_calls",
                            lambda *a, **kw: None)
        r = client.post(f"/api/import/{wurzel['id']}/analyse")
        assert r.status_code == 202
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert data["status"] == "analyse_gestartet"
        assert data["kinder"] == 1

    def test_analyse_einzelnes_kind_202(self, client, temp_dir, monkeypatch):
        """POST /api/import/{id}/analyse/{kid} analysiert ein Kind (202)."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})
        kind = storage.neues_objekt("konzept", "Test-Kind", parent=wurzel["id"],
                                    data={"tabellen": ["tblA"]})

        # Nur die Zielfunktion stilllegen - NICHT threading.Thread global
        # mocken (zerstoert anyios WorkerThread-Infrastruktur im
        # TestClient-Portal -> Client-Teardown haengt in thread.join()).
        monkeypatch.setattr(import_handler, "sequenzielle_sidecar_calls",
                            lambda *a, **kw: None)

        r = client.post(f"/api/import/{wurzel['id']}/analyse/{kind['id']}")
        assert r.status_code == 202
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert data["kind_id"] == kind["id"]
        assert data["status"] == "analyse_gestartet"

    def test_analyse_kind_falsches_parent_422(self, client, temp_dir):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})
        andere_wurzel = storage.neues_objekt("idee", "Andere")
        kind = storage.neues_objekt("konzept", "Kind", parent=andere_wurzel["id"])
        r = client.post(f"/api/import/{wurzel['id']}/analyse/{kind['id']}")
        assert r.status_code == 422

    def test_analyse_kind_nicht_gefunden_404(self, client, temp_dir):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})
        r = client.post(f"/api/import/{wurzel['id']}/analyse/gibts-nicht")
        assert r.status_code == 404


# ---------------------------------------------------------------- Status-Matrix

class TestStatusMatrixEndpoint:
    def test_status_matrix_leer(self, client, temp_dir):
        """Status-Matrix ohne Kinder: alle Phasen nicht_gestartet."""
        wurzel = storage.neues_objekt("idee", "Test-Projekt")
        r = client.get(f"/api/import/{wurzel['id']}/status-matrix")
        assert r.status_code == 200
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert data["projekt_name"] == "Test-Projekt"
        assert data["phasen"]["schema"]["status"] == "nicht_gestartet"
        assert data["phasen"]["phasen"]["status"] == "nicht_gestartet"
        assert data["phasen"]["com"]["status"] == "nicht_gestartet"
        assert data["phasen"]["analyse"]["status"] == "nicht_gestartet"
        assert data["phasen"]["abstraktion"]["status"] == "nicht_gestartet"
        assert data["phasen"]["transformation"]["status"] == "nicht_gestartet"
        assert data["phasen"]["code_gen"]["status"] == "nicht_gestartet"
        assert data["kinder"] == []

    def test_status_matrix_mit_schema(self, client, temp_dir):
        """Status-Matrix mit Schema: schema=fertig, tabellen gezählt."""
        schema = {"tabellen": ["tblA", "tblB", "qryX"],
                  "spalten": {}, "zeilenzahlen": {}, "queries": ["qryX"]}
        wurzel = storage.neues_objekt("idee", "Test", data={"schema": schema})
        r = client.get(f"/api/import/{wurzel['id']}/status-matrix")
        assert r.status_code == 200
        data = r.json()
        assert data["phasen"]["schema"]["status"] == "fertig"
        assert data["phasen"]["schema"]["tabellen"] == 3

    def test_status_matrix_mit_kinder(self, client, temp_dir):
        """Status-Matrix mit Kindern: phasen=fertig, analyse-Status aus Kindern."""
        wurzel = storage.neues_objekt("idee", "Test")
        storage.neues_objekt("konzept", "Kind1", parent=wurzel["id"],
                             data={"import_status": "fertig"})
        storage.neues_objekt("konzept", "Kind2", parent=wurzel["id"],
                             data={"import_status": "fehler",
                                   "import_fehler": "Test-Fehler"})
        storage.neues_objekt("konzept", "Kind3", parent=wurzel["id"],
                             data={"import_status": "verarbeitung"})
        r = client.get(f"/api/import/{wurzel['id']}/status-matrix")
        assert r.status_code == 200
        data = r.json()
        assert data["phasen"]["phasen"]["status"] == "fertig"
        assert data["phasen"]["phasen"]["kinder"] == 3
        assert data["phasen"]["analyse"]["status"] == "in_arbeit"
        assert data["phasen"]["analyse"]["fertig"] == 1
        assert data["phasen"]["analyse"]["fehler"] == 1
        assert data["phasen"]["analyse"]["offen"] == 1
        assert len(data["kinder"]) == 3
        fehler_kind = next(k for k in data["kinder"] if k["status"] == "fehler")
        assert fehler_kind["fehler"] == "Test-Fehler"

    def test_status_matrix_nicht_gefunden(self, client):
        r = client.get("/api/import/gibts-nicht/status-matrix")
        assert r.status_code == 200
        assert r.json()["status"] == "nicht_gefunden"


# ---------------------------------------------------------------- Transformieren

class TestTransformierenEndpoint:
    def test_transformieren_design_erfolg(self, client, temp_dir):
        """POST /api/objekte/{id}/transformieren am design-Knoten (§18.22)."""
        design = storage.neues_objekt("design", "Alt-Design")
        r = client.post(f"/api/objekte/{design['id']}/transformieren")
        assert r.status_code == 200
        data = r.json()
        assert data["objekt"] == design["id"]
        assert len(data["varianten"]) == 3
        assert data["modell"] == "statisch"

    def test_transformieren_nicht_design_400(self, client, temp_dir):
        """Transformieren ist nur am design-Knoten erlaubt."""
        konzept = storage.neues_objekt("konzept", "Kein Design")
        r = client.post(f"/api/objekte/{konzept['id']}/transformieren")
        assert r.status_code == 400
        assert "design" in r.json()["detail"].lower()

    def test_transformieren_nicht_gefunden_404(self, client):
        r = client.post("/api/objekte/gibts-nicht/transformieren")
        assert r.status_code == 404


# ---------------------------------------------------------------- End-to-End

class TestReEndToEnd:
    def test_workflow_schema_bis_status(self, client, temp_dir, monkeypatch):
        """End-to-End: Schema extrahieren → Phasen → Status abfragen."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "RE-Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})

        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblSelectionLand\ntblRequest"
            if "mdb-schema" in cmd:
                return ("CREATE TABLE [tblSelectionLand] (\n\t[ID]\tLong Integer\n);\n"
                        "CREATE TABLE [tblRequest] (\n\t[ID]\tLong Integer\n);\n")
            if "mdb-export" in cmd:
                return "1"
            return ""
        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)

        # Schritt 1: Schema extrahieren
        r = client.post(f"/api/import/{wurzel['id']}/schema")
        assert r.status_code == 200
        assert r.json()["tabellen"] == 2

        # Schritt 2: Phasen anlegen (async — wir warten nicht)
        # Nur die Zielfunktion stilllegen - NICHT threading.Thread global
        # mocken (zerstoert anyios WorkerThread-Infrastruktur im
        # TestClient-Portal -> Client-Teardown haengt in thread.join()).
        monkeypatch.setattr(import_handler, "erstelle_phase_kinder",
                            lambda *a, **kw: None)
        r = client.post(f"/api/import/{wurzel['id']}/phasen")
        assert r.status_code == 202

        # Schritt 3: Status abfragen
        r = client.get(f"/api/import/{wurzel['id']}/status-matrix")
        assert r.status_code == 200
        data = r.json()
        assert data["phasen"]["schema"]["status"] == "fertig"
        assert data["phasen"]["phasen"]["status"] == "nicht_gestartet"  # async, noch nicht gelaufen
