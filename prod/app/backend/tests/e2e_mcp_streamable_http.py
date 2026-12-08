# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-E2E: Rust MCP Server (Streamable HTTP, julyve_mcp) auf Test-Stack :8081.

Verifikation Task t_1f7b0875:
- 7 Tools identisch erreichbar (tools/list)
- Streamable HTTP stateless (kein SSE-Setup nötig, jedes POST autonom)
- Zero-Trust Gate: Agent+APPROVED => Draft statt direktes UPDATE + Audit-Zeile
- SSE-Upgrade-Framing, Notification 202, Batch
"""
import json
import sys

import requests

BASE = "http://localhost:80"  # im Container (:80; Host-Map ist 8081)
WS = "00000000-0000-0000-0000-000000000001"

Fails: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        Fails.append(name)


def main() -> int:
    # ---- Auth ----
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": "admin@test.com", "password": "test123"}, timeout=30)
    assert r.status_code == 200, r.text
    H = {"Authorization": "Bearer " + r.json()["token"]}

    # ---- tools/list über Streamable HTTP (stateless, kein SSE-Setup) ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                      headers=H, timeout=30)
    check("streamable-http POST tools/list", r.status_code == 200, str(r.status_code))
    tools = [t["name"] for t in r.json()["result"]["tools"]]
    check("7 Tools via /mcp/v1/http", len(tools) == 7, ",".join(tools))

    # ---- initialize (Protokoll-Versions-Negotiation) ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 2, "method": "initialize",
                            "params": {"protocolVersion": "2025-03-26"}},
                      headers=H, timeout=30)
    check("initialize 2025-03-26", r.json()["result"]["protocolVersion"] == "2025-03-26")
    init = r.json()["result"]
    engine = init.get("engine")

    # ---- Notification -> 202 ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                      headers=H, timeout=30)
    check("Notification -> 202 Accepted", r.status_code == 202, str(r.status_code))

    # ---- SSE-Upgrade-Framing ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 3, "method": "ping"},
                      headers={**H, "Accept": "application/json, text/event-stream"},
                      timeout=30)
    check("SSE-Upgrade-Framing", r.status_code == 200
          and r.headers["content-type"].startswith("text/event-stream")
          and r.text.startswith("event: message\ndata: "))

    # ---- tool 1: eam_search_graph (identisches Ergebnis wie Python-Version) ----
    args = {"workspace_id": WS, "query": "KI-Entwicklungsportal"}
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                            "params": {"name": "eam_search_graph",
                                       "arguments": args}},
                      headers=H, timeout=30)
    d1 = json.loads(r.json()["result"]["content"][0]["text"])
    check("tool1 eam_search_graph", d1["count"] >= 1, f"{d1['count']} Treffer")

    # Referenz: derselbe Call über den LEGACY-SSE-Server (Identität beider Wege)
    sse = requests.get(f"{BASE}/mcp/v1/sse", headers=H, stream=True, timeout=30)
    import re as _re
    session = None
    for line in sse.iter_lines(chunk_size=1, decode_unicode=True):
        m = _re.search(r"session_id=([a-f0-9]+)", line or "")
        if m:
            session = m.group(1)
            break
    sse.close()
    check("Legacy-SSE Session offen", bool(session))
    lr = requests.post(f"{BASE}/mcp/v1/messages?session_id={session}",
                       json={"jsonrpc": "2.0", "id": 1,
                             "method": "tools/call",
                             "params": {"name": "eam_search_graph",
                                        "arguments": args}},
                       headers=H, timeout=30)
    d_legacy = json.loads(lr.json()["result"]["content"][0]["text"])
    check("tool1 Identisch: Rust-HTTP vs Legacy-SSE",
          d1 == d_legacy, f"HTTP={d1['count']} SSE={d_legacy['count']}")

    # ---- tool 2: eam_calculate_blast_radius ----
    inv = requests.get(
        f"{BASE}/api/eam/inventory?workspace_id={WS}&q=KI-Entwicklungsportal"
        f"&node_type=Application&page_size=50", headers=H, timeout=30).json()
    app_id = None
    for n in inv["items"]:
        if "(Prod)" in (n.get("name") or ""):
            app_id = n["id"]
            break
    assert app_id, "KI-Entwicklungsportal (Prod) nicht gefunden"
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                            "params": {"name": "eam_calculate_blast_radius",
                                       "arguments": {"workspace_id": WS,
                                                     "node_id": app_id}}},
                      headers=H, timeout=30)
    d2 = json.loads(r.json()["result"]["content"][0]["text"])
    check("tool2 eam_calculate_blast_radius", d2["affected_count"] >= 1,
          f"affected={d2['affected_count']} engine={d2.get('engine')}")
    r2b = requests.post(f"{BASE}/mcp/v1/http",
                        json={"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                              "params": {"name": "eam_calculate_blast_radius",
                                         "arguments": {"workspace_id": WS,
                                                       "node_id": app_id,
                                                       "max_depth": 2}}},
                        headers=H, timeout=30)
    d2b = json.loads(r2b.json()["result"]["content"][0]["text"])
    check("tool2 Tiefe 2 + via-Listen",
          d2b["affected_count"] >= 1
          and all(isinstance(i.get("via"), list) for i in d2b["items"]))

    # ---- tool 3: eam_check_architecture_compliance ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                            "params": {"name": "eam_check_architecture_compliance",
                                       "arguments": {"workspace_id": WS,
                                                     "eam_node_id": app_id}}},
                      headers=H, timeout=30)
    d3 = json.loads(r.json()["result"]["content"][0]["text"])
    check("tool3 compliance (drift+ownership+lx_state)",
          "drift" in d3 and "ownership_states" in d3
          and "compliant" in d3, f"compliant={d3.get('compliant')}")

    # ---- tool 5: togaf_validate_decision_table ----
    et = {
        "conditions": [{"id": "C1", "name": "Preis > 100"},
                       {"id": "C2", "name": "Kunde Premium"}],
        "rules": [{"id": "R1", "condition_ids": ["C1", "C2"],
                   "action": "Rabatt"},
                  {"id": "R2", "condition_ids": ["C1"],
                   "action": "Kein Rabatt"}],
    }
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                            "params": {"name": "togaf_validate_decision_table",
                                       "arguments": et}},
                      headers=H, timeout=30)
    d5 = r.json()["result"]["content"][0]["text"]
    check("tool5 togaf_validate_decision_table", isinstance(d5, str) and len(d5) > 2)

    # ---- tool 6: togaf_initialize_from_board (negativ-Test, kein Seed-Node) ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                            "params": {"name": "togaf_initialize_from_board",
                                       "arguments": {"workspace_id": WS,
                                                     "node_id": app_id}}},
                      headers=H, timeout=30)
    t6 = r.json()
    ok6 = ("result" in t6) or ("error" in t6)
    check("tool6 togaf_initialize_from_board (antwortet, kein Crash)", ok6,
          "result" if "result" in t6 else f"error={t6.get('error', {}).get('message', '')[:80]}")

    # ---- tool 7: infra_report_discovery_state ----
    r = requests.post(f"{BASE}/mcp/v1/http",
                      json={"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                            "params": {"name": "infra_report_discovery_state",
                                       "arguments": {"workspace_id": WS}}},
                      headers=H, timeout=30)
    d7 = json.loads(r.json()["result"]["content"][0]["text"])
    check("tool7 infra_report_discovery_state",
          "by_type" in d7 and "by_seal" in d7 and "by_lifecycle" in d7,
          f"{sum(d7['by_type'].values())} Nodes")

    # ---- Tool 4: Zero-Trust Gate — APPROVED-Knoten suchen ----
    inv2 = requests.get(f"{BASE}/api/eam/inventory?workspace_id={WS}"
                        f"&page_size=200", headers=H, timeout=30).json()
    zustand = None
    ziel_app = None
    for n in inv2["items"]:
        st = (n.get("lx_state") or "").upper()
        if st == "APPROVED":
            zustand = "APPROVED"
            ziel_app = n["id"]
            break
    if ziel_app is None:
        for n in inv2["items"]:
            st = (n.get("lx_state") or "").upper()
            if st == "DRAFT":
                zustand = "DRAFT"
                ziel_app = n["id"]
                break
    if zustand == "APPROVED":
        r = requests.post(f"{BASE}/mcp/v1/http",
                          json={"jsonrpc": "2.0", "id": 11,
                                "method": "tools/call",
                                "params": {"name": "board_propose_decision_draft",
                                           "arguments": {
                                               "workspace_id": WS,
                                               "node_id": ziel_app,
                                               "properties_patch": {"beschreibung": "E2E-Gate-Test"},
                                               "begruendung": "Live-E2E Zero-Trust Gate (t_1f7b0875)",
                                               "status": "APPLY"}}},
                          headers=H, timeout=30)
        d4 = r.json()["result"]["content"][0]["text"]
        d4 = json.loads(d4)
        check("Gate: APPROVED+Agent => ZERO_TRUST_MUTATION",
              d4.get("gate") == "ZERO_TRUST_MUTATION"
              and d4.get("blocked_direct_write") is True,
              f"draft_id={d4.get('draft_id')}")
        check("Gate: Draft PENDING + Freigabe-Endpoint",
              d4.get("draft_status") == "PENDING"
              and "/proposed-changes" in d4.get("freigabe_endpoint", ""))

        # Audit-Zeile in proposed_node_changes prüfen (asyncpg direkt)
        import asyncio as _asyncio
        import asyncpg as _asyncpg
        import os as _os
        async def _audit_query():
            conn = await _asyncpg.connect(_os.environ["DATABASE_URL"])
            try:
                return await conn.fetchrow(
                    "SELECT draft_id, status, engine"
                    " FROM julyve_enterprise.proposed_node_changes"
                    " WHERE node_id = $1::uuid"
                    " ORDER BY created_at DESC LIMIT 1", ziel_app)
            finally:
                await conn.close()
        audit = _asyncio.get_event_loop().run_until_complete(_audit_query())
        check("Audit-Zeile in proposed_node_changes", audit is not None,
              dict(audit) if audit else "keine")
        check("Audit engine=rust", bool(audit) and audit["engine"] == "rust",
              dict(audit) if audit else "keine")

        # Knoten unverändert? (APPROVED darf nicht überschrieben sein)
        node_now = [n for n in inv2["items"] if n["id"] == ziel_app][0]
        node_props = requests.get(
            f"{BASE}/api/eam/bridge/nodes/{ziel_app}", headers=H,
            timeout=30).json()
        props_now = node_props.get("properties") or node_props
        check("Gate: Direkt-Write blockiert (PATCH nicht ausgefuehrt)",
              props_now.get("beschreibung") != "E2E-Gate-Test",
              str(type(node_props)))

        # Cleanup: Gate-Draft am Knoten entfernen (Audit-Zeile bleibt)
        async def _cleanup_gate_draft():
            conn = await _asyncpg.connect(_os.environ["DATABASE_URL"])
            try:
                await conn.execute(
                    "UPDATE julyve_enterprise.architecture_nodes"
                    " SET properties = properties - 'proposed_change'"
                    " WHERE id = $1::uuid", ziel_app)
            finally:
                await conn.close()
        _asyncio.get_event_loop().run_until_complete(_cleanup_gate_draft())
        print("(Cleanup: Draft am Knoten entfernt, Audit-Zeile bleibt)")
    else:
        print("SKIP Gate-Live-Test (kein APPROVED-Knoten gefunden — "
              f"zustand={zustand})")

    # ---- tool 4 auf DRAFT-Knoten: regulär (Gate greift nicht) ----
    draft_node = None
    for n in inv2["items"]:
        if (n.get("lx_state") or "").upper() == "DRAFT":
            draft_node = n["id"]
            break
    if draft_node:
        r = requests.post(f"{BASE}/mcp/v1/http",
                          json={"jsonrpc": "2.0", "id": 12,
                                "method": "tools/call",
                                "params": {"name": "board_propose_decision_draft",
                                           "arguments": {
                                               "workspace_id": WS,
                                               "node_id": draft_node,
                                               "properties_patch": {"e2e_marker": "t_1f7b0875"},
                                               "begruendung": "E2E DRAFT-Zweig",
                                               "status": "APPLY"}}},
                          headers=H, timeout=30)
        d4b = json.loads(r.json()["result"]["content"][0]["text"])
        check("Gate-frei: DRAFT-Knoten => DIRECT_WRITE",
              d4b.get("gate") == "DIRECT_WRITE" and d4b.get("applied") is True,
              str(d4b.get("patch_keys")))
        # Cleanup (asyncpg direkt)
        async def _cleanup_marker():
            conn = await _asyncpg.connect(_os.environ["DATABASE_URL"])
            try:
                await conn.execute(
                    "UPDATE julyve_enterprise.architecture_nodes"
                    " SET properties = properties - 'e2e_marker'"
                    " WHERE id = $1::uuid", draft_node)
            finally:
                await conn.close()
        _asyncio.get_event_loop().run_until_complete(_cleanup_marker())

    print()
    if Fails:
        print(f"ERGEBNIS: {len(Fails)} FAIL(S): {Fails}")
        return 1
    print("ERGEBNIS: ALLE CHECKS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
