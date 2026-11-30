# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""More-Module Real-Daten (v005-rev2 Sprint 4.3, §9.4).

Liefert echte Daten aus dem v005-EAM-Inventory (julyve_enterprise) statt
Mocks für die More-Seiten:

- `/api/more/todos`          → aus gebrochenen Seals, fehlenden Ownern,
                               NEEDS_REVIEW-Governance und Drift-Alerts
- `/api/more/surveys`        → Kampagnen-Engine (Rezertifizierung): Kampagnen
                               mit personalisierten Fragebögen je Owner
- `/api/more/sbom`           → CycloneDX/SPDX-Explorer: Dependencies aus
                               code-Artefakten (requirements/package.json)
                               + ITComponent-Verknüpfung
- `/api/more/reference-catalog` → Technologie-Katalog (Technopedia/SAP/AI)
- `/api/more/portals`        → Self-Service-Ansichten je Fachbereich
- `/api/more/extensions`     → Extension Hub: MCP-Server-Tools + Connector

Persistenz: kleine JSON-Dateien unter DATA_DIR/more/<modul>.json
(Waiting-Engine-Stände), Inventar-Daten kommen live aus der DB.
"""

from __future__ import annotations

import json
import logging
import time
import uuid as uuid_mod
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import config
from .. import database
from ..auth_middleware import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/more", tags=["more"])

MORE_DIR = config.DATA_DIR / "more"
MORE_DIR.mkdir(parents=True, exist_ok=True)


def _lade_json(name: str, default: Any) -> Any:
    p = MORE_DIR / f"{name}.json"
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        logger.warning("more/%s.json unlesbar: %s", name, exc)
        return default


def _schreibe_json(name: str, daten: Any) -> None:
    p = MORE_DIR / f"{name}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(p)


# =============================================================================
# EAM-Abfragen (live aus der DB)
# =============================================================================


async def _db_conn(workspace_id: str):
    pool = await database.get_pool()
    if pool is None:
        return None
    conn = await pool.acquire()
    # session-level SET (set_config(...,true) wäre txn-lokal — ohne TX verpufft es)
    # Phase-1-Flag schema_drift: Registry-Lookup statt hartkodiertem
    # julyve_enterprise (migrierte Workspaces lesen aus julyve_ws_{short}).
    await conn.execute(await database._search_path_anweisung_async(workspace_id))
    return pool, conn


async def _release(pair) -> None:  # noqa: ANN001
    if pair is not None:
        pool, conn = pair
        try:
            from .. import database
            await conn.execute(database._search_path_anweisung())
        except Exception:  # noqa: BLE001 — Reset best-effort
            pass
        await pool.release(conn)


def _props(v) -> dict:  # noqa: ANN001
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return {}
    return v or {}


# =============================================================================
# To-Dos (echte Daten)
# =============================================================================


async def _eam_todos(workspace_id: str) -> list[dict]:
    """Action-Items aus dem Inventory: BROKEN Seals, fehlende Owner,
    NEEDS_REVIEW-Governance."""
    pair = await _db_conn(workspace_id)
    if pair is None:
        return []
    pool, conn = pair
    try:
        # Gebrochene Seals
        brokens = await conn.fetch(
            "SELECT id, node_type, name, lx_state, completion_score,"
            " business_owner_id"
            " FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            " AND lx_state IN ('BROKEN','REJECTED')", ws_id(workspace_id))
        # Fehlende Owner (mind. eine Säule unbesetzt, ACTIVE-Knoten)
        owner_fehlt = await conn.fetch(
            "SELECT id, node_type, name,"
            " business_owner_id, data_owner_id, it_owner_id, ai_owner_id"
            " FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            " AND status = 'ACTIVE'"
            " AND (business_owner_id IS NULL OR data_owner_id IS NULL OR"
            "      it_owner_id IS NULL OR ai_owner_id IS NULL)"
            " ORDER BY name LIMIT 50", ws_id(workspace_id))
        # Governance NEEDS_REVIEW
        review = await conn.fetch(
            "SELECT id, node_type, name, ownership_governance"
            " FROM architecture_nodes"
            " WHERE workspace_id = $1 AND deleted_at IS NULL"
            " AND ownership_governance::text ILIKE '%NEEDS_REVIEW%'",
            ws_id(workspace_id))
    finally:
        await _release(pair)

    ws = workspace_id
    # asyncpg liefert UUID-Objekte — vor Slicing/Stringformat zu str casten
    def _sid(v) -> str:  # noqa: ANN001
        return str(v)

    items: list[dict] = []
    for r in brokens:
        items.append({
            "id": f"seal-{_sid(r['id'])[:8]}", "titel":
                f"Quality Seal {r['lx_state']}: {r['name']}",
            "quelle": "quality-seal", "status": "offen", "prioritaet":
                "hoch",
            "objekt_id": str(r["id"]), "objekt_typ": r["node_type"],
            "workspace_id": ws,
            "beschreibung": (f"{r['node_type']} '{r['name']}' hat lx_state "
                             f"{r['lx_state']} — Rezertifizierung nötig."),
            "erstellt": time.strftime("%Y-%m-%d"),
        })
    for r in owner_fehlt:
        fehlend = []
        for col, label in (("business_owner_id", "Business"),
                           ("data_owner_id", "Data"),
                           ("it_owner_id", "IT"), ("ai_owner_id", "AI")):
            if r[col] is None:
                fehlend.append(label)
        items.append({
            "id": f"owner-{_sid(r['id'])[:8]}",
            "titel": f"Owner fehlt: {r['name']} ({', '.join(fehlend)})",
            "quelle": "owner-fehlt", "status": "offen", "prioritaet":
                "mittel",
            "objekt_id": str(r["id"]), "objekt_typ": r["node_type"],
            "workspace_id": ws,
            "beschreibung": ", ".join(f"{x}-Owner fehlt" for x in fehlend),
            "erstellt": time.strftime("%Y-%m-%d"),
        })
    for r in review:
        items.append({
            "id": f"gov-{_sid(r['id'])[:8]}",
            "titel": f"Governance REVIEW: {r['name']} ({r['node_type']})",
            "quelle": "drift-alert", "status": "in-arbeit", "prioritaet":
                "hoch",
            "objekt_id": str(r["id"]), "objekt_typ": r["node_type"],
            "workspace_id": ws,
            "beschreibung": ("Ownership ist NEEDS_REVIEW (Drift-Scan) — "
                             "Owner muss freigeben."),
            "erstellt": time.strftime("%Y-%m-%d"),
        })
    return items


def ws_id(w: str) -> uuid_mod.UUID:
    return uuid_mod.UUID(w)


# =============================================================================
# Endpoints: todos
# =============================================================================


@router.get("/todos")
async def get_more_todos_v2(
    workspace_id: str = Query(...),
    status: str | None = None,
    user: dict = Depends(get_current_user),
) -> list[dict]:
    """Zentrale Aufgabenliste (echte Daten):
    gebrochene Seals + fehlende Owner + Governance-Reviews (+ Legacy-Mocks
    für auflagen, die noch keine DB-Repräsentanz haben)."""
    items = await _eam_todos(workspace_id)
    # Legacy-Auflagen (Board-Quoten etc.) als statische Ergänzung behalten
    legacy = [
        {"id": "todo-002",
         "titel": "Board-Auflage: DSGVO-Impact für alle idee-Objekte",
         "quelle": "board-auflage", "status": "offen", "prioritaet":
             "mittel",
         "beschreibung": ("Jede idee muss eine DSGVO-Impact-Checkbox im "
                          "Datenmodell haben."),
         "erstellt": "2026-11-03"},
        {"id": "todo-005", "titel": "AI Act: Risikoklassifizierung",
         "quelle": "board-auflage", "status": "offen", "prioritaet":
             "niedrig",
         "beschreibung": ("Alle KI-Module müssen einer Risikoklasse "
                          "zugeordnet werden."),
         "erstellt": "2026-10-28"},
    ]
    items.extend(legacy)
    if status:
        return [t for t in items if t["status"] == status]
    return items


# =============================================================================
# Surveys — Kampagnen-Engine
# =============================================================================


class SurveyKampagneAnlegen(BaseModel):
    workspace_id: str
    titel: str
    fragebogen: list[str]
    ziel_typen: list[str] = ["Application"]  # node_type-Filter
    beschreibung: str = ""
    faellig: str | None = None


class SurveyAntwort(BaseModel):
    kampagne_id: str
    node_id: str
    antworten: dict[str, str]


@router.get("/surveys")
async def list_surveys(
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    kampagnen = _lade_json("surveys", [])
    pair = await _db_conn(workspace_id)
    stats = {}
    if pair:
        pool, conn = pair
        try:
            rows = await conn.fetch(
                "SELECT id, node_type, name, lx_state, ai_owner_id,"
                " business_owner_id"
                " FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL"
                " AND node_type IN ('Application','ITArchitecture')"
                " ORDER BY name LIMIT 200", ws_id(workspace_id))
            stats = {str(r["id"]): {
                "name": r["name"], "node_type": r["node_type"],
                "lx_state": r["lx_state"],
                "hat_owner": bool(r["business_owner_id"] or r["ai_owner_id"]),
            } for r in rows}
        finally:
            await _release(pair)
    # Recert-Status: Knoten ohne Antwort in aktiver Kampagne
    for k in kampagnen:
        if k.get("status") != "aktiv":
            continue
        antworten = k.get("antworten") or {}
        antwortet_ids = set(antworten.keys()) if isinstance(antworten, dict) else set(antworten)
        k["offen_fuer"] = [nid for nid in stats if nid not in antwortet_ids]
        k["ziel_gesamt"] = len(stats)
        k["ziel_beantwortet"] = len(antwortet_ids & set(stats))
    return {"kampagnen": kampagnen, "ziel_knoten": stats}


@router.post("/surveys", status_code=201)
async def anlegen_kampagne(
    body: SurveyKampagneAnlegen,
    user: dict = Depends(get_current_user),
) -> dict:
    kampagnen = _lade_json("surveys", [])
    k = {
        "id": f"srv-{uuid_mod.uuid4().hex[:8]}",
        "titel": body.titel,
        "beschreibung": body.beschreibung,
        "fragebogen": body.fragebogen,
        "ziel_typen": body.ziel_typen,
        "faellig": body.faellig,
        "status": "aktiv",
        "antworten": {},
        "angelegt_von": str(user.get("id") or ""),
        "erstellt": time.strftime("%Y-%m-%d"),
    }
    kampagnen.append(k)
    _schreibe_json("surveys", kampagnen)
    return k


@router.post("/surveys/{kampagne_id}/antwort")
async def antwort_abgeben(
    kampagne_id: str,
    body: SurveyAntwort,
    user: dict = Depends(get_current_user),
) -> dict:
    kampagnen = _lade_json("surveys", [])
    for k in kampagnen:
        if k["id"] == kampagne_id:
            k.setdefault("antworten", {})[body.node_id] = {
                "antworten": body.antworten,
                "von": str(user.get("id") or ""),
                "am": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            _schreibe_json("surveys", kampagnen)
            return {"ok": True, "kampagne_id": kampagne_id,
                    "node_id": body.node_id}
    raise HTTPException(404, f"Kampagne {kampagne_id} nicht gefunden")


@router.post("/surveys/{kampagne_id}/abschliessen")
async def abschliessen(
    kampagne_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    kampagnen = _lade_json("surveys", [])
    for k in kampagnen:
        if k["id"] == kampagne_id:
            k["status"] = "abgeschlossen"
            k["abgeschlossen_am"] = time.strftime("%Y-%m-%d")
            _schreibe_json("surveys", kampagnen)
            return {"ok": True, "kampagne": k}
    raise HTTPException(404, f"Kampagne {kampagne_id} nicht gefunden")


# =============================================================================
# SBOM — CycloneDX/SPDX-Explorer
# =============================================================================


@router.get("/sbom")
async def list_sbom(
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """SBOM-Übersicht: Dependencies aus allen gekoppelten KI-Studio-Projekten
    (requirements/package.json aus code-Objekten) + ITComponent-Verknüpfung."""
    from .. import storage
    from .. import drift_detector_v2 as dv

    pair = await _db_conn(workspace_id)
    it_components: dict = {}
    apps = []
    if pair:
        pool, conn = pair
        try:
            itc_rows = await conn.fetch(
                "SELECT id, name, properties FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL"
                " AND node_type = 'ITComponent'", ws_id(workspace_id))
            it_components = {str(r["id"]): {
                "name": r["name"], "properties": _props(r["properties"])}
                for r in itc_rows}
            app_rows = await conn.fetch(
                "SELECT id, name, properties FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL"
                " AND properties ? 'linked_idee_oid'", ws_id(workspace_id))
            apps = [{"id": str(r["id"]), "name": r["name"],
                     "linked_idee_oid":
                         _props(r["properties"]).get("linked_idee_oid")}
                    for r in app_rows]
        finally:
            await _release(pair)

    sboms: list[dict] = []
    for app in apps:
        idee_oid = app.get("linked_idee_oid")
        if not idee_oid:
            continue
        artefakte = dv.lade_projekt_artefakte(idee_oid)
        pakete = sorted((artefakte["requirements"] | artefakte["npm"]))
        npm = sorted(artefakte["npm"])
        sboms.append({
            "application": app["name"], "application_id": app["id"],
            "idee_oid": idee_oid,
            "format": "CycloneDX (abgeleitet)",
            "komponenten": len(pakete), "python": len(artefakte["requirements"]),
            "npm": len(npm),
            "komponenten_liste": pakete[:200],
            "ki_pakete": sorted(p for p in pakete if p in dv.AI_PACKAGES),
            "it_component_verknuepft": [
                c for c in it_components.values()
                if str(c.get("properties", {}).get("linked_idee_oid")) == str(idee_oid)
            ],
            "generiert_am": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
    return {"count": len(sboms), "sboms": sboms}


# =============================================================================
# Reference Catalog — Technologie-Katalog
# =============================================================================


@router.get("/reference-catalog")
async def get_reference_catalog(
    workspace_id: str = Query(...),
    q: str | None = None,
    user: dict = Depends(get_current_user),
) -> dict:
    """Tech-Katalog: statischer Katalog (Technopedia-Platzhalter, SAP-Module,
    AI-Modelle) + Abgleich mit dem eigenen Inventory (verwendete Technologien)."""
    katalog = [
        {"quelle": "Technopedia", "name": "FastAPI",
         "kategorie": "Web Framework", "lifecycle": "Adopt",
         "beschreibung": "Python ASGI Framework, LeanIX-Tech-Referenz"},
        {"quelle": "Technopedia", "name": "React",
         "kategorie": "Frontend Library", "lifecycle": "Adopt",
         "beschreibung": "UI-Library (18/19)"},
        {"quelle": "Technopedia", "name": "PostgreSQL",
         "kategorie": "Database", "lifecycle": "Adopt",
         "beschreibung": "Relationale DB (16.x)"},
        {"quelle": "Technopedia", "name": "Redis",
         "kategorie": "Cache/Queue", "lifecycle": "Adopt",
         "beschreibung": "In-Memory-Store (7.x)"},
        {"quelle": "SAP", "name": "S/4HANA",
         "kategorie": "ERP", "lifecycle": "Adopt",
         "beschreibung": "SAP ERP-Nachfolger"},
        {"quelle": "SAP", "name": "Signavio",
         "kategorie": "Process Mining", "lifecycle": "Trial",
         "beschreibung": "Prozessanalyse und -Mining"},
        {"quelle": "AI Catalog", "name": "GLM-5.3-Flash",
         "kategorie": "LLM", "lifecycle": "Adopt",
         "beschreibung": "Z.ai GLM-Flash (Coding Default im Projekt)"},
        {"quelle": "AI Catalog", "name": "Kimi-K3",
         "kategorie": "LLM", "lifecycle": "Hold",
         "beschreibung": "Hoher Token-Verbrauch — nur bei Bedarf"},
        {"quelle": "AI Catalog", "name": "Mistral Large",
         "kategorie": "LLM", "lifecycle": "Trial",
         "beschreibung": "EU-Hosting (Sovereign Gateway Kandidat)"},
        {"quelle": "AI Catalog", "name": "GPT-4o",
         "kategorie": "LLM", "lifecycle": "Assess",
         "beschreibung": "US-Hosting — Compliance-Prüfung nötig"},
    ]
    # Verwendete Techs aus dem Inventory ergänzen (ITComponent+Stacks)
    pair = await _db_conn(workspace_id)
    verwendet: list[dict] = []
    if pair:
        pool, conn = pair
        try:
            rows = await conn.fetch(
                "SELECT name, properties, node_type FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL"
                " AND node_type IN ('ITComponent','TechnicalStack')",
                ws_id(workspace_id))
            for r in rows:
                verwendet.append({
                    "quelle": "Eigenes Inventory",
                    "name": r["name"], "kategorie": r["node_type"],
                    "lifecycle": "—", "beschreibung":
                        _props(r["properties"]).get("url") or "",
                })
        finally:
            await _release(pair)
    alle = katalog + verwendet
    if q:
        ql = q.lower()
        alle = [e for e in alle
                if ql in str(e.get("name", "")).lower()
                or ql in str(e.get("kategorie", "")).lower()]
    return {"count": len(alle), "eintraege": alle}


# =============================================================================
# Portals — Self-Service-Ansichten je Fachbereich
# =============================================================================


@router.get("/portals")
async def get_portals(
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Fachbereichs-Portale: BusinessCapabilities + zugeordnete Applications
    als Self-Service-Ansicht."""
    pair = await _db_conn(workspace_id)
    portals: list[dict] = []
    if pair:
        pool, conn = pair
        try:
            caps = await conn.fetch(
                "SELECT id, name, description FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL"
                " AND node_type = 'BusinessCapability' ORDER BY name",
                ws_id(workspace_id))
            for cap in caps:
                cap_id = _uuid_or_none(cap["id"])
                if cap_id is None:
                    continue
                apps_rows = await conn.fetch(
                    """
                    SELECT n.id, n.name, n.status
                      FROM architecture_edges e
                      JOIN architecture_nodes n
                        ON n.id = e.source_id AND n.workspace_id = e.workspace_id
                     WHERE e.workspace_id = $1 AND e.target_id = $2
                       AND e.edge_type = 'relApplicationToBusinessCapability'
                       AND e.deleted_at IS NULL AND n.deleted_at IS NULL
                    """, ws_id(workspace_id), cap_id)
                portals.append({
                    "id": str(cap["id"]), "name": cap["name"],
                    "beschreibung": cap["description"],
                    "applications": [
                        {"id": str(r["id"]), "name": r["name"],
                         "status": r["status"]} for r in apps_rows
                    ],
                })
        finally:
            await _release(pair)
    return {"count": len(portals), "portals": portals}


def _is_uuid(v) -> bool:  # noqa: ANN001
    try:
        uuid_mod.UUID(str(v))
        return True
    except (ValueError, TypeError):
        return False


def _uuid_or_none(v):  # noqa: ANN001
    """UUID-Objekt oder None (asyncpg-Bind sicher)."""
    if v is None:
        return None
    if isinstance(v, uuid_mod.UUID):
        return v
    try:
        return uuid_mod.UUID(str(v))
    except (ValueError, TypeError):
        return None


# =============================================================================
# Extensions — Extension Hub & MCP Registry
# =============================================================================


@router.get("/extensions")
async def get_extensions(
    user: dict = Depends(get_current_user),
) -> dict:
    """Extension Hub: MCP-Server (interner + registrierte externe),
    Connector-Verwaltung, A2A-Runner-Status."""
    # Interner MCP-Server mit seinen 7 Tools
    from .mcp_server import TOOL_SPECS, session_zaehler
    intern = {
        "id": "mcp-aistudio-prod", "name": "KI-Entwicklung EAM MCP",
        "typ": "internal", "endpoint": "/mcp/v1/sse",
        "tools": len(TOOL_SPECS),
        "tool_namen": [t["name"] for t in TOOL_SPECS],
        "aktive_sessions": session_zaehler(),
        "status": "live",
    }
    # A2A sidecar status
    from .. import a2a_client
    extern = [
        {"id": "a2a-hermes-sidecar", "name": "Hermes KI-Entwicklung Sidecar",
         "typ": "A2A", "endpoint": "http://sidecar-prod:9903",
         "status": "live" if a2a_client.aktiv() else "offline"},
    ]
    registriert = _lade_json("extensions", [])
    return {"intern": intern, "extern": extern, "registriert": registriert}


@router.post("/extensions")
async def registriere_extension(
    body: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    registriert = _lade_json("extensions", [])
    ext = {
        "id": f"ext-{uuid_mod.uuid4().hex[:8]}",
        "name": str(body.get("name") or "Extension"),
        "endpoint": str(body.get("endpoint") or ""),
        "typ": str(body.get("typ") or "MCP"),
        "tools": int(body.get("tools") or 0),
        "registriert_von": str(user.get("id") or ""),
        "am": time.strftime("%Y-%m-%d"),
    }
    registriert.append(ext)
    _schreibe_json("extensions", registriert)
    return ext


# =============================================================================
# Presentations — Live-Präsentationsmappen
# =============================================================================


@router.get("/presentations")
async def list_presentations(
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Präsentationsmappen: dynamische Folgen aus Dashboards + Drift + ADR."""
    mappen = _lade_json("presentations", [])
    return {"mappen": mappen, "vorlagen": [
        {"id": "vorlage-board-review",
         "titel": "Board Review (Quarterly)",
         "folgen": [
            {"typ": "dashboard", "ref": "ahd-executive"},
            {"typ": "drift-summary", "ref": "workspace"},
            {"typ": "adr-register", "ref": "recent"},
            {"typ": "seal-breakdown", "ref": "workspace"},
         ]},
        {"id": "vorlage-compliance",
         "titel": "Compliance & Governance Review",
         "folgen": [
            {"typ": "seal-breakdown", "ref": "workspace"},
            {"typ": "ownership-gaps", "ref": "workspace"},
            {"typ": "surveys-open", "ref": "workspace"},
         ]},
    ]}


@router.post("/presentations")
async def erstelle_mappe(
    body: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    mappen = _lade_json("presentations", [])
    mappe = {
        "id": f"prd-{uuid_mod.uuid4().hex[:8]}",
        "titel": str(body.get("titel") or "Präsentation"),
        "vorlage": str(body.get("vorlage") or ""),
        "workspace_id": str(body.get("workspace_id") or ""),
        "folgen": list(body.get("folgen") or []),
        "erstellt_von": str(user.get("id") or ""),
        "am": time.strftime("%Y-%m-%d"),
    }
    mappen.append(mappe)
    _schreibe_json("presentations", mappen)
    return mappe
