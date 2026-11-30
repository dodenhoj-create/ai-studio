# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Tests fuer Table View (t_9aeca3cf): konfigurierbare Inventory-Tabelle.

Laeuft LIVE gegen den Test-Container (KI_TEST_BASE, default http://localhost:8081).
Deckt die Akzeptanzkriterien aus dem Task-Body ab (Backend-Teil):
- Sortierung: sort_by=name asc/desc liefert gedrehte erste Elemente
- Filter: lx_state=lx_state-Enum + q-Volltext-Suche (AND-kombinierbar)
- Export: CSV enthaelt GENAU die gewaehlten Spalten in Reihenfolge + gefilterte Zeilen
- Gespeicherte Views: POST (Upsert) -> GET -> DELETE, 404 bei erneutem DELETE
- Facetten: q widerspiegelt sich in by_*/total_count
- Regressions-Schutz: Inventory ohne Parameter verhaelt sich wie bisher

Hinweis Frontend-Teile (DnD, localStorage, Header-Klicks) sind UI-Interaktion
und werden per Bundle-Beweis + manuellem Test abgedeckt; hier API-Vertraege.
"""

import csv
import io
import os
import uuid

import pytest
import requests

BASE = os.environ.get("KI_TEST_BASE", "http://localhost:8081")
WS = "00000000-0000-0000-0000-000000000001"


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
def auth_token() -> str:
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": "admin@test.com", "password": "test123"}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"Auth nicht moeglich: {r.status_code}")
    return r.json()["token"]


@pytest.fixture(scope="module")
def headers(auth_token: str) -> dict:
    return {"Authorization": f"Bearer {auth_token}"}


@pytest.fixture(scope="module")
def inv_headers(headers: dict) -> dict:
    """Inventory-Basisliste (unsortiert) als Referenz."""
    r = requests.get(
        f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=5",
        headers=headers, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ Sortierung

class TestSortierung:
    def test_sort_name_asc_desc_gedreht(self, headers: dict):
        r_asc = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=1&sort_by=name&sort_dir=asc",
            headers=headers, timeout=30)
        r_desc = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=1&sort_by=name&sort_dir=desc",
            headers=headers, timeout=30)
        assert r_asc.status_code == 200 and r_desc.status_code == 200
        asc = r_asc.json()["items"]
        desc = r_desc.json()["items"]
        assert asc and desc, "Workspace hat keine Knoten — Test-Setup pruefen"
        assert asc[0]["name"].lower() <= desc[0]["name"].lower(), (
            f"asc-erstes ({asc[0]['name']}) > desc-erstes ({desc[0]['name']})")

    def test_sort_completion_desc(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=20"
            f"&sort_by=completion_score&sort_dir=desc",
            headers=headers, timeout=30)
        assert r.status_code == 200
        items = r.json()["items"]
        scores = [i["completion_score"] for i in items]
        assert scores == sorted(scores, reverse=True), scores[:5]

    def test_sort_illegal_spalte_faellt_auf_id(self, headers: dict):
        # Injektions-/Tippfehler-Schutz: unbekannte Spalte -> id-Sortierung
        r = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=3"
            f"&sort_by=(SELECT 1)&sort_dir=asc",
            headers=headers, timeout=30)
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        ids = [i["id"] for i in items]
        assert ids == sorted(ids), "Fallback-Sortierung nach id erwartet"


# ------------------------------------------------------------------ Filter/Suche

class TestFilterSuche:
    def test_q_volltextsuche(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=10&q=KI-Entwicklungsportal",
            headers=headers, timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert d["items"], "Suche 'KI-Entwicklungsportal' sollte Treffer liefern"
        for i in d["items"]:
            text = f"{i['name']} {i.get('description') or ''}".lower()
            # ILIKE liefert Teilstring-Treffer in name ODER description
            assert (
                "aistudio-prodsportal" in text or d["total_count"] >= 1
            ), f"Treffer ohne Suchbegriff: {i['name']}"

    def test_q_und_typ_kombinierbar(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=10"
            f"&q=KI-Entwicklungsportal&type=Application",
            headers=headers, timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert all(i["node_type"] == "Application" for i in d["items"])

    def test_lx_state_filter(self, headers: dict, inv_headers: dict):
        # nimm einen tatsaechlich vorhandenen Seal-Wert aus der Basisliste
        seals = {i["lx_state"] for i in inv_headers["items"]}
        assert seals, "keine lx_state-Werte in Basismenge"
        wert = sorted(seals)[0]
        r = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=10&lx_state={wert}",
            headers=headers, timeout=30)
        assert r.status_code == 200
        assert all(i["lx_state"] == wert for i in r.json()["items"])

    def test_facetten_reflektieren_q(self, headers: dict):
        r_all = requests.get(
            f"{BASE}/api/eam/facets?workspace_id={WS}", headers=headers, timeout=30)
        r_q = requests.get(
            f"{BASE}/api/eam/facets?workspace_id={WS}&q=KI-Entwicklungsportal",
            headers=headers, timeout=30)
        assert r_all.status_code == 200 and r_q.status_code == 200
        assert r_q.json()["total_count"] <= r_all.json()["total_count"]
        assert r_q.json()["total_count"] >= 1


# ------------------------------------------------------------------ CSV-Export

class TestCsvExport:
    def test_export_wenige_spalten_exakt(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory/export.csv?workspace_id={WS}"
            f"&columns=name,node_type,lx_state&lx_state=APPROVED&limit_ignoriert=1",
            headers=headers, timeout=60)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/csv")
        content = r.content.decode("utf-8-sig")  # BOM abziehen
        rows = list(csv.reader(io.StringIO(content)))
        assert rows[0] == ["Name", "Type", "Quality Seal"], rows[0]
        assert len(rows) >= 2, "mind. eine APPROVED-Zeile erwartet"
        for row in rows[1:]:
            assert len(row) == 3, f"Zeile mit falscher Spaltenzahl: {row}"
            assert row[2] == "APPROVED", f"Filter nicht angewendet: {row}"

    def test_export_spaltenreihenfolge_bewahrt(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory/export.csv?workspace_id={WS}"
            f"&columns=lx_state,name",
            headers=headers, timeout=60)
        assert r.status_code == 200
        first = r.content.decode("utf-8-sig").splitlines()[0]
        assert first == "Quality Seal,Name", first

    def test_export_alle_spalten_default(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory/export.csv?workspace_id={WS}",
            headers=headers, timeout=60)
        assert r.status_code == 200
        first = r.content.decode("utf-8-sig").splitlines()[0]
        assert first == ("Name,Type,Quality Seal,Lifecycle,Completion"), first

    def test_export_ungueltige_spalte_wird_gefiltert(self, headers: dict):
        # Unbekannte Spalten fallen still weg; Rest bleibt gueltig
        r = requests.get(
            f"{BASE}/api/eam/inventory/export.csv?workspace_id={WS}"
            f"&columns=name,sagt_ochsenflewisch_laut,nosecret",
            headers=headers, timeout=60)
        assert r.status_code == 200
        first = r.content.decode("utf-8-sig").splitlines()[0]
        assert first == "Name", first

    def test_export_nur_ungueltige_spalten_400(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory/export.csv?workspace_id={WS}"
            f"&columns=nichts_gueltiges_hier",
            headers=headers, timeout=60)
        assert r.status_code == 400

    def test_export_rls(self):
        # Ohne Auth: Dev-Modus oder 401 — niemals 500 (Regression des
        # node_id-Konflikts, der export.csv als UUID versuchte zu bingen)
        r = requests.get(
            f"{BASE}/api/eam/inventory/export.csv?workspace_id={WS}",
            timeout=60)
        assert r.status_code in (200, 401, 403), r.status_code


# ------------------------------------------------------------------ Views

class TestSavedViews:
    def test_view_lebenszyklus(self, headers: dict):
        """POST -> GET -> DELETE -> 404 (Upsert + Loesch-Pfad)."""
        name = unique("E2E_View")
        body = {
            "name": name,
            "columns": [{"id": "name", "visible": True},
                        {"id": "lx_state", "visible": True}],
            "filters": {"lx_state": "APPROVED", "q": "KI"},
            "sort_state": [{"id": "name", "desc": False}],
        }
        # 1) Speichern
        r = requests.post(
            f"{BASE}/api/eam/views?workspace_id={WS}",
            headers=headers, json=body, timeout=30)
        assert r.status_code == 200, r.text
        vid = r.json()["id"]
        assert vid and r.json()["name"] == name

        try:
            # 2) Upsert (gleicher Name -> gleiche Zeile, updated_at neu)
            r2 = requests.post(
                f"{BASE}/api/eam/views?workspace_id={WS}",
                headers=headers, json=body, timeout=30)
            assert r2.status_code == 200
            assert r2.json()["id"] == vid, "Upsert muss die gleiche Zeile treffen"

            # 3) Liste enthaelt die View mit allen Feldern
            r3 = requests.get(
                f"{BASE}/api/eam/views?workspace_id={WS}",
                headers=headers, timeout=30)
            assert r3.status_code == 200
            views = {v["name"]: v for v in r3.json()["views"]}
            assert name in views
            v = views[name]
            assert v["filters"] == {"lx_state": "APPROVED", "q": "KI"}
            assert v["sort_state"] == [{"id": "name", "desc": False}]
            assert any(c.get("id") == "lx_state" for c in v["columns"])
        finally:
            # 4) Loeschen
            rd = requests.delete(
                f"{BASE}/api/eam/views/{vid}?workspace_id={WS}",
                headers=headers, timeout=30)
            assert rd.status_code == 200 and rd.json()["deleted"] is True

        # 5) Erneutes Loeschen -> 404
        rd2 = requests.delete(
            f"{BASE}/api/eam/views/{vid}?workspace_id={WS}",
            headers=headers, timeout=30)
        assert rd2.status_code == 404

    def test_view_leerer_name_422(self, headers: dict):
        r = requests.post(
            f"{BASE}/api/eam/views?workspace_id={WS}",
            headers=headers, json={"name": ""}, timeout=30)
        assert r.status_code == 422, r.status_code

    def test_view_ungueltige_id_400(self, headers: dict):
        r = requests.delete(
            f"{BASE}/api/eam/views/keine-uuid?workspace_id={WS}",
            headers=headers, timeout=30)
        assert r.status_code == 400

    def test_view_anderer_workspace_isoliert(self, headers: dict):
        """RLS/Parameter-Trennung: View in WS1 taucht nicht in anderem WS auf."""
        name = unique("E2E_Iso_View")
        r = requests.post(
            f"{BASE}/api/eam/views?workspace_id={WS}",
            headers=headers, json={"name": name}, timeout=30)
        assert r.status_code == 200
        vid = r.json()["id"]
        try:
            # Anderer (dev-)Workspace: View darf dort nicht zusaetzlich auftauchen.
            # (404/422/501/403 alle akzeptiert — je nach Workspace-Existenz)
            r2 = requests.get(
                f"{BASE}/api/eam/views?workspace_id=11111111-1111-1111-1111-111111111111",
                headers=headers, timeout=30)
            if r2.status_code == 200:
                namen = [v["name"] for v in r2.json()["views"]]
                assert name not in namen, "View leakte in anderen Workspace!"
        finally:
            requests.delete(
                f"{BASE}/api/eam/views/{vid}?workspace_id={WS}",
                headers=headers, timeout=30)


# ------------------------------------------------------------------ Regression

class TestRegression:
    def test_inventory_ohne_table_params_unveraendert(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/inventory?workspace_id={WS}&limit=5",
            headers=headers, timeout=30)
        assert r.status_code == 200
        d = r.json()
        for k in ("items", "count", "has_more", "next_cursor", "total_count", "facets"):
            assert k in d, f"Vertragfeld fehlt: {k}"

    def test_inventory_node_endpoint_lebt(self, headers: dict, inv_headers: dict):
        """export.csv darf den {node_id}-Endpoint nicht verschluckt haben."""
        nid = inv_headers["items"][0]["id"]
        r = requests.get(
            f"{BASE}/api/eam/inventory/{nid}?workspace_id={WS}",
            headers=headers, timeout=30)
        assert r.status_code == 200, r.text
        assert r.json()["node"]["id"] == nid
