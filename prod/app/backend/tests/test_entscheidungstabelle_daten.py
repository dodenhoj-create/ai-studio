# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Entscheidungstabellen kommen mit gefüllten `data` (Konzept §3.5).

Zwei Fehlerbilder werden abgedeckt:

1. **Leere Hülle**: `verfeinere_objekt` legte ET-Kinder mit `data={}` an. Der
   Prompt verlangt jetzt das vollständige Regelschema und ein Normalisierer
   bringt die Modell-Antwort auf das Format von Editor und Code-Generator.
2. **Format-Drift**: Modelle liefern Regeln spaltenweise (`spalten`-Arrays),
   flach (Regel-Dict ohne bedingungen/aktionen) oder mit Bedingungen/Aktionen
   als reine Strings. Alle Formen müssen als brauchbare Tabelle ankommen.

Netzwerkfrei: `chat_json` wird gemonkeypatcht, Storage läuft auf einem
Temp-Verzeichnis.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import generator, storage  # noqa: E402
from backend.generator import (_et_data_normalisieren,  # noqa: E402
                               verfeinere_objekt, verfeinern_vollstaendig)


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def _llm_kinder(monkeypatch, kinder: list[dict], gesehen: list | None = None):
    """chat_json so fälschen, dass die Verfeinerung genau diese Kinder liefert.

    Default Blueprint (§18.12): die Wurzel-Idee wird VOR der Verfeinerung auf
    eine Open-Source-Lösung geprüft — der Check-Aufruf wird neutral mit 'novel'
    beantwortet und nicht protokolliert.
    """
    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        if "Erlaubte Kind-Typen" not in prompt:
            return {"blueprint_match": "novel", "loesung": "",
                    "begruendung": "novel"}
        if gesehen is not None:
            gesehen.append(prompt)
        return {"kinder": kinder}
    monkeypatch.setattr(generator, "chat_json", fake)


def _kinder_von(oid: str) -> list[dict]:
    return [storage.lade_objekt(k) for k in
            (storage.lade_objekt(oid).get("children") or [])]


# --------------------------------------------------- Normalisierung (Format-Drift)

def test_zeilenweise_regeln_bleiben_erhalten():
    """Der Normalfall (genau das Schema aus dem Prompt) geht unverändert durch."""
    data = {
        "bedingungen": [{"name": "alter", "werte": ["< 21", ">= 21"]},
                        {"name": "bonitaet", "werte": ["gut", "schlecht"]}],
        "aktionen": [{"name": "entscheidung", "werte": ["Zusage", "Absage"]}],
        "regeln": [{"id": "R1",
                    "bedingungen": {"alter": "< 21", "bonitaet": "gut"},
                    "aktionen": {"entscheidung": "Zusage"}},
                   {"id": "R2",
                    "bedingungen": {"alter": ">= 21", "bonitaet": "schlecht"},
                    "aktionen": {"entscheidung": "Absage"}}],
        "else_aktion": {"entscheidung": "Prüfung"},
    }
    erg = _et_data_normalisieren(data)
    assert erg["regeln"] == data["regeln"]
    assert erg["else_aktion"] == {"entscheidung": "Prüfung"}
    assert [b["name"] for b in erg["bedingungen"]] == ["alter", "bonitaet"]


def test_spaltenweise_regeln_werden_zu_zeilen():
    """`spalten`-Arrays (je Index eine Regel, '*' = egal) → zeilenweise Regeln."""
    data = {
        "bedingungen": [{"name": "alter", "spalten": ["< 21", ">= 21"]},
                        {"name": "bonitaet", "spalten": ["*", "schlecht"]}],
        "aktionen": [{"name": "entscheidung", "spalten": ["Absage", "Absage"]}],
        "sonstige_regel": {"entscheidung": "Zusage"},
    }
    erg = _et_data_normalisieren(data)
    assert len(erg["regeln"]) == 2
    assert erg["regeln"][0] == {"id": "R1", "bedingungen": {"alter": "< 21"},
                                "aktionen": {"entscheidung": "Absage"}}
    # "*" heißt "egal" und wird nicht als Bedingung geführt
    assert "bonitaet" not in erg["regeln"][0]["bedingungen"]
    assert erg["regeln"][1]["bedingungen"] == {"alter": ">= 21",
                                               "bonitaet": "schlecht"}
    assert erg["else_aktion"] == {"entscheidung": "Zusage"}
    assert [a["name"] for a in erg["aktionen"]] == ["entscheidung"]


def test_flache_regeln_werden_ueber_spaltennamen_verteilt():
    """Regel-Dict ohne bedingungen/aktionen: Schlüssel nach Spaltennamen trennen."""
    data = {
        "bedingungen": ["service", "externe_erreichbarkeit"],
        "aktionen": ["restart", "ports"],
        "regeln": [{"service": "traefik", "externe_erreichbarkeit": "ja",
                    "restart": "unless-stopped", "ports": ["80:80"]}],
    }
    erg = _et_data_normalisieren(data)
    assert erg["bedingungen"] == [{"name": "service", "werte": []},
                                  {"name": "externe_erreichbarkeit", "werte": []}]
    assert erg["regeln"][0]["bedingungen"] == {"service": "traefik",
                                               "externe_erreichbarkeit": "ja"}
    assert erg["regeln"][0]["aktionen"] == {"restart": "unless-stopped",
                                            "ports": ["80:80"]}


def test_leeres_data_bleibt_leer():
    """Nichts Brauchbares → {} — das Frontend zeigt dann die Warnung."""
    assert _et_data_normalisieren({}) == {}
    assert _et_data_normalisieren({"regeln": []}) == {}
    assert _et_data_normalisieren({"bedingungen": [], "aktionen": [],
                                   "regeln": []}) == {}
    # nur Freitext ohne jede Struktur
    assert _et_data_normalisieren({"notiz": "noch offen"}) == {}


# ------------------------------------------------ Verfeinerung (§10.1 / §3.5)

def test_prompt_verlangt_pflicht_daten_fuer_tabellen(temp_dir, monkeypatch):
    """Ein prozess (ET erlaubt) bekommt den Pflicht-Daten-Block in den Prompt."""
    prozess = storage.neues_objekt("prozess", "Kreditantrag")
    gesehen: list[str] = []
    _llm_kinder(monkeypatch, [], gesehen)

    verfeinere_objekt(prozess["id"])

    assert gesehen
    prompt = gesehen[0]
    assert "ENTSCHEIDUNGSTABELLE — PFLICHT-DATEN" in prompt
    assert "data.regeln" in prompt and "else_aktion" in prompt
    # das geforderte Schema benennt die Struktur der Regeln konkret
    assert '"bedingungen"' in prompt and '"aktionen"' in prompt


def test_prompt_ohne_tabellen_option_bleibt_schlank(temp_dir, monkeypatch):
    """Für einen Typ ohne ET-Kinder (idee) wird der Block nicht eingehängt."""
    idee = storage.neues_objekt("idee", "Irgendwas")
    gesehen: list[str] = []
    _llm_kinder(monkeypatch, [], gesehen)

    verfeinere_objekt(idee["id"])

    assert "ENTSCHEIDUNGSTABELLE — PFLICHT-DATEN" not in gesehen[0]
    assert "VARIANTEN-LOGIK" in gesehen[0]


def test_verfeinern_legt_tabelle_mit_regeln_an(temp_dir, monkeypatch):
    """Der Kern des Fixes: ET-Kind kommt NICHT mehr als leere Hülle an."""
    prozess = storage.neues_objekt("prozess", "Artikel prüfen")
    _llm_kinder(monkeypatch, [{
        "type": "entscheidungstabelle", "title": "Validierungsregeln",
        "beschreibung": "Prüft Artikelnummer, Bezeichnung und Preis.",
        "data": {
            "bedingungen": [{"name": "nummer_leer", "werte": ["ja", "nein"]},
                            {"name": "preis_negativ", "werte": ["ja", "nein"]}],
            "aktionen": [{"name": "ergebnis", "werte": ["fehler", "ok"]}],
            "regeln": [
                {"id": "R1", "bedingungen": {"nummer_leer": "ja"},
                 "aktionen": {"ergebnis": "fehler"}},
                {"id": "R2", "bedingungen": {"nummer_leer": "nein",
                                             "preis_negativ": "ja"},
                 "aktionen": {"ergebnis": "fehler"}},
            ],
            "else_aktion": {"ergebnis": "ok"},
        },
    }])

    verfeinere_objekt(prozess["id"])

    et = _kinder_von(prozess["id"])[0]
    assert et["type"] == "entscheidungstabelle"
    assert et["data"]["regeln"], "die Tabelle darf nicht leer sein"
    assert len(et["data"]["regeln"]) == 2
    assert et["data"]["else_aktion"] == {"ergebnis": "ok"}
    # genau das Format, das der Editor (Tab "Daten (JSON)") erwartet
    assert set(et["data"]) >= {"bedingungen", "aktionen", "regeln", "else_aktion"}
    assert set(et["data"]["regeln"][0]) == {"id", "bedingungen", "aktionen"}


def test_verfeinern_normalisiert_abweichende_modell_form(temp_dir, monkeypatch):
    """Auch eine spaltenweise Modell-Antwort landet als brauchbare Tabelle."""
    prozess = storage.neues_objekt("prozess", "Freigabe")
    _llm_kinder(monkeypatch, [{
        "type": "entscheidungstabelle", "title": "Freigabe-Regeln",
        "data": {
            "bedingungen": [{"name": "betrag", "spalten": ["< 100", ">= 100"]}],
            "aktionen": [{"name": "freigabe", "spalten": ["auto", "manuell"]}],
        },
    }])

    verfeinere_objekt(prozess["id"])

    et = _kinder_von(prozess["id"])[0]
    assert [r["aktionen"]["freigabe"] for r in et["data"]["regeln"]] == \
        ["auto", "manuell"]
    assert et["data"]["else_aktion"] == {}


def test_leere_tabellen_antwort_erzeugt_warnung_wuerdige_daten(
        temp_dir, monkeypatch):
    """Liefert das Modell nichts, bleibt data leer ({} = Warnung im UI)."""
    prozess = storage.neues_objekt("prozess", "Ohne Struktur")
    _llm_kinder(monkeypatch, [{"type": "entscheidungstabelle",
                               "title": "Noch offen", "data": {}}])

    verfeinere_objekt(prozess["id"])

    et = _kinder_von(prozess["id"])[0]
    # ET-Validator fügt validation_warnings: [] hinzu (§18.16), data selbst bleibt leer
    assert {k: v for k, v in et["data"].items()
            if k != "validation_warnings"} == {}


def test_varianten_daten_bleiben_erhalten(temp_dir, monkeypatch):
    """recommended/begruendung (§10.1a) dürfen die Normalisierung nicht verlieren."""
    prozess = storage.neues_objekt("prozess", "Varianten")
    _llm_kinder(monkeypatch, [
        {"type": "entscheidungstabelle", "title": "Fachlich",
         "data": {"recommended": True, "begruendung": "passt",
                  "bedingungen": ["a"], "aktionen": ["b"],
                  "regeln": [{"a": "1", "b": "2"}]}},
        {"type": "entscheidungstabelle", "title": "Technisch",
         "data": {"recommended": False, "begruendung": "zu komplex"}},
    ])

    verfeinere_objekt(prozess["id"])

    kinder = _kinder_von(prozess["id"])
    assert kinder[0]["data"]["recommended"] is True
    assert kinder[0]["data"]["regeln"], "Variante mit Regeln bleibt gefüllt"
    assert kinder[0]["data"]["begruendung"] == "passt"
    # Variante ohne Regeln: kein leeres Tabellenschema erfunden, aber der
    # Marker bleibt — sonst würde §10.1a die Alternative nicht mehr erkennen.
    # validation_warnings (§18.16) wird vom ET-Validator hinzugefügt.
    _data1 = {k: v for k, v in kinder[1]["data"].items()
              if k != "validation_warnings"}
    assert _data1 == {"recommended": False,
                      "begruendung": "zu komplex"}
    assert "regeln" not in _data1


def test_generierte_tabelle_ist_ueber_vollstaendig_verfeinern_gefüllt(
        temp_dir, monkeypatch):
    """Ende-zu-Ende über §10.1a: prozess → ET mit Regeln → generator läuft."""
    prozess = storage.neues_objekt("prozess", "Bestandsprüfung")

    plan = {
        "prozess": [{"type": "entscheidungstabelle", "title": "Bestandsregeln",
                     "data": {
                         "bedingungen": [{"name": "bestand", "werte": ["< 0", ">= 0"]}],
                         "aktionen": [{"name": "hinweis", "werte": ["fehler", "ok"]}],
                         "regeln": [{"id": "R1", "bedingungen": {"bestand": "< 0"},
                                     "aktionen": {"hinweis": "fehler"}}],
                         "else_aktion": {"hinweis": "ok"},
                     }}],
        "entscheidungstabelle": [],
    }

    def fake(nachrichten, *args, **kwargs):
        typ = nachrichten[-1]["content"].split("vom Typ '")[1].split("'")[0]
        return {"kinder": [json.loads(json.dumps(k)) for k in plan.get(typ, [])]}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = verfeinern_vollstaendig(prozess["id"])

    assert erg["ebenen"]["entscheidungstabelle"]
    et = storage.lade_objekt(erg["ebenen"]["entscheidungstabelle"][0])
    assert et["data"]["regeln"], "ET aus dem vollständigen Lauf ist gefüllt"

    # Der deterministische Tabellen-Fallback übersetzt sie wirklich in Code
    code = generator._tabelle_fallback_code(et)
    assert "def entscheide" in code
    assert "# Regel R1" in code
    assert "bestand" in code

    # ... und 1 Regel = 1 Testfall (§16.1), deterministisch aus denselben Daten
    tests = generator.generiere_tests_aus_tabelle(et["id"])
    assert tests["anzahl_tests"] == len(et["data"]["regeln"]) == 1
    assert "test_regel_r1" in Path(tests["pfad"]).read_text(encoding="utf-8")
