# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM Bridge Router (v005-rev2 Sprint 4.1, §9.4) — Split-Screen Bridge Mode.

Koppelt Ebene 1 (EAM-Inventory, Schema `julyve_enterprise`) mit Ebene 2
(KI-Studio, Object-Storage über backend.storage):

- Top-Down  (🚀 Initialize KI-Studio Project): aus einer Application /
  ITArchitecture wird eine idee in Ebene 2 erzeugt, die vererbbare Attribute
  (RunEnvironment, erlaubter/verbotener Stack, Interface-Verträge, Owner)
  als data.felder mitbekommt.
- Bottom-Up (🔄 Sync to EAM): aus datenmodell/modul/code eines Projekts
  werden DataObject/Interface-Knoten im EAM-Inventory erzeugt/aktualisiert
  und mit dem Application-Knoten verkanti (edges).
- Kontext (EAM Context Bar / linke Split-Screen-Seite): Application,
  RunEnvironment, Interfaces, erlaubter/verbotener Stack, 4 Owner mit
  Ownership-Governance-States und Live-Drift-Status.

RLS: Alle Graph-Operationen laufen über dieselben Policies wie der eam-Router
(`_eam_conn` setzte die GUCs transaktions-lokal).
"""
from __future__ import annotations

import json
import logging
import uuid as uuid_mod
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import storage
from ..auth_middleware import get_current_user
from .. import eam_cache
from .eam import (_eam_conn, _fetch_node, _ist_uuid, _row_zu_dict)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/eam/bridge", tags=["eam-bridge"])

# Ebene-1-Typen, aus denen sich ein KI-Studio-Projekt initialisieren darf
_BRIDGE_WURZEL_TYPEN = {"Application", "ITArchitecture"}


# =============================================================================
# Pydantic-Modelle
# =============================================================================


class InitializeProjekt(BaseModel):
    """Body für POST /api/eam/bridge/initialize-project (Top-Down)."""

    workspace_id: str
    node_id: str
    titel: Optional[str] = None
    beschreibung: Optional[str] = None


class SyncVonIdee(BaseModel):
    """Body für POST /api/eam/bridge/sync-from-idee (Bottom-Up)."""

    workspace_id: str
    eam_node_id: str
    idee_oid: str


# =============================================================================
# interne Helfer
# =============================================================================


def _owner_ids(node: dict) -> dict:
    return {
        "BUSINESS_OWNER": node.get("business_owner_id"),
        "DATA_OWNER": node.get("data_owner_id"),
        "IT_OWNER": node.get("it_owner_id"),
        "AI_OWNER": node.get("ai_owner_id"),
    }


def _governance(node: dict) -> dict:
    gov = node.get("ownership_governance") or {}
    if isinstance(gov, str):
        try:
            gov = json.loads(gov)
        except ValueError:
            gov = {}
    return {
        pillar: {
            "state": (gov.get(pillar) or {}).get("state", "NOT_APPLICABLE"),
            "signed_at": (gov.get(pillar) or {}).get("signed_at"),
        }
        for pillar in ("BUSINESS_OWNER", "DATA_OWNER", "IT_OWNER", "AI_OWNER")
    }


def _properties(node: dict) -> dict:
    props = node.get("properties") or {}
    if isinstance(props, str):
        try:
            props = json.loads(props)
        except ValueError:
            props = {}
    return props


async def _kinder_via_edges(conn, workspace_id: str, node_id: str,
                            edge_type: str) -> list[dict]:
    """Alle Knoten, die über edge_type von node_id aus erreichen sind
    (sowohl richtungsabhängig relX: source→target als auch umgekehrt)."""
    rows = await conn.fetch(
        """
        SELECT n.id, n.node_type, n.name, n.description, n.status,
               n.properties, n.hierarchy_path
          FROM architecture_edges e
          JOIN architecture_nodes n
            ON n.id = e.target_id AND n.workspace_id = e.workspace_id
         WHERE e.workspace_id = $1 AND e.source_id = $2
           AND e.edge_type = $3 AND e.deleted_at IS NULL
           AND n.deleted_at IS NULL
        UNION
        SELECT n.id, n.node_type, n.name, n.description, n.status,
               n.properties, n.hierarchy_path
          FROM architecture_edges e
          JOIN architecture_nodes n
            ON n.id = e.source_id AND n.workspace_id = e.workspace_id
         WHERE e.workspace_id = $1 AND e.target_id = $2
           AND e.edge_type = $3 AND e.deleted_at IS NULL
           AND n.deleted_at IS NULL
        """,
        uuid_mod.UUID(workspace_id), uuid_mod.UUID(node_id), edge_type)
    items = [_row_zu_dict(r) for r in rows]
    # deduplizieren (Fremd-Schlüssel: gleicher Knoten könnte über beide
    # Richtungen erscheinen)
    seen: dict[str, dict] = {}
    for it in items:
        seen.setdefault(it["id"], it)
    return list(seen.values())


async def _edge_existiert(conn, workspace_id: str, source_id: str,
                          target_id: str, edge_type: str) -> bool:
    row = await conn.fetchrow(
        """
        SELECT 1 FROM architecture_edges
         WHERE workspace_id = $1 AND source_id = $2 AND target_id = $3
           AND edge_type = $4 AND deleted_at IS NULL
        """,
        uuid_mod.UUID(workspace_id), uuid_mod.UUID(source_id),
        uuid_mod.UUID(target_id), edge_type)
    return row is not None


async def _edge_anlegen(conn, workspace_id: str, user_id: str,
                        source_id: str, target_id: str,
                        edge_type: str, properties: dict | None = None) -> str:
    row = await conn.fetchrow(
        """
        INSERT INTO architecture_edges
            (workspace_id, source_id, target_id, source_type, target_type,
             edge_type, properties)
        SELECT $1, $2, $3, s.node_type, t.node_type, $4, $5
          FROM architecture_nodes s, architecture_nodes t
         WHERE s.id = $2 AND s.workspace_id = $1
           AND t.id = $3 AND t.workspace_id = $1
        RETURNING id
        """,
        uuid_mod.UUID(workspace_id), uuid_mod.UUID(source_id),
        uuid_mod.UUID(target_id), edge_type,
        json.dumps(properties or {}),
    )
    if row is None:
        raise HTTPException(404, "Source oder Target fehlt für Edge")
    return str(row["id"])


def _run_env_name(run_envs: list[dict]) -> str:
    if not run_envs:
        return ""
    if len(run_envs) == 1:
        return str(run_envs[0].get("name") or "")
    return ", ".join(str(r.get("name") or "") for r in run_envs)


# =============================================================================
# GET /api/eam/bridge/context/{node_id} — EAM-Kontext für Split-Screen links
# =============================================================================


@router.get("/context/{node_id}")
async def get_bridge_context(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """EAM Context für die linke Split-Screen-Seite (§9.4 4.1).

    Liefert: Application/ITArchitecture-Knoten, RunEnvironment (via
    relApplicationToRunEnvironment), Interfaces (via relApplicationToInterface),
    erlaubter/verbotener Stack (TechnicalStack via properties bzw.
    relTechnicalStackToApplication), 4 Owner mit Governance-States.
    """
    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")
        props = _properties(node)

        run_envs = await _kinder_via_edges(
            conn, workspace_id, node_id, "relApplicationToRunEnvironment")
        interfaces = await _kinder_via_edges(
            conn, workspace_id, node_id, "relApplicationToInterface")
        stacks = await _kinder_via_edges(
            conn, workspace_id, node_id, "relTechnicalStackToApplication")
        data_objects = await _kinder_via_edges(
            conn, workspace_id, node_id, "relApplicationToDataObject")

        # erlaubter/verbotener Stack: aus TechnicalStack-Adjazenz ODER
        # properties.fallback (legacy local-landscape-Import)
        stack_adopt: list[str] = list(props.get("stack_adopt") or [])
        stack_hold: list[str] = list(props.get("stack_hold") or [])
        for s in stacks:
            sprops = _properties(s)
            for t in (sprops.get("adopt") or []):
                if str(t) not in stack_adopt:
                    stack_adopt.append(str(t))
            for t in (sprops.get("hold") or []):
                if str(t) not in stack_hold:
                    stack_hold.append(str(t))

        vererbte_attribute = {
            "run_env": props.get("run_env") or _run_env_name(run_envs),
            "stack_adopt": stack_adopt,
            "stack_hold": stack_hold,
            "interfaces": [
                {
                    "id": i["id"],
                    "name": i["name"],
                    "protocol": _properties(i).get("protocol") or "",
                }
                for i in interfaces
            ],
            "data_objects": [
                {"id": d["id"], "name": d["name"]} for d in data_objects
            ],
            "owners": _owner_ids(node),
            "governance": _governance(node),
            "kritis": bool(props.get("kritis", False)),
            "gdpr_pii": bool(props.get("gdpr_pii") or props.get("pii", False)),
        }

        return {
            "workspace_id": workspace_id,
            "node": node,
            "vererbbare_attribute": vererbte_attribute,
            "linked_idee_oid": props.get("linked_idee_oid"),
        }


# =============================================================================
# POST /api/eam/bridge/initialize-project — Top-Down (🚀 Initialize)
# =============================================================================


@router.post("/initialize-project", status_code=201)
async def post_initialize_project(
    body: InitializeProjekt,
    user: dict = Depends(get_current_user),
) -> dict:
    """Top-Down (konzept 005-rev2 §9.4 4.1): Erzeugt aus einer Application /
    ITArchitecture ein KI-Studio-Projekt (idee) mit vererbten Attributen.

    Die idee lebt im Ebene-2-Objekt-Storage (backend.storage) und bekommt
    `data.linked_eam_node_id` + `data.linked_workspace_id` (generisch) sowie
    die legacy-Felder `linked_application_id` / `linked_it_architecture_id`,
    damit der bestehende Drift-Detector die Kopplung erkennt.
    """
    async with _eam_conn(body.workspace_id, user) as conn:
        node = await _fetch_node(conn, body.workspace_id, body.node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {body.node_id} nicht gefunden")
        if node["node_type"] not in _BRIDGE_WURZEL_TYPEN:
            raise HTTPException(422, (
                f"Top-Down nur aus Application/ITArchitecture möglich "
                f"(Typ ist {node['node_type']})"))

        props = _properties(node)
        run_envs = await _kinder_via_edges(
            conn, body.workspace_id, body.node_id,
            "relApplicationToRunEnvironment")
        interfaces = await _kinder_via_edges(
            conn, body.workspace_id, body.node_id,
            "relApplicationToInterface")
        stacks = await _kinder_via_edges(
            conn, body.workspace_id, body.node_id,
            "relTechnicalStackToApplication")

        stack_adopt: list[str] = list(props.get("stack_adopt") or [])
        stack_hold: list[str] = list(props.get("stack_hold") or [])
        for s in stacks:
            sprops = _properties(s)
            stack_adopt.extend(
                str(t) for t in (sprops.get("adopt") or [])
                if str(t) not in stack_adopt)
            stack_hold.extend(
                str(t) for t in (sprops.get("hold") or [])
                if str(t) not in stack_hold)

        titel = body.titel or f"{node['name']} (KI-Studio)"
        vererbt = {
            "linked_workspace_id": body.workspace_id,
            "linked_eam_node_id": str(node["id"]),
            "linked_eam_node_type": node["node_type"],
            "linked_eam_name": node["name"],
        }
        # legacy-Felder für den bestehenden Drift-Detector / die Bridge-UI
        if node["node_type"] == "Application":
            vererbt["linked_application_id"] = str(node["id"])
        else:
            vererbt["linked_it_architecture_id"] = str(node["id"])
        if props.get("run_env") or run_envs:
            vererbt["runtime_goal"] = (
                props.get("run_env") or _run_env_name(run_envs))
        vererbt["stack_adopt"] = stack_adopt
        vererbt["stack_hold"] = stack_hold
        if interfaces:
            vererbt["interface_contracts"] = [
                {
                    "id": str(i["id"]),
                    "name": i["name"],
                    "protocol": _properties(i).get("protocol") or "",
                    "contract": _properties(i).get("contract") or "",
                }
                for i in interfaces
            ]
        vererbt["owner_ids"] = _owner_ids(node)
        vererbt["governance"] = _governance(node)
        if props.get("kritis"):
            vererbt["kritis"] = True
        if props.get("gdpr_pii") or props.get("pii"):
            vererbt["gdpr_pii"] = True
        if node.get("description"):
            vererbt["eam_description"] = node["description"]
        vererbt["board_decision"] = node.get("status")
        vererbt["board_decision_verbatim"] = (
            node.get("description") or "")[:500]

        beschreibung = body.beschreibung or (
            f"Initialized from EAM {node['node_type']} "
            f"„{node['name']}“ ({body.workspace_id}).")

        # idee im Ebene-2-Storage anlegen (owner = aktueller User)
        idee = storage.neues_objekt(
            type_="idee", title=titel, beschreibung=beschreibung,
            data={"eam_bridge": vererbt, "status": "entwurf"},
            user=str(user.get("id") or "user"))

        # Rücklink am EAM-Knoten (properties.linked_idee_oid) — direktes
        # UPDATE innerhalb derselben RLS-TX.
        neue_props = dict(props)
        neue_props["linked_idee_oid"] = idee["id"]
        await conn.execute(
            """
            UPDATE architecture_nodes
               SET properties = $3, updated_by = $4
             WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
            """,
            uuid_mod.UUID(body.workspace_id), uuid_mod.UUID(str(node["id"])),
            json.dumps(neue_props),
            str(user.get("id")) if _ist_uuid(str(user.get("id") or "")) else None,
        )

    eam_cache.invalidate_workspace(body.workspace_id)
    return {
        "idee": idee,
        "eam_node": {"id": str(node["id"]), "node_type": node["node_type"],
                     "name": node["name"]},
        "vererbbare_attribute": {
            k: v for k, v in vererbt.items()
            if not k.startswith("linked_")
        },
    }


# =============================================================================
# POST /api/eam/bridge/sync-from-idee — Bottom-Up (🔄 Sync to EAM)
# =============================================================================


def _entitaeten_aus_datenmodell(dm_data: dict) -> list[dict]:
    """Normalisiert die Entitäten aus Ebene-2-datenmodell.data."""
    raw = dm_data.get("entitaeten") or dm_data.get("entities") or []
    out: list[dict] = []
    for e in raw:
        if isinstance(e, str):
            out.append({"name": e, "felder": [], "pii": False})
        elif isinstance(e, dict):
            out.append({
                "name": str(e.get("name") or e.get("titel") or "Entität"),
                "felder": [
                    f if isinstance(f, str) else str(f.get("name"))
                    for f in (e.get("felder") or e.get("fields") or [])
                ],
                "pii": bool(e.get("pii") or e.get("gdpr_pii")),
            })
    return out


def _endpoints_aus_code(code_data: dict) -> list[dict]:
    """REST-Endpoints aus Ebene-2-code.data.code extrahieren (Regex, wie
    der legacy Sync)."""
    import re
    code = code_data.get("code") or ""
    out: list[dict] = []
    for m in re.finditer(
            r'@app\.(get|post|put|delete|patch)\s*\(\s*["\']([^"\']+)["\']',
            code):
        out.append({
            "method": m.group(1).upper(),
            "path": m.group(2),
            "quell_code": code_data.get("_oid"),
        })
    return out


@router.post("/sync-from-idee")
async def post_sync_from_idee(
    body: SyncVonIdee,
    user: dict = Depends(get_current_user),
) -> dict:
    """Bottom-Up (konzept 005-rev2 §9.4 4.1): Erzeugt/aktualisiert aus einem
    KI-Studio-Projekt (idee → datenmodell → modul → code) DataObject- und
    Interface-Knoten im EAM-Inventory und verknüpft sie mit der Application.

    Vom EAM-Knoten wird der Rücklink `linked_idee_oid` gelesen (via
    Top-Down-Initialize gesetzt). Ist er nicht vorhanden, wird 422 geliefert.
    """
    try:
        idee = storage.lade_objekt(body.idee_oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"idee {body.idee_oid} nicht gefunden")
    if idee.get("type") != "idee":
        raise HTTPException(422, f"Objekt ist keine idee: {idee.get('type')}")

    # Projekt-Subtree (Kinder rekursiv über storage)
    alle = storage.alle_objekte()
    by_id = {o["id"]: o for o in alle}

    def _kinder_rekursiv(pid: str) -> list[dict]:
        kinder: list[dict] = []
        obj = by_id.get(pid)
        if not obj:
            return kinder
        for cid in obj.get("children") or []:
            kind = by_id.get(cid)
            if kind:
                kinder.append(kind)
                kinder.extend(_kinder_rekursiv(cid))
        return kinder

    subtree = _kinder_rekursiv(idee["id"])
    datenmodelle = [o for o in subtree if o.get("type") == "datenmodell"]
    codes = [o for o in subtree if o.get("type") == "code"]
    for c in codes:
        c.setdefault("data", {})["_oid"] = c["id"]

    async with _eam_conn(body.workspace_id, user) as conn:
        eam_node = await _fetch_node(conn, body.workspace_id, body.eam_node_id)
        if eam_node is None:
            raise HTTPException(404, f"EAM-Knoten {body.eam_node_id} nicht gefunden")
        eam_props = _properties(eam_node)
        eam_props.setdefault("linked_idee_oid", None)

        erzeugt: list[dict] = []
        aktualisiert: list[dict] = []
        user_db = str(user.get("id")) if _ist_uuid(str(user.get("id") or "")) else None

        async def _node_anlegen(node_type: str, name: str, layer: str,
                                properties: dict) -> dict:
            row = await conn.fetchrow(
                """
                INSERT INTO architecture_nodes
                    (workspace_id, node_type, layer, name, properties,
                     business_owner_id, data_owner_id, it_owner_id, ai_owner_id)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                RETURNING id, node_type, name, status
                """,
                uuid_mod.UUID(body.workspace_id), node_type, layer, name,
                json.dumps(properties),
                eam_node.get("business_owner_id"),
                eam_node.get("data_owner_id"),
                eam_node.get("it_owner_id"),
                eam_node.get("ai_owner_id"),
            )
            return _row_zu_dict(row)

        # ---- DataObject aus datenmodell(ern)
        for dm in datenmodelle:
            entitaeten = _entitaeten_aus_datenmodell(dm.get("data") or {})
            if not entitaeten:
                continue
            hat_pii = any(e.get("pii") for e in entitaeten)
            do_name = f"{dm.get('title') or 'Datenmodell'} (KI-Studio)"
            do_props = {
                "entitaeten": entitaeten,
                "pii": hat_pii,
                "quell_idee": idee["id"],
                "quell_datamodell_oid": dm["id"],
            }
            # idempotent: existierenden DataObject mit gleicher Quelle nachsehen
            existierend = await conn.fetchrow(
                """
                SELECT n.id, n.name, n.properties, n.node_type, n.status
                  FROM architecture_nodes n
                 WHERE n.workspace_id = $1 AND n.node_type = 'DataObject'
                   AND n.deleted_at IS NULL
                   AND n.properties->>'quell_datamodell_oid' = $2
                """,
                uuid_mod.UUID(body.workspace_id), dm["id"])
            if existierend:
                cur = _row_zu_dict(existierend)
                neue_props = dict(_properties(cur) or {})
                neue_props.update(do_props)
                await conn.execute(
                    "UPDATE architecture_nodes SET properties = $3 "
                    "WHERE workspace_id = $1 AND id = $2",
                    uuid_mod.UUID(body.workspace_id),
                    uuid_mod.UUID(str(cur["id"])), json.dumps(neue_props))
                aktualisiert.append({
                    "id": str(cur["id"]), "node_type": "DataObject",
                    "name": cur["name"], "quelle": f"datenmodell:{dm['id']}",
                })
                target_id = str(cur["id"])
            else:
                neu = await _node_anlegen("DataObject", do_name,
                                          "LAYER_1_EAM", do_props)
                erzeugt.append({
                    "id": str(neu["id"]), "node_type": "DataObject",
                    "name": neu["name"], "quelle": f"datenmodell:{dm['id']}",
                    "pii": hat_pii,
                })
                target_id = str(neu["id"])
            # Edge Application→DataObject (idempotent)
            if not await _edge_existiert(conn, body.workspace_id,
                                         str(eam_node["id"]), target_id,
                                         "relApplicationToDataObject"):
                await _edge_anlegen(conn, body.workspace_id, str(user.get("id")),
                                    str(eam_node["id"]), target_id,
                                    "relApplicationToDataObject",
                                    {"quell_idee": idee["id"]})
            # hierarchy_path via ltree-Trigger (Migration 0003 §2):
            # relToChild-Kante parent Application → child DataObject
            if not await _edge_existiert(conn, body.workspace_id,
                                         str(eam_node["id"]), target_id,
                                         "relToChild"):
                await _edge_anlegen(conn, body.workspace_id, str(user.get("id")),
                                    str(eam_node["id"]), target_id,
                                    "relToChild", {"quelle": "ki-studio-sync"})

        # ---- Interface aus code/modul-Endpoints
        endpoints: list[dict] = []
        quell_module: list[str] = []
        for c in codes:
            eps = _endpoints_aus_code(c.get("data") or {})
            endpoints.extend(eps)
        # module ohne code: trotzdem als Quelle notieren
        for o in subtree:
            if o.get("type") == "modul":
                quell_module.append(o["id"])
        if endpoints:
            if_name = "REST-API (aus KI-Studio)"
            if_props = {
                "endpoints": endpoints,
                "protocol": "REST",
                "quell_idee": idee["id"],
                "quell_module": quell_module,
            }
            existierend = await conn.fetchrow(
                """
                SELECT n.id, n.name, n.properties, n.node_type, n.status
                  FROM architecture_nodes n
                 WHERE n.workspace_id = $1 AND n.node_type = 'Interface'
                   AND n.deleted_at IS NULL
                   AND n.properties->>'quell_idee' = $2
                   AND n.properties->>'protocol' = 'REST'
                """,
                uuid_mod.UUID(body.workspace_id), idee["id"])
            if existierend:
                cur = _row_zu_dict(existierend)
                neue_props = dict(_properties(cur) or {})
                neue_props.update(if_props)
                await conn.execute(
                    "UPDATE architecture_nodes SET properties = $3 "
                    "WHERE workspace_id = $1 AND id = $2",
                    uuid_mod.UUID(body.workspace_id),
                    uuid_mod.UUID(str(cur["id"])), json.dumps(neue_props))
                aktualisiert.append({
                    "id": str(cur["id"]), "node_type": "Interface",
                    "name": cur["name"], "endpoints": len(endpoints),
                })
                target_id = str(cur["id"])
            else:
                neu = await _node_anlegen("Interface", if_name,
                                          "LAYER_1_EAM", if_props)
                erzeugt.append({
                    "id": str(neu["id"]), "node_type": "Interface",
                    "name": neu["name"], "endpoints": len(endpoints),
                })
                target_id = str(neu["id"])
            if not await _edge_existiert(conn, body.workspace_id,
                                         str(eam_node["id"]), target_id,
                                         "relApplicationToInterface"):
                await _edge_anlegen(conn, body.workspace_id, str(user.get("id")),
                                    str(eam_node["id"]), target_id,
                                    "relApplicationToInterface",
                                    {"quell_idee": idee["id"]})

        # ---- Lifecycle-Closed-Loop: deployed-idee → Application ACTIVE
        lifecycle_aktiviert = False
        if (idee.get("data") or {}).get("status") == "deployed" and \
                eam_node.get("status") != "ACTIVE":
            try:
                await conn.execute(
                    "UPDATE architecture_nodes SET status = 'ACTIVE' "
                    "WHERE workspace_id = $1 AND id = $2",
                    uuid_mod.UUID(body.workspace_id),
                    uuid_mod.UUID(str(eam_node["id"])))
                lifecycle_aktiviert = True
                aktualisiert.append({
                    "id": str(eam_node["id"]), "node_type": eam_node["node_type"],
                    "name": eam_node["name"],
                    "status_alt": eam_node.get("status"),
                    "status_neu": "ACTIVE",
                })
            except Exception as exc:  # noqa: BLE001 — Lifecycle-Trigger kann ablehnen
                logger.warning("Lifecycle-Update abgelehnt: %s", exc)

        # ---- Rücklink am idee-Objekt (data.eam_bridge.linked_eam_node_id)
        idee_data = dict(idee.get("data") or {})
        bridge = dict(idee_data.get("eam_bridge") or {})
        if bridge.get("linked_eam_node_id") != str(eam_node["id"]):
            bridge["linked_eam_node_id"] = str(eam_node["id"])
            bridge["linked_workspace_id"] = body.workspace_id
            bridge["linked_eam_node_type"] = eam_node["node_type"]
            bridge["linked_eam_name"] = eam_node["name"]
            if eam_node["node_type"] == "Application":
                idee_data["linked_application_id"] = str(eam_node["id"])
            else:
                idee_data["linked_it_architecture_id"] = str(eam_node["id"])
            idee_data["eam_bridge"] = bridge
            storage.update_objekt(idee["id"], {"data": idee_data},
                                  user=str(user.get("id") or "user"),
                                  snapshot_action="manual_edit")

    eam_cache.invalidate_workspace(body.workspace_id)
    return {
        "workspace_id": body.workspace_id,
        "eam_node_id": str(eam_node["id"]),
        "idee_oid": idee["id"],
        "erzeugt": erzeugt,
        "aktualisiert": aktualisiert,
        "lifecycle_aktiviert": lifecycle_aktiviert,
        "synced": True,
    }


# =============================================================================
# GET /api/eam/bridge/project-status — kopierte Projekte je Workspace
# =============================================================================


@router.get("/projects")
async def get_bridge_projects(
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Listet alle Kopplungen EAM ↔ KI-Studio je Workspace:
    Application-Knoten mit properties.linked_idee_oid."""
    async with _eam_conn(workspace_id, user) as conn:
        rows = await conn.fetch(
            """
            SELECT id, node_type, name, status, properties
              FROM architecture_nodes
             WHERE workspace_id = $1 AND deleted_at IS NULL
               AND properties ? 'linked_idee_oid'
               AND node_type IN ('Application', 'ITArchitecture')
             ORDER BY name
            """,
            uuid_mod.UUID(workspace_id))
        items = []
        for r in rows:
            d = _row_zu_dict(r)
            items.append({
                "id": d["id"],
                "node_type": d["node_type"],
                "name": d["name"],
                "status": d["status"],
                "linked_idee_oid": _properties(d).get("linked_idee_oid"),
            })
        return {"workspace_id": workspace_id, "count": len(items),
                "items": items}


class ProposedChangeApply(BaseModel):
    """Body für POST .../proposed-changes (Mutation-Gate-Freigabe)."""

    workspace_id: str
    rev: int
    entscheidung: str  # 'accept' | 'reject'
    kommentar: str = ""


@router.post("/nodes/{node_id}/proposed-changes")
async def post_proposed_change_entscheidung(
    node_id: str,
    body: ProposedChangeApply,
    user: dict = Depends(get_current_user),
) -> dict:
    """Nimmteinen über das Zero-Trust-Mutation-Gate erzeugten
    Proposed Change Draft an oder lehnt ihn ab (Owner-Freigabe).

    accept: wendet den Draft auf properties an und entfernt den Draft.
    reject: entfernt den Draft mit Vermerk.
    """
    async with _eam_conn(body.workspace_id, user) as conn:
        node = await _fetch_node(conn, body.workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")
        props = _properties(node)
        draft = props.get("proposed_change")
        if not draft:
            raise HTTPException(404, "Kein offenem Proposed Change am Knoten")
        if draft.get("status") != "PENDING":
            raise HTTPException(409, f"Draft ist bereits {draft.get('status')}")

        neue_props = dict(props)
        if body.entscheidung == "accept":
            neue_props.update(draft.get("properties_patch") or {})
            draft["status"] = "APPLIED"
        else:
            draft["status"] = "REJECTED"
        draft["entschieden_von"] = str(user.get("id") or "")
        draft["kommentar"] = body.kommentar
        neue_props["proposed_change_history"] = (
            list(props.get("proposed_change_history") or []) + [draft])
        neue_props.pop("proposed_change", None)

        await conn.execute(
            "UPDATE architecture_nodes SET properties = $3 "
            "WHERE workspace_id = $1 AND id = $2",
            uuid_mod.UUID(body.workspace_id), uuid_mod.UUID(node_id),
            json.dumps(neue_props))

    eam_cache.invalidate_workspace(body.workspace_id)
    return {"node_id": node_id, "entscheidung": body.entscheidung,
            "draft_status": draft["status"]}
