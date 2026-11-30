# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""API-Tests für §18.9: Import-Upload, Abstraktion, Traceability-Links.

Läuft über den echten FastAPI-Stack (TestClient), aber ohne Netzwerk: die
LLM-Aufrufe und die Sidecar-Beauftragung werden gemonkeypatcht, Storage zeigt
auf ein Temp-Verzeichnis.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import generator, import_handler, main, storage  # noqa: E402


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                        lambda *a, **kw: None)
    with TestClient(main.app) as c:
        yield c


def _llm(monkeypatch, antwort: dict):
    monkeypatch.setattr(generator, "chat_json", lambda *a, **kw: antwort)


# ---------------------------------------------------------------- Import

def test_post_import_legt_wurzel_an(client, tmp_path):
    r = client.post("/api/import", files={
        "file": ("legacy.zip", b"PK\x03\x04inhalt", "application/zip")})
    assert r.status_code == 201
    daten = r.json()
    assert daten["wurzel_id"].startswith("idee-")
    assert daten["status"] == "processing"

    # Datei liegt im Upload-Verzeichnis
    dateien = list((tmp_path / "uploads").iterdir())
    assert len(dateien) == 1 and dateien[0].read_bytes() == b"PK\x03\x04inhalt"

    # Wurzel-Objekt ist abfragbar
    obj = client.get(f"/api/objekte/{daten['wurzel_id']}").json()
    assert obj["type"] == "idee"
    # §18.11: .zip wird als Reverse-Engineering-Projekt behandelt
    assert "Reverse Engineering: legacy" in obj["title"]
    assert obj["data"]["import_status"] == "verarbeitung"


def test_post_import_weist_unbekannten_typ_ab(client):
    r = client.post("/api/import", files={
        "file": ("boese.exe", b"MZ", "application/octet-stream")})
    # §18.11: .exe ist jetzt ein REA-Typ, wird vom Import akzeptiert
    # und an den Sidecar weitergeleitet (nicht mehr abgewiesen).
    assert r.status_code == 201


def test_post_import_weist_leere_datei_ab(client):
    r = client.post("/api/import", files={
        "file": ("leer.zip", b"", "application/zip")})
    assert r.status_code == 422
    assert "leer" in r.json()["detail"]


def test_import_status_endpoint(client):
    r = client.post("/api/import", files={
        "file": ("x.sql", b"SELECT 1;", "text/plain")})
    wid = r.json()["wurzel_id"]
    s = client.get(f"/api/import/{wid}/status").json()
    assert s["wurzel_id"] == wid
    assert s["status"] == "verarbeitung"
    assert s["kinder_anzahl"] == 0
    assert s["import_quelle"] == "x.sql"


def test_import_status_unbekannte_wurzel(client):
    assert client.get("/api/import/gibts-nicht/status").json()["status"] == \
        "nicht_gefunden"


# ---------------------------------------------------------------- Abstraktion

def test_post_abstrahieren_erzeugt_parent_mit_traceability(client, monkeypatch):
    """End-to-end über die API: Wurzel -> code-Kinder -> abstrahieren."""
    wurzel = client.post("/api/objekte", json={
        "type": "idee", "title": "Reverse Engineering: alt_app.zip"}).json()
    for name in ("modBerechnung.bas", "modAusgabe.bas"):
        client.post("/api/objekte", json={
            "type": "code", "title": name, "parent": wurzel["id"]})

    _llm(monkeypatch, {"type": "datenmodell", "title": "Kreditdaten-Schema",
                       "beschreibung": "Abstrahiert aus VBA-Modulen.",
                       "data": {"entitaeten": ["Kredit"]}})

    r = client.post(f"/api/objekte/{wurzel['id']}/abstrahieren")
    assert r.status_code == 200
    daten = r.json()
    assert daten["abstraktion_typ"] == "datenmodell"
    neu = daten["erzeugt"][0]
    assert neu["type"] == "datenmodell"
    assert neu["data"]["abstrahiert_von"] == wurzel["id"]

    # Kinder wurden umgehängt (children-Liste des Neuen + parent der Kinder)
    frisch = client.get(f"/api/objekte/{neu['id']}").json()
    assert len(frisch["children"]) == 2
    assert client.get(f"/api/objekte/{wurzel['id']}").json()["children"] == []

    # Traceability-Link mit Filter abfragbar
    links = client.get(f"/api/objekte/{neu['id']}/links?typ=ersetzt").json()
    assert len(links) == 1
    assert links[0]["ziel_id"] == wurzel["id"]
    assert links[0]["typ"] == "ersetzt"
    assert links[0]["ziel"]["id"] == wurzel["id"]  # Ziel-Objekt aufgelöst

    # Ohne Filter enthält die Liste den Link ebenfalls
    alle = client.get(f"/api/objekte/{neu['id']}/links").json()
    assert len(alle) == 1


def test_post_abstrahieren_ohne_kinder(client):
    idee = client.post("/api/objekte", json={
        "type": "idee", "title": "Leer"}).json()
    r = client.post(f"/api/objekte/{idee['id']}/abstrahieren")
    assert r.status_code == 200
    assert r.json()["erzeugt"] is None


def test_post_abstrahieren_unbekanntes_objekt(client):
    assert client.post("/api/objekte/gibts-nicht/abstrahieren").status_code == 404


# ---------------------------------------------------------------- Links

def test_link_endpoint_mit_typ_und_beschreibung(client):
    a = client.post("/api/objekte", json={"type": "code", "title": "a.py"}).json()
    b = client.post("/api/objekte", json={"type": "code", "title": "alt.bas"}).json()

    r = client.post(f"/api/objekte/{a['id']}/links", json={
        "ziel_id": b["id"], "typ": "ersetzt",
        "beschreibung": "Python ersetzt VBA"})
    assert r.status_code == 200

    links = client.get(f"/api/objekte/{a['id']}/links?typ=ersetzt").json()
    assert links[0]["beschreibung"] == "Python ersetzt VBA"
    # Filter nach dem anderen Typ ist leer
    assert client.get(f"/api/objekte/{a['id']}/links?typ=verweis").json() == []


def test_link_endpoint_weist_ungueltigen_typ_ab(client):
    a = client.post("/api/objekte", json={"type": "code", "title": "a"}).json()
    b = client.post("/api/objekte", json={"type": "code", "title": "b"}).json()
    r = client.post(f"/api/objekte/{a['id']}/links", json={
        "ziel_id": b["id"], "typ": "quatsch"})
    assert r.status_code == 422


def test_link_filter_mit_ungueltigem_typ_ist_422(client):
    a = client.post("/api/objekte", json={"type": "code", "title": "a"}).json()
    assert client.get(f"/api/objekte/{a['id']}/links?typ=quatsch").status_code == 422


def test_link_delete_nur_ein_typ(client):
    a = client.post("/api/objekte", json={"type": "code", "title": "a"}).json()
    b = client.post("/api/objekte", json={"type": "code", "title": "b"}).json()
    client.post(f"/api/objekte/{a['id']}/links", json={"ziel_id": b["id"]})
    client.post(f"/api/objekte/{a['id']}/links",
                json={"ziel_id": b["id"], "typ": "ersetzt"})

    r = client.delete(f"/api/objekte/{a['id']}/links/{b['id']}?typ=ersetzt")
    assert r.status_code == 200
    rest = client.get(f"/api/objekte/{a['id']}/links").json()
    assert [l["typ"] for l in rest] == ["verweis"]

    # Ohne typ entfernt der DELETE alle restlichen Links auf das Ziel
    client.delete(f"/api/objekte/{a['id']}/links/{b['id']}")
    assert client.get(f"/api/objekte/{a['id']}/links").json() == []


def test_link_auf_geloeschtes_ziel_liefert_ziel_null(client):
    a = client.post("/api/objekte", json={"type": "code", "title": "a"}).json()
    b = client.post("/api/objekte", json={"type": "code", "title": "b"}).json()
    client.post(f"/api/objekte/{a['id']}/links", json={"ziel_id": b["id"]})
    client.delete(f"/api/objekte/{b['id']}")

    links = client.get(f"/api/objekte/{a['id']}/links").json()
    assert len(links) == 1
    assert links[0]["ziel"] is None


def test_health_meldet_routing(client):
    daten = client.get("/api/health").json()
    assert daten["status"] == "ok"
    assert set(daten["modelle"]) >= {"chat", "verfeinern", "codegen"}
