# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM Kanban-First Orchestrierungs-API (Migration 0012/0013).

Kanban First: Jede Mutation am System (Graph, Code, Deployment, Review)
als Kanban-Auftrag. Keine direkten Schreibpfade außerhalb Task-Kontext.

Endpoints:
  - GET    /api/eam/kanban/tasks              — Tasks listen (filterbar)
  - POST   /api/eam/kanban/tasks              — Task anlegen (mit Pre-Flight Check)
  - GET    /api/eam/kanban/tasks/{task_id}    — Task-Detail (mit Dependencies + Touched Nodes)
  - PATCH  /api/eam/kanban/tasks/{task_id}    — Task ändern (Status-Wechsel)
  - DELETE /api/eam/kanban/tasks/{task_id}    — Task löschen
  - POST   /api/eam/kanban/tasks/{task_id}/dependencies — Abhängigkeit hinzufügen
  - DELETE /api/eam/kanban/tasks/{task_id}/dependencies/{prereq_id} — Abhängigkeit entfernen
  - POST   /api/eam/kanban/preflight          — Pre-Flight Conflict Check
  - GET    /api/eam/kanban/pipeline/{trace_id} — Pipeline-Status abfragen
  - POST   /api/eam/kanban/pipeline/{trace_id}/approve — Approval Gate
  - GET    /api/eam/deployment-instances      — DeploymentInstance Knoten listen
"""
from __future__ import annotations

import json
import logging
import uuid as uuid_mod
from typing import Any, Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import database
from ..auth_middleware import get_current_user
from .eam import _gate_schreibrechte  # t_e6bb502e: Workspace-Schreibgate

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/eam/kanban", tags=["eam-kanban"])

# ─── Helper ──────────────────────────────────────────────────────────────────

async def _kanban_conn() -> asyncpg.Pool:
    """Verbindung zum App-Schema (config.PG_SCHEMA, z.B. aistudio_test) — Kanban-Tabellen)"""
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "Datenbank nicht verfügbar")
    return pool


def _ist_uuid(wert: str) -> bool:
    try:
        uuid_mod.UUID(wert)
        return True
    except (ValueError, TypeError):
        return False


def _task_row_zu_dict(row: asyncpg.Record) -> dict:
    return {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "application_id": str(row["application_id"]) if row["application_id"] else None,
        "task_type": row["task_type"],
        "status": row["status"],
        "title": row["title"],
        "description": row["description"],
        "created_by": row["created_by"],
        "assignee_id": row["assignee_id"],
        "reviewer_id": row["reviewer_id"],
        "required_role": row["required_role"],
        "task_payload": row["task_payload"] if isinstance(row["task_payload"], dict)
                        else json.loads(row["task_payload"] or "{}"),
        "pipeline_trace_id": str(row["pipeline_trace_id"]) if row["pipeline_trace_id"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "started_at": row["started_at"].isoformat() if row["started_at"] else None,
        "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
    }


# ─── Pydantic Models ─────────────────────────────────────────────────────────

VALID_STATUS = {"BACKLOG", "BLOCKED", "READY", "IN_PROGRESS", "IN_REVIEW",
                "APPROVED", "COMPLETED", "FAILED", "CANCELLED"}
VALID_TASK_TYPES = {"DEV_MUTATION", "PROPOSED_CHANGE", "CODE_REVIEW",
                    "PIPELINE_BUILD", "PIPELINE_PROMOTE", "APPROVAL_GATE",
                    "PIPELINE_ROLLBACK"}
VALID_DEP_TYPES = {"blocks", "requires", "relates_to"}


class KanbanTaskCreateV2(BaseModel):
    workspace_id: str = Field(..., description="Workspace-ID (UUID)")
    application_id: Optional[str] = None
    task_type: str = Field(..., description="DEV_MUTATION | PROPOSED_CHANGE | CODE_REVIEW | PIPELINE_BUILD | PIPELINE_PROMOTE | APPROVAL_GATE | PIPELINE_ROLLBACK")
    title: str = Field(..., min_length=1, max_length=500)
    description: str = ""
    assignee_id: Optional[str] = None
    reviewer_id: Optional[str] = None
    required_role: Optional[str] = None
    task_payload: dict = {}
    prerequisite_task_ids: list[str] = []
    touched_node_ids: list[str] = []


class KanbanTaskUpdateV2(BaseModel):
    status: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    assignee_id: Optional[str] = None
    reviewer_id: Optional[str] = None
    task_payload: Optional[dict] = None


class DependencyCreate(BaseModel):
    prerequisite_task_id: str = Field(..., description="Task-ID der Voraussetzung")
    dependency_type: str = Field("requires", description="blocks | requires | relates_to")


class PreFlightCheck(BaseModel):
    workspace_id: str = Field(..., description="Workspace-ID (UUID)")
    touched_node_ids: list[str] = Field(..., description="Node-IDs die der neue Task berührt")
    task_type: str = Field("DEV_MUTATION")
    exclude_task_id: Optional[str] = None


class ApprovalDecision(BaseModel):
    decision: str = Field(..., description="approved | rejected")
    comment: str = ""
    required_role: str = "admin"


# ─── Endpoints ───────────────────────────────────────────────────────────────

@router.get("/tasks")
async def list_tasks(
    workspace_id: Optional[str] = Query(None, description="Filter nach Workspace"),
    status: Optional[str] = Query(None, description="Filter nach Status"),
    task_type: Optional[str] = Query(None, description="Filter nach Task-Typ"),
    assignee_id: Optional[str] = Query(None, description="Filter nach Assignee"),
    user: dict = Depends(get_current_user),
) -> list[dict]:
    """Kanban-Tasks listen — filterbar nach Workspace, Status, Typ, Assignee."""
    pool = await _kanban_conn()
    conditions = []
    params = []
    idx = 1

    if workspace_id:
        conditions.append(f"workspace_id = ${idx}::uuid")
        params.append(workspace_id)
        idx += 1
    if status:
        if status not in VALID_STATUS:
            raise HTTPException(400, f"Ungültiger Status: {status}")
        conditions.append(f"status = ${idx}")
        params.append(status)
        idx += 1
    if task_type:
        if task_type not in VALID_TASK_TYPES:
            raise HTTPException(400, f"Ungültiger Task-Typ: {task_type}")
        conditions.append(f"task_type = ${idx}")
        params.append(task_type)
        idx += 1
    if assignee_id:
        conditions.append(f"assignee_id = ${idx}")
        params.append(assignee_id)
        idx += 1

    where = " AND ".join(conditions) if conditions else "TRUE"
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT * FROM eam_kanban_tasks WHERE {where} ORDER BY created_at DESC LIMIT 200",
            *params
        )
    return [_task_row_zu_dict(r) for r in rows]


@router.post("/tasks", status_code=201)
async def create_task(
    anfrage: KanbanTaskCreateV2,
    user: dict = Depends(get_current_user),
) -> dict:
    """Task anlegen — mit Pre-Flight Conflict Check gegen laufende Tasks.

    Kanban First: Jede Mutation wird als Task registriert. Wenn berührte
    Nodes bereits von einem aktiven Task (IN_PROGRESS/READY) blockiert sind,
    wird der Task mit status=BLOCKED erstellt oder abgelehnt.
    """
    if anfrage.task_type not in VALID_TASK_TYPES:
        raise HTTPException(400, f"Ungültiger Task-Typ: {anfrage.task_type}")
    if not anfrage.title.strip():
        raise HTTPException(400, "Titel darf nicht leer sein")
    if not _ist_uuid(anfrage.workspace_id):
        raise HTTPException(400, "Ungültige workspace_id")
    # t_e6bb502e: Schreibrechte im Ziel-Workspace prüfen (Public = read-only)
    await _gate_schreibrechte(anfrage.workspace_id, user)

    # Pre-Flight Conflict Check
    conflicts = []
    if anfrage.touched_node_ids:
        pool = await _kanban_conn()
        async with pool.acquire() as conn:
            for node_id in anfrage.touched_node_ids:
                if not _ist_uuid(node_id):
                    continue
                blockers = await conn.fetch(
                    """SELECT t.id, t.title, t.status, t.task_type
                         FROM eam_kanban_tasks t
                         JOIN eam_task_touched_nodes tn
                           ON tn.task_id = t.id
                        WHERE tn.node_id = $1::uuid
                          AND t.status IN ('READY', 'IN_PROGRESS', 'IN_REVIEW')
                          AND t.workspace_id = $2::uuid""",
                    node_id, anfrage.workspace_id
                )
                for b in blockers:
                    conflicts.append({
                        "node_id": node_id,
                        "blocking_task_id": str(b["id"]),
                        "blocking_task_title": b["title"],
                        "blocking_task_status": b["status"],
                    })

    initial_status = "BLOCKED" if conflicts else "BACKLOG"

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        async with conn.transaction():
            # Task anlegen
            row = await conn.fetchrow(
                """INSERT INTO eam_kanban_tasks
                   (workspace_id, application_id, task_type, status, title,
                    description, created_by, assignee_id, reviewer_id,
                    required_role, task_payload)
                   VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9, $10, $11::jsonb)
                   RETURNING *""",
                anfrage.workspace_id,
                anfrage.application_id if anfrage.application_id else None,
                anfrage.task_type,
                initial_status,
                anfrage.title.strip(),
                anfrage.description,
                user["id"],
                anfrage.assignee_id,
                anfrage.reviewer_id,
                anfrage.required_role,
                json.dumps(anfrage.task_payload)
            )

            task_id = row["id"]

            # Dependencies anlegen
            for prereq_id in anfrage.prerequisite_task_ids:
                if _ist_uuid(prereq_id):
                    await conn.execute(
                        """INSERT INTO eam_task_dependencies
                           (dependent_task_id, prerequisite_task_id, dependency_type)
                           VALUES ($1::uuid, $2::uuid, 'requires')
                           ON CONFLICT DO NOTHING""",
                        task_id, prereq_id
                    )

            # Touched Nodes registrieren
            for node_id in anfrage.touched_node_ids:
                if _ist_uuid(node_id):
                    # Aktuelle Node-Rev holen (enterprise oder workspace schema)
                    node_rev = await conn.fetchval(
                        """SELECT rev FROM julyve_enterprise.architecture_nodes
                           WHERE id = $1::uuid LIMIT 1""",
                        node_id
                    )
                    if node_rev is None:
                        # Versuche workspace schema
                        node_rev = await conn.fetchval(
                            """SELECT rev FROM julyve_ws_000000000000.architecture_nodes
                               WHERE id = $1::uuid LIMIT 1""",
                            node_id
                        )
                    await conn.execute(
                        """INSERT INTO eam_task_touched_nodes
                           (task_id, node_id, touch_intent, initial_node_rev)
                           VALUES ($1::uuid, $2::uuid, 'MODIFY_NODE', $3)
                           ON CONFLICT DO NOTHING""",
                        task_id, node_id, node_rev or 0
                    )

    result = _task_row_zu_dict(row)
    result["conflicts"] = conflicts
    result["initial_status"] = initial_status
    return result


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    """Task-Detail mit Dependencies und Touched Nodes."""
    if not _ist_uuid(task_id):
        raise HTTPException(400, "Ungültige task_id")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM eam_kanban_tasks WHERE id = $1::uuid",
            task_id
        )
        if row is None:
            raise HTTPException(404, f"Task nicht gefunden: {task_id}")

        # Dependencies
        deps = await conn.fetch(
            """SELECT d.prerequisite_task_id, d.dependency_type, t.title, t.status
                 FROM eam_task_dependencies d
                 JOIN eam_kanban_tasks t
                   ON t.id = d.prerequisite_task_id
                WHERE d.dependent_task_id = $1::uuid""",
            task_id
        )

        # Touched Nodes
        touched = await conn.fetch(
            """SELECT tn.node_id, tn.touch_intent, tn.initial_node_rev,
                      n.name, n.node_type
                 FROM eam_task_touched_nodes tn
                 LEFT JOIN julyve_enterprise.architecture_nodes n
                   ON n.id = tn.node_id
                WHERE tn.task_id = $1::uuid""",
            task_id
        )

    result = _task_row_zu_dict(row)
    result["dependencies"] = [
        {
            "prerequisite_task_id": str(d["prerequisite_task_id"]),
            "dependency_type": d["dependency_type"],
            "title": d["title"],
            "status": d["status"],
        }
        for d in deps
    ]
    result["touched_nodes"] = [
        {
            "node_id": str(t["node_id"]),
            "touch_intent": t["touch_intent"],
            "initial_node_rev": t["initial_node_rev"],
            "node_name": t["name"],
            "node_type": t["node_type"],
        }
        for t in touched
    ]
    return result


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: str,
    anfrage: KanbanTaskUpdateV2,
    user: dict = Depends(get_current_user),
) -> dict:
    """Task ändern — hauptsächlich Status-Wechsel (Kanban Board)."""
    if not _ist_uuid(task_id):
        raise HTTPException(400, "Ungültige task_id")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM eam_kanban_tasks WHERE id = $1::uuid",
            task_id
        )
        if row is None:
            raise HTTPException(404, f"Task nicht gefunden: {task_id}")
        # t_e6bb502e: Schreibrechte im Task-Workspace prüfen (Public = read-only)
        await _gate_schreibrechte(str(row["workspace_id"]), user)

        updates = {}
        if anfrage.status is not None:
            if anfrage.status not in VALID_STATUS:
                raise HTTPException(400, f"Ungültiger Status: {anfrage.status}")
            updates["status"] = anfrage.status
            if anfrage.status == "IN_PROGRESS" and not row["started_at"]:
                updates["started_at"] = "NOW()"
            elif anfrage.status in ("COMPLETED", "FAILED", "CANCELLED"):
                updates["completed_at"] = "NOW()"
        if anfrage.title is not None:
            if not anfrage.title.strip():
                raise HTTPException(400, "Titel darf nicht leer sein")
            updates["title"] = anfrage.title.strip()
        if anfrage.description is not None:
            updates["description"] = anfrage.description
        if anfrage.assignee_id is not None:
            updates["assignee_id"] = anfrage.assignee_id
        if anfrage.reviewer_id is not None:
            updates["reviewer_id"] = anfrage.reviewer_id
        if anfrage.task_payload is not None:
            updates["task_payload"] = json.dumps(anfrage.task_payload)

        if not updates:
            return _task_row_zu_dict(row)

        set_clauses = []
        params = []
        idx = 1
        for k, v in updates.items():
            if v == "NOW()":
                set_clauses.append(f"{k} = NOW()")
            elif k == "task_payload":
                set_clauses.append(f"{k} = ${idx}::jsonb")
                params.append(v)
                idx += 1
            else:
                set_clauses.append(f"{k} = ${idx}")
                params.append(v)
                idx += 1

        params.append(task_id)
        set_sql = ", ".join(set_clauses)
        await conn.execute(
            f"UPDATE eam_kanban_tasks SET {set_sql} WHERE id = ${idx}::uuid",
            *params
        )

        row = await conn.fetchrow(
            "SELECT * FROM eam_kanban_tasks WHERE id = $1::uuid",
            task_id
        )

    # IPD-Projektdemand (0022): wenn der geaenderte Task ein Governance-/Pipeline-
    # Kind eines IPD-Projekts ist, den Projekt-Status bottom-up nachziehen.
    try:
        payload = row["task_payload"] if row else None
        if isinstance(payload, (str, bytes)):
            # asyncpg liefert JSONB ohne Codec als String
            try:
                payload = json.loads(payload or "{}")
            except Exception:  # noqa: BLE001
                payload = {}
        ipd = payload.get("ipd") if isinstance(payload, dict) else None
        if isinstance(ipd, dict) and ipd.get("projekt_id") \
                and ipd.get("kategorie") != "root":
            from . import projekttdemand
            await projekttdemand.aktualisiere_projekt_status(
                pool, str(row["workspace_id"]), str(ipd["projekt_id"]))
    except Exception as e:  # noqa: BLE001 — Recompute darf den Task-PATCH nie brechen
        logger.warning("IPD-Projektstatus-Recompute fehlgeschlagen: %s", e)

    return _task_row_zu_dict(row)


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    """Task löschen (mit Dependencies und Touched Nodes)."""
    if not _ist_uuid(task_id):
        raise HTTPException(400, "Ungültige task_id")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, workspace_id FROM eam_kanban_tasks WHERE id = $1::uuid",
            task_id
        )
        if row is None:
            raise HTTPException(404, f"Task nicht gefunden: {task_id}")
        # t_e6bb502e: Schreibrechte im Task-Workspace prüfen (Public = read-only)
        await _gate_schreibrechte(str(row["workspace_id"]), user)

        async with conn.transaction():
            await conn.execute(
                "DELETE FROM eam_task_touched_nodes WHERE task_id = $1::uuid",
                task_id
            )
            await conn.execute(
                "DELETE FROM eam_task_dependencies WHERE dependent_task_id = $1::uuid OR prerequisite_task_id = $1::uuid",
                task_id
            )
            await conn.execute(
                "DELETE FROM eam_kanban_tasks WHERE id = $1::uuid",
                task_id
            )

    return {"deleted": True, "id": task_id}


@router.post("/tasks/{task_id}/dependencies", status_code=201)
async def add_dependency(
    task_id: str,
    anfrage: DependencyCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    """Abhängigkeit zu einem Task hinzufügen."""
    if not _ist_uuid(task_id) or not _ist_uuid(anfrage.prerequisite_task_id):
        raise HTTPException(400, "Ungültige Task-ID")
    if anfrage.dependency_type not in VALID_DEP_TYPES:
        raise HTTPException(400, f"Ungültiger dependency_type: {anfrage.dependency_type}")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        # Existenzprüfung
        task_row = await conn.fetchrow(
            "SELECT id, workspace_id FROM eam_kanban_tasks WHERE id = $1::uuid",
            task_id
        )
        if task_row is None:
            raise HTTPException(404, f"Task nicht gefunden: {task_id}")
        # t_e6bb502e: Schreibrechte im Task-Workspace prüfen (Public = read-only)
        await _gate_schreibrechte(str(task_row["workspace_id"]), user)

        prereq_exists = await conn.fetchval(
            "SELECT 1 FROM eam_kanban_tasks WHERE id = $1::uuid",
            anfrage.prerequisite_task_id
        )
        if not prereq_exists:
            raise HTTPException(404, f"Prerequisite-Task nicht gefunden: {anfrage.prerequisite_task_id}")

        # Zyklus-Check (einfach: direkte Rückwärtskante)
        if task_id == anfrage.prerequisite_task_id:
            raise HTTPException(422, "Task kann nicht von sich selbst abhängen")

        await conn.execute(
            """INSERT INTO eam_task_dependencies
               (dependent_task_id, prerequisite_task_id, dependency_type)
               VALUES ($1::uuid, $2::uuid, $3)
               ON CONFLICT DO NOTHING""",
            task_id, anfrage.prerequisite_task_id, anfrage.dependency_type
        )

    return {"added": True, "task_id": task_id, "prerequisite_task_id": anfrage.prerequisite_task_id}


@router.delete("/tasks/{task_id}/dependencies/{prereq_id}")
async def remove_dependency(
    task_id: str,
    prereq_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    """Abhängigkeit entfernen."""
    if not _ist_uuid(task_id) or not _ist_uuid(prereq_id):
        raise HTTPException(400, "Ungültige Task-ID")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        # t_e6bb502e: Task-Workspace laden, Schreibrechte prüfen
        task_row = await conn.fetchrow(
            "SELECT workspace_id FROM eam_kanban_tasks WHERE id = $1::uuid",
            task_id
        )
        if task_row is None:
            raise HTTPException(404, f"Task nicht gefunden: {task_id}")
        await _gate_schreibrechte(str(task_row["workspace_id"]), user)
        result = await conn.execute(
            """DELETE FROM eam_task_dependencies
               WHERE dependent_task_id = $1::uuid AND prerequisite_task_id = $2::uuid""",
            task_id, prereq_id
        )

    deleted = int(result.split()[-1]) if result else 0
    return {"deleted": deleted > 0}


@router.post("/preflight")
async def preflight_check(
    anfrage: PreFlightCheck,
    user: dict = Depends(get_current_user),
) -> dict:
    """Pre-Flight Conflict Check: Prüft ob berührte Nodes bereits von
    aktiven Tasks blockiert werden, bevor ein Task erstellt wird.

    Returns:
      - conflicts: Liste der Konflikte (node_id, blocking_task)
      - can_proceed: True wenn keine Konflikte
      - recommendation: 'proceed' | 'block' | 'queue'
    """
    if not _ist_uuid(anfrage.workspace_id):
        raise HTTPException(400, "Ungültige workspace_id")

    pool = await _kanban_conn()
    conflicts = []

    async with pool.acquire() as conn:
        for node_id in anfrage.touched_node_ids:
            if not _ist_uuid(node_id):
                continue
            blockers = await conn.fetch(
                """SELECT t.id, t.title, t.status, t.task_type
                     FROM eam_kanban_tasks t
                     JOIN eam_task_touched_nodes tn
                       ON tn.task_id = t.id
                    WHERE tn.node_id = $1::uuid
                      AND t.status IN ('READY', 'IN_PROGRESS', 'IN_REVIEW')
                      AND t.workspace_id = $2::uuid
                      AND ($3::uuid IS NULL OR t.id != $3::uuid)""",
                node_id, anfrage.workspace_id,
                anfrage.exclude_task_id if anfrage.exclude_task_id else None
            )
            for b in blockers:
                conflicts.append({
                    "node_id": node_id,
                    "blocking_task_id": str(b["id"]),
                    "blocking_task_title": b["title"],
                    "blocking_task_status": b["status"],
                    "blocking_task_type": b["task_type"],
                })

    can_proceed = len(conflicts) == 0
    if can_proceed:
        recommendation = "proceed"
    elif anfrage.task_type == "DEV_MUTATION":
        recommendation = "block"
    else:
        recommendation = "queue"

    return {
        "conflicts": conflicts,
        "can_proceed": can_proceed,
        "recommendation": recommendation,
        "conflict_count": len(conflicts),
    }


@router.get("/pipeline/{trace_id}")
async def get_pipeline_status(
    trace_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    """Pipeline-Status abfragen — alle Tasks mit derselben trace_id."""
    if not _ist_uuid(trace_id):
        raise HTTPException(400, "Ungültige trace_id")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        tasks = await conn.fetch(
            """SELECT * FROM eam_kanban_tasks
               WHERE pipeline_trace_id = $1::uuid ORDER BY created_at""",
            trace_id
        )
        approvals = await conn.fetch(
            """SELECT * FROM eam_pipeline_approvals
               WHERE pipeline_task_id IN (
                   SELECT id FROM eam_kanban_tasks
                   WHERE pipeline_trace_id = $1::uuid
               ) ORDER BY created_at""",
            trace_id
        )

    if not tasks:
        raise HTTPException(404, f"Pipeline nicht gefunden: {trace_id}")

    return {
        "trace_id": trace_id,
        "tasks": [_task_row_zu_dict(t) for t in tasks],
        "approvals": [
            {
                "id": str(a["id"]),
                "pipeline_task_id": str(a["pipeline_task_id"]),
                "target_stage": a["target_stage"],
                "required_role": a["required_role"],
                "approved_by": a["approved_by"],
                "decision": a["decision"],
                "comment": a["comment"],
                "decided_at": a["decided_at"].isoformat() if a["decided_at"] else None,
            }
            for a in approvals
        ],
    }


@router.post("/pipeline/{trace_id}/approve")
async def approve_pipeline(
    trace_id: str,
    anfrage: ApprovalDecision,
    user: dict = Depends(get_current_user),
) -> dict:
    """Approval Gate — Freigabe oder Ablehnung einer Pipeline-Stufe."""
    if not _ist_uuid(trace_id):
        raise HTTPException(400, "Ungültige trace_id")
    if anfrage.decision not in ("approved", "rejected"):
        raise HTTPException(400, "decision muss 'approved' oder 'rejected' sein")

    pool = await _kanban_conn()
    async with pool.acquire() as conn:
        # Finde den APPROVAL_GATE Task in dieser Pipeline
        gate_task = await conn.fetchrow(
            """SELECT * FROM eam_kanban_tasks
               WHERE pipeline_trace_id = $1::uuid
                 AND task_type = 'APPROVAL_GATE'
                 AND status = 'IN_REVIEW'""",
            trace_id
        )
        if gate_task is None:
            raise HTTPException(404, f"Kein offenes Approval Gate für Pipeline {trace_id}")
        # t_e6bb502e: Schreibrechte im Pipeline-Workspace prüfen
        await _gate_schreibrechte(str(gate_task["workspace_id"]), user)

        # Approval-Eintrag erstellen
        await conn.execute(
            """INSERT INTO eam_pipeline_approvals
               (pipeline_task_id, workspace_id, target_stage, required_role,
                approved_by, decision, comment)
               VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7)""",
            gate_task["id"],
            gate_task["workspace_id"],
            gate_task["task_payload"].get("target_stage", "PROD") if isinstance(gate_task["task_payload"], dict) else "PROD",
            anfrage.required_role,
            user["id"],
            anfrage.decision,
            anfrage.comment,
        )

        # Task-Status aktualisieren
        new_status = "APPROVED" if anfrage.decision == "approved" else "FAILED"
        await conn.execute(
            """UPDATE eam_kanban_tasks
               SET status = $1, completed_at = NOW()
               WHERE id = $2::uuid""",
            new_status, gate_task["id"]
        )

    return {
        "trace_id": trace_id,
        "decision": anfrage.decision,
        "new_status": new_status,
    }


# ─── DeploymentInstance Endpoints ────────────────────────────────────────────

@router.get("/deployment-instances")
async def list_deployment_instances(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    application_id: Optional[str] = Query(None, description="Filter nach Application"),
    environment_stage: Optional[str] = Query(None, description="DEV | TEST | STAGING | PROD | DR"),
    user: dict = Depends(get_current_user),
) -> list[dict]:
    """DeploymentInstance-Knoten listen — die 24. Knotentyp (Build-Once, Promote-Many)."""
    if not _ist_uuid(workspace_id):
        raise HTTPException(400, "Ungültige workspace_id")

    pool = await _kanban_conn()
    conditions = ["node_type = 'DeploymentInstance'", f"workspace_id = $1::uuid"]
    params = [workspace_id]
    idx = 2

    if application_id:
        conditions.append(f"properties->>'application_id' = ${idx}")
        params.append(application_id)
        idx += 1
    if environment_stage:
        conditions.append(f"properties->>'environment_stage' = ${idx}")
        params.append(environment_stage)
        idx += 1

    where = " AND ".join(conditions)
    async with pool.acquire() as conn:
        # Try workspace schema first, then enterprise
        schema = f"julyve_ws_{workspace_id.replace('-', '')[:16]}"
        rows = await conn.fetch(
            f"""SELECT id, name, node_type, status, properties, layer,
                      hierarchy_path, created_at, updated_at
                 FROM julyve_enterprise.architecture_nodes
                WHERE {where} ORDER BY created_at DESC LIMIT 200""",
            *params
        )

    return [
        {
            "id": str(r["id"]),
            "name": r["name"],
            "node_type": r["node_type"],
            "status": r["status"],
            "properties": r["properties"] if isinstance(r["properties"], dict)
                         else json.loads(r["properties"] or "{}"),
            "layer": r["layer"],
            "hierarchy_path": str(r["hierarchy_path"]),
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
        }
        for r in rows
    ]
