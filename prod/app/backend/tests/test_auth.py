# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für §19.1: Register, Login, Verify, Auth-Middleware."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture()
def temp_users(tmp_path, monkeypatch):
    """users.json auf Temp-Verzeichnis umbiegen."""
    users_file = tmp_path / "users.json"
    monkeypatch.setattr(auth, "USERS_FILE", users_file)
    return tmp_path


@pytest.fixture()
def client(temp_users):
    return TestClient(app)


# ------------------------------------------------------------------ register

def test_register_ok(client):
    r = client.post("/api/auth/register", json={
        "name": "Max Mustermann",
        "email": "max@test.de",
        "password": "geheim123",
    })
    assert r.status_code == 201
    d = r.json()
    assert "token" in d
    assert d["user"]["email"] == "max@test.de"
    assert d["user"]["name"] == "Max Mustermann"
    assert "passwort_hash" not in d["user"]


def test_register_doppelte_email(client):
    client.post("/api/auth/register", json={
        "name": "Max", "email": "max@test.de", "password": "123456",
    })
    r = client.post("/api/auth/register", json={
        "name": "Max 2", "email": "max@test.de", "password": "abcdef",
    })
    assert r.status_code == 422
    assert "bereits registriert" in r.json()["detail"]


# ------------------------------------------------------------------ login

def test_login_ok(client):
    client.post("/api/auth/register", json={
        "name": "Max", "email": "max@test.de", "password": "geheim123",
    })
    r = client.post("/api/auth/login", json={
        "email": "max@test.de", "password": "geheim123",
    })
    assert r.status_code == 200
    d = r.json()
    assert "token" in d
    assert d["user"]["email"] == "max@test.de"


def test_login_falsches_passwort(client):
    client.post("/api/auth/register", json={
        "name": "Max", "email": "max@test.de", "password": "geheim123",
    })
    r = client.post("/api/auth/login", json={
        "email": "max@test.de", "password": "falsch",
    })
    assert r.status_code == 401
    assert "Ungültige" in r.json()["detail"]


def test_login_unbekannte_email(client):
    r = client.post("/api/auth/login", json={
        "email": "gibts@nicht.de", "password": "egal123",
    })
    assert r.status_code == 401


# ------------------------------------------------------------------ me

def test_auth_me(client):
    r = client.post("/api/auth/register", json={
        "name": "Max", "email": "max@test.de", "password": "geheim123",
    })
    token = r.json()["token"]
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "max@test.de"


def test_auth_me_ohne_token(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_auth_me_falsches_token(client):
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer ungueltig"})
    assert r.status_code == 401


# ------------------------------------------------------------------ verify

def test_verify_token_abgelaufen(client):
    # Manuell abgelaufenen Token bauen (exp in der Vergangenheit)
    import time
    from jose import jwt
    payload = {
        "sub": "fake-id", "email": "fake@test.de", "name": "Fake",
        "rolle": "editor", "exp": time.time() - 10, "iat": time.time() - 3700,
    }
    token = jwt.encode(payload, auth.JWT_SECRET, algorithm=auth.JWT_ALGORITHM)
    with pytest.raises(auth.AuthFehler, match="ungültig"):
        auth.verify_token(token)


# ------------------------------------------------------------------ middleware

def test_api_geschuetzt_nach_register(client):
    """Nach dem ersten Register sind andere Endpoints geschützt."""
    # Ohne User ist die API frei (Dev-Modus)
    r = client.get("/api/baum")
    assert r.status_code == 200
    # Nach Register: geschützt
    r = client.post("/api/auth/register", json={
        "name": "Max", "email": "max@test.de", "password": "geheim123",
    })
    token = r.json()["token"]
    r = client.get("/api/baum")
    assert r.status_code == 401
    # Mit Token: wieder frei
    r = client.get("/api/baum", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


def test_auth_token_gibt_user_zurueck(client):
    """get_user liefert das User-Dict ohne Passwort-Hash."""
    r = client.post("/api/auth/register", json={
        "name": "Max", "email": "max@test.de", "password": "geheim123",
    })
    token = r.json()["token"]
    user = asyncio.run(auth.get_user(token))
    assert user["email"] == "max@test.de"
    assert "passwort_hash" not in user

# ------------------------------------------------------------------ Missbrauchsschutz
# Details/Rate-Limit/Captcha: test_rate_limit.py. Hier nur die Auth-Sicht.

def test_register_honeypot_befuellt_400(client):
    r = client.post("/api/auth/register", json={
        "name": "Bot", "email": "bot@test.de", "password": "geheim123",
        "website": "http://spam.example",
    })
    assert r.status_code == 400
    assert asyncio.run(auth.get_user_by_email("bot@test.de")) is None


def test_register_leeres_honeypot_und_alte_form_ok(client):
    r = client.post("/api/auth/register", json={
        "name": "Max", "email": "max2@test.de", "password": "geheim123",
        "website": "", "form_started_at": 1,
    })
    assert r.status_code == 201   # form_started_at weit in der Vergangenheit


def test_login_zeigt_weiter_401_bei_falschem_passwort_ohne_limit(client):
    client.post("/api/auth/register", json={
        "name": "Max", "email": "max3@test.de", "password": "geheim123",
    })
    for _ in range(3):
        r = client.post("/api/auth/login", json={
            "email": "max3@test.de", "password": "falsch"})
        assert r.status_code == 401

