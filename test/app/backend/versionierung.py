# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Versionsverwaltung: Snapshots pro Verfeinerungsschritt (Konzept §14).

Jede destruktive KI-Aktion (verfeinern, verfeinern_vollstaendig, generieren,
neu_generieren) legt vorher einen Snapshot des betroffenen Teilbaums ab.
Nutzer können bei einer schiefgegangenen Verfeinerung auf einen früheren
Stand zurückrollen.

Ablage:
- Snapshots gehören zum WURZEL-Objekt des Teilbaums (nicht zum einzelnen
  Kind). Der Nutzer rollt nie "die verfeinerung von Modul X" zurück,
  sondern "Stand des Projekts vor Schritt N".
- Pfad: data/objekte/<wurzel_id>/versions/<timestamp>_<aktion>.json
- Format: JSON mit Zeitstempel, Aktion, Auslöser-Objekt und einer
  VOLLSTÄNDIGEN Liste aller Objekte im Teilbaum (id, type, title, status,
  parent, children, links, beschreibung, data, created, modified).

Rollback:
- Erstellt selbst zuerst einen Sicherheits-Snapshot (aktion='rollback_pre').
- Ersetzt die Objekte des Teilbaums durch den Snapshot-Inhalt.
- Objekte, die nach dem Snapshot erzeugt wurden, werden NICHT gelöscht —
  sie bekommen `data.stale = true` + `data.stale_reason = 'nach Rollback
  verwaist'`. Das ist sicherer als destruktives Löschen.
- Versionen werden beim Löschen eines Projekts mitgelöscht (das
  `versions/`-Verzeichnis liegt im Wurzel-Verzeichnis, das
  `storage.loesche_objekt` via shutil.rmtree entfernt).
"""
import json
import re
import time
import uuid
from pathlib import Path

from . import storage
from .config import DATA_DIR

OBJEKTE_DIR = DATA_DIR / "objekte"

# Aktionen, die einen Snapshot auslösen. Wird in den API-Endpunkten
# als `aktion`-Parameter übergeben.
AKTION_VERFEINERN = "verfeinern"
AKTION_VERFEINERN_VOLL = "verfeinern_vollstaendig"
AKTION_GENERIEREN = "generieren"
AKTION_NEU_GENERIEREN = "neu_generieren"
AKTION_ROLLBACK_PRE = "rollback_pre"
AKTION_ROLLBACK = "rollback"

_ERLAUBTE_AKTIONEN = {
    AKTION_VERFEINERN, AKTION_VERFEINERN_VOLL,
    AKTION_GENERIEREN, AKTION_NEU_GENERIEREN,
    AKTION_ROLLBACK_PRE, AKTION_ROLLBACK,
}

# Dateiname: <yyyymmddTHHMMSS>_<aktion>_<kurzid>.json
# Ein Timestamp allein reicht nicht: zwei Aktionen in derselben Sekunde
# würden kollidieren.
_DATEI_RE = re.compile(r"^(\d{8}T\d{6})_([a-z_]+)_([0-9a-f]{6})\.json$")


class VersionNichtGefunden(Exception):
    """Snapshot-Datei existiert nicht / gehört nicht zur Wurzel."""


class RollbackFehler(Exception):
    """Rollback kann nicht ausgeführt werden (kaputtes Snapshot etc.)."""


def _versions_dir(wurzel_id: str) -> Path:
    return OBJEKTE_DIR / wurzel_id / "versions"


def _jetzt_stempel() -> str:
    return time.strftime("%Y%m%dT%H%M%S", time.localtime())


def _teilbaum_ids(wurzel_id: str) -> list[str]:
    """Alle Objekt-IDs im Teilbaum der Wurzel (inkl. Wurzel selbst).

    Zyklensicher: eine korrupte Parent-Kette läuft nicht in eine
    Endlosschleife.
    """
    objs, kinder = storage._kinder_map()
    if wurzel_id not in objs:
        raise storage.ObjektNichtGefunden(wurzel_id)
    out: list[str] = []
    gesehen: set[str] = set()
    stapel = [wurzel_id]
    while stapel:
        aktuell = stapel.pop()
        if aktuell in gesehen or aktuell not in objs:
            continue
        gesehen.add(aktuell)
        out.append(aktuell)
        stapel.extend(kinder.get(aktuell, []))
    return out


def _objekt_snapshot(oid: str) -> dict:
    """Vollständiger Zustand eines Objekts für den Snapshot."""
    o = storage.lade_objekt(oid)
    # Tiefe Kopie über JSON — verhindert, dass spätere Mutationen am
    # Live-Baum die Snapshot-Daten verändern (referentielle Gleichheit).
    return json.loads(json.dumps(o, ensure_ascii=False))


def snapshot_speichern(wurzel_id: str, aktion: str,
                       ausloeser_oid: str | None = None,
                       notiz: str = "") -> dict:
    """Snapshot des Wurzel-Teilbaums ablegen.

    `ausloeser_oid` ist das Objekt, auf dem die Aktion gestartet wurde
    (z.B. das Modul, das gerade verfeinert wird) — gespeichert zur
    Diagnose im Frontend ("Verfeinern auf 'XY'").

    Rückgabe: die Metadaten des Snapshots (id, timestamp, aktion, count).
    """
    if aktion not in _ERLAUBTE_AKTIONEN:
        raise ValueError(f"Unbekannte Snapshot-Aktion: {aktion}")
    ids = _teilbaum_ids(wurzel_id)
    objekte = [_objekt_snapshot(oid) for oid in ids]
    vid = f"{_jetzt_stempel()}_{aktion}_{uuid.uuid4().hex[:6]}"
    payload = {
        "id": vid,
        "wurzel_id": wurzel_id,
        "aktion": aktion,
        "ausloeser_oid": ausloeser_oid,
        "notiz": notiz,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
        "anzahl_objekte": len(objekte),
        "objekte": objekte,
    }
    ziel = _versions_dir(wurzel_id) / f"{vid}.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return {k: payload[k] for k in
            ("id", "wurzel_id", "aktion", "ausloeser_oid", "notiz",
             "timestamp", "anzahl_objekte")}


def _version_laden(wurzel_id: str, vid: str) -> dict:
    """Snapshot-Datei lesen + Integrität prüfen."""
    d = _versions_dir(wurzel_id)
    p = d / f"{vid}.json"
    if not p.is_file():
        raise VersionNichtGefunden(f"Version nicht gefunden: {vid}")
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise RollbackFehler(f"Snapshot {vid} ist korrupt: {e}")
    if payload.get("wurzel_id") != wurzel_id:
        raise RollbackFehler(
            f"Snapshot {vid} gehört nicht zur Wurzel {wurzel_id}")
    if not isinstance(payload.get("objekte"), list):
        raise RollbackFehler(f"Snapshot {vid}: objekte-Liste fehlt")
    return payload


def versionen_liste(wurzel_id: str) -> list[dict]:
    """Alle Snapshots einer Wurzel, neueste zuerst.

    Lässt korrupte/fremde Dateien still weg (kein Crash der Liste).
    """
    d = _versions_dir(wurzel_id)
    if not d.is_dir():
        return []
    out: list[dict] = []
    for p in sorted(d.iterdir(), reverse=True):
        if not p.is_file():
            continue
        m = _DATEI_RE.match(p.name)
        if not m:
            continue
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if payload.get("wurzel_id") != wurzel_id:
            continue
        out.append({
            "id": payload.get("id"),
            "aktion": payload.get("aktion"),
            "ausloeser_oid": payload.get("ausloeser_oid"),
            "notiz": payload.get("notiz") or "",
            "timestamp": payload.get("timestamp"),
            "anzahl_objekte": payload.get("anzahl_objekte", 0),
        })
    return out


def _stale_marke_setzen(oid: str, grund: str) -> None:
    """Objekt als 'nach Rollback verwaist' markieren (statt zu löschen)."""
    try:
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        return
    data = dict(obj.get("data") or {})
    data["stale"] = True
    data["stale_reason"] = grund
    storage.update_objekt(oid, {"data": data}, user="ki", propagieren=False)


def _wiederherstellen(payload_obj: dict) -> None:
    """Ein einzelnes Objekt aus dem Snapshot zurückschreiben.

    Schreibt objekt.json + Index neu; Historie bekommt einen
    'rollback'-Eintrag. Parent-Verweise werden auf den Snapshot-Stand
    gebracht (children-Listen sind Teil des Snapshots).
    """
    oid = payload_obj["id"]
    ziel = storage.OBJEKTE_DIR / oid / "objekt.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    # modified auf jetzt setzen, damit der Baum danach frisch aussieht
    payload_obj = dict(payload_obj)
    payload_obj["modified"] = time.strftime(
        "%Y-%m-%dT%H:%M:%S", time.localtime())
    ziel.write_text(json.dumps(payload_obj, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    storage._schreibe_renderung(payload_obj)
    storage._aktualisiere_index(payload_obj)


def rollback(wurzel_id: str, vid: str) -> dict:
    """Teilbaum auf den Snapshot `vid` zurücksetzen.

    1. Sicherheits-Snapshot des aktuellen Stands (rollback_pre).
    2. Alle Objekte des Snapshots werden wiederhergestellt.
    3. Objekte, die NACH dem Snapshot erzeugt wurden (im aktuellen Teilbaum,
       aber nicht im Snapshot), bekommen stale=true statt gelöscht zu werden.
    4. Ein Snapshot des fertig zurückgerollten Zustands wird als
       rollback-Snapshot abgelegt (Nachvollziehbarkeit).

    Rückgabe: Dict mit `wiederhergestellt`, `stale_markiert`, `snapshot_pre`.
    """
    payload = _version_laden(wurzel_id, vid)
    alt_ids = {o["id"] for o in payload["objekte"]}

    # 1. aktuellen Stand sichern
    pre_meta = snapshot_speichern(
        wurzel_id, AKTION_ROLLBACK_PRE,
        ausloeser_oid=payload.get("ausloeser_oid"),
        notiz=f"Sicherung vor Rollback auf {vid}")

    # 2. Snapshot zurückschreiben
    for o in payload["objekte"]:
        _wiederherstellen(o)

    # 3. nach dem Snapshot hinzugekommene Objekte als stale markieren.
    #    Wir lesen den Teilbaum JETZT neu, weil sich children-Listen durch
    #    den Restore geändert haben können (eine gelöschte Zwischenebene
    #    hängt evtl. nicht mehr im Snapshot-Baum).
    akt_ids = set(_teilbaum_ids(wurzel_id))
    verwaist = akt_ids - alt_ids
    for oid in verwaist:
        _stale_marke_setzen(oid, grund=f"nach Rollback auf {vid} verwaist")

    # 4. Nachweis-Snapshot des zurückgerollten Stands
    snapshot_speichern(
        wurzel_id, AKTION_ROLLBACK,
        ausloeser_oid=payload.get("ausloeser_oid"),
        notiz=f"Rollback auf {vid} abgeschlossen")

    # 5. Historie auf der Wurzel
    storage.mit_historie(wurzel_id, {
        "ts": int(time.time()), "user": "user",
        "action": "rollback", "field": "versions",
        "old": pre_meta["id"], "new": vid,
        "reason": f"Rollback auf Snapshot '{vid}' "
                  f"({payload.get('aktion')}) vom {payload.get('timestamp')}",
    })

    return {
        "wurzel_id": wurzel_id,
        "version": vid,
        "wiederhergestellt": len(alt_ids),
        "stale_markiert": sorted(verwaist),
        "snapshot_pre": pre_meta["id"],
        "aktion": payload.get("aktion"),
        "zeitstempel": payload.get("timestamp"),
    }
