# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für die Agentic Actions des Projekt-Chats (Konzept §18.5, Schritt 3).

Netzwerkfrei: `llm.chat`/`a2a_client.sende` werden gemonkeypatcht, Storage läuft
auf einem Temp-Verzeichnis. Geprüft werden Generierung, Validierung und
Filterung der strukturierten Aktionen.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import a2a_client, chat, config, llm, storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def projekt(temp_dir):
    """Mini-Projekt mit zwei Knoten + einem bestehenden Task."""
    idee = storage.neues_objekt("idee", "Test-Idee", beschreibung="Wurzel")
    konzept = storage.neues_objekt("konzept", "Login-Konzept", parent=idee["id"])
    storage.kanban_task_anlegen(idee["id"], "Bestehender Task")
    return {"idee": idee["id"], "konzept": konzept["id"]}


@pytest.fixture()
def ohne_a2a(monkeypatch):
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", False)


def _llm_antwort(monkeypatch, nutzlast: dict):
    monkeypatch.setattr(llm, "chat", lambda *a, **k: json.dumps(nutzlast))


# --------------------------------------------------------------- _aktionen


def test_navigate_und_expand_werden_uebernommen(projekt):
    """Gültige Canvas-Aktionen kommen unverändert (samt quelle) durch."""
    kontext = chat.projekt_kontext(projekt["idee"])
    roh = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "expand", "node": projekt["konzept"]},
        {"aktion": "navigate", "node": projekt["konzept"]},
        {"aktion": "collapse", "node": projekt["idee"]},
    ]}
    aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
    assert [a["aktion"] for a in aktionen] == ["expand", "navigate", "collapse"]
    assert aktionen[0]["node"] == projekt["konzept"]
    assert all(a["quelle"] == chat.QUELLE_LLM for a in aktionen)
    assert all(a["bestaetigt"] is False for a in aktionen)
    assert verworfen == []


def test_navigate_auf_unbekannten_node_wird_gefiltert(projekt):
    """Ein Node, der nicht im Projekt liegt, fliegt raus — Antwort bleibt."""
    kontext = chat.projekt_kontext(projekt["idee"])
    roh = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "navigate", "node": "idee-fremd"},
        {"aktion": "navigate", "node": projekt["idee"]},
        {"aktion": "expand", "node": None},
        {"aktion": "springe", "node": projekt["idee"]},
    ]}
    aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
    assert [a["node"] for a in aktionen] == [projekt["idee"]]
    assert len(verworfen) == 3
    assert any("unbekannter node" in v for v in verworfen)
    assert any("unbekannte Aktion" in v for v in verworfen)


def test_highlight_filtert_einzelne_ungueltige_nodes(projekt):
    """Die Aktion bleibt, nur die fremde ID wird entfernt; Duplikate auch."""
    kontext = chat.projekt_kontext(projekt["idee"])
    roh = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "highlight", "reason": "noch nicht verfeinert",
         "nodes": [projekt["konzept"], "idee-fremd", projekt["konzept"],
                   projekt["idee"]]},
    ]}
    aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
    assert aktionen[0]["nodes"] == [projekt["konzept"], projekt["idee"]]
    assert aktionen[0]["reason"] == "noch nicht verfeinert"
    assert verworfen == []


def test_highlight_ohne_nodes_wird_gefiltert(projekt):
    """Leeres nodes-Array = ungültig (§18.5-Anforderung)."""
    kontext = chat.projekt_kontext(projekt["idee"])
    for kaputt in ([], ["unbekannt"], None, "kein-array"):
        roh = {"antwort": "ok", "vorgeschlagene_tasks": [],
               "aktionen": [{"aktion": "highlight", "nodes": kaputt}]}
        aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
        assert aktionen == [], kaputt
        assert verworfen, kaputt


def test_create_child_validierung(projekt):
    """parent + type müssen stimmen, sonst keine Aktion."""
    kontext = chat.projekt_kontext(projekt["idee"])
    roh = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "create_child", "parent": projekt["idee"], "type": "konzept",
         "title": "Neues Konzept", "beschreibung": "was"},
        {"aktion": "create_child", "parent": "idee-fremd", "type": "konzept",
         "title": "Fremder Parent"},
        {"aktion": "create_child", "parent": projekt["idee"],
         "type": "quatsch", "title": "Falscher Typ"},
        {"aktion": "create_child", "parent": projekt["idee"], "type": "modul",
         "title": "   "},
    ]}
    aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
    assert len(aktionen) == 1
    a = aktionen[0]
    assert (a["aktion"], a["parent"], a["type"], a["titel"], a["beschreibung"]) == \
        ("create_child", projekt["idee"], "konzept", "Neues Konzept", "was")
    assert len(verworfen) == 3


def test_create_task_leerer_titel_und_duplikat_werden_gefiltert(projekt):
    kontext = chat.projekt_kontext(projekt["idee"])
    roh = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "create_task", "titel": "Neu"},
        {"aktion": "create_task", "titel": "Bestehender Task"},
        {"aktion": "create_task", "titel": ""},
        {"aktion": "create_task", "titel": "Mit Objekt",
         "objekt_id": projekt["konzept"]},
        {"aktion": "create_task", "titel": "Mit fremdem Objekt",
         "objekt_id": "idee-fremd"},
    ]}
    aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
    assert [a["titel"] for a in aktionen] == ["Neu", "Mit Objekt", "Mit fremdem Objekt"]
    assert aktionen[1]["objekt_id"] == projekt["konzept"]
    # Fremde objekt_id wird genullt, die Aktion bleibt erhalten.
    assert aktionen[2]["objekt_id"] is None
    assert len(verworfen) == 2


def test_vorschlaege_werden_create_task_aktionen(projekt):
    """Bestehendes Verhalten bleibt: jeder Vorschlag = eine Aktion."""
    kontext = chat.projekt_kontext(projekt["idee"])
    vorschlaege = [{"titel": "Vorschlag A", "beschreibung": "b",
                    "objekt_id": projekt["idee"]}]
    aktionen, verworfen = chat._aktionen(
        {"antwort": "ok", "vorgeschlagene_tasks": []}, kontext, vorschlaege,
        chat.QUELLE_A2A)
    assert len(aktionen) == 1
    assert aktionen[0] == {"aktion": "create_task", "quelle": chat.QUELLE_A2A,
                           "bestaetigt": False, "titel": "Vorschlag A",
                           "beschreibung": "b", "objekt_id": projekt["idee"]}
    assert verworfen == []


def test_aktionen_obergrenze(projekt):
    """Mehr als AKTIONEN_MAX Aktionen werden abgeschnitten."""
    kontext = chat.projekt_kontext(projekt["idee"])
    roh = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "navigate", "node": projekt["idee"]}
        for _ in range(chat.AKTIONEN_MAX + 4)]}
    aktionen, verworfen = chat._aktionen(roh, kontext, [], chat.QUELLE_LLM)
    assert len(aktionen) == chat.AKTIONEN_MAX
    assert verworfen


def test_aktionsnamen_sind_vollstaendig(projekt):
    """§18.5: alle fünf geforderten Aktionsarten sind erlaubt."""
    assert set(chat.AKTION_ARTEN) == {
        "navigate", "expand", "collapse", "create_child", "create_task",
        "highlight"}


# ------------------------------------------------------------------ End-to-End


def test_projekt_chat_liefert_canvas_aktionen(projekt, ohne_a2a, monkeypatch):
    """Der direkte LLM-Call reicht Aktionen bis in die Chat-Antwort durch."""
    _llm_antwort(monkeypatch, {
        "antwort": "Das Konzept ist noch nicht verfeinert.",
        "vorgeschlagene_tasks": [
            {"titel": "Konzept verfeinern", "beschreibung": "x",
             "objekt_id": projekt["konzept"]}],
        "aktionen": [
            {"aktion": "expand", "node": projekt["idee"]},
            {"aktion": "navigate", "node": projekt["konzept"]},
            {"aktion": "highlight", "nodes": [projekt["konzept"]],
             "reason": "noch Entwurf"},
            {"aktion": "navigate", "node": "idee-fremd"},
        ],
    })
    ergebnis = chat.projekt_chat(projekt["idee"], "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_LLM
    assert ergebnis["antwort"] == "Das Konzept ist noch nicht verfeinert."
    assert [a["aktion"] for a in ergebnis["aktionen"]] == \
        ["create_task", "expand", "navigate", "highlight"]
    assert ergebnis["aktionen"][0]["titel"] == "Konzept verfeinern"
    assert ergebnis["aktionen"][-1]["reason"] == "noch Entwurf"
    # Die ungültige navigate-Aktion wird ausgewiesen, blockiert aber nichts.
    assert ergebnis["aktionen_verworfen"]
    assert "idee-fremd" in ergebnis["aktionen_verworfen"][0]


def test_projekt_chat_ohne_aktionen(projekt, ohne_a2a, monkeypatch):
    """Reine Erklärungsantworten bleiben aktionslos (Liste leer, kein Key)."""
    _llm_antwort(monkeypatch, {"antwort": "Alles gut.", "vorgeschlagene_tasks": []})
    ergebnis = chat.projekt_chat(projekt["idee"], "Wie steht es?")
    assert ergebnis["aktionen"] == []
    assert "aktionen_verworfen" not in ergebnis


def test_projekt_chat_aktionen_ueber_sidecar(projekt, monkeypatch):
    """A2A-Pfad: der Sidecar liefert die Aktionen direkt mit."""
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", True)
    nutzlast = {"antwort": "ok", "vorgeschlagene_tasks": [], "aktionen": [
        {"aktion": "highlight", "nodes": [projekt["konzept"]],
         "reason": "Lücke"}]}
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(nutzlast), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})
    monkeypatch.setattr(llm, "chat",
                        lambda *a, **k: pytest.fail("LLM darf nicht gerufen werden"))
    ergebnis = chat.projekt_chat(projekt["idee"], "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_A2A
    assert [a["aktion"] for a in ergebnis["aktionen"]] == ["highlight"]
    assert ergebnis["aktionen"][0]["quelle"] == chat.QUELLE_A2A


def test_prompt_enthaelt_aktions_schema(projekt, ohne_a2a, monkeypatch):
    """Die KI muss wissen, welche Aktionen sie liefern darf."""
    gesehen: dict = {}

    def fake_chat(nachrichten, **kwargs):
        gesehen["prompt"] = nachrichten[-1]["content"]
        return json.dumps({"antwort": "ok", "vorgeschlagene_tasks": []})

    monkeypatch.setattr(llm, "chat", fake_chat)
    chat.projekt_chat(projekt["idee"], "Was fehlt?")
    prompt = gesehen["prompt"]
    for art in chat.AKTION_ARTEN:
        assert art in prompt, art
    assert "create_child" in prompt and '"parent"' in prompt
