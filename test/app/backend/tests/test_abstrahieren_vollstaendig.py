# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Vollständige Abstraktion (Konzept §18.9.5b).

Netzwerkfrei — jeder KI-Call wird gemonkeypatcht, Storage läuft auf einem
Temp-Verzeichnis. Geprüft wird:

- der mehrstufige Ablauf code → datenmodell/prozess → design → konzept → idee
- der **Parent-Wechsel**: das neue Abstraktions-Objekt wird Parent der Quellen,
  nicht deren Geschwister (§18.9.5b)
- die Traceability auf jeder Ebene (`abstrahiert_von`, `ersetzt`-Links)
- die Ergebnis-Garantie (`garantie`/`fehlende_ebenen`)
- die Wiederholbarkeit: ein zweiter Lauf baut keine zweite Hierarchie
- das Modell-Routing je Ziel-Typ (§18.8)
- die Fehlerpfade (unbekanntes Objekt, keine abstrahierbaren Quellen)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import config, generator, main, storage  # noqa: E402
from backend.generator import abstrahiere_gruppe, abstrahieren_vollstaendig  # noqa: E402

TITEL = {
    "datenmodell": "Kreditdaten-Schema",
    "prozess": "Kreditvergabe-Ablauf",
    "design": "Alt-Architektur",
    "konzept": "Kreditvergabe fachlich",
    "idee": "Kreditvergabe-App",
}


def _abstraktions_ziel_aus_prompt(prompt: str) -> str:
    """Ziel-Typ aus dem Abstraktions-Prompt lesen (Test-Infrastruktur).

    Der Generator schreibt die geforderte Ebene als "vom Typ '<typ>'" in den
    Prompt. Der Test braucht diese Zuordnung, um je Aufruf die richtige
    Fake-Antwort zu liefern — ein echter LLM-Parser wäre hier fehl am Platz.
    """
    marker = "Objekt vom Typ '"
    start = prompt.find(marker)
    assert start != -1, "Prompt enthält keinen Ziel-Typ"
    start += len(marker)
    return prompt[start:prompt.index("'", start)]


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


def _llm(monkeypatch, gesehen: list | None = None):
    """chat_json fälschen: antwortet mit dem im Prompt geforderten Ziel-Typ.

    Der Generator schreibt den Ziel-Typ in den Prompt ("vom Typ '<typ>'").
    Ein ECHTER LLM-Parser wäre hier falsch — der Test prüft den Ablauf, nicht
    das Modell. Die Antwort wird deshalb aus dem Prompt abgeleitet.
    """
    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        ziel = _abstraktions_ziel_aus_prompt(prompt)
        if gesehen is not None:
            gesehen.append({"ziel": ziel, "model": kwargs.get("model"),
                            "prompt": prompt})
        return {"type": ziel, "title": TITEL.get(ziel, f"Abstrahiert: {ziel}"),
                "beschreibung": f"KI-Abstraktion auf Ebene {ziel}.",
                "data": {"ebene": ziel}}

    monkeypatch.setattr(generator, "chat_json", fake)
    return gesehen


# ---------------------------------------------------- Struktur-Aufbau

def test_vollstaendig_baut_alle_ebenen_aus_code(temp_dir, monkeypatch):
    """code-Kinder → volle Leiter bis zur idee-Wurzel."""
    idee = storage.neues_objekt("idee", "Reverse Engineering: alt_app.zip")
    storage.neues_objekt("code", "tblKredit.sql", parent=idee["id"],
                         beschreibung="Tabelle Kredit")
    storage.neues_objekt("code", "modBerechnung.bas", parent=idee["id"],
                         beschreibung="VBA-Modul Kreditberechnung")

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    assert erg["hierarchie"] == "vollstaendig"
    assert erg["erzeugte_typen"] == ["datenmodell", "prozess", "design", "konzept"]
    assert erg["garantie"] is True
    assert erg["fehlende_ebenen"] == []
    assert erg["wurzel_id"] == idee["id"]

    # Die Garantie-Ebenen sind im Baum tatsächlich vorhanden (§18.9.5b)
    assert erg["ebenen"]["datenmodell"] and erg["ebenen"]["prozess"]
    assert erg["ebenen"]["design"] and erg["ebenen"]["konzept"]
    assert len(erg["ebenen"]["code"]) == 2


def test_ergebnis_hierarchie_ist_idee_konzept_design_datenmodell_prozess_code(
        temp_dir, monkeypatch):
    """Ergebnis-Garantie: idee → konzept → design → datenmodell/prozess → code."""
    idee = storage.neues_objekt("idee", "Wurzel")
    storage.neues_objekt("code", "tblKunde.sql", parent=idee["id"])
    storage.neues_objekt("code", "modLogik.bas", parent=idee["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    def typ(oid: str) -> str:
        return storage.lade_objekt(oid)["type"]

    # Pfad von einem code-Blatt bis zur Wurzel: code → datenmodell/prozess →
    # design → konzept → idee
    code_id = erg["ebenen"]["code"][0]
    kette = [o["type"] for o in storage.pfad_nach_oben(code_id)]
    assert kette[0] == "code"
    assert kette[1] in ("datenmodell", "prozess")
    assert kette[2] == "design"
    assert kette[3] == "konzept"
    assert kette[4] == "idee"
    assert storage.pfad_nach_oben(code_id)[-1]["id"] == idee["id"]

    # konzept hängt direkt an der bestehenden idee-Wurzel (keine zweite Wurzel)
    konzept_id = erg["ebenen"]["konzept"][0]
    assert storage.lade_objekt(konzept_id)["parent"] == idee["id"]
    assert typ(konzept_id) == "konzept"
    # genau eine Wurzel im Bestand
    assert [o["id"] for o in storage.alle_objekte()
            if o.get("parent") is None] == [idee["id"]]


# ---------------------------------------------------- Parent-Wechsel (§18.9.5b)

def test_parent_wechsel_neue_ebene_wird_parent_der_quellen(temp_dir, monkeypatch):
    """Das abstrahierte Objekt wird Parent der Kinder — nicht deren Geschwister."""
    design = storage.neues_objekt("design", "Alt-Architektur")
    c1 = storage.neues_objekt("code", "tblKredit.sql", parent=design["id"])
    c2 = storage.neues_objekt("code", "modBerechnung.bas", parent=design["id"])

    _llm(monkeypatch)
    abstrahieren_vollstaendig(design["id"])

    # Das datenmodell ist Parent von tblKredit.sql, der prozess von modBerechnung.bas
    dm = storage.lade_objekt(storage.lade_objekt(c1["id"])["parent"])
    pr = storage.lade_objekt(storage.lade_objekt(c2["id"])["parent"])
    assert dm["type"] == "datenmodell"
    assert pr["type"] == "prozess"
    assert dm["parent"] == pr["parent"] == design["id"]
    # Die code-Objekte sind jetzt KINDER der neuen Ebenen, nicht deren Geschwister
    assert c1["id"] in dm["children"] and c2["id"] in pr["children"]
    assert storage.lade_objekt(design["id"])["children"] == [dm["id"], pr["id"]]
    # Das design selbst wanderte unter die neue design-Ebene (Parent-Wechsel)
    design_neu = storage.lade_objekt(design["id"])
    konzept = storage.lade_objekt(design_neu["parent"])
    assert konzept["type"] == "konzept"
    assert design["id"] in konzept["children"]
    idee = storage.lade_objekt(konzept["parent"])
    assert idee["type"] == "idee"
    assert idee["parent"] is None


def test_abstrahiere_gruppe_haengt_quellen_unter_das_neue_objekt(
        temp_dir, monkeypatch):
    """Kern des Parent-Wechsels am Einzelschritt: Quellen werden zu Kindern."""
    idee = storage.neues_objekt("idee", "Idee")
    a = storage.neues_objekt("code", "a.py", parent=idee["id"])
    b = storage.neues_objekt("code", "b.py", parent=idee["id"])

    _llm(monkeypatch)
    erg = abstrahiere_gruppe([a["id"], b["id"]], "datenmodell",
                             kontext_oid=idee["id"])
    neu = erg["erzeugt"][0]

    assert neu["type"] == "datenmodell"
    # Neues Objekt hängt an der Idee, die Quellen hängen am neuen Objekt
    assert neu["parent"] == idee["id"]
    assert set(storage.lade_objekt(neu["id"])["children"]) == {a["id"], b["id"]}
    assert storage.lade_objekt(a["id"])["parent"] == neu["id"]
    assert storage.lade_objekt(b["id"])["parent"] == neu["id"]
    # Die Idee hat nur noch das neue Objekt als Kind (Quellen sind umgehängt)
    assert storage.lade_objekt(idee["id"])["children"] == [neu["id"]]


# ---------------------------------------------------- Traceability (§18.9.3)

def test_traceability_auf_jeder_ebene(temp_dir, monkeypatch):
    """Jede erzeugte Ebene trägt abstrahiert_von + ersetzt-Link auf die Quelle."""
    idee = storage.neues_objekt("idee", "Traceability-Test")
    storage.neues_objekt("code", "tblX.sql", parent=idee["id"])
    storage.neues_objekt("code", "modX.bas", parent=idee["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    for schritt in erg["schritte"]:
        neu = schritt["erzeugt"][0]
        # Traceability im data-Feld
        assert neu["data"]["abstrahiert_von"] is not None
        assert neu["data"]["abstrahiert_von_alle"]
        assert neu["data"]["abstraktion_ebene"] == schritt["abstraktion_typ"]
        # ... und als 'ersetzt'-Link auf jede Quelle
        links = storage.links_lesen(neu["id"], typ="ersetzt")
        assert {l["ziel_id"] for l in links} == set(schritt["quellen"])


def test_traceability_kette_ist_lueckenlos(temp_dir, monkeypatch):
    """Von jedem code-Blatt bis zur idee ist jeder parent-Wechsel protokolliert."""
    idee = storage.neues_objekt("idee", "Kette")
    code = storage.neues_objekt("code", "tblY.sql", parent=idee["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    aktuell = code["id"]
    kette = []
    while True:
        obj = storage.lade_objekt(aktuell)
        kette.append(obj["type"])
        if obj["parent"] is None:
            break
        aktuell = obj["parent"]
        assert len(kette) < 10      # Schutz gegen Zyklus im Test
    assert kette == ["code", "datenmodell", "design", "konzept", "idee"]

    # Jeder parent-Wechsel unterhalb der Wurzel ist protokolliert: die
    # abstrahierte Quelle wird beim Umhängen als 'abstrahieren_vollstaendig'
    # vermerkt (das direkt unter der idee erzeugte konzept wurde nie verschoben).
    for objekt_id in [o["id"] for o in storage.alle_objekte()
                      if o.get("parent") is not None
                      and o["id"] != erg["ebenen"]["konzept"][0]]:
        aktionen = [h.get("action") for h in storage.historie_lesen(objekt_id)]
        assert {"abstrahieren_vollstaendig", "verschieben"} & set(aktionen), \
            (objekt_id, aktionen)


# ---------------------------------------------------- Wiederholbarkeit

def test_zweiter_lauf_baut_keine_zweite_hierarchie(temp_dir, monkeypatch):
    """Der Aufruf ist idempotent: die code-Objekte werden nicht erneut eingesammelt."""
    idee = storage.neues_objekt("idee", "Idempotenz")
    storage.neues_objekt("code", "tblZ.sql", parent=idee["id"])
    storage.neues_objekt("code", "modZ.bas", parent=idee["id"])

    _llm(monkeypatch)
    abstrahieren_vollstaendig(idee["id"])
    vorher = len(storage.alle_objekte())

    erg2 = abstrahieren_vollstaendig(idee["id"])
    assert len(storage.alle_objekte()) == vorher      # nichts Neues entstanden
    assert erg2["schritte"] == []
    assert erg2["garantie"] is True
    assert erg2["ebenen"]["datenmodell"] and erg2["ebenen"]["prozess"]


def test_modul_knoten_unter_der_wurzel_verhindert_doppelte_ebene(
        temp_dir, monkeypatch):
    """Die Ebenen-Suche steigt nicht unter fertige Ebenen ab (kein zweites datenmodell)."""
    idee = storage.neues_objekt("idee", "Gemischter Import")
    # Import legt sowohl 'modul'-Container als auch code direkt an
    modul = storage.neues_objekt("modul", "alt_app", parent=idee["id"])
    storage.neues_objekt("code", "tblA.sql", parent=modul["id"])
    storage.neues_objekt("code", "modA.bas", parent=modul["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    # trotz zwei Einstiegspunkten genau EIN datenmodell und EIN prozess
    assert len(erg["ebenen"]["datenmodell"]) == 1
    assert len(erg["ebenen"]["prozess"]) == 1
    assert erg["garantie"] is True


# ---------------------------------------------------- Startpunkte / Teilhierarchien

def test_start_bei_vorhandenem_design(temp_dir, monkeypatch):
    """Wurzel mit design-Kind (ohne code): ab dort weiter abstrahieren."""
    idee = storage.neues_objekt("idee", "Import-Wurzel")
    storage.neues_objekt("design", "Alt-Architektur", parent=idee["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    assert erg["schritte"]           # design → konzept wurde gebaut
    assert erg["erzeugte_typen"] == ["konzept"]
    # Ohne code-Unterbau bleibt die untere Hälfte der Garantie leer, das wird
    # gemeldet statt stillschweigend als vollständig ausgegeben.
    assert erg["garantie"] is False
    assert {"code", "datenmodell"} <= set(erg["fehlende_ebenen"])
    assert erg["ebenen"]["konzept"]
    assert erg["wurzel_id"] == idee["id"]
    # Keine zweite idee als Wurzel
    assert [o["id"] for o in storage.alle_objekte()
            if o.get("parent") is None] == [idee["id"]]


def test_nicht_idee_wurzel_erzeugt_neue_idee(temp_dir, monkeypatch):
    """Ausgangsobjekt ist nicht die idee → die Abstraktion endet in einer neuen idee."""
    design = storage.neues_objekt("design", "Loser Zweig")
    storage.neues_objekt("code", "tblB.sql", parent=design["id"])
    storage.neues_objekt("code", "modB.bas", parent=design["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(design["id"])

    assert "idee" in erg["erzeugte_typen"]
    neue_idee = storage.lade_objekt(erg["wurzel_id"])
    assert neue_idee["type"] == "idee"
    assert neue_idee["parent"] is None
    assert erg["garantie"] is True


def test_ohne_abstrahierbare_quellen_keine_schritte(temp_dir, monkeypatch):
    """Nur attribut-Kinder: es gibt keine untere Ebene → keine Schritte."""
    idee = storage.neues_objekt("idee", "Leer")
    storage.neues_objekt("attribut", "Zielgruppe", parent=idee["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    assert erg["schritte"] == []
    assert erg["erzeugte_typen"] == []
    assert erg["hierarchie"] == "vollstaendig"
    assert erg["garantie"] is False          # keine konzept/design/code-Ebene
    assert set(erg["fehlende_ebenen"]) >= {"konzept", "design"}


def test_leere_idee_meldet_fehlende_ebenen_ohne_fehler(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Ganz leer")
    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])
    assert erg["schritte"] == []
    assert erg["warnungen"] == []
    assert erg["garantie"] is False


# ---------------------------------------------------- Fehlerpfade

def test_unbekanntes_objekt_wirft(temp_dir):
    with pytest.raises(storage.ObjektNichtGefunden):
        abstrahieren_vollstaendig("gibts-nicht-123")


def test_llm_fehler_wird_als_warnung_gemeldet(temp_dir, monkeypatch):
    """Ein fehlgeschlagener Schritt bricht den Lauf nicht ab (Teil-Ergebnis bleibt)."""
    from backend.llm import LLMFehler

    idee = storage.neues_objekt("idee", "Teilfehler")
    storage.neues_objekt("code", "tblC.sql", parent=idee["id"])
    storage.neues_objekt("code", "modC.bas", parent=idee["id"])

    def fake(nachrichten, *args, **kwargs):
        ziel = _abstraktions_ziel_aus_prompt(nachrichten[-1]["content"])
        if ziel == "prozess":
            raise LLMFehler("Modell nicht erreichbar")
        return {"type": ziel, "title": TITEL[ziel], "beschreibung": "",
                "data": {}}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = abstrahieren_vollstaendig(idee["id"])

    assert "prozess" not in erg["erzeugte_typen"]
    assert len(erg["warnungen"]) >= 1
    # datenmodell + design + konzept sind trotzdem entstanden
    assert {"datenmodell", "design", "konzept"} <= set(erg["erzeugte_typen"])


def test_abstrahiere_gruppe_ohne_gueltige_quellen(temp_dir, monkeypatch):
    _llm(monkeypatch)
    erg = abstrahiere_gruppe(["gibts-nicht"], "design")
    assert erg["erzeugt"] is None
    assert "Quell-Objekte" in erg["fehler"]


# ---------------------------------------------------- Modell-Routing (§18.8)

def test_routing_je_ziel_typ(temp_dir, monkeypatch):
    """Technische Ebenen → Technik-Modell, fachliche → Fach-Modell."""
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN", "fachlich-modell")
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN_TECHNISCH", "technik-modell")

    idee = storage.neues_objekt("idee", "Routing")
    storage.neues_objekt("code", "tblD.sql", parent=idee["id"])
    storage.neues_objekt("code", "modD.bas", parent=idee["id"])

    gesehen: list = []
    _llm(monkeypatch, gesehen)
    abstrahieren_vollstaendig(idee["id"])

    geroutet = {g["ziel"]: g["model"] for g in gesehen}
    # datenmodell/design sind technisch, prozess/konzept fachlich
    assert geroutet["datenmodell"] == "technik-modell"
    assert geroutet["design"] == "technik-modell"
    assert geroutet["prozess"] == "fachlich-modell"
    assert geroutet["konzept"] == "fachlich-modell"


def test_klassifikation_schema_gegen_logik(temp_dir):
    """code → datenmodell (Schema) oder prozess (Logik), per Datei-Endung/Stichwort."""
    kl = generator._code_klasse
    assert kl({"title": "tblKredit.sql", "beschreibung": "", "data": {}}) == "schema"
    assert kl({"title": "Kunden-Tabelle", "beschreibung": "", "data": {}}) == "schema"
    assert kl({"title": "queryUmsatz.txt", "beschreibung": "", "data": {}}) == "schema"
    assert kl({"title": "modBerechnung.bas", "beschreibung": "", "data": {}}) == "logik"
    assert kl({"title": "Form_Login.frm", "beschreibung": "", "data": {}}) == "logik"
    # Ohne Signal: Logik (Import besteht überwiegend aus Programmlogik)
    assert kl({"title": "unbekannt", "beschreibung": "", "data": {}}) == "logik"


def test_entscheidungstabelle_ist_eigene_ebene(temp_dir, monkeypatch):
    """Entscheidungstabellen stoppen die Ebenen-Suche — ihr code ist generiert."""
    idee = storage.neues_objekt("idee", "Mit ET")
    et = storage.neues_objekt("entscheidungstabelle", "Regelwerk",
                              parent=idee["id"])
    storage.neues_objekt("code", "entscheidung.py", parent=et["id"])

    _llm(monkeypatch)
    erg = abstrahieren_vollstaendig(idee["id"])

    # Der generierte Code unter der ET wird NICHT als Import-Code abstrahiert
    assert erg["ebenen"]["code"] == []
    assert erg["schritte"] == []


# ---------------------------------------------------- API-Endpoint

def test_post_abstrahieren_vollstaendig_ueber_die_api(client, monkeypatch):
    wurzel = client.post("/api/objekte", json={
        "type": "idee", "title": "API-Test"}).json()
    for name in ("tblKredit.sql", "modBerechnung.bas"):
        client.post("/api/objekte", json={
            "type": "code", "title": name, "parent": wurzel["id"]})

    _llm(monkeypatch)
    r = client.post(f"/api/objekte/{wurzel['id']}/abstrahieren_vollstaendig")
    assert r.status_code == 200
    daten = r.json()
    assert daten["hierarchie"] == "vollstaendig"
    assert daten["garantie"] is True
    assert {"datenmodell", "prozess", "design", "konzept"} <= set(
        daten["erzeugte_typen"])
    assert daten["wurzel_id"] == wurzel["id"]

    # Der Baum der API zeigt die neue Hierarchie (Wurzel → konzept)
    baum = client.get("/api/baum").json()
    knoten = next(w for w in baum["wurzeln"] if w["id"] == wurzel["id"])
    assert [k["type"] for k in knoten["children"]] == ["konzept"]


def test_post_abstrahieren_vollstaendig_unbekanntes_objekt(client):
    r = client.post("/api/objekte/gibts-nicht/abstrahieren_vollstaendig")
    assert r.status_code == 404


def test_post_abstrahieren_vollstaendig_leeres_objekt(client, monkeypatch):
    """Objekt ohne abstrahierbare Ebene: HTTP 200 mit leerer Schritte-Liste."""
    idee = client.post("/api/objekte", json={
        "type": "idee", "title": "Leer"}).json()
    _llm(monkeypatch)
    r = client.post(f"/api/objekte/{idee['id']}/abstrahieren_vollstaendig")
    assert r.status_code == 200
    assert r.json()["schritte"] == []
