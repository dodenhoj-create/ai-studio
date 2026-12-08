# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Vollständige Verfeinerung (Konzept §10.1a).

Gegenstück zu `test_abstrahieren_vollstaendig.py` — hier läuft die Hierarchie
von OBEN nach UNTEN. Geprüft wird die AKTUALISIERTE Fassung des Konzepts:

    idee → konzept + design → datenmodell/prozess/modul → code

- **Varianten**: `verfeinere_objekt()` erzeugt Kinder mit `data.recommended`
  (true/false) + `data.begruendung`; abgestiegen wird nur in die empfohlene
  Variante, die Alternativen bleiben als Geschwister stehen (Kartenstapel).
- **Organischer Stopp**: keine feste Blatt-Typ-Liste, keine fachliche
  Tiefengrenze — die Rekursion endet, sobald `verfeinere_objekt()` 0 Kinder
  liefert. Notfall-Stopp erst bei MAX_VERFEINERUNGS_TIEFE_NOTSTOP (20).

Netzwerkfrei: jeder KI-Call wird gemonkeypatcht, Storage läuft auf einem
Temp-Verzeichnis.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import config, generator, main, storage  # noqa: E402
from backend.generator import (MAX_VERFEINERUNGS_TIEFE_NOTSTOP,  # noqa: E402
                               verfeinern_vollstaendig)
from backend.models import DEFAULT_MAX_PROZESS_EBENE  # noqa: E402

# Was die gefälschte KI aus EINEM Objekt-Typ macht. Ein echter LLM-Parser wäre
# hier falsch: der Test prüft den Ablauf, nicht das Modell. Die Kette ist die
# aus §10.1a (idee → konzept + design → mitte → code); Blätter liefern [] und
# lösen damit den organischen Stopp aus.
KINDER_PLAN: dict[str, list[dict]] = {
    "idee": [
        # Ohne Marker: keine Variante, wird immer weiterverfolgt.
        {"type": "konzept", "title": "Was die App tut", "data": {}},
        {"type": "design", "title": "HLD Variante A",
         "data": {"recommended": True, "begruendung": "bewährter Stack"}},
        {"type": "design", "title": "HLD Variante B",
         "data": {"recommended": False, "begruendung": "zu komplex"}},
    ],
    "konzept": [
        {"type": "prozess", "title": "Anlegen", "data": {}},
        {"type": "datenmodell", "title": "Fachdaten", "data": {}},
    ],
    "design": [{"type": "modul", "title": "Modul A", "data": {}}],
    "modul": [{"type": "code", "title": "modul_a.py", "data": {}}],
    "prozess": [{"type": "entscheidungstabelle", "title": "Regelwerk", "data": {}}],
    # datenmodell → modul → code: der in VERFEINERUNG_ZIELE erlaubte Weg
    # ('code' wäre für ein datenmodell kein gültiges Kind und würde auf
    # ziele[0] = 'modul' korrigiert).
    "datenmodell": [{"type": "modul", "title": "Schema-Modul", "data": {}}],
    "entscheidungstabelle": [{"type": "code", "title": "entscheidung.py",
                              "data": {}}],
    # code/attribut/test: keine Kinder → organischer Stopp.
    "code": [],
    "attribut": [],
    "test": [],
}


def _objekt_typ_aus_prompt(prompt: str) -> str:
    """Quell-Typ aus dem Verfeinerungs-Prompt lesen.

    `verfeinere_objekt` schreibt "Erlaubte Kind-Typen für ein Objekt vom Typ
    '<typ>'" in den Prompt — robuster als das Raten über den Modellnamen.
    """
    marker = "vom Typ '"
    start = prompt.find(marker)
    assert start != -1, "Prompt enthält keinen Objekt-Typ"
    start += len(marker)
    return prompt[start:prompt.index("'", start)]


def _llm(monkeypatch, gesehen: list | None = None, plan: dict | None = None):
    """chat_json fälschen: liefert die Kinder aus dem Plan zum Objekt-Typ.

    `plan` überschreibt KINDER_PLAN (z.B. für ein Modell, das immer denselben
    Typ erzeugt oder gar nichts mehr liefert).
    """
    p = plan if plan is not None else KINDER_PLAN

    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        # Default Blueprint (§18.12): die Wurzel-Idee wird VOR der Verfeinerung
        # auf eine Open-Source-Lösung geprüft. Der Test prüft den Verfeinerungs-
        # Ablauf, also antwortet der Check hier neutral mit 'novel' und wird
        # nicht protokolliert.
        if "Erlaubte Kind-Typen" not in prompt:
            return {"blueprint_match": "novel", "loesung": "",
                    "begruendung": "novel"}
        typ = _objekt_typ_aus_prompt(prompt)
        if gesehen is not None:
            gesehen.append({"objekt_typ": typ, "model": kwargs.get("model"),
                            "prompt": prompt})
        return {"kinder": [dict(k) for k in p.get(typ, [])]}

    monkeypatch.setattr(generator, "chat_json", fake)
    return gesehen


def _leere_ki(monkeypatch):
    """Ein Modell, das nichts mehr zu zerlegen hat (organischer Stopp)."""
    def fake(*args, **kwargs):
        return {"kinder": []}
    monkeypatch.setattr(generator, "chat_json", fake)


def _kinder_von(oid: str) -> list[dict]:
    obj = storage.lade_objekt(oid)
    return [storage.lade_objekt(c) for c in (obj.get("children") or [])]


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def client(monkeypatch, temp_dir):
    with TestClient(main.app) as c:
        yield c


# ---------------------------------------------------- Struktur-Aufbau

def test_baut_die_ganze_kette_bis_zum_code(temp_dir, monkeypatch):
    """idee → konzept + design → mitte → code in einem Aufruf."""
    idee = storage.neues_objekt("idee", "Artikelverwaltung")

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    assert erg["modus"] == "varianten"
    assert erg["wurzel_id"] == idee["id"]
    assert erg["anzahl_erzeugt"] == erg["anzahl_objekte"] > 0

    # Die Ebenen stehen real im Baum
    assert erg["ebenen"]["konzept"]
    assert erg["ebenen"]["design"]
    assert erg["ebenen"]["modul"] or erg["ebenen"]["datenmodell"]
    assert erg["ebenen"]["code"]
    assert erg["blaetter"], "es muss code-Blätter geben"

    # Die Prüf-Ebenen sind vorhanden (nur noch diagnostisch)
    assert erg["garantie"] is True
    assert erg["fehlende_ebenen"] == []


def test_jeder_schritt_haengt_direkt_unter_seinem_quellobjekt(temp_dir, monkeypatch):
    """Die Kinder hängen unter dem Objekt, das zerlegt wurde (kein Parent-Wechsel)."""
    idee = storage.neues_objekt("idee", "Wurzel")

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    for schritt in erg["schritte"]:
        if "erzeugt" not in schritt:
            continue
        quelle = storage.lade_objekt(schritt["objekt"])
        assert set(schritt["erzeugt"]) <= set(quelle["children"]), schritt
        for kid in schritt["erzeugt"]:
            assert storage.lade_objekt(kid)["parent"] == schritt["objekt"]


def test_kanten_bilden_die_erzeugten_verzweigungen_ab(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Kanten")

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    assert erg["kanten"]
    # Genau eine Kante je erzeugtem Objekt — kein Zwilling, keine Dopplung
    assert len(erg["kanten"]) == erg["anzahl_erzeugt"]
    assert len({k["kind"] for k in erg["kanten"]}) == erg["anzahl_erzeugt"]
    for kante in erg["kanten"]:
        storage.lade_objekt(kante["parent"])
        storage.lade_objekt(kante["kind"])


def test_pfad_von_einem_code_blatt_bis_zur_wurzel(temp_dir, monkeypatch):
    """Der Baum ist zusammenhängend: jedes Blatt erreicht die idee."""
    idee = storage.neues_objekt("idee", "Zusammenhang")

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    code_id = erg["ebenen"]["code"][0]
    kette = storage.pfad_nach_oben(code_id)
    assert kette[-1]["id"] == idee["id"]
    typen = [o["type"] for o in kette]
    assert typen[0] == "code"
    assert "idee" in typen
    # Keine Zyklen, keine Waisen
    assert len([o for o in storage.alle_objekte()
                if o.get("parent") is None]) == 1


# ---------------------------------------------------- Varianten (§10.1a)

def test_varianten_bleiben_als_geschwister_stehen(temp_dir, monkeypatch):
    """Beide design-Varianten existieren; nur die empfohlene bekam Kinder."""
    idee = storage.neues_objekt("idee", "Varianten")

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    designs = [k for k in _kinder_von(idee["id"]) if k["type"] == "design"]
    assert len(designs) == 2, "beide Varianten müssen im Baum stehen"
    empfohlen = next(k for k in designs if k["data"].get("recommended") is True)
    alternativ = next(k for k in designs if k["data"].get("recommended") is False)

    assert _kinder_von(empfohlen["id"]), "empfohlene Variante wird verfeinert"
    assert _kinder_von(alternativ["id"]) == [], \
        "nicht-empfohlene Variante bleibt unangetastet stehen"

    # Der Lauf meldet die übersprungene Variante
    assert [v["objekt"] for v in erg["varianten"]] == [alternativ["id"]]
    assert erg["varianten"][0]["begruendung"] == "zu komplex"
    assert erg["varianten"][0]["type"] == "design"
    assert any(u["objekt"] == alternativ["id"]
               and "nicht empfohlene Variante" in u["grund"]
               for u in erg["uebersprungen"])


def test_empfehlung_daten_bleiben_erhalten(temp_dir, monkeypatch):
    """Die Kinder behalten recommended/begruendung — kein Express-Modus mehr."""
    idee = storage.neues_objekt("idee", "Marker")

    _llm(monkeypatch)
    verfeinern_vollstaendig(idee["id"])

    designs = [k for k in _kinder_von(idee["id"]) if k["type"] == "design"]
    assert all("recommended" in k["data"] for k in designs)
    assert all(k["data"].get("begruendung") for k in designs)


def test_prompt_erlaubt_varianten(temp_dir, monkeypatch):
    """Der vollständige Lauf nutzt den normalen Verfeinerungs-Prompt."""
    idee = storage.neues_objekt("idee", "Prompt")

    gesehen: list = []
    _llm(monkeypatch, gesehen)
    verfeinern_vollstaendig(idee["id"])

    assert gesehen
    for g in gesehen:
        assert "VARIANTEN-LOGIK" in g["prompt"]
        assert "EXPRESS-MODUS" not in g["prompt"]


def test_ohne_varianten_werden_alle_kinder_verfeinert(temp_dir, monkeypatch):
    """Setzt die KI keine Marker (kein Varianten-Fall), läuft der Abstieg in
    ALLE Kinder — nicht nur in eines."""
    idee = storage.neues_objekt("idee", "Ohne Varianten")

    plan = {
        "idee": [{"type": "konzept", "title": "K1", "data": {}},
                 {"type": "konzept", "title": "K2", "data": {}}],
        "konzept": [],          # organischer Stopp eine Ebene tiefer
    }
    _llm(monkeypatch, plan=plan)
    erg = verfeinern_vollstaendig(idee["id"])

    assert len(_kinder_von(idee["id"])) == 2
    assert len([s for s in erg["schritte"]
                if s.get("objekt_typ") == "konzept"]) == 2
    assert erg["varianten"] == []


# ---------------------------------------------------- Organischer Stopp (§10.1a)

def test_organischer_stopp_bei_leerem_ergebnis(temp_dir, monkeypatch):
    """Stopp, sobald 0 Kinder kommen — auch bei einem Typ, der früher ein
    Blatt war ('prozess' ist keins)."""
    idee = storage.neues_objekt("idee", "Organisch")

    plan = {
        "idee": [{"type": "konzept", "title": "K", "data": {}}],
        "konzept": [{"type": "prozess", "title": "P", "data": {}}],
        # prozess: keine Kinder → Ende (prozess ist KEIN klassischer Blatt-Typ)
    }
    _llm(monkeypatch, plan=plan)
    erg = verfeinern_vollstaendig(idee["id"])

    assert erg["organisch_beendet"] is True
    # Der leere Schritt steht als regulärer Schritt in der Liste (erzeugt: [])
    leer = [s for s in erg["schritte"] if s["objekt_typ"] == "prozess"]
    assert len(leer) == 1 and leer[0]["erzeugt"] == []
    assert "Organischer Stopp: keine Kinder" in \
        [u["grund"] for u in erg["uebersprungen"]]
    # Der Baum ist hier einfach fertig: kein Notfall-Stopp, keine Ausnahme.
    assert not erg["ebenen"]["code"]
    assert erg["notfall_stopp"] is False
    assert erg["max_tiefe"] == 2


def test_attribut_ist_endtyp_kein_ki_call(temp_dir, monkeypatch):
    """'attribut' hat als einziges Ziel wieder 'attribut' — der Zweig endet
    OHNE KI-Call. Live gemessen zerlegte sich ein Attribut sonst endlos in
    weitere Attribute (662 Attribut-Objekte, Lauf >15 min, Client-Timeout)."""
    idee = storage.neues_objekt("idee", "Attribut-Kette")

    # Dieses Modell würde für attribut IMMER wieder ein attribut liefern.
    def fake(*args, **kwargs):
        typ = _objekt_typ_aus_prompt(args[0][-1]["content"])
        if typ == "idee":
            return {"kinder": [{"type": "attribut", "title": "Eigenschaft",
                                "data": {}}]}
        return {"kinder": [{"type": "attribut", "title": "noch ein Attribut",
                            "data": {}}]}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = verfeinern_vollstaendig(idee["id"])

    # Genau EIN Attribut (von der idee), kein attribut → attribut → …
    assert len(erg["ebenen"]["attribut"]) == 1
    assert erg["notfall_stopp"] is False
    assert erg["organisch_beendet"] is True
    # Das Attribut wurde als Endtyp erkannt — OHNE es der KI vorzulegen
    assert [s["objekt_typ"] for s in erg["schritte"]] == ["idee"]
    assert any("Endtyp" in u["grund"] for u in erg["uebersprungen"])
    # Der Baum bleibt winzig, obwohl das Modell endlos nachlegen würde
    assert len(storage.alle_objekte()) == 2


def test_code_und_test_sind_endtypen_ohne_ki_call(temp_dir, monkeypatch):
    """'code'/'test' haben KEINEN Eintrag in VERFEINERUNG_ZIELE — dort zog der
    Fallback ['attribut'] bisher 5 Attribut-Kinder je Blatt nach (live
    gemessen: 275 Attribute, wachsender Baum). Jetzt enden sie ohne KI-Call."""
    for typ in ("code", "test"):
        vorher = len(storage.alle_objekte())
        code = storage.neues_objekt(typ, f"{typ}-Knoten")
        gesehen: list = []
        _llm(monkeypatch, gesehen=gesehen)
        erg = verfeinern_vollstaendig(code["id"])

        assert erg["anzahl_erzeugt"] == 0, typ
        assert gesehen == [], f"kein KI-Call für Endtyp {typ}"
        assert erg["organisch_beendet"] is True
        assert any(f"Endtyp '{typ}'" in u["grund"]
                   for u in erg["uebersprungen"]), typ
        # Nur der Knoten selbst — keine Attribut-Kinder
        assert len(storage.alle_objekte()) == vorher + 1, typ


def test_attribut_ohne_kinder_beendet_organisch(temp_dir, monkeypatch):
    """Ein 'attribut' unterhalb eines Nicht-Endtyps endet ebenfalls ohne
    KI-Call — der Lauf bleibt endlich."""
    idee = storage.neues_objekt("idee", "Mit Attribut")

    plan = {"idee": [{"type": "attribut", "title": "Eigenschaft", "data": {}}],
            "attribut": []}
    gesehen: list = []
    _llm(monkeypatch, gesehen=gesehen, plan=plan)
    erg = verfeinern_vollstaendig(idee["id"])

    assert len(erg["ebenen"]["attribut"]) == 1
    # Nur die idee wurde der KI vorgelegt, das Attribut nicht (Endtyp)
    assert [g["objekt_typ"] for g in gesehen] == ["idee"]
    assert not any(s.get("objekt_typ") == "attribut" for s in erg["schritte"])
    assert erg["organisch_beendet"] is True


def test_prozess_zu_prozess_bleibt_erlaubt(temp_dir, monkeypatch):
    """Die Bremse gilt nur für den EIGENEN Typ des Parents — 'prozess' →
    'prozess' ist eine echte Zerlegung in Teilabläufe und läuft weiter."""
    prozess = storage.neues_objekt("prozess", "Freigabe")

    zaehler = {"n": 0}

    # Erster prozess-Schritt liefert ein prozess-Kind, danach nichts mehr.
    def fake(*args, **kwargs):
        typ = _objekt_typ_aus_prompt(args[0][-1]["content"])
        if typ == "prozess" and zaehler["n"] == 0:
            zaehler["n"] = 1
            return {"kinder": [{"type": "prozess", "title": "Teilablauf",
                                "data": {}}]}
        return {"kinder": []}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = verfeinern_vollstaendig(prozess["id"])

    # Der prozess-Kindknoten steht im Baum (ebenen zählt nur Nachfahren) ...
    assert len(erg["ebenen"]["prozess"]) == 1
    # ... und wurde TROTZ gleichen Typs betreten: Schritt 2 läuft auf Ebene 1.
    assert [(s["ebene"], s["objekt_typ"]) for s in erg["schritte"]] == \
        [(0, "prozess"), (1, "prozess")]
    assert erg["organisch_beendet"] is True
    assert not any(u["grund"].startswith("Selbst-Reproduktion")
                   for u in erg["uebersprungen"])


def test_verfeinere_objekt_direkt_auf_endtyp_ohne_ki(temp_dir, monkeypatch):
    """Auch der manuelle 'Verfeinern ↓'-Button auf einem code/test/attribut
    darf keine Attribut-Kinder erfinden — gleiche Fehlerklasse wie beim
    vollständigen Lauf, deshalb an der Quelle in `verfeinere_objekt` gefixt."""
    for typ in ("code", "test", "attribut"):
        obj = storage.neues_objekt(typ, f"{typ}-Knoten")
        gesehen: list = []
        _llm(monkeypatch, gesehen=gesehen)
        erg = generator.verfeinere_objekt(obj["id"])

        assert erg["erzeugt"] == [], typ
        assert erg.get("endtyp") is True, typ
        assert gesehen == [], f"kein KI-Call für Endtyp {typ}"
        assert not (storage.lade_objekt(obj["id"])["children"]), typ


def test_notfall_stopp_bei_endlosschleife(temp_dir, monkeypatch):
    """Ein Modell, das unbegrenzt 'prozess'-Kinder liefert, wird vor dem
    Notfall-Stopp von der Fach-Tiefen-Begrenzung (§18.13) gebremst: Bei Ebene
    max=4 entfällt 'prozess' aus den erlaubten Zielen, die KI-Migration
    (typ not in ziele -> ziele[0]) erzeugt stattdessen ein Modul — der Zweig
    hand-out et und endet organisch in Code/ET. Der Notfall-Stopp (20) bleibt
    unverändert das Sicherheitsnetz für andere Endlos-Modelle (z.B. immer
    'attribut')."""
    prozess = storage.neues_objekt("prozess", "Endlos")

    def fake(*args, **kwargs):
        return {"kinder": [{"type": "prozess", "title": "Ebene tiefer",
                            "data": {}}]}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = verfeinern_vollstaendig(prozess["id"])

    # §18.13 greift VOR dem Notfall-Stopp: die prozess→prozess-Kette läuft
    # genau bis max_prozess_ebene (Wurzel P1 + Kinder P2..P4), dann wird das
    # 5. 'prozess'-Kind auf 'modul' (ziele[0] am Limit) migriert und der
    # Zweig endet hand-out in der Implementierung. Gesamter Prozess-Bestand
    # (Wurzel inklusive) im Baum zählen; P1 wird beim ersten Verfeinerungs-
    # griff gestempelt (§18.13.1: jedes Prozess-Objekt trägt das Metadatum).
    prozesse: list[dict] = []
    stapel = [prozess["id"]]
    while stapel:
        o = storage.lade_objekt(stapel.pop())
        if o["type"] == "prozess":
            prozesse.append(o)
        stapel.extend(o.get("children") or [])
    assert len(prozesse) == DEFAULT_MAX_PROZESS_EBENE, (
        f"Prozess-Kette muss am Limit stoppen: {len(prozesse)}")
    # Alle Prozesse tragen fortlaufende Stempel: P1=1, P2=2, P3=3, P4=4.
    stempel = sorted(int((p.get("data") or {}).get("prozess_ebene", 0))
                     for p in prozesse)
    assert stempel == [1, 2, 3, 4]
    assert erg["notfall_stopp"] is False
    assert erg["max_tiefe"] < MAX_VERFEINERUNGS_TIEFE_NOTSTOP
    # Der Hand-out: am Limits wurde in ein Modul verzweigt (das 5. Kind).
    assert erg["ebenen"]["modul"], (
        "am Limit muss in Implementierungs-Objekte verzweigt werden")
    assert erg["ebenen"]["code"], "das Modul liefert Code als Blatt"


# ---------------------------------------------------- Wiederholbarkeit

def test_zweiter_lauf_baut_keine_zweite_hierarchie(temp_dir, monkeypatch):
    """Idempotent: vorhandene Kinder werden nicht erneut zerlegt."""
    idee = storage.neues_objekt("idee", "Idempotenz")

    _llm(monkeypatch)
    verfeinern_vollstaendig(idee["id"])
    vorher = len(storage.alle_objekte())

    erg2 = verfeinern_vollstaendig(idee["id"])
    assert len(storage.alle_objekte()) == vorher
    assert erg2["anzahl_erzeugt"] == 0
    assert erg2["kanten"] == []
    assert erg2["ebenen"]["code"], "der Baum steht weiterhin"
    assert any(u["grund"] == "hat bereits Kinder" for u in erg2["uebersprungen"])


def test_vorhandene_mitte_wird_weiter_verfeinert(temp_dir, monkeypatch):
    """Teilbaum: manuell angelegtes, kinderloses design wird im Lauf zerlegt."""
    idee = storage.neues_objekt("idee", "Teilbaum")
    design = storage.neues_objekt("design", "vorhandenes HLD", parent=idee["id"])

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    gruende = {u["objekt"]: u["grund"] for u in erg["uebersprungen"]}
    assert gruende[idee["id"]] == "hat bereits Kinder"
    assert design["id"] in [s["objekt"] for s in erg["schritte"]]
    assert _kinder_von(design["id"])
    assert [s["objekt_typ"] for s in erg["schritte"]].count("design") == 1
    # Das vorhandene design zählt NICHT als in diesem Lauf erzeugt
    assert design["id"] not in {k["kind"] for k in erg["kanten"]}


# ---------------------------------------------------- Modell-Routing (§18.8)

def test_modell_routing_je_ebene(temp_dir, monkeypatch):
    """Technische Typen → Technik-Modell, fachliche → Fach-Modell."""
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN", "fachlich-modell")
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN_TECHNISCH", "technik-modell")

    idee = storage.neues_objekt("idee", "Routing")

    gesehen: list = []
    _llm(monkeypatch, gesehen)
    verfeinern_vollstaendig(idee["id"])

    geroutet = {g["objekt_typ"]: g["model"] for g in gesehen}
    assert geroutet["idee"] == "fachlich-modell"
    assert geroutet["konzept"] == "fachlich-modell"
    assert geroutet["design"] == "technik-modell"
    assert geroutet["modul"] == "technik-modell"
    assert geroutet["datenmodell"] == "technik-modell"


# ---------------------------------------------------- Historie (§14.3)

def test_gesamtlauf_wird_protokolliert(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Historie")

    _llm(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    eintrag = next(h for h in storage.historie_lesen(idee["id"])
                   if h.get("action") == "verfeinern_vollstaendig")
    assert set(eintrag["new"]) == {k["kind"] for k in erg["kanten"]}
    assert len(eintrag["new"]) == erg["anzahl_erzeugt"]
    assert "Varianten-Verfeinerung" in eintrag["reason"]


# ---------------------------------------------------- Fehlerpfade

def test_unbekanntes_objekt_wirft(temp_dir):
    with pytest.raises(storage.ObjektNichtGefunden):
        verfeinern_vollstaendig("gibts-nicht-123")


def test_llm_fehler_wird_als_warnung_gemeldet(temp_dir, monkeypatch):
    """Ein fehlgeschlagener Schritt bricht den Lauf nicht ab."""
    from backend.llm import LLMFehler

    idee = storage.neues_objekt("idee", "Teilfehler")

    def fake(nachrichten, *args, **kwargs):
        typ = _objekt_typ_aus_prompt(nachrichten[-1]["content"])
        if typ == "design":
            raise LLMFehler("Modell nicht erreichbar")
        return {"kinder": [dict(k) for k in KINDER_PLAN.get(typ, [])]}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = verfeinern_vollstaendig(idee["id"])

    assert any("Modell nicht erreichbar" in w for w in erg["warnungen"])
    assert any(s.get("fehler") for s in erg["schritte"])
    # Der konzept-Zweig lief trotzdem bis zu den code-Blättern durch.
    assert erg["ebenen"]["konzept"]
    assert erg["ebenen"]["code"]


def test_leere_antwort_beendet_organisch_ohne_abbruch(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Stumm")

    _leere_ki(monkeypatch)
    erg = verfeinern_vollstaendig(idee["id"])

    assert erg["anzahl_erzeugt"] == 0
    assert erg["organisch_beendet"] is True
    # Kein Fehler, kein Notfall-Stopp — nur ein leerer Baum.
    assert erg["notfall_stopp"] is False
    assert not any(s.get("fehler") for s in erg["schritte"])


# ---------------------------------------------------- API-Endpoint

def test_post_verfeinern_vollstaendig_ueber_die_api(client, monkeypatch):
    wurzel = client.post("/api/objekte", json={
        "type": "idee", "title": "API-Test"}).json()

    _llm(monkeypatch)
    r = client.post(f"/api/objekte/{wurzel['id']}/verfeinern_vollstaendig")
    assert r.status_code == 200
    daten = r.json()
    assert daten["modus"] == "varianten"
    assert daten["anzahl_erzeugt"] > 0
    assert daten["ebenen"]["code"]
    assert [v["type"] for v in daten["varianten"]] == ["design"]
    assert daten["organisch_beendet"] is True

    # Der API-Baum zeigt alle drei Kinder unter der Idee (inkl. Variante B)
    baum = client.get("/api/baum").json()
    knoten = next(w for w in baum["wurzeln"] if w["id"] == wurzel["id"])
    assert len(knoten["children"]) == 3
    assert {k["type"] for k in knoten["children"]} == {"konzept", "design"}


def test_post_verfeinern_vollstaendig_unbekanntes_objekt(client):
    r = client.post("/api/objekte/gibts-nicht/verfeinern_vollstaendig")
    assert r.status_code == 404


def test_post_verfeinern_vollstaendig_auf_leerem_objekt(client, monkeypatch):
    """Objekt, das die KI nicht zerlegen kann: HTTP 200, nichts erzeugt."""
    code = client.post("/api/objekte", json={
        "type": "code", "title": "nur_code.py"}).json()

    _leere_ki(monkeypatch)
    r = client.post(f"/api/objekte/{code['id']}/verfeinern_vollstaendig")
    assert r.status_code == 200
    daten = r.json()
    assert daten["anzahl_erzeugt"] == 0
    assert daten["organisch_beendet"] is True
