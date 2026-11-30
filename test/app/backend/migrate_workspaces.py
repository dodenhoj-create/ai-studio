# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Multi-Tenant Phase 1 — Migration bestehender Daten (Task 1.8, Konzept §10).

Migriert alle Workspaces mit Knoten aus dem Shared-Schema `julyve_enterprise`
in pro-Workspace Schemata `julyve_ws_{uuid_short}`:

1. Registry-Eintrag in julyve_enterprise.workspaces (id = Workspace-UUID,
   owner = Admin-User, tier aus owner-subscription wenn vorhanden)
2. Data-Schema julyve_ws_{short} erstellen (create_workspace_schema)
3. Daten kopieren (5 Tabellen, Trigger temporär deaktiviert — sonst würde der
   Audit-Trigger doppelte Revisions-Zeilen erzeugen und rev-Increments
   korrumpieren)
4. Bestehende Users → workspace_memberships (admin/dev → admin, Rest member)
5. Verifikation: Zeilenzahlen Quelle vs. Ziel

Aufruf (im Container): python -m migrate_workspaces [--drop-test]
  Default: alle Workspaces migrieren (00000000-Test-WS inklusive).
  --drop-test: Workspace 00000000-* stattdessen LÖSCHEN (Test-Data,
               Konzept §10.2 erlaubt beides).
"""
import asyncio
import json
import os
import sys
import uuid as uuid_mod
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import database  # noqa: E402

WS_DEV = "11111111-1111-1111-1111-111111111111"
WS_TEST_PREFIX = "00000000-"
ADMIN_EMAILS = ("julian.dodenhoff@gmx.de", "admin@test.com")

# Reihenfolge wichtig: Knoten zuerst (FK-Ziele), danach edges/subs/revs/ownership
DATA_TABLES = [
    "architecture_nodes",
    "architecture_edges",
    "node_subscriptions",
    "architecture_node_revisions",
    "node_ownership_assignments",
]

# Trigger-Namen der Shared-Schema-DDL (0001_...sql), die beim Kopieren
# ausgeschaltet werden muessen (Audit-Kaskade + rev-Bump + Ownership-Sync)
_TRIGGER_MAP = {
    "architecture_nodes": ["trg_node_bump_rev", "trg_node_audit",
                           "trg_enforce_lifecycle_rules",
                           "trg_validate_owners_before_seal_approval"],
    "node_ownership_assignments": ["trg_sync_ownership_assignments"],
}


def _short(ws_id: str) -> str:
    return ws_id.replace("-", "")[:8]


async def _tier_aus_owner_subscription(con, owner_user_id: str) -> tuple[str, int]:
    """Tier/Credits aus der owner-Subscription lesen (Konzept §4.3), fallback starter/200."""
    row = await con.fetchrow(
        'SELECT subscription FROM "ki_entwicklung_test".users WHERE id = $1',
        owner_user_id)
    if row and row["subscription"]:
        sub = row["subscription"]
        if isinstance(sub, str):
            try:
                sub = json.loads(sub)
            except (ValueError, TypeError):
                sub = None
        if isinstance(sub, dict):
            tier = (sub.get("tier") or "starter").lower()
            credits = int(sub.get("credits_total")
                          or sub.get("credits_remaining") or 200)
            return tier, credits
    return "starter", 200


async def _owner_id(con) -> str:
    """Admin-User für Registry-Owner + Memberships (erster Treffer)."""
    for email in ADMIN_EMAILS:
        row = await con.fetchrow(
            'SELECT id FROM "ki_entwicklung_test".users WHERE email = $1',
            email)
        if row:
            return str(row["id"])
    row = await con.fetchrow(
        'SELECT id FROM "ki_entwicklung_test".users ORDER BY created_at LIMIT 1')
    return str(row["id"]) if row else ""


async def migrate_workspace(con, ws_id: str, node_count: int,
                            owner_user_id: str, drop_test: bool) -> str:
    """Ein Workspace migrieren. Gibt Status-String zurück."""
    is_test = ws_id.startswith(WS_TEST_PREFIX)

    if drop_test and is_test:
        await con.execute(
            "DELETE FROM julyve_enterprise.architecture_nodes WHERE workspace_id = $1",
            uuid_mod.UUID(ws_id))
        return f"GELOESCHT (Test-WS, {node_count} Knoten)"

    tier, credits = await _tier_aus_owner_subscription(con, owner_user_id)

    # 1. Registry-Row (id = Workspace-UUID, schema_name erst nach Schema-Bau)
    await con.execute(
        """
        INSERT INTO julyve_enterprise.workspaces
            (id, name, schema_name, owner_user_id, tier, tier_status,
             credits_total, credits_remaining)
        VALUES ($1, $2, NULL, $3, $4, $5, $6, $6)
        ON CONFLICT (id) DO NOTHING
        """,
        uuid_mod.UUID(ws_id),
        "dev-works" if ws_id == WS_DEV else ("E2E-Test-Workspace" if is_test
                                             else "Workspace"),
        owner_user_id, tier, "active", credits)

    # 2. Data-Schema (kollisions-sicher: 8→12→16 hex, Konzept §1.1)
    short = await database._naechster_freier_ws_short(con, ws_id)
    schema_name = f"julyve_ws_{short}"
    await database.create_workspace_schema(short)

    # 3. Daten kopieren — Trigger der ZIEL-Tabellen deaktivieren
    for table in DATA_TABLES:
        for trg in _TRIGGER_MAP.get(table, []):
            await con.execute(
                f"ALTER TABLE {schema_name}.{table} DISABLE TRIGGER {trg}")

    kolonnen: dict[str, str] = {}
    for table in DATA_TABLES:
        cols = await con.fetch(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'julyve_enterprise' AND table_name = $1 "
            "ORDER BY ordinal_position", table)
        collist = ", ".join(f'"{r[0]}"' for r in cols)
        kolonnen[table] = collist

    try:
        # nodes zuerst (FK-Ziel), dann edges/revs, subs (FK nodes), ownership (FK nodes)
        for table in DATA_TABLES:
            collist = kolonnen[table]
            await con.execute(
                f"INSERT INTO {schema_name}.{table} ({collist}) "
                f"SELECT {collist} FROM julyve_enterprise.{table} "
                f"WHERE workspace_id = $1",
                uuid_mod.UUID(ws_id))
    finally:
        for table in DATA_TABLES:
            for trg in _TRIGGER_MAP.get(table, []):
                await con.execute(
                    f"ALTER TABLE {schema_name}.{table} ENABLE TRIGGER {trg}")

    # 4. Registry aktualisieren
    await con.execute(
        "UPDATE julyve_enterprise.workspaces SET schema_name = $2, "
        "updated_at = now() WHERE id = $1",
        uuid_mod.UUID(ws_id), schema_name)

    # 5. Verifikation Zeilenzahlen
    diff = []
    for table in DATA_TABLES:
        src = await con.fetchval(
            f"SELECT count(*) FROM julyve_enterprise.{table} WHERE workspace_id = $1",
            uuid_mod.UUID(ws_id))
        dst = await con.fetchval(f"SELECT count(*) FROM {schema_name}.{table}")
        if src != dst:
            diff.append(f"{table}:{src}->{dst}")
    status = "OK" if not diff else "DIFF " + ", ".join(diff)
    return f"{status} ({node_count} Knoten -> {schema_name}, tier={tier})"


async def main(drop_test: bool) -> None:
    pool = await database.get_pool()
    if pool is None:
        print("FEHLER: kein PostgreSQL-Pool (DATABASE_URL?).")
        sys.exit(1)
    await database.init_enterprise_meta()

    con = await database._meta_conn()
    try:
        owner = await _owner_id(con)
        if not owner:
            print("FEHLER: kein User in DB — Memberships nicht migrierbar.")
            sys.exit(1)

        # Alle Workspaces mit Knoten im Shared-Schema
        rows = await con.fetch(
            "SELECT workspace_id::text AS ws, count(*) AS n "
            "FROM julyve_enterprise.architecture_nodes GROUP BY 1 ORDER BY 2 DESC")
        print(f"Workspaces mit Daten: {len(rows)} (owner={owner[:8]}…)")
        for r in rows:
            status = await migrate_workspace(con, r["ws"], r["n"], owner, drop_test)
            print(f"  {r['ws'][:8]}… → {status}")
            database.schema_cache_leeren()

        # Memberships: Dev-WS → alle User (admin für ADMIN_EMAILS, sonst member);
        # Test-WS → nur Admin.
        users = await con.fetch(
            'SELECT id, email FROM "ki_entwicklung_test".users ORDER BY created_at')
        admin_ids = {str(u["id"]) for u in users
                     if u["email"] in ADMIN_EMAILS}
        target_ws = [WS_DEV]
        if not drop_test:
            target_ws = [WS_DEV] + \
                [r["ws"] for r in rows if r["ws"].startswith(WS_TEST_PREFIX)]
        for ws_id in target_ws:
            for u in users:
                role = "admin" if str(u["id"]) in admin_ids else (
                    "member" if ws_id == WS_DEV else "viewer")
                await con.execute(
                    """
                    INSERT INTO julyve_enterprise.workspace_memberships
                        (workspace_id, user_id, role, accepted_at)
                    VALUES ($1, $2, $3, now())
                    ON CONFLICT (workspace_id, user_id) DO NOTHING
                    """,
                    uuid_mod.UUID(ws_id), str(u["id"]), role)
        print(f"Memberships migriert für {len(target_ws)} Workspace(s), "
              f"{len(users)} User.")

        # Registry-Bilanz
        ws_rows = await con.fetch(
            "SELECT id::text, name, schema_name, tier, tier_status "
            "FROM julyve_enterprise.workspaces ORDER BY created_at")
        print("Registry:")
        for w in ws_rows:
            print(f"  {w['id'][:8]}… {w['name']!r} → {w['schema_name']} "
                  f"(tier={w['tier']}/{w['tier_status']})")
    finally:
        await con.close()
    await database.close_pool()


if __name__ == "__main__":
    asyncio.run(main("--drop-test" in sys.argv))
