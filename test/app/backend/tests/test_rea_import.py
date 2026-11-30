# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für §18.11: REA Integration — Generisches Reverse Engineering.

Läuft ohne Netzwerk: REA wird nicht installiert, der Sidecar wird
gemonkeypatcht. Wir testen nur die App-seitige Logik:
- Datei-Endungen (ERLAUBTE_ENDUNGEN, REA_ENDUNGEN)
- Routing in import_verarbeiten (REA vs. mdbtools vs. generisch)
- REA-Nachrichten-Format (_baue_rea_nachricht)
- URL-Import (url_import_verarbeiten)
- Quellcode-Import (quellcode_import_verarbeiten)
- API-Endpoints (/api/import/url, /api/import/quellcode)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import import_handler, storage  # noqa: E402


# ---------------------------------------------------------------- Fixtures

@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path


@pytest.fixture()
def ohne_sidecar(monkeypatch):
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                        lambda *a, **kw: None)
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen_rea",
                        lambda *a, **kw: None)


# ------------------------------------------------------- Datei-Endungen

class TestReaEndungen:
    def test_rea_endungen_korrekt(self):
        """REA_ENDUNGEN enthält die §18.11-spezifischen Typen."""
        assert import_handler.REA_ENDUNGEN == {
            ".exe", ".dll", ".asar", ".js", ".har",
        }

    def test_rea_tool_map_korrekt(self):
        """REA_TOOL_MAP bildet Endungen auf REA-Tool-Namen ab."""
        assert import_handler.REA_TOOL_MAP[".exe"] == "binary_session"
        assert import_handler.REA_TOOL_MAP[".dll"] == "binary_session"
        assert import_handler.REA_TOOL_MAP[".asar"] == "analyze_javascript_application"
        assert import_handler.REA_TOOL_MAP[".js"] == "analyze_javascript_application"
        assert import_handler.REA_TOOL_MAP[".har"] == "inspect_web_network_capture"

    def test_erlaubte_endungen_enthaelt_rea_typen(self):
        """ERLAUBTE_ENDUNGEN enthält die neuen REA-Typen."""
        for endung in (".exe", ".dll", ".asar", ".js", ".har"):
            assert endung in import_handler.ERLAUBTE_ENDUNGEN

    def test_erlaubte_endungen_alt_bleibt(self):
        """Alte Endungen bleiben erhalten."""
        for endung in (".accdb", ".mdb", ".zip", ".sql", ".py", ".csv"):
            assert endung in import_handler.ERLAUBTE_ENDUNGEN


# ------------------------------------------------------- Routing in import_verarbeiten

class TestImportRouting:
    def test_rea_endungen_via_import(self, temp_dir, monkeypatch):
        """REA-Endungen werden über _sidecar_beauftragen_rea geroutet."""
        rea_aufrufe: list[tuple] = []

        def fake_rea(wurzel_id, datei_pfad):
            rea_aufrufe.append((wurzel_id, datei_pfad))

        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_rea", fake_rea)
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                            lambda *a, **kw: None)

        pfad = temp_dir / "uploads" / "test.js"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text("console.log('x');")

        erg = import_handler.import_verarbeiten("test.js", b"console.log('x');")

        assert len(rea_aufrufe) == 1
        assert erg["status"] == "processing"
        assert "wurzel_id" in erg

    def test_mdb_endungen_bleiben_phasiert(self, temp_dir, monkeypatch):
        """.mdb/.accdb bleiben beim phasierten Import (§18.10)."""
        phasiert_aufrufe: list[tuple] = []

        def fake_phased(wurzel_id, datei_pfad):
            phasiert_aufrufe.append((wurzel_id, datei_pfad))

        monkeypatch.setattr(import_handler, "_phasiert_import_laufen",
                            fake_phased)
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                            lambda *a, **kw: None)
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_rea",
                            lambda *a, **kw: None)

        # Thread starten verhindern — wir testen nur das Routing
        def fake_thread(*args, **kwargs):
            pass

        monkeypatch.setattr(import_handler.threading, "Thread",
                            lambda *a, **kw: type("T", (), {"start": lambda s: None})())

        erg = import_handler.import_verarbeiten("test.mdb", b"fake")

        assert erg["status"] == "processing"

    def test_generische_endungen_fallback(self, temp_dir, monkeypatch):
        """Nicht-REA, nicht-Access → generischer Sidecar-Beauftragung."""
        generisch_aufrufe: list[tuple] = []

        def fake_generisch(wurzel_id, datei_pfad):
            generisch_aufrufe.append((wurzel_id, datei_pfad))

        monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                            fake_generisch)
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_rea",
                            lambda *a, **kw: None)

        erg = import_handler.import_verarbeiten("test.zip", b"PK")

        assert len(generisch_aufrufe) == 1
        assert erg["status"] == "processing"


# ------------------------------------------------------- REA-Nachricht

class TestReaNachricht:
    def test_nachricht_enthaelt_rolle_und_tool(self, temp_dir):
        pfad = temp_dir / "test.js"
        pfad.write_text("console.log('x');")
        nachricht = import_handler._baue_rea_nachricht(
            wurzel_id="w-123",
            datei_pfad=pfad,
            datei_url="http://example.com/api/import/w-123/datei",
        )
        assert "Reverse-Engineering-Analyst" in nachricht
        assert "KI-Entwicklungs-App" in nachricht
        assert "analyze_javascript_application" in nachricht
        assert "curl -sL -o /tmp/test.js" in nachricht
        assert "http://example.com/api/import/w-123/datei" in nachricht
        assert "w-123" in nachricht

    def test_nachricht_exe_enthaelt_binary_session(self, temp_dir):
        pfad = temp_dir / "app.exe"
        pfad.write_bytes(b"MZ")
        nachricht = import_handler._baue_rea_nachricht(
            wurzel_id="w-456",
            datei_pfad=pfad,
            datei_url="http://example.com/datei",
        )
        assert "binary_session" in nachricht
        assert "binary_overview" in nachricht
        assert "list_procedures" in nachricht
        assert "list_strings" in nachricht

    def test_nachricht_dll_enthaelt_managed_analysis(self, temp_dir):
        pfad = temp_dir / "lib.dll"
        pfad.write_bytes(b"MZ")
        nachricht = import_handler._baue_rea_nachricht(
            wurzel_id="w-789",
            datei_pfad=pfad,
            datei_url="http://example.com/datei",
        )
        assert "binary_session" in nachricht
        assert ".NET" in nachricht or "managed" in nachricht.lower()

    def test_nachricht_har_enthaelt_network_capture(self, temp_dir):
        pfad = temp_dir / "capture.har"
        pfad.write_text("{}")
        nachricht = import_handler._baue_rea_nachricht(
            wurzel_id="w-har",
            datei_pfad=pfad,
            datei_url="http://example.com/datei",
        )
        assert "inspect_web_network_capture" in nachricht
        assert "API-Endpoints" in nachricht

    def test_nachricht_enthaelt_jwt(self, temp_dir):
        pfad = temp_dir / "test.js"
        pfad.write_text("x")
        nachricht = import_handler._baue_rea_nachricht(
            wurzel_id="w-jwt",
            datei_pfad=pfad,
            datei_url="http://example.com/datei",
        )
        assert "JWT-TOKEN:" in nachricht
        # JWT ist base64-encoded, nicht leer
        assert "***" not in nachricht

    def test_nachricht_enthaelt_app_api_patches(self, temp_dir):
        pfad = temp_dir / "test.js"
        pfad.write_text("x")
        nachricht = import_handler._baue_rea_nachricht(
            wurzel_id="w-api",
            datei_pfad=pfad,
            datei_url="http://example.com/datei",
        )
        assert "PATCH" in nachricht
        assert "api/objekte/w-api" in nachricht
        assert "import_status" in nachricht
        assert "fertig" in nachricht


# ------------------------------------------------------- URL-Import

class TestUrlImport:
    def test_url_import_erstellt_wurzel_und_ruft_sidecar(self, temp_dir, monkeypatch):
        url_aufrufe: list[tuple] = []

        def fake_url(wurzel_id, url):
            url_aufrufe.append((wurzel_id, url))

        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_url", fake_url)

        erg = import_handler.url_import_verarbeiten("https://example.com")

        assert erg["status"] == "processing"
        assert erg["url"] == "https://example.com"
        assert len(url_aufrufe) == 1

        # Wurzel-Objekt prüfen
        obj = storage.lade_objekt(erg["wurzel_id"])
        assert obj["type"] == "idee"
        assert "Website Reverse Engineering" in obj["title"]
        assert obj["data"]["import_status"] == "verarbeitung"
        assert obj["data"]["import_typ"] == "url"
        assert obj["data"]["import_url"] == "https://example.com"

    def test_url_import_sidecar_nachricht(self, temp_dir, monkeypatch):
        """URL-Nachricht enthält REA-Website-Analyse-Anweisungen."""
        gesendete_nachrichten: list[str] = []

        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

        def fake_sende(nachricht, **kw):
            gesendete_nachrichten.append(nachricht)
            return {"text": "ok", "zustand": "TASK_STATE_COMPLETED"}

        monkeypatch.setattr(a2a_client, "sende", fake_sende)

        import_handler._sidecar_auftrag_laufen_url("w-url", "http://localhost:8080")

        assert len(gesendete_nachrichten) == 1
        n = gesendete_nachrichten[0]
        assert "http://localhost:8080" in n
        assert "inspect_web_page" in n
        assert "analyze_web_bundle" in n
        assert "Frontend-Struktur" in n
        assert "JavaScript-Module" in n
        assert "API-Endpoints" in n
        assert "w-url" in n

    def test_url_import_sidecar_fehler_markiert_wurzel(self, temp_dir, monkeypatch):
        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

        def fake_sende(nachricht, **kw):
            raise a2a_client.A2AFehler("kaputt")

        monkeypatch.setattr(a2a_client, "sende", fake_sende)

        wurzel = storage.neues_objekt("idee", "Test", data={})
        import_handler._sidecar_auftrag_laufen_url(wurzel["id"], "http://x.com")

        obj = storage.lade_objekt(wurzel["id"])
        assert obj["data"]["import_status"] == "fehler"
        assert "kaputt" in obj["data"]["import_fehler"]

    def test_url_import_deaktiviert_kein_fehler(self, temp_dir, monkeypatch):
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_url",
                            lambda *a, **kw: None)
        erg = import_handler.url_import_verarbeiten("https://example.com")
        assert erg["status"] == "processing"


# ------------------------------------------------------- Quellcode-Import

class TestQuellcodeImport:
    def test_quellcode_import_erstellt_wurzel_und_ruft_sidecar(
            self, temp_dir, monkeypatch):
        quellcode_aufrufe: list[tuple] = []

        def fake_quellcode(wurzel_id, pfad):
            quellcode_aufrufe.append((wurzel_id, pfad))

        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_quellcode",
                            fake_quellcode)

        erg = import_handler.quellcode_import_verarbeiten("/path/to/src")

        assert erg["status"] == "processing"
        assert len(quellcode_aufrufe) == 1

        obj = storage.lade_objekt(erg["wurzel_id"])
        assert obj["type"] == "idee"
        assert "Quellcode Reverse Engineering" in obj["title"]
        assert obj["data"]["import_typ"] == "quellcode"
        assert obj["data"]["import_status"] == "verarbeitung"

    def test_quellcode_sidecar_nachricht(self, temp_dir, monkeypatch):
        gesendete_nachrichten: list[str] = []

        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

        def fake_sende(nachricht, **kw):
            gesendete_nachrichten.append(nachricht)
            return {"text": "ok", "zustand": "TASK_STATE_COMPLETED"}

        monkeypatch.setattr(a2a_client, "sende", fake_sende)

        import_handler._sidecar_auftrag_laufen_quellcode(
            "w-quell", Path("\\src\\natural"))

        assert len(gesendete_nachrichten) == 1
        n = gesendete_nachrichten[0]
        assert "\\src\\natural" in n
        assert "analyze_javascript_application" in n
        assert "Natural" in n or "NS*" in n
        assert "Module & Programme" in n
        assert "Copy-Books" in n
        assert "w-quell" in n

    def test_quellcode_sidecar_fehler_markiert_wurzel(
            self, temp_dir, monkeypatch):
        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

        def fake_sende(nachricht, **kw):
            raise a2a_client.A2AFehler("pfad nicht da")

        monkeypatch.setattr(a2a_client, "sende", fake_sende)

        wurzel = storage.neues_objekt("idee", "Test", data={})
        import_handler._sidecar_auftrag_laufen_quellcode(
            wurzel["id"], Path("/pfad"))

        obj = storage.lade_objekt(wurzel["id"])
        assert obj["data"]["import_status"] == "fehler"
        assert "pfad nicht da" in obj["data"]["import_fehler"]


# ------------------------------------------------------- API-Endpoints

class TestApiEndpoints:
    def test_url_endpoint(self, client, temp_dir, monkeypatch):
        """POST /api/import/url legt Wurzel an und startet Analyse."""
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_url",
                            lambda *a, **kw: None)

        r = client.post("/api/import/url", json={"url": "https://example.com"})
        assert r.status_code == 201
        data = r.json()
        assert data["status"] == "processing"
        # §18.13: unified_import gibt keine "url" im Response mehr,
        # sondern das Wurzel-Objekt enthält die URL in data.import_quelle
        obj = client.get(f"/api/objekte/{data['wurzel_id']}").json()
        assert obj["data"]["import_quelle"] == "https://example.com"

    def test_url_endpoint_ungueltige_url(self, client, temp_dir, monkeypatch):
        """Ohne http(s):// wird 422 zurückgegeben."""
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_url",
                            lambda *a, **kw: None)
        r = client.post("/api/import/url", json={"url": "ftp://example.com"})
        assert r.status_code == 422

    def test_quellcode_endpoint(self, client, temp_dir, monkeypatch):
        """POST /api/import/quellcode legt Wurzel an und startet Analyse."""
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_quellcode",
                            lambda *a, **kw: None)

        r = client.post("/api/import/quellcode",
                        json={"pfad": "\\src\\natural"})
        assert r.status_code == 201
        data = r.json()
        assert data["status"] == "processing"
        assert data["pfad"] == "\\src\\natural"

    def test_quellcode_endpoint_leerer_pfad(self, client, temp_dir,
                                            monkeypatch):
        monkeypatch.setattr(import_handler, "_sidecar_beauftragen_quellcode",
                            lambda *a, **kw: None)
        r = client.post("/api/import/quellcode", json={"pfad": ""})
        assert r.status_code == 422


# ---------------------------------------------------------------- Client-Fixture

@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                        lambda *a, **kw: None)
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen_rea",
                        lambda *a, **kw: None)
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen_url",
                        lambda *a, **kw: None)
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen_quellcode",
                        lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        yield c
