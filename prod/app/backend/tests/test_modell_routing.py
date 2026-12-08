# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für das Modell-Routing je Aufgabe (Konzept §18.8).

Netzwerkfrei: die LLM-Aufrufe werden gemonkeypatcht und nur ihre
`model`-Argumente geprüft. Storage läuft auf einem Temp-Verzeichnis.

Geprüft wird die Zuordnung Aufgabe -> Modell:
- Chat (Projekt- und Objekt-Chat)  -> config.LLM_MODEL_CHAT
- Verfeinerung fachlich            -> config.LLM_MODEL_VERFEINERN
- Verfeinerung technisch           -> config.LLM_MODEL_VERFEINERN_TECHNISCH
- Code-Generierung                 -> config.LLM_MODEL_CODEGEN
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import chat, config, generator, main, storage  # noqa: E402

TECHNISCH = "kimi-k3"
FACHLICH = "deepseek-v4.1-flash"


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def modelle(monkeypatch):
    """Test-Routing: fachlich = deepseek, technisch/codegen = kimi."""
    monkeypatch.setattr(config, "LLM_MODEL_CHAT", FACHLICH)
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN", FACHLICH)
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN_TECHNISCH", TECHNISCH)
    monkeypatch.setattr(config, "LLM_MODEL_CODEGEN", TECHNISCH)
    return {"fachlich": FACHLICH, "technisch": TECHNISCH}


# ------------------------------------------------------------- Config-Defaults

def test_config_defaults_fallen_auf_llm_model_zurueck(monkeypatch):
    """Ohne KI_LLM_MODEL_*-Variablen routet alles auf das eine Default-Modell.

    `KI_LLM_MODEL` selbst wird mitgeräumt: Der frische config-Reload liest die
    OS-ENV — ohne delenv würde die Deploy-ENV (A/B: KI_LLM_MODEL=...) die
    Test-ENV überstimmen.
    """
    for name in ("KI_LLM_MODEL", "KI_LLM_MODEL_CHAT", "KI_LLM_MODEL_VERFEINERN",
                 "KI_LLM_MODEL_VERFEINERN_TECHNISCH", "KI_LLM_MODEL_CODEGEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KI_LLM_MODEL", "test-modell")
    neu = _config_neu_geladen()
    assert neu.LLM_MODEL == "test-modell"
    assert neu.LLM_MODEL_CHAT == "test-modell"
    assert neu.LLM_MODEL_VERFEINERN == "test-modell"
    assert neu.LLM_MODEL_VERFEINERN_TECHNISCH == "test-modell"
    assert neu.LLM_MODEL_CODEGEN == "test-modell"


def test_config_liest_eigene_variablen(monkeypatch):
    monkeypatch.setenv("KI_LLM_MODEL", "basis")
    monkeypatch.setenv("KI_LLM_MODEL_CHAT", "chat-modell")
    monkeypatch.setenv("KI_LLM_MODEL_CODEGEN", "code-modell")
    neu = _config_neu_geladen()
    assert neu.LLM_MODEL_CHAT == "chat-modell"
    assert neu.LLM_MODEL_CODEGEN == "code-modell"
    # Nicht gesetzte Aufgabe fällt auf LLM_MODEL zurück
    assert neu.LLM_MODEL_VERFEINERN == "basis"
    assert neu.LLM_MODEL_VERFEINERN_TECHNISCH == "basis"


def _config_neu_geladen():
    """config.py frisch auswerten — ENV-Variablen werden beim Import gelesen.

    Geladen unter eigenem Modulnamen (nicht `reload`), damit der bereits
    importierte `backend.config` und seine Aufrufer unangetastet bleiben.
    """
    import importlib.util
    pfad = Path(__file__).resolve().parent.parent / "config.py"
    spec = importlib.util.spec_from_file_location("config_frisch", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


# ------------------------------------------------------------------- Routing

@pytest.mark.parametrize("typ", ["idee", "konzept", "prozess", "attribut"])
def test_verfeinerung_fachlicher_typ_mit_verfeinern_modell(typ, modelle):
    assert generator.modell_fuer_verfeinerung(typ) == FACHLICH


@pytest.mark.parametrize("typ", sorted(generator.TECHNISCHE_TYPEN))
def test_verfeinerung_technischer_typ_mit_technik_modell(typ, modelle):
    assert generator.modell_fuer_verfeinerung(typ) == TECHNISCH


def test_technische_typen_enthalten_design_modul_datenmodell(modelle):
    assert {"design", "modul", "datenmodell"} <= generator.TECHNISCHE_TYPEN


def test_codegen_modell(modelle):
    assert generator.modell_fuer_codegen() == TECHNISCH


# --------------------------------------------------- Aufrufpfade: Chat fachlich

def _chat_json_mit_modell(monkeypatch, ziel, antwort):
    """chat_json des Zielmoduls fälschen und das model-Argument festhalten."""
    gesehen: dict = {}

    def fake(nachrichten, *args, **kwargs):
        gesehen["model"] = kwargs.get("model")
        gesehen["max_tokens"] = kwargs.get("max_tokens")
        return antwort

    monkeypatch.setattr(ziel, "chat_json", fake)
    return gesehen


def _chat_mit_modell(monkeypatch, ziel, antwort="ok"):
    gesehen: dict = {}

    def fake(nachrichten, *args, **kwargs):
        gesehen["model"] = kwargs.get("model")
        return antwort

    monkeypatch.setattr(ziel, "chat", fake)
    return gesehen


def test_objekt_chat_nutzt_chat_modell(temp_dir, modelle, monkeypatch):
    obj = storage.neues_objekt("idee", "Test-Idee")
    gesehen = _chat_mit_modell(monkeypatch, generator)
    generator.objekt_chat(obj["id"], "Was fehlt?")
    assert gesehen["model"] == FACHLICH


def test_projekt_chat_direkter_pfad_nutzt_chat_modell(temp_dir, modelle, monkeypatch):
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", False)
    idee = storage.neues_objekt("idee", "Test-Idee")
    gesehen = _chat_json_mit_modell(monkeypatch, chat, {"antwort": "ok"})
    ergebnis = chat.projekt_chat(idee["id"], "Was fehlt?")
    assert gesehen["model"] == FACHLICH
    assert ergebnis["quelle"] == chat.QUELLE_LLM


# ------------------------------------------------- Aufrufpfade: Verfeinerung

def test_verfeinern_idee_nutzt_fachliches_modell(temp_dir, modelle, monkeypatch):
    idee = storage.neues_objekt("idee", "Test-Idee")
    gesehen = _chat_json_mit_modell(monkeypatch, generator, {"kinder": []})
    ergebnis = generator.verfeinere_objekt(idee["id"])
    assert gesehen["model"] == FACHLICH
    assert ergebnis["modell"] == FACHLICH


def test_verfeinern_design_nutzt_technisches_modell(temp_dir, modelle, monkeypatch):
    idee = storage.neues_objekt("idee", "Test-Idee")
    design = storage.neues_objekt("design", "HLD", parent=idee["id"])
    gesehen = _chat_json_mit_modell(monkeypatch, generator, {"kinder": []})
    ergebnis = generator.verfeinere_objekt(design["id"])
    assert gesehen["model"] == TECHNISCH
    assert ergebnis["modell"] == TECHNISCH


def test_verfeinern_datenmodell_und_modul_nutzen_technisches_modell(
        temp_dir, modelle, monkeypatch):
    idee = storage.neues_objekt("idee", "Test-Idee")
    for typ in ("datenmodell", "modul"):
        obj = storage.neues_objekt(typ, typ, parent=idee["id"])
        gesehen = _chat_json_mit_modell(monkeypatch, generator, {"kinder": []})
        generator.verfeinere_objekt(obj["id"])
        assert gesehen["model"] == TECHNISCH, typ


# ------------------------------------------------- Aufrufpfade: Code-Generierung

def test_allgemeiner_generator_nutzt_codegen_modell(temp_dir, modelle, monkeypatch):
    modul = storage.neues_objekt("modul", "Login")
    gesehen = _chat_json_mit_modell(
        monkeypatch, generator, {"datei": "login.py", "code": "x = 1\n"})
    ergebnis = generator.generiere_code_allgemein(modul["id"])
    assert gesehen["model"] == TECHNISCH
    assert gesehen["max_tokens"] == config.LLM_MAX_TOKENS_GEN
    assert ergebnis["modell"] == TECHNISCH


def test_tabellen_generator_nutzt_codegen_modell(temp_dir, modelle, monkeypatch):
    et = storage.neues_objekt("entscheidungstabelle", "ET")
    gesehen = _chat_json_mit_modell(
        monkeypatch, generator, {"datei": "entscheidung.py", "code": "y = 2\n"})
    ergebnis = generator.generiere_code_aus_tabelle(et["id"])
    assert gesehen["model"] == TECHNISCH
    assert ergebnis["modell"] == TECHNISCH


# ------------------------------------------------------------------ API-Health

def test_health_zeigt_das_routing(modelle):
    """`GET /api/health` macht das Routing sichtbar (ohne LLM-Call prüfbar)."""
    daten = main.health()
    assert daten["status"] == "ok"
    assert daten["modelle"] == {
        "chat": FACHLICH,
        "verfeinern": FACHLICH,
        "verfeinern_technisch": TECHNISCH,
        "codegen": TECHNISCH,
        "technische_typen": sorted(generator.TECHNISCHE_TYPEN),
    }
