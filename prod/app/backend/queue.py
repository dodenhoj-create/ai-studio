# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Phase 3.1: Redis/arq Queue fuer Batch-Aufgaben (Konzept §19.9).

Interaktiv vs. Batch (Argon-Review):
- Interaktiv (Chat, kleine Edits): direkt — NICHT in die Queue.
- Batch (Verfeinerung, Code-Gen, Import): als arq-Jobs in Redis.

Gradual Migration: Ohne REDIS_URL laeuft der alte Direktpfad weiter —
queue_*() fuehren die Aufgabe dann synchron aus und liefern das direkte
Ergebnis (kein Job-Handle), damit bestehende Frontend-Flows nicht brechen.

Priorisierung (Konzept §19.9): arq 0.28 kennt keinen priority-Parameter bei
enqueue_job — stattdessen zwei getrennte Queues: 'q_free' (Free-Tier,
niedrige Prioritaet) und 'q_paid' (Paid-Tier, hohe Prioritaet). Zwei Worker
hoeren jeweils genau eine Queue; der Paid-Worker stellt mehr Parallelitaet
bereit.

Storage-Schnitt: generator/import_handler/storage sind Sync-APIs. Job-Bodies
laufen in einem Worker-Thread (asyncio.to_thread) — der arq-Loop bleibt
bedienbar und asyncio.run-Interna der Sync-Schicht kollidieren nicht.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

log = logging.getLogger(__name__)

REDIS_URL = os.environ.get("REDIS_URL", "").strip()
QUEUE_ENABLED = bool(REDIS_URL)

# arq job_timeout (Phase 3.3: 900s waren für 32MB-ACCDB-Imports nötig). Ein
# §10.1a-vollstaendig-Lauf liegt bei großen Ideen deutlich darüber (Befund
# 22.12.: 65-Objekt-Wochenplan >100 s am Tunnel allein), deshalb per ENV
# hochsetzbar ohne zwei Stellen zu pflegen (main.py nutzt queue.JOB_TIMEOUT).
JOB_TIMEOUT = int(os.environ.get("KI_QUEUE_JOB_TIMEOUT", "900"))

# Prioritaet = getrennte Queues (arq 0.28: kein enqueue_priority-Parameter)
_QUEUE_FREE = "q_free"
_QUEUE_PAID = "q_paid"

# arq-Keys (Werte identisch zu arq.constants in 0.28): job-/result-/
# in-progress-Keys tragen das 'arq:'-Praefix. Die QUEUE-Zsets liegen dagegen
# unter dem NACKTEN Queue-Namen (q_free/q_paid) — enqueue_job zadd-t direkt
# auf _queue_name, und die Worker (main.py) hoeren eben diesen Namen.
# Befund t_1a13195e (live verifiziert 22.12.): Der alte Code zcard-te
# 'arq:q_free' und 'arq:in-progress:q_free' — beide Keys existieren NIE:
# laufende Jobs liegen als Einzel-Keys 'arq:in-progress:<job_id>' vor.
_ARQ_RESULT_PREFIX = "arq:result:"
_ARQ_INPROG_PREFIX = "arq:in-progress:"
_ARQ_JOB_PREFIX = "arq:job:"


_WORKER_TASKS: list = []  # Lifespan-Handles der Worker-Loop-Tasks

# ---------------------------------------------------------------- Settings


def _parse_redis_url(url: str) -> dict:
    """redis://[:pass@]host[:port]/db -> dict (Defaults wie arq)."""
    import urllib.parse

    parsed = urllib.parse.urlparse(url)
    return {
        "host": parsed.hostname or "ki-redis",
        "port": parsed.port if parsed.port is not None else 6379,
        "password": parsed.password,
        "db": int(parsed.path.lstrip("/")) if parsed.path.strip("/") else 0,
    }


def _redis_settings():
    """arq RedisSettings aus REDIS_URL."""
    from arq.connections import RedisSettings

    cfg = _parse_redis_url(REDIS_URL)
    return RedisSettings(
        host=cfg["host"], port=cfg["port"],
        password=cfg["password"], database=cfg["db"])


# ---------------------------------------------------------------- Status


def queue_status() -> dict:
    """Anstehende + laufende Jobs beider Prioritaets-Queues (§19.9).

    arq 0.28 Datenmodell (live verifiziert 22.12., Befund t_1a13195e):
    - Wartend: Zset unter dem NACKTEN Queue-Namen (q_free/q_paid).
    - Laufend: Einzel-Keys arq:in-progress:<job_id> (SET mit TTL) — es gibt
      KEINE per-Queue-Zsets 'arq:in-progress:<queue>'.
    - Ein laufender Job bleibt BIS ZUM ENDE im Queue-Zset (zrem erst in
      finish_job, dort transaktional mit dem Result-Set): Die Queue-
      Zuordnung laufender Jobs ist deshalb per zscore moeglich, und zcard
      allein zaehlt wartende+laufende zusammen — running wird abgezogen.
    """
    if not QUEUE_ENABLED:
        return {"enabled": False, "queued": 0, "running": 0,
                "note": "REDIS_URL nicht gesetzt — Direktpfad aktiv"}
    import redis as redis_lib

    r = redis_lib.from_url(REDIS_URL)
    pipe = r.pipeline(transaction=False)
    pipe.zcard(_QUEUE_FREE)
    pipe.zcard(_QUEUE_PAID)
    free_gesamt, paid_gesamt = pipe.execute()
    # Laufende Jobs: Einzel-Zaehl-Keys scannen (NICHT zcard auf Phantom-Keys).
    # scan_iter liefert VOLLE Key-Namen — Praefix abtrennen, damit zscore die
    # Job-ID gegen das Queue-Zset prueft.
    laufend = sorted(
        (k.decode() if isinstance(k, bytes) else str(k))[len(_ARQ_INPROG_PREFIX):]
        for k in r.scan_iter(match=_ARQ_INPROG_PREFIX + "*", count=100))
    free_r = paid_r = 0
    for jid in laufend:
        if r.zscore(_QUEUE_FREE, jid) is not None:
            free_r += 1
        elif r.zscore(_QUEUE_PAID, jid) is not None:
            paid_r += 1
    return {
        "enabled": True,
        "queued": (free_gesamt - free_r) + (paid_gesamt - paid_r),
        "running": len(laufend),
        "queues": {"free": free_gesamt - free_r,
                   "paid": paid_gesamt - paid_r},
        "in_progress": {"free": free_r, "paid": paid_r},
        "jobs": [{"job_id": jid} for jid in laufend],
    }


def _laufend_oder_wartet(r, job_id: str) -> dict | None:
    """arq-0.28-Lage eines unerledigten Jobs: laufend/wartet — None sonst.

    Laufend: Einzel-Key arq:in-progress:<job_id>. Wartet: Membership im
    NACKTEN Queue-Zset (q_free/q_paid) — NICHT 'arq:q_free' (existiert nie,
    Befund t_1a13195e).
    """
    if r.exists(_ARQ_INPROG_PREFIX + job_id):
        return {"job_id": job_id, "status": "laufend"}
    if (r.zscore(_QUEUE_FREE, job_id) is not None
            or r.zscore(_QUEUE_PAID, job_id) is not None):
        return {"job_id": job_id, "status": "wartet"}
    return None


def job_status(job_id: str) -> dict:
    """Status eines Jobs: wartet/laufend/fertig/fehlgeschlagen/unbekannt.

    'wartet' prueft die NACKTEN Queue-Zsets — der alte Code pruefte
    'arq:q_free' (existiert nie) und meldete deshalb im Fenster zwischen
    Enqueue und Worker-Pick 'unbekannt' (Befund 22.12., live 1x
    beobachtet). Bleibt trotzdem nichts gefunden: kurze Doppelpruefung
    (in-progress + Zsets + Payload), bevor 'unbekannt' gemeldet wird.
    """
    if not QUEUE_ENABLED:
        return {"job_id": str(job_id), "enabled": False,
                "note": "REDIS_URL nicht gesetzt — Direktpfad aktiv"}
    import redis as redis_lib
    from arq.jobs import deserialize_result

    r = redis_lib.from_url(REDIS_URL)
    job_id = str(job_id)
    blob = r.get(_ARQ_RESULT_PREFIX + job_id)
    if blob:
        try:
            info = deserialize_result(blob)
        except Exception:  # noqa: BLE001 — Metadaten informativ, nicht kritisch
            info = None
        # arq.models.JobResult (dataclass): attribute access, kein dict.get
        def _feld(name, default=None):
            try:
                return getattr(info, name, default)
            except Exception:  # noqa: BLE001
                return default

        # arq-Semantik (0.28): success=False + result=<Exception-Objekt> bei
        # Fehlversuchen — kein eigenes traceback-Feld. Achtung: str(TimeoutError())
        # ist LEER — deshalb success-Feld massgeblich, nicht den Text.
        erfolg = _feld("success", True)
        ergebnis = _feld("result")
        fehler_text = None
        if erfolg is False and ergebnis is not None:
            fehler_text = str(ergebnis).strip() or type(ergebnis).__name__
            fehler_text = fehler_text[:800]
        out = {"job_id": job_id,
               "status": "fehlgeschlagen" if fehler_text else "fertig",
               "function": _feld("function"),
               "enqueue_time": str(_feld("enqueue_time", "")),
               "finish_time": str(_feld("finish_time", ""))}
        if fehler_text:
            out["fehler"] = fehler_text
        elif ergebnis is not None:
            out["ergebnis"] = str(ergebnis)[:500]
        return out
    out = _laufend_oder_wartet(r, job_id)
    if out:
        return out
    # Doppelpruefung nur im Nicht-Gefunden-Pfad (Befund 22.12.): Enqueue
    # ist atomar (Payload+Zset in einem MULTI), aber ein einzelner Lesezugriff
    # kann in ein Restfenster fallen — einmal kurz nachsehen, bevor
    # 'unbekannt' gemeldet wird. Kosten: 0.2 s nur im Ausnahme-Pfad.
    time.sleep(0.2)
    out = _laufend_oder_wartet(r, job_id)
    if out:
        return out
    if r.exists(_ARQ_JOB_PREFIX + job_id):
        # Payload vorhanden, weder Zset noch in-progress: Job dem System
        # bekannt, Zustand im Uebergang — nicht 'unbekannt' melden.
        return {"job_id": job_id, "status": "wartet",
                "note": "Job-Payload vorhanden (Uebergangsfenster)"}
    return {"job_id": job_id, "status": "unbekannt"}


# ---------------------------------------------------------------- Enqueue


async def enqueue(func: str, *args, prio: str = "free", **kwargs) -> dict:
    """Task in die Queue stellen (Gradual Migration: Direktpfad ohne Redis).

    prio: 'free' (niedrige Prioritaet, Free-Tier) | 'paid' (hohe Prioritaet).
    Returns: {"queued": bool, "job_id": str|None, "ergebnis": Any|None,
              "prioritaet": str}
    """
    if not QUEUE_ENABLED:
        fn = _AKTIV.get(func)
        if fn is None:
            raise RuntimeError(f"Unbekannte Queue-Funktion: {func}")
        ergebnis = await fn({}, *args, **kwargs)
        return {"queued": False, "job_id": None, "ergebnis": ergebnis,
                "prioritaet": prio}

    from arq.connections import create_pool

    pool = await create_pool(_redis_settings())
    try:
        queue = _QUEUE_PAID if prio == "paid" else _QUEUE_FREE
        job = await pool.enqueue_job(func, *args, _queue_name=queue, **kwargs)
        return {"queued": True,
                "job_id": job.job_id if job else None,
                "ergebnis": None, "prioritaet": queue}
    finally:
        await pool.aclose()


# ---------------------------------------------------------------- Tasks

def _setze_metering_ctx(user_id: str, objekt_id: str | None = None,
                        workspace_id: str | None = None,
                        quelle: str = "verfeinerung") -> str | None:
    """v010 §06: Metering-Context für Queue-Jobs setzen.

    Löst workspace_id aus dem Objekt, falls nicht explizit gegeben.
    Gibt die aufgelöste workspace_id zurück (für Logging/Cleanup).
    """
    from . import llm, storage
    ws_id = workspace_id
    if not ws_id and objekt_id:
        try:
            obj = storage.lade_objekt(objekt_id)
            # v010 §06: workspace_id kann top-level ODER in data stehen
            # (Altbestand hat data.workspace_id, neue Objekte top-level)
            ws_id = obj.get("workspace_id") or \
                    (obj.get("data") or {}).get("workspace_id")
        except Exception:  # noqa: BLE001
            pass
    try:
        llm.set_metering_context(user_id=user_id, workspace_id=ws_id,
                                 quelle=quelle, referenz=objekt_id)
    except Exception:  # noqa: BLE001
        pass
    return ws_id



async def task_verfeinerung(ctx: dict, objekt_id: str, user_id: str,
                            modell: str | None = None,
                            wunsch: str = "") -> dict:
    """arq-Job: verfeinere_objekt (Konzept §10.1) — laeuft im Worker-Thread."""
    return await asyncio.to_thread(
        _verfeinerung_body, ctx, objekt_id, user_id, modell, wunsch)


def _verfeinerung_body(ctx, objekt_id, user_id, modell=None, wunsch="") -> dict:
    """Sync-Body: Verfeinerung ausfuehren (Modell-Routing bleibt in generator)."""
    from . import generator, llm

    _setze_metering_ctx(user_id, objekt_id, quelle="verfeinerung")
    try:
        ergebnis = generator.verfeinere_objekt(objekt_id, wunsch)
    finally:
        llm.clear_metering_context()
    log.info("task_verfeinerung objekt=%s user=%s modell=%s fertig",
             objekt_id, user_id, modell)
    return {"objekt": objekt_id,
            "erzeugt": len(ergebnis.get("erzeugt", [])),
            "modell": ergebnis.get("modell", modell),
            "roh": ergebnis}


async def task_verfeinerung_vollstaendig(ctx: dict, objekt_id: str,
                                         user_id: str) -> dict:
    """arq-Job: verfeinern_vollstaendig (Konzept §10.1a) — im Worker-Thread.

    Befund 22.12.: SYNCHRON starb der Lauf am Cloudflare-Tunnel mit HTTP 524
    (~100 s) ohne Ergebnis — keine Kinder sichtbar, keine Fehlermeldung. Der
    Queue-Pfad gibt dem Client sofort job_id; dieser Body läuft im Worker
    weiter, auch wenn der Client/die Verbindung längst weg ist.
    """
    return await asyncio.to_thread(
        _verfeinerung_vollstaendig_body, ctx, objekt_id, user_id)


def _setze_voll_status(objekt_id: str, status: str, ctx: dict | None = None,
                       fehler: str | None = None,
                       anzahl_erzeugt: int | None = None) -> None:
    """§10.1a-Lauf-Status AM OBJEKT sichtbar machen (Befund 22.12., Punkt 2).

    "Wenn der Job intern fehlschlägt, MUSS der Status am Objekt/Job sichtbar
    sein" — der Job-Status liegt in arq (job 'fehlgeschlagen' + fehler), der
    Objekt-Status überlebt auch einen Client, der die job_id verliert
    (Neuladen, Polling-Abbruch). Der Schlüssel ist reines Job-Bookkeeping und
    steht deshalb in storage._METADATA_SCHLUESSEL (kein Snapshot, keine
    Stale-Propagation). Best-Effort: Ein Schreibfehler darf den Job nicht
    kippen — der echte Ausnahmezustand wird im except-Zweig weitergereicht.
    """
    try:
        from . import storage

        obj = storage.lade_objekt(objekt_id)
        data = obj.get("data") or {}
        stempel: dict = {"status": status, "ts": int(time.time())}
        if fehler is not None:
            stempel["fehler"] = (str(fehler).strip()
                                 or type(fehler).__name__)[:500]
        if anzahl_erzeugt is not None:
            stempel["anzahl_erzeugt"] = anzahl_erzeugt
        if ctx and ctx.get("job_id"):
            stempel["job_id"] = ctx.get("job_id")
        data["verfeinern_voll_status"] = stempel
        storage.update_objekt(objekt_id, {"data": data}, user="ki",
                              propagieren=False)
    except Exception:  # noqa: BLE001 — Status-Stempel darf nie eskalieren
        log.warning("voll_status-Stempel für %s fehlgeschlagen", objekt_id,
                    exc_info=True)


def _verfeinerung_vollstaendig_body(ctx, objekt_id, user_id) -> dict:
    """Sync-Body: ganze Hierarchie von oben bauen (Konzept §10.1a).

    Fehlschlag-Pfad: Status am Objekt stempeln (fehler + job_id), dann die
    Ausnahme weiterreichen — arq markiert den Job 'fehlgeschlagen' und
    job_status() liefert beide Sichtbarkeiten aus.
    """
    from . import generator, llm

    _setze_metering_ctx(user_id, objekt_id, quelle="verfeinerung_voll")
    try:
        ergebnis = generator.verfeinern_vollstaendig(objekt_id)
    except Exception as e:  # noqa: BLE001 — Status zuerst, dann propagieren
        _setze_voll_status(objekt_id, "fehlgeschlagen", ctx=ctx, fehler=e)
        raise
    finally:
        llm.clear_metering_context()
    anzahl = ergebnis.get("anzahl_erzeugt", 0)
    _setze_voll_status(objekt_id, "fertig", ctx=ctx, anzahl_erzeugt=anzahl)
    log.info("task_verfeinerung_vollstaendig objekt=%s user=%s fertig: "
             "%d Objekt(e)", objekt_id, user_id, anzahl)
    return {"objekt": ergebnis.get("objekt", objekt_id),
            "anzahl_erzeugt": anzahl,
            "anzahl_objekte": ergebnis.get("anzahl_objekte", 0),
            "max_tiefe": ergebnis.get("max_tiefe", 0),
            "garantie": ergebnis.get("garantie", False),
            "organisch_beendet": ergebnis.get("organisch_beendet", False),
            "roh": ergebnis}


async def task_codegen(ctx: dict, objekt_id: str, user_id: str,
                       modell: str | None = None) -> dict:
    """arq-Job: generiere_code_aus_tabelle bzw. generiere_code_allgemein."""
    return await asyncio.to_thread(
        _codegen_body, ctx, objekt_id, user_id, modell)


def _codegen_body(ctx, objekt_id, user_id, modell=None) -> dict:
    """Sync-Body: Code-Gen inkl. Status-Update (wie post_generieren)."""
    from . import generator, llm

    _setze_metering_ctx(user_id, objekt_id, quelle="codegen")
    try:
        obj = generator.storage.lade_objekt(objekt_id)
        if obj.get("type") == "entscheidungstabelle":
            ergebnis = generator.generiere_code_aus_tabelle(objekt_id)
        else:
            ergebnis = generator.generiere_code_allgemein(objekt_id)
        try:
            generator.storage.update_objekt(objekt_id, {"status": "generiert"},
                                            user="ki",
                                            snapshot_action="codegen")
        except ValueError:
            pass
    finally:
        llm.clear_metering_context()
    log.info("task_codegen objekt=%s user=%s modell=%s fertig",
             objekt_id, user_id, modell)
    return {"objekt": objekt_id, "status": "generiert", "roh": ergebnis}


async def task_import(ctx: dict, dateipfad: str, user_id: str,
                      format: str = "auto") -> dict:
    """arq-Job: phasierte Import-Verarbeitung einer gespeicherten Datei."""
    return await asyncio.to_thread(
        _import_body, ctx, dateipfad, user_id, format)


async def task_import_laufen(ctx: dict, wurzel_id: str, dateipfad: str,
                             user_id: str) -> dict:
    """arq-Job: phasierten Import-Flow auf bestehender Wurzel ausfuehren (§18.10)."""
    return await asyncio.to_thread(
        _import_laufen_body, ctx, wurzel_id, dateipfad, user_id)


def _import_laufen_body(ctx, wurzel_id, dateipfad, user_id) -> dict:
    """Sync-Body: phasierter Import-Flow auf bestehender Wurzel (Queue-Variante).

    _phasiert_import_laufen behandelt Fehler pro Schritt intern und rueckt
    den Wurzel-Status nur auf 'fehler' — hier setzen wir zusaetzlich 'fertig',
    wenn kein Fehler-Detail vorliegt (Polling-Vertrag des Upload-Endpoints).
    """
    from pathlib import Path

    from . import import_handler, llm, storage

    _setze_metering_ctx(user_id, wurzel_id, quelle="import")
    try:
        pfad = Path(dateipfad)
        import_handler._phasiert_import_laufen(wurzel_id, pfad)
        obj = import_handler.storage.lade_objekt(wurzel_id)
        data = obj.get("data") or {}
        if not data.get("import_fehler"):
            data["import_status"] = "fertig"
            data.pop("import_fehler", None)
            import_handler.storage.update_objekt(
                wurzel_id, {"data": data}, user="ki", snapshot_action="import")
    except storage.ObjektNichtGefunden:
        log.warning("task_import_laufen: Wurzel fehlt: %s", wurzel_id)
        raise
    finally:
        llm.clear_metering_context()
    log.info("task_import_laufen wurzel=%s pfad=%s user=%s fertig",
             wurzel_id, dateipfad, user_id)
    return {"wurzel_id": wurzel_id, "pfad": dateipfad, "status": "fertig"}


def _import_body(ctx, dateipfad, user_id, format_="auto") -> dict:
    """Sync-Body: phasierten Import synchron ausfuehren (§18.10)."""
    from pathlib import Path

    from . import import_handler

    pfad = Path(dateipfad)
    wurzel_id = import_handler._phasiert_import_synchron(pfad)
    log.info("task_import pfad=%s user=%s format=%s fertig",
             dateipfad, user_id, format_)
    return {"pfad": dateipfad, "wurzel_id": wurzel_id, "format": format_}


# ---------------------------------------------------------------- Chat (§3.1 async)


async def task_chat_antwort(ctx: dict, session_id: str, workspace_id: str,
                            user_id: str, nachricht: str,
                            a2a_zustand_json: str,
                            anhaenge_meta_json: str) -> dict:
    """arq-Job: Sidecar-Chat-Antwort asynchron ermitteln (Befund 22.12.).

    Der synchrone Chat-Endpoint (POST /api/chat/sessions/{id}/message) überlebte
    die ~180 s Gateway-Zeitgrenze nicht: HTTP 502, der Sidecar-Agent bricht mitten
    in der Arbeit ab (Objekte anlegen, Code ausführen) — 0 Ergebnisse, der User
    sieht nur einen Gateway-Fehler ohne Kontext.

    Dieser Job kapselt den A2A-Call im Worker: der Endpoint gibt sofort
    {queued: true, job_id} zurück, der Client pollt /api/queue/jobs/{job_id}.
    Der Job läuft im selben Prozess (shared event loop + DB-Pool); nur der
    sync-httpx-A2A-Call wird in asyncio.to_thread ausgelagert.
    """
    import json as _json

    from . import a2a_client, database, llm
    from .routers import chat_v008

    # v010 §06: Metering-Context für Chat-Jobs (A2A-Sidecar-Pfad)
    llm.set_metering_context(user_id=user_id, workspace_id=workspace_id,
                             quelle="chat", referenz=str(session_id))
    # 1) Schema für den Workspace lösen
    schema = await database.workspace_schema_name(workspace_id)
    if schema == database._SHARED_DATA_SCHEMA:
        raise RuntimeError(f"Unbekannter Workspace: {workspace_id}")
    await chat_v008._sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfügbar")

    a2a_zustand = _json.loads(a2a_zustand_json) if a2a_zustand_json else {}
    anhaenge = _json.loads(anhaenge_meta_json) if anhaenge_meta_json else []

    # 2) A2A-Nachricht aufbauen (KOMPAKT_PROMPT bei erster Nachricht)
    anhang_block = chat_v008._anhaenge_kontext_block(anhaenge) if anhaenge else ""
    if not a2a_zustand.get("intro_sent"):
        text_send = f"{chat_v008.KOMPAKT_PROMPT}\n\n---\n\n{nachricht}{anhang_block}"
    else:
        text_send = f"{nachricht}{anhang_block}"

    meta = {
        "source": "aistudio-test-chat-v008",
        "guardrails": {
            "forbidden_tools": chat_v008.FORBIDDEN_TOOLS,
            "allowed_tools": chat_v008.ALLOWED_TOOLS,
            "policy": "no_env_or_secrets,no_unethical_dev,no_law_violations",
        },
    }
    kontext_id = chat_v008._a2a_kontext_id(str(session_id))

    # 3) A2A an den Sidecar (sync httpx → Thread)
    try:
        antwort = await asyncio.to_thread(
            a2a_client.sende, text_send,
            kontext_id=kontext_id, meta=meta)
    except a2a_client.A2AFehler as e:
        # Fehlschlag sichtbar machen: System-Nachricht im Chat-Verlauf
        sys_text = (f"Sidecar nicht erreichbar bzw. Antwort-Timeout: "
                    f"{str(e)[:300]}")
        await chat_v008._speichere_nachricht(
            pool, schema, session_id, workspace_id, "system", sys_text,
            {"sidecar_fehler": True, "job_id": ctx.get("job_id")})
        raise

    # 4) Sidecar-Antwort persistieren (Secrets geschwärzt)
    antwort_text = chat_v008.schwaerze_secrets(antwort.get("text") or "")
    a2a_zustand["intro_sent"] = True
    a2a_zustand["a2a_agent"] = antwort.get("agent")

    await pool.execute(
        f'UPDATE "{schema}".chat_sessions SET a2a_session_state = $2::jsonb, '
        'updated_at = NOW() WHERE id::text = $1',
        str(session_id),
        _json.dumps(a2a_zustand, ensure_ascii=False))

    a2a_meta = {
        "a2a": {
            "agent": antwort.get("agent"),
            "task_id": antwort.get("task_id"),
            "context_id": antwort.get("context_id"),
            "zustand": antwort.get("zustand"),
        },
        "guardrails_angewandt": True,
        "job_id": ctx.get("job_id"),
    }
    await chat_v008._speichere_nachricht(
        pool, schema, session_id, workspace_id, "sidecar",
        antwort_text, a2a_meta)

    log.info("task_chat_antwort session=%s user=%s fertig",
             session_id, user_id)
    return {"session_id": session_id,
            "text_laenge": len(antwort_text),
            "agent": antwort.get("agent")}


# ---------------------------------------------------------------- Worker


async def _startup(ctx: dict) -> None:
    log.info("KiDevWorker: Startup")


async def _shutdown(ctx: dict) -> None:
    log.info("KiDevWorker: Shutdown")


class KiDevWorker:
    """arq-Worker-Konfiguration (Konzept §19.9).

    Wird vom Lifespan-Runner in main.py mit expliziter queue_name instantiiert
    (Paid-Worker -> q_paid, Free-Worker -> q_free) — arq 0.28 pollt pro Worker
    genau EINE Queue. `functions` sind die async-Tasks (task_*), die intern
    in Threads mit eigenem Loop laufen (s.o.).
    """

    functions = [task_verfeinerung, task_verfeinerung_vollstaendig,
                 task_codegen, task_import, task_import_laufen,
                 task_chat_antwort]
    on_startup = _startup
    on_shutdown = _shutdown
    redis_settings = staticmethod(_redis_settings)
    max_jobs = 1
    poll_delay = 0.5
    burst = False

    # queue_name wird pro Instanz vom Lifespan-Runner gesetzt (main.py) —
    # NICHT hier fixieren.


_AKTIV = {"task_verfeinerung": task_verfeinerung,
          "task_verfeinerung_vollstaendig": task_verfeinerung_vollstaendig,
          "task_codegen": task_codegen,
          "task_import": task_import,
          "task_import_laufen": task_import_laufen,
          "task_chat_antwort": task_chat_antwort}


# ---------------------------------------------------------------- Öffn. API


async def queue_verfeinerung(objekt_id: str, user_id: str,
                             modell: str | None = None,
                             wunsch: str = "",
                             prio: str | None = None) -> dict:
    """Verfeinerung in die Queue (Batch — Konzept §19.9).

    prio: explizit ('free'/'paid', vom Endpoint via tier_prio(user-dict))
    oder None -> DEFAULT_PRIO-Verhalten von tier_prio (user_id allein
    tragt kein Tier — Endpunkte reichen prio aus get_current_user durch).
    """
    return await enqueue("task_verfeinerung", objekt_id, user_id,
                         modell=modell, wunsch=wunsch,
                         prio=prio or tier_prio(user_id))


async def queue_codegen(objekt_id: str, user_id: str,
                        modell: str | None = None,
                        prio: str | None = None) -> dict:
    """Code-Generierung in die Queue (Batch — Konzept §19.9)."""
    return await enqueue("task_codegen", objekt_id, user_id,
                         modell=modell, prio=prio or tier_prio(user_id))


async def queue_verfeinerung_vollstaendig(objekt_id: str, user_id: str,
                                          prio: str | None = None) -> dict:
    """Vollständige Verfeinerung in die Queue (§10.1a — Befund 22.12.).

    Der synchrone Lauf überlebte die ~100 s des Cloudflare-Tunnels nicht
    (HTTP 524, Job ohne Ergebnis): deshalb derselbe Batch-Pfad wie bei
    /verfeinern — sofortiges job_id, Client pollt /api/queue/jobs/{job_id}
    bzw. den Objekt-Status (data.verfeinern_voll_status).
    """
    return await enqueue("task_verfeinerung_vollstaendig", objekt_id, user_id,
                         prio=prio or tier_prio(user_id))


# ---------------------------------------------------------------- Tier (§19.9)


DEFAULT_PRIO = "free"


def tier_prio(user: dict | str | None) -> str:
    """Prioritaets-Queue aus subscription.tier bestimmen (Konzept §19.9).

    Paid-Tier -> 'paid' (q_paid, bevorzugt bedient), Free/ohne -> 'free'.
    Akzeptiert das get_current_user-Dict ODER eine rohe user_id (Fallback,
    falls der Endpoint kein User-Dict hat) — 'free' ist der sichere Default.
    """
    if isinstance(user, dict):
        tier = ((user.get("subscription") or {}).get("tier") or "").lower()
        if tier not in ("", "kostenlos", "free", "starter"):
            return "paid"
    return DEFAULT_PRIO


async def queue_import_laufen(wurzel_id: str, dateipfad: str, user_id: str,
                              prio: str | None = None) -> dict:
    """Phasierten Import fuer bereits angelegte Wurzel in die Queue (§18.10).

    Wird vom Import-Upload-Endpoint genutzt: Datei+Wurzel existieren schon,
    der Job durchlaeuft nur den phasierten Analyse-Flow.
    """
    return await enqueue("task_import_laufen", wurzel_id, dateipfad,
                         user_id, prio=prio or tier_prio(user_id))


async def queue_import(dateipfad: str, user_id: str,
                       format: str = "auto",
                       prio: str | None = None) -> dict:
    """Phasierten Import in die Queue (Batch — Konzept §19.9)."""
    return await enqueue("task_import", dateipfad, user_id,
                         format=format, prio=prio or tier_prio(user_id))


async def queue_chat_antwort(session_id: str, workspace_id: str,
                             user_id: str, nachricht: str,
                             a2a_zustand_json: str,
                             anhaenge_meta_json: str,
                             prio: str | None = None) -> dict:
    """Sidecar-Chat-Antwort in die Queue (Befund 22.12. — §3.1 async).

    Der synchrone Chat-Endpoint überlebte die ~180 s Gateway-Zeitgrenze nicht
    (502, Agent-Arbeit stirbt ohne Ergebnis): deshalb derselbe Batch-Pfad wie
    bei /verfeinern — sofortiges job_id, Client pollt /api/queue/jobs/{job_id}.
    Der Job speichert die Sidecar-Antwort direkt in chat_messages; der Client
    lädt den Verlauf neu, sobald der Job fertig ist.
    """
    return await enqueue("task_chat_antwort", session_id, workspace_id,
                         user_id, nachricht, a2a_zustand_json,
                         anhaenge_meta_json,
                         prio=prio or tier_prio(user_id))
