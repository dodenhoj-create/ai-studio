# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Workspace-Isolation des Landscape-Ideen-Baums (t_262ebf4d, Konzept Kap. 17).

GET /api/landscape darf im 💡 Entwicklungsideen-Zweig NUR Objekte der
angefragten workspace_id zeigen:

  * Bindung eines Objekts = workspace_id seiner BAUM-WURZEL (parent-Kette;
    Kinder mit NULL/veralteter eigener Spalte folgen der Wurzel).
  * Objekte fremder Workspaces und echter Altbestand (Wurzel ohne
    workspace_id, NULL) bleiben unsichtbar — der Legacy-Fallback der
    Primär-Lesepfade ("ohne workspace_id = immer sichtbar") gilt für den
    abgeleiteten Landscape-Pfad NICHT.
  * §19.3: Zusätzlich User-Zugriff auf die Projekt-Wurzel (viewer genügt;
    Wurzel ohne projekt.json = Altbestand, offen) — analog /api/objekte.
  * Write-Path: POST /api/objekte?workspace_id=... pflegt die Spalte im
    Index mit (objekt.json ist Single Source of Truth).
  * Ein Workspace ohne sichtbare Ideen bekommt GAR keinen 💡-Zweig.

Live-Integrationstest gegen den laufenden Test-Container: drei frisch
registrierte User (A/B/C) mit je eigenem Workspace (Registrierung legt
"Mein Workspace" an), echte API-Calls gegen BASE, echte DB-Zeilen in
aistudio_test.objekte_index. Die Suite-Hygiene (conftest) räumt neue
Workspaces/Schematas nach dem Lauf ab; die angelegten Ideen löscht dieser
Test selbst (rekursiv, inkl. Index-Zeilen).

Ausführen (Container):
    docker exec -w /app/backend/tests -e KI_TEST_BASE=http://localhost:80 \
        aistudio-test python -m pytest test_landscape_workspace_scoping.py -q
"""

import os
import time

import pytest  # noqa: E402
import requests  # noqa: E402

BASE = os.environ.get("KI_TEST_BASE", "http://127.0.0.1:80")
STAMP = f"{time.strftime('%H%M%S')}{os.getpid() % 10000:04d}"

_LOOP = __import__("asyncio").new_event_loop()
__import__("asyncio").set_event_loop(_LOOP)


def run(coro):
    return _LOOP.run_until_complete(coro)


def _api(methode, pfad, token, json=None, params=None):
    return requests.request(
        methode, f"{BASE}{pfad}", json=json, params=params,
        headers={"Authorization": f"Bearer {token}"}, timeout=30)


def _register(email: str) -> dict:
    r = requests.post(f"{BASE}/api/auth/register", json={
        "name": f"t262 {email.split('@')[0]}",
        "email": email,
        "password": "T262Test!2026",
    }, timeout=30)
    assert r.status_code in (200, 201), f"Register {email}: {r.status_code} {r.text[:200]}"
    token = r.json()["token"]
    me = _api("GET", "/api/auth/me", token).json()["user"]
    eigene = [w for w in me["workspaces"]
              if w["workspace_name"] != "Public Vorlagen"]
    assert eigene, f"Kein eigener Workspace für {email}"
    return {"token": token, "user_id": me["id"],
            "ws_id": eigene[0]["workspace_id"]}


def _idee_anlegen(token, ws_id, titel, parent=None, mit_ws=True):
    params = {"workspace_id": ws_id} if (mit_ws and ws_id) else None
    r = _api("POST", "/api/objekte", token, json={
        "type": "idee" if not parent else "konzept",
        "title": titel,
        "beschreibung": "t262 Landscape-Isolation E2E",
        "parent": parent,
    }, params=params)
    assert r.status_code == 201, f"Anlegen {titel!r}: {r.status_code} {r.text[:300]}"
    return r.json()["id"]


def _idee_namen(landscape: dict) -> list[str]:
    """Alle Namen des 💡 Entwicklungsideen-Zweigs (rekursiv)."""
    ideen = [c for c in landscape["wurzel"]["children"]
             if c["node_type"] == "idee-root"]
    namen: list[str] = []

    def walk(knoten):
        namen.append(knoten["name"])
        for kind in knoten.get("children") or []:
            walk(kind)

    for z in ideen:
        walk(z)
    return namen


def _landscape(token, ws_id):
    return _api("GET", "/api/landscape", token,
                params={"workspace_id": ws_id})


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
def kontext(dbconn):
    """User A/B/C + Ideen: A bindet an ws_a, B an ws_b, ein Altbestand
    (ohne workspace_id) und ein Kind ohne eigene Spalte (folgt der Wurzel).

    C bekommt KEINE Idee → deterministischer Fall für den entfallenden
    💡-Zweig. Aufgeräumt wird rekursiv per DELETE (löscht Index + Files).
    """
    a = _register(f"t262-a-{STAMP}@test.invalid")
    b = _register(f"t262-b-{STAMP}@test.invalid")
    c = _register(f"t262-c-{STAMP}@test.invalid")

    idea_a_id = _idee_anlegen(a["token"], a["ws_id"], "t262 Idee WS-A")
    ids = {
        "idea_a": idea_a_id,
        # Kind OHNE eigene workspace_id-Bindung → muss über die Wurzel (ws_a)
        # sichtbar sein (Wurzel ist maßgeblich, nicht die Kinder-Spalte).
        # (Hinweis: PATCH kennt kein parent-Feld — Kind direkt mit parent
        # anlegen; der Verschiebe-Fall läuft über eigene Endpoints.)
        "kind_a": _idee_anlegen(a["token"], a["ws_id"], "t262 Kind von WS-A",
                                parent=idea_a_id, mit_ws=False),
        # echter Altbestand: ohne workspace_id angelegt → nirgends sichtbar
        "altbestand": _idee_anlegen(a["token"], a["ws_id"],
                                    "t262 Altbestand ohne Bindung", mit_ws=False),
        "idea_b": _idee_anlegen(b["token"], b["ws_id"], "t262 Idee WS-B"),
    }
    # kind_a hängt direkt unter idea_a (parent im POST) — die Kind-Zeile im
    # Index trägt KEINE eigene Bindung (mit_ws=False): die Wurzel-Auflösung
    # im Endpoint muss sie über idea_a → ws_a einsortieren.

    out = {"a": a, "b": b, "c": c, "ids": ids}
    yield out

    # Cleanup: rekursiv löschen (owner darf löschen) — Index-Zeilen fallen mit.
    for token, oid in ((a["token"], ids["idea_a"]),
                        (a["token"], ids["kind_a"]),
                        (a["token"], ids["altbestand"]),
                        (b["token"], ids["idea_b"])):
        try:
            _api("DELETE", f"/api/objekte/{oid}", token)
        except Exception:
            pass


def test_wsa_zeigt_nur_wsa_objekte(kontext):
    """Landscape ws_a als A: eigene Idee + Kind ja, WS-B/Altbestand nein."""
    a = kontext["a"]
    r = _landscape(a["token"], a["ws_id"])
    assert r.status_code == 200, r.text[:300]
    namen = _idee_namen(r.json())
    assert "t262 Idee WS-A" in namen
    # Kind (eigene ws-Spalte NULL) hängt an der Wurzel → über Wurzel sichtbar
    assert "t262 Kind von WS-A" in namen
    # Isolation: fremder Workspace + Altbestand bleiben draußen
    assert "t262 Idee WS-B" not in namen
    assert "t262 Altbestand ohne Bindung" not in namen
    assert r.json()["stats"]["ideas"] >= 2


def test_wsb_zeigt_nur_wsb_objekte(kontext):
    """Landscape ws_b als B: nur die WS-B-Idee, NICHT die aus ws_a."""
    b = kontext["b"]
    r = _landscape(b["token"], b["ws_id"])
    assert r.status_code == 200, r.text[:300]
    namen = _idee_namen(r.json())
    assert "t262 Idee WS-B" in namen
    assert "t262 Idee WS-A" not in namen
    assert "t262 Kind von WS-A" not in namen
    assert "t262 Altbestand ohne Bindung" not in namen


def test_altbestand_nirgends_sichtbar(kontext):
    """Objekt ohne workspace_id taucht in KEINem Landscape auf."""
    for who in ("a", "b"):
        u = kontext[who]
        r = _landscape(u["token"], u["ws_id"])
        assert r.status_code == 200
        assert "t262 Altbestand ohne Bindung" not in _idee_namen(r.json())


def test_fremder_workspace_abgewiesen(kontext):
    """A ist kein Mitglied von ws_b: kein Landschafts-Zugriff (RLS-Gate)."""
    a = kontext["a"]
    r = _landscape(a["token"], kontext["b"]["ws_id"])
    # 403/404 (abgewiesen) ODER 200 mit leerer Landschaft — aber niemals
    # Objekte aus ws_b (t262 Idee WS-B) für A sichtbar.
    if r.status_code == 200:
        assert "t262 Idee WS-B" not in _idee_namen(r.json())
    else:
        assert r.status_code in (403, 404), f"unexpected {r.status_code}"


def test_write_path_pflegt_workspace_spalte(kontext, dbconn):
    """Index-Zeilen tragen die Bindung aus objekt.json (Single Source of Truth)."""
    for schluessel, erwartung in (("idea_a", kontext["a"]["ws_id"]),
                                  ("idea_b", kontext["b"]["ws_id"])):
        ws = run(dbconn.fetchval(
            "SELECT workspace_id FROM aistudio_test.objekte_index "
            "WHERE id=$1", kontext["ids"][schluessel]))
        assert ws == erwartung, f"{schluessel}: Bindung {ws!r} != {erwartung!r}"
    alt = run(dbconn.fetchval(
        "SELECT workspace_id FROM aistudio_test.objekte_index "
        "WHERE id=$1", kontext["ids"]["altbestand"]))
    assert alt is None, f"Altbestand muss NULL bleiben, ist {alt!r}"


def test_leerer_idee_zweig_entfaellt(kontext):
    """Frischer Workspace ohne Ideen: GAR kein 💡-Zweig (keine leere Hülle)."""
    c = kontext["c"]
    r = _landscape(c["token"], c["ws_id"])
    assert r.status_code == 200, r.text[:300]
    daten = r.json()
    assert daten["stats"]["ideas"] == 0, daten["stats"]
    idee_knoten = [knoten for knoten in daten["wurzel"]["children"]
                   if knoten["node_type"] == "idee-root"]
    assert idee_knoten == [], "ideas==0 ⇒ 💡-Zweig muss komplett entfallen"