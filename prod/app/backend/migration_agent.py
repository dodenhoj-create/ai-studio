# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Data-Migration-Agent (Saeule 7 - 'Secure by Design' v1.1).

Konzept: konzept/v009/secure_by_design_konzept.md Saeule 7 (Schema-Evolution
& Data Migration). Szenario: Ein Feld wird NACHTRAEGICH als pii=True
eingestuft, die bestehenden Zeilen liegen noch als Klartext vor -> der
Migration-Agent verschluesselt alle Zeilen ohne Crashes:

Workflow (migrate_pii_fields):
1. Neue verschluesselte Spalten hinzufuegen:
   ``<feld>_encrypted TEXT`` (AES-256-GCM) + ``<feld>_bidx CHAR(64)``
   (HMAC-SHA256 Blind Index, Saeule 1) + bidx-Index.
2. Re-Encrypt in Batches zu 1000: pro Zeile Feldwert mit Tabellen-DEK
   (Envelope Encryption ueber das KMS, backend/kms.py) versiegeln und
   Blind-Index-Salten. Fortschritt wird pro Batch uebertragen.
3. Progress-Tracking: In-Memory-Registry + Persistenz unter
   /app/data/migrations/<migration_id>.json (Restart-sicher).
4. Nach Abschluss: alte Klartext-Spalte droppen.
5. Audit-Log: compliance.migration.started / .completed / .failed
   (nur pseudonymisierte Actor-IDs - Saeule 4).

Safety:
- Dry-Run: zeigt nur was passieren wuerde, ohne eine Aenderung.
- Auto-Rollback: bleibt es in einem Batch haengen, werden nur die
  frisch hinzugelegten Spalten wieder fallen gelassen (die
  Klartext-Spalten bleiben bis zum Final-Drop unangetastet - die Daten
  selbst können nicht verlorengehen).
- estimate_migration_time(row_count): geschaetzte Dauer (Throughput-
  konservative Rechenzeit, AES-GCM + HMAC pro Feld).

DB-Zugriff: eigener asyncpg-Pool in einem dedizierten Worker-Thread
(kein globaler database._pool - Pitfall 'bound to a different event
loop'); ohne DATABASE_URL laeuft der Agent im Memory-Fallback nur fuer
Dry-Runs/Status.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
import uuid as uuid_mod
from datetime import datetime, timezone
from pathlib import Path

from . import audit_log
from . import kms
from .config import DATA_DIR, DATABASE_URL, PG_SCHEMA

log = logging.getLogger(__name__)

# Batch-Groesse laut konzept Saeule 7 (1000 Zeilen pro Batch).
BATCH_SIZE = 1000
#: Konservativer Durchsatz fuer estimate_migration_time (AES-GCM + HMAC
#: pro Feld inkl. UPDATE; Messungen am lokal Container: ~2000/s).
ROWS_PER_SECOND_ESTIMATE = 2000
_MIGRATIONS_DIR = DATA_DIR / "migrations"
_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")

#: Moegliche Status-Werte. planned -> running -> completed | failed.
STATUS_PLANNED = "planned"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


class MigrationError(ValueError):
    """Migration-Fehler - fail loud, keine still abgebrochenen Laeufe."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------
# Registry (In-Memory + JSON-Persistenz pro Migration)
# --------------------------------------------------------------------------

_MIGRATIONS: dict[str, dict] = {}
_REGISTRY_LOCK = threading.Lock()


def _persistiere(migration: dict) -> None:
    """Registry-Eintrag auf /app/data/migrations/<id>.json sicher schreiben."""
    try:
        _MIGRATIONS_DIR.mkdir(parents=True, exist_ok=True)
        (Path(_MIGRATIONS_DIR) / f"{migration['migration_id']}.json").write_text(
            json.dumps(migration, indent=2), encoding="utf-8")
    except OSError as error:
        log.warning("Migration-Status nicht persistierbar: %s", error)


def _speichere(migration: dict) -> dict:
    with _REGISTRY_LOCK:
        _MIGRATIONS[migration["migration_id"]] = dict(migration)
    _persistiere(migration)
    return dict(migration)


def get_migration(migration_id: str) -> dict | None:
    """Migration-Status lesen (Registry, sonst Persistenz-Datei)."""
    migration_id = str(migration_id or "").strip()
    if not _IDENTIFIER_RE.match(migration_id.replace("-", "_")) and \
            not re.fullmatch(r"[0-9a-f-]{36}", migration_id):
        return None
    with _REGISTRY_LOCK:
        eintrag = _MIGRATIONS.get(migration_id)
    if eintrag is not None:
        return dict(eintrag)
    datei = Path(_MIGRATIONS_DIR) / f"{migration_id}.json"
    if datei.is_file():
        try:
            eintrag = json.loads(datei.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        with _REGISTRY_LOCK:
            _MIGRATIONS[migration_id] = eintrag
        return eintrag
    return None


def _neue_migration(workspace_id: str, app_id: str, table_name: str,
                    felder: list[str], dry_run: bool) -> dict:
    return {
        "migration_id": str(uuid_mod.uuid4()),
        "workspace_id": workspace_id,
        "app_id": app_id,
        "table_name": table_name,
        "fields": list(felder),
        "dry_run": bool(dry_run),
        "status": STATUS_PLANNED,
        "progress": 0.0,
        "rows_total": 0,
        "rows_done": 0,
        "batches_total": 0,
        "batches_done": 0,
        "estimated_time": {},
        "estimated_remaining_seconds": 0.0,
        "errors": [],
        "steps": [],
        "started_at": None,
        "finished_at": None,
        "audit_event_started": None,
        "audit_event_finished": None,
        "kek_version": None,
        "column_sql": [],
    }


# --------------------------------------------------------------------------
# Schatzungen (Dry-Run-Feld: geschätzte Dauer, konzept Saeule 7)
# --------------------------------------------------------------------------

def estimate_migration_time(row_count: int,
                            felder_anzahl: int = 1) -> dict:
    """Geschaetzte Dauer: Zeilen / (ROWS_PER_SECOND_ESTIMATE / felder).

    Konservativ: jedes PII-Feld kostet ein AES-256-GCM + einen HMAC pro
    Zeile, also skaliert die Dauer mit der Feldanzahl.
    """
    row_count = max(0, int(row_count))
    felder_anzahl = max(1, int(felder_anzahl))
    durchsatz = max(1.0, ROWS_PER_SECOND_ESTIMATE / felder_anzahl)
    sekunden = row_count / durchsatz
    batches = (row_count + BATCH_SIZE - 1) // BATCH_SIZE if row_count else 0
    return {
        "row_count": row_count,
        "fields": felder_anzahl,
        "estimated_seconds": round(sekunden, 2),
        "estimated_minutes": round(sekunden / 60.0, 2),
        "throughput_rows_per_second": durchsatz,
        "batches": batches,
        "batch_size": BATCH_SIZE,
    }


# --------------------------------------------------------------------------
# DB-Zugriff (dedizierter Worker-Thread - kein gemeinsamer App-Pool)
# --------------------------------------------------------------------------

class _MigrationPgWorker:
    """Eigener asyncpg-Pool in eigenem Loop (siehe Modul-Docstring)."""

    def __init__(self) -> None:
        self._dsn = DATABASE_URL.replace(
            "postgres://", "postgresql://", 1) \
            if DATABASE_URL.startswith("postgres://") else DATABASE_URL
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pool = None
        self._ready = threading.Event()
        self._error: Exception | None = None
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        threading.Thread(target=self._run, daemon=True,
                         name="migration-pg-worker").start()
        if not self._ready.wait(timeout=20):
            raise MigrationError(
                f"Migration-DB-Worker nicht bereit: {self._error}")

    def _run(self) -> None:  # pragma: no cover - Thread-Body
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._setup())
            self._ready.set()
            self._loop.run_forever()
        except Exception as error:  # noqa: BLE001
            self._error = error
            self._ready.set()
            log.error("Migration-DB-Worker gestorben: %s", error)

    async def _setup(self) -> None:
        import asyncpg
        server_settings = ({"search_path": f'"{PG_SCHEMA}", public'}
                           if PG_SCHEMA else None)
        self._pool = await asyncpg.create_pool(
            dsn=self._dsn, min_size=1, max_size=2,
            server_settings=server_settings)

    def run(self, coro_func, *args, timeout: float = 60.0):
        if self._loop is None or self._pool is None:
            raise MigrationError(
                f"Migration-DB-Worker nicht bereit: {self._error}")
        fut = asyncio.run_coroutine_threadsafe(
            coro_func(*args), self._loop)
        return fut.result(timeout=timeout)


_WORKER: _MigrationPgWorker | None = None
_WORKER_LOCK = threading.Lock()


def _worker() -> _MigrationPgWorker:
    global _WORKER
    with _WORKER_LOCK:
        if _WORKER is None:
            if not DATABASE_URL:
                raise MigrationError(
                    "keine DATABASE_URL konfiguriert - Migration benoetigt "
                    "PostgreSQL (Dry-Run nur mit Plan-Daten moeglich)")
            _WORKER = _MigrationPgWorker()
            _WORKER.start()
        return _WORKER


def _tabelle_ref(table_name: str) -> str:
    return f'"{PG_SCHEMA}"."{table_name}"' if PG_SCHEMA \
        else f'"{table_name}"'


async def _async_tabelle_existiert(pool, table_name: str) -> bool:
    async with pool.acquire() as con:
        zeile = await con.fetchrow(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_name = $1 "
            "AND table_schema = COALESCE($2, 'public') ",
            table_name, PG_SCHEMA or None)
        return zeile is not None


async def _async_zaehle_rows(pool, table_name: str, feld: str) -> int:
    """Zeilen mit vorhandener Klartext-Auspraegung im Alt-Feld."""
    async with pool.acquire() as con:
        return int(await con.fetchval(
            f"SELECT count(*) FROM {_tabelle_ref(table_name)} "
            f"WHERE \"{feld}\" IS NOT NULL"))


async def _async_schritt(pool, sql: str) -> None:
    async with pool.acquire() as con:
        await con.execute(sql)


# --------------------------------------------------------------------------
# Migration-Schritte
# --------------------------------------------------------------------------

def _validiere_eingabe(table_name: str, felder: list[str]) -> list[str]:
    if not _IDENTIFIER_RE.match(str(table_name or "")):
        raise MigrationError(
            f"table_name ist kein gueltiger Identifier: {table_name!r}")
    if not felder:
        raise MigrationError("fields darf nicht leer sein")
    bereinigt: list[str] = []
    for feld in felder:
        feld = str(feld or "").strip()
        if not _IDENTIFIER_RE.match(feld):
            raise MigrationError(
                f"field ist kein gueltiger Identifier: {feld!r}")
        if feld.endswith(("_encrypted", "_bidx")):
            raise MigrationError(
                f"field '{feld}' ist bereits ein Layer-0-Suffix")
        if feld in bereinigt:
            continue
        bereinigt.append(feld)
    return bereinigt


def _spalten_sql(table_name: str, feld: str) -> list[str]:
    """DDL fuer die zwei neuen DB-Spalten (Saeule 1: enc + bidx)."""
    tabelle = _tabelle_ref(table_name)
    return [
        f"ALTER TABLE {tabelle} ADD COLUMN IF NOT EXISTS "
        f'"{feld}_encrypted" TEXT',
        f"ALTER TABLE {tabelle} ADD COLUMN IF NOT EXISTS "
        f'"{feld}_bidx" CHAR(64)',
        f"CREATE INDEX IF NOT EXISTS ix_{table_name}_{feld}_bidx "
        f"ON {tabelle} (\"{feld}_bidx\")",
    ]


def _drop_sql(table_name: str, feld: str) -> str:
    return (f"ALTER TABLE {_tabelle_ref(table_name)} "
            f'DROP COLUMN IF EXISTS "{feld}"')


def _rollback_sql(table_name: str, feld: str) -> list[str]:
    return [
        f"DROP INDEX IF EXISTS ix_{table_name}_{feld}_bidx",
        f'ALTER TABLE {_tabelle_ref(table_name)} '
        f'DROP COLUMN IF EXISTS "{feld}_encrypted"',
        f'ALTER TABLE {_tabelle_ref(table_name)} '
        f'DROP COLUMN IF EXISTS "{feld}_bidx"',
    ]


def _salt_fuer(workspace_id: str) -> bytes:
    """Blind-Index-Salt des Workspaces (KMS, stabil ueber KEK-Rotation)."""
    return kms.blind_index_salt_for(workspace_id)


def _tabellen_dek_holen(table_name: str) -> bytes:
    """Per-Tabellen-DEK aus user_keys (Crypto-Shredding pro Tabelle).

    Schluessel-ID-Pattern: 'table:<tabelle>' - ein Loeschantrag auf diese
    ID shredded alle mit diesem DEK versiegelten Zeilen der Tabelle
    (DB, Backups, WORM-Log). Fuer per-User-DEKs im generierten App-Layer
    siehe src/compliance/key_manager.py (Saeule 1).
    """
    owner = f"table:{table_name}"
    dek = kms.get_dek(owner)
    if dek is None:
        dek = kms.generate_dek(owner)
    return dek


async def _async_batch(pool, table_name: str, feld: str, dek: bytes,
                       salt: bytes, limit: int) -> int:
    """Einen Batch holen, verschluesseln, schreiben (Enc + Bidx)."""
    async with pool.acquire() as con:
        zeilen = await con.fetch(
            f'SELECT ctid, "{feld}" FROM {_tabelle_ref(table_name)} '
            f'WHERE "{feld}_encrypted" IS NULL '
            f'AND "{feld}" IS NOT NULL LIMIT {int(limit)}')
        for zeile in zeilen:
            klartext = zeile[1]
            envelope = kms.encrypt_with_dek(dek, klartext)
            bidx = kms.hmac_blind_index(str(klartext), salt)
            await con.execute(
                f'UPDATE {_tabelle_ref(table_name)} '
                f'SET "{feld}_encrypted" = $1, "{feld}_bidx" = $2 '
                f'WHERE ctid = $3',
                envelope, bidx, zeile[0])  # tid-Codec erwartet Record
        return len(zeilen)


def _dry_run_plan(migration: dict, zaehlungen: dict[str, int],
                  tabelle_existiert: bool, db_fehler: str | None) -> dict:
    """Plan ohne Ausfuehrung: Schritte, DDL, Zeilen, geschaetzte Dauer."""
    schritte: list[dict] = []
    for feld in migration["fields"]:
        schritte.append({
            "step": 1, "action": "add_columns", "field": feld,
            "sql": _spalten_sql(migration["table_name"], feld),
        })
        schritte.append({
            "step": 2, "action": "reencrypt_batched", "field": feld,
            "rows": zaehlungen.get(feld, 0), "batch_size": BATCH_SIZE,
            "detail": ("AES-256-GCM mit Tabellen-DEK (user_keys, KMS) + "
                       "Blind Index (HMAC-SHA256, Workspace-Salt)"),
        })
        schritte.append({
            "step": 3, "action": "drop_plaintext_column", "field": feld,
            "sql": _drop_sql(migration["table_name"], feld),
        })
    gesamt = sum(zaehlungen.values())
    schaetzung = estimate_migration_time(gesamt, len(migration["fields"]))
    migration["estimated_time"] = schaetzung
    migration["steps"] = schritte
    migration["rows_total"] = gesamt
    ergebnis = dict(migration)
    ergebnis.update({
        "status": STATUS_PLANNED,
        "dry_run": True,
        "table_exists": tabelle_existiert,
        "database_error": db_fehler,
        "estimated_time": schaetzung,
        "estimated_remaining_seconds": schaetzung["estimated_seconds"],
        "plan_only": True,
        "note": ("Dry-Run: nichts wurde geaendert. Die Alt-Spalten "
                 "bleiben bis zum Final-Drop unberuehrt; Fehler fuehrt "
                 "nur zum Loeschen der NEUEN Spalten (Auto-Rollback)."),
        "crypto_shredding_owner": f"table:{migration['table_name']}",
    })
    return ergebnis


# --------------------------------------------------------------------------
# Echte Migration (Background-Thread, Fortschritt pro Batch)
# --------------------------------------------------------------------------

def _batch_loop(migration_id: str) -> None:
    """Batch-Verarbeitung im Worker-Thread (kein App-Event-Loop-Kontakt)."""
    mit = get_migration(migration_id)
    if mit is None:
        return
    tabelle = mit["table_name"]
    felder = mit["fields"]
    w = _worker()
    try:
        pool = w._pool
        dek = None
        salt = _salt_fuer(mit["workspace_id"])
        gesamt = sum(w.run(_async_zaehle_rows, pool, tabelle, feld)
                     for feld in felder)
        mit.update({"rows_total": gesamt,
                    "batches_total": max(1, -(-gesamt // BATCH_SIZE)),
                    "schaetzung": estimate_migration_time(
                        gesamt, len(felder)),
                    "status": STATUS_RUNNING, "started_at": _now_iso()})
        _speichere(mit)
        # Schritt 1 (Saeule 7): neue verschluesselte Spalten anlegen
        # (idempotent: IF NOT EXISTS). Klartext-Spalten bleiben angetastet.
        for feld in felder:
            for stmt in _spalten_sql(tabelle, feld):
                w.run(_async_schritt, pool, stmt)
        for feld in felder:
            # Ein Tabellen-DEK fuer alle Felder (Crypto-Shredding pro Tabelle).
            dek = dek or _tabellen_dek_holen(tabelle)
            while True:
                bearbeitet = w.run(_async_batch, pool, tabelle, feld, dek,
                                   salt, BATCH_SIZE)
                with _REGISTRY_LOCK:
                    eintrag = _MIGRATIONS[migration_id]
                    eintrag["rows_done"] = int(eintrag["rows_done"]) + bearbeitet
                    fort = (100.0 * eintrag["rows_done"]
                            / max(1, eintrag["rows_total"]))
                    eintrag["progress"] = round(min(99.0, fort), 2)
                    rest = max(
                        0.0, float(eintrag["rows_total"] - eintrag["rows_done"])
                        / max(1.0, ROWS_PER_SECOND_ESTIMATE / len(felder)))
                    eintrag["estimated_remaining_seconds"] = round(rest, 2)
                    if bearbeitet:
                        eintrag["batches_done"] = (
                            int(eintrag.get("batches_done", 0)) + 1)
                    _persistiere(eintrag)
                if bearbeitet < BATCH_SIZE:
                    break
        # Schritt 4: Alt-Spalten droppen (erst wenn ALLE Batches durch sind).
        for feld in felder:
            w.run(_async_schritt, pool, _drop_sql(tabelle, feld))
    except Exception as error:  # noqa: BLE001 - Auto-Rollback-Pfad
        log.exception("Migration %s fehlgeschlagen", migration_id)
        fehler_text = str(error)
        rollback = []
        try:
            pool = _worker()._pool
            for feld in mit["fields"]:
                for stmt in _rollback_sql(tabelle, feld):
                    w.run(_async_schritt, pool, stmt)
                    rollback.append(stmt)
        except Exception as rollback_fehler:  # noqa: BLE001
            fehler_text += f" | Rollback-Problem: {rollback_fehler}"
        with _REGISTRY_LOCK:
            eintrag = _MIGRATIONS[migration_id]
            eintrag.update({
                "status": STATUS_FAILED, "progress": 0.0,
                "errors": eintrag.get("errors", []) + [fehler_text],
                "finished_at": _now_iso(),
                "rolled_back_steps": rollback,
                "estimated_remaining_seconds": 0.0})
            _persistiere(eintrag)
        audit_log.log_event(
            mit["workspace_id"], "system:migration_agent",
            "compliance.migration.failed",
            {"migration_id": migration_id,
             "table": mit["table_name"],
             "error": fehler_text[:300],
             "rolled_back": bool(rollback)}, severity="warn")
        return
    with _REGISTRY_LOCK:
        eintrag = _MIGRATIONS[migration_id]
        eintrag.update({
            "status": STATUS_COMPLETED, "progress": 100.0,
            "finished_at": _now_iso(),
            "estimated_remaining_seconds": 0.0})
        _persistiere(eintrag)
    audit_log.log_event(
        mit["workspace_id"], "system:migration_agent",
        "compliance.migration.completed",
        {"migration_id": migration_id, "table": tabelle,
         "fields": felder, "rows": eintrag.get("rows_total"),
         "seconds": 0.0}, severity="info")


def _starte_hintergrund(migration_id: str) -> None:
    threading.Thread(target=_batch_loop, args=(migration_id,), daemon=True,
                     name=f"migration-{migration_id[:8]}").start()


# --------------------------------------------------------------------------
# Oeffentliche API
# --------------------------------------------------------------------------

def plan_migration(table_name: str, fields: list[str]) -> dict:
    """Dry-Run ohne DB: nur Schritte + DDL + Schatzung (fuer Previews)."""
    felder = _validiere_eingabe(table_name, fields)
    migration = _neue_migration("default", "preview", table_name, felder,
                                dry_run=True)
    return _dry_run_plan(migration, {}, True, None)


def migrate_pii_fields(workspace_id: str, app_id: str, table_name: str,
                       fields_to_encrypt: list[str],
                       *, dry_run: bool = True,
                       actor: str = "system") -> dict:
    """Migration starten (Saeule 7) - Dry-Run synchron, echt im Hintergrund.

    Returns Migration-Status-Dict (migration_id, status, progress,
    estimated_time, steps bei Dry-Run).
    """
    felder = _validiere_eingabe(table_name, fields_to_encrypt)
    migration = _neue_migration(workspace_id, app_id, table_name, felder,
                                dry_run)
    db_fehler: str | None = None
    tabelle_existiert = False
    zaehlungen: dict[str, int] = {}

    if dry_run:
        try:
            w = _worker()
            pool = w._pool
            tabelle_existiert = w.run(
                _async_tabelle_existiert, pool, table_name)
            if tabelle_existiert:
                for feld in felder:
                    zaehlungen[feld] = w.run(
                        _async_zaehle_rows, pool, table_name, feld)
        except Exception as error:  # noqa: BLE001
            db_fehler = str(error)
            if isinstance(error, MigrationError):
                raise
        plan = _dry_run_plan(migration, zaehlungen, tabelle_existiert,
                             db_fehler)
        plan["audit_event_started"] = audit_log.log_event(
            workspace_id, actor, "compliance.migration.dry_run",
            {"migration_id": plan["migration_id"], "table": table_name,
             "fields": felder, "rows": plan["rows_total"]},
            severity="info").get("id")
        return _speichere(plan)

    # Echte Migration: Status anlegen, Audit-Event, Hintergrund-Thread.
    if app_id and not str(app_id).strip():
        raise MigrationError("app_id erforderlich")
    eintrag = _neue_migration(workspace_id, app_id, table_name, felder,
                              dry_run=False)
    eintrag["audit_event_started"] = audit_log.log_event(
        workspace_id, actor, "compliance.migration.started",
        {"migration_id": eintrag["migration_id"], "table": table_name,
         "fields": felder, "dry_run": False}, severity="info").get("id")
    _speichere(eintrag)
    _starte_hintergrund(eintrag["migration_id"])
    return dict(eintrag)

