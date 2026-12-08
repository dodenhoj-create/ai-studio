# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für GET/PUT /api/objekte/{id}/code (Konzept §18.10)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """TestClient mit temporärem DATA_DIR."""
    import backend.storage as storage_mod
    monkeypatch.setattr(storage_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage_mod, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage_mod, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    return TestClient(app)


def _code_objekt(client, data=None):
    """Hilfsfunktion: Code-Objekt anlegen."""
    r = client.post("/api/objekte", json={
        "type": "code", "title": "Test-Code",
        "parent": None, "beschreibung": "", "data": data or {},
    })
    assert r.status_code == 201
    return r.json()


class TestGetCode:
    def test_snippet_modus(self, client):
        """GET /code mit data.code (Snippet) liefert den Code direkt."""
        obj = _code_objekt(client, {"code": "print('hello')", "sprache": "python"})
        r = client.get(f"/api/objekte/{obj['id']}/code")
        assert r.status_code == 200
        d = r.json()
        assert d["code"] == "print('hello')"
        assert d["sprache"] == "python"
        assert d["pfad"] == ""

    def test_pfad_modus(self, client, tmp_path):
        """GET /code mit data.pfad liest von Disk."""
        # Datei anlegen (relativ zu APP_DIR/data — via DATA_DIR)
        import backend.storage as storage_mod
        data_dir = storage_mod.DATA_DIR
        ziel = data_dir / "generiert" / "test-123" / "main.py"
        ziel.parent.mkdir(parents=True)
        ziel.write_text("# Test-Datei\n")

        obj = _code_objekt(client, {"pfad": "generiert/test-123/main.py", "sprache": "python"})
        r = client.get(f"/api/objekte/{obj['id']}/code")
        assert r.status_code == 200
        d = r.json()
        assert d["code"] == "# Test-Datei\n"
        assert d["sprache"] == "python"
        assert d["pfad"] == "generiert/test-123/main.py"

    def test_leer_warnung(self, client):
        """GET /code ohne pfad/code liefert Warnung."""
        obj = _code_objekt(client, {})
        r = client.get(f"/api/objekte/{obj['id']}/code")
        assert r.status_code == 200
        d = r.json()
        assert d["code"] == ""
        assert "warnung" in d

    def test_nicht_gefunden(self, client):
        r = client.get("/api/objekte/gibts-nicht/code")
        assert r.status_code == 404


class TestPutCode:
    def test_snippet_speichern(self, client):
        """PUT /code ohne pfad speichert in data.code."""
        obj = _code_objekt(client, {})
        r = client.put(f"/api/objekte/{obj['id']}/code", json={"code": "x = 1"})
        assert r.status_code == 200
        assert r.json()["status"] == "gespeichert"
        # Verifiziere: data.code wurde gesetzt
        r2 = client.get(f"/api/objekte/{obj['id']}")
        assert r2.json()["data"]["code"] == "x = 1"

    def test_pfad_schreiben(self, client, tmp_path):
        """PUT /code mit pfad schreibt auf Disk."""
        import backend.storage as storage_mod
        data_dir = storage_mod.DATA_DIR
        obj = _code_objekt(client, {"pfad": "generiert/test-456/out.py", "sprache": "python"})
        r = client.put(f"/api/objekte/{obj['id']}/code", json={"code": "y = 2"})
        assert r.status_code == 200
        # Datei wurde geschrieben
        assert (data_dir / "generiert" / "test-456" / "out.py").read_text() == "y = 2"

    def test_modified_aktualisiert(self, client):
        """PUT /code aktualisiert den modified-Timestamp."""
        obj = _code_objekt(client, {})
        alt = obj["modified"]
        client.put(f"/api/objekte/{obj['id']}/code", json={"code": "z = 3"})
        neu = client.get(f"/api/objekte/{obj['id']}").json()["modified"]
        assert neu >= alt  # Zeit gleich oder neuer


class TestPfadAufloesung:
    """Pfad-Auflösung relativ zu APP_DIR (Repo-Datei) bzw. DATA_DIR (§18.10)."""

    def test_app_dir_hat_vorrang(self, client):
        """Existiert die Datei unter APP_DIR, wird sie gelesen (z.B. start.sh)."""
        obj = _code_objekt(client, {"pfad": "backend/main.py", "sprache": "python"})
        d = client.get(f"/api/objekte/{obj['id']}/code").json()
        assert "warnung" not in d
        assert "FastAPI" in d["code"]

    def test_parent_pfad_erlaubt(self, client, monkeypatch, tmp_path):
        """'..' verlässt das App-Verzeichnis (Projekt-Dokumente im Root).

        Hermetisch (t_7665ef20): Der alte Konzept-Mount (/konzept.md) ist
        entfernt — kein Container-Mount mehr nötig. DATA_DIR zeigt auf einen
        tmp-Unterordner, die Datei liegt per '../datei.md' daneben, außerhalb
        des App-Verzeichnisses — der Auflösungs-Mechanismus bleibt geprüft.
        """
        import backend.main as main_mod
        monkeypatch.setattr(main_mod.storage, "DATA_DIR", tmp_path / "data")
        quelle = tmp_path / "projektdok.md"
        quelle.write_text("# Projekt-Dokument\n" + "Zeile\n" * 30,
                          encoding="utf-8")
        obj = _code_objekt(client, {"pfad": "../projektdok.md",
                                    "sprache": "markdown"})
        d = client.get(f"/api/objekte/{obj['id']}/code").json()
        assert "warnung" not in d
        assert len(d["code"]) > 100

    def test_data_dir_fallback(self, client):
        """Fehlt die Datei unter APP_DIR, greift DATA_DIR (generierte Dateien)."""
        import backend.storage as storage_mod
        ziel = storage_mod.DATA_DIR / "generiert" / "abc" / "modul.py"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text("# generiert\n")
        obj = _code_objekt(client, {"pfad": "generiert/abc/modul.py", "sprache": "python"})
        assert client.get(f"/api/objekte/{obj['id']}/code").json()["code"] == "# generiert\n"

    def test_fehlende_datei_warnung(self, client):
        """Nicht existierender Pfad -> Warnung statt Fehler."""
        obj = _code_objekt(client, {"pfad": "backend/gibts-nicht.py", "sprache": "python"})
        d = client.get(f"/api/objekte/{obj['id']}/code").json()
        assert d["code"] == ""
        assert "Datei nicht gefunden" in d["warnung"]


class TestCodePfadNachGenerierung:
    """Konzept §18.10: Generierung setzt data.pfad + data.sprache am Objekt."""

    @pytest.fixture()
    def _storage(self, tmp_path, monkeypatch):
        import backend.storage as storage_mod
        monkeypatch.setattr(storage_mod, "DATA_DIR", tmp_path)
        monkeypatch.setattr(storage_mod, "OBJEKTE_DIR", tmp_path / "objekte")
        monkeypatch.setattr(storage_mod, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
        monkeypatch.setattr(storage_mod, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
        return storage_mod

    def test_setze_code_pfad_relativ_zu_data_dir(self, _storage):
        """_setze_code_pfad speichert den Pfad relativ zu DATA_DIR."""
        from backend import generator
        obj = _storage.neues_objekt("code", "Modul", data={})
        abs_pfad = str(_storage.DATA_DIR / "generiert" / obj["id"] / "modul.py")
        generator._setze_code_pfad(obj["id"], abs_pfad, "python")
        d = _storage.lade_objekt(obj["id"])["data"]
        assert d["pfad"] == f"generiert/{obj['id']}/modul.py"
        assert d["sprache"] == "python"

    def test_generiere_code_allgemein_setzt_pfad(self, _storage, monkeypatch):
        """generiere_code_allgemein verknüpft das Code-Objekt (§18.10)."""
        from backend import generator, llm
        obj = _storage.neues_objekt("code", "Modul", data={})
        monkeypatch.setattr(llm, "chat_json",
                            lambda *a, **k: {"datei": "modul.py", "code": "x = 1\n"})
        monkeypatch.setattr(generator, "chat_json",
                            lambda *a, **k: {"datei": "modul.py", "code": "x = 1\n"})
        generator.generiere_code_allgemein(obj["id"])
        d = _storage.lade_objekt(obj["id"])["data"]
        assert d["sprache"] == "python"
        assert d["pfad"] == f"generiert/{obj['id']}/modul.py"
        assert (_storage.DATA_DIR / d["pfad"]).read_text() == "x = 1\n"

    def test_generierung_ist_ueber_code_endpoint_lesbar(self, _storage, monkeypatch):
        """Roundtrip: generierter Code ist via GET /code abrufbar (§18.10)."""
        from backend import generator
        from backend.main import app
        client = TestClient(app)
        obj = _storage.neues_objekt("code", "Modul", data={})
        monkeypatch.setattr(generator, "chat_json",
                            lambda *a, **k: {"datei": "m.py", "code": "y = 2\n"})
        generator.generiere_code_allgemein(obj["id"])
        d = client.get(f"/api/objekte/{obj['id']}/code").json()
        assert d["code"] == "y = 2\n"
        assert d["sprache"] == "python"
        assert d["pfad"] == f"generiert/{obj['id']}/m.py"