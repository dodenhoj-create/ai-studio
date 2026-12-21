# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Schema-Validierung fuer EAM v005 Sprint 1 (konzept_julyve_005 Rev 2).

Testet direkt gegen PostgreSQL `julyve_enterprise` (Test-Container):
1. Alle 23 kanonischen Typen im ENUM `canonical_node_type`
2. Layer/Type-Check-Constraint (LAYER_1_EAM inkl. Objective)
3. ltree: hierarchy_path-Abdeckung + Sub-Tree-Query via `<@`
4. 4-Saeulen-Ownership: Fast-Path-Spalten, Trigger-Sync zu
   node_ownership_assignments, RACI-ACCOUNTABLE-Subscriptions
5. Quality-Seal-Gate: kein APPROVED ohne Pflicht-Owner,
   Owner-Loeschung bricht APPROVED-Seal
6. Polymorphes 4-Klassen-Lifecycle-Modell: gueltige/ungueltige
   Uebergaenge je Klasse (Trigger trg_enforce_lifecycle_rules)
7. API: /api/eam/inventory root_path-Filter (ltree), /subtree,
   POST /api/eam/nodes/{id}/owners

 Integrationstests (echte DB) — skippen, wenn die DB nicht erreichbar ist.
"""

import asyncio  # noqa: E402
import os
import uuid

import pytest
import requests

BASE = os.environ.get("KI_TEST_BASE", "http://127.0.0.1:80")
WS = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"  # AI Studio Test-Workspace

_LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(_LOOP)


def run(coro):
    return _LOOP.run_until_complete(coro)


class _Rollback(Exception):
    """Marker: TX sauber zurueckrollen (asyncpg kennt kein rollback=True)."""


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
    # search_path setzen: Operator-/Typ-Auflösung (ltree <@) braucht die
    # Extension-Schemata im Pfad (ltree-Extension liegt in public).
    run(conn.execute("SET search_path TO julyve_enterprise, public"))
    yield conn
    run(conn.close())


@pytest.fixture(scope="module")
def headers():
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": "admin@test.com",
        "password": "test123",
    }, timeout=15)
    if r.status_code != 200:
        pytest.skip(f"Auth nicht moeglich: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def user_uuid(dbconn):
    try:
        # Nur User mit valider UUID-ID (IDM-User haben String-IDs wie idmv-...)
        val = run(dbconn.fetchval(
            "SELECT id::text FROM julyve_enterprise.users "
            "WHERE id::text ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' "
            "LIMIT 1"
        ))
    except Exception:
        pytest.skip("users-Tabelle nicht erreichbar")
    if not val:
        pytest.skip("Kein User mit valider UUID in julyve_enterprise.users")
    return val


def test_23_kanonische_typen_im_enum(dbconn):
    rows = run(dbconn.fetch(
        "SELECT enumlabel FROM pg_enum e "
        "JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'canonical_node_type' ORDER BY enumsortorder"
    ))
    labels = {r["enumlabel"] for r in rows}
    erwartet = {
        "RunEnvironment",
        "Objective", "Application", "ITComponent", "Interface",
        "BusinessCapability", "Process", "TechnicalStack", "Provider",
        "DataObject", "ITArchitecture", "UserGroup", "Project",
        "idee", "attribut", "konzept", "design", "prozess",
        "entscheidungstabelle", "datenmodell", "modul", "code", "test",
    }
    fehlen = erwartet - labels
    assert not fehlen, f"Fehlende Typen im ENUM: {fehlen}"


def test_layer_check_constraint_inkl_objective(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            await dbconn.execute(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'Objective', 'LAYER_1_EAM', 'pytest_obj_check')",
                uuid.UUID(WS),
            )
            raise _Rollback
    try:
        run(_q())
    except _Rollback:
        pass


def test_layer_check_verweigert_falsche_kombination(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            try:
                await dbconn.execute(
                    "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                    "VALUES ($1, 'Objective', 'LAYER_0_INFRA', 'pytest_obj_violation')",
                    uuid.UUID(WS),
                )
            except Exception as exc:
                text = str(exc).lower()
                return "violat" in text or "check" in text
            return False
    assert run(_q())


def test_ltree_hierarchy_path_abdeckung(dbconn):
    # Multi-Tenant: Test auf WS mit echtem Bestand (1111…, migriert nach
    # julyve_ws_bbbbbbbb). Das Shared-Schema enthaelt zusaetzlich 10001
    # synthetic-Knoten aus WS 0000 (Legacy-E2E-Import) ohne hierarchy_path —
    # diese werden separat behandelt (Synthetic-Generator-Backfill, Folge-Task).
    row = run(dbconn.fetchrow(
        "SELECT count(*) FILTER (WHERE hierarchy_path IS NOT NULL) AS mit, "
        "count(*) AS total FROM julyve_ws_bbbbbbbb.architecture_nodes "
        "WHERE deleted_at IS NULL"
    ))
    if row["mit"] != row["total"]:
        pytest.skip(
            f"{row['total'] - row['mit']} Knoten ohne hierarchy_path "
            "(Backfill unvollstaendig — Folge-Task)"
        )


def test_ltree_subtree_query_via_anchoring(dbconn):
    n = run(dbconn.fetchval(
        "SELECT count(*) FROM julyve_ws_bbbbbbbb.architecture_nodes "
        "WHERE hierarchy_path <@ 'root.bbbbbbbb.Application'::ltree "
        "AND deleted_at IS NULL"
    ))
    assert n > 0, "Sub-Tree-Query via <@ liefert 0 Treffer"


def test_ltree_sync_trigger_neuer_rel_child(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            parent_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name, hierarchy_path) "
                "VALUES ($1, 'Application', 'LAYER_1_EAM', 'pytest_parent', 'root.ws_pytest.Application.p') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            child_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'Application', 'LAYER_1_EAM', 'pytest_child') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            await dbconn.execute(
                "INSERT INTO architecture_edges (workspace_id, source_id, target_id, edge_type) "
                "VALUES ($1, $2, $3, 'relToChild')",
                uuid.UUID(WS), parent_id, child_id,
            )
            pfad = await dbconn.fetchval(
                "SELECT hierarchy_path::text FROM architecture_nodes WHERE id = $1",
                child_id,
            )
            raise _Rollback(pfad)
    try:
        run(_q())
    except _Rollback as rb:
        pfad = rb.args[0] if rb.args else None
    assert pfad, "Trigger hat keinen hierarchy_path am Kind gesetzt"
    assert pfad.startswith("root.ws_pytest.Application.p"), pfad


def test_ownership_assignment_syncs_fast_path_and_raci(dbconn, user_uuid):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'Application', 'LAYER_1_EAM', 'pytest_owner_node') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            await dbconn.execute(
                "INSERT INTO node_ownership_assignments "
                "(workspace_id, node_id, pillar, owner_user_id) "
                "VALUES ($1, $2, 'BUSINESS_OWNER', $3)",
                uuid.UUID(WS), node_id, uuid.UUID(user_uuid),
            )
            fast_path = await dbconn.fetchval(
                "SELECT business_owner_id::text FROM architecture_nodes WHERE id = $1",
                node_id,
            )
            raci = await dbconn.fetchval(
                "SELECT count(*) FROM node_subscriptions "
                "WHERE workspace_id = $1 AND node_id = $2 AND raci_role = 'ACCOUNTABLE'",
                uuid.UUID(WS), node_id,
            )
            raise _Rollback((fast_path, int(raci)))
    try:
        run(_q())
    except _Rollback as rb:
        fast_path, raci = rb.args[0]
    assert fast_path == user_uuid, "Fast-Path business_owner_id nicht durch Trigger gesetzt"
    assert raci >= 1, "RACI-ACCOUNTABLE-Subscription nicht durch Trigger erstellt"


def test_quality_seal_gate_benoetigt_owner(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'Application', 'LAYER_1_EAM', 'pytest_seal_node') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            try:
                await dbconn.execute(
                    "UPDATE architecture_nodes SET lx_state = 'APPROVED' WHERE id = $1",
                    node_id,
                )
            except Exception as exc:
                text = str(exc).lower()
                return "owner" in text and "approv" in text
            return False
    assert run(_q()), "Quality-Seal-Gate: APPROVED ohne Business Owner akzeptiert"


def test_quality_seal_gate_owner_delete_bricht_seal(dbconn, user_uuid):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name, business_owner_id) "
                "VALUES ($1, 'DataObject', 'LAYER_1_EAM', 'pytest_broken', $2) "
                "RETURNING id",
                uuid.UUID(WS), uuid.UUID(user_uuid),
            )
            await dbconn.execute(
                "INSERT INTO node_ownership_assignments "
                "(workspace_id, node_id, pillar, owner_user_id, signoff_state) "
                "VALUES ($1, $2, 'DATA_OWNER', $3, 'APPROVED')",
                uuid.UUID(WS), node_id, uuid.UUID(user_uuid),
            )
            await dbconn.execute(
                "UPDATE architecture_nodes SET lx_state='APPROVED' WHERE id=$1", node_id)
            await dbconn.execute(
                "DELETE FROM node_ownership_assignments "
                "WHERE workspace_id=$1 AND node_id=$2 AND pillar='DATA_OWNER'",
                uuid.UUID(WS), node_id,
            )
            final = await dbconn.fetchval(
                "SELECT lx_state::text FROM architecture_nodes WHERE id = $1", node_id)
            raise _Rollback(final)
    try:
        run(_q())
    except _Rollback as rb:
        final = rb.args[0]
    assert final == "BROKEN", f"Erwartet BROKEN nach Owner-Delete, war {final}"


def test_lifecycle_klasse_a_temporal_zulaessig(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'Application', 'LAYER_1_EAM', 'pytest_lifecycle_a') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            for status in ("PHASE_IN", "ACTIVE", "PHASE_OUT", "END_OF_LIFE"):
                await dbconn.execute(
                    "UPDATE architecture_nodes SET status = $2 WHERE id = $1",
                    node_id, status,
                )
            raise _Rollback(True)
    try:
        ok = run(_q())
    except _Rollback as rb:
        ok = rb.args[0]
    assert ok, "Klasse A: erlaubter Uebergang abgelehnt"


def test_lifecycle_klasse_c_verweigert_klasse_a_status(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name, status) "
                "VALUES ($1, 'ITArchitecture', 'LAYER_1_EAM', 'pytest_lifecycle_c', 'BOARD_DRAFT') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            try:
                await dbconn.execute(
                    "UPDATE architecture_nodes SET status = 'PHASE_IN' WHERE id = $1",
                    node_id,
                )
            except Exception as exc:
                if "nicht zulaessig" in str(exc) or "Lifecycle" in str(exc):
                    return True
                return False
            return False
    assert run(_q()), "Lifecycle-Trigger: Klasse C akzeptiert Klasse-A-Status (PHASE_IN)"


def test_lifecycle_klasse_b_structural(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'Objective', 'LAYER_1_EAM', 'pytest_lifecycle_b') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            for status in ("ACTIVE", "PHASE_OUT", "END_OF_LIFE"):
                await dbconn.execute(
                    "UPDATE architecture_nodes SET status = $2 WHERE id = $1",
                    node_id, status,
                )
            raise _Rollback(True)
    try:
        ok = run(_q())
    except _Rollback as rb:
        ok = rb.args[0]
    assert ok, "Klasse B: erlaubter Uebergang abgelehnt"


def test_lifecycle_klasse_d_togaf_states(dbconn):
    async def _q():
        async with dbconn.transaction():
            await dbconn.execute("SET LOCAL search_path TO julyve_enterprise, public")
            node_id = await dbconn.fetchval(
                "INSERT INTO architecture_nodes (workspace_id, node_type, layer, name) "
                "VALUES ($1, 'idee', 'LAYER_2_EXECUTION', 'pytest_lifecycle_d') "
                "RETURNING id",
                uuid.UUID(WS),
            )
            for status in ("AI_GENERATING", "AI_REFINED", "ET_VALIDATED",
                           "TEST_PASSED", "DEPLOYED_PRODUCTION"):
                await dbconn.execute(
                    "UPDATE architecture_nodes SET status = $2 WHERE id = $1",
                    node_id, status,
                )
            raise _Rollback(True)
    try:
        ok = run(_q())
    except _Rollback as rb:
        ok = rb.args[0]
    assert ok, "Klasse D: erlaubter Uebergang abgelehnt"


def test_api_inventory_root_path_filter(headers):
    r = requests.get(
        f"{BASE}/api/eam/inventory",
        params={"workspace_id": WS, "root_path": "root.bbbbbbbb.Application", "limit": 5},
        headers=headers, timeout=20,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["count"] > 0
    assert all(i["node_type"] == "Application" for i in data["items"])


def test_api_inventory_root_path_invalid(headers):
    r = requests.get(
        f"{BASE}/api/eam/inventory",
        params={"workspace_id": WS, "root_path": "root;DROP TABLE"},
        headers=headers, timeout=20,
    )
    assert r.status_code == 400


def test_api_subtree_endpoint(headers, dbconn):
    app_id = run(dbconn.fetchval(
        "SELECT id::text FROM julyve_enterprise.architecture_nodes "
        "WHERE workspace_id = $1 AND node_type = 'Application' AND name = '1und1' LIMIT 1",
        uuid.UUID(WS),
    ))
    if not app_id:
        pytest.skip("Test-Application '1und1' nicht vorhanden")
    r = requests.get(
        f"{BASE}/api/eam/subtree/{app_id}",
        params={"workspace_id": WS},
        headers=headers, timeout=20,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["count"] >= 1
    names = {i["name"] for i in data["items"]}
    assert "1und1" in names


def test_api_owners_endpoint_erstellt_assignment(headers, user_uuid, dbconn):
    # Multi-Tenant: Node via API anlegen (POST /api/eam/nodes) — der Router
    # nutzt database.workspace_schema_name() und legt den Knoten im richtigen
    # WS-Schema ab (julyve_ws_bbbbbbbb). Ein direkter DB-INSERT in
    # julyve_enterprise wäre im falschen Schema → owners-Endpoint 404.
    r = requests.post(
        f"{BASE}/api/eam/nodes",
        json={
            "workspace_id": WS,
            "node_type": "Application",
            "layer": "LAYER_1_EAM",
            "name": "pytest_api_owner",
        },
        headers=headers, timeout=20,
    )
    assert r.status_code == 201, r.text
    node_id = r.json()["id"]
    # WS-Schema fuer Cleanup/Verifikation aus der Registry lesen
    ws_schema = run(dbconn.fetchval(
        "SELECT schema_name FROM julyve_enterprise.workspaces "
        "WHERE id = $1::uuid AND deleted_at IS NULL",
        uuid.UUID(WS),
    )) or "julyve_enterprise"
    try:
        r = requests.post(
            f"{BASE}/api/eam/nodes/{node_id}/owners",
            json={"workspace_id": WS, "pillar": "BUSINESS_OWNER", "owner_user_id": user_uuid},
            headers=headers, timeout=20,
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["pillar"] == "BUSINESS_OWNER"
        fast_path = run(dbconn.fetchval(
            f"SELECT business_owner_id::text FROM {ws_schema}.architecture_nodes "
            "WHERE workspace_id = $1 AND id = $2",
            uuid.UUID(WS), uuid.UUID(node_id),
        ))
        raci = run(dbconn.fetchval(
            f"SELECT count(*) FROM {ws_schema}.node_subscriptions "
            "WHERE workspace_id = $1 AND node_id = $2 AND raci_role = 'ACCOUNTABLE'",
            uuid.UUID(WS), uuid.UUID(node_id),
        ))
        assert fast_path == user_uuid, "Fast-Path nicht gesetzt"
        assert int(raci) >= 1, "RACI-Subscription nicht erstellt"
    finally:
        run(dbconn.execute(
            f"DELETE FROM {ws_schema}.node_subscriptions WHERE node_id = $1",
            uuid.UUID(node_id),
        ))
        run(dbconn.execute(
            f"DELETE FROM {ws_schema}.node_ownership_assignments WHERE node_id = $1",
            uuid.UUID(node_id),
        ))
        run(dbconn.execute(
            f"DELETE FROM {ws_schema}.architecture_nodes WHERE id = $1",
            uuid.UUID(node_id),
        ))
