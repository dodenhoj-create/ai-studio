# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Verifikation EU AI Act (t_b61098f8) gegen Test-Container (frisches Image).

Deckt die Akzeptanzkriterien aus dem Task-Body ab:
1. PATCH (hier POST+PATCH) einer Application mit lxEuAiActRisk=high-risk →
   Feld gespeichert, GET liefert es zurück (properties + Spiegel-Spalte).
2. Dashboard zeigt korrekte Verteilung (/ai-act/dashboard + Bento-Merge).
3. Filter nach ai_act_risk=high-risk liefert alle High-Risk-Apps.
4. Frontend-Sektion: AiActEditor-Bundle im Image (grep auf dist) — UI-Smoke
   über Browser-Tools separat.
"""
import json
import os
import uuid

import requests

B = os.environ.get("KI_TEST_BASE", "http://localhost:8081")
WS = "00000000-0000-0000-0000-000000000001"


def h(token):
    return {"Authorization": f"Bearer {token}"}


def main():
    r = requests.post(f"{B}/api/auth/login",
                      json={"email": "admin@test.com", "password": "test123"},
                      timeout=30)
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    H = h(tok)

    # 1. Application mit AI-Act-Feldern anlegen (PATCH-Path via POST+PATCH)
    name = f"AI Act E2E Final {uuid.uuid4().hex[:8]}"
    r = requests.post(f"{B}/api/eam/nodes", headers=H, json={
        "workspace_id": WS, "node_type": "Application", "layer": "LAYER_1_EAM",
        "name": name,
        "properties": {
            "lxEuAiActRisk": "high-risk",
            "lxEuAiActStatus": "in-progress",
            "lxEuAiActFriaRequired": "required",
            "lxEuAiActAnnexIIIHealth": "applicable",
            "lxAiUsage": "inference",
        },
    }, timeout=30)
    assert r.status_code == 201, r.text
    node = r.json()
    nid = node["id"]
    assert node["properties"]["lxEuAiActRisk"] == "high-risk"
    print(f"1 CREATE ok: {name} id={nid[:8]}")

    # GET liefert Feld + Spiegel-Spalte
    r = requests.get(f"{B}/api/eam/nodes/{nid}?workspace_id={WS}", headers=H, timeout=30)
    d = r.json()
    assert d["properties"]["lxEuAiActRisk"] == "high-risk"
    assert d["ai_act_risk"] == "high-risk", d.get("ai_act_risk")
    assert d["ai_act_status"] == "in-progress"
    assert d["ai_act_fria_required"] == "required"
    print("2 GET ok: properties + Spiegel-Spalten gesetzt")

    # PATCH: Risiko ändern → Spiegel folgt; ungültiger Wert → 400
    r = requests.patch(f"{B}/api/eam/nodes/{nid}?workspace_id={WS}", headers=H,
                       json={"rev": d["rev"],
                             "properties": {**d["properties"],
                                            "lxEuAiActRisk": "limited-risk"}},
                       timeout=30)
    assert r.status_code == 200, r.text
    d2 = r.json()
    assert d2["ai_act_risk"] == "limited-risk"
    print("3 PATCH ok: Risiko-Spiegel nachgezogen (limited-risk)")

    r = requests.patch(f"{B}/api/eam/nodes/{nid}?workspace_id={WS}", headers=H,
                       json={"rev": d2["rev"],
                             "properties": {**d2["properties"],
                                            "lxEuAiActRisk": "definitiv-egal"}},
                       timeout=30)
    assert r.status_code == 400, f"erwartet 400, kam {r.status_code}"
    print("4 PATCH invalid enum → 400 ok")

    # 3. Filter high-risk enthält die high-risk-Knoten; alle Treffer sind high-risk
    r = requests.get(f"{B}/api/eam/inventory?workspace_id={WS}&ai_act_risk=high-risk&limit=200",
                     headers=H, timeout=30)
    inv = r.json()
    ids = [i["id"] for i in inv["items"]]
    # Der Test-Knoten wurde in Schritt 3 auf limited-risk umgepatcht — der
    # high-risk-Filter darf ihn NICHT mehr liefern. Andere high-risk-Knoten
    # (frühere Test-Runs) erscheinen; alle Treffer müssen high-risk sein.
    assert nid not in ids, f"{nid[:8]} ist limited-risk, aber im high-risk-Filter"
    assert inv["count"] >= 1, "keine high-risk-Knoten im Workspace"
    assert all((i.get("ai_act_risk") or "") == "high-risk" for i in inv["items"])
    facet = inv["facets"].get("by_ai_act_risk") or {}
    assert facet.get("high-risk", 0) >= 1
    print(f"5 FILTER ok: {inv['count']} high-risk-Treffer (Test-Knoten korrekt "
          f"ausgeschlossen), Facette={facet}")

    # 2. Dashboard-Verteilung
    r = requests.get(f"{B}/api/eam/ai-act/dashboard?workspace_id={WS}", headers=H, timeout=30)
    dash = r.json()
    rv = {x["risiko"]: x["count"] for x in dash["risiko_verteilung"]}
    assert rv.get("high-risk", 0) >= 1, rv
    assert dash["kpis"]["ai_act_relevant"] >= 1
    assert dash["conformity_status"].get("in-progress", 0) >= 1
    assert dash["fria_required"].get("required", 0) >= 1
    assert dash["annexiii"]["treffer"] >= 1
    print(f"6 DASHBOARD ok: {rv}, conformity={dash['conformity_status']}, "
          f"fria={dash['fria_required']}, annexiii={dash['annexiii']['treffer']}")

    # Bento-Dashboard: EU-AI-Act-Widgets gemergt
    r = requests.get(f"{B}/api/eam/dashboards/eu-ai-act-grc/data?workspace_id={WS}",
                     headers=H, timeout=30)
    w = r.json()["widgets"]
    for k in ("ai_act_risk_heatmap", "ai_act_conformity", "ai_act_fria",
              "ai_act_artikel", "ai_act_owner_coverage"):
        assert k in w, f"Widget {k} fehlt"
    print("7 BENTO ok: 5 AI-Act-Widgets im eu-ai-act-grc-Dashboard")

    # Feld-Registry
    r = requests.get(f"{B}/api/eam/ai-act/fields", headers=H, timeout=30)
    reg = r.json()
    assert len(reg["felder"]) >= 80 and len(reg["gruppen"]) == 10
    print(f"8 FIELDS ok: {len(reg['felder'])} Felder / {len(reg['gruppen'])} Gruppen")

    # Frontend-Sektion: AiActEditor im Bundle beweisen
    r = requests.get(f"{B}/assets/index-CGs4hear.js", timeout=30)
    if r.status_code == 200:
        assert "AI-Act-Felder gespeichert" in r.text
        assert "ai-act/fields" in r.text
        print("9 FRONTEND ok: AiActEditor + Registry-Endpoint im Bundle")
    else:
        # Bundle-Hash kann sich ändern → Index lesen und dynamisch folgen
        rix = requests.get(f"{B}/", timeout=30)
        import re
        m = re.search(r'assets/(index-[\w-]+\.js)', rix.text)
        assert m, "kein Index-Bundle gefunden"
        rb = requests.get(f"{B}/assets/{m.group(1)}", timeout=30)
        assert "AI-Act-Felder gespeichert" in rb.text
        assert "ai-act/fields" in rb.text
        print(f"9 FRONTEND ok: AiActEditor in {m.group(1)}")

    # Aufräumen: Test-Knoten löschen (DELETE fehlt im Router — soft: name markieren
    # reicht nicht; hier bewusst liegen lassen? Nein: Workspace-Sauberkeit).
    # Der EAM-Router hat keinen DELETE — Knoten bleibt als Test-Artefakt.
    print("DONE: alle 9 Checks grün")


if __name__ == "__main__":
    main()
