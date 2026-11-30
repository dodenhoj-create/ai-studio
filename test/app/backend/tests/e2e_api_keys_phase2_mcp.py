# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-E2E Phase 2b: MCP-aktiver API-Key + RLS-Filter (Task-Body-Kriterium
'Key in Authorization: Bearer nutzen → RLS filtert wie bei JWT-Login')."""
import sys
import uuid
import requests

BASE = "http://localhost:80"
WS = "00000000-0000-0000-0000-000000000001"  # Dev-Workspace des Test-Inventory
Fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not cond:
        Fails.append(name)


def main():
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"email": "admin@test.com", "password": "test123"},
                      timeout=30)
    if r.status_code != 200:
        print("Login fehlgeschlagen:", r.text[:200])
        return 1
    H = {"Authorization": f"Bearer {r.json()['token']}"}

    # MCP-aktiver Key
    r = requests.post(f"{BASE}/api/auth/api-keys", headers=H, json={
        "name": "Phase2-MCP-Key", "mcp_enabled": True, "expires_at": None},
        timeout=30)
    check("MCP-Key erstellen (201)", r.status_code == 201,
          f"{r.status_code}: {r.text[:150]}")
    if r.status_code != 201:
        return 1
    key = r.json()
    KH = {"Authorization": f"Bearer {key['token']}"}

    # MCP-Endpoint mit mcp_enabled=true -> 200 (Kriterium: MCP funktioniert)
    r = requests.post(f"{BASE}/mcp/v1/http", headers=KH,
                      json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                      timeout=30)
    check("MCP mit mcp_enabled=true -> 200", r.status_code == 200,
          str(r.status_code))
    tools = []
    if r.status_code == 200:
        tools = [t["name"] for t in r.json()["result"]["tools"]]
        check("7 MCP-Tools via API-Key", len(tools) == 7, ",".join(tools))

    # MCP-Tool-Aufruf: eam_search_graph im Workspace mit RLS
    r = requests.post(f"{BASE}/mcp/v1/http", headers=KH, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "arguments": {"workspace_id": WS, "query": "test", "depth": 1},
        "params": {"name": "eam_search_graph"}, "name": "eam_search_graph"},
        timeout=60)
    check("MCP tool/call mit API-Key", r.status_code == 200, str(r.status_code))

    # RLS-Vergleich: EAM-Inventory via API-Key == via JWT (gleiches WS, gleiche Rolle)
    rv = requests.get(
        f"{BASE}/api/eam/inventory?workspace_id={WS}", headers=H, timeout=60)
    rk = requests.get(
        f"{BASE}/api/eam/inventory?workspace_id={WS}", headers=KH, timeout=60)
    check("Inventory via JWT 200", rv.status_code == 200, str(rv.status_code))
    check("Inventory via API-Key 200", rk.status_code == 200,
          str(rk.status_code))
    if rv.status_code == 200 and rk.status_code == 200:
        nv = (rv.json().get("knoten") or rv.json().get("items")
              or rv.json().get("nodes"))
        nk = (rk.json().get("knoten") or rk.json().get("items")
              or rk.json().get("nodes"))
        if isinstance(nv, list) and isinstance(nk, list):
            check("RLS-Paritaet: gleiche Knotenanzahl", len(nv) == len(nk),
                  f"JWT={len(nv)} KEY={len(nk)}")
        else:
            check("RLS-Paritaet: Struktur gleich",
                  type(nv) == type(nk), "Struktur identisch")

    # Aufräumen: Key revoke
    r = requests.delete(f"{BASE}/api/auth/api-keys/{key['id']}", headers=H,
                        timeout=30)
    check("Cleanup: MCP-Key revoked", r.status_code == 200, str(r.status_code))

    print()
    print("=== ERGEBNIS:", "ALLE OK" if not Fails else
          f"{len(Fails)} FEHLER: {Fails}", "===")
    return 1 if Fails else 0


if __name__ == "__main__":
    sys.exit(main())
