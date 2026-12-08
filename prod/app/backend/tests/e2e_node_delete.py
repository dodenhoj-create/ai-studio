# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Verifikation DELETE /api/eam/nodes/{node_id} (t_2a4387b4) - STANDALONE.

Akzeptanzkriterien:
1. Node anlegen -> DELETE -> 200 {"geloescht": true, "id": ...}
2. GET nach Delete -> 404
3. /api/eam/inventory liefert das Node nicht mehr
4. DB: deleted_at gesetzt, Audit-Revisionen (INSERT + UPDATE) geschrieben
5. Edges zu/vom Node soft-geloescht, Target-Node ueberlebt
6. RBAC: 403 fuer Nicht-Admin/Nicht-Owner (editor)
7. 409 bei aktiven Kindern (Subtree-Guard)
8. 404 unbekannte id, 400 ungueltige UUID
"""
import asyncio
import json
import os
import uuid

import requests

B = os.environ.get("KI_TEST_BASE", "http://localhost:8081")
WS = "00000000-0000-0000-0000-000000000001"


def h(token):
    return {"Authorization": f"Bearer {token}"}


def login(email, password):
    r = requests.post(f"{B}/api/auth/login",
                      json={"email": email, "password": password}, timeout=30)
    assert r.status_code == 200, f"login {email}: {r.status_code} {r.text[:200]}"
    return r.json()["token"]


def create_node(H, name, extra=None):
    body = {
        "workspace_id": WS, "node_type": "Application", "layer": "LAYER_1_EAM",
        "name": name,
    }
    if extra:
        body.update(extra)
    r = requests.post(f"{B}/api/eam/nodes", headers=H, json=body, timeout=30)
    assert r.status_code == 201, f"create: {r.status_code} {r.text[:300]}"
    return r.json()


async def _dbcheck(db_dsn, nid):
    import asyncpg
    conn = await asyncpg.connect(db_dsn)
    try:
        # Workspace-Schema aufloesen (Multi-Tenant Phase 1: je Workspace ein
        # eigenes Schema julyve_ws_<short>).
        schema = await conn.fetchval(
            "SELECT schema_name FROM julyve_enterprise.workspaces WHERE id = $1",
            uuid.UUID(WS))
        if not schema:
            schema = "julyve_enterprise"
        return await conn.fetchrow(
            f"SELECT deleted_at IS NOT NULL AS deleted, "
            f"(SELECT count(*) FROM {schema}.architecture_node_revisions rev "
            f" WHERE rev.workspace_id = n.workspace_id AND rev.node_id = n.id) AS revs "
            f"FROM {schema}.architecture_nodes n WHERE n.workspace_id = $1 AND n.id = $2",
            uuid.UUID(WS), uuid.UUID(nid))
    finally:
        await conn.close()


def main():
    tok_admin = login("admin@test.com", "test123")
    H = h(tok_admin)
    print(f"login admin@test.com ok")

    # --- 1+2: Create -> DELETE -> GET 404 ---
    name = f"Del E2E Root {uuid.uuid4().hex[:6]}"
    node = create_node(H, name)
    nid = node["id"]
    r = requests.delete(f"{B}/api/eam/nodes/{nid}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 200, f"DELETE: {r.status_code} {r.text[:300]}"
    antwort = r.json()
    assert antwort.get("geloescht") is True and antwort.get("id") == nid, antwort
    print(f"1 DELETE ok: {antwort} (name={name})")

    r = requests.get(f"{B}/api/eam/nodes/{nid}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 404, f"GET nach Delete: {r.status_code}"
    print("2 GET nach Delete ok: 404")

    # --- 3: Inventory listet das Node nicht mehr ---
    r = requests.get(f"{B}/api/eam/inventory?workspace_id={WS}&q={name}&limit=50",
                     headers=H, timeout=30)
    assert r.status_code == 200, r.text[:200]
    ids = [it["id"] for it in r.json()["items"]]
    assert nid not in ids, f"geloeschtes Node noch im Inventory"
    print(f"3 Inventory ok: geloeschtes Node nicht mehr drin ({len(ids)} Treffer)")

    # --- 4: DB-Check ---
    db_dsn = os.environ.get("KI_TEST_DSN")
    if not db_dsn:
        print("4 DB-Check uebersprungen (keine KI_TEST_DSN)")
    else:
        zeile = asyncio.get_event_loop().run_until_complete(_dbcheck(db_dsn, nid))
        assert zeile and zeile["deleted"], f"DB: deleted_at nicht gesetzt ({zeile!r})"
        assert zeile["revs"] >= 2, f"DB: Audit-Revisionen fehlen (revs={zeile['revs']})"
        print(f"4 DB ok: deleted_at gesetzt, {zeile['revs']} Audit-Revisionen")

    # --- 5: Edge wird mit geloescht, Target ueberlebt ---
    app = create_node(H, f"Del E2E EdgeNode {uuid.uuid4().hex[:6]}")
    ziel = create_node(H, f"Del E2E EdgeTarget {uuid.uuid4().hex[:6]}")
    r = requests.post(f"{B}/api/eam/edges", headers=H, json={
        "workspace_id": WS, "source_id": app["id"], "target_id": ziel["id"],
        "edge_type": "relApplicationToITComponent",
        "properties": {"beschreibung": "e2e"},
    }, timeout=30)
    assert r.status_code == 201, f"edge create: {r.status_code} {r.text[:300]}"
    eid = r.json()["id"]
    r = requests.delete(f"{B}/api/eam/nodes/{app['id']}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 200, r.text[:300]
    assert r.json().get("edges_geloescht", 0) >= 1, f"edges_geloescht: {r.json()}"
    r = requests.get(
        f"{B}/api/eam/nodes/{app['id']}/relationships?workspace_id={WS}",
        headers=H, timeout=30)
    assert r.status_code == 200, r.text[:200]
    rel = r.json()
    rest = [e for e in (rel.get("outgoing") or []) if e.get("id") == eid]
    assert not rest, f"Edge ueberlebt den Node-Delete: {rest}"
    r = requests.get(f"{B}/api/eam/nodes/{ziel['id']}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 200, f"Edge-Target wurde faelschlich geloescht"
    print(f"5 Edges ok: Edge {eid[:8]}... soft-geloescht, Target ueberlebt")

    # --- 6: RBAC 403 ---
    tok_editor = login("editor@test.com", "test123")
    HV = h(tok_editor)
    opfer = create_node(H, f"Del E2E RBAC {uuid.uuid4().hex[:6]}")
    r = requests.delete(f"{B}/api/eam/nodes/{opfer['id']}?workspace_id={WS}",
                        headers=HV, timeout=30)
    assert r.status_code == 403, f"RBAC editor: {r.status_code} {r.text[:200]} (erwartet 403)"
    r = requests.delete(f"{B}/api/eam/nodes/{opfer['id']}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 200, r.text[:200]
    print("6 RBAC ok: editor -> 403, admin -> 200")

    # --- 7: 409 Subtree-Guard ---
    parent = create_node(H, f"Del E2E Parent {uuid.uuid4().hex[:6]}")
    pfad = f"e2e_del_{uuid.uuid4().hex[:8]}"
    kind = create_node(H, f"Del E2E Child {uuid.uuid4().hex[:6]}", {
        "hierarchy_path": pfad,
    })
    r = requests.patch(f"{B}/api/eam/nodes/{parent['id']}?workspace_id={WS}",
                       headers=H, json={"rev": parent["rev"], "hierarchy_path": pfad},
                       timeout=30)
    if r.status_code != 200:
        # NodeUpdate hat evtl. kein hierarchy_path-Feld -> Kind per SQL anhaengen
        # ueber den DB-DSN-Pfad (nur Test-Setup).
        print(f"  PATCH hierarchy_path: {r.status_code} - weiche auf DB-Setup aus")
        db_dsn = os.environ.get("KI_TEST_DSN")
        assert db_dsn, "PATCH fehlgeschlagen und keine KI_TEST_DSN"
        import asyncpg
        async def _setup():
            conn = await asyncpg.connect(db_dsn)
            try:
                schema = await conn.fetchval(
                    "SELECT schema_name FROM julyve_enterprise.workspaces WHERE id = $1",
                    uuid.UUID(WS))
                # ltree-Typ lebt in public (Extension) — search_path setzen.
                await conn.execute("SET search_path = public, julyve_enterprise")
                basis = f"root.ws_000000000000.{pfad}"
                # Parent-Pfad + Kind daran haengen (Kind unter Parent-Label)
                await conn.execute(
                    f"UPDATE {schema}.architecture_nodes "
                    f"   SET hierarchy_path = $1::ltree "
                    f" WHERE workspace_id = $2 AND id = $3",
                    basis, uuid.UUID(WS), uuid.UUID(parent["id"]))
                await conn.execute(
                    f"UPDATE {schema}.architecture_nodes "
                    f"   SET hierarchy_path = $1::ltree "
                    f" WHERE workspace_id = $2 AND id = $3",
                    f"{basis}.child_{uuid.uuid4().hex[:4]}",
                    uuid.UUID(WS), uuid.UUID(kind["id"]))
            finally:
                await conn.close()
        asyncio.get_event_loop().run_until_complete(_setup())
        # DB-Update via asyncpc umgeht die API-Trigger nicht - bump-rev laeuft
        # trotzdem (BEFORE UPDATE Trigger). Nur der Test-Zweig.
    r = requests.delete(f"{B}/api/eam/nodes/{parent['id']}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 409, f"Subtree-Guard: {r.status_code} {r.text[:200]} (erwartet 409)"
    print("7 Subtree-Guard ok: Parent mit aktivem Kind -> 409")

    # --- 8: Fehlerfaelle ---
    r = requests.delete(f"{B}/api/eam/nodes/{uuid.uuid4()}?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 404, f"unbekannte id: {r.status_code}"
    r = requests.delete(f"{B}/api/eam/nodes/keine-uuid?workspace_id={WS}", headers=H, timeout=30)
    assert r.status_code == 400, f"ungueltige id: {r.status_code}"
    print("8 Fehlerfaelle ok: 404 unbekannt, 400 ungueltige UUID")

    print("")
    print("ALLE E2E-CHECKS PASSED (t_2a4387b4 BACKEND)")


if __name__ == "__main__":
    main()
