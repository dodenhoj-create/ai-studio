# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für das A2A-Routing des Projekt-Chats (Konzept §18.2 / §18.6).

Netzwerkfrei: der A2A-Client wird auf Transport-Ebene (`_rpc`) gefälscht bzw.
`a2a_client.sende` gemonkeypatcht, der direkte LLM-Call über `llm.chat`.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import a2a_client, chat, config, llm, storage  # noqa: E402

# Was der Sidecar-Agent real liefern würde: die Nutzlast des Projekt-Chats.
NUTZLAST = {
    "antwort": "Der Annahme-Prozess ist noch nicht verfeinert.",
    "vorgeschlagene_tasks": [
        {"titel": "Annahme-Prozess verfeinern",
         "beschreibung": "Entscheidungstabelle für die Bonitätsprüfung anlegen.",
         "objekt_id": "idee-1"},
        {"titel": "Annahme-Prozess verfeinern", "beschreibung": "Duplikat"},
    ],
}


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage auf Temp-Verzeichnis umbiegen (wie in test_storage.py)."""
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def projekt(temp_dir):
    """Ein Mini-Projekt + ein Kanban-Task als Chat-Kontext."""
    idee = storage.neues_objekt("idee", "Test-Idee", beschreibung="Wurzel")
    storage.neues_objekt("attribut", "schnell", parent=idee["id"])
    storage.kanban_task_anlegen(idee["id"], "Bestehender Task")
    return idee["id"]


@pytest.fixture()
def a2a_an(monkeypatch):
    """A2A-Routing einschalten (config-Attribut, das chat.py liest)."""
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", True)


# ------------------------------------------------------------------ A2A-Client

def test_client_konfiguration_aus_env(monkeypatch):
    monkeypatch.setenv("A2A_SIDECAR_ENABLED", "true")
    monkeypatch.setenv("A2A_SIDECAR_URL", "http://sidecar:9903/")
    monkeypatch.setenv("A2A_SIDECAR_TOKEN", "t")
    monkeypatch.setenv("A2A_TIMEOUT", "42")
    assert a2a_client.aktiv() is True
    assert a2a_client.basis_url() == "http://sidecar:9903"      # Slash entfernt
    assert a2a_client.token() == "t"
    assert a2a_client.timeout() == 42.0


@pytest.mark.parametrize("wert,erwartet", [("true", True), ("1", True), ("yes", True),
                                           ("false", False), ("", False), ("quatsch", False)])
def test_client_aktiv_flag(monkeypatch, wert, erwartet):
    monkeypatch.setenv("A2A_SIDECAR_ENABLED", wert)
    assert a2a_client.aktiv() is erwartet


def test_client_antwort_aus_status_message():
    task = {"id": "t1", "contextId": "c1",
            "status": {"state": "TASK_STATE_COMPLETED",
                       "message": {"parts": [{"text": "Hallo"}, {"text": "Welt"}]}}}
    assert a2a_client.antwort_text(task) == "Hallo\nWelt"
    assert a2a_client.zustand(task) == "TASK_STATE_COMPLETED"


def test_client_antwort_fallback_auf_artifacts():
    """Manche Peers liefern den Text nur als Artifact (Hermes tut beides)."""
    task = {"status": {"state": "TASK_STATE_COMPLETED"},
            "artifacts": [{"artifactId": "a", "parts": [{"text": "  nur artifact  "}]}]}
    assert a2a_client.antwort_text(task) == "nur artifact"


def test_client_entpackt_v1_task_huelle():
    """A2A 1.0 antwortet mit {"task": {...}} — muss entpackt werden."""
    roh = {"task": {"status": {"state": "TASK_STATE_COMPLETED",
                               "message": {"parts": [{"text": "ok"}]}}}}
    entpackt = a2a_client._entpacke(roh)
    assert a2a_client.antwort_text(entpackt) == "ok"


def test_client_sende_schickt_jsonrpc(monkeypatch):
    """message/send mit Bearer-Token, v1.0-Message und blocking-Konfiguration."""
    gesehen: dict = {}

    def fake_rpc(methode, params, *, zeitlimit=None):
        gesehen.update(methode=methode, params=params, zeitlimit=zeitlimit)
        return {"task": {"id": "task-1", "contextId": params["message"]["contextId"],
                         "status": {"state": "TASK_STATE_COMPLETED",
                                    "message": {"parts": [{"text": "erledigt"}]}}}}

    monkeypatch.setattr(a2a_client, "_rpc", fake_rpc)
    monkeypatch.setattr(a2a_client, "agent_name", lambda: "hermes-test")
    ergebnis = a2a_client.sende("mach was")
    assert gesehen["methode"] == "message/send"
    msg = gesehen["params"]["message"]
    assert msg["role"] == "user"
    assert msg["parts"] == [{"kind": "text", "text": "mach was"}]
    assert gesehen["params"]["configuration"] == {"blocking": True}
    # contextId in der Message (v1.0) und frisch je Aufruf.
    assert msg["contextId"] == ergebnis["context_id"]
    assert msg["contextId"].startswith("aistudio-prod")
    assert ergebnis["text"] == "erledigt"
    assert ergebnis["zustand"] == "TASK_STATE_COMPLETED"
    assert ergebnis["agent"] == "hermes-test"


def test_client_sende_fehlender_status_ist_fehler(monkeypatch):
    monkeypatch.setattr(a2a_client, "_rpc", lambda *a, **k: {"task": {
        "status": {"state": "TASK_STATE_REJECTED",
                   "message": {"parts": [{"text": "Anti-loop protection"}]}}}})
    with pytest.raises(a2a_client.A2AFehler, match="TASK_STATE_REJECTED"):
        a2a_client.sende("nochmal")


def test_client_sende_leere_antwort_ist_fehler(monkeypatch):
    monkeypatch.setattr(a2a_client, "_rpc", lambda *a, **k: {"task": {
        "status": {"state": "TASK_STATE_COMPLETED"}}})
    with pytest.raises(a2a_client.A2AFehler, match="leere Antwort"):
        a2a_client.sende("hi")


def test_client_401_ist_klare_fehlermeldung(monkeypatch):
    import httpx

    def fake_post(url, **kwargs):
        return httpx.Response(401, text="unauthorized",
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(a2a_client.A2AFehler, match="401"):
        a2a_client.sende("hi")


def test_client_jsonrpc_error_wird_fehler(monkeypatch):
    import httpx

    def fake_post(url, **kwargs):
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1,
                                         "error": {"code": -32600, "message": "bad"}},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(a2a_client.A2AFehler, match="JSON-RPC-Fehler"):
        a2a_client.sende("hi")


# ------------------------------------------------------------------ Routing

def test_projekt_chat_ohne_a2a_geht_direkt_zum_llm(projekt, monkeypatch):
    """Ohne A2A_SIDECAR_ENABLED bleibt alles wie vorher (direkter LLM-Call)."""
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", False)
    monkeypatch.setattr(a2a_client, "sende",
                        lambda *a, **k: pytest.fail("Sidecar darf nicht gerufen werden"))
    monkeypatch.setattr(llm, "chat", lambda *a, **k: json.dumps(NUTZLAST))

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_LLM
    assert ergebnis["antwort"] == NUTZLAST["antwort"]
    assert "warnung" not in ergebnis


def test_projekt_chat_ueber_sidecar(projekt, a2a_an, monkeypatch):
    """Mit A2A: die Antwort kommt aus dem Sidecar, nicht vom direkten LLM."""
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(NUTZLAST), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "task-9", "context_id": "ctx-9", "agent": "hermes-test"})
    monkeypatch.setattr(llm, "chat",
                        lambda *a, **k: pytest.fail("LLM darf nicht gerufen werden"))

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_A2A
    assert ergebnis["antwort"] == NUTZLAST["antwort"]
    assert "warnung" not in ergebnis


def test_projekt_chat_sidecar_prompt_enthaelt_projekt_kontext(projekt, a2a_an, monkeypatch):
    """Der Agent bekommt Projekt-JSON + Schema (er darf nicht selbst nachschlagen)."""
    gesehen: dict = {}

    def fake_sende(text, **kwargs):
        gesehen["text"] = text
        return {"text": json.dumps({"antwort": "nur Text",
                                    "vorgeschlagene_tasks": []}),
                "zustand": "TASK_STATE_COMPLETED",
                "task_id": "t", "context_id": "c", "agent": None}

    monkeypatch.setattr(a2a_client, "sende", fake_sende)
    chat.projekt_chat(projekt, "Was fehlt?")
    text = gesehen["text"]
    assert "Test-Idee" in text
    assert "vorgeschlagene_tasks" in text          # Antwort-Schema mitgeschickt
    assert "Was fehlt?" in text
    assert '"id"' in text                          # Objekt-IDs für objekt_id


def test_projekt_chat_fallback_bei_sidecar_fehler(projekt, a2a_an, monkeypatch):
    """Sidecar down → direkter LLM-Call, Response weist die Quelle aus."""
    def kaputt(*a, **k):
        raise a2a_client.A2AFehler("A2A-Netzwerkfehler: ConnectError")

    monkeypatch.setattr(a2a_client, "sende", kaputt)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: json.dumps(NUTZLAST))

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_LLM
    assert ergebnis["antwort"] == NUTZLAST["antwort"]
    assert "ConnectError" in ergebnis["warnung"]
    assert ergebnis["aktionen"]                       # Aktionen trotzdem gefüllt


def test_projekt_chat_fallback_bei_unparsebarer_sidecar_antwort(projekt, a2a_an, monkeypatch):
    """Sidecar antwortet Text ohne JSON → Fallback statt 502."""
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": "Da ist gar kein JSON drin.", "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})
    monkeypatch.setattr(llm, "chat", lambda *a, **k: json.dumps(NUTZLAST))

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_LLM
    assert "kein JSON" in ergebnis["warnung"]


def test_projekt_chat_aktionen_aus_vorschlaegen(projekt, a2a_an, monkeypatch):
    """§18.5: jeder bereinigte Vorschlag wird eine 'create_task'-Aktion."""
    idee_id = projekt
    nutzlast = {"antwort": "ok", "vorgeschlagene_tasks": [
        {"titel": "Annahme-Prozess verfeinern", "beschreibung": "x",
         "objekt_id": idee_id},
        {"titel": "Annahme-Prozess verfeinern", "beschreibung": "Duplikat"},
        {"titel": "Zweiter Task", "beschreibung": "y", "objekt_id": None}]}
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(nutzlast), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    # Duplikat-Titel wird verworfen → genau 2 Vorschläge/Aktionen.
    assert [v["titel"] for v in ergebnis["vorgeschlagene_tasks"]] == \
        ["Annahme-Prozess verfeinern", "Zweiter Task"]
    aktion = ergebnis["aktionen"][0]
    assert aktion["aktion"] == "create_task"
    assert aktion["beschreibung"] == "x"
    assert aktion["objekt_id"] == idee_id
    assert aktion["bestaetigt"] is False
    assert aktion["quelle"] == chat.QUELLE_A2A
    assert len(ergebnis["aktionen"]) == 2


def test_projekt_chat_sidecar_info_im_response(projekt, a2a_an, monkeypatch):
    """Der Response benennt den Sidecar, damit die Quelle prüfbar ist."""
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(NUTZLAST), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "task-9", "context_id": "ctx-9", "agent": "hermes-test"})

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["sidecar"] == {"agent": "hermes-test", "task_id": "task-9",
                                   "context_id": "ctx-9"}


def test_projekt_chat_ungueltige_objekt_id_wird_genullt(projekt, a2a_an, monkeypatch):
    """Eine ID, die nicht zum Projekt gehört, darf nicht durchrutschen."""
    nutzlast = {"antwort": "ok", "vorgeschlagene_tasks": [
        {"titel": "Fremd", "beschreibung": "x", "objekt_id": "idee-fremd"}]}
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(nutzlast), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["vorgeschlagene_tasks"][0]["objekt_id"] is None
    assert ergebnis["aktionen"][0]["objekt_id"] is None


def test_projekt_chat_doppelte_tasks_werden_gefiltert(projekt, a2a_an, monkeypatch):
    """Bereits existierende Task-Titel kommen nicht als Vorschlag zurück."""
    nutzlast = {"antwort": "ok", "vorgeschlagene_tasks": [
        {"titel": "Bestehender Task", "beschreibung": "gibt es schon"}]}
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(nutzlast), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["vorgeschlagene_tasks"] == []
    assert ergebnis["aktionen"] == []


def test_projekt_chat_textantwort_ohne_antwort_feld(projekt, a2a_an, monkeypatch):
    """Fehlt 'antwort', wird die Rohantwort als Text gerettet statt zu werfen."""
    nutzlast = {"irgendwas": "kein antwort-Feld", "vorgeschlagene_tasks": []}
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": json.dumps(nutzlast), "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert "kein antwort-Feld" in ergebnis["antwort"]


def test_projekt_chat_json_in_markdown_fence(projekt, a2a_an, monkeypatch):
    """Agenten verpacken JSON gern in ```-Fences — muss trotzdem klappen."""
    monkeypatch.setattr(a2a_client, "sende", lambda *a, **k: {
        "text": "```json\n" + json.dumps(NUTZLAST) + "\n```",
        "zustand": "TASK_STATE_COMPLETED",
        "task_id": "t", "context_id": "c", "agent": None})

    ergebnis = chat.projekt_chat(projekt, "Was fehlt?")
    assert ergebnis["quelle"] == chat.QUELLE_A2A
    assert ergebnis["antwort"] == NUTZLAST["antwort"]



def test_client_sende_text_parts_werden_zusammengefuegt(monkeypatch):
    """Mehrere Text-Parts sind eine Antwort — nicht nur der erste."""
    monkeypatch.setattr(a2a_client, "_rpc", lambda *a, **k: {"task": {
        "id": "t", "contextId": "c",
        "status": {"state": "TASK_STATE_COMPLETED",
                   "message": {"parts": [{"kind": "text", "text": "Teil 1"},
                                         {"kind": "text", "text": "Teil 2"}]}}}})
    assert a2a_client.sende("hi")["text"] == "Teil 1\nTeil 2"


def test_client_sende_leere_nachricht_ist_fehler():
    with pytest.raises(a2a_client.A2AFehler, match="Leere A2A-Nachricht"):
        a2a_client.sende("   ")
