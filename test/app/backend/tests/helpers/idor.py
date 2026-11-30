# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""§19.3-IDOR-Test-Helfer: zwei User, zwei Tokens, IDOR-Assertions.

Aufbau analog test_zugriff.py — hermetisch (tmp-Verzeichnisse, gemockter
Mail-Versand), kein echter LLM-Call, keine echte Redis/PG-Abhängigkeit:
- QUEUE hermetisch aus (conftest schaltet QUEUE_ENABLED aus; hier nochmal
  defensiv, weil verfeinern/generieren sonst echte Jobs stellen würden)
- LLMM-Calls werden je Test via monkeypatch gefälscht

Zwei User (A = Owner, B = fremder User) mit echten JWT-Tokens über
/api/auth/register + /api/auth/login (KI_MAIL_ENABLED=false + .test-Domain
→ kein Mail-Versand, direkt verifiziert).
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_TESTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_TESTS_DIR.parent))


@pytest.fixture()
def idor_env(tmp_path, monkeypatch):
    """Hermetische Basis-Env für IDOR-Tests (Storage auf Temp, Mail gemockt)."""
    from backend import auth, storage, versionierung

    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")

    objekte_dir = tmp_path / "objekte"
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "OBJEKTE_DIR", objekte_dir)
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    # versionierung nutzt ein eigenes OBJEKTE_DIR (aus config.DATA_DIR bei Import)
    monkeypatch.setattr(versionierung, "OBJEKTE_DIR", objekte_dir)

    import backend.mail as mail_modul
    monkeypatch.setattr(mail_modul, "sende_verifizierungs_mail",
                        lambda to, name, verify_token, base_url="": "mocked")
    monkeypatch.setattr(mail_modul, "sende_mail",
                        lambda to, subject, body, sender="": "mocked")
    return tmp_path


@pytest.fixture()
def idor(idor_env, monkeypatch):
    """Zwei User (A=Owner, B=fremd) mit JWTs + TestClient + Snippets.

    Bietet:
    - client: TestClient
    - user_a/user_b: {token, user}
    - projekt: Antwort von POST /api/objekte (A's Projekt)
    - objekt: Antwort von POST /api/objekte (Objekt in A's Projekt)
    - token/header: Helfer
    """
    from backend.main import app

    client = TestClient(app)

    def registrieren(name, email):
        r = client.post("/api/auth/register", json={
            "name": name, "email": email, "password": "pass123"})
        assert r.status_code == 201, r.text
        daten = r.json()
        if "token" not in daten:  # nicht-verifiziert → verify-Flow
            r2 = client.get("/api/auth/verify",
                            params={"token": daten["user"]["verify_token"]})
            assert r2.status_code == 200, r2.text
            daten = r2.json()
        return daten

    user_a = registrieren("User A", "a@idor.test")
    user_b = registrieren("User B", "b@idor.test")

    projekt = _objekt_anlegen(client, user_a["token"], "IDOR-Projekt A")
    objekt = _objekt_anlegen(client, user_a["token"], "Objekt in A",
                             parent=projekt["id"])

    return {
        "client": client,
        "user_a": user_a,
        "user_b": user_b,
        "projekt": projekt,
        "objekt": objekt,
        "tmp": idor_env,
    }


def _objekt_anlegen(client, token, title, parent=None):
    """Objekt/Projekt anlegen; rohe API-Antwort zurückgeben."""
    r = client.post("/api/objekte", json={
        "type": "idee" if parent is None else "konzept",
        "title": title, "beschreibung": "IDOR-Test",
        **({"parent": parent} if parent else {})},
        headers=_h(token))
    assert r.status_code == 201, r.text
    return r.json()


def _h(token):
    """Authorization-Header für JWT."""
    return {"Authorization": f"Bearer {token}"}


def _a_post(client, token, url):
    """POST ohne Body (Kanban-typisch) — 403/404/422/200 sind ok, 200 nie bei fremd."""
    return client.post(url, headers=_h(token))


def _erstelle_task(client, token, projekt_id, titel="Fremder Task"):
    r = client.post(f"/api/projekte/{projekt_id}/kanban", json={
        "titel": titel}, headers=_h(token))
    assert r.status_code == 201, r.text
    return r.json()


def _erwartung_fremd(antwort):
    """IDOR-Assertion: 403/404 erwartet; nie 200/201."""
    assert antwort.status_code in (403, 404), (
        f"IDOR-LÜCKE: Status {antwort.status_code} für fremdes Objekt! "
        f"Body: {antwort.text[:200]}")
    assert antwort.status_code != 200


def _llm_fuer_verfeinern(monkeypatch):
    """generator.chat_json fälschen: 1 Kind vorschlagen."""
    from backend import generator
    monkeypatch.setattr(generator, "chat_json",
                        lambda nachrichten, *a, **k: {"kinder": [
                            {"type": "konzept", "title": "KI-Kind",
                             "beschreibung": "generiert", "data": {}}]})