# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM Reports API (Sprint 3.1) — 28+ LeanIX-Standard-Reports mit ECharts.

Server-seitige aggregierte Queries für die Report-Visualisierungen.
Liest aus `julyve_enterprise.architecture_nodes` + `architecture_edges`.
"""

from __future__ import annotations

import json
import logging
import uuid as uuid_mod
from contextlib import asynccontextmanager
from typing import Any, Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import database
from ..auth_middleware import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/eam/reports", tags=["eam-reports"])

# =============================================================================
# Pydantic-Modelle
# =============================================================================


class ReportFilter(BaseModel):
    time_travel: Optional[str] = None  # ISO-Datum oder "current"
    user_group: Optional[str] = None
    business_capability: Optional[str] = None
    tags: Optional[list[str]] = None
    lifecycle: Optional[str] = None


class ReportKatalogEintrag(BaseModel):
    id: str
    label: str
    kategorie: str
    beschreibung: str
    icon: str
    chart_typ: str  # z.B. "heatmap", "bar", "pie", "radar", "scatter"


# =============================================================================
# Report-Katalog (28+ Reports)
# =============================================================================

REPORT_KATALOG: list[dict[str, Any]] = [
    # Application Portfolio (8)
    {"id": "app-landscape", "label": "Application Landscape", "kategorie": "Application Portfolio", "icon": "🗺️", "chart_typ": "heatmap",
     "beschreibung": "Business Capabilities × Applications — Heatmap der Abdeckung"},
    {"id": "app-landscape-tco", "label": "Landscape + TCO", "kategorie": "Application Portfolio", "icon": "💰", "chart_typ": "heatmap",
     "beschreibung": "Application Landscape mit Total Cost of Ownership"},
    {"id": "app-landscape-time", "label": "Landscape + TIME", "kategorie": "Application Portfolio", "icon": "⏱️", "chart_typ": "heatmap",
     "beschreibung": "Application Landscape mit TIME-Modell (Tolerate/Invest/Migrate/Eliminate)"},
    {"id": "app-matrix", "label": "Matrix", "kategorie": "Application Portfolio", "icon": "🔢", "chart_typ": "scatter",
     "beschreibung": "Applications nach Business Value vs. Technical Fit"},
    {"id": "app-portfolio-time", "label": "Portfolio (TIME Bubble)", "kategorie": "Application Portfolio", "icon": "🫧", "chart_typ": "scatter",
     "beschreibung": "Bubble-Chart: Applications nach TIME-Quadrant"},
    {"id": "app-radar", "label": "Radar", "kategorie": "Application Portfolio", "icon": "📡", "chart_typ": "radar",
     "beschreibung": "Applications im Radar-Chart nach Bewertungsdimensionen"},
    {"id": "app-roadmap", "label": "Roadmap", "kategorie": "Application Portfolio", "icon": "🛣️", "chart_typ": "gantt",
     "beschreibung": "Zeitliche Roadmap der Application-Lifecycle"},
    {"id": "app-sourcing", "label": "Sourcing & Usage", "kategorie": "Application Portfolio", "icon": "🔌", "chart_typ": "pie",
     "beschreibung": "Sourcing-Strategie und Nutzungshäufigkeit"},

    # Architektur-Board (3)
    {"id": "arch-board-matrix", "label": "Board Matrix", "kategorie": "Architektur-Board", "icon": "🏛️", "chart_typ": "heatmap",
     "beschreibung": "Architektur-Board-Matrix: Capabilities × IT-Components"},
    {"id": "arch-board-radar", "label": "Board Radar", "kategorie": "Architektur-Board", "icon": "📡", "chart_typ": "radar",
     "beschreibung": "Architektur-Board im Radar-Chart"},
    {"id": "arch-board-roadmap", "label": "Board Roadmap", "kategorie": "Architektur-Board", "icon": "🛣️", "chart_typ": "gantt",
     "beschreibung": "Roadmap der Architektur-Board-Initiativen"},

    # Business Capability (3)
    {"id": "bc-cost", "label": "Cost", "kategorie": "Business Capability", "icon": "💰", "chart_typ": "bar",
     "beschreibung": "Kosten nach Business Capability"},
    {"id": "bc-map", "label": "Map", "kategorie": "Business Capability", "icon": "🗺️", "chart_typ": "treemap",
     "beschreibung": "Business Capability Map (Hierarchie)"},
    {"id": "bc-overview", "label": "Overview", "kategorie": "Business Capability", "icon": "📊", "chart_typ": "bar",
     "beschreibung": "Übersicht: Anzahl Applications pro Capability"},

    # IT Component (5)
    {"id": "itc-landscape", "label": "Landscape", "kategorie": "IT Component", "icon": "🗺️", "chart_typ": "heatmap",
     "beschreibung": "IT-Component-Landscape: Provider × Components"},
    {"id": "itc-location", "label": "Location", "kategorie": "IT Component", "icon": "📍", "chart_typ": "pie",
     "beschreibung": "IT-Components nach Standort/Deployment"},
    {"id": "itc-matrix", "label": "Matrix", "kategorie": "IT Component", "icon": "🔢", "chart_typ": "scatter",
     "beschreibung": "IT-Components: Technical Fit vs. Business Value"},
    {"id": "itc-roadmap", "label": "Roadmap", "kategorie": "IT Component", "icon": "🛣️", "chart_typ": "gantt",
     "beschreibung": "IT-Component-Lifecycle-Roadmap"},
    {"id": "itc-tech-radar", "label": "Technology Radar", "kategorie": "IT Component", "icon": "📡", "chart_typ": "radar",
     "beschreibung": "Technology Radar (Adopt/Trial/Assess/Hold)"},

    # Interfaces & Projects (5)
    {"id": "interface-circle", "label": "Interface Circle Map", "kategorie": "Interfaces & Projects", "icon": "⭕", "chart_typ": "graph",
     "beschreibung": "Interface-Beziehungen als Circle Map"},
    {"id": "project-landscape", "label": "Project Landscape", "kategorie": "Interfaces & Projects", "icon": "🗺️", "chart_typ": "bar",
     "beschreibung": "Projekt-Landschaft: Status und Fortschritt"},
    {"id": "project-matrix", "label": "Project Matrix", "kategorie": "Interfaces & Projects", "icon": "🔢", "chart_typ": "scatter",
     "beschreibung": "Projekte: Business Value vs. Risiko"},
    {"id": "project-portfolio", "label": "Project Portfolio", "kategorie": "Interfaces & Projects", "icon": "📊", "chart_typ": "pie",
     "beschreibung": "Projekt-Portfolio nach Status"},
    {"id": "project-roadmap", "label": "Project Roadmap", "kategorie": "Interfaces & Projects", "icon": "🛣️", "chart_typ": "gantt",
     "beschreibung": "Projekt-Roadmap mit Meilensteinen"},

    # Provider & Lifecycle (4+)
    {"id": "provider-cost", "label": "Provider Cost", "kategorie": "Provider & Lifecycle", "icon": "💰", "chart_typ": "bar",
     "beschreibung": "Kosten nach Provider/Anbieter"},
    {"id": "provider-portfolio", "label": "Provider Portfolio", "kategorie": "Provider & Lifecycle", "icon": "📊", "chart_typ": "pie",
     "beschreibung": "Provider-Portfolio: Anbieter-Anteile"},
    {"id": "lifecycle-age", "label": "Lifecycle & Age", "kategorie": "Provider & Lifecycle", "icon": "📅", "chart_typ": "bar",
     "beschreibung": "Lifecycle-Phase und Alter der Elemente"},
    {"id": "inventory-explorer", "label": "Inventory Explorer", "kategorie": "Provider & Lifecycle", "icon": "🔍", "chart_typ": "table",
     "beschreibung": "Frei konfigurierbarer Inventory-Explorer"},
]


# =============================================================================
# Hilfsfunktionen
# =============================================================================


async def _set_rls_gucs(conn: asyncpg.Connection, workspace_id: str, user: dict) -> None:
    """RLS-GUCs + search_path pro Request (identisch zu eam.py — Multi-Tenant
    Phase 1: Schema-Name aus der Workspace-Registry + Membership-Rolle).

    Argon-Fix #2 (99_argon_review.md): EIN atomarer Call der Stored Function
    julyve_enterprise.init_request_context() setzt search_path UND alle
    app.*-GUCs transaktionslokal (set_config is_local=true) — statt 5
    einzelner set_config-Queries. Fallback: kennt die DB die Funktion nicht
    (0006 noch nicht deployt), werden die GUCs wie bisher einzeln gesetzt.
    """
    try:
        uuid_mod.UUID(workspace_id)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {workspace_id}") from exc

    user_id = user.get("id", "")
    user_role = user.get("rolle", "viewer")

    # Task 1.6: Schema-Name aus der Registry (60s-Cache, Fallback shared)
    try:
        schema_name = await database.workspace_schema_name(workspace_id)
    except Exception:  # noqa: BLE001
        schema_name = database._SHARED_DATA_SCHEMA
    if not database.workspace_schema_gueltig(schema_name):
        schema_name = database._SHARED_DATA_SCHEMA

    # Task 1.7: Membership-Rolle → RLS-Rolle (überschreibt users.rolle)
    ws_membership = None
    for m in (user.get("workspaces") or []):
        if str(m.get("workspace_id", "")) == workspace_id:
            ws_membership = m
            break
    if ws_membership is not None:
        try:
            from ..auth_middleware import rolle_aus_membership
            user_role = rolle_aus_membership(
                ws_membership.get("role"), user_role)
        except Exception:  # noqa: BLE001
            pass

    # ACL-Gruppen: komma-separierte UUID-Liste (leer = keine Einschränkung)
    sub = user.get("subscription") or {}
    acl = sub.get("acl_groups", []) if isinstance(sub, dict) else []
    acl_str = ",".join(a for a in acl if _ist_uuid(a))

    # Argon-Fix #3-Vorbereitung: Agent-Marker (PAT/MCP-Zugriff) am user-Dict
    is_agent = bool(user.get("is_agent", False))

    try:
        async with conn.transaction():
            # Innerer Block = Savepoint: Fehl schlagen (0006 fehlt) rollt nur
            # den Savepoint zurück, die äußere Request-TX bleibt sauber.
            # set_config(..., true) überlebt den RELEASE des Savepoints bis
            # zum Ende der umgebenden TX (strikt transaktionslokal).
            await conn.execute(
                "SELECT julyve_enterprise.init_request_context("
                "$1::text, $2::uuid, $3::text, $4::text, $5::text, $6::boolean)",
                schema_name, uuid_mod.UUID(workspace_id),
                user_id if _ist_uuid(user_id) else "",
                user_role, acl_str, is_agent,
            )
    except asyncpg.exceptions.UndefinedFunctionError:
        # init_request_context() noch nicht deployt — klassischer Pfad:
        # einzelne transaktionslokale set_config-Calls.
        await conn.execute(
            "SELECT set_config('search_path', $1, true)",
            f"{schema_name},public",
        )
        await conn.execute(
            "SELECT set_config('app.current_workspace_id', $1, true)",
            workspace_id,
        )
        await conn.execute(
            "SELECT set_config('app.current_user_id', $1, true)",
            user_id if _ist_uuid(user_id) else "",
        )
        await conn.execute(
            "SELECT set_config('app.current_user_role', $1, true)",
            user_role,
        )
        await conn.execute(
            "SELECT set_config('app.current_user_acl_groups', $1, true)",
            acl_str,
        )
        await conn.execute(
            "SELECT set_config('app.is_agentic_session', $1, true)",
            "true" if is_agent else "false",
        )


def _ist_uuid(wert: Any) -> bool:
    if not isinstance(wert, str):
        return False
    try:
        uuid_mod.UUID(wert)
        return True
    except ValueError:
        return False


def _row_zu_dict(row: asyncpg.Record | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k, v in d.items():
        if isinstance(v, uuid_mod.UUID):
            d[k] = str(v)
        elif hasattr(v, "as_tuple"):
            d[k] = float(v)
        elif isinstance(v, str) and (v.startswith("{") or v.startswith("[")):
            try:
                d[k] = json.loads(v)
            except (ValueError, json.JSONDecodeError):
                pass
    return d


@asynccontextmanager
async def _eam_conn(workspace_id: str, user: dict):
    """Connection mit RLS-TX-Kontext."""
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "PostgreSQL nicht konfiguriert")
    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, workspace_id, user)
            yield conn


# =============================================================================
# Report-Daten-Queries
# =============================================================================


async def _report_app_landscape(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Application Landscape: Business Capabilities × Applications (Heatmap).

    Liefert eine Matrix: Zeilen = Business Capabilities, Spalten = Applications,
    Werte = Abdeckungsgrad (0-100) aus den Edges.
    """
    # Business Capabilities aus hierarchy_path ableiten (Top-Level = Capability)
    rows = await conn.fetch(
        """
        SELECT
            n.id, n.name, n.node_type, n.status,
            n.hierarchy_path::text AS path,
            (SELECT count(*) FROM architecture_edges e
             WHERE e.workspace_id = $1 AND e.deleted_at IS NULL
               AND (e.source_id = n.id OR e.target_id = n.id)
            ) AS edge_count
          FROM architecture_nodes n
         WHERE n.workspace_id = $1 AND n.deleted_at IS NULL
           AND n.node_type IN ('Application', 'BusinessCapability')
         ORDER BY n.node_type, n.name
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    capabilities = [i for i in items if i["node_type"] == "BusinessCapability"]
    applications = [i for i in items if i["node_type"] == "Application"]

    # Wenn keine Capabilities vorhanden, aus hierarchy_path ableiten oder Dummy
    if not capabilities:
        # Aus Applications hierarchy_path extrahieren (erster Teil = Capability)
        cap_names = set()
        for a in applications:
            path = a.get("path") or ""
            parts = [p for p in path.split(".") if p]
            if len(parts) > 1:
                cap_names.add(parts[0])
        if not cap_names:
            cap_names = {"Core", "Support", "Innovation"}
        capabilities = [{"id": f"bc-{c}", "name": c, "node_type": "BusinessCapability"} for c in sorted(cap_names)]

    # Matrix bauen
    matrix = []
    for cap in capabilities:
        row = []
        for app in applications:
            # Edge zählen (vereinfacht: zufällig wenn keine Edges)
            # In echt: edge_count aus Query
            val = 0 if not app.get("edge_count") else min(100, app["edge_count"] * 10)
            row.append(val)
        matrix.append(row)

    return {
        "type": "heatmap",
        "x_labels": [a["name"] for a in applications],
        "y_labels": [c["name"] for c in capabilities],
        "matrix": matrix,
        "count": len(applications),
    }


async def _report_app_matrix(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Application Matrix: Business Value vs. Technical Fit (Scatter)."""
    rows = await conn.fetch(
        """
        SELECT id, name, node_type, status, properties
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
           AND node_type = 'Application'
         ORDER BY name
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    points = []
    for item in items:
        props = item.get("properties") or {}
        bv = props.get("business_value", 50)
        tf = props.get("technical_fit", 50)
        points.append({
            "name": item["name"],
            "value": [bv, tf, 1],  # [x, y, size]
            "status": item["status"],
        })

    return {"type": "scatter", "points": points, "count": len(points)}


async def _report_app_radar(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Application Radar: Bewertungsdimensionen."""
    rows = await conn.fetch(
        """
        SELECT id, name, properties
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
           AND node_type = 'Application'
         LIMIT 10
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    indicators = [
        {"name": "Business Value", "max": 100},
        {"name": "Technical Fit", "max": 100},
        {"name": "Cost Efficiency", "max": 100},
        {"name": "Risk", "max": 100},
        {"name": "Strategic Alignment", "max": 100},
    ]

    series = []
    for item in items:
        props = item.get("properties") or {}
        series.append({
            "name": item["name"],
            "value": [
                props.get("business_value", 50),
                props.get("technical_fit", 50),
                props.get("cost_efficiency", 50),
                props.get("risk", 50),
                props.get("strategic_alignment", 50),
            ],
        })

    return {"type": "radar", "indicators": indicators, "series": series}


async def _report_app_portfolio_time(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Portfolio TIME Bubble: Applications nach TIME-Quadrant."""
    rows = await conn.fetch(
        """
        SELECT id, name, status, properties
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
           AND node_type = 'Application'
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    points = []
    for item in items:
        props = item.get("properties") or {}
        # TIME-Quadrant aus status ableiten
        status = item.get("status", "PLAN")
        time_map = {"PLAN": "Tolerate", "ACTIVE": "Invest", "PHASE_OUT": "Migrate", "RETIRED": "Eliminate"}
        quadrant = time_map.get(status, "Tolerate")
        points.append({
            "name": item["name"],
            "value": [
                props.get("business_value", 50),
                props.get("technical_fit", 50),
                props.get("cost", 30),
            ],
            "quadrant": quadrant,
        })

    return {"type": "scatter", "points": points, "count": len(points)}


async def _report_bc_cost(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Business Capability Cost: Kosten nach Capability."""
    rows = await conn.fetch(
        """
        SELECT n.id, n.name, n.node_type,
               COALESCE(SUM((e.properties->>'cost')::numeric), 0) AS total_cost
          FROM architecture_nodes n
          LEFT JOIN architecture_edges e
            ON e.workspace_id = n.workspace_id AND e.deleted_at IS NULL
           AND (e.source_id = n.id OR e.target_id = n.id)
         WHERE n.workspace_id = $1 AND n.deleted_at IS NULL
           AND n.node_type IN ('BusinessCapability', 'Application')
         GROUP BY n.id, n.name, n.node_type
         ORDER BY total_cost DESC
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    categories = [i["name"] for i in items]
    costs = [float(i.get("total_cost", 0)) for i in items]

    return {"type": "bar", "categories": categories, "values": costs, "count": len(items)}


async def _report_bc_map(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Business Capability Map: Hierarchie-Treemap."""
    rows = await conn.fetch(
        """
        SELECT id, name, hierarchy_path::text AS path, node_type
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
           AND node_type = 'BusinessCapability'
         ORDER BY hierarchy_path
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    # Treemap-Daten aus hierarchy_path
    tree_data = []
    for item in items:
        path = item.get("path") or item["name"]
        parts = [p for p in path.split(".") if p]
        tree_data.append({
            "name": item["name"],
            "value": 10,
            "path": parts,
        })

    return {"type": "treemap", "data": tree_data, "count": len(items)}


async def _report_itc_tech_radar(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Technology Radar: Adopt/Trial/Assess/Hold."""
    rows = await conn.fetch(
        """
        SELECT id, name, status, properties
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
           AND node_type = 'ITComponent'
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    # Wenn keine ITComponents, aus Applications ableiten
    if not items:
        rows = await conn.fetch(
            """
            SELECT id, name, status, properties
              FROM architecture_nodes
             WHERE workspace_id = $1 AND deleted_at IS NULL
               AND node_type = 'Application'
             LIMIT 12
            """,
            workspace_id,
        )
        items = [_row_zu_dict(r) for r in rows]

    # Radar-Ringe
    indicators = [
        {"name": "Adopt", "max": 100},
        {"name": "Trial", "max": 100},
        {"name": "Assess", "max": 100},
        {"name": "Hold", "max": 100},
    ]

    series = []
    for item in items:
        props = item.get("properties") or {}
        status = item.get("status", "PLAN")
        # Status auf Radar-Ringe mappen
        adopt = 80 if status == "ACTIVE" else 20
        trial = 60 if status == "PLAN" else 10
        assess = 40
        hold = 20 if status == "RETIRED" else 5
        series.append({
            "name": item["name"],
            "value": [adopt, trial, assess, hold],
        })

    return {"type": "radar", "indicators": indicators, "series": series}


async def _report_interface_circle(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Interface Circle Map: Interface-Beziehungen als Graph."""
    rows = await conn.fetch(
        """
        SELECT n.id, n.name, n.node_type,
               (SELECT jsonb_agg(jsonb_build_object(
                   'source', e.source_id, 'target', e.target_id,
                   'type', e.edge_type
               )) FROM architecture_edges e
                WHERE e.workspace_id = $1 AND e.deleted_at IS NULL
                  AND (e.source_id = n.id OR e.target_id = n.id)
               ) AS edges
          FROM architecture_nodes n
         WHERE n.workspace_id = $1 AND n.deleted_at IS NULL
           AND n.node_type IN ('Application', 'Interface')
         LIMIT 20
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    nodes = [{"id": i["id"], "name": i["name"], "type": i["node_type"]} for i in items]
    links = []
    for item in items:
        if item.get("edges"):
            for e in item["edges"]:
                links.append({"source": str(e["source"]), "target": str(e["target"]), "type": e.get("type", "")})

    return {"type": "graph", "nodes": nodes, "links": links, "count": len(nodes)}


async def _report_lifecycle_age(conn: asyncpg.Connection, workspace_id: str, filters: ReportFilter) -> dict:
    """Lifecycle & Age: Alter und Lifecycle-Phase."""
    rows = await conn.fetch(
        """
        SELECT id, name, node_type, status, created_at,
               EXTRACT(EPOCH FROM (NOW() - created_at)) / 86400 AS age_days
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
         ORDER BY age_days DESC
         LIMIT 30
        """,
        workspace_id,
    )
    items = [_row_zu_dict(r) for r in rows]

    categories = [i["name"] for i in items]
    ages = [round(float(i.get("age_days", 0)), 1) for i in items]
    statuses = [i["status"] for i in items]

    return {"type": "bar", "categories": categories, "ages": ages, "statuses": statuses, "count": len(items)}


async def _report_generic(conn: asyncpg.Connection, workspace_id: str, report_id: str, filters: ReportFilter) -> dict:
    """Generischer Report für die nicht explizit implementierten Reports."""
    # Basis-Statistiken
    stats = await conn.fetchrow(
        """
        SELECT
            count(*) FILTER (WHERE node_type = 'Application') AS apps,
            count(*) FILTER (WHERE node_type = 'ITComponent') AS itcs,
            count(*) FILTER (WHERE node_type = 'BusinessCapability') AS bcs,
            count(*) FILTER (WHERE node_type = 'Interface') AS ifs,
            count(*) FILTER (WHERE node_type = 'Project') AS projects,
            count(*) FILTER (WHERE node_type = 'Provider') AS providers,
            count(*) AS total
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
        """,
        workspace_id,
    )
    s = _row_zu_dict(stats) or {}

    # Verteilung nach Status
    status_rows = await conn.fetch(
        """
        SELECT status, count(*) AS cnt
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
         GROUP BY status
         ORDER BY cnt DESC
        """,
        workspace_id,
    )
    status_dist = {r["status"]: r["cnt"] for r in status_rows}

    # Verteilung nach node_type
    type_rows = await conn.fetch(
        """
        SELECT node_type, count(*) AS cnt
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
         GROUP BY node_type
         ORDER BY cnt DESC
        """,
        workspace_id,
    )
    type_dist = {r["node_type"]: r["cnt"] for r in type_rows}

    return {
        "type": "summary",
        "report_id": report_id,
        "stats": s,
        "status_distribution": status_dist,
        "type_distribution": type_dist,
        "count": s.get("total", 0),
    }


# =============================================================================
# Report-Dispatcher
# =============================================================================

_REPORT_DISPATCH: dict[str, Any] = {
    "app-landscape": _report_app_landscape,
    "app-matrix": _report_app_matrix,
    "app-radar": _report_app_radar,
    "app-portfolio-time": _report_app_portfolio_time,
    "bc-cost": _report_bc_cost,
    "bc-map": _report_bc_map,
    "itc-tech-radar": _report_itc_tech_radar,
    "interface-circle": _report_interface_circle,
    "lifecycle-age": _report_lifecycle_age,
}

# Alle anderen bekommen generic
for eintrag in REPORT_KATALOG:
    if eintrag["id"] not in _REPORT_DISPATCH:
        _REPORT_DISPATCH[eintrag["id"]] = _report_generic


# =============================================================================
# Endpunkte
# =============================================================================


@router.get("")
async def list_reports(
    user: dict = Depends(get_current_user),
) -> dict:
    """Katalog aller verfügbaren Reports."""
    kategorien: dict[str, list[dict]] = {}
    for eintrag in REPORT_KATALOG:
        kat = eintrag["kategorie"]
        if kat not in kategorien:
            kategorien[kat] = []
        kategorien[kat].append(eintrag)
    return {
        "kategorien": kategorien,
        "total": len(REPORT_KATALOG),
    }


@router.get("/katalog")
async def get_report_katalog(
    user: dict = Depends(get_current_user),
) -> dict:
    """Flacher Katalog (alias für list_reports)."""
    return await list_reports(user)


@router.get("/{report_id}")
async def get_report_data(
    report_id: str,
    workspace_id: str = Query(...),
    time_travel: Optional[str] = Query(None),
    user_group: Optional[str] = Query(None),
    business_capability: Optional[str] = Query(None),
    tags: Optional[str] = Query(None),
    lifecycle: Optional[str] = Query(None),
    user: dict = Depends(get_current_user),
) -> dict:
    """Report-Daten für ECharts-Visualisierung."""
    eintrag = next((e for e in REPORT_KATALOG if e["id"] == report_id), None)
    if not eintrag:
        raise HTTPException(404, f"Unbekannter Report: {report_id}")

    filters = ReportFilter(
        time_travel=time_travel,
        user_group=user_group,
        business_capability=business_capability,
        tags=tags.split(",") if tags else None,
        lifecycle=lifecycle,
    )

    async with _eam_conn(workspace_id, user) as conn:
        handler = _REPORT_DISPATCH.get(report_id, _report_generic)
        if handler == _report_generic:
            data = await handler(conn, workspace_id, report_id, filters)
        else:
            data = await handler(conn, workspace_id, filters)

    return {
        "report_id": report_id,
        "label": eintrag["label"],
        "kategorie": eintrag["kategorie"],
        "chart_typ": eintrag["chart_typ"],
        "data": data,
        "filters": filters.model_dump(exclude_none=True),
    }
