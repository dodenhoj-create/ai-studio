# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Argon-Fixe #2+#5 (Task t_3ddf6e5f) — HERMETISCHE Tests ohne PostgreSQL.

Testet:
- 0006_init_request_context.sql: Funktion existiert, ALLE set_config-Calls
  sind is_local=true (transaktionslokal — PgBouncer transaction mode)
- asyncpg-Pool: statement_cache_size=0 (Pflicht hinter PgBouncer)
- _set_rls_gucs (eam.py + eam_reports.py): atomarer
  init_request_context()-Call incl. search_path, ACL-Gruppen und
  is_agent-Marker; Fallback auf einzelne set_config-Calls, wenn die DB die
  Funktion noch nicht kennt (0006 nicht deployt)
- Invalid-workspace-Verhalten unverändert (400)
"""
import asyncio
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncpg  # noqa: E402
import pytest  # noqa: E402

from backend import database  # noqa: E402
from backend.routers import eam, eam_reports  # noqa: E402

_MIGRATION = (Path(__file__).resolve().parent.parent / "migrations"
              / "0006_init_request_context.sql")

WS = "11111111-1111-1111-1111-111111111111"
WS_ANDERES = "22222222-2222-2222-2222-222222222222"


# ------------------------------------------------------------- 0006 Migration

def test_migration_existiert_und_nutzt_nur_set_local():
    """ALLE set_config-Calls in init_request_context sind is_local=true."""
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION julyve_enterprise.init_request_context" in sql
    # Kommentarzeilen strippen + Zeilenumbrüche auflösen (set_config-Calls
    # sind teils über mehrere Zeilen gewrappt)
    code = " ".join(" ".join(l.split("--")[0] for l in sql.splitlines()).split())
    calls = re.findall(r"set_config\((.*?);", code)
    assert len(calls) == 6, f"erwartet 6 set_config-Calls, gefunden {len(calls)}"
    # 6 GUCs: search_path, workspace_id, user_id, role, acl_groups, is_agentic_session
    for name in ("'search_path'", "'app.current_workspace_id'",
                 "'app.current_user_id'", "'app.current_user_role'",
                 "'app.current_user_acl_groups'", "'app.is_agentic_session'"):
        assert name in code, f"GUC {name} fehlt in init_request_context"
    for c in calls:
        assert c.rstrip().endswith("true)"), \
            f"set_config ohne is_local=true: {c!r}"
    # Kein session-level SET search_path im Funktionscode
    assert not re.search(r"\bSET\s+search_path\b", code, re.IGNORECASE)


def test_migration_signatur_vollstaendig():
    """search_path + workspace_id + user_id + rolle + acl_groups + is_agent."""
    sql = _MIGRATION.read_text(encoding="utf-8")
    for expected in ("p_schema_name", "p_workspace_id", "p_user_id",
                     "p_eam_role", "p_acl_groups", "p_is_agent"):
        assert expected in sql, f"Parameter {expected} fehlt"
    # search_path zusammengesetzt aus p_schema_name + julyve_enterprise + public
    assert "p_schema_name || ',julyve_enterprise,public'" in sql
    # DEFAULT false — menschliche Requests ohne Marker bleiben menschlich
    assert "DEFAULT FALSE" in sql


# ------------------------------------------------------- Pool statement_cache

def test_create_pool_statement_cache_size_0(monkeypatch):
    """Argon-Fix #5: statement_cache_size=0 im Haupt-Pool (PgBouncer-Pflicht)."""
    captured = {}

    class _FakePool:
        pass

    async def _fake_create_pool(**kwargs):
        captured.update(kwargs)
        return _FakePool()

    monkeypatch.setattr(database.asyncpg, "create_pool", _fake_create_pool)
    monkeypatch.setattr(database, "DATABASE_URL",
                        "postgresql://postgres:test@localhost:5432/db")
    # init_pool setzt die Globals direkt — monkeypatch restauriert sie
    # nach dem Test (sonst leakt der Fake-Pool in andere Tests).
    monkeypatch.setattr(database, "_pool", None)
    monkeypatch.setattr(database, "_pool_err", None)
    asyncio.run(database.init_pool())
    assert captured.get("statement_cache_size") == 0, \
        "statement_cache_size=0 fehlt im asyncpg.create_pool (PgBouncer-Pflicht)"
    # Nebenher: Init-Callback bleibt erhalten (Session-Default search_path)
    assert captured.get("init") is database._connection_init


# --------------------------------------------------------- _set_rls_gucs (eam)

class _FakeTx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeConn:
    """Recordet (sql, args) je execute; optional Fehler auf erstem Call."""

    def __init__(self, fail_on_first=False):
        self.calls = []
        self._fail_on_first = fail_on_first

    def transaction(self):
        return _FakeTx()

    async def execute(self, sql, *args):
        if self._fail_on_first and "init_request_context" in sql:
            self._fail_on_first = False
            raise asyncpg.exceptions.UndefinedFunctionError(
                "function julyve_enterprise.init_request_context does not exist")
        self.calls.append((sql, args))
        return "OK"


def _user(**ext):
    u = {
        "id": "aaaaaaaa-0000-0000-0000-000000000001",
        "rolle": "editor",
        "subscription": {"acl_groups": ["bbbbbbbb-0000-0000-0000-000000000002"]},
    }
    u.update(ext)
    return u


def test_eam_set_rls_gucs_atomarer_call():
    """Ein init_request_context-Call mit allen Werten; keine Einzel-Calls."""
    conn = _FakeConn()
    asyncio.run(eam._set_rls_gucs(conn, WS, _user(is_agent=True)))
    # genau 1 Statement (atomar), keine set_config-Einzelqueries
    assert len(conn.calls) == 1
    sql, args = conn.calls[0]
    assert "julyve_enterprise.init_request_context(" in sql
    schema, ws, uid, rolle, acl, is_agent = args
    assert schema == "julyve_enterprise"      # kein Pool → Shared-Fallback
    assert ws == uuid.UUID(WS)
    assert uid == "aaaaaaaa-0000-0000-0000-000000000001"
    assert rolle == "editor"
    assert acl == "bbbbbbbb-0000-0000-0000-000000000002"
    assert is_agent is True


def test_eam_set_rls_gucs_agent_default_false():
    """Ohne is_agent-Marker: app.is_agentic_session = false."""
    conn = _FakeConn()
    asyncio.run(eam._set_rls_gucs(conn, WS, _user()))
    assert conn.calls[0][1][5] is False


def test_eam_set_rls_gucs_fallback_ohne_funktion():
    """DB ohne init_request_context (0006 fehlt): 6 einzelne set_config-Calls."""
    conn = _FakeConn(fail_on_first=True)
    asyncio.run(eam._set_rls_gucs(conn, WS, _user(is_agent=True)))
    assert len(conn.calls) == 6
    gucs = {}
    for sql, args in conn.calls:
        assert "init_request_context" not in sql
        # Form: SELECT set_config('<name>', $1, true)
        name = sql.split("set_config('")[1].split("'")[0]
        assert sql.rstrip().endswith("true)"), f"{name} nicht mehr SET LOCAL!"
        gucs[name] = args[0]
    assert gucs["search_path"] == "julyve_enterprise,public"
    assert gucs["app.current_workspace_id"] == WS
    assert gucs["app.current_user_id"] == "aaaaaaaa-0000-0000-0000-000000000001"
    assert gucs["app.current_user_role"] == "editor"
    assert gucs["app.current_user_acl_groups"] == \
        "bbbbbbbb-0000-0000-0000-000000000002"
    assert gucs["app.is_agentic_session"] == "true"


def test_eam_set_rls_gucs_ungueltige_workspace_id_400():
    with pytest.raises(Exception) as exc:
        asyncio.run(eam._set_rls_gucs(_FakeConn(), "nicht-eine-uuid", _user()))
    assert "400" in str(getattr(exc.value, "status_code", exc.value))


# --------------------------------------------------- _set_rls_gucs (eam_reports)

def test_reports_set_rls_gucs_atomarer_call():
    """eam_reports nutzt denselben atomaren Pfad identisch."""
    conn = _FakeConn()
    asyncio.run(eam_reports._set_rls_gucs(conn, WS, _user()))
    assert len(conn.calls) == 1
    sql, args = conn.calls[0]
    assert "julyve_enterprise.init_request_context(" in sql
    assert args[1] == uuid.UUID(WS)
    assert args[5] is False


def test_reports_set_rls_gucs_fallback_ohne_funktion():
    conn = _FakeConn(fail_on_first=True)
    asyncio.run(eam_reports._set_rls_gucs(conn, WS, _user()))
    assert len(conn.calls) == 6
    for sql, _args in conn.calls:
        assert "init_request_context" not in sql
        assert sql.rstrip().endswith("true)")  # alle is_local=true
