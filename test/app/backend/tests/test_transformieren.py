# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Transformieren (§18.22 Phase 7).

Netzwerkfrei — Storage läuft auf einem Temp-Verzeichnis. Geprüft wird:
- transformiere_design legt 3 Kinder am Design-Knoten an
- empfohlene Variante hat data.recommended=True
- die anderen haben data.recommended=False
- jedes Kind hat data.variante_von=design_id und data.transformation_von
- Rückgabe enthält varianten-Liste
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import generator, storage  # noqa: E402
from backend.generator import TRANSFORMATION_STACKS, transformiere_design  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    return tmp_path


# ------------------------------------------------------- TRANSFORMATION_STACKS

def test_drei_stacks_definiert():
    assert len(TRANSFORMATION_STACKS) == 3


def test_genau_ein_empfohlener_stack():
    empfohlen = [s for s in TRANSFORMATION_STACKS if s["empfohlen"]]
    assert len(empfohlen) == 1
    assert "python" in empfohlen[0]["key"].lower()


def test_stacks_enthalten_pflichtfelder():
    for s in TRANSFORMATION_STACKS:
        assert s["key"]
        assert s["titel"]
        assert isinstance(s["stack"], dict)
        assert "backend" in s["stack"]
        assert "datenbank" in s["stack"]
        assert "frontend" in s["stack"]
        assert isinstance(s["empfohlen"], bool)
        assert s["begruendung"]


# ------------------------------------------------------------- transformieren

def test_transformiere_design_legt_drei_kinder_an(temp_dir):
    idee = storage.neues_objekt("idee", "Test-RE-Projekt")
    design = storage.neues_objekt("design", "Access + VBA Design",
                                  parent=idee["id"])

    ergebnis = transformiere_design(design["id"])

    assert ergebnis["objekt"] == design["id"]
    assert len(ergebnis["varianten"]) == 3
    assert ergebnis["modell"] == "statisch"


def test_empfohlene_variante_ist_python(temp_dir):
    design = storage.neues_objekt("design", "Alt-Design")
    ergebnis = transformiere_design(design["id"])

    empfohlen = [v for v in ergebnis["varianten"]
                 if v["data"]["recommended"] is True]
    assert len(empfohlen) == 1
    assert "Python" in empfohlen[0]["title"]
    assert "FastAPI" in empfohlen[0]["title"]


def test_alternativen_sind_nicht_empfohlen(temp_dir):
    design = storage.neues_objekt("design", "Alt-Design")
    ergebnis = transformiere_design(design["id"])

    nicht_empfohlen = [v for v in ergebnis["varianten"]
                       if v["data"]["recommended"] is False]
    assert len(nicht_empfohlen) == 2
    titel = [v["title"] for v in nicht_empfohlen]
    assert any("Node" in t for t in titel)
    assert any("C#" in t for t in titel)


def test_varianten_haben_pflichtfelder(temp_dir):
    design = storage.neues_objekt("design", "Alt-Design",
                                  beschreibung="Access DB")
    ergebnis = transformiere_design(design["id"])

    for v in ergebnis["varianten"]:
        data = v["data"]
        assert data["variante_von"] == design["id"]
        assert isinstance(data["recommended"], bool)
        assert data["begruendung"]
        assert data["transformation_key"]
        assert data["stack"]["backend"]
        assert data["transformation_von"]["id"] == design["id"]
        assert data["transformation_von"]["typ"] == "design"


def test_design_status_wird_verfeinert(temp_dir):
    design = storage.neues_objekt("design", "Alt-Design")
    assert design["status"] == "entwurf"

    transformiere_design(design["id"])

    neu = storage.lade_objekt(design["id"])
    assert neu["status"] == "verfeinert"


def test_unbekanntes_objekt_wirft(temp_dir):
    with pytest.raises(storage.ObjektNichtGefunden):
        transformiere_design("gibts-nicht-123")
