#!/usr/bin/env python3
"""Public-Workspace auf PROD anlegen (t_e6bb502e, v009 Kapitel 04 §4.2).

Legt den konzeptkonformen „Public Vorlagen"-Workspace an — NICHT durch
Kopieren der Test-Daten, sondern durch Neuaufbau der konzeptgemäßen
Struktur (feste UUID, Tier public, Julian als Owner+Admin):

  1. Schema julyve_ws_a1b2c3d4 aus workspace_schema_template.sql
     (alle EAM-Tabellen, RLS FORCE, Trigger) — idempotent.
  2. Registry-Eintrag (workspaces): feste UUID a1b2c3d4-0000-0000-0000-
     000000000001, Name „Public Vorlagen", Tier 'public', Owner Julian.
  3. Julian als Admin-Mitglied (workspace_memberships, role='admin',
     status='active') — Schreibrechte exklusiv für Plattform-Admins (§4.2).
  4. RLS-Härtung (Migration 0027): Schreiben nur org_super_admin/
     chief_architect (Defense-in-Depth neben den App-Level-Gates).

Inhalte kommen anschließend via public_vorlagen_seed.py (KI_SEED_PROD=1).

Aufruf (im aistudio-prod-Container):
  PYTHONPATH=/app python3 /tmp/public_ws_prod_setup.py
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import asyncpg
import uuid

PUBLIC_WS_ID = "a1b2c3d4-0000-0000-0000-000000000001"
SCHEMA = "julyve_ws_a1b2c3d4"
JULIAN_PROD_USER = "7cdbb982-5187-4bd6-ae53-4adf842cd297"
TPL = Path("/app/backend/migrations/workspace_schema_template.sql")
RLS_MIGRATION = Path("/app/backend/migrations/0027_public_workspace_rls.sql")


async def main() -> int:
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    # DB-/Rollen-Default ist hier z.B. 'julyve_wiki' — dann findet CREATE
    # TABLE den ltree-Typ nicht. search_path explizit auf public setzen
    # (der App-Pool macht dasselbe via server_settings).
    await conn.execute("SET search_path TO public")
    try:
        # ---- 1) Schema aus Template (idempotent) ----
        exists = await conn.fetchval(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name=$1",
            SCHEMA)
        if not exists:
            sql = TPL.read_text(encoding="utf-8").replace("{SCHEMA}", SCHEMA)
            # Exakt wie database.create_workspace_schema(): doppelte {{}}
            # (JSON-Literale) in echte {} zurückübersetzen.
            sql = sql.replace("{{}}", "{}").replace("{{", "{").replace("}}", "}")
            await conn.execute(sql)
            print(f"Schema {SCHEMA} aus Template erstellt.")
        else:
            print(f"Schema {SCHEMA} existiert bereits — kein Neuaufbau.")

        # ---- 2) Registry-Eintrag (feste UUID, Tier public, Owner Julian) ----
        row = await conn.fetchrow(
            "SELECT id::text, name, tier FROM julyve_enterprise.workspaces "
            "WHERE id=$1", uuid.UUID(PUBLIC_WS_ID))
        if row is None:
            await conn.execute(
                """
                INSERT INTO julyve_enterprise.workspaces
                    (id, name, schema_name, owner_user_id, tier, tier_status,
                     credits_total, credits_remaining, settings)
                VALUES ($1::uuid, 'Public Vorlagen', $2, $3::uuid,
                        'public', 'active', 200, 200, '{}'::jsonb)
                """,
                uuid.UUID(PUBLIC_WS_ID), SCHEMA, uuid.UUID(JULIAN_PROD_USER))
            print("Registry-Eintrag angelegt (Tier public, Owner Julian).")
        else:
            print(f"Registry-Eintrag existiert: {row['name']} ({row['tier']}).")

        # ---- 3) Julian als Admin-Mitglied ----
        m = await conn.fetchrow(
            "SELECT id::text, role, status FROM julyve_enterprise.workspace_memberships "
            "WHERE workspace_id=$1::uuid AND user_id=$2",
            uuid.UUID(PUBLIC_WS_ID), JULIAN_PROD_USER)
        if m is None:
            await conn.execute(
                """
                INSERT INTO julyve_enterprise.workspace_memberships
                    (workspace_id, user_id, role, status, invited_at, accepted_at, joined_at)
                VALUES ($1::uuid, $2, 'admin', 'active', NOW(), NOW(), NOW())
                """,
                uuid.UUID(PUBLIC_WS_ID), JULIAN_PROD_USER)
            print("Julian als Admin-Mitglied eingetragen.")
        elif str(m["role"]) != "admin" or str(m["status"]) != "active":
            await conn.execute(
                "UPDATE julyve_enterprise.workspace_memberships "
                "SET role='admin', status='active', revoked_at=NULL "
                "WHERE workspace_id=$1::uuid AND user_id=$2",
                uuid.UUID(PUBLIC_WS_ID), JULIAN_PROD_USER)
            print(f"Membership korrigiert (war {m['role']}/{m['status']}).")
        else:
            print("Julian ist bereits Admin-Mitglied.")

        # ---- 4) RLS-Härtung (Migration 0027, idempotent) ----
        if RLS_MIGRATION.is_file():
            await conn.execute(RLS_MIGRATION.read_text(encoding="utf-8"))
            print("RLS-Härtung 0027 ausgeführt (Public: Schreiben nur Admins).")
        else:
            print("WARNUNG: 0027_public_workspace_rls.sql nicht im Image gefunden.")

        # ---- Zusammenfassung ----
        n_tabellen = await conn.fetchval(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema=$1",
            SCHEMA)
        rls = await conn.fetchval(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname=$1 AND c.relrowsecurity", SCHEMA)
        print(f"Fertig: {n_tabellen} Tabellen, RLS aktiv auf {rls} Relationen.")
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
