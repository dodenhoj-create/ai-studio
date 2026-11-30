# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für Versionsverwaltung (Konzept §14): Snapshot + Rollback."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import storage, versionierung  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage + Versions-Verzeichnis auf Temp umbiegen."""
    obj_dir = tmp_path / "objekte"
    monkeypatch.setattr(storage, "OBJEKTE_DIR", obj_dir)
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB",
                        tmp_path / ".ki-dev" / "kanban.db")
    monkeypatch.setattr(versionierung, "OBJEKTE_DIR", obj_dir)
    return tmp_path


def _test_projekt() -> dict:
    """Kleines 3-Ebenen-Beispielprojekt: idee → konzept → modul."""
    idee = storage.neues_objekt("idee", "Test-Projekt")
    konzept = storage.neues_objekt("konzept", "Konzept A",
                                   parent=idee["id"],
                                   beschreibung="Erste Idee")
    modul = storage.neues_objekt("modul", "Modul A1", parent=konzept["id"])
    return {"idee": idee, "konzept": konzept, "modul": modul}


def test_snapshot_speichern_legt_datei_an(temp_dir):
    p = _test_projekt()
    meta = versionierung.snapshot_speichern(
        p["idee"]["id"], versionierung.AKTION_VERFEINERN,
        ausloeser_oid=p["konzept"]["id"], notiz="test")
    assert meta["wurzel_id"] == p["idee"]["id"]
    assert meta["aktion"] == "verfeinern"
    assert meta["anzahl_objekte"] == 3
    assert meta["ausloeser_oid"] == p["konzept"]["id"]
    # Datei existiert
    vdir = temp_dir / "objekte" / p["idee"]["id"] / "versions"
    dateien = list(vdir.glob("*.json"))
    assert len(dateien) == 1
    payload = json.loads(dateien[0].read_text(encoding="utf-8"))
    assert payload["anzahl_objekte"] == 3
    assert len(payload["objekte"]) == 3
    # Vollständiger Zustand: data, children, parent sind drin
    konzept_snap = next(o for o in payload["objekte"]
                        if o["id"] == p["konzept"]["id"])
    assert konzept_snap["parent"] == p["idee"]["id"]
    assert konzept_snap["children"] == [p["modul"]["id"]]
    assert konzept_snap["beschreibung"] == "Erste Idee"


def test_versionen_liste(temp_dir):
    p = _test_projekt()
    assert versionierung.versionen_liste(p["idee"]["id"]) == []
    versionierung.snapshot_speichern(p["idee"]["id"],
                                     versionierung.AKTION_VERFEINERN)
    versionierung.snapshot_speichern(p["idee"]["id"],
                                     versionierung.AKTION_GENERIEREN)
    versionen = versionierung.versionen_liste(p["idee"]["id"])
    assert len(versionen) == 2
    # Payload hat die Meta-Felder, aber NICHT den objekte-Blob
    assert "objekte" not in versionen[0]
    assert versionen[0]["aktion"] in ("verfeinern", "generieren")
    assert versionen[0]["anzahl_objekte"] == 3


def test_versionen_liste_isoliert_nach_wurzel(temp_dir):
    """Snapshots von Projekt A tauchen bei Projekt B nicht auf."""
    a = _test_projekt()
    b = _test_projekt()
    versionierung.snapshot_speichern(a["idee"]["id"],
                                     versionierung.AKTION_VERFEINERN)
    assert len(versionierung.versionen_liste(a["idee"]["id"])) == 1
    assert len(versionierung.versionen_liste(b["idee"]["id"])) == 0


def test_rollback_stellt_zustand_wieder_her(temp_dir):
    p = _test_projekt()
    snap1 = versionierung.snapshot_speichern(
        p["idee"]["id"], versionierung.AKTION_VERFEINERN)

    # Änderungen: Titel geändert + neues Modul hinzugefügt
    storage.update_objekt(p["konzept"]["id"],
                          {"beschreibung": "Geänderte Beschreibung"})
    neu = storage.neues_objekt("modul", "Neu hinzugefügt",
                               parent=p["konzept"]["id"])
    assert len(versionierung._teilbaum_ids(p["idee"]["id"])) == 4

    # Rollback auf snap1
    erg = versionierung.rollback(p["idee"]["id"], snap1["id"])
    assert erg["wiederhergestellt"] == 3
    assert neu["id"] in erg["stale_markiert"]

    # Alter Zustand wiederhergestellt
    konzept_jetzt = storage.lade_objekt(p["konzept"]["id"])
    assert konzept_jetzt["beschreibung"] == "Erste Idee"
    # Das nach dem Snapshot erzeugte Objekt existiert noch, aber als stale
    neu_jetzt = storage.lade_objekt(neu["id"])
    assert neu_jetzt["data"]["stale"] is True
    assert "Rollback" in neu_jetzt["data"]["stale_reason"]


def test_rollback_erstellt_sicherheits_snapshot(temp_dir):
    p = _test_projekt()
    snap1 = versionierung.snapshot_speichern(
        p["idee"]["id"], versionierung.AKTION_VERFEINERN)
    versionierung.rollback(p["idee"]["id"], snap1["id"])
    versionen = versionierung.versionen_liste(p["idee"]["id"])
    # Nach dem Rollback: rollback_pre + rollback + das Original
    aktionen = sorted(v["aktion"] for v in versionen)
    assert "rollback_pre" in aktionen
    assert "rollback" in aktionen
    assert "verfeinern" in aktionen


def test_rollback_unbekannte_version_404(temp_dir):
    p = _test_projekt()
    with pytest.raises(versionierung.VersionNichtGefunden):
        versionierung.rollback(p["idee"]["id"], "20990101T000000_verfeinern_xxxxxx")


def test_rollback_fremde_wurzel_abgelehnt(temp_dir):
    """Ein Snapshot darf nicht auf eine fremde Wurzel angewendet werden."""
    a = _test_projekt()
    b = _test_projekt()
    snap = versionierung.snapshot_speichern(
        a["idee"]["id"], versionierung.AKTION_VERFEINERN)
    # Datei manuell unter b's Wurzel ablegen (simuliert böswilligen Aufruf)
    import shutil
    src = (temp_dir / "objekte" / a["idee"]["id"] / "versions"
           / f"{snap['id']}.json")
    dst_dir = temp_dir / "objekte" / b["idee"]["id"] / "versions"
    dst_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dst_dir / f"{snap['id']}.json")
    with pytest.raises(versionierung.RollbackFehler, match="gehört nicht"):
        versionierung.rollback(b["idee"]["id"], snap["id"])


def test_api_versionen_liste(temp_dir):
    from fastapi.testclient import TestClient
    from backend.main import app
    client = TestClient(app)
    p = _test_projekt()
    versionierung.snapshot_speichern(
        p["idee"]["id"], versionierung.AKTION_VERFEINERN,
        ausloeser_oid=p["konzept"]["id"])
    # GET auf der Wurzel
    r = client.get(f"/api/objekte/{p['idee']['id']}/versionen")
    assert r.status_code == 200
    body = r.json()
    assert body["wurzel_id"] == p["idee"]["id"]
    assert len(body["versionen"]) == 1
    assert body["versionen"][0]["aktion"] == "verfeinern"
    # GET auf einem Kind liefert dasselbe (Snapshots gehören zur Wurzel)
    r = client.get(f"/api/objekte/{p['konzept']['id']}/versionen")
    assert r.json()["wurzel_id"] == p["idee"]["id"]
    # 404 bei unbekanntem Objekt
    r = client.get("/api/objekte/idee-unbekannt/versionen")
    assert r.status_code == 404


def test_api_rollback(temp_dir):
    from fastapi.testclient import TestClient
    from backend.main import app
    client = TestClient(app)
    p = _test_projekt()
    snap = versionierung.snapshot_speichern(
        p["idee"]["id"], versionierung.AKTION_VERFEINERN)
    storage.update_objekt(p["konzept"]["id"], {"beschreibung": "geaendert"})
    r = client.post(
        f"/api/objekte/{p['idee']['id']}/versionen/{snap['id']}/rollback")
    assert r.status_code == 200
    body = r.json()
    assert body["wiederhergestellt"] == 3
    assert storage.lade_objekt(p["konzept"]["id"])["beschreibung"] == "Erste Idee"
    # Unbekannte Version -> 404
    r = client.post(
        f"/api/objekte/{p['idee']['id']}/versionen/"
        "20990101T000000_verfeinern_xxxxxx/rollback")
    assert r.status_code == 404


def test_snapshot_vor_aktion_hook_im_endpoint(temp_dir):
    """Der Verfeinern-Endpoint legt vorher einen Snapshot an (Hook aktiv).

    LLM wird gemockt, damit der Test keine externe API braucht.
    """
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend import generator

    def fake_chat_json(nachrichten, **kw):
        return {"kinder": [
            {"type": "konzept", "title": "K1",
             "beschreibung": "auto", "data": {}},
        ]}
    original = generator.chat_json
    generator.chat_json = fake_chat_json
    try:
        client = TestClient(app)
        idee = storage.neues_objekt("idee", "Hook-Test")
        r = client.post(f"/api/objekte/{idee['id']}/verfeinern")
        assert r.status_code == 200
        # Snapshot wurde angelegt (aus Sicht des verfeinern-Hooks)
        v = versionierung.versionen_liste(idee["id"])
        assert len(v) == 1
        assert v[0]["aktion"] == "verfeinern"
        assert v[0]["ausloeser_oid"] == idee["id"]
    finally:
        generator.chat_json = original
