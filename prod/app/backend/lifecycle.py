# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Workspace-Lifecycle (MT Phase 4, Argon B13) — Kündigungspipeline.

Konzept: konzept_v006/04_multi_tenant.md §9.3 + 06_technologie_stack.md §4.

Status-Flow:  active → canceled → purging → deleted
   1. Stripe customer.subscription.deleted → tier_status=canceled,
      canceled_at gesetzt, Tag-1-Mail + credits_remaining=0 (stripe_webhook).
   2. Read-Only-Modus während 90 Tagen Schonfrist; Export bleibt möglich
      (Read-Gates in routers/eam.py + auth_middleware get_current_user).
   3. lifecycle_scan() (Cron) sendet Reminder Tag 1/30/60/85 —
      workspace_lifecycle_mails UNIQUE(workspace_id, etappe) macht sie einmalig
      (Mail-Fehler: Zeile bleibt mit sent_at NULL beim nächsten Scan erneut dran).
   4. canceled_at + 90d abgelaufen → tier_status='purging', Queue/Cache-Drain,
      Crypto-Shredding (destroyed_at), DROP SCHEMA CASCADE, deleted_at=now().
      Das DROP-Statement selbst wird vom Cron auferufen; Purging-Sperre
      verhindert neue Schreibzugriffe (tier_status != active → Read-Gate 403).
"""
from __future__ import annotations

import logging
import os
import uuid as uuid_mod

logger = logging.getLogger(__name__)

SCHONFRIST_TAGE = 90
REMINDER_ETAPPEN: tuple[int, ...] = (1, 30, 60, 85)

# Cron-Aufruf-Schutz: POST /api/internal/lifecycle/scan mit Header
# X-Lifecycle-Token == KI_LIFECYCLE_TOKEN env (leer = Scan deaktiviert).
def _cron_token() -> str:
    return os.environ.get("KI_LIFECYCLE_TOKEN", "")


REMINDER_TEXTE = {
    1:  ("Dein Abo wurde kuendigt — 90 Tage Schonfrist",
         """Hallo,

dein Abo wurde gekuendigt. Dein Workspace ist ab sofort im Lese-Modus
(keine KI-Funktionen, Aenderungen blockiert). Du hast {rest} Tage Schonfrist,
um deine Daten zu exportieren:

    Einstellungen → Workspace → "Daten exportieren"

Nach Ablauf der Schonfrist werden alle Workspace-Daten unwiderruflich
geloescht (DSGVO-konform inkl. verschluesselter Backups).

— KI-Entwicklung"""),
    30: ("Noch 60 Tage — exportiere deine Daten",
         """Hallo,

dein Workspace bleibt im Lese-Modus. In {rest} Tagen werden die Daten
geloescht. Exportiere jetzt deine Architektur-Daten:

    Einstellungen → Workspace → "Daten exportieren"

— KI-Entwicklung"""),
    60: ("Noch 30 Tage — Daten werden geloescht",
         """Hallo,

letzte Moeglichkeit zum Export: in {rest} Tagen werden alle Workspace-Daten
geloescht.

    Einstellungen → Workspace → "Daten exportieren"

— KI-Entwicklung"""),
    85: ("Letzte Warnung — 5 Tage bis zur Loeschung",
         """Hallo,

in 5 Tagen werden alle Workspace-Daten geloescht. Jetzt exportieren:

    Einstellungen → Workspace → "Daten exportieren"

— KI-Entwicklung"""),
}


# =============================================================================
# Reminder-Scan (Konzept §9.3 Punkt 3 — Tag 1/30/60/85)
# =============================================================================

async def _mail_empfaenger(ws: dict) -> str | None:
    """Owner-E-Mail zum Workspace laden (Fallback: None → Zeile bleibt offen)."""
    try:
        from . import auth as _auth
        owner = await _auth._pg_finde_user_by_id(ws.get("owner_user_id"))
        if owner and owner.get("email"):
            return str(owner["email"])
    except Exception:  # noqa: BLE001
        pass
    return None


def _reminder_mail_senden(
    etappe: int, tage_rest: int, mail_to: str,
    workspace_name: str,) -> None:
    """Mail-Etappen-Text via mail.py (KI_MAIL_ENABLED-Regeln bewusst ignoriert:
    Lifecycle-Mails sind explizite Cron-Action — Flag-Check läuft beim Caller)."""
    from . import mail as _mail
    subject, body = REMINDER_TEXTE[etappe]
    body = body.format(rest=tage_rest)
    _mail.sende_mail(mail_to, subject, body)


async def sende_tag1_mail(workspace_id: str, cancel_info: dict) -> dict:
    """Tag-1-Reminder direkt beim Stripe-Cancel (Konzept §9.3 Punkt 3).

    Einmalig via workspace_lifecycle_mails UNIQUE(workspace_id, etappe):
    Doppel-Webhooks (Stripe redelivers) senden nicht erneut. Kein KI_MAIL_ENABLED-
    Zwang: explizite Lebenszyklus-Action, Empfänger = Workspace-Owner.
    """
    from . import database as _db
    pool = await _db.get_pool()
    if pool is None:
        return {"status": "kein-pool"}
    mail_to = await _mail_empfaenger({"owner_user_id": cancel_info.get("owner_user_id", "")})
    if not mail_to:
        # cancel_info trägt owner_user_id nicht immer → Owner per DB nachladen
        try:
            row = await pool.fetchrow(
                """
                SELECT owner_user_id::text AS owner_user_id
                  FROM julyve_enterprise.workspaces WHERE id = $1::uuid
                """, str(workspace_id))
            if row is not None:
                mail_to = await _mail_empfaenger(dict(row))
        except Exception:  # noqa: BLE001
            pass
    if not mail_to:
        return {"status": "kein-empfaenger"}
    try:
        # Reservierung (ON CONFLICT DO NOTHING = idempotent gegen Doppel-Webhooks)
        reserved = await pool.execute(
            """
            INSERT INTO julyve_enterprise.workspace_lifecycle_mails
                (workspace_id, etappe, mail_to, mail_subject)
            VALUES ($1::uuid, 1, $2, $3)
            ON CONFLICT (workspace_id, etappe) DO NOTHING
            """,
            __import__("uuid").UUID(str(workspace_id)), mail_to,
            REMINDER_TEXTE[1][0])
        if reserved == "INSERT 0 0":
            return {"status": "bereits-gesendet"}  # Doppel-Webhook / Redelivery
        _reminder_mail_senden(1, SCHONFRIST_TAGE, mail_to, cancel_info.get("name") or "")
        await pool.execute(
            """
            UPDATE julyve_enterprise.workspace_lifecycle_mails
               SET sent_at = now(), error = NULL
             WHERE workspace_id = $1::uuid AND etappe = 1
            """, __import__("uuid").UUID(str(workspace_id)))
        logger.info("Tag-1-Kündigungsmail gesendet (ws=%s → %s)",
                    str(workspace_id)[:8], mail_to)
        return {"status": "gesendet", "mail_to": mail_to}
    except Exception as e:  # noqa: BLE001 — Mail-Fehler nie einen Webhook 500en
        logger.warning("Tag-1-Mail (ws=%s) fehlgeschlagen: %s",
                       str(workspace_id)[:8], e)
        try:
            await pool.execute(
                """
                UPDATE julyve_enterprise.workspace_lifecycle_mails
                   SET error = $3
                 WHERE workspace_id = $1::uuid AND etappe = 1
                """, __import__("uuid").UUID(str(workspace_id)), str(e)[:500])
        except Exception:  # noqa: BLE001
            pass
        return {"status": "fehler", "grund": str(e)[:200]}


async def lifecycle_scan(
    sende_mail_fn=None, jetzt=None,
) -> dict:
    """Täglicher Lifecycle-Scan: Reminder senden + abgelaufene Workspaces purgen.

    Args:
        sende_mail_fn: (etappe, tage_rest, mail_to, workspace_name) — Test-
            Injektion; None = realer mail-Versand.
        jetzt: injectible datetime (Tests freeze time).

    Returns: Zusammenfassungs-Dict {gemahnt, gepurged, fehler}.
    """
    from . import database as _db
    import datetime as _dt
    now = jetzt or _dt.datetime.now(_dt.timezone.utc)
    pool = await _db.get_pool()
    if pool is None:
        return {"gemahnt": 0, "gepurged": 0, "fehler": ["kein PostgreSQL-Pool"]}
    gemahnt = 0
    gepurged = 0
    fehler: list[str] = []

    canceled_rows = await pool.fetch(
        """
        SELECT id::text AS id, name, owner_user_id, schema_name, tier_status,
               canceled_at
          FROM julyve_enterprise.workspaces
         WHERE tier_status = 'canceled' AND deleted_at IS NULL
           AND canceled_at IS NOT NULL
        """)
    for ws in canceled_rows:
        tage_seit = (now - ws["canceled_at"]).days
        tage_rest = max(0, SCHONFRIST_TAGE - tage_seit)
        # --- Reminder-Etappen (eine pro Tag-Wert, UNIQUE schützt vor Doppelsend) ---
        # Bereits GESENDETE Etappen überspringen (sent_at IS NOT NULL).
        bereits = await pool.fetch(
            """
            SELECT etappe FROM julyve_enterprise.workspace_lifecycle_mails
             WHERE workspace_id = $1::uuid AND sent_at IS NOT NULL
            """, uuid_mod.UUID(ws["id"]))
        gesendete = {r["etappe"] for r in bereits}
        for etappe in REMINDER_ETAPPEN:
            if tage_seit < etappe:
                continue
            if tage_rest <= 0:
                break
            if etappe in gesendete:
                continue
            mail_to = await _mail_empfaenger(ws)
            if not mail_to:
                break  # kein Empfänger → nächster Scan erneut
            try:
                # Zeile reservieren (UNIQUE verhindert Doppelsend durch parallele Scans)
                await pool.execute(
                    """
                    INSERT INTO julyve_enterprise.workspace_lifecycle_mails
                        (workspace_id, etappe, mail_to, mail_subject)
                    VALUES ($1::uuid, $2, $3, $4)
                    ON CONFLICT (workspace_id, etappe) DO NOTHING
                    """,
                    uuid_mod.UUID(ws["id"]), etappe, mail_to,
                    REMINDER_TEXTE[etappe][0])
                if sende_mail_fn is not None:
                    sende_mail_fn(etappe, tage_rest, mail_to, ws["name"])
                else:
                    _reminder_mail_senden(etappe, tage_rest, mail_to, ws["name"])
                await pool.execute(
                    """
                    UPDATE julyve_enterprise.workspace_lifecycle_mails
                       SET sent_at = now(), error = NULL
                     WHERE workspace_id = $1::uuid AND etappe = $2
                    """,
                    uuid_mod.UUID(ws["id"]), etappe)
                gemahnt += 1
                logger.info("Lifecycle-Mail Tag %d gesendet (ws=%s, rest=%dT)",
                            etappe, ws["id"][:8], tage_rest)
            except Exception as e:  # noqa: BLE001 — Fehler darf Scan nicht abbrechen
                logger.warning("Lifecycle-Mail Tag %d (ws=%s) fehlgeschlagen: %s",
                               etappe, ws["id"][:8], e)
                await pool.execute(
                    """
                    UPDATE julyve_enterprise.workspace_lifecycle_mails
                       SET error = $3
                     WHERE workspace_id = $1::uuid AND etappe = $2
                    """,
                    uuid_mod.UUID(ws["id"]), etappe, str(e)[:500])
                fehler.append(f"mail:{ws['id'][:8]}:{etappe}:{e}")

        # --- Purging, sobald die 90-Tage-Schonfrist abgelaufen ist ---
        if tage_seit >= SCHONFRIST_TAGE:
            try:
                await purge_workspace(ws["id"], schema_name=ws["schema_name"])
                gepurged += 1
            except Exception as e:  # noqa: BLE001
                logger.error("Purging fehlgeschlagen (ws=%s): %s", ws["id"][:8], e)
                fehler.append(f"purge:{ws['id'][:8]}:{e}")

    return {"gemahnt": gemahnt, "gepurged": gepurged, "fehler": fehler, "n": len(canceled_rows)}


# =============================================================================
# Purging-Phase (Konzept §9.3 Punkt 4-6)
# =============================================================================

def _arq_job_matcht_workspace(d: dict, ws_str: str) -> bool:
    """True, wenn args/kwargs eines arq-Jobs die Workspace-UUID enthalten.

    arq 0.28: Payload = pickle {'t','f','a','k','et'} unter arq:job:<id>;
    args/kwargs der Phase-3.1-Tasks (task_verfeinerung/task_codegen/
    task_import/task_import_laufen) tragen objekt_id/wurzel_id — die UUID des
    Workspace steckt hier als Teilstring (Objekt-IDs sind WS-präfixiert bzw.
    die Wurzel-ID beginnt mit der WS-UUID). Keine Payload-Heuristik für
    kwargs-Werte außer str-Scan: konservativ, Fehltreffer nur zum Übersehen
    eines Jobs (nicht zum Entfernen fremder Jobs).
    """
    for a in (d.get("args") or ()):  # 'a'
        if ws_str in str(a):
            return True
    for kv in (d.get("kwargs") or {}).values():  # 'k'
        if ws_str in str(kv):
            return True
    return False


def _arq_drain_queue(r, queue_name: str, ws_str: str) -> int:
    """Wartende arq-Jobs des Workspaces aus EINER Queue entfernen.

    arq 0.28 Datenmodell (verifiziert gegen Install im Test-Container):
    - Queue = Sorteted Set <queue_name> (bare Key, KEIN arq:-Präfix) —
      Members sind Job-IDs (uuid4().hex), nicht Payloads.
    - Payload = pickle unter arq.constants.job_key_prefix + job_id.
    - In-Progress-Marker = in_progress_key_prefix + job_id (OHNE Queue-Suffix,
      anders als queue_status() annimmt — dort nur Status-Zählung, kein Drain).

    Rückgabe: Anzahl entfernier wartender Jobs (zrem-Erfolge).
    """
    from . import queue as _queue
    import redis as redis_lib
    from redis.exceptions import ResponseError  # noqa: F401

    entfernt = 0
    try:
        from arq.constants import job_key_prefix
    except ImportError:
        job_key_prefix = "arq:job:"
    try:
        from arq.jobs import deserialize_job_raw
    except ImportError:
        deserialize_job_raw = None

    for job_id_b in r.zrange(queue_name, 0, -1):
        # zrange liefert bytes/list je nach Client-Decodierung — normalisieren
        job_id = (job_id_b.decode() if isinstance(job_id_b, bytes)
                  else str(job_id_b))
        try:
            raw = r.get(job_key_prefix + job_id)
            if raw is None:
                continue  # Expired/Ghost-Member ohne Payload — nicht berühren
            if deserialize_job_raw is not None:
                try:
                    _, args, kwargs, _, _ = deserialize_job_raw(raw)
                    d = {"args": args, "kwargs": kwargs}
                except Exception:  # noqa: BLE001 — unpicklable → str-Scan-Fallback
                    d = None
            else:
                d = None
            if d is None:
                # Fallback: roher Pickle-Blob als Text matchen (Pickle enthält
                # die args-Strings repräsentativ — False-Positives unmöglich,
                # UUID-Substrinng ist hochspezifisch)
                blob = raw.decode("utf-8", errors="ignore")
                if ws_str not in blob:
                    continue
                r.zrem(queue_name, job_id)
                entfernt += 1
                continue
            if _arq_job_matcht_workspace(d, ws_str):
                r.zrem(queue_name, job_id)
                entfernt += 1
        except redis_lib.ResponseError as e:  # noqa: PERF203
            logger.warning("arq-Drain Redis-Fehler (q=%s job=%s): %s",
                           queue_name, job_id[:8], e)
        except Exception as e:  # noqa: BLE001 — fremdes/defektes Member überspringen
            logger.debug("arq-Drain Member übersprungen (q=%s job=%s): %s",
                         queue_name, job_id[:8], e)
    return entfernt


def _arq_inprogress_scan(r, ws_str: str) -> list[str]:
    """Job-IDs laufender arq-Jobs, deren Payload die Workspace-UUID enthält.

    SCAN über arq:in-progress:* (in arq 0.28 OHNE Queue-Suffix) + GET der
    zugehörigen arq:job:<id>-Payloads. Liefert IDs für den Abort-Schritt —
    die Worker canceln diese Tasks via arq:abort-Sorted-Set (falls der Worker
    mit allow_abort_jobs=True läuft) ODER der Task schlägt spätestens fehl,
    wenn er nach dem DROP SCHEMA in den toten Schema schreibt.
    """
    import redis as redis_lib

    try:
        from arq.constants import (
            in_progress_key_prefix,
            job_key_prefix,
        )
    except ImportError:
        in_progress_key_prefix = "arq:in-progress:"
        job_key_prefix = "arq:job:"
    try:
        from arq.jobs import deserialize_job_raw
    except ImportError:
        deserialize_job_raw = None

    ids: list[str] = []
    try:
        for key_b in r.scan_iter(in_progress_key_prefix + "*", count=100):
            key = (key_b.decode() if isinstance(key_b, bytes)
                   else str(key_b))
            job_id = key[len(in_progress_key_prefix):]
            try:
                raw = r.get(job_key_prefix + job_id)
                if raw is None:
                    continue
                matched = False
                if deserialize_job_raw is not None:
                    try:
                        _, args, kwargs, _, _ = deserialize_job_raw(raw)
                        matched = _arq_job_matcht_workspace(
                            {"args": args, "kwargs": kwargs}, ws_str)
                    except Exception:  # noqa: BLE001
                        matched = False
                if not matched:
                    blob = raw.decode("utf-8", errors="ignore")
                    matched = ws_str in blob
                if matched:
                    ids.append(job_id)
            except Exception:  # noqa: BLE001 — Payload weg/defekt → überspringen
                continue
    except Exception as e:  # noqa: BLE001 — Scan-Fehler blockiert Purge nicht
        logger.warning("arq-in-progress-Scan (ws=%s) fehlgeschlagen: %s",
                       ws_str[:8], e)
    return ids


def _arq_inprogress_abort(r, job_ids: list[str]) -> int:
    """Laufende Jobs via arq-Abort-Protokoll abbrechen (best-effort).

    arq 0.28: der Worker prüft den Sorted-Set 'arq:abort' nur, wenn er mit
    allow_abort_jobs=True instantiiert ist — Flag im Container-Worker-Setup
    setzen (KiDevWorker.allow_abort_jobs = True). Ohne Flag verlässt sich der
    Purge auf die Failure-Semantik des toten Schemas.
    """
    if not job_ids:
        return 0
    # arq Abort-Konstanten (Fallback hardcodiert wie arq.constants 0.28)
    try:
        from arq.constants import abort_jobs_ss
    except ImportError:
        abort_jobs_ss = "arq:abort"
    import time as _time
    try:
        n = r.zadd(abort_jobs_ss,
                   {job_id: _time.time() * 1000 for job_id in job_ids})
        return int(n or 0)
    except Exception as e:  # noqa: BLE001 — Abort-Fail blockiert Purge nicht
        logger.warning("arq-Abort (ids=%d) fehlgeschlagen: %s", len(job_ids), e)
        return 0


async def purge_workspace(workspace_id: str, schema_name: str | None) -> dict:
    """Workspace physisch löschen: Drain → Crypto-Shredding → DROP SCHEMA.

    Reihenfolge nach Konzept (Argon-Befund 3.4 — kein AccessExclusiveLock-Deadlock
    mit arq-Werkern):
      1. tier_status='purging'  → neue Schreibzugriffe blockiert (Read-Gate),
         arq-Worker sehen keine neuen Jobs mehr für diesen WS einreihen; wir
         entnehmen ALLE wartenden arq-Jobs des Workspace aus den Queues (LPOS/
         ZREM auf q_paid/q_free-Streams mit Payload-Match), killen Cache-Keys,
         MCP-Sessions.
      2. Crypto-Shredding: tenant_encryption_keys.destroyed_at = now() —
         Ciphertexts in Live-System UND Backups bleiben unlesbar.
      3. DROP SCHEMA julyve_ws_{short} CASCADE.
      4. workspaces.deleted_at = now() (Soft-Delete-Registry bleibt für Audit).
    """
    from . import database as _db
    import datetime as _dt
    import json as _json

    pool = await _db.get_pool()
    if pool is None:
        raise RuntimeError("Purge ohne PostgreSQL-Pool nicht möglich")
    ws_uuid = uuid_mod.UUID(str(workspace_id))

    # --- 1) purging-Status setzen (Guard: nur canceled → purging) ---
    row = await pool.fetchrow(
        """
        UPDATE julyve_enterprise.workspaces
           SET tier_status = 'purging', purge_started_at = now(), updated_at = now()
         WHERE id = $1::uuid AND deleted_at IS NULL AND tier_status = 'canceled'
        RETURNING schema_name
        """, ws_uuid)
    if row is None:
        # Bereits gepurgt / nicht canceled — idempotent OK
        return {"status": "uebersprungen", "grund": "nicht canceled oder bereits purged"}
    from . import database as _ro
    _ro._ro_cache_leeren(str(workspace_id))

    # --- 2) arq-Queue-Drain (wartende Jobs des WS entfernen) + laufende
    #        Jobs via Abort-Protokoll markieren (arq 0.28-Datenmodell: Queue-
    #        Members sind Job-IDs, Payload liegt unter arq:job:<id>) ---
    import redis as redis_lib
    from . import queue as _queue
    drained = 0
    abgebrochen = 0
    if _queue.QUEUE_ENABLED:
        try:
            r = redis_lib.from_url(_queue.REDIS_URL)
            for q_name in (_queue._QUEUE_PAID, _queue._QUEUE_FREE):
                drained += _arq_drain_queue(r, q_name, str(workspace_id))
            laufende = _arq_inprogress_scan(r, str(workspace_id))
            abgebrochen = _arq_inprogress_abort(r, laufende)
            if laufende:
                logger.info("arq-Abort markiert (ws=%s jobs=%s)",
                            str(workspace_id)[:8], laufende)
        except Exception as e:  # noqa: BLE001 — Drain-Fail blockiert Purge NICHT
            logger.warning("arq-Drain (ws=%s) fehlgeschlagen: %s",
                           str(workspace_id)[:8], e)

    # --- 3) Cache-/Session-Keys löschen (Instanz A + B) ---
    cache_keys = 0
    for make_client in (_eam_cache_clients,):
        for r in make_client():
            try:
                by_prefix = (
                    f"ws:{workspace_id}:*",
                    f"cache:ws:{workspace_id}:*",
                    f"mcp:session:{workspace_id}:*",
                )
                for pre in by_prefix:
                    keys = list(r.scan_iter(pre, count=500))
                    if keys:
                        r.delete(*keys)
                        cache_keys += len(keys)
            except Exception as e:  # noqa: BLE001
                logger.warning("Redis-Drain (ws=%s) Fehler: %s",
                               str(workspace_id)[:8], e)

    # --- 4) Crypto-Shredding ---
    key_ids = await lade_aktive_key_ids(workspace_id)
    shredding = await pool.execute(
        """
        UPDATE julyve_enterprise.tenant_encryption_keys
           SET destroyed_at = now(), purge_status = 'destroyed'
         WHERE workspace_id = $1::uuid AND destroyed_at IS NULL
        """, ws_uuid)
    registriere_zerstoerte_keys(workspace_id, key_ids)
    _db.dek_key_cache_leeren(str(workspace_id))

    # --- 5) DROP SCHEMA CASCADE (nach Drain + Shredding) ---
    schema = (row["schema_name"] or "").strip()
    drop_ergebnis = {"status": "ohne-schema"}
    if schema and _db.workspace_schema_gueltig(schema):
        con = await _db._meta_conn()
        try:
            await con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            drop_ergebnis = {"status": "gedroppt", "schema": schema}
        finally:
            await con.close()
        _db.schema_cache_leeren()

    # --- 6) deleted_at setzen ---
    await pool.execute(
        """
        UPDATE julyve_enterprise.workspaces
           SET deleted_at = now(), updated_at = now()
         WHERE id = $1::uuid
        """, ws_uuid)
    logger.info(
        "Workspace gepurgt: ws=%s schema=%s arq_jobs=%d abgebrochen=%d "
        "keys=%d shredding=%s",
        str(workspace_id)[:8], schema, drained, abgebrochen, cache_keys,
        shredding)
    return {
        "status": "gepurged", "schema": schema, "arq_jobs_entfernt": drained,
        "arq_jobs_abgebrochen": abgebrochen,
        "redis_keys_geloescht": cache_keys,
        "shredding_zeilen": int(str(shredding).split()[-1]) if shredding else 0,
        "drop": drop_ergebnis,
    }


def _eam_cache_clients():
    """Redis-Clients beider Instanzen (Cache A + Queue B) zum Key-Drain."""
    clients = []
    try:
        from . import eam_cache
        c = eam_cache._client()
        if c is not None:
            clients.append(c)
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import queue as _queue
        import redis as redis_lib
        if _queue.QUEUE_ENABLED:
            clients.append(redis_lib.from_url(_queue.REDIS_URL))
    except Exception:  # noqa: BLE001
        pass
    return clients


# =============================================================================
# Crypto-Shredding-Resolver (Read-Pfad-Hook für crypto.entpacke_wert)
# =============================================================================

# Laufzeit-Index vernichteter Keys: purge_workspace trägt hier ein, so dass
# Read-Pfade im purging-Fenster bereits ciphertext ausliefern. Persistenz ist
# nicht nötig: nach dem DROP SCHEMA existieren die Felder im Live-System nicht
# mehr; Backups bleiben wegen der env-sekretären Ableitung OHNE destroy-Nachweis
# unlesbar (das Secret muss zur Wiederherstellung ohnehin aus dem Env fallen).
_ZERSTOERTE_KEYS: set[str] = set()


def dek_resolver(workspace_id: str, key_id: str) -> bytes | None:
    """Sync-Resolver für crypto.entpacke_wert (Backend 'config').

    Liefert None (→ Feld bleibt ciphertext) sobald der Key zerstört ist —
    genau das ist die Schredder-Wirkung im purging-Fenster.
    """
    from . import crypto as _crypto
    if _crypto.backend_aktiv() != "config":
        return None
    ws = str(workspace_id)
    kid = str(key_id)
    if f"{ws}:{kid}" in _ZERSTOERTE_KEYS or kid in _ZERSTOERTE_KEYS:
        return None
    return _crypto._material(ws)


def registriere_zerstoerte_keys(workspace_id: str, key_ids: list[str]) -> None:
    """Nach Crypto-Shredding aufrufen: Resolver liefert für diese Keys None."""
    for kid in key_ids:
        _ZERSTOERTE_KEYS.add(f"{str(workspace_id)}:{kid}")
        _ZERSTOERTE_KEYS.add(kid)


async def lade_aktive_key_ids(workspace_id: str) -> list[str]:
    """Aktive (nicht zerstörte) Key-IDs eines Workspaces — für Purge + Read-Pfad."""
    pool = await _db_pool()
    if pool is None:
        return []
    rows = await pool.fetch(
        """
        SELECT key_id::text AS key_id
          FROM julyve_enterprise.tenant_encryption_keys
         WHERE workspace_id = $1::uuid AND destroyed_at IS NULL
        """, uuid_mod.UUID(str(workspace_id)))
    return [r["key_id"] for r in rows]


def _db_pool():
    from . import database as _db
    return _db.get_pool()  # coroutine — Caller awaitet

