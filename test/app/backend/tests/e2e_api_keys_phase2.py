# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-E2E Phase 2: API-Key-Kreislauf im Test-Container (Task-Body-Verifikation)."""
import sys
import requests

BASE = "http://localhost:80"
Fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not cond:
        Fails.append(name)


def main():
    # ---- 1) JWT-Login ----
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"email": "admin@test.com", "password": "test123"},
                      timeout=30)
    check("JWT-Login", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        print(r.text[:300])
        return 1
    JWT = r.json()["token"]
    H = {"Authorization": f"Bearer {JWT}"}

    # ---- 2) POST /api/auth/api-keys: Key erstellen (show-once) ----
    r = requests.post(f"{BASE}/api/auth/api-keys", headers=H, json={
        "name": "Phase2-E2E-Key", "mcp_enabled": False, "expires_at": None},
        timeout=30)
    check("POST api-keys -> 201", r.status_code == 201,
          f"{r.status_code}: {r.text[:200]}")
    if r.status_code != 201:
        return 1
    erstellt = r.json()
    TOKEN = erstellt.get("token", "")
    check("Klartext show-once im Response", TOKEN.startswith("jve_pat_"),
          TOKEN[:16] + "...")
    check("Klartext-Laenge 51 (jve_pat_ + 43)", len(TOKEN) == 51,
          str(len(TOKEN)))
    check("key_prefix = 12 Zeichen", len(erstellt.get("key_prefix", "")) == 12,
          erstellt.get("key_prefix", ""))
    KEY_ID = erstellt["id"]

    # ---- 3) GET /api/auth/api-keys: Liste ohne Klartext ----
    r = requests.get(f"{BASE}/api/auth/api-keys", headers=H, timeout=30)
    check("GET api-keys -> 200", r.status_code == 200, str(r.status_code))
    keys = r.json().get("keys", [])
    check("Key in Liste", any(k["id"] == KEY_ID for k in keys),
          f"{len(keys)} Keys")
    check("Liste OHNE Klartext", all("token" not in k for k in keys))

    # ---- 4) API-Key als Bearer nutzen: EAM-Endpoint mit RLS-Pfad ----
    KH = {"Authorization": f"Bearer {TOKEN}"}
    r = requests.get(f"{BASE}/api/eam/dashboards", headers=KH, timeout=60)
    check("EAM-Request mit API-Key (RLS-Pfad)", r.status_code == 200,
          str(r.status_code))

    # Key-Verwaltung per API-Key -> 403 (nie per Key)
    r = requests.get(f"{BASE}/api/auth/api-keys", headers=KH, timeout=30)
    check("Key-Verwaltung per API-Key -> 403", r.status_code == 403,
          str(r.status_code))

    # ---- 5) MCP-Endpunkt mit mcp_enabled=false -> 403 ----
    r = requests.post(f"{BASE}/mcp/v1/http", headers=KH,
                      json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                      timeout=30)
    check("MCP mit mcp_enabled=false -> 403", r.status_code == 403,
          str(r.status_code))

    # ---- 6) DELETE -> Key sofort unwirksam (401) ----
    r = requests.delete(f"{BASE}/api/auth/api-keys/{KEY_ID}", headers=H,
                        timeout=30)
    check("DELETE api-keys/{id} -> 200", r.status_code == 200,
          str(r.status_code))
    r = requests.get(f"{BASE}/api/eam/dashboards", headers=KH, timeout=60)
    check("revoked Key -> 401", r.status_code == 401, str(r.status_code))

    # ---- 7) EAM-Request mit JWT weiterhin ok ----
    r = requests.get(f"{BASE}/api/eam/dashboards", headers=H, timeout=60)
    check("JWT-Pfad unveraendert (200)", r.status_code == 200,
          str(r.status_code))

    print()
    print("=== ERGEBNIS:", "ALLE OK" if not Fails else
          f"{len(Fails)} FEHLER: {Fails}", "===")
    return 1 if Fails else 0


if __name__ == "__main__":
    sys.exit(main())
