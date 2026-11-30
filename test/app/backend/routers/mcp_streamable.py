# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Streamable-HTTP-MCP-Endpoint (Argon-Fix #7) — Rust-beschleunigt.

Dispatcher-Layer wie graph_engine.py: nutzt das native Modul `julyve_mcp`
(Rust/PyO3), wenn verfügbar; fällt sonst auf die Python-Referenz-
Implementierung zurück (identische Semantik, hier inline).

Task t_1f7b0875 (Argon-Fix #7):
Der MCP-Standard hat SSE zugunsten von Streamable HTTP abgelöst. Der
zustandsbehaftete SSE-Dual-Endpoint (GET /sse + POST /messages?session_id)
blockiert bei vielen gleichzeitigen Agenten dauerhaft Uvicorn-Worker-Sockets
und provoziert hinter Load-Balancern Reconnect-Stürme — deshalb:

    POST /mcp/v1/http — stateless JSON-RPC über HTTP (eine Verbindung genau
    ein Request/Response-Paar; keine offenen Sockets), optional SSE-Upgrade-
    Framing (Accept: text/event-stream) und optionale Mcp-Session-Id.

Aufteilung der Verantwortlichkeiten:
    RUST (julyve_mcp, IO-frei): JSON-RPC-Decodierung/-Validierung (Batch +
    Error-Frames), initialize (Protokoll-Versions-Negotiation), HTTP-Transport-
    Plan (Status/Content-Type/SSE-Framing), Zero-Trust Gate (is_agentic,
    Draft-Zwang, Draft-/Response-JSON).
    PYTHON (dieses Modul, IO-bound): Tool-Ausführung (7 Enterprise-Tools,
    wiederverwendet aus routers/mcp_server.py), Auth (JWT, anonym = Agent),
    Session-Registry (Redis, Instanz B — Kompatibilität mit Legacy-Server).

Zero-Trust Agentic Mutation Gate (Argon-Fix #3):
    is_agentic (Marker am User-Dict App-Konvention, anonyme MCP-Clients sind
    per Fallback-User Agenten) + Zielknoten lx_state=APPROVED => KEIN direktes
    UPDATE: Proposed Change Draft landet als properties.proposed_change
    (identisches Schema wie der Legacy-Server; der Human-Freigabe-Endpoint
    POST /api/eam/bridge/nodes/{id}/proposed-changes liest genau das) UND als
    Zeile in julyve_enterprise.proposed_node_changes (Migration 0008,
    revisionssichere Audit-Spur).

Der Legacy-SSE-Server (routers/mcp_server.py) bleibt unangetastet aktiv.
"""

from __future__ import annotations

import json
import logging
import time
import uuid as uuid_mod
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from .. import database

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mcp/v1", tags=["mcp"])

# ---- Rust-Modul laden (optional; Dispatcher-Muster graph_engine.py) --------

try:  # pragma: no cover — Import-Pfad hängt vom Build umgebungsabhängig ab
    import julyve_mcp as _rust  # type: ignore[import-not-found]

    _RUST_OK = hasattr(_rust, "decode_requests")
except ImportError:
    _rust = None
    _RUST_OK = False

ENGINE = "rust" if _RUST_OK else "python"


def engine_info() -> dict:
    """Diagnostik: welche Engine ist aktiv (/api/health, Tools-Endpoint)."""
    info: dict = {"engine": ENGINE, "transport": "streamable_http"}
    if _RUST_OK:
        info["engine_version"] = getattr(_rust, "__version__", "?")
    return info


# =============================================================================
# Python-Referenz-Implementierung (Fallback; Rust-Semantik deckungsgleich)
# =============================================================================

_PROTOCOL_VERSION = "2025-06-18"
_UNTERSTUETZTE_VERSIONEN = ("2025-06-18", "2025-03-26", "2024-11-05")
_SERVER_NAME = "aistudio-eam-mcp"
_SERVER_VERSION = "1.0.0"


def _decode_error_frame(id_value: Any, code: int, message: str,
                        data: Any = None) -> str:
    err: dict = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return json.dumps({"jsonrpc": "2.0",
                       "id": id_value if id_value is not None else None,
                       "error": err}, ensure_ascii=False)


def _decode_requests_py(raw: str) -> list[tuple[int, str]]:
    """Python-Referenz für julyve_mcp.decode_requests."""
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        return [(1, _decode_error_frame(None, -32700,
                f"Ungültiges JSON (Parserfehler): {exc}", None))]
    items = payload if isinstance(payload, list) else [payload]
    out: list[tuple[int, str]] = []
    for item in items:
        if not isinstance(item, dict):
            out.append((1, _decode_error_frame(
                None, -32600, "Ungültiges JSON-RPC-Request-Objekt", None)))
            continue
        id_value = item.get("id")
        methode = item.get("method")
        if item.get("jsonrpc") != "2.0" or not isinstance(methode, str):
            out.append((1, _decode_error_frame(
                id_value, -32600,
                'Ungültiges JSON-RPC-Request '
                '(jsonrpc=="2.0" + method erforderlich)', None)))
            continue
        if id_value is None:
            # Notification: kein id-Feld — Empfänger antwortet mit HTTP 202
            frame: dict = {"jsonrpc": "2.0", "method": methode}
        else:
            frame = {"jsonrpc": "2.0", "id": id_value, "method": methode}
        if item.get("params") is not None:
            frame["params"] = item["params"]
        out.append((0, json.dumps(frame, ensure_ascii=False)))
    return out


def _initialize_py(client_version: str | None) -> str:
    """Python-Referenz für julyve_mcp.initialize — antwortet mit der angefragten
    Protokoll-Version, wenn unterstützt, sonst der neueste Server-Stand."""
    version = client_version if client_version in _UNTERSTUETZTE_VERSIONEN \
        else _PROTOCOL_VERSION
    return json.dumps({
        "protocolVersion": version,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": _SERVER_NAME, "version": _SERVER_VERSION},
    }, ensure_ascii=False)


def _http_plan_py(accept: str | None, ist_batch: bool, error_code: int | None,
                  hat_response: bool, body: str) -> tuple[int, str, str | None]:
    """Python-Referenz für julyve_mcp.http_plan (MCP Streamable HTTP):
    Notification -> 202 ohne Body; Protokollfehler (-32700/-32600) im
    Einzel-POST -> 400; Accept text/event-stream (Einzel-Request) ->
    SSE-Framing; sonst 200 application/json."""
    sse_gewuenscht = bool(accept) and "text/event-stream" in accept
    if not hat_response:
        return 202, "application/json", None
    if not ist_batch:
        if error_code in (-32700, -32600):
            return 400, "application/json", body
        if sse_gewuenscht:
            return 200, "text/event-stream", f"event: message\ndata: {body}\n\n"
    return 200, "application/json", body


def _gate_evaluate_py(is_agentic: bool, lx_state: str) -> tuple[bool, bool, str]:
    """Python-Referenz für julyve_mcp.gate_evaluate (Zero-Trust Mutation Gate)."""
    if is_agentic and lx_state == "APPROVED":
        return (False, True,
                "APPROVED Fact Sheet — Agent darf nicht direkt schreiben, "
                "Owner-Freigabe nötig")
    return True, False, ""


def _ist_agentic_py(user: dict) -> bool:
    """Python-Referenz für julyve_mcp.is_agentic_from_user — App-Konvention
    (eam.py _set_rls_gucs): nur explizit is_agent=false ist ein Mensch, jeder
    andere Zustand wird als Agent behandelt (fail-closed)."""
    return user.get("is_agent") is not False


def _draft_dict(draft_id: str, agent_user_id: str, properties_patch: Any,
                begruendung: str, gate_grund: str) -> dict:
    """Python-Referenz für julyve_mcp.draft_json — identisches Schema wie das
    Legacy-Dict (tool_board_propose_decision_draft)."""
    return {
        "id": draft_id,
        "status": "PENDING",
        "properties_patch": properties_patch,
        "begruendung": begruendung,
        "angefragt_vom_agent": agent_user_id,
        "typ": "MCP_MUTATION",
        "gate": gate_grund,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def _gate_response_dict(node_id: str, draft_id: str) -> dict:
    """Python-Referenz für julyve_mcp.gate_response_json."""
    return {
        "gate": "ZERO_TRUST_MUTATION",
        "blocked_direct_write": True,
        "draft_id": draft_id,
        "draft_status": "PENDING",
        "freigabe_endpoint": (
            f"POST /api/eam/bridge/nodes/{node_id}/proposed-changes "
            "{workspace_id, rev, entscheidung: accept/reject, kommentar}"),
        "message": ("APPROVED Fact Sheet — keine direkte Mutation. Draft "
                    "als PENDING hinterlegt; Owner-Freigabe über "
                    "proposed-changes-Endpoint."),
    }


# =============================================================================
# Gecachte Fassade: Rust-Pfad, sonst Python-Referenz (identische Semantik)
# =============================================================================


def decode_requests(raw: str) -> list[tuple[int, str]]:
    """(ist_error, frame_json) je Eingangsframe — Rust, sonst Python."""
    if _RUST_OK:
        try:
            return [(int(e), f) for e, f in
                    _rust.decode_requests(raw)]
        except Exception as e:  # noqa: BLE001 — Rust-Fehler => Fallback
            logger.warning("julyve_mcp.decode_requests-Fehler (%s) — "
                           "Python-Fallback", e)
    return _decode_requests_py(raw)


def initialize_result(client_version: str | None) -> dict:
    """initialize-Ergebnis als dict — Rust, sonst Python."""
    if _RUST_OK:
        try:
            return json.loads(_rust.initialize(client_version))
        except Exception as e:  # noqa: BLE001
            logger.warning("julyve_mcp.initialize-Fehler (%s) — "
                           "Python-Fallback", e)
    return json.loads(_initialize_py(client_version))


def http_plan(accept: str | None, ist_batch: bool, error_code: int | None,
              hat_response: bool, body: str) -> tuple[int, str, str | None]:
    """HTTP-Transport-Plan — Rust, sonst Python."""
    if _RUST_OK:
        try:
            status, ctype, opt_body = _rust.http_plan(
                accept, ist_batch, error_code, hat_response, body)
            return int(status), str(ctype), (str(opt_body)
                                             if opt_body is not None else None)
        except Exception as e:  # noqa: BLE001
            logger.warning("julyve_mcp.http_plan-Fehler (%s) — "
                           "Python-Fallback", e)
    return _http_plan_py(accept, ist_batch, error_code, hat_response, body)


def gate_evaluate(is_agentic: bool, lx_state: str) -> tuple[bool, bool, str]:
    """Zero-Trust-Gate-Entscheid — Rust, sonst Python."""
    if _RUST_OK:
        try:
            erlaubt, zu_draft, grund = _rust.gate_evaluate(is_agentic, lx_state)
            return bool(erlaubt), bool(zu_draft), str(grund)
        except Exception as e:  # noqa: BLE001
            logger.warning("julyve_mcp.gate_evaluate-Fehler (%s) — "
                           "Python-Fallback", e)
    return _gate_evaluate_py(is_agentic, lx_state)


def ist_agentic(user: dict) -> bool:
    """is_agentic-Bestimmung aus dem authentifizierten User-Dict.

    Fallback-User (mcp-agent) wird an dieser Stelle MIT is_agent=True
    vorbelegt (Endpoint); JWT-User behalten ihren eigenen Marker (nur
    explizit false = Mensch)."""
    if _RUST_OK:
        try:
            return bool(_rust.is_agentic_from_user(json.dumps(user)))
        except Exception:  # noqa: BLE001
            pass
    return _ist_agentic_py(user)


def draft_dict(draft_id: str, agent_user_id: str, properties_patch: Any,
               begruendung: str, gate_grund: str) -> dict:
    """Draft-Dict (Gate) — Rust erzeugt JSON (ohne created_at — Python
    setzt es identisch zum Legacy-Schema), sonst Python-Referenz."""
    if _RUST_OK:
        try:
            d = json.loads(_rust.draft_json(
                draft_id, agent_user_id, begruendung, gate_grund,
                json.dumps(properties_patch, ensure_ascii=False),
                time.strftime("%Y-%m-%dT%H:%M:%S")))
            # created_at identisch zum Legacy-Schema (Sekunden ohne TZ)
            d["created_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            return d
        except Exception as e:  # noqa: BLE001
            logger.warning("julyve_mcp.draft_json-Fehler (%s) — "
                           "Python-Fallback", e)
    return _draft_dict(draft_id, agent_user_id, properties_patch,
                       begruendung, gate_grund)


def gate_response_dict(node_id: str, draft_id: str) -> dict:
    """Gate-Antwort-Dict — Rust, sonst Python."""
    if _RUST_OK:
        try:
            return json.loads(_rust.gate_response_json(node_id, draft_id))
        except Exception as e:  # noqa: BLE001
            logger.warning("julyve_mcp.gate_response_json-Fehler (%s) — "
                           "Python-Fallback", e)
    return _gate_response_dict(node_id, draft_id)


# =============================================================================
# Session-Registry (Redis, Instanz B — wie Legacy-Server, optional)
# =============================================================================

_SESSION_TTL_SEC = 3600
_MCP_REDIS_PREFIX = "mcp:http-session"


def _session_redis():
    """Redis-Client (lazy, None = In-Memory-Fallback)."""
    import os
    global _MCP_R
    if _MCP_R is None:
        url = os.environ.get("REDIS_QUEUE_URL") \
            or os.environ.get("KI_REDIS_QUEUE_URL") \
            or os.environ.get("REDIS_URL") or ""
        if not url:
            return None
        try:
            import redis as redis_lib
            _MCP_R = redis_lib.Redis.from_url(
                url, decode_responses=True,
                socket_connect_timeout=2, socket_timeout=2)
            _MCP_R.ping()
        except Exception as e:  # noqa: BLE001 — Redis-Fail = Fallback
            logger.warning("MCP-Session-Redis nicht erreichbar (%s) — "
                           "in-memory-Fallback", e)
            _MCP_R = None
    return _MCP_R


_MCP_R = None
_MCP_SESSIONS: dict[str, dict] = {}


def _session_speichern(session_id: str, meta: dict) -> None:
    r = _session_redis()
    if r is not None:
        try:
            r.setex(f"{_MCP_REDIS_PREFIX}:{session_id}", _SESSION_TTL_SEC,
                    json.dumps(meta))
            return
        except Exception:  # noqa: BLE001
            logger.warning("MCP-Session-SET fehlgeschlagen — in-memory")
    _MCP_SESSIONS[session_id] = meta


def _session_lesen(session_id: str) -> dict | None:
    r = _session_redis()
    if r is not None:
        try:
            raw = r.get(f"{_MCP_REDIS_PREFIX}:{session_id}")
            if raw:
                _session_touch(session_id)
                return json.loads(raw)
        except Exception as e:  # noqa: BLE001
            logger.warning("MCP-Session-GET fehlgeschlagen (%s)", e)
    return _MCP_SESSIONS.get(session_id)


def _session_touch(session_id: str) -> None:
    r = _session_redis()
    if r is not None:
        try:
            r.expire(f"{_MCP_REDIS_PREFIX}:{session_id}", _SESSION_TTL_SEC)
        except Exception:  # noqa: BLE001
            pass


# =============================================================================
# Tool-Ausführung (wiederverwendet die 7 Tools des Legacy-Servers)
# =============================================================================


async def _tool_ausfuehren(tool_name: str, tool_args: dict, user: dict) -> dict:
    """Tool über die Legacy-Registry ausführen (Rust-Pfad für Protokoll/Gate,
    Python-Tools bleiben bei asyncpg/Redis IO-bound)."""
    from .mcp_server import TOOLS

    fn = TOOLS.get(tool_name)
    if fn is None:
        raise HTTPException(404, f"Unknown tool: {tool_name}")
    import inspect
    sig = inspect.signature(fn)
    kwargs: dict[str, Any] = {}
    if "user" in sig.parameters:
        kwargs["user"] = user
    if "user_id" in sig.parameters:
        kwargs["user_id"] = str(user.get("id") or "")
    try:
        return await fn(tool_args, **kwargs)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — Tool-Fehler = JSON-RPC-Fehler
        logger.exception("MCP tool %s fehlgeschlagen", tool_name)
        raise HTTPException(500, str(exc)) from exc


# =============================================================================
# Gate-Behandlung Tool 4 (Zero-Trust Agentic Mutation Gate, Argon-Fix #3)
# =============================================================================


async def _gate_behandlung(ws: str, nid: str, ziel_props_patch: Any,
                           begruendung: str, user: dict,
                           agent_user_id: str) -> dict | None:
    """VOR der Legacy-Tool-Ausführung: Gate prüfen (Rust-Entscheid) und, wenn
    (is_agentic && lx_state=APPROVED), den Proposed-Change-Draft anlegen
    (Knoten-props Schema wie Legacy + Audit-Zeile in julyve_enterprise.
    proposed_node_changes, Migration 0008). Rückgabe: Gate-Antwort-Dict oder
    None (reguläre Ausführung)."""
    if not ws or not nid:
        return None
    is_agentic = ist_agentic(user)

    pool = await database.get_pool()
    if pool is None:
        return None  # Kein PG: Legacy-Tool liefert -32000 selbst
    conn = await pool.acquire()
    try:
        # Phase-1-Flag schema_drift: Registry-Lookup statt hartkodiertem
        # julyve_enterprise — migrierte WS schreiben in ihr eigenes Schema
        # (Revisions-Audit-Zeilen landen sonst wieder im Shared-Schema).
        await conn.execute(await database._search_path_anweisung_async(ws))
        row = await conn.fetchrow(
            "SELECT id, node_type, name, lx_state, properties"
            " FROM architecture_nodes WHERE workspace_id = $1 AND id = $2"
            " AND deleted_at IS NULL",
            uuid_mod.UUID(ws), uuid_mod.UUID(nid))
        if row is None:
            return None  # 404 erledigt das Legacy-Tool selbst
        lx_state = str(row["lx_state"] or "")

        erlaubt, zu_draft, gate_grund = gate_evaluate(is_agentic, lx_state)
        if erlaubt:
            return None
        assert zu_draft  # (falsch, true) = Contract-Verletzung

        draft_id = f"draft-{uuid_mod.uuid4().hex[:12]}"
        agent_user_id = str(user.get("id") or "mcp-agent")
        draft = draft_dict(draft_id, agent_user_id, ziel_props_patch,
                           begruendung, gate_grund)

        props = row["properties"]
        if isinstance(props, str):
            try:
                props = json.loads(props)
            except ValueError:
                props = {}
        props = dict(props or {})
        if props.get("proposed_change"):
            raise HTTPException(
                409, "Es existiert bereits ein offener Draft am Knoten")
        props["proposed_change"] = draft
        async with conn.transaction():
            await conn.execute(
                "UPDATE architecture_nodes SET properties = $3::jsonb"
                " WHERE workspace_id = $1 AND id = $2",
                uuid_mod.UUID(ws), uuid_mod.UUID(nid),
                json.dumps(props, ensure_ascii=False))
            await conn.execute(
                """
                INSERT INTO julyve_enterprise.proposed_node_changes
                    (workspace_id, node_id, draft_id, agent_user_id,
                     properties_patch, begruendung, typ, gate, status, engine)
                VALUES ($1::uuid, $2::uuid, $3, $4, $5::jsonb, $6,
                        'MCP_MUTATION', 'ZERO_TRUST_MUTATION', 'PENDING',
                        $7)
                """,
                uuid_mod.UUID(ws), uuid_mod.UUID(nid), draft_id,
                agent_user_id, json.dumps(ziel_props_patch,
                                          ensure_ascii=False),
                begruendung, ENGINE)
        return gate_response_dict(nid, draft_id)
    finally:
        # search_path zurücksetzen (Best-Effort) + Connection freigeben
        try:
            from .. import database as db_mod
            await conn.execute(db_mod._search_path_anweisung())
        except Exception:  # noqa: BLE001
            pass
        await pool.release(conn)


# =============================================================================
# JSON-RPC-Dispatcher (stateless, MCP 2025-06-18)
# =============================================================================


async def _rpc_ausfuehren(frame: str, user: dict) -> str | None:
    """EINEN validierten JSON-RPC-Frame ausführen; Ergebnis als JSON-String
    (oder None für Notifications ohne Response)."""
    rpc = json.loads(frame)
    req_id = rpc.get("id")
    methode = str(rpc.get("method") or "")
    params = rpc.get("params") or {}

    if methode == "initialize":
        client_version = params.get("protocolVersion") \
            if isinstance(params, dict) else None
        return json.dumps({"jsonrpc": "2.0", "id": req_id,
                           "result": initialize_result(client_version)},
                          ensure_ascii=False)
    if methode == "ping":
        return json.dumps({"jsonrpc": "2.0", "id": req_id, "result": {}},
                          ensure_ascii=False)
    if methode == "tools/list":
        from .mcp_server import TOOL_SPECS
        return json.dumps({"jsonrpc": "2.0", "id": req_id,
                           "result": {"tools": TOOL_SPECS}},
                          ensure_ascii=False)
    if methode == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        if tool_name not in _known_tools():
            return json.dumps(
                {"jsonrpc": "2.0", "id": req_id,
                 "error": {"code": -32601,
                           "message": f"Unknown tool: {tool_name}",
                           "data": {"available": sorted(_known_tools())}}},
                ensure_ascii=False)
        # Zero-Trust Gate VOR der Tool-Ausführung (nur Tool 4 mutiert am
        # Knoten; alle anderen sind Reads bzw. Bridge-Delegation).
        if tool_name == "board_propose_decision_draft":
            gate = await _gate_behandlung(
                str(tool_args.get("workspace_id") or ""),
                str(tool_args.get("node_id")
                    or tool_args.get("eam_node_id") or ""),
                tool_args.get("properties_patch") or {},
                str(tool_args.get("begruendung")
                    or tool_args.get("reason") or ""),
                user, str(user.get("id") or ""))
            if gate is not None:
                result = gate
            else:
                result = await _tool_ausfuehren(
                    tool_name, tool_args, user)
        else:
            result = await _tool_ausfuehren(tool_name, tool_args, user)
        return json.dumps(
            {"jsonrpc": "2.0", "id": req_id,
             "result": {"content": [{"type": "text",
                                     "text": json.dumps(
                                         result, ensure_ascii=False,
                                         default=str)}],
                        "isError": False}},
            ensure_ascii=False)
    return json.dumps(
        {"jsonrpc": "2.0", "id": req_id,
         "error": {"code": -32601, "message": f"Unknown method: {methode}",
                   "data": {"supported": ["initialize", "ping",
                                          "tools/list", "tools/call"]}}},
        ensure_ascii=False)


_TOOL_CACHE: list[str] | None = None


def _known_tools() -> list[str]:
    global _TOOL_CACHE
    if _TOOL_CACHE is None:
        from .mcp_server import TOOLS
        _TOOL_CACHE = list(TOOLS.keys())
    return _TOOL_CACHE


# =============================================================================
# Streamable-HTTP-Endpoint (POST /mcp/v1/http)
# =============================================================================


@router.post("/http")
async def http_endpoint(
    request: Request,
    token: str | None = Query(None),
    session_id: str | None = Query(None, alias="session_id"),
) -> Response:
    """MCP Streamable HTTP: stateless JSON-RPC über HTTP.

    - Request: ein JSON-RPC-Objekt oder ein Batch (Array) im Body.
    - Auth: JWT via Authorization-Header ODER ?token= (wie Legacy-SSE);
      ohne Token läuft der anonyme Agent-Fallback (is_agent=True).
    - Accept: text/event-stream => SSE-Framing der Antwort (ein
      "message"-Event, kein Chunking); sonst application/json.
    - Notifications (keine id): HTTP 202 Accepted ohne Body.
    - Mcp-Session-Id (optional): bestehende Session berühren (TTL-Refresh);
      unbekannte ID wird ignoriert (stateless-Vertrag).
    """
    from .. import auth as auth_mod
    from ..auth_middleware import pruefe_api_key_mcp

    # ---- Auth (JWT/PAT-Header oder ?token=; anonymer Fallback = Agent) ----
    # Phase 2 (Task 2.2): jve_pat_-API-Keys zuerst prüfen — mcp_enabled=false
    # wirft hier 403, ein ungültiger Key 401. PATs ausschliesslich via
    # Authorization-Header (?token= in URLs = OWASP-Risiko, Argon-Korrektur).
    user: dict = {"id": "mcp-agent", "name": "MCP Agent", "rolle": "agent",
                  "subscription": {}, "is_agent": True}
    key_kontext = await pruefe_api_key_mcp(request)
    if key_kontext is not None:
        user = key_kontext["user"]
    else:
        authz = request.headers.get("authorization") or ""
        schema, _, header_token = authz.partition(" ")
        jwt = token or (header_token if schema.lower() == "bearer" else None)
        if jwt and jwt.startswith(auth_mod.API_KEY_PREFIX):
            # PAT im Query-Param abgelehnt (nur Header erlaubt)
            raise HTTPException(
                400, "API-Keys nur via Authorization-Header — niemals in URLs")
        if jwt:
            try:
                user = await auth_mod.get_user(jwt)
                # MCP-Endpunkt = Agent-Kontext (wie Legacy-SSE-Server: dessen
                # Postback-User ist ebenfalls mcp-agent). JWT identifiziert nur
                # den Auftraggeber (Audit: agent_user_id); is_agent=True
                # erzwingt das Zero-Trust Gate (Argon-Fix #3) — ein Mensch
                # benutzt den eam-Router, nicht MCP.
                user = {**dict(user), "is_agent": True}
                user.setdefault("rolle", "agent")
            except auth_mod.AuthFehler as exc:
                raise HTTPException(401, str(exc)) from exc

    # ---- Session-Registry (optional, nur TTL-Refresh) --------------------
    if session_id:
        _session_lesen(session_id)  # Touch (ignoriert unbekannte IDs)

    # ---- Body lesen (einmalig; Batch/Objekt per JSON-Größenheuristic) ----
    try:
        raw = (await request.body()).decode("utf-8")
    except UnicodeDecodeError as exc:
        return _http_antwort(400, "application/json", _decode_error_frame(
            None, -32700, f"Ungültiges Encoding: {exc}", None), False)
    if not raw.strip():
        return _http_antwort(400, "application/json", _decode_error_frame(
            None, -32700, "Leerer Body", None), False)

    # ---- Rust-Dispatcher: decodieren + validieren ------------------------
    entries = decode_requests(raw)
    ist_batch = _payload_ist_batch(raw)

    # ---- Notification-Erkennung (alle Frames ohne Response-Bedürfnis) ----
    nur_notifications = all(is_err == 0 and "id" not in json.loads(frame)
                            for is_err, frame in entries)
    if nur_notifications:
        return _http_antwort(*http_plan(
            request.headers.get("accept"), ist_batch, None, False, ""),
            False)

    # ---- Ausführung (seq., wie Legacy-Batch-Verhalten) ------------------
    antworten: list[str] = []
    erster_fehler: int | None = None
    for is_err, frame in entries:
        if is_err == 1:
            err_obj = json.loads(frame)
            code = int(err_obj.get("error", {}).get("code") or -32603)
            if erster_fehler is None:
                erster_fehler = code
            antworten.append(frame)
            continue
        rpc = json.loads(frame)
        if "id" not in rpc:
            continue  # Notification: 202-verträgliche Stille
        try:
            antwort = await _rpc_ausfuehren(frame, user)
        except HTTPException as exc:
            antwort = _decode_error_frame(
                rpc.get("id"), exc.status_code, str(exc.detail), None)
            erster_fehler = erster_fehler or -32603
        antworten.append(antwort)

    if not antworten:
        return _http_antwort(*http_plan(
            request.headers.get("accept"), ist_batch, None, False, ""),
            False)

    body = ("[" + ",".join(antworten) + "]") if ist_batch else antworten[0]
    return _http_antwort(*http_plan(
        request.headers.get("accept"), ist_batch, erster_fehler, True, body),
        True)


def _payload_ist_batch(raw: str) -> bool:
    stripped = raw.lstrip()
    return stripped.startswith("[")


def _http_antwort(status: int, content_type: str, body: str | None,
                  hat_body: bool) -> Response:
    headers = {"Cache-Control": "no-cache"}
    if status == 200 and content_type == "text/event-stream":
        headers["X-Accel-Buffering"] = "no"
    return Response(content=body if hat_body else None,
                    status_code=status,
                    media_type=content_type if hat_body else None,
                    headers=headers)


# =============================================================================
# Diagnostik-Endpoint (Debug/Tools-Liste, wie Legacy-/tools)
# =============================================================================


@router.get("/http/tools")
async def http_tools_endpoint() -> dict:
    """Tools + Engine-Diagnostik des Streamable-HTTP-Servers (Kein Auth —
    nur Specs, keine User-Daten)."""
    from .mcp_server import TOOL_SPECS
    out = engine_info()
    out.update({"server": {"name": _SERVER_NAME, "version": _SERVER_VERSION},
                "tools": [t["name"] for t in TOOL_SPECS],
                "sessions": len(_MCP_SESSIONS)})
    return out
