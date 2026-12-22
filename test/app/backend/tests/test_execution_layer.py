# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Execution Layer (§18.15) — A2A-Anbindung an Hermes Desktop.

Netzwerkfrei: der A2A-Transport (`a2a_client._sende_basis`) bzw. die drei
Execution-Funktionen werden gemonkeypatcht. Geprüft wird:

- a2a_client: Execution-Konfiguration, JSON-Extraktion, Auftrags-Metadaten
  (Task-Typ + `source`), Rückgabe-Felder der drei Flow-Funktionen.
- generator: Validation-Loop über A2A (`quelle='hermes-a2a'`), Fallback auf den
  lokalen Check bei Ausfall; `deploye_code_objekt` (nur validiert) und
  `fuehre_tests_aus` (sammelt test-/code-Dateien, speichert `data.results`).
- API: POST /deploy, POST /run_tests, GET /a2a/execution/status.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import a2a_client, generator, main, storage  # noqa: E402

GUELTIG = """services:
  wiki-app:
    image: requarks/wiki:2.5.307
    restart: unless-stopped
    ports:
      - "3000:3000"
"""


@pytest.fixture(autouse=True)
def kein_docker(monkeypatch):
    monkeypatch.setattr(generator, "_docker_cli_verfuegbar", lambda: False)


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def exec_an(monkeypatch):
    """Execution Layer aktiv, Quelle prod.

    Bewusst der Doppelsuffix-Wert 'aistudio-prod-prod' (war 22.12. live in
    prod/.env Z.39, t_f793e903): jeder exec_an-Test prüft damit implizit die
    bereichsgetreue Normalisierung auf den realen Container 'aistudio-prod'.
    """
    monkeypatch.setenv("A2A_EXEC_ENABLED", "true")
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-prod-prod")
    monkeypatch.setenv("A2A_EXEC_URL", "http://host.docker.internal:9900")
    monkeypatch.setenv("A2A_EXEC_TIMEOUT", "60")


# ----------------------------------------------------- a2a_client Konfiguration

def test_execution_konfiguration_aus_env(monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "true")
    monkeypatch.setenv("A2A_EXEC_URL", "http://host:9900/")
    monkeypatch.setenv("A2A_EXEC_TOKEN", "tok")
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-test")
    monkeypatch.setenv("A2A_EXEC_TIMEOUT", "42")
    assert a2a_client.execution_aktiv() is True
    assert a2a_client.execution_url() == "http://host:9900"   # Slash entfernt
    assert a2a_client.execution_token() == "tok"
    assert a2a_client.execution_source() == "aistudio-test"
    assert a2a_client.execution_timeout() == 42.0


@pytest.mark.parametrize("wert,erwartet", [("true", True), ("1", True), ("on", True),
                                           ("false", False), ("", False)])
def test_execution_aktiv_flag(monkeypatch, wert, erwartet):
    monkeypatch.setenv("A2A_EXEC_ENABLED", wert)
    assert a2a_client.execution_aktiv() is erwartet


def test_execution_default_ist_test(monkeypatch):
    """Test-Container: Default-Source ist `aistudio-test` (§18.15: Port 3020+)."""
    monkeypatch.delenv("A2A_EXEC_SOURCE", raising=False)
    assert a2a_client.execution_source() == "aistudio-test"


# ----------------------------------------------------- JSON-Extraktion

def test_json_aus_text_reines_json():
    assert a2a_client._json_aus_text('{"valid": true}') == {"valid": True}


def test_json_aus_text_eingebettet_und_codeblock():
    assert a2a_client._json_aus_text('Text davor {"a": 1} Text danach') == {"a": 1}
    assert a2a_client._json_aus_text('```json\n{"b": 2}\n```') == {"b": 2}


def test_json_aus_text_ohne_json_gibt_none():
    assert a2a_client._json_aus_text("nur Prosa") is None
    assert a2a_client._json_aus_text("") is None


# ----------------------------------------------------- Execution-Task-Auftrag

def _fange_sende(monkeypatch, text):
    """`_sende_basis` fälschen und den geschickten Auftrag zurückgeben."""
    gerufen = {}

    def fake(url, bearer, nachricht, *, kontext_id=None, zeitlimit=None,
             meta=None, agent=None):
        gerufen["url"] = url
        gerufen["nachricht"] = nachricht
        gerufen["meta"] = meta
        gerufen["zeitlimit"] = zeitlimit
        return {"text": text, "zustand": "TASK_STATE_COMPLETED",
                "task_id": "t1", "context_id": "c1", "agent": "hermes-desktop"}

    monkeypatch.setattr(a2a_client, "_sende_basis", fake)
    return gerufen


def test_validate_task_traegt_tasktyp_source_und_metadaten(exec_an, monkeypatch):
    gerufen = _fange_sende(monkeypatch, '{"valid": true, "errors": [], "warnings": []}')
    erg = a2a_client.validate_docker_compose(GUELTIG, "wiki")

    assert gerufen["url"] == "http://host.docker.internal:9900"
    assert gerufen["zeitlimit"] == 60.0
    meta = gerufen["meta"]["execution"]
    assert meta["task"] == "validate_docker_compose"
    assert meta["project"] == "wiki"
    # t_f793e903: der Doppelsuffix-Wert aus der Fixture wird bereichsgetreu
    # auf den realen Containernamen normalisiert.
    assert meta["source"] == "aistudio-prod"
    # Der Text trägt denselben Auftrag (der Adapter reicht nur Text durch)
    assert "validate_docker_compose" in gerufen["nachricht"]
    assert erg["valid"] is True
    assert erg["a2a"]["source"] == "aistudio-prod"


def test_deploy_task_und_rueckgabe(exec_an, monkeypatch):
    _fange_sende(monkeypatch, '{"deployed": true, "container_id": "abc", '
                              '"health": "healthy", "port": 3010}')
    erg = a2a_client.deploy_docker_compose("/opt/data/projects/prod/wiki/")
    assert erg["deployed"] is True
    assert erg["container_id"] == "abc"
    assert erg["port"] == 3010


def test_run_tests_task_und_rueckgabe(exec_an, monkeypatch):
    gerufen = _fange_sende(monkeypatch, '{"passed": 8, "failed": 2, "output": "ok"}')
    erg = a2a_client.run_tests(
        [{"name": "test_x.py", "code": "def test(): pass"}],
        [{"name": "modul.py", "code": "x=1"}], "python", "wiki")
    meta = gerufen["meta"]["execution"]
    assert meta["task"] == "run_tests"
    assert meta["language"] == "python"
    assert meta["test_files"][0]["name"] == "test_x.py"
    assert erg["passed"] == 8 and erg["failed"] == 2


def test_execution_task_ohne_json_gibt_rohtext(exec_an, monkeypatch):
    _fange_sende(monkeypatch, "Hermes konnte nicht antworten")
    erg = a2a_client.validate_docker_compose(GUELTIG, "wiki")
    assert "rohtext" in erg
    assert erg["task"] == "validate_docker_compose"


# ----------------------------------------------------- Validation-Loop über A2A

def test_validiere_compose_nutzt_hermes_bei_aktiv(exec_an, monkeypatch):
    monkeypatch.setattr(generator.a2a_client, "validate_docker_compose",
                        lambda inhalt, projekt: {"task": "validate_docker_compose",
                                                 "valid": True, "errors": [],
                                                 "warnings": ["hinweis"],
                                                 "a2a": {}})
    erg = generator.validiere_compose(GUELTIG, "wiki")
    assert erg["valid"] is True
    assert erg["quelle"] == "hermes-a2a"
    assert erg["warnings"] == ["hinweis"]


def test_validiere_compose_hermes_fehler_meldet_stale_quelle(exec_an, monkeypatch):
    monkeypatch.setattr(generator.a2a_client, "validate_docker_compose",
                        lambda inhalt, projekt: {"task": "validate_docker_compose",
                                                 "valid": False,
                                                 "errors": ["Service fehlt"],
                                                 "warnings": []})
    erg = generator.validiere_compose(GUELTIG, "wiki")
    assert erg["valid"] is False
    assert erg["quelle"] == "hermes-a2a"
    assert "Service fehlt" in erg["fehler"]


def test_validiere_compose_fallback_bei_a2a_fehler(exec_an, monkeypatch):
    def boom(inhalt, projekt):
        raise a2a_client.A2AFehler("Netzwerk weg")
    monkeypatch.setattr(generator.a2a_client, "validate_docker_compose", boom)
    erg = generator.validiere_compose(GUELTIG, "wiki")
    assert erg["valid"] is True
    assert erg["quelle"] == "lokal"


def test_validiere_compose_lokal_ohne_execution(monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "false")
    erg = generator.validiere_compose(GUELTIG, "wiki")
    assert erg["quelle"] == "lokal"


def test_validiere_code_objekt_setzt_quelle_hermes(exec_an, temp_dir, monkeypatch):
    monkeypatch.setattr(generator.a2a_client, "validate_docker_compose",
                        lambda inhalt, projekt: {"task": "validate_docker_compose",
                                                 "valid": True, "errors": [],
                                                 "warnings": []})
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": GUELTIG, "sprache": "yaml"})
    erg = generator.validiere_code_objekt(code["id"])
    assert erg["quelle"] == "hermes-a2a"
    d = storage.lade_objekt(code["id"])["data"]
    assert d["validated"] is True
    assert d["validated_source"] == "hermes-a2a"


# ----------------------------------------------------- Deploy

def test_projekt_slug_aus_wurzel_titel(temp_dir):
    idee = storage.neues_objekt("idee", "Wiki für das Team")
    code = storage.neues_objekt("code", "docker-compose.yml", parent=idee["id"],
                                data={"code": GUELTIG, "sprache": "yaml"})
    assert generator._projekt_slug(code["id"]) == "wiki-fuer-das-team"


def test_deploy_nur_validiert(exec_an, temp_dir, monkeypatch):
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": GUELTIG, "sprache": "yaml",
                                      "validated": False})
    erg = generator.deploye_code_objekt(code["id"])
    assert erg["deployed"] is False
    assert erg["status"] == "abgelehnt"


def test_deploy_nicht_compose_abgelehnt(exec_an, temp_dir):
    py = storage.neues_objekt("code", "modul.py",
                              data={"code": "print(1)", "sprache": "python",
                                    "validated": True})
    erg = generator.deploye_code_objekt(py["id"])
    assert erg["deployed"] is False
    assert erg["status"] == "abgelehnt"


def test_deploy_erfolg_setzt_status_und_port(exec_an, temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki")
    code = storage.neues_objekt("code", "docker-compose.yml", parent=idee["id"],
                                data={"code": GUELTIG, "sprache": "yaml",
                                      "validated": True})
    gerufen = {}

    def fake_deploy(path, **kwargs):
        gerufen["path"] = path
        return {"task": "deploy_docker_compose", "deployed": True,
                "container_id": "cid123", "health": "healthy", "port": 3010,
                "errors": []}
    monkeypatch.setattr(generator.a2a_client, "deploy_docker_compose", fake_deploy)

    erg = generator.deploye_code_objekt(code["id"])
    assert erg["deployed"] is True
    assert erg["port"] == 3010
    assert gerufen["path"].endswith("prod/wiki/")
    d = storage.lade_objekt(code["id"])["data"]
    assert d["status"] == "deployed"
    assert d["container_id"] == "cid123"
    assert d["port"] == 3010
    assert d["health"] == "healthy"


def test_deploy_fehler_setzt_stale(exec_an, temp_dir, monkeypatch):
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": GUELTIG, "sprache": "yaml",
                                      "validated": True})
    monkeypatch.setattr(
        generator.a2a_client, "deploy_docker_compose",
        lambda path, **kwargs: {"task": "deploy_docker_compose", "deployed": False,
                      "errors": ["port belegt"]})
    erg = generator.deploye_code_objekt(code["id"])
    assert erg["deployed"] is False
    assert "port belegt" in erg["fehler"]
    d = storage.lade_objekt(code["id"])["data"]
    assert d["status"] == "failed"
    assert d["stale"] is True


def test_deploy_ohne_execution_gibt_fehler(temp_dir, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "false")
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": GUELTIG, "sprache": "yaml",
                                      "validated": True})
    erg = generator.deploye_code_objekt(code["id"])
    assert erg["deployed"] is False
    assert "nicht aktiviert" in erg["fehler"]


# ----------------------------------------------------- Tests ausführen

def test_fuehre_tests_aus_speichert_results(exec_an, temp_dir, monkeypatch):
    modul = storage.neues_objekt("modul", "Rechner")
    code_id = "code-rechner-py"
    code = storage.neues_objekt("code", "rechner.py", parent=modul["id"],
                                data={"code": "def add(a,b): return a+b",
                                      "sprache": "python"})
    test = storage.neues_objekt("test", "test_rechner.py", parent=modul["id"],
                                data={"code": "def test_add(): assert True",
                                      "sprache": "python"})
    gerufen = {}

    def fake_run(tests, codes, sprache, projekt, **kwargs):
        gerufen["tests"] = tests
        gerufen["codes"] = codes
        gerufen["sprache"] = sprache
        return {"task": "run_tests", "passed": 3, "failed": 0,
                "output": "3 passed"}
    monkeypatch.setattr(generator.a2a_client, "run_tests", fake_run)

    erg = generator.fuehre_tests_aus(test["id"])
    assert erg["ausgefuehrt"] is True
    assert erg["passed"] == 3
    assert gerufen["sprache"] == "python"
    assert any(t["name"] == "test_rechner.py" for t in gerufen["tests"])
    assert any(c["name"] == "rechner.py" for c in gerufen["codes"])
    d = storage.lade_objekt(test["id"])["data"]
    assert d["results"]["passed"] == 3


def test_fuehre_tests_aus_ohne_testobjekt(temp_dir, exec_an):
    modul = storage.neues_objekt("modul", "Ohne Test")
    erg = generator.fuehre_tests_aus(modul["id"])
    assert erg["ausgefuehrt"] is False
    assert "test-Objekt" in erg["fehler"]


# ----------------------------------------------------- API

@pytest.fixture()
def client(temp_dir):
    with TestClient(main.app) as c:
        yield c


def test_api_deploy_endpoint(client, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "true")
    code = client.post("/api/objekte", json={
        "type": "code", "title": "docker-compose.yml",
        "data": {"code": GUELTIG, "sprache": "yaml",
                 "validated": True}}).json()
    monkeypatch.setattr(
        generator.a2a_client, "deploy_docker_compose",
        lambda path, **kwargs: {"task": "deploy_docker_compose", "deployed": True,
                      "container_id": "x", "health": "healthy", "port": 3011})
    r = client.post(f"/api/objekte/{code['id']}/deploy")
    assert r.status_code == 200
    assert r.json()["deployed"] is True
    assert r.json()["port"] == 3011


def test_api_deploy_422_ohne_validierung(client, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "true")
    code = client.post("/api/objekte", json={
        "type": "code", "title": "docker-compose.yml",
        "data": {"code": GUELTIG, "sprache": "yaml", "validated": False}}).json()
    r = client.post(f"/api/objekte/{code['id']}/deploy")
    assert r.status_code == 422


def test_api_deploy_503_ohne_execution(client, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "false")
    code = client.post("/api/objekte", json={
        "type": "code", "title": "docker-compose.yml",
        "data": {"code": GUELTIG, "sprache": "yaml", "validated": True}}).json()
    r = client.post(f"/api/objekte/{code['id']}/deploy")
    assert r.status_code == 503


def test_api_run_tests_endpoint(client, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "true")
    test = client.post("/api/objekte", json={
        "type": "test", "title": "test_x.py",
        "data": {"code": "def test(): pass"}}).json()
    monkeypatch.setattr(
        generator.a2a_client, "run_tests",
        lambda t, c, s, p, **kw: {"task": "run_tests", "passed": 1, "failed": 0,
                            "output": "ok"})
    r = client.post(f"/api/objekte/{test['id']}/run_tests")
    assert r.status_code == 200
    assert r.json()["passed"] == 1
    obj = client.get(f"/api/objekte/{test['id']}").json()
    assert obj["data"]["results"]["passed"] == 1


def test_api_execution_status_aus(client, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "false")
    r = client.get("/api/a2a/execution/status")
    assert r.status_code == 200
    body = r.json()
    assert body["aktiv"] is False
    assert body["bereich"] == "test"
    assert body["fehler"]


def test_api_execution_status_erreichbar(client, monkeypatch):
    monkeypatch.setenv("A2A_EXEC_ENABLED", "true")
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-test")
    monkeypatch.setattr(
        a2a_client, "agent_card_an",
        lambda url, bearer="", zeitlimit=10.0: {"name": "Hermes", "version": "1.0"})
    r = client.get("/api/a2a/execution/status")
    assert r.status_code == 200
    body = r.json()
    assert body["erreichbar"] is True
    assert body["agent"] == "Hermes"
    assert body["bereich"] == "test"


# --------------------------------------- t_f793e903: Quelle + Health-Normalisierung

def test_deploy_auftrag_verlangt_health_feld(exec_an, monkeypatch):
    """t_f793e903 Bug 3 (Antwort-Kontrakt): Der Deploy-Auftrag muss das
    health-Feld im Antwort-JSON VERPFLICHTEND machen. Der Agent hat es ohne
    explizite Anforderung weggelassen (22.12. lief er freiwillig 'running
    (compose --wait bestanden, …)', heute fehlte das Feld komplett) — dann
    fällt data.health auf 'unknown' zurück, obwohl der Container läuft."""
    gerufen = _fange_sende(monkeypatch, '{"deployed": true}')
    a2a_client.deploy_docker_compose("C:/x/y",
                                     files={"docker-compose.yml": GUELTIG})
    nachricht = gerufen["nachricht"]
    assert "health" in nachricht, \
        "Deploy-Auftrag muss das health-Feld im Antwort-JSON anfordern"
    # Und die Anleitung nennt das 'running/compose --wait'-Muster, damit die
    # Studio-Normalisierung (generator._normalisiere_health) verlässlich
    # gesunde Container ohne definierten Healthcheck als healthy erkennt.
    assert "compose --wait bestanden" in nachricht


def test_execution_source_normalisiert_doppelsuffix(monkeypatch):
    """t_f793e903 Bug 2: 'aistudio-prod-prod' (Doppelsuffix aus prod/.env)
    wird bereichsgetreu auf den realen Containernamen normalisiert —
    `docker cp aistudio-prod-prod:...` liefert "No such container", weil
    nur `aistudio-prod` existiert."""
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-prod-prod")
    assert a2a_client.execution_source() == "aistudio-prod"
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-test-test")
    assert a2a_client.execution_source() == "aistudio-test"
    # Korrekte Werte bleiben unangetastet
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-prod")
    assert a2a_client.execution_source() == "aistudio-prod"
    monkeypatch.setenv("A2A_EXEC_SOURCE", "aistudio-test")
    assert a2a_client.execution_source() == "aistudio-test"
    # Bewusst andere Container-Namen bleiben konfigurierbar
    monkeypatch.setenv("A2A_EXEC_SOURCE", "my-studio-container")
    assert a2a_client.execution_source() == "my-studio-container"


def test_deploy_source_path_nutzt_normalisierten_container(
        exec_an, temp_dir, monkeypatch):
    """docker-cp-Zweig (t_f793e903 Bug 2): Objekt mit data.pfad unter
    generiert/ → source_path gesetzt; der Container im A2A-Auftrag ist der
    NORMALISIERTE ('aistudio-prod' statt 'aistudio-prod-prod')."""
    idee = storage.neues_objekt("idee", "Src App", user="u1")
    code = storage.neues_objekt("code", "docker-compose.yml", parent=idee["id"],
                                data={"code": GUELTIG, "sprache": "yaml",
                                      "validated": True,
                                      "pfad": "generiert/src-app/docker-compose.yml"})
    gerufen = {}

    def fake_deploy(path, **kwargs):
        gerufen.update(kwargs)
        return {"task": "deploy_docker_compose", "deployed": True,
                "container_id": "cid123", "health": "healthy", "port": 3012,
                "errors": []}
    monkeypatch.setattr(generator.a2a_client, "deploy_docker_compose", fake_deploy)

    erg = generator.deploye_code_objekt(code["id"])
    assert erg["deployed"] is True
    assert gerufen["container"] == "aistudio-prod", \
        "docker cp braucht den realen Containernamen (kein Doppelsuffix)"
    assert gerufen["source_path"] == "/app/data/generiert/src-app"


def test_deploy_health_running_wird_healthy(exec_an, temp_dir, monkeypatch):
    """t_f793e903 Bug 3: Hermes antwortet 'running (compose --wait bestanden,
    kein Healthcheck definiert)' — das muss als healthy (degraded-OK) am
    Objekt landen, nicht als health:'unknown'."""
    code = storage.neues_objekt("code", "docker-compose.yml",
                                data={"code": GUELTIG, "sprache": "yaml",
                                      "validated": True})
    monkeypatch.setattr(
        generator.a2a_client, "deploy_docker_compose",
        lambda path, **kwargs: {
            "task": "deploy_docker_compose", "deployed": True,
            "container_id": "cid", "port": 3013,
            "health": "running (compose --wait bestanden, kein Healthcheck "
                      "definiert)", "errors": []})
    erg = generator.deploye_code_objekt(code["id"])
    assert erg["deployed"] is True
    d = storage.lade_objekt(code["id"])["data"]
    assert d["health"] == "healthy", \
        "'running/compose --wait bestanden' muss als healthy normalisiert werden"


@pytest.mark.parametrize("roh,erwartet", [
    ("healthy", "healthy"),
    ("Up 45 seconds", "healthy"),
    ("running (compose --wait bestanden, kein Healthcheck definiert)", "healthy"),
    ("compose --wait bestanden", "healthy"),
    ("unhealthy", "unhealthy"),
    ("Restarting (1) 12 seconds", "unhealthy"),
    ("Exited (0) 3 seconds ago", "unhealthy"),
    ("dead", "unhealthy"),
    ("", "unknown"),
    (None, "unknown"),
    ("kein status", "unknown"),
])
def test_normalisiere_health(roh, erwartet):
    """t_f793e903 Bug 3 (Unit): Hermes-Health-Freitext → §18.15-ENUM."""
    assert generator._normalisiere_health(roh) == erwartet
