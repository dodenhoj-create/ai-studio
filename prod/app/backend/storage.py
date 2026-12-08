# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Objekt-Manager: CRUD auf Flat-Files (objekt.json, chat.jsonl, renderung.md).

Architektur laut Konzept §8:
- Jedes Objekt = Verzeichnis unter data/objekte/<id>/ mit:
  - objekt.json    -> strukturierte Daten (Typ, Status, Parent, Links, data)
  - chat.jsonl     -> append-only Chat-Historie (JSON Lines)
  - renderung.md   -> menschenlesbare Darstellung
- SQLite-Index (data/.ki-dev/index.db) als abgeleiteter Index — wird bei
  Änderungen inkrementell aktualisiert und kann jederzeit regeneriert werden.
"""
import asyncio
import concurrent.futures
import json
import logging
import re
import shutil
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import config
from .config import DATA_DIR, APP_DIR
from .models import KANBAN_STATUS, STATUS, TYPEN

OBJEKTE_DIR = DATA_DIR / "objekte"
# Projekte: Zugriffskontrolle (owner/mitglieder) — §19.3
# Wird NICHT beim Import fix aus DATA_DIR abgeleitet, sondern zur Laufzeit —
# so greifen Test-Patches auf DATA_DIR automatisch auch für Projekte.
def _projekte_dir() -> Path:
    return DATA_DIR / "projekte"
INDEX_DB = DATA_DIR / ".ki-dev" / "index.db"
# Kanban-Tasks liegen bewusst in einer EIGENEN SQLite-Datei: index.db ist ein
# abgeleiteter, jederzeit regenerierbarer Index (reindex() löscht sie) —
# Tasks sind dagegen Primärdaten und dürfen das nicht überleben.
KANBAN_DB = DATA_DIR / ".ki-dev" / "kanban.db"


# ---------------------------------------------------------------- Datei-IO

def _schreibe_json(pfad: Path, daten) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def _schreibe_renderung(obj: dict) -> None:
    """Mensch-lesbare Markdown-Darstellung des Objekts erzeugen (Konzept §8).

    Voller Konzept-Kreislauf (v010):
    - `data.renderung_full` (voller Markdown-Text) → als Hauptinhalt statt
      nur Beschreibung + JSON-Dump.
    - `data.source_files` (Array von Dateipfaden im Konzept-Verzeichnis) →
      '## Quelldateien'-Abschnitt mit API-Proxy-Links oben im Dokument.
    - Ohne beides: bisheriges Auto-Gen-Verhalten (Kopf + Beschreibung + JSON).
    """
    data = obj.get("data") or {}
    zeilen = [
        f"# {obj['title']}",
        "",
        f"- **Typ:** {obj['type']}",
        f"- **Status:** {obj['status']}",
        f"- **Parent:** {obj.get('parent') or '—'}",
        f"- **Erstellt:** {obj.get('created')} | **Geändert:** {obj.get('modified')}",
        "",
    ]
    quelldateien = data.get("source_files") or []
    if quelldateien:
        zeilen += ["## Quelldateien", ""]
        for p in quelldateien:
            zeilen.append(
                f"- [`{p}`](/api/konzept-datei?pfad={p})  "
                f"*(Konzept-Verzeichnis: `/app/konzept/{p}`)*")
        zeilen += [
            "",
            "Die Quelldateien liegen im gemounteten Konzept-Verzeichnis "
            "(`C:/Data/privat/AI/projekte/AI-Studio/konzept` bzw. im Container "
            "`/app/konzept`) und sind über `GET /api/konzept-datei?pfad=<pfad>` "
            "abrufbar.",
            "",
        ]
    renderung_full = data.get("renderung_full")
    if isinstance(renderung_full, str) and renderung_full.strip():
        zeilen.append(renderung_full.strip())
    else:
        zeilen += ["## Beschreibung", obj.get("beschreibung") or "—"]
        if data:
            zeilen += ["", "## Daten", "```json",
                       json.dumps(data, ensure_ascii=False, indent=2), "```"]
    p = OBJEKTE_DIR / obj["id"] / "renderung.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(zeilen) + "\n", encoding="utf-8")


# ------------------------------------------- Konzept als Datei (Kreislauf-Hook)

def _konzept_slug(titel: str) -> str:
    """Titel → Datei-Slug in kebab-case (keine Leerzeichen/Umlaute/Sonderzeichen)."""
    s = str(titel or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s[:80] or "konzept").strip("-") or "konzept"


def _konzept_versions_ordner(data: dict) -> str:
    """Konzept-Version → Verzeichnisname v00X (data.version, Default v009).

    Tolerant: 'v009'/'V009'/'9'/9 → 'v009'; ungültige Werte fallen auf v009.
    """
    raw = (data or {}).get("version")
    if raw is None:
        return "v009"
    txt = str(raw).strip().lower().lstrip("v")
    try:
        return f"v{int(txt):03d}"
    except ValueError:
        return "v009"


def _konzept_markdown(obj: dict) -> str:
    """Markdown-Volltext des Konzept-Objekts (renderung_full oder Beschreibung)."""
    data = obj.get("data") or {}
    voll = data.get("renderung_full")
    body = voll.strip() if isinstance(voll, str) and voll.strip() \
        else (obj.get("beschreibung") or "").strip()
    zeilen = [
        f"# {obj['title']}",
        "",
        f"**Objekt-ID:** `{obj['id']}` | **Typ:** {obj['type']} | "
        f"**Status:** {obj['status']} | "
        f"**Konzept-Version:** {_konzept_versions_ordner(data)}",
        "",
        "*Automatisch von der Verfeinerungs-Pipeline geschrieben "
        "(Konzept-Kreislauf-Hook).*",
        "",
        body or "(kein Inhalt)",
    ]
    return "\n".join(zeilen) + "\n"


def _schreibe_konzept_datei(obj: dict) -> str | None:
    """Konzept-Objekt als Markdown in das Konzept-Verzeichnis schreiben.

    Hook der bestehenden Verfeinerungslogik (KEINE neue Pipeline): gerufen
    bei der Erzeugung eines Konzepts (`neues_objekt`) und bei jeder
    Daten-/Beschreibungsänderung (`update_objekt`). Ziel:
    `/app/konzept/<v00X>/<slug>.md` — slug = Titel in kebab-case, v00X =
    `data.version` (Default v009).

    - Verzeichnis nicht vorhanden (Host-Dev/Tests ohne Mount) → None, still.
    - Liegt am Ziel-Pfad schon das Konzept eines ANDEREN Objekts → Kollision:
      kurze Objekt-ID als Suffix (`slug-ad3fe9.md`).
    - Returns: relativer Pfad ("v009/slug.md") oder None.
    """
    if (obj.get("type") or "") != "konzept":
        return None
    basis = Path(config.KI_KONZEPT_DIR)
    try:
        if not basis.is_dir():
            return None
    except OSError:
        return None
    verz = _konzept_versions_ordner(obj.get("data") or {})
    slug = _konzept_slug(obj.get("title"))
    ziel = basis / verz / f"{slug}.md"
    if ziel.is_file():
        try:
            marker = ziel.read_text(encoding="utf-8", errors="replace")[:400]
        except OSError:
            marker = ""
        if f"`{obj['id']}`" not in marker and f"id: {obj['id']}" not in marker:
            kurz = str(obj.get("id") or "").split("-")[-1] or "dup"
            ziel = basis / verz / f"{slug}-{kurz}.md"
    try:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(_konzept_markdown(obj), encoding="utf-8")
    except OSError as e:
        logging.warning("Konzept-Datei %s konnte nicht geschrieben werden: %s",
                        ziel, e)
        return None
    return f"{verz}/{ziel.stem}.md"



def _aktualisiere_index(obj: dict) -> None:
    """Objekt in den abgeleiteten Index schreiben (Konzept §8).

    Phase 2.5: mit PostgreSQL (`config.PG_ENABLED` → DATABASE_URL gesetzt)
    landet der Eintrag in der `objekte_index`-Tabelle, sonst im SQLite-
    Fallback (`index.db`). Die API bleibt SYNCHRON — alle Caller
    (neues/update/verschiebe/loesche_objekt, link_*, branching, collab,
    versionierung) rufen sie unverändert auf. Konvention wie Phase 2.4
    (Kanban): eigener asyncio-Loop je Aufruf + per-call Connection; jede
    PG-Ausnahme → `_PGNichtVerfuegbar` → SQLite-Fallback.
    """
    if config.PG_ENABLED and _pg_bereit():
        try:
            _pg_laeuft(_pg_index_upsert, obj)
            return
        except _PGNichtVerfuegbar:
            pass   # → SQLite-Fallback
    _sqlite_index_upsert(obj)


def _sqlite_index_upsert(obj: dict) -> None:
    """[SQLite-Fallback] Objekt in den SQLite-Index schreiben."""
    INDEX_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(INDEX_DB)
    try:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS objekte (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                parent TEXT,
                beschreibung TEXT,
                data_json TEXT,
                modified TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_objekte_parent ON objekte(parent);
        """)
        con.execute(
            "INSERT OR REPLACE INTO objekte VALUES (?,?,?,?,?,?,?,?)",
            (obj["id"], obj["type"], obj["title"], obj["status"],
             obj.get("parent"), obj.get("beschreibung"),
             json.dumps(obj.get("data") or {}, ensure_ascii=False),
             obj.get("modified")))
        con.commit()
    finally:
        con.close()


async def _pg_index_upsert(obj: dict) -> None:
    """Objekt per UPSERT in die PostgreSQL-Tabelle `objekte_index` schreiben."""
    con = await _pg_verbindung()
    try:
        await con.execute(
            "INSERT INTO objekte_index "
            "(id, type, title, status, parent, beschreibung, data_json, modified) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8) "
            "ON CONFLICT (id) DO UPDATE SET type=$2, title=$3, status=$4, "
            "parent=$5, beschreibung=$6, data_json=$7, modified=$8",
            obj["id"], obj["type"], obj["title"], obj["status"],
            obj.get("parent"), obj.get("beschreibung"),
            json.dumps(obj.get("data") or {}, ensure_ascii=False),
            obj.get("modified"))
    finally:
        await con.close()


def _entferne_aus_index(oid: str) -> None:
    """Objekt wieder aus dem abgeleiteten Index nehmen (loesche_objekt).

    Backend-Auswahl wie `_aktualisiere_index` (PG → SQLite-Fallback)."""
    if config.PG_ENABLED and _pg_bereit():
        try:
            _pg_laeuft(_pg_index_loeschen, oid)
            return
        except _PGNichtVerfuegbar:
            pass   # → SQLite-Fallback
    _sqlite_index_loeschen(oid)


def _sqlite_index_loeschen(oid: str) -> None:
    """[SQLite-Fallback] Objekt aus dem SQLite-Index löschen."""
    if not INDEX_DB.exists():
        return
    con = sqlite3.connect(INDEX_DB)
    try:
        con.execute("DELETE FROM objekte WHERE id=?", (oid,))
        con.commit()
    finally:
        con.close()


async def _pg_index_loeschen(oid: str) -> None:
    """Objekt aus der PostgreSQL-Tabelle `objekte_index` löschen."""
    con = await _pg_verbindung()
    try:
        await con.execute("DELETE FROM objekte_index WHERE id=$1", oid)
    finally:
        await con.close()


def reindex() -> int:
    """Index vollständig aus den Flat-Files regenerieren (Konzept §8).

    Phase 2.5: mit PostgreSQL wird `objekte_index` in EINER Connection neu
    aufgebaut (DELETE + executemany in einer Transaktion); ohne PostgreSQL
    gilt der SQLite-Fallback. Rückgabe: Anzahl indizierter Objekte."""
    liste: list[dict] = []
    if OBJEKTE_DIR.is_dir():
        for verz in sorted(OBJEKTE_DIR.iterdir()):
            p = verz / "objekt.json"
            if verz.is_dir() and p.is_file():
                liste.append(json.loads(p.read_text(encoding="utf-8")))
    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_index_neuaufbau, liste)
        except _PGNichtVerfuegbar:
            pass   # → SQLite-Fallback
    return _sqlite_reindex()


def _sqlite_reindex() -> int:
    """[SQLite-Fallback] SQLite-Index löschen und aus Flat-Files neu bauen."""
    INDEX_DB.parent.mkdir(parents=True, exist_ok=True)
    if INDEX_DB.exists():
        INDEX_DB.unlink()
    n = 0
    if not OBJEKTE_DIR.is_dir():
        return 0
    for verz in sorted(OBJEKTE_DIR.iterdir()):
        p = verz / "objekt.json"
        if verz.is_dir() and p.is_file():
            _sqlite_index_upsert(json.loads(p.read_text(encoding="utf-8")))
            n += 1
    return n


async def _pg_index_neuaufbau(liste: list[dict]) -> int:
    """PostgreSQL-Index leeren und aus den Flat-File-Objects neu aufbauen."""
    con = await _pg_verbindung()
    try:
        async with con.transaction():
            await con.execute("DELETE FROM objekte_index")
            await con.executemany(
                "INSERT INTO objekte_index "
                "(id, type, title, status, parent, beschreibung, data_json, "
                "modified) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
                [(o["id"], o["type"], o["title"], o["status"], o.get("parent"),
                  o.get("beschreibung"),
                  json.dumps(o.get("data") or {}, ensure_ascii=False),
                  o.get("modified")) for o in liste])
    finally:
        await con.close()
    return len(liste)


# ---------------------------------------------------------------- CRUD

class ObjektNichtGefunden(Exception):
    pass


def _pruefe_typ_status(type_: str, status: str) -> None:
    if type_ not in TYPEN:
        raise ValueError(f"Unbekannter Objekt-Typ: {type_}")
    if status not in STATUS:
        raise ValueError(f"Unbekannter Status: {status}")


def neues_objekt(type_: str, title: str, parent: str | None = None,
                 beschreibung: str = "", data: dict | None = None,
                 user: str = "user") -> dict:
    """Neues Objekt anlegen: Verzeichnis + objekt.json + renderung.md + Index.

    Bei `type_ == "idee"` wird zusaetzlich die Projekt-Berechtigung angelegt:
    `user` wird Owner und admin-Mitglied (§19.3)."""
    _pruefe_typ_status(type_, "entwurf")
    oid = f"{type_}-{uuid.uuid4().hex[:6]}"
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    obj = {
        "id": oid,
        "type": type_,
        "title": title,
        "status": "entwurf",
        "parent": parent,
        "children": [],
        "links": [],
        "created": jetzt,
        "modified": jetzt,
        "beschreibung": beschreibung,
        "data": data or {},
    }
    if parent:
        p = lade_objekt(parent)
        p.setdefault("children", [])
        if oid not in p["children"]:
            p["children"].append(oid)
        _schreibe_json(OBJEKTE_DIR / parent / "objekt.json", p)
        _aktualisiere_index(p)
    # §19.3: Projekt-Berechtigung anlegen (owner = eingeloggter User)
    if type_ == "idee":
        projekt_anlegen(oid, owner_user_id=user)
    # Konzept als Datei (Kreislauf-Hook): ein frisch erzeugtes Konzept wird
    # sofort als Markdown im Konzept-Verzeichnis abgelegt (/app/konzept/v00X/
    # SLUG.md) und der relative Pfad in data.source_files verlinkt — voller
    # Konzept-Kreislauf, Teil der Verfeinerungslogik (KEINE neue Pipeline).
    if type_ == "konzept":
        try:
            relpfad = _schreibe_konzept_datei(obj)
            if relpfad:
                neue_data = dict(obj.get("data") or {})
                liste = [str(p) for p in (neue_data.get("source_files") or [])]
                if relpfad not in liste:
                    liste.insert(0, relpfad)
                neue_data["source_files"] = liste
                obj["data"] = neue_data
        except Exception:  # noqa: BLE001 — Kreislauf-Hook darf Erzeugung nie sprengen
            logging.warning("Konzept-Datei-Hook für %s fehlgeschlagen",
                            oid, exc_info=True)
    _schreibe_json(OBJEKTE_DIR / oid / "objekt.json", obj)
    _schreibe_renderung(obj)
    _aktualisiere_index(obj)
    return obj


def lade_objekt(oid: str) -> dict:
    p = OBJEKTE_DIR / oid / "objekt.json"
    if not p.is_file():
        raise ObjektNichtGefunden(oid)
    return json.loads(p.read_text(encoding="utf-8"))


def update_objekt(oid: str, felder: dict, user: str = "user",
                  propagieren: bool = True,
                  snapshot_action: str | None = None) -> dict:
    """Objekt patchen (parent, title, beschreibung, status, data, links) + Historie.

    `propagieren=False` unterdrückt die Stale-Propagation (§18.14). Genau das
    braucht das Markieren der abhängigen Objekte selbst — sonst würde jede
    Markierung eine neue Propagation auslösen (Endlosschleife).

    Phase 6 (Undo): Bei jeder FACHLICHEN Änderung (data-Schlüssel außerhalb
    _METADATA_SCHLUESSEL, title, beschreibung, status, links) wird VOR dem
    Überschreiben automatisch ein Objekt-Snapshot gespeichert — der `action`
    stammt aus `snapshot_action` (verfeinern/codegen/manual_edit/import) oder
    wird aus `user` abgeleitet (ki → verfeinern, sonst manual_edit).
    """
    obj = lade_objekt(oid)
    alte_daten = dict(obj.get("data") or {})
    # Phase 6 (Undo): fachliche Änderungen vorher als Objekt-Snapshot
    # sichern. Reine Metadaten-Updates (stale-Flags, Validierer-Stempel,
    # canvas_pos — _METADATA_SCHLUESSEL) erzeugen bewusst KEINEN Snapshot,
    # sonst würde jede Stale-Markierung die Historie fluten.
    _neu_data = felder.get("data")
    _fachlich = _geaenderte_schluessel(
        alte_daten, dict(_neu_data) if isinstance(_neu_data, dict) else {})
    _feld_geaendert = any(
        f in felder and felder[f] is not None
        for f in ("title", "beschreibung", "status", "links"))
    if _fachlich or _feld_geaendert:
        try:
            from . import snapshots as _snapshots
            if snapshot_action is None:
                snapshot_action = (
                    _snapshots.AKTION_MANUAL_EDIT if user != "ki"
                    else _snapshots.AKTION_VERFEINERN)
            # Schutz darf nie das Update sprengen — Fehler hier ignorieren.
            _snapshots.snapshot_speichern(oid, user=user,
                                          action=snapshot_action,
                                          notiz="")
        except Exception:  # noqa: BLE001 — Ausfallrisiko beim Schutz vermeiden
            pass
    for f in ("title", "beschreibung", "status", "data", "links"):
        if f in felder and felder[f] is not None:
            if f == "status":
                _pruefe_typ_status(obj["type"], felder[f])
            mit_historie(oid, {"ts": int(time.time()), "user": user,
                               "action": "update", "field": f,
                               "old": obj.get(f), "new": felder[f]})
            obj[f] = felder[f]
    if "parent" in felder:
        obj = verschiebe_objekt(oid, felder["parent"], user=user)
    obj["modified"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    _schreibe_json(OBJEKTE_DIR / oid / "objekt.json", obj)
    _schreibe_renderung(obj)
    _aktualisiere_index(obj)
    # Konzept als Datei (Kreislauf-Hook): bei jeder Änderung eines Konzepts
    # die Markdown-Datei im Konzept-Verzeichnis nachziehen und den relativen
    # Pfad (einmalig) in data.source_files verlinken. Direkter JSON-Write
    # statt erneutem update_objekt → keine Rekursion, kein Snapshot-Noise.
    if obj.get("type") == "konzept":
        try:
            relpfad = _schreibe_konzept_datei(obj)
            if relpfad:
                daten = dict(obj.get("data") or {})
                liste = [str(p) for p in (daten.get("source_files") or [])
                         if str(p)]
                if relpfad not in liste:
                    liste.insert(0, relpfad)
                    daten["source_files"] = liste
                    obj["data"] = daten
                    _schreibe_json(OBJEKTE_DIR / oid / "objekt.json", obj)
                    _schreibe_renderung(obj)
                    _aktualisiere_index(obj)
        except Exception:  # noqa: BLE001 — Kreislauf-Hook darf Updates nie sprengen
            logging.warning("Konzept-Datei-Sync für %s fehlgeschlagen",
                            oid, exc_info=True)
    # Stale-Propagation (§18.14): erst NACH dem Schreiben des geänderten Objekts,
    # damit die abhängigen Objekte auf dem aktuellen Stand sind. Die
    # Markierung selbst läuft mit propagieren=False (sonst Endlosschleife).
    if propagieren and "data" in felder and felder["data"] is not None:
        try:
            markiere_abhaengige(oid, alte_daten, dict(obj.get("data") or {}))
        except Exception:  # noqa: BLE001 — Propagation darf nie ein Update sprengen
            pass
    return obj


def verschiebe_objekt(oid: str, neuer_parent: str | None,
                      user: str = "user") -> dict:
    """Objekt unter einen anderen Parent hängen (Konzept §11.3 Verschiebung).

    Ein bloßes Setzen von `parent` genügt nicht: die `children`-Listen von
    altem und neuem Parent müssen mitgezogen werden, sonst zeigt der Baum das
    Objekt an zwei Stellen (oder gar nicht). Genau das braucht die Abstraktion
    (§18.9.2), die Kinder auf das neu erzeugte Parent-Objekt umhängt.
    """
    obj = lade_objekt(oid)
    alter_parent = obj.get("parent")
    if alter_parent == neuer_parent:
        return obj
    if neuer_parent is not None:
        if neuer_parent == oid:
            raise ValueError("Ein Objekt kann nicht sein eigener Parent sein")
        neu = lade_objekt(neuer_parent)     # Existenzprüfung
        neu.setdefault("children", [])
        if oid not in neu["children"]:
            neu["children"].append(oid)
        _schreibe_json(OBJEKTE_DIR / neuer_parent / "objekt.json", neu)
        _aktualisiere_index(neu)
    if alter_parent:
        try:
            alt = lade_objekt(alter_parent)
            alt["children"] = [c for c in alt.get("children", []) if c != oid]
            _schreibe_json(OBJEKTE_DIR / alter_parent / "objekt.json", alt)
            _aktualisiere_index(alt)
        except ObjektNichtGefunden:
            pass
    mit_historie(oid, {"ts": int(time.time()), "user": user,
                       "action": "verschieben", "field": "parent",
                       "old": alter_parent, "new": neuer_parent})
    obj["parent"] = neuer_parent
    obj["modified"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    _schreibe_json(OBJEKTE_DIR / oid / "objekt.json", obj)
    _aktualisiere_index(obj)
    return obj


def loesche_objekt(oid: str, rekursiv: bool = True) -> int:
    """Objekt (und optional alle Nachfahren) löschen — Konzept §15 'Prunen'."""
    obj = lade_objekt(oid)
    geloescht = 0
    if rekursiv:
        for kind in list(obj.get("children") or []):
            try:
                geloescht += loesche_objekt(kind, rekursiv=True)
            except ObjektNichtGefunden:
                pass
    if obj.get("parent"):
        try:
            p = lade_objekt(obj["parent"])
            p["children"] = [c for c in p.get("children", []) if c != oid]
            _schreibe_json(OBJEKTE_DIR / obj["parent"] / "objekt.json", p)
            _aktualisiere_index(p)
        except ObjektNichtGefunden:
            pass
    # Phase 6: Undo-Snapshots des Objekts mitlöschen (PG best-effort +
    # snapshots/-Verzeichnis; letzteres stirbt mit dem rmtree ohnehin).
    try:
        from . import snapshots as _snapshots
        _snapshots.loesche_snapshots_von(oid)
    except Exception:  # noqa: BLE001 — Löschen darf den Delete nie blockieren
        pass
    shutil.rmtree(OBJEKTE_DIR / oid, ignore_errors=True)
    _entferne_aus_index(oid)   # Phase 2.5: PG (objekte_index), Fallback SQLite
    return geloescht + 1


def alle_objekte(user_id: str | None = None) -> list[dict]:
    """Alle Objekte lesen.

    Ohne user_id: alle Objekte (Dev-Modus / Altbestand).
    Mit user_id: nur Objekte aus Projekten, auf die der User Zugriff hat
    (§19.3 Zugriffskontrolle). Top-Level-Objekte ohne Projekt-Datei
    (owner=None, Altbestand) werden IMMER gezeigt — sonst bricht der
    Dev-Modus und alte Bestände.
    """
    if not OBJEKTE_DIR.is_dir():
        return []
    out = []
    # §19.3-Berechtigungen ueber die Projekt-WURZEL pruefen (nicht pro Objekt):
    # Der Altbestand-Fallback in _lade_projekt materialisiert sonst fuer jedes
    # Kind eine projekt.json mit owner=null (Altbestand-Schreibzugriff bei der
    # ersten Lesung), versteckt das Kind dauerhaft und verkleinert die Liste
    # mit jedem Verfeinerungslauf (t_44f51a55: 732 -> 570 Objekte). Die Wurzel
    # ist massgeblich - genau wie _pruefe_zugriff im API-Layer.
    zugriff_cache: dict[str, bool] = {}

    def _hat_wurzel_zugriff(root_id: str, user_id: str) -> bool:
        ergebnis = zugriff_cache.get(root_id)
        if ergebnis is None:
            try:
                projekt = _lade_projekt(root_id)
            except ObjektNichtGefunden:
                projekt = None
            # Altbestand ohne Projekt-Datei (owner=None) wird immer gezeigt.
            ergebnis = projekt is None or hat_zugriff(root_id, user_id, "viewer")
            zugriff_cache[root_id] = ergebnis
        return ergebnis

    for verz in sorted(OBJEKTE_DIR.iterdir()):
        p = verz / "objekt.json"
        if verz.is_dir() and p.is_file():
            obj = json.loads(p.read_text(encoding="utf-8"))
            if user_id is not None:
                # Projekt-Zugriff ueber die Wurzel des Baums pruefen (§19.3)
                root_id = obj.get("id")
                if obj.get("parent"):
                    try:
                        wurzel = finde_wurzel(obj["id"])
                        root_id = wurzel.get("id") or obj["id"]
                    except (ObjektNichtGefunden, KeyError, TypeError, ValueError):
                        root_id = obj["id"]
                if not _hat_wurzel_zugriff(root_id, user_id):
                    continue
            out.append(obj)
    return out


def _kinder_map() -> tuple[dict[str, dict], dict[str, list[str]]]:
    """Objekt-Index + Kinder-Map aus dem Bestand aufbauen.

    Returns: (objs, kinder) — objs: id → objekt-dict,
    kinder: parent_id → [children_ids] (in der Reihenfolge von children,
    falls im Parent gesetzt; sonst Disk-Reihenfolge).
    """
    objs = {o["id"]: o for o in alle_objekte()}
    kinder: dict[str, list[str]] = {}
    for o in objs.values():
        # children-Liste aus dem Parent hat Priorität (Reihenfolge)
        pass
    for o in objs.values():
        p = o.get("parent")
        if p and p in objs:
            kinder.setdefault(p, [])
            if o["id"] not in kinder[p]:
                kinder[p].append(o["id"])
    return objs, kinder


# ---------------------------------------------------------------- Projekte (§19.3)

# Rollen-Hierarchie (hoeher = mehr Rechte). Owner wird nicht in `mitglieder`
# gespeichert, sondern ueber das `owner`-Feld der Projekt-JSON abgebildet.
_ROLLE_RANK = {"viewer": 1, "editor": 2, "admin": 3}


def _projekt_pfad(projekt_id: str) -> Path:
    return _projekte_dir() / projekt_id / "projekt.json"


def _lade_projekt(projekt_id: str) -> dict:
    """Projekt-JSON laden, mit Altbestand-Fallback auf objekt.json (§19.3).

    Altbestaende: Projekte existieren nur als objekt.json unter data/objekte/.
    Dann liefert diese Funktion eine Minimal-Projekt-Struktur, die bei der
    ersten Aenderung nach data/projekte/ migriert wird.
    """
    p = _projekt_pfad(projekt_id)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    # Altbestand: aus objekt.json ableiten (owner=None -> Dev/Altbestand)
    try:
        obj = lade_objekt(projekt_id)
    except ObjektNichtGefunden:
        raise ObjektNichtGefunden(projekt_id)
    projekt = {
        "id": projekt_id,
        "owner": None,
        "mitglieder": [],
        "created": obj.get("created"),
        "modified": obj.get("modified"),
    }
    _schreibe_projekt(projekt)
    return projekt


def _schreibe_projekt(projekt: dict) -> None:
    """Projekt-JSON nach data/projekte/<id>/projekt.json schreiben."""
    pfad = _projekt_pfad(projekt["id"])
    _schreibe_json(pfad, projekt)
    projekt["modified"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def projekt_anlegen(projekt_id: str, owner_user_id: str) -> dict:
    """Neue Projekt-Berechtigung anlegen (wird bei Erzeugung aufgerufen).

    Beim Anlegen eines Projekts wird der eingeloggte User als Owner und
    zugleich als admin-Mitglied eingetragen. Owner ist NICHT in mitglieder,
    Owner-Rechte (loeschen) kommen allein aus dem owner-Feld.
    """
    projekt = {
        "id": projekt_id,
        "owner": owner_user_id,
        "mitglieder": [{"user_id": owner_user_id, "rolle": "admin"}],
        "created": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
        "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
    }
    _schreibe_projekt(projekt)
    return projekt


def hat_zugriff(projekt_id: str, user_id: str, min_rolle: str = "viewer") -> bool:
    """Darf `user_id` das Projekt mit Mindest-Rolle `min_rolle` sehen/bearbeiten?

    Reihenfolge: Owner > admin-Mitglied > editor/viewer-Mitglied. Die
    `min_rolle` wird auf die Hierarchie viewer/editor/admin gemappt. Fehlt
    die Projekt-Datei komplett (z.B. vor Migration), gilt: kein Zugriff.
    """
    if min_rolle not in _ROLLE_RANK:
        raise ValueError(f"Unbekannte Rolle: {min_rolle}")
    try:
        projekt = _lade_projekt(projekt_id)
    except ObjektNichtGefunden:
        return False
    if projekt.get("owner") == user_id:
        return True
    for m in projekt.get("mitglieder") or []:
        if m.get("user_id") == user_id:
            if _ROLLE_RANK.get(m.get("rolle"), 0) >= _ROLLE_RANK[min_rolle]:
                return True
    return False


def ist_admin(projekt_id: str, user_id: str) -> bool:
    """True, wenn user_id Owner oder admin-Mitglied ist."""
    try:
        projekt = _lade_projekt(projekt_id)
    except ObjektNichtGefunden:
        return False
    if projekt.get("owner") == user_id:
        return True
    for m in projekt.get("mitglieder") or []:
        if m.get("user_id") == user_id and m.get("rolle") == "admin":
            return True
    return False


def ist_mitglied(projekt_id: str, user_id: str) -> bool:
    """True, wenn user_id Owner oder irgendein Mitglied ist."""
    try:
        projekt = _lade_projekt(projekt_id)
    except ObjektNichtGefunden:
        return False
    if projekt.get("owner") == user_id:
        return True
    return any(m.get("user_id") == user_id
               for m in projekt.get("mitglieder") or [])


def mitglieder(projekt_id: str) -> list[dict]:
    """Alle Mitglieder des Projekts (inkl. Owner, ohne Passwort-Hash)."""
    projekt = _lade_projekt(projekt_id)
    out = []
    owner = projekt.get("owner")
    if owner:
        out.append({"user_id": owner, "rolle": "admin", "owner": True})
    for m in projekt.get("mitglieder") or []:
        if m.get("user_id") and m["user_id"] != owner:
            out.append({"user_id": m["user_id"],
                        "rolle": m.get("rolle", "viewer"),
                        "owner": False})
    return out


def mitglied_hinzufuegen(projekt_id: str, user_id: str,
                          rolle: str = "viewer") -> dict:
    """User zum Projekt hinzufuegen. Bestehende Rolle wird ueberschrieben."""
    if rolle not in _ROLLE_RANK:
        raise ValueError(f"Unbekannte Rolle: {rolle}")
    projekt = _lade_projekt(projekt_id)
    if projekt.get("owner") == user_id:
        raise ValueError("Owner ist bereits automatisch Mitglied")
    mitglieder_liste = [m for m in projekt.get("mitglieder") or []
                        if m.get("user_id") != user_id]
    mitglieder_liste.append({"user_id": user_id, "rolle": rolle})
    projekt["mitglieder"] = mitglieder_liste
    _schreibe_projekt(projekt)
    return projekt


def mitglied_entfernen(projekt_id: str, user_id: str) -> dict:
    """Mitglied aus dem Projekt entfernen. Owner kann nicht entfernt werden."""
    projekt = _lade_projekt(projekt_id)
    if projekt.get("owner") == user_id:
        raise ValueError("Owner kann nicht entfernt werden")
    before = len(projekt.get("mitglieder") or [])
    projekt["mitglieder"] = [m for m in projekt.get("mitglieder") or []
                              if m.get("user_id") != user_id]
    if len(projekt["mitglieder"]) == before:
        raise ObjektNichtGefunden(f"Mitglied nicht im Projekt: {user_id}")
    _schreibe_projekt(projekt)
    return projekt


def _filtere_zugaengliche_wurzeln(wurzeln: list[dict],
                                  user_id: str | None) -> list[dict]:
    """Wurzeln filtern: nur die behalten, auf die der User Zugriff hat.

    Wenn KEINE Projekt-JSONs existieren (frische Installation/Altbestand),
    gibt es nichts zu filtern: alle Wurzeln bleiben sichtbar (Dev-Modus).
    Sobald mindestens ein Projekt eine Berechtigung hat, fallen die anderen
    raus, ausser der User ist Owner/Mitglied oder es gibt gar keinen User.
    """
    if not user_id:
        return wurzeln
    zugaenglich = []
    for w in wurzeln:
        pfad = _projekt_pfad(w["id"])
        if pfad.is_file():
            # Explizite Berechtigung vorhanden -> pruefen
            if hat_zugriff(w["id"], user_id, "viewer"):
                zugaenglich.append(w)
        else:
            # Noch keine Projekt-JSON (Altbestand, Dev) -> sichtbar
            zugaenglich.append(w)
    return zugaenglich


def baum(user_id: str | None = None) -> dict:
    """Gesamten Objekt-Baum als verschachtelte Struktur liefern.

    Jeder Knoten trägt zusätzlich `token_schaetzung`: geschätzte Tokens für die
    Verfeinerung dieses Objekts inkl. aller Nachkommen (siehe schaetze_tokens).
    Die Werte werden in einem Durchgang memoized berechnet — nicht pro Knoten
    separat, sonst wäre der Aufruf quadratisch.

    §18.13: Prozess-Knoten tragen zusätzlich `prozess_ebene`/`max_prozess_ebene`
    (die Root-Overrides aus der Wurzel auswertend) — Basis für die P1–P4-Badges
    und den "nächste Verfeinerung → Implementierung"-Hinweis im Frontend.

    §19.3: Wenn `user_id` gesetzt ist, werden nur Wurzeln geliefert, auf die
    der User Zugriff hat (Owner oder Mitglied). Ganz ohne Projekt-Berechtigungen
    (Altbestand) bleibt alles sichtbar (Dev-Modus).
    """
    from .generator import _prozess_ebene_kontext  # späte Kopplung, §18.13
    objs, kinder = _kinder_map()
    schaetzungen = token_schaetzungen(objs, kinder)

    def knoten(oid: str) -> dict:
        o = dict(objs[oid])
        o["children"] = [knoten(k) for k in kinder.get(oid, [])]
        o["token_schaetzung"] = schaetzungen.get(oid, 0)
        if o.get("type") == "prozess":
            try:
                ebene, _max = _prozess_ebene_kontext(o)
                o["prozess_ebene"] = ebene
                o["max_prozess_ebene"] = _max
            except Exception:
                pass  # Bestand ohne Pfad: Frontend nutzt den Default
        return o

    wurzeln = [knoten(oid) for oid, o in objs.items()
               if not (o.get("parent") in objs)]
    wurzeln = _filtere_zugaengliche_wurzeln(wurzeln, user_id)
    return {"wurzeln": wurzeln, "anzahl": len(objs)}


# ---------------------------------------------------------------- Token-Schätzung

def _eigene_tokens(obj: dict) -> int:
    """Kosten eines einzelnen Objekts: JSON-Inhalt + Basis-Kosten des Typs."""
    from .models import TOKEN_KOSTEN, ZEICHEN_JE_TOKEN
    inhalt = json.dumps(obj.get("data") or {}, ensure_ascii=False, sort_keys=True)
    zeichen = (len(inhalt) + len(obj.get("beschreibung") or "")
               + len(obj.get("title") or ""))
    return zeichen // ZEICHEN_JE_TOKEN + TOKEN_KOSTEN.get(obj.get("type"), 100)


def _subtree_tokens(oid: str, echte: dict[str, int], objs: dict[str, dict],
                    kinder: dict[str, list[str]], cache: dict[str, int],
                    laufend: set[str]) -> int:
    """Objekt + alle Nachkommen, memoized. `laufend` bricht Zyklen ab."""
    if oid in cache:
        return cache[oid]
    if oid in laufend:          # korrupte Struktur: Zyklus, kein Endloslauf
        return 0
    laufend.add(oid)
    summe = echte.get(oid, 0)
    for kind_id in kinder.get(oid, []):
        if kind_id in objs:
            summe += _subtree_tokens(kind_id, echte, objs, kinder, cache, laufend)
    laufend.discard(oid)
    cache[oid] = summe
    return summe


def token_schaetzungen(objs: dict[str, dict],
                       kinder: dict[str, list[str]] | None = None) -> dict[str, int]:
    """Token-Schätzung pro Objekt inkl. Nachkommen für einen geladenen Bestand."""
    if kinder is None:
        _, kinder = _kinder_map()
    echte = {oid: _eigene_tokens(o) for oid, o in objs.items()}
    cache: dict[str, int] = {}
    for oid in objs:
        _subtree_tokens(oid, echte, objs, kinder, cache, set())
    return cache


def schaetze_tokens(oid: str) -> dict:
    """Geschätzte Tokens für die Verfeinerung von `oid` inkl. aller Nachkommen.

    Rechenweg: JSON-Inhalt (data + Titel + Beschreibung) aller Objekte im
    Subtree / 4 Zeichen je Token, plus Basis-Kosten je Objekt-Typ
    (siehe models.TOKEN_KOSTEN).

    Rückgabe: {"tokens": int, "subtree": int, "objekt": oid}
    """
    lade_objekt(oid)            # Existenzprüfung (wirft ObjektNichtGefunden)
    objs, kinder = _kinder_map()
    token_map = token_schaetzungen(objs, kinder)

    # Subtree-Größe separat zählen (robust gegen doppelte Eltern-Verweise)
    gesehen: set[str] = set()
    stapel = [oid]
    while stapel:
        aktuell = stapel.pop()
        if aktuell in gesehen:
            continue
        gesehen.add(aktuell)
        stapel.extend(kinder.get(aktuell, []))
    return {"tokens": token_map.get(oid, 0), "subtree": len(gesehen), "objekt": oid}


def pfad_nach_oben(oid: str) -> list[dict]:
    """Kontext-Pfad: Objekt + alle Vorfahren (Konzept §4)."""
    kette = []
    aktuell = oid
    while aktuell:
        try:
            obj = lade_objekt(aktuell)
        except ObjektNichtGefunden:
            break
        kette.append(obj)
        aktuell = obj.get("parent")
    return kette  # [Objekt selbst, Parent, Großelternteil, ...]


def finde_wurzel(oid: str) -> dict:
    kette = pfad_nach_oben(oid)
    return kette[-1] if kette else lade_objekt(oid)


# ------------------------------------------------- Stale-Propagation (§18.14)
# Beim Ändern eines Governance-Objekts (Entscheidungstabelle, Build Standard auf
# der Wurzel) wird die abhängige Implementierung invalidiert: betroffene Objekte
# bekommen `data.stale = true` + `data.stale_reason`. Der Zustand ist generisch
# (§18.14.3) — nur der Grund unterscheidet sich.
#
# Regeln (Konzept §18.14.2/§18.14.3):
#  1. ET geändert  -> direkte `code`-Kinder der ET, `code`-Kinder von Modulen, die
#     Kinder der ET sind, und Objekte mit der ET in `data.depends_on_ids` (Cross-
#     References) werden stale.
#  2. Build Standard geändert -> ALLE `code`-Objekte des Projekts (docker-files).
#  3. `code` geändert -> die zugehörigen `test`-Objekte (Geschwister) werden stale.
#  4. Datenmodell geändert -> `code`-Kinder (generisch, gleiche Baum-Regel).
#
# Verglichen wird der GESAMTE `data`-Block vor/nach dem Update — jede fachliche
# Datenänderung zählt. Title/Beschreibung/Status lösen bewusst nichts aus.

# Änderungen an diesen Schlüsseln sind reine Metadaten (kein fachlicher Inhalt)
# und dürfen keine Propagation auslösen.
_METADATA_SCHLUESSEL = frozenset({
    "stale", "stale_reason", "validated", "validation_error",
    "validation_output", "validated_at", "pfad", "sprache",
    "recommended", "begruendung", "blueprint_match", "loesung",
    "blueprint_begruendung", "ausfuellen", "abstrahiert_von",
    "abstrahiert_von_alle", "abstraktion_ebene", "prozess_ebene",
    # §Frontend: Canvas-Position (§Freie Objekt-Positionierung) — ein Ziehen im
    # Canvas ist keine fachliche Änderung und darf keine Stale-Propagation
    # (§18.14) auslösen.
    "canvas_pos",
})


def _stale_ist(data: dict) -> bool:
    """Ist das Stale-Flag gesetzt? (tolerant: true/True/1)"""
    return str(data.get("stale")).lower() in ("1", "true", "yes", "on")


def _fachliche_aenderung(alt: dict, neu: dict) -> bool:
    """True, wenn sich ein fachlicher `data`-Wert geändert hat (§18.14).

    `stale`/`stale_reason` selbst und die reinen Metadaten zählen nicht — sonst
    würde das Zurücksetzen eines Stale-Flags eine neue Propagation auslösen.
    """
    return bool(_geaenderte_schluessel(alt, neu))


def _geaenderte_schluessel(alt: dict, neu: dict) -> set[str]:
    """Fachliche data-Schlüssel, deren Wert sich geändert hat (ohne Metadaten)."""
    schluessel = (set(alt) | set(neu)) - _METADATA_SCHLUESSEL
    return {k for k in schluessel if alt.get(k) != neu.get(k)}


def markiere_stale(oid: str, grund: str) -> bool:
    """Objekt als stale markieren (idempotent). True, wenn sich etwas änderte.

    Schreibt `data.stale = true` + `data.stale_reason` mit `propagieren=False`
    (die Markierung darf keine weitere Propagation auslösen) und protokolliert
    den Vorgang in der Historie (§14.3).
    """
    try:
        obj = lade_objekt(oid)
    except ObjektNichtGefunden:
        return False
    data = dict(obj.get("data") or {})
    if _stale_ist(data) and data.get("stale_reason") == grund:
        return False
    data["stale"] = True
    data["stale_reason"] = grund
    update_objekt(oid, {"data": data}, user="ki", propagieren=False)
    mit_historie(oid, {"ts": int(time.time()), "user": "ki",
                       "action": "stale", "field": "data", "old": False,
                       "new": {"stale": True, "stale_reason": grund},
                       "reason": grund})
    return True


def loesche_stale(oid: str) -> bool:
    """Stale-Flags eines Objekts entfernen ('Neu generieren', §18.14.2 Punkt 5).

    True, wenn tatsächlich Flags entfernt wurden. Läuft mit propagieren=False
    (das Entfernen ist keine fachliche Änderung, siehe _METADATA_SCHLUESSEL).
    """
    try:
        obj = lade_objekt(oid)
    except ObjektNichtGefunden:
        return False
    data = dict(obj.get("data") or {})
    if "stale" not in data and "stale_reason" not in data:
        return False
    data.pop("stale", None)
    data.pop("stale_reason", None)
    update_objekt(oid, {"data": data}, user="ki", propagieren=False)
    return True


def _code_kinder_von(parent_id: str) -> list[str]:
    """Direkte `code`-Kinder eines Objekts."""
    try:
        parent = lade_objekt(parent_id)
    except ObjektNichtGefunden:
        return []
    out = []
    for kid in parent.get("children") or []:
        try:
            k = lade_objekt(kid)
        except ObjektNichtGefunden:
            continue
        if k["type"] == "code":
            out.append(k["id"])
    return out


def finde_abhaengige(oid: str) -> tuple[list[str], str]:
    """Alle Objekte finden, die von einer Änderung an `oid` abhängen (§18.14).

    Rückgabe: (Ziel-IDs, Grund). Der Grund ist der Standard-Stale-Grund für
    diesen Objekt-Typ; Cross-References behalten ihren eigenen Grund (siehe
    `markiere_abhaengige`).
    """
    try:
        obj = lade_objekt(oid)
    except ObjektNichtGefunden:
        return [], ""
    typ = obj["type"]

    # 1. Entscheidungstabelle = Governance Policy (§18.14.2).
    if typ == "entscheidungstabelle":
        ziele: set[str] = set(_code_kinder_von(oid))     # direkte code-Kinder
        # code-Kinder von modulen, die Kinder der ET sind (indirekt)
        for kid in obj.get("children") or []:
            try:
                k = lade_objekt(kid)
            except ObjektNichtGefunden:
                continue
            if k["type"] in ("modul", "design", "datenmodell", "prozess"):
                ziele.update(_code_kinder_von(kid))
        # Cross-References: Objekte mit der ET in data.depends_on_ids
        for o in alle_objekte():
            depends = (o.get("data") or {}).get("depends_on_ids")
            if isinstance(depends, list) and oid in [str(d) for d in depends]:
                ziele.add(o["id"])
        ziele.discard(oid)
        return sorted(ziele), f"Governance Policy {oid} geändert"

    # 2. Build Standard (Architecture Repository auf der Wurzel, §18.14.3):
    #    ALLE code-Objekte des Projekts werden stale (docker-files).
    if (obj.get("data") or {}).get("build_standard") is not None:
        if obj.get("parent") is None:      # nur die Wurzel trägt den Standard
            codes = [o["id"] for o in alle_objekte()
                     if o["type"] == "code" and _im_teilbaum(o, oid)]
            return sorted(set(codes)), "Build Standard geändert"

    # 3. code- und datenmodell-Änderung (generisch, §18.14.3): die direkten
    #    code-Kinder. Bei 'code' zusätzlich die zugehörigen test-Geschwister.
    if typ in ("datenmodell", "modul", "design", "prozess"):
        return sorted(set(_code_kinder_von(oid))), f"{typ} geändert"

    return [], ""


def _im_teilbaum(obj: dict, wurzel_id: str) -> bool:
    """Liegt `obj` im Teilbaum von `wurzel_id`? (Parent-Kette, zyklussicher)"""
    aktuell = obj.get("parent")
    gesehen = {obj["id"]}
    while aktuell:
        if aktuell == wurzel_id:
            return True
        if aktuell in gesehen:
            return False
        gesehen.add(aktuell)
        try:
            aktuell = lade_objekt(aktuell).get("parent")
        except ObjektNichtGefunden:
            return False
    return False


def _test_geschwister(code_oid: str) -> list[str]:
    """`test`-Objekte mit demselben Parent wie ein code-Objekt (§18.14.3)."""
    try:
        code = lade_objekt(code_oid)
    except ObjektNichtGefunden:
        return []
    parent = code.get("parent")
    if not parent:
        return []
    try:
        p = lade_objekt(parent)
    except ObjektNichtGefunden:
        return []
    out = []
    for kid in p.get("children") or []:
        if kid == code_oid:
            continue
        try:
            k = lade_objekt(kid)
        except ObjektNichtGefunden:
            continue
        if k["type"] == "test":
            out.append(k["id"])
    return out


def markiere_abhaengige(geaendert_id: str, alte_daten: dict,
                        neue_daten: dict) -> list[dict]:
    """Abhängige Objekte nach einer Daten-Änderung stale setzen (§18.14).

    Wird aus `update_objekt` gerufen. Nur eine FACHLICHE Änderung am `data`-Block
    löst aus (Statuswechsel/beschreibung nicht). Rückgabe: Liste der gesetzten
    Markierungen `{objekt, stale_reason}` (für Diagnose/Tests).
    """
    if not _fachliche_aenderung(alte_daten or {}, neue_daten or {}):
        return []
    _ziele, grund = finde_abhaengige(geaendert_id)
    gesetzt: list[dict] = []

    # Baum-/Cross-Reference-Abhängigkeiten: direkte und indirekte code-Kinder
    # sowie Objekte mit der ET in `data.depends_on_ids` (§18.14.2).
    for ziel in _ziele:
        if markiere_stale(ziel, grund):
            gesetzt.append({"objekt": ziel, "stale_reason": grund})

    # code-Änderung (§18.14.3): die zugehörigen `test`-Geschwister werden stale,
    # auch wenn das code-Objekt selbst keine code-Kinder hat (finde_abhaengige
    # liefert für 'code' keinen Grund — dieser Zweig läuft unabhängig davon).
    if _ob_typ(geaendert_id) == "code":
        tgrund = "Code geändert"
        for t in _test_geschwister(geaendert_id):
            if markiere_stale(t, tgrund):
                gesetzt.append({"objekt": t, "stale_reason": tgrund})
    return gesetzt


def _ob_typ(oid: str) -> str:
    try:
        return lade_objekt(oid)["type"]
    except ObjektNichtGefunden:
        return ""


# ---------------------------------------------------------------- Chat-Storage

def chat_lesen(oid: str) -> list[dict]:
    """Chat-Historie aus chat.jsonl lesen (Konzept §8: JSONL, append-only)."""
    p = OBJEKTE_DIR / oid / "chat.jsonl"
    if not p.is_file():
        return []
    out = []
    for zeile in p.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if zeile:
            try:
                out.append(json.loads(zeile))
            except json.JSONDecodeError:
                continue
    return out


def chat_anhaengen(oid: str, rolle: str, text: str, extra: dict | None = None) -> dict:
    """Eine Chat-Nachricht an chat.jsonl anhängen."""
    nachricht = {"ts": int(time.time()), "role": rolle, "text": text}
    if extra:
        nachricht.update(extra)
    p = OBJEKTE_DIR / oid / "chat.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(nachricht, ensure_ascii=False) + "\n")
    return nachricht


# ---------------------------------------------------------------- Historie

def mit_historie(oid: str, eintrag: dict) -> None:
    """Änderungseintrag an historie.jsonl anhängen (Konzept §14.3)."""
    p = OBJEKTE_DIR / oid / "historie.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")


def historie_lesen(oid: str) -> list[dict]:
    p = OBJEKTE_DIR / oid / "historie.jsonl"
    if not p.is_file():
        return []
    out = []
    for zeile in p.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if zeile:
            try:
                out.append(json.loads(zeile))
            except json.JSONDecodeError:
                continue
    return out


def generierte_datei_schreiben(oid: str, pfad: str, inhalt: str) -> str:
    """Generierte Datei unter data/generiert/<objekt-id>/<pfad> ablegen."""
    ziel = DATA_DIR / "generiert" / oid / pfad
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(inhalt, encoding="utf-8")
    return str(ziel)


# ---------------------------------------------------------------- Links

LINK_TYPEN = ("verweis", "ersetzt")


def _normalisiere_links(obj: dict) -> list[dict]:
    """Links als Dicts bereitstellen ({ziel_id, typ, beschreibung}).

    Rückwärtskompatibilität: ältere Objekte tragen Links als reine Strings
    (nur Ziel-ID). Sie werden hier auf das Dict-Format gelesen — geschrieben
    wird beim nächsten Link-Update ohnehin die neue Form.
    """
    roh = obj.setdefault("links", [])
    out: list[dict] = []
    for l in roh:
        if isinstance(l, str):
            out.append({"ziel_id": l, "typ": "verweis", "beschreibung": ""})
        elif isinstance(l, dict) and l.get("ziel_id"):
            out.append({"ziel_id": l["ziel_id"],
                        "typ": l.get("typ") or "verweis",
                        "beschreibung": l.get("beschreibung") or ""})
    return out


def links_lesen(oid: str, typ: str | None = None) -> list[dict]:
    """Links eines Objekts (optional nach Typ gefiltert, Konzept §18.9.3)."""
    obj = lade_objekt(oid)
    links = _normalisiere_links(obj)
    if typ:
        links = [l for l in links if l["typ"] == typ]
    return links


def link_hinzufuegen(oid: str, ziel_id: str, typ: str = "verweis",
                     beschreibung: str = "") -> dict:
    """Querverweis (Link) von oid auf ziel_id setzen.

    Links sind Querverweise, keine Eltern-Kind-Beziehungen — das Ziel-Objekt
    bleibt im Baum an seiner eigenen Stelle (Konzept §12: Hybrid-Modell).

    Link-Typen (Konzept §18.9.3):
    - "verweis": generischer Querverweis (Default)
    - "ersetzt": Traceability — oid ersetzt ziel_id (z.B. Python-Code ersetzt VBA)
    """
    if typ not in LINK_TYPEN:
        raise ValueError(f"Unbekannter Link-Typ: {typ} "
                         f"(erlaubt: {', '.join(LINK_TYPEN)})")
    obj = lade_objekt(oid)
    if ziel_id == oid:
        raise ValueError("Ein Objekt kann nicht auf sich selbst verweisen")
    lade_objekt(ziel_id)  # Existenzprüfung (wirft ObjektNichtGefunden)
    links = _normalisiere_links(obj)
    # Duplikat-Prüfung: gleiche Ziel-ID + gleicher Typ
    if not any(l["ziel_id"] == ziel_id and l["typ"] == typ for l in links):
        mit_historie(oid, {"ts": int(time.time()), "user": "user",
                           "action": "link_hinzufuegen", "field": "links",
                           "old": list(obj.get("links") or []),
                           "new": {"ziel_id": ziel_id, "typ": typ,
                                   "beschreibung": beschreibung}})
        links.append({"ziel_id": ziel_id, "typ": typ,
                      "beschreibung": beschreibung})
        obj["links"] = links
        obj["modified"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        _schreibe_json(OBJEKTE_DIR / oid / "objekt.json", obj)
        _schreibe_renderung(obj)
        _aktualisiere_index(obj)
    return obj


def link_entfernen(oid: str, ziel_id: str, typ: str | None = None) -> dict:
    """Querverweis von oid auf ziel_id entfernen.

    typ=None: entfernt alle Links auf ziel_id (jeder Typ).
    typ gesetzt: entfernt nur den Link mit diesem Typ.
    """
    obj = lade_objekt(oid)
    links = _normalisiere_links(obj)
    vorher = len(links)
    if typ is None:
        links = [l for l in links if l["ziel_id"] != ziel_id]
    else:
        links = [l for l in links
                 if not (l["ziel_id"] == ziel_id and l["typ"] == typ)]
    if len(links) != vorher:
        mit_historie(oid, {"ts": int(time.time()), "user": "user",
                           "action": "link_entfernen", "field": "links",
                           "old": {"ziel_id": ziel_id, "typ": typ}, "new": None})
        obj["links"] = links
        obj["modified"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        _schreibe_json(OBJEKTE_DIR / oid / "objekt.json", obj)
        _schreibe_renderung(obj)
        _aktualisiere_index(obj)
    return obj


# ---------------------------------------------------------------- Kanban (§18.7)
# Phase 2.4: PostgreSQL-Backend (`kanban_tasks`-Tabelle) mit Gradual-Migration-
# Fallback auf SQLite (`kanban.db`).
#
# Konvention dieser Phase (gilt analog für die Index-Migration t_5b6e35a4):
# - Die öffentlichen Kanban-APIs bleiben SYNCHRON (Rückwärtskompatibilität mit
#   den Sync-Endpoints in main.py/chat.py und der Test-Suite). Ist PostgreSQL
#   konfiguriert (config.PG_ENABLED → DATABASE_URL gesetzt), wird pro Aufruf
#   eine eigene kurze asyncio-Loop (`asyncio.run`) mit einer eigenen
#   asyncpg-Connection gefahren ("per-call connection"): der asyncpg-Pool aus
#   database.py ist an die Haupt-Loop gebund­en (Startup) und kann aus dem
#   FastAPI-Threadpool nicht geteilt werden. Connection-Churn ist verschmerzbar
#   (docker-intern, kein TLS).
# - Phase 2.5 (Auth-Endpoints async) macht die Brücke obsolet: async-Endpoints
#   awaiten `_pg_*` direkt — dafür sind die Coroutinen loop-neutral gebaut.
# - `backend.database` wird LAZY importiert (in den `_pg_*`-Funktionen): storage
#   bleibt auch ohne installiertes asyncpg importierbar (Fallback-First).
#   `database._dsn()`/`_search_path_anweisung()` sind private Helper desselben
#   Pakets — intra-backend Nutzung, dokumentiert.
# - FEHLERSEMANIK: jede Ausnahme im PG-Pfad (ImportError, Connect-Timeout,
#   Query-Fehler, RuntimeError aus asyncio.run in einem laufenden Loop) wird in
#   `_PGNichtVerfuegbar` übersetzt und fällt auf SQLite zurück. Ein Aufruf
#   scheitert nie an fehlendem PostgreSQL.
# - Suchpfad: database.py setzt je Connection `SET search_path TO
#   <PG_SCHEMA>, public` — unqualifizierte Tabellennamen (`kanban_tasks`)
#   landen damit automatisch im Test-Schema.

class KanbanTaskNichtGefunden(Exception):
    pass


class _PGNichtVerfuegbar(Exception):
    """Intern: PostgreSQL-Pfad konnte nicht ausgeführt werden → SQLite-Fallback."""


def _kanban_conn() -> sqlite3.Connection:
    """[SQLite-Fallback] Verbindung zur Kanban-DB, Schema bei Bedarf anlegen,
    FK-Checks aktiv. Bleibt als Fallback erhalten (Gradual Migration)."""
    KANBAN_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(KANBAN_DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS kanban_tasks (
            id TEXT PRIMARY KEY,
            projekt_id TEXT NOT NULL,
            objekt_id TEXT,
            titel TEXT NOT NULL,
            beschreibung TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'todo',
            ergebnis TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_kanban_projekt ON kanban_tasks(projekt_id);
        CREATE INDEX IF NOT EXISTS idx_kanban_objekt ON kanban_tasks(objekt_id);
    """)
    return con


def _jetzt() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def _iso_ts(dt: datetime) -> str:
    """datetime → Task-Feldformat ('2026-11-03T22:55:12') — identisch zu den
    SQLite-Zeitstempeln (`_jetzt()`), damit Frontend/Sortierung unmerklich
    zwischen Backends wechseln können (Mikrosekunden wandern ins PG-ORDER BY,
    nicht ins API-Payload)."""
    return dt.replace(microsecond=0).isoformat()


def _row_zu_task(row) -> dict:
    """sqlite3.Row ODER asyncpg.Record in ein Task-Dict überführen.

    asyncpg liefert TIMESTAMP-Spalten als datetime-Objekt — hier einheitlich
    ins String-Format der SQLite-Variante (`_iso_ts`) gebracht, damit
    `_row_zu_task`-Konsumenten das Backend nie unterscheiden können."""
    d = {k: row[k] for k in row.keys()}
    for feld in ("created_at", "updated_at"):
        v = d.get(feld)
        if isinstance(v, datetime):
            d[feld] = _iso_ts(v)
    return d


def _pruefe_kanban_status(status: str) -> None:
    if status not in KANBAN_STATUS:
        raise ValueError(f"Unbekannter Kanban-Status: {status}")


def projekt_teilbaum(projekt_id: str) -> list[dict]:
    """Projekt samt aller Nachfahren als flache Liste (inkl. Projekt selbst).

    Ein Task darf nur an Objekte des eigenen Projekts geklinkt werden —
    deshalb ist diese Prüfung die Basis für die Validierung in kanban_task_anlegen.
    """
    objs, kinder = _kinder_map()
    if projekt_id not in objs:
        raise ObjektNichtGefunden(projekt_id)
    out: list[dict] = []
    gesehen: set[str] = set()
    stapel = [projekt_id]
    while stapel:
        aktuell = stapel.pop()
        if aktuell in gesehen or aktuell not in objs:
            continue
        gesehen.add(aktuell)
        out.append(objs[aktuell])
        stapel.extend(kinder.get(aktuell, []))
    return out


# ======================================== PostgreSQL-Implementierung (_pg_*)

def _pg_bereit() -> bool:
    """asyncpg importierbar? (lazy — ohne asyncpg im Paket: False)"""
    try:
        import asyncpg  # noqa: F401
        return True
    except ImportError:
        return False


async def _pg_verbindung():
    """[lazy] Eigene asyncpg-Connection + search_path (database-Konvention)."""
    from . import database
    import asyncpg
    con = await asyncpg.connect(dsn=database._dsn(), timeout=3)
    try:
        await con.execute(database._search_path_anweisung())
    except Exception:  # noqa: BLE001 — Connection sauber schließen, dann weiterreichen
        await con.close()
        raise
    return con


async def _pg_kanban_tasks(projekt_id: str, alle_projekte: bool = False) -> list[dict]:
    con = await _pg_verbindung()
    try:
        if alle_projekte:
            rows = await con.fetch("SELECT * FROM kanban_tasks ORDER BY created_at")
        else:
            rows = await con.fetch(
                "SELECT * FROM kanban_tasks WHERE projekt_id=$1 ORDER BY created_at",
                projekt_id)
    finally:
        await con.close()
    rang = {s: i for i, s in enumerate(KANBAN_STATUS)}
    tasks = [_row_zu_task(r) for r in rows]
    tasks.sort(key=lambda t: (rang.get(t["status"], 99), t["created_at"]))
    return tasks


async def _pg_kanban_task(task_id: str) -> dict:
    con = await _pg_verbindung()
    try:
        row = await con.fetchrow("SELECT * FROM kanban_tasks WHERE id=$1", task_id)
    finally:
        await con.close()
    if row is None:
        raise KanbanTaskNichtGefunden(task_id)
    return _row_zu_task(row)


async def _pg_kanban_task_anlegen(projekt_id: str, titel: str,
                                  beschreibung: str = "",
                                  objekt_id: str | None = None,
                                  status: str = "todo") -> dict:
    """INSERT (Validierung läuft in der öffentlichen Sync-API)."""
    tid = f"task-{uuid.uuid4().hex[:8]}"
    jetzt = datetime.now()          # Eine Uhrzeit für beide Spalten (Parität zu SQLite)
    con = await _pg_verbindung()
    try:
        await con.execute(
            "INSERT INTO kanban_tasks "
            "(id, projekt_id, objekt_id, titel, beschreibung, status, ergebnis, "
            "created_at, updated_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
            tid, projekt_id, objekt_id or None, titel.strip(), beschreibung,
            status, None, jetzt, jetzt)
    finally:
        await con.close()
    return await _pg_kanban_task(tid)


async def _pg_kanban_task_aendern(task_id: str, felder: dict) -> dict:
    """UPDATE — Validierung identisch zur SQLite-Variante (Status + Titel +
    Objekt-Link-Projektgrenze), dann SET dynamisch."""
    aktuell = await _pg_kanban_task(task_id)   # wirft KanbanTaskNichtGefunden
    erlaubt = {"titel", "beschreibung", "status", "objekt_id", "ergebnis"}
    aenderungen = {k: v for k, v in felder.items()
                   if k in erlaubt and v is not None}
    if "status" in aenderungen:
        _pruefe_kanban_status(aenderungen["status"])
    if "titel" in aenderungen and not str(aenderungen["titel"]).strip():
        raise ValueError("Titel darf nicht leer sein")
    if aenderungen.get("objekt_id"):
        # Link muss im selben Projekt liegen
        if aenderungen["objekt_id"] not in {
                o["id"] for o in projekt_teilbaum(aktuell["projekt_id"])}:
            raise ObjektNichtGefunden(aenderungen["objekt_id"])
    if not aenderungen:
        return aktuell
    aenderungen["updated_at"] = datetime.now()
    sets = ", ".join(f"{k}=${i + 1}" for i, k in enumerate(aenderungen))
    params = (*aenderungen.values(), task_id)
    con = await _pg_verbindung()
    try:
        await con.execute(
            f"UPDATE kanban_tasks SET {sets} WHERE id=${len(params)}", *params)
    finally:
        await con.close()
    return await _pg_kanban_task(task_id)


async def _pg_kanban_task_loeschen(task_id: str) -> int:
    await _pg_kanban_task(task_id)             # Existenzprüfung
    con = await _pg_verbindung()
    try:
        status = await con.execute("DELETE FROM kanban_tasks WHERE id=$1", task_id)
    finally:
        await con.close()
    # asyncpg liefert ein Status-Tag ('DELETE 1') — rowcount analog sqlite extrahieren.
    return int(status.split()[-1])


async def _pg_kanban_objekt_tasks(oid: str) -> list[dict]:
    con = await _pg_verbindung()
    try:
        rows = await con.fetch(
            "SELECT * FROM kanban_tasks WHERE objekt_id=$1 ORDER BY created_at", oid)
    finally:
        await con.close()
    return [_row_zu_task(r) for r in rows]


_PG_EXECUTOR: "concurrent.futures.ThreadPoolExecutor | None" = None


def _pg_executor():
    """Daemon-Executor fuer asyncio.run aus einem laufenden Event-Loop."""
    global _PG_EXECUTOR
    if _PG_EXECUTOR is None:
        _PG_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="pg-sync")
    return _PG_EXECUTOR


def _pg_laeuft(fn, *args, **kwargs):
    """Sync→async-Brücke: eigener Loop je Aufruf (`asyncio.run`).

    - Sync-Endpoints laufen im FastAPI-Threadpool — dort gibt es keinen
      laufenden Loop, `asyncio.run` ist erlaubt.
    - Aus einem laufenden Loop heraus (async-Endpoint, Queue-Job in einem
      Thread mit fremdem Loop, Background-Task): die PG-Funktion laeuft in
      einem Executor-Thread mit eigenem Loop (Phase-3.3-Fix: zuvor warf
      asyncio.run RuntimeError -> stiller SQLite-Fallback -> PG-Index-Drift
      + 'coroutine never awaited'-Warnings).
    - Jede echte PG-Ausnahme → `_PGNichtVerfuegbar` → SQLite-Fallback.
    - Timeout 30s: haengende PG-Calls schlagen kontrolliert fehl, statt den
      Endpoint zu blockieren; max_workers=2 begrenzt den Stau.
    """
    try:
        try:
            laufender_loop = asyncio.get_running_loop()
        except RuntimeError:
            laufender_loop = None
        if laufender_loop is None:
            future = None
            return asyncio.run(fn(*args, **kwargs))
        future = _pg_executor().submit(asyncio.run, fn(*args, **kwargs))
        return future.result(timeout=30)
    except Exception as pg_fehler:  # noqa: BLE001 — bewusst breit: PG-Fail = Fallback
        logging.getLogger(__name__).debug(
            "Kanban-PG-Aufruf gescheitert (%s: %s) — SQLite-Fallback",
            type(pg_fehler).__name__, pg_fehler)
        if isinstance(pg_fehler, concurrent.futures.TimeoutError):
            logging.getLogger(__name__).warning(
                "Kanban-PG-Aufruf Timeout nach 30s — SQLite-Fallback")
        raise _PGNichtVerfuegbar(str(pg_fehler)) from pg_fehler


# ================================= SQLite-Fallback-Implementierung (_sqlite_*)

def _sqlite_kanban_tasks(projekt_id: str, alle_projekte: bool = False) -> list[dict]:
    con = _kanban_conn()
    try:
        if alle_projekte:
            rows = con.execute(
                "SELECT * FROM kanban_tasks ORDER BY created_at").fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM kanban_tasks WHERE projekt_id=? ORDER BY created_at",
                (projekt_id,)).fetchall()
    finally:
        con.close()
    rang = {s: i for i, s in enumerate(KANBAN_STATUS)}
    tasks = [_row_zu_task(r) for r in rows]
    tasks.sort(key=lambda t: (rang.get(t["status"], 99), t["created_at"]))
    return tasks


def _sqlite_kanban_task(task_id: str) -> dict:
    con = _kanban_conn()
    try:
        row = con.execute("SELECT * FROM kanban_tasks WHERE id=?",
                          (task_id,)).fetchone()
    finally:
        con.close()
    if row is None:
        raise KanbanTaskNichtGefunden(task_id)
    return _row_zu_task(row)


def _sqlite_kanban_task_anlegen(projekt_id: str, titel: str,
                                beschreibung: str = "",
                                objekt_id: str | None = None,
                                status: str = "todo") -> dict:
    """INSERT (Validierung läuft in der öffentlichen Sync-API)."""
    tid = f"task-{uuid.uuid4().hex[:8]}"
    jetzt = _jetzt()
    con = _kanban_conn()
    try:
        con.execute(
            "INSERT INTO kanban_tasks (id, projekt_id, objekt_id, titel, "
            "beschreibung, status, ergebnis, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (tid, projekt_id, objekt_id or None, titel.strip(), beschreibung,
             status, None, jetzt, jetzt))
        con.commit()
    finally:
        con.close()
    return _sqlite_kanban_task(tid)


def _sqlite_kanban_task_aendern(task_id: str, felder: dict) -> dict:
    aktuell = _sqlite_kanban_task(task_id)   # wirft KanbanTaskNichtGefunden
    erlaubt = {"titel", "beschreibung", "status", "objekt_id", "ergebnis"}
    aenderungen = {k: v for k, v in felder.items()
                   if k in erlaubt and v is not None}
    if "status" in aenderungen:
        _pruefe_kanban_status(aenderungen["status"])
    if "titel" in aenderungen and not str(aenderungen["titel"]).strip():
        raise ValueError("Titel darf nicht leer sein")
    if aenderungen.get("objekt_id"):
        # Link muss im selben Projekt liegen
        if aenderungen["objekt_id"] not in {
                o["id"] for o in projekt_teilbaum(aktuell["projekt_id"])}:
            raise ObjektNichtGefunden(aenderungen["objekt_id"])
    if not aenderungen:
        return aktuell
    aenderungen["updated_at"] = _jetzt()
    spalten = ", ".join(f"{k}=?" for k in aenderungen)
    con = _kanban_conn()
    try:
        con.execute(f"UPDATE kanban_tasks SET {spalten} WHERE id=?",
                    (*aenderungen.values(), task_id))
        con.commit()
    finally:
        con.close()
    return _sqlite_kanban_task(task_id)


def _sqlite_kanban_task_loeschen(task_id: str) -> int:
    _sqlite_kanban_task(task_id)             # Existenzprüfung
    con = _kanban_conn()
    try:
        cur = con.execute("DELETE FROM kanban_tasks WHERE id=?", (task_id,))
        con.commit()
        return cur.rowcount
    finally:
        con.close()


def _sqlite_kanban_objekt_tasks(oid: str) -> list[dict]:
    con = _kanban_conn()
    try:
        rows = con.execute(
            "SELECT * FROM kanban_tasks WHERE objekt_id=? ORDER BY created_at",
            (oid,)).fetchall()
    finally:
        con.close()
    return [_row_zu_task(r) for r in rows]


# ============================================ Öffentliche APIs (Gradual Migration)
# Muster: PostgreSQL aktiv + Pfad ausführbar → `_pg_*` (eigener Loop je Call,
# per-call Connection); jede PG-Ausnahme → `_PGNichtVerfuegbar` → SQLite.
# Phase 2.5: async-Endpoints rufen `_pg_*` direkt mit await auf.

def kanban_tasks(projekt_id: str, alle_projekte: bool = False) -> list[dict]:
    """Tasks eines Projekts, sortiert nach Status-Spalte und Erstellzeitpunkt.

    `alle_projekte=True` liefert alle Tasks (Frontend-Filterung/Übersicht).
    """
    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_kanban_tasks, projekt_id, alle_projekte)
        except _PGNichtVerfuegbar:
            pass   # → SQLite
    return _sqlite_kanban_tasks(projekt_id, alle_projekte)


def kanban_task(task_id: str) -> dict:
    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_kanban_task, task_id)
        except _PGNichtVerfuegbar:
            pass
    return _sqlite_kanban_task(task_id)


def kanban_task_anlegen(projekt_id: str, titel: str,
                        beschreibung: str = "", objekt_id: str | None = None,
                        status: str = "todo") -> dict:
    """Task in einem Projekt anlegen (Konzept §18.7).

    Validierung:
    - Projekt existiert
    - Titel nicht leer
    - Status kennt das Board
    - optionaler Objekt-Link zeigt auf ein Objekt DIESES Projekts
    """
    projekt_teilbaum(projekt_id)          # Existenzprüfung + Projektgrenzen
    if not titel.strip():
        raise ValueError("Titel darf nicht leer sein")
    _pruefe_kanban_status(status)
    if objekt_id:
        if objekt_id not in {o["id"] for o in projekt_teilbaum(projekt_id)}:
            raise ObjektNichtGefunden(objekt_id)

    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_kanban_task_anlegen, projekt_id, titel,
                              beschreibung, objekt_id, status)
        except _PGNichtVerfuegbar:
            pass
    return _sqlite_kanban_task_anlegen(projekt_id, titel, beschreibung,
                                       objekt_id, status)


def kanban_task_aendern(task_id: str, felder: dict) -> dict:
    """Task patchen — hauptsächlich der Statuswechsel zwischen den Spalten."""
    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_kanban_task_aendern, task_id, felder)
        except _PGNichtVerfuegbar:
            pass
    return _sqlite_kanban_task_aendern(task_id, felder)


def kanban_task_loeschen(task_id: str) -> int:
    """Task löschen; Rückgabe: Anzahl gelöschter Zeilen (1)."""
    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_kanban_task_loeschen, task_id)
        except _PGNichtVerfuegbar:
            pass
    return _sqlite_kanban_task_loeschen(task_id)


def kanban_objekt_tasks(oid: str) -> list[dict]:
    """Tasks, die an ein bestimmtes Objekt geklinkt sind (Detail-Panel-Anzeige)."""
    if config.PG_ENABLED and _pg_bereit():
        try:
            return _pg_laeuft(_pg_kanban_objekt_tasks, oid)
        except _PGNichtVerfuegbar:
            pass
    return _sqlite_kanban_objekt_tasks(oid)


def async_kanban_tasks(projekt_id: str, alle_projekte: bool = False):
    """[Phase-2.5-Vorarbeit] Coroutine-Varianten der Kanban-Lese-/Schreib-APIs.

    FastAPI async-Endpoints können ab sofort `return await storage.async_kanban_tasks(...)`
    nutzen; die Sync-Endpunkte rufen sie nicht. Alias auf die `_pg_*`-Coroutinen
    — ohne PostgreSQL muss der asynchrone Pfad (Phase 2.5) selbst auf SQLite
    fallen (dort: `asyncio.to_thread([...])` um die `_sqlite_*`-Funktionen).
    """
    return _pg_kanban_tasks(projekt_id, alle_projekte)


def async_kanban_task(task_id: str) -> dict:
    return _pg_kanban_task(task_id)


def async_kanban_task_anlegen(projekt_id: str, titel: str,
                              beschreibung: str = "",
                              objekt_id: str | None = None,
                              status: str = "todo"):
    projekt_teilbaum(projekt_id)
    if not titel.strip():
        raise ValueError("Titel darf nicht leer sein")
    _pruefe_kanban_status(status)
    if objekt_id and objekt_id not in {
            o["id"] for o in projekt_teilbaum(projekt_id)}:
        raise ObjektNichtGefunden(objekt_id)
    return _pg_kanban_task_anlegen(projekt_id, titel, beschreibung,
                                   objekt_id, status)


def async_kanban_task_aendern(task_id: str, felder: dict) -> dict:
    return _pg_kanban_task_aendern(task_id, felder)


def async_kanban_task_loeschen(task_id: str) -> dict:
    return _pg_kanban_task_loeschen(task_id)


def async_kanban_objekt_tasks(oid: str) -> list[dict]:
    return _pg_kanban_objekt_tasks(oid)
