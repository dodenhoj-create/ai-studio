# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Blueprint-Validation-Loop (§18.14.1).

Geprüft wird die Compose-Validierung nach der Code-Generierung:

- `validiere_compose()` erkennt gültiges/ungültiges YAML und Compose-Struktur
  (lokaler Check, ohne Docker).
- `validiere_code_objekt()` setzt bei Erfolg `data.validated = true`, bei Fehler
  `data.stale = true` + `data.validation_error` — das Objekt wird NICHT verworfen.
- `generiere_blueprint_artefakte()` validiert das frische compose-Artefakt und
  reicht das Ergebnis als `validierung` durch.
- API: POST /api/objekte/{id}/validieren und /generieren.

Netzwerkfrei: Storage läuft auf einem Temp-Verzeichnis, kein KI-Call. Der
docker-CLI-Teil ist über `KI_VALIDATION_DISABLED` abgeschaltet (im Container
gibt es ohnehin kein Docker).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import generator, main, storage  # noqa: E402

GUELTIG = """services:
  wiki-app:
    image: requarks/wiki:2.5.307
    restart: unless-stopped
    ports:
      - "3000:3000"
    healthcheck:
      test: ["CMD-SHELL", "curl -f http://localhost:3000 || exit 1"]
      interval: 30s
networks:
  wiki-net:
    driver: bridge
"""

UNGUELTIG_YAML = """services:
  wiki-app:
    image: requarks/wiki:2.5.307
   ports:  # falsche Einrückung
      - "3000:3000"
"""

OHNE_SERVICES = """networks:
  wiki-net:
    driver: bridge
"""

SERVICE_OHNE_IMAGE = """services:
  wiki-app:
    restart: unless-stopped
"""


@pytest.fixture(autouse=True)
def kein_docker(monkeypatch):
    """docker-CLI im Test immer als nicht vorhanden simulieren."""
    monkeypatch.setattr(generator, "_docker_cli_verfuegbar", lambda: False)


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def client(temp_dir):
    with TestClient(main.app) as c:
        yield c


# ------------------------------------------------------ lokaler Check

def test_gueltige_compose_wird_akzeptiert():
    erg = generator.validiere_compose(GUELTIG)
    assert erg["valid"] is True
    assert erg["fehler"] == ""
    assert erg["quelle"] == "lokal"


def test_ungueltiges_yaml_wird_erkannt():
    erg = generator.validiere_compose(UNGUELTIG_YAML)
    assert erg["valid"] is False
    assert "YAML" in erg["fehler"] or "ungültig" in erg["fehler"]


def test_fehlende_services_sektion_wird_erkannt():
    erg = generator.validiere_compose(OHNE_SERVICES)
    assert erg["valid"] is False
    assert "services" in erg["fehler"].lower()


def test_service_ohne_image_oder_build_wird_erkannt():
    erg = generator.validiere_compose(SERVICE_OHNE_IMAGE)
    assert erg["valid"] is False
    assert "wiki-app" in erg["fehler"]


def test_leere_compose_wird_erkannt():
    assert generator.validiere_compose("").get("valid") is False
    assert generator.validiere_compose("   \n").get("valid") is False


def test_tippfehler_in_top_level_schluessel_wird_erkannt():
    inhalt = "services:\n  a:\n    image: a:1\nservice:\n  b:\n    image: b:1\n"
    erg = generator.validiere_compose(inhalt)
    assert erg["valid"] is False
    assert "Unbekannte" in erg["fehler"]


# ------------------------------------------------------ Validierung am Objekt

def test_validiere_code_objekt_setzt_validated(temp_dir):
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": GUELTIG, "sprache": "yaml"})
    erg = generator.validiere_code_objekt(code["id"])

    assert erg is not None and erg["valid"] is True
    d = storage.lade_objekt(code["id"])["data"]
    assert d["validated"] is True
    assert "validation_error" not in d
    assert d.get("stale") is None


def test_validiere_code_objekt_setzt_stale_bei_fehler(temp_dir):
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": UNGUELTIG_YAML, "sprache": "yaml"})
    erg = generator.validiere_code_objekt(code["id"])

    assert erg is not None and erg["valid"] is False
    d = storage.lade_objekt(code["id"])["data"]
    assert d["validated"] is False
    assert d["stale"] is True
    assert d["stale_reason"] == "Validierung fehlgeschlagen"
    assert d["validation_error"]
    # Das Objekt bleibt im Baum — es wird NICHT verworfen (§18.14.1 Punkt 4)
    assert storage.lade_objekt(code["id"])["type"] == "code"


def test_validierung_nicht_compose_objekt_gibt_none(temp_dir):
    py = storage.neues_objekt("code", "modul.py",
                              data={"code": "print(1)", "sprache": "python"})
    assert generator.validiere_code_objekt(py["id"]) is None


def test_validierung_liest_inhalt_aus_datei_pfad(temp_dir):
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"sprache": "yaml"})
    pfad = storage.generierte_datei_schreiben(code["id"], "docker-compose.yml",
                                              GUELTIG)
    d = dict(storage.lade_objekt(code["id"])["data"])
    d["pfad"] = "generiert/%s/docker-compose.yml" % code["id"]
    storage.update_objekt(code["id"], {"data": d}, user="ki")
    assert Path(pfad).is_file()

    erg = generator.validiere_code_objekt(code["id"])
    assert erg["valid"] is True


def test_validierung_raeumt_alten_fehler_bei_erfolg(temp_dir):
    code = storage.neues_objekt(
        "code", "docker-compose.yml",
        data={"code": GUELTIG, "sprache": "yaml", "validation_error": "alt",
              "validated": False})
    generator.validiere_code_objekt(code["id"])
    d = storage.lade_objekt(code["id"])["data"]
    assert d["validated"] is True
    assert "validation_error" not in d


# ------------------------------------------------------ Blueprint-Pipeline

def _fake_llm(monkeypatch, blueprint, composer):
    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        if "Open-Source-Lösung (Foundation Architecture)" in prompt:
            return dict(blueprint)
        return dict(composer)
    monkeypatch.setattr(generator, "chat_json", fake)


def test_generiere_blueprint_artefakte_validiert_compose(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki für das Team")
    _fake_llm(monkeypatch,
              {"blueprint_match": "volltreffer", "loesung": "Wiki.js",
               "begruendung": "x"},
              {"compose": GUELTIG, "env_example": "A=1\n", "variablen": []})

    erg = generator.verfeinere_objekt(idee["id"])

    assert erg["validierung"]["valid"] is True
    compose_id = erg["komponenten"]["docker-compose.yml"]
    assert storage.lade_objekt(compose_id)["data"]["validated"] is True


def test_blueprint_fallback_compose_ist_gueltig(temp_dir, monkeypatch):
    """Auch das deterministische Gerüst muss die Validierung bestehen."""
    from backend.generator import _blueprint_fallback_compose, STANDARD_BUILD_STANDARD
    compose, env = _blueprint_fallback_compose("Wiki.js", STANDARD_BUILD_STANDARD)
    erg = generator.validiere_compose(compose)
    assert erg["valid"] is True, erg


# ------------------------------------------------------ API

def test_api_validieren_endpoint(client):
    code = client.post("/api/objekte", json={
        "type": "code", "title": "docker-compose.yml",
        "data": {"code": GUELTIG, "sprache": "yaml"}}).json()

    r = client.post(f"/api/objekte/{code['id']}/validieren")
    assert r.status_code == 200
    assert r.json()["valid"] is True

    obj = client.get(f"/api/objekte/{code['id']}").json()
    assert obj["data"]["validated"] is True


def test_api_validieren_422_bei_nicht_compose(client):
    py = client.post("/api/objekte", json={
        "type": "code", "title": "x.py", "data": {"code": "print(1)"}}).json()
    r = client.post(f"/api/objekte/{py['id']}/validieren")
    assert r.status_code == 422


def test_api_generieren_validierung_none_bei_python(client, monkeypatch):
    """Ein Nicht-Compose-Objekt bekommt `validierung: None` — kein Fehler."""
    et = client.post("/api/objekte", json={
        "type": "entscheidungstabelle", "title": "T",
        "data": {"regeln": [{"id": "R1", "bedingungen": {}, "aktionen": {}}]}}).json()

    def fake(nachrichten, *args, **kwargs):
        return {"datei": "entscheidung.py", "code": "def entscheide(**k): return {}"}

    monkeypatch.setattr(generator, "chat_json", fake)
    r = client.post(f"/api/objekte/{et['id']}/generieren")
    assert r.status_code == 200
    assert r.json()["validierung"] is None
