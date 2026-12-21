# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für §18.12: win32com Access Forms/Reports/VBA Extraktion via COM.

Mock-basiert (ohne echtes Access) — COM-Calls werden via subprocess-Mock oder
direkter Funktions-Mock gefaked. Läuft auf jedem OS.
"""
import json
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import import_handler, storage  # noqa: E402


# ---------------------------------------------------------------- Fixtures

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


# ------------------------------------------------------- extrahiere_com_objekte

class TestExtrahiereComObjekte:
    def test_nicht_access_datei_liefert_none(self, temp_dir):
        pfad = temp_dir / "x.zip"
        pfad.write_bytes(b"PK")
        assert import_handler.extrahiere_com_objekte(pfad) is None

    def test_pywin32_nicht_installiert_liefert_none(self, temp_dir, monkeypatch):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        monkeypatch.setitem(sys.modules, "win32com.client", None)
        assert import_handler.extrahiere_com_objekte(pfad) is None

    def test_com_erfolg_parst_json(self, temp_dir, monkeypatch):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        # jetdb-Pfad (Primary) überspringen — wir testen den COM-Fallback.
        import backend.extrahiere_access_jetdb as _jetdb
        monkeypatch.setattr(_jetdb, "extrahiere_alles",
                            lambda *a, **kw: (_ for _ in ()).throw(
                                ImportError("jetdb mock-disabled for test")))

        # pywin32 im venv nicht installiert — Mock-Modul einsetzen, damit der
        # Availability-Check in _extrahiere_com_objekte_lokal durchgeht.
        import types
        fake_win32com = types.ModuleType("win32com")
        fake_win32com_client = types.ModuleType("win32com.client")
        fake_win32com.client = fake_win32com_client
        monkeypatch.setitem(sys.modules, "win32com", fake_win32com)
        monkeypatch.setitem(sys.modules, "win32com.client", fake_win32com_client)

        fake_json = json.dumps({
            "forms": [{"name": "frmMain", "type": "Form"}],
            "reports": [{"name": "rptOverview", "type": "Report"}],
            "macros": [{"name": "AutoExec", "type": "Macro"}],
            "module": [{"name": "modUtils", "type": "Module"}],
            "relations": [{"name": "rel1", "table": "tblA",
                           "foreignTable": "tblB", "fields": []}],
            "vba_code": {"modUtils": "Sub Test()\nEnd Sub"},
        })

        mock_result = MagicMock()
        mock_result.stdout = fake_json
        mock_result.returncode = 0

        with patch("subprocess.run", return_value=mock_result) as mock_run:
            result = import_handler.extrahiere_com_objekte(pfad)

        assert result is not None
        assert len(result["forms"]) == 1
        assert result["forms"][0]["name"] == "frmMain"
        assert result["vba_code"]["modUtils"] == "Sub Test()\nEnd Sub"
        # Prüfe dass --vba Flag mitgegeben wurde
        assert "--vba" in mock_run.call_args[0][0]

    def test_com_fehler_liefert_none(self, temp_dir, monkeypatch):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        with patch("subprocess.run",
                   side_effect=Exception("COM-Fehler")):
            result = import_handler.extrahiere_com_objekte(pfad)

        assert result is None

    def test_com_timeout_liefert_none(self, temp_dir, monkeypatch):
        import subprocess
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        with patch("subprocess.run",
                   side_effect=subprocess.TimeoutExpired("cmd", 300)):
            result = import_handler.extrahiere_com_objekte(pfad)

        assert result is None

    def test_com_ungueltiges_json_liefert_none(self, temp_dir, monkeypatch):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        # jetdb-Pfad überspringen — wir testen den COM-Fallback.
        import backend.extrahiere_access_jetdb as _jetdb
        monkeypatch.setattr(_jetdb, "extrahiere_alles",
                            lambda *a, **kw: (_ for _ in ()).throw(
                                ImportError("jetdb mock-disabled for test")))

        mock_result = MagicMock()
        mock_result.stdout = "kein json"
        mock_result.returncode = 0

        with patch("subprocess.run", return_value=mock_result):
            result = import_handler.extrahiere_com_objekte(pfad)

        assert result is None


# ------------------------------------------------------- erstelle_com_kinder

class TestErstelleComKinder:
    def test_forms_kinder_werden_angelegt(self, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test")
        com_daten = {
            "forms": [{"name": "frmMain", "type": "Form"}],
            "reports": [],
            "macros": [],
            "module": [],
            "relations": [],
            "vba_code": {"Form_frmMain": "Private Sub Command0_Click()\nEnd Sub"},
        }
        kinder = import_handler.erstelle_com_kinder(wurzel["id"], com_daten)

        assert len(kinder) == 1
        assert kinder[0]["type"] == "konzept"
        assert kinder[0]["title"] == "Forms & VBA-Logic"
        assert kinder[0]["parent"] == wurzel["id"]
        assert kinder[0]["data"]["import_status"] == "fertig"
        assert kinder[0]["data"]["quelle"] == "win32com"
        assert "vba_code" in kinder[0]["data"]
        assert "Form_frmMain" in kinder[0]["data"]["vba_code"]

    def test_reports_macros_module_relations_kinder(self, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test")
        com_daten = {
            "forms": [],
            "reports": [{"name": "rpt1", "type": "Report"}],
            "macros": [{"name": "mcr1", "type": "Macro"}],
            "module": [{"name": "mod1", "type": "Module"}],
            "relations": [{"name": "rel1", "table": "t1",
                           "foreignTable": "t2", "fields": []}],
            "vba_code": {},
        }
        kinder = import_handler.erstelle_com_kinder(wurzel["id"], com_daten)

        assert len(kinder) == 4
        titles = {k["title"] for k in kinder}
        assert "Reports" in titles
        assert "Macros" in titles
        assert "VBA-Module" in titles
        assert "Beziehungen (Relations)" in titles
        assert all(k["type"] in ("konzept", "datenmodell") for k in kinder)

    def test_leere_com_daten_ergeben_keine_kinder(self, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test")
        com_daten = {
            "forms": [], "reports": [], "macros": [],
            "module": [], "relations": [], "vba_code": {},
        }
        kinder = import_handler.erstelle_com_kinder(wurzel["id"], com_daten)
        assert kinder == []

    def test_vba_code_wird_aufgeteilt(self, temp_dir):
        """Form-Code geht zu Forms & VBA-Logic, Modul-Code zu VBA-Module."""
        wurzel = storage.neues_objekt("idee", "Test")
        com_daten = {
            "forms": [{"name": "frmMain", "type": "Form"}],
            "reports": [],
            "macros": [],
            "module": [{"name": "modUtils", "type": "Module"}],
            "relations": [],
            "vba_code": {
                "Form_frmMain": "Form-Code",
                "modUtils": "Modul-Code",
            },
        }
        kinder = import_handler.erstelle_com_kinder(wurzel["id"], com_daten)

        assert len(kinder) == 2
        forms_kind = next(k for k in kinder if k["title"] == "Forms & VBA-Logic")
        modul_kind = next(k for k in kinder if k["title"] == "VBA-Module")
        assert "Form_frmMain" in forms_kind["data"]["vba_code"]
        assert "modUtils" not in forms_kind["data"]["vba_code"]
        assert "modUtils" in modul_kind["data"]["vba_code"]
        assert "Form_frmMain" not in modul_kind["data"]["vba_code"]


# ------------------------------------------------------- Endpoints

class TestComExtrasEndpoints:
    def test_post_com_extras_erfolg(self, client, temp_dir, monkeypatch):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})

        fake_com = {
            "forms": [{"name": "frmMain", "type": "Form"}],
            "reports": [],
            "macros": [],
            "module": [{"name": "mod1", "type": "Module"}],
            "relations": [],
            "vba_code": {"mod1": "Sub X()\nEnd Sub"},
        }
        monkeypatch.setattr(import_handler, "extrahiere_com_objekte",
                            lambda p, *, wurzel_id=None: fake_com)

        r = client.post(f"/api/import/{wurzel['id']}/com-extras")
        assert r.status_code == 200
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert data["kinder_erstellt"] == 2
        assert len(data["kinder_ids"]) == 2

        # Wurzel-Objekt hat com_objekte gespeichert
        obj = storage.lade_objekt(wurzel["id"])
        assert obj["data"]["com_objekte"]["forms"] == fake_com["forms"]
        assert obj["data"]["vba_code_vorhanden"] is True

    def test_post_com_extras_keine_datei_404(self, client, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test")
        r = client.post(f"/api/import/{wurzel['id']}/com-extras")
        assert r.status_code == 404

    def test_post_com_extras_datei_nicht_gefunden_404(self, client, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(temp_dir / "gibts-nicht.accdb"),
            "import_quelle": "x.accdb"})
        r = client.post(f"/api/import/{wurzel['id']}/com-extras")
        assert r.status_code == 404

    def test_post_com_extras_com_nicht_verfuegbar_503(self, client, temp_dir,
                                                        monkeypatch):
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "test.accdb"})

        monkeypatch.setattr(import_handler, "extrahiere_com_objekte",
                            lambda p, *, wurzel_id=None: None)
        r = client.post(f"/api/import/{wurzel['id']}/com-extras")
        assert r.status_code == 503

    def test_get_com_extras_erfolg(self, client, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test", data={
            "com_objekte": {"forms": [{"name": "f1", "type": "Form"}]},
            "vba_code_vorhanden": True,
        })
        r = client.get(f"/api/import/{wurzel['id']}/com-extras")
        assert r.status_code == 200
        data = r.json()
        assert data["com_objekte"]["forms"][0]["name"] == "f1"
        assert data["vba_code_vorhanden"] is True

    def test_get_com_extras_ohne_daten_404(self, client, temp_dir):
        wurzel = storage.neues_objekt("idee", "Test")
        r = client.get(f"/api/import/{wurzel['id']}/com-extras")
        assert r.status_code == 404

    def test_get_com_extras_nicht_gefunden_404(self, client):
        r = client.get("/api/import/gibts-nicht/com-extras")
        assert r.status_code == 404


# ------------------------------------------------------- Integration

class TestPhasiertImportMitCom:
    def test_phasierter_import_integriert_com(self, temp_dir, monkeypatch):
        """§18.12: COM-Extraktion läuft nach Schema-Extraktion und Sidecar-Calls."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        # Mock mdbtools
        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblA"
            if "mdb-schema" in cmd:
                return "CREATE TABLE [tblA] (\n\t[X]\tText (10)\n);"
            if "mdb-export" in cmd:
                return "1"
            return ""
        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)

        # Mock Sidecar
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                            lambda *a, **kw: None)

        # Mock COM-Extraktion
        fake_com = {
            "forms": [{"name": "frmMain", "type": "Form"}],
            "reports": [],
            "macros": [],
            "module": [],
            "relations": [],
            "vba_code": {},
        }
        monkeypatch.setattr(import_handler, "extrahiere_com_objekte",
                            lambda p, *, wurzel_id=None: fake_com)

        # Threading mocken, damit import_verarbeiten keinen echten Thread startet
        mock_thread = MagicMock()
        monkeypatch.setattr(threading, "Thread", lambda *a, **kw: mock_thread)

        ergebnis = import_handler.import_verarbeiten("test.accdb", b"\x00\x01fake")
        wurzel_id = ergebnis["wurzel_id"]

        # Jetzt den echten phasierten Ablauf direkt aufrufen
        import_handler._phasiert_import_laufen(wurzel_id, pfad)

        # Wurzel-Objekt hat com_objekte
        obj = storage.lade_objekt(wurzel_id)
        assert "com_objekte" in obj["data"]
        assert obj["data"]["com_objekte"]["forms"] == fake_com["forms"]

        # COM-Kinder wurden angelegt
        kinder = [storage.lade_objekt(k) for k in obj.get("children") or []]
        com_kinder = [k for k in kinder
                      if k["data"].get("quelle") == "win32com"]
        assert len(com_kinder) == 1
        assert com_kinder[0]["title"] == "Forms & VBA-Logic"

    def test_phasierter_import_ohne_com_laeuft_weiter(self, temp_dir,
                                                        monkeypatch):
        """Wenn COM nicht verfügbar ist, läuft der Import trotzdem weiter."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblA"
            if "mdb-schema" in cmd:
                return "CREATE TABLE [tblA] (\n\t[X]\tText (10)\n);"
            if "mdb-export" in cmd:
                return "1"
            return ""
        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                            lambda *a, **kw: None)
        monkeypatch.setattr(import_handler, "extrahiere_com_objekte",
                            lambda p, *, wurzel_id=None: None)

        ergebnis = import_handler.import_verarbeiten("test.accdb", b"\x00\x01fake")
        wurzel_id = ergebnis["wurzel_id"]
        import_handler._phasiert_import_laufen(wurzel_id, pfad)

        obj = storage.lade_objekt(wurzel_id)
        assert "com_objekte" not in obj["data"]
        # Import ist trotzdem in "verarbeitung" (Sidecar-Calls liefen)
        assert obj["data"]["import_status"] == "verarbeitung"


# ----------------------------------------------------------------- §18.22 A2A

class TestExtrahiereComObjekteA2A:
    """Tests für den A2A-Pfad (Phase 4, §18.22): Sidecar → HermesLokal.

    Gemockt wird `a2a_client.com_extract_via_hermeslokal` — kein echter A2A-Call.
    """

    def test_a2a_deaktiviert_faellt_auf_lokal_zurueck(self, temp_dir,
                                                      monkeypatch):
        """A2A aus → lokaler Subprocess wird verwendet."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        from backend import a2a_client
        # A2A aus
        monkeypatch.setattr(a2a_client, "execution_aktiv", lambda: False)
        # Lokaler Pfad schlägt fehl (kein pywin32), aber es soll aufgerufen werden
        monkeypatch.setitem(sys.modules, "win32com.client", None)

        result = import_handler.extrahiere_com_objekte(pfad, wurzel_id="w-1")
        # Lokaler Pfad läuft, liefert None (pywin32 fehlt)
        assert result is None

    def test_a2a_pfad_wird_genutzt(self, temp_dir, monkeypatch):
        """A2A aktiv + wurzel_id → A2A-Call statt lokalem Subprocess."""
        pfad = temp_dir / "AVS.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "execution_aktiv", lambda: True)

        aufgerufen: dict = {}

        def fake_com_extract(accdb_url, accdb_name, jwt_token, return_to=None):
            aufgerufen["url"] = accdb_url
            aufgerufen["name"] = accdb_name
            aufgerufen["return_to"] = return_to
            return {
                "forms": [{"name": "frmMain"}],
                "reports": [],
                "macros": [],
                "module": [],
                "relations": [],
                "vba_code": {},
            }

        monkeypatch.setattr(a2a_client, "com_extract_via_hermeslokal",
                            fake_com_extract)
        # Lokaler Pfad darf NICHT aufgerufen werden
        monkeypatch.setattr(import_handler, "_extrahiere_com_objekte_lokal",
                            lambda p: pytest.fail("lokaler Pfad wurde aufgerufen"))

        result = import_handler.extrahiere_com_objekte(pfad, wurzel_id="w-root-1")

        assert result is not None
        assert result["forms"][0]["name"] == "frmMain"
        assert "w-root-1" in aufgerufen["url"]
        assert "AVS.accdb" in aufgerufen["name"]
        assert aufgerufen["return_to"].endswith("/com-extras")

    def test_a2a_fehler_faellt_auf_lokal_zurueck(self, temp_dir, monkeypatch):
        """A2A liefert Fehler → stiller Fallback auf lokalen Subprocess."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "execution_aktiv", lambda: True)

        def fehlerhafter_a2a(*args, **kwargs):
            raise a2a_client.A2AFehler("Netzwerkfehler (simuliert)")

        monkeypatch.setattr(a2a_client, "com_extract_via_hermeslokal",
                            fehlerhafter_a2a)

        lokal_aufgerufen: list[bool] = []

        def fake_lokal(p):
            lokal_aufgerufen.append(True)
            return {"forms": [], "reports": [], "macros": [],
                    "module": [], "relations": []}

        monkeypatch.setattr(import_handler, "_extrahiere_com_objekte_lokal",
                            fake_lokal)

        # Wichtig: der try/except in _extrahiere_com_objekte_via_a2a fängt
        # A2AFehler NICHT ab (sie läuft im Call-Stack nach oben durch
        # com_extract_via_hermeslokal — aber wenn com_extract_via_hermeslokal
        # selbst wirft, fängt der äußere try in _via_a2a es).
        result = import_handler.extrahiere_com_objekte(pfad, wurzel_id="w-1")

        assert lokal_aufgerufen, "lokaler Pfad wurde nicht aufgerufen"
        assert result is not None
        assert result["forms"] == []

    def test_ohne_wurzel_id_kein_a2a(self, temp_dir, monkeypatch):
        """Keine wurzel_id → A2A-Pfad wird nicht versucht."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        from backend import a2a_client
        a2a_aufgerufen: list[bool] = []
        monkeypatch.setattr(a2a_client, "execution_aktiv", lambda: True)
        monkeypatch.setattr(
            a2a_client, "com_extract_via_hermeslokal",
            lambda *a, **kw: a2a_aufgerufen.append(True) or {})
        monkeypatch.setitem(sys.modules, "win32com.client", None)

        result = import_handler.extrahiere_com_objekte(pfad)  # keine wurzel_id

        assert a2a_aufgerufen == []
        assert result is None  # pywin32 fehlt → lokal None
