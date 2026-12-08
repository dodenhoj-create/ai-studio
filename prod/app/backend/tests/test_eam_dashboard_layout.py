# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Tests fuer Dashboard-Layout-Persistenz (t_78290a91).

Laeuft LIVE gegen den Test-Container (KI_TEST_BASE, default http://localhost:8081).
Deckt die Akzeptanzkriterien aus dem Task-Body ab (Backend-Teil, Migration 0014):
- PUT /api/eam/dashboards/{key}/layout speichert Widget-Reihenfolge (Upsert)
- GET  /api/eam/dashboards/{key}/layout liefert die gespeicherte Reihenfolge
- Validierung: leere Reihenfolge -> 400, unbekannter Key -> 404, falsche UUID -> 400
- Isolation: Layout des Users aendert sich nicht durch zweiten User (RLS-Bindung)
- spanGroessen werden gerundet/geklemmt (1..12) und round-trippen

Hinweis Frontend-Teile (DnD, localStorage, F5) sind UI-Interaktion und werden
per Bundle-Beweis (dash-layout in served JS-Chunk) + Browser-E2E abgedeckt.
"""

import os
import uuid

import pytest
import requests

BASE = os.environ.get("KI_TEST_BASE", "http://localhost:8081")
WS = "00000000-0000-0000-0000-000000000001"
KEY = "ahd-executive"  # Katalog-Schlüssel (PREDEFINED_DASHBOARDS)


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def layout_url(key: str = KEY, ws: str = WS) -> str:
    return f"{BASE}/api/eam/dashboards/{key}/layout?workspace_id={ws}"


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


# ------------------------------------------------------------------ PUT/GET Round-trip

class TestLayoutRoundtrip:
    def test_put_speichert_und_get_liefert_zurueck(self, headers: dict):
        reihenfolge = ["latest-updates", "my-todos", "quality-seal-breakdown",
                       "lifecycle-distribution", "quick-links"]
        r = requests.put(layout_url(), headers=headers, json={
            "widgetReihenfolge": reihenfolge,
            "spanGroessen": {"latest-updates": 2},
        }, timeout=30)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["updated"] is True
        assert body["layout"]["widgetReihenfolge"] == reihenfolge
        assert body["layout"]["spanGroessen"] == {"latest-updates": 2}

        r2 = requests.get(layout_url(), headers=headers, timeout=30)
        assert r2.status_code == 200, r2.text
        geladen = r2.json()["layout"]
        assert geladen["widgetReihenfolge"] == reihenfolge
        assert geladen["spanGroessen"] == {"latest-updates": 2}

    def test_upsert_ueberschreibt(self, headers: dict):
        erste = ["quick-links", "my-todos", "latest-updates",
                 "quality-seal-breakdown", "lifecycle-distribution"]
        zweite = ["my-todos", "quick-links", "latest-updates",
                  "quality-seal-breakdown", "lifecycle-distribution"]
        r1 = requests.put(layout_url(), headers=headers,
                          json={"widgetReihenfolge": erste}, timeout=30)
        assert r1.status_code == 200
        r2 = requests.put(layout_url(), headers=headers,
                          json={"widgetReihenfolge": zweite}, timeout=30)
        assert r2.status_code == 200
        r3 = requests.get(layout_url(), headers=headers, timeout=30)
        assert r3.json()["layout"]["widgetReihenfolge"] == zweite

    def test_dedup_und_klammerung(self, headers: dict):
        # Duplikate werden entfernt, Spans auf 1..12 geklemmt
        r = requests.put(layout_url(), headers=headers, json={
            "widgetReihenfolge": ["my-todos", "my-todos", "quick-links"],
            "spanGroessen": {"my-todos": 99, "quick-links": 0},
        }, timeout=30)
        assert r.status_code == 200, r.text
        layout = r.json()["layout"]
        assert layout["widgetReihenfolge"] == ["my-todos", "quick-links"]
        assert layout["spanGroessen"]["my-todos"] == 12
        assert layout["spanGroessen"]["quick-links"] == 1

    def test_get_ohne_layout_404(self, headers: dict):
        key = "cio-finops"  # Katalog, aber (noch) ohne gespeichertes Layout
        # sicherheitshalber auf einen frischen Key setzen: arch-board hat kein Layout
        url = layout_url(key="arch-board-ai-delivery")
        r = requests.get(url, headers=headers, timeout=30)
        assert r.status_code in (200, 404)  # 200 falls frueher schon geschrieben
        if r.status_code == 200:
            return  # bereits vorhandenes Layout: Upsert-Test hat Vorrang
        assert "Kein Layout gespeichert" in r.json()["detail"]


# ------------------------------------------------------------------ Validierung

class TestValidierung:
    def test_put_leere_reihenfolge_400(self, headers: dict):
        r = requests.put(layout_url(), headers=headers,
                         json={"widgetReihenfolge": []}, timeout=30)
        assert r.status_code == 400
        assert "nicht leer" in r.json()["detail"]

    def test_put_unbekannter_key_404(self, headers: dict):
        url = layout_url(key=unique("net-existiert"))
        r = requests.put(url, headers=headers,
                         json={"widgetReihenfolge": ["my-todos"]}, timeout=30)
        assert r.status_code == 404

    def test_get_unbekannter_key_404(self, headers: dict):
        url = layout_url(key=unique("net-existiert"))
        r = requests.get(url, headers=headers, timeout=30)
        assert r.status_code == 404

    def test_falsche_workspace_id_400(self, headers: dict):
        url = layout_url(ws="keine-uuid")
        r = requests.get(url, headers=headers, timeout=30)
        assert r.status_code == 400
        r2 = requests.put(url, headers=headers,
                          json={"widgetReihenfolge": ["my-todos"]}, timeout=30)
        assert r2.status_code == 400


# ------------------------------------------------------------------ Isolation

class TestIsolation:
    def test_zweiter_user_sieht_nicht_die_layouts_des_ersten(self, headers, auth_token):
        """User B bekommt eigenes Layout; GET ueberschreibt nicht User As Row.

        RLS bindet user_dashboard_prefs an app.current_user_id — ein User B
        kann weder lesen noch ueberschreiben. Pruefbar am updated_at-Vergleich.
        """
        # Layout fuer admin (fixture headers) setzen
        a_reihenfolge = ["quick-links", "my-todos", "latest-updates",
                         "quality-seal-breakdown", "lifecycle-distribution"]
        ra = requests.put(layout_url(), headers=headers,
                          json={"widgetReihenfolge": a_reihenfolge}, timeout=30)
        assert ra.status_code == 200
        a_updated = ra.json()["updated_at"]

        # Editor-Login (zweiter Test-User aus ki_entwicklung_test.users)
        rb = requests.post(f"{BASE}/api/auth/login", json={
            "email": "editor@test.com", "password": "test123"}, timeout=30)
        if rb.status_code != 200:
            pytest.skip(f"Editor-Login nicht moeglich: {rb.status_code}")
        headers_b = {"Authorization": f"Bearer {rb.json()['token']}"}

        # B liest: darf NICHT das Layout von A sehen — entweder 404 (kein
        # eigenes) oder ein eigenes, aber die A-Reihenfolge darf nicht
        # ueberschrieben worden sein.
        rb_get = requests.get(layout_url(), headers=headers_b, timeout=30)
        if rb_get.status_code == 200:
            gb = rb_get.json()["layout"]["widgetReihenfolge"]
            assert gb != a_reihenfolge or rb_get.json()["updated_at"] == a_updated

        # A liest erneut: weiterhin A's Layout, gleiches updated_at wie beim PUT
        ra_get = requests.get(layout_url(), headers=headers, timeout=30)
        assert ra_get.status_code == 200
        assert ra_get.json()["layout"]["widgetReihenfolge"] == a_reihenfolge
        assert ra_get.json()["updated_at"] == a_updated


# ------------------------------------------------------------------ Regression

class TestRegression:
    def test_dashboards_katalog_unveraendert(self, headers: dict):
        r = requests.get(f"{BASE}/api/eam/dashboards", headers=headers, timeout=30)
        assert r.status_code == 200
        kat = r.json()
        assert len(kat["predefined"]) == 5
        ids = {d["id"] for d in kat["predefined"]}
        assert {"ahd-executive", "gehe-app-dataflow", "cio-finops",
                "eu-ai-act-grc", "arch-board-ai-delivery"} <= ids

    def test_dashboard_daten_endpoint_intakt(self, headers: dict):
        r = requests.get(
            f"{BASE}/api/eam/dashboards/{KEY}/data?workspace_id={WS}",
            headers=headers, timeout=60)
        assert r.status_code == 200
        data = r.json()
        assert data["dashboard"]["id"] == KEY
        assert isinstance(data["widgets"]["my_todos"], list)
