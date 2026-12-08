# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für §18.10/§18.16: Phasierter Datenbank-Import.

§18.10:  Schema-Extraktion + Theme-Kinder (lokal, mdbtools).
§18.16:  Sidecar-Call mit JSON-Response statt JWT-Callback.
         sequenzielle_sidecar_calls() validiert das Sidecar-JSON
         und legt Objekte deterministisch an.
         Fallback: lokale Analyse (§18.10.2) wenn A2A aus.

Läuft ohne Netzwerk: mdbtools wird via monkeypatch gefaked,
A2A-Client wird gemonkeypatcht.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import import_handler, storage  # noqa: E402
from backend.a2a_client import A2AFehler  # noqa: E402


# ---------------------------------------------------------------- Fixtures

@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path


@pytest.fixture()
def ohne_sidecar(monkeypatch):
    """A2A explizit deaktiviert (sequenzielle_sidecar_calls → lokaler Pfad)."""
    monkeypatch.setenv("A2A_SIDECAR_ENABLED", "false")


@pytest.fixture()
def mit_sidecar_mock(monkeypatch):
    """A2A aktiviert mit gemocktem sende() — liefert gültiges JSON."""
    monkeypatch.setenv("A2A_SIDECAR_ENABLED", "true")
    calls: list[dict] = []

    def fake_sende(nachricht, **kw):
        calls.append({"nachricht": nachricht, **kw})
        return {
            "text": json.dumps({
                "beschreibung": f"Analyse für Kind {len(calls)}.",
                "datenmodell_kinder": [
                    {"title": f"Entitaet-{len(calls)}",
                     "beschreibung": "Auto-generiert",
                     "data": {"spalten": []}},
                ],
                "entscheidungstabellen": [],
            }),
            "zustand": "TASK_STATE_COMPLETED",
            "task_id": "t-1",
            "context_id": "c-1",
            "agent": "mock",
        }

    from backend import a2a_client
    monkeypatch.setattr(a2a_client, "sende", fake_sende)
    return calls


def _fake_mdbtools(cmd, **kw):
    """Standard-Fake für mdbtools — minimal, aber valide."""
    if "mdb-schema" in cmd:
        return "CREATE TABLE [tblA] (\n\t[X]\tText (10)\n);"
    if "mdb-export" in cmd:
        return "1"
    return ""


# ------------------------------------------------------- Schema-Extraktion

class TestSchemaExtraktion:
    def test_nicht_access_datei_liefert_none(self, temp_dir):
        pfad = temp_dir / "x.zip"
        pfad.write_bytes(b"PK")
        assert import_handler.extrahiere_schema(pfad) is None

    def test_extrahiere_schema_parst_tabellen_und_spalten(self, temp_dir,
                                                          monkeypatch):
        """Mock-Subprocess für mdbtools — wir prüfen nur das Parsing."""
        pfad = temp_dir / "test.accdb"
        pfad.write_bytes(b"\x00\x01fake")

        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblRequest\ntblRequestHistory\nqryUebersicht\ntblSelectionLand"
            if "mdb-schema" in cmd:
                return (
                    "CREATE TABLE [tblRequest]\n"
                    " (\n"
                    "\t[ID]\tLong Integer,\n"
                    "\t[Titel]\tText (100),\n"
                    "\t[StatusID]\tLong Integer\n"
                    ");\n"
                    "CREATE TABLE [tblRequestHistory]\n"
                    " (\n"
                    "\t[ID]\tLong Integer,\n"
                    "\t[RequestID]\tLong Integer\n"
                    ");\n"
                    "CREATE TABLE [qryUebersicht]\n"
                    " (\n"
                    "\t[X]\tText (50)\n"
                    ");\n"
                )
            if "mdb-export" in cmd:
                return "42"
            raise AssertionError(f"unbekannter Befehl: {cmd}")

        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)
        schema = import_handler.extrahiere_schema(pfad)

        assert schema is not None
        assert set(schema["tabellen"]) == {
            "tblRequest", "tblRequestHistory", "qryUebersicht", "tblSelectionLand"}
        spalten = schema["spalten"]["tblRequest"]
        assert {"name": "ID", "typ": "Long Integer"} in [
            {"name": s["name"], "typ": s["typ"]} for s in spalten]
        assert schema["zeilenzahlen"]["tblRequest"] == 42
        assert "qryUebersicht" in schema["queries"]

    def test_extrahiere_schema_merged_queries_in_tabellen(self, temp_dir,
                                                          monkeypatch):
        """qry* sollen in `queries` UND in `tabellen` stehen."""
        pfad = temp_dir / "t.accdb"
        pfad.write_bytes(b"\x00\x01fake"

        )

        def fake_mdbtools(cmd, **kw):
            if "mdb-tables" in cmd:
                return "tblA\nqryB"
            if "mdb-schema" in cmd:
                return ("CREATE TABLE [tblA] (\n\t[X]\tText (10)\n);")
            if "mdb-export" in cmd:
                return "1"
            return ""

        monkeypatch.setattr(import_handler, "_mdbtools_call", fake_mdbtools)
        schema = import_handler.extrahiere_schema(pfad)
        assert "qryB" in schema["tabellen"]
        assert "qryB" in schema["queries"]


# ------------------------------------------------------- Theme-Gruppierung

class TestThemeGruppierung:
    def _schema(self, tabellen):
        return {
            "tabellen": tabellen,
            "spalten": {t: [] for t in tabellen},
            "zeilenzahlen": {t: 0 for t in tabellen},
            "queries": [t for t in tabellen if t.startswith("qry")],
        }

    def test_tblselection_wird_stammdaten(self):
        schema = self._schema(["tblSelectionLand", "tblSelectionStatus",
                               "tblRequest", "qryX"])
        themes = import_handler.gruppiere_nach_thema(schema)
        namen = {t["name"] for t in themes}
        assert "Stammdaten & Domänenmodell" in namen
        stammdaten = next(t for t in themes
                          if t["name"] == "Stammdaten & Domänenmodell")
        assert set(stammdaten["tabellen"]) == {
            "tblSelectionLand", "tblSelectionStatus"}

    def test_history_tabellen_werden_haupttheme_zugeordnet(self):
        schema = self._schema(["tblRequest", "tblRequestHistory",
                               "tblSelectionX"])
        themes = import_handler.gruppiere_nach_thema(schema)
        # Anforderung-Theme soll beides enthalten
        afo = next(t for t in themes
                   if "Anforderung" in t["name"] or "Request" in t["name"])
        assert "tblRequest" in afo["tabellen"]
        assert "tblRequestHistory" in afo["tabellen"]

    def test_qry_wird_auswertung(self):
        schema = self._schema(["qryUebersicht", "qryDetails", "tblA"])
        themes = import_handler.gruppiere_nach_thema(schema)
        ausw = next(t for t in themes
                    if t["name"] == "Auswertungen & Reporting")
        assert set(ausw["tabellen"]) == {"qryUebersicht", "qryDetails"}

    def test_rest_tabellen_werden_kern_entitaeten(self):
        schema = self._schema(["tblSelectionX", "tblFoo", "tblBar", "qryY"])
        themes = import_handler.gruppiere_nach_thema(schema)
        namen = {t["name"] for t in themes}
        assert "Kern-Entitäten" in namen
        kern = next(t for t in themes if t["name"] == "Kern-Entitäten")
        assert set(kern["tabellen"]) == {"tblFoo", "tblBar"}

    def test_leere_datenbank_hat_nur_schema_kind(self):
        schema = self._schema([])
        themes = import_handler.gruppiere_nach_thema(schema)
        assert len(themes) == 1
        assert themes[0]["name"] == "Datenbankschema"

    def test_theme_gruppen_haben_immer_datenbankschema(self):
        schema = self._schema(["tblA"])
        themes = import_handler.gruppiere_nach_thema(schema)
        assert themes[0]["name"] == "Datenbankschema"
        assert "schema" in themes[0]["data"]


# ------------------------------------------------------- Phasen-Kinder

class TestPhasenKinder:
    def test_erstelle_phase_kinder_legt_konzept_objekte_an(self, temp_dir,
                                                           ohne_sidecar):
        schema = {
            "tabellen": ["tblSelectionX", "tblRequest", "tblFoo"],
            "spalten": {t: [] for t in ["tblSelectionX", "tblRequest", "tblFoo"]},
            "zeilenzahlen": {},
            "queries": [],
        }
        wurzel = storage.neues_objekt("idee", "Test")
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], schema)

        assert len(kinder) >= 2
        assert all(k["type"] == "konzept" for k in kinder)
        assert all(k["parent"] == wurzel["id"] for k in kinder)
        # Ein Kind sollte das Schema als Data tragen
        schema_kind = next(k for k in kinder
                           if k["data"].get("schema"))
        assert schema_kind["title"] == "Datenbankschema"
        assert schema_kind["data"]["schema"]["tabellen"] == schema["tabellen"]

    def test_phase_kinder_speichern_tabellen_liste(self, temp_dir,
                                                   ohne_sidecar):
        schema = {
            "tabellen": ["tblRequest", "tblRequestHistory"],
            "spalten": {t: [] for t in ["tblRequest", "tblRequestHistory"]},
            "zeilenzahlen": {},
            "queries": [],
        }
        wurzel = storage.neues_objekt("idee", "Test")
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], schema)
        afo = next(k for k in kinder if "Request" in k["title"]
                   or "Anforderung" in k["title"])
        assert afo["data"]["tabellen"] == ["tblRequest", "tblRequestHistory"]

    def test_erstelle_phase_kinder_leeres_schema(self, temp_dir,
                                                 ohne_sidecar):
        wurzel = storage.neues_objekt("idee", "Test")
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], {})
        assert len(kinder) == 1
        assert kinder[0]["title"] == "Datenbankschema"


# ------------------------------------------------------- Sequenzielle Calls

class TestSequenzielleSidecarCalls:
    """§18.16: Sidecar-Pfad (A2A aktiv) + Fallback-Pfad (A2A aus)."""

    def _setup(self, temp_dir, monkeypatch):
        """Wurzel + Kinder + Fake-Datei anlegen."""
        monkeypatch.setattr(import_handler, "_mdbtools_call", _fake_mdbtools)
        schema = {
            "tabellen": ["tblSelectionA", "tblRequestA"],
            "spalten": {t: [] for t in ["tblSelectionA", "tblRequestA"]},
            "zeilenzahlen": {},
            "queries": [],
        }
        pfad = temp_dir / "t.accdb"
        pfad.write_bytes(b"fake")
        wurzel = storage.neues_objekt("idee", "Test", data={
            "import_pfad": str(pfad), "import_quelle": "t.accdb"})
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], schema)
        return wurzel, kinder, pfad

    # --- Sidecar-Pfad (A2A aktiviert) ---

    def test_sidecar_json_wird_validiert_und_geschrieben(
            self, temp_dir, mit_sidecar_mock, monkeypatch):
        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        for k in kinder:
            obj = storage.lade_objekt(k["id"])
            assert obj["data"]["import_status"] == "fertig"
            # Neue Beschreibung vom Sidecar (nicht mehr "Phase: ...")
            assert "Phase:" not in (obj["beschreibung"] or "")

    def test_sidecar_legt_datenmodell_kinder_an(
            self, temp_dir, mit_sidecar_mock, monkeypatch):
        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        # Mindestens ein Kind hat jetzt datenmodell-Kinder
        wurzel_obj = storage.lade_objekt(wurzel["id"])
        gesamt_nachfahren = []
        for kind_id in wurzel_obj.get("children", []):
            kind_obj = storage.lade_objekt(kind_id)
            gesamt_nachfahren.extend(kind_obj.get("children", []))
        assert len(gesamt_nachfahren) > 0

        entitaeten = [storage.lade_objekt(i) for i in gesamt_nachfahren]
        assert any(o["type"] == "datenmodell" for o in entitaeten)
        assert all(o["data"]["import_status"] == "fertig"
                   for o in entitaeten)
        assert all(o["data"]["quelle"] == "sidecar_json"
                   for o in entitaeten)

    def test_ungueltiges_json_markiert_kind_als_fehler(
            self, temp_dir, monkeypatch):
        monkeypatch.setenv("A2A_SIDECAR_ENABLED", "true")

        def fake_sende_broken(nachricht, **kw):
            return {"text": "Kein JSON hier, nur Prosa.",
                    "zustand": "TASK_STATE_COMPLETED",
                    "task_id": "t", "context_id": "c", "agent": "mock"}

        from backend import a2a_client
        monkeypatch.setattr(a2a_client, "sende", fake_sende_broken)

        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        for k in kinder:
            obj = storage.lade_objekt(k["id"])
            assert obj["data"]["import_status"] == "fehler"
            assert "ungültig" in obj["data"]["import_fehler"]

    def test_a2a_fehler_faellt_auf_lokal_zurueck(
            self, temp_dir, monkeypatch):
        monkeypatch.setenv("A2A_SIDECAR_ENABLED", "true")

        def fake_sende_failure(nachricht, **kw):
            raise A2AFehler("Verbindung fehlgeschlagen")

        from backend import a2a_client, llm
        monkeypatch.setattr(a2a_client, "sende", fake_sende_failure)
        monkeypatch.setattr(llm, "chat",
                            lambda msgs, **kw: "Lokale Analyse-Zusammenfassung")

        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        for k in kinder:
            obj = storage.lade_objekt(k["id"])
            assert obj["data"]["import_status"] == "fertig"
            assert obj["beschreibung"] == "Lokale Analyse-Zusammenfassung"

    def test_sidecar_kein_jwt_im_meta(
            self, temp_dir, mit_sidecar_mock, monkeypatch):
        monkeypatch.setenv("A2A_SIDECAR_ENABLED", "true")
        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        for call in mit_sidecar_mock:
            meta_repr = str(call.get("meta", {})).lower()
            assert "jwt" not in meta_repr
            assert "token" not in meta_repr

    # --- Fallback-Pfad (A2A deaktiviert) ---

    def test_calls_lokal_wenn_a2a_aus(self, temp_dir, ohne_sidecar,
                                       monkeypatch):
        from backend import llm
        aufrufe: list[str] = []

        def fake_chat(msgs, **kw):
            aufrufe.append(msgs[0]["content"] if msgs else "")
            return "Analyse-Zusammenfassung"

        monkeypatch.setattr(llm, "chat", fake_chat)

        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        assert len(aufrufe) >= 2
        assert any("tblSelectionA" in a for a in aufrufe)
        for k in kinder:
            obj = storage.lade_objekt(k["id"])
            assert obj["data"]["import_status"] == "fertig"

    def test_fallback_fehler_markiert_kind_als_fehler(
            self, temp_dir, ohne_sidecar, monkeypatch):
        from backend import llm
        aufrufe: list[str] = []

        def fake_chat(msgs, **kw):
            prompt_text = msgs[0]["content"] if msgs else ""
            aufrufe.append(prompt_text)
            if "Stammdaten" in prompt_text:
                raise Exception("kaputt")
            return "Analyse-Zusammenfassung"

        monkeypatch.setattr(llm, "chat", fake_chat)

        wurzel, kinder, pfad = self._setup(temp_dir, monkeypatch)
        import_handler.sequenzielle_sidecar_calls(wurzel["id"], kinder, pfad)

        assert len(aufrufe) == len(kinder)
        for k in kinder:
            obj = storage.lade_objekt(k["id"])
            if "Stammdaten" in k["title"]:
                assert obj["data"]["import_status"] == "fehler"
            else:
                assert obj["data"]["import_status"] == "fertig"


# ------------------------------------------------------- Neue Endpoints

class TestNeueEndpoints:
    def test_schema_endpoint_liefert_gespeichertes_schema(self, client,
                                                          temp_dir,
                                                          ohne_sidecar,
                                                          monkeypatch):
        """GET /api/import/{id}/schema gibt schema.json aus data zurück."""
        schema = {"tabellen": ["tblA"], "spalten": {"tblA": []},
                  "zeilenzahlen": {}, "queries": []}
        wurzel = storage.neues_objekt("idee", "Test", data={"schema": schema})
        r = client.get(f"/api/import/{wurzel['id']}/schema")
        assert r.status_code == 200
        assert r.json()["schema"]["tabellen"] == ["tblA"]

    def test_schema_endpoint_ohne_schema_404(self, client, temp_dir,
                                             ohne_sidecar):
        wurzel = storage.neues_objekt("idee", "Test")
        r = client.get(f"/api/import/{wurzel['id']}/schema")
        assert r.status_code == 404

    def test_phasen_endpoint_liefert_kinder_status(self, client, temp_dir,
                                                   ohne_sidecar):
        schema = {"tabellen": ["tblA"], "spalten": {"tblA": []},
                  "zeilenzahlen": {}, "queries": []}
        wurzel = storage.neues_objekt("idee", "Test", data={"schema": schema})
        kinder = import_handler.erstelle_phase_kinder(wurzel["id"], schema)
        r = client.get(f"/api/import/{wurzel['id']}/phasen")
        assert r.status_code == 200
        data = r.json()
        assert data["wurzel_id"] == wurzel["id"]
        assert len(data["phasen"]) == len(kinder)
        assert all("id" in p and "title" in p and "status" in p
                   for p in data["phasen"])

    def test_phasen_endpoint_nicht_gefunden(self, client):
        r = client.get("/api/import/gibts-nicht/phasen")
        assert r.status_code == 404


# ------------------------------------------------------- Sidecar-Nachricht (§18.16)

class TestSidecarNachricht:
    def test_nachricht_ohne_jwt_und_callback(self, temp_dir):
        """§18.16: Kein JWT, kein PATCH-Callback, nur JSON-Output-Anweisung."""
        schema = {
            "tabellen": ["tblRequest"],
            "spalten": {"tblRequest": [{"name": "ID", "typ": "Long Integer"}]},
            "zeilenzahlen": {"tblRequest": 42},
            "queries": [],
        }
        nachricht = import_handler._baue_sidecar_nachricht(
            wurzel_id="w-123", kind_id="k-456",
            theme_name="Entitaet: Request",
            tabellen=["tblRequest"], schema=schema,
            datei_url="http://example.com/datei", datei_name="AVS.accdb",
        )

        assert "Projekt-Analyst" in nachricht
        assert "KI-Entwicklungs-App" in nachricht
        assert "tblRequest" in nachricht

        # Kein JWT-Callback mehr
        assert "PATCH" not in nachricht
        assert "Authorization: Bearer" not in nachricht
        assert "JWT" not in nachricht

        # JSON-Format-Anweisung
        assert '"beschreibung"' in nachricht
        assert '"datenmodell_kinder"' in nachricht
        assert '"entscheidungstabellen"' in nachricht
        assert "Antworte AUSSCHLIESSLICH mit einem JSON-Objekt" in nachricht

        # curl + mdbtools als optionale Hilfe
        assert "curl -sL -o /tmp/AVS.accdb" in nachricht
        assert "mdb-export" in nachricht

    def test_nachricht_ohne_schema(self, temp_dir):
        nachricht = import_handler._baue_sidecar_nachricht(
            wurzel_id="w-1", kind_id="k-1", theme_name="Test",
            tabellen=["tblA"], schema=None,
            datei_url="http://example.com/f", datei_name="t.accdb",
        )
        assert '"spalten"' in nachricht
        assert "tblA" in nachricht

    def test_nachricht_nur_relevante_tabellen(self, temp_dir):
        schema = {
            "tabellen": ["tblRequest", "tblX"],
            "spalten": {"tblRequest": [{"name": "ID", "typ": "Long"}],
                        "tblX": [{"name": "Y", "typ": "Text"}]},
            "zeilenzahlen": {"tblRequest": 5, "tblX": 1},
            "queries": [],
        }
        nachricht = import_handler._baue_sidecar_nachricht(
            wurzel_id="w", kind_id="k", theme_name="T",
            tabellen=["tblRequest"], schema=schema,
            datei_url="http://x/f", datei_name="t.accdb",
        )
        assert '"tblRequest"' in nachricht or "'tblRequest'" in nachricht
        assert '"tblX"' not in nachricht and "'tblX'" not in nachricht

    def test_nachricht_ohne_jwt_generierung(self, temp_dir, monkeypatch):
        """Sicherstellen, dass _generiere_jwt_token NICHT aufgerufen wird."""
        called = []
        monkeypatch.setattr(import_handler, "_generiere_jwt_token",
                            lambda: called.append(1) or "fake-jwt")
        import_handler._baue_sidecar_nachricht(
            wurzel_id="w", kind_id="k", theme_name="T",
            tabellen=["tblA"], schema=None,
            datei_url="http://x/f", datei_name="t.accdb",
        )
        assert called == []


# ------------------------------------------------------- JSON-Extraktion

class TestJsonExtraktion:
    def test_reines_json(self):
        daten = import_handler._extrahiere_json_aus_antwort(
            '{"beschreibung": "Test"}')
        assert daten == {"beschreibung": "Test"}

    def test_json_mit_markdown_fence(self):
        daten = import_handler._extrahiere_json_aus_antwort(
            '```json\n{"beschreibung": "Test"}\n```')
        assert daten == {"beschreibung": "Test"}

    def test_json_mit_prosa_wrapper(self):
        daten = import_handler._extrahiere_json_aus_antwort(
            'Hier ist das Ergebnis: {"beschreibung": "Test"} — fertig.')
        assert daten == {"beschreibung": "Test"}

    def test_kein_json_wirft_value_error(self):
        with pytest.raises(ValueError, match="Kein JSON|kein JSON"):
            import_handler._extrahiere_json_aus_antwort("Nur Prosa ohne JSON.")


# ------------------------------------------------------- JSON-Validierung

class TestJsonValidierung:
    def test_valide_json_ohne_kinder(self):
        import_handler._validiere_sidecar_json(
            {"beschreibung": "Test"}, "Test")

    def test_valide_json_mit_kinder(self):
        import_handler._validiere_sidecar_json({
            "beschreibung": "Test",
            "datenmodell_kinder": [
                {"title": "Entitaet", "data": {}},
            ],
            "entscheidungstabellen": [
                {"title": "Regel"},
            ],
        }, "Test")

    def test_fehlende_beschreibung(self):
        with pytest.raises(ValueError, match="beschreibung"):
            import_handler._validiere_sidecar_json({}, "Test")

    def test_beschreibung_falsches_format(self):
        with pytest.raises(ValueError, match="beschreibung"):
            import_handler._validiere_sidecar_json(
                {"beschreibung": 123}, "Test")

    def test_datenmodell_kinder_kein_dict(self):
        with pytest.raises(ValueError, match=r"datenmodell_kinder\[0\]"):
            import_handler._validiere_sidecar_json({
                "beschreibung": "Test",
                "datenmodell_kinder": ["kein dict"],
            }, "Test")

    def test_datenmodell_kind_fehlt_title(self):
        with pytest.raises(ValueError, match="title"):
            import_handler._validiere_sidecar_json({
                "beschreibung": "Test",
                "datenmodell_kinder": [{"data": {}}],
            }, "Test")

    def test_et_kind_fehlt_title(self):
        with pytest.raises(ValueError, match="title"):
            import_handler._validiere_sidecar_json({
                "beschreibung": "Test",
                "entscheidungstabellen": [{"data": {}}],
            }, "Test")

    def test_data_wird_automatisch_ergaenzt(self):
        kinder = [{"title": "X"}]
        import_handler._validiere_sidecar_json({
            "beschreibung": "Test",
            "datenmodell_kinder": kinder,
        }, "Test")
        assert kinder[0]["data"] == {}


# ---------------------------------------------------------------- Client-Fixture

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
