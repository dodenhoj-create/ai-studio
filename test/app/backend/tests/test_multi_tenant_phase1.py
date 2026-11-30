# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Multi-Tenant Phase 1 Unit-Tests (Task 1.1/1.2/1.6/1.7/1.8 Hermetic — ohne DB).

Testet ohne PostgreSQL:
- rolle_aus_membership (Task 1.7 Mapping)
- workspace_schema_gueltig (Injection-Schutz)
- create_workspace_schema-Validierung (uuid_short-Format, ohne DB)
- migrate_workspaces._short (uuid_short-Ableitung)
"""
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from backend import database
from backend.auth_middleware import rolle_aus_membership


# --------------------------------------------------------------- Task 1.7 Mapping

def test_rolle_aus_membership_mapping():
    assert rolle_aus_membership("admin", "editor") == "org_super_admin"
    assert rolle_aus_membership("member", "editor") == "domain_architect"
    assert rolle_aus_membership("viewer", "editor") == "viewer"


def test_rolle_aus_membership_fallback():
    # Keine Membership / unbekannte Rolle → users.rolle bleibt
    assert rolle_aus_membership(None, "editor") == "editor"
    assert rolle_aus_membership("", "editor") == "editor"
    assert rolle_aus_membership("unbekannt", "editor") == "editor"


# ----------------------------------------------------------- Task 1.2 Schema-Slug

def test_workspace_schema_gueltig():
    assert database.workspace_schema_gueltig("julyve_ws_a1b2c3d4")
    assert not database.workspace_schema_gueltig("julyve_ws_XXX")  # kein hex
    assert not database.workspace_schema_gueltig("julyve_ws_")     # leer
    assert not database.workspace_schema_gueltig("")                # leer
    assert not database.workspace_schema_gueltig("julyve_ws_a1b2c3d4; DROP TABLE x; --")
    assert not database.workspace_schema_gueltig("julyve_ws_" + "a" * 40)  # zu lang


def test_create_workspace_schema_validiert_uuid_short():
    async def _run():
        return await database.create_workspace_schema("nothex!!")

    with pytest.raises(ValueError):
        asyncio.run(_run())


def test_create_workspace_schema_validiert_laenge():
    """uuid_short mit falscher Länge wird ohne DB-Zugriff abgelehnt."""
    async def _run():
        return await database.create_workspace_schema("abc")  # 3 statt 8

    with pytest.raises(ValueError):
        asyncio.run(_run())


# ------------------------------------------------------------ Task 1.8 Migration

def test_migrate_workspaces_short():
    import migrate_workspaces as mw
    ws = "11111111-1111-1111-1111-111111111111"
    assert mw._short(ws) == "11111111"
    assert mw._short("00000000-0000-0000-0000-000000000001") == "00000000"


def test_migrate_workspaces_trigger_map_vollstaendig():
    import migrate_workspaces as mw
    # Alle Trigger aus 0001_julyve_enterprise_schema.sql im Disable-Plan?
    for trg in ("trg_node_bump_rev", "trg_node_audit",
                "trg_enforce_lifecycle_rules",
                "trg_validate_owners_before_seal_approval",
                "trg_sync_ownership_assignments"):
        tables = [t for t, ts in mw._TRIGGER_MAP.items() if trg in ts]
        assert tables, f"Trigger {trg} fehlt im Trigger-Disable-Plan"


# ------------------------------------------------------- Task 1.6 Fallback-Pfad

def test_workspace_schema_name_fallback_ohne_db():
    """Ohne Pool/DB → Shared-Schema-Fallback (Verhalten wie vor Phase 1)."""
    async def _run():
        return await database.workspace_schema_name(
            "11111111-1111-1111-1111-111111111111")
    # In Test-Env ohne DB: kein Pool → Fallback julyve_enterprise
    name = asyncio.run(_run())
    assert name == "julyve_enterprise"
