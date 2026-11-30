# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Abstrahieren (Konzept §18.9.1/§18.9.2).

Netzwerkfrei — der LLM-Call wird gemonkeypatcht, Storage läuft auf einem
Temp-Verzeichnis. Geprüft wird:
- die Abstraktions-Regeln (Kind-Typen -> Parent-Typ)
- dass die Kinder auf das neue Parent-Objekt umgehängt werden
- dass das Original als historischer Kontext erhalten bleibt (NICHT gelöscht)
- dass der `ersetzt`-Traceability-Link gesetzt wird (§18.9.3)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import generator, storage  # noqa: E402
from backend.generator import _ziel_typ_fuer_abstraktion, abstrahiere_objekt  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    return tmp_path


def _llm(monkeypatch, antwort: dict) -> dict:
    """chat_json des Generators fälschen und das model-Argument festhalten."""
    gesehen: dict = {}

    def fake(nachrichten, *args, **kwargs):
        gesehen["model"] = kwargs.get("model")
        gesehen["prompt"] = nachrichten[-1]["content"]
        return antwort

    monkeypatch.setattr(generator, "chat_json", fake)
    return gesehen


# ------------------------------------------------- Abstraktions-Regeln (§18.9.1)

def test_code_wird_datenmodell():
    assert _ziel_typ_fuer_abstraktion({"code"}) == "datenmodell"


def test_datenmodell_und_prozess_werden_design():
    assert _ziel_typ_fuer_abstraktion({"datenmodell", "prozess"}) == "design"


def test_design_wird_konzept():
    assert _ziel_typ_fuer_abstraktion({"design"}) == "konzept"


def test_konzept_wird_idee():
    assert _ziel_typ_fuer_abstraktion({"konzept"}) == "idee"


def test_prozess_wird_konzept():
    assert _ziel_typ_fuer_abstraktion({"prozess"}) == "konzept"


def test_gemischte_menge_nimmt_unterste_ebene():
    """Bei gemischten Kindern gewinnt die spezifischste (unterste) Ebene."""
    # code ist die unterste Ebene -> datenmodell
    assert _ziel_typ_fuer_abstraktion({"code", "modul"}) == "datenmodell"
    # prozess ist spezifischer als design -> konzept (nicht konzept via design)
    assert _ziel_typ_fuer_abstraktion({"prozess", "design"}) == "konzept"


def test_leere_menge_und_unbekannter_typ_sind_neutral():
    assert _ziel_typ_fuer_abstraktion(set()) == "attribut"
    assert _ziel_typ_fuer_abstraktion({"attribut"}) == "attribut"


def test_abstraktions_tabelle_deckt_die_konzept_regeln():
    """Die Regeln aus §18.9.1 müssen in der Tabelle stehen."""
    assert generator.ABSTRAKTION_ZIELE["code"] == "datenmodell"
    assert generator.ABSTRAKTION_ZIELE["prozess"] == "konzept"
    assert generator.ABSTRAKTION_ZIELE["design"] == "konzept"
    assert generator.ABSTRAKTION_ZIELE["konzept"] == "idee"


# ------------------------------------------------------- abstrahiere_objekt

def test_ohne_kinder_gibt_fehler_statt_exception(temp_dir):
    idee = storage.neues_objekt("idee", "Leere Idee")
    ergebnis = abstrahiere_objekt(idee["id"])
    assert ergebnis["erzeugt"] is None
    assert "keine Kinder" in ergebnis["fehler"]


def test_unbekanntes_objekt_wirft(temp_dir):
    with pytest.raises(storage.ObjektNichtGefunden):
        abstrahiere_objekt("gibts-nicht-123")


def test_erstellt_parent_und_haengt_kinder_um(temp_dir, monkeypatch):
    """Kern-Workflow: code-Kinder -> datenmodell-Parent (§18.9.1).

    Abstrahiert wird ein Objekt MITTEN im Baum (design unter der Idee):
    das neue Objekt wird Geschwister des abgeleiteten Objekts, also ebenfalls
    Kind der Idee.
    """
    idee = storage.neues_objekt("idee", "Reverse-Eng-Test")
    design = storage.neues_objekt("design", "Alt-Architektur", parent=idee["id"])
    c1 = storage.neues_objekt("code", "modBerechnung.bas", parent=design["id"],
                              beschreibung="VBA-Modul Kreditberechnung")
    c2 = storage.neues_objekt("code", "modAusgabe.bas", parent=design["id"],
                              beschreibung="VBA-Modul Ausgabe")

    gesehen = _llm(monkeypatch, {
        "type": "datenmodell",
        "title": "Kreditdaten-Schema",
        "beschreibung": "Abstrahiertes Schema aus zwei VBA-Modulen.",
        "data": {"entitaeten": ["Kredit", "Kunde"]},
    })

    ergebnis = abstrahiere_objekt(design["id"])
    assert ergebnis["abstraktion_typ"] == "datenmodell"
    assert len(ergebnis["erzeugt"]) == 1

    neu = ergebnis["erzeugt"][0]
    assert neu["type"] == "datenmodell"
    assert neu["title"] == "Kreditdaten-Schema"
    # Neues Objekt hängt am selben Parent wie das abgeleitete Objekt (Idee)
    assert neu["parent"] == idee["id"]
    # Traceability im data-Feld (§18.9.3)
    assert neu["data"]["abstrahiert_von"] == design["id"]

    # Kinder sind jetzt beim neuen Parent — und nicht mehr beim alten Objekt
    for kid_id in (c1["id"], c2["id"]):
        assert storage.lade_objekt(kid_id)["parent"] == neu["id"]
    assert set(storage.lade_objekt(neu["id"])["children"]) == {c1["id"], c2["id"]}
    assert storage.lade_objekt(design["id"])["children"] == []
    # Die Idee führt jetzt beide: das abgeleitete Original und das Neue
    assert set(storage.lade_objekt(idee["id"])["children"]) == {
        design["id"], neu["id"]}

    # Altes Objekt bleibt im Baum erhalten (historischer Kontext)
    assert storage.lade_objekt(design["id"])["status"] == "verfeinert"

    # Historie protokolliert die Abstraktion
    aktionen = [h.get("action") for h in storage.historie_lesen(design["id"])]
    assert "abstrahieren" in aktionen

    # Prompt enthält den abgeleiteten Ziel-Typ
    assert "datenmodell" in gesehen["prompt"]


def test_traceability_link_ersetzt_original(temp_dir, monkeypatch):
    """§18.9.3: das neue Objekt verweist per 'ersetzt' auf das Original."""
    idee = storage.neues_objekt("idee", "Traceability-Test")
    storage.neues_objekt("code", "alt.bas", parent=idee["id"])
    _llm(monkeypatch, {"type": "datenmodell", "title": "Schema",
                       "beschreibung": "x", "data": {}})

    neu = abstrahiere_objekt(idee["id"])["erzeugt"][0]
    links = storage.links_lesen(neu["id"], typ="ersetzt")
    assert len(links) == 1
    assert links[0]["ziel_id"] == idee["id"]
    assert links[0]["typ"] == "ersetzt"


def test_abstraktion_auf_wurzel_erzeugt_neue_wurzel(temp_dir, monkeypatch):
    """Ohne Parent wird das neue Objekt selbst zur Wurzel (parent=None).

    Der 'Halter' ist ein modul-Knoten ohne Parent, seine Kinder sind code —
    die Abstraktion (modul + code) ergibt datenmodell und wird zur neuen Wurzel.
    """
    halt = storage.neues_objekt("modul", "Halter")
    objs = [storage.neues_objekt("code", f"c{i}", parent=halt["id"])
            for i in range(2)]
    _llm(monkeypatch, {"type": "datenmodell", "title": "Schema",
                       "beschreibung": "b", "data": {}})

    neu = abstrahiere_objekt(halt["id"])["erzeugt"][0]
    assert neu["type"] == "datenmodell"   # code (unterste Ebene) -> datenmodell
    # 'Halter' hatte selbst keinen Parent — das Neue wird zur Wurzel
    assert storage.lade_objekt(neu["id"])["parent"] is None
    # Die Kinder hängen am neuen Objekt
    assert set(storage.lade_objekt(neu["id"])["children"]) == {
        o["id"] for o in objs}


def test_routing_technisch_bei_technischem_ziel(temp_dir, monkeypatch):
    """§18.8: gleiche Routing-Logik wie die Verfeinerung."""
    from backend import config
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN", "fachlich-modell")
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN_TECHNISCH", "technik-modell")

    idee = storage.neues_objekt("idee", "Routing-Test")
    storage.neues_objekt("code", "c.py", parent=idee["id"])
    gesehen = _llm(monkeypatch, {"type": "datenmodell", "title": "DM",
                                 "beschreibung": "", "data": {}})

    ergebnis = abstrahiere_objekt(idee["id"])
    # datenmodell ist ein technischer Typ -> Technik-Modell
    assert gesehen["model"] == "technik-modell"
    assert ergebnis["modell"] == "technik-modell"


def test_routing_fachlich_bei_fachlichem_ziel(temp_dir, monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN", "fachlich-modell")
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN_TECHNISCH", "technik-modell")

    idee = storage.neues_objekt("idee", "Routing-Test 2")
    storage.neues_objekt("konzept", "K", parent=idee["id"])
    gesehen = _llm(monkeypatch, {"type": "idee", "title": "Kernidee",
                                 "beschreibung": "", "data": {}})

    abstrahiere_objekt(idee["id"])
    # idee ist fachlich -> fachliches Modell
    assert gesehen["model"] == "fachlich-modell"


def test_llm_data_feld_wird_nicht_zerstoert(temp_dir, monkeypatch):
    """Das data-Feld des LLM bleibt erhalten, wird nur um Traceability ergänzt."""
    idee = storage.neues_objekt("idee", "Data-Test")
    storage.neues_objekt("code", "c.py", parent=idee["id"])
    _llm(monkeypatch, {"type": "datenmodell", "title": "DM", "beschreibung": "",
                       "data": {"entitaeten": ["Kunde"], "beziehungen": ["1:n"]}})

    neu = abstrahiere_objekt(idee["id"])["erzeugt"][0]
    assert neu["data"]["entitaeten"] == ["Kunde"]
    assert neu["data"]["beziehungen"] == ["1:n"]
    assert neu["data"]["abstrahiert_von"] == idee["id"]


def test_llm_antwort_ohne_data_ist_kein_fehler(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Ohne-Data")
    storage.neues_objekt("code", "c.py", parent=idee["id"])
    _llm(monkeypatch, {"type": "datenmodell", "title": "Nur Titel",
                       "beschreibung": "b"})

    neu = abstrahiere_objekt(idee["id"])["erzeugt"][0]
    assert neu["title"] == "Nur Titel"
    assert neu["data"]["abstrahiert_von"] == idee["id"]


def test_fehlende_kinder_werden_uebersprungen(temp_dir, monkeypatch):
    """Ein verwaister Kind-Verweis darf die Abstraktion nicht abbrechen."""
    idee = storage.neues_objekt("idee", "Verwaist")
    gut = storage.neues_objekt("code", "ok.py", parent=idee["id"])
    # Kind-Verweis auf ein nicht existierendes Objekt schmuggeln
    obj = storage.lade_objekt(idee["id"])
    obj["children"].append("code-weg")
    storage._schreibe_json(storage.OBJEKTE_DIR / idee["id"] / "objekt.json", obj)

    _llm(monkeypatch, {"type": "datenmodell", "title": "DM",
                       "beschreibung": "", "data": {}})
    neu = abstrahiere_objekt(idee["id"])["erzeugt"][0]
    assert storage.lade_objekt(gut["id"])["parent"] == neu["id"]


def test_ziel_typ_nie_ausserhalb_der_typen(temp_dir, monkeypatch):
    """Der abgeleitete Ziel-Typ muss ein gültiger Objekt-Typ sein."""
    from backend.models import TYPEN
    for typen in ({"code"}, {"code", "modul"}, {"modul"}, {"datenmodell"},
                  {"prozess"}, {"design"}, {"konzept"}, {"attribut"}, {"test"},
                  {"entscheidungstabelle"}, set()):
        assert _ziel_typ_fuer_abstraktion(typen) in TYPEN, typen
