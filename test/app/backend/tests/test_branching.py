# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für Branching (Konzept §15): fork, promote, vergleiche, verschachtelte Forks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import branching, storage  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def _kleiner_baum() -> dict:
    """idee -> design -> modul (3 Objekte)."""
    idee = storage.neues_objekt("idee", "Wurzel-Idee")
    design = storage.neues_objekt("design", "Architektur", parent=idee["id"],
                                  beschreibung="Monolith")
    modul = storage.neues_objekt("modul", "Core", parent=design["id"])
    return {"idee": idee, "design": design, "modul": modul}


# --------------------------------------------------------------------- fork

def test_fork_erzeugt_kopie_mit_neuen_ids(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "Microservices")
    assert res["anzahl"] == 2  # design + modul
    assert res["fork_oid"] != objs["design"]["id"]
    assert res["fork_oid"] in res["erzeugt"]
    fork = storage.lade_objekt(res["fork_oid"])
    assert fork["id"] == res["fork_oid"]
    assert fork["parent"] == objs["idee"]["id"]  # Geschwister des Originals
    assert fork["data"]["variante_von"] == objs["design"]["id"]
    assert fork["data"]["variante_name"] == "Microservices"
    assert fork["data"]["recommended"] is False


def test_fork_kopiert_kinder_mit_neuen_ids(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "Micro")
    fork = storage.lade_objekt(res["fork_oid"])
    assert len(fork["children"]) == 1
    fork_kind_id = fork["children"][0]
    assert fork_kind_id != objs["modul"]["id"]  # neue ID
    fork_kind = storage.lade_objekt(fork_kind_id)
    assert fork_kind["parent"] == fork["id"]      # auf Fork umgebogen
    assert fork_kind["title"] == "Core"


def test_fork_setzt_recommended_auf_original(temp_dir):
    """Kartenstapel-Gruppierung (§18.5b) verlangt Empfehlungs-Flag auf beiden."""
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    orig = storage.lade_objekt(objs["design"]["id"])
    assert orig["data"]["recommended"] is True
    fork = storage.lade_objekt(res["fork_oid"])
    assert fork["data"]["recommended"] is False


def test_fork_traegt_sich_als_kind_des_parents_ein(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    idee = storage.lade_objekt(objs["idee"]["id"])
    assert res["fork_oid"] in idee["children"]
    assert objs["design"]["id"] in idee["children"]


def test_fork_leerer_name_fehler(temp_dir):
    objs = _kleiner_baum()
    with pytest.raises(ValueError):
        branching.fork_objekt(objs["design"]["id"], "   ")


def test_fork_nicht_existiert(temp_dir):
    with pytest.raises(storage.ObjektNichtGefunden):
        branching.fork_objekt("gibt-es-nicht", "x")


def test_fork_link_auf_externes_ziel_bleibt(temp_dir):
    """Links, die aus dem Original-Teilbaum hinaus zeigen, werden NICHT umgebogen."""
    objs = _kleiner_baum()
    extern = storage.neues_objekt("modul", "Extern", parent=objs["idee"]["id"])
    design = storage.lade_objekt(objs["design"]["id"])
    design["links"] = [{"ziel_id": extern["id"], "typ": "verweis",
                        "beschreibung": "nutzt"}]
    storage._schreibe_json(  # noqa: SLF001
        storage.OBJEKTE_DIR / design["id"] / "objekt.json", design)
    res = branching.fork_objekt(objs["design"]["id"], "M")
    fork = storage.lade_objekt(res["fork_oid"])
    assert fork["links"][0]["ziel_id"] == extern["id"]


def test_fork_link_innerhalb_des_teilbaums_wird_umgebogen(temp_dir):
    """Ein Link von design -> modul (innerhalb Forks) muss auf die Kopie zeigen."""
    objs = _kleiner_baum()
    design = storage.lade_objekt(objs["design"]["id"])
    design["links"] = [{"ziel_id": objs["modul"]["id"], "typ": "verweis",
                        "beschreibung": "intern"}]
    storage._schreibe_json(  # noqa: SLF001
        storage.OBJEKTE_DIR / design["id"] / "objekt.json", design)
    res = branching.fork_objekt(objs["design"]["id"], "M")
    fork = storage.lade_objekt(res["fork_oid"])
    fork_kind_id = fork["children"][0]
    assert fork["links"][0]["ziel_id"] == fork_kind_id


def test_fork_eines_forks_ist_erlaubt_und_verschachtelt(temp_dir):
    """Fork eines Forks: variante_von zeigt aufs gemeinsame Original."""
    objs = _kleiner_baum()
    a = branching.fork_objekt(objs["design"]["id"], "A")
    b = branching.fork_objekt(a["fork_oid"], "B")
    assert b["verschachtelt"] is True
    fork_b = storage.lade_objekt(b["fork_oid"])
    # variante_von zeigt aufs ORIGINAL, nicht auf den Zwischen-Fork.
    assert fork_b["data"]["variante_von"] == objs["design"]["id"]


# --------------------------------------------------------------- list/varianten

def test_list_varianten_original_und_fork(temp_dir):
    objs = _kleiner_baum()
    a = branching.fork_objekt(objs["design"]["id"], "A")
    varianten = branching.list_varianten(objs["design"]["id"])
    ids = {v["id"] for v in varianten}
    assert objs["design"]["id"] in ids
    assert a["fork_oid"] in ids
    assert len(varianten) == 2
    orig_eintrag = next(v for v in varianten if v["id"] == objs["design"]["id"])
    assert orig_eintrag["variante_name"] == "Original"
    fork_eintrag = next(v for v in varianten if v["id"] == a["fork_oid"])
    assert fork_eintrag["variante_name"] == "A"


# --------------------------------------------------------------- vergleiche

def test_vergleiche_identische_baeume(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    diff = branching.vergleiche_varianten(objs["design"]["id"], res["fork_oid"])
    assert diff["neu"] == []
    assert diff["geloescht"] == []
    # recommended unterscheidet sich — kommt in data_keys vor.
    geaendert_pfade = [g["pfad"] for g in diff["geaendert"]]
    # Alle anderen Einträge (Kinder) sollten identisch sein
    assert len(diff["geaendert"]) == 1  # nur Wurzel (recommended)
    assert "" in geaendert_pfade


def test_vergleiche_erkennt_neues_objekt_in_b(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    fork = storage.lade_objekt(res["fork_oid"])
    # Im Fork ein zusätzliches Kind anlegen.
    storage.neues_objekt("modul", "Extra", parent=fork["id"])
    diff = branching.vergleiche_varianten(objs["design"]["id"], res["fork_oid"])
    assert len(diff["neu"]) == 1
    assert diff["neu"][0]["objekt"]["title"] == "Extra"
    assert diff["geloescht"] == []


def test_vergleiche_erkennt_geloeschtes_objekt_in_b(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    fork = storage.lade_objekt(res["fork_oid"])
    fork_kind_id = fork["children"][0]
    storage.loesche_objekt(fork_kind_id, rekursiv=False)
    diff = branching.vergleiche_varianten(objs["design"]["id"], res["fork_oid"])
    assert diff["neu"] == []
    geloeschte_titel = [g["objekt"]["title"] for g in diff["geloescht"]]
    assert "Core" in geloeschte_titel


def test_vergleiche_erkennt_titel_aenderung(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    storage.update_objekt(res["fork_oid"], {"title": "Microservices-Design"})
    diff = branching.vergleiche_varianten(objs["design"]["id"], res["fork_oid"])
    geandert_wurzel = [g for g in diff["geaendert"] if g["pfad"] == ""]
    assert len(geandert_wurzel) == 1
    assert "title" in geandert_wurzel[0]["unterschiede"]


# ------------------------------------------------------------------ promote

def test_promote_setzt_flags_um(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    fork_id = res["fork_oid"]
    branching.merge_variante(fork_id)
    orig = storage.lade_objekt(objs["design"]["id"])
    fork = storage.lade_objekt(fork_id)
    assert orig["data"]["recommended"] is False   # Original wird Hintergrund
    assert fork["data"]["recommended"] is True    # Fork wird Vordergrund


def test_promote_loescht_nichts(temp_dir):
    objs = _kleiner_baum()
    res = branching.fork_objekt(objs["design"]["id"], "M")
    vor = {o["id"] for o in storage.alle_objekte()}
    branching.merge_variante(res["fork_oid"])
    nach = {o["id"] for o in storage.alle_objekte()}
    assert vor == nach


def test_promote_bei_mehreren_varianten(temp_dir):
    objs = _kleiner_baum()
    a = branching.fork_objekt(objs["design"]["id"], "A")
    b = branching.fork_objekt(objs["design"]["id"], "B")
    branching.merge_variante(b["fork_oid"])
    orig = storage.lade_objekt(objs["design"]["id"])
    fa = storage.lade_objekt(a["fork_oid"])
    fb = storage.lade_objekt(b["fork_oid"])
    assert orig["data"]["recommended"] is False
    assert fa["data"]["recommended"] is False
    assert fb["data"]["recommended"] is True


def test_promote_nicht_existiert(temp_dir):
    with pytest.raises(storage.ObjektNichtGefunden):
        branching.merge_variante("gibt-es-nicht")


# ------------------------------------------------------------ verschachtelt

def test_verschachtelter_fork_ist_in_varianten_gruppe(temp_dir):
    objs = _kleiner_baum()
    a = branching.fork_objekt(objs["design"]["id"], "A")
    b = branching.fork_objekt(a["fork_oid"], "B")
    varianten = branching.list_varianten(objs["design"]["id"])
    ids = {v["id"] for v in varianten}
    assert objs["design"]["id"] in ids
    assert a["fork_oid"] in ids
    assert b["fork_oid"] in ids
    assert len(varianten) == 3
