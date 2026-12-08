# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für Objekt-Snapshots/Undo (Phase 6) — storage-Hook + API + Restore.

Hermetisch: kein PG (conftest schaltet PG_ENABLED ab), kein LLM —
Snapshots laufen auf tmp_path Flat-Files (storage.OBJEKTE_DIR monkeypatched;
snapshots.py liest storage.OBJEKTE_DIR zur Laufzeit).
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main, snapshots, storage


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    # Gedrosselten Cleanup-Zeitstempel zurücksetzen (Test-Isolation)
    monkeypatch.setattr(snapshots, "_LETZTER_CLEANUP", 0.0)
    return tmp_path


@pytest.fixture()
def client(temp_dir):
    return TestClient(main.app)


def test_update_objekt_legt_snapshot_an(temp_dir):
    idee = storage.neues_objekt("idee", "Alt", beschreibung="v1")
    storage.update_objekt(idee["id"], {"title": "Neu"}, user="user")

    dir_ = storage.OBJEKTE_DIR / idee["id"] / "snapshots"
    dateien = list(dir_.glob("snap-*.json"))
    assert len(dateien) == 1
    payload = json.loads(dateien[0].read_text(encoding="utf-8"))
    assert payload["objekt_id"] == idee["id"]
    assert payload["user"] == "user"
    assert payload["action"] == "manual_edit"
    assert payload["data_vorher"]["title"] == "Alt"
    assert "timestamp" in payload


def test_ki_user_bekommt_verfeinern_label(temp_dir):
    obj = storage.neues_objekt("modul", "M")
    storage.update_objekt(obj["id"], {"status": "verfeinert"}, user="ki")
    snaps = snapshots.snapshots_lesen(obj["id"])
    assert snaps[0]["action"] == "verfeinern"


def test_metadata_keys_legen_keinen_snapshot_an(temp_dir):
    obj = storage.neues_objekt("code", "C")
    # stale-Markierung (Metadaten) — kein fachlicher Inhalt
    storage.markiere_stale(obj["id"], "Test-Grund")
    assert snapshots.snapshots_lesen(obj["id"]) == []
    # canvas_pos
    storage.update_objekt(
        obj["id"], {"data": {"canvas_pos": {"x": 1, "y": 2}}}, user="ki")
    assert snapshots.snapshots_lesen(obj["id"]) == []


def test_verfeinern_lauf_legt_mehrere_snapshots_an(temp_dir):
    idee = storage.neues_objekt("idee", "Projekt")
    for i in range(2):
        storage.update_objekt(idee["id"], {"beschreibung": f"Runde {i}"},
                              user="ki")
    snaps = snapshots.snapshots_lesen(idee["id"])
    assert len(snaps) == 2
    assert all(s["action"] == "verfeinern" for s in snaps)
    assert snaps[0]["timestamp"] >= snaps[1]["timestamp"]


def test_snapshot_wiederherstellen_rollt_zurueck(temp_dir):
    obj = storage.neues_objekt("idee", "Original", beschreibung="Stand 1")
    # 1. fachliche Änderung (Snapshot von "Original")
    storage.update_objekt(obj["id"], {"beschreibung": "Stand 2"}, user="user")
    snaps = snapshots.snapshots_lesen(obj["id"])
    assert len(snaps) == 1
    # 2. Restore auf Stand 1
    r = snapshots.snapshot_wiederherstellen(obj["id"], snaps[0]["id"],
                                            user="tester")
    assert r["wiederhergestellt"] is True
    frisch = storage.lade_objekt(obj["id"])
    assert frisch["beschreibung"] == "Stand 1"
    assert frisch["title"] == "Original"
    # 3. Sicherheits-Snapshot ('restore') existiert zusätzlich
    snaps2 = snapshots.snapshots_lesen(obj["id"])
    assert len(snaps2) == 2
    actions = {s["action"] for s in snaps2}
    assert actions == {"manual_edit", "restore"}
    assert snaps2[0]["id"] == r["safety_snapshot"]


def test_snapshot_der_nicht_existiert_404(temp_dir):
    obj = storage.neues_objekt("idee", "X")
    with pytest.raises(snapshots.SnapshotNichtGefunden):
        snapshots.snapshot_wiederherstellen(obj["id"], "snap-gibtsnicht")


def test_max_20_snapshots_aelteste_fliegen_raus(temp_dir):
    obj = storage.neues_objekt("idee", "Limit")
    for i in range(25):
        storage.update_objekt(obj["id"], {"beschreibung": f"Runde {i}"},
                              user="user")
    snaps = snapshots.snapshots_lesen(obj["id"])
    assert len(snaps) == 20
    dateien = sorted(
        p.name for p in
        (storage.OBJEKTE_DIR / obj["id"] / "snapshots").glob("snap-*.json"))
    assert len(dateien) == 20
    # Die ÄLTESTEN Runden sind weg: 'Runde 4' ist der älteste verbleibende Vorher-Stand
    aeltester = snaps[-1]
    payload = json.loads(
        (storage.OBJEKTE_DIR / obj["id"] / "snapshots" /
         f"{aeltester['id']}.json").read_text(encoding="utf-8"))
    assert payload["data_vorher"]["beschreibung"] == "Runde 4"


def test_loesche_objekt_entfernt_snapshots(temp_dir):
    obj = storage.neues_objekt("idee", "Weg damit")
    storage.update_objekt(obj["id"], {"beschreibung": "x"}, user="user")
    assert (storage.OBJEKTE_DIR / obj["id"] / "snapshots").is_dir()
    storage.loesche_objekt(obj["id"])
    assert not (storage.OBJEKTE_DIR / obj["id"]).exists()


def test_cleanup_entfernt_alte_snapshots(temp_dir, monkeypatch):
    obj = storage.neues_objekt("idee", "Alt")
    storage.update_objekt(obj["id"], {"beschreibung": "a"}, user="user")
    dir_ = storage.OBJEKTE_DIR / obj["id"] / "snapshots"
    snap1 = next(iter(dir_.glob("snap-*.json")))
    payload = json.loads(snap1.read_text(encoding="utf-8"))
    # Timestamp auf lange zurückdatieren (vor jedem plausiblen Cutoff)
    payload["timestamp"] = "2025-01-01T00:00:00"
    snap1.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(snapshots, "_LETZTER_CLEANUP", 0.0)
    n = snapshots.cleanup_alt(force=True)
    assert n == 1
    assert list(dir_.glob("snap-*.json")) == []


# ------------------------------------------------------------- API-Endpoints

def test_api_snapshots_liste_leer(client):
    r = client.post("/api/objekte", json={
        "type": "idee", "title": "API-Test", "parent": None})
    assert r.status_code == 201
    oid = r.json()["id"]
    r2 = client.get(f"/api/objekte/{oid}/snapshots")
    assert r2.status_code == 200
    assert r2.json() == {"objekt_id": oid, "snapshots": []}


def test_api_patch_legt_snapshot_an_und_restore_rollt_zurueck(client):
    r = client.post("/api/objekte", json={
        "type": "idee", "title": "Vorher", "parent": None,
        "beschreibung": "Stand A"})
    oid = r.json()["id"]

    # PATCH -> Snapshot
    r2 = client.patch(f"/api/objekte/{oid}",
                      json={"title": "Nachher", "beschreibung": "Stand B"})
    assert r2.status_code == 200
    snaps = client.get(f"/api/objekte/{oid}/snapshots").json()["snapshots"]
    assert len(snaps) == 1
    assert snaps[0]["action"] == "manual_edit"

    # Restore
    r3 = client.post(
        f"/api/objekte/{oid}/snapshots/{snaps[0]['id']}/restore")
    assert r3.status_code == 200
    d = r3.json()
    assert d["wiederhergestellt"] is True
    assert d["safety_snapshot"]
    obj = client.get(f"/api/objekte/{oid}").json()
    assert obj["title"] == "Vorher"
    assert obj["beschreibung"] == "Stand A"


def test_api_snapshot_loeschen(client):
    r = client.post("/api/objekte", json={
        "type": "idee", "title": "Loesch-Test", "parent": None})
    oid = r.json()["id"]
    client.patch(f"/api/objekte/{oid}", json={"title": "Geaendert"})
    snaps = client.get(f"/api/objekte/{oid}/snapshots").json()["snapshots"]
    assert len(snaps) == 1
    r2 = client.delete(f"/api/objekte/{oid}/snapshots/{snaps[0]['id']}")
    assert r2.status_code == 200
    assert r2.json()["geloescht"] is True
    assert client.get(f"/api/objekte/{oid}/snapshots").json()["snapshots"] == []


def test_api_404_fuer_fremdes_snapshot(client):
    r = client.post("/api/objekte", json={
        "type": "idee", "title": "404", "parent": None})
    oid = r.json()["id"]
    assert client.post(
        f"/api/objekte/{oid}/snapshots/snap-fehlt/restore").status_code == 404
    assert client.delete(
        f"/api/objekte/{oid}/snapshots/snap-fehlt").status_code == 404
    assert client.get("/api/objekte/fehlt-123/snapshots").status_code == 404
