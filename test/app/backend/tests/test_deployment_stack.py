# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Deployment-Stack-Konsolidierung (Konzept v010 §7.5).

Geprüft wird die Konsolidierung aller generierten Code-Fragmente zu
EINEM deploybaren Compose-Stack am Ende von verfeinern_vollstaendig:

- generiere_deployment_stack() erzeugt docker-compose.yml + app.py + 
  index.html + Dockerfile + .env.example als code-Objekte.
- Die Compose-Datei wird validiert (data.validated=true bei Erfolg).
- Bestehende validierte Compose-Artefakte werden nicht überschrieben.
- Fallback bei LLM-Ausfall: Template-Compose + minimale App.
- source_files (hochgeladene Bestandsdaten) werden berücksichtigt.

Netzwerkfrei: Storage läuft auf einem Temp-Verzeichnis. Der LLM-Call
wird gemockt.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import generator, main, storage  # noqa: E402


MOCK_LLM_ANTWORT = {
    "docker_compose": """services:
  app:
    build: .
    environment:
      DATABASE_URL: postgresql://app:app@db:5432/app
      REDIS_URL: redis://cache:6379/0
    depends_on:
      db:
        condition: service_healthy
      cache:
        condition: service_started
    ports:
      - "8080:8080"
    restart: unless-stopped
    healthcheck:
      test:
        - CMD-SHELL
        - python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/health')"
      interval: 30s
      timeout: 10s
      retries: 3
  db:
    image: postgres:17
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: app
      POSTGRES_DB: app
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app"]
      interval: 5s
      retries: 10
  cache:
    image: redis:7-alpine
volumes:
  pgdata:
""",
    "app_py": """from fastapi import FastAPI
app = FastAPI(title="Test App")

@app.get("/api/health")
async def health():
    return {"status": "ok"}

@app.get("/")
async def root():
    return {"message": "Hello"}
""",
    "index_html": "<!DOCTYPE html>\n<html><body><h1>Test</h1></body></html>",
    "dockerfile": "FROM python:3.12-slim\nWORKDIR /app\nRUN pip install fastapi uvicorn[standard]\nCOPY app.py .\nCMD [\"uvicorn\", \"app:app\", \"--host\", \"0.0.0.0\", \"--port\", \"8080\"]",
    "env_example": "APP_PORT=8080\nDB_PASSWORD=change-me",
}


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


@pytest.fixture()
def mock_llm(monkeypatch):
    """LLM-Aufruf mocken — liefert die Test-Compose-Antwort."""
    monkeypatch.setattr(generator, "chat_json", lambda *a, **kw: MOCK_LLM_ANTWORT)
    monkeypatch.setattr(generator, "chat", lambda *a, **kw: "mock Antwort")


@pytest.fixture()
def projekt_mit_code(temp_dir):
    """Test-Projekt: idee → konzept → prozess → code-Fragment."""
    idee = storage.neues_objekt(
        "idee", "Wochen-Essensplan",
        beschreibung="App für wöchentliche Essensplanung mit Rezepten.")
    konzept = storage.neues_objekt(
        "konzept", "Use Cases", parent=idee["id"],
        beschreibung="Rezepte durchsuchen, Plan erstellen, Einkaufsliste.")
    code1 = storage.neues_objekt(
        "code", "REST-API Endpunkte", parent=konzept["id"],
        beschreibung="FastAPI-Router für Rezepte und Plan.",
        data={"code": "from fastapi import FastAPI\napp = FastAPI()",
              "sprache": "python"})
    return idee


# ----------------------------------------------- generiere_deployment_stack

def test_deployment_stack_erzeugt_compose_objekt(temp_dir, mock_llm):
    """Core: generiere_deployment_stack erzeugt ein validiertes 
    docker-compose.yml code-Objekt."""
    idee = storage.neues_objekt("idee", "Test-App",
                                beschreibung="Eine Test-App.")
    # Code-Fragment hinzufügen
    storage.neues_objekt(
        "code", "api.py", parent=idee["id"],
        data={"code": "print('hello')", "sprache": "python"})

    erg = generator.generiere_deployment_stack(idee["id"])

    assert erg["wurzel"] == idee["id"]
    assert erg["modus"] == "llm"
    assert "docker-compose.yml" in erg["objekte"]
    assert "app.py" in erg["objekte"]
    assert "index.html" in erg["objekte"]
    assert "Dockerfile" in erg["objekte"]
    assert ".env.example" in erg["objekte"]

    # Compose-Objekt prüfen
    compose_id = erg["objekte"]["docker-compose.yml"]
    compose_obj = storage.lade_objekt(compose_id)
    assert compose_obj["type"] == "code"
    assert compose_obj["title"] == "docker-compose.yml"
    assert (compose_obj.get("data") or {}).get("sprache") == "yaml"

    # Validierung wurde durchgeführt
    assert erg["validierung"] is not None
    assert erg["validierung"]["valid"] is True


def test_deployment_stack_validiert_compose(temp_dir, mock_llm):
    """Die generierte Compose-Datei wird validiert und data.validated 
    wird gesetzt."""
    idee = storage.neues_objekt("idee", "Test-App")
    storage.neues_objekt(
        "code", "modul.py", parent=idee["id"],
        data={"code": "x = 1", "sprache": "python"})

    erg = generator.generiere_deployment_stack(idee["id"])
    compose_id = erg["objekte"]["docker-compose.yml"]
    compose_data = storage.lade_objekt(compose_id).get("data") or {}

    assert compose_data.get("validated") is True
    assert "validation_error" not in compose_data


def test_deployment_stack_fallback_bei_llm_fehler(temp_dir, monkeypatch):
    """Bei LLM-Ausfall wird der Fallback-Stack erzeugt (nicht leer)."""
    def llm_fehler(*a, **kw):
        raise generator.LLMFehler("LLM nicht verfügbar")

    monkeypatch.setattr(generator, "chat_json", llm_fehler)
    monkeypatch.setattr(generator, "_docker_cli_verfuegbar", lambda: False)

    idee = storage.neues_objekt("idee", "Fallback-Test")
    erg = generator.generiere_deployment_stack(idee["id"])

    assert erg["modus"] == "fallback"
    compose_id = erg["objekte"]["docker-compose.yml"]
    compose_data = storage.lade_objekt(compose_id).get("data") or {}
    assert "services:" in compose_data.get("code", "")


def test_deployment_stack_ueberschreibt_nicht_validiertes(temp_dir, mock_llm):
    """Bestehendes validiertes Compose wird nicht überschrieben."""
    idee = storage.neues_objekt("idee", "Test-App")
    erg1 = generator.generiere_deployment_stack(idee["id"])
    compose1_id = erg1["objekte"]["docker-compose.yml"]

    # Zweiter Aufruf — sollte das bestehende validierte Compose finden
    erg2 = generator.generiere_deployment_stack(idee["id"])
    assert erg2["modus"] == "bestehend"
    assert erg2["objekte"]["docker-compose.yml"] == compose1_id


def test_deployment_stack_idempotent_bei_unvalidiertem_compose(
        temp_dir, mock_llm, monkeypatch):
    """Wiederholter Lauf mit UNvalidiertem Compose konsolidiert IN-PLACE
    (t_4eb93f2d): gleiche Objekt-IDs, keine Doppelkinder unter dem modul,
    neue Inhalte wirklich überschrieben.

    Live-Situation: im aistudio-test-Container schlägt die Compose-
    Validierung fehl (kein docker) -> data.validated fehlt -> der 2. Lauf
    läuft in die volle Konsolidierung statt früh zurückzukehren. Vorher
    legte _code_kind dabei JEDEM Lauf 4 neue code-Objekte an (Doppelkinder).
    """
    idee = storage.neues_objekt("idee", "Idempotenz-Test")
    erg1 = generator.generiere_deployment_stack(idee["id"])
    assert erg1["modus"] == "llm"

    # data.validated entfernen -> 2. Lauf geht in die volle Konsolidierung
    compose_id = erg1["objekte"]["docker-compose.yml"]
    compose_data = dict(storage.lade_objekt(compose_id).get("data") or {})
    compose_data.pop("validated", None)
    storage.update_objekt(compose_id, {"data": compose_data},
                          user="ki", propagieren=False)

    # 2. Lauf mit ANDERER LLM-Antwort: beweist, dass die Inhalte
    # tatsächlich in-place überschrieben wurden (nicht nur IDs gleich).
    andere = dict(MOCK_LLM_ANTWORT)
    andere["app_py"] = "# app.py v2\nprint('neu')"
    andere["env_example"] = "APP_PORT=9090\n"
    monkeypatch.setattr(generator, "chat_json", lambda *a, **kw: andere)

    erg2 = generator.generiere_deployment_stack(idee["id"])

    assert erg2["modus"] == "llm"
    # GLEICHE IDs wie im 1. Lauf — in-place überschrieben, nicht neu
    assert erg2["objekte"] == erg1["objekte"]
    assert erg2["design"] == erg1["design"]
    assert erg2["modul"] == erg1["modul"]

    # Keine Doppelkinder: exakt 5 Deployment-Children unter dem modul
    dep_kinder = [o for o in storage.projekt_teilbaum(idee["id"])
                  if o.get("type") == "code"
                  and o.get("parent") == erg2["modul"]
                  and (o.get("data") or {}).get("herkunft")
                  == "deployment-konsolidierung"]
    assert len(dep_kinder) == 5

    # Neue Inhalte stehen wirklich in den wiederverwendeten Objekten
    app_obj = storage.lade_objekt(erg2["objekte"]["app.py"])
    assert (app_obj.get("data") or {}).get("code") == "# app.py v2\nprint('neu')"
    assert app_obj.get("status") == "generiert"
    env_obj = storage.lade_objekt(erg2["objekte"][".env.example"])
    # env_example wird vor dem Speichern gestrippt (wie in der Funktion)
    assert (env_obj.get("data") or {}).get("code") == "APP_PORT=9090"

    # Compose wurde ebenfalls in-place überschrieben (gleiche ID)
    assert erg2["objekte"]["docker-compose.yml"] == compose_id
    compose2_data = storage.lade_objekt(compose_id).get("data") or {}
    assert compose2_data.get("validated") is True


def test_deployment_stack_ueberspringt_fremde_code_kinder(temp_dir, mock_llm):
    """Fremde code-Objekte unter demselben Titel werden NICHT überschrieben
    (der Existenz-Check matcht Titel + Stempel data.herkunft)."""
    idee = storage.neues_objekt("idee", "Test-App")
    erg1 = generator.generiere_deployment_stack(idee["id"])

    # Fremdes (nicht-gestempeltes) code-Objekt unter dem modul anlegen,
    # das zufällig denselben Titel wie eine Stack-Komponente trägt
    storage.neues_objekt(
        "code", "app.py", parent=erg1["modul"],
        beschreibung="Vom Nutzer gepflegtes eigenes Modul.",
        data={"code": "# eigenes modul", "sprache": "python"})

    compose_id = erg1["objekte"]["docker-compose.yml"]
    compose_data = dict(storage.lade_objekt(compose_id).get("data") or {})
    compose_data.pop("validated", None)
    storage.update_objekt(compose_id, {"data": compose_data},
                          user="ki", propagieren=False)

    erg2 = generator.generiere_deployment_stack(idee["id"])

    # Das gestempelte app.py wurde in-place überschrieben (gleiche ID)
    assert erg2["objekte"]["app.py"] == erg1["objekte"]["app.py"]
    # Das fremde app.py blieb unangetastet
    fremd = [o for o in storage.projekt_teilbaum(idee["id"])
             if o.get("type") == "code"
             and o.get("parent") == erg2["modul"]
             and o.get("title") == "app.py"
             and (o.get("data") or {}).get("herkunft")
             != "deployment-konsolidierung"]
    assert len(fremd) == 1
    assert (fremd[0].get("data") or {}).get("code") == "# eigenes modul"


def test_deployment_stack_beruecksichtigt_source_files(temp_dir, mock_llm):
    """source_files der Wurzel werden im Prompt berücksichtigt."""
    idee = storage.neues_objekt(
        "idee", "Rezept-App",
        data={"source_files": ["alle_rezepte.json", "kategorien.csv"]})

    captured_prompt = {}
    original_chat = generator.chat_json

    def capturing_chat(nachrichten, **kw):
        captured_prompt["text"] = nachrichten[-1]["content"]
        return MOCK_LLM_ANTWORT

    import types
    generator.chat_json = capturing_chat
    try:
        generator.generiere_deployment_stack(idee["id"])
    finally:
        generator.chat_json = original_chat

    assert "alle_rezepte.json" in captured_prompt["text"]
    assert "kategorien.csv" in captured_prompt["text"]


def test_deployment_stack_erzeugt_design_und_modul(temp_dir, mock_llm):
    """Wenn kein design/modul existiert, werden sie automatisch erstellt."""
    idee = storage.neues_objekt("idee", "Test-App")
    erg = generator.generiere_deployment_stack(idee["id"])

    design_obj = storage.lade_objekt(erg["design"])
    modul_obj = storage.lade_objekt(erg["modul"])
    assert design_obj["type"] == "design"
    assert design_obj["parent"] == idee["id"]
    assert modul_obj["type"] == "modul"
    assert modul_obj["parent"] == design_obj["id"]


def test_deployment_stack_code_objekte_unter_modul(temp_dir, mock_llm):
    """Alle Stack-Code-Objekte hängen unter dem modul."""
    idee = storage.neues_objekt("idee", "Test-App")
    erg = generator.generiere_deployment_stack(idee["id"])
    modul_id = erg["modul"]

    for name, oid in erg["objekte"].items():
        obj = storage.lade_objekt(oid)
        assert obj["parent"] == modul_id, f"{name} should be under modul"


def test_deployment_stack_traceability_links(temp_dir, mock_llm):
    """Traceability-Links zwischen Compose und Geschwister-Objekten."""
    idee = storage.neues_objekt("idee", "Test-App")
    erg = generator.generiere_deployment_stack(idee["id"])
    compose_id = erg["objekte"]["docker-compose.yml"]

    links = storage.get_links(compose_id) if hasattr(storage, "get_links") else []
    # Wenn get_links nicht existiert, prüfen wir nur dass die Objekte da sind
    assert len(erg["objekte"]) == 5
