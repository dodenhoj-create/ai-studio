# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""IPD-Projektdemand-Router (Migration 0022, Konzept ipd_projektdemand_workflow.md v1.4).

Ein IT-Projektdemand ist ein EAM-Knoten (node_type='Projekt', LAYER_1_EAM,
Lifecycle-Klasse C → BOARD_DRAFT) mit allen IPD-Feldern im properties-JSONB
('ipd_*'-Keys). Parallel bekommt jedes Projekt einen Kanban-Root-Task — alle
Governance-/Pipeline-Schritte haengen als Kanban-Kind-Tasks daran
(Parent-Child-Modell, task_payload.ipd.parent_task_id).

Status-Machine (Konzept v1.4):
  geplant | in_bearbeitung | umgesetzt — computed aus den Kind-Task-Statusen
                                        (read-only, kein manueller Write)
  pausiert | canceled                 — Override, nur Projektleiter,
                                        friert die offenen Kind-Tasks ein

Endpoints:
  POST   /api/projekte                  — Projekt + Root-Task + Governance-Kinder
  GET    /api/projekte                  — Projekte eines Workspaces (Liste)
  GET    /api/projekte/{id}             — Details inkl. Kinder-Status
  PUT    /api/projekte/{id}             — Felder (nur Projektleiter; computed 422)
  POST   /api/projekte/{id}/pausieren   — Override pausiert (Kinder frozen)
  POST   /api/projekte/{id}/cancel      — Override canceled (Kinder cancelled)
  POST   /api/projekte/{id}/resume      — Override aufheben (nur bei pausiert)
"""
from __future__ import annotations

import json
import logging
import uuid as uuid_mod
from datetime import datetime
from typing import Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import database
from ..config import PG_SCHEMA
from ..auth_middleware import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/projekte", tags=["ipd-projektdemand"])

# Kanban-Tabellen leben im App-Schema (aistudio_test) — identisch zu
# database.init_kanban_tables (Migration 0012), das sie via
# search_path = {PG_SCHEMA}, public anlegte. Hier bewusst qualifiziert.
_KT_SCH = PG_SCHEMA or "aistudio_test"
_KT_STATUS_ENUM = f"{_KT_SCH}.eam_task_status"

# Governance-Tasks: (schluessel, titel, beschreibung, bedingung)
_GOV_TASSEN = [
    ("impact", "Impact-Analyse & Zielarchitektur",
     "Betroffene Anwendungen analysieren, Zielarchitektur skizzieren.", "immer"),
    ("hld", "HLD erstellen",
     "High Level Design fuer das Projekt (Pflicht-Gate vor der Umsetzung).",
     "immer"),
    ("compliance", "Compliance Pre-Check",
     "PII-Klassifikation + Compliance-Pre-Check (Saeule 1).", "dsgvo"),
    ("ai_act", "AI-Act-Triage",
     "AI-Act-Risikoklasse aus der Triage ermitteln.", "ai"),
    ("board", "Architektur-Board / ADR",
     "Major-Architekturveraenderung: Board + ADR-Referenz pflegen.", "major"),
]

_PRIO = {"hoch", "medium", "niedrig"}
_IPD_STATI = {"geplant", "in_bearbeitung", "umgesetzt", "pausiert", "canceled"}
_COMPUTED_STATI = {"geplant", "in_bearbeitung", "umgesetzt"}  # read-only
_OVERRIDE_STATI = {"pausiert", "canceled"}  # nur Projektleiter


def _ist_uuid(wert) -> bool:
    try:
        uuid_mod.UUID(str(wert))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _json_lade(wert) -> dict:
    """JSONB kann dict (Codec) oder str (kein Codec) sein."""
    if isinstance(wert, dict):
        return wert
    try:
        return json.loads(wert or "{}")
    except Exception:  # noqa: BLE001
        return {}


def _props_aus_row(row) -> dict:
    return _json_lade(row["properties"]) if row else {}


def _projekt_aus_node(node: dict, props: dict | None = None) -> dict:
    """architecture_nodes-Zeile -> IPD-Projekt-Dict (Konzept-Feldnamen)."""
    p = props or _json_lade(node.get("properties"))
    created = node.get("created_at")
    updated = node.get("updated_at")
    return {
        "id": str(node["id"]),
        "workspace_id": str(node["workspace_id"]),
        "ipd_id": p.get("ipd_id"),
        "titel": node.get("name"),
        "beschreibung": node.get("description"),
        "status": p.get("ipd_status", "geplant"),
        "status_mode": p.get("ipd_status_mode", "computed"),
        "author": p.get("ipd_author"),
        "projektleiter": p.get("ipd_projektleiter"),
        "datum_einrichtung": p.get("ipd_datum_einrichtung"),
        "wunschdatum_umsetzung": p.get("ipd_wunschdatum_umsetzung"),
        "prioritaet": p.get("ipd_prioritaet", "medium"),
        "kanban_task_id": p.get("ipd_kanban_task_id"),
        "dsgvo_relevant": bool(p.get("ipd_dsgvo_relevant")),
        "ai_relevant": bool(p.get("ipd_ai_relevant")),
        "ai_act_risikoklasse": p.get("ipd_ai_act_risikoklasse"),
        "impact_anwendungen": p.get("ipd_impact_anwendungen") or [],
        "neue_anwendung": bool(p.get("ipd_neue_anwendung")),
        "zielarchitektur": p.get("ipd_zielarchitektur") or [],
        "hld_referenz": p.get("ipd_hld_referenz"),
        "adr_referenz": p.get("ipd_adr_referenz"),
        "fortschritt": p.get("ipd_fortschritt", 0),
        "datum_umsetzung": p.get("ipd_datum_umsetzung"),
        "kostenschaetzung": p.get("ipd_kostenschaetzung"),
        "ressourcen": p.get("ipd_ressourcen"),
        "notizen": p.get("ipd_notizen"),
        "lifecycle_status": node.get("status"),
        "rev": node.get("rev"),
        "erstellungszeit": created.isoformat() if created else None,
        "aenderungszeit": updated.isoformat() if updated else None,
    }


# ─── Status-Compute (Konzept §Status-Machine) ────────────────────────────────

def _kind_projektstatus(kanban_status: str) -> Optional[str]:
    """Kanban-Task-Status → IPD-Kindstatus. None = fuer Compute ignorieren."""
    if kanban_status in ("COMPLETED", "APPROVED"):
        return "umgesetzt"
    if kanban_status in ("READY", "IN_PROGRESS", "IN_REVIEW"):
        return "in_bearbeitung"
    if kanban_status == "CANCELLED":
        return None  # eingefroren (canceled) — Override gilt
    return "geplant"  # BACKLOG / BLOCKED / FAILED → noch offen


async def _lade_kinder(conn, workspace_id: str, projekt_id: str) -> list[dict]:
    """Alle Kanban-Kinder des Projekt-Root-Tasks (Governance + Pipeline)."""
    rows = await conn.fetch(
        f"""SELECT id, task_type, status, title, description, assignee_id,
                   created_at, task_payload
              FROM {_KT_SCH}.eam_kanban_tasks
             WHERE workspace_id = $1::uuid
               AND task_payload->'ipd'->>'projekt_id' = $2
               AND COALESCE(task_payload->'ipd'->>'kategorie', '') <> 'root'
             ORDER BY created_at""",
        workspace_id, projekt_id)
    kinder = []
    for r in rows:
        ipd = (_json_lade(r["task_payload"]).get("ipd")) or {}
        kinder.append({
            "id": str(r["id"]),
            "titel": r["title"],
            "status": r["status"],
            "abgeleitet": _kind_projektstatus(r["status"]),
            "kategorie": ipd.get("kategorie", "governance"),
            "schluessel": ipd.get("schluessel"),
            "eingefroren": ipd.get("eingefroren"),
            "prior_status": ipd.get("prior_status"),
            "beschreibung": r["description"],
            "assignee_id": r["assignee_id"],
            "parent_task_id": ipd.get("parent_task_id"),
            "erstellungszeit": r["created_at"].isoformat()
                if r["created_at"] else None,
        })
    return kinder


async def compute_projekt_status(conn, workspace_id: str,
                                 projekt_id: str) -> dict:
    """Bottom-Up-Status aus allen Kind-Task-Statusen (read-only-Regeln).

    - Alle relevanten Kinder umgesetzt → umgesetzt
    - Mindestens ein Kind in_bearbeitung → in_bearbeitung
    - sonst → geplant
    - Kinder pausiert/canceled (eingefroren) werden IGNORIERT
    - Fortschritt = umgesetzte Kinder / relevante Kinder (0..100)
    """
    kinder = await _lade_kinder(conn, workspace_id, projekt_id)
    relevant = [k for k in kinder if k["abgeleitet"] is not None]
    if relevant and all(k["abgeleitet"] == "umgesetzt" for k in relevant):
        status = "umgesetzt"
    elif any(k["abgeleitet"] == "in_bearbeitung" for k in relevant):
        status = "in_bearbeitung"
    else:
        status = "geplant"
    umgesetzt = sum(1 for k in relevant if k["abgeleitet"] == "umgesetzt")
    fortschritt = round(100 * umgesetzt / len(relevant)) if relevant else 0
    return {"status": status, "fortschritt": fortschritt,
            "kinder_gesamt": len(kinder), "kinder_relevant": len(relevant)}


async def aktualisiere_projekt_status(pool, workspace_id: str,
                                      projekt_id: str) -> dict:
    """Compute ausfuehren + Projekt-Knoten nachziehen (Property-Merge, rev-Bump).

    Aufgerufen von (1) eam_kanban.update_task bei Kind-Statuswechsel und
    (2) den Projekt-Endpoints nach Overrides/Updates. Bei
    status_mode='overridden' bleibt der manuelle Status (pausiert/canceled)
    stehen — nur Fortschritt/Kinder-Zaehler aktualisieren. datum_umsetzung
    wird automatisch gesetzt, sobald computed 'umgesetzt' erreicht ist.
    """
    schema = await database.workspace_schema_name(workspace_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, workspace_id, {"rolle": "admin"})
            node = await conn.fetchrow(
                f"""SELECT id, workspace_id, name, description, status,
                           properties, rev
                      FROM {schema}.architecture_nodes
                     WHERE workspace_id = $1::uuid AND id = $2::uuid
                       AND node_type = 'Projekt' AND deleted_at IS NULL""",
                workspace_id, projekt_id)
            if node is None:
                return {}
            props = _props_aus_row(node)
            ergebnis = await compute_projekt_status(conn, workspace_id,
                                                    projekt_id)
            merge = {
                "ipd_fortschritt": ergebnis["fortschritt"],
                "ipd_kinder_gesamt": ergebnis["kinder_gesamt"],
            }
            if props.get("ipd_status_mode", "computed") == "computed":
                merge["ipd_status"] = ergebnis["status"]
                if ergebnis["status"] == "umgesetzt" \
                        and not props.get("ipd_datum_umsetzung"):
                    merge["ipd_datum_umsetzung"] = datetime.utcnow().isoformat()
            await conn.execute(
                f"""UPDATE {schema}.architecture_nodes
                       SET properties = properties || $1::jsonb
                     WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                json.dumps(merge), workspace_id, projekt_id)
            return ergebnis


# ─── DB-Kontext-Helper ───────────────────────────────────────────────────────

async def _set_rls_gucs(conn, workspace_id: str, user: dict) -> None:
    """RLS-Kontext (Workspace-GUC) analog eam._set_rls_gucs."""
    await conn.execute("SELECT set_config('app.current_workspace_id', $1, false)",
                       workspace_id)
    await conn.execute("SELECT set_config('app.current_role', $1, false)",
                       (user or {}).get("rolle", "admin"))


async def _projekt_pool():
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "PostgreSQL nicht konfiguriert")
    return pool


async def _lade_projekt_row(conn, workspace_id: str, projekt_id: str):
    schema = await database.workspace_schema_name(workspace_id)
    row = await conn.fetchrow(
        f"""SELECT id, workspace_id, node_type, layer, name, description,
                   status, properties, rev, created_by, created_at, updated_at
              FROM {schema}.architecture_nodes
             WHERE workspace_id = $1::uuid AND id = $2::uuid
               AND node_type = 'Projekt' AND deleted_at IS NULL""",
        str(workspace_id), str(projekt_id))
    if row is None:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    return row, schema


async def _gate_schreibschutz(workspace_id: str) -> None:
    """Read-only-Gate (canceled/purging) analog eam._gate_schreibschutz."""
    try:
        gesperrt = await database.workspace_readonly_pruefen(workspace_id)
    except Exception:  # noqa: BLE001 — Gate-Fehler = offen (Fail-open)
        gesperrt = False
    if gesperrt:
        raise HTTPException(403, "Workspace ist gekündigt (Read-Only-Modus) — "
                                "Schreiboperationen blockiert.")


async def _pruefe_projektleiter(row, user: dict, aktion: str) -> None:
    """Override-/Edit-Operationen: nur Projektleiter (403 sonst)."""
    props = _props_aus_row(row)
    leiter = props.get("ipd_projektleiter")
    uid = str(user.get("id") or "")
    if not leiter:
        return  # kein Projektleiter gepflegt (Altbestand) → nicht blockieren
    if leiter == uid:
        return
    raise HTTPException(
        403, f"403 Forbidden: Nur der Projektleiter darf {aktion} "
             f"(Projektleiter: {leiter}, Aufrufer: {uid or 'anonym'})")


async def _kanban_task_anlegen(conn, workspace_id: str, user_id,
                               titel: str, beschreibung: str,
                               projekt_id: str, ipd_id: str,
                               kategorie: str, schluessel: str,
                               parent_task_id: Optional[str] = None,
                               assignee_id: Optional[str] = None) -> str:
    """Kanban-Kind-Task anlegen (Parent-Child via task_payload.ipd)."""
    payload = {"ipd": {
        "projekt_id": str(projekt_id),
        "ipd_id": ipd_id,
        "kategorie": kategorie,
        "schluessel": schluessel,
        "parent_task_id": str(parent_task_id) if parent_task_id else None,
    }}
    row = await conn.fetchrow(
        f"""INSERT INTO {_KT_SCH}.eam_kanban_tasks
               (workspace_id, task_type, status, title, description,
                created_by, assignee_id, task_payload)
            VALUES ($1::uuid, 'DEV_MUTATION', 'BACKLOG', $2, $3, $4, $5, $6::jsonb)
            RETURNING id""",
        workspace_id, titel, beschreibung,
        str(user_id) if user_id else "ipd-system",
        assignee_id, json.dumps(payload))
    return str(row["id"])


async def _ipd_id_ermitteln(conn, schema: str) -> str:
    """Mensch-lesbarer Key IPD-<JJJJ>-<NNN> (fortlaufend, Workspace-bezogen)."""
    jahr = datetime.utcnow().year
    zeile = await conn.fetchrow(
        f"""SELECT count(*) AS n
              FROM {schema}.architecture_nodes
             WHERE node_type = 'Projekt' AND deleted_at IS NULL
               AND properties->>'ipd_id' LIKE 'IPD-{jahr}-%'""")
    return f"IPD-{jahr}-{(zeile['n'] if zeile else 0) + 1:03d}"


def _governance_kinder_auswahl(dsgvo_relevant: bool, ai_relevant: bool,
                               neue_anwendung: bool,
                               anzahl_impact: int) -> list[tuple[str, str, str]]:
    """Welche Governance-Kinder? (Konzept-Regeln 2/3 + major-Heuristik)

    major = impact_anwendungen > 2 oder neue_anwendung=true.
    """
    auswahl = []
    for schluessel, titel, beschreibung, bedingung in _GOV_TASSEN:
        if bedingung == "immer" \
                or (bedingung == "dsgvo" and dsgvo_relevant) \
                or (bedingung == "ai" and ai_relevant) \
                or (bedingung == "major"
                    and (anzahl_impact > 2 or neue_anwendung)):
            auswahl.append((schluessel, titel, beschreibung))
    return auswahl


# ─── Pydantic-Modelle ────────────────────────────────────────────────────────

class ProjektCreate(BaseModel):
    workspace_id: str = Field(..., description="Workspace-ID (UUID)")
    titel: str = Field(..., min_length=1, max_length=300)
    beschreibung: str = ""
    author: Optional[str] = None
    projektleiter: Optional[str] = None
    prioritaet: str = "medium"
    dsgvo_relevant: bool = False
    ai_relevant: bool = False
    impact_anwendungen: list[str] = []
    neue_anwendung: bool = False
    wunschdatum_umsetzung: Optional[str] = None
    zielarchitektur: list[str] = []
    kostenschaetzung: Optional[str] = None
    ressourcen: Optional[dict] = None
    notizen: Optional[str] = None


class ProjektUpdate(BaseModel):
    titel: Optional[str] = Field(None, min_length=1, max_length=300)
    beschreibung: Optional[str] = None
    status: Optional[str] = None
    prioritaet: Optional[str] = None
    wunschdatum_umsetzung: Optional[str] = None
    dsgvo_relevant: Optional[bool] = None
    ai_relevant: Optional[bool] = None
    zielarchitektur: Optional[list[str]] = None
    hld_referenz: Optional[str] = None
    adr_referenz: Optional[str] = None
    kostenschaetzung: Optional[str] = None
    ressourcen: Optional[dict] = None
    notizen: Optional[str] = None


# ─── Endpoints ───────────────────────────────────────────────────────────────

@router.post("", status_code=201)
async def erstelle_projekt(
    anfrage: ProjektCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    """IPD-Projekt anlegen: EAM-Knoten + Kanban-Root-Task + Governance-Kinder.

    Auto: Root-Task im Kanban-Modell, Governance-Kinder mit parent_task_id;
    HLD requires Impact. Status startet computed 'geplant' (Kinder BACKLOG).
    """
    if not _ist_uuid(anfrage.workspace_id):
        raise HTTPException(400, "Ungültige workspace_id")
    if anfrage.prioritaet not in _PRIO:
        raise HTTPException(400, f"prioritaet unzulaessig — {sorted(_PRIO)}")
    for aid in anfrage.impact_anwendungen:
        if not _ist_uuid(aid):
            raise HTTPException(400, f"impact_anwendungen: keine UUID — {aid!r}")
    for zid in anfrage.zielarchitektur:
        if not _ist_uuid(zid):
            raise HTTPException(400, f"zielarchitektur: keine UUID — {zid!r}")
    await _gate_schreibschutz(anfrage.workspace_id)

    pool = await _projekt_pool()
    schema = await database.workspace_schema_name(anfrage.workspace_id)
    user_id = str(user.get("id") or "")
    author = str(anfrage.author) if _ist_uuid(anfrage.author) else \
        (user_id if _ist_uuid(user_id) else None)
    projektleiter = str(anfrage.projektleiter) \
        if _ist_uuid(anfrage.projektleiter) else author

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, anfrage.workspace_id, user)
            ipd_id = await _ipd_id_ermitteln(conn, schema)

            properties = {
                "ipd_id": ipd_id,
                "ipd_status": "geplant",
                "ipd_status_mode": "computed",
                "ipd_author": author,
                "ipd_projektleiter": projektleiter,
                "ipd_datum_einrichtung": datetime.utcnow().isoformat(),
                "ipd_wunschdatum_umsetzung": anfrage.wunschdatum_umsetzung,
                "ipd_prioritaet": anfrage.prioritaet,
                "ipd_dsgvo_relevant": anfrage.dsgvo_relevant,
                "ipd_ai_relevant": anfrage.ai_relevant,
                "ipd_ai_act_risikoklasse": None,
                "ipd_impact_anwendungen": anfrage.impact_anwendungen,
                "ipd_neue_anwendung": anfrage.neue_anwendung,
                "ipd_zielarchitektur": anfrage.zielarchitektur,
                "ipd_fortschritt": 0,
                "ipd_kostenschaetzung": anfrage.kostenschaetzung,
                "ipd_ressourcen": anfrage.ressourcen,
                "ipd_notizen": anfrage.notizen,
            }
            try:
                row = await conn.fetchrow(
                    f"""INSERT INTO {schema}.architecture_nodes
                           (workspace_id, node_type, layer, name, description,
                            status, properties, created_by, updated_by)
                        VALUES ($1::uuid, 'Projekt', 'LAYER_1_EAM', $2, $3,
                                'BOARD_DRAFT', $4::jsonb, $5, $5)
                        RETURNING id, workspace_id, node_type, layer, name,
                                  description, status, properties, rev,
                                  created_at, updated_at""",
                    anfrage.workspace_id, anfrage.titel.strip(),
                    anfrage.beschreibung or None, json.dumps(properties),
                    author,
                )
            except (asyncpg.exceptions.RaiseError,
                    asyncpg.exceptions.CheckViolationError) as exc:
                # Lifecycle-/Layer-Trigger (Klasse C, Quality-Seal-Gate, Check)
                raise HTTPException(400, str(exc).split("\n")[0]) from exc

            projekt_id = str(row["id"])

            # Kanban: Root-Task, dann Governance-Kinder (auto, Konzept-Regel 2)
            root_id = await _kanban_task_anlegen(
                conn, anfrage.workspace_id, author,
                f"[IPD] {ipd_id} — {anfrage.titel.strip()}",
                "Projekt-Root-Task (Governance + Pipeline haengen daran).",
                projekt_id, ipd_id, "root", "root",
                assignee_id=projektleiter)
            await conn.execute(
                f"""UPDATE {schema}.architecture_nodes
                       SET properties = properties || $1::jsonb
                     WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                json.dumps({"ipd_kanban_task_id": root_id}),
                anfrage.workspace_id, projekt_id)
            properties["ipd_kanban_task_id"] = root_id

            auswahl = _governance_kinder_auswahl(
                anfrage.dsgvo_relevant, anfrage.ai_relevant,
                anfrage.neue_anwendung, len(anfrage.impact_anwendungen))
            kinder = []
            kind_ids: dict[str, str] = {}
            for schluessel, titel, beschreibung in auswahl:
                kind_id = await _kanban_task_anlegen(
                    conn, anfrage.workspace_id, author,
                    f"[Governance] {titel}",
                    f"{beschreibung}\n\nProjekt: {ipd_id} — "
                    f"{anfrage.titel.strip()}",
                    projekt_id, ipd_id, "governance", schluessel,
                    parent_task_id=root_id, assignee_id=projektleiter)
                kind_ids[schluessel] = kind_id
                kinder.append({"id": kind_id, "titel": titel,
                               "schluessel": schluessel, "status": "BACKLOG",
                               "kategorie": "governance"})

            # HLD requires Impact (Konzept-Dependency)
            if "hld" in kind_ids and "impact" in kind_ids:
                await conn.execute(
                    f"""INSERT INTO {_KT_SCH}.eam_task_dependencies
                           (dependent_task_id, prerequisite_task_id,
                            dependency_type)
                        VALUES ($1::uuid, $2::uuid, 'BLOCKS')
                        ON CONFLICT DO NOTHING""",
                    kind_ids["hld"], kind_ids["impact"])

    projekt = _projekt_aus_node(dict(row), properties)
    projekt["governance_kinder"] = kinder
    return projekt


@router.get("")
async def liste_projekte(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> list[dict]:
    """Alle IPD-Projekte im Workspace (EAM-Knoten Typ 'Projekt')."""
    if not _ist_uuid(workspace_id):
        raise HTTPException(400, "Ungültige workspace_id")
    pool = await _projekt_pool()
    schema = await database.workspace_schema_name(workspace_id)
    async with pool.acquire() as conn:
        await _set_rls_gucs(conn, workspace_id, user)
        rows = await conn.fetch(
            f"""SELECT id, workspace_id, name, description, status, properties,
                       rev, created_at, updated_at
                  FROM {schema}.architecture_nodes
                 WHERE workspace_id = $1::uuid AND node_type = 'Projekt'
                   AND deleted_at IS NULL
                 ORDER BY created_at DESC LIMIT 200""",
            workspace_id)
    return [_projekt_aus_node(dict(r)) for r in rows]


@router.get("/{projekt_id}")
async def projektdetails(
    projekt_id: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Projekt-Details: alle Felder + Governance-/Pipeline-Kinder-Status."""
    if not _ist_uuid(workspace_id) or not _ist_uuid(projekt_id):
        raise HTTPException(400, "Ungültige ID")
    pool = await _projekt_pool()
    schema = await database.workspace_schema_name(workspace_id)
    async with pool.acquire() as conn:
        await _set_rls_gucs(conn, workspace_id, user)
        row = await conn.fetchrow(
            f"""SELECT id, workspace_id, node_type, layer, name, description,
                       status, properties, rev, created_by, created_at,
                       updated_at
                  FROM {schema}.architecture_nodes
                 WHERE workspace_id = $1::uuid AND id = $2::uuid
                   AND node_type = 'Projekt' AND deleted_at IS NULL""",
            workspace_id, projekt_id)
        if row is None:
            raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
        props = _props_aus_row(row)
        kinder = await _lade_kinder(conn, workspace_id, projekt_id)
        ergebnis = await compute_projekt_status(conn, workspace_id, projekt_id)

        # Impact-Anwendungen auflösen (Anzeigenamen fürs UI)
        impact = props.get("ipd_impact_anwendungen") or []
        app_namen = {}
        if impact:
            app_rows = await conn.fetch(
                f"""SELECT id, name FROM {schema}.architecture_nodes
                     WHERE workspace_id = $1::uuid AND id = ANY($2::uuid[])""",
                workspace_id, impact)
            app_namen = {str(r["id"]): r["name"] for r in app_rows}

    projekt = _projekt_aus_node(dict(row), props)
    projekt["governance_kinder"] = [k for k in kinder
                                    if k["kategorie"] == "governance"]
    projekt["pipeline_kinder"] = [k for k in kinder
                                  if k["kategorie"] != "governance"]
    projekt["kinder_status"] = ergebnis
    projekt["impact_anwendungen_details"] = [
        {"id": aid, "name": app_namen.get(aid)} for aid in impact]
    return projekt


@router.put("/{projekt_id}")
async def aktualisiere_projekt(
    projekt_id: str,
    anfrage: ProjektUpdate,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Projekt aktualisieren.

    - Nur der Projektleiter darf Felder ändern (403 sonst).
    - status geplant/in_bearbeitung/umgesetzt: computed → 422 (read-only).
    - status pausiert/canceled: Override → Kinder einfrieren/canceln.
    """
    if not _ist_uuid(workspace_id) or not _ist_uuid(projekt_id):
        raise HTTPException(400, "Ungültige ID")
    if anfrage.status is not None and anfrage.status not in _IPD_STATI:
        raise HTTPException(400, f"status unzulaessig — {sorted(_IPD_STATI)}")
    if anfrage.prioritaet is not None and anfrage.prioritaet not in _PRIO:
        raise HTTPException(400, f"prioritaet unzulaessig — {sorted(_PRIO)}")
    for zid in (anfrage.zielarchitektur or []):
        if not _ist_uuid(zid):
            raise HTTPException(400, f"zielarchitektur: keine UUID — {zid!r}")
    await _gate_schreibschutz(workspace_id)

    pool = await _projekt_pool()

    # Regeln pruefen (read-only + Eigentum) — VOR der Mutation ausgeben
    async with pool.acquire() as conn:
        await _set_rls_gucs(conn, workspace_id, user)
        row, _schema = await _lade_projekt_row(conn, workspace_id, projekt_id)
        if anfrage.status is not None and anfrage.status in _COMPUTED_STATI:
            raise HTTPException(
                422, f"Status '{anfrage.status}' ist computed aus den "
                     f"Kind-Task-Statusen (read-only) — manuelles Setzen "
                     f"nicht erlaubt. Override geht nur mit pausiert/"
                     f"canceled (nur Projektleiter).")
        if anfrage.status is not None:
            await _pruefe_projektleiter(row, user, "den Status zu setzen")
        await _pruefe_projektleiter(row, user, "das Projekt zu aendern")
        props_vorher = _props_aus_row(row)

    # Governance nachziehen: dsgvo/ai false -> true erzeugt fehlende Tasks
    fehlende: list[tuple[str, str, str]] = []
    if anfrage.dsgvo_relevant and not props_vorher.get("ipd_dsgvo_relevant"):
        for s, t, b, _bed in _GOV_TASSEN:
            if s == "compliance":
                fehlende.append((s, t, b))
    if anfrage.ai_relevant and not props_vorher.get("ipd_ai_relevant"):
        for s, t, b, _bed in _GOV_TASSEN:
            if s == "ai_act":
                fehlende.append((s, t, b))

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, workspace_id, user)
            row, schema = await _lade_projekt_row(conn, workspace_id, projekt_id)
            merge: dict = {}
            if anfrage.titel is not None:
                await conn.execute(
                    f"""UPDATE {schema}.architecture_nodes SET name = $1
                         WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                    anfrage.titel.strip(), workspace_id, projekt_id)
            if anfrage.beschreibung is not None:
                await conn.execute(
                    f"""UPDATE {schema}.architecture_nodes
                           SET description = $1
                         WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                    anfrage.beschreibung, workspace_id, projekt_id)
            feld_map = {
                "prioritaet": "ipd_prioritaet",
                "wunschdatum_umsetzung": "ipd_wunschdatum_umsetzung",
                "dsgvo_relevant": "ipd_dsgvo_relevant",
                "ai_relevant": "ipd_ai_relevant",
                "zielarchitektur": "ipd_zielarchitektur",
                "hld_referenz": "ipd_hld_referenz",
                "adr_referenz": "ipd_adr_referenz",
                "kostenschaetzung": "ipd_kostenschaetzung",
                "ressourcen": "ipd_ressourcen",
                "notizen": "ipd_notizen",
            }
            for feld, key in feld_map.items():
                wert = getattr(anfrage, feld)
                if wert is not None:
                    merge[key] = wert
            if merge:
                await conn.execute(
                    f"""UPDATE {schema}.architecture_nodes
                           SET properties = properties || $1::jsonb
                         WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                    json.dumps(merge), workspace_id, projekt_id)

            # Fehlende Governance-Tasks nachziehen (idempotent)
            if fehlende:
                props = _props_aus_row(row)
                root_id = props.get("ipd_kanban_task_id")
                ipd_id = props.get("ipd_id", "IPD-0000-000")
                existierend = await conn.fetch(
                    f"""SELECT task_payload->'ipd'->>'schluessel' AS schluessel
                          FROM {_KT_SCH}.eam_kanban_tasks
                         WHERE workspace_id = $1::uuid
                           AND task_payload->'ipd'->>'projekt_id' = $2
                           AND COALESCE(task_payload->'ipd'->>'kategorie','')
                               <> 'root'""",
                    workspace_id, projekt_id)
                vorhanden = {r["schluessel"] for r in existierend}
                for schluessel, titel, beschreibung in fehlende:
                    if schluessel in vorhanden:
                        continue
                    await _kanban_task_anlegen(
                        conn, workspace_id, user.get("id"),
                        f"[Governance] {titel}",
                        f"{beschreibung}\n\nNachtraeglich aktiviert "
                        f"(Projekt: {ipd_id}).",
                        projekt_id, ipd_id, "governance", schluessel,
                        parent_task_id=root_id,
                        assignee_id=props.get("ipd_projektleiter"))

    # Override anwenden (pausiert/canceled) — danach Compute nachziehen
    if anfrage.status in _OVERRIDE_STATI:
        await _override_setzen(pool, workspace_id, user, projekt_id,
                               anfrage.status)
    await aktualisiere_projekt_status(pool, workspace_id, projekt_id)

    async with pool.acquire() as conn:
        await _set_rls_gucs(conn, workspace_id, user)
        row, _schema = await _lade_projekt_row(conn, workspace_id, projekt_id)
    projekt = _projekt_aus_node(dict(row))
    return projekt


async def _override_setzen(pool, workspace_id: str, user: dict,
                           projekt_id: str, neuer_status: str) -> dict:
    """Override pausiert/canceled: Status setzen + offene Kinder einfrieren.

    - pausiert: offene Kinder → BLOCKED (prior_status merken, eingefroren)
    - canceled: offene Kinder → CANCELLED (terminal)
    - COMPLETED/APPROVED-Kinder bleiben unberuehrt.
    Deep-Merge: '||' am Top-Level ist SHALLOW, daher nested
    COALESCE(task_payload->'ipd','{}') || …
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, workspace_id, user)
            row, schema = await _lade_projekt_row(conn, workspace_id, projekt_id)
            await _pruefe_projektleiter(
                row, user, f"das Projekt {neuer_status} zu setzen")
            merge = {
                "ipd_status": neuer_status,
                "ipd_status_mode": "overridden",
                "ipd_override_zeit": datetime.utcnow().isoformat(),
            }
            await conn.execute(
                f"""UPDATE {schema}.architecture_nodes
                       SET properties = properties || $1::jsonb
                     WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                json.dumps(merge), workspace_id, projekt_id)

            froz_marker = json.dumps(
                {"eingefroren": "pausiert"} if neuer_status == "pausiert"
                else {"eingefroren": "canceled"})
            if neuer_status == "pausiert":
                status_sql = "status = 'BLOCKED'"
            else:
                status_sql = "status = 'CANCELLED', completed_at = NOW()"
            await conn.execute(
                f"""UPDATE {_KT_SCH}.eam_kanban_tasks
                       SET {status_sql},
                           task_payload = task_payload || jsonb_build_object(
                               'ipd', COALESCE(task_payload->'ipd','{{}}'::jsonb)
                                       || $3::jsonb
                                       || jsonb_build_object('prior_status',
                                                             status))
                     WHERE workspace_id = $1::uuid
                       AND task_payload->'ipd'->>'projekt_id' = $2
                       AND COALESCE(task_payload->'ipd'->>'kategorie','')
                           <> 'root'
                       AND status NOT IN ('COMPLETED','APPROVED','CANCELLED')""",
                workspace_id, projekt_id, froz_marker)
            kinder = await _lade_kinder(conn, workspace_id, projekt_id)
    return {"status": neuer_status, "kinder": kinder}


@router.post("/{projekt_id}/pausieren")
async def pausiere_projekt(
    projekt_id: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Override: Projekt + offene Governance-/Pipeline-Kinder pausiert."""
    if not _ist_uuid(workspace_id) or not _ist_uuid(projekt_id):
        raise HTTPException(400, "Ungültige ID")
    await _gate_schreibschutz(workspace_id)
    pool = await _projekt_pool()
    ergebnis = await _override_setzen(pool, workspace_id, user, projekt_id,
                                      "pausiert")
    await aktualisiere_projekt_status(pool, workspace_id, projekt_id)
    kinder = {k["id"]: k["status"] for k in ergebnis["kinder"]
              if k["status"] == "BLOCKED"}
    return {"id": projekt_id, "status": "pausiert",
            "status_mode": "overridden", "kinder_eingefroren": kinder}


@router.post("/{projekt_id}/cancel")
async def cancel_projekt(
    projekt_id: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Override: Projekt + offene Governance-/Pipeline-Kinder canceled."""
    if not _ist_uuid(workspace_id) or not _ist_uuid(projekt_id):
        raise HTTPException(400, "Ungültige ID")
    await _gate_schreibschutz(workspace_id)
    pool = await _projekt_pool()
    ergebnis = await _override_setzen(pool, workspace_id, user, projekt_id,
                                      "canceled")
    await aktualisiere_projekt_status(pool, workspace_id, projekt_id)
    kinder = {k["id"]: k["status"] for k in ergebnis["kinder"]
              if k["status"] == "CANCELLED"}
    return {"id": projekt_id, "status": "canceled",
            "status_mode": "overridden", "kinder_canceled": kinder}


@router.post("/{projekt_id}/resume")
async def resume_projekt(
    projekt_id: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Override aufheben (nur bei pausiert): Status zurueck auf bottom-up compute."""
    if not _ist_uuid(workspace_id) or not _ist_uuid(projekt_id):
        raise HTTPException(400, "Ungültige ID")
    await _gate_schreibschutz(workspace_id)
    pool = await _projekt_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, workspace_id, user)
            row, schema = await _lade_projekt_row(conn, workspace_id, projekt_id)
            await _pruefe_projektleiter(row, user, "das Projekt fortzusetzen")
            props = _props_aus_row(row)
            if props.get("ipd_status") != "pausiert" \
                    or props.get("ipd_status_mode") != "overridden":
                raise HTTPException(
                    409, f"Resume nur bei pausierten Projektmoeglichkeit "
                         f"(Status: {props.get('ipd_status')}, Mode: "
                         f"{props.get('ipd_status_mode')})")
            await conn.execute(
                f"""UPDATE {schema}.architecture_nodes
                       SET properties = properties || $1::jsonb
                     WHERE workspace_id = $2::uuid AND id = $3::uuid""",
                json.dumps({"ipd_status_mode": "computed",
                            "ipd_status": "geplant",
                            "ipd_override_zeit": None}),
                workspace_id, projekt_id)

            # Eingefrorene Kinder (pausiert) auf den vorherigen Kanban-Status
            # zuruecksetzen; canceled-Kinder bleiben canceled.
            await conn.execute(
                f"""UPDATE {_KT_SCH}.eam_kanban_tasks
                       SET status = (COALESCE(
                               NULLIF(task_payload->'ipd'->>'prior_status',''),
                               'BACKLOG'))::{_KT_STATUS_ENUM},
                           task_payload = task_payload || jsonb_build_object(
                               'ipd', COALESCE(task_payload->'ipd','{{}}'::jsonb)
                                       || jsonb_build_object('eingefroren', null,
                                                             'prior_status', null))
                     WHERE workspace_id = $1::uuid
                       AND task_payload->'ipd'->>'projekt_id' = $2
                       AND COALESCE(task_payload->'ipd'->>'kategorie','') <> 'root'
                       AND status = 'BLOCKED'
                       AND task_payload->'ipd'->>'eingefroren' = 'pausiert'""",
                workspace_id, projekt_id)

    ergebnis = await aktualisiere_projekt_status(pool, workspace_id, projekt_id)
    return {"id": projekt_id, "status": ergebnis.get("status", "geplant"),
            "status_mode": "computed",
            "fortschritt": ergebnis.get("fortschritt", 0)}
