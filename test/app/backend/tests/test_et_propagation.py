# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: ET-/Build-Standard-Propagation (§18.14.2/§18.14.3).

Geprüft wird das Stale-State-Management: Ändert sich eine Entscheidungstabelle
(Governance Policy) oder der Docker Build Standard, werden die abhängigen
`code`-Objekte als stale markiert — mit Grund:

- ET geändert          -> direkte `code`-Kinder, `code` von Modul-Kindern,
                          und Objekte mit der ET in `data.depends_on_ids`.
- Build Standard       -> ALLE `code`-Objekte des Projekts.
- code geändert        -> die zugehörigen `test`-Geschwister.
- datenmodell geändert -> direkte `code`-Kinder.

Netzwerkfrei: Storage läuft auf einem Temp-Verzeichnis; es gibt keinen KI-Call.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def _data(oid: str) -> dict:
    return storage.lade_objekt(oid)["data"]


def _et_data(regeln: int = 2) -> dict:
    return {
        "bedingungen": [{"name": "betrag", "werte": ["hoch", "niedrig"]}],
        "aktionen": [{"name": "pruefung", "werte": ["ja", "nein"]}],
        "regeln": [{"id": f"R{i + 1}", "bedingungen": {"betrag": "hoch"},
                    "aktionen": {"pruefung": "ja"}} for i in range(regeln)],
        "else_aktion": {"pruefung": "nein"},
    }


# ------------------------------------------------------ ET-Propagation direkt

def test_et_aenderung_markiert_direkte_code_kinder_stale(temp_dir):
    et = storage.neues_objekt("entscheidungstabelle", "Kreditregeln",
                              data=_et_data())
    code = storage.neues_objekt("code", "entscheidung.py", parent=et["id"],
                                data={"code": "pass"})

    neue = _et_data(regeln=3)
    storage.update_objekt(et["id"], {"data": neue}, user="user")

    d = _data(code["id"])
    assert d["stale"] is True
    assert d["stale_reason"] == f"Governance Policy {et['id']} geändert"


def test_et_aenderung_markiert_code_unter_modul_kindern(temp_dir):
    """Indirekte Abhängigkeit: modul als ET-Kind, code unter dem Modul."""
    et = storage.neues_objekt("entscheidungstabelle", "Regeln", data=_et_data())
    modul = storage.neues_objekt("modul", "Prüfmodul", parent=et["id"])
    code = storage.neues_objekt("code", "pruefung.py", parent=modul["id"],
                                data={"code": "x"})

    storage.update_objekt(et["id"], {"data": _et_data(regeln=4)}, user="user")

    assert _data(code["id"])["stale"] is True
    assert _data(code["id"])["stale_reason"].startswith("Governance Policy")


def test_et_cross_reference_ueber_depends_on_ids(temp_dir):
    """Cross-Reference: code nutzt die ET, ist aber kein Baum-Kind von ihr."""
    et = storage.neues_objekt("entscheidungstabelle", "Regeln", data=_et_data())
    anderes = storage.neues_objekt("modul", "Anderes Modul")
    code = storage.neues_objekt(
        "code", "nutzt_et.py", parent=anderes["id"],
        data={"code": "x", "depends_on_ids": [et["id"]]})

    storage.update_objekt(et["id"], {"data": _et_data(regeln=5)}, user="user")

    d = _data(code["id"])
    assert d["stale"] is True
    assert d["stale_reason"] == f"Governance Policy {et['id']} geändert"


def test_et_aenderung_laesst_unabhaengige_code_objekte_in_ruhe(temp_dir):
    et = storage.neues_objekt("entscheidungstabelle", "Regeln", data=_et_data())
    fremd = storage.neues_objekt("code", "fremd.py", data={"code": "x"})

    storage.update_objekt(et["id"], {"data": _et_data(regeln=6)}, user="user")

    assert _data(fremd["id"]).get("stale") is None


def test_et_statuswechsel_loest_keine_propagation_aus(temp_dir):
    """Nur fachliche Datenänderungen propagieren — Status/Beschreibung nicht."""
    et = storage.neues_objekt("entscheidungstabelle", "Regeln", data=_et_data())
    code = storage.neues_objekt("code", "c.py", parent=et["id"],
                                data={"code": "x"})

    storage.update_objekt(et["id"], {"status": "verfeinert"}, user="user")
    storage.update_objekt(et["id"], {"beschreibung": "neu"}, user="user")

    assert _data(code["id"]).get("stale") is None


# ------------------------------------------------------ Build Standard

def test_build_standard_aenderung_markiert_alle_code_objekte(temp_dir):
    wurzel = storage.neues_objekt(
        "idee", "Wiki", data={"build_standard": {"reverse_proxy": "none"}})
    modul = storage.neues_objekt("modul", "App", parent=wurzel["id"])
    code1 = storage.neues_objekt("code", "docker-compose.yml", parent=wurzel["id"],
                                 data={"code": "services: {}"})
    code2 = storage.neues_objekt("code", "app.py", parent=modul["id"],
                                 data={"code": "x"})

    storage.update_objekt(
        wurzel["id"], {"data": {"build_standard": {"reverse_proxy": "traefik"}}},
        user="user")

    for cid in (code1["id"], code2["id"]):
        assert _data(cid)["stale"] is True
        assert _data(cid)["stale_reason"] == "Build Standard geändert"


# ------------------------------------------------------ code -> test

def test_code_aenderung_markiert_tests_stale(temp_dir):
    et = storage.neues_objekt("entscheidungstabelle", "Regeln", data=_et_data())
    code = storage.neues_objekt("code", "entscheidung.py", parent=et["id"],
                                data={"code": "alt"})
    test = storage.neues_objekt("test", "test_entscheidung.py", parent=et["id"],
                                data={"code": "assert True"})

    storage.update_objekt(code["id"], {"data": {"code": "neu"}}, user="user")

    d = _data(test["id"])
    assert d["stale"] is True
    assert d["stale_reason"] == "Code geändert"


# ------------------------------------------------------ datenmodell -> code

def test_datenmodell_aenderung_markiert_code_kinder(temp_dir):
    dm = storage.neues_objekt("datenmodell", "Schema")
    code = storage.neues_objekt("code", "model.py", parent=dm["id"],
                                data={"code": "x"})

    storage.update_objekt(dm["id"], {"data": {"entitaeten": ["Kunde"]}},
                          user="user")

    assert _data(code["id"])["stale"] is True
    assert _data(code["id"])["stale_reason"] == "datenmodell geändert"


# ------------------------------------------------------ Idempotenz / Reset

def test_markiere_stale_idempotent(temp_dir):
    code = storage.neues_objekt("code", "c.py", data={"code": "x"})
    assert storage.markiere_stale(code["id"], "Code geändert") is True
    assert storage.markiere_stale(code["id"], "Code geändert") is False
    # anderer Grund schreibt neu
    assert storage.markiere_stale(code["id"], "Build Standard geändert") is True
    assert _data(code["id"])["stale_reason"] == "Build Standard geändert"


def test_loesche_stale_entfernt_flags(temp_dir):
    code = storage.neues_objekt("code", "c.py",
                                data={"code": "x", "stale": True,
                                      "stale_reason": "Code geändert"})
    assert storage.loesche_stale(code["id"]) is True
    d = _data(code["id"])
    assert "stale" not in d and "stale_reason" not in d
    assert storage.loesche_stale(code["id"]) is False


def test_stale_markierung_loest_keine_neue_propagation_aus(temp_dir):
    """Ein Objekt mit code-Kindern, das stale markiert wird, darf das Kind nicht
    seinerseits stale setzen (propagieren=False in markiere_stale)."""
    dm = storage.neues_objekt("datenmodell", "Schema")
    code = storage.neues_objekt("code", "model.py", parent=dm["id"],
                                data={"code": "x"})

    storage.markiere_stale(dm["id"], "Datenmodell geändert")

    assert _data(dm["id"])["stale"] is True
    assert _data(code["id"]).get("stale") is None


# ------------------------------------------------------ API-Ebene

def test_canvas_pos_loest_keine_propagation_aus(temp_dir):
    """§Frontend: `data.canvas_pos` ist ein Metadaten-Schlüssel — ein Ziehen im
    Canvas darf keine Stale-Propagation auslösen (auch nicht für code-Kinder)."""
    dm = storage.neues_objekt("datenmodell", "Schema")
    code = storage.neues_objekt("code", "model.py", parent=dm["id"],
                                data={"code": "x"})

    # Nur die Canvas-Position setzen — darf NICHTS als stale markieren.
    storage.update_objekt(dm["id"], {"data": {"canvas_pos": {"x": 120, "y": 40}}},
                          user="user")

    assert _data(dm["id"])["canvas_pos"] == {"x": 120, "y": 40}
    assert _data(code["id"]).get("stale") is None


def test_canvas_pos_ueber_api_patch(temp_dir):
    """Der Weg, den das Frontend geht: PATCH /api/objekte/{id} mit canvas_pos."""
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as client:
        idea = client.post("/api/objekte", json={
            "type": "idee", "title": "Projekt"}).json()
        r = client.patch(f"/api/objekte/{idea['id']}",
                         json={"data": {"canvas_pos": {"x": 33, "y": 44}}})
        assert r.status_code == 200
        obj = client.get(f"/api/objekte/{idea['id']}").json()
        assert obj["data"]["canvas_pos"] == {"x": 33, "y": 44}


def test_api_patch_et_propagiert(temp_dir):
    """Über PATCH /api/objekte/{id} (der Weg, den das Frontend geht)."""
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as client:
        et = client.post("/api/objekte", json={
            "type": "entscheidungstabelle", "title": "Regeln",
            "data": _et_data()}).json()
        code = client.post("/api/objekte", json={
            "type": "code", "title": "c.py", "parent": et["id"],
            "data": {"code": "x"}}).json()

        r = client.patch(f"/api/objekte/{et['id']}",
                         json={"data": _et_data(regeln=7)})
        assert r.status_code == 200

        obj = client.get(f"/api/objekte/{code['id']}").json()
        assert obj["data"]["stale"] is True
        assert obj["data"]["stale_reason"] == f"Governance Policy {et['id']} geändert"
