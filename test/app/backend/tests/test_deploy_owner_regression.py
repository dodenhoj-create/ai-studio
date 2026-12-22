# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Regressionstests t_f793e903 Bug 1: projekt.json owner=null sperrt Deploy.

Beobachteter Defekt (22.12., E2E aus t_e5fd280b): Self-Service-User legt ein
freistehendes code-Objekt an (POST /api/objekte ohne parent), laedt die
Objektliste (GET /api/objekte), validiert und bekommt beim Deploy 403
"Kein Zugriff auf dieses Projekt" — die projekt.json traegt owner=null.

Ursachenkette:
1. storage.neues_objekt legte projekt.json NUR bei type="idee" an —
   freistehende Objekte anderer Typen blieben ohne Berechtigungsdatei.
2. Der Altbestand-Fallback in storage._lade_projekt MATERIALISIERTE bei der
   ersten Lesung (alle_objekte/HAT-WURZEL-ZUGRIFF-Pfad) eine projekt.json mit
   owner=null auf Platte.
3. Ab da galt das Projekt als geschuetzt — Creator ohne Owner-Eintrag -> 403,
   und das Objekt verschwand aus der eigenen Liste.

Fix-Richtung (getestet hier):
- Jedes WURZEL-Objekt (parent=None, egal welcher Typ) bekommt eine
  projekt.json mit owner=Creator + admin-Mitglied.
- _lade_projekt-Fallback ist read-only (kein Materialisieren mehr).
- Bereits existierende Leere-Artefakt-Dateien (owner=null, keine Mitglieder)
  werden wie Altbestand behandelt: offen statt "niemand hat Zugriff".
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth, storage  # noqa: E402
from backend.main import app  # noqa: E402


GUELTIG = """services:
  web:
    image: nginx:alpine
    ports:
      - "3099:80"
"""


@pytest.fixture()
def temp_env(tmp_path, monkeypatch):
    """Isoliertes Test-Setup: users.json + data/ auf Temp umleiten.

    WICHTIG: mail.sende_verifizierungs_mail wird gemockt, damit nie echte
    Mails verschickt werden.
    """
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")

    import backend.mail as mail_modul
    monkeypatch.setattr(mail_modul, "sende_verifizierungs_mail",
                        lambda to, name, verify_token, base_url="": "mocked")
    monkeypatch.setattr(mail_modul, "sende_mail",
                        lambda to, subject, body, sender="": "mocked")
    return tmp_path


@pytest.fixture()
def client(temp_env):
    return TestClient(app)


# --------------------------------------------------- Wurzel-Create bekommt Owner

def test_wurzel_create_beliebigen_typs_bekommt_projekt_json_mit_owner(temp_env):
    """Jedes parentless Objekt (nicht nur 'idee') bekommt eine projekt.json
    mit owner=Creator (§19.3) — sonst bleibt es 'Altbestand', bis der
    Lese-Pfad es mit owner=null materialisiert (Deploy-403, t_f793e903)."""
    obj = storage.neues_objekt("code", "docker-compose.yml",
                               data={"code": GUELTIG, "sprache": "yaml"},
                               user="u-creator")
    pfad = storage._projekt_pfad(obj["id"])
    assert pfad.is_file(), \
        "parentless Create muss sofort eine projekt.json anlegen"
    projekt = json.loads(pfad.read_text(encoding="utf-8"))
    assert projekt["owner"] == "u-creator"
    assert any(m.get("user_id") == "u-creator" and m.get("rolle") == "admin"
               for m in projekt["mitglieder"])


def test_idee_create_behaelt_owner(temp_env):
    """Bestehende idee-Semantik unveraendert: Owner + admin-Mitglied."""
    obj = storage.neues_objekt("idee", "Projekt", user="u-a")
    projekt = json.loads(storage._projekt_pfad(obj["id"]).read_text(encoding="utf-8"))
    assert projekt["owner"] == "u-a"


def test_kind_create_bekommt_keine_eigene_projekt_json(temp_env):
    """Kind-Objekte erben die Wurzel-Berechtigung — keine eigene Datei."""
    wurzel = storage.neues_objekt("idee", "Projekt", user="u-a")
    kind = storage.neues_objekt("code", "docker-compose.yml",
                                parent=wurzel["id"], user="u-a")
    assert not storage._projekt_pfad(kind["id"]).is_file()


# --------------------------------------------------- Altbestand-Fallback read-only

def test_lade_projekt_fallback_schreibt_keine_datei(temp_env):
    """t_f793e903: Der Altbestand-Fallback von _lade_projekt ist READ-ONLY.
    Genau das Materialisieren hat bei der ersten Lesung owner=null-Dateien
    erzeugt und den Creator ausgesperrt. (Altbestand simuliert durch Löschen
    der beim Create angelegten projekt.json.)"""
    obj = storage.neues_objekt("konzept", "Freistehendes Konzept",
                               user="u-creator")
    storage._projekt_pfad(obj["id"]).unlink()   # Altbestand simulieren
    projekt = storage._lade_projekt(obj["id"])
    assert projekt["owner"] is None   # Altbestand-Info im Speicher
    assert not storage._projekt_pfad(obj["id"]).is_file(), \
        "_lade_projekt darf KEINE projekt.json auf Platte schreiben"


def test_alle_objekte_materialisiert_keine_owner_null_datei(temp_env):
    """Der Listen-Pfad (alle_objekte mit user_id = GET /api/objekte) darf
    die projekt.json eines frischen Roots NICHT mit owner=null erzeugen."""
    obj = storage.neues_objekt("konzept", "Freistehendes Konzept",
                               user="u-creator")
    storage.alle_objekte(user_id="u-creator")
    pfad = storage._projekt_pfad(obj["id"])
    if pfad.is_file():
        projekt = json.loads(pfad.read_text(encoding="utf-8"))
        assert projekt.get("owner") == "u-creator", \
            "Lese-Pfad darf niemals owner=null materialisieren"


# --------------------------------------------------- Artefakt-Dateien sind offen

def test_artefakt_owner_null_ohne_mitglieder_ist_offen(temp_env):
    """Alt-Materialisierungs-Artefakte (owner=null, keine Mitglieder) werden
    wie fehlende projekt.json behandelt: offen (Dev/Altbestand) statt
    'niemand hat Zugriff'."""
    obj = storage.neues_objekt("code", "docker-compose.yml",
                               data={"code": GUELTIG, "sprache": "yaml"},
                               user="u-creator")
    pfad = storage._projekt_pfad(obj["id"])
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps({"id": obj["id"], "owner": None,
                                "mitglieder": []}, ensure_ascii=False),
                    encoding="utf-8")
    assert storage.projekt_geschuetzt(obj["id"]) is False
    ids = [o["id"] for o in storage.alle_objekte(user_id="u-fremd")]
    assert obj["id"] in ids, \
        "Artefakt-Wurzel muss wie Altbestand sichtbar bleiben"


def test_projekt_mit_mitgliedern_ist_geschuetzt(temp_env):
    """Nur echte Berechtigungen schuetzen: owner ODER Mitglieder vorhanden."""
    obj = storage.neues_objekt("konzept", "Konzept", user="u-a")
    storage.mitglied_hinzufuegen(obj["id"], "u-b", "viewer")
    assert storage.projekt_geschuetzt(obj["id"]) is True
    ids = [o["id"] for o in storage.alle_objekte(user_id="u-c")]
    assert obj["id"] not in ids


# --------------------------------------------------- API-Regression: Deploy-403

def _registrieren(client, name="KMU User", email="kmu@test.de"):
    r = client.post("/api/auth/register", json={
        "name": name, "email": email, "password": "pass123"})
    assert r.status_code == 201
    return r.json()


def test_register_create_validate_deploy_kein_403(client, monkeypatch):
    """Der originale Repro (t_f793e903): Self-Service-Register → parentless
    code-Create → Objektliste laden → validieren → deployen OHNE manuelle
    projekt.json-Korrektur. Deploy darf kein 403 'Kein Zugriff auf dieses
    Projekt' liefern (Execution Layer im Unit-Test aus → erwarteter 503)."""
    monkeypatch.setenv("A2A_EXEC_ENABLED", "false")
    user = _registrieren(client)
    token = user["token"]
    kopf = {"Authorization": f"Bearer {token}"}

    # 1. Freistehendes code-Objekt (Compose) anlegen — ohne parent
    r = client.post("/api/objekte", json={
        "type": "code", "title": "docker-compose.yml",
        "data": {"code": GUELTIG, "sprache": "yaml"}},
        headers=kopf)
    assert r.status_code == 201
    oid = r.json()["id"]

    # 2. Objektliste laden — löste früher die owner=null-Materialisierung aus
    r = client.get("/api/objekte", headers=kopf)
    assert r.status_code == 200
    assert any(o["id"] == oid for o in r.json()), \
        "Creator muss sein eigenes Objekt in der Liste sehen"

    # 3. Validieren (editor-Recht am eigenen Projekt)
    r = client.post(f"/api/objekte/{oid}/validieren", headers=kopf)
    assert r.status_code != 403
    assert r.status_code == 200
    assert r.json()["valid"] is True

    # 4. Deploy als Creator: KEIN 403 — ohne Hermes ist 503 korrekt
    r = client.post(f"/api/objekte/{oid}/deploy", headers=kopf)
    assert r.status_code != 403, \
        f"Deploy-403 trotz Creator-Owner (t_f793e903): {r.text[:200]}"
    assert r.status_code == 503, \
        f"Erwartet 503 (Execution Layer aus), got {r.status_code}: {r.text[:200]}"


def test_fremder_user_kein_deploy_auf_fremdes_projekt(client, monkeypatch):
    """Gegenprobe (§19.3 bleibt scharf): Nach dem Fix ist das parentless
    Objekt GESCHÜTZT — ein fremder User deployet nicht (403)."""
    monkeypatch.setenv("A2A_EXEC_ENABLED", "false")
    creator = _registrieren(client, "Creator", "creator@test.de")
    fremd = _registrieren(client, "Fremd", "fremd@test.de")
    kopf_c = {"Authorization": f"Bearer {creator['token']}"}
    kopf_f = {"Authorization": f"Bearer {fremd['token']}"}

    r = client.post("/api/objekte", json={
        "type": "code", "title": "docker-compose.yml",
        "data": {"code": GUELTIG, "sprache": "yaml", "validated": True}},
        headers=kopf_c)
    oid = r.json()["id"]

    r = client.post(f"/api/objekte/{oid}/deploy", headers=kopf_f)
    assert r.status_code == 403, \
        "Fremder User darf auf geschütztes Projekt NICHT deployen"
    # Creator hingegen: kein 403
    r = client.post(f"/api/objekte/{oid}/deploy", headers=kopf_c)
    assert r.status_code != 403
