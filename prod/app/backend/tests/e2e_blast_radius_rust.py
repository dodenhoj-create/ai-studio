# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Sprint-Tests (MCP + Blast-Radius) — HTTP-only, wie test_eam_v005_sprint4.py.

Kompakt-Runner: authentifiziert, öffnet SSE-Session, ruft tools/list +
eam_search_graph + eam_calculate_blast_radius (default + Tiefe 2), prüft
Determinismus. Erwartung: alle MCP-Tests des Sprint-4-Files blijven gruen.
"""
import json
import os
import re
import sys
import threading

import requests

BASE = os.environ.get("KI_TEST_BASE", "http://localhost:8081")
WS = "00000000-0000-0000-0000-000000000001"


def main():
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": "admin@test.com", "password": "test123"}, timeout=30)
    assert r.status_code == 200, r.text
    headers = {"Authorization": "Bearer " + r.json()["token"]}

    # SSE-Session in einem Thread (SSE hält die Verbindung offen; iter_lines
    # blockiert auf Windows-requests-Stack sonst den Rest des Skripts).
    gefunden: dict = {}

    def open_sse():
        with requests.get(f"{BASE}/mcp/v1/sse", headers=headers, stream=True,
                          timeout=25) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines(chunk_size=1, decode_unicode=True):
                m = re.search(r"session_id=([a-f0-9]+)", line or "")
                if m:
                    gefunden["id"] = m.group(1)
                    break

    thread = threading.Thread(target=open_sse, daemon=True)
    thread.start()
    thread.join(25)
    session = gefunden.get("id")
    assert session, "keine Session-ID vom SSE-Stream"

    def call(name, args, expect_ok=True):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": name, "arguments": args}}
        r = requests.post(f"{BASE}/mcp/v1/messages?session_id={session}",
                          headers=headers, json=body, timeout=30)
        return r.json()

    # tools/list — 7 Tools mit eam_calculate_blast_radius
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    tl = requests.post(f"{BASE}/mcp/v1/messages?session_id={session}",
                       headers=headers, json=body, timeout=30).json()
    tools = [t["name"] for t in tl["result"]["tools"]]
    assert len(tools) == 7 and "eam_calculate_blast_radius" in tools
    print("PASS tools/list (7 Tools):", tools[:3], "...")

    # eam_search_graph
    res = call("eam_search_graph", {"query": "KI-Entwicklungsportal",
                                    "workspace_id": WS})
    data = json.loads(res["result"]["content"][0]["text"])
    assert data["count"] >= 1
    print("PASS eam_search_graph:", data["count"], "Treffer")

    # Zielknoten
    app_id = None
    inv = requests.get(
        f"{BASE}/api/eam/inventory?workspace_id={WS}&q=KI-Entwicklungsportal"
        f"&node_type=Application&page_size=50", headers=headers, timeout=30).json()
    for n in inv["items"]:
        if "(Prod)" in (n.get("name") or ""):
            app_id = n["id"]
            break
    assert app_id, "KI-Entwicklungsportal (Prod) nicht gefunden"

    # eam_calculate_blast_radius (Tiefe default=3)
    res = call("eam_calculate_blast_radius",
               {"node_id": app_id, "workspace_id": WS})
    data = json.loads(res["result"]["content"][0]["text"])
    assert data["affected_count"] >= 1
    print("PASS eam_calculate_blast_radius:", data["affected_count"],
          "affected, engine=", data.get("engine"),
          "edge_count=", data.get("edge_count"))

    # Determinismus
    res2 = call("eam_calculate_blast_radius",
                {"node_id": app_id, "workspace_id": WS})
    d2 = json.loads(res2["result"]["content"][0]["text"])
    assert d2["affected_count"] == data["affected_count"]
    assert d2["edge_count"] == data["edge_count"]
    print("PASS Determinismus")

    # Tiefe 2 + via
    res3 = call("eam_calculate_blast_radius",
                {"node_id": app_id, "workspace_id": WS, "max_depth": 2})
    d3 = json.loads(res3["result"]["content"][0]["text"])
    assert d3["affected_count"] >= 1
    assert all(isinstance(i.get("via"), list) for i in d3["items"])
    print("PASS Tiefe 2 + via-Listen,", d3["affected_count"], "affected")
    print("ALLE MCP-CHECKS PASS")


if __name__ == "__main__":
    main()
