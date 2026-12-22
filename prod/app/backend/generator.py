# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Code-Generator: Prompt-Assembly aus Objekt-Hierarchie -> LLM -> Dateien.

Konzept §5.3 / §10:
- Entscheidungstabelle -> Python-Modul (if/else-Kette, jede Regel = Zweig)
- Entscheidungstabelle -> Testfälle (1 Regel = 1 Test, Konzept §16.1)
- Modul/Design -> Code über Kontext (Parent-Kette + geerbte Attribute, §11.2)

Modell-Routing je Aufgabe: Verfeinerung funktionaler Typen läuft mit
`LLM_MODEL_VERFEINERN`, technische Typen (Architektur) mit
`LLM_MODEL_VERFEINERN_TECHNISCH`, Code-Generierung mit `LLM_MODEL_CODEGEN`,
der Objekt-Chat mit `LLM_MODEL_CHAT` (siehe config.py).
"""
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import a2a_client, config, et_validator, storage
from . import snapshots as snapshot_mod  # Phase 6: action-Labels
from .config import LLM_MAX_TOKENS_GEN
from .llm import LLMFehler, chat, chat_json
logger = logging.getLogger(__name__)

from .models import verfeinerung_ziele_fuer_prozess  # §18.13 (lazy in _prozess_ebene_kontext nicht nötig)

# Objekt-Typen mit technischem/architektonischem Charakter: dort entscheidet
# die Verfeinerung über Architektur und Datenstrukturen (Konzept §3.3/§3.6/§3.7)
# — dieser Pfad bekommt das stärkere Modell. Alles andere (Idee, Konzept,
# Prozess, Attribut) ist fachlich und bekommt das breitere Modell.
TECHNISCHE_TYPEN = {"design", "modul", "datenmodell", "entscheidungstabelle"}

# Notfall-Stopp für 'Vollständig verfeinern' (§10.1a): Die Rekursion endet
# ORGANISCH, sobald `verfeinere_objekt` keine Kinder mehr liefert — es gibt
# bewusst keine feste Blatt-Typ-Liste und keine fachliche Tiefengrenze mehr
# (die KI entscheidet selbst, wann die Hierarchie zu Ende ist; je nach Projekt
# kann das bei 'code', 'modul', 'prozess' oder 'entscheidungstabelle' sein).
# Diese Tiefe ist reines Sicherheitsnetz für ein Modell, das unbegrenzt Kinder
# generiert — sie sollte im Normalbetrieb nie erreicht werden.
MAX_VERFEINERUNGS_TIEFE_NOTSTOP = 20


def modell_fuer_verfeinerung(typ: str) -> str:
    """Modell für 'Verfeinern ↓' je Objekt-Typ (Konzept §10.1).

    Liest die Config zur Laufzeit, damit das Routing in Tests überschreibbar
    ist (gleiches Muster wie `config.A2A_SIDECAR_ENABLED` in chat.py).
    """
    if typ in TECHNISCHE_TYPEN:
        return config.LLM_MODEL_VERFEINERN_TECHNISCH
    return config.LLM_MODEL_VERFEINERN


def modell_fuer_codegen() -> str:
    """Modell für die Code-Generierung (Konzept §5.3)."""
    return config.LLM_MODEL_CODEGEN


# ---------------------------------------------------------------- Kontext

# Sicherheitsnetze für den Objekt-Kontext (Konzept §4). Der Objekt-Chat soll
# die LOKALE Verwandtschaft sehen (Vorfahren, Kinder, Enkel, Geschwister), aber
# nicht den ganzen Baum — sonst sprengt ein großer Subtree das Prompt-Budget.
KONTEXT_EBENEN_OBEN = 6          # Vorfahren-Kette: Parent, Grandparent, ...
KONTEXT_VERTIEFUNG = 2           # Ebenen nach unten: Kinder + Enkel
KONTEXT_NACHFOLGER_MAX = 30      # Objekte unterhalb des Fokus (Kinder + Enkel)
KONTEXT_GESCHWISTER_MAX = 20     # direkte Geschwister
_VORFAHREN_LABEL = {1: "Parent", 2: "Grandparent"}
# Kürzel für Beschreibungen in Verwandten-Zeilen (der Fokus behält den Volltext).
KONTEXT_BESCHREIBUNG_MAX = 200


def _kurz(text: str | None, max_len: int = KONTEXT_BESCHREIBUNG_MAX) -> str:
    """Einzeilige Kurzfassung einer Beschreibung (Platz im Prompt sparen)."""
    t = " ".join((text or "").split())
    if len(t) <= max_len:
        return t
    return t[:max_len].rstrip() + " …"


def _et_regel_anzahl(data: object) -> int:
    """Regel-Anzahl einer Entscheidungstabelle, formattolerant (wie §18.3).

    Die Daten liegen in zwei Formen vor: zeilenweise ({regeln:[{...}]}) oder
    spaltenweise ({bedingungen:[{name,spalten:[...]}], aktionen:[...]}). Im
    Kontext zählt nur die Anzahl — die vollen Regeln sprengen das Budget.
    """
    if not isinstance(data, dict):
        return 0
    regeln = data.get("regeln")
    if isinstance(regeln, list) and regeln:
        return len(regeln)
    spalten: list[list] = []
    for schluessel in ("bedingungen", "aktionen"):
        roh = data.get(schluessel)
        if not isinstance(roh, list):
            continue
        for eintrag in roh:
            if isinstance(eintrag, dict) and isinstance(eintrag.get("spalten"),
                                                        list):
                spalten.append(eintrag["spalten"])
    return max((len(s) for s in spalten), default=0)


def _verwandten_zeile(obj: dict, label: str, hinweis: str = "") -> str:
    """Kurzzeile für einen Verwandten: Typ, Titel, Status (+ Typ-Extras).

    Bewusst OHNE `data` — bei Entscheidungstabellen steht die Regel-Anzahl
    dabei, bei Code-Objekten die Sprache, nie der Code-Inhalt selbst. Das
    `recommended`-Flag der Varianten (§10.1a) bleibt sichtbar, damit die KI
    empfohlene von alternativen Zweigen unterscheiden kann.

    Robust gegen Legacy-Objekte ohne title/type (com-Altbestand aus dem
    AVS-Import fällt auf data.name bzw. die id zurück — t_44f51a55).
    """
    data = obj.get("data") or {}
    titel = (obj.get("title") or data.get("name") or obj.get("id") or "?")
    typ = obj.get("type") or "unbekannt"
    extra = ""
    if typ == "entscheidungstabelle":
        anzahl = _et_regel_anzahl(data)
        if anzahl:
            extra = f" ({anzahl} Regeln)"
    elif typ == "code":
        sprache = data.get("sprache")
        if sprache:
            extra = f" ({sprache})"
    if data.get("recommended") is True:
        extra += " (recommended)"
    elif data.get("recommended") is False:
        extra += " (nicht recommended)"
    suffix = f" (Kind von {hinweis})" if hinweis else ""
    return (f"  - [{label}] {obj.get('id') or '?'}: {titel}{extra}"
            f" [{obj.get('status')}]{suffix}")


def _sektion(titel: str, zeilen: list[str], weitere: int = 0,
             leer_hinweis: str = "") -> str:
    """Aufzählungs-Sektion des Kontext-Blocks (mit Rest-Zähler statt Rumpf)."""
    if not zeilen:
        return f"[{titel}] (0)" + (f" — {leer_hinweis}" if leer_hinweis else "")
    kopf = f"[{titel}] ({len(zeilen)})"
    body = "\n".join(zeilen)
    if weitere > 0:
        body += f"\n  … und {weitere} weitere"
    return f"{kopf}\n{body}"


def objekt_kontext(oid: str, tiefe: int = KONTEXT_EBENEN_OBEN) -> str:
    """Kontext-Block für Prompts (Konzept §4): lokaler Ausschnitt des Baums.

    §4 verlangt, dass die KI neben dem Objekt selbst auch die übergeordneten
    UND die abhängigen Objekte kennt. Der Block enthält daher:

    1. das Fokus-Objekt mit vollen Daten (`[FOKUS]`),
    2. die Vorfahren-Kette nach oben (`[Parent]`, `[Grandparent]`, ...),
    3. Kinder + Enkel, 2 Ebenen nach unten (`[Kinder]`, `[Enkel]`),
    4. die Geschwister (gleicher Parent, `[Geschwister]`) — Varianten-
       Erkennung recommended/nicht recommended (§10.1a),
    5. die geerbten Attribute der Wurzel (§11.2).

    Verwandte stehen als Kurzzeile (Typ, Titel, Status); nur der Fokus trägt
    seine vollen Daten. Kinder/Enkel und Geschwister sind gedeckelt
    (`KONTEXT_NACHFOLGER_MAX` / `KONTEXT_GESCHWISTER_MAX`), der Rest wird als
    „… und N weitere" ausgewiesen.
    """
    kette = storage.pfad_nach_oben(oid)[:tiefe]
    if not kette:
        return ""
    fokus = kette[0]
    teile = [
        f"[FOKUS] Typ: {fokus['type']} | Titel: {fokus['title']} | "
        f"Status: {fokus['status']}\n"
        f"Beschreibung: {fokus.get('beschreibung') or '—'}\n"
        f"Daten: {json.dumps(fokus.get('data') or {}, ensure_ascii=False)}"
    ]

    # 2. Vorfahren-Kette nach oben (Parent, Grandparent, ... bis zur Wurzel).
    for i, obj in enumerate(kette[1:], start=1):
        label = _VORFAHREN_LABEL.get(i, f"Vorfahre -{i}")
        zeile = (f"[{label}] Typ: {obj['type']} | Titel: {obj['title']} | "
                 f"Status: {obj['status']}")
        kurz = _kurz(obj.get("beschreibung"))
        if kurz:
            zeile += f"\n  {kurz}"
        teile.append(zeile)

    objs = {o["id"]: o for o in storage.alle_objekte()}

    def kind_ids(eltern: dict) -> list[str]:
        """Kind-IDs: Reihenfolge der `children`-Liste, plus Nachzügler."""
        ids = [k for k in (eltern.get("children") or []) if k in objs]
        ids += [o["id"] for o in objs.values()
                if o.get("parent") == eltern["id"] and o["id"] not in ids]
        return ids

    # 3. Kinder + Enkel (2 Ebenen nach unten), gedeckelt über beide Ebenen.
    kinder_ids = kind_ids(fokus)
    nachfolger: list[tuple[str, dict, str]] = [
        ("Kind", objs[kid], "") for kid in kinder_ids]
    if KONTEXT_VERTIEFUNG >= 2:
        for kid in kinder_ids:
            nachfolger += [("Enkel", objs[e], kid) for e in kind_ids(objs[kid])]
    gezeigt = nachfolger[:KONTEXT_NACHFOLGER_MAX]
    weitere = len(nachfolger) - len(gezeigt)
    kinder_zeilen = [_verwandten_zeile(o, "Kind")
                     for art, o, _ in gezeigt if art == "Kind"]
    enkel_zeilen = [_verwandten_zeile(o, "Enkel", hinweis=kid)
                    for art, o, kid in gezeigt if art == "Enkel"]
    teile.append(_sektion(
        "Kinder", kinder_zeilen,
        leer_hinweis="noch keine Kind-Objekte (Verfeinerung ↓ ausstehend)"))
    if KONTEXT_VERTIEFUNG >= 2:
        teile.append(_sektion("Enkel", enkel_zeilen, weitere=weitere))

    # 4. Geschwister (gleicher Parent) — bei einer Wurzel: die anderen Wurzeln.
    eltern_id = fokus.get("parent")
    if eltern_id and eltern_id in objs:
        geschwister_ids = [i for i in kind_ids(objs[eltern_id])
                           if i != fokus["id"]]
    elif eltern_id is None:
        geschwister_ids = [o["id"] for o in objs.values()
                           if o.get("parent") is None and o["id"] != fokus["id"]]
    else:
        geschwister_ids = []
    geschwister_zeilen = [
        _verwandten_zeile(objs[gid], "Geschwister")
        for gid in geschwister_ids[:KONTEXT_GESCHWISTER_MAX]]
    teile.append(_sektion(
        "Geschwister", geschwister_zeilen,
        weitere=len(geschwister_ids) - len(geschwister_zeilen),
        leer_hinweis="keine weiteren Objekte unter demselben Parent"))

    # 5. Geerbte Attribute der Wurzel (Konzept §11.2: Vererbung ↓)
    wurzel = kette[-1]
    attribute = [c for c in storage.alle_objekte()
                 if c.get("parent") == wurzel["id"] and c["type"] == "attribut"]
    if attribute:
        liste = "; ".join(f"{a['title']}: {a.get('beschreibung') or ''}"
                          for a in attribute)
        teile.append(f"[Geerbte Attribute der Idee — müssen eingehalten werden]\n{liste}")
    return "\n\n".join(teile)


def _entscheidungstabelle_zusammenfassung(obj: dict) -> str:
    d = obj.get("data") or {}
    return json.dumps({
        "bedingungen": d.get("bedingungen", []),
        "aktionen": d.get("aktionen", []),
        "regeln": d.get("regeln", []),
        "else_aktion": d.get("else_aktion"),
    }, ensure_ascii=False)


# ------------------------------------------------- Entscheidungstabellen-Daten
# Eine Entscheidungstabelle entsteht auf ZWEI Wegen: der Nutzer füllt sie im
# Editor (Tab "Daten (JSON)") oder die KI erzeugt sie beim Verfeinern (§3.5).
# Im zweiten Fall liefert das Modell die Regeln in wechselnden Formen (Werte als
# Strings statt {name,werte}, Regeln spaltenweise oder flach statt als
# {id,bedingungen,aktionen}). Diese Normalisierung bringt das Ergebnis auf das
# Schema, das Editor UND `generiere_code_aus_tabelle` erwarten — sonst stünde
# eine gefüllt aussehende, aber unbrauchbare Tabelle im Baum.

def _et_spalten(roh: object) -> list[dict]:
    """Bedingungen/Aktionen auf [{name, werte}] bringen (Strings erlaubt)."""
    if not isinstance(roh, list):
        return []
    out: list[dict] = []
    for e in roh:
        if isinstance(e, str):
            if e.strip():
                out.append({"name": e.strip(), "werte": []})
            continue
        if not isinstance(e, dict):
            continue
        name = e.get("name") or e.get("text") or e.get("id")
        if name is None:
            continue
        roh_werte = e.get("werte") or e.get("spalten") or []
        werte = [str(w) for w in roh_werte] if isinstance(roh_werte, list) else []
        out.append({"name": str(name).strip(), "werte": werte})
    return out


def _et_regeln(roh: object, bedingungs_namen: list[str],
               aktions_namen: list[str], spalten: dict[str, list[object]]) -> list[dict]:
    """Regeln auf [{id, bedingungen:{}, aktionen:{}}] bringen.

    Akzeptiert drei Formen: bereits zeilenweise Regeln, spaltenweise Regeln
    (je Index eine Regel, Bedingungen/Aktionen als Parallel-Arrays) und flache
    Regel-Dicts, deren Schlüssel über die Spaltennamen verteilt werden.
    """
    if isinstance(roh, list) and roh:
        regeln: list[dict] = []
        for i, e in enumerate(roh):
            if not isinstance(e, dict):
                continue
            b, a = e.get("bedingungen"), e.get("aktionen")
            if b is None and a is None:
                bedingungen, aktionen = {}, {}
                for k, v in e.items():
                    if k == "id":
                        continue
                    (bedingungen if k in bedingungs_namen else aktionen)[k] = v
                regeln.append({"id": str(e.get("id") or f"R{i + 1}"),
                               "bedingungen": bedingungen, "aktionen": aktionen})
                continue
            regeln.append({
                "id": str(e.get("id") or f"R{i + 1}"),
                "bedingungen": dict(b) if isinstance(b, dict) else {},
                "aktionen": dict(a) if isinstance(a, dict) else
                            ({"ergebnis": a} if a is not None else {}),
            })
        if regeln:
            return regeln
    # Spaltenweise: Bedingungen und Aktionen liegen als Parallel-Arrays vor.
    b_spalten = spalten.get("bedingungen") or []
    a_spalten = spalten.get("aktionen") or []
    anzahl = max([len(s) for s in b_spalten + a_spalten] or [0])
    out: list[dict] = []
    for i in range(anzahl):
        bedingungen, aktionen = {}, {}
        for nr, werte in enumerate(b_spalten):
            if nr < len(bedingungs_namen) and i < len(werte):
                wert = werte[i]
                if wert not in (None, "", "*"):
                    bedingungen[bedingungs_namen[nr]] = wert
        for nr, werte in enumerate(a_spalten):
            if nr < len(aktions_namen) and i < len(werte):
                wert = werte[i]
                if wert not in (None, "", "*"):
                    aktionen[aktions_namen[nr]] = wert
        out.append({"id": f"R{i + 1}", "bedingungen": bedingungen,
                    "aktionen": aktionen})
    return out


def _et_data_normalisieren(data: dict) -> dict:
    """KI-gelieferte Entscheidungstabellen-Daten prüfen und normalisieren.

    Rückgabe {} wenn nichts Brauchbares dabei ist — dann greift im Frontend die
    Warnung „Keine Regeln — Daten leer" (statt einer stillen Falsch-Tabelle).
    Ohne Regeln, aber mit Spalten, werden die Regeln aus den Spalten gebildet
    (jeder Spaltenindex = eine Regel).
    """
    if not isinstance(data, dict) or not data:
        return {}
    bedingungen = _et_spalten(data.get("bedingungen"))
    aktionen = _et_spalten(data.get("aktionen"))
    spalten = {
        "bedingungen": [s.get("spalten") for s in (data.get("bedingungen") or [])
                        if isinstance(s, dict) and isinstance(s.get("spalten"), list)],
        "aktionen": [s.get("spalten") for s in (data.get("aktionen") or [])
                     if isinstance(s, dict) and isinstance(s.get("spalten"), list)],
    }
    regeln = _et_regeln(data.get("regeln"), [s["name"] for s in bedingungen],
                        [s["name"] for s in aktionen], spalten)
    else_roh = data.get("else_aktion") or data.get("sonstige_regel")
    else_aktion = dict(else_roh) if isinstance(else_roh, dict) else {}
    if not regeln and not (bedingungen or aktionen):
        return {}
    return {"bedingungen": bedingungen, "aktionen": aktionen,
            "regeln": regeln, "else_aktion": else_aktion}


# ---------------------------------------------------------------- Generatoren

def generiere_code_aus_tabelle(oid: str) -> dict:
    """Entscheidungstabelle -> Python-Code (Konzept §3.5: direkt übersetzbar).

    Enthält einen deterministischen Fallback: Wenn die LLM kein gültiges JSON
    liefert, wird die Tabelle regelbasiert in if/elif-Code übersetzt.
    """
    obj = storage.lade_objekt(oid)
    kontext = objekt_kontext(oid)
    prompt = f"""Du bist ein präziser Code-Generator. Übersetze die folgende
Entscheidungstabelle in ein einzelnes Python-Modul.

{kontext}

Entscheidungstabelle (das zu übersetzende Objekt):
{_entscheidungstabelle_zusammenfassung(obj)}

Anforderungen:
- Erzeuge eine Funktion `entscheide(**eingaben)`, die für jede Regel prüft,
  ob die Bedingungen erfüllt sind, und die zugehörigen Aktionen ausführt/als
  Dict zurückgibt.
- Jede Regel = ein klar kommentierter if/elif-Zweig (Regel-ID im Kommentar).
- Else-Regel (oder else-Fallback) am Ende behandeln.
- Nur reines Python, keine externen Bibliotheken, Typannotationen verwenden.
- Antworte NUR mit JSON-Objekt: {{"datei": "entscheidung.py", "code": "<python-code>"}}
"""
    antwort = chat_json(
        [{"role": "system",
          "content": "Du antwortest ausschließlich mit validem JSON."},
         {"role": "user", "content": prompt}],
        max_tokens=LLM_MAX_TOKENS_GEN, model=modell_fuer_codegen())
    code = antwort.get("code", "")
    if not code.strip():
        code = _tabelle_fallback_code(obj)
    pfad = storage.generierte_datei_schreiben(oid, "entscheidung.py", code)
    # Objekt mit Pfad + Sprache verknüpfen (Konzept §18.10)
    _setze_code_pfad(oid, pfad, "python")
    return {"objekt": oid, "pfad": pfad, "code": code,
            "modell": modell_fuer_codegen(),
            "modus": "llm" if antwort.get("code", "").strip() else "fallback"}


def _tabelle_fallback_code(obj: dict) -> str:
    """Deterministische Übersetzung Tabelle -> Python (ohne LLM)."""
    d = obj.get("data") or {}
    zeilen = [
        '"""Automatisch generiert aus Entscheidungstabelle '
        f"{obj['id']} ({obj['title']}).",
        'Jede Regel = ein if/elif-Zweig (1 Regel = 1 Test, Konzept §16.1)."""',
        "",
        "",
        "def entscheide(**eingaben: object) -> dict:",
        '    """Wertet die Regeln der Entscheidungstabelle aus."""',
    ]
    regeln = d.get("regeln") or []
    else_aktion = d.get("else_aktion")
    if not regeln:
        zeilen.append("    return {'regel': None, 'aktion': None}")
    for i, r in enumerate(regeln):
        rid = r.get("id") or f"R{i + 1}"
        bedingungen = r.get("bedingungen") or {}
        pruefungen = " and ".join(
            f"eingaben.get({k!r}) == {v!r}" for k, v in bedingungen.items())
        if not pruefungen:
            pruefungen = "True"
        aktionen = r.get("aktionen")
        if not isinstance(aktionen, dict):
            aktionen = {"ergebnis": aktionen}
        zeilen.append(f"    if {pruefungen}:  # Regel {rid}")
        zeilen.append(f"        return {json.dumps(dict(aktionen, regel=rid), ensure_ascii=False)}")
    if else_aktion:
        if not isinstance(else_aktion, dict):
            else_aktion = {"ergebnis": else_aktion}
        zeilen.append("    # Else-Regel: fängt nicht abgedeckte Kombinationen")
        zeilen.append(f"    return {json.dumps(dict(else_aktion, regel='ELSE'), ensure_ascii=False)}")
    else:
        zeilen.append("    return {'regel': None}")
    zeilen.append("")
    return "\n".join(zeilen)


def generiere_tests_aus_tabelle(oid: str) -> dict:
    """1 Regel = 1 Testfall (Konzept §16.1) — deterministisch, kein LLM nötig."""
    obj = storage.lade_objekt(oid)
    d = obj.get("data") or {}
    regeln = d.get("regeln") or []
    module = "entscheidung"
    zeilen = [
        '"""Automatisch generierte Tests: 1 Regel = 1 Testfall.',
        f"Quelle: Entscheidungstabelle {obj['id']} ({obj['title']}).\"\"\"",
        "import importlib.util",
        "from pathlib import Path",
        "",
        "_PFAD = Path(__file__).resolve().parent / 'entscheidung.py'",
        "",
        "def _lade():",
        "    spec = importlib.util.spec_from_file_location("
        f"'{module}', _PFAD)",
        "    mod = importlib.util.module_from_spec(spec)",
        "    spec.loader.exec_module(mod)",
        "    return mod",
        "",
        "",
    ]
    for i, r in enumerate(regeln):
        rid = r.get("id") or f"R{i + 1}"
        bedingungen = r.get("bedingungen") or {}
        aktionen = r.get("aktionen")
        if not isinstance(aktionen, dict):
            aktionen = {"ergebnis": aktionen}
        args = ", ".join(f"{k}={v!r}" for k, v in bedingungen.items())
        erwartet = json.dumps(aktionen, ensure_ascii=False, sort_keys=True)
        zeilen += [
            f"def test_regel_{str(rid).lower().replace('-', '_')}():",
            f"    \"\"\"Regel {rid}: {bedingungen!r} -> {erwartet!r}\"\"\"",
            "    mod = _lade()",
            f"    ergebnis = mod.entscheide({args})",
            f"    assert ergebnis == {erwartet}",
            "",
            "",
        ]
    code = "\n".join(zeilen)
    pfad = storage.generierte_datei_schreiben(oid, "test_entscheidung.py", code)
    _setze_code_pfad(oid, pfad, "python")
    return {"objekt": oid, "pfad": pfad, "anzahl_tests": len(regeln)}


def generiere_code_allgemein(oid: str) -> dict:
    """Allgemeiner Code-Generator für Nicht-ET-Objekte (Konzept §5.3).

    Assembliert Prompt aus Kontext (Parent-Kette, geerbte Attribute) und
    lässt die KI Code für das Objekt schreiben.

    Sprachauswahl (Smart Default, §18.10 + LeanAI "Rust First" pragmatisch):
    - Ist im Objekt oder einem Vorfahren `data.sprache` gesetzt, wird diese
      verwendet (Explizite Wahl des Users / der KI).
    - Andernfalls entscheidet die KI anhand der Domäne:
      * CRUD/Web-App/Formulare/Reports → Python (FastAPI)
      * CLI/Performance/Embedded/Systems → Rust
      * OSS-Blueprint-Match → Sprache des Matches
    """
    obj = storage.lade_objekt(oid)
    kontext = objekt_kontext(oid)
    data = obj.get("data") or {}

    # Explizite Sprachwahl am Objekt oder in der Vorfahren-Kette?
    vorgabe_sprache = data.get("sprache")
    if not vorgabe_sprache:
        # Vorfahren-Kette traversieren (parent → parent → ...) bis eine
        # data.sprache gefunden wird oder die Wurzel erreicht ist.
        _pid = obj.get("parent")
        _seen = {oid}
        while _pid and _pid not in _seen:
            _seen.add(_pid)
            try:
                _parent = storage.lade_objekt(_pid)
            except storage.ObjektNichtGefunden:
                break
            _pd = _parent.get("data") or {}
            if _pd.get("sprache"):
                vorgabe_sprache = _pd["sprache"]
                break
            _pid = _parent.get("parent")

    if vorgabe_sprache:
        sprache = str(vorgabe_sprache).lower()
        sprache_label = {"python": "Python (Stdlib, Typannotationen)",
                         "rust": "Rust (idiomatic, serde, tokio falls nötig)",
                         "yaml": "YAML"}.get(sprache, sprache)
        sprache_prompt = f"Generiere Code in {sprache_label}."
        sprache_ext = {"python": ".py", "rust": ".rs", "yaml": ".yaml"}.get(sprache, ".py")
        sprache_json = sprache
    else:
        # Smart Default: KI entscheidet domänenbewusst
        sprache_prompt = (
            "Wähle die passende Programmiersprache für diese Domäne:\n"
            "- CRUD/Web-App/Formulare/Reports/Datenverarbeitung → Python (Stdlib, Typannotationen)\n"
            "- CLI/Performance-kritisch/Embedded/Systems → Rust (idiomatic, serde, tokio falls nötig)\n"
            "Antworte mit der gewählten Sprache im Feld 'sprache' (python oder rust)."
        )
        sprache_ext = None  # wird aus der Antwort bestimmt
        sprache_json = None

    prompt = f"""Du bist ein präziser Code-Generator im Tool 'KI-Entwicklung'.
{sprache_prompt}

{kontext}

Anforderungen:
- Leite die Funktionalität aus dem Objekt und seinen Daten ab.
- Sprechende Namen, vollständige Typannotationen.
- Antworte NUR mit JSON: {{"sprache": "python|rust", "datei": "<dateiname>", "code": "<code>"}}
"""
    antwort = chat_json(
        [{"role": "system",
          "content": "Du antwortest ausschließlich mit validem JSON."},
         {"role": "user", "content": prompt}],
        max_tokens=LLM_MAX_TOKENS_GEN, model=modell_fuer_codegen())

    # Sprache aus Antwort oder Default
    sprache = (antwort.get("sprache") or sprache_json or "python").lower()
    if sprache not in ("python", "rust", "yaml"):
        sprache = "python"
    if not sprache_ext:
        sprache_ext = {"python": ".py", "rust": ".rs", "yaml": ".yaml"}[sprache]

    code = antwort.get("code", "")
    if not code.strip():
        code = '"""Keine Ausgabe — Generierung wiederholen."""\n'
    datei = antwort.get("datei") or f"modul{sprache_ext}"
    if not str(datei).endswith(sprache_ext):
        datei = str(datei).rsplit(".", 1)[0] + sprache_ext
    # B9-Fix: die KI kann im 'datei'-Feld einen PFAAAD-Prefix mitliefern
    # (z.B. den aus data.pfad zurückgegebenen Pfad aus dem Objekt-Kontext
    # parodieren — 'generiert/<oid>/x.py'). generierte_datei_schreiben()
    # hängt selbst schon 'generiert/<oid>/' davor → ohne Basename-Strip
    # entstehen doppelt verschachtelte Dateien und data.pfad wird
    # 'generiert/<oid>/generiert/<oid>/x.py' (Code-Viewer bleibt leer).
    datei = str(datei).replace("\\", "/").rsplit("/", 1)[-1]
    pfad = storage.generierte_datei_schreiben(oid, datei, code)
    _setze_code_pfad(oid, pfad, sprache, snapshot_action="codegen")
    return {"objekt": oid, "pfad": pfad, "code": code,
            "sprache": sprache,
            "modell": modell_fuer_codegen(), "modus": "llm"}


def _setze_code_pfad(oid: str, pfad: str, sprache: str,
                     snapshot_action: str | None = None) -> None:
    """Setzt `data.pfad` + `data.sprache` am Code-Objekt (Konzept §18.10).

    Der Pfad wird relativ zu `DATA_DIR` gespeichert ('generiert/<oid>/x.py')
    und immer mit '/' als Trenner — ein Windows-'\\\\' wäre im Container kein
    gültiger Pfad und würde den Code-Viewer ins Leere laufen lassen.
    """
    from pathlib import Path as _P
    try:
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        return
    data = dict(obj.get("data") or {})
    try:
        rel_pfad = _P(pfad).relative_to(storage.DATA_DIR).as_posix()
    except ValueError:
        rel_pfad = _P(pfad).as_posix()
    data["pfad"] = rel_pfad
    data["sprache"] = sprache
    storage.update_objekt(oid, {"data": data}, user="ki",
                          snapshot_action=snapshot_action)


# ------------------------------------------------ Validation-Loop (§18.14.1)
# Nach der Generierung eines `code`-Objekts mit docker-compose-Inhalt wird die
# Datei syntaktisch geprüft, BEVOR sie dem Nutzer als "Fertig" gezeigt wird.
# §18.14.1 nennt dafür `docker compose config` + `docker compose up --dry-run`;
# §18.15 verlagert das auf den Hermes-Execution-Agent (kein DinD im Container).
# Bis dahin läuft HIER ein lokaler, abhängigkeitsfreier YAML/Compose-Struktur-
# Check — er erkennt kaputtes YAML und offensichtlich ungültige Compose-
# Strukturen, OHNE Docker zu benötigen. Ein Fehler verwirft das Objekt NICHT:
# es bekommt `data.stale` + `data.validation_error` (§18.14.1 Punkt 4).

# Dateinamen, die als docker-compose-Artefakt gelten.
_COMPOSE_DATEIEN = ("docker-compose.yml", "docker-compose.yaml", "compose.yml",
                    "compose.yaml")

# Schlüssel, die auf oberster Ebene einer Compose-Datei erlaubt sind.
_COMPOSE_TOP_SCHLUESSEL = frozenset({
    "services", "networks", "volumes", "configs", "secrets", "name", "version",
    "include",
})


def _docker_cli_verfuegbar() -> bool:
    """Ist die docker-CLI im Prozess nutzbar? (§18.14.1)

    Im Container ist sie bewusst NICHT installiert (kein DinD); dann fällt die
    Prüfung auf den lokalen YAML/Struktur-Check zurück. Über
    `KI_VALIDATION_DISABLED=true` lässt sich der CLI-Teil hart abschalten.
    """
    if os.environ.get("KI_VALIDATION_DISABLED", "").lower() in ("1", "true", "yes"):
        return False
    return shutil.which("docker") is not None or \
        shutil.which("docker-compose") is not None


def _compose_cmd() -> list[str] | None:
    """Basis-Kommando für `docker compose` bzw. `docker-compose` (best effort)."""
    if shutil.which("docker"):
        return ["docker", "compose"]
    if shutil.which("docker-compose"):
        return ["docker-compose"]
    return None


def _lokale_compose_pruefung(inhalt: str) -> tuple[bool, str]:
    """YAML-/Struktur-Check einer Compose-Datei ohne Docker (§18.14.1).

    Rückgabe: (gültig, fehlertext). Prüft:
    - Datei ist nicht leer und gültiges YAML (sofern PyYAML vorhanden),
    - `services` ist ein nicht-leeres Mapping,
    - jeder Service hat `image` oder `build`,
    - Top-Level-Schlüssel sind Compose-bekannt (Tippfehler-Schutz).
    """
    if not (inhalt or "").strip():
        return False, "Leere docker-compose-Datei"
    try:
        import yaml  # type: ignore
    except ImportError:
        yaml = None  # type: ignore
    if yaml is None:
        # Kein YAML-Parser: nur die grobe Struktur prüfen.
        return (True, "") if "services:" in inhalt else \
            (False, "Keine 'services:'-Sektion gefunden")
    try:
        doc = yaml.safe_load(inhalt)
    except Exception as e:  # noqa: BLE001 — PyYAML wirft viele Fehlertypen
        return False, f"YAML ungültig: {e}"
    if doc is None:
        return False, "Leeres Compose-Dokument"
    if not isinstance(doc, dict):
        return False, "Compose-Dokument ist keine Mapping-Struktur"
    services = doc.get("services")
    if not isinstance(services, dict) or not services:
        return False, "Keine Services definiert ('services' fehlt oder leer)"
    for name, svc in services.items():
        if not isinstance(svc, dict):
            return False, f"Service '{name}' ist kein Mapping"
        if "image" not in svc and "build" not in svc:
            return False, f"Service '{name}' hat weder 'image' noch 'build'"
    unbekannt = [k for k in doc
                 if str(k) not in _COMPOSE_TOP_SCHLUESSEL
                 and not str(k).startswith("x-")]
    if unbekannt:
        return False, ("Unbekannte Top-Level-Schluessel: "
                       + ", ".join(map(str, unbekannt)) + " (Tippfehler?)")
    return True, ""


def _docker_compose_config(inhalt: str) -> tuple[bool, str]:
    """`docker compose -f <tmp> config` ausführen (§18.14.1, wenn CLI vorhanden).

    Rückgabe: (gültig, ausgabe). Die Ausgabe wird auf 2000 Zeichen gekürzt —
    der volle Log stünde sonst ungefiltert in `data.validation_error`.
    """
    cmd = _compose_cmd()
    if cmd is None:
        return True, "docker compose CLI nicht verfuegbar"
    tmp = Path(tempfile.mkdtemp(prefix="ki-compose-"))
    datei = tmp / "docker-compose.yml"
    env_datei = tmp / ".env"
    try:
        # ${VAR:?Fehler} und ${VAR} Variablen beim Validieren mit
        # Dummy-Werten versehen — die :?-Syntax wirft bei
        # `docker compose config` einen Fehler wenn die Variable fehlt.
        # Das ist korrekt fuer die Produktion, aber die Validierung
        # blockiert (die .env existiert ja noch nicht, nur .env.example).
        # Loesung: :? durch :-dummy ersetzen UND eine Dummy-.env schreiben.
        import re as _re
        inhalt_val = _re.sub(
            r"\$\{(\w+):\?[^}]*\}", r"${\1:-dummy}", inhalt)
        # Auch ${VAR} ohne Default braucht einen Wert in .env
        variablen = set(_re.findall(r"\$\{(\w+)(?::|-)[^}]*\}", inhalt_val))
        variablen |= set(_re.findall(r"\$\{(\w+)\}", inhalt_val))
        env_inhalt = "\n".join(f"{v}=dummy" for v in sorted(variablen))
        env_datei.write_text(env_inhalt + "\n", encoding="utf-8")
        datei.write_text(inhalt_val, encoding="utf-8")
        r = subprocess.run(cmd + ["-f", str(datei), "config"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            return True, (r.stdout or "")[:2000]
        fehler = (r.stderr or r.stdout or "").strip()
        return False, fehler[:2000] or "docker compose config fehlgeschlagen"
    except (subprocess.SubprocessError, OSError) as e:
        return False, f"docker compose config nicht ausfuehrbar: {e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def validiere_compose(inhalt: str, projekt: str = "") -> dict:
    """Compose-Inhalt validieren (§18.14.1, §18.15). Rückgabe: {valid, fehler, quelle}.

    Reihenfolge:
    1. lokaler YAML/Struktur-Check (immer, schnell, offline) — fängt kaputtes
       YAML und offensichtliche Compose-Fehler ohne Netz/Docker ab.
    2. Execution Layer (§18.15): ist `A2A_EXEC_ENABLED` gesetzt, validiert
       Hermes Desktop den Inhalt (`docker compose config` + `--dry-run`) —
       das kann der Container selbst nicht. Fällt der Aufruf aus (Timeout,
       Netz, Auth), greift der lokale Pfad als Fallback.
    3. `docker compose config` im Prozess (nur wenn die CLI hier existiert).

    `projekt` ist das Ziel-Verzeichnis-Kürzel unter `/opt/data/projects/`; ohne
    Angabe bleibt es leer (Hermes validiert dann ohne Projekt-Zuordnung).
    """
    gueltig, fehler = _lokale_compose_pruefung(inhalt)
    if not gueltig:
        return {"valid": False, "fehler": fehler, "quelle": "lokal"}

    if a2a_client.execution_aktiv():
        try:
            antwort = a2a_client.validate_docker_compose(inhalt, projekt)
        except a2a_client.A2AFehler as e:
            logger.warning("Execution-Validierung fehlgeschlagen, lokaler "
                           "Fallback: %s", e)
        else:
            if str(antwort.get("task") or "") == "validate_docker_compose":
                fehlerliste = antwort.get("errors") or []
                warnungen = antwort.get("warnings") or []
                if isinstance(fehlerliste, str):
                    fehlerliste = [fehlerliste]
                if antwort.get("valid") is True:
                    return {"valid": True, "fehler": "", "quelle": "hermes-a2a",
                            "warnings": warnungen}
                text = "; ".join(str(f) for f in fehlerliste) or \
                    str(antwort.get("rohtext") or "") or \
                    "Hermes meldete die Compose-Datei als ungültig"
                return {"valid": False, "fehler": text[:2000],
                        "quelle": "hermes-a2a", "warnings": warnungen}
        # Kein verwertbares Ergebnis (kein JSON o.ä.) -> lokal weiterprüfen.

    if _docker_cli_verfuegbar():
        ok, ausgabe = _docker_compose_config(inhalt)
        if not ok:
            return {"valid": False, "fehler": ausgabe, "quelle": "docker"}
        return {"valid": True, "fehler": "", "quelle": "docker"}
    return {"valid": True, "fehler": "", "quelle": "lokal"}


def _objekt_inhalt(obj: dict) -> str:
    """Quelltext eines code-Objekts: `data.code` oder die Datei auf `data.pfad`."""
    data = obj.get("data") or {}
    inhalt = str(data.get("code") or "")
    if not inhalt.strip() and data.get("pfad"):
        try:
            from pathlib import Path as _P
            inhalt = (_P(storage.DATA_DIR) / str(data["pfad"]).replace("\\", "/")
                      ).read_text(encoding="utf-8")
        except (OSError, KeyError, TypeError):
            inhalt = ""
    return inhalt


def _compose_inhalt(obj: dict) -> str:
    """Compose-Inhalt eines code-Objekts (`data.code` oder `data.pfad`)."""
    return _objekt_inhalt(obj)


def _projekt_wurzel(obj_id: str) -> dict:
    """Wurzel-Objekt (idee) eines Projekts — über die Parent-Kette (Zyklus-sicher)."""
    obj = storage.lade_objekt(obj_id)
    gesehen: set[str] = set()
    while obj.get("parent") and obj["id"] not in gesehen:
        gesehen.add(obj["id"])
        try:
            obj = storage.lade_objekt(str(obj["parent"]))
        except storage.ObjektNichtGefunden:
            break
    return obj


def _projekt_slug(obj_id: str) -> str:
    """Projekt-Kürzel für den Execution-Layer (Wurzel-Titel -> slug).

    Hermes legt generierte Projekte unter `/opt/data/projects/{prod|test}/<slug>/`
    ab (§18.15). Der Slug ist der kleingeschriebene Wurzel-Titel mit
    Bindestrichen — identisch für Validierung, Deploy und Tests, damit alle drei
    Flows dasselbe Verzeichnis treffen. Umlaute werden transliteriert
    (ä→ae, ö→oe, ü→ue, ß→ss), damit der Ordnername lesbar bleibt.
    """
    titel = str(_projekt_wurzel(obj_id).get("title") or "").strip().lower()
    for umlaut, ersatz in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        titel = titel.replace(umlaut, ersatz)
    slug = re.sub(r"[^a-z0-9]+", "-", titel).strip("-")
    return slug[:60] or "projekt"


def _projekt_bereich() -> str:
    """Ziel-Bereich für generierte Projekte: prod | test (aus `source`)."""
    return "test" if "test" in a2a_client.execution_source().lower() else "prod"


def _ist_compose_objekt(obj: dict) -> bool:
    """Ist das ein docker-compose-Artefakt? (Titel, Endung oder sprache)"""
    data = obj.get("data") or {}
    titel = str(obj.get("title") or "")
    klein = titel.lower()
    return (titel in _COMPOSE_DATEIEN
            or (klein.endswith((".yml", ".yaml")) and "compose" in klein)
            or data.get("sprache") == "yaml")


def validiere_code_objekt(oid: str) -> dict | None:
    """Validation-Loop auf ein `code`-Objekt anwenden (§18.14.1).

    Nur Compose-Artefakte (Titel/Endung `docker-compose.yml` o.ä., `data.sprache`
    yaml) werden geprüft — Python-Snippets haben keinen Compose-Sinn. Bei Erfolg
    wird `data.validated = true` gesetzt (evtl. vorhandener Alt-Fehler geräumt);
    bei Fehler `data.stale = true` + `data.validation_error` (NICHT verworfen).

    Rückgabe: None, wenn das Objekt keine Compose-Datei ist; sonst
    {valid, fehler, quelle, objekt}.
    """
    try:
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        return None
    if obj.get("type") != "code" or not _ist_compose_objekt(obj):
        return None
    inhalt = _compose_inhalt(obj)

    ergebnis = validiere_compose(inhalt, _projekt_slug(oid))
    neu = dict(storage.lade_objekt(oid).get("data") or {})

    if ergebnis["valid"]:
        neu["validated"] = True
        neu["validated_source"] = ergebnis["quelle"]
        neu.pop("validation_error", None)
        storage.update_objekt(oid, {"data": neu}, user="ki", propagieren=False)
        return {"valid": True, "fehler": "", "quelle": ergebnis["quelle"],
                "warnings": ergebnis.get("warnings") or [], "objekt": oid}

    # Fehlerfall (§18.14.1 Punkt 4): NICHT verwerfen — als stale markieren.
    neu["validated"] = False
    neu["validated_source"] = ergebnis["quelle"]
    neu["validation_error"] = ergebnis["fehler"]
    neu["stale"] = True
    neu["stale_reason"] = "Validierung fehlgeschlagen"
    storage.update_objekt(oid, {"data": neu}, user="ki", propagieren=False)
    storage.mit_historie(oid, {
        "ts": int(time.time()), "user": "ki",
        "action": "validation_failed", "field": "data",
        "old": None, "new": {"validation_error": ergebnis["fehler"]},
        "reason": f"Compose-Validierung fehlgeschlagen ({ergebnis['quelle']})"})
    return {"valid": False, "fehler": ergebnis["fehler"],
            "quelle": ergebnis["quelle"], "warnings": ergebnis.get("warnings") or [],
            "objekt": oid}


# ------------------------------------------------ Execution Layer (§18.15)
# Nach der Validierung (lokal/Hermes) kann der Nutzer ein validiertes
# code-Objekt deployen und Tests ausführen lassen. Beides läuft über Hermes
# Desktop (Execution Agent) — der Container hat kein Docker. Ohne
# `A2A_EXEC_ENABLED` bzw. ohne Hermes bleibt der Flow aus.

def _subtree_code_objekte(oid: str) -> list[dict]:
    """Alle code-Objekte im Subtree unter `oid` (inkl. `oid` selbst, falls code)."""
    out: list[dict] = []
    for obj in storage.projekt_teilbaum(oid):
        if obj.get("type") == "code":
            out.append(obj)
    return out


def _normalisiere_health(roh: str) -> str:
    """Hermes-Health-Antwort (Freitext) auf das §18.15-ENUM normalisieren:
    healthy | unhealthy | unknown.

    Bekannte Muster (t_f793e903):
    - 'healthy' / 'Up 45 seconds' / 'running (…)' / 'compose --wait bestanden'
      → healthy — auch ohne definierten Docker-Healthcheck ist der Container
      hoch (degraded-OK), nicht 'unknown'.
    - 'unhealthy' / 'dead' / 'exited' / 'restarting' → unhealthy.
    - alles andere → unknown.
    """
    r = str(roh or "").strip().lower()
    if any(w in r for w in ("unhealthy", "dead", "exited", "restarting")):
        return "unhealthy"
    if ("healthy" in r or r.startswith("up") or r.startswith("running")
            or "compose --wait" in r):
        return "healthy"
    return "unknown"


def _deploy_status_setzen(oid: str, status: str, **felder) -> None:
    """`data.status` = entwurf|generated|validated|deployed|failed (§18.15)."""
    data = dict(storage.lade_objekt(oid).get("data") or {})
    data["status"] = status
    data.update(felder)
    storage.update_objekt(oid, {"data": data}, user="ki", propagieren=False)


def deploye_code_objekt(oid: str) -> dict:
    """Ein validiertes Compose-Artefakt über Hermes deployen (§18.15 Flow 2).

    Nur Compose-Artefakte und nur mit `data.validated = true` — der
    Sicherheits-Aspekt aus §18.15 verlangt Validierung VOR dem Deployment.
    Der Nutzer-Klick selbst ist die Deploy-Bestätigung.

    Rückgabe: {deployed, status, container_id, port, health, fehler, a2a}
    """
    obj = storage.lade_objekt(oid)                      # ObjektNichtGefunden
    if obj.get("type") != "code" or not _ist_compose_objekt(obj):
        return {"deployed": False, "status": "abgelehnt",
                "fehler": "Deploy gilt nur für code-Objekte mit "
                          "docker-compose-Inhalt (§18.15)"}
    data = obj.get("data") or {}
    if data.get("validated") is not True:
        return {"deployed": False, "status": "abgelehnt",
                "fehler": "Deploy nur nach bestandener Validierung "
                          "(data.validated != true, §18.15)"}
    if not a2a_client.execution_aktiv():
        return {"deployed": False, "status": "fehler",
                "fehler": "Execution Layer nicht aktiviert (A2A_EXEC_ENABLED)"}

    # C2-Fix: Vorab-Check BEVOR der A2A-Task losgeschickt wird — leeres
    # Artefakt erzeugt sonst nur ein 'deployed:false' auf dem Hermes-Host
    # ohne Diagnose.
    compose_inhalt = _compose_inhalt(obj)
    if not compose_inhalt.strip():
        return {"deployed": False, "status": "abgelehnt",
                "fehler": "Kein deploybares docker-compose-Artefakt: das Objekt "
                          "hat weder data.code noch eine Datei unter data.pfad. "
                          "Erst 'Code generieren', dann deployen (§18.15)."}

    slug = _projekt_slug(oid)
    bereich = _projekt_bereich()
    # C2-Fix: Host-Ziel-Pfad (Windows), dort deployt der Execution-Layer —
    # das alte /opt/data/projects/<...> existiert auf dem Hermes-Host nicht
    # (die Files liegen im App-Container) und lieferte 'deployed:false ohne
    # Ursache'.
    host_pfad = (f"C:/Data/privat/AI/projekte/"
                 f"generierte-projekte/{bereich}/{slug}/")
    # Quelle: der Projektordner im Container, in dem die compose-Datei liegt
    # (data.pfad ist relativ zu /app/data gespeichert). Das Verzeichnis wird
    # komplett per docker cp kopiert — Geschwister (src/, Dockerfile) kommen
    # mit. Ohne data.pfad: compose-Inhalt inline als files-Sendeformat.
    container = a2a_client.execution_source()          # aistudio-test | aistudio-prod
    datei_basis = str(str(data.get("pfad") or "").replace("\\", "/")).lstrip("/")
    source_path: str | None = None
    if datei_basis.startswith("generiert/") and "/" in datei_basis[len("generiert/"):
        ]:
        source_path = "/app/data/" + datei_basis.rsplit("/", 1)[0]
    elif datei_basis.startswith("/app/data/") and "/" in datei_basis[len(
            "/app/data/"):]:
        source_path = datei_basis.rsplit("/", 1)[0]
    files: dict[str, str] | None = None
    if not source_path:
        files = {"docker-compose.yml": compose_inhalt}
    quelle = (f"docker cp {container}:{source_path}/. -> {host_pfad}"
              if source_path else f"inline files -> {host_pfad}")
    try:
        antwort = a2a_client.deploy_docker_compose(
            host_pfad, source_path=source_path, container=container, files=files)
    except a2a_client.A2AFehler as e:
        _deploy_status_setzen(oid, "failed", validation_error=f"Deploy: {e}")
        return {"deployed": False, "status": "fehler",
                "fehler": f"Execution-Task nicht ausgeführt ({quelle}): {e}"}

    if antwort.get("deployed") is True:
        port = antwort.get("port")
        # §18.15: data.health ist ein ENUM (healthy | unhealthy | unknown) —
        # die freie Hermes-Antwort ("Up 45 seconds", "running (compose --wait
        # bestanden, kein Healthcheck definiert)") normalisieren:
        health = _normalisiere_health(str(antwort.get("health") or ""))
        _deploy_status_setzen(
            oid, "deployed", validated=True,
            container_id=str(antwort.get("container_id") or ""),
            port=port if isinstance(port, int) else None,
            health=health,
            project_path=host_pfad)
        storage.mit_historie(oid, {
            "ts": int(time.time()), "user": "user",
            "action": "deployed", "field": "data",
            "old": data.get("status"), "new": {"status": "deployed", "port": port},
            "reason": f"Deploy über Hermes Desktop ({host_pfad})"})
        return {"deployed": True, "status": "deployed",
                "container_id": str(antwort.get("container_id") or ""),
                "port": port if isinstance(port, int) else None,
                "health": str(antwort.get("health") or "unknown"),
                "project_path": host_pfad,
                "a2a": antwort.get("a2a")}

    fehlerliste = antwort.get("errors") or []
    if isinstance(fehlerliste, str):
        fehlerliste = [fehlerliste]
    if "deployed" not in antwort:
        # Hermes hat den Task vermutlich gar nicht ausgeführt (keine
        # strukturierte Antwort) — Rohantwort als Diagnose durchreichen.
        fehler = ("Hermes-Antwort ohne 'deployed'-Feld — Task wurde "
                  "wahrscheinlich nicht ausgeführt. ")
        roh = str(antwort.get("rohtext") or "").strip()
        fehler += (f"Antwort-Ausschnitt: {roh[:400]}" if roh
                   else "Keine Text-Antwort erhalten.")
    else:
        fehler = "; ".join(str(f) for f in fehlerliste) or \
            str(antwort.get("rohtext") or "")[:500] or \
            "Deploy fehlgeschlagen ohne Fehlermeldung vom Execution-Layer"
    fehler = f"{fehler} | Quelle: {quelle}"
    _deploy_status_setzen(oid, "failed", stale=True,
                          stale_reason="Deploy fehlgeschlagen",
                          validation_error=fehler[:2000])
    return {"deployed": False, "status": "fehler",
            "fehler": fehler[:2000], "project_path": host_pfad,
            "a2a": antwort.get("a2a")}


def fuehre_tests_aus(oid: str) -> dict:
    """Tests eines test-Objekts über Hermes ausführen (§18.15 Flow 3).

    Sammelt ALLE test-Objekte des Projekt-Subtrees + die code-Objekte (der
    getestete Code) und schickt sie an Hermes (`pytest`/`npm test`). Scope ist
    die Wurzel des Projekts — so finden Tests und getestete Module auch dann
    zusammen, wenn sie Geschwister sind statt untereinander zu hängen.
    Sprache: `data.language` des Test-Objekts, sonst `python`.
    """
    obj = storage.lade_objekt(oid)                      # ObjektNichtGefunden
    wurzel = _projekt_wurzel(oid)
    subtree = storage.projekt_teilbaum(wurzel["id"])
    tests = [o for o in subtree if o.get("type") == "test"]
    if obj.get("type") == "test" and obj not in tests:
        tests.append(obj)
    codes = [o for o in subtree if o.get("type") == "code"]
    if not tests:
        return {"ausgefuehrt": False, "fehler":
                "Kein test-Objekt im Projekt — nichts auszuführen (§18.15)"}
    sprache = str((obj.get("data") or {}).get("language")
                  or (tests[0].get("data") or {}).get("sprache") or "python")
    if not a2a_client.execution_aktiv():
        return {"ausgefuehrt": False, "fehler":
                "Execution Layer nicht aktiviert (A2A_EXEC_ENABLED)"}

    # C7-Fix: Nutzlast begrenzen — 2000 Objekte als inline-Files treiben den
    # A2A-Task in den Wartezeit-Tod. Max. 60 Test- + 60 Code-Dateien, je Datei
    # max. 20k Zeichen; leere Objekte überspringen. Bei Überschuss steht ein
    # klarer Hinweis im Ergebnis statt eines stillen Timeouts.
    max_dateien, max_zeichen = 60, 20000

    def _sammle(objekte: list[dict], fallback: str) -> list[dict]:
        dateien = []
        for o in objekte[:max_dateien]:
            inhalt = _objekt_inhalt(o)
            if len(inhalt) > max_zeichen:
                inhalt = inhalt[:max_zeichen] + "\n# ... (gekürzt für den Test-Task)"
            if inhalt.strip():
                dateien.append({"name": _dateiname(o, fallback), "code": inhalt})
        return dateien

    test_send = _sammle(tests, "test.py")
    code_send = _sammle(codes, "modul.py")
    if not test_send:
        return {"ausgefuehrt": False, "fehler":
                "Kein Test-Inhalt im Projekt: alle test-Objekte haben weder "
                "data.code noch data.pfad — erst Tests generieren (§16.1)"}
    timeout_s = 120
    slug = _projekt_slug(oid)
    try:
        antwort = a2a_client.run_tests(test_send, code_send, sprache, slug,
                                       timeout_s=timeout_s)
    except a2a_client.A2AFehler as e:
        return {"ausgefuehrt": False, "fehler":
                f"Execution-Task fehlgeschlagen ({len(test_send)} Test-/"
                f"{len(code_send)} Code-Dateien): {e}"}

    lauf_timeout = bool(antwort.get("timeout"))
    ergebnis = {
        "ausgefuehrt": True,
        "passed": int(antwort.get("passed") or 0),
        "failed": int(antwort.get("failed") or 0),
        "output": str(antwort.get("output") or "")[:8000],
        "language": sprache,
        "timeout": lauf_timeout,
        "ts": int(time.time()),
    }
    if lauf_timeout:
        ergebnis["output"] = (
            str(antwort.get("output") or "")[:6000]
            + f"\n\n⏱️ Abbruch nach {timeout_s}s — Test-Run hat das "
              "Hard-Timeout überschritten (keine weiteren Tests ausgeführt)."
        )[:8000]
    if len(tests) > len(test_send) or len(codes) > len(code_send):
        ergebnis["hinweis"] = (
            f"Test-Run auf {len(test_send)} Test- + {len(code_send)} "
            f"Code-Dateien begrenzt (Gesamtprojekt: {len(tests)} test-/ "
            f"{len(codes)} code-Objekte) — für den Rest ein einzelnes "
            "test-Objekt ausführen.")
    # Ergebnis am Test-Objekt festhalten (§18.15: test-Objekt data.results).
    for t in tests:
        data = dict(storage.lade_objekt(t["id"]).get("data") or {})
        data["results"] = ergebnis
        storage.update_objekt(t["id"], {"data": data}, user="ki",
                              propagieren=False)
    return ergebnis


def _dateiname(obj: dict, fallback: str) -> str:
    """Dateiname eines code-/test-Objekts aus `data.pfad`, sonst der Titel/Fallback."""
    data = obj.get("data") or {}
    pfad = str(data.get("pfad") or "").strip()
    if pfad:
        return pfad.replace("\\", "/").rsplit("/", 1)[-1]
    titel = str(obj.get("title") or "").strip()
    return titel or fallback


def _typ_hinweis(typ: str) -> str:
    """Typ-spezifischer Zusatz für den Verfeinerungs-Prompt.

    Zentrale Unterscheidung: 'konzept' konkretisiert WAS die App tun soll
    (funktional), 'design' (HLD) entscheidet WIE sie gebaut wird (technisch).
    """
    if typ == "idee":
        return """WICHTIG — KONZEPT vs. HLD:
Die Idee lässt sich auf zwei Achsen konkretisieren, und beide sind erlaubt:
- 'konzept' = WAS soll die App tun? (funktional: Use Cases, Anforderungen,
  Zielgruppe, fachliche Regeln). Technologie-frei, beschreibt Verhalten.
- 'design'  = WIE soll sie gebaut werden? (technisch: Architektur, Stack,
  Komponenten, Betrieb). Hier kommen Umsetzungsvarianten ins Spiel.

Schlage in deiner Antwort BEIDES vor, sofern zur Idee passend: mindestens ein
'konzept'-Kind UND mindestens ein 'design'-Kind. Ein 'konzept'-Kind ist KEIN
Pflicht-Schritt — wenn die Idee rein technisch ist, reicht 'design'.

Erkläre die Aufteilung in der Beschreibung des 'konzept'-Kindes kurz selbst,
z.B.: "Konzept = was die App tun soll, HLD = wie sie gebaut wird. Soll ich
beide erstellen? Dieses Objekt klärt zuerst das WAS."
"""
    if typ == "konzept":
        return """WICHTIG — 'konzept' verfeinert man in:
- 'prozess' für Use Cases / Abläufe (z.B. "Artikel anlegen", "Artikel suchen")
- 'attribut' für Anforderungen und Zielgruppe (z.B. "Suche < 200 ms",
  "Zielgruppe: Redakteure ohne Technik-Kenntnisse")
- 'datenmodell' für die fachlichen Entitäten, die das Konzept voraussetzt
Erzeuge KEINE 'design'-Kinder: die Technologie-Entscheidung (WIE) gehört ins
HLD, nicht ins Konzept. Bleibe funktional und technikfrei.
"""
    return ""


VARIANTEN_BLOCK = """VARIANTEN-LOGIK: Wenn es für dieses Objekt mehrere sinnvolle
Umsetzungsvarianten gibt (z.B. Eigenentwicklung vs. OpenSource,
verschiedene Technologie-Stacks, verschiedene Architektur-Ansätze), erzeuge
für JEDE Variante ein Kind-Objekt und markiere genau eine Variante als
empfohlen: data.recommended=true plus data.begruendung (1-2 Sätze, warum
genau diese Variante empfohlen wird). Alle anderen Varianten bekommen
data.recommended=false plus data.begruendung (warum nicht empfohlen).
Wenn es nur EINEN klaren Weg gibt, erzeuge normale Kinder OHNE
recommended- und begruendung-Feld."""

# Eine Entscheidungstabelle ohne gefüllte `data` ist wertlos: der Nutzer sieht
# nur einen Titel und muss die Regeln von Hand nachtragen (§3.5). Deshalb
# verlangt der Prompt für jedes Kind vom Typ 'entscheidungstabelle' das
# vollständige Schema — genau das, was der Editor im Tab "Daten (JSON)" liest
# und was `generiere_code_aus_tabelle` deterministisch in Python übersetzt.
TABELLEN_BLOCK = """ENTSCHEIDUNGSTABELLE — PFLICHT-DATEN: Für jedes Kind vom Typ
'entscheidungstabelle' darf data NICHT leer bleiben. Fülle das Schema
vollständig und strukturiere die Regeln so, dass daraus direkt Code
generierbar ist:
  data.bedingungen = [{"name": "<bedingung>", "werte": ["<wert1>", "<wert2>"]}]
  data.aktionen     = [{"name": "<aktion>", "werte": ["<ergebnis1>", "<ergebnis2>"]}]
  data.regeln       = [{"id": "R1",
                        "bedingungen": {"<bedingung>": "<wert>"},
                        "aktionen":     {"<aktion>": "<ergebnis>"}},
                       {"id": "R2", ...}]
  data.else_aktion  = {"<aktion>": "<ergebnis>"}
Regeln:
- Jede Bedingung und jede Aktion aus dem Kopf MUSS in jeder Regel vorkommen
  (nicht zutreffende Zellen als "*" = egal).
- Die Werte in bedingungen/aktionen stammen aus den jeweiligen 'werte'-Listen.
- Mindestens 2, typisch 3-6 konkrete Regeln mit fachlich sinnvollen
  Kombinationen — keine Platzhalter wie "<wert1>" im Ergebnis.
- else_aktion beschreibt den Fall, den keine Regel abdeckt (oder {} wenn
  alle Kombinationen abgedeckt sind)."""


def _prozess_ebene_wert(obj: dict) -> int | None:
    """data.prozess_ebene als int lesen — None, wenn es fehlt/ungültig ist."""
    wert = (obj.get("data") or {}).get("prozess_ebene")
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return wert if wert >= 1 else None


def _prozess_ebene_kontext(obj: dict) -> tuple[int, int]:
    """(prozess_ebene, max_prozess_ebene) eines Objekts bestimmen (§18.13).

    Die eigene Stufe steht auf dem Objekt (`data.prozess_ebene`); fehlt sie
    (Altbestand vor §18.13), wird sie deterministisch aus der Struktur
    abgeleitet: 1 + Anzahl der Prozess-Vorfahren in der Parent-Kette. Ein
    Prozess direkt unter konzept/design/idee ist damit ein Wurzel-Prozess
    (Ebene 1), seine Kinder erben 2, 3, ... — was der Regel "Kinder erben
    parent.ebene + 1" für vollständig gestampfte Bestände entspricht.

    `max_prozess_ebene` kommt vom Wurzel-Objekt der Kette
    (`data.max_prozess_ebene`, vom Architecture Repository gesetzt); fehlt
    es, gilt der Default aus models (4). Ein unvollständiger Bestand (fehlende
    Objekte im Pfad) bricht die Kette nicht: dann Default + eigene Stufe.
    """
    from .models import DEFAULT_MAX_PROZESS_EBENE
    try:
        kette = storage.pfad_nach_oben(obj["id"])
    except Exception:
        kette = [obj]
    eigene = _prozess_ebene_wert(obj)
    if eigene is None:
        eigene = 1 + sum(1 for vor in kette[1:] if vor.get("type") == "prozess")
    max_ebene = None
    if kette:
        max_raw = (kette[-1].get("data") or {}).get("max_prozess_ebene")
        if (isinstance(max_raw, bool) or not isinstance(max_raw, (int, float))):
            max_ebene = None
        else:
            max_ebene = max_raw if max_raw >= 1 else None
    if max_ebene is None or max_ebene < 1:
        max_ebene = DEFAULT_MAX_PROZESS_EBENE
    return eigene, max_ebene


def _prozess_limit_hinweis(ebene: int, max_ebene: int) -> str:
    """Zusatz-Block für den Verfeinerungs-Prompt (§18.13.3 Prompt-Injektion).

    Am Limit: das wörtliche Verbot weitere Prozesse zu generieren mit der
    Pflicht zum Hand-out in Implementierungs-Objekte. Unter dem Limit: nur
    die Positionsangabe (Stufe n von m), damit die KI den Kontext kennt.
    Kurz gefasst — Reasoning-Modelle verbrennen sonst Token-Budget in
    Wiederholungen des Blocks und liefern leeren Content.
    """
    if ebene >= max_ebene:
        return (f"MAXIMUM ERREICHT: Prozessebene {ebene}/{max_ebene}. "
                f"Der nächste Schritt MUSS ein Modul, Code, eine "
                f"Entscheidungstabelle oder ein Datenmodell sein. Generiere "
                f"KEINE weiteren Prozesse.")
    return f"Prozessebene {ebene}/{max_ebene}."


# ------------------------------------------------ Default Blueprint (§18.12)
# Der Default Blueprint ist ein KURZSCHLUSS VOR der Verfeinerung (Enterprise
# Continuum / TOGAF): Wird eine 'idee' verfeinert, prüft die KI zuerst, ob es
# für das Problem eine fertige Open-Source-Lösung (Foundation Architecture)
# gibt. Es gibt bewusst KEINE wachsende Blueprint-Bibliothek — die KI kennt die
# OSS-Welt dynamisch und urteilt zur Laufzeit.
#
#   volltreffer -> OSS-Lösung deckt das Problem ab: direkt die SBBs erzeugen
#                  (docker-compose.yml, .env.example) nach Docker Build
#                  Standard, Ebenen 2+3 überspringen. Keine Konzepte/Prozesse/
#                  Entscheidungstabellen.
#   teiltreffer -> OSS-Lösung als Basis: normale Verfeinerung, OSS-Hinweis im
#                  Prompt (Ebene 3 durchlaufen, Ebene 2 entfällt weitgehend).
#   novel       -> keine fertige Lösung: normale Verfeinerung (wie bisher).
BLUEPRINT_MATCH_WERTE = ("volltreffer", "teiltreffer", "novel")

# Docker Build Standard (Konzept §18.12.2): systemweite Konventionen, damit
# generierte Applikationen sofort lauffähig, sicher und wartbar sind.
# Default = lokale Dev (kein Reverse Proxy, Ports direkt erreichbar).
# Pro Projekt überschreibbar über `data.build_standard` auf der Wurzel — ein
# Architecture-Repository-Metadatum, KEIN `attribut`-Kind (§18.11.3).
STANDARD_BUILD_STANDARD: dict[str, str] = {
    "reverse_proxy": "none",
    "healthcheck": "enabled",
    "backup": "enabled",
    "log_rotation": "enabled",
    "network_mode": "bridge",
}

# OSS-Hinweis für den Teiltreffer-Fall (§18.12.1): die Lösung ist Basis, nicht
# das fertige Produkt — spezifische Module/Code für die Anpassung entstehen.
BLUEPRINT_HINWEIS = """BLUEPRINT-BASIS (Teiltreffer, §18.12): Für dieses Problem gibt es eine
etablierte Open-Source-Lösung: {loesung}. Nutze sie als BASIS und erzeuge
(ein 'design'-Kind) den Aufbau darauf; spezifische 'module'/'code'-Kinder
betreffen nur die Anpassungen und Integrationen. Erkläre in der Beschreibung
kurz, welche Teile aus der OSS-Lösung übernommen werden und was Eigenbau ist."""


def build_standard_fuer(wurzel_id: str) -> dict:
    """Docker Build Standard des Projekts (Konzept §18.12.2).

    Liest `data.build_standard` vom Wurzel-Objekt und ergänzt fehlende
    Schlüssel um `STANDARD_BUILD_STANDARD`. Fehlt der Eintrag (ganz oder
    teilweise), wird der ergänzte Standard gleich als Architecture-Repository-
    Metadatum in das Wurzel-Objekt geschrieben.
    """
    obj = storage.lade_objekt(wurzel_id)
    data = dict(obj.get("data") or {})
    roh = data.get("build_standard")
    roh = dict(roh) if isinstance(roh, dict) else {}
    standard = {**STANDARD_BUILD_STANDARD, **roh}
    if roh != standard:
        data["build_standard"] = standard
        storage.update_objekt(wurzel_id, {"data": data}, user="ki")
    return standard


def _normalisiere_blueprint_match(wert: object) -> str:
    """Feld `blueprint_match` des LLM auf die drei erlaubten Werte abbilden.

    Toleriert Synonyme/Übersetzungen aus dem Enterprise Continuum
    (Foundation/Common/Organization). Bei Unsicherheit gilt 'teiltreffer' —
    §18.12.3: das System tendiert bei Unsicherheit zum Teiltreffer (sicherer,
    weil dann die normale Verfeinerung zusätzlich läuft).
    """
    t = str(wert or "").strip().lower()
    if "voll" in t or "foundation" in t:
        return "volltreffer"
    if "teil" in t or "common" in t or "partial" in t:
        return "teiltreffer"
    if "novel" in t or "organization" in t or "spezifisch" in t:
        return "novel"
    return "teiltreffer"


def pruefe_blueprint_match(oid: str) -> dict:
    """Open-Source-Check vor der Verfeinerung einer Idee (Konzept §18.12.1).

    Fragt die KI, ob es für das Problem eine fertige Open-Source-Lösung gibt,
    und speichert das Ergebnis als `data.blueprint_match` + `data.loesung` +
    `data.blueprint_begruendung` am Objekt — der Nutzer kann die Entscheidung
    im Chat korrigieren.

    Rückgabe: {"blueprint_match": volltreffer|teiltreffer|novel,
               "loesung": "<name>", "begruendung": "..."}

    Ein LLM-Fehler bricht NICHT ab: das System fällt auf 'novel' zurück und
    verfeinert normal (der sichere Pfad).
    """
    obj = storage.lade_objekt(oid)
    modell = modell_fuer_verfeinerung(obj["type"])
    prompt = f"""Du bist ein Software-Architekt im TOGAF-Sinn. Entscheide für das
unten beschriebene Wurzel-Objekt vom Typ 'idee', ob es dafür eine fertige
Open-Source-Lösung (Foundation Architecture) gibt.

Titel: {obj['title']}
Beschreibung: {obj.get('beschreibung') or '—'}

Antworte NUR mit JSON:
{{"blueprint_match": "volltreffer|teiltreffer|novel",
  "loesung": "<Name der OSS-Lösung, z.B. Wiki.js>",
  "begruendung": "<1-2 Saetze>"}}

Bedeutung:
- volltreffer: Eine etablierte OSS-Lösung deckt das Problem VOLLSTAENDIG ab
  (z.B. Team-Wiki -> Wiki.js/BookStack/Outline). Ebenen 2+3 werden uebersprungen.
- teiltreffer: Eine OSS-Lösung ist Basis, es braucht aber eigene Anpassungen
  oder Integrationen (z.B. Wiki an ein proprietäres CRM angebunden).
- novel: Keine fertige Lösung — das Problem ist unternehmensspezifisch.
Bei Unsicherheit antworte mit 'teiltreffer'."""
    try:
        antwort = chat_json(
            [{"role": "system",
              "content": "Du antwortest ausschließlich mit validem JSON."},
             {"role": "user", "content": prompt}],
            model=modell)
    except LLMFehler as e:
        antwort = {"blueprint_match": "novel", "loesung": "",
                   "begruendung": f"Blueprint-Check fehlgeschlagen: {e}"}
    match = _normalisiere_blueprint_match(antwort.get("blueprint_match"))
    loesung = str(antwort.get("loesung") or "").strip()
    begruendung = str(antwort.get("begruendung") or "").strip()
    data = dict(obj.get("data") or {})
    data["blueprint_match"] = match
    if loesung:
        data["loesung"] = loesung
    if begruendung:
        data["blueprint_begruendung"] = begruendung
    storage.update_objekt(oid, {"data": data}, user="ki",
                          snapshot_action=snapshot_mod.AKTION_VERFEINERN)
    return {"blueprint_match": match, "loesung": loesung,
            "begruendung": begruendung}


def _blueprint_antwort_lesen(antwort: dict) -> tuple[str, str, list[dict]]:
    """Compose-Inhalt, .env.example-Inhalt und Variablenliste tolerant lesen.

    Modelle benennen die Felder wechselnd (deutsch/englisch, Dateiname als
    Schlüssel) — hier auf das kanonische Tripel abbilden statt zu raten.
    """
    def _nimm(*schluessel: str) -> str:
        for s in schluessel:
            wert = antwort.get(s)
            if isinstance(wert, str) and wert.strip():
                return wert
        return ""

    compose = _nimm("compose", "docker_compose", "compose_yml",
                    "docker-compose.yml", "docker_compose_yml")
    env = _nimm("env_example", "env", ".env.example", "env_beispiel",
                "env_example_datei")
    variablen: list[dict] = []
    roh = antwort.get("variablen") or antwort.get("variablen_liste") or []
    if isinstance(roh, list):
        for v in roh:
            if isinstance(v, dict) and v.get("name"):
                variablen.append({
                    "name": str(v["name"]),
                    "beschreibung": str(v.get("beschreibung") or ""),
                    "secret": bool(v.get("secret")),
                })
            elif isinstance(v, str) and v.strip():
                variablen.append({"name": v.strip(), "beschreibung": "",
                                  "secret": False})
    return compose, env, variablen


def _blueprint_fallback_compose(loesung: str, standard: dict) -> tuple[str, str]:
    """Minimal-Artefakte, wenn das LLM keine brauchbare Compose liefert.

    Lieber ein klar markiertes Gerüst nach Build Standard als ein leeres
    Code-Objekt: der Nutzer sieht sofort, was noch zu prüfen ist.
    """
    name = re.sub(r"[^a-z0-9]+", "-", (loesung or "").strip().lower()).strip("-")
    name = name or "oss-app"
    env_name = name.upper().replace("-", "_")
    proxy = str(standard.get("reverse_proxy", "none")).strip().lower()
    zeilen = [
        f"# Fallback-Artefakt — Blueprint: {loesung or name}",
        "# Das Modell lieferte keine gueltige Compose-Datei; dieses Geruest",
        "# nach dem Docker Build Standard (§18.12.2) bitte pruefen und ergaenzen.",
        "services:",
        f"  {name}-app:",
        f"    image: {name}:latest   # TODO: festen Image-Tag setzen",
        "    restart: unless-stopped",
    ]
    if proxy in ("none", "", "keiner"):
        zeilen += ['    ports:', '      - "3000:3000"']
    else:
        zeilen += [
            "    labels:",
            '      - "traefik.enable=true"',
            f'      - "traefik.http.routers.{name}.rule=Host(`${{{env_name}_DOMAIN}}`)"',
        ]
    zeilen += [
        "    networks:",
        f"      - {name}-net",
        "    healthcheck:",
        '      test: ["CMD-SHELL", "true"]',
        "      interval: 30s",
        "      timeout: 10s",
        "      retries: 3",
        "      start_period: 30s",
        "    logging:",
        "      driver: json-file",
        '      options: { max-size: "10m", max-file: "3" }',
        "networks:",
        f"  {name}-net:",
        "    driver: bridge",
    ]
    compose = "\n".join(zeilen) + "\n"
    env = ("# .env.example — Fallback\n"
           f"{env_name}_DOMAIN=localhost:3000\n"
           "# @secret\n"
           "DB_PASSWORD=change-me\n")
    return compose, env


def generiere_blueprint_artefakte(oid: str, match: dict) -> dict:
    """Volltreffer (S18.12.1): OSS-Loesung -> vollstaendiger, gueltiger Baum.

    Statt des frueheren Kurzschlusses (code direkt unter idee) wird jetzt
    die komplette, stammdaten-konforme Hierarchie aufgebaut:

        idee (bestehend)
          konzept: 'Wissensverwaltung (<loesung>)'
            entscheidungstabelle: 'Zugriffskontrolle (<loesung>)'
              test: 'Test Zugriffskontrolle (<loesung>)'
            datenmodell: 'Datenmodell (<loesung>)'
          design: 'Architektur (<loesung>)'
            modul: 'Docker-Setup (<loesung>)'
              code: 'docker-compose.yml'    (status='generiert')
              code: '.env.example'          (status='generiert')
          attribut: 'Umgebungsvariablen (<loesung>)'

    Damit sind alle 7 Pflicht-Typen (idee, konzept, entscheidungstabelle,
    datenmodell, modul, code, test) vorhanden und der Baum validiert ohne
    Sonderbehandlung (S18.12-Skip in validiere_objekt_baum).

    Die fachlichen Objekte (konzept, entscheidungstabelle, datenmodell,
    design, test) werden deterministisch aus dem OSS-Loesungs-Namen abgeleitet
    — OHNE extra LLM-Call. Nur docker-compose.yml / .env.example kommen
    weiterhin aus dem LLM (DevOps-Generierung).

    Rueckgabe: {objekt, erzeugt, modell, blueprint_match, loesung,
    begruendung, build_standard, traceability, modus, validierung,
    komponenten}
    """
    obj = storage.lade_objekt(oid)
    loesung = str(match.get("loesung") or "").strip() or "OSS-Loesung"
    standard = build_standard_fuer(oid)
    modell = modell_fuer_codegen()
    prompt = f"""Du bist ein DevOps-Engineer. Generiere fuer die Open-Source-
Loesung '{loesung}' eine sofort lauffaehige Docker-Compose-Konfiguration.

Anwendung: {obj['title']}
{obj.get('beschreibung') or ''}

Docker Build Standard (PFLICHT, Konzept S18.12.2):
1. Service-Namen nach <app>-<rolle> (z.B. wiki-app, wiki-db), eigenes
   Netzwerk <projekt>-net, Volumes <projekt>_<rolle>_data.
2. Feste Image-Tags (KEIN 'latest'). restart: unless-stopped. depends_on mit
   condition: service_healthy.
3. Healthcheck-Block je Service: App HTTP-Check (Interval 30s, Timeout 10s,
   Retries 3, start_period 30s); DB z.B. pg_isready.
4. .env.example: Variablen-Naming <SERVICE>_<PARAM>; sensible Werte mit
   '# @secret' markiert; nicht-sensitive Defaults direkt in der Compose-Datei.
5. Backup: benannte Volumes fuer alle zustandsbehafteten Daten.
6. Logging: json-file mit Rotation max-size 10m, max-file 3.

Projekt-Konfiguration (Architecture Repository):
- reverse_proxy = {standard.get('reverse_proxy')}
- healthcheck = {standard.get('healthcheck')}
- backup = {standard.get('backup')}
- log_rotation = {standard.get('log_rotation')}
- network_mode = {standard.get('network_mode')}
Bei reverse_proxy = 'none' (lokale Dev): Services ueber ports: direkt
erreichbar (kein Reverse Proxy). Bei 'traefik'/'caddy': KEINE ports:,
stattdessen Labels. Fasse zusammenhaengende Services (App + DB [+ Cache]) in
EINER Compose-Datei zusammen.

Antworte NUR mit JSON:
{{"compose": "<vollstaendige docker-compose.yml>",
  "env_example": "<vollstaendige .env.example>",
  "variablen": [{{"name": "DB_PASSWORD", "beschreibung": "<wozu>", "secret": true}}]}}"""
    modus = "llm"
    try:
        antwort = chat_json(
            [{"role": "system",
              "content": "Du antwortest ausschliesslich mit validem JSON."},
             {"role": "user", "content": prompt}],
            max_tokens=LLM_MAX_TOKENS_GEN, model=modell)
    except LLMFehler:
        antwort = {}
    compose, env, variablen = _blueprint_antwort_lesen(antwort)
    if not compose.strip() or not env.strip():
        fb_compose, fb_env = _blueprint_fallback_compose(loesung, standard)
        compose = compose.strip() or fb_compose
        env = env.strip() or fb_env
        modus = "fallback"
    if not variablen:
        variablen = [
            {"name": "DOMAIN", "beschreibung": "Oeffentliche Domain/Port der App.",
             "secret": False},
            {"name": "DB_PASSWORD", "beschreibung": "Passwort der Datenbank.",
             "secret": True},
        ]

    erzeugt: list[dict] = []

    # -------------------------------------------------------------
    # 1. Fachliche Ebene: konzept unter idee
    # -------------------------------------------------------------
    konzept = storage.neues_objekt(
        type_="konzept",
        title=f"Wissensverwaltung ({loesung})",
        parent=oid,
        beschreibung=(
            f"Fachliches Konzept auf Basis der OSS-Loesung '{loesung}': "
            f"Mehrbenutzer-Wissensverwaltung mit rollenbasierter "
            f"Zugriffskontrolle, versionierten Inhalten und Volltextsuche. "
            f"Der Blueprint-Volltreffer liefert die technische Umsetzung; "
            f"die fachlichen Entscheidungen sind hier dokumentiert."),
        data={"herkunft": "blueprint", "blueprint_loesung": loesung})
    erzeugt.append(konzept)

    # -------------------------------------------------------------
    # 2. Entscheidungstabelle unter konzept (mit Pflicht-Feldern)
    # -------------------------------------------------------------
    et = storage.neues_objekt(
        type_="entscheidungstabelle",
        title=f"Zugriffskontrolle ({loesung})",
        parent=konzept["id"],
        beschreibung=(
            f"Regeln fuer die Zugriffskontrolle in der '{loesung}'-Loesung: "
            f"Admin darf alles, Editor darf lesen/schreiben, Reader nur lesen. "
            f"Ueber admin_api_key wird der System-API-Zugang gesteuert."),
        data={
            "herkunft": "blueprint",
            "bedingungen": [
                {"name": "benutzer_rolle",
                 "werte": ["admin", "editor", "reader", "keine"]},
            ],
            "aktionen": [
                {"name": "lesen", "werte": ["erlaubt", "verweigert"]},
                {"name": "schreiben", "werte": ["erlaubt", "verweigert"]},
                {"name": "loeschen", "werte": ["erlaubt", "verweigert"]},
            ],
            "regeln": [
                {"id": "R1",
                 "bedingungen": {"benutzer_rolle": "admin"},
                 "aktionen": {"lesen": "erlaubt",
                              "schreiben": "erlaubt",
                              "loeschen": "erlaubt"}},
                {"id": "R2",
                 "bedingungen": {"benutzer_rolle": "editor"},
                 "aktionen": {"lesen": "erlaubt",
                              "schreiben": "erlaubt",
                              "loeschen": "verweigert"}},
                {"id": "R3",
                 "bedingungen": {"benutzer_rolle": "reader"},
                 "aktionen": {"lesen": "erlaubt",
                              "schreiben": "verweigert",
                              "loeschen": "verweigert"}},
                {"id": "R4",
                 "bedingungen": {"benutzer_rolle": "keine"},
                 "aktionen": {"lesen": "verweigert",
                              "schreiben": "verweigert",
                              "loeschen": "verweigert"}},
            ],
        })
    erzeugt.append(et)

    # -------------------------------------------------------------
    # 3. Test unter entscheidungstabelle (1 Regel = 1 Testfall)
    # -------------------------------------------------------------
    test = storage.neues_objekt(
        type_="test",
        title=f"Test Zugriffskontrolle ({loesung})",
        parent=et["id"],
        beschreibung=(
            f"Testfaelle fuer die Zugriffskontrolle in '{loesung}'. "
            f"Jede Regel der Entscheidungstabelle wird als Testfall "
            f"abgebildet: Admin/Editor/Reader/keine Rolle auf lesen, "
            f"schreiben und loeschen jeweils pruefen."),
        data={
            "herkunft": "blueprint",
            "regel_id": None,
            "testfaelle": [
                {"regel_id": "R1", "rolle": "admin",
                 "lesen": "erlaubt", "schreiben": "erlaubt",
                 "loeschen": "erlaubt"},
                {"regel_id": "R2", "rolle": "editor",
                 "lesen": "erlaubt", "schreiben": "erlaubt",
                 "loeschen": "verweigert"},
                {"regel_id": "R3", "rolle": "reader",
                 "lesen": "erlaubt", "schreiben": "verweigert",
                 "loeschen": "verweigert"},
                {"regel_id": "R4", "rolle": "keine",
                 "lesen": "verweigert", "schreiben": "verweigert",
                 "loeschen": "verweigert"},
            ],
        })
    erzeugt.append(test)

    # -------------------------------------------------------------
    # 4. Datenmodell unter konzept
    # -------------------------------------------------------------
    datenmodell = storage.neues_objekt(
        type_="datenmodell",
        title=f"Datenmodell ({loesung})",
        parent=konzept["id"],
        beschreibung=(
            f"Grundlegendes Datenmodell der OSS-Loesung '{loesung}': "
            f"Entitaeten users, pages, versions, tags. Beziehungen: "
            f"user -> pages (1:n), pages -> versions (1:n), "
            f"pages <-> tags (m:n)."),
        data={
            "herkunft": "blueprint",
            "entitaeten": [
                {"name": "users",
                 "attribute": ["id", "username", "email", "password_hash",
                               "rolle"]},
                {"name": "pages",
                 "attribute": ["id", "title", "content", "author_id",
                               "created_at", "updated_at"]},
                {"name": "versions",
                 "attribute": ["id", "page_id", "content", "version_nr",
                               "created_at"]},
                {"name": "tags",
                 "attribute": ["id", "name"]},
            ],
            "beziehungen": [
                {"von": "users", "nach": "pages", "typ": "1:n"},
                {"von": "pages", "nach": "versions", "typ": "1:n"},
                {"von": "pages", "nach": "tags", "typ": "m:n"},
            ],
        })
    erzeugt.append(datenmodell)

    # -------------------------------------------------------------
    # 5. Design unter idee
    # -------------------------------------------------------------
    design = storage.neues_objekt(
        type_="design",
        title=f"Architektur ({loesung})",
        parent=oid,
        beschreibung=(
            f"High-Level Design: Deployment-Architektur fuer die OSS-Loesung "
            f"'{loesung}' nach Docker Build Standard (S18.12.2). "
            f"Besteht aus App-Container, Datenbank-Container und persistenten "
            f"Volumes. Enthaelt das Docker-Setup als modul-Kind."),
        data={"blueprint_loesung": loesung, "herkunft": "blueprint"})
    erzeugt.append(design)

    # -------------------------------------------------------------
    # 6. Modul unter design
    # -------------------------------------------------------------
    modul = storage.neues_objekt(
        type_="modul",
        title=f"Docker-Setup ({loesung})",
        parent=design["id"],
        beschreibung=(
            f"Deployment-Modul fuer '{loesung}': docker-compose.yml plus "
            f".env.example nach Docker Build Standard (S18.12.2). "
            f"Services: App + DB, Healthchecks, Logging-Rotation, "
            f"benannte Volumes."),
        data={"herkunft": "blueprint"})
    erzeugt.append(modul)

    # -------------------------------------------------------------
    # 7. Code unter modul (docker-compose.yml + .env.example)
    # -------------------------------------------------------------
    def _code_kind(titel: str, inhalt: str, sprache: str, datei: str) -> dict:
        """code-Objekt UNTER dem modul anlegen, Status 'generiert' setzen.

        storage.neues_objekt startet immer mit status='entwurf'; fuer code
        gilt aber status_reihenfolge=['generiert','verifiziert'] — wir setzen
        den Status sofort nach dem Anlegen, damit der Baum ohne zusaetzliche
        Nutzeraktion validiert.
        """
        kind = storage.neues_objekt(
            type_="code", title=titel, parent=modul["id"],
            beschreibung=(f"Generiert aus dem Default Blueprint '{loesung}' "
                          f"nach Docker Build Standard (S18.12.2)."),
            data={"code": inhalt, "sprache": sprache})
        pfad = storage.generierte_datei_schreiben(kind["id"], datei, inhalt)
        _setze_code_pfad(kind["id"], pfad, sprache,
                         snapshot_action=snapshot_mod.AKTION_CODEGEN)
        storage.update_objekt(kind["id"], {"status": "generiert"}, user="ki",
                              propagieren=False)
        frisch = storage.lade_objekt(kind["id"])
        erzeugt.append(frisch)
        return frisch

    compose_obj = _code_kind("docker-compose.yml", compose, "yaml",
                             "docker-compose.yml")
    env_obj = _code_kind(".env.example", env, "text", ".env.example")

    # Validation-Loop (S18.14.1): die frisch generierte docker-compose.yml wird
    # BEVOR sie dem Nutzer als "Fertig" gezeigt wird syntaktisch geprueft.
    # Fehler verwerfen das Artefakt nicht — sie setzen data.stale +
    # validation_error.
    validierung = validiere_code_objekt(compose_obj["id"])
    compose_obj = storage.lade_objekt(compose_obj["id"])
    env_obj = storage.lade_objekt(env_obj["id"])

    # -------------------------------------------------------------
    # 8. Attribut unter idee
    # -------------------------------------------------------------
    attribut = storage.neues_objekt(
        type_="attribut", title=f"Umgebungsvariablen ({loesung})", parent=oid,
        beschreibung=("Vom Nutzer auszufuellen: Werte fuer Domain, Passwoerter "
                      "usw. Vor der Inbetriebnahme in die .env eintragen "
                      "(S18.12.3)."),
        data={"ausfuellen": True, "variablen": variablen,
              "herkunft": "blueprint"})
    erzeugt.append(attribut)

    # -------------------------------------------------------------
    # Traceability (S18.9.3): die Variablen-Erfassung, die Compose-Datei und
    # die .env.example gehoeren zusammen — als Querverweise festgehalten.
    # -------------------------------------------------------------
    traceability: list[dict] = []
    for quelle, ziel, beschreibung in (
            (attribut["id"], compose_obj["id"],
             "Diese Variablen werden in der docker-compose.yml referenziert"),
            (attribut["id"], env_obj["id"],
             ".env.example liefert die Werte fuer diese Variablen")):
        storage.link_hinzufuegen(quelle, ziel, "verweis", beschreibung)
        traceability.append({"quelle": quelle, "ziel": ziel, "typ": "verweis",
                             "beschreibung": beschreibung})

    # Ergebnis am Wurzel-Objekt festhalten (Architecture Repository).
    data = dict(storage.lade_objekt(oid).get("data") or {})
    data["blueprint_match"] = "volltreffer"
    data["loesung"] = loesung
    data["build_standard"] = standard
    storage.update_objekt(oid, {"data": data, "status": "verfeinert"},
                          user="ki",
                          snapshot_action=snapshot_mod.AKTION_CODEGEN)
    storage.mit_historie(oid, {
        "ts": int(time.time()), "user": "ki",
        "action": "blueprint_volltreffer", "field": "children",
        "old": None, "new": [k["id"] for k in erzeugt],
        "reason": f"Default Blueprint: {loesung} "
                  f"(vollstaendiger Baum, S18.12-konform)"})

    return {
        "objekt": oid,
        "erzeugt": erzeugt,
        "modell": modell,
        "blueprint_match": "volltreffer",
        "loesung": loesung,
        "begruendung": str(match.get("begruendung") or ""),
        "build_standard": standard,
        "traceability": traceability,
        "modus": modus,
        "validierung": validierung,
        "komponenten": {
            "konzept": konzept["id"],
            "entscheidungstabelle": et["id"],
            "test": test["id"],
            "datenmodell": datenmodell["id"],
            "design": design["id"],
            "modul": modul["id"],
            "docker-compose.yml": compose_obj["id"],
            ".env.example": env_obj["id"],
            "attribut": attribut["id"],
        },
    }

def verfeinere_objekt(oid: str, wunsch: str = "") -> dict:
    """'Verfeinern ↓' (Konzept §10.1): Objekt in Kinder zerlegen.

    LLM schlägt Child-Objekte vor (Typ, Titel, Beschreibung, ggf. data).
    Die Kinder werden real im Baum angelegt (Mapping nach §10.5: Typ-Ziele
    aus VERFEINERUNG_ZIELE).

    Prozess-Tiefen-Begrenzung (§18.13): Bei 'prozess' werden die erlaubten
    Ziele dynamisch aus `data.prozess_ebene` + `data.max_prozess_ebene` der
    Wurzel berechnet — am Limit (Default 4) entfällt 'prozess'. Neue Prozess-
    Kinder erben die Stufe `parent.ebene + 1`.

    Varianten (§10.1a): Gibt es mehrere sinnvolle Umsetzungswege, erzeugt die
    KI für jeden ein Kind mit `data.recommended` (true/false) + `data.begruendung`
    — genau wie beim schrittweisen Verfeinern. `verfeinern_vollstaendig` steigt
    danach nur in die empfohlene Variante ab; die Alternativen bleiben als
    Geschwister (Kartenstapel) stehen.

    Endtypen ('code', 'test', 'attribut') liefern `erzeugt: []` mit
    `endtyp: True` und OHNE KI-Call — siehe `_hat_fremdes_ziel`.
    """
    from .models import VERFEINERUNG_ZIELE, verfeinerung_ziele_fuer_prozess
    obj = storage.lade_objekt(oid)
    # Default Blueprint (§18.12): Kurzschluss VOR der Verfeinerung. Nur für die
    # Wurzel-Idee — bei einem Volltreffer (OSS-Lösung deckt das Problem ab)
    # werden direkt die SBBs erzeugt und Ebenen 2+3 übersprungen. Der Aufrufer
    # erkennt das am Feld `blueprint_match` in der Antwort.
    blueprint_hinweis = ""
    if obj["type"] == "idee":
        match = pruefe_blueprint_match(oid)
        if match["blueprint_match"] == "volltreffer":
            return generiere_blueprint_artefakte(oid, match)
        if match["blueprint_match"] == "teiltreffer" and match["loesung"]:
            blueprint_hinweis = BLUEPRINT_HINWEIS.format(loesung=match["loesung"])
    # Endtypen ('code'/'test' haben keinen Eintrag, 'attribut' zielt nur auf
    # sich selbst): ein Fallback `["attribut"]` würde hier 5 sinnlose
    # Attribut-Kinder erzeugen — live gemessen zog das den Baum auf 662
    # Attribute. Stattdessen kommt eine leere Antwort zurück; der Aufrufer
    # (auch `verfeinern_vollstaendig`) wertet das als organischen Stopp.
    if not _hat_fremdes_ziel(obj["type"]):
        return {"objekt": oid, "erzeugt": [],
                "modell": modell_fuer_verfeinerung(obj["type"]),
                "endtyp": True}
    ebene, max_ebene = _prozess_ebene_kontext(obj)
    if obj["type"] == "prozess" and _prozess_ebene_wert(obj) is None:
        # §18.13.1: "Jedes Prozess-Objekt erhält dieses Metadatum" — ein
        # ungestempelter Prozess (Wurzel-Prozess oder Altbestand vor §18.13)
        # wird beim ersten Verfeinerungsgriff auf die strukturell abgeleitete
        # Stufe gestempelt; danach gilt die Kette parent.ebene + 1.
        stamped = dict(obj.get("data") or {})
        stamped["prozess_ebene"] = ebene
        storage.update_objekt(oid, {"data": stamped}, user="ki",
                              snapshot_action=snapshot_mod.AKTION_VERFEINERN)
    if obj["type"] == "prozess":
        ziele = verfeinerung_ziele_fuer_prozess(ebene, max_ebene)
    else:
        ziele = VERFEINERUNG_ZIELE.get(obj["type"]) or ["attribut"]
    modell = modell_fuer_verfeinerung(obj["type"])
    # Entscheidungstabellen dürfen nicht als leere Hülle entstehen: der
    # Tabellen-Block wird nur eingehängt, wenn dieser Typ überhaupt als Kind
    # erlaubt ist (prozess/modul) — sonst bläht er den Prompt unnötig auf.
    tabelle_block = TABELLEN_BLOCK if "entscheidungstabelle" in ziele else ""
    chat_hist = storage.chat_lesen(oid)[-6:]
    hist_text = "\n".join(f"{m['role']}: {m['text'][:300]}" for m in chat_hist)
    # Deterministische ET-Validierung (Argon Tipp 2): Warnings aus data
    # werden in den Prompt injiziert, damit die KI gezielt fehlende Regeln
    # vorschlägt statt nur generisch zu antworten.
    et_warn_block = ""
    if obj["type"] == "entscheidungstabelle":
        _vw = (obj.get("data") or {}).get("validation_warnings") or []
        if _vw:
            et_warn_block = (
                "\nDeterministische Prüfung (vor diesem LLM-Call):\n"
                + "\n".join(f"- {w}" for w in _vw[:20])
                + "\nBitte nimm diese Warnungen als konkreten Arbeitsauftrag "
                  "und schlage Korrekturen in den Kind-Objekten vor.\n")
    # Prozess-Tiefen-Begrenzung (§18.13.3, Prompt-Injektion): Am Limit teilt
    # der Backend-Prompt der KI mit, dass der nächste Schritt MUSS ein Modul,
    # Code, eine Entscheidungstabelle oder ein Datenmodell sein. Der Block
    # ist kurz gefasst (Token-Budget), damit Reasoning-Modelle ihr Limit
    # nicht in Wiederholungen verbrennen.
    prozess_hinweis = ""
    if obj["type"] == "prozess":
        prozess_hinweis = _prozess_limit_hinweis(ebene, max_ebene)
    prompt = f"""Du bist ein Software-Architektur-Assistent im Tool 'KI-Entwicklung'.
Das Objekt soll verfeinert (top-down zerlegt) werden.

{objekt_kontext(oid)}

Chat-Verlauf dieses Objekts (letzten Nachrichten):
{hist_text or '(kein Chat-Verlauf)'}

{('Zusätzlicher Wunsch des Nutzers: ' + wunsch) if wunsch else ''}

Erlaubte Kind-Typen für ein Objekt vom Typ '{obj['type']}': {', '.join(ziele)}
{_typ_hinweis(obj['type'])}
{prozess_hinweis}
{blueprint_hinweis}
{et_warn_block}
Aufgabe: Zerlege das Objekt in 2-5 konkrete, spezifische Kind-Objekte.
WICHTIG: Erzeuge KEINE generischen Platzhalter wie "Attribut 1" oder
"Eigenschaft" — sondern konkret benennbare Komponenten (z.B. "Docker-Setup",
"PostgreSQL-Konfiguration", "REST-API-Endpoint", "Login-Formular").
Jedes Kind muss selbstständig verfeinerbar sein. Beschreibe jedes Kind so,
dass daraus später Code generiert werden kann.

{tabelle_block}

{VARIANTEN_BLOCK}

Antworte NUR mit JSON:
{{"kinder": [{{"type": "<typ>", "title": "<kurzer Titel>",
"beschreibung": "<2-5 Sätze>",
"data": {{}} }}]}}

Das Feld "data" enthält bei Varianten: {{"recommended": true|false,
"begruendung": "..."}}. Ohne Varianten bleibt "data" leer bzw. enthält nur
fachliche Daten ohne recommended-Feld.
"""
    antwort = chat_json(
        [{"role": "system",
          "content": "Du antwortest ausschließlich mit validem JSON."},
         {"role": "user", "content": prompt}],
        max_tokens=LLM_MAX_TOKENS_GEN, model=modell)
    kinder = []
    for k in (antwort.get("kinder") or [])[:8]:
        typ = k.get("type", "attribut")
        if typ not in ziele:
            typ = ziele[0]
        data = k.get("data") if isinstance(k.get("data"), dict) else {}
        if typ == "entscheidungstabelle":
            # Fix (§3.5): ET-Kinder kamen bisher mit data={} zurück. Das Modell
            # liefert die Regeln in wechselnden Formen — hier auf das Schema von
            # Editor und Code-Generator normalisieren. Metadaten des
            # Verfeinerungslaufs (recommended/begruendung, §10.1a) bleiben
            # erhalten: die Varianten-Logik liest sie beim Abstieg aus.
            struktur = _et_data_normalisieren(data)
            data = {**{k2: v for k2, v in data.items()
                       if k2 in ("recommended", "begruendung")}, **struktur}
            # Argon Tipp 2: deterministische Validierung VOR dem Speichern —
            # die Warnings landen in `data.validation_warnings` und stehen dem
            # nächsten LLM-Call (sowie dem Editor) als Arbeitsauftrag zur
            # Verfügung.
            try:
                et_val = et_validator.validate_et(
                    data.get("bedingungen") or [],
                    data.get("regeln") or [])
                data["validation_warnings"] = et_val["warnings"]
            except Exception as _e:  # Validator darf Verfeinerung nie killen
                logger.warning("et_validator fehlgeschlagen für %s: %s",
                               oid, _e)
        if typ == "prozess" and "prozess_ebene" not in data:
            # §18.13.1: Prozess-Kinder erben die nächste Stufe der
            # prozess→prozess-Verfeinerung (Kinder der Wurzel-Prozesse: 1).
            data["prozess_ebene"] = ebene + 1
        kind = storage.neues_objekt(
            type_=typ, title=str(k.get("title", "Unbenannt"))[:120],
            parent=oid, beschreibung=str(k.get("beschreibung", "")),
            data=data)
        kinder.append(kind)
        if typ == "code":
            # B10-Fix: 'generiert' ohne sichtbaren Code war der Normalfall —
            # es gab 'Code generiert' ohne Artefakt (kein data.pfad). Jetzt:
            # - Liefert die KI Inhalt (data.code): Datei sofort schreiben und
            #   data.pfad setzen (Code-Viewer zeigt das Artefakt).
            # - Ohne Inhalt: data.code_fehlt = true → UI zeigt 'fehlerhaft'
            #   mit 'Code generieren'-Hinweis, kein falsches Versprechen.
            code_inhalt = str(data.get("code") or "")
            if code_inhalt.strip():
                sprache_c = str(data.get("sprache") or "python")
                ext = {"python": ".py", "yaml": ".yml", "javascript": ".js",
                       "typescript": ".ts", "json": ".json",
                       "docker-compose": ".yml"}.get(sprache_c, ".txt")
                basis = re.sub(r"[^A-Za-z0-9._-]+", "_",
                               str(k.get("title") or "code")).strip("_")[:60]
                # Endung nur anhaengen, wenn der Titel sie nicht schon hat
                if basis and re.search(r"\.(py|yml|yaml|js|ts|json|txt|md)$",
                                       basis, re.I):
                    dateiname = basis
                else:
                    dateiname = (basis or "code") + ext
                pfad = storage.generierte_datei_schreiben(
                    kind["id"], dateiname, code_inhalt)
                _setze_code_pfad(kind["id"], pfad, sprache_c)
                data.pop("code_fehlt", None)
            else:
                data["code_fehlt"] = True
            storage.update_objekt(kind["id"], {"status": "generiert"},
                                  user="ki", propagieren=False)
    if kinder:
        storage.update_objekt(oid, {"status": "verfeinert"}, user="ki",
                              snapshot_action=snapshot_mod.AKTION_VERFEINERN)
        storage.mit_historie(oid, {
            "ts": 0, "user": "ki", "action": "verfeinern",
            "field": "children", "old": None,
            "new": [k["id"] for k in kinder],
            "reason": "KI-Verfeinerung (top-down)"})
    return {"objekt": oid, "erzeugt": kinder, "modell": modell}


# ------------------------------------------- Vollständige Verfeinerung (§10.1a)
# Gegenstück zu `abstrahieren_vollstaendig` (§18.9.5b): statt von unten nach
# oben wird hier in EINEM Aufruf die ganze Hierarchie von oben nach unten
# gebaut:
#
#     idee → konzept + design → datenmodell/prozess/modul → code
#
# Zwei Regeln aus dem aktualisierten Konzept (§10.1a):
#  1. VARIANTEN: jeder Schritt nutzt das normale `verfeinere_objekt` — die KI
#     erzeugt also Varianten mit `data.recommended` (true/false) +
#     `data.begruendung`. Abgestiegen wird nur in die EMPFOHLENE Variante; die
#     Alternativen bleiben als Geschwister stehen (Kartenstapel im Canvas).
#  2. ORGANISCHER STOPP: keine feste Blatt-Typ-Liste und keine fachliche
#     Tiefengrenze. Die Rekursion endet, sobald `verfeinere_objekt` keine
#     Kinder mehr liefert. Je nach Projekt endet der Baum daher bei 'code',
#     'modul', 'prozess' oder 'entscheidungstabelle'.
#
#     SICHERUNG GEGEN SELBST-REPRODUKTION (live gemessen, nicht theoretisch):
#     Für 'attribut' nennt `models.VERFEINERUNG_ZIELE` als EINZIGES Ziel wieder
#     'attribut', und für 'code'/'test' fehlt der Eintrag ganz — dort greift in
#     `verfeinere_objekt` still der Fallback `["attribut"]`. Ohne Gegenmaßnahme
#     bläht sich der Baum damit selbst auf: jeder code-/test-Blattknoten bekam 5
#     Attribut-Kinder, jedes Attribut wieder 5. Live gemessen an einem
#     Wegwerf-Projekt: 662 Attribut-Objekte im Bestand (davon 213 mit
#     Attribut-Elternteil), Baumtiefe bis 20, ein Lauf lief >15 min und wuchs
#     ungebremst weiter (815 → 849 Objekte in 60 s), bis der Client das Timeout
#     riss. Die frühere Blatt-Typ-Liste hat genau das verhindert.
#
#     ENDTYP-REGEL statt Blatt-Liste: verfeinert wird nur, wenn es ein FREMDES
#     Ziel gibt. Hat ein Typ keinen Eintrag in `VERFEINERUNG_ZIELE` (code, test)
#     oder ist sein einziges Ziel er selbst (attribut), dann gibt es nichts
#     Neues zu zerlegen — der Zweig endet organisch, ohne KI-Call.


def _hat_fremdes_ziel(typ: str, ziel_liste=None) -> bool:
    """Gibt es für diesen Typ ein Ziel, das nicht er selbst ist?

    Abgeleitet aus `models.VERFEINERUNG_ZIELE` statt hartkodiert: 'attribut'
    (einziges Ziel 'attribut') und 'code'/'test' (kein Eintrag, Fallback
    'attribut') sind Endtypen. Das ist die typ-unabhängige Fassung der früheren
    Blatt-Typ-Liste — sie muss nicht gepflegt werden, wenn ein neuer Typ
    dazukommt: fehlt sein Eintrag, endet er automatisch.

    §18.13: Es kann auch eine dynamische Ziel-Liste übergeben werden (bei
    'prozess' die Ebene-abhängige, z.B. ohne 'prozess' am Limit) — ein Prozess
    am Limit hat dann kein fremdes Ziel mehr und endet organisch, statt über
    den Fallback 'attribut'-Kinder zu erzeugen.
    """
    from .models import VERFEINERUNG_ZIELE, verfeinerung_ziele_fuer_prozess
    if typ == "prozess" and ziel_liste is None:
        from .models import DEFAULT_MAX_PROZESS_EBENE
        ziel_liste = verfeinerung_ziele_fuer_prozess(1, DEFAULT_MAX_PROZESS_EBENE)
    ziele = ziel_liste if ziel_liste is not None else VERFEINERUNG_ZIELE.get(typ)
    if not ziele:
        return False
    return any(z != typ for z in ziele)


# Die drei Prüf-Ebenen der Ergebnis-Garantie. Seit der organische Stopp gilt
# (§10.1a) sind sie NUR NOCH DIAGNOSE: der Lauf endet dort, wo die KI nichts
# mehr zu zerlegen hat. 'garantie' darf also auch dann False sein, wenn alles
# korrekt lief (z.B. rein fachliche Planung, die vor 'code' endet) — die
# fehlenden Ebenen werden nur informativ gemeldet.
VERFEINERUNGS_EBENEN: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("konzept", ("konzept", "design")),
    ("mitte", ("datenmodell", "prozess", "modul", "entscheidungstabelle")),
    ("code", ("code", "test")),
)


def _verfeinerungs_uebersicht(wurzel_id: str) -> tuple[dict[str, list[str]], int]:
    """Alle Objekte des Teilbaums nach Typ gruppieren + Baumtiefe bestimmen.

    Anders als `_hierarchie_uebersicht` (die nur die Ebenen der Abstraktion
    kennt) werden hier ALLE Typen erfasst — die Verfeinerung erzeugt auch
    'modul', 'entscheidungstabelle' und 'test'. Zyklus-Schutz wie dort, damit
    ein korrupter Baum die Prüfung nicht aufhängt.
    """
    from .models import TYPEN
    out: dict[str, list[str]] = {t: [] for t in TYPEN}
    try:
        storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        return out, 0
    gesehen: set[str] = {wurzel_id}
    max_tiefe = 0

    def walk(oid: str, tiefe: int) -> None:
        nonlocal max_tiefe
        max_tiefe = max(max_tiefe, tiefe)
        wert = storage.lade_objekt(oid)
        for kid in (wert.get("children") or []):
            try:
                k = storage.lade_objekt(kid)
            except storage.ObjektNichtGefunden:
                continue
            if k["id"] in gesehen:
                continue
            gesehen.add(k["id"])
            if k["type"] in out:
                out[k["type"]].append(k["id"])
            walk(k["id"], tiefe + 1)

    walk(wurzel_id, 0)
    return out, max_tiefe


def _hat_varianten(kinder: list[dict]) -> bool:
    """True, wenn mindestens ein Kind ein `recommended`-Flag trägt (§10.1a)."""
    return any("recommended" in (k.get("data") or {}) for k in kinder)


def _empfohlen(kind: dict, hat_varianten: bool) -> bool:
    """Darf in dieses Kind abgestiegen werden? (§10.1a)

    Sind am Parent Varianten markiert, wird nur die empfohlene Variante
    weiter verfeinert — die Alternativen bleiben als Geschwister stehen
    (Kartenstapel im Canvas). Kinder ohne Marker sind keine Varianten und
    werden in jedem Fall weiterverfolgt.
    """
    if not hat_varianten:
        return True
    return (kind.get("data") or {}).get("recommended") is not False


def _sidecar_oss_import(oid: str, loesung: str) -> None:
    """OSS-Import via Sidecar (konzept_verfeinerungs_strategie.md §4).

    Schickt einen A2A-Task an den Hermes-Sidecar: recherchiere die OSS-Lösung
    auf GitHub, klone das Repo, analysiere die Struktur und lege einen
    Objekt-Baum ueber die Portal-API an.

    Wirft A2AFehler bei Sidecar-Problemen. Der Aufrufer fängt das
    und faellt auf normale Verfeinerung zurueck.
    """
    api_url = os.environ.get("KI_ENTWICKLUNG_API_URL",
                             "http://host.docker.internal:8080")
    test_url = os.environ.get("KI_ENTWICKLUNG_TEST_API_URL",
                              "http://host.docker.internal:8081")
    # Der Sidecar muss die Portal-API erreichen — versuche beide
    auftrag = (
        f"Du bist ein Reverse-Engineering-Agent. "
        f"Recherchiere '{loesung}' auf GitHub.\n"
        f"1. Nutze web_search um das passende GitHub-Repo zu finden.\n"
        f"2. Klone das Repo mit git clone.\n"
        f"3. Analysiere die Struktur: README, Hauptverzeichnis, Module.\n"
        f"4. Baue einen Objekt-Baum: idee -> konzept -> module -> code.\n"
        f"5. Lege die Objekte ueber die Portal-API an:\n"
        f"   POST {api_url}/api/objekte mit parent_id, type, title, beschreibung.\n"
        f"   Die Wurzel-Idee hat die ID: {oid}\n"
        f"   Kinder haben parent={oid}, type='konzept', etc.\n"
        f"6. Antworte mit einer Zusammenfassung des erzeugten Baums.\n"
        f"WICHTIG: Nutze die Portal-API unter {api_url}/api/objekte. "
        f"Auth: Bearer-Token aus der ENV (HERMES_API_KEY)."
    )
    ergebnis = a2a_client.sende(auftrag, zeitlimit=600.0)
    # Der Sidecar legt die Objekte selbst an — wir bekommen nur eine Zusammenfassung
    return ergebnis


def _finde_passendes_template(obj: dict) -> dict | None:
    """Sucht ein passendes Template fuer eine Idee (Konzept §17).

    Nur bei Sicherheit 'hoch' (die Idee ist offensichtlich genau dieser
    Template-Typ) wird ein Treffer gemeldet — sonst faellt das System
    auf den Blueprint-Check (Stufe 2) zurueck.
    """
    from . import templates as templates_mod
    try:
        ts = templates_mod.liste()
    except Exception:
        ts = []
    if not ts:
        return None

    # 1. Expliziter Wunsch
    data = obj.get("data") or {}
    wunsch = (data.get("template_wunsch") or "").strip().lower()
    if wunsch:
        for t in ts:
            if t.get("id", "").lower() == wunsch or t.get("name", "").lower() == wunsch:
                return t

    # 2. Implizit: KI-Vergleich
    titel = obj.get("title", "")
    beschreibung = obj.get("beschreibung", "")
    template_liste = "\n".join(
        f"- {t.get('id', '?')}: {t.get('name', t.get('titel', '?'))} — "
        f"{t.get('beschreibung', '')[:80]}"
        for t in ts
    )
    prompt = f"""Du bist ein Software-Architekt. Pruefe, ob eines der folgenden Templates
zur Idee passt.

Idee: {titel}
Beschreibung: {beschreibung or '—'}

Verfuegbare Templates:
{template_liste}

Antworte NUR mit JSON:
{{"template_id": "<id des Templates bei KLARER Uebereinstimmung, sonst leer>",
  "sicherheit": "hoch|mittel|niedrig",
  "begruendung": "<1 Satz>"}}

Nur bei Sicherheit 'hoch' (die Idee ist offensichtlich genau dieser Template-Typ)
gib eine template_id an. Bei 'mittel' oder 'niedrig' lass template_id leer."""
    try:
        antwort = chat_json(
            [{"role": "system", "content": "Du antwortest ausschließlich mit validem JSON."},
             {"role": "user", "content": prompt}],
            model=config.LLM_MODEL_CHAT)
    except LLMFehler:
        return None
    tid = (antwort.get("template_id") or "").strip()
    sicherheit = (antwort.get("sicherheit") or "").strip().lower()
    if not tid or sicherheit not in ("hoch", "high", "1"):
        return None
    for t in ts:
        if t.get("id", "").lower() == tid.lower():
            return t
    return None


def verfeinern_vollstaendig(oid: str) -> dict:
    """'Vollständig verfeinern' (Konzept §10.1a): ganze Hierarchie von oben bauen.

    Ein Aufruf geht von der Wurzel nach unten und verfeinert jeden Knoten so
    lange, bis die KI nichts mehr zu zerlegen hat:

        idee → konzept + design → datenmodell/prozess/modul → code

    Verhaltens-Kontrakt (§10.1a, aktualisiert):

    - **Varianten**: Jeder Schritt ist das normale `verfeinere_objekt()` — die
      KI erzeugt also Varianten mit `data.recommended` (true/false) +
      `data.begruendung`, genau wie beim schrittweisen Verfeinern. Abgestiegen
      wird nur in die EMPFOHLENE Variante; die Alternativen bleiben als
      Geschwister stehen (in der Antwort als `varianten`).
    - **Organischer Stopp**: Es gibt keine feste Blatt-Typ-Liste und keine
      fachliche Tiefengrenze. Die Rekursion endet, sobald ein Schritt 0 Kinder
      liefert. Je nach Projekt endet der Baum deshalb bei 'code', 'modul',
      'prozess' oder 'entscheidungstabelle'.
    - **Notfall-Stopp**: `MAX_VERFEINERUNGS_TIEFE_NOTSTOP` (20) Ebenen als
      Sicherheitsnetz gegen eine KI, die unbegrenzt Kinder generiert. Wird im
      Normalbetrieb nie erreicht.
    - **Wiederholbar**: Knoten, die bereits Kinder haben, werden nicht erneut
      zerlegt (sonst entstünde bei jedem Klick eine zweite Hierarchie);
      abgestiegen wird in die vorhandenen Kinder (ohne Varianten-Sperre).
    - Ein fehlgeschlagener Schritt bricht den Lauf NICHT ab (Teil-Ergebnis +
      `warnungen`); nur ein unbekanntes Ausgangsobjekt wirft
      `ObjektNichtGefunden` (→ HTTP 404).

    Rückgabe: {objekt, wurzel_id, hierarchie, modus, schritte, erzeugte_typen,
    anzahl_erzeugt, anzahl_objekte, ebenen, garantie, fehlende_ebenen, blaetter,
    kanten, max_tiefe, varianten, organisch_beendet, notfall_stopp,
    uebersprungen, warnungen}
    """
    obj = storage.lade_objekt(oid)      # wirft ObjektNichtGefunden (→ 404)
    _hat_kinder = any(o.get("parent") == oid for o in storage.alle_objekte())
    warnungen_vorab: list[str] = []

    # -- Strategie-Varianten bei Wurzel-Idee ohne Kinder (Kartenstapel) --
    # konzept_verfeinerungs_strategie.md §3.3
    # Erzeugt Template/OSS/Novel-Varianten als Geschwister.
    # Die empfohlene Variante wird automatisch weiter verfeinert
    # (wie bei jedem Verfeinerungsschritt — kein Stopp, keine User-Auswahl).
    if obj.get("type") == "idee" and not _hat_kinder:
        template = None
        try:
            template = _finde_passendes_template(obj)
        except Exception as e:
            warnungen_vorab.append(f"Template-Check fehlgeschlagen: {e}")
        try:
            blueprint = pruefe_blueprint_match(oid)
        except Exception as e:
            blueprint = {"blueprint_match": "novel", "loesung": "",
                         "begruendung": f"Blueprint-Check fehlgeschlagen: {e}"}
            warnungen_vorab.append(str(blueprint["begruendung"]))
        bm = blueprint.get("blueprint_match", "novel")

        if template:
            # Template gefunden → direkt anwenden, keine Varianten-Karten
            from . import templates as templates_mod
            templates_mod.anwenden(template.get("id", ""), oid)
            warnungen_vorab.append(
                f"Template '{template.get('name','?')}' angewendet.")
        elif bm in ("volltreffer", "teiltreffer"):
            # OSS gefunden → Sidecar-Task für GitHub-Clone
            loesung = blueprint.get("loesung", "")
            if a2a_client.aktiv():
                try:
                    _sidecar_oss_import(oid, loesung)
                    warnungen_vorab.append(
                        f"OSS-Import '{loesung}' ueber Sidecar gestartet.")
                except a2a_client.A2AFehler as e:
                    warnungen_vorab.append(
                        f"OSS-Import fehlgeschlagen: {e}. "
                        f"Fallback auf Eigenentwicklung.")
                    # Fallback: normale Verfeinerung
            else:
                warnungen_vorab.append(
                    f"OSS-Loesung '{loesung}' erkannt, aber Sidecar nicht aktiv. "
                    f"Normale Verfeinerung.")
        # Bei novel: keine Sonderbehandlung, normale Verfeinerung unten

    schritte: list[dict] = []
    warnungen: list[str] = list(warnungen_vorab)
    kanten: list[dict] = []             # (parent, kind) je neu erzeugtem Kind
    erzeugt_ids: list[str] = []         # nur in DIESEM Lauf erzeugte Objekte
    uebersprungen: list[dict] = []      # nicht zerlegte Knoten (mit Grund)
    varianten: list[dict] = []          # nicht-empfohlene Geschwister
    organisch_beendet = False
    notfall_stopp = False
    schritt_nr = 0

    def _kinder_behandeln(parent_id: str, kinder: list[dict], tiefe: int,
                          neu: bool) -> None:
        """Kinder protokollieren und nur in die empfohlenen absteigen.

        `neu=False` bedeutet: die Kinder hingen schon vor diesem Lauf im Baum
        (Wiederholbarkeit) — sie zählen dann nicht als erzeugt.
        """
        hat_varianten = _hat_varianten(kinder)
        for kind in kinder:
            if neu:
                erzeugt_ids.append(kind["id"])
                kanten.append({"parent": parent_id, "kind": kind["id"],
                               "kind_typ": kind["type"]})
            if _empfohlen(kind, hat_varianten):
                _knoten(kind["id"], tiefe + 1)
                continue
            data = kind.get("data") or {}
            varianten.append({
                "objekt": kind["id"], "type": kind["type"],
                "title": kind["title"], "parent": parent_id,
                "ebene": tiefe + 1,
                "begruendung": data.get("begruendung", ""),
            })
            uebersprungen.append({
                "objekt": kind["id"], "ebene": tiefe + 1,
                "grund": "nicht empfohlene Variante (bleibt als Geschwister stehen)"})

    def _knoten(oid_: str, tiefe: int) -> None:
        nonlocal organisch_beendet, notfall_stopp, schritt_nr
        try:
            aktuell = storage.lade_objekt(oid_)
        except storage.ObjektNichtGefunden:
            return
        typ = aktuell["type"]

        # Notfall-Stopp: reines Sicherheitsnetz gegen Endlosschleifen. Der
        # reguläre Stopp ist organisch (siehe unten).
        if tiefe >= MAX_VERFEINERUNGS_TIEFE_NOTSTOP:
            notfall_stopp = True
            uebersprungen.append({
                "objekt": oid_, "ebene": tiefe,
                "grund": f"Notfall-Stopp bei Tiefe {MAX_VERFEINERUNGS_TIEFE_NOTSTOP}"})
            warnungen.append(
                f"Notfall-Stopp: maximale Tiefe {MAX_VERFEINERUNGS_TIEFE_NOTSTOP} "
                f"bei '{aktuell['title']}' ({oid_}) erreicht — nicht weiter zerlegt")
            return

        # Wiederholbarkeit: wer schon Kinder hat, wird nicht erneut zerlegt.
        if aktuell.get("children"):
            uebersprungen.append({"objekt": oid_, "ebene": tiefe,
                                  "grund": "hat bereits Kinder"})
            vorhandene: list[dict] = []
            for kid in aktuell["children"]:
                try:
                    vorhandene.append(storage.lade_objekt(kid))
                except storage.ObjektNichtGefunden:
                    continue
            # §18.13: Auch bei vorhandenen Kindern die Tiefe der Prozess-
            # Kette prüfen — ein Altbestand am Limit darf keine weiteren
            # Prozess-Kinder mehr bekommen, nur weil er die Stempel fehlen.
            if typ == "prozess":
                p_ebene, p_max = _prozess_ebene_kontext(aktuell)
                if p_ebene >= p_max:
                    warnungen.append(
                        f"Prozess '{aktuell['title']}': Tiefen-Begrenzung "
                        f"erreicht ({p_ebene}/{p_max}); Altbestand wird nur "
                        f"in Implementierungs-Objekte verfeinert")
            _kinder_behandeln(oid_, vorhandene, tiefe, neu=False)
            return

        # Endtyp: gibt es nichts Fremdes mehr zu zerlegen, endet der Zweig hier
        # organisch — OHNE KI-Call. Sonst erzwingt `verfeinere_objekt` für
        # 'code'/'test' (kein Eintrag in VERFEINERUNG_ZIELE) über den Fallback
        # `["attribut"]` fünf Attribut-Kinder und für 'attribut' (einziges Ziel
        # ist es selbst) immer neue Attribute — live gemessen ergab das 662
        # Attribut-Objekte und einen Lauf, der >15 min ungebremst weiter wuchs.
        #
        # §18.13: Bei 'prozess' die dynamische Ziel-Liste je Ebene verwenden —
        # am Limit (prozess_ebene >= max_prozess_ebene) ohne 'prozess', damit
        # der Zweig ins Implementierungs-Hand-out läuft.
        if typ == "prozess":
            p_ebene, p_max = _prozess_ebene_kontext(aktuell)
            fremd_ziele = verfeinerung_ziele_fuer_prozess(p_ebene, p_max)
        else:
            fremd_ziele = None
        if not _hat_fremdes_ziel(typ, fremd_ziele):
            organisch_beendet = True
            uebersprungen.append({
                "objekt": oid_, "ebene": tiefe,
                "grund": f"Endtyp '{typ}': kein fremdes Verfeinerungsziel"})
            return

        try:
            kinder = verfeinere_objekt(oid_).get("erzeugt") or []
        except LLMFehler as e:
            # Ein fehlgeschlagener Schritt bricht den Lauf nicht ab.
            warnungen.append(f"{typ} '{aktuell['title']}': {e}")
            schritt_nr += 1
            schritte.append({"schritt": schritt_nr, "ebene": tiefe,
                             "objekt": oid_, "objekt_typ": typ,
                             "erzeugt": [], "typen": [], "fehler": str(e)})
            return

        schritt_nr += 1
        schritte.append({
            "schritt": schritt_nr, "ebene": tiefe,
            "objekt": oid_, "objekt_typ": typ,
            "erzeugt": [k["id"] for k in kinder],
            "erzeugt_details": [{"id": k["id"], "type": k["type"],
                                 "title": k["title"]} for k in kinder],
            "typen": [k["type"] for k in kinder],
            "modell": modell_fuer_verfeinerung(typ),
            "fehler": None,
        })

        # Organischer Stopp: die KI hat nichts mehr zu zerlegen. Das ist der
        # NORMALE Abschluss (§10.1a), deshalb keine Warnung.
        if not kinder:
            organisch_beendet = True
            uebersprungen.append({"objekt": oid_, "ebene": tiefe,
                                  "grund": "Organischer Stopp: keine Kinder"})
            return

        _kinder_behandeln(oid_, kinder, tiefe, neu=True)

    _knoten(oid, 0)

    # ------------------------------------------------ Ergebnis prüfen
    uebersicht, max_tiefe = _verfeinerungs_uebersicht(oid)
    fehlend = [
        name for name, typen in VERFEINERUNGS_EBENEN
        if not any(uebersicht[t] for t in typen)
    ]
    blaetter = sorted(
        oid_ for typen in ("code", "test", "attribut")
        for oid_ in uebersicht[typen])
    erzeugte_typen = [t for s in schritte for t in (s.get("typen") or [])]

    # Protokoll auf dem Ausgangsobjekt (Konzept §14.3): ein Eintrag für den
    # Gesamtlauf, damit im Panel nachvollziehbar ist, dass hier die ganze
    # Hierarchie in einem Aufruf entstanden ist (die Einzelschritte stehen
    # zusätzlich als 'verfeinern' auf den jeweiligen Objekten).
    if erzeugt_ids:
        storage.mit_historie(oid, {
            "ts": int(time.time()), "user": "ki",
            "action": "verfeinern_vollstaendig", "field": "children",
            "old": None, "new": erzeugt_ids,
            "reason": f"Varianten-Verfeinerung: {schritt_nr} Verfeinerung(en), "
                      f"{len(erzeugt_ids)} Objekt(e), Tiefe {max_tiefe}"})

    # Default Blueprint (§18.12): Der Kurzschluss in `verfeinere_objekt` hat für
    # den Volltreffer direkt die SBBs erzeugt (keine Konzepte/Prozesse/ETs) und
    # `data.blueprint_match` gesetzt. Hier nur noch durchreichen, damit das
    # Frontend den Lauf erklären kann.
    wurzel_data = storage.lade_objekt(oid).get("data") or {}

    # Validierungs-Check (S18.26): nach dem Aufbau des Baumes gegen die
    # Stammdaten pruefen. Verletzungen werden durchgereicht (der Lauf bricht
    # NICHT ab) — das Frontend kann sie als Qualitaets-Hinweis zeigen. Bei
    # Blueprint-Volltreffer-Projekten wird die globale Pflicht-Typen-Pruefung
    # explizit uebersprungen (das ist die legitime Kurzschluss-Form).
    from .models import validiere_objekt_baum
    try:
        teilbaum = storage.projekt_teilbaum(oid)
        validierungs_verletzungen = validiere_objekt_baum(
            teilbaum, ignoriere_pflicht_typen_volltreffer=True)
    except Exception as _e:  # noqa: BLE001 — Validierung darf nie sprengen
        logger.warning("validiere_objekt_baum fehlgeschlagen: %s", _e)
        validierungs_verletzungen = [f"Validierungs-Lauf fehlgeschlagen: {_e}"]

    # ------------------------------------------------ Konsolidierung: 
    # Deployment-Stack als Standard-Artefakt (Konzept v010 §7.5).
    # Nach dem organischen Aufbau des Baumes wird ein deploybarer 
    # Compose-Stack aus den generierten Fragmenten konsolidiert — 
    # NICHT bei Blueprint-Volltreffer (der bereits eine compose hat).
    deployment_ergebnis = None
    if wurzel_data.get("blueprint_match") != "volltreffer":
        try:
            deployment_ergebnis = generiere_deployment_stack(oid)
        except Exception as _e:
            logger.warning("Deployment-Stack-Konsolidierung fehlgeschlagen "
                           "für %s: %s", oid, _e)
            warnungen.append(
                f"Deployment-Stack konnte nicht erzeugt werden: {_e}")

    return {
        "objekt": oid,
        "wurzel_id": oid,
        "hierarchie": "vollstaendig" if not fehlend else "unvollstaendig",
        "modus": "varianten",
        "blueprint_match": wurzel_data.get("blueprint_match"),
        "loesung": wurzel_data.get("loesung"),
        "build_standard": wurzel_data.get("build_standard"),
        "schritte": schritte,
        "erzeugte_typen": erzeugte_typen,
        "anzahl_erzeugt": len(erzeugt_ids),
        "anzahl_objekte": len(erzeugt_ids),
        "ebenen": uebersicht,
        "garantie": not fehlend,
        "fehlende_ebenen": fehlend,
        "blaetter": blaetter,
        "kanten": kanten,
        "max_tiefe": max_tiefe,
        "varianten": varianten,
        "organisch_beendet": organisch_beendet,
        "notfall_stopp": notfall_stopp,
        "uebersprungen": uebersprungen,
        "warnungen": warnungen,
        "validierungs_verletzungen": validierungs_verletzungen,
        "deployment_stack": deployment_ergebnis,
    }


# ----------------------------------------------- Deployment-Stack (§7.5)
# Konsolidierung aller generierten Code-Fragmente in EINEN deploybaren 
# Compose-Stack. Wird am Ende von verfeinern_vollstaendig aufgerufen.
# 
# Der Stack besteht aus:
# - docker-compose.yaml (code-Objekt, sprache=yaml, validated=true)
# - app.py (code-Objekt, sprache=python — FastAPI-App, konsolidiert die 
#   generierten Endpunkte)
# - index.html (code-Objekt, sprache=html — Frontend)
# - Dockerfile (code-Objekt, sprache=dockerfile)
# - .env.example (code-Objekt, sprache=text)
#
# Template-Orientierung an der Public-Vorlage tpl_compose_stack 
# (FastAPI + PostgreSQL + Redis, 3-Service-Stack).

_DEPLOYMENT_COMPOSE_TEMPLATE = """\
services:
  app:
    build: .
    environment:
      DATABASE_URL: postgresql://app:${DB_PASSWORD:-app}@db:5432/app
      REDIS_URL: redis://cache:6379/0
    depends_on:
      db:
        condition: service_healthy
      cache:
        condition: service_started
    ports:
      - "${APP_PORT:-8080}:8080"
    restart: unless-stopped
    healthcheck:
      test:
        - CMD-SHELL
        - python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/health')"
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 30s
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
  db:
    image: postgres:17
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: ${DB_PASSWORD:-app}
      POSTGRES_DB: app
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app"]
      interval: 5s
      timeout: 5s
      retries: 10
    restart: unless-stopped
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
  cache:
    image: redis:7-alpine
    restart: unless-stopped
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
volumes:
  pgdata:
"""


def _sammle_code_fragmente(wurzel_id: str) -> list[dict]:
    """Alle code-Objekte im Teilbaum sammeln (mit Inhalt, gekürzt)."""
    fragmente: list[dict] = []
    for obj in storage.projekt_teilbaum(wurzel_id):
        if obj.get("type") != "code":
            continue
        # Überspringe bestehende Compose-Artefakte — die werden neu 
        # generiert, nicht recycelt.
        if _ist_compose_objekt(obj):
            continue
        inhalt = _objekt_inhalt(obj)
        if not inhalt.strip():
            continue
        if len(inhalt) > 8000:
            inhalt = inhalt[:8000] + "\n# ... (gekürzt)"
        fragmente.append({
            "id": obj["id"],
            "titel": obj.get("title") or "",
            "sprache": (obj.get("data") or {}).get("sprache") or "",
            "code": inhalt,
        })
    return fragmente


def _sammle_input_dateien(wurzel_id: str) -> list[dict]:
    """Hochgeladene Bestandsdaten (data.source_files der Wurzel) sammeln."""
    try:
        wurzel = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        return []
    source_files = (wurzel.get("data") or {}).get("source_files") or []
    dateien: list[dict] = []
    for pfad in source_files[:10]:
        if isinstance(pfad, str) and pfad.strip():
            dateien.append({"pfad": pfad.strip()})
    return dateien


def _finde_oder_erstelle_design_modul(wurzel_id: str) -> tuple[str, str]:
    """Design- und Modul-Knoten finden oder erstellen.
    
    Rückgabe: (design_id, modul_id). Der Deployment-Stack wird 
    unter dem design-Knoten als modul-Kind angelegt.
    """
    teilbaum = storage.projekt_teilbaum(wurzel_id)
    
    # Bestehendes design finden
    design_id = None
    for obj in teilbaum:
        if obj.get("type") == "design" and obj.get("parent") == wurzel_id:
            design_id = obj["id"]
            break
    
    if not design_id:
        design = storage.neues_objekt(
            type_="design",
            title="Deployment-Architektur",
            parent=wurzel_id,
            beschreibung=(
                "Automatisch erstellte Architektur für den deploybaren "
                "Compose-Stack (FastAPI + PostgreSQL + Redis). Konsolidiert "
                "alle generierten Code-Fragmente zu einem lauffähigen Stack."),
            data={"herkunft": "deployment-konsolidierung"})
        design_id = design["id"]
    
    # Bestehendes modul unter dem design finden
    modul_id = None
    for obj in storage.projekt_teilbaum(wurzel_id):
        if obj.get("type") == "modul" and obj.get("parent") == design_id:
            modul_id = obj["id"]
            break
    
    if not modul_id:
        modul = storage.neues_objekt(
            type_="modul",
            title="Docker-Compose-Stack",
            parent=design_id,
            beschreibung=(
                "Deployment-Modul: docker-compose.yaml + app.py + "
                "Dockerfile + index.html — konsolidiert nach Docker Build "
                "Standard (§18.12.2)."),
            data={"herkunft": "deployment-konsolidierung"})
        modul_id = modul["id"]
    
    return design_id, modul_id


def generiere_deployment_stack(wurzel_id: str) -> dict:
    """Konsolidiere alle Code-Fragmente zu einem deploybaren Compose-Stack.
    
    Konzept v010 §7.5: Jede vollständige Generierung erzeugt als Abschluss 
    ein deploybares Compose-Stack-Artefakt. Diese Funktion:
    
    1. Sammelt alle code-Objekte im Projekt-Teilbaum
    2. Liest hochgeladene Bestandsdaten (source_files)
    3. Findet oder erstellt design + modul Knoten
    4. Ruft die KI auf, um die Fragmente in einen lauffähigen Stack 
       zu konsolidieren (docker-compose.yaml + app.py + index.html + 
       Dockerfile + .env.example)
    5. Legt die code-Objekte an und validiert die Compose-Datei
    
    Rückgabe: {wurzel, design, modul, objekte, validierung, modus}
    
    Idempotenz (§7.5): Ein WIEDERHOLTER Lauf findet design, modul und alle
    Deployment-Kinder wieder (Titel + Stempel data.herkunft) und
    überschreibt sie in-place statt neue Objekte anzulegen.
    """
    obj = storage.lade_objekt(wurzel_id)
    
    # 1. Code-Fragmente sammeln
    fragmente = _sammle_code_fragmente(wurzel_id)
    
    # 2. Input-Dateien sammeln
    input_dateien = _sammle_input_dateien(wurzel_id)
    
    # 3. Design + Modul finden/erstellen
    design_id, modul_id = _finde_oder_erstelle_design_modul(wurzel_id)
    
    # 4. Check: gibt es schon ein Compose-Objekt unter dem modul?
    existing_compose = None
    for kind in storage.projekt_teilbaum(wurzel_id):
        if (kind.get("type") == "code" 
                and kind.get("parent") == modul_id
                and _ist_compose_objekt(kind)):
            existing_compose = kind
            break
    
    # Wenn schon ein validiertes Compose existiert, nicht überschreiben
    if existing_compose and (existing_compose.get("data") or {}).get("validated"):
        return {
            "wurzel": wurzel_id,
            "design": design_id,
            "modul": modul_id,
            "objekte": {"docker-compose.yml": existing_compose["id"]},
            "modus": "bestehend",
            "validierung": None,
            "hinweis": "Bestehendes Compose-Artefakt bereits validiert",
        }
    
    # 5. Build Standard lesen
    standard = build_standard_fuer(wurzel_id)
    
    # 6. Kontext für den Prompt aufbauen
    fragmente_text = ""
    if fragmente:
        frag_lines = []
        for f in fragmente[:20]:
            frag_lines.append(
                f"### {f['titel']} ({f['sprache'] or 'text'})\n"
                f"```\n{f['code']}\n```")
        fragmente_text = "\n\n".join(frag_lines)
    else:
        fragmente_text = "(keine Code-Fragmente generiert — App aus der Idee ableiten)"
    
    input_text = ""
    if input_dateien:
        input_lines = [f"- `{d['pfad']}`" for d in input_dateien]
        input_text = (
            "\n\n**Hochgeladene Bestandsdaten (als Volume-Mount oder COPY "
            "in der App berücksichtigen):**\n" + "\n".join(input_lines))
    
    idee_titel = obj.get("title") or ""
    idee_beschreibung = obj.get("beschreibung") or ""
    
    # 7. LLM-Prompt für Konsolidierung
    prompt = f"""Du bist ein DevOps-Engineer und Fullstack-Entwickler. 
Konsolidiere die generierten Code-Fragmente zu EINEM lauffähigen Docker-Compose-Stack.

**Anwendung:** {idee_titel}
**Beschreibung:** {idee_beschreibung}

**Generierte Code-Fragmente:**
{fragmente_text}
{input_text}

**Docker Build Standard (PFLICHT, Konzept §18.12.2):**
1. Service-Namen nach <app>-<rolle> (app, db, cache), eigenes Netzwerk.
2. Feste Image-Tags (KEIN 'latest'). restart: unless-stopped.
3. Healthcheck-Block je Service (App: HTTP-Check, DB: pg_isready).
4. .env.example: Variablen-Naming <SERVICE>_<PARAM>; @secret markieren.
5. Backup: benannte Volumes für zustandsbehaftete Daten.
6. Logging: json-file mit Rotation max-size 10m, max-file 3.

**Template (Public-Vorlage tpl_compose_stack — FastAPI + PostgreSQL + Redis):**
```
{_DEPLOYMENT_COMPOSE_TEMPLATE}
```

**Aufgabe:** Erzeuge EINEN lauffähigen Stack mit:
- `docker_compose`: Vollständige docker-compose.yaml (3 Services: app, db, cache)
- `app_py`: FastAPI-App, die die Endpunkte aus den Fragmenten konsolidiert. 
  Minimum: GET /api/health (returns {{"status":"ok"}}) + die fachlichen Endpunkte.
  Bei Input-Dateien: Endpunkt der die Daten lädt/bereitstellt.
- `index_html`: Einfaches Frontend (HTML+JS, fetcht die API, zeigt die 
  Funktionalität der App). Kein Build-Step, reine HTML-Datei.
- `dockerfile`: Multi-Stage oder einfaches Dockerfile (python:3.12-slim, 
  pip install fastapi uvicorn, COPY app.py, CMD uvicorn app:app).
- `env_example`: .env.example mit allen Variablen.

Antworte NUR mit JSON:
{{"docker_compose": "<vollständige docker-compose.yml>",
  "app_py": "<vollständige app.py>",
  "index_html": "<vollständige index.html>",
  "dockerfile": "<vollständiges Dockerfile>",
  "env_example": "<vollständige .env.example>"}}"""

    modus = "llm"
    try:
        antwort = chat_json(
            [{"role": "system",
              "content": "Du antwortest ausschließlich mit validem JSON."},
             {"role": "user", "content": prompt}],
            max_tokens=LLM_MAX_TOKENS_GEN, model=modell_fuer_codegen())
    except LLMFehler:
        antwort = {}
        modus = "fallback"
    
    compose_inhalt = str(antwort.get("docker_compose") or "").strip()
    app_py = str(antwort.get("app_py") or "").strip()
    index_html = str(antwort.get("index_html") or "").strip()
    dockerfile = str(antwort.get("dockerfile") or "").strip()
    env_example = str(antwort.get("env_example") or "").strip()
    
    # Fallback: Template-Compose + minimale App
    if not compose_inhalt:
        compose_inhalt = _DEPLOYMENT_COMPOSE_TEMPLATE
        modus = "fallback"
    if not app_py:
        app_py = (
            '"""Auto-generierte FastAPI-App (Fallback)."""\n'
            'from fastapi import FastAPI\n'
            'from fastapi.responses import HTMLResponse\n'
            'from pathlib import Path\n'
            '\n'
            'app = FastAPI(title="{}")\n'
            '\n'
            '@app.get("/api/health")\n'
            'async def health():\n'
            '    return {{"status": "ok"}}\n'
            '\n'
            '@app.get("/", response_class=HTMLResponse)\n'
            'async def root():\n'
            '    html = Path("index.html")\n'
            '    return html.read_text() if html.exists() else "<h1>{}</h1>"\n'
        ).format(idee_titel[:60], idee_titel[:60])
        modus = "fallback"
    if not index_html:
        index_html = (
            '<!DOCTYPE html>\n<html lang="de">\n<head>\n'
            '  <meta charset="UTF-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            '  <title>{}</title>\n</head>\n<body>\n'
            '  <h1>{}</h1>\n'
            '  <p>App läuft. <a href="/api/health">Health-Check</a></p>\n'
            '</body>\n</html>\n'
        ).format(idee_titel[:60], idee_titel[:60])
        modus = "fallback"
    if not dockerfile:
        dockerfile = (
            "FROM python:3.12-slim\n"
            "WORKDIR /app\n"
            "RUN pip install --no-cache-dir fastapi uvicorn[standard]\n"
            "COPY app.py index.html .\n"
            'CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]\n'
        )
        modus = "fallback"
    if not env_example:
        env_example = (
            "# .env.example\n"
            "APP_PORT=8080\n"
            "# @secret\n"
            "DB_PASSWORD=change-me\n"
        )
        modus = "fallback"
    
    # 8. Code-Objekte anlegen oder in-place überschreiben (unter dem modul).
    # Idempotenz (§7.5): ein WIEDERHOLTER Lauf findet die Deployment-Children
    # des ersten Laufs (gleicher Titel + Stempel data.herkunft unter demselben
    # modul) und überschreibt sie in-place — Symmetrie zum existing_compose-
    # Pfad. Vorher legte JEDER Lauf neue code-Objekte unter demselben modul
    # an (Doppelkinder, t_4eb93f2d).
    bestehende_kinder: dict = {}
    for kind_obj in storage.projekt_teilbaum(wurzel_id):
        if (kind_obj.get("type") == "code"
                and kind_obj.get("parent") == modul_id
                and (kind_obj.get("data") or {}).get("herkunft")
                    == "deployment-konsolidierung"):
            bestehende_kinder.setdefault(kind_obj.get("title") or "",
                                         kind_obj)
    
    def _code_kind(titel: str, inhalt: str, sprache: str, datei: str) -> dict:
        """Deployment-Child anlegen oder bestehendes in-place überschreiben."""
        bestehend = bestehende_kinder.get(titel)
        if bestehend:
            data = dict(bestehend.get("data") or {})
            data["code"] = inhalt
            data["sprache"] = sprache
            data["herkunft"] = "deployment-konsolidierung"
            storage.update_objekt(bestehend["id"], {"data": data,
                                                    "status": "generiert"},
                                  user="ki", propagieren=False)
            pfad = storage.generierte_datei_schreiben(bestehend["id"], datei,
                                                       inhalt)
            _setze_code_pfad(bestehend["id"], pfad, sprache,
                             snapshot_action=snapshot_mod.AKTION_CODEGEN)
            return storage.lade_objekt(bestehend["id"])
        kind = storage.neues_objekt(
            type_="code", title=titel, parent=modul_id,
            beschreibung=(f"Deployment-Stack-Komponente, konsolidiert aus "
                          f"{len(fragmente)} Code-Fragment(en)."),
            data={"code": inhalt, "sprache": sprache,
                  "herkunft": "deployment-konsolidierung"})
        pfad = storage.generierte_datei_schreiben(kind["id"], datei, inhalt)
        _setze_code_pfad(kind["id"], pfad, sprache,
                         snapshot_action=snapshot_mod.AKTION_CODEGEN)
        storage.update_objekt(kind["id"], {"status": "generiert"},
                              user="ki", propagieren=False)
        return storage.lade_objekt(kind["id"])
    
    # Bestehendes Compose überschreiben oder neues anlegen
    if existing_compose:
        compose_obj_id = existing_compose["id"]
        data = dict(existing_compose.get("data") or {})
        data["code"] = compose_inhalt
        data["sprache"] = "yaml"
        data["herkunft"] = "deployment-konsolidierung"
        storage.update_objekt(compose_obj_id, {"data": data, "status": "generiert"},
                              user="ki", propagieren=False)
        # Datei überschreiben
        storage.generierte_datei_schreiben(compose_obj_id, "docker-compose.yml",
                                            compose_inhalt)
        _setze_code_pfad(compose_obj_id, 
                         str(storage.DATA_DIR / "generiert" / compose_obj_id / 
                            "docker-compose.yml"),
                         "yaml", snapshot_action=snapshot_mod.AKTION_CODEGEN)
        compose_obj = storage.lade_objekt(compose_obj_id)
    else:
        compose_obj = _code_kind("docker-compose.yml", compose_inhalt, "yaml",
                                 "docker-compose.yml")
    
    app_obj = _code_kind("app.py", app_py, "python", "app.py")
    html_obj = _code_kind("index.html", index_html, "html", "index.html")
    docker_obj = _code_kind("Dockerfile", dockerfile, "dockerfile", "Dockerfile")
    env_obj = _code_kind(".env.example", env_example, "text", ".env.example")
    
    # 9. Compose-Validierung (§18.14.1)
    validierung = validiere_code_objekt(compose_obj["id"])
    
    # 10. Traceability-Links (Typ "verweis" — einziger erlaubter Querverweis-Typ)
    for quelle_obj in [app_obj, html_obj, docker_obj, env_obj]:
        storage.link_hinzufuegen(
            compose_obj["id"], quelle_obj["id"], "verweis",
            "Gehört zum Compose-Stack")
    
    # 11. Historie
    storage.mit_historie(wurzel_id, {
        "ts": int(time.time()), "user": "ki",
        "action": "deployment_stack", "field": "children",
        "old": None,
        "new": [compose_obj["id"], app_obj["id"], html_obj["id"],
                docker_obj["id"], env_obj["id"]],
        "reason": (f"Deployment-Stack konsolidiert ({modus}): "
                   f"{len(fragmente)} Fragmente -> Compose-Stack")})
    
    return {
        "wurzel": wurzel_id,
        "design": design_id,
        "modul": modul_id,
        "objekte": {
            "docker-compose.yml": compose_obj["id"],
            "app.py": app_obj["id"],
            "index.html": html_obj["id"],
            "Dockerfile": docker_obj["id"],
            ".env.example": env_obj["id"],
        },
        "modus": modus,
        "validierung": validierung,
        "anzahl_fragmente": len(fragmente),
    }


def objekt_chat(oid: str, nutzer_text: str) -> dict:
    """AI-Chat pro Objekt (Konzept §4): kontextbezogene Antwort, in JSONL.

    Routing (§18.2 / konzept_verfeinerungs_strategie.md §2.1):
    Bei aktivem A2A-Sidecar wird die Nachricht an den Hermes-Sidecar
    geroutet — der hat web_search, git, terminal und kann recherchieren.
    Fallback auf direkten LLM-Call bei Nichterreichbarkeit.

    Rückgabe: {"antwort": str, "quelle": "sidecar-a2a"|"ollama-cloud",
               "sidecar"?: dict, "warnung"?: str}
    """
    obj = storage.lade_objekt(oid)
    verlauf = storage.chat_lesen(oid)[-12:]
    kontext_text = objekt_kontext(oid)

    if a2a_client.aktiv():
        auftrag = (
            "Du bist ein KI-Assistent im Tool 'KI-Entwicklung'. "
            "Du hilfst, das fokussierte Objekt zu detaillieren. "
            "Du siehst das Objekt selbst, seine Vorfahren, Kinder, "
            "Geschwister und geerbte Attribute.\n\n"
            f"Objekt: {obj.get('title','?')} (Typ: {obj.get('type','?')})\n"
            f"Kontext:\n{kontext_text}\n\n"
            f"Chat-Verlauf:\n{json.dumps(verlauf, ensure_ascii=False, indent=1)}\n\n"
            f"Nutzer-Nachricht: {nutzer_text}"
        )
        try:
            ergebnis = a2a_client.sende(auftrag)
            antwort = ergebnis["text"]
            storage.chat_anhaengen(oid, "user", nutzer_text)
            storage.chat_anhaengen(oid, "assistant", antwort)
            return {"antwort": antwort, "quelle": "sidecar-a2a",
                    "sidecar": {"agent": ergebnis.get("agent"),
                                "task_id": ergebnis.get("task_id")}}
        except a2a_client.A2AFehler as e:
            warnung = f"Sidecar nicht verfuegbar, direkter LLM-Call: {e}"

    nachrichten = [
        {"role": "system", "content":
            "Du bist ein KI-Assistent im Tool 'KI-Entwicklung'. Du hilfst, "
            "das fokussierte Objekt ([FOKUS]) zu detaillieren. Du siehst das "
            "Objekt selbst, seine Vorfahren, Kinder (2 Ebenen), Geschwister "
            "und geerbte Attribute. Nutze diesen Kontext um Lücken zu finden, "
            "Widersprüche aufzulösen und den nächsten Verfeinerungsschritt "
            "vorzuschlagen. Antworte präzise auf Deutsch, stelle gezielte "
            "Rückfragen wenn Angaben fehlen."},
        {"role": "user", "content":
            f"Kontext des Objekts (lokale Verwandtschaft: Vorfahren, Kinder, "
            f"Enkel, Geschwister):\n{kontext_text}\n\n"
            f"Bisheriger Chat-Verlauf (JSON):\n"
            f"{json.dumps(verlauf, ensure_ascii=False, indent=1)}\n\n"
            f"Neue Nutzer-Nachricht: {nutzer_text}"},
    ]
    antwort = chat(nachrichten, model=config.LLM_MODEL_CHAT)
    storage.chat_anhaengen(oid, "user", nutzer_text)
    storage.chat_anhaengen(oid, "assistant", antwort)
    result = {"antwort": antwort, "quelle": "ollama-cloud"}
    try:
        if warnung:
            result["warnung"] = warnung
    except NameError:
        pass
    return result


# ---------------------------------------------------------------- Abstraktion

# Abstraktions-Regeln (Konzept §18.9.1): welcher Parent-Typ entsteht aus
# welchen Kind-Typen? Das ist das Gegenstück zu models.VERFEINERUNG_ZIELE.
ABSTRAKTION_ZIELE = {
    "code": "datenmodell",
    "modul": "design",
    "datenmodell": "design",
    "prozess": "konzept",
    "design": "konzept",
    "konzept": "idee",
    "entscheidungstabelle": "prozess",
    "attribut": "attribut",
    "test": "code",
}

# Die Leiter der Abstraktions-Ebenen (unten → oben). Bestimmt die Reihenfolge
# der Regel-Prüfung: der spezifischste (unterste) Treffer gewinnt.
ABSTRAKTIONS_LEITER = [
    "code", "test", "entscheidungstabelle", "modul", "datenmodell",
    "prozess", "design", "konzept", "idee",
]


def _ziel_typ_fuer_abstraktion(kind_typen: set[str]) -> str:
    """Parent-Typ aus der Menge der Kind-Typen ableiten (Konzept §18.9.1).

    Regeln:
    - nur code                      -> datenmodell
    - datenmodell + prozess         -> design
    - design                        -> konzept
    - konzept                       -> idee
    - prozess                       -> konzept

    Bei gemischten Kinder-Mengen gewinnt die unterste (spezifischste) Ebene;
    unbekannte Typen (z.B. 'attribut') ergeben 'attribut' als Neutral-Fall.
    """
    if not kind_typen:
        return "attribut"
    # Sonderfall aus §18.9.1: Datenmodell UND Prozess zusammen ergeben Design
    # (auch wenn 'prozess' für sich allein nur Konzept ergäbe).
    if "datenmodell" in kind_typen and "prozess" in kind_typen:
        return "design"
    for typ in ABSTRAKTIONS_LEITER:
        if typ in kind_typen:
            return ABSTRAKTION_ZIELE.get(typ, "attribut")
    return "attribut"


def abstrahiere_objekt(oid: str) -> dict:
    """'Abstrahieren ↑' (Konzept §18.9.2): KI erstellt Parent aus Kindern.

    Gegenstück zu `verfeinere_objekt`: statt Parent -> Kinder hier Kinder ->
    Parent. Die KI liest alle Kinder, erkennt Muster und erstellt EIN
    Parent-Objekt auf derselben Ebene wie das abgeleitete Objekt. Die Kinder
    werden auf das neue Objekt umgehängt, das Original bleibt als
    historischer Kontext im Baum stehen.

    Traceability (Konzept §18.9.3): das neue Objekt bekommt einen
    `ersetzt`-Link auf das Original plus `data.abstrahiert_von`.
    """
    obj = storage.lade_objekt(oid)
    kinder_ids = obj.get("children") or []
    if not kinder_ids:
        return {"objekt": oid, "erzeugt": None,
                "fehler": "Objekt hat keine Kinder zum Abstrahieren"}

    kinder = []
    for kid in kinder_ids:
        try:
            kinder.append(storage.lade_objekt(kid))
        except storage.ObjektNichtGefunden:
            continue
    if not kinder:
        return {"objekt": oid, "erzeugt": None,
                "fehler": "Keine gültigen Kinder gefunden"}

    kind_typen = {k["type"] for k in kinder}
    ziel_typ = _ziel_typ_fuer_abstraktion(kind_typen)
    model = modell_fuer_verfeinerung(ziel_typ)  # gleiche Routing-Logik

    # Kinder-Details für den Prompt aufbereiten
    kinder_text = []
    for k in kinder:
        k_data = json.dumps(k.get("data") or {}, ensure_ascii=False)
        kinder_text.append(
            f"[{k['type']}] {k['title']}\n"
            f"  Beschreibung: {k.get('beschreibung') or '—'}\n"
            f"  Daten: {k_data}"
        )
    kinder_block = "\n\n".join(kinder_text)

    prompt = f"""Du bist ein Reverse-Engineering-Experte im Tool 'KI-Entwicklung'.
Analysiere die folgenden {len(kinder)} Kind-Objekte und erstelle ein
übergeordnetes Objekt, das diese zusammenfasst und abstrahiert.

Objekt-Kontext (das Objekt, zu dem diese Kinder gehören):
{objekt_kontext(oid)}

Kind-Objekte ({len(kinder)}):
{kinder_block}

Aufgabe: Erstelle EIN neues übergeordnetes Objekt vom Typ '{ziel_typ}'.
- Extrahiere das Wesentliche, abstrahiere von Implementierungsdetails.
- Erkenne Muster und Zusammenhänge zwischen den Kindern.
- Formuliere präzise, als würdest du aus Code/Tabellen die fachliche
  Struktur rekonstruieren.

Antworte NUR mit JSON:
{{"type": "{ziel_typ}", "title": "<kurzer Titel>",
  "beschreibung": "<2-5 Sätze die das Abstrahierte beschreiben>",
  "data": {{}}}}
Hinweis: Das data-Feld kann leer sein oder strukturelle Informationen
enthalten, die für den Typ relevant sind (z.B. bei datenmodell: entitaeten,
bei prozess: schritte)."""

    antwort = chat_json(
        [{"role": "system",
          "content": "Du antwortest ausschließlich mit validem JSON."},
         {"role": "user", "content": prompt}],
        model=model)

    # Neues Parent-Objekt anlegen — als Geschwister des aktuellen Objekts
    # (unter demselben Parent), damit die Hierarchie-Ebene stimmt.
    parent_id = obj.get("parent")
    data = antwort.get("data") if isinstance(antwort.get("data"), dict) else {}
    data["abstrahiert_von"] = oid  # Traceability (§18.9.3)

    neues_obj = storage.neues_objekt(
        type_=ziel_typ,
        title=str(antwort.get("title", f"Abstrahiert: {ziel_typ}"))[:120],
        parent=parent_id,
        beschreibung=str(antwort.get("beschreibung", "")),
        data=data,
    )

    # Kinder umhängen: vom alten Objekt (oid) zum neuen Objekt
    for kind in kinder:
        storage.update_objekt(kind["id"], {"parent": neues_obj["id"]},
                              user="ki")

    # Traceability-Link: neues Objekt ersetzt das Original (§18.9.3)
    storage.link_hinzufuegen(
        neues_obj["id"], oid, typ="ersetzt",
        beschreibung=f"Abstraktion aus {len(kinder)} Kind-Objekten")

    # Altes Objekt als "verfeinert" markieren (nicht gelöscht — bleibt als
    # historischer Kontext erhalten) und die Abstraktion protokollieren.
    storage.update_objekt(oid, {"status": "verfeinert"}, user="ki",
                          snapshot_action=snapshot_mod.AKTION_VERFEINERN)
    storage.mit_historie(oid, {
        "ts": int(time.time()), "user": "ki", "action": "abstrahieren",
        "field": "children", "old": kinder_ids, "new": [],
        "reason": f"KI-Abstraktion: {ziel_typ} erstellt ({neues_obj['id']})"})

    return {"objekt": oid, "erzeugt": [neues_obj],
            "abstraktion_typ": ziel_typ, "modell": model}

# ------------------------------------------------- Vollständige Abstraktion
# Konzept §18.9.5b: Eine importierte Codebasis wird nicht in EINEM Schritt,
# sondern Ebene für Ebene bis zur Wurzel abstrahiert:
#
#     code -> datenmodell (Schema) + prozess (Logik)
#     {datenmodell, prozess} -> design
#     design -> konzept
#     konzept -> idee (bzw. an die bestehende idee-Wurzel)
#
# Jeder Schritt ist ein eigener KI-Call mit Modell-Routing (§18.8).

# Reihenfolge der Ebenen von unten (Blätter) nach oben (Wurzel). Dient der
# Dokumentation und der Ebenen-Suche (`_untere_ebenen`).
EBENEN = ("code", "datenmodell", "prozess", "design", "konzept", "idee")

# Typen, die selbst eine Ebene des Ergebnisses sind. Die Ebenen-Suche steigt
# darunter NICHT weiter ab: sonst würde ein zweiter Lauf die bereits
# abstrahierten code-Objekte erneut einsammeln und eine zweite datenmodell-
# Ebene bauen (die Ergebnis-Garantie aus §18.9.5b wäre verletzt).
_EBENEN_STOPP = {"code", "datenmodell", "prozess", "design", "konzept", "idee",
                 # Entscheidungstabellen sind eigenständige Objekte mit
                 # GENERIERTEM code/test — deren Kinder sind Ausgaben, kein
                 # Import-Material (§18.9.5b gilt für reverse-engineerten Code).
                 "entscheidungstabelle"}

# Heuristik für Schritt 1 (code -> datenmodell oder prozess). Datei-Endungen
# sind das stärkste Signal, deshalb werden sie VOR den Stichwörtern geprüft.
# Ohne Treffer gilt 'logik': ein Import besteht überwiegend aus Programmlogik.
LOGIK_ENDUNGEN = (".bas", ".cls", ".frm", ".vba", ".vb", ".py", ".js", ".ts",
                  ".java", ".cs", ".php", ".rb", ".go", ".c", ".cpp")
SCHEMA_ENDUNGEN = (".sql", ".accdb", ".mdb", ".dbf", ".xlsx", ".xlsm", ".csv")
SCHEMA_WOERTER = ("tabelle", "table", "tbl", "schema", "entität", "entitaet",
                  "entity", "datenbank", "database", "abfrage", "query", "view",
                  "sql", "datensatz", "recordset")

# Endung muss auf einer Wortgrenze enden — sonst träfe ".cs" auf ".csv" zu und
# eine Tabellen-Datei würde als Programmlogik einsortiert.
_ENDUNG_RE = re.compile(
    r"\.(?:" + "|".join(re.escape(e.lstrip("."))
                        for e in sorted(LOGIK_ENDUNGEN, key=len, reverse=True))
    + r")\b")


def _kinder_von(oid: str) -> list[dict]:
    """Kind-Objekte laden; verwaiste Kind-Verweise werden übersprungen."""
    obj = storage.lade_objekt(oid)
    kinder = []
    for kid in (obj.get("children") or []):
        try:
            kinder.append(storage.lade_objekt(kid))
        except storage.ObjektNichtGefunden:
            continue
    return kinder


def _code_klasse(obj: dict) -> str:
    """code-Objekt einordnen: 'schema' (→ datenmodell) oder 'logik' (→ prozess)."""
    text = f"{obj.get('title') or ''} {obj.get('beschreibung') or ''}"
    for wert in (obj.get("data") or {}).values():
        if isinstance(wert, str):
            text += " " + wert
    klein = text.lower()
    if _ENDUNG_RE.search(klein):
        return "logik"
    if any(e in klein for e in SCHEMA_ENDUNGEN):
        return "schema"
    if any(w in klein for w in SCHEMA_WOERTER):
        return "schema"
    return "logik"


def _untere_ebenen(wurzel_id: str) -> dict[str, list[dict]]:
    """Unterste, noch nicht abstrahierte Ebenen im Teilbaum finden.

    Steigt rekursiv ab, aber nicht unter Knoten, die selbst schon eine fertige
    Abstraktions-Ebene sind (`_EBENEN_STOPP`). Dadurch ist der Aufruf
    wiederholbar: nach einem vollständigen Lauf liegen die code-Objekte unter
    datenmodell/prozess und werden nicht erneut eingesammelt.
    """
    out: dict[str, list[dict]] = {t: [] for t in
                                  ("code", "datenmodell", "prozess", "design",
                                   "konzept")}
    gesehen: set[str] = {wurzel_id}

    def walk(oid: str) -> None:
        for k in _kinder_von(oid):
            if k["id"] in gesehen:          # Zyklus-Schutz bei korruptem Baum
                continue
            gesehen.add(k["id"])
            if k["type"] in out:
                out[k["type"]].append(k)
            if k["type"] not in _EBENEN_STOPP:
                walk(k["id"])

    walk(wurzel_id)
    return out


def _gemeinsamer_parent(objekte: list[dict]) -> str | None:
    """Niedrigsten gemeinsamen Vorfahren einer Gruppe bestimmen.

    Hier wird das neue Abstraktions-Objekt eingehängt: es wird damit Parent der
    Quell-Objekte und nicht deren Geschwister (§18.9.5b, 'Parent-Wechsel
    korrigiert'). Ohne gemeinsamen Vorfahren (None) wird es eine neue Wurzel.
    """
    ketten = [[o["id"] for o in storage.pfad_nach_oben(x["id"])[1:]]
              for x in objekte]
    gemeinsam = ketten[0]
    for kette in ketten[1:]:
        n = 0
        while n < min(len(gemeinsam), len(kette)) and gemeinsam[n] == kette[n]:
            n += 1
        gemeinsam = gemeinsam[:n]
    quell_ids = {x["id"] for x in objekte}
    for kandidat in reversed(gemeinsam):
        if kandidat not in quell_ids:
            return kandidat
    return None


def _hierarchie_uebersicht(projekt_id: str) -> dict[str, list[str]]:
    """Alle Objekte eines Baums nach Ebenen auflisten (für die Garantie-Prüfung).

    Anders als `_untere_ebenen` wird hier der GANZE Teilbaum erfasst — nur unter
    Entscheidungstabellen (generierter code/test) wird nicht abgestiegen.
    """
    out: dict[str, list[str]] = {t: [] for t in
                                 ("konzept", "design", "datenmodell", "prozess",
                                  "code")}
    try:
        storage.lade_objekt(projekt_id)
    except storage.ObjektNichtGefunden:
        return out
    gesehen: set[str] = {projekt_id}

    def walk(oid: str) -> None:
        wert = storage.lade_objekt(oid)
        for kid in (wert.get("children") or []):
            try:
                k = storage.lade_objekt(kid)
            except storage.ObjektNichtGefunden:
                continue
            if k["id"] in gesehen:
                continue
            gesehen.add(k["id"])
            if k["type"] in out:
                out[k["type"]].append(k["id"])
            if k["type"] != "entscheidungstabelle":
                walk(k["id"])

    walk(projekt_id)
    return out


def abstrahiere_gruppe(quell_ids: list[str], ziel_typ: str,
                       kontext_oid: str | None = None) -> dict:
    """Mehrere Quell-Objekte zu EINEM übergeordneten Objekt zusammenfassen.

    Unterschied zu `abstrahiere_objekt` (Einzelschritt, §18.9.2): dort bleibt die
    Quelle stehen und ihre KINDER wandern unter das neue Objekt. Hier wandern die
    QUELLEN SELBST unter das neue Objekt — die neue Ebene wird also Parent der
    Quelle statt ihre Schwester (§18.9.5b 'Parent-Wechsel korrigiert').

    Traceability (§18.9.3): `data.abstrahiert_von` (Haupt-Quelle),
    `data.abstrahiert_von_alle` (alle Quellen) und je Quelle ein
    `ersetzt`-Link auf das neue Objekt.

    Wirft `storage.ObjektNichtGefunden` nicht — unbekannte Quell-IDs werden
    übersprungen; ohne gültige Quelle kommt ein `fehler`-Feld zurück.
    """
    quellen = []
    for qid in quell_ids:
        try:
            quellen.append(storage.lade_objekt(qid))
        except storage.ObjektNichtGefunden:
            continue
    if not quellen:
        return {"erzeugt": None, "abstraktion_typ": ziel_typ,
                "fehler": "Keine gültigen Quell-Objekte"}

    model = modell_fuer_verfeinerung(ziel_typ)     # gleiche Routing-Logik (§18.8)
    quellen_block = "\n\n".join(
        f"[{k['type']}] {k['title']}\n"
        f"  Beschreibung: {k.get('beschreibung') or '—'}\n"
        f"  Daten: {json.dumps(k.get('data') or {}, ensure_ascii=False)}"
        for k in quellen)
    prompt = f"""Du bist ein Reverse-Engineering-Experte im Tool 'KI-Entwicklung'.
Analysiere die folgenden {len(quellen)} Objekte und erstelle ein übergeordnetes
Objekt, das diese zusammenfasst und abstrahiert.

Objekt-Kontext (der Zweig, zu dem diese Ebene gehört):
{objekt_kontext(kontext_oid or quellen[0]['id'])}

Zusammenzufassende Objekte ({len(quellen)}):
{quellen_block}

Aufgabe: Erstelle EIN neues übergeordnetes Objekt vom Typ '{ziel_typ}'.
- Extrahiere das Wesentliche, abstrahiere von Implementierungsdetails.
- Erkenne Muster und Zusammenhänge zwischen den Objekten.
- Formuliere präzise, als würdest du aus Code/Tabellen die fachliche
  Struktur rekonstruieren.
{zusatz_hinweis_ziel(ziel_typ)}
Antworte NUR mit JSON:
{{"type": "{ziel_typ}", "title": "<kurzer Titel>",
  "beschreibung": "<2-5 Sätze die das Abstrahierte beschreiben>",
  "data": {{}}}}"""

    antwort = chat_json(
        [{"role": "system",
          "content": "Du antwortest ausschließlich mit validem JSON."},
         {"role": "user", "content": prompt}],
        model=model)

    # Neue Ebene genau unter dem gemeinsamen Vorfahren der Quellen einhängen:
    # dadurch werden die Quellen zu ihren Kindern (Parent-Wechsel).
    parent_id = _gemeinsamer_parent(quellen)
    data = antwort.get("data") if isinstance(antwort.get("data"), dict) else {}
    if ziel_typ == "entscheidungstabelle":
        # Gleicher Fix wie beim Verfeinern (§3.5): eine abstrahierte Tabelle
        # entsteht nicht als leere Hülle, sondern mit normalisierten Regeln.
        data = _et_data_normalisieren(data)
    data["abstrahiert_von"] = quellen[0]["id"]           # Haupt-Quelle (§18.9.3)
    data["abstrahiert_von_alle"] = [q["id"] for q in quellen]
    data["abstraktion_ebene"] = ziel_typ

    neues_obj = storage.neues_objekt(
        type_=ziel_typ,
        title=str(antwort.get("title", f"Abstrahiert: {ziel_typ}"))[:120],
        parent=parent_id,
        beschreibung=str(antwort.get("beschreibung", "")),
        data=data,
    )

    # Parent-Wechsel: die Quellen wandern UNTER die neue Ebene. `verschiebe_
    # objekt` (über update_objekt) zieht die children-Listen beider Seiten mit.
    for quell in quellen:
        storage.update_objekt(quell["id"], {"parent": neues_obj["id"]}, user="ki")
        storage.link_hinzufuegen(
            neues_obj["id"], quell["id"], typ="ersetzt",
            beschreibung=f"Abstraktion: {ziel_typ} fasst {len(quellen)} "
                         f"Objekt(e) zusammen")
        storage.update_objekt(quell["id"], {"status": "verfeinert"}, user="ki",
                              snapshot_action=snapshot_mod.AKTION_VERFEINERN)
        storage.mit_historie(quell["id"], {
            "ts": int(time.time()), "user": "ki",
            "action": "abstrahieren_vollstaendig", "field": "parent",
            "old": parent_id, "new": neues_obj["id"],
            "reason": f"Ebene {ziel_typ} aus {len(quellen)} Objekt(en) erstellt"})

    return {"erzeugt": [storage.lade_objekt(neues_obj["id"])],
            "abstraktion_typ": ziel_typ, "modell": model,
            "parent": parent_id, "quellen": [q["id"] for q in quellen]}


def zusatz_hinweis_ziel(ziel_typ: str) -> str:
    """Typ-spezifischer Zusatz für den Abstraktions-Prompt."""
    if ziel_typ == "datenmodell":
        return ("- Fasse die Datenstrukturen zusammen: Entitäten, Felder, "
                "Beziehungen (data.entitaeten / data.beziehungen).\n")
    if ziel_typ == "prozess":
        return ("- Fasse die Ablauflogik zusammen: Use Cases, Schritte, Regeln "
                "(data.schritte).\n")
    if ziel_typ == "design":
        return ("- Beschreibe die technische Architektur: Komponenten, "
                "Schichten, Zusammenspiel (data.komponenten).\n")
    if ziel_typ == "konzept":
        return ("- Beschreibe fachlich, WAS die Anwendung tut: Anforderungen, "
                "Zielgruppe, fachliche Regeln (technologiefrei).\n")
    if ziel_typ == "idee":
        return "- Formuliere den Kern der Anwendung in 1-2 Sätzen.\n"
    return ""


def abstrahieren_vollstaendig(oid: str) -> dict:
    """'Vollständig abstrahieren' (Konzept §18.9.5b): ganze Hierarchie aufbauen.

    Baut aus der untersten vorhandenen Ebene alle Zwischenebenen bis zur Wurzel:

        code → datenmodell + prozess → design → konzept → idee

    Auf jeder Stufe wird die neue Ebene **Parent ihrer Quellen** (Parent-Wechsel,
    nicht Geschwister) und erhält `abstrahiert_von` plus `ersetzt`-Links
    (§18.9.3). Ist das Ausgangsobjekt selbst schon eine dieser Ebenen (z.B. ein
    design), wird es als diese Ebene behandelt und nur darüber weiter abstrahiert.
    Ist es bereits die idee-Wurzel, wird sie genutzt statt eine zweite anzulegen.

    Jeder KI-Schritt wird einzeln protokolliert; ein fehlgeschlagener Schritt
    bricht den Lauf NICHT ab (Teil-Ergebnis + `warnungen`) — nur ein unbekanntes
    Objekt wirft `ObjektNichtGefunden` (→ HTTP 404).

    Rückgabe: {objekt, wurzel_id, hierarchie, schritte, erzeugte_typen, ebenen,
    garantie, fehlende_ebenen, warnungen, uebernommen}
    """
    obj = storage.lade_objekt(oid)      # wirft ObjektNichtGefunden (→ 404)
    start_typ = obj["type"]
    vorhanden = _untere_ebenen(oid)
    schritte: list[dict] = []
    warnungen: list[str] = []
    uebernommen: list[dict] = []

    def _ergebnis_vermerken(nr: int, ziel_typ: str, quell_ids: list[str],
                            erg: dict) -> dict | None:
        neu = (erg.get("erzeugt") or [None])[0]
        schritte.append({
            "schritt": nr, "abstraktion_typ": ziel_typ, "quellen": quell_ids,
            "erzeugt": erg.get("erzeugt"), "modell": erg.get("modell"),
            "fehler": erg.get("fehler"),
        })
        if neu is None:
            warnungen.append(f"Schritt {nr} ({ziel_typ}): "
                             f"{erg.get('fehler') or 'kein Objekt erzeugt'}")
        return neu

    def _gruppe(nr: int, ziel_typ: str, quell_ids: list[str]) -> dict | None:
        """Eine Ebene per KI bilden; LLM-Fehler werden zur Warnung (§ s.o.)."""
        if not quell_ids:
            return None
        try:
            erg = abstrahiere_gruppe(quell_ids, ziel_typ, kontext_oid=oid)
        except LLMFehler as e:
            schritte.append({"schritt": nr, "abstraktion_typ": ziel_typ,
                             "quellen": quell_ids, "erzeugt": None,
                             "fehler": str(e)})
            warnungen.append(f"Schritt {nr} ({ziel_typ}): {e}")
            return None
        return _ergebnis_vermerken(nr, ziel_typ, quell_ids, erg)

    def _ebene_uebernehmen(nr: int, ebene: str, liste: list[dict]) -> dict | None:
        """Bestehende Objekte einer Ebene nutzen statt eine neue zu erzeugen."""
        if not liste:
            return None
        if len(liste) > 1:
            return _gruppe(nr, ebene, [o["id"] for o in liste])
        uebernommen.append({"ebene": ebene, "objekt": liste[0]["id"],
                            "grund": "Ebene bereits vorhanden"})
        return liste[0]

    def _quellen(*listen: list) -> list[dict]:
        """Quell-Objekte für die nächste Stufe sammeln (dedupliziert, ohne oid)."""
        out: list[dict] = []
        gesehen = {oid}
        for liste in listen:
            for o in liste:
                if o and o["id"] not in gesehen:
                    gesehen.add(o["id"])
                    out.append(o)
        return out

    # ------------------------------------------------ Schritt 1: code →
    # datenmodell (Schema-Objekte) UND prozess (Logik-Objekte) — bewusst zwei
    # getrennte Aufrufe, damit beide Zwischenebenen entstehen (§18.9.5b).
    codes = list(vorhanden["code"])
    if start_typ == "code":
        codes.append(obj)          # eine einzelne code-Datei als Ausgangspunkt
    dm_obj = pr_obj = None
    if start_typ not in ("datenmodell", "prozess") and codes:
        schema = [c for c in codes if _code_klasse(c) == "schema"]
        logik = [c for c in codes if _code_klasse(c) != "schema"]
        if schema:
            dm_obj = _gruppe(1, "datenmodell", [c["id"] for c in schema])
        if logik:
            pr_obj = _gruppe(1, "prozess", [c["id"] for c in logik])

    zwischen = _quellen([dm_obj, pr_obj], vorhanden["datenmodell"],
                        vorhanden["prozess"])

    # ------------------------------------------------ Schritt 2: {datenmodell,
    # prozess} → design.
    design_obj = None
    if start_typ == "design":
        design_obj = obj
        uebernommen.append({"ebene": "design", "objekt": oid,
                            "grund": "Ausgangsobjekt ist die design-Ebene"})
    else:
        design_obj = (_gruppe(2, "design", [o["id"] for o in zwischen])
                      if zwischen
                      else _ebene_uebernehmen(2, "design", vorhanden["design"]))

    # ------------------------------------------------ Schritt 3: design → konzept
    konzept_obj = None
    if start_typ == "konzept":
        konzept_obj = obj
        uebernommen.append({"ebene": "konzept", "objekt": oid,
                            "grund": "Ausgangsobjekt ist die konzept-Ebene"})
    elif design_obj is not None:
        konzept_obj = _gruppe(3, "konzept", [design_obj["id"]])
    else:
        konzept_obj = _ebene_uebernehmen(3, "konzept", vorhanden["konzept"])

    # ------------------------------------------------ Schritt 4: konzept → idee
    # Die bestehende idee-Wurzel wird genutzt statt eine zweite anzulegen; das
    # konzept hängt danach direkt unter ihr (Parent-Wechsel auf die Wurzel).
    idee_id = None
    if start_typ == "idee":
        idee_id = oid
        if konzept_obj is not None and konzept_obj["id"] != oid \
                and konzept_obj.get("parent") != oid:
            storage.update_objekt(konzept_obj["id"], {"parent": oid}, user="ki")
            schritte.append({"schritt": 4, "abstraktion_typ": "idee",
                             "quellen": [konzept_obj["id"]],
                             "erzeugt": [obj], "modell": None, "fehler": None,
                             "info": "bestehende idee-Wurzel genutzt"})
    elif konzept_obj is not None and konzept_obj["id"] != oid:
        neue_idee = _gruppe(4, "idee", [konzept_obj["id"]])
        if neue_idee is not None:
            idee_id = neue_idee["id"]

    # ------------------------------------------------ Ergebnis-Garantie prüfen
    # (§18.9.5b) idee → konzept → design → datenmodell/prozess → code.
    wurzel_id = idee_id or oid
    uebersicht = _hierarchie_uebersicht(wurzel_id)
    hat_zwischen = bool(uebersicht["datenmodell"] or uebersicht["prozess"])
    fehlend = [
        e for e in ("konzept", "design", "datenmodell", "prozess", "code")
        if not uebersicht[e]
        # datenmodell ODER prozess genügt als Zwischenebene
        and not (e in ("datenmodell", "prozess") and hat_zwischen)
    ]
    wurzel_obj = storage.lade_objekt(wurzel_id)
    return {
        "objekt": oid,
        "wurzel_id": wurzel_id,
        "wurzel_typ": wurzel_obj["type"],
        "hierarchie": "vollstaendig",
        "schritte": schritte,
        "erzeugte_typen": [s["abstraktion_typ"] for s in schritte
                           if s.get("erzeugt")],
        "ebenen": uebersicht,
        "garantie": not fehlend,
        "fehlende_ebenen": fehlend,
        "warnungen": warnungen,
        "uebernommen": uebernommen,
    }


# ------------------------------------------------------------- §18.22 Phase 7

# Drei Technologie-Stacks, die am Design-Knoten als Varianten angeboten werden
# (Konzept §18.21 Phase 7). Die Reihenfolge im Dict definiert, welche als
# empfohlen markiert wird: der erste Eintrag bekommt data.recommended=True,
# alle anderen False. Stack-Struktur wird in data.stack abgelegt, damit
# Verfeinerung/Code-Generierung darauf zugreifen können.
TRANSFORMATION_STACKS: list[dict] = [
    {
        "key": "python_fastapi_postgres_react",
        "titel": "Python + FastAPI + PostgreSQL + React",
        "stack": {
            "backend": "Python 3.13 + FastAPI",
            "datenbank": "PostgreSQL 16",
            "frontend": "React 18 + TypeScript + Vite",
            "orm": "SQLAlchemy 2",
            "tests": "pytest + Playwright",
        },
        "empfohlen": True,
        "begruendung": (
            "Breiter KI-Support, exzellente Type-Safety mit Pydantic, "
            "FastAPI liefert OpenAPI-Specs, PostgreSQL ist der Default "
            "für relationale Daten. React hat das größte Ökosystem."
        ),
    },
    {
        "key": "nodejs_express_mongodb_vue",
        "titel": "Node.js + Express + MongoDB + Vue.js",
        "stack": {
            "backend": "Node.js 22 + Express",
            "datenbank": "MongoDB 7",
            "frontend": "Vue 3 + TypeScript + Vite",
            "orm": "Mongoose",
            "tests": "vitest + Playwright",
        },
        "empfohlen": False,
        "begruendung": (
            "Dokumenten-DB passt weniger gut zu relationalen Access-Modellen; "
            "Vue ist solide, aber kleineres Ökosystem als React."
        ),
    },
    {
        "key": "csharp_aspnet_sqlserver_blazor",
        "titel": "C# + ASP.NET + SQL Server + Blazor",
        "stack": {
            "backend": "C# 12 + ASP.NET Core 8",
            "datenbank": "SQL Server 2022",
            "frontend": "Blazor Server",
            "orm": "Entity Framework Core",
            "tests": "xUnit + Playwright",
        },
        "empfohlen": False,
        "begruendung": (
            "Stark im Enterprise-Umfeld, höhere Lizenzkosten (SQL Server), "
            "geringerer durch KI-Generierung abgedeckter Code-Bestand."
        ),
    },
]


def transformiere_design(oid: str) -> dict:
    """Phase 7 (§18.21/§18.22): Technologie-Alternativen am Design-Knoten.

    Erzeugt 3 Kinder unter oid (Varianten-Modell §18.5b, Kartenstapel §10.1a):
      ★ Python + FastAPI + PostgreSQL + React    (data.recommended=True)
      • Node.js + Express + MongoDB + Vue.js     (data.recommended=False)
      • C# + ASP.NET + SQL Server + Blazor       (data.recommended=False)

    Jedes Kind trägt:
      - type="design"
      - data.variante_von = oid
      - data.recommended, data.begruendung
      - data.stack = {backend, datenbank, frontend, orm, tests}
      - data.transformation_von = {id, titel, typ} des Ausgangs-Designs

    Returns: {"objekt": oid, "varianten": [...], "modell": "statisch"}
    """
    quell_objekt = storage.lade_objekt(oid)

    varianten: list[dict] = []
    for stack in TRANSFORMATION_STACKS:
        beschreibung = (
            f"Transformation der bestehenden Anwendung "
            f"'{quell_objekt.get('title', '')}' auf {stack['titel']}. "
            f"{stack['begruendung']}"
        )
        kind = storage.neues_objekt(
            type_="design",
            title=stack["titel"][:120],
            parent=oid,
            beschreibung=beschreibung,
            data={
                "variante_von": oid,
                "recommended": stack["empfohlen"],
                "begruendung": stack["begruendung"],
                "stack": stack["stack"],
                "transformation_von": {
                    "id": oid,
                    "titel": quell_objekt.get("title", ""),
                    "typ": quell_objekt.get("type", ""),
                },
                "transformation_key": stack["key"],
            },
        )
        varianten.append(kind)

    storage.update_objekt(oid, {"status": "verfeinert"}, user="ki",
                          snapshot_action=snapshot_mod.AKTION_VERFEINERN)
    storage.mit_historie(oid, {
        "ts": 0, "user": "ki", "action": "transformieren",
        "field": "children", "old": None,
        "new": [k["id"] for k in varianten],
        "reason": "Technologie-Transformation (§18.22 Phase 7)"})

    return {
        "objekt": oid,
        "varianten": varianten,
        "modell": "statisch",  # Stacks sind statisch, kein LLM erforderlich
    }
