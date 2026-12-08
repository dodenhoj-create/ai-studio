# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""§Frontend: Freie Objekt-Positionierung im Canvas.

`data.canvas_pos` speichert die gezogene Canvas-Position. Kern-Regeln:

1. Ein Positions-Update (PATCH data mit canvas_pos) darf KEINE
   Stale-Propagation auslösen — ein Ziehen ist keine fachliche Änderung.
2. Positionen überdauern ein Reload: GET /api/baum liefert canvas_pos in
   den Node-`data` zurück.
3. Ein fachliches Update desselben Objekts (anderer data-Schlüssel) löscht
   die Position nicht — das Frontend merged, das Backend ersetzt data.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage auf Temp-Verzeichnis umbiegen (wie test_storage.py)."""
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def test_canvas_pos_wird_gespeichert_und_im_baum_liefert(temp_dir):
    idee = storage.neues_objekt("idee", "Pos-Idee")
    storage.update_objekt(idee["id"], {
        "data": {"canvas_pos": {"x": 120, "y": -40}},
    })
    obj = storage.lade_objekt(idee["id"])
    assert obj["data"]["canvas_pos"] == {"x": 120, "y": -40}

    baum = storage.baum()
    knoten = next(w for w in baum["wurzeln"] if w["id"] == idee["id"])
    assert knoten["data"]["canvas_pos"] == {"x": 120, "y": -40}


def test_canvas_pos_veraenderung_loest_keine_stale_propagation_aus(temp_dir):
    """Echter Propagations-Pfad (§18.14.3): datenmodell-Änderung macht das
    code-Kind stale — aber NUR bei fachlicher Änderung, nicht bei canvas_pos."""
    dm = storage.neues_objekt("datenmodell", "Propagation-DM")
    code = storage.neues_objekt("code", "Propagation-Code", parent=dm["id"])

    # Basis-Stand: erste fachliche Änderung (leer -> {feld}) macht das code-Kind
    # sofort stale (erwartetes §18.14-Verhalten).
    storage.update_objekt(dm["id"], {"data": {"feld": "v1"}})
    assert storage.lade_objekt(code["id"])["data"].get("stale") is True

    # canvas_pos setzen UND stale-Flag zurücksetzen (was ein Drag nach einer
    # Stale-Markierung real hinterlassen würde): Position allein propagiert nicht.
    storage.update_objekt(code["id"],
                          {"data": {"stale": False, "stale_reason": ""}})
    positions_update = storage.update_objekt(dm["id"], {
        "data": {
            "feld": "v1",
            "canvas_pos": {"x": 5, "y": 6},
        },
    })
    # Historie: das Update lief, aber abhängige Objekte wurden NICHT stale.
    assert positions_update["data"]["canvas_pos"] == {"x": 5, "y": 6}
    assert storage.lade_objekt(code["id"])["data"].get("stale") is not True

    # Zum Vergleich: eine Änderung am fachlichen Schlüssel propagiert.
    storage.update_objekt(dm["id"], {
        "data": {
            "feld": "v2",
            "canvas_pos": {"x": 5, "y": 6},
        },
    })
    assert storage.lade_objekt(code["id"])["data"].get("stale") is True


def test_positionen_leben_nur_im_canvas_nicht_in_der_baum_ansicht(temp_dir):
    """Spec: 'Positionen nicht in der Baum-Ansicht speichern (nur Canvas)'.

    Realisierung: canvas_pos lebt in `data` des Objekts — die Baum-Komponente
    (BaumBaum) rendert es nicht. Hier wird nur verifiziert, dass das Feld
    keine Auswirkung auf Baum-Struktur/Historie hat.
    """
    idee = storage.neues_objekt("idee", "Baum-Auswirkung")
    before = storage.baum()
    storage.update_objekt(idee["id"], {"data": {"canvas_pos": {"x": 1, "y": 2}}})
    baum = storage.baum()
    assert len(baum["wurzeln"]) == len(before["wurzeln"])
    assert "canvas_pos" in json.dumps(baum)  # im Baum-Datensatz (data) enthalten