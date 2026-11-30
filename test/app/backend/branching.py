# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Verzweigung / Branching (Konzept §15, Fork/Promote/Vergleich).

Branching erweitert das Varianten-System (§18.5b, Kartenstapel-Modell) von
einzelnen Objekten auf komplette Teilbäume:

- `fork_objekt(oid, name)`: kopiert den ganzen Teilbaum ab `oid` als neue
  Variante. Der Fork landet als GESCHWISTER des Originals (gleicher Parent)
  und wird im Frontend über denselben Kartenstapel-Mechanismus gerendert.
  - Jede Kopie bekommt eine neue ID; Referenzen INNERHALB des Forks
    (children/parent) werden auf die neuen IDs umgebogen.
  - Die Wurzel des Forks trägt `data.variante_von = <original_oid>` und
    `data.variante_name = <name>`; zusätzlich wird `data.recommended=False`
    gesetzt, damit der Kartenstapel (§18.5b) den Fork als Hintergrund-Variante
    erkennt.
  - Links (Querverweise) werden kopiert, zeigen aber weiterhin auf die
    ORIGINAL-Ziele (kein automatisches Umbiegen auf Fork-Kopien).

- `vergleiche_varianten(oid1, oid2)`: struktureller Diff zweier Varianten-
  Wurzeln (bzw. beliebiger Objekte). Verglichen werden Typ, Titel,
  Beschreibung und Data-Keys (flach), plus die Menge der Kinder-IDs.
  Rückgabe: {neu: [...], geaendert: [...], geloescht: [...]}.

- `merge_variante(oid)`: promotet eine Variante (Hintergrund) zum primären
  Objekt. Konkret: das ORIGINAL bekommt `recommended=False` (Hintergrund),
  die Variante `recommended=True` (Vordergrund). Beide bleiben erhalten —
  kein Löschen.

Varianten eines Objekts sind GESCHWISTER mit demselben `parent` und
`data.variante_von == <oid>` ODER `id == oid` (das Original selbst).
Ein Fork eines Forks ist erlaubt (verschachtelte Varianten) — die
Varianten-Liste sammelt dann transitiv.
"""
from __future__ import annotations

import copy
import time
from typing import Any

from . import storage


# --------------------------------------------------------------------- Hilfen

def _alle_nachfahren(oid: str) -> list[str]:
    """Liefert oid selbst + alle transitiven Nachfahren (Flachliste, BFS)."""
    out = [oid]
    queue = [oid]
    while queue:
        cur = queue.pop(0)
        try:
            obj = storage.lade_objekt(cur)
        except storage.ObjektNichtGefunden:
            continue
        kinder = list(obj.get("children") or [])
        out.extend(kinder)
        queue.extend(kinder)
    return out


def _varianten_wurzel(oid: str) -> str:
    """Findet die WURZEL der Varianten-Gruppe (Original), zu der oid gehört.

    Wenn oid selbst ein Fork ist (data.variante_von), ist das die Original-ID.
    Sonst ist oid selbst die Wurzel.
    """
    obj = storage.lade_objekt(oid)
    return (obj.get("data") or {}).get("variante_von") or oid


def _varianten_sammeln(oid: str) -> list[dict]:
    """Alle Varianten eines Objekts: Original + alle Forks (auch verschachtelte).

    Geschwister werden über denselben Parent identifiziert; Forks werden an
    `data.variante_von` erkannt. Ein Fork eines Forks wird auf das gemeinsame
    Original referenziert.
    """
    wurzel_id = _varianten_wurzel(oid)
    wurzel = storage.lade_objekt(wurzel_id)
    parent = wurzel.get("parent")

    # Alle Objekte scannen; Kandidaten sind Geschwister mit variante_von==wurzel
    # ODER das Original selbst.
    out: list[dict] = [wurzel]
    for obj in storage.alle_objekte():
        if obj["id"] == wurzel_id:
            continue
        data = obj.get("data") or {}
        von = data.get("variante_von")
        if von == wurzel_id:
            out.append(obj)
    return out


# ------------------------------------------------------------------ Fork

def fork_objekt(oid: str, name: str) -> dict:
    """Kopiert den Teilbaum ab `oid` als neue Variante (Hintergrund-Variante).

    Args:
        oid:  Wurzel des zu kopierenden Teilbaums (kann selbst ein Fork sein).
        name: Anzeigename der Variante (z.B. "Microservices").

    Returns:
        {
          "fork_oid":       ID der neuen Wurzel (Fork),
          "original_oid":   ID der Original-Wurzel,
          "variante_name":  Name,
          "erzeugt":        Liste der neuen Objekt-IDs (inkl. Fork-Wurzel),
          "anzahl":         Anzahl der erzeugten Objekte
        }

    Raises:
        storage.ObjektNichtGefunden: wenn oid nicht existiert.
        ValueError: wenn name leer ist.
    """
    if not name or not name.strip():
        raise ValueError("Varianten-Name darf nicht leer sein")

    original = storage.lade_objekt(oid)
    # Forks sind immer mit dem gemeinsamen Original verknüpft — Fork eines
    # Forks referenziert die ORIGINAL-Wurzel, damit alle Varianten in einem
    # Kartenstapel landen (nicht mehrere gestapelte Stapel).
    original_wurzel_id = _varianten_wurzel(oid)
    original_wurzel = storage.lade_objekt(original_wurzel_id)

    # 1. Rekursiv alle Objekte des Teilbaums kopieren mit ID-Mapping.
    ids = _alle_nachfahren(oid)
    id_map: dict[str, str] = {}
    # Erst ID-Mapping aufbauen (neue UUID-basierte IDs).
    import uuid as _uuid
    for alt in ids:
        alt_obj = storage.lade_objekt(alt)
        id_map[alt] = f"{alt_obj['type']}-{_uuid.uuid4().hex[:6]}"

    # 2. Kopien anlegen (Children erstmal leer — Verknüpfung nach dem Loop).
    kopien: dict[str, dict] = {}
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    for alt in ids:
        alt_obj = storage.lade_objekt(alt)
        neu_id = id_map[alt]
        kopie = copy.deepcopy(alt_obj)
        kopie["id"] = neu_id
        kopie["created"] = jetzt
        kopie["modified"] = jetzt
        # children werden später mit den NEUEN IDs befüllt.
        kopie["children"] = []
        # Links kopieren, aber Ziele NICHT umbiegen (außer sie sind INNERHALB
        # des Forks — die müssen auf die Kopie zeigen).
        neue_links = []
        for l in kopie.get("links") or []:
            if isinstance(l, dict):
                ziel = l.get("ziel_id")
                neue_links.append({**l, "ziel_id": id_map.get(ziel, ziel)})
            else:
                neue_links.append(id_map.get(l, l))
        kopie["links"] = neue_links
        # parent: die Wurzel des Forks bekommt den Parent des ORIGINALS —
        # bei Kindern des Forks zeigt parent auf die jeweils kopierte Parent-ID.
        if alt == oid:
            kopie["parent"] = original.get("parent")
        else:
            # wird im 2. Durchlauf befüllt
            kopie["parent"] = None
        kopien[alt] = kopie

    # 3. children/parent-Verknüpfung innerhalb des Forks mit NEUEN IDs.
    for alt in ids:
        alt_obj = storage.lade_objekt(alt)
        kopie = kopien[alt]
        for kind_alt in alt_obj.get("children") or []:
            if kind_alt in id_map:
                kopie["children"].append(id_map[kind_alt])
                kopien[kind_alt]["parent"] = kopie["id"]

    # 4. Data-Felder: variante_von / variante_name nur auf der WURZEL des Forks.
    fork_wurzel = kopien[oid]
    fork_wurzel.setdefault("data", {})
    fork_wurzel["data"]["variante_von"] = original_wurzel_id
    fork_wurzel["data"]["variante_name"] = name.strip()
    # Kartenstapel: Fork-Varianten sind Hintergrund — recommended=False auf der
    # Fork-Wurzel; das Original (und andere Forks) bleiben recommended=True
    # oder unmarkiert. Der Kartenstapel (§18.5b) erkennt die Gruppe über
    # recommended-Marker auf Geschwistern mit demselben Parent.
    fork_wurzel["data"]["recommended"] = False
    # Original (und bisherige Forks): recommended-Flag explizit setzen,
    # damit die Kartenstapel-Gruppierung (variantenGruppen) die Gruppe
    # überhaupt erkennt — sie verlangt mindestens 2 Geschwister mit
    # recommended-Feld, mind. eines mit recommended=False.
    if "recommended" not in (original_wurzel.get("data") or {}):
        original_wurzel.setdefault("data", {})
        original_wurzel["data"]["recommended"] = True
        storage._schreibe_json(  # noqa: SLF001 — bewusst direkt, kein Patch
            storage.OBJEKTE_DIR / original_wurzel_id / "objekt.json",
            original_wurzel)
        storage._aktualisiere_index(original_wurzel)  # noqa: SLF001

    # 5. Parent-Objekt: Fork als Kind eintragen.
    parent_id = original_wurzel.get("parent")
    if parent_id:
        try:
            parent = storage.lade_objekt(parent_id)
            parent.setdefault("children", [])
            if fork_wurzel["id"] not in parent["children"]:
                parent["children"].append(fork_wurzel["id"])
            storage._schreibe_json(  # noqa: SLF001
                storage.OBJEKTE_DIR / parent_id / "objekt.json", parent)
            storage._aktualisiere_index(parent)  # noqa: SLF001
        except storage.ObjektNichtGefunden:
            pass

    # 6. Kopien speichern (+ Renderung + Index).
    for kopie in kopien.values():
        storage._schreibe_json(  # noqa: SLF001
            storage.OBJEKTE_DIR / kopie["id"] / "objekt.json", kopie)
        storage._schreibe_renderung(kopie)  # noqa: SLF001
        storage._aktualisiere_index(kopie)  # noqa: SLF001
        storage.mit_historie(kopie["id"], {
            "ts": int(time.time()), "user": "branching",
            "action": "fork",
            "field": "variante_von",
            "old": None, "new": original_wurzel_id,
        })

    return {
        "fork_oid": fork_wurzel["id"],
        "original_oid": original_wurzel_id,
        "variante_name": name.strip(),
        "erzeugt": [kopien[i]["id"] for i in ids],
        "anzahl": len(kopien),
        "verschachtelt": oid != original_wurzel_id,
    }


# ------------------------------------------------------------ Vergleich

def _flach_einordnen(oid: str, sammel: dict[str, dict]) -> None:
    """Sammelt alle Objekte eines Teilbaums in einer flachen Map.

    Schlüssel ist der RELATIVE PFAD von der Wurzel (children-Index-Kette,
    z.B. "0.2.1"), damit sich Varianten an derselben Baum-Position vergleichen
    lassen, auch wenn die IDs unterschiedlich sind.
    """
    def walk(cur: str, pfad: str) -> None:
        try:
            obj = storage.lade_objekt(cur)
        except storage.ObjektNichtGefunden:
            return
        sammel[pfad] = obj
        for idx, kind in enumerate(obj.get("children") or []):
            walk(kind, f"{pfad}.{idx}" if pfad else str(idx))
    sammel.clear()
    walk(oid, "")


def _objekt_signatur(obj: dict) -> dict[str, Any]:
    """Strukturelle Signatur eines Objekts für den Diff."""
    data = obj.get("data") or {}
    return {
        "type": obj.get("type"),
        "title": obj.get("title"),
        "beschreibung": obj.get("beschreibung") or "",
        "status": obj.get("status"),
        "data_keys": sorted(data.keys()),
        # data-Werte komplett einbeziehen würde den Diff sprengen — wir
        # vergleichen nur die Schlüssel (strukturell, siehe Spec §15).
    }


def vergleiche_varianten(oid1: str, oid2: str) -> dict:
    """Struktureller Diff zweier Varianten(-Wurzeln).

    Args:
        oid1, oid2: IDs zweier Objekte (typischerweise Wurzeln zweier
            Varianten desselben Originals; kann aber jedes Paar sein).

    Returns:
        {
          "a": oid1, "b": oid2,
          "neu":       [ {pfad, objekt: {...}} ],   # nur in B
          "geloescht": [ {pfad, objekt: {...}} ],   # nur in A
          "geaendert": [ {pfad, a: {...}, b: {...},
                          unterschiede: [..]} ],    # in beiden, aber anders
          "anzahl_a": int, "anzahl_b": int,
        }
    """
    a_map: dict[str, dict] = {}
    b_map: dict[str, dict] = {}
    _flach_einordnen(oid1, a_map)
    _flach_einordnen(oid2, b_map)

    neu_pfade = sorted(set(b_map) - set(a_map))
    weg_pfade = sorted(set(a_map) - set(b_map))
    gemeinsame = sorted(set(a_map) & set(b_map))

    diff_neu = [{"pfad": p, "objekt": b_map[p]} for p in neu_pfade]
    diff_weg = [{"pfad": p, "objekt": a_map[p]} for p in weg_pfade]
    diff_geaendert = []
    for p in gemeinsame:
        sa = _objekt_signatur(a_map[p])
        sb = _objekt_signatur(b_map[p])
        if sa == sb:
            continue
        unterschiede = [
            k for k in ("type", "title", "beschreibung", "status", "data_keys")
            if sa[k] != sb[k]
        ]
        diff_geaendert.append({
            "pfad": p,
            "a": sa, "b": sb,
            "a_id": a_map[p]["id"], "b_id": b_map[p]["id"],
            "unterschiede": unterschiede,
        })

    return {
        "a": oid1, "b": oid2,
        "neu": diff_neu,
        "geloescht": diff_weg,
        "geaendert": diff_geaendert,
        "anzahl_a": len(a_map),
        "anzahl_b": len(b_map),
    }


# ------------------------------------------------------------- Promote

def merge_variante(oid: str) -> dict:
    """Promotet eine Hintergrund-Variante zum primären (Vordergrund-) Objekt.

    Konkret: die Variante bekommt `recommended=True`, das Original (und alle
    anderen Varianten derselben Gruppe) `recommended=False`. Damit rendert
    der Kartenstapel die promotete Variante vorne. GELÖSCHT wird nichts —
    das Original bleibt als Hintergrund-Variante erhalten.

    Returns:
        {
          "promotet":     ID der promoteten Variante,
          "original_oid": ID der (nun Hintergrund-) Original-Wurzel,
          "gruppe":       Varianten-IDs dieser Gruppe
        }
    """
    wurzel_id = _varianten_wurzel(oid)
    gruppe = _varianten_sammeln(oid)
    if not gruppe or all(g["id"] != oid for g in gruppe):
        raise storage.ObjektNichtGefunden(oid)

    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    for variante in gruppe:
        data = dict(variante.get("data") or {})
        # recommended-Marker umstellen.
        data["recommended"] = (variante["id"] == oid)
        variante["data"] = data
        variante["modified"] = jetzt
        storage._schreibe_json(  # noqa: SLF001
            storage.OBJEKTE_DIR / variante["id"] / "objekt.json", variante)
        storage._aktualisiere_index(variante)  # noqa: SLF001
        storage.mit_historie(variante["id"], {
            "ts": int(time.time()), "user": "branching",
            "action": "promote" if variante["id"] == oid else "demote",
            "field": "recommended",
            "new": data["recommended"],
        })

    return {
        "promotet": oid,
        "original_oid": wurzel_id,
        "gruppe": [v["id"] for v in gruppe],
    }


def list_varianten(oid: str) -> list[dict]:
    """Alle Varianten eines Objekts (Original + Forks), ohne die Kinder.

    Jeder Eintrag trägt id, type, title, recommended, variante_name,
    variante_von, modified. Reihenfolge: Original zuerst, dann Forks nach
    modified-Datum.
    """
    varianten = _varianten_sammeln(oid)
    out = []
    for v in varianten:
        d = v.get("data") or {}
        out.append({
            "id": v["id"],
            "type": v["type"],
            "title": v["title"],
            "recommended": bool(d.get("recommended", False)),
            "variante_name": d.get("variante_name") or "Original",
            "variante_von": d.get("variante_von"),
            "modified": v.get("modified"),
            "children_anzahl": len(v.get("children") or []),
        })
    out.sort(key=lambda x: (x["variante_von"] is not None,
                            x["modified"] or ""))
    return out
