# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Templates: wiederverwendbare Architektur-Pattern (Konzept §17).

Ein Template ist eine JSON-Datei unter `templates/` mit einem Baum von
Objekt-Vorlagen (gleiche Struktur wie `objekt.json`, siehe §8). Beim Anwenden
(`anwenden()`) erzeugt das Modul aus dem Baum echte Objekte: neue IDs,
`parent` = Ziel-Objekt (typisch die Idee), Kind-Beziehungen rekursiv.

Platzhalter (§17.6) in Titel, Beschreibung und `data`:

- `{{projekt}}`        Titel des Ziel-Objekts (der Idee)
- `{{slug}}`           kleingeschriebener, bindestrich-getrennter Projekttitel
- `{{name}}`           wie `{{projekt}}` (Alias)
- Werte aus `variablen` des Templates (Defaults) — überschreibbar per API-Aufruf.

Nicht aufgelöste Platzhalter bleiben im Text stehen und werden als
`data.variablen_offen` am erzeugten Objekt gemeldet — der Nutzer sieht so, was
er noch ausfüllen muss (z.B. ein Passwort in `.env.example`).
"""
import json
import os
import re
from pathlib import Path

from .config import APP_DIR
from .models import TYPEN
from . import storage

# Template-IDs sind Dateinamen ohne Endung — strikt beschränkt, sonst wäre
# `templates/apply/../../…` ein Pfad-Ausbruch.
_TEMPLATE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class TemplateNichtGefunden(Exception):
    pass


class TemplateUngueltig(Exception):
    """Die Template-Datei ist kein gültiger Objekt-Baum (§17)."""


def templates_dir() -> Path:
    """Verzeichnis der Templates auflösen.

    1. `KI_TEMPLATES_DIR` (Tests, abweichende Installationen)
    2. `<APP_DIR>/../templates` — im Container das Compose-Mount `/templates`
    3. `<APP_DIR>/templates`  — Fallback, falls die Templates im Image liegen
    """
    env = os.environ.get("KI_TEMPLATES_DIR", "").strip()
    if env:
        return Path(env)
    kandidat = APP_DIR.parent / "templates"
    if kandidat.is_dir():
        return kandidat
    return APP_DIR / "templates"


# ---------------------------------------------------------------- Lesen


def _slug(text: str) -> str:
    """Projekttitel -> Slug (analog generator._projekt_slug, §18.15)."""
    text = (text or "").strip().lower()
    for umlaut, ersatz in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(umlaut, ersatz)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "projekt"


def _pruefe_baum(objekte: list, tiefe: int = 0) -> int:
    """Template-Baum validieren; liefert die Anzahl der Objekt-Vorlagen."""
    if not isinstance(objekte, list):
        raise TemplateUngueltig("'objekte' muss eine Liste sein")
    if tiefe > 12:
        raise TemplateUngueltig("Template-Baum ist zu tief (> 12 Ebenen)")
    anzahl = 0
    for vorlage in objekte:
        if not isinstance(vorlage, dict):
            raise TemplateUngueltig("Jede Objekt-Vorlage muss ein Objekt sein")
        typ = vorlage.get("type")
        if typ not in TYPEN:
            raise TemplateUngueltig(f"Unbekannter Objekt-Typ: {typ!r}")
        if not str(vorlage.get("title") or "").strip():
            raise TemplateUngueltig("Objekt-Vorlage ohne 'title'")
        kinder = vorlage.get("kinder")
        anzahl += 1
        if kinder:
            anzahl += _pruefe_baum(kinder, tiefe + 1)
    return anzahl


def _template_pfad(template_id: str) -> Path:
    if not _TEMPLATE_ID.match(template_id or ""):
        raise TemplateNichtGefunden(f"Ungültige Template-ID: {template_id!r}")
    pfad = templates_dir() / f"{template_id}.json"
    if not pfad.is_file():
        raise TemplateNichtGefunden(f"Template nicht gefunden: {template_id}")
    return pfad


def lade(template_id: str) -> dict:
    """Vollständige Template-Datei lesen (inkl. `objekte`-Baum)."""
    pfad = _template_pfad(template_id)
    try:
        roh = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise TemplateUngueltig(f"Template {template_id} nicht lesbar: {e}")
    if not isinstance(roh, dict):
        raise TemplateUngueltig("Template-Wurzel muss ein JSON-Objekt sein")
    roh.setdefault("id", template_id)
    roh.setdefault("name", template_id)
    roh.setdefault("beschreibung", "")
    roh.setdefault("version", 1)
    roh.setdefault("typen", [])
    # Template-Format: "objekte" (Liste) oder "baum" (Dict oder Liste).
    # Beide Formate unterstützen, da ältere Templates "objekte" nutzen,
    # neuere "baum" als verschachtelten Wurzelknoten.
    objekte = roh.get("objekte") or roh.get("baum")
    if isinstance(objekte, dict):
        objekte = [objekte]
    roh["objekte"] = objekte or []
    roh["anzahl_objekte"] = _pruefe_baum(roh["objekte"])
    return roh


def liste() -> list[dict]:
    """Alle Templates als Kurzfassung (für GET /api/templates)."""
    verzeichnis = templates_dir()
    if not verzeichnis.is_dir():
        return []
    out: list[dict] = []
    for pfad in sorted(verzeichnis.glob("*.json")):
        try:
            voll = lade(pfad.stem)
        except (TemplateNichtGefunden, TemplateUngueltig):
            # Defekte Datei überspringen — ein kaputtes Template darf die
            # Liste nicht unbrauchbar machen.
            continue
        out.append({
            "id": voll["id"],
            "name": voll["name"],
            "version": voll["version"],
            "beschreibung": voll["beschreibung"],
            "typen": voll["typen"],
            "anzahl_objekte": voll["anzahl_objekte"],
        })
    return out


# ---------------------------------------------------------------- Anwenden


def _variablen_map(template: dict, ziel: dict,
                   ueberschreiben: dict | None = None) -> dict[str, str]:
    """Platzhalter -> konkreter Wert (§17.6).

    Reihenfolge (später gewinnt): Built-ins < Template-Defaults < API-Werte.
    """
    titel = str(ziel.get("title") or "").strip() or "Projekt"
    werte: dict[str, str] = {
        "projekt": titel,
        "name": titel,
        "slug": _slug(titel),
    }
    for quelle in (template.get("variablen"), ueberschreiben):
        if isinstance(quelle, dict):
            for k, v in quelle.items():
                if v is None:
                    continue
                schluessel = str(k).strip().strip("{}")
                werte[schluessel] = str(v)
    return werte


def _ersetze(wert, werte: dict[str, str], offen: set[str]):
    """Platzhalter rekursiv in Strings ersetzen; nicht auflösbare sammeln."""
    if isinstance(wert, str):
        def _treffer(m: re.Match) -> str:
            name = m.group(1).strip()
            if name in werte:
                return werte[name]
            offen.add(name)
            return m.group(0)

        return re.sub(r"\{\{\s*([^{}]+?)\s*\}\}", _treffer, wert)
    if isinstance(wert, list):
        return [_ersetze(x, werte, offen) for x in wert]
    if isinstance(wert, dict):
        return {k: _ersetze(v, werte, offen) for k, v in wert.items()}
    return wert


def _erzeuge(vorlagen: list, parent_id: str, werte: dict[str, str],
             template_id: str, offen: set[str]) -> list[dict]:
    """Baum-Vorlagen rekursiv in echte Objekte umsetzen (neue IDs, Parent)."""
    erzeugt: list[dict] = []
    for vorlage in vorlagen:
        titel = _ersetze(str(vorlage["title"]), werte, offen)
        beschreibung = _ersetze(str(vorlage.get("beschreibung") or ""),
                                werte, offen)
        daten = _ersetze(dict(vorlage.get("data") or {}), werte, offen)
        daten["herkunft"] = "template"
        daten["template"] = template_id
        if offen:
            daten["variablen_offen"] = sorted(offen)
        obj = storage.neues_objekt(
            type_=vorlage["type"],
            title=titel,
            parent=parent_id,
            beschreibung=beschreibung,
            data=daten,
        )
        erzeugt.append(obj)
        kinder = vorlage.get("kinder") or []
        if kinder:
            erzeugt += _erzeuge(kinder, obj["id"], werte, template_id, offen)
    return erzeugt


def anwenden(template_id: str, objekt_id: str,
             variablen: dict | None = None) -> dict:
    """Template auf ein Objekt anwenden (§17.5): Kind-Baum erzeugen.

    Die Objekte der obersten Template-Ebene werden Kinder von `objekt_id`
    (typisch die Idee), deren `kinder` rekursiv darunter. Alle Objekte starten
    mit Status 'entwurf' und tragen `data.herkunft = 'template'` plus die
    Template-ID — so ist später nachvollziehbar, woher ein Objekt stammt
    (§17.7 Versionierung).

    Rückgabe: {template, template_name, objekt, erzeugt, anzahl_erzeugt,
    offene_variablen, modell}.
    """
    template = lade(template_id)
    try:
        ziel = storage.lade_objekt(objekt_id)
    except storage.ObjektNichtGefunden:
        raise TemplateNichtGefunden(f"Objekt nicht gefunden: {objekt_id}")
    werte = _variablen_map(template, ziel, variablen)
    offen: set[str] = set()
    erzeugt = _erzeuge(template["objekte"], ziel["id"], werte,
                       template["id"], offen)
    return {
        "template": template["id"],
        "template_name": template["name"],
        "version": template["version"],
        "objekt": ziel["id"],
        "erzeugt": erzeugt,
        "anzahl_erzeugt": len(erzeugt),
        "offene_variablen": sorted(offen),
        "modell": None,  # Templates sind statisch — kein LLM-Call (§17.4)
    }
