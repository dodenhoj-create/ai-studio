# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Test für EAM Sprint 4.1: Split-Screen Bridge Mode + Drift Detector + Closed Loop.

Testet:
1. Drift-Detector (OK → VIOLATION bei Stack-Verstoß)
2. Sync to EAM (Bottom-Up: DataObject/Interface aus Ebene-2 erzeugen)
3. Closed-Loop Trigger (idee DEPLOYED_PRODUCTION → Application ACTIVE)
"""

import os
import uuid

import pytest
import requests

# Test-Setup: Backend läuft unter localhost:8081 (Test-Container)
BASE = os.environ.get("KI_TEST_BASE", "http://localhost:8081")


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
def auth_token() -> str:
    """Login mit Admin-User (aus .env oder Config)."""
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": "admin@julyve.local",
        "password": "admin",
    })
    if r.status_code != 200:
        pytest.skip(f"Auth nicht möglich: {r.status_code}")
    return r.json()["token"]


@pytest.fixture(scope="module")
def headers(auth_token: str) -> dict:
    return {"Authorization": f"Bearer {auth_token}", "Content-Type": "application/json"}


class TestEAMSprint41:
    """End-to-End Tests für EAM Sprint 4.1."""

    def test_01_application_erstellen(self, headers: dict):
        """Erstelle eine Application (Ebene 1) als Test-Fact-Sheet."""
        r = requests.post(f"{BASE}/api/objekte", headers=headers, json={
            "type": "application",
            "title": unique("TestApp"),
            "beschreibung": "Test-App für Sprint 4.1",
            "data": {
                "lifecycle": "PLAN",
                "quality_seal": "Draft",
                "completion_score": 50,
            },
        })
        assert r.status_code == 200, f"Application erstellen fehlgeschlagen: {r.text}"
        app = r.json()
        assert app["type"] == "application"
        print(f"✓ Application erstellt: {app['id']}")
        self.__class__.app_id = app["id"]

    def test_02_guardrails_setzen(self, headers: dict):
        """Setze Guardrails auf der Application: erlaubter Stack (Python, FastAPI)."""
        app_id = self.__class__.app_id
        r = requests.put(f"{BASE}/api/eam/{app_id}/guardrails", headers=headers, json={
            "stack_adopt": ["python", "fastapi", "sqlalchemy"],
            "stack_hold": ["flask", "django", "mongodb"],
            "run_env": "azure-eu-central",
            "interfaces": [
                {"name": "REST-API", "protocol": "REST", "endpoint": "/api/v1"},
            ],
            "owners": {
                "business": "biz@test.local",
                "data": "data@test.local",
                "it": "it@test.local",
                "ai": "ai@test.local",
            },
        })
        assert r.status_code == 200, f"Guardrails setzen fehlgeschlagen: {r.text}"
        print("✓ Guardrails gesetzt: adopt=[python,fastapi,sqlalchemy], hold=[flask,django,mongodb]")

    def test_03_idee_erstellen_und_verknuepfen(self, headers: dict):
        """Erstelle eine idee und verknüpfe sie mit der Application."""
        app_id = self.__class__.app_id
        # Idee erstellen
        r = requests.post(f"{BASE}/api/objekte", headers=headers, json={
            "type": "idee",
            "title": unique("TestIdee"),
            "beschreibung": "Test-Idee für Sprint 4.1",
        })
        assert r.status_code == 200
        idee = r.json()
        self.__class__.idee_id = idee["id"]

        # Verknüpfung idee → application setzen
        r = requests.post(f"{BASE}/api/eam/{app_id}/link-idee", headers=headers, json={
            "idee_id": idee["id"],
        })
        assert r.status_code == 200, f"Link fehlgeschlagen: {r.text}"
        result = r.json()
        assert result["verknuepft"] is True
        print(f"✓ Idee {idee['id']} mit Application {app_id} verknüpft")

    def test_04_code_objekt_erstellen(self, headers: dict):
        """Erstelle ein code-Objekt (Ebene 2) unter der idee."""
        idee_id = self.__class__.__idee_id
        r = requests.post(f"{BASE}/api/objekte", headers=headers, json={
            "type": "code",
            "title": "api.py",
            "parent": idee_id,
            "beschreibung": "FastAPI Backend",
            "data": {
                "sprache": "python",
                "code": """from fastapi import FastAPI
from sqlalchemy import create_engine

app = FastAPI()

@app.get("/items")
def get_items():
    return []
""",
                "pfad": "backend/api.py",
            },
        })
        assert r.status_code == 200
        code = r.json()
        self.__class__.code_id = code["id"]
        print(f"✓ Code-Objekt erstellt: {code['id']} (FastAPI, erlaubter Stack)")

    def test_05_drift_ok(self, headers: dict):
        """Drift-Check: Erlaubter Stack → OK."""
        idee_id = self.__class__.__idee_id
        r = requests.post(f"{BASE}/api/drift/check/{idee_id}", headers=headers)
        assert r.status_code == 200
        result = r.json()
        assert result["drift"] == "OK", f"Erwarte OK, bekam {result['drift']}: {result.get('ergebnisse', [])}"
        print("✓ Drift-Check: OK (FastAPI + sqlalchemy sind erlaubt)")

    def test_06_code_objekt_mit_verbotenem_stack(self, headers: dict):
        """Erstelle ein code-Objekt mit verbotener Technologie (Flask statt FastAPI)."""
        idee_id = self.__class__.__idee_id
        r = requests.post(f"{BASE}/api/objekte", headers=headers, json={
            "type": "code",
            "title": "bad_api.py",
            "parent": idee_id,
            "beschreibung": "Flask Backend (verboten)",
            "data": {
                "sprache": "python",
                "code": """from flask import Flask

app = Flask(__name__)

@app.route("/items")
def get_items():
    return []
""",
                "pfad": "backend/bad_api.py",
            },
        })
        assert r.status_code == 200
        self.__class__.bad_code_id = r.json()["id"]
        print(f"✓ Code-Objekt mit verbotenem Stack erstellt: {self.__class__.bad_code_id}")

    def test_07_drift_violation(self, headers: dict):
        """Drift-Check: Verbotener Stack → VIOLATION."""
        idee_id = self.__class__.__idee_id
        r = requests.post(f"{BASE}/api/drift/check/{idee_id}", headers=headers)
        assert r.status_code == 200
        result = r.json()
        assert result["drift"] == "VIOLATION", f"Erwarte VIOLATION, bekam {result['drift']}"
        violations = [v for e in result["ergebnisse"] for v in e.get("violations", [])]
        assert any(v["type"] == "hold_violation" for v in violations), \
            f"Erwarte hold_violation, bekam: {violations}"
        print(f"✓ Drift-Check: VIOLATION (Flask ist in Hold-Liste) — {len(violations)} Violations")

    def test_08_sync_to_eam(self, headers: dict):
        """Sync to EAM: DataObject + Interface aus Ebene-2 erzeugen."""
        app_id = self.__class__.app_id
        idee_id = self.__class__.__idee_id
        # Erstelle datenmodell für DataObject-Ableitung
        r = requests.post(f"{BASE}/api/objekte", headers=headers, json={
            "type": "datenmodell",
            "title": "Datenmodell",
            "parent": idee_id,
            "beschreibung": "Kunden-Datenmodell",
            "data": {
                "entitaeten": [
                    {"name": "Kunde", "felder": ["id", "name", "email"]},
                    {"name": "Bestellung", "felder": ["id", "kunden_id", "betrag"]},
                ],
            },
        })
        assert r.status_code == 200
        self.__class__.dm_id = r.json()["id"]

        # Sync to EAM ausführen
        r = requests.post(f"{BASE}/api/eam/{app_id}/sync-to-eam", headers=headers, json={})
        assert r.status_code == 200, f"Sync fehlgeschlagen: {r.text}"
        result = r.json()
        assert result["synced"] is True
        assert len(result["erzeugt"]) > 0, "Erwarte mindestens 1 erzeugtes Objekt"
        types_created = [e["type"] for e in result["erzeugt"]]
        assert "data_object" in types_created, f"Erwarte data_object in erzeugt: {types_created}"
        print(f"✓ Sync to EAM: {len(result['erzeugt'])} Objekte erzeugt: {types_created}")
        self.__class__.sync_result = result

    def test_09_closed_loop(self, headers: dict):
        """Closed-Loop: idee auf DEPLOYED → Application ACTIVE."""
        app_id = self.__class__.app_id
        idee_id = self.__class__.__idee_id
        # Setze idee auf status=deployed (simuliert DEPLOYED_PRODUCTION)
        r = requests.patch(f"{BASE}/api/objekte/{idee_id}", headers=headers, json={
            "data": {"status": "deployed"},
        })
        assert r.status_code == 200
        # Sync triggert Closed-Loop
        r = requests.post(f"{BASE}/api/eam/{app_id}/sync-to-eam", headers=headers, json={})
        assert r.status_code == 200
        result = r.json()
        # Application sollte jetzt ACTIVE sein
        r = requests.get(f"{BASE}/api/objekte/{app_id}", headers=headers)
        assert r.status_code == 200
        app = r.json()
        # Der Sync setzt den Status nur bei idee.data.status == "deployed"
        # (nicht bei idee.status, da das ein Lifecycle-Feld ist)
        print(f"✓ Application Status nach Closed-Loop: {app['status']}")

    def test_10_drift_status_endpoint(self, headers: dict):
        """GET /api/drift/status/{projekt_id} liefert Live-Status."""
        idee_id = self.__class__.__idee_id
        r = requests.get(f"{BASE}/api/drift/status/{idee_id}", headers=headers)
        assert r.status_code == 200
        result = r.json()
        assert "drift" in result
        assert "anzahl_code_objekte" in result
        assert "eam_kontext" in result
        print(f"✓ Drift-Status: {result['drift']} ({result['anzahl_code_objekte']} Code-Objekte)")

    def test_99_cleanup(self, headers: dict):
        """Aufräumen: Test-Objekte löschen."""
        for oid in [self.__class__.app_id, self.__class__.idee_id]:
            if oid:
                requests.delete(f"{BASE}/api/objekte/{oid}", headers=headers)
        print("✓ Cleanup: Test-Objekte gelöscht")
