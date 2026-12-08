# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Objekt-Snapshots / Undo (Phase 6, Konzept §14 erweitert).

Bevor `update_objekt()` ein Objekt überschreibt (KI-Verfeinerung, CodeGen,
manuelle Bearbeitung, Import), wird ein Snapshot des KOMPLETTEN `objekt.json`
abgelegt. Der Nutzer kann ein Objekt damit auf einen früheren Stand
zurückrollen — unabhängig von den Teilbaum-Snapshots aus `versionierung.py`
(die ganze Projekt-Verläufe pro Verfeinerungsschritt sichern).

Ablage (Flat-File, immer geschrieben):
    data/objekte/<oid>/snapshots/snap-<uuid>.json
    {"id", "objekt_id", "data_vorher" (= komplettes objekt.json),
     "user", "action", "timestamp"}

Zusätzlich (mit Fallback → Flat-File):
    PostgreSQL-Tabelle `snapshots` (Schema aus PG_SCHEMA, database.py),
    gleiche Felder. Fehlt PG (kein DATABASE_URL, Connection-Fail, Timeout),
    läuft alles rein aus den Dateien — Gradual-Migration-Konvention wie
    kanban_tasks.

Limits (Konzept §14 Phase 6):
- max 20 Snapshots pro Objekt — älteste werden gelöscht,
- Snapshots älter als 30 Tage werden beim Speichern (gedrosselt: max. 1x/h)
  und beim Backend-Start aufgeräumt.

Löschen: `loesche_objekt()` entfernt das Objekt-Verzeichnis per rmtree und
damit auch `snapshots/` — zusätzlich räumt die PG-Seite auf.
"""
import asyncio
import concurrent.futures
import json
import logging
import time
import uuid
from pathlib import Path

from . import storage
from .config import DATA_DIR

logger = logging.getLogger(__name__)

OBJEKTE_DIR = DATA_DIR / "objekte"
SNAP_DIR_NAME = "snapshots"
MAX_SNAPSHOTS = 20
RETENTION_TAGE = 30

# Erlaubte Aktionen (Konzept §14 Phase 6). 'restore' ist der automatische
# Sicherheits-Snapshot, den `snapshot_wiederherstellen` VOR dem Zurückrollen
# des aktuellen Stands anlegt — ein Undo des Undo bleibt so möglich.
AKTION_VERFEINERN = "verfeinern"
AKTION_CODEGEN = "codegen"
AKTION_MANUAL_EDIT = "manual_edit"
AKTION_IMPORT = "import"
AKTION_NEU_GENERIEREN = "neu_generieren"
AKTION_RESTORE = "restore"

_ERLAUBTE_AKTIONEN = {
    AKTION_VERFEINERN, AKTION_CODEGEN, AKTION_MANUAL_EDIT, AKTION_IMPORT,
    AKTION_NEU_GENERIEREN, AKTION_RESTORE,
}

# Gedrosselter Cleanup: nach jedem Speichern geprüft, aber max. 1x/3600s.
_CLEANUP_MIN_ABSTAND = 3600
_LETZTER_CLEANUP: float = 0.0


class SnapshotNichtGefunden(Exception):
    """Snapshot existiert nicht (oder gehört nicht zum Objekt)."""


def _snap_dir(oid: str) -> Path:
    return storage.OBJEKTE_DIR / oid / SNAP_DIR_NAME


def _jetzt() -> str:
    """Timestamp mit Millisekunden — sortierbar auch bei gleicher Sekunde.

    Zwei Snapshots in derselben Sekunde (Queue-Lauf) würden sonst nach der
    zufälligen UUID sortiert — die Alter-Reihenfolge fürs 20er-Limit wäre
    damit falsch. datetime.isoformat(timespec='milliseconds') statt
    strftime('%f'): die libc im Container (alpine) kennt %f nicht und
    liefert das Literal zurück.
    """
    import datetime as _dt
    return _dt.datetime.now().isoformat(sep="T", timespec="milliseconds")


def _pruefe_aktion(action: str) -> None:
    if action not in _ERLAUBTE_AKTIONEN:
        raise ValueError(f"Unbekannte Snapshot-Aktion: {action}")


# ------------------------------------------------------------------ PG-Schicht

def _pg_aktiv() -> bool:
    """PG konfiguriert (DATABASE_URL gesetzt) und asyncpg importierbar?"""
    from . import config
    return config.PG_ENABLED and storage._pg_bereit()


async def _pg_snapshot_speichern(snap: dict) -> dict:
    con = await storage._pg_verbindung()
    try:
        await con.execute(
            "INSERT INTO snapshots (id, objekt_id, data_vorher, benutzer,"
            " action, timestamp) VALUES ($1, $2, $3, $4, $5, $6)"
            " ON CONFLICT (id) DO NOTHING",
            snap["id"], snap["objekt_id"],
            json.dumps(snap["data_vorher"], ensure_ascii=False),
            snap["user"], snap["action"], snap["timestamp"])
        await _pg_limit_durchsetzen(con, snap["objekt_id"])
    finally:
        await con.close()
    return {k: snap[k] for k in ("id", "objekt_id", "user", "action",
                                 "timestamp")}


async def _pg_limit_durchsetzen(con, oid: str) -> int:
    """Mehr als MAX_SNAPSHOTS: älteste Zeilen dieses Objekts löschen."""
    rows = await con.fetch(
        "SELECT id FROM snapshots WHERE objekt_id=$1"
        " ORDER BY timestamp DESC, id DESC", oid)
    geloescht = 0
    for row in rows[MAX_SNAPSHOTS:]:
        await con.execute("DELETE FROM snapshots WHERE id=$1", row["id"])
        geloescht += 1
    return geloescht


async def _pg_snapshots_lesen(oid: str) -> list[dict]:
    con = await storage._pg_verbindung()
    try:
        rows = await con.fetch(
            "SELECT id, objekt_id, benutzer AS user, action, timestamp,"
            " created_at FROM snapshots WHERE objekt_id=$1"
            " ORDER BY timestamp DESC, id DESC", oid)
    finally:
        await con.close()
    return [_pg_row_zu_meta(r) for r in rows]


def _pg_row_zu_meta(row) -> dict:
    d = dict(row)
    if isinstance(d.get("created_at"), object) and d.get("created_at"):
        try:
            d["created_at"] = str(d["created_at"])
        except Exception:  # noqa: BLE001
            d["created_at"] = None
    return {"id": d.get("id"), "objekt_id": d.get("objekt_id"),
            "user": d.get("user") or "", "action": d.get("action") or "",
            "timestamp": d.get("timestamp") or ""}


async def _pg_snapshot_laden(oid: str, snap_id: str) -> dict:
    con = await storage._pg_verbindung()
    try:
        row = await con.fetchrow(
            "SELECT id, objekt_id, benutzer AS user, action, timestamp,"
            " data_vorher FROM snapshots WHERE id=$1 AND objekt_id=$2",
            snap_id, oid)
    finally:
        await con.close()
    if row is None:
        raise SnapshotNichtGefunden(snap_id)
    d = dict(row)
    vorher = d.get("data_vorher")
    if isinstance(vorher, str):
        try:
            vorher = json.loads(vorher)
        except json.JSONDecodeError as e:
            raise SnapshotNichtGefunden(
                f"Snapshot {snap_id} korrupt: {e}") from e
    d["data_vorher"] = vorher
    return d


async def _pg_snapshot_loeschen(oid: str, snap_id: str) -> int:
    con = await storage._pg_verbindung()
    try:
        status = await con.execute(
            "DELETE FROM snapshots WHERE id=$1 AND objekt_id=$2",
            snap_id, oid)
    finally:
        await con.close()
    # asyncpg gibt 'DELETE n' zurück
    n = int(str(status).split()[-1]) if status else 0
    if n == 0:
        raise SnapshotNichtGefunden(snap_id)
    return n


async def _pg_cleanup_alt(cutoff: str) -> int:
    con = await storage._pg_verbindung()
    try:
        status = await con.execute(
            "DELETE FROM snapshots WHERE timestamp < $1", cutoff)
    finally:
        await con.close()
    try:
        return int(str(status).split()[-1]) if status else 0
    except (ValueError, IndexError):
        return 0


# --------------------------------------------------- Sync→async-Brücke (PG)
_PG_EXECUTOR: "concurrent.futures.ThreadPoolExecutor | None" = None


class PGNichtVerfuegbar(Exception):
    """PG-Aufruf fehlgeschlagen (Connection/Timeout) — Flat-File-Fallback."""


def _pg_executor():
    global _PG_EXECUTOR
    if _PG_EXECUTOR is None:
        _PG_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="snapshots-pg")
    return _PG_EXECUTOR


def _pg_sync(fn, *args, **kwargs):
    """PG-Aufruf aus Sync-Kontext (Muster wie storage._pg_laeuft).

    - Sync-Endpoints (FastAPI-Threadpool): eigener Loop per asyncio.run.
    - Aus laufendem Loop (Queue-Job): Executor-Thread mit eigenem Loop.
    - Jede echte Ausnahme → PGNichtVerfuegbar → Flat-File-Fallback.
    """
    import asyncio as _aio
    try:
        try:
            _aio.get_running_loop()
        except RuntimeError:
            return _aio.run(fn(*args, **kwargs))
        future = _pg_executor().submit(_aio.run, fn(*args, **kwargs))
        return future.result(timeout=30)
    except Exception as e:  # noqa: BLE001 — PG-Fail = Fallback
        logger.debug("Snapshots-PG-Aufruf gescheitert (%s: %s) — Fallback",
                     type(e).__name__, e)
        raise PGNichtVerfuegbar(str(e)) from e


# --------------------------------------------------------------- Flat-File

def _flat_snapshot_speichern(snap: dict) -> dict:
    d = _snap_dir(snap["objekt_id"])
    d.mkdir(parents=True, exist_ok=True)
    _schreibe_json(d / f"{snap['id']}.json", snap)
    _flat_limit_durchsetzen(snap["objekt_id"])
    _cleanup_alt_throttled()
    return {k: snap[k] for k in ("id", "objekt_id", "user", "action",
                                 "timestamp")}


def _schreibe_json(pfad: Path, daten: dict) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def _flat_alle(oid: str) -> list[dict]:
    d = _snap_dir(oid)
    if not d.is_dir():
        return []
    out: list[dict] = []
    for p in d.iterdir():
        if not p.is_file() or not p.name.endswith(".json"):
            continue
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue  # korrupte Datei: still überspringen, Liste stirbt nicht
        if payload.get("objekt_id") != oid:
            continue
        out.append(payload)
    out.sort(key=lambda s: (s.get("timestamp") or "", s.get("id") or ""),
             reverse=True)
    return out


def _flat_limit_durchsetzen(oid: str) -> int:
    snaps = _flat_alle(oid)
    geloescht = 0
    for s in snaps[MAX_SNAPSHOTS:]:
        p = _snap_dir(oid) / f"{s['id']}.json"
        p.unlink(missing_ok=True)
        geloescht += 1
    return geloescht


# -------------------------------------------------------------- Öffentliche API

def snapshot_speichern(oid: str, user: str = "user",
                       action: str = AKTION_MANUAL_EDIT,
                       notiz: str = "") -> dict | None:
    """Snapshot des KOMPLETTEN objekt.json anlegen ( vor überschreibender Aktion).

    PG zuerst (falls aktiv), sonst Flat-File — und die Flat-File-Kopie wird
    zusätzlich immer geschrieben, damit die Undo-Historie Datei-Backups hat.
    Gibt die Metadaten zurück; bei vollständig fehlgeschlagenem Schreiben
    None (Schutz darf niemals die eigentliche Aktion sprengen — Aufrufer
    umschließen den Call mit try/except).
    """
    _pruefe_aktion(action)
    try:
        obj_vorher = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        return None
    snap = {
        "id": f"snap-{uuid.uuid4().hex[:12]}",
        "objekt_id": oid,
        "data_vorher": json.loads(json.dumps(obj_vorher, ensure_ascii=False)),
        "user": user or "user",
        "action": action,
        "timestamp": _jetzt(),
    }
    if notiz:
        snap["notiz"] = notiz[:200]
    meta = None
    if _pg_aktiv():
        try:
            meta = _pg_sync(_pg_snapshot_speichern, snap)
        except Exception:  # noqa: BLE001 — Fallback unten greift
            meta = None
    try:
        flat_meta = _flat_snapshot_speichern(snap)
        meta = meta or flat_meta
    except Exception as e:  # noqa: BLE001
        if meta is None:
            logger.warning("Snapshot %s konnte weder PG noch Flat-File "
                           "speichern: %s", snap["id"], e)
            return None
    return meta


def snapshots_lesen(oid: str) -> list[dict]:
    """Metadaten aller Snapshots eines Objekts, neueste zuerst (ohne Blob)."""
    if _pg_aktiv():
        try:
            return _pg_sync(_pg_snapshots_lesen, oid)
        except Exception:  # noqa: BLE001 — Fallback
            pass
    return [{"id": s["id"], "objekt_id": s["objekt_id"],
             "user": s.get("user") or "", "action": s.get("action") or "",
             "timestamp": s.get("timestamp") or "",
             "notiz": s.get("notiz") or ""}
            for s in _flat_alle(oid)]


def snapshot_laden(oid: str, snap_id: str) -> dict:
    """Kompletten Snapshot (inkl. data_vorher) laden — PG zuerst, dann Datei."""
    if _pg_aktiv():
        try:
            return _pg_sync(_pg_snapshot_laden, oid, snap_id)
        except PGNichtVerfuegbar as e:
            logger.debug("PG-Snapshot-Laden fiel auf Datei zurück (%s)", e)
        except SnapshotNichtGefunden:
            # PG antwortet, der Snap ist dort aber nicht: NICHT still in die
            # Datei fallen — dort fehlt er ebenso und würde gleich 404 werfen.
            raise
        except Exception as e:  # noqa: BLE001 — unerwartet: trotzdem Datei
            logger.debug("PG-Snapshot-Laden unerwarteter Fehler (%s)", e)
    p = _snap_dir(oid) / f"{snap_id}.json"
    if not p.is_file():
        raise SnapshotNichtGefunden(
            f"Snapshot nicht gefunden: {snap_id} (Objekt {oid})")
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SnapshotNichtGefunden(
            f"Snapshot {snap_id} korrupt: {e}") from e
    if payload.get("objekt_id") != oid:
        raise SnapshotNichtGefunden(
            f"Snapshot {snap_id} gehört nicht zu Objekt {oid}")
    return payload


def snapshot_wiederherstellen(oid: str, snap_id: str,
                              user: str = "user") -> dict:
    """Objekt auf den Stand vor Snapshot `snap_id` zurückrollen.

    1. Sicherheits-Snapshot des AKTUELLEn Stands (action='restore') — der
       wiederhergestellte Zustand ist damit selbst wieder undo-bar.
    2. objekt.json aus `data_vorher` zurückschreiben (+ renderung + Index).
    3. Historie-Eintrag action='restore' auf dem Objekt.
    """
    snap = snapshot_laden(oid, snap_id)
    vorher = snap.get("data_vorher")
    if not isinstance(vorher, dict) or nicht_vollstaendig(vorher):
        raise SnapshotNichtGefunden(
            f"Snapshot {snap_id} enthält kein wiederherstellbares objekt.json")
    safety = snapshot_speichern(oid, user=user, action=AKTION_RESTORE,
                                notiz=f"Sicherung vor Restore von {snap_id}")
    restauriert = dict(vorher)
    restauriert["modified"] = _jetzt()
    storage._schreibe_json(storage.OBJEKTE_DIR / oid / "objekt.json",
                           restauriert)
    storage._schreibe_renderung(restauriert)
    storage._aktualisiere_index(restauriert)
    storage.mit_historie(oid, {
        "ts": int(time.time()), "user": user or "user",
        "action": "restore", "field": "data",
        "old": snap.get("timestamp"), "new": restauriert.get("modified"),
        "reason": f"Snapshot '{snap_id}' vom {snap.get('timestamp')} "
                  f"(aktion={snap.get('action')}) wiederhergestellt"
                  + (f"; Sicherung: {safety['id']}" if safety else "")})
    return {"objekt_id": oid, "snapshot": snap_id,
            "safety_snapshot": (safety or {}).get("id"),
            "aktion": snap.get("action"),
            "snapshot_zeit": snap.get("timestamp"),
            "wiederhergestellt": True}


def nicht_vollstaendig(obj: dict) -> bool:
    """Plausibilität: ein restaurierbares objekt.json braucht id/type/status."""
    return not (isinstance(obj, dict) and obj.get("id") and obj.get("type")
                and "status" in obj)


def snapshot_loeschen(oid: str, snap_id: str) -> dict:
    """Einen einzelnen Snapshot löschen (PG + Flat-File best-effort)."""
    geloescht = False
    if _pg_aktiv():
        try:
            _pg_sync(_pg_snapshot_loeschen, oid, snap_id)
            geloescht = True
        except Exception:  # noqa: BLE001 — evtl. nur in Datei vorhanden
            pass
    p = _snap_dir(oid) / f"{snap_id}.json"
    if p.is_file():
        p.unlink()
        geloescht = True
    if not geloescht:
        raise SnapshotNichtGefunden(
            f"Snapshot nicht gefunden: {snap_id} (Objekt {oid})")
    return {"objekt_id": oid, "snapshot": snap_id, "geloescht": True}


def loesche_snapshots_von(oid: str) -> int:
    """Alle Snapshots eines Objekts löschen (beim Objekt-Delete)."""
    n = 0
    if _pg_aktiv():
        async def _pg_all():
            con = await storage._pg_verbindung()
            try:
                status = await con.execute(
                    "DELETE FROM snapshots WHERE objekt_id=$1", oid)
            finally:
                await con.close()
            try:
                return int(str(status).split()[-1]) if status else 0
            except (ValueError, IndexError):
                return 0
        try:
            n = _pg_sync(_pg_all)
        except Exception:  # noqa: BLE001 — Flat-File-Abräumen läuft weiter
            pass
    d = _snap_dir(oid)
    import shutil
    if d.is_dir():
        shutil.rmtree(d, ignore_errors=True)
    return n


def cleanup_alt(force: bool = False) -> int:
    """Snapshots älter als RETENTION_TAGE löschen (alle Objekte, best effort).

    Gerufen beim Backend-Startup (force=True) und nach jedem Speichern
    (gedrosselt auf 1x/Stunde). Fehler werden geloggt, nicht geworfen.
    """
    global _LETZTER_CLEANUP
    jetzt_monot = time.monotonic()
    if not force and (jetzt_monot - _LETZTER_CLEANUP) < _CLEANUP_MIN_ABSTAND:
        return 0
    _LETZTER_CLEANUP = jetzt_monot
    cutoff = time.strftime(
        "%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - RETENTION_TAGE * 86400))
    n = 0
    if _pg_aktiv():
        try:
            n += _pg_sync(_pg_cleanup_alt, cutoff)
        except Exception:  # noqa: BLE001
            pass
    try:
        _objekte_dir = storage.OBJEKTE_DIR
        if _objekte_dir.is_dir():
            for verz in _objekte_dir.iterdir():
                if not verz.is_dir():
                    continue
                d = verz / SNAP_DIR_NAME
                if not d.is_dir():
                    continue
                for p in d.iterdir():
                    if not p.is_file() or not p.name.endswith(".json"):
                        continue
                    try:
                        payload = json.loads(p.read_text(encoding="utf-8"))
                    except (json.JSONDecodeError, OSError):
                        continue
                    if (payload.get("timestamp") or "") < cutoff:
                        try:
                            p.unlink()
                            n += 1
                        except OSError:
                            pass
    except Exception as e:  # noqa: BLE001 — Cleanup darf nie crashed
        logger.warning("Snapshot-Cleanup teilweise fehlgeschlagen: %s", e)
    if n:
        logger.info("Snapshot-Cleanup: %d Snapshots älter als %d Tage "
                    "gelöscht (cutoff=%s)", n, RETENTION_TAGE, cutoff)
    return n


def _cleanup_alt_throttled() -> None:
    try:
        cleanup_alt(force=False)
    except Exception:  # noqa: BLE001
        pass