# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""DSGVO User-Pseudonymisierung (Task t_1017350e, 99_argon_review.md §4.2).

Zwei Ebenen:
1. Hermetische Tests (JSON-Spur, conftest zwingt PG_FORCED_OFF=True): Wrapper,
   Endpoints, Rollen-Regeln — ohne PostgreSQL.
2. Migration-Inhaltstests: 0007-SQL enthält Funktion + RESTRICT-Logik.

Die DB-Integrationstests (Stored Function gegen echtes PG) laufen separat im
Container gegen die Live-DB — dort verifiziert der Task-Abschluss die
Funktion direkt (docker exec psql), nicht via pytest-DSN.
"""
import json
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture()
def temp_users(tmp_path, monkeypatch):
    users_file = tmp_path / "users.json"
    monkeypatch.setattr(auth, "USERS_FILE", users_file)
    return tmp_path


@pytest.fixture()
def client(temp_users):
    return TestClient(app)


def _register(client, name, email, password="geheim123"):
    r = client.post("/api/auth/register", json={
        "name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


def _zum_admin_machen():
    """Ersten (einzigen) User in users.json zum admin machen + Token."""
    users = auth._lade_users()
    users[0]["rolle"] = "admin"
    auth._schreibe_users(users)
    return auth._erstelle_token(users[0])


def _editor_token_fuer(email):
    users = auth._lade_users()
    return auth._erstelle_token(
        [u for u in users if u["email"] == email][0])


# ---------------------------------------------------------------- Wrapper

def test_json_spur_pseudonymisiert_und_behaelt_id(temp_users):
    """auth.gdpr_user_anonymisieren(): pseudo Name/Email, Hash weg, ID bleibt."""
    u1 = auth._neues_user_dict("Max Mustermann", "max@test.de",
                               auth._hash_passwort("geheim123"), "editor")
    auth._schreibe_users([u1])

    async def _run():
        return await auth.gdpr_user_anonymisieren(u1["id"])

    asyncio_run = __import__("asyncio").run
    vorher = asyncio_run(_run())
    assert vorher is not None
    assert vorher["name"] == "Max Mustermann"
    assert vorher["email"] == "max@test.de"

    pseud = [u for u in auth._lade_users() if u["id"] == u1["id"]][0]
    assert pseud["name"] == f"Ehemaliger Nutzer #{u1['id'][:8]}"
    assert pseud["email"] == f"deleted_{u1['id'][:8]}@anonymized.local"
    assert pseud["passwort_hash"] is None
    assert pseud["verified"] is False
    assert "verify_token" not in pseud or pseud["verify_token"] is None
    assert pseud["id"] == u1["id"]  # UUID bleibt — Referenzen intakt

    # Unbekannter User → None
    async def _run2():
        return await auth.gdpr_user_anonymisieren(str(uuid.uuid4()))

    assert asyncio_run(_run2()) is None


# ---------------------------------------------------------------- Endpoint

def test_endpoint_404_bei_unbekanntem_user(client):
    r = client.delete(f"/api/auth/users/{uuid.uuid4()}")
    # Dev-Modus (keine Nuter im conftest-users.json): Zugriff erlaubt → 404.
    # 403 wäre ebenfalls tolerierbar (Auth hängt von Nutzer-Menge ab).
    assert r.status_code in (404, 403), r.text


def test_endpoint_mit_admin_token(client):
    """Admin ruft DELETE auf: 200 + Audit-Text 'User <name> anonymized by <id>'."""
    _register(client, "Admin", "admingdpr@test.de")
    admin_token = _zum_admin_machen()
    d2 = _register(client, "Max", "gdprziel@test.de")
    uid2 = d2["user"]["id"]

    r = client.delete(f"/api/auth/users/{uid2}", headers={
        "Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "anonymized"
    assert body["user_id"] == uid2
    assert body["vorher"]["name"] == "Max"
    assert "anonymized by" in body["audit"]
    # Pseudonymisierung real passiert
    pseud = [u for u in auth._lade_users() if u["id"] == uid2][0]
    assert pseud["name"] == f"Ehemaliger Nutzer #{uid2[:8]}"
    assert pseud["passwort_hash"] is None


def test_endpoint_verweigert_fuer_nicht_admin(client):
    """Editor (kein admin) darf FREMDE User nicht pseudonymisieren → 403."""
    _register(client, "Admin", "admingdpr2@test.de")
    _zum_admin_machen()
    _register(client, "EditorC", "gdpr-editorc@test.de")  # Editor ohne Ziel-Rolle
    d2 = _register(client, "Max", "gdprnichtadmin@test.de")
    uid2 = d2["user"]["id"]
    editor_token = _editor_token_fuer("gdpr-editorc@test.de")

    r = client.delete(f"/api/auth/users/{uid2}", headers={
        "Authorization": f"Bearer {editor_token}"})
    assert r.status_code == 403, r.text
    # Nichts passiert
    u = [u for u in auth._lade_users() if u["id"] == uid2][0]
    assert u["name"] == "Max"


def test_endpoint_self_service_eigenes_konto(client):
    """Art. 17 Self-Service: User pseudonymisiert den EIGENEN Account → 200."""
    d = _register(client, "Ich Selbst", "selfservice@test.de")
    uid = d["user"]["id"]
    token = auth._erstelle_token(
        [u for u in auth._lade_users() if u["id"] == uid][0])
    r = client.delete(f"/api/auth/users/{uid}", headers={
        "Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    pseud = [u for u in auth._lade_users() if u["id"] == uid][0]
    assert pseud["name"] == f"Ehemaliger Nutzer #{uid[:8]}"


def test_login_nach_pseudonymisierung_gesperrt(client):
    _register(client, "Admin", "admingdpr3@test.de")
    admin_token = _zum_admin_machen()
    d2 = _register(client, "Max", "logingdpr@test.de")
    uid2 = d2["user"]["id"]

    r = client.delete(f"/api/auth/users/{uid2}", headers={
        "Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 200, r.text
    # Login mit alten Daten: pseudonymisierter User ist verified=False
    r2 = client.post("/api/auth/login", json={
        "email": "logingdpr@test.de", "password": "geheim123"})
    assert r2.status_code == 401


def test_membership_endpoint_ohne_pg_501(client):
    """Ohne PG: DELETE .../members/{id} antwortet 501 (Multi-Tenant nötig)."""
    _register(client, "Admin", "membertest@test.de")
    admin_token = _zum_admin_machen()
    d2 = _register(client, "Max", "memberziel@test.de")
    r = client.delete(
        f"/api/auth/workspaces/{uuid.uuid4()}/members/{d2['user']['id']}",
        headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 501, r.text


# ---------------------------------------------------------------- Migration

def test_migrations_sql_enthaelt_funktion_und_restrict():
    """0007-SQL: Funktion + RESTRICT + drei Tabellen; kein CASCADE-Umbau
    auf workspace_memberships."""
    sql = Path(__file__).resolve().parent.parent / "migrations" / \
        "0007_gdpr_user_pseudonymization.sql"
    text = sql.read_text(encoding="utf-8")
    assert "gdpr_anonymize_user" in text
    assert "ON DELETE RESTRICT" in text
    for tbl in ("architecture_node_revisions", "node_ownership_assignments",
                "node_subscriptions"):
        assert tbl in text
    # Nach dem DO-Block (FK-Härtung) folgt NICHTS, das memberships ändert —
    # der Abschluss-Kommentar erwähnt CASCADE bleibt, aber kein DDL.
    nach_do = text.rsplit("END;\n$$;", 1)[-1]
    assert "ALTER TABLE" not in nach_do, "Kein DDL nach dem FK-DO-Block"
