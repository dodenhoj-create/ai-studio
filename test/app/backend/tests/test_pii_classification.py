# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""PII-Klassifikation auf datenmodell-Knoten (Task t_e90ffc76).

Konzept: konzept/v009/02_eam_datenmodell.md Abschnitt 1.4.2 — datenmodell-
Knotentraeger ein pii_classification-Feld
('none' | 'personal' | 'special_category', DEFAULT 'none', DB-Check
in Migration 0018 als Backstop).

Akzeptanztests gegen den laufenden Test-Container aistudio-test:
1. POST datenmodell mit pii_classification='personal' -> 201, Wert in API
   (CREATE-Response, GET/SELECT-Pfad, PATCH-Pfad) und direkt in der DB.
2. POST ohne pii_classification (und mit explizitem null) -> Default 'none'.
3. POST/PATCH mit ungueltigem Wert -> 400 (API-Validierung; DB-Check
   waere der Backstop).

Laeuft im Container:
    docker exec aistudio-test pytest tests/test_pii_classification.py -v
Ausserhalb des Containers skippen die Tests (DB/API nicht erreichbar).

Test-User: pytest-pii@test.local (rolle 'admin', Mitglied des Workspaces
'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb' / Schema julyve_ws_bbbbbbbb) —
provisioniert in aistudio_test.users mit bcrypt-Hash fuer 'Test2026!'
(Dokumentiertes Verfahren aus dem aistudio-eam-development Skill). Die
Fixtures skippen mit klarer Meldung, wenn der User fehlt.
"""
import asyncio
import os
import uuid

import pytest
import requests

BASE = os.environ.get("KI_TEST_BASE", "http://127.0.0.1:80")
WS = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"  # Workspace 'AI Studio Test'
WS_SCHEMA = "julyve_ws_bbbbbbbb"
EMAIL = os.environ.get("KI_TEST_USER", "pytest-pii@test.local")
PASSWORD = os.environ.get("KI_TEST_PASS", "Test2026!")

_LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(_LOOP)


def run(coro):
    return _LOOP.run_until_complete(coro)


@pytest.fixture(scope="module")
def dbconn():
    try:
        import asyncpg
    except ImportError:
        pytest.skip("asyncpg nicht installiert")

    dsn = os.environ.get("KI_PG_DSN") or os.environ.get("DATABASE_URL")
    if not dsn:
        pytest.skip("Kein KI_PG_DSN / DATABASE_URL gesetzt")
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://"):]

    try:
        conn = run(asyncpg.connect(dsn, timeout=5))
    except Exception as exc:
        pytest.skip(f"PostgreSQL nicht erreichbar: {exc}")
    yield conn
    run(conn.close())


@pytest.fixture(scope="module")
def headers():
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": EMAIL,
        "password": PASSWORD,
    }, timeout=15)
    if r.status_code != 200:
        pytest.skip(
            f"Auth nicht moeglich ({r.status_code}): Test-User {EMAIL} fehlt "
            f"in aistudio_test.users? Provisionieren mit bcrypt-Hash fuer "
            f"KI_TEST_PASS + admin-Mitgliedschaft im Workspace {WS}.")
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _lege_an(headers, pii_wert=None):
    """datenmodell-Knoten anlegen; pii_wert=None -> Feld NICHT senden."""
    name = f"pytest_pii_{uuid.uuid4().hex[:10]}"
    payload = {
        "workspace_id": WS,
        "node_type": "datenmodell",
        "layer": "LAYER_2_EXECUTION",
        "name": name,
        "description": "PII-Klassifikationstest (Task t_e90ffc76)",
    }
    if pii_wert is not None:
        payload["pii_classification"] = pii_wert
    r = requests.post(f"{BASE}/api/eam/nodes", headers=headers,
                      json=payload, timeout=30)
    return r, name


def _db_wert(dbconn, nid):
    """pii_classification direkt aus der DB lesen."""
    return run(dbconn.fetchval(
        f"SELECT pii_classification FROM {WS_SCHEMA}.architecture_nodes "
        "WHERE id = $1",
        uuid.UUID(nid),
    ))


def _raeume_auf(headers, nid):
    """Soft-Delete des Test-Knotens (best-effort, bricht Tests nicht)."""
    try:
        requests.delete(f"{BASE}/api/eam/nodes/{nid}?workspace_id={WS}",
                        headers=headers, timeout=15)
    except requests.RequestException:  # noqa: BLE001
        pass


def test_pii_personal_wird_gespeichert(dbconn, headers):
    """(a) Create mit pii='personal' -> Wert in API, SELECT und DB."""
    r, name = _lege_an(headers, "personal")
    assert r.status_code == 201, r.text
    node = r.json()
    nid = node["id"]
    try:
        assert node["pii_classification"] == "personal"

        # SELECT-Pfad: GET /nodes/{id} liefert das Feld zurueck
        r = requests.get(f"{BASE}/api/eam/nodes/{nid}?workspace_id={WS}",
                         headers=headers, timeout=30)
        assert r.status_code == 200, r.text
        assert r.json()["pii_classification"] == "personal"

        # DB direkt: Spalte aus Migration 0018 traegt den Wert
        assert _db_wert(dbconn, nid) == "personal"

        # PATCH-Pfad: personal -> special_category
        r = requests.patch(
            f"{BASE}/api/eam/nodes/{nid}?workspace_id={WS}",
            headers=headers,
            json={"rev": node["rev"],
                  "pii_classification": "special_category"},
            timeout=30)
        assert r.status_code == 200, r.text
        assert r.json()["pii_classification"] == "special_category"
        assert _db_wert(dbconn, nid) == "special_category"
    finally:
        _raeume_auf(headers, nid)


def test_pii_default_ist_none(dbconn, headers):
    """(b) Create OHNE pii (und mit explizitem null) -> Default 'none'."""
    r, name = _lege_an(headers)  # pii_classification nicht gesendet
    assert r.status_code == 201, r.text
    node = r.json()
    nid = node["id"]
    try:
        assert node["pii_classification"] == "none"
        assert _db_wert(dbconn, nid) == "none"
    finally:
        _raeume_auf(headers, nid)

    # Explizites null (Pydantic-Default ueberschrieben) -> ebenfalls 'none'
    r, name = _lege_an(headers, None)
    # 'None' im JSON-Body: explizit null senden
    payload_null = {
        "workspace_id": WS,
        "node_type": "datenmodell",
        "layer": "LAYER_2_EXECUTION",
        "name": f"pytest_pii_{uuid.uuid4().hex[:10]}",
        "pii_classification": None,
    }
    r = requests.post(f"{BASE}/api/eam/nodes", headers=headers,
                      json=payload_null, timeout=30)
    assert r.status_code == 201, r.text
    node = r.json()
    nid = node["id"]
    try:
        assert node["pii_classification"] == "none"
        assert _db_wert(dbconn, nid) == "none"
    finally:
        _raeume_auf(headers, nid)


def test_pii_ungueltiger_wert_wird_abgelehnt(dbconn, headers):
    """(c) Ungueltiger Wert -> 400 (POST und PATCH)."""
    # POST mit ungueltigem Wert: wird VOR dem INSERT abgelehnt (kein
    # Rest-Knoten, kein Cleanup noetig).
    r, name = _lege_an(headers, "streng-verschluesselt")
    assert r.status_code == 400, f"erwartet 400, kam {r.status_code}"
    assert "pii_classification" in r.text

    # PATCH-Pfad ebenfalls abgelehnt: Knoten (Default 'none') anlegen,
    # invaliden Wert patchen -> 400, Knoten bleibt unveraendert.
    r, name = _lege_an(headers)
    assert r.status_code == 201, r.text
    node = r.json()
    nid = node["id"]
    try:
        r = requests.patch(
            f"{BASE}/api/eam/nodes/{nid}?workspace_id={WS}",
            headers=headers,
            json={"rev": node["rev"], "pii_classification": "ganz-egal"},
            timeout=30)
        assert r.status_code == 400, f"erwartet 400, kam {r.status_code}"
        r = requests.get(f"{BASE}/api/eam/nodes/{nid}?workspace_id={WS}",
                         headers=headers, timeout=30)
        assert r.status_code == 200
        assert r.json()["pii_classification"] == "none"
    finally:
        _raeume_auf(headers, nid)
