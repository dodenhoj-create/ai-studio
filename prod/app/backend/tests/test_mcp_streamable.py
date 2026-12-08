# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Hermetische Tests: MCP Streamable HTTP (Task t_1f7b0875, Argon-Fix #7+#3).

Zwei Ebenen:
1. Python-Dispatcher-Fallback (mcp_streamable.py _*_py-Funktionen) — ohne PG.
2. Rust-Modul julyve_mcp, falls installiert (Wheel) —
   Identitätsprüfung Rust-Fassade vs. Python-Referenz (Semantik-Vertrag).
   Ohne Wheel: SKIP (Container-Build installiert es optional).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.routers import mcp_streamable as ms  # noqa: E402
from backend.main import app  # noqa: E402

# ---------------------------------------------------------------------------
# Ebene 1: Python-Referenz-Implementierung (Rust-Semantik deckungsgleich)
# ---------------------------------------------------------------------------


def test_decode_requests_gueltiger_request():
    out = ms._decode_requests_py(
        '{"jsonrpc":"2.0","id":7,"method":"tools/list","params":{}}')
    assert len(out) == 1 and out[0][0] == 0
    frame = json.loads(out[0][1])
    assert frame["id"] == 7 and frame["method"] == "tools/list"


def test_decode_requests_notification_kein_id_feld():
    out = ms._decode_requests_py(
        '{"jsonrpc":"2.0","method":"notifications/initialized"}')
    frame = json.loads(out[0][1])
    assert "id" not in frame

    out2 = ms._decode_requests_py(
        '{"jsonrpc":"2.0","id":null,"method":"notifications/x"}')
    frame2 = json.loads(out2[0][1])
    assert "id" not in frame2


def test_decode_requests_parserfehler_32700():
    out = ms._decode_requests_py("{kein json")
    assert out[0][0] == 1
    err = json.loads(out[0][1])
    assert err["error"]["code"] == -32700 and err["id"] is None


def test_decode_requests_valider_32600():
    out = ms._decode_requests_py("42")
    err = json.loads(out[0][1])
    assert err["error"]["code"] == -32600


def test_decode_requests_batch_gemischt():
    out = ms._decode_requests_py(
        '[{"jsonrpc":"1.0","id":1,"method":"x"},'
        '{"jsonrpc":"2.0","id":2,"method":"ping"}]')
    assert out[0][0] == 1 and out[1][0] == 0
    err = json.loads(out[0][1])
    assert err["id"] == 1  # Fehler-Frame hebt die angefragte id auf


def test_initialize_verhandelt_version():
    r = json.loads(ms._initialize_py("2025-03-26"))
    assert r["protocolVersion"] == "2025-03-26"
    r2 = json.loads(ms._initialize_py("1999-01-01"))
    assert r2["protocolVersion"] == "2025-06-18"
    r3 = json.loads(ms._initialize_py(None))
    assert r3["serverInfo"]["name"] == "aistudio-eam-mcp"


def test_http_plan_py_202_notification():
    assert ms._http_plan_py("application/json", False, None, False, "") == \
        (202, "application/json", None)


def test_http_plan_py_400_protokollfehler():
    status, ctype, body = ms._http_plan_py(
        "application/json", False, -32700, True, "{}")
    assert (status, ctype) == (400, "application/json") and body == "{}"


def test_http_plan_py_sse_upgrade():
    status, ctype, body = ms._http_plan_py(
        "application/json, text/event-stream", False, None, True, '{"x":1}')
    assert (status, ctype) == (200, "text/event-stream")
    assert body.startswith("event: message\ndata: {\"x\":1}\n\n")


def test_http_plan_py_batch_bleibt_json():
    status, ctype, _ = ms._http_plan_py(
        "text/event-stream", True, None, True, "[]")
    assert (status, ctype) == (200, "application/json")


def test_http_plan_py_tool_fehler_http_200():
    status, _, _ = ms._http_plan_py(
        "application/json", False, -32601, True, "{}")
    assert status == 200


def test_gate_py_agent_approved_wird_draft():
    erlaubt, zu_draft, grund = ms._gate_evaluate_py(True, "APPROVED")
    assert not erlaubt and zu_draft and "APPROVED" in grund


def test_gate_py_mensch_approved_erlaubt():
    assert ms._gate_evaluate_py(False, "APPROVED") == (True, False, "")


def test_ist_agentic_py_app_konvention():
    # App-Konvention (eam.py): nur explizit is_agent=false = Mensch
    assert ms._ist_agentic_py({}) is True
    assert ms._ist_agentic_py({"is_agent": False}) is False
    assert ms._ist_agentic_py({"is_agent": True}) is True
    assert ms._ist_agentic_py({"is_agent": None}) is True


def test_draft_dict_schema_wie_legacy():
    d = ms._draft_dict("draft-abc", "mcp-agent", {"ziel": 1}, "Begr", "Grund")
    assert d["status"] == "PENDING" and d["typ"] == "MCP_MUTATION"
    assert d["gate"] == "Grund" and d["properties_patch"] == {"ziel": 1}
    assert d["angefragt_vom_agent"] == "mcp-agent"
    # created_at im Legacy-Format (ISO, Sekunden, ohne TZ-Suffix)
    assert len(d["created_at"]) == 19 and d["created_at"][10] == "T"


def test_gate_response_dict_schema_wie_legacy():
    r = ms._gate_response_dict("node-9", "draft-abc")
    assert r["gate"] == "ZERO_TRUST_MUTATION"
    assert r["blocked_direct_write"] is True
    assert r["draft_id"] == "draft-abc"
    assert "/nodes/node-9/proposed-changes" in r["freigabe_endpoint"]


# ---------------------------------------------------------------------------
# Ebene 2: Rust-Modul (falls installiert) — Semantik-Vertrag zur Referenz
# ---------------------------------------------------------------------------

julyve_mcp = pytest.importorskip(
    "julyve_mcp", reason="Rust-Modul julyve_mcp nicht installiert "
    "(Wheel optional — Python-Fallback greift dann)")


def test_rust_decode_identisch_zu_python():
    raw = ('[{"jsonrpc":"2.0","id":1,"method":"tools/list"},'
           '{"jsonrpc":"2.0","method":"notifications/initialized"},'
           '{"jsonrpc":"1.0","id":3,"method":"x"}]')
    rust = [(int(e), f) for e, f in julyve_mcp.decode_requests(raw)]
    py = ms._decode_requests_py(raw)
    assert len(rust) == len(py) == 3
    for (re_, fr_), (pe, fp) in zip(rust, py):
        assert re_ == pe
        assert json.loads(fr_) == json.loads(fp), \
            f"Rust-Frame {fr_} != Python-Frame {fp}"


def test_rust_initialize_identisch():
    for cv in ("2025-06-18", "2025-03-26", "1999-01-01", None):
        assert json.loads(julyve_mcp.initialize(cv)) == \
            json.loads(ms._initialize_py(cv))


def test_rust_http_plan_identisch():
    cases = [
        ("application/json", False, None, False, ""),
        ("application/json", False, -32700, True, "{}"),
        ("application/json, text/event-stream", False, None, True, '{"x":1}'),
        ("text/event-stream", True, None, True, "[]"),
        ("application/json", False, -32601, True, "{}"),
        (None, False, None, True, "{}"),
    ]
    for accept, batch, code, hat, body in cases:
        r = julyve_mcp.http_plan(accept, batch, code, hat, body)
        rp = (int(r[0]), str(r[1]),
              str(r[2]) if r[2] is not None else None)
        assert rp == ms._http_plan_py(accept, batch, code, hat, body), \
            f"http_plan-Rust-Abweichung bei {accept}: {rp}"


def test_rust_gate_identisch():
    for agentic, state in [(True, "APPROVED"), (True, "DRAFT"),
                           (False, "APPROVED"), (False, "DRAFT")]:
        assert julyve_mcp.gate_evaluate(agentic, state) == \
            ms._gate_evaluate_py(agentic, state)


def test_rust_gate_sse_body_framing():
    status, ctype, body = julyve_mcp.http_plan(
        "text/event-stream", False, None, True, '{"jsonrpc":"2.0"}')
    assert int(status) == 200 and ctype == "text/event-stream"
    assert body.startswith("event: message\ndata: ")
    assert body.endswith("\n\n")


def test_rust_draft_json_schema():
    d = json.loads(julyve_mcp.draft_json(
        "draft-1", "agent", "Begr", "Grund", "{}", "2026-01-01T00:00:00"))
    assert d["status"] == "PENDING" and d["typ"] == "MCP_MUTATION"
    assert d["gate"] == "Grund" and d["properties_patch"] == {}


def test_rust_is_agentic_app_konvention():
    assert julyve_mcp.is_agentic_from_user('{"is_agent": false}') is False
    assert julyve_mcp.is_agentic_from_user('{"is_agent": true}') is True
    assert julyve_mcp.is_agentic_from_user("{}") is True
    assert julyve_mcp.is_agentic_from_user("42") is True


def test_engine_flag():
    # Wheel installiert => rust; sonst python (beides valide)
    assert ms.ENGINE in ("rust", "python")
    info = ms.engine_info()
    assert info["transport"] == "streamable_http"


# ---------------------------------------------------------------------------
# Ebene 3: HTTP-Endpoint hermetisch (TestClient, kein PG/Redis)
# ---------------------------------------------------------------------------


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def test_http_endpoint_tools_list(client):
    r = client.post("/mcp/v1/http",
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    tools = [t["name"] for t in body["result"]["tools"]]
    assert len(tools) == 7
    assert "eam_calculate_blast_radius" in tools


def test_http_endpoint_initialize(client):
    r = client.post("/mcp/v1/http",
                    json={"jsonrpc": "2.0", "id": 2, "method": "initialize",
                          "params": {"protocolVersion": "2025-03-26"}},
                    headers={"accept": "application/json"})
    assert r.status_code == 200
    assert r.json()["result"]["protocolVersion"] == "2025-03-26"


def test_http_endpoint_ping(client):
    r = client.post("/mcp/v1/http",
                    json={"jsonrpc": "2.0", "id": 3, "method": "ping"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["result"] == {}


def test_http_endpoint_notification_202(client):
    r = client.post(
        "/mcp/v1/http",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={"accept": "application/json"})
    assert r.status_code == 202
    assert r.content == b""


def test_http_endpoint_sse_upgrade_framing(client):
    r = client.post("/mcp/v1/http",
                    json={"jsonrpc": "2.0", "id": 4, "method": "ping"},
                    headers={"accept": "application/json, text/event-stream"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.text.startswith("event: message\ndata: ")
    assert r.text.endswith("\n\n")
    payload = json.loads(r.text.split("data: ", 1)[1].strip())
    assert payload["id"] == 4


def test_http_endpoint_ungueltiges_json_400(client):
    r = client.post("/mcp/v1/http", content=b"{kein json",
                    headers={"accept": "application/json",
                             "content-type": "application/json"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == -32700


def test_http_endpoint_valider_request_32600_400(client):
    r = client.post("/mcp/v1/http", content=b"42",
                    headers={"content-type": "application/json"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == -32600


def test_http_endpoint_unknown_method_200_error(client):
    r = client.post("/mcp/v1/http",
                    json={"jsonrpc": "2.0", "id": 9, "method": "x/y"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200
    assert r.json()["error"]["code"] == -32601


def test_http_endpoint_unknown_tool_200_error(client):
    r = client.post("/mcp/v1/http",
                    json={"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                          "params": {"name": "gibts_nicht", "arguments": {}}},
                    headers={"accept": "application/json"})
    assert r.status_code == 200
    body = r.json()
    assert body["error"]["code"] == -32601
    assert len(body["error"]["data"]["available"]) == 7


def test_http_endpoint_batch_gemischt(client):
    r = client.post("/mcp/v1/http",
                    content=json.dumps([
                        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                        {"jsonrpc": "2.0",
                         "method": "notifications/initialized"},
                        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    ]).encode(),
                    headers={"accept": "application/json"})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list) and len(body) == 2
    assert [e["id"] for e in body] == [1, 2]


def test_http_endpoint_tools_debug_endpoint(client):
    r = client.get("/mcp/v1/http/tools")
    assert r.status_code == 200
    body = r.json()
    assert body["transport"] == "streamable_http"
    assert len(body["tools"]) == 7
    assert body["engine"] in ("rust", "python")
