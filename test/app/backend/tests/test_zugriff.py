# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für §19.3: Projekt-Zugriffskontrolle (Owner/Mitglieder/Rollen).

Testet:
- User A kann eigenes Projekt sehen, User B nicht
- User B nach Einladung sehen
- Rolle viewer kann nicht editieren
- admin kann löschen, editor kann nicht löschen
- Neue Endpoints: Mitgliederliste, Mitglied hinzufügen/entfernen
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth, storage  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture()
def temp_env(tmp_path, monkeypatch):
    """Isoliertes Test-Setup: users.json + data/ auf Temp umleiten.

    WICHTIG: mail.sende_verifizierungs_mail wird gemockt, damit nie echte
    Mails verschickt werden — auch nicht bei KI_MAIL_ENABLED=true oder
    Domain-Prüfungen die durch den Guard rutschen.
    """
    users_file = tmp_path / "users.json"
    monkeypatch.setattr(auth, "USERS_FILE", users_file)

    objekte_dir = tmp_path / "objekte"
    projekte_dir = tmp_path / "projekte"
    index_db = tmp_path / ".ki-dev" / "index.db"
    kanban_db = tmp_path / ".ki-dev" / "kanban.db"

    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "OBJEKTE_DIR", objekte_dir)
    monkeypatch.setattr(storage, "INDEX_DB", index_db)
    monkeypatch.setattr(storage, "KANBAN_DB", kanban_db)

    # Mail-Versand komplett mocken — verhindert echte Mails an Test-Adressen
    import backend.mail as mail_modul
    monkeypatch.setattr(mail_modul, "sende_verifizierungs_mail",
                        lambda to, name, verify_token, base_url="": "mocked-msg-id")
    monkeypatch.setattr(mail_modul, "sende_mail",
                        lambda to, subject, body, sender="": "mocked-msg-id")

    return tmp_path


@pytest.fixture()
def client(temp_env):
    return TestClient(app)


# ------------------------------------------------------------------ Helpers

def _registrieren(client, name="User A", email="a@test.de", pw="pass123"):
    r = client.post("/api/auth/register", json={
        "name": name, "email": email, "password": pw})
    assert r.status_code == 201
    return r.json()


def _projekt_anlegen(client, token, titel="Test-Projekt"):
    r = client.post("/api/objekte", json={
        "type": "idee", "title": titel,
        "beschreibung": "Ein Test"},
        headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201
    return r.json()


# ------------------------------------------------------------------ Tests

def test_projekt_erstellung_setzt_owner_und_admin(client):
    """Beim Anlegen wird der eingeloggte User Owner + admin-Mitglied."""
    user_a = _registrieren(client)
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]
    # Projekt-JSON direkt prüfen
    p = storage._lade_projekt(pid)
    assert p["owner"] == user_a["user"]["id"]
    assert any(m["user_id"] == user_a["user"]["id"] and m["rolle"] == "admin"
               for m in p["mitglieder"])


def test_user_a_sieht_eigenes_projekt_user_b_nicht(client):
    """User A sieht sein Projekt im Baum, User B nicht."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # A sieht es
    r = client.get("/api/baum",
                   headers={"Authorization": f"Bearer {user_a['token']}"})
    assert r.status_code == 200
    assert any(w["id"] == pid for w in r.json()["wurzeln"])

    # B sieht es NICHT
    r = client.get("/api/baum",
                   headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200
    assert not any(w["id"] == pid for w in r.json()["wurzeln"])


def test_user_b_kann_projekt_nicht_lesen_ohne_einladung(client):
    """User B bekommt 403 beim direkten Zugriff auf das Objekt."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    r = client.get(f"/api/objekte/{pid}",
                   headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 403


def test_user_b_nach_einladung_sehen(client):
    """Nachdem B als Mitglied hinzugefügt wurde, sieht er das Projekt."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # B hinzufügen (viewer reicht zum Sehen)
    r = client.post(f"/api/projekte/{pid}/mitglied",
                    json={"user_id": user_b["user"]["id"], "rolle": "viewer"},
                    headers={"Authorization": f"Bearer {user_a['token']}"})
    assert r.status_code == 201

    # B sieht das Projekt jetzt im Baum
    r = client.get("/api/baum",
                   headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200
    assert any(w["id"] == pid for w in r.json()["wurzeln"])

    # B kann das Objekt direkt lesen
    r = client.get(f"/api/objekte/{pid}",
                   headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200


def test_rolle_viewer_kann_nicht_editieren(client):
    """Viewer (lesend) kann nicht patchen."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # B als viewer einladen
    client.post(f"/api/projekte/{pid}/mitglied",
                json={"user_id": user_b["user"]["id"], "rolle": "viewer"},
                headers={"Authorization": f"Bearer {user_a['token']}"})

    # B darf lesen
    r = client.get(f"/api/objekte/{pid}",
                   headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200

    # B darf NICHT patchen
    r = client.patch(f"/api/objekte/{pid}",
                     json={"title": "Umbenannt"},
                     headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 403

    # B darf auch KEIN neues Objekt anlegen (nicht mal unter dem Projekt)
    r = client.post("/api/objekte",
                    json={"type": "attribut", "title": "x", "parent": pid},
                    headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 403


def test_editor_kann_editieren_aber_nicht_loeschen(client):
    """Editor kann patchen, aber nicht löschen."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # B als editor einladen
    client.post(f"/api/projekte/{pid}/mitglied",
                json={"user_id": user_b["user"]["id"], "rolle": "editor"},
                headers={"Authorization": f"Bearer {user_a['token']}"})

    # B darf patchen
    r = client.patch(f"/api/objekte/{pid}",
                     json={"title": "Umbenannt"},
                     headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200

    # B darf NICHT löschen
    r = client.delete(f"/api/objekte/{pid}",
                      headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 403


def test_admin_kann_loeschen(client):
    """Admin-Mitglied (oder Owner) kann löschen."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # B als admin einladen
    client.post(f"/api/projekte/{pid}/mitglied",
                json={"user_id": user_b["user"]["id"], "rolle": "admin"},
                headers={"Authorization": f"Bearer {user_a['token']}"})

    # B (admin) darf löschen
    r = client.delete(f"/api/objekte/{pid}",
                      headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200
    assert r.json()["geloescht"] == 1


def test_nur_admin_darf_mitglieder_verwalten(client):
    """Nur admin/owner kann Mitglieder hinzufügen/entfernen."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    user_c = _registrieren(client, "C", "c@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # B (viewer) versucht, C einzuladen -> 403
    client.post(f"/api/projekte/{pid}/mitglied",
                json={"user_id": user_b["user"]["id"], "rolle": "viewer"},
                headers={"Authorization": f"Bearer {user_a['token']}"})
    r = client.post(f"/api/projekte/{pid}/mitglied",
                    json={"user_id": user_c["user"]["id"], "rolle": "viewer"},
                    headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 403

    # A (owner/admin) darf einladen
    r = client.post(f"/api/projekte/{pid}/mitglied",
                    json={"user_id": user_c["user"]["id"], "rolle": "viewer"},
                    headers={"Authorization": f"Bearer {user_a['token']}"})
    assert r.status_code == 201

    # B (viewer) versucht, C zu entfernen -> 403
    r = client.delete(
        f"/api/projekte/{pid}/mitglied/{user_c['user']['id']}",
        headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 403

    # A (owner/admin) darf entfernen
    r = client.delete(
        f"/api/projekte/{pid}/mitglied/{user_c['user']['id']}",
        headers={"Authorization": f"Bearer {user_a['token']}"})
    assert r.status_code == 200


def test_mitgliederliste(client):
    """GET /api/projekte/{id}/mitglieder liefert Owner + Mitglieder."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # B als editor hinzufügen
    client.post(f"/api/projekte/{pid}/mitglied",
                json={"user_id": user_b["user"]["id"], "rolle": "editor"},
                headers={"Authorization": f"Bearer {user_a['token']}"})

    r = client.get(f"/api/projekte/{pid}/mitglieder",
                   headers={"Authorization": f"Bearer {user_a['token']}"})
    assert r.status_code == 200
    mitglieder = r.json()["mitglieder"]
    assert len(mitglieder) == 2
    owner = next(m for m in mitglieder if m["owner"])
    assert owner["user_id"] == user_a["user"]["id"]
    assert owner["rolle"] == "admin"
    editor = next(m for m in mitglieder if not m["owner"])
    assert editor["user_id"] == user_b["user"]["id"]
    assert editor["rolle"] == "editor"


def test_hat_zugriff_hierarchie(client):
    """Die interne hat_zugriff-Funktion respektiert die Rollen-Hierarchie."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    projekt = _projekt_anlegen(client, user_a["token"])
    pid = projekt["id"]

    # Owner hat alle Rollen
    assert storage.hat_zugriff(pid, user_a["user"]["id"], "viewer")
    assert storage.hat_zugriff(pid, user_a["user"]["id"], "editor")
    assert storage.hat_zugriff(pid, user_a["user"]["id"], "admin")

    # viewer-Mitglied hat nur viewer
    storage.mitglied_hinzufuegen(pid, user_b["user"]["id"], "viewer")
    assert storage.hat_zugriff(pid, user_b["user"]["id"], "viewer")
    assert not storage.hat_zugriff(pid, user_b["user"]["id"], "editor")
    assert not storage.hat_zugriff(pid, user_b["user"]["id"], "admin")


def test_alle_objekte_filtert_nach_zugriff(client):
    """GET /api/objekte zeigt nur Objekte aus zugänglichen Projekten."""
    user_a = _registrieren(client, "A", "a@x.test")
    user_b = _registrieren(client, "B", "b@x.test")
    p1 = _projekt_anlegen(client, user_a["token"], "Projekt A")
    p2 = _projekt_anlegen(client, user_b["token"], "Projekt B")

    # A sieht nur sein Projekt + dessen Kinder
    r = client.get("/api/objekte",
                   headers={"Authorization": f"Bearer {user_a['token']}"})
    assert r.status_code == 200
    ids = {o["id"] for o in r.json()}
    assert p1["id"] in ids
    assert p2["id"] not in ids

    # B sieht nur sein Projekt
    r = client.get("/api/objekte",
                   headers={"Authorization": f"Bearer {user_b['token']}"})
    assert r.status_code == 200
    ids = {o["id"] for o in r.json()}
    assert p2["id"] in ids
    assert p1["id"] not in ids
