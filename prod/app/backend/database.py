# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""PostgreSQL-Anbindung (Phase 2 — DSGVO-konforme Skalierung).

Liefert einen asyncpg Connection Pool (min 2, max 10) fuer die `postgresdb_prod`
Container-Datenbank. Gradual Migration: Ohne `DATABASE_URL` (oder `PG_ENABLED`)
laeuft das Backend weiterhin mit SQLite/JSON — alle Funktionen kehren dann mit
None/leer zurueck und rufen NICHTS auf.

Tabellen werden idempotent bei Startup angelegt (init_schema, CREATE TABLE IF
NOT EXISTS). Optionaler `PG_SCHEMA` (z.B. `ki_entwicklung_test`) wird als
search_path gesetzt, damit sich Test/Prod in derselben Datenbank `postgresdb_prod`
nicht in die Quere kommen.

Multi-Tenant Phase 1 (konzept_enterprise_workspaces_v3.md §4.1/§4.2):
- init_enterprise_meta(): Meta-Tabellen (workspaces, workspace_memberships,
  user_api_keys) + RLS FORCE auf allen julyve_enterprise-Tabellen.
- create_workspace_schema(uuid_short): pro-Workspace Data-Schema
  `julyve_ws_{uuid_short}` mit Tabellen, Triggern, RLS (FORCE).
- _meta_conn(): direkter Meta-Schema-Zugriff (search_path julyve_enterprise).
- workspace_schema_name(workspace_id): Schema-Name aus der Registry mit
  60s In-Prozess-Cache und Fallback auf julyve_enterprise (Shared-Schema)
  fuer nicht-migrierte/Unbekannte Workspaces.

Argon-Fixes (konzept_v006 99_argon_review.md #2/#5, PgBouncer transaction mode):
- statement_cache_size=0 im Pool (asyncpg Prepared-Statement-Cache kollidiert
  mit PgBouncer-Routing: gleiche Statements landen auf verschiedenen
  Server-Sessions → "prepared statement does not exist").
- init_request_context()-Funktion (0006_init_request_context.sql) setzt
  search_path + alle app.*-GUCs AUSSCHLIESSLICH transaktionslokal
  (set_config is_local=true) — nach TX-Ende setzt PG alles automatisch
  zurueck, die Server-Session bleibt neutral (kein Cross-Tenant-Leak).

Verwendung:
    from . import database
    pool = await database.get_pool()      # None wenn nicht konfiguriert
    await database.init_schema()          # Tables/Indizes idempotent anlegen
    await database.close_pool()           # Shutdown
"""
import asyncio
import json
import logging
import os
import time
import uuid as uuid_mod
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg

from .config import DATABASE_URL, PG_SCHEMA

logger = logging.getLogger(__name__)

POOL_MIN = int(os.environ.get("KI_PG_POOL_MIN", "2"))
POOL_MAX = int(os.environ.get("KI_PG_POOL_MAX", "10"))

_pool: asyncpg.Pool | None = None
_pool_err: Exception | None = None


def _search_path_anweisung(workspace_id: str | None = None) -> str:
    """SET search_path-Anweisung fuer den Connection-Setup-Callback.

    Mit workspace_id: Registry-Lookup ist SYNC unmöglich (async-DB) — der
    Aufrufer-Callback laeuft im Pool-Init. Ohne workspace_id gilt das
    PG_SCHEMA-Verhalten wie bisher. Fuer Request-Kontexte gibt es
    _search_path_anweisung_async() unten.
    """
    if PG_SCHEMA:
        # Identifier nicht quoten — Schema-Namen hier sind simple Slugs
        # (ki_entwicklung_test); siehe _gueltiges_schema().
        return f'SET search_path TO "{PG_SCHEMA}", public'
    return 'SET search_path TO public'


async def _search_path_anweisung_async(workspace_id: str) -> str:
    """SET search_path-Anweisung für einen Workspace (Registry-Lookup, Task 1.6).

    Nutzt workspace_schema_name() (60s-Cache): migrierte Workspaces →
    julyve_ws_{short}, Fallback → Shared-Schema julyve_enterprise.
    Dient als EIN zentraler Einstiegspunkt (Phase-1-Flag schema_drift):
    mcp_server/_db_conn, mcp_streamable._gate_behandlung und more_v2._db_conn
    rufen das statt hartkodiertem 'SET search_path TO julyve_enterprise'.
    """
    name = await workspace_schema_name(workspace_id)
    if not workspace_schema_gueltig(name):
        name = _SHARED_DATA_SCHEMA
    # Identifier sind validiert (isidentifier, hex-only nach Vorsilbe) —
    # bewusst nicht quotet, konsistent mit _search_path_anweisung().
    return f"SET search_path TO {name}, public"


def _gueltiges_schema(name: str) -> bool:
    """Schema-Slug gegen Injektion absichern (nur a-z, 0-9, _)."""
    return name.isidentifier() and name.isascii()


def _dsn() -> str:
    """DATABASE_URL normalisieren: asyncpg will postgresql:// (kein postgres://)."""
    url = DATABASE_URL
    if url.startswith("postgres://"):
        url = urlunsplit(("postgresql",) + urlsplit(url)[1:])
    return url


async def _connection_init(con: asyncpg.Connection) -> None:
    """Bei neuen Pool-Verbindungen: search_path doppelt absichern.

    server_settings (unten in init_pool) setzt den search_path bereits beim
    Connection-Aufbau — dieser Callback setzt ihn zusätzlich per SET, damit
    auch Manuell-verbundene Connections (asyncpg.connect ohne Settings)
    dasselbe Verhalten haben. Falls die Rolle einen DB-seitigen
    search_path-Default hat (z.B. wiki_user → julyve_wiki in der Shared-DB),
    gewinnt der LETZTE SET — und beide Wege setzen unseren Schema-Pfad.
    """
    await con.execute(_search_path_anweisung())


async def init_pool() -> asyncpg.Pool | None:
    """Pool aufbauen (idempotent). None wenn keine DATABASE_URL konfiguriert.

    Bei Verbindungsfehler wird None + _pool_err gesetzt (Gradual Migration) —
    der Aufrufer entscheidet, ob er auf SQLite faellt oder hart scheitert.
    """
    global _pool, _pool_err
    if _pool is not None:
        return _pool
    if not DATABASE_URL:
        _pool_err = None
        return None
    if PG_SCHEMA and not _gueltiges_schema(PG_SCHEMA):
        _pool_err = ValueError(f"Ungueltiges PG_SCHEMA: {PG_SCHEMA!r}")
        logger.error("init_pool abgebrochen: %s", _pool_err)
        return None
    try:
        _server_settings = None
        if PG_SCHEMA and _gueltiges_schema(PG_SCHEMA):
            # server_settings: der search_path wird mit der Startup-Message
            # der Connection gesetzt — VOR jedem Statement, unabhängig von
            # Callback-Timing. (DB-seitige Rollen-Defaults wie
            # 'wiki_user → julyve_wiki' werden dadurch zuverlässig übersteuert.)
            _server_settings = {"search_path": f'{PG_SCHEMA}, public'}
        _pool = await asyncpg.create_pool(
            dsn=_dsn(),
            min_size=POOL_MIN,
            max_size=POOL_MAX,
            # PgBouncer transaction-mode (Argon-Fix #5): asyncpg puffert
            # Prepared Statements client-seitig; PgBouncer verteilt aber
            # Transaktionen auf beliebige Server-Sessions → Fehler
            # "prepared statement ... does not exist". Cache abschalten
            # ist PFLICHT hinter PgBouncer und harmlos ohne (nur minimal
            # mehr Parse-Overhead pro Query).
            statement_cache_size=0,
            init=_connection_init,
            server_settings=_server_settings)
    except Exception as e:  # noqa: BLE001 — bewusst breit: Pool-Fail = Fallback
        _pool_err = e
        _pool = None
        logger.error("asyncpg-Pool konnte nicht erstellt werden (%s) — "
                     "Falls die Datenbank spaeter erreichbar ist, nochmal "
                     "initialisieren.", e)
    return _pool


async def get_pool() -> asyncpg.Pool | None:
    """Aktuellen Pool (oder None wenn nicht konfiguriert/verfuegbar)."""
    if _pool is not None:
        return _pool
    return await init_pool()


def pool_fehler() -> Exception | None:
    """Letzter Pool-Aufbaufehler (fuer Health/Diagnose-Endpoints)."""
    return _pool_err


async def init_schema() -> None:
    """Tabellen + Indizes idempotent anlegen (CREATE TABLE IF NOT EXISTS).

    Ohne DATABASE_URL: No-Op (leeres Dict). Mit PG_SCHEMA wird dieses vorher
    angelegt und die search_path-Verbindung benutzt es.
    """
    global _pool, _pool_err
    pool = await get_pool()
    if pool is None:
        if DATABASE_URL:
            logger.warning("init_schema: kein Pool (%s) — Schema nicht angelegt.",
                           _pool_err)
        return
    async with pool.acquire() as con:
        if PG_SCHEMA and _gueltiges_schema(PG_SCHEMA):
            await con.execute(
                f'CREATE SCHEMA IF NOT EXISTS "{PG_SCHEMA}"')
            await con.execute(_search_path_anweisung())
        _t_users = f'"{PG_SCHEMA}".users' if PG_SCHEMA else "users"
        await con.execute(f"""
            CREATE TABLE IF NOT EXISTS {_t_users} (
                id TEXT PRIMARY KEY,
                name TEXT,
                email TEXT UNIQUE NOT NULL,
                passwort_hash TEXT,
                rolle TEXT DEFAULT 'editor',
                verified BOOLEAN DEFAULT FALSE,
                verify_token TEXT,
                created_at TEXT,
                subscription JSONB
            )
        """)
        _t_kanban = f'"{PG_SCHEMA}".kanban_tasks' if PG_SCHEMA else "kanban_tasks"
        await con.execute(f"""
            CREATE TABLE IF NOT EXISTS {_t_kanban} (
                id TEXT PRIMARY KEY,
                projekt_id TEXT NOT NULL,
                objekt_id TEXT,
                titel TEXT NOT NULL,
                beschreibung TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                ergebnis TEXT,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            )
        """)
        await con.execute(
            f"CREATE INDEX IF NOT EXISTS idx_kanban_projekt "
            f"ON {_t_kanban}(projekt_id)")
        await con.execute(
            f"CREATE INDEX IF NOT EXISTS idx_kanban_objekt "
            f"ON {_t_kanban}(objekt_id)")
        _t_objekte = f'"{PG_SCHEMA}".objekte_index' if PG_SCHEMA else "objekte_index"
        await con.execute(f"""
            CREATE TABLE IF NOT EXISTS {_t_objekte} (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                parent TEXT,
                beschreibung TEXT,
                data_json TEXT,
                modified TEXT,
                workspace_id TEXT
            )
        """)
        await con.execute(
            f"CREATE INDEX IF NOT EXISTS idx_objekte_parent "
            f"ON {_t_objekte}(parent)")
        # Multi-Tenant-Isolation (t_262ebf4d, Konzept §17): workspace_id je
        # Index-Zeile. ADD COLUMN IF NOT EXISTS heilt Bestands-DBs idempotent
        # beim Startup (Migration 0026), CREATE TABLE deckt Neu-Installationen.
        # Der Legacy-Fallback der Lesepfade (workspace_id IS NULL = immer
        # sichtbar) gilt NICHT mehr für abgeleitete Endpoints (Landscape):
        # dort filtert die Wurzel-Bindung strikt (routers/eam.py).
        await con.execute(
            f"ALTER TABLE {_t_objekte} "
            f"ADD COLUMN IF NOT EXISTS workspace_id TEXT")
        await con.execute(
            f"CREATE INDEX IF NOT EXISTS idx_objekte_workspace "
            f"ON {_t_objekte}(workspace_id)")
        # Phase 6: Objekt-Snapshots (Undo vor überschreibender Aktion).
        # data_vorher = komplettes objekt.json als JSON-String.
        _t_snaps = f'"{PG_SCHEMA}".snapshots' if PG_SCHEMA else "snapshots"
        await con.execute(f"""
            CREATE TABLE IF NOT EXISTS {_t_snaps} (
                id TEXT PRIMARY KEY,
                objekt_id TEXT NOT NULL,
                data_vorher TEXT NOT NULL,
                benutzer TEXT,
                action TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT NOW()
            )
        """)
        await con.execute(
            f"CREATE INDEX IF NOT EXISTS idx_snapshots_objekt "
            f"ON {_t_snaps}(objekt_id, timestamp)")
    logger.info("PostgreSQL-Schema pruefen/erstellen abgeschlossen "
                "(schema=%s)", PG_SCHEMA or "public")


# =============================================================================
# PII-Verschluesselung (Migration 0020, Saeule 1 'Secure by Design')
# users.email/name Klartext -> email_encrypted (AES-256-GCM) + email_bidx
# (HMAC-SHA256-Blind-Index) + name_encrypted. KEK ausschliesslich aus dem
# Filesystem-KMS (kms.py), SQL kennt das Key-Material bewusst nicht.
# =============================================================================

from pathlib import Path as _PiiPath

_PII_MIGRATION_SQL = (_PiiPath(__file__).resolve().parent
                      / "migrations" / "0020_user_pii_encryption.sql")
_pii_migration_fertig: bool | None = None


async def init_pii_columns() -> None:
    """PII-Spalten anlegen, bestehende Zeilen verschluesseln, Klartext droppen.

    Migration 0020 (idempotent, best-effort beim Startup):
    1. SQL: email -> email_plain, name -> name_plain (RENAME) +
       email_encrypted / email_bidx / name_encrypted + idx_users_email_bidx.
    2. Python-Backfill: Zeilen mit email_encrypted IS NULL via
       user_pii.encrypt_user_fields() (AES-256-GCM, KMS-KEK) verschluesseln.
    3. Erst wenn alle Zeilen verschluesselt sind: Klartext-Spalten droppen
       (Saeule 1). Scheitert das Backfill, bleiben die Klartext-Spalten
       stand (fail-safe: Daten lesbar, Retry beim naechsten Start).
    """
    global _pii_migration_fertig
    pool = await get_pool()
    if pool is None:
        logger.warning("init_pii_columns: kein Pool — PII-Migration 0020 "
                       "nicht ausgefuehrt.")
        return
    from . import user_pii  # laufzeit import (KEK benoetigt filesystem)
    try:
        async with pool.acquire() as con:
            await con.execute(_PII_MIGRATION_SQL.read_text(encoding="utf-8"))
            hat_klartext = int(await con.fetchval(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'users' AND column_name IN "
                "('email_plain','name_plain')"))
            zeilen = []
            if hat_klartext:
                zeilen = await con.fetch(
                    f"SELECT id, email_plain, name_plain FROM "
                    f"{_USERS_TABLE_REF} WHERE email_encrypted IS NULL")
            for zeile in zeilen:
                email = (str(zeile["email_plain"] or "").strip()
                         or f"unbekannt_{str(zeile['id'])[:8]}@anonymized.local")
                name = str(zeile["name_plain"] or "").strip()
                felder = user_pii.encrypt_user_fields(email, name)
                await con.execute(
                    f"UPDATE {_USERS_TABLE_REF} SET email_encrypted = $2, "
                    "email_bidx = $3, name_encrypted = $4 WHERE id = $1",
                    str(zeile["id"]), felder["email_encrypted"],
                    felder["email_bidx"], felder["name_encrypted"])
            rest = int(await con.fetchval(
                f"SELECT count(*) FROM {_USERS_TABLE_REF} "
                "WHERE email_encrypted IS NULL"))
            if rest == 0:
                await con.execute(
                    f"ALTER TABLE {_USERS_TABLE_REF} "
                    "DROP COLUMN IF EXISTS email_plain")
                await con.execute(
                    f"ALTER TABLE {_USERS_TABLE_REF} "
                    "DROP COLUMN IF EXISTS name_plain")
                logger.info(
                    "PII-Migration 0020: %d Zeile(n) verschluesselt, "
                    "Klartext-Spalten gedroppt (email/name).", len(zeilen))
            else:
                logger.error("PII-Migration 0020: %d Zeilen ohne Envelope "
                             "uebrig — Klartext bleibt stand (fail-safe).",
                             rest)
            _pii_migration_fertig = True
    except Exception as e:  # noqa: BLE001 — best-effort (Startup)
        _pii_migration_fertig = False
        logger.error("init_pii_columns fehlgeschlagen: %s", e)


async def pii_migration_fertig() -> bool:
    """True wenn 0020 komplett ist (encrypted-Spalten da, Klartext gedroppt)."""
    global _pii_migration_fertig
    if _pii_migration_fertig:
        return True
    pool = await get_pool()
    if pool is None:
        return False
    try:
        async with pool.acquire() as con:
            encrypted = await con.fetchval(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'users' AND column_name IN "
                "('email_encrypted','email_bidx','name_encrypted')")
            plaintext = await con.fetchval(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'users' AND column_name IN "
                "('email_plain','name_plain')")
        return int(encrypted) >= 3 and int(plaintext) == 0
    except Exception:  # noqa: BLE001
        return False


# =============================================================================
# Multi-Tenant Phase 1 (konzept_enterprise_workspaces_v3.md §4.1 + §4.2)
# =============================================================================

_ENTERPRISE_META_SCHEMA = "julyve_enterprise"
_SHARED_DATA_SCHEMA = "julyve_enterprise"   # Fallback für nicht-migrierte WS
_SCHEMA_VORSILBE = "julyve_ws_"

# Migrations-SQL relativ zu diesem Modul (app/backend/migrations/)
_SQL_DIR = Path(__file__).resolve().parent / "migrations"
_META_SQL = _SQL_DIR / "0004_multi_tenant_phase1.sql"
_WS_TEMPLATE_SQL = _SQL_DIR / "workspace_schema_template.sql"
# Argon-Fix #2: init_request_context()-Funktion (SET LOCAL für ALLES)
_CONTEXT_SQL = _SQL_DIR / "0006_init_request_context.sql"
_USERS_TABLE_REF = f'"{PG_SCHEMA}".users' if PG_SCHEMA else "users"

_meta_schema_bereit: bool | None = None
# workspace_id -> (schema_name, geladen_am) — In-Prozess-Cache, 60s TTL
_schema_cache: dict[str, tuple[str, float]] = {}
_SCHEMA_CACHE_TTL = 60.0
_cache_uhr = time.monotonic


def workspace_schema_gueltig(name: str) -> bool:
    """Schema-Slug gegen Injektion absichern (nur a-z, 0-9, _; max 63 Zeichen).

    `julyve_ws_{hex}` ist der Produktiv-Name (8 hex = UUID-Präfix; bei
    Kollision 12/16 hex — Test-UUIDs teilen sich manchmal Präfixe).
    Generische Identifier sind für Test-Fixtures erlaubt.
    """
    if not name or len(name) > 63:
        return False
    if not name.isidentifier() or not name.isascii():
        return False
    if name.startswith(_SCHEMA_VORSILBE):
        short = name[len(_SCHEMA_VORSILBE):]
        return bool(short) and len(short) <= 32 \
            and all(c in "0123456789abcdef" for c in short)
    return True


async def _naechster_freier_ws_short(con: asyncpg.Connection, ws_id: str) -> str:
    """Erster freier Hex-Short für den Workspace (8, dann 12, dann 16 Zeichen).

    Kollisionsfall: mehrere Workspaces teilen sich die ersten 8 UUID-Zeichen
    (deterministisch geseedete Test-UUIDs wie 00000000-…000000/…000001).
    Der Name muss pro Workspace eindeutig sein —_registry + pg_namespace
    werden geprüft; ein Schema desselben Workspace gilt als idempotenter
    Re-Run und wird wiederverwendet.
    """
    hex_ws = ws_id.replace("-", "")
    for laenge in (8, 12, 16):
        short = hex_ws[:laenge]
        name = f"{_SCHEMA_VORSILBE}{short}"
        owner_row = await con.fetchrow(
            "SELECT id::text AS owner FROM julyve_enterprise.workspaces "
            "WHERE schema_name = $1 LIMIT 1", name)
        if owner_row is not None:
            if str(owner_row["owner"]) == str(ws_id):
                return short          # idempotenter Re-Run desselben WS
            continue                   #Schema von anderem WS belegt
        ns_exists = await con.fetchval(
            "SELECT 1 FROM pg_namespace WHERE nspname = $1", name)
        if not ns_exists:
            return short
        # Verwaistes Schema ohne Registry-Eintrag: Name leitet sich deterministisch
        # aus der ws-UUID ab → kann nur von diesem WS stammen → wiederverwenden
        return short
    raise RuntimeError(
        f"Kein freier Workspace-Schema-Short für {ws_id[:8]}…")


async def _meta_conn() -> asyncpg.Connection:
    """Kurzlebige Direkt-Connection aufs Meta-Schema (search_path fix).

    Bewusst KEINE Pool-Connection: der Pool-Init setzt search_path per
    server_settings auf PG_SCHEMA (ki_entwicklung_test) — das gilt für die
    gesamte Connection-Lebensdauer. Für Meta-DDL und Registry-Lookups ist
    eine kurzlebige Connection robust; das Volumen ist winzig.
    """
    pool = await get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfügbar (Multi-Tenant)")
    dsn = _dsn()
    # server_settings überschreibt DB-Rollen-Defaults zuverlässig (wie oben)
    return await asyncpg.connect(dsn, server_settings={
        "search_path": f"{_ENTERPRISE_META_SCHEMA}, public",
    })


async def init_enterprise_meta() -> None:
    """Meta-Tabellen + RLS FORCE idempotent anlegen (Task 1.1 + 1.5).

    Führt migrations/0004_multi_tenant_phase1.sql aus ({USERS_TABLE} wird
    mit dem qualifizierten users-Tabellennamen ersetzt). Kein-Op wenn kein
    Pool. Nach Erfolg wird _meta_schema_bereit=True gesetzt.
    """
    global _meta_schema_bereit
    pool = await get_pool()
    if pool is None:
        logger.warning("init_enterprise_meta: kein Pool — Meta-Tabellen "
                       "nicht angelegt.")
        return
    await pool.execute(f'CREATE SCHEMA IF NOT EXISTS "{_ENTERPRISE_META_SCHEMA}"')
    sql = _META_SQL.read_text(encoding="utf-8")
    sql = sql.replace("{USERS_TABLE}", _USERS_TABLE_REF)
    await pool.execute(sql)
    # Argon-Fix #2: atomare Request-Context-Funktion idempotent nachziehen
    # (CREATE OR REPLACE — existiert seit 0006; Fehler hier dürfen das
    # Meta-Schema nicht invalidieren, _set_rls_gucs faellt unten auf
    # einzelne set_config-Calls zurueck).
    if _CONTEXT_SQL.is_file():
        try:
            await pool.execute(_CONTEXT_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — best-effort, siehe oben
            logger.warning("init_request_context() konnte nicht angelegt "
                           "werden (%s) — _set_rls_gucs nutzt Fallback.", e)
    # Phase 3 (t_8e6c6551): Workspace-Verwaltung — billing_email +
    # workspace_invitations (Fall-A-Einladungen). Idempotent, best-effort:
    # ein Fehler hier invalidiert das Meta-Schema nicht (die Phase-3-Endpoints
    # melden 501 wie bei fehlendem Pool).
    _P3_SQL = _SQL_DIR / "0009_multi_tenant_phase3_workspace_admin.sql"
    if _P3_SQL.is_file():
        try:
            await pool.execute(_P3_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.warning("Phase-3-Migration (0009) teilweise fehlgeschlagen: "
                           "%s — Workspace-Verwaltung ggf. eingeschränkt.", e)
    # MT Phase 4 (t_e65fd7d6): Kündigungspipeline — canceled_at/purge_started_at,
    # tenant_encryption_keys (Crypto-Shredding-Registry), workspace_lifecycle_mails.
    # Idempotent, best-effort (gleiche Strategie wie 0009).
    _P4_SQL = _SQL_DIR / "0010_multi_tenant_phase4_lifecycle.sql"
    if _P4_SQL.is_file():
        try:
            await pool.execute(_P4_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.warning("Phase-4-Migration (0010) teilweise fehlgeschlagen: "
                           "%s — Kündigungspipeline ggf. eingeschränkt.", e)
    # Table View (t_9aeca3cf): gespeicherte Inventory-Views (Spalten, Filter,
    # Sortierung pro User + Workspace). Idempotent, best-effort (wie 0009/0010):
    # ein Fehler hier invalidiert das Meta-Schema nicht (die Views-Endpoints
    # melden 501 wie bei fehlendem Pool).
    _VIEWS_SQL = _SQL_DIR / "0011_eam_inventory_saved_views.sql"
    if _VIEWS_SQL.is_file():
        try:
            await pool.execute(_VIEWS_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.warning("Inventory-Views-Migration (0011) teilweise fehlge"
                           "schlagen: %s — gespeicherte Views ggf. eingeschränkt.", e)
    # Phase 3 Feature 5 (Rollen-Delegation): CHECK-Constraint auf
    # workspace_memberships.role erweitern (owner/admin/compliance_officer/
    # developer/viewer + Legacy 'member'). Idempotent, best-effort (wie 0009+).
    _DELEGATION_SQL = _SQL_DIR / "0021_workspace_delegation_roles.sql"
    if _DELEGATION_SQL.is_file():
        try:
            await pool.execute(_DELEGATION_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.warning("Rollen-Delegations-Migration (0021) teilweise "
                           "fehlgeschlagen: %s — Rollen-Delegation ggf. "
                           "eingeschränkt.", e)
    # Dashboard-Layout (t_78290a91): user_dashboard_prefs — Widget-Reihenfolge
    # + Span-Groessen pro User/Workspace/Dashboard (Drag & Drop persistieren).
    # Idempotent, best-effort (wie 0009/0010/0011): ein Fehler hier
    # invalidiert das Meta-Schema nicht (der Layout-Endpoint meldet 501 wie
    # bei fehlendem Pool).
    _DASH_PREFS_SQL = _SQL_DIR / "0014_user_dashboard_prefs.sql"
    if _DASH_PREFS_SQL.is_file():
        try:
            await pool.execute(_DASH_PREFS_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.warning("Dashboard-Prefs-Migration (0014) teilweise fehlge"
                           "schlagen: %s — Dashboard-Layout persistiert ggf. "
                           "nur im localStorage.", e)
    # EAM Activity Stream (t_d517b528): eam_audit_log (Meta-Tabelle, RLS FORCE)
    # + Business-Event-Audit-Trigger auf allen julyve_ws_*-Schemata + Shared.
    # Idempotent, best-effort (wie 0009-0014): der Stream-Endpoint arbeitet
    # auch ohne Tabelle (Revision-Fallback, gefiltert).
    _ACTIVITY_SQL = _SQL_DIR / "0015_eam_activity_stream.sql"
    if _ACTIVITY_SQL.is_file():
        try:
            activity_sql = _ACTIVITY_SQL.read_text(encoding="utf-8")
            # Trigger-FUNKTION pro bekanntem Schema anlegen (Platzhalter-Ersetzung
            # analog create_workspace_schema) — danach hängt der DO-Block die
            # Trigger an alle julyve_ws_%-Schemata. Die Meta-Tabelle + Policies
            # sind schema-unabhängig oben im File.
            await pool.execute(f'CREATE SCHEMA IF NOT EXISTS "{_ENTERPRISE_META_SCHEMA}"')
            async with pool.acquire() as conn:
                schema_rows = await conn.fetch(
                    "SELECT nspname FROM pg_namespace "
                    "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
                    "ORDER BY nspname")
            fn_start = activity_sql.index(
                "CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_eam_audit_business_events")
            fn_ende = activity_sql.index("$fn$;", fn_start) + len("$fn$;")
            fn_vorlage = activity_sql[fn_start:fn_ende]
            for schema in (r["nspname"] for r in schema_rows):
                try:
                    await pool.execute(
                        fn_vorlage.replace("{SCHEMA}", schema))
                except Exception as e:  # noqa: BLE001 — pro Schema isoliert
                    if "already exists" in str(e):
                        pass
                    else:
                        logger.warning("Audit-Trigger-Fn %s: %s", schema, e)
            # Rest des Files (Meta-Tabelle, Policies, DO-Block, Shared-Trigger)
            rest = (activity_sql[:fn_start]
                    + activity_sql[fn_ende:].lstrip("\r\n"))
            await pool.execute(rest)
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.warning("Activity-Stream-Migration (0015) teilweise fehlge"
                           "schlagen: %s — Audit-Log ggf. nicht bereit.", e)
    # Konzept v009 Kapitel 15 (Workspace-Invite): Migration 0024 — Invite-
    # Lifecycle-Spalten (status, invite_expires_at, invite_token_hash,
    # joined_at) + Rollen-CHECK um 'user'. Idempotent, best-effort.
    _INVITE_SQL = _SQL_DIR / "0024_workspace_invite_lifecycle.sql"
    if _INVITE_SQL.is_file():
        try:
            await pool.execute(_INVITE_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — wie 0009/0010/0011
            logger.warning("Invite-Migration 0024 teilweise fehlgeschlagen: "
                           "%s — Workspace-Invite-Lifecycle ggf. "
                           "eingeschränkt.", e)
    # Konzept v009 Kapitel 14a (AD-v009-07): File-Storage fuer RE-Upload.
    # Migration 0025 — file_storage-Tabelle pro Workspace-Schema.
    # Idempotent, best-effort (analog 0024).
    _FILE_STORAGE_SQL = _SQL_DIR / "0025_file_storage.sql"
    if _FILE_STORAGE_SQL.is_file():
        try:
            await pool.execute(_FILE_STORAGE_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — wie 0024
            logger.warning("File-Storage-Migration 0025 teilweise fehlgeschlagen: "
                           "%s — file_storage ggf. nicht bereit.", e)
    # t_e6bb502e (v009 §4.2): RLS-Härtung der Tier-'public'-Workspace-
    # Schemata — Schreiben nur Plattform-Admins (Defense-in-Depth neben
    # den App-Level-Gates in routers/eam.py). Idempotent, best-effort.
    _PUBLIC_RLS_SQL = _SQL_DIR / "0027_public_workspace_rls.sql"
    if _PUBLIC_RLS_SQL.is_file():
        try:
            await pool.execute(_PUBLIC_RLS_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — wie 0024/0025
            logger.warning("Public-RLS-Migration 0027 teilweise fehlgeschlagen: "
                           "%s — Public-Workspace-Policies ggf. nicht verschärft.", e)
    # t_7b194f1e (Konzept 14a §12): Migration 0028 — file_storage.objekt_id
    # UUID → TEXT pro Workspace-Schema (KI-Objekt-String-IDs im File-Upload).
    # Idempotent, best-effort (analog 0025; NACH 0025, damit der FK-Add in
    # 0025 immer noch auf eine UUID-Spalte trifft).
    _FILE_STORAGE_TEXT_SQL = _SQL_DIR / "0028_file_storage_objekt_id_text.sql"
    if _FILE_STORAGE_TEXT_SQL.is_file():
        try:
            await pool.execute(_FILE_STORAGE_TEXT_SQL.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — wie 0024/0025
            logger.warning("File-Storage-Migration 0028 teilweise fehlgeschlagen: "
                           "%s — objekt_id ggf. noch UUID.", e)
    _meta_schema_bereit = True
    logger.info("Multi-Tenant Meta-Schema geprueft/erstellt "
                "(workspaces, memberships, api_keys, RLS FORCE, "
                "init_request_context)")


# ------------------------------------------------------------------------------
# Task 1.2: create_workspace_schema(uuid_short)
# ------------------------------------------------------------------------------

def _lade_ws_template_sql() -> str:
    """workspace_schema_template.sql laden ({SCHEMA}-Platzhalter bleibt)."""
    if not _WS_TEMPLATE_SQL.is_file():
        raise RuntimeError(
            f"Workspace-Schema-Template fehlt: {_WS_TEMPLATE_SQL}")
    return _WS_TEMPLATE_SQL.read_text(encoding="utf-8")


async def create_workspace_schema(uuid_short: str) -> str:
    """Pro-Workspace Data-Schema anlegen (Task 1.2, Konzept §4.2/§9.1).

    CREATE SCHEMA julyve_ws_{uuid_short} + alle Data-Tabellen (architecture_nodes,
    architecture_edges, architecture_node_revisions, node_ownership_assignments,
    node_subscriptions) + Trigger + RLS-Policies mit FORCE ROW LEVEL SECURITY.
    Ohne HASH-Partitioning (pro Schema nur 1 Workspace).

    uuid_short: 8 hex-Zeichen (UUID-Präfix); bei Kollision 12/16/32 (siehe
    _naechster_freier_ws_short). Wirft ValueError bei ungültigem Format.
    """
    short = (uuid_short or "").strip().lower()
    if not (8 <= len(short) <= 32
            and all(c in "0123456789abcdef" for c in short)):
        raise ValueError(
            f"uuid_short muss 8-32 hex-Zeichen sein, bekommen: {uuid_short!r}")
    schema_name = f"{_SCHEMA_VORSILBE}{short}"
    if not workspace_schema_gueltig(schema_name):
        raise ValueError(f"Ungültiger Schema-Name: {schema_name}")
    pool = await get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfügbar (Multi-Tenant)")
    template = _lade_ws_template_sql()
    sql = template.replace("{SCHEMA}", schema_name)
    # Das Template enthält doppelte {{}} (JSON-Literale) — in echte {} zurück-
    # übersetzen (Python-freundliche Schreibweise im File, SQL braucht {}).
    sql = sql.replace("{{}}", "{}").replace("{{", "{").replace("}}", "}")
    con = await _meta_conn()
    try:
        async with con.transaction():
            await con.execute(sql)
    finally:
        await con.close()
    logger.info("Workspace-Schema erstellt: %s", schema_name)
    return schema_name


# ------------------------------------------------------------------------------
# Task 1.6: workspace_schema_name(workspace_id) — Registry-Lookup mit Cache
# ------------------------------------------------------------------------------

async def workspace_schema_name(workspace_id: str) -> str:
    """Schema-Name für einen Workspace laden (Registry-Lookup, 60s Cache).

    - Bekannter Workspace mit schema_name → dieser Name.
    - Bekannter Workspace OHNE schema_name (nicht migriert) → julyve_enterprise.
    - Unbekannter Workspace / DB-Fehler / kein Pool → julyve_enterprise
      (Shared-Schema-Fallback — Verhalten wie vor Phase 1).
    """
    key = str(workspace_id or "")
    if not key:
        return _SHARED_DATA_SCHEMA
    now = _cache_uhr()
    hit = _schema_cache.get(key)
    if hit is not None:
        name, ts = hit
        if now - ts < _SCHEMA_CACHE_TTL:
            return name
        _schema_cache.pop(key, None)
    name = _SHARED_DATA_SCHEMA
    try:
        pool = await get_pool()
        if pool is not None:
            row = await pool.fetchrow(
                "SELECT schema_name FROM julyve_enterprise.workspaces "
                "WHERE id = $1::uuid AND deleted_at IS NULL",
                key)
            if row is not None and row["schema_name"]:
                name = row["schema_name"]
                if not isinstance(name, str) or not workspace_schema_gueltig(name):
                    name = _SHARED_DATA_SCHEMA
    except Exception as e:  # noqa: BLE001 — Fallback auf Shared-Schema
        logger.warning("workspace_schema_name(%s) Lookup fehlgeschlagen: %s "
                       "→ Fallback %s", key[:8], e, _SHARED_DATA_SCHEMA)
    _schema_cache[key] = (name, now)
    return name


def schema_cache_leeren() -> None:
    """Schema-Cache leeren (nach Workspace-Erstellung/Migration aufrufen)."""
    _schema_cache.clear()


# ------------------------------------------------------------------------------
# Workspace-Registry-Helfer (Task 1.3/1.4) — bewusst in database.py statt einem
# neuen Workspaces-Router: Phase 1 ist Fundament; REST-Endpoints kommen mit
# Phase 3 (Workspace-Management UI).
# ------------------------------------------------------------------------------

async def workspace_erstellen(
    name: str,
    owner_user_id: str,
    tier: str = "free",
    tier_status: str = "active",
    credits_monthly_remaining: float = 20.0,
    stripe_customer_id: str | None = None,
    stripe_subscription_id: str | None = None,
    settings: dict | None = None,
) -> dict:
    """Workspace + Data-Schema + Owner-Membership anlegen (Konzept §9.1, v010 §06).

    v010 §06: Credits sind NUMERIC(12,4) Euro-Credits auf Workspace-Ebene.
    Default: free-Tier mit 20 € monatlich. Die alten credits_total/
    credits_remaining-Spalten werden parallel mitgeschrieben (Backward-Compat).

    Legt zuerst die Registry-Row an (schema_name noch NULL), dann das
    Data-Schema, dann die Owner-Membership (role=admin). Bei Schema-Fehler
    wird die Registry-Row zurückgerollt (Transaktion im Aufrufer-Sinn:
    hier sequenziell mit Cleanup, da DDL asyncpg-transaktional ist).
    """
    if not _meta_schema_bereit:
        await init_enterprise_meta()
    ws_id = str(uuid_mod.uuid4())
    con = await _meta_conn()
    # v010 §06: monthly_credits_eur aus tier ableiten
    from .token_tracker import TIER_MONTHLY_CREDITS
    monthly_eur = TIER_MONTHLY_CREDITS.get(tier, credits_monthly_remaining)
    try:
        async with con.transaction():
            await con.execute(
                """
                INSERT INTO julyve_enterprise.workspaces
                    (id, name, schema_name, owner_user_id, tier, tier_status,
                     credits_total, credits_remaining,
                     credits_monthly_remaining, credits_topup_remaining,
                     monthly_credits_eur, credits_reset_date,
                     stripe_customer_id, stripe_subscription_id, settings)
                VALUES ($1, $2, NULL, $3, $4, $5,
                        $6, $6, $7, 0, $8,
                        DATE_TRUNC('month', NOW() + INTERVAL '1 month')::date,
                        $9, $10, $11::jsonb)
                """,
                uuid_mod.UUID(ws_id), name, owner_user_id, tier, tier_status,
                int(credits_monthly_remaining),  # legacy integer cols
                float(credits_monthly_remaining),  # NUMERIC(12,4) monthly
                float(monthly_eur),  # NUMERIC(12,4) total monthly quota
                stripe_customer_id, stripe_subscription_id,
                json.dumps(settings or {}))
            # uuid_short = UUID-Präfix (8 hex; bei Kollision länger — Konzept §1.1)
            short = await _naechster_freier_ws_short(con, ws_id)
            schema_name = await create_workspace_schema(short)
            await con.execute(
                "UPDATE julyve_enterprise.workspaces SET schema_name = $2, "
                "updated_at = now() WHERE id = $1",
                uuid_mod.UUID(ws_id), schema_name)
            await con.execute(
                """
                INSERT INTO julyve_enterprise.workspace_memberships
                    (workspace_id, user_id, role, invited_by, accepted_at)
                VALUES ($1, $2, 'admin', NULL, now())
                """,
                uuid_mod.UUID(ws_id), owner_user_id)
    finally:
        await con.close()
    # MT Phase 4 (t_e65fd7d6, 06_technologie_stack.md §4): Tenant-DEK-Registry-
    # Eintrag — Crypto-Shredding braucht pro Workspace genau einen Key-Datensatz.
    # Best-effort AUSSERHALB der Tx (Fehler darf Workspace-Erstellung nicht
    # abbrechen; bei Backend 'none' wird der Datensatz ohne Material angelegt).
    try:
        from . import crypto as _crypto
        backend = _crypto.backend_aktiv()
        fpr = (_crypto.key_fingerprint(ws_id) if backend == "config" else None)
        con2 = await _meta_conn()
        try:
            await con2.execute(
                """
                INSERT INTO julyve_enterprise.tenant_encryption_keys
                    (workspace_id, backend, key_fingerprint)
                VALUES ($1::uuid, $2, $3)
                """,
                uuid_mod.UUID(ws_id), backend, fpr)
        finally:
            await con2.close()
    except Exception as e:  # noqa: BLE001 — DEK-Registry ist best-effort
        logger.warning("tenant_encryption_keys-Eintrag für ws=%s fehlgeschlagen: %s",
                       ws_id[:8], e)
    _schema_cache.pop(ws_id, None)
    return {
        "id": ws_id,
        "name": name,
        "schema_name": schema_name,
        "owner_user_id": owner_user_id,
        "tier": tier,
        "tier_status": tier_status,
        "credits_monthly_remaining": credits_monthly_remaining,
        "monthly_credits_eur": monthly_eur,
    }


async def workspace_free_credits_freischalten(owner_user_id: str) -> int:
    """Free-Kontingent nach E-Mail-Verifizierung freischalten.

    Missbrauchsschutz (Konzept v010 §18.11 C.3): Workspaces unverifizierter
    Self-Registrations werden mit credits_total/credits_remaining = 0 und
    settings.free_credits_pending = <Kontingent> angelegt. Hier wird das
    Kontingent einmalig gutgeschrieben (Marker wird entfernt → idempotent).
    Rueckgabe: Anzahl freigeschalteter Workspaces.
    """
    con = await _meta_conn()
    try:
        rows = await con.fetch(
            """
            UPDATE julyve_enterprise.workspaces
               SET credits_total = (settings->>'free_credits_pending')::integer,
                   credits_remaining = (settings->>'free_credits_pending')::integer,
                   credits_monthly_remaining = (settings->>'free_credits_pending')::numeric,
                   monthly_credits_eur = (settings->>'free_credits_pending')::numeric,
                   settings = settings - 'free_credits_pending',
                   updated_at = now()
             WHERE owner_user_id = $1
               AND settings ? 'free_credits_pending'
            RETURNING id
            """,
            owner_user_id)
        return len(rows)
    finally:
        await con.close()


async def workspace_membership_holen(
    workspace_id: str, user_id: str,
) -> dict | None:
    """Aktive Membership eines Users in einem Workspace (oder None).

    Konzept v009 Kapitel 15.4: Solange der Status 'invited' ist, blockiert
    der API-Guard jeden Zugriff auf den Workspace — nur status='active'
    zaehlt als Mitgliedschaft.
    """
    try:
        pool = await get_pool()
        if pool is None:
            return None
        row = await pool.fetchrow(
            """
            SELECT role::text AS role, workspace_id::text AS workspace_id,
                   user_id, status::text AS status,
                   id::text AS membership_id
              FROM julyve_enterprise.workspace_memberships
             WHERE workspace_id = $1::uuid AND user_id = $2
               AND revoked_at IS NULL
               AND (status = 'active' OR status IS NULL)
            """,
            str(workspace_id), str(user_id))
        return dict(row) if row is not None else None
    except Exception as e:  # noqa: BLE001 — Membership-Lookup darf nicht 500n
        logger.warning("workspace_membership_holen(%s, %s): %s",
                       str(workspace_id)[:8], str(user_id)[:8], e)
        return None


async def workspace_memberships_eines_users(user_id: str) -> list[dict]:
    """Alle aktiven Memberships eines Users (für JWT-Response).

    v008 §4.2: Der Public Workspace (`tier='public'`, feste UUID) erhält
    jeder authentifizierte Nutzer implizit als Lese-Membership ('viewer') —
    ohne dass je User eine workspace_memberships-Zeile angelegt wird.
    """
    try:
        pool = await get_pool()
        if pool is None:
            return []
        rows = await pool.fetch(
            """
            SELECT m.workspace_id::text AS workspace_id,
                   m.role::text AS role,
                   w.name AS workspace_name, w.tier::text AS tier
              FROM julyve_enterprise.workspace_memberships m
              JOIN julyve_enterprise.workspaces w ON w.id = m.workspace_id
             WHERE m.user_id = $1 AND m.revoked_at IS NULL
               AND w.deleted_at IS NULL
             ORDER BY m.invited_at
            """,
            str(user_id))
        result = [dict(r) for r in rows]
        # v008 §4.2: Public Workspace implizit für alle — als LETZTER Eintrag,
        # damit der eigene Workspace der Default bleibt (best-effort).
        try:
            pub = await pool.fetchrow(
                """
                SELECT id::text AS workspace_id, 'viewer' AS role,
                       name AS workspace_name, tier::text AS tier
                  FROM julyve_enterprise.workspaces
                 WHERE tier = 'public' AND deleted_at IS NULL
                 LIMIT 1
                """)
            if pub is not None:
                result = [r for r in result
                          if str(r.get("workspace_id")) != str(pub["workspace_id"])]
                result.append(dict(pub))
        except Exception as e:  # noqa: BLE001 — Public ist Zusatz, nicht Pflicht
            logger.warning("public-workspace-membership(%s): %s",
                           str(user_id)[:8], e)
        return result
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_memberships_eines_users(%s): %s",
                       str(user_id)[:8], e)
        return []


async def workspace_membership_revoken(
    workspace_id: str, user_id: str,
) -> bool:
    """Aktive Membership revoken (revoked_at = now()). Task t_1017350e §4.

    True wenn eine Zeile revokt wurde, False wenn keine aktive Membership
    existierte oder ein DB-Fehler auftrat (geloggt).
    """
    try:
        pool = await get_pool()
        if pool is None:
            return False
        status = await pool.execute(
            """
            UPDATE julyve_enterprise.workspace_memberships
               SET revoked_at = now(),
                   status = 'revoked',
                   invite_token_hash = NULL
             WHERE workspace_id = $1::uuid AND user_id = $2
               AND revoked_at IS NULL
            """,
            str(workspace_id), str(user_id))
        return status == "UPDATE 1"
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_membership_revoken(%s, %s): %s",
                       str(workspace_id)[:8], str(user_id)[:8], e)
        return False


# =============================================================================
# Multi-Tenant Phase 3 (t_8e6c6551): Workspace-Verwaltung — Einladungen,
# Rollen, Info/Billing-Grundlage. Konzept: konzept_v006/04_multi_tenant.md §4/§5.4.
# =============================================================================

async def workspace_einladen(
    workspace_id: str,
    email: str,
    role: str,
    invited_by: str | None,
    token_hash: str | None = None,
) -> dict:
    """Einladung anlegen. Konzept: konzept_v006/04_multi_tenant.md §5.4.

    Fall A (E-Mail noch kein User): Einladung in workspace_invitations
    (0009) mit SHA-256-Hash des aktuellen Invite-JWT (Einmal-Nutzung).
    Der eingeladene User registriert sich mit dieser E-Mail und nimmt über
    /einladung/annehmen an — erst DANN entsteht die Membership-Zeile
    (Status 'aktiv').

    Fall B (E-Mail existiert als User): Membership-Zeile SOFORT angelegt mit
    accepted_at = NULL → Status 'eingeladen' in der Mitgliederliste. Der
    User nimmt die Einladung (Link) an → accepted_at = now() → 'aktiv'
    (workspace_membership_akzeptieren).

    Args:
        email: E-Mail des Eingeladenen (Lookup case-insensitiv).
        role: 'admin' | 'member' | 'viewer' (DB-CHECK constraint).
        invited_by: User-ID des Einladenden (Admin) — None erlaubt (DB nullable).
        token_hash: SHA-256-Hexdigest des aktuellen Invite-JWT (Fall A,
            Einmal-Nutzung; None überschreibt den bestehenden Hash nicht —
            ON CONFLICT-Reset nutzt COALESCE unten).

    Returns:
        {workspace_id, email, name, role, status, user_id,
         invitation_id (nur Fall A), invited_at, accepted_at}

    Raises:
        ValueError: rolle ungültig / Workspace nicht gefunden / DB-Fehler.
    """
    if role not in ("admin", "member", "viewer"):
        raise ValueError(f"Ungültige Rolle: {role}")
    try:
        pool = await get_pool()
        if pool is None:
            raise ValueError("PostgreSQL nicht konfiguriert")
        async with pool.acquire() as con:
            async with con.transaction():
                # Migration 0020: keine Klartext-Spalte mehr — Lookup via
                # Blind-Index (email_bidx), Anzeige-Felder entschluesselt.
                bidx = _blind_index_robust(email)
                bestaender_user = None
                if bidx:
                    bestaender_user = await con.fetchrow(
                        f"SELECT id, email_encrypted, name_encrypted "
                        f"FROM {_USERS_TABLE_REF} "
                        "WHERE email_bidx = $1 LIMIT 1",
                        bidx)
                if bestaender_user is not None:
                    uid = str(bestaender_user["id"])
                    neu = await con.fetchrow(
                        """
                        INSERT INTO julyve_enterprise.workspace_memberships
                            (workspace_id, user_id, role, invited_by, accepted_at)
                        VALUES ($1::uuid, $2, $3, $4, NULL)
                        RETURNING user_id::text AS user_id, role::text AS role,
                                  invited_at, accepted_at
                        """,
                        str(workspace_id), uid, role,
                        str(invited_by) if invited_by else None)
                    d = {
                        "workspace_id": str(workspace_id),
                        "email": _entschluessle_pii_wert(
                            bestaender_user["email_encrypted"]) or email,
                        "name": _entschluessle_pii_wert(
                            bestaender_user["name_encrypted"]),
                        "role": neu["role"],
                        "status": "eingeladen" if not neu["accepted_at"]
                                  else "aktiv",
                        "user_id": neu["user_id"],
                        "invited_at": neu["invited_at"],
                        "accepted_at": neu["accepted_at"],
                    }
                    if d["invited_at"] and hasattr(d["invited_at"], "isoformat"):
                        d["invited_at"] = d["invited_at"].isoformat().replace(
                            "+00:00", "Z")
                    if d["accepted_at"] and hasattr(d["accepted_at"], "isoformat"):
                        d["accepted_at"] = d["accepted_at"].isoformat().replace(
                            "+00:00", "Z")
                    return d
                # Fall 'noch kein User': Workspace validieren; die Einladung
                # existiert (noch) NICHT als DB-Zeile — der User registriert
                # sich mit dieser E-Mail und nimmt über /einladung/annehmen
                # an; erst dann entsteht die Membership-Zeile.
                ws = await con.fetchrow(
                    "SELECT id::text AS id FROM julyve_enterprise.workspaces "
                    "WHERE id = $1::uuid AND deleted_at IS NULL",
                    str(workspace_id))
                if ws is None:
                    raise ValueError("Workspace nicht gefunden")
                # Keine Membership-Zeile möglich (user_id NOT NULL + FK auf
                # users) — die Einladung lebt in workspace_invitations und
                # wird beim Annehmen zur Membership. token_hash (SHA-256 des
                # Invite-JWT) sichert die Einmal-Nutzung ab.
                inv = await con.fetchrow(
                    """
                    INSERT INTO julyve_enterprise.workspace_invitations
                        (workspace_id, email, role, invited_by, token_hash)
                    VALUES ($1::uuid, LOWER($2), $3, $4, $5)
                    ON CONFLICT (workspace_id, email) DO UPDATE
                        SET role = EXCLUDED.role,
                            invited_by = EXCLUDED.invited_by,
                            token_hash = COALESCE(EXCLUDED.token_hash,
                                                  workspace_invitations.token_hash),
                            invited_at = now(),
                            accepted_at = NULL,
                            revoked_at = NULL
                    RETURNING id::text AS id, email, role::text AS role,
                              invited_at
                    """,
                    str(workspace_id), str(email).strip(), role,
                    str(invited_by) if invited_by else None, token_hash)
                if inv is None:
                    raise ValueError("Einladung konnte nicht angelegt werden")
                d_inv = dict(inv)
                if d_inv.get("invited_at") and hasattr(
                        d_inv["invited_at"], "isoformat"):
                    d_inv["invited_at"] = d_inv["invited_at"].isoformat(
                    ).replace("+00:00", "Z")
                return {
                    "workspace_id": str(workspace_id),
                    "email": str(email).strip().lower(),
                    "name": None,
                    "role": role,
                    "status": "eingeladen",
                    "user_id": None,
                    "invitation_id": d_inv["id"],
                    "invited_at": d_inv["invited_at"],
                    "accepted_at": None,
                }
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001 — DB-Fehler nicht als 500 verschlucken
        logger.warning("workspace_einladen(%s, %s): %s",
                       str(workspace_id)[:8], email[:3] + "***", e)
        raise ValueError(f"Einladung fehlgeschlagen: {e}") from e


async def workspace_membership_akzeptieren(
    workspace_id: str, user_id: str,
) -> bool:
    """Eingeladene/bereits angelegte Membership aktivieren (accepted_at=now()).

    True wenn eine aktive Zeile gesetzt wurde, False wenn keine aktive
    Membership existiert (revoked/nie angelegt) oder ein DB-Fehler auftrat.
    """
    try:
        pool = await get_pool()
        if pool is None:
            return False
        status = await pool.execute(
            """
            UPDATE julyve_enterprise.workspace_memberships
               SET accepted_at = now(),
                   status = 'active',
                   joined_at = COALESCE(joined_at, now())
             WHERE workspace_id = $1::uuid AND user_id = $2
               AND revoked_at IS NULL AND accepted_at IS NULL
            """,
            str(workspace_id), str(user_id))
        return status == "UPDATE 1"
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_membership_akzeptieren(%s, %s): %s",
                       str(workspace_id)[:8], str(user_id)[:8], e)
        return False


async def workspace_einladung_token_burnen(
    workspace_id: str, email: str, token_hash: str, user_id: str,
) -> dict | None:
    """Einladung per Token annehmen (Fall A → aktiv, Task §5.4).

    user_id = der annehmende User (aus dem JWT des Accept-Requests); seine
    Account-E-Mail MUSS zur Einladungs-E-Mail passen (prüft der Endpoint).
    Checks IN EINER Transaktion:
      1. Zeile existiert (workspace_id + email, accepted_at IS NULL,
         revoked_at IS NULL),
      2. token_hash stimmt (Einmal-Nutzung: nur der AKTUELLE Token gilt),
      3. Token noch nicht zu alt (TTL prüft der Caller via JWT exp).

    Bei Erfolg: accepted_at = now(), token_hash = NULL (Token verbrannt) und
    die Membership-Zeile angelegt (Status 'aktiv', accepted_at = now()).

    Returns: {workspace_id, email, role, user_id, status:'aktiv',
              accepted_at} oder None (kein gültiger offener Einladungs-Treffer).
    """
    if not token_hash:
        return None
    try:
        pool = await get_pool()
        if pool is None:
            return None
        async with pool.acquire() as con:
            async with con.transaction():
                # Einladung sperren (FOR UPDATE) — verhindert Doppel-Annahme.
                inv = await con.fetchrow(
                    """
                    SELECT id::text AS id, role::text AS role
                      FROM julyve_enterprise.workspace_invitations
                     WHERE workspace_id = $1::uuid AND LOWER(email) = LOWER($2)
                       AND accepted_at IS NULL AND revoked_at IS NULL
                       AND token_hash = $3
                     FOR UPDATE
                    """,
                    str(workspace_id), str(email), str(token_hash))
                if inv is None:
                    return None
                await con.execute(
                    """
                    UPDATE julyve_enterprise.workspace_invitations
                       SET accepted_at = now(), token_hash = NULL
                     WHERE id = $1::uuid
                    """,
                    inv["id"])
                neu = await con.fetchrow(
                    f"""
                    INSERT INTO julyve_enterprise.workspace_memberships
                        (workspace_id, user_id, role, accepted_at)
                    VALUES ($1::uuid, $2, $3::text, now())
                    RETURNING user_id::text AS user_id,
                              role::text AS role, accepted_at
                    """,
                    str(workspace_id), str(user_id), inv["role"])
                if neu is None:
                    raise RuntimeError(
                        "Membership-INSERT lieferte keine Zeile (Einladung)")
                d = {
                    "workspace_id": str(workspace_id),
                    "email": str(email),
                    "role": neu["role"],
                    "user_id": neu["user_id"],
                    "status": "aktiv",
                    "accepted_at": neu["accepted_at"],
                }
                if d["accepted_at"] and hasattr(d["accepted_at"], "isoformat"):
                    d["accepted_at"] = d["accepted_at"].isoformat().replace(
                        "+00:00", "Z")
                return d
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_einladung_token_burnen(%s, %s): %s",
                       str(workspace_id)[:8], str(email)[:3] + "***", e)
        return None


async def workspace_einladung_auflisten(
    workspace_id: str, limit: int = 200,
) -> list[dict]:
    """Offene Einladungen (Fall A) eines Workspaces (Admin-Sicht)."""
    try:
        pool = await get_pool()
        if pool is None:
            return []
        rows = await pool.fetch(
            """
            SELECT id::text AS id, email, role::text AS role,
                   invited_at, accepted_at, (accepted_at IS NOT NULL) AS angenommen
              FROM julyve_enterprise.workspace_invitations
             WHERE workspace_id = $1::uuid AND revoked_at IS NULL
             ORDER BY invited_at DESC
             LIMIT {lim}
            """.replace("{lim}", str(int(max(1, min(1000, limit))))),
            str(workspace_id))
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            for feld in ("invited_at", "accepted_at"):
                v = d.get(feld)
                if v and hasattr(v, "isoformat"):
                    d[feld] = v.isoformat().replace("+00:00", "Z")
            out.append(d)
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_einladung_auflisten(%s): %s",
                       str(workspace_id)[:8], e)
        return []


# Phase 3 Feature 5 (Rollen-Delegation, konzept Secure by Design v1.1):
# Setzbare Rollen auf workspace_memberships.role. 'owner' ist NICHT hier —
# der Owner ist an workspaces.owner_user_id gebunden und wird im UI virtuell
# als role='owner' angezeigt. 'member' bleibt als Legacy-Wert von 0004
# erhalten (alter PATCH-Endpoint + bestehende Zeilen schreiben ihn).
WS_DELEGATION_ROLLEN = (
    "admin", "compliance_officer", "developer", "viewer", "member",
)


async def workspace_membership_rolle_setzen(
    workspace_id: str, user_id: str, role: str,
) -> bool:
    """Rolle einer aktiven Membership aendern (Legacy: admin|member|viewer
    + Phase 3 Feature 5: compliance_officer|developer)."""
    if role not in WS_DELEGATION_ROLLEN:
        raise ValueError(f"Ungültige Rolle: {role}")
    try:
        pool = await get_pool()
        if pool is None:
            return False
        status = await pool.execute(
            """
            UPDATE julyve_enterprise.workspace_memberships
               SET role = $3
             WHERE workspace_id = $1::uuid AND user_id = $2
               AND revoked_at IS NULL
            """,
            str(workspace_id), str(user_id), role)
        return status == "UPDATE 1"
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_membership_rolle_setzen(%s, %s): %s",
                       str(workspace_id)[:8], str(user_id)[:8], e)
        return False


async def workspace_info_holen(workspace_id: str) -> dict | None:
    """Workspace-Metadaten (Task 3.1: Name, Schema, ID, Tier, Credits, Reset)."""
    try:
        pool = await get_pool()
        if pool is None:
            return None
        row = await pool.fetchrow(
            """
            SELECT id::text AS id, name, schema_name, owner_user_id,
                   tier, tier_status, credits_total, credits_remaining,
                   credits_reset_day, stripe_customer_id,
                   stripe_subscription_id, created_at, canceled_at,
                   deleted_at
              FROM julyve_enterprise.workspaces
             WHERE id = $1::uuid AND deleted_at IS NULL
            """,
            str(workspace_id))
        if row is None:
            return None
        d = dict(row)
        if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
            d["created_at"] = d["created_at"].isoformat().replace("+00:00", "Z")
        if d.get("canceled_at") and hasattr(d["canceled_at"], "isoformat"):
            d["canceled_at"] = d["canceled_at"].isoformat().replace("+00:00", "Z")
        return d
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_info_holen(%s): %s",
                       str(workspace_id)[:8], e)
        return None


async def workspace_membership_rolle_setzen_flex(
    workspace_id: str, member_id: str, role: str,
) -> dict | None:
    """Rolle einer aktiven Membership setzen — member_id darf die
    Membership-Zeilen-ID ODER die user_id sein (Feature 5: PUT
    /api/workspaces/members/{id}).

    Rueckgabe: aktualisierte Zeile (user_id, membership_id, role) oder None
    (kein Pool / kein Treffer). ValueError bei unbekannter Rolle.
    """
    if role not in WS_DELEGATION_ROLLEN:
        raise ValueError(f"Ungültige Rolle: {role}")
    try:
        pool = await get_pool()
        if pool is None:
            return None
        async with pool.acquire() as con:
            row = await con.fetchrow(
                """
                UPDATE julyve_enterprise.workspace_memberships
                   SET role = $3
                 WHERE workspace_id = $1::uuid AND revoked_at IS NULL
                   AND (user_id = $2 OR id::text = $2::text)
                RETURNING user_id::text AS user_id, id::text AS membership_id,
                          role::text AS role
                """,
                str(workspace_id), str(member_id), role)
            return dict(row) if row is not None else None
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_membership_rolle_setzen_flex(%s, %s): %s",
                       str(workspace_id)[:8], str(member_id)[:8], e)
        return None


async def workspace_aktualisieren(
    workspace_id: str, felder: dict,
) -> dict | None:
    """Workspace-Metadaten updaten (Task 3.1: Name editierbar)."""
    erlaubte = {k: v for k, v in felder.items() if k in ("name",)}
    if not erlaubte:
        raise ValueError("Keine erlaubten Felder übergeben (nur: name)")
    try:
        pool = await get_pool()
        if pool is None:
            return None
        async with pool.acquire() as con:
            row = await con.fetchrow(
                """
                UPDATE julyve_enterprise.workspaces
                   SET name = $2, updated_at = now()
                 WHERE id = $1::uuid AND deleted_at IS NULL
                RETURNING id::text AS id, name, schema_name, owner_user_id,
                          tier, tier_status, credits_total, credits_remaining,
                          credits_reset_day, created_at
                """,
                str(workspace_id), str(erlaubte["name"]))
            if row is None:
                return None
            d = dict(row)
            if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
                d["created_at"] = d["created_at"].isoformat().replace("+00:00", "Z")
            return d
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_aktualisieren(%s): %s",
                       str(workspace_id)[:8], e)
        return None


async def workspace_tier_setzen(
    workspace_id: str, tier: str, tier_status: str = "active",
    credits_total: int | None = None,
    stripe_customer_id: str | None = None,
    stripe_subscription_id: str | None = None,
) -> dict | None:
    """Tier/Credits/Stripe-IDs eines Workspaces setzen (Task 3.2 Upgrade-Flow).

    Wird vom Stripe-Webhook (checkout.session.completed mit
    metadata.workspace_id) aufgerufen. Credits: total + remaining werden auf
    den Tier-Sollwert gesetzt (Upgrade = Auffüllung); credits_reset_day bleibt
    unverändert (Tag der Konto-Aktivierung, Konzept §6).

    Args:
        credits_total: None → TIER-CREDITS-Default des aufrufenden Kontexts
            (Caller übergibt den Wert aus stripe_webhook.TIER_CREDITS).
    """
    setze_felder = ["tier = $2", "tier_status = $3", "updated_at = now()"]
    params: list = [str(workspace_id), str(tier), str(tier_status)]
    if credits_total is not None:
        params.append(int(credits_total))
        setze_felder.append(
            f"credits_total = ${len(params)}::integer")
        setze_felder.append(
            f"credits_remaining = ${len(params)}::integer")
    if stripe_customer_id is not None:
        params.append(str(stripe_customer_id))
        setze_felder.append(f"stripe_customer_id = ${len(params)}")
    if stripe_subscription_id is not None:
        params.append(str(stripe_subscription_id))
        setze_felder.append(f"stripe_subscription_id = ${len(params)}")
    try:
        pool = await get_pool()
        if pool is None:
            return None
        async with pool.acquire() as con:
            row = await con.fetchrow(
                f"""
                UPDATE julyve_enterprise.workspaces
                   SET {', '.join(setze_felder)}
                 WHERE id = $1::uuid AND deleted_at IS NULL
                RETURNING id::text AS id, name, tier, tier_status,
                          credits_total, credits_remaining, credits_reset_day
                """,
                *params)
            if row is None:
                return None
            d = dict(row)
            for feld in ("credits_total", "credits_remaining",
                         "credits_reset_day"):
                if d.get(feld) is not None:
                    d[feld] = int(d[feld])
            return d
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_tier_setzen(%s): %s",
                       str(workspace_id)[:8], e)
        return None


# ------------------------------------------------------------------------------
# MT Phase 4 (t_e65fd7d6): Kündigungspipeline — Status-Flow-Helfer
# (active → canceled → purging → deleted, Konzept §9.3)
# ------------------------------------------------------------------------------

async def workspace_cancel_setzen(workspace_id: str) -> dict | None:
    """Stripe-Webhook-Fundament: tier_status='canceled' + canceled_at setzen.

    Idempotent: canceled_at wird nur beim ERSTEN Übergang gesetzt (Schonfrist-Anfang
    bleibt fix!). credits_remaining wird auf 0 gebracht (keine KI-Funktionen mehr).
    Returns: Workspace-Dict oder None (nicht gefunden / bereits purging).
    """
    try:
        pool = await get_pool()
        if pool is None:
            return None
        async with pool.acquire() as con:
            row = await con.fetchrow(
                """
                UPDATE julyve_enterprise.workspaces
                   SET tier_status = 'canceled',
                       canceled_at = COALESCE(canceled_at, now()),
                       credits_remaining = 0,
                       updated_at = now()
                 WHERE id = $1::uuid AND deleted_at IS NULL
                   AND tier_status NOT IN ('canceled', 'purging')
                RETURNING id::text AS id, name, tier, tier_status, canceled_at,
                          credits_total, credits_remaining
                """,
                str(workspace_id))
            if row is None:
                return None
            d = dict(row)
            if d.get("canceled_at") and hasattr(d["canceled_at"], "isoformat"):
                d["canceled_at"] = d["canceled_at"].isoformat().replace("+00:00", "Z")
            for feld in ("credits_total", "credits_remaining"):
                if d.get(feld) is not None:
                    d[feld] = int(d[feld])
            return d
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_cancel_setzen(%s): %s",
                       str(workspace_id)[:8], e)
        return None


# Read-Only-Gate-Cache: verhindert eine Meta-Query pro Schreib-Request.
# TTL kurz (5s): canceled/purging muss nach einem Statuswechsel schnell wirksam
# werden — auch wenn der Cancel in einem ANDEREN Prozess passiert (direkter DB-
# Eingriff, zweiter Worker). Der Webhook-Pfad ruft zusätzlich aktiv
# _ro_cache_leeren() auf (stripe_webhook). Positive (True)-Ergebnisse könnten
# länger cachen; 5s für beide Richtungen ist konservativ und billig genug.
_RO_CACHE: dict[str, tuple[float, bool]] = {}
_RO_CACHE_TTL = 2.0


async def dek_key_id_holen(workspace_id: str) -> str | None:
    """Aktive Tenant-DEK-key_id fuer den Write-Pfad (Envelope-Verschluesselung).

    Backend 'config': key_id der ersten aktiven (destroyed_at IS NULL) Zeile
    aus tenant_encryption_keys - None = kein Eintrag / zerstoert (Write-Pfad
    schreibt dann Plaintext, Read-Pfad bleibt tolerant). Prozess-Cache 60s:
    key_id aendert sich praktisch nie (Rotation = neuer Eintrag; Purge ruft
    dek_key_cache_leeren auf).
    """
    key = str(workspace_id)
    import time as _time
    now = _time.time()
    entry = _DEK_KEY_CACHE.get(key)
    if entry and (now - entry[0]) < 60.0:
        return entry[1]
    pool = await get_pool()
    if pool is None:
        return None
    row = await pool.fetchrow(
        """
        SELECT key_id::text AS key_id
          FROM julyve_enterprise.tenant_encryption_keys
         WHERE workspace_id = $1::uuid AND destroyed_at IS NULL
         ORDER BY created_at
         LIMIT 1
        """, uuid_mod.UUID(key))
    key_id = row["key_id"] if row else None
    _DEK_KEY_CACHE[key] = (now, key_id)
    return key_id


_DEK_KEY_CACHE: dict[str, tuple[float, str | None]] = {}


def dek_key_cache_leeren(workspace_id: str | None = None) -> None:
    """DEK-key_id-Cache invalidieren (Purge/Rotation ruft auf)."""
    if workspace_id is None:
        _DEK_KEY_CACHE.clear()
    else:
        _DEK_KEY_CACHE.pop(str(workspace_id), None)


async def workspace_readonly_pruefen(workspace_id: str) -> bool:
    """True, wenn Schreiboperationen blockiert sind (canceled/purging/deleted).

    Konzept §9.3 Punkt 2: canceled → Read-Only (Export bleibt möglich); purging
    → ebenfalls Read-Only bis zum Drop. Cache 30s — Purging-Übergang wird beim
    Setzen aktiv invalidiert (siehe _ro_cache_leeren).
    """
    key = str(workspace_id or "")
    if not key:
        return False
    import time as _time
    hit = _RO_CACHE.get(key)
    now = _time.monotonic()
    if hit is not None and (now - hit[0]) < _RO_CACHE_TTL:
        return hit[1]
    gesperrt = False
    try:
        pool = await get_pool()
        if pool is not None:
            row = await pool.fetchrow(
                """
                SELECT 1 AS gesperrt
                  FROM julyve_enterprise.workspaces
                 WHERE id = $1::uuid
                   AND (deleted_at IS NOT NULL
                        OR tier_status IN ('canceled', 'purging'))
                """, key)
            gesperrt = row is not None
    except Exception as e:  # noqa: BLE001 — DB-Fehler = Gate offen (Fail-open)
        logger.warning("workspace_readonly_pruefen(%s): %s", key[:8], e)
        gesperrt = False
    _RO_CACHE[key] = (now, gesperrt)
    return gesperrt


def _ro_cache_leeren(workspace_id: str | None = None) -> None:
    """Read-Only-Cache invalidieren (nach Status-Wechsel aufrufen)."""
    if workspace_id is None:
        _RO_CACHE.clear()
    else:
        _RO_CACHE.pop(str(workspace_id), None)


async def workspace_lifecycle_mails_sendstatus(workspace_id: str) -> list[dict]:
    """Gesendete/plante Reminder-Mails eines Workspaces (Diagnostik + Tests)."""
    try:
        pool = await get_pool()
        if pool is None:
            return []
        rows = await pool.fetch(
            """
            SELECT etappe, sent_at::text AS sent_at, mail_to, mail_subject, error
              FROM julyve_enterprise.workspace_lifecycle_mails
             WHERE workspace_id = $1::uuid
             ORDER BY etappe
            """, str(workspace_id))
        return [dict(r) for r in rows]
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_lifecycle_mails_sendstatus(%s): %s",
                       str(workspace_id)[:8], e)
        return []


async def workspace_members_auflisten(
    workspace_id: str, limit: int = 500,
) -> list[dict]:
    """Mitglieder eines Workspaces inkl. Invite-Lifecycle (Konzept Kap. 15).

    Spalten je Zeile:
      user_id, membership_id, email, name, user_rolle (users.rolle),
      member_role (Membership), status ('aktiv'|'eingeladen'|'abgelaufen'|
      'widerrufen'), invited_at, accepted_at, join_at (joined_at),
      invite_expires_at, api_keys_count (aktive Keys des Users im Workspace).

    Status-Aufloesung (Konzept 15.4, Migration 0024):
      'invited' + invite_expires_at < now  ->  'abgelaufen' (effektiv)
    Widerrufene Zeilen (status='revoked', neuer Flow) werden mit geliefert,
    damit das UI den roten Badge 'widerrufen' zeigen kann.

    Migration 0020: users.email/name sind verschluesselt — Anzeige-Felder
    werden hier (Ansicht: Mitgliederliste) entschluesselt
    (AES-256-GCM via user_pii/KMS); Fehler liefern None (Feld leer),
    damit eine unlesbare Zeile nicht die ganze Liste 500t.
    IDM-geborene eingeladene User (nicht in users) liefern email/name =
    None; die Router-Ebene fuellt sie per IDM-S2S-Lookup nach.
    """
    try:
        pool = await get_pool()
        if pool is None:
            return []
        rows = await pool.fetch(
            f"""
            SELECT m.user_id::text AS user_id,
                   m.id::text AS membership_id,
                   u.email_encrypted AS email_encrypted,
                   u.name_encrypted AS name_encrypted,
                   u.rolle AS user_rolle,
                   m.role::text AS member_role,
                   m.status::text AS raw_status,
                   m.invited_at, m.accepted_at, m.joined_at,
                   m.invite_expires_at,
                   (SELECT COUNT(*) FROM julyve_enterprise.user_api_keys k
                     WHERE k.user_id = m.user_id
                       AND k.workspace_id = m.workspace_id
                       AND k.revoked_at IS NULL) AS api_keys_count
              FROM julyve_enterprise.workspace_memberships m
              LEFT JOIN {_USERS_TABLE_REF} u ON u.id = m.user_id
             WHERE m.workspace_id = $1::uuid
               AND (m.revoked_at IS NULL OR m.status = 'revoked')
             ORDER BY m.role, m.invited_at
             LIMIT {int(max(1, min(1000, limit)))}
            """,
            str(workspace_id))
        import datetime as _dt
        jetzt = _dt.datetime.now(_dt.timezone.utc)
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            d["email"] = _entschluessle_pii_wert(d.pop("email_encrypted", None))
            d["name"] = _entschluessle_pii_wert(d.pop("name_encrypted", None))
            raw = str(d.get("raw_status") or "")
            # Effektiver Status (Konzept 15.4: 72h-TTL -> abgelaufen)
            laeuft_ab = d.get("invite_expires_at")
            if laeuft_ab is not None and hasattr(laeuft_ab, "tzinfo"):
                if raw == "invited" and laeuft_ab < jetzt:
                    raw = "expired"
            status_map = {
                "active": "aktiv",
                "invited": "eingeladen",
                "expired": "abgelaufen",
                "revoked": "widerrufen",
                "suspended": "gesperrt",
            }
            if not raw:
                # Bestand ohne 0024-Spalte (abgelaufener Sweep): ableiten
                raw = "active" if d.get("accepted_at") else "invited"
            d["status"] = status_map.get(raw, raw)
            for feld in ("invited_at", "accepted_at", "joined_at",
                         "invite_expires_at"):
                v = d.get(feld)
                if v and hasattr(v, "isoformat"):
                    d[feld] = v.isoformat().replace("+00:00", "Z")
            d["api_keys_count"] = int(d.get("api_keys_count") or 0)
            out.append(d)
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_members_auflisten(%s): %s",
                       str(workspace_id)[:8], e)
        return []


def _entschluessle_pii_wert(envelope: str | None) -> str | None:
    """Anzeige-PII-Envelope oeffnen (0020: email_encrypted/name_encrypted).

    Nutzen: Felder der Mitgliederliste/Anzeigenamen. Fehler werden geloggt
    und liefern None (Feld bleibt leer), damit eine unlesbare Zeile nicht
    die ganze Liste 500t.
    """
    if not envelope:
        return None
    try:
        from . import user_pii
        return user_pii.decrypt_pii(envelope)
    except Exception as e:  # noqa: BLE001 — Anzeige darf nie 500n
        logger.warning("PII-Entschluesselung (Anzeige) fehlgeschlagen: %s", e)
        return None


def _blind_index_robust(email: str) -> str | None:
    """Blind-Index einer E-Mail (0020-Lookup); None statt Crash bei Fehlern.

    Identische Semantik wie user_pii.blind_index (Kanonisierung + HMAC-
    SHA256 mit dem stabilen KMS-Salt) — lazy-Import, um Zirkelimporte mit
    user_pii/kms zu vermeiden.
    """
    wert = str(email or "").strip()
    if not wert:
        return None
    try:
        from . import kms as _kms
        salt = _kms.get_blind_index_salt()
        return _kms.hmac_blind_index(wert, salt)
    except Exception as e:  # noqa: BLE001 — Lookup darf nie 500n
        logger.warning("Blind-Index fehlgeschlagen: %s", e)
        return None


# =============================================================================
# Konzept v009 Kapitel 15 (Workspace-Invite): Mapping + Lifecycle-Helfer
# =============================================================================

async def workspace_membership_mapping_sync(
    membership_id: str, idm_user_id: str, studio_user_id: str,
) -> bool:
    """IDM-UserId -> Studio-UserId (Joiner-Mapping, Konzept 15.2).

    Nach der IDM-Aktivierung + Studio-Provisionierung (idm_sso) bekommt die
    membership-Zeile die echte Studio-UserId — danach greifen alle
    user_id-basierten RBAC-Abfragen nativ. Kollision (die Studio-UserId hat
    bereits eine zweite Zeile im Workspace, z.B. Re-Invite) -> die
    IDM-seitige Zeile wird als Tombstone 'revoked' belassen (Doppel-Mitgli-
    schaft kann nicht entstehen).
    """
    if not membership_id or not studio_user_id:
        return False
    try:
        pool = await get_pool()
        if pool is None:
            return False
        async with pool.acquire() as con:
            try:
                row = await con.fetchrow(
                    """
                    UPDATE julyve_enterprise.workspace_memberships
                       SET user_id = $3
                     WHERE id = $1::uuid AND user_id = $2 AND status = 'active'
                    RETURNING id::text
                    """,
                    str(membership_id), str(idm_user_id), str(studio_user_id))
                return row is not None
            except asyncpg.UniqueViolationError:
                # Studio-UserId existiert bereits als Membership im Workspace:
                # IDM-Zeile als Tombstone schliessen (keine Doppel-Mitgliedschaft).
                await con.execute(
                    """
                    UPDATE julyve_enterprise.workspace_memberships
                       SET status = 'revoked', revoked_at = now(),
                           invite_token_hash = NULL
                     WHERE id = $1::uuid AND user_id = $2 AND status = 'active'
                    """,
                    str(membership_id), str(idm_user_id))
                logger.warning("Membership-Mapping: Studio-UserId %s ist "
                               "bereits Mitglied — IDM-Zeile %s als Tombstone "
                               "geschlossen", studio_user_id[:8],
                               str(membership_id)[:8])
                return False
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_membership_mapping_sync(%s): %s",
                       str(membership_id)[:8], e)
        return False


async def workspace_membership_by_id_holen(membership_id: str) -> dict | None:
    """Einzel-Membership via Zeilen-ID (Resend-Flow, Invite-Kontrollen)."""
    try:
        pool = await get_pool()
        if pool is None:
            return None
        row = await pool.fetchrow(
            """
            SELECT id::text AS membership_id, workspace_id::text AS workspace_id,
                   user_id, role::text AS role, status::text AS status,
                   invited_at, accepted_at, joined_at, invite_expires_at,
                   invited_by, revoked_at
              FROM julyve_enterprise.workspace_memberships
             WHERE id = $1::uuid
            """,
            str(membership_id))
        if row is None:
            return None
        d = dict(row)
        for feld in ("invited_at", "accepted_at", "joined_at",
                     "invite_expires_at", "revoked_at"):
            v = d.get(feld)
            if v and hasattr(v, "isoformat"):
                d[feld] = v.isoformat().replace("+00:00", "Z")
        return d
    except Exception as e:  # noqa: BLE001
        logger.warning("workspace_membership_by_id_holen(%s): %s",
                       str(membership_id)[:8], e)
        return None


async def api_key_einfuegen(
    user_id: str,
    workspace_id: str,
    name: str,
    key_prefix: str,
    key_hash: str,
    mcp_enabled: bool,
    expires_at: str,
) -> dict:
    """API-Key in julyve_enterprise.user_api_keys einfügen (Phase-2 Task 2.3).

    Klartext wird NIEMALS gespeichert — nur key_hash (SHA-256) + key_prefix
    (erste 12 Zeichen, UI-Anzeige). Returns das erzeugte Key-Dict.
    """
    if not _meta_schema_bereit:
        await init_enterprise_meta()
    con = await _meta_conn()
    try:
        row = await con.fetchrow(
            """
            INSERT INTO julyve_enterprise.user_api_keys
                (user_id, workspace_id, name, key_prefix, key_hash,
                 mcp_enabled, expires_at)
            VALUES ($1, $2::uuid, $3, $4, $5, $6, $7::timestamptz)
            RETURNING id::text AS id, name, key_prefix, mcp_enabled,
                      expires_at, created_at
            """,
            str(user_id), str(workspace_id), name, key_prefix, key_hash,
            bool(mcp_enabled), expires_at)
        if row is None:
            raise RuntimeError("API-Key-INSERT lieferte keine Zeile")
        d = dict(row)
        for feld in ("expires_at", "created_at"):
            v = d.get(feld)
            if hasattr(v, "isoformat"):
                d[feld] = v.isoformat().replace("+00:00", "Z")
        return d
    finally:
        await con.close()


async def close_pool() -> None:
    """Pool sauber schliessen (FastAPI-Shutdown)."""
    global _pool
    _schema_cache.clear()
    if _pool is not None:
        await _pool.close()
        _pool = None


# ------------------------------------------------------------------------------
# EU AI Act Compliance (Task t_b61098f8): Migration 0011 — Kern-Enum-Spalten
# ------------------------------------------------------------------------------

_AI_ACT_SQL = _SQL_DIR / "0011_eu_ai_act_compliance.sql"


async def init_ai_act_columns() -> dict:
    """Migration 0011 idempotent auf allen Data-Schemata ausführen.

    Adds ai_act_risk/ai_act_status/ai_act_in_scope/ai_act_fria_required/
    ai_act_fria_status (je TEXT) + 2 partielle Indizes auf architecture_nodes
    in julyve_enterprise UND allen julyve_ws_*-Schemata + Backfill aus
    properties (nur noch-NULL Spalten). Idempotent — der Startup-Hook ruft
    das bei jedem Boot auf; ein Fehler validiert die App nicht (best-effort,
    siehe main.py).
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_ai_act_columns: kein Pool — Migration 0011 nicht "
                       "ausgeführt.")
        return {"schemata": [], "gescheitert": []}
    sql = _AI_ACT_SQL.read_text(encoding="utf-8")

    async with pool.acquire() as conn:
        schema_rows = await conn.fetch(
            "SELECT nspname FROM pg_namespace "
            "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
            "ORDER BY nspname")
        schemata = [r["nspname"] for r in schema_rows]

    ok: list[str] = []
    gescheitert: list[dict] = []
    for schema in schemata:
        try:
            async with pool.acquire() as conn:
                # search_path scoped pro Schema (SET LOCAL — Pool-Connections
                # dürfen keinen dauerhaften Zustand erben): Skript referenziert
                # Tabellen unqualifiziert.
                async with conn.transaction():
                    await conn.execute(
                        f"SET LOCAL search_path TO {schema}, public")
                    await conn.execute(sql)
            ok.append(schema)
        except Exception as e:  # noqa: BLE001 — pro Schema isoliert
            logger.error("Migration 0011 fehlgeschlagen in %s: %s", schema, e)
            gescheitert.append({"schema": schema, "fehler": str(e)})
    logger.info("EU-AI-Act-Migration 0011 geprüft/erstellt auf %d Schemata "
                "(%d Fehler)", len(ok), len(gescheitert))
    return {"schemata": ok, "gescheitert": gescheitert}


# ------------------------------------------------------------------------------
# EU AI Act Triage-Meta (Task t_015bc73e): Migration 0016 — ai_act_meta JSONB
# ------------------------------------------------------------------------------

_AI_ACT_META_SQL = _SQL_DIR / "0016_ai_act_meta_triage.sql"


async def init_ai_act_meta_columns() -> dict:
    """Migration 0016 idempotent auf allen Data-Schemata ausführen.

    Fügt architecture_nodes.ai_act_meta (JSONB, NOT NULL DEFAULT '{}',
    GIN-Index) hinzu — Triage-Meta im Konzept-Vokabular (Konzept
    11_dashboard_konzept §4.2/§5.1). Läuft analog Migration 0011 auf
    julyve_enterprise + allen julyve_ws_*-Schemata (SET LOCAL search_path pro
    Schema, Transaktion pro Schema) und ist der Startup-Hook-Auflöser für NEUE
    Schemata — das Workspace-Schema-Template wird gezielt NICHT hierüber
    erweitert (0011-Muster: Migration deckt bestehende + neue Schemata ab).
    Best-effort Caller (Startup in main.py): Fehler dürfen die App nicht
    killen.
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_ai_act_meta_columns: kein Pool — Migration 0016 "
                       "nicht ausgeführt.")
        return {"schemata": [], "gescheitert": []}
    sql = _AI_ACT_META_SQL.read_text(encoding="utf-8")

    async with pool.acquire() as conn:
        schema_rows = await conn.fetch(
            "SELECT nspname FROM pg_namespace "
            "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
            "ORDER BY nspname")
        schemata = [r["nspname"] for r in schema_rows]

    ok: list[str] = []
    gescheitert: list[dict] = []
    for schema in schemata:
        try:
            async with pool.acquire() as conn:
                # search_path scoped pro Schema (SET LOCAL — Pool-Connections
                # dürfen keinen dauerhaften Zustand erben): Skript referenziert
                # Tabellen unqualifiziert.
                async with conn.transaction():
                    await conn.execute(
                        f"SET LOCAL search_path TO {schema}, public")
                    await conn.execute(sql)
            ok.append(schema)
        except Exception as e:  # noqa: BLE001 — pro Schema isoliert
            logger.error("Migration 0016 fehlgeschlagen in %s: %s", schema,
                         e)
            gescheitert.append({"schema": schema, "fehler": str(e)})
    logger.info("AI-Act-Triage-Meta-Migration 0016 geprüft/erstellt auf %d "
                "Schemata (%d Fehler)", len(ok), len(gescheitert))
    return {"schemata": ok, "gescheitert": gescheitert}


# ------------------------------------------------------------------------------
# B1-Fix: Workspace-Schema-Spalten-Sync (Migration 0017) — Schema-Drift heilen
# ------------------------------------------------------------------------------

_WS_SYNC_SQL = _SQL_DIR / "0017_workspace_column_sync.sql"


async def init_workspace_column_sync() -> dict:
    """Migration 0017 auf allen Data-Schemata ausführen (B1-Fix).

    Fügt eam.py-erwartete Feldspalten (business_criticality … ai_act_meta)
    idempotent (ADD COLUMN IF NOT EXISTS) auf julyve_enterprise + allen
    julyve_ws_*-Schemata hinzu. Root Cause B1: neu provisionierte Workspaces
    hatten nur das alte 28-Spalten-Template → alle /api/eam/*-Endpoints mit
    UndefinedColumnError (500). Hier als Startup-Sync; das Template selbst
    wurde ebenfalls erweitert. Best-effort Caller (Startup in main.py).
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_workspace_column_sync: kein Pool — Migration "
                       "0017 nicht ausgeführt.")
        return {"schemata": [], "gescheitert": []}
    sql = _WS_SYNC_SQL.read_text(encoding="utf-8")

    async with pool.acquire() as conn:
        schema_rows = await conn.fetch(
            "SELECT nspname FROM pg_namespace "
            "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
            "ORDER BY nspname")
        schemata = [r["nspname"] for r in schema_rows]

    ok: list[str] = []
    gescheitert: list[dict] = []
    for schema in schemata:
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await conn.execute(
                        f"SET LOCAL search_path TO {schema}, public")
                    await conn.execute(sql)
            ok.append(schema)
        except Exception as e:  # noqa: BLE001 — pro Schema isoliert
            logger.error("Migration 0017 fehlgeschlagen in %s: %s", schema, e)
            gescheitert.append({"schema": schema, "fehler": str(e)})
    logger.info("Workspace-Spalten-Sync (0017) auf %d Schemata geprüft "
                "(%d Fehler)", len(ok), len(gescheitert))
    return {"schemata": ok, "gescheitert": gescheitert}


# ------------------------------------------------------------------------------
# PII-Klassifikation (Task t_e90ffc76): Migration 0018 — pii_classification
# ------------------------------------------------------------------------------

_PII_SQL = _SQL_DIR / "0018_pii_classification.sql"


async def init_pii_classification() -> dict:
    """Migration 0018 idempotent auf allen Data-Schemata ausführen.

    Fügt architecture_nodes.pii_classification (VARCHAR(20), DEFAULT 'none',
    CHECK in none/personal/special_category) hinzu — Datenschutz-Klassifikation
    für den datenmodell-Knotentyp (Konzept v009, 02_eam_datenmodell.md
    §1.4.2). Läuft analog 0016/0017 auf julyve_enterprise + allen
    julyve_ws_*-Schemata (SET LOCAL search_path pro Schema, Transaktion pro
    Schema) bei jedem Boot (Startup-Hook in main.py) — frisch provisionierte
    Workspaces werden mit-geheilt. Best-effort Caller (Startup in main.py):
    Fehler dürfen die App nicht killen.
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_pii_classification: kein Pool — Migration 0018 "
                       "nicht ausgeführt.")
        return {"schemata": [], "gescheitert": []}
    sql = _PII_SQL.read_text(encoding="utf-8")

    async with pool.acquire() as conn:
        schema_rows = await conn.fetch(
            "SELECT nspname FROM pg_namespace "
            "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
            "ORDER BY nspname")
        schemata = [r["nspname"] for r in schema_rows]

    ok: list[str] = []
    gescheitert: list[dict] = []
    for schema in schemata:
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await conn.execute(
                        f"SET LOCAL search_path TO {schema}, public")
                    await conn.execute(sql)
            ok.append(schema)
        except Exception as e:  # noqa: BLE001 — pro Schema isoliert
            logger.error("Migration 0018 fehlgeschlagen in %s: %s", schema, e)
            gescheitert.append({"schema": schema, "fehler": str(e)})
    logger.info("PII-Klassifikations-Migration (0018) auf %d Schemata geprüft "
                "(%d Fehler)", len(ok), len(gescheitert))
    return {"schemata": ok, "gescheitert": gescheitert}


# ------------------------------------------------------------------------------
# DSGVO User-Pseudonymisierung (Task t_1017350e, 99_argon_review.md §4.2)
# ------------------------------------------------------------------------------

_GDPR_SQL = _SQL_DIR / "0007_gdpr_user_pseudonymization.sql"
_gdpr_objekte_bereit: bool | None = None


async def init_gdpr_objects() -> None:
    """gdpr_anonymize_user() + FK-RESTRICT-Härtung idempotent anlegen (Task §1/§2).

    Führt migrations/0007_gdpr_user_pseudonymization.sql aus (CREATE OR REPLACE,
    IF EXISTS-Guards). Kein-Op wenn kein Pool. Best-effort Caller (Startup
    Event in main.py): Fehler hier dürfen die App nicht killen.
    """
    global _gdpr_objekte_bereit
    pool = await get_pool()
    if pool is None:
        logger.warning("init_gdpr_objects: kein Pool — DSGVO-Funktion "
                       "nicht angelegt.")
        return
    try:
        await pool.execute(_GDPR_SQL.read_text(encoding="utf-8"))
        _gdpr_objekte_bereit = True
        logger.info("DSGVO-Objekte geprueft/erstellt (gdpr_anonymize_user, "
                    "FK-RESTRICT-Härtung)")
    except Exception as e:  # noqa: BLE001 — best-effort (Startup)
        _gdpr_objekte_bereit = False
        logger.error("init_gdpr_objects fehlgeschlagen: %s", e)
        raise


async def gdpr_user_anonymisieren_pg(user_id: str) -> dict | None:
    """User pseudonymisieren (DSGVO Art. 17/Art. 4 Nr. 5) statt physisch löschen.

    Pseudonymwerte werden VERSCHLUESSELT geschrieben (Migration 0020):
    Name -> 'Ehemaliger Nutzer #<id8>', Email -> 'deleted_<id8>@anonymized.local'
    als AES-256-GCM-Envelope (user_pii/KMS-KEK) + passender Blind-Index;
    passwort_hash/verify_token -> NULL, verified -> FALSE. Die ID bleibt —
    alle Referenzen (Revisions-Historie, Ownership, Subscriptions, Memberships)
    bleiben intakt (IDW PS 330 / SOX). Die Legacy-Stored-Function
    gdpr_anonymize_user wird best-effort nachgezogen (leert die Auth-Spalten,
    schema-behuext via search_path).

    Wirft RuntimeError, wenn kein Pool; asyncpg exceptions (u.a. P0002 bei
    unbekanntem User) propagieren an den Caller (Endpoint → 404).
    """
    pool = await get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfügbar (DSGVO)")
    from . import user_pii  # KEK kommt aus dem Filesystem-KMS, nie aus SQL
    async with pool.acquire() as con:
        row = await con.fetchrow(
            f"""SELECT id, email_encrypted, name_encrypted
                  FROM {_USERS_TABLE_REF} WHERE id = $1""",
            str(user_id))
        if row is None:
            return None
        # Vorher-Werte entschlüsseln (für den Audit-Log-Eintrag des Callers);
        # nicht lesbare Envelopes (Crypto-Shredding) liefern bewusst leere
        # Werte statt zu crashen — nach Art. 17 ist das PII ohnehin weg.
        try:
            email_alt = (user_pii.decrypt_pii(row["email_encrypted"])
                         if row["email_encrypted"] else "")
            name_alt = (user_pii.decrypt_pii(row["name_encrypted"])
                        if row["name_encrypted"] else "")
        except Exception:  # noqa: BLE001 — PII unlesbar bleibt unlesbar
            email_alt, name_alt = "", ""
        pid8 = str(user_id)[:8]
        pseudonym = user_pii.encrypt_user_fields(
            f"deleted_{pid8}@anonymized.local",
            f"Ehemaliger Nutzer #{pid8}")
        await con.execute(
            f"UPDATE {_USERS_TABLE_REF} SET email_encrypted = $2, "
            "email_bidx = $3, name_encrypted = $4, passwort_hash = NULL, "
            "verified = FALSE, verify_token = NULL WHERE id = $1",
            str(user_id), pseudonym["email_encrypted"],
            pseudonym["email_bidx"], pseudonym["name_encrypted"])
        # Die Legacy-Stored-Function gdpr_anonymize_user wird bewusst NICHT
        # mehr aufgerufen: asyncpg-Client-Cache haengt Statement-Definitionen
        # an (Schema-Drift), und die App-Schicht Schreibt jetzt ALLE
        # spalten (inkl. verschluesselter Pseudonyme) selbst — authority oben.
    return {"id": str(user_id), "email": email_alt, "name": name_alt}


async def gdpr_ownership_zaehlen(user_id: str) -> int:
    """Zahl der Knoten, in denen der User eine der 4 Owner-Rollen innehat.

    Zählt über ALLE Workspaces (Meta-Registry-Query gegen das Shared-Schema —
    nicht-migrierte Workspaces liegen dort; migrierte werden von Phase 2 des
    Multi-Tenant-Umzugs erfasst). Genutzt für die Ownership-Warnung beim
    Workspace-Member-Entfernen (Task §4).
    """
    pool = await get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfügbar (DSGVO)")
    return int(await pool.fetchval(
        """
        SELECT count(DISTINCT (n.workspace_id, n.id))
          FROM julyve_enterprise.architecture_nodes n
         WHERE n.deleted_at IS NULL
           AND ($1::text = ANY(ARRAY[
               CASE WHEN n.business_owner_id IS NOT NULL
                    THEN n.business_owner_id::text END,
               CASE WHEN n.data_owner_id IS NOT NULL
                    THEN n.data_owner_id::text END,
               CASE WHEN n.it_owner_id IS NOT NULL
                    THEN n.it_owner_id::text END,
               CASE WHEN n.ai_owner_id IS NOT NULL
                    THEN n.ai_owner_id::text END]))
        """,
        str(user_id)))


# ------------------------------------------------------------------------------
# Zero-Trust Agentic Mutation Gate — proposed_node_changes (Task t_1f7b0875,
# Argon-Fix #3: Audit-Spur fuer Agent-Mutationen an APPROVED Fact Sheets)
# ------------------------------------------------------------------------------

_PNC_SQL = _SQL_DIR / "0008_proposed_node_changes.sql"


async def init_proposed_node_changes() -> None:
    """proposed_node_changes (Migration 0008) idempotent anlegen.

    Best-effort Caller (Startup-Event in main.py): Fehler dürfen die App
    nicht killen — das Gate liefert dann nur die Audit-Zeile nicht mit
    (Knoten-Draft bleibt voll funktionsfähig, Bridge-Flow unangetastet).
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_proposed_node_changes: kein Pool — "
                       "Audit-Tabelle nicht angelegt.")
        return
    try:
        await pool.execute(_PNC_SQL.read_text(encoding="utf-8"))
        logger.info("Zero-Trust-Gate-Audit-Tabelle geprueft/erstellt "
                    "(proposed_node_changes, Migration 0008)")
    except Exception as e:  # noqa: BLE001 — best-effort (Startup)
        logger.error("init_proposed_node_changes fehlgeschlagen: %s", e)
        raise

# ------------------------------------------------------------------------------
# Kanban-Orchestrierung (Konzept 10_kanban_deployment_overall.md, Teil 1)
# Migration 0012: eam_kanban_tasks, eam_task_touched_nodes, eam_task_dependencies,
#                 eam_pipeline_approvals + SoD-Trigger + Auto-Unblock-Trigger
# ------------------------------------------------------------------------------

_KANBAN_SQL = _SQL_DIR / "0012_kanban_orchestration.sql"


async def init_kanban_tables() -> None:
    """Migration 0012 idempotent anlegen (Kanban-Orchestrierungs-Tabellen).

    Best-effort Caller (Startup-Event in main.py): Fehler dürfen die App
    nicht killen — die Kanban-Endpoints melden 501 wie bei fehlendem Pool.
    Verwendet DO $$ BEGIN ... EXCEPTION Muster für Enums und CREATE TABLE IF NOT EXISTS
    für Tabellen (idempotent).
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_kanban_tables: kein Pool — Kanban-Tabellen "
                       "nicht angelegt.")
        return
    try:
        await pool.execute(_KANBAN_SQL.read_text(encoding="utf-8"))
        logger.info("Kanban-Orchestrierungs-Tabellen geprueft/erstellt "
                    "(Migration 0012)")
    except Exception as e:  # noqa: BLE001 — best-effort (Startup)
        # Duplicate type errors are expected on retry — tables are already there
        if "duplicate key" in str(e) or "already exists" in str(e):
            logger.info("Kanban-Tabellen bereits vorhanden (Migration 0012)")
        else:
            logger.error("init_kanban_tables fehlgeschlagen: %s", e)
            raise


# ------------------------------------------------------------------------------
# IPD-Projektdemand (Migration 0022, Konzept ipd_projektdemand_workflow.md):
# node_type='Projekt' (25. Typ, LAYER_1_EAM, Lifecycle-Klasse C) — ENUM-Wert,
# chk_layer_type_consistency + Lifecycle-Trigger-Funktion auf allen Schemata.
# ------------------------------------------------------------------------------

_IPD_SQL = _SQL_DIR / "0022_ipd_projekt.sql"
_IPD_ENUM_STMT = ("ALTER TYPE julyve_enterprise.canonical_node_type "
                  "ADD VALUE IF NOT EXISTS 'Projekt' AFTER 'Project'")


async def init_ipd_projekt() -> dict:
    """Migration 0022 idempotent ausfuehren (IPD-Projektdemand, node 'Projekt').

    Schritt 1: ALTER TYPE ADD VALUE 'Projekt' — bewusst AUSSERHALB einer
    Transaction (PG 12+ erlaubt ALTER TYPE ADD VALUE im Transaction-Block,
    aber der neue Wert ist innerhalb desselben Transaktions-Blocks noch
    NICHT nutzbar — der Constraint-Rebuild in Schritt 2 referenziert ihn).
    Schritt 2: Rest-SQL (chk_layer_type_consistency + Lifecycle-Trigger +
    Hilfsfunktion) als ein Transaction-Block auf allen Schemata.

    Best-effort (Startup): Fehler duerfen die App nicht killen.
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_ipd_projekt: kein Pool — IPD-Projektdemand-"
                       "Migration 0022 nicht ausgefuehrt.")
        return {"ausgefuehrt": False, "grund": "kein Pool"}
    try:
        async with pool.acquire() as conn:
            try:
                await conn.execute(_IPD_ENUM_STMT)
                logger.info("canonical_node_type um 'Projekt' erweitert (0022)")
            except Exception as e:  # noqa: BLE001 — idempotent-Start
                if "already exists" not in str(e) and "duplicate" not in str(e):
                    logger.warning("init_ipd_projekt ENUM-ALTER: %s", e)
            if _IPD_SQL.is_file():
                voll_sql = _IPD_SQL.read_text(encoding="utf-8")
                marker = "ADD VALUE IF NOT EXISTS 'Projekt' AFTER 'Project';"
                if marker in voll_sql:
                    rest = voll_sql.split(marker, 1)[1]
                    async with conn.transaction():
                        await conn.execute(rest)
                    logger.info("IPD-Projektdemand-Migration 0022 geprueft "
                                "(chk-Layer-Constraint + Lifecycle-Trigger)")
                else:
                    logger.warning("init_ipd_projekt: Marker in 0022-SQL "
                                   "nicht gefunden — Constraint-Teil uebersprungen.")
        return {"ausgefuehrt": True}
    except Exception as e:  # noqa: BLE001 — best-effort (Startup)
        logger.error("init_ipd_projekt fehlgeschlagen: %s", e)
        return {"ausgefuehrt": False, "grund": str(e)}


# ------------------------------------------------------------------------------
# DeploymentInstance (24. Knoten-Typ, Konzept 10_kanban_deployment_overall.md Teil 2)
# Migration 0013: Layer-Constraint, Lifecycle-Class, JSONB-Validierung, Edge-Typen,
#                 Closed-Loop-Trigger, Migration bestehender Edges
# ------------------------------------------------------------------------------

_DEPLOY_SQL = _SQL_DIR / "0013_deployment_instance.sql"


async def init_deployment_instance() -> dict:
    """Migration 0013 idempotent auf allen Data-Schemata ausführen.

    Aktualisiert Layer- und Lifecycle-Constraints, registriert 5 neue Edge-Typen,
    erstellt den Closed-Loop-Trigger und migriert bestehende
    relApplicationToRunEnvironment-Edges zu impliziten DeploymentInstances.

    Schritt 1: ALTER TYPE ADD VALUE 'DeploymentInstance' (außerhalb Transaction,
    da PG ALTER TYPE ADD VALUE nicht in einer Transaction mit DDL laufen kann).
    Schritt 2: Restliches SQL pro Schema mit SET LOCAL search_path.
    """
    pool = await get_pool()
    if pool is None:
        logger.warning("init_deployment_instance: kein Pool — "
                       "DeploymentInstance-Migration nicht ausgeführt.")
        return {"schemata": [], "gescheitert": []}

    # Schritt 1: ALTER TYPE — außerhalb Transaction (PG kann ALTER TYPE ADD VALUE
    # nicht in einer Transaction mit DDL ausführen)
    try:
        async with pool.acquire() as conn:
            # DeploymentInstance zum canonical_node_type Enum hinzufügen
            exists = await conn.fetchval(
                "SELECT 1 FROM pg_enum e "
                "JOIN pg_type t ON e.enumtypid = t.oid "
                "JOIN pg_namespace n ON t.typnamespace = n.oid "
                "WHERE t.typname = 'canonical_node_type' "
                "AND n.nspname = 'julyve_enterprise' "
                "AND e.enumlabel = 'DeploymentInstance'")
            if not exists:
                await conn.execute(
                    "ALTER TYPE julyve_enterprise.canonical_node_type "
                    "ADD VALUE 'DeploymentInstance' AFTER 'RunEnvironment'")
                logger.info("canonical_node_type um DeploymentInstance erweitert")
            # ARTIFACT_BUILT zum lifecycle_state Enum hinzufügen (Build-Once, Promote-Many)
            artifact_exists = await conn.fetchval(
                "SELECT 1 FROM pg_enum e "
                "JOIN pg_type t ON e.enumtypid = t.oid "
                "JOIN pg_namespace n ON t.typnamespace = n.oid "
                "WHERE t.typname = 'lifecycle_state' "
                "AND n.nspname = 'julyve_enterprise' "
                "AND e.enumlabel = 'ARTIFACT_BUILT'")
            if not artifact_exists:
                await conn.execute(
                    "ALTER TYPE julyve_enterprise.lifecycle_state "
                    "ADD VALUE 'ARTIFACT_BUILT' AFTER 'TEST_PASSED'")
                logger.info("lifecycle_state um ARTIFACT_BUILT erweitert")
    except Exception as e:
        if "already exists" in str(e) or "duplicate" in str(e):
            logger.info("Enum-Werte bereits vorhanden (DeploymentInstance/ARTIFACT_BUILT)")
        else:
            logger.error("ALTER TYPE fehlgeschlagen: %s", e)

    # Schritt 2: Restliches SQL pro Schema
    sql = _DEPLOY_SQL.read_text(encoding="utf-8")
    # Remove the ALTER TYPE DO block from the SQL since we did it separately
    sql = sql.replace("""-- 0. canonical_node_type Enum um DeploymentInstance erweitern
--    ALTER TYPE ADD VALUE kann nicht in einer Transaction mit anderen Statements laufen
--    → als separates Statement ausführen (asyncpg führt DO-Blöcke separat aus)
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_enum e 
        JOIN pg_type t ON e.enumtypid = t.oid 
        JOIN pg_namespace n ON t.typnamespace = n.oid
        WHERE t.typname = 'canonical_node_type' 
        AND n.nspname = 'julyve_enterprise'
        AND e.enumlabel = 'DeploymentInstance'
    ) THEN
        ALTER TYPE julyve_enterprise.canonical_node_type ADD VALUE 'DeploymentInstance' AFTER 'RunEnvironment';
    END IF;
END $$;

""", "")

    async with pool.acquire() as conn:
        schema_rows = await conn.fetch(
            "SELECT nspname FROM pg_namespace "
            "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
            "ORDER BY nspname")
        schemata = [r["nspname"] for r in schema_rows]

    ok: list[str] = []
    gescheitert: list[dict] = []
    for schema in schemata:
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await conn.execute(
                        f"SET LOCAL search_path TO {schema}, public")
                    await conn.execute(sql)
            ok.append(schema)
        except Exception as e:  # noqa: BLE001 — pro Schema isoliert
            if "duplicate" in str(e) or "already exists" in str(e):
                ok.append(schema)  # Expected on retry
            else:
                logger.error("Migration 0013 fehlgeschlagen in %s: %s", schema, e)
                gescheitert.append({"schema": schema, "fehler": str(e)})
    logger.info("DeploymentInstance-Migration 0013 geprueft/erstellt auf %d "
                "Schemata (%d Fehler)", len(ok), len(gescheitert))
    return {"schemata": ok, "gescheitert": gescheitert}
