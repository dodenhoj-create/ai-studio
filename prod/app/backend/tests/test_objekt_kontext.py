# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für den Objekt-Chat-Kontext (Konzept §4).

§4 verlangt, dass der KI im Objekt-Chat neben dem Objekt selbst auch die
**übergeordneten** und die **abhängigen** Objekte mitgegeben werden. Bis hierhin
lieferte `objekt_kontext()` nur die Vorfahren-Kette nach oben — Fragen wie
"gibt es Entscheidungstabellen?" oder "was fehlt diesem Prozess noch?" waren
damit nicht beantwortbar.

Geprüft wird der erweiterte Kontext-Block:

- `[FOKUS]` = das Objekt selbst, mit vollen Daten
- `[Parent]`/`[Grandparent]`/... = Vorfahren-Kette (nur Typ/Titel/Status)
- `[Kinder]`/`[Enkel]` = 2 Ebenen nach unten, Entscheidungstabellen mit
  Regel-Anzahl, Code-Objekte mit Sprache (nie mit Code-Inhalt)
- `[Geschwister]` = gleicher Parent, inkl. recommended/nicht recommended
- `[Geerbte Attribute der Idee]` = Attribute der Wurzel (§11.2)
- Deckelungen (30 Nachfolger, 20 Geschwister) mit "... und N weitere"

Netzwerkfrei: es wird nur `generator.objekt_kontext` geprüft, kein LLM.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import generator, storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage auf Temp-Verzeichnis umbiegen."""
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def _kinder(oid):
    return [o for o in storage.alle_objekte() if o.get("parent") == oid]


# --------------------------------------------------------------- Grundgerüst

def test_fokus_zeigt_objekt_mit_vollen_daten(temp_dir):
    """Das Fokus-Objekt steht als [FOKUS] mit Beschreibung und Daten drin."""
    idee = storage.neues_objekt("idee", "Wiki", beschreibung="Doku-Wiki")
    prozess = storage.neues_objekt(
        "prozess", "Kreditantrag bearbeiten", parent=idee["id"],
        beschreibung="1) Daten 2) Prüfen 3) Entscheiden",
        data={"eingabefelder": ["alter", "einkommen"]})

    kontext = generator.objekt_kontext(prozess["id"])

    assert "[FOKUS] Typ: prozess | Titel: Kreditantrag bearbeiten" in kontext
    assert "[FOKUS] Typ: prozess" in kontext and "Status: entwurf" in kontext
    assert "1) Daten 2) Prüfen 3) Entscheiden" in kontext
    assert '"eingabefelder"' in kontext


def test_vorfahren_kette_mit_labels(temp_dir):
    """Vorfahren stehen als Parent/Grandparent — ohne deren volle Daten."""
    idee = storage.neues_objekt("idee", "KI-Entwicklung")
    konzept = storage.neues_objekt("konzept", "Objekt-Hierarchie",
                                   parent=idee["id"],
                                   data={"grosses": "datenfeld"})
    prozess = storage.neues_objekt("prozess", "Kreditantrag bearbeiten",
                                   parent=konzept["id"])

    kontext = generator.objekt_kontext(prozess["id"])

    assert "[Parent] Typ: konzept | Titel: Objekt-Hierarchie" in kontext
    assert "[Grandparent] Typ: idee | Titel: KI-Entwicklung" in kontext
    # Der Vorfahre trägt nur Typ/Titel/Status — sein Datenfeld bleibt draußen
    assert '"grosses"' not in kontext


def test_leere_kette_liefert_leeren_block(monkeypatch):
    """Unbekanntes Objekt: `pfad_nach_oben` bricht ab — kein Kontext, kein Crash."""
    assert generator.objekt_kontext("gibts-nicht") == ""


# ------------------------------------------------------- Kinder + Enkel (§4)

def test_kinder_und_enkel_sichtbar(temp_dir):
    """Kinder UND Enkel (2 Ebenen nach unten) stehen im Kontext."""
    idee = storage.neues_objekt("idee", "Kreditvergabe-App")
    prozess = storage.neues_objekt("prozess", "Kreditantrag bearbeiten",
                                   parent=idee["id"])
    modul = storage.neues_objekt("modul", "Scoring-Modul",
                                 parent=prozess["id"])
    code = storage.neues_objekt("code", "scoring.py", parent=modul["id"],
                                data={"sprache": "python",
                                      "code": "def score(): ..."})

    kontext = generator.objekt_kontext(prozess["id"])

    assert "[Kinder] (1)" in kontext
    assert f"- [Kind] {modul['id']}: Scoring-Modul [entwurf]" in kontext
    assert "[Enkel] (1)" in kontext
    assert f"- [Enkel] {code['id']}: scoring.py (python) [entwurf]" in kontext
    assert f"(Kind von {modul['id']})" in kontext


def test_entscheidungstabelle_nur_regel_anzahl(temp_dir):
    """ET-Kinder erscheinen mit Regel-Anzahl — aber ohne die vollen Regeln."""
    idee = storage.neues_objekt("idee", "Kreditvergabe-App")
    prozess = storage.neues_objekt("prozess", "Kreditantrag bearbeiten",
                                   parent=idee["id"])
    # Zeilenweise Form (KI-generiert, §18.3)
    storage.neues_objekt(
        "entscheidungstabelle", "Kreditentscheidung", parent=prozess["id"],
        data={"regeln": [{"id": f"R{i}", "bedingungen": {"alter": ">= 21"},
                          "aktionen": {"entscheidung": "Zusage"}}
                         for i in range(1, 5)]})
    # Spaltenweise Form (Editor, §18.3)
    storage.neues_objekt(
        "entscheidungstabelle", "Adresspruefung", parent=prozess["id"],
        data={"bedingungen": [{"name": "plz", "spalten": ["*", "*", "*"]}],
              "aktionen": [{"name": "ergebnis", "spalten": ["ok", "ok", "ok"]}]})

    kontext = generator.objekt_kontext(prozess["id"])

    assert "[Kinder] (2)" in kontext
    assert "Kreditentscheidung (4 Regeln)" in kontext
    assert "Adresspruefung (3 Regeln)" in kontext
    # Kein Regel-Body im Prompt (Budget!)
    assert '"bedingungen": {"alter"' not in kontext


def test_code_ohne_inhalt_nur_sprache(temp_dir):
    """Code-Objekte: nur Titel + Sprache — der Code-Inhalt bleibt draußen."""
    idee = storage.neues_objekt("idee", "Wiki")
    modul = storage.neues_objekt("modul", "Such-Engine", parent=idee["id"])
    storage.neues_objekt("code", "suche.py", parent=modul["id"],
                         data={"sprache": "python",
                               "code": "GEHEIMER_CODE_SENTINEL"})

    kontext = generator.objekt_kontext(idee["id"])

    assert "suche.py (python)" in kontext
    assert "GEHEIMER_CODE_SENTINEL" not in kontext


# ------------------------------------------------------------ Geschwister

def test_geschwister_mit_empfehlungsmarker(temp_dir):
    """Geschwister = gleicher Parent, recommended/nicht recommended sichtbar."""
    idee = storage.neues_objekt("idee", "Wiki")
    empfohlen = storage.neues_objekt(
        "design", "FastAPI + React-Flow", parent=idee["id"],
        data={"recommended": True, "begruendung": "passt"})
    alternativ = storage.neues_objekt(
        "design", "Django", parent=idee["id"],
        data={"recommended": False, "begruendung": "zu komplex"})

    kontext = generator.objekt_kontext(empfohlen["id"])

    assert "[Geschwister] (1)" in kontext
    assert (f"- [Geschwister] {alternativ['id']}: Django (nicht recommended) "
            f"[entwurf]") in kontext
    # Das Fokus-Objekt listet sich nicht selbst als Geschwister auf
    geschwister_block = kontext.split("[Geschwister]")[1]
    assert "FastAPI + React-Flow" not in geschwister_block


def test_geschwister_beim_wurzelobjekt_sind_die_anderen_wurzeln(temp_dir):
    """Wurzel-Objekt (parent=None): Geschwister sind die anderen Projekte."""
    a = storage.neues_objekt("idee", "Projekt A")
    b = storage.neues_objekt("idee", "Projekt B")

    kontext = generator.objekt_kontext(a["id"])

    assert "[Geschwister] (1)" in kontext
    assert f"- [Geschwister] {b['id']}: Projekt B" in kontext


# ---------------------------------------------------------- Geerbte Attribute

def test_geerbte_attribute_der_wurzel(temp_dir):
    """Attribute auf Wurzel-Ebene gelten für alle Nachfahren (§11.2)."""
    idee = storage.neues_objekt("idee", "Kreditvergabe-App")
    storage.neues_objekt("attribut", "Compliance", parent=idee["id"],
                         beschreibung="nachvollziehbar begründen")
    prozess = storage.neues_objekt("prozess", "Kreditantrag bearbeiten",
                                   parent=idee["id"])

    kontext = generator.objekt_kontext(prozess["id"])

    assert "[Geerbte Attribute der Idee — müssen eingehalten werden]" in kontext
    assert "Compliance: nachvollziehbar begründen" in kontext
    # Das Attribut ist Kind der Idee und taucht zusätzlich als Geschwister auf
    assert "[Geschwister] (1)" in kontext


# --------------------------------------------------------------- Deckelung

def test_nachfolger_gedeckelt_mit_rest_hinweis(temp_dir):
    """Mehr als 30 Kinder+Enkel: nur 30 Zeilen plus "... und N weitere"."""
    idee = storage.neues_objekt("idee", "Wurzel")
    fokus = storage.neues_objekt("konzept", "Fokus", parent=idee["id"])
    for i in range(6):                       # 6 Kinder
        kind = storage.neues_objekt("prozess", f"Prozess {i}",
                                    parent=fokus["id"])
        for j in range(6):                   # 6 Enkel je Kind = 36
            storage.neues_objekt("entscheidungstabelle",
                                 f"ET {i}-{j}", parent=kind["id"])

    kontext = generator.objekt_kontext(fokus["id"])

    # 6 Kinder + 24 Enkel = 30 gezeigt, 12 Rest
    assert "[Kinder] (6)" in kontext
    assert "[Enkel] (24)" in kontext
    assert "… und 12 weitere" in kontext


def test_geschwister_gedeckelt_mit_rest_hinweis(temp_dir):
    """Mehr als 20 Geschwister: 20 Zeilen plus "... und N weitere"."""
    idee = storage.neues_objekt("idee", "Wurzel")
    for i in range(25):
        storage.neues_objekt("prozess", f"Schritt {i}", parent=idee["id"])
    fokus = _kinder(idee["id"])[0]

    kontext = generator.objekt_kontext(fokus["id"])

    assert "[Geschwister] (20)" in kontext
    assert "… und 4 weitere" in kontext


# ------------------------------------------------ Verwandter ohne Kinder (§4)

def test_blatt_objekt_ohne_kinder_markiert_fehlende_verfeinerung(temp_dir):
    """Blatt ohne Kinder: Sektion sagt explizit, dass Verfeinerung aussteht."""
    idee = storage.neues_objekt("idee", "Wiki")
    prozess = storage.neues_objekt("prozess", "Seite anlegen",
                                   parent=idee["id"])

    kontext = generator.objekt_kontext(prozess["id"])

    assert "[Kinder] (0) — noch keine Kind-Objekte" in kontext
    assert "[Enkel] (0)" in kontext
    # Der Parent-Kontext bleibt verfügbar (Basis für "was fehlt?"-Antworten)
    assert "[Parent] Typ: idee | Titel: Wiki" in kontext
