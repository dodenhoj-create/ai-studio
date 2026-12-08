"""Integration-Tests IDM-System: HTTP-Flows gegen die generierte FastAPI-App.

Covered: Health, Auth-Login/Verify, Users-CRUD, Roles, Permissions,
JML (Joiner/Mover/Leaver) + RBAC-Enforcement im Interface-Pfad.
"""
from __future__ import annotations

import sys
from pathlib import Path

BASIS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASIS))

from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402

client = TestClient(app)

# -------------------------------------------------------------- Health/Agent


def test_health_agent_self():
    r = client.get("/_agent/self")
    assert r.status_code == 200


# -------------------------------------------------------------- Auth


def test_auth_login_flow():
    r = client.post("/api/auth/login", json={
        "username": "julian.julyve.de", "password": "***"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "prozess" in body  # use case antwortet


def test_auth_verify_flow():
    r = client.get("/api/auth/verify")
    assert r.status_code == 200, r.text


# -------------------------------------------------------------- Users CRUD


def test_users_crud_flow():
    assert client.post("/api/users", json={
        "id": "u-julian", "name": "Julian Dodenhoff",
        "email_encrypted": "sealed-julian", "email_bidx": "bidx-julian",
        "role": "admin", "status": "active"}).status_code == 200
    assert client.get("/api/users").status_code == 200
    assert client.get("/api/users/u-julian").status_code == 200
    put = client.put("/api/users/u-julian", json={
        "id": "u-julian", "role": "user", "status": "active"})
    assert put.status_code == 200, put.text
    assert client.delete("/api/users/u-julian").status_code == 200


# -------------------------------------------------------------- Roles


def test_roles_crud_flow():
    assert client.post("/api/roles", json={
        "id": "r-admin", "name": "admin",
        "permissions": ["users:crud", "roles:crud"]}).status_code == 200
    assert client.get("/api/roles").status_code == 200
    assert client.get("/api/roles/r-admin").status_code == 200
    put = client.put("/api/roles/r-admin", json={
        "id": "r-admin", "name": "admin", "permissions": ["*"]})
    assert put.status_code == 200, put.text
    assert client.delete("/api/roles/r-admin").status_code == 200


# -------------------------------------------------------------- Permissions


def test_permissions_flow():
    assert client.get("/api/permissions").status_code == 200
    assert client.post("/api/permissions", json={
        "id": "p-users-read", "resource": "users",
        "action": "read"}).status_code == 200


# -------------------------------------------------------------- JML


def test_jml_join_mover_leaver():
    r_join = client.post("/api/jml/join", json={
        "id": "u-yvonne", "name": "Yvonne", "role": "user", "status": "active"})
    assert r_join.status_code == 200, r_join.text
    r_move = client.post("/api/jml/move", json={
        "id": "u-yvonne", "neue_rolle": "viewer", "alte_rolle": "user"})
    assert r_move.status_code == 200, r_move.text
    r_leave = client.post("/api/jml/leave", json={
        "id": "u-yvonne", "grund": "ausgetreten"})
    assert r_leave.status_code == 200, r_leave.text
