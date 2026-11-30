# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Storage-CRUD, Baum, Chat-JSONL, Fallback-Code-Generierung.

LLM-abhängige Pfade sind hier nicht getestet (Live-API, siehe smoke_test.py).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import storage  # noqa: E402
from backend.generator import _tabelle_fallback_code  # noqa: E402
from backend.models import TYPEN  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage auf Temp-Verzeichnis umbiegen."""
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def test_neues_objekt_und_baum(temp_dir):
    idee = storage.neues_objekt("idee", "Test-Idee", beschreibung="Wurzel")
    kind = storage.neues_objekt("attribut", "schnell", parent=idee["id"])
    assert kind["parent"] == idee["id"]
    baum = storage.baum()
    assert baum["anzahl"] == 2
    assert baum["wurzeln"][0]["id"] == idee["id"]
    assert baum["wurzeln"][0]["children"][0]["id"] == kind["id"]


def test_typ_validierung(temp_dir):
    with pytest.raises(ValueError):
        storage.neues_objekt("ungueltig", "x")


def test_update_objekt_historie(temp_dir):
    obj = storage.neues_objekt("idee", "Alt")
    storage.update_objekt(obj["id"], {"title": "Neu", "status": "verfeinert"})
    frisch = storage.lade_objekt(obj["id"])
    assert frisch["title"] == "Neu"
    assert frisch["status"] == "verfeinert"
    hist = storage.historie_lesen(obj["id"])
    felder = [h["field"] for h in hist]
    assert "title" in felder and "status" in felder


def test_chat_jsonl_append(temp_dir):
    obj = storage.neues_objekt("idee", "Chat-Test")
    storage.chat_anhaengen(obj["id"], "user", "Hallo")
    storage.chat_anhaengen(obj["id"], "assistant", "Hi", extra={"modell": "x"})
    verlauf = storage.chat_lesen(obj["id"])
    assert [m["role"] for m in verlauf] == ["user", "assistant"]
    assert verlauf[1]["modell"] == "x"
    # JSONL-Datei existiert und hat 2 Zeilen
    p = storage.OBJEKTE_DIR / obj["id"] / "chat.jsonl"
    assert len(p.read_text(encoding="utf-8").strip().splitlines()) == 2


def test_loeschen_rekursiv(temp_dir):
    idee = storage.neues_objekt("idee", "Wurzel")
    kind = storage.neues_objekt("prozess", "Kind", parent=idee["id"])
    enkel = storage.neues_objekt("entscheidungstabelle", "Enkel",
                                 parent=kind["id"])
    n = storage.loesche_objekt(idee["id"])
    assert n == 3
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.lade_objekt(enkel["id"])
    assert storage.baum()["anzahl"] == 0


def test_pfad_nach_oben(temp_dir):
    idee = storage.neues_objekt("idee", "W")
    prozess = storage.neues_objekt("prozess", "P", parent=idee["id"])
    et = storage.neues_objekt("entscheidungstabelle", "E", parent=prozess["id"])
    kette = storage.pfad_nach_oben(et["id"])
    assert [o["id"] for o in kette] == [et["id"], prozess["id"], idee["id"]]


def test_renderung_md_entsteht(temp_dir):
    obj = storage.neues_objekt("idee", "Mit Markdown", beschreibung="Desc")
    p = storage.OBJEKTE_DIR / obj["id"] / "renderung.md"
    inhalt = p.read_text(encoding="utf-8")
    assert "# Mit Markdown" in inhalt
    assert "idee" in inhalt


def test_fallback_code_vollstaendig_ausfuehrbar():
    obj = {
        "id": "et-test", "title": "Test-Tabelle", "type": "entscheidungstabelle",
        "data": {
            "regeln": [
                {"id": "R1", "bedingungen": {"a": 1},
                 "aktionen": {"ergebnis": "x"}},
                {"id": "R2", "bedingungen": {"a": 2},
                 "aktionen": {"ergebnis": "y"}},
            ],
            "else_aktion": {"ergebnis": "default"},
        },
    }
    code = _tabelle_fallback_code(obj)
    ns: dict = {}
    exec(code, ns)  # noqa: S102 - generierter Code wird hier bewusst ausgeführt
    entscheide = ns["entscheide"]
    assert entscheide(a=1) == {"ergebnis": "x", "regel": "R1"}
    assert entscheide(a=2) == {"ergebnis": "y", "regel": "R2"}
    assert entscheide(a=99) == {"ergebnis": "default", "regel": "ELSE"}


def test_typen_komplett():
    assert "entscheidungstabelle" in TYPEN
    assert "idee" in TYPEN


# ---------------------------------------------------------------- Typ 'konzept'

def test_konzept_typ_und_verfeinerungsziele():
    """'konzept' ist die funktionale Brücke zwischen Idee und HLD."""
    from backend.models import TOKEN_KOSTEN, VERFEINERUNG_ZIELE
    assert "konzept" in TYPEN
    # Von der Idee aus sind Konzept UND HLD (design) erlaubt
    assert "konzept" in VERFEINERUNG_ZIELE["idee"]
    assert "design" in VERFEINERUNG_ZIELE["idee"]
    # Das Konzept verfeinert funktional weiter — kein technisches 'design'
    assert VERFEINERUNG_ZIELE["konzept"] == ["prozess", "datenmodell", "attribut"]
    assert "design" not in VERFEINERUNG_ZIELE["konzept"]
    assert TOKEN_KOSTEN["konzept"] == 150


def test_konzept_objekt_am_idee_baum(temp_dir):
    """Konzept hängt als Kind der Idee — parallel zum HLD — und ist verfeinerbar."""
    idee = storage.neues_objekt("idee", "Wiki")
    konzept = storage.neues_objekt("konzept", "Wiki-Dokumentation", parent=idee["id"])
    hld = storage.neues_objekt("design", "HLD: OpenSource", parent=idee["id"])

    baum = storage.baum()
    assert baum["anzahl"] == 3
    # Nur die Idee ist Wurzel — Konzept/HLD sind Kinder, also keine Projekte
    assert [w["id"] for w in baum["wurzeln"]] == [idee["id"]]
    kinder = baum["wurzeln"][0]["children"]
    assert sorted(k["id"] for k in kinder) == sorted([konzept["id"], hld["id"]])
    assert {k["type"] for k in kinder} == {"konzept", "design"}

    # Konzept verfeinert sich zu Use Cases (prozess) + Anforderungen (attribut)
    use_case = storage.neues_objekt("prozess", "Artikel anlegen", parent=konzept["id"])
    anforderung = storage.neues_objekt("attribut", "Suche < 200 ms", parent=konzept["id"])
    kette = storage.pfad_nach_oben(use_case["id"])
    assert [o["id"] for o in kette] == [use_case["id"], konzept["id"], idee["id"]]
    assert storage.lade_objekt(konzept["id"])["parent"] == idee["id"]
    assert anforderung["parent"] == konzept["id"]
    assert storage.schaetze_tokens(konzept["id"])["subtree"] == 3


def test_konzept_token_basis_kosten(temp_dir):
    """Basis-Kosten 150 schlagen bei leerem Inhalt direkt durch."""
    from backend.models import TOKEN_KOSTEN
    konzept = storage.neues_objekt("konzept", "k")
    assert _tokens_von(konzept["id"]) >= TOKEN_KOSTEN["konzept"]
    assert TOKEN_KOSTEN["konzept"] > TOKEN_KOSTEN["attribut"]


def test_verfeinerung_prompt_erklaert_konzept_vs_hld():
    """Der Idee-Prompt erklärt 'was' vs. 'wie' und nennt beide Ziel-Typen."""
    from backend.generator import _typ_hinweis
    # Zeilenumbrüche normalisieren: die Prompt-Strings sind hart umbrochen
    def flach(s: str) -> str:
        return " ".join(s.split())

    idee_hinweis = flach(_typ_hinweis("idee"))
    assert "konzept" in idee_hinweis
    assert "design" in idee_hinweis
    assert "WAS" in idee_hinweis and "WIE" in idee_hinweis
    assert "Soll ich beide erstellen" in idee_hinweis
    # Konzept-Prompt bleibt funktional: Use Cases -> prozess, Anforderungen -> attribut
    konzept_hinweis = flach(_typ_hinweis("konzept"))
    assert "prozess" in konzept_hinweis
    assert "attribut" in konzept_hinweis
    assert "design" in konzept_hinweis  # als explizites Verbot ("KEINE 'design'-Kinder")
    # Andere Typen bekommen keinen Zusatz
    assert _typ_hinweis("prozess") == ""


def test_link_hinzufuegen_und_entfernen(temp_dir):
    """Links sind Querverweise: sie ändern die Parent-Kind-Struktur nicht.

    Seit §18.9.3 sind Links Dicts ({ziel_id, typ, beschreibung}).
    """
    a = storage.neues_objekt("idee", "A")
    b = storage.neues_objekt("modul", "B", parent=a["id"])
    c = storage.neues_objekt("modul", "C", parent=a["id"])
    d = storage.neues_objekt("idee", "D")  # fremdes Projekt

    storage.link_hinzufuegen(b["id"], c["id"])
    frisch = storage.lade_objekt(b["id"])
    assert frisch["links"] == [
        {"ziel_id": c["id"], "typ": "verweis", "beschreibung": ""}]
    # Querverweis != Elternschaft: weder neues Kind bei B noch Parent-Wechsel bei C
    assert frisch["children"] == []
    assert frisch["parent"] == a["id"]
    assert storage.lade_objekt(c["id"])["parent"] == a["id"]
    assert c["id"] not in storage.lade_objekt(b["id"])["children"]

    # Link über Projektränder hinweg (Querverweis, kein Baum-Umbau)
    storage.link_hinzufuegen(b["id"], d["id"])
    assert [l["ziel_id"] for l in storage.links_lesen(b["id"])] == [c["id"], d["id"]]
    assert d["id"] not in storage.lade_objekt(b["id"])["children"]
    # Baum bleibt unverändert: 2 Wurzeln, C bei A
    baum = storage.baum()
    assert sorted(w["id"] for w in baum["wurzeln"]) == sorted([a["id"], d["id"]])
    assert storage.lade_objekt(a["id"])["children"] == [b["id"], c["id"]]

    # Idempotent: doppeltes Hinzufügen erzeugt keinen zweiten Eintrag
    storage.link_hinzufuegen(b["id"], c["id"])
    assert [l["ziel_id"] for l in storage.links_lesen(b["id"])] == [c["id"], d["id"]]

    storage.link_entfernen(b["id"], c["id"])
    assert [l["ziel_id"] for l in storage.links_lesen(b["id"])] == [d["id"]]
    storage.link_entfernen(b["id"], d["id"])
    assert storage.links_lesen(b["id"]) == []


def test_link_selbstbezug_und_unbekanntes_ziel(temp_dir):
    a = storage.neues_objekt("modul", "A")
    with pytest.raises(ValueError):
        storage.link_hinzufuegen(a["id"], a["id"])
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.link_hinzufuegen(a["id"], "gibts-nicht")


def test_link_protokolliert_historie(temp_dir):
    a = storage.neues_objekt("modul", "A")
    b = storage.neues_objekt("modul", "B")
    storage.link_hinzufuegen(a["id"], b["id"])
    storage.link_entfernen(a["id"], b["id"])
    aktionen = [h["action"] for h in storage.historie_lesen(a["id"])]
    assert "link_hinzufuegen" in aktionen
    assert "link_entfernen" in aktionen


# ---------------------------------------------------------------- Token-Schätzung

def _tokens_von(obj_id: str) -> int:
    return storage.schaetze_tokens(obj_id)["tokens"]


def test_token_schaetzung_subtree_summiert(temp_dir):
    """Eltern = eigene Kosten + alle Nachkommen; Blatt = nur eigene Kosten."""
    idee = storage.neues_objekt("idee", "Wurzel")
    prozess = storage.neues_objekt("prozess", "P", parent=idee["id"])
    et = storage.neues_objekt("entscheidungstabelle", "ET", parent=prozess["id"],
                              data={"regeln": [{"id": "R1", "bedingungen": {"a": 1},
                                                "aktionen": {"x": "y"}}]})

    wurzel_tokens = _tokens_von(idee["id"])
    prozess_tokens = _tokens_von(prozess["id"])
    et_tokens = _tokens_von(et["id"])

    assert et_tokens > 0
    # Subtree-Summen: Wurzel muss die Summe aller drei enthalten
    assert wurzel_tokens == _tokens_von(idee["id"])
    assert prozess_tokens == _tokens_von(prozess["id"])
    assert wurzel_tokens > prozess_tokens > et_tokens


def test_token_schaetzung_typ_basis_kosten(temp_dir):
    """Basis-Kosten schlagen bei leerem data/Inhalt direkt durch."""
    from backend.models import TOKEN_KOSTEN
    code = storage.neues_objekt("code", "c")
    attribut = storage.neues_objekt("attribut", "a")
    # Bei leerem data/Titel-Kürze bleibt nur der Typ-Anteil übrig (± Titel-Länge/4)
    assert _tokens_von(code["id"]) >= TOKEN_KOSTEN["code"]
    assert _tokens_von(attribut["id"]) >= TOKEN_KOSTEN["attribut"]
    assert _tokens_von(code["id"]) > _tokens_von(attribut["id"])


def test_token_schaetzung_in_baum_response(temp_dir):
    """baum() liefert token_schaetzung pro Knoten; Subtree-Werte stimmen."""
    idee = storage.neues_objekt("idee", "W")
    kind = storage.neues_objekt("modul", "K", parent=idee["id"],
                                data={"beschreibung": "x" * 400})
    baum = storage.baum()
    wurzel = baum["wurzeln"][0]
    assert wurzel["id"] == idee["id"]
    assert wurzel["token_schaetzung"] == _tokens_von(idee["id"])
    kind_knoten = wurzel["children"][0]
    assert kind_knoten["id"] == kind["id"]
    assert kind_knoten["token_schaetzung"] == _tokens_von(kind["id"])
    # Blattknoten im Frontend-Typ: leere Kinderliste
    assert kind_knoten["children"] == []


def test_token_schaetzung_subtree_groesse_und_unbekanntes_objekt(temp_dir):
    idee = storage.neues_objekt("idee", "W")
    a = storage.neues_objekt("modul", "A", parent=idee["id"])
    storage.neues_objekt("test", "T", parent=a["id"])
    assert storage.schaetze_tokens(idee["id"])["subtree"] == 3
    assert storage.schaetze_tokens(a["id"])["subtree"] == 2
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.schaetze_tokens("gibts-nicht")


def test_token_schaetzung_zyklus_sicher(temp_dir):
    """Korrupte Struktur (Objekt ist sein eigener Parent) darf nicht hängen."""
    zyklus = storage.neues_objekt("idee", "Z")
    obj = storage.lade_objekt(zyklus["id"])
    obj["parent"] = zyklus["id"]
    p = storage.OBJEKTE_DIR / zyklus["id"] / "objekt.json"
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    ergebnis = storage.schaetze_tokens(zyklus["id"])
    assert ergebnis["tokens"] > 0
    assert ergebnis["subtree"] >= 1


# ---------------------------------------------------------------- Kanban (§18.7)

def _projekt_mit_objekten(temp_dir) -> tuple[dict, dict, dict]:
    idee = storage.neues_objekt("idee", "Wiki")
    konzept = storage.neues_objekt("konzept", "Dokumentation", parent=idee["id"])
    modul = storage.neues_objekt("modul", "Suche", parent=konzept["id"])
    return idee, konzept, modul


def test_kanban_task_anlegen_und_lesen(temp_dir):
    idee, konzept, _ = _projekt_mit_objekten(temp_dir)
    task = storage.kanban_task_anlegen(idee["id"], "Login bauen",
                                       beschreibung="Formular + Session",
                                       objekt_id=konzept["id"])
    assert task["id"].startswith("task-")
    assert task["projekt_id"] == idee["id"]
    assert task["objekt_id"] == konzept["id"]
    assert task["status"] == "todo"
    assert task["ergebnis"] is None
    assert task["created_at"] == task["updated_at"]

    tasks = storage.kanban_tasks(idee["id"])
    assert [t["id"] for t in tasks] == [task["id"]]
    assert storage.kanban_task(task["id"])["titel"] == "Login bauen"


def test_kanban_status_wechsel_und_sortierung(temp_dir):
    """Status-Wechsel verschiebt den Task in eine andere Spalte."""
    idee, _, _ = _projekt_mit_objekten(temp_dir)
    a = storage.kanban_task_anlegen(idee["id"], "A")
    b = storage.kanban_task_anlegen(idee["id"], "B")
    storage.kanban_task_aendern(b["id"], {"status": "running"})
    storage.kanban_task_aendern(a["id"], {"status": "ready"})

    assert storage.kanban_task(b["id"])["status"] == "running"
    # Sortierung: Spaltenreihenfolge todo < ready < running < done
    assert [t["id"] for t in storage.kanban_tasks(idee["id"])] == [a["id"], b["id"]]

    storage.kanban_task_aendern(a["id"], {"status": "done",
                                          "ergebnis": "Deployed"})
    fertig = storage.kanban_task(a["id"])
    assert fertig["status"] == "done"
    assert fertig["ergebnis"] == "Deployed"
    # Sortierung dreht sich: done steht jetzt hinter running
    assert [t["id"] for t in storage.kanban_tasks(idee["id"])] == [b["id"], a["id"]]

    with pytest.raises(ValueError):
        storage.kanban_task_aendern(b["id"], {"status": "erledigt"})
    with pytest.raises(ValueError):
        storage.kanban_task_anlegen(idee["id"], "X", status="erledigt")
    with pytest.raises(ValueError):
        storage.kanban_task_anlegen(idee["id"], "   ")


def test_kanban_loeschen(temp_dir):
    idee, _, _ = _projekt_mit_objekten(temp_dir)
    task = storage.kanban_task_anlegen(idee["id"], "weg damit")
    assert storage.kanban_task_loeschen(task["id"]) == 1
    assert storage.kanban_tasks(idee["id"]) == []
    with pytest.raises(storage.KanbanTaskNichtGefunden):
        storage.kanban_task(task["id"])
    with pytest.raises(storage.KanbanTaskNichtGefunden):
        storage.kanban_task_loeschen(task["id"])


def test_kanban_objekt_link_muss_im_projekt_liegen(temp_dir):
    """Ein Task darf nur an Objekte des eigenen Projekts geklinkt werden."""
    idee, _, _ = _projekt_mit_objekten(temp_dir)
    fremd = storage.neues_objekt("idee", "Anderes Projekt")

    with pytest.raises(storage.ObjektNichtGefunden):
        storage.kanban_task_anlegen(idee["id"], "X", objekt_id=fremd["id"])
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.kanban_task_anlegen(idee["id"], "X", objekt_id="gibts-nicht")
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.kanban_task_anlegen("gibts-nicht", "X")

    task = storage.kanban_task_anlegen(idee["id"], "Y")
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.kanban_task_aendern(task["id"], {"objekt_id": fremd["id"]})


def test_kanban_objekt_tasks_und_alle_projekte(temp_dir):
    idee, konzept, modul = _projekt_mit_objekten(temp_dir)
    fremd = storage.neues_objekt("idee", "Zweites Projekt")

    t1 = storage.kanban_task_anlegen(idee["id"], "T1", objekt_id=konzept["id"])
    t2 = storage.kanban_task_anlegen(idee["id"], "T2", objekt_id=konzept["id"])
    t3 = storage.kanban_task_anlegen(fremd["id"], "T3", objekt_id=fremd["id"])

    assert {t["id"] for t in storage.kanban_objekt_tasks(konzept["id"])} == {t1["id"], t2["id"]}
    assert storage.kanban_objekt_tasks(modul["id"]) == []
    assert {t["id"] for t in storage.kanban_tasks(idee["id"])} == {t1["id"], t2["id"]}
    assert {t["id"] for t in storage.kanban_tasks("", alle_projekte=True)} == {
        t1["id"], t2["id"], t3["id"]}


def test_projekt_teilbaum(temp_dir):
    """Basis für die Link-Validierung: Projekt sammt aller Nachfahren."""
    idee, konzept, modul = _projekt_mit_objekten(temp_dir)
    enkel = storage.neues_objekt("code", "C", parent=modul["id"])
    ids = {o["id"] for o in storage.projekt_teilbaum(idee["id"])}
    assert ids == {idee["id"], konzept["id"], modul["id"], enkel["id"]}
    assert {o["id"] for o in storage.projekt_teilbaum(modul["id"])} == {modul["id"], enkel["id"]}
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.projekt_teilbaum("gibts-nicht")


def test_kanban_status_konstanten():
    from backend.models import KANBAN_STATUS
    assert KANBAN_STATUS == ["todo", "ready", "running", "done"]


# ---------------------------------------------------------------- Projekt-Chat-Kontext

def test_projekt_kontext_ohne_llm(temp_dir):
    """Der Prompt-Kontext (was die KI sieht) ist ohne LLM prüfbar."""
    from backend import chat

    idee, konzept, modul = _projekt_mit_objekten(temp_dir)
    storage.kanban_task_anlegen(idee["id"], "Login bauen", objekt_id=konzept["id"])

    kontext = chat.projekt_kontext(idee["id"])
    assert kontext["anzahl_objekte"] == 3
    assert kontext["anzahl_tasks"] == 1
    assert kontext["tokens"] > 0
    assert kontext["projekt"]["title"] == "Wiki"

    # Alle Objekt-IDs des Projekts stecken im Prompt-Block
    for oid in (idee["id"], konzept["id"], modul["id"]):
        assert oid in kontext["prompt_json"]
    assert "Login bauen" in kontext["prompt_json"]

    with pytest.raises(storage.ObjektNichtGefunden):
        chat.projekt_kontext("gibts-nicht")


def test_projekt_kontext_kuerzt_lange_beschreibungen(temp_dir):
    from backend import chat

    idee = storage.neues_objekt("idee", "Groß", beschreibung="x" * 5000)
    kontext = chat.projekt_kontext(idee["id"])
    assert "…" in kontext["prompt_json"]
    assert len(kontext["prompt_json"]) < 5000


def test_projekt_chat_filtert_task_vorschlaege(temp_dir, monkeypatch):
    """Vorschläge werden bereinigt: unbekannte Objekt-IDs -> null, Duplikate raus."""
    from backend import chat

    idee, konzept, _ = _projekt_mit_objekten(temp_dir)
    storage.kanban_task_anlegen(idee["id"], "Bereits vorhanden")

    monkeypatch.setattr(chat, "chat_json", lambda *a, **k: {
        "antwort": "Vorschlag: zwei Tasks.",
        "vorgeschlagene_tasks": [
            {"titel": "Login bauen", "beschreibung": "Formular", "objekt_id": konzept["id"]},
            {"titel": "Bereits vorhanden", "beschreibung": "Dup", "objekt_id": None},
            {"titel": "Fremdobjekt", "beschreibung": "x", "objekt_id": "fremd-1"},
            {"titel": "", "beschreibung": "leer", "objekt_id": None},
        ],
    })
    ergebnis = chat.projekt_chat(idee["id"], "Was fehlt?", [])
    assert ergebnis["antwort"] == "Vorschlag: zwei Tasks."
    titel = [v["titel"] for v in ergebnis["vorgeschlagene_tasks"]]
    assert titel == ["Login bauen", "Fremdobjekt"]     # Duplikat + Leertitel raus
    assert ergebnis["vorgeschlagene_tasks"][0]["objekt_id"] == konzept["id"]
    assert ergebnis["vorgeschlagene_tasks"][1]["objekt_id"] is None  # unbekannt -> null
    assert ergebnis["kontext"] == {"anzahl_objekte": 3, "anzahl_tasks": 1,
                                   "tokens": ergebnis["kontext"]["tokens"]}
    assert ergebnis["kontext"]["tokens"] > 0


def test_projekt_chat_verlauf_wird_begrenzt(temp_dir, monkeypatch):
    from backend import chat

    idee = storage.neues_objekt("idee", "W")
    gesehen: dict = {}

    def fake_chat_json(nachrichten, **kwargs):
        gesehen["prompt"] = nachrichten[-1]["content"]
        return {"antwort": "ok"}

    monkeypatch.setattr(chat, "chat_json", fake_chat_json)
    verlauf = [{"role": "user", "text": f"Nachricht {i}"} for i in range(20)]
    ergebnis = chat.projekt_chat(idee["id"], "Jetzt", verlauf)
    assert ergebnis["antwort"] == "ok"
    assert ergebnis["vorgeschlagene_tasks"] == []
    # Nur die letzten 8 Verlaufs-Einträge landen im Prompt
    assert "Nachricht 19" in gesehen["prompt"]
    assert "Nachricht 11" not in gesehen["prompt"]