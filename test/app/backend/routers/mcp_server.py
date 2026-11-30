# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM MCP-Server (v005-rev2 §9.4 4.4) — SSE-Endpoint + 7 Enterprise-Tools.

Endpoint: GET /mcp/v1/sse  (Server-Sent-Events Stream, MCP-Protokoll-Schema)
Postback: POST /mcp/v1/messages?session_id=...  (JSON-RPC vom Client)

Tools (7 typisierte Enterprise-Tools):
1. eam_search_graph                 — Suche im architecture_nodes-Graph
2. eam_calculate_blast_radius       — Abwärts-Impact-Analyse (ltree/edges, BFS)
3. eam_check_architecture_compliance — Full-Compliance-Scan der Application
4. board_propose_decision_draft     — Proposed-Change-Draft am EAM-Knoten
5. togaf_validate_decision_table    — Entscheidungslogik-Validierung (ET-Regeln)
6. togaf_initialize_from_board      — Top-Down: EAM-Knoten -> KI-Studio-Projekt
7. infra_report_discovery_state     — Discovery/Inventory-Status-Report

Zero-Trust Agentic Mutation Gate:
- KI-Agenten dürfen APPROVED Fact Sheets (lx_state = APPROVED) NICHT direkt
  ueberschreiben. Jeder Mutation-Versuch (tool 4 mit status 'APPLY') wird
  abgefangen und als Proposed Change Draft am Knoten abgelegt
  (properties.proposed_change, status PENDING). Freigabe nur ueber
  POST /api/eam/bridge/nodes/{id}/proposed-changes (Human-Endpoint).
- Direktes PATCH auf APPROVED-Knoten existiert im eam-Router bereits; dieses
  Gate schuetzt zusaetzlich den MCP-Mutationspfad.

Auth: JWT via Authorization-Header ODER ?token= Query-Param (SSE-Clients
koennen oft keine Header setzen — EventSource-API).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid as uuid_mod
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from .. import database
from .. import et_validator
from ..auth_middleware import get_current_user
from .eam import _ist_uuid, _row_zu_dict
from .eam_bridge import _properties as _node_properties

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mcp/v1", tags=["mcp"])

_MCP_PROTOCOL_VERSION = "2024-11-05"
_SERVER_INFO = {
    "name": "aistudio-eam-mcp",
    "version": "1.0.0",
    "protocol_version": _MCP_PROTOCOL_VERSION,
    "capabilities": {"tools": {}},
}

# Session-Registry: Gunicorn betreibt mehrere Worker-Prozesse — eine
# in-memory-Registry wäre worker-lokal (SSE auf Worker A, Postback auf Worker
# B = "Unbekannte MCP-Session"). Deshalb: Redis (Instanz B = queue-Redis,
# decode_responses) mit In-Memory-Fallback für Einzelprozess-Tests.
_SESSION_TTL_SEC = 3600
_MCP_SESSIONS: dict[str, dict] = {}      # Fallback ohne Redis
_MCP_REDIS_PREFIX = "mcp:session"


def _session_redis():
    """Redis-Client für die MCP-Session-Registry (lazy, None = Fallback)."""
    import os
    global _MCP_R
    if _MCP_R is None:
        url = os.environ.get("REDIS_QUEUE_URL") or os.environ.get(
            "KI_REDIS_QUEUE_URL") or os.environ.get("REDIS_URL") or ""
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


def _session_cleanup() -> None:
    jetzt = time.time()
    abgelaufen = [s for s, meta in _MCP_SESSIONS.items()
                  if jetzt - meta.get("last_seen", 0) > _SESSION_TTL_SEC]
    for s in abgelaufen:
        _MCP_SESSIONS.pop(s, None)


def session_zaehler() -> int:
    """Anzahl aktiver MCP-Sessions (Redis oder in-memory Fallback)."""
    r = _session_redis()
    if r is not None:
        try:
            return len(list(r.scan_iter(f"{_MCP_REDIS_PREFIX}:*")))
        except Exception:  # noqa: BLE001
            pass
    return len(_MCP_SESSIONS)


# =============================================================================
# MCP-Kern: Session-Registry + JSON-RPC-Handling
# =============================================================================


def _session_cleanup() -> None:
    jetzt = time.time()
    abgelaufen = [s for s, meta in _MCP_SESSIONS.items()
                  if jetzt - meta.get("last_seen", 0) > _SESSION_TTL_SEC]
    for s in abgelaufen:
        _MCP_SESSIONS.pop(s, None)


def session_zaehler() -> int:
    """Anzahl aktiver MCP-Sessions (Redis oder in-memory Fallback)."""
    r = _session_redis()
    if r is not None:
        try:
            return len(list(r.scan_iter(f"{_MCP_REDIS_PREFIX}:*")))
        except Exception:  # noqa: BLE001
            pass
    return len(_MCP_SESSIONS)


def _ergaenze_owner_pillars(node: dict) -> dict:
    gov = node.get("ownership_governance") or {}
    if isinstance(gov, str):
        try:
            gov = json.loads(gov)
        except ValueError:
            gov = {}
    return {
        p: (gov.get(p) or {}).get("state", "NOT_APPLICABLE")
        for p in ("BUSINESS_OWNER", "DATA_OWNER", "IT_OWNER", "AI_OWNER")
    }


class _MCPFehler(Exception):
    def __init__(self, code: int, message: str,
                 data: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _jsonrpc_result(req_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_fehler(req_id: Any, code: int, message: str,
                    data: dict | None = None) -> dict:
    err = {"code": code, "message": message}
    if data:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


# =============================================================================
# Tool-Implementierungen
# =============================================================================


async def _eam_pool_conn(workspace_id: str):
    """Own connection (keine RLS-TX nötig — Read-Tools filtern selbst)."""
    pool = await database.get_pool()
    if pool is None:
        raise _MCPFehler(-32000, "PostgreSQL nicht konfiguriert")
    conn = await pool.acquire()
    # session-level SET (set_config(...,true) wäre txn-lokal — ohne TX verpufft es)
    # Phase-1-Flag schema_drift (t_a23bfe77 Review): Registry-Lookup statt
    # hartkodiertem julyve_enterprise — migrierte Workspaces lesen/ändern in
    # ihrem eigenen julyve_ws_{short}-Schema (RLS-GUCs filtern weiterhin die
    # Zeilen: Workspace-GUCs werden pro Tool-Aufruf mitgeliefert).
    await conn.execute(await database._search_path_anweisung_async(workspace_id))
    return pool, conn


async def _release(pool, conn) -> None:  # noqa: ANN001
    try:
        from .. import database
        await conn.execute(database._search_path_anweisung())
    except Exception:  # noqa: BLE001 — Reset ist best-effort
        pass
    await pool.release(conn)


def _require_uuid(wert: str, feld: str) -> uuid_mod.UUID:
    try:
        return uuid_mod.UUID(wert)
    except ValueError as exc:
        raise _MCPFehler(-32602, f"{feld} ist keine UUID: {wert}") from exc


# ---- Tool 1: eam_search_graph ----


async def tool_eam_search_graph(args: dict) -> dict:
    ws = _require_uuid(str(args.get("workspace_id") or ""), "workspace_id")
    q = str(args.get("query") or "").strip()
    if len(q) < 2:
        raise _MCPFehler(-32602, "query braucht mind. 2 Zeichen")
    limit = int(args.get("limit") or 20)
    types = args.get("types") or None
    pool, conn = await _eam_pool_conn(ws)
    try:
        rows = await conn.fetch(
            """
            SELECT id, node_type, layer, name, description, status, lx_state,
                   properties::text AS properties_text
              FROM architecture_nodes
             WHERE workspace_id = $1 AND deleted_at IS NULL
               AND (name ILIKE $2 OR description ILIKE $2
                    OR properties::text ILIKE $2)
               AND ($3::text IS NULL OR node_type::text = ANY($4::text[]))
             ORDER BY CASE WHEN lower(name) = lower($5) THEN 0
                           WHEN lower(name) LIKE lower($5) || '%' THEN 1
                           ELSE 2 END, name
             LIMIT $6
            """,
            ws, f"%{q}%", str(types) if types else None,
            [str(t) for t in types] if types else [],
            q.lower(), min(limit, 100))
        items = []
        for r in rows:
            d = dict(r)
            d["properties"] = _node_properties({"properties": d.pop(
                "properties_text")})
            items.append({
                "id": str(d["id"]), "node_type": d["node_type"],
                "name": d["name"], "status": d["status"],
                "lx_state": d["lx_state"],
                "description": (d.get("description") or "")[:300],
            })
        return {"query": q, "count": len(items), "items": items}
    finally:
        await _release(pool, conn)


# ---- Tool 2: eam_calculate_blast_radius ----


async def tool_eam_calculate_blast_radius(args: dict) -> dict:
    ws = _require_uuid(str(args.get("workspace_id") or ""), "workspace_id")
    nid = _require_uuid(str(args.get("node_id") or ""), "node_id")
    max_depth = int(args.get("max_depth") or 3)
    if max_depth < 1:
        max_depth = 1
    if max_depth > 6:
        max_depth = 6
    from .. import graph_engine
    pool, conn = await _eam_pool_conn(ws)
    try:
        root = await conn.fetchrow(
            "SELECT id, node_type, name, hierarchy_path FROM architecture_nodes"
            " WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL",
            ws, nid)
        if root is None:
            raise _MCPFehler(404, f"Knoten {nid} nicht gefunden")
        # Edge-Set einmal laden (downstream edges) und BFS in der
        # Graph-Engine rechnen (Rust julyve_graph, Fallback Python-BFS).
        edges_rows = await conn.fetch(
            "SELECT source_id::text, target_id::text, edge_type::text"
            "  FROM architecture_edges"
            " WHERE workspace_id = $1 AND deleted_at IS NULL",
            ws)
        edges = [(r[0], r[1], r[2] or "") for r in edges_rows]
        from .. import eam_cache
        cache_key = f"{ws}:r{eam_cache.revision(str(ws))}"
        result = graph_engine.berechne_blast_radius(
            edges, str(root["id"]), max_depth, cache_key=cache_key)
        # Response-Schema wie die CTE-Version: je Item node_type + name.
        # Gelöschte Knoten fliegen raus (BFS läuft auf dem reinen Edge-Set).
        affected_ids = [it["id"] for it in result["items"]]
        items: list[dict] = []
        if affected_ids:
            node_rows = await conn.fetch(
                "SELECT id::text AS id, node_type, name"
                "  FROM architecture_nodes"
                " WHERE workspace_id = $1 AND id = ANY($2::uuid[])"
                "   AND deleted_at IS NULL",
                ws, affected_ids)
            details = {r["id"]: r for r in node_rows}
            for it in result["items"]:
                d = details.get(it["id"])
                if d is None:
                    continue  # Knoten zwischenzeitlich gelöscht
                items.append({"id": it["id"], "node_type": d["node_type"],
                              "name": d["name"], "depth": it["depth"],
                              "via": it["via"]})
        return {
            "node": {"id": str(root["id"]), "node_type": root["node_type"],
                     "name": root["name"]},
            "max_depth": max_depth,
            "affected_count": len(items),
            "items": items,
            "edge_count": result["edge_count"],
            "engine": result["engine"],
        }
    finally:
        await _release(pool, conn)


# ---- Tool 3: eam_check_architecture_compliance ----


async def tool_eam_check_architecture_compliance(args: dict) -> dict:
    """Compliance-Scan (MCP-Fassade auf den Drift-Scanner).

    Args: workspace_id, eam_node_id (Application), idee_oid (KI-Studio-Projekt)
    Optional: workspace_id-only-Scan (ohne idee) -> Governance/Seal-Check only.
    """
    ws = str(args.get("workspace_id") or "")
    nid = str(args.get("eam_node_id") or "")
    idee_oid = args.get("idee_oid")
    if not ws or not nid:
        raise _MCPFehler(-32602, "workspace_id + eam_node_id erforderlich")
    ergebnis: dict = {"workspace_id": ws, "eam_node_id": nid}
    from .. import drift_detector_v2
    if idee_oid:
        drift = await drift_detector_v2.pruefe_drift_v2(ws, nid, str(idee_oid))
        ergebnis["drift"] = drift["drift"]
        ergebnis["violations"] = drift["violations"]
        ergebnis["deployment_block"] = drift["deployment_block"]
    else:
        ergebnis["drift"] = "OK"
        ergebnis["violations"] = []
        ergebnis["deployment_block"] = False
    # Governance/Seal-Check immer mit liefern
    pool, conn = await _eam_pool_conn(_require_uuid(ws, "workspace"))
    try:
        node = await conn.fetchrow(
            "SELECT lx_state, ownership_governance, status, completion_score"
            " FROM architecture_nodes WHERE workspace_id = $1 AND id = $2"
            " AND deleted_at IS NULL",
            _require_uuid(ws, "workspace"), _require_uuid(nid, "eam_node_id"))
        if node is None:
            raise _MCPFehler(404, f"EAM-Knoten {nid} nicht gefunden")
        node = dict(node)
        ergebnis["lx_state"] = node["lx_state"]
        ergebnis["status"] = node["status"]
        ergebnis["completion_score"] = float(node["completion_score"] or 0)
        ergebnis["ownership_states"] = _ergaenze_owner_pillars(node)
        problems: list[str] = []
        if ergebnis["drift"] == "VIOLATION":
            problems.append("Architecture Drift festgestellt")
        for pil, state in ergebnis["ownership_states"].items():
            if state in ("PENDING", "NEEDS_REVIEW"):
                problems.append(f"{pil}: {state}")
        if node["lx_state"] not in ("APPROVED",):
            problems.append(f"LX-Status {node['lx_state']} (nicht APPROVED)")
        ergebnis["compliant"] = len(problems) == 0
        ergebnis["problems"] = problems
    finally:
        await _release(pool, conn)
    return ergebnis


# ---- Tool 4: board_propose_decision_draft (Zero-Trust Mutation Gate) ----


async def tool_board_propose_decision_draft(args: dict, user_id: str) -> dict:
    """Setzt einen Proposed Change Draft am EAM-Knoten ab oder, bei
    status=APPLY auf einem APPROVED-Knoten: Gate schützt und wandelt in
    Draft um."""
    ws = str(args.get("workspace_id") or "")
    nid = str(args.get("node_id") or args.get("eam_node_id") or "")
    if not ws or not nid:
        raise _MCPFehler(-32602, "workspace_id + node_id erforderlich")
    ziel_props_patch = args.get("properties_patch") or {}
    begruendung = str(args.get("begruendung") or args.get("reason") or "")
    status = str(args.get("status") or "DRAFT").upper()

    pool = await database.get_pool()
    if pool is None:
        raise _MCPFehler(-32000, "PostgreSQL nicht konfiguriert")
    async with pool.acquire() as conn:
        # Phase-1-Flag schema_drift: Registry-Lookup (wie _eam_pool_conn).
        await conn.execute(await database._search_path_anweisung_async(ws))
        row = await conn.fetchrow(
            "SELECT id, node_type, name, lx_state, properties"
            " FROM architecture_nodes WHERE workspace_id = $1 AND id = $2"
            " AND deleted_at IS NULL",
            _require_uuid(ws, "workspace"), _require_uuid(nid, "node_id"))
        if row is None:
            raise _MCPFehler(404, f"Knoten {nid} nicht gefunden")
        node = dict(row)
        props = _node_properties(node)
        if node["lx_state"] == "APPROVED":
            # Zero-Trust-Gate: Draft statt direkt-Apply. APPLY-Anfragen werden
            # NICHT ausgeführt, sondern als PENDING-Draft hinterlegt.
            draft = {
                "id": f"draft-{uuid_mod.uuid4().hex[:12]}",
                "status": "PENDING",
                "properties_patch": ziel_props_patch,
                "begruendung": begruendung,
                "angefragt_vom_agent": str(user_id or ""),
                "typ": "MCP_MUTATION",
                "gate": ("APPROVED Fact Sheet — Agent darf nicht direkt "
                          "schreiben, Owner-Freigabe nötig"),
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            if props.get("proposed_change"):
                raise _MCPFehler(409, "Es existiert bereits ein offener Draft "
                                       "am Knoten")
            props["proposed_change"] = draft
            await conn.execute(
                "UPDATE architecture_nodes SET properties = $3"
                " WHERE workspace_id = $1 AND id = $2",
                _require_uuid(ws, "workspace"), _require_uuid(nid, "node_id"),
                json.dumps(props))
            return {
                "gate": "ZERO_TRUST_MUTATION",
                "blocked_direct_write": True,
                "draft_id": draft["id"],
                "draft_status": draft["status"],
                "freigabe_endpoint": (
                    f"POST /api/eam/bridge/nodes/{nid}/proposed-changes "
                    f"{chr(123)}workspace_id, rev, entscheidung: accept/"
                    f"reject, kommentar{chr(125)}"),
                "message": ("APPROVED Fact Sheet — keine direkte Mutation. "
                            "Draft als PENDING hinterlegt; Owner-Freigabe über "
                            "proposed-changes-Endpoint."),
            }
        # DRAFT-Knoten: Agent darf direkt an properties schreiben
        if status == "APPLY":
            props.update(ziel_props_patch)
            await conn.execute(
                "UPDATE architecture_nodes SET properties = $3"
                " WHERE workspace_id = $1 AND id = $2",
                _require_uuid(ws, "workspace"), _require_uuid(nid, "node_id"),
                json.dumps(props))
            return {"gate": "DIRECT_WRITE", "blocked_direct_write": False,
                    "applied": True, "patch_keys": sorted(ziel_props_patch)}
        # DRAFT-Draft: Draft hinterlegen
        draft = {
            "id": f"draft-{uuid_mod.uuid4().hex[:12]}",
            "status": "PENDING",
            "properties_patch": ziel_props_patch,
            "begruendung": begruendung,
            "angefragt_vom_agent": str(user_id or ""),
            "typ": "MCP_MUTATION",
        }
        props["proposed_change"] = draft
        await conn.execute(
            "UPDATE architecture_nodes SET properties = $3"
            " WHERE workspace_id = $1 AND id = $2",
            _require_uuid(ws, "workspace"), _require_uuid(nid, "node_id"),
            json.dumps(props))
        return {"gate": "DRAFT_PENDING", "blocked_direct_write": False,
                "draft_id": draft["id"], "draft_status": draft["status"],
                "message": ("Draft hinterlegt — Freigabe über "
                            "proposed-changes-Endpoint (DRAFT-Knoten, "
                            "direkt-apply wäre zulässig gewesen).")}


# ---- Tool 5: togaf_validate_decision_table ----


async def tool_togaf_validate_decision_table(args: dict) -> dict:
    conditions = args.get("conditions")
    rules = args.get("rules")
    if conditions is None or rules is None:
        raise _MCPFehler(
            -32602, "conditions + rules erforderlich (ET-Format)")
    try:
        ergebnis = et_validator.validate_et(conditions, rules)
    except Exception as exc:  # noqa: BLE001
        raise _MCPFehler(-32603, f"ET-Validierung fehlgeschlagen: {exc}")
    return ergebnis


# ---- Tool 6: togaf_initialize_from_board ----


async def tool_togaf_initialize_from_board(args: dict, user: dict) -> dict:
    """Top-Down (ruft den Bridge-Router initialize-project)."""
    from .eam_bridge import InitializeProjekt, post_initialize_project
    body = InitializeProjekt(
        workspace_id=str(args.get("workspace_id") or ""),
        node_id=str(args.get("node_id") or ""),
        titel=args.get("titel"),
        beschreibung=args.get("beschreibung"),
    )
    try:
        return await post_initialize_project(body, user)
    except Exception as exc:  # noqa: BLE001
        raise _MCPFehler(
            -32603, f"Initialize fehlgeschlagen: {exc}")


# ---- Tool 7: infra_report_discovery_state ----


async def tool_infra_report_discovery_state(args: dict) -> dict:
    """Discovery/Inventory-Status je Workspace (Counts + Seal- + Owner-Summen)."""
    ws = _require_uuid(str(args.get("workspace_id") or ""), "workspace_id")
    pool, conn = await _eam_pool_conn(ws)
    try:
        by_type = await conn.fetch(
            "SELECT node_type, count(*) AS n FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            " GROUP BY node_type ORDER BY n DESC", ws)
        seals = await conn.fetch(
            "SELECT lx_state, count(*) AS n FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            " GROUP BY lx_state", ws)
        lifecycle = await conn.fetch(
            "SELECT status, count(*) AS n FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            " GROUP BY status", ws)
        owner_missing = await conn.fetch(
            "SELECT count(*) AS n FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL AND"
            " (business_owner_id IS NULL OR data_owner_id IS NULL OR"
            "  it_owner_id IS NULL OR ai_owner_id IS NULL)", ws)
        return {
            "workspace_id": str(ws),
            "by_type": {r["node_type"]: r["n"] for r in by_type},
            "by_seal": {r["lx_state"]: r["n"] for r in seals},
            "by_lifecycle": {r["status"]: r["n"] for r in lifecycle},
            "nodes_missing_owner": int(owner_missing[0]["n"]),
        }
    finally:
        await _release(pool, conn)


# =============================================================================
# Tool-Registry + JSON-RPC Dispatch
# =============================================================================

TOOLS = {
    "eam_search_graph": tool_eam_search_graph,
    "eam_calculate_blast_radius": tool_eam_calculate_blast_radius,
    "eam_check_architecture_compliance": tool_eam_check_architecture_compliance,
    "board_propose_decision_draft": tool_board_propose_decision_draft,
    "togaf_validate_decision_table": tool_togaf_validate_decision_table,
    "togaf_initialize_from_board": tool_togaf_initialize_from_board,
    "infra_report_discovery_state": tool_infra_report_discovery_state,
}

TOOL_SPECS = [
    {
        "name": "eam_search_graph",
        "description": "Search the EAM graph (architecture_nodes) by free "
                       "text query. Optional filter by node types.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string",
                                 "description": "UUID of the workspace"},
                "query": {"type": "string"},
                "types": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": ["workspace_id", "query"],
        },
    },
    {
        "name": "eam_calculate_blast_radius",
        "description": "Calculate the blast radius (downstream impact) of an "
                       "EAM node via recursive edge traversal (BFS).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "node_id": {"type": "string"},
                "max_depth": {"type": "integer", "minimum": 1, "maximum": 6},
            },
            "required": ["workspace_id", "node_id"],
        },
    },
    {
        "name": "eam_check_architecture_compliance",
        "description": "Full architecture-compliance scan: drift of the "
                       "linked KI-Studio project (requirements/compose/"
                       "LLM-models/PII) against the EAM context + "
                       "governance/seal/owner checks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "eam_node_id": {"type": "string"},
                "idee_oid": {"type": "string",
                             "description": "Optional: Ebene-2-projekt oid"},
            },
            "required": ["workspace_id", "eam_node_id"],
        },
    },
    {
        "name": "board_propose_decision_draft",
        "description": "Propose a mutation of an EAM fact sheet. Zero-Trust "
                       "Mutation Gate: on APPROVED fact sheets the write is "
                       "blocked and turned into a PENDING draft for owner "
                       "approval.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "node_id": {"type": "string"},
                "properties_patch": {"type": "object"},
                "begruendung": {"type": "string"},
                "status": {"type": "string",
                           "enum": ["DRAFT", "APPLY"]},
            },
            "required": ["workspace_id", "node_id", "properties_patch"],
        },
    },
    {
        "name": "togaf_validate_decision_table",
        "description": "Validate a TOGAF decision table (conditions/rules "
                       "logic) for completeness, contradictions and "
                       "redundancies.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "conditions": {"type": "array"},
                "rules": {"type": "array"},
            },
            "required": ["conditions", "rules"],
        },
    },
    {
        "name": "togaf_initialize_from_board",
        "description": "Initialize a KI-Studio project (Ebene 2) from an EAM "
                       "Application / ITArchitecture fact sheet (Top-Down "
                       "bridge, inherits guardrails).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "node_id": {"type": "string",
                            "description": "Application/ITArchitecture id"},
                "titel": {"type": "string"},
                "beschreibung": {"type": "string"},
            },
            "required": ["workspace_id", "node_id"],
        },
    },
    {
        "name": "infra_report_discovery_state",
        "description": "Report the discovery state of an EAM workspace: node "
                       "counts by type, seal states, lifecycle states, nodes "
                       "missing owners.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
            },
            "required": ["workspace_id"],
        },
    },
]


def _rpc_dispatch(rpc: dict, user: dict) -> dict:  # noqa: ARG001
    """Deprecated: synchroner Handler (nur für Referenz) — benutzt wird
    `_rpc_dispatch_async`."""
    raise NotImplementedError("Benutze _rpc_dispatch_async")


async def _rpc_dispatch_async(rpc: dict, user: dict) -> dict:
    """JSON-RPC-Request ASYNC ausführen (tools/call ruft Tool auf)."""
    req_id = rpc.get("id")
    methode = str(rpc.get("method") or "")
    params = rpc.get("params") or {}

    if methode == "initialize":
        return _jsonrpc_result(req_id, {
            "protocolVersion": _MCP_PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": _SERVER_INFO,
        })
    if methode == "ping":
        return _jsonrpc_result(req_id, {})
    if methode == "tools/list":
        return _jsonrpc_result(req_id, {"tools": TOOL_SPECS})
    if methode == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        fn = TOOLS.get(tool_name)
        if fn is None:
            return _jsonrpc_fehler(
                req_id, -32601, f"Unknown tool: {tool_name}",
                {"available": sorted(TOOLS)})
        import inspect
        sig = inspect.signature(fn)
        kwargs: dict[str, Any] = {}
        if "user" in sig.parameters:
            kwargs["user"] = user
        if "user_id" in sig.parameters:
            kwargs["user_id"] = str(user.get("id") or "")
        try:
            result = await fn(tool_args, **kwargs)
        except _MCPFehler as exc:
            return _jsonrpc_fehler(req_id, exc.code, exc.message, exc.data)
        except HTTPException as exc:
            return _jsonrpc_fehler(req_id, exc.status_code,
                                   str(exc.detail))
        except Exception as exc:  # noqa: BLE001
            logger.exception("MCP tool %s fehlgeschlagen", tool_name)
            return _jsonrpc_fehler(req_id, -32603, str(exc))
        # MCP tools/call Ergebnis-Format: content-Array mit text
        return _jsonrpc_result(req_id, {
            "content": [{"type": "text",
                         "text": json.dumps(result, ensure_ascii=False,
                                             default=str)}],
            "isError": False,
        })
    return _jsonrpc_fehler(req_id, -32601, f"Unknown method: {methode}",
                           {"supported": ["initialize", "ping", "tools/list",
                                           "tools/call"]})


# =============================================================================
# SSE-Endpoint + Postback
# =============================================================================


@router.get("/sse")
async def sse_endpoint(
    request: Request,
    token: str | None = Query(None),
) -> StreamingResponse:
    """MCP SSE-Stream: endpoint-event mit Postback-URL, danach offener Stream.

    Auth: JWT via Authorization-Header oder ?token= (EventSource kann keine
    Header setzen). Token wird einmalig beim Connect validiert.
    """
    # Auth: Token aus Header oder Query
    from .. import auth as auth_mod
    authz = request.headers.get("authorization") or ""
    schema, _, header_token = authz.partition(" ")
    jwt = token or (header_token if schema.lower() == "bearer" else None)
    if jwt:
        try:
            auth_mod.verify_token(jwt)
        except auth_mod.AuthFehler as exc:
            raise HTTPException(401, str(exc))
    # Ohne Token: wenn Users existieren -> 401 (Auth erzwungen)
    elif auth_mod.lade_users():
        raise HTTPException(401, "Authorization: Bearer *** oder ?token= "
                                 "erforderlich")

    session_id = uuid_mod.uuid4().hex
    _session_cleanup()
    _session_speichern(session_id, {
        "created": time.time(), "last_seen": time.time(),
        "eingeloggt": bool(jwt)})

    async def stream():
        # MCP-SSE-Handshake: endpoint-Event mit Postback-URL
        yield f"event: endpoint\ndata: /mcp/v1/messages?session_id={session_id}\n\n"
        # Offen halten (MCP-Clients senden dann via POST)
        while True:
            await asyncio.sleep(1)
            if _session_lesen(session_id) is None:
                break  # Session abgelaufen/entfernt
            # Keepalive-Kommentar
            yield ": keepalive\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"})


@router.post("/messages")
async def messages_endpoint(
    request: Request,
    session_id: str = Query(...),
) -> dict:
    """Postback-Endpoint: nimmt JSON-RPC-Requests entgegen (MCP-Protokoll).

    Pro Request: Eine Batch (Liste) oder ein einzelnes JSON-RPC-Objekt.
    Antwort: JSON-RPC-Response (Objekt oder Liste).
    """
    meta = _session_lesen(session_id)
    if meta is None:
        raise HTTPException(404, "Unbekannte MCP-Session (SSE zuerst öffnen)")
    meta["last_seen"] = time.time()
    _session_speichern(session_id, meta)

    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "Ungültiges JSON")

    # User-Kontext: Token aus Header (Postback-Requests) ODER Session-Login
    from .. import auth as auth_mod
    user = {"id": "mcp-agent", "name": "MCP Agent", "rolle": "agent",
            "subscription": {}}
    authz = request.headers.get("authorization") or ""
    schema, _, header_token = authz.partition(" ")
    if header_token and schema.lower() == "bearer":
        try:
            user = await auth_mod.get_user(header_token)
        except auth_mod.AuthFehler:
            pass  # anonymes Agent-Konto beibehalten

    wenn_batch = isinstance(payload, list)
    requests_liste = payload if wenn_batch else [payload]
    antworten = []
    for rpc in requests_liste:
        # Notifications (ohne id) bekommen keine Response
        if isinstance(rpc, dict) and rpc.get("id") is None:
            continue
        antwort = await _rpc_dispatch_async(rpc, user)
        antworten.append(antwort)
    if not wenn_batch:
        return antworten[0] if antworten else {}
    return antworten


@router.get("/tools")
async def list_tools_endpoint(
    user: dict = Depends(get_current_user),
) -> dict:
    """Debug/Registrierungs-Endpoint: Tool-Liste im OpenAPI-ähnlichen Format."""
    session_count = len(_MCP_SESSIONS)
    r = _session_redis()
    if r is not None:
        try:
            session_count = len(list(r.scan_iter(
                f"{_MCP_REDIS_PREFIX}:*")))
        except Exception:  # noqa: BLE001
            pass
    return {"server": _SERVER_INFO, "tools": TOOL_SPECS,
            "sessions": session_count}
