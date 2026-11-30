# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

# -*- coding: utf-8 -*-
"""Phase-4-Live-Block 2 (t_e65fd7d6): Reminder-Scan + Purging + Crypto-Shredding.

Laeuft im Container (kein pytest — direkter Python-Aufruf, siehe
testcontainer-verifizierung-Skill). Prueft die Task-Body-Punkte 4-7:

- tenant_encryption_keys: DEK-Eintrag pro Workspace (Phase-4-Provisionierung
  in database.workspace_erstellen, best-effort)
- lifecycle_scan + Reminder: fuer faellige Etappen werden Zeilen in
  workspace_lifecycle_mails reserviert UND gesendet (injizierte sende_mail_fn
  beweist den Aufruf, sent_at wird gesetzt wie im echten Pfad; UNIQUE
  schuetzt vor Doppelsend durch parallele Scans)
- Purging: purge_workspace auf einem Wegwerf-Test-Workspace ->
  tier_status=purging -> Crypto-Shredding (destroyed_at) -> DROP SCHEMA
  (pg_namespace leer) -> deleted_at gesetzt (Registry bleibt als Audit)
- Crypto-Shredding-Wirkung: dek_resolver liefert nach destroy-Registrierung
  None -> entpacke_wert gibt den Envelope unveraendert als Ciphertext zurueck
  (Art.-17-Wirkung: Feld bleibt unlesbar, auch in Backups dieses Env-Kontexts).
"""
import asyncio
import json
import os
import sys
import uuid as uuid_mod
from datetime import datetime, timedelta, timezone

import asyncpg
import requests

BASE = "http://localhost:80"
DSN = os.environ["DATABASE_URL"]
Fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not cond:
        Fails.append(name)


async def main_async():
    stamp = str(int(datetime.now(timezone.utc).timestamp()))[-6:]

    con = await asyncpg.connect(DSN)
    try:
        # Owner FK muss aufgeloest werden (workspaces.owner_user_id REFERENCES users)
        owner_row = await con.fetchrow(
            "SELECT id::text AS id FROM ki_entwicklung_test.users "
            "WHERE email = 'admin@test.com' LIMIT 1")
        if not owner_row:
            check("Owner-User vorhanden", False, "admin@test.com fehlt")
            return 1
        owner_id = owner_row["id"]

        # ================================================================
        # 0) Admin-Login (JWT-Pfad bleibt unberuehrt vom Lifecycle-Setup)
        # ================================================================
        r = requests.post(f"{BASE}/api/auth/login",
                          json={"email": "admin@test.com", "password": "test123"},
                          timeout=30)
        check("Admin-Login - 200", r.status_code == 200, str(r.status_code))

        # ================================================================
        # 1) Wegwerf-Workspace via workspace_erstellen (DEK-Eintrag inkl.)
        # ================================================================
        from backend import database as db
        from backend import crypto as crypto
        from backend import lifecycle as lifecycle

        ws = await db.workspace_erstellen(
            name=f"Phase4Purge_{stamp}", owner_user_id=owner_id,
            tier="starter", tier_status="trial", credits_total=200)
        WS = ws["id"]
        WS_SCHEMA = ws["schema_name"]
        check("Test-Workspace erstellt (Schema " + str(WS_SCHEMA) + ")",
              bool(WS and WS_SCHEMA))

        tek = await con.fetchrow(
            "SELECT key_id::text, backend, key_fingerprint, destroyed_at "
            "FROM julyve_enterprise.tenant_encryption_keys "
            "WHERE workspace_id = $1::uuid", WS)
        check("tenant_encryption_keys-Eintrag (DEK-Provisionierung)",
              tek is not None, str(tek)[:130] if tek else "None")

        # ================================================================
        # 2) Envelope-Runde am Feld (Backend lt. Container-Env)
        # ================================================================
        backend = crypto.backend_aktiv()
        if backend == "config":
            key_id = tek["key_id"]
            klar = {"gdpr": "personenbezogen"}
            env = crypto.verpacke_dict(klar, WS, key_id)
            out = crypto.entpacke_wert(env, WS, lifecycle.dek_resolver)
            check("Envelope-Runde: Klartext decrypt", out == klar, str(out)[:80])
            check("Envelope enthaelt keinen Klartext",
                  "personenbezogen" not in json.dumps(env))
        else:
            check("Envelope-Backend 'none' im Test-Container (Plaintext-Modus, erwartet)",
                  True, backend)

        # ================================================================
        # 3) Cancel + lifecycle_scan (Tag-30 simulieren, Mail-Fn injiziert)
        # ================================================================
        first = await db.workspace_cancel_setzen(WS)
        check("Cancel des Purge-WS -> tier_status=canceled",
              bool(first) and first.get("tier_status") == "canceled",
              str(first)[:110])

        await con.execute(
            "UPDATE julyve_enterprise.workspaces SET canceled_at = $2 "
            "WHERE id = $1::uuid",
            uuid_mod.UUID(WS),
            datetime.now(timezone.utc) - timedelta(days=30))

        gesendet_log = []
        erg = await lifecycle.lifecycle_scan(
            sende_mail_fn=lambda e, rest, to, name:
                gesendet_log.append((e, rest, to)))
        mails = await db.workspace_lifecycle_mails_sendstatus(WS)
        etappen = sorted(m.get("etappe") for m in mails)
        check("lifecycle_scan plant/sendet Etappen 1+30 (Tag-30-WS)",
              1 in etappen and 30 in etappen,
              f"etappen={etappen} gesendet={len(gesendet_log)} gemahnt={erg['gemahnt']}")
        check("lifecycle_scan plant NICHT 60/85 (Tag 30)",
              60 not in etappen and 85 not in etappen, f"etappen={etappen}")
        # injizierte Mail-Fn erhielt rest=60 fuer Etappe 30 (90-30)
        e30 = next((g for g in gesendet_log if g[0] == 30), None)
        check("Etappe-30-Mail mit rest=60 Tagen",
              e30 is not None and e30[1] == 60, str(e30))

        # Idempotenz: zweiter Scan versendet nichts erneut (sent_at-Filter)
        erg2 = await lifecycle.lifecycle_scan(
            sende_mail_fn=lambda *a: gesendet_log.append(("dup", 0, "")))
        mails2 = await db.workspace_lifecycle_mails_sendstatus(WS)
        check("2. Scan versendet nichts erneut (UNIQUE + sent_at-Filter)",
              len(mails2) == len(mails)
              and not [g for g in gesendet_log if g[0] == "dup"],
              f"{len(mails)} -> {len(mails2)}")

        # --------------------------------------------------------------
        # 4) arq-Queue-Drain mit ECHTEM Job (F1-Regression): Ein Job mit
        #    WS-UUID als Arg wartet in q_free → purge_workspace entfernt
        #    ihn; ein Fremd-Job bleibt liegen. (Direkte Redis-Arbeit —
        #    kein Endpoint, daher vom RO-Gate unberührt.)
        # --------------------------------------------------------------
        import redis as redis_lib
        from arq.constants import job_key_prefix as _jkp

        _r = redis_lib.from_url(os.environ["REDIS_URL"])
        _fremd_id = ("f0" + uuid_mod.uuid4().hex[2:])
        _match_id = ("m0" + uuid_mod.uuid4().hex[2:])
        # Payloads im arq-Format direkt setzen (enqueue via arq wäre an
        # function-Registry gebunden — hier reicht das Persistenz-Format)
        import pickle as _pickle
        from datetime import datetime as _dtm, timezone as _tz

        def _payload(fn, args):
            return _pickle.dumps({"t": 1, "f": fn, "a": args, "k": {},
                                  "et": int(_dtm.now(_tz.utc).timestamp() * 1000)})

        _r.set(_jkp + _match_id, _payload("task_codegen", (WS,)))
        _r.set(_jkp + _fremd_id, _payload("task_codegen", (owner_id,)))
        # Deferred-Scores (+1h): die Live-Worker (poll 0.25s/0.5s) duerfen die
        # Jobs NICHT konsumieren — sonst ist die bleib-fremd-Assertion Zufall.
        _score = (_dtm.now(_tz.utc).timestamp() * 1000) + 3_600_000
        _r.zadd("q_free", {_match_id: _score, _fremd_id: _score + 1000})
        check("arq-Test-Jobs eingereiht (match+fremd)", True,
              f"{_match_id[:8]} + fremd {_fremd_id[:8]}")

        schema_vorhanden_vor = await con.fetchval(
            "SELECT 1 FROM pg_namespace WHERE nspname = $1", WS_SCHEMA)
        purge = await lifecycle.purge_workspace(WS, schema_name=WS_SCHEMA)
        check("purge_workspace status=gepurged", purge.get("status") == "gepurged",
              str(purge)[:220])
        check("arq-Drain: WS-Job entfernt (arq_jobs_entfernt >= 1)",
              purge.get("arq_jobs_entfernt", 0) >= 1,
              str(purge.get("arq_jobs_entfernt")))
        _match_weg = _r.zscore("q_free", _match_id) is None
        _fremd_da = _r.zscore("q_free", _fremd_id) is not None
        check("arq-Drain gezielt: Match weg aus Queue, Fremd-Job bleibt",
              _match_weg and _fremd_da, f"match_weg={_match_weg} fremd_da={_fremd_da}")
        # Aufraeumen: Fremd-Job + Payloads entfernen (Queue-Hygiene)
        _r.zrem("q_free", _fremd_id)
        _r.delete(_jkp + _fremd_id, _jkp + _match_id)

        tier_status_nachher = await con.fetchval(
            "SELECT tier_status FROM julyve_enterprise.workspaces "
            "WHERE id = $1::uuid", WS)
        deleted_at = await con.fetchval(
            "SELECT deleted_at FROM julyve_enterprise.workspaces "
            "WHERE id = $1::uuid", WS)
        check("workspaces.deleted_at gesetzt", deleted_at is not None,
              str(deleted_at))
        check("tier_status bleibt 'purging' (Registry-Historie)",
              tier_status_nachher == "purging", str(tier_status_nachher))

        shredding_row = await con.fetchrow(
            "SELECT destroyed_at, purge_status "
            "FROM julyve_enterprise.tenant_encryption_keys "
            "WHERE workspace_id = $1::uuid", WS)
        check("Crypto-Shredding: destroyed_at gesetzt",
              shredding_row is not None and shredding_row["destroyed_at"] is not None,
              str(shredding_row))

        schema_danach = await con.fetchval(
            "SELECT 1 FROM pg_namespace WHERE nspname = $1", WS_SCHEMA)
        check("DROP SCHEMA CASCADE: Schema entfernt",
              schema_vorhanden_vor is not None and schema_danach is None,
              f"{WS_SCHEMA} weg")
        check("purge-'drop'-Ergebnis 'gedroppt'",
              purge.get("drop", {}).get("status") == "gedroppt",
              str(purge.get("drop")))

        # ================================================================
        # 5) Crypto-Shredding-Wirkung: Resolver-None -> Feld bleibt ciphertext
        # ================================================================
        if backend == "config":
            key_ids_nachher = await lifecycle.lade_aktive_key_ids(WS)
            check("lade_aktive_key_ids nach Destroy = leer",
                  key_ids_nachher == [], str(key_ids_nachher))
            # Resolver registriert den zerstoerten Key -> entpacke_wert liefert
            # den Envelope unveraendert (kein Klartext, keine Exception):
            env2 = crypto.verpacke_dict({"gdpr": "personenbezogen"}, WS,
                                        tek["key_id"])
            out = crypto.entpacke_wert(env2, WS, lifecycle.dek_resolver)
            check("Shredder-Effekt: Envelope bleibt Ciphertext (resolver=None)",
                  isinstance(out, dict) and crypto.ENVELOPE_MARKER in out,
                  "Klartext sichtbar" if (
                      isinstance(out, dict)
                      and "personenbezogen" in json.dumps(out))
                  else "ciphertext-bewahrt")
            check("Shredder-Effekt: kein Klartext im Ergebnis",
                  not (isinstance(out, dict)
                       and "personenbezogen" in json.dumps(out)))
        else:
            check("Crypto-Shredding-Feld-Beweis uebersprungen "
                  "(Backend 'none' — Prod-Env KI_TENANT_ENVELOPE_BACKEND=config)",
                  True)

        # DEK-Zeile bleibt als Audit (Soft-Delete via UPDATE feuert kein
        # FK-DELETE -> kein CASCADE; destroyed_at-Zeile ist der Nachweis)
        rest_row = await con.fetchrow(
            "SELECT destroyed_at FROM julyve_enterprise.tenant_encryption_keys "
            "WHERE workspace_id = $1::uuid", WS)
        check("DEK-Audit-Zeile bleibt (Soft-Delete ohne CASCADE-Verlust)",
              rest_row is not None, str(rest_row))

        # Workspace-Registry-Zeile bleibt (Audit-Historie: purging + deleted_at)
        ws_rest = await con.fetchrow(
            "SELECT tier_status, deleted_at FROM julyve_enterprise.workspaces "
            "WHERE id = $1::uuid", WS)
        check("Workspace-Registry-Eintrag bleibt (Audit)",
              ws_rest is not None and ws_rest["deleted_at"] is not None,
              str(ws_rest))
    finally:
        await con.close()

    print()
    print(f"SUMMARY phase4-purge-block: {'PASS' if not Fails else 'FAIL'} - "
          f"{len(Fails)} Fehler")
    return 0 if not Fails else 1


if __name__ == "__main__":
    rc = asyncio.run(main_async())
    sys.exit(rc)
