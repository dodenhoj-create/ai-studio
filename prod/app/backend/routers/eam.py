# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM REST API (Sprint 1.4) — Inventory, Facets, Ownership, Quality Seal.

Liest aus dem Schema `julyve_enterprise` (PostgreSQL) via asyncpg. RLS wird
pro Request über `SET LOCAL` auf `app.current_workspace_id` / `app.current_user_id`
gesetzt — die Policy `pol_nodes_tenant_*` erzwingt die Tenant-Isolation im
DB-Kernel (§2.4 Schicht 1).

Cursor-Pagination (keyset) statt OFFSET, damit 10.000+ Knoten konstant schnell
bleiben (§6.4 Performance-Budget).

orjson: FastAPI benutzt intern orjson, sobald es installiert ist (schneller
für große JSONB-Payloads). requirements.txt pinnt `orjson`.
"""
from __future__ import annotations

import json
import logging
import re
import time as _time_audit
import uuid as uuid_mod
from typing import Any, Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from contextlib import asynccontextmanager

from .. import database
from ..auth_middleware import get_current_user
from ..models import EamAiActMeta

# B7-Fix: UUIDs in EAM-Facetten/Audit-Events werden auf Anzeigenamen
# aufgelöst — der users-Tabelle (PG_SCHEMA.users). Batched pro Request.
_USERS_TABLE_REF = getattr(database, "_USERS_TABLE_REF", "users")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


async def _user_anzeigenamen(conn: asyncpg.Connection,
                             user_ids) -> dict[str, str]:
    """IDs → Anzeigenamen (users-Tabelle); Fallback leeres Mapping bei DB-Fehlern.

    Migration 0020: users.name/email sind AES-256-GCM verschluesselt —
    Envelopes werden hier entschluesselt (Anzeige-Layer); Fehler liefern
    kein Mapping-Element statt die Abfrage 500n.
    """
    ids = sorted({str(u) for u in user_ids if u})
    if not ids:
        return {}
    try:
        rows = await conn.fetch(
            f"SELECT id::text AS uid, "
            f"name_encrypted, email_encrypted, email_bidx "
            f"FROM {_USERS_TABLE_REF} WHERE id = ANY($1)",
            ids)
    except Exception as e:  # noqa: BLE001 — Anzeige-Feature darf nie 500n
        logger.warning("Owner-Namensauflösung fehlgeschlagen (%s ids): %s",
                       len(ids), e)
        return {}
    from .. import user_pii as _pii

    ausgabe: dict[str, str] = {}
    for r in rows:
        name = _pii_entziffern_anzeige(r.get("name_encrypted"), _pii)
        email = _pii_entziffern_anzeige(r.get("email_encrypted"), _pii)
        if not name and not email:
            # Fallback id (pseudonymisiert genug: UUID statt Klartext)
            ausgabe[r["uid"]] = r["uid"][:8]
            continue
        ausgabe[r["uid"]] = name or email or r["uid"][:8]
    return ausgabe


def _pii_entziffern_anzeige(envelope: str | None, pii_modul) -> str | None:
    """Kleiner Anzeige-Wrapper um decrypt_pii (None bei jedem Fehler)."""
    if not envelope:
        return None
    try:
        return pii_modul.decrypt_pii(envelope)
    except Exception as e:  # noqa: BLE001 — Anzeige darf nie 500n
        logger.warning("PII-Entschluesselung (Anzeigename) fehlgeschlagen: %s",
                       e)
        return None

# Sprint 3.3 (v005 §4.2.5): Redis-Cache (Instanz A) mit Generation-Counter —
# Invalidierung O(1) nach jedem Schreibzugriff dieses Routers.
from .. import eam_cache
# Task t_b61098f8: EU AI Act Feld-Registry + Validierung (LeanIX-QA-Parität).
from .. import ai_act_fields as _aiact
# Sprint t_7327cf07: Rust-ltree-Engine (julyve_ltree) mit Python-Fallback —
# beschleunigt Subtree-/Hierarchie-Operationen bei 10k+ Knoten.
try:
    from .. import ltree_engine
except ImportError:  # Dispatcher-Modul fehlt → SQL-ltree-Pfad bleibt heil
    ltree_engine = None

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/eam", tags=["eam"])

# =============================================================================
# Pydantic-Modelle
# =============================================================================


# Task t_e90ffc76: PII-Klassifikation (datenmodell-Knotentyp, Konzept v009
# 02_eam_datenmodell.md §1.4.2). Der DB-Check (Migration 0018) ist der
# Backstop; die API validiert vorgelagert mit 400.
PII_KLASSEN = ("none", "personal", "special_category")


class NodeCreate(BaseModel):
    workspace_id: str
    node_type: str
    layer: str
    name: str
    description: Optional[str] = None
    hierarchy_path: Optional[str] = None
    status: Optional[str] = None
    properties: Optional[dict] = None
    category: Optional[str] = None
    business_criticality: Optional[str] = None
    application_type: Optional[str] = None
    kritis_status: Optional[str] = None
    lx_ai_usage: Optional[str] = None
    lx_ai_risk: Optional[str] = None
    lx_ai_type: Optional[str] = None
    rto: Optional[str] = None
    rpo: Optional[str] = None
    personal_data_processing: Optional[str] = None
    ai_act_meta: Optional[EamAiActMeta] = None
    pii_classification: Optional[str] = "none"


class NodeUpdate(BaseModel):
    rev: int  # Optimistic Concurrency
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    lx_state: Optional[str] = None
    properties: Optional[dict] = None
    category: Optional[str] = None
    business_criticality: Optional[str] = None
    application_type: Optional[str] = None
    kritis_status: Optional[str] = None
    lx_ai_usage: Optional[str] = None
    lx_ai_risk: Optional[str] = None
    lx_ai_type: Optional[str] = None
    rto: Optional[str] = None
    rpo: Optional[str] = None
    personal_data_processing: Optional[str] = None
    na_fields: Optional[list[str]] = None
    lx_milestones: Optional[list[dict]] = None
    completed_score: Optional[float] = None
    ai_act_meta: Optional[EamAiActMeta] = None
    pii_classification: Optional[str] = None


class EdgeCreate(BaseModel):
    workspace_id: str
    source_id: str
    target_id: str
    edge_type: str
    properties: Optional[dict] = None


class OwnershipCreate(BaseModel):
    workspace_id: str
    node_id: str
    pillar: str  # BUSINESS_OWNER | DATA_OWNER | IT_OWNER | AI_OWNER
    owner_user_id: str
    deputy_user_id: Optional[str] = None
    owning_user_group_id: Optional[str] = None
    signoff_state: Optional[str] = None
    signoff_comment: Optional[str] = None
    valid_until: Optional[str] = None


class NodeOwnerCreate(BaseModel):
    """Body für POST /api/eam/nodes/{node_id}/owners (node_id im Pfad statt Body)."""
    workspace_id: str
    pillar: str  # BUSINESS_OWNER | DATA_OWNER | IT_OWNER | AI_OWNER
    owner_user_id: str
    deputy_user_id: Optional[str] = None
    owning_user_group_id: Optional[str] = None
    signoff_state: Optional[str] = None
    signoff_comment: Optional[str] = None
    valid_until: Optional[str] = None


class QualitySealUpdate(BaseModel):
    rev: int
    lx_state: str  # DRAFT | APPROVED | REJECTED | BROKEN


# Table View (t_9aeca3cf): Gespeicherte Inventory-Views + Export
class SavedViewCreate(BaseModel):
    """Body für POST /api/eam/views — Spalten/Filter/Sort der Tabelle."""
    name: str = Field(min_length=1, max_length=120)
    columns: list[dict] = Field(default_factory=list)
    filters: dict = Field(default_factory=dict)
    sort_state: list[dict] = Field(default_factory=list)


class ViewLoeschenBody(BaseModel):
    workspace_id: str


# Dashboard-Layout (t_78290a91): Drag-&-Drop-Persistenz für das Bento-Grid
class DashboardLayout(BaseModel):
    """Body für PUT /api/eam/dashboards/{key}/layout.

    widgetReihenfolge: Widget-IDs in der aktuellen Anzeigereihenfolge.
    spanGroessen: optionale Widget-ID → Span-Override (Phase 2).
    """
    widgetReihenfolge: list[str] = Field(default_factory=list)
    spanGroessen: dict[str, int] = Field(default_factory=dict)


# =============================================================================
# Hilfsfunktionen
# =============================================================================


async def _set_rls_gucs(conn: asyncpg.Connection, workspace_id: str, user: dict) -> None:
    """RLS-GUCs + search_path pro Request. Muss INNERHALB einer Transaktion
    aufgerufen werden, da SET LOCAL/set_config(..., true) transaktionslokal
    sind und asyncpg autocommit jede Anweisung sonst sofort committet.

    Argon-Fix #2 (99_argon_review.md): EIN atomarer Call der Stored Function
    julyve_enterprise.init_request_context() setzt search_path UND alle
    app.*-GUCs transaktionslokal — statt 5 einzelner set_config-Queries.
    Fallback: kennt die DB die Funktion nicht (UndefinedFunction, z.B. Meta-
    Schema vor dem ersten 0006-Deploy), werden die GUCs wie bisher einzeln
    gesetzt (set_config(..., true) ist ebenfalls transaktionslokal).
    """
    # workspace_id muss valide UUID sein, sonst 400
    try:
        uuid_mod.UUID(workspace_id)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {workspace_id}") from exc

    user_id = user.get("id", "")
    # user_id kann 'user' sein (Dev-Mode) oder UUID
    user_role = user.get("rolle", "viewer")

    # Multi-Tenant Phase 1 (Task 1.6): Schema-Name aus der Workspace-Registry
    # laden (60s-Cache in database.py). Migrierte Workspaces → julyve_ws_{short},
    # nicht-migrierte/Unbekannte → Fallback julyve_enterprise.
    try:
        schema_name = await database.workspace_schema_name(workspace_id)
    except Exception:  # noqa: BLE001 — Registry-Fehler = Shared-Schema-Fallback
        schema_name = database._SHARED_DATA_SCHEMA
    if not database.workspace_schema_gueltig(schema_name):
        schema_name = database._SHARED_DATA_SCHEMA

    # Membership-Rolle überschreibt users.rolle (Task 1.7, Konzept §6.3):
    # admin → org_super_admin, member → domain_architect, viewer → viewer.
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
        except Exception:  # noqa: BLE001 — Mapping-Fehler = users.rolle
            pass

    # ACL-Gruppen: komma-separierte UUID-Liste (leer = keine Einschränkung)
    sub = user.get("subscription") or {}
    acl = sub.get("acl_groups", []) if isinstance(sub, dict) else []
    acl_str = ",".join(a for a in acl if _ist_uuid(a))

    # Argon-Fix #3-Vorbereitung: Agent-Marker (PAT/MCP-Zugriff) am user-Dict;
    # fehlt er, ist es ein menschlicher Browser-Request → false.
    is_agent = bool(user.get("is_agent", False))

    try:
        async with conn.transaction():
            # Innerer Block = Savepoint innerhalb der Request-TX (_eam_conn).
            # 1. Schlagen fehl (0006 noch nicht deployt), wird nur der
            #    Savepoint zurückgerollt — die äußere TX bleibt sauber und
            #    der Fallback unten setzt ganz normal.
            # 2. set_config(..., true) im Savepoint überlebt dessen RELEASE
            #    (PostgreSQL-Semantik: SET LOCAL eines committed Sub-
            #    Transactions gilt bis zum Ende der umgebenden TX) — der
            #    Kontext bleibt also strikt transaktionslokal.
            await conn.execute(
                "SELECT julyve_enterprise.init_request_context("
                "$1::text, $2::uuid, $3::text, $4::text, $5::text, $6::boolean)",
                schema_name, uuid_mod.UUID(workspace_id),
                user_id if _ist_uuid(user_id) else "",
                user_role, acl_str, is_agent,
            )
    except asyncpg.exceptions.UndefinedFunctionError:
        # init_request_context() noch nicht deployt (0006 nicht gelaufen) —
        # klassischer Pfad: 5 einzelne transaktionslokale set_config-Calls.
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


def _gueltiger_ltree_pfad(pfad: str) -> bool:
    """ltree-Pfadsyntax: Labels aus [A-Za-z0-9_], getrennt durch '.' (§4.1)."""
    if not pfad or len(pfad) > 512:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+){0,30}", pfad))


# -----------------------------------------------------------------------------
# RBAC für Node-Delete (t_2a4387b4): Mirror der DB-Policies §6.4/Schicht 2.
#
# Der Pool verbindet als DB-Owner (BYPASSRLS), daher prüft der Endpoint die
# DELETE-Rechte explizit App-Level — passend zu pol_nodes_tenant_delete
# (0001_julyve_enterprise_schema.sql):
#   - Admin-Rollen (org_super_admin, chief_architect) dürfen immer;
#     Workspace-Membership 'admin' → org_super_admin (auth_middleware).
#   - Sonst nur der 4-Säulen-Owner des Knotens (business/data/it/ai owner —
#     pol_nodes_tenant_and_acl_write erlaubtUPDATE dafür; DELETE analog).
# -----------------------------------------------------------------------------
_ADMIN_ROLEN_DELETE = {"org_super_admin", "chief_architect"}
_BENUTZER_ADMIN_ROLEN = {"admin"}  # users.rolle / Membership-Rolle (JWT-Ebene)


def _wirksame_rolle(workspace_id: str, user: dict) -> str:
    """Wirksame Rolle wie _set_rls_gucs: Membership überschreibt users.rolle."""
    for m in (user.get("workspaces") or []):
        if str(m.get("workspace_id", "")) == workspace_id:
            try:
                from ..auth_middleware import rolle_aus_membership
                return rolle_aus_membership(m.get("role"), user.get("rolle", "viewer"))
            except Exception:  # noqa: BLE001 — Mapping-Fehler = users.rolle
                break
    return user.get("rolle", "viewer")


def _darf_node_loeschen(node: dict, workspace_id: str, user: dict) -> bool:
    """Mirror von pol_nodes_tenant_delete + Owner-Spalten der Write-Policy."""
    rolle = _wirksame_rolle(workspace_id, user)
    if rolle in _ADMIN_ROLEN_DELETE or user.get("rolle") in _BENUTZER_ADMIN_ROLEN:
        return True
    # Dev-Mode-User (id='user', rolle='admin') ist oben abgedeckt; für echte
    # User bleibt: Node-Owner-Pfeiler prüfen (§6.4 4-Säulen-Ownership).
    user_id = user.get("id", "")
    if _ist_uuid(user_id) and user_id in {
        node.get("business_owner_id"), node.get("data_owner_id"),
        node.get("it_owner_id"), node.get("ai_owner_id"),
    }:
        return True
    return False


@asynccontextmanager
async def _eam_conn(workspace_id: str, user: dict):
    """Connection mit RLS-TX-Kontext: Pool-Acquire + Transaktion + GUCs.

    t_e6bb502e: Zentraler Lese-Gate — jeder Workspace-Datenzugriff der
    EAM-Router läuft durch _eam_conn und wird VOR dem Öffnen der
    Transaktion auf Membership ODER Tier 'public' geprüft (Dev-Mode
    ausgenommen).
    """
    await _gate_lesezugriff(workspace_id, user)
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "PostgreSQL nicht konfiguriert")
    async with pool.acquire() as conn:
        async with conn.transaction():
            await _set_rls_gucs(conn, workspace_id, user)
            yield conn


# =============================================================================
# MT Phase 4 (t_e65fd7d6): Read-Only-Gate bei canceled/purging (Konzept §9.3
# Punkt 2 — Export bleibt via GET-Endpunkte + /api/eam/export möglich).
# =============================================================================


async def _gate_schreibschutz(workspace_id: str) -> None:
    """403 bei Schreiboperationen auf gesperrten Workspaces (canceled/purging).

    Endpunkt-Gate statt App-Middleware: Präzision (nur echte EAM-Mutationen),
    Test-Freundlichkeit (Dev-Modus ohne JWT bleibt funktionsfähig) und das
    Read-Only-Cache (30s) in database.workspace_readonly_pruefen hält den
    Meta-Overhead bei ~0.
    """
    try:
        gesperrt = await database.workspace_readonly_pruefen(workspace_id)
    except Exception:  # noqa: BLE001 — Gate-Fehler = offen (Fail-open)
        gesperrt = False
    if gesperrt:
        raise HTTPException(
            403,
            "Workspace ist gekündigt (Read-Only-Modus) — Schreiboperationen "
            "blockiert. Datenexport bleibt bis zum Löschdatum möglich.")


# =============================================================================
# v009 Kapitel 04 §4.2/§6.3 + t_e6bb502e: Workspace-Zugriffsgate App-Level.
#
# WARUM App-Level: Der App-Pool verbindet als DB-Superuser — PostgreSQL-RLS
# (FORCE ROW LEVEL SECURITY in jedem Workspace-Schema) greift für
# Superuser-Verbindungen NICHT. Die RLS-Policies sind Defense-in-Depth für
# den Fall, dass der Pool je als unprivilegierter User verbindet; DIESE
# Gates sind die wirksame Enforcement-Schicht der Anwendung.
#
# Bisheriger Zustand (Lücke, 21.12. gefunden): Jeder registrierte User hat
# global role='admin' (users.rolle) und _wirksame_rolle() fällt ohne
# Membership-Zeile auf users.rolle zurück → jeder authentifizierte User
# konnte JEDEM Workspace (auch Public Vorlagen, auch fremde wie bbbbbbbb)
# Knoten schreiben und alle Daten lesen.
#
# Regeln:
#   Lesen:    aktive Membership (beliebige Rolle) ODER Tier 'public'
#             (impliziter Lesezugriff für ALLE, v008 §4.2).
#   Schreiben: Tier public → NUR Membership admin/owner (Plattform-Admin);
#             normale Workspaces → Membership admin/owner/member.
#             Viewer/billing_only/service_account/ohne Membership → 403.
#   Dev-Mode-Fallback-User (id='user', kein UUID) bleibt erlaubt —
#   bestehende Tests und Dev-Zugriffe laufen unverändert weiter.
# =============================================================================

async def _gate_lesezugriff(workspace_id: str, user: dict) -> None:
    """403 wenn der User den Workspace nicht lesen darf.

    v008 §4.2: Tier-'public'-Workspaces sind implizit für alle registrierten
    Nutzer lesbar (stakeholder_viewer-Äquivalent) — OHNE Membership-Zeile.
    Alle anderen Workspaces erfordern eine aktive Membership (Kapitel 15.4:
    status='active', revoked_at IS NULL).
    """
    user_id = str(user.get("id") or "")
    if not _ist_uuid(user_id):
        return  # Dev-Mode-Fallback (id='user') — Tests/Dev bleiben funktional
    try:
        info = await database.workspace_info_holen(workspace_id)
    except Exception:  # noqa: BLE001 — Info-Fehler = nicht-öffentlich behandeln
        info = None
    if info is not None and str(info.get("tier") or "") == "public":
        return
    membership = await database.workspace_membership_holen(workspace_id, user_id)
    if membership is None:
        raise HTTPException(
            403, "Kein Zugriff auf diesen Workspace — keine aktive Membership")


async def _gate_schreibrechte(workspace_id: str, user: dict) -> None:
    """403 wenn der User im Workspace keine Schreibrechte hat.

    v009 §4.2: Der Public Workspace ist für alle lesbar, aber strikt
    read-only — Schreiben exklusiv für Membership admin/owner
    (Plattform-Admins). Normale Workspaces: Schreiben ab Membership-Rolle
    'member' (→ domain_architect, Kapitel 04 §4.3); viewer/billing_only/
    ohne Membership → 403. Das JWT-Rollen-Fallback (users.rolle='admin')
    berechtigt NICHT mehr — nur die Membership-Zeile zählt.
    """
    user_id = str(user.get("id") or "")
    if not _ist_uuid(user_id):
        return  # Dev-Mode-Fallback
    info = await database.workspace_info_holen(workspace_id)
    tier = str((info or {}).get("tier") or "")
    membership = await database.workspace_membership_holen(workspace_id, user_id)
    rolle = str((membership or {}).get("role") or "")
    if tier == "public":
        if rolle not in ("admin", "owner"):
            raise HTTPException(
                403, "Der Public Workspace ist read-only — Schreiben ist "
                     "nur Plattform-Admins (Membership admin/owner) erlaubt")
    elif rolle not in ("admin", "owner", "member"):
        raise HTTPException(
            403, "Keine Schreibrechte in diesem Workspace "
                 "(erforderlich: Membership admin/owner/member)")


def _row_zu_dict(row: asyncpg.Record | None,
                 workspace_id: str | None = None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    # UUID → str, Decimal → float (orjson kann beides nicht nativ),
    # JSON-Strings aus jsonb_object_agg (asyncpg liefert je nach Codec
    # entweder str oder bereits dict — beides normalisieren)
    for k, v in d.items():
        if isinstance(v, uuid_mod.UUID):
            d[k] = str(v)
        elif hasattr(v, "as_tuple"):  # Decimal
            d[k] = float(v)
        elif isinstance(v, str) and v.startswith("{") and k.startswith("by_"):
            # jsonb_object_agg liefert str, wir wollen dict
            try:
                d[k] = json.loads(v)
            except (ValueError, json.JSONDecodeError):
                pass
    # JSONB-Spalten (properties/lx_milestones/ownership_governance) kommen ohne
    # Codec als JSON-String — fuer die API zu dict/list normalisieren (Sprint 2.3).
    for k in ("properties", "lx_milestones", "ownership_governance"):
        v = d.get(k)
        if isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except (ValueError, json.JSONDecodeError):
                pass
        if k == "lx_milestones" and not isinstance(d.get(k), list):
            d[k] = []
        if k in ("properties", "ownership_governance") and not isinstance(d.get(k), dict):
            d[k] = {}
    # MT Phase 4 (t_e65fd7d6): JSON-Envelope-Felder dekodieren (Backend 'config',
    # Tenant-Key aktiv). Ohne workspace_id (Call-Sites ohne Kontext) bleibt ein
    # Envelope als Dict sichtbar — Read-Sites reichen workspace_id nach.
    if workspace_id:
        from .. import crypto as _crypto
        from .. import lifecycle as _lifecycle
        if _crypto.backend_aktiv() == "config":
            for feld in ("properties", "ownership_governance"):
                wert = d.get(feld)
                if isinstance(wert, dict) and _crypto.ENVELOPE_MARKER in wert:
                    d[feld] = _crypto.entpacke_wert(
                        wert, workspace_id, _lifecycle.dek_resolver)
    # Task t_015bc73e: Triage-Meta (Migration 0016) als Dict durchreichen
    # (JSONB-ohne-Codec → str; fehlt ganz → {}).
    if isinstance(d.get("ai_act_meta"), str):
        try:
            d["ai_act_meta"] = json.loads(d["ai_act_meta"])
        except (ValueError, json.JSONDecodeError):
            d["ai_act_meta"] = {}
    if not isinstance(d.get("ai_act_meta"), dict):
        d["ai_act_meta"] = {}
    return d


def _parse_jsonb_strings(d: dict) -> dict:
    """Normalisiert jsonb_object_agg-Felder, die asyncpg als str liefert."""
    for k in ("by_type", "by_layer", "by_quality_seal", "by_owner",
              "by_lifecycle", "by_ai_act_risk"):
        v = d.get(k)
        if isinstance(v, str) and v.startswith("{"):
            try:
                d[k] = json.loads(v)
            except (ValueError, json.JSONDecodeError):
                pass
    return d


async def _fetch_node(
    conn: asyncpg.Connection,
    workspace_id: str,
    node_id: str,
) -> dict | None:
    row = await conn.fetchrow(
        """
        SELECT id, workspace_id, node_type, layer, name, description,
               hierarchy_path, status, lx_state, properties, category,
               na_fields, lx_milestones, completion_score, rev,
               business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
               ownership_governance,
               business_criticality, application_type, kritis_status,
               lx_ai_usage, lx_ai_risk, lx_ai_type,
               rto, rpo, personal_data_processing,
               ai_act_risk, ai_act_status, ai_act_in_scope,
               ai_act_fria_required, ai_act_fria_status,
               ai_act_meta,
               pii_classification,
               created_by, updated_by, created_at, updated_at, deleted_at
          FROM architecture_nodes
         WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
        """,
        workspace_id,
        node_id,
    )
    return _row_zu_dict(row, workspace_id)


# =============================================================================
# GET /api/eam/dashboards/{key} — Bento-Grid Widget-Daten (Sprint 2.1, §9.2)
# =============================================================================

# Vordefinierte Dashboards (LeanIX-Parität): Key → Meta.
PREDEFINED_DASHBOARDS = [
    {
        "id": "ahd-executive",
        "name": "AHD Executive",
        "beschreibung": "Executive-Überblick: Fact Sheets, Quality Seals, Lifecycle-Verteilung, Owner-Abdeckung.",
        "icon": "🏛️",
        "widgets": ["my-todos", "quality-seal-breakdown", "lifecycle-distribution",
                    "report-bc-map", "latest-updates", "quick-links"],
    },
    {
        "id": "gehe-app-dataflow",
        "name": "GEHE Application & Dataflow",
        "beschreibung": "Anwendungslandschaft und Schnittstellen-Flüsse der GEHE-Systemlandschaft.",
        "icon": "🟦",
        "widgets": ["my-todos", "lifecycle-distribution", "report-app-portfolio-time",
                    "latest-updates", "quick-links"],
    },
    {
        "id": "cio-finops",
        "name": "CIO FinOps",
        "beschreibung": "Run Environment: Umgebungen, Provider und IT-Komponenten im FinOps-Blick.",
        "icon": "💰",
        "widgets": ["my-todos", "quality-seal-breakdown", "latest-updates", "quick-links"],
    },
    {
        "id": "eu-ai-act-grc",
        "name": "EU AI Act & GRC",
        "beschreibung": "Compliance: Risikoklassen, Conformity, FRIA, Art 5/6/50, Annex III, Owner-Abdeckung.",
        "icon": "🛡️",
        "widgets": [
            "my-todos", "ai-act-triage-funnel", "ai-act-risk-pyramid",
            "ai-act-risk-heatmap", "ai-act-conformity",
            "ai-act-fria", "ai-act-artikel", "ai-act-owner-coverage",
            "ai-act-owner-gap",
            "quality-seal-breakdown", "lifecycle-distribution", "quick-links",
        ],
    },
    {
        "id": "arch-board-ai-delivery",
        "name": "Architecture Board & AI Delivery",
        "beschreibung": "Architektur-Board-Entscheidungen (ITArchitecture) und KI-Delivery-Status.",
        "icon": "⚖️",
        "widgets": ["my-todos", "lifecycle-distribution", "latest-updates", "quick-links"],
    },
]


@router.get("/dashboards")
async def get_dashboards(
    user: dict = Depends(get_current_user),
) -> dict:
    """Katalog der Dashboards (LeanIX-Parität): predefined + user-defined (Stub)."""
    return {
        "predefined": PREDEFINED_DASHBOARDS,
        "user_defined": [],   # Sprint 2: anlegen/speichern kommt später
        "shared_with_me": [],
    }


# =============================================================================
# Dashboard-Layout Persistenz (t_78290a91) — user_dashboard_prefs (Migration 0014)
#
# PUT /dashboards/{key}/layout  — Widget-Reihenfolge + Span-Größen speichern
# GET /dashboards/{key}/layout  — gespeichertes Layout laden (404 = Default)
#
# Persistenz analog Table-View (0011): Meta-Tabelle + RLS bindet an
# app.current_workspace_id + app.current_user_id — ein User überschreibt
# nie das Layout eines anderen.
# =============================================================================

# Prozess-Cache: Existenz der Prefs-Tabelle (Migration 0014). None = ungeprüft.
_dash_prefs_tabelle_bereit: bool | None = None


async def _dash_prefs_meta_bereit(conn: asyncpg.Connection) -> bool:
    """Existiert die user_dashboard_prefs-Tabelle im Meta-Schema? (gecacht)."""
    global _dash_prefs_tabelle_bereit
    if _dash_prefs_tabelle_bereit is not None:
        return _dash_prefs_tabelle_bereit
    try:
        row = await conn.fetchrow(
            """SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'julyve_enterprise'
                  AND table_name = 'user_dashboard_prefs' LIMIT 1""")
        _dash_prefs_tabelle_bereit = row is not None
    except Exception:  # noqa: BLE001
        _dash_prefs_tabelle_bereit = False
    return _dash_prefs_tabelle_bereit


async def _require_dash_prefs(conn: asyncpg.Connection) -> None:
    """501 wenn die Tabelle fehlt (Migration 0014 nicht gelaufen)."""
    if not await _dash_prefs_meta_bereit(conn):
        raise HTTPException(
            501,
            "Dashboard-Layout nicht verfügbar — Migration 0014 "
            "(user_dashboard_prefs) nicht deployed.")


def _layout_json_bauen(layout: DashboardLayout) -> dict:
    """Client-Payload → layout_json (nur nicht-leere Felder, deduped)."""
    reihenfolge: list[str] = []
    for w in layout.widgetReihenfolge:
        if w and w not in reihenfolge:
            reihenfolge.append(w)
    return {
        "widgetReihenfolge": reihenfolge,
        "spanGroessen": {k: max(1, min(12, int(v)))
                         for k, v in layout.spanGroessen.items() if k},
    }


def _validiere_dashboard_key(key: str) -> dict:
    """Dashboard-Key gegen den Katalog prüfen (404 bei Unbekanntem)."""
    dashboard = next((d for d in PREDEFINED_DASHBOARDS if d["id"] == key), None)
    if dashboard is None:
        raise HTTPException(404, f"Unbekanntes Dashboard: {key}")
    return dashboard


@router.get("/dashboards/{key}/layout")
async def get_dashboard_layout(
    key: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Gespeichertes Widget-Layout des Users für ein Dashboard.

    404 = kein Layout gespeichert → Frontend nutzt Default-Reihenfolge.
    """
    _validiere_dashboard_key(key)
    try:
        uuid_mod.UUID(workspace_id)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {workspace_id}") from exc

    async with _eam_conn(workspace_id, user) as conn:
        await _require_dash_prefs(conn)
        row = await conn.fetchrow(
            """
            SELECT layout_json, updated_at
              FROM user_dashboard_prefs
             WHERE workspace_id = $1 AND dashboard_key = $2
            """,
            workspace_id,
            key,
        )
    if row is None:
        raise HTTPException(404, "Kein Layout gespeichert")
    try:
        layout = json.loads(row["layout_json"]) if isinstance(
            row["layout_json"], str) else (row["layout_json"] or {})
    except (ValueError, json.JSONDecodeError):
        layout = {}
    if not isinstance(layout, dict):
        layout = {}
    return {
        "dashboard_key": key,
        "layout": layout,
        "updated_at": row["updated_at"].isoformat(),
    }


@router.put("/dashboards/{key}/layout")
async def put_dashboard_layout(
    key: str,
    layout: DashboardLayout,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Widget-Reihenfolge + Span-Größen nach Drag & Drop speichern (Upsert)."""
    _validiere_dashboard_key(key)
    try:
        uuid_mod.UUID(workspace_id)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {workspace_id}") from exc
    await _gate_schreibrechte(workspace_id, user)
    layout_json = _layout_json_bauen(layout)
    if not layout_json["widgetReihenfolge"]:
        raise HTTPException(400, "widgetReihenfolge darf nicht leer sein")

    async with _eam_conn(workspace_id, user) as conn:
        await _require_dash_prefs(conn)
        row = await conn.fetchrow(
            """
            INSERT INTO user_dashboard_prefs
                (workspace_id, user_id, dashboard_key, layout_json)
            VALUES ($1, $2, $3, $4::jsonb)
            ON CONFLICT (workspace_id, user_id, dashboard_key)
            DO UPDATE SET layout_json = EXCLUDED.layout_json,
                         updated_at = now()
            RETURNING id, created_at, updated_at
            """,
            workspace_id,
            user.get("id", ""),
            key,
            json.dumps(layout_json),
        )
    return {
        "dashboard_key": key,
        "layout": layout_json,
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "updated": True,
    }


# =============================================================================
# GET /api/eam/ai-act/fields — Feld-Registry + Dashboard-Daten (t_b61098f8)
# =============================================================================


@router.get("/ai-act/fields")
async def get_ai_act_fields(
    user: dict = Depends(get_current_user),
) -> dict:
    """Feld-Registry für den AI-Act-Editor (LeanIX-QA-Parität, ~88 Felder).

    Gruppen + Felder (key, label, typ, werte) — das Frontend rendert daraus
    datengetrieben die Editoren (Dropdown für Enums, Datepicker für Daten,
    Textarea für Freitext).
    """
    return {
        "gruppen": _aiact.FELD_GRUPPEN,
        "felder": _aiact.FELDER,
        "spiegel_spalten": _aiact.SPIEGEL_SPALTEN,
    }


@router.get("/ai-act/dashboard")
async def get_ai_act_dashboard(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """EU AI Act & GRC KPIs: Risiko-Verteilung, Conformity-Progress, FRIA-
    Coverage, Art-5/6/50-Statistiken, Owner-Coverage AI-Act-relevanter Apps.

    Datengetrieben aus architecture_nodes.properties (AI-Act-Felder) —
    keine Mock-Daten.
    """
    async def _produziere() -> dict:
        async with _eam_conn(workspace_id, user) as conn:
            return await _ai_act_kennzahlen(conn, workspace_id)

    stats: dict = {}
    return await eam_cache.cached_json_async(
        workspace_id, "aiact-dashboard", f"{workspace_id}:{user.get('id', '')}",
        _produziere, ttl=eam_cache.TTL_STD, hit_stat=stats)


def _ai_act_risiko_sortierung(verteilung: dict) -> list[dict]:
    """Risiko-Verteilung in kanonische Reihenfolge bringen (prohibited zuerst)."""
    reihenfolge = ["prohibited", "high-risk", "limited-risk", "minimal-risk"]
    farben = {
        "prohibited": "#ef4444", "high-risk": "#f59e0b",
        "limited-risk": "#3b82f6", "minimal-risk": "#22c55e",
    }
    out = [{"risiko": r, "count": verteilung.get(r, 0), "farbe": farben[r]}
           for r in reihenfolge]
    for k, v in verteilung.items():
        if k not in reihenfolge:
            out.append({"risiko": k, "count": v, "farbe": "#9aa0a6"})
    return out


async def _ai_act_kennzahlen(conn: asyncpg.Connection, workspace_id: str) -> dict:
    """AI-Act-Kennzahlen aus architecture_nodes sammeln (t_b61098f8).

    Liest properties (AI-Act-Felder, JSONB — mit Envelope-Dekodierung) plus
    die Spiegel-Spalten (Kern-Felder, Migration 0011) und aggregiert:
    Risiko-Verteilung, Conformity-Status, FRIA-Coverage, Art 5/6/50,
    Annex-III-Treffer, Owner-Coverage AI-Act-relevanter Knoten.
    """
    rows = await conn.fetch(
        """
        SELECT id, node_type, name, lx_state, properties,
               business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
               ai_act_risk, ai_act_status, ai_act_in_scope,
               ai_act_fria_required, ai_act_fria_status
          FROM architecture_nodes
         WHERE workspace_id = $1 AND deleted_at IS NULL
        """,
        workspace_id,
    )

    from .. import crypto as _crypto
    from .. import lifecycle as _lifecycle

    def _props(r) -> dict:
        p = r["properties"]
        if isinstance(p, str):
            try:
                p = json.loads(p)
            except (ValueError, json.JSONDecodeError):
                p = {}
        if not isinstance(p, dict):
            p = {}
        if _crypto.backend_aktiv() == "config" and _crypto.ENVELOPE_MARKER in p:
            try:
                p = _crypto.entpacke_wert(
                    p, workspace_id, _lifecycle.dek_resolver)
            except Exception:  # noqa: BLE001 — Envelope-Lesefehler → leere Props
                return {}
        return p

    def _g(r, key):  # Spiegel-Spalte zuerst, dann JSONB
        spiegel = _aiact.FELDER_NACH_KEY.get(key, {}).get("spalte")
        if spiegel and r[spiegel]:
            return r[spiegel]
        return _props(r).get(key)

    risiko_verteilung: dict[str, int] = {}
    conformity_status: dict[str, int] = {}
    fria_required: dict[str, int] = {}
    art5_verstoesse = art5_gepruefte = 0
    art6_indikatoren = art6_gepruefte = 0
    art50_pflichten = art50_gepruefte = 0
    annexiii_treffer = 0
    # Owner-Coverage: AI-Act-relevante Knoten (Risiko/Status gesetzt oder
    # in-scope) mit mindestens einem der 4 Owner-Pfeiler.
    relevante = relevante_mit_owner = apps_count = 0
    gesamt = len(rows)

    for r in rows:
        p = _props(r)
        risk = _g(r, "lxEuAiActRisk")
        status = _g(r, "lxEuAiActStatus")
        in_scope = _g(r, "lxEuAiActInScope")
        fria_req = _g(r, "lxEuAiActFriaRequired")

        if risk:
            risiko_verteilung[str(risk)] = risiko_verteilung.get(str(risk), 0) + 1
        if status:
            conformity_status[str(status)] = conformity_status.get(str(status), 0) + 1
        if fria_req:
            fria_required[str(fria_req)] = fria_required.get(str(fria_req), 0) + 1

        ai_act_relevant = bool(risk or status or in_scope == "in-scope")
        if ai_act_relevant:
            relevante += 1
            if r["business_owner_id"] or r["data_owner_id"] or \
                    r["it_owner_id"] or r["ai_owner_id"]:
                relevante_mit_owner += 1

        if r["node_type"] == "Application":
            apps_count += 1

        for key, _label in _aiact.ART5_VORBOTE:
            v = p.get(f"lxEuAiAct{key}")
            if v is not None:
                art5_gepruefte += 1
                if v == "yes":
                    art5_verstoesse += 1
        for key, _label in _aiact.ART6_KATEGORIEN:
            v = p.get(f"lxEuAiAct{key}")
            if v is not None:
                art6_gepruefte += 1
                if v == "yes":
                    art6_indikatoren += 1
        for key, _label in _aiact.ART50_PFLICHTEN:
            v = p.get(f"lxEuAiAct{key}")
            if v is not None:
                art50_gepruefte += 1
                if v == "yes":
                    art50_pflichten += 1
        for key, _label in _aiact.ANNEXIII_KATEGORIEN:
            if p.get(f"lxEuAiAct{key}") == "applicable":
                annexiii_treffer += 1

    def _anteil(zaehler: int, nenner: int) -> float:
        return round(zaehler * 100.0 / nenner, 1) if nenner else 0.0

    return {
        "kpis": {
            "gesamt_nodes": gesamt,
            "ai_act_relevant": relevante,
            "apps": apps_count,
            "risiko_gesetzt": sum(risiko_verteilung.values()),
            "art5_verstoesse": art5_verstoesse,
            "art6_indikatoren": art6_indikatoren,
            "art50_pflichten": art50_pflichten,
            "annexiii_treffer": annexiii_treffer,
        },
        "risiko_verteilung": _ai_act_risiko_sortierung(risiko_verteilung),
        "conformity_status": conformity_status,
        "fria_required": fria_required,
        "art5": {"geprueft": art5_gepruefte, "verstoesse": art5_verstoesse},
        "art6": {"geprueft": art6_gepruefte, "indikatoren": art6_indikatoren},
        "art50": {"geprueft": art50_gepruefte, "pflichten": art50_pflichten},
        "annexiii": {"treffer": annexiii_treffer},
        # t_b64a9b23: Apps-Gesamtzahl für den Grauzonen-Balken (Frontend zeigt
        # im Artikel-Widget „Unclassified (Grauzone)" statt „0").
        "artikel_apps": apps_count,
        "owner_coverage": {
            "relevant": relevante,
            "mit_owner": relevante_mit_owner,
            "prozent": _anteil(relevante_mit_owner, relevante),
        },
    }


async def _ai_act_widget_daten(conn: asyncpg.Connection, workspace_id: str) -> dict:
    """Widget-Slices für das Bento-Dashboard `eu-ai-act-grc` (t_b61098f8)."""
    d = await _ai_act_kennzahlen(conn, workspace_id)
    # --- Phase 1 (t_43a1c491): GLOBALE Triage-Zähler + Owner-Gap-Liste ------
    # Der Bento-Scope bleibt per-Workspace (Konzept 11 §5.1), aber der
    # „ungeprüft"-Balken + Owner-Gap Action-Liste sollen die GESAMTE
    # Landschaft zeigen (346 unklassifiziert über alle Workspaces). Zahlen
    # kommen unverändert hardcodiert vom Backend (stats/ai-act-Logik),
    # nicht aus einer Frontend-Berechnung; bei Zähl-Fehlern best-effort
    # weglassen (Bento-Widgets fallen dann auf den alten Stand zurück).
    triage: dict = {}
    owner_gaps: list[dict] = []
    try:
        pool = await database.get_pool()
        if pool is not None:
            schema_rows = await pool.fetch(
                "SELECT nspname FROM pg_namespace "
                "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
                "ORDER BY nspname")
            triage = await _ai_act_stats_global(
                pool, [r["nspname"] for r in schema_rows])
            owner_gaps = triage.get("owner_gaps", [])
    except Exception as e:  # noqa: BLE001 — Phase-1-Zähler best-effort
        logger.warning("AI-Act-Phase-1-Zaehler fehlgeschlagen: %s", e)
    return {
        "ai_act_risk_heatmap": d["risiko_verteilung"],
        "ai_act_conformity": d["conformity_status"],
        "ai_act_fria": d["fria_required"],
        "ai_act_artikel": {
            "art5": d["art5"], "art6": d["art6"],
            "art50": d["art50"], "annexiii": d["annexiii"],
            "apps": d["artikel_apps"],
            # Phase 1 (t_43a1c491): globaler Zähler für den Grauzonen-Balken
            # + Funnel/Pyramide (statt „0 von N" und „0 yes").
            "unclassified": triage.get("unclassified"),
            "classified": triage.get("classified"),
            "total_apps": triage.get("total_apps"),
        },
        "ai_act_owner_coverage": d["owner_coverage"],
        # Phase 1 (t_43a1c491): Triage-Funnel + Risiko-Pyramide (global)
        # + Owner-Gap Action-Liste (Top-50 ohne AI-Owner).
        "ai_act_triage": {
            "total_apps": triage.get("total_apps", 0),
            "classified": triage.get("classified", 0),
            "unclassified": triage.get("unclassified", 0),
            "ai_owner_count": triage.get("ai_owner_count", 0),
            "ai_owner_missing": triage.get("ai_owner_missing", 0),
            "risk_distribution": triage.get("risk_distribution", {}),
        } if triage else None,
        "ai_act_owner_gaps": owner_gaps,
    }


@router.get("/dashboards/{key}/data")
async def get_dashboard_data(
    key: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Widget-Daten für ein Dashboard (Bento-Grid, §9.2).

    Alle Widgets sind datengetrieben aus `architecture_nodes` /
    `node_ownership_assignments` / `architecture_node_revisions` — keine
    Mock-Daten. Unbekannter Key → 404.
    """
    dashboard = next((d for d in PREDEFINED_DASHBOARDS if d["id"] == key), None)
    if dashboard is None:
        raise HTTPException(404, f"Unbekanntes Dashboard: {key}")

    async def _produziere() -> dict:
        async with _eam_conn(workspace_id, user) as conn:

            # ---------- Quality Seal Breakdown ----------
            seal_rows = await conn.fetch(
                """
                SELECT lx_state, count(*) AS cnt
                  FROM architecture_nodes
                 WHERE workspace_id = $1 AND deleted_at IS NULL
                 GROUP BY lx_state ORDER BY count(*) DESC
                """,
                workspace_id,
            )
            seal_breakdown = [{"state": r["lx_state"], "count": r["cnt"]} for r in seal_rows]

            # ---------- Lifecycle-Verteilung (Klasse·Status, §2.2) ----------
            lifecycle_rows = await conn.fetch(
                """
                SELECT node_type, status, count(*) AS cnt
                  FROM architecture_nodes
                 WHERE workspace_id = $1 AND deleted_at IS NULL
                 GROUP BY node_type, status
                """,
                workspace_id,
            )
            # Status → Klasse (identische Zuordnung wie DB-Trigger trg_enforce_lifecycle_rules)
            def _klasse(node_type: str) -> str:
                if node_type in ("RunEnvironment", "Application", "ITComponent", "Interface",
                                 "TechnicalStack", "Provider", "DataObject"):
                    return "A"
                if node_type in ("Objective", "BusinessCapability", "Process", "UserGroup"):
                    return "B"
                if node_type in ("ITArchitecture", "Project", "Projekt"):
                    return "C"
                return "D"

            lifecycle_agg: dict[str, dict] = {}
            for r in lifecycle_rows:
                klasse = _klasse(r["node_type"])
                item = lifecycle_agg.setdefault(klasse, {"klasse": klasse, "count": 0, "states": {}})
                item["count"] += r["cnt"]
                item["states"][r["status"]] = item["states"].get(r["status"], 0) + r["cnt"]
            # Sortierung: Klasse A-D, innerhalb nach count absteigend
            lifecycle_distribution = [
                {"klasse": k, "count": v["count"],
                 "states": dict(sorted(v["states"].items(), key=lambda kv: -kv[1]))}
                for k, v in sorted(lifecycle_agg.items())
            ]

            # ---------- Latest Updates (Business-Events, t_d517b528) ----------
            # Widget zeigt nur EAM-relevante Events: Seal-Änderungen,
            # Owner-Zuweisungen, ADR-Entscheide, L2-Deployments. Quelle:
            # eam_audit_log (Migration 0015, Trigger-gefüllt). Fallback, wenn
            # die Audit-Tabelle noch nicht existiert (0015 nicht gelaufen):
            # Revisionen der LAYER_1/2-Business-Node-Typen — LAYER_0 (RunEnv/
            # DeploymentInstance aus dem Landscape-Import = Container-Noise)
            # ist in beiden Pfaden ausgeschlossen.
            business_events: list[dict] = []
            audit_bereit = await _eam_audit_log_bereit(conn)
            if audit_bereit:
                try:
                    audit_rows = await conn.fetch(
                        """
                        SELECT a.event_domain, a.node_id, a.action, a.user_id,
                               a.details, a.created_at
                          FROM eam_audit_log a
                         WHERE a.workspace_id = $1
                         ORDER BY a.created_at DESC
                         LIMIT 12
                        """,
                        workspace_id,
                    )
                except asyncpg.exceptions.UndefinedTableError:
                    # Race (Tabelle frisch gedroppt, Cache noch True) → Fallback
                    audit_bereit = False
                else:
                    for r in audit_rows:
                        d = r["details"] or {}
                        if isinstance(d, str):
                            try:
                                d = json.loads(d)
                            except (ValueError, json.JSONDecodeError):
                                d = {}
                        business_events.append({
                            "node_id": str(r["node_id"]) if r["node_id"] else None,
                            "name": d.get("node_name", ""),
                            "node_type": d.get("node_type", ""),
                            "event_domain": r["event_domain"],
                            "change_type": r["action"],
                            "changed_by": r["user_id"],
                            "changed_at": r["created_at"].isoformat(),
                        })
                    # B7-Fix: rohe UUIDs (Owner-Actions 'business_owner <uuid>',
                    # changed_by) auf Anzeigenamen auflösen — der Nutzer sieht
                    # "QATest User" statt "143f78e0-…" im Latest-Updates-Widget.
                    _ids = [str(e.get("changed_by") or "") for e in business_events]
                    for e in business_events:
                        _ids += _UUID_RE.findall(str(e.get("change_type") or ""))
                    namen = await _user_anzeigenamen(conn, _ids)
                    if namen:
                        for e in business_events:
                            ct = str(e.get("change_type") or "")
                            if _UUID_RE.search(ct):
                                e["change_type"] = _UUID_RE.sub(
                                    lambda m: namen.get(m.group(0),
                                                        m.group(0)), ct)
                            nb = e.get("changed_by")
                            if nb and str(nb) in namen:
                                e["changed_by_name"] = namen[str(nb)]
            if not audit_bereit:  # Fallback: Revisionen der Business-Node-Typen
                update_rows = await conn.fetch(
                    """
                    SELECT r.node_id, r.change_type, r.changed_at,
                           n.name, n.node_type, n.layer, n.lx_state, n.rev
                      FROM architecture_node_revisions r
                      JOIN architecture_nodes n
                        ON n.workspace_id = $1 AND n.id = r.node_id
                       AND n.deleted_at IS NULL
                     WHERE r.workspace_id = $1
                       AND n.layer IN ('LAYER_1_EAM', 'LAYER_2_EXECUTION')
                       AND r.change_type IN ('INSERT', 'DELETE', 'UPDATE')
                     ORDER BY r.changed_at DESC
                     LIMIT 12
                    """,
                    workspace_id,
                )
                business_events = [
                    {"node_id": str(r["node_id"]), "name": r["name"],
                     "node_type": r["node_type"],
                     "event_domain": "node_revision",
                     "change_type": r["change_type"],
                     "changed_at": r["changed_at"].isoformat()}
                    for r in update_rows
                ]
            latest_updates = business_events

            # ---------- My Todos (Board-Auflagen, Drift-Alerts) ----------
            todo_rows = await conn.fetch(
                """
                SELECT n.id, n.name, n.node_type, n.lx_state, n.status, n.completion_score
                  FROM architecture_nodes n
                 WHERE n.workspace_id = $1 AND n.deleted_at IS NULL
                   AND (
                         n.lx_state = 'BROKEN'
                      OR (n.lx_state IN ('DRAFT') AND n.node_type = 'ITArchitecture')
                   )
                 ORDER BY n.completion_score ASC
                 LIMIT 10
                """,
                workspace_id,
            )
            my_todos = [_row_zu_dict(r, workspace_id) for r in todo_rows]

            # ---------- EU AI Act & GRC (t_b61098f8) ----------
            # Nur für das eu-ai-act-grc-Dashboard: AI-Act-Widget-Daten laden
            # und in die Widget-Antwort mergen (übrige Dashboards unberührt).
            widgets_ai_act: dict = {}
            if key == "eu-ai-act-grc":
                try:
                    ai_act = await _ai_act_widget_daten(conn, workspace_id)
                    widgets_ai_act: dict = ai_act
                except Exception as e:  # noqa: BLE001 — Widgets best-effort
                    logger.warning("AI-Act-Widgets fehlgeschlagen: %s", e)
                    widgets_ai_act = {}

            # ---------- Quick Links ----------
            quick_links: list[dict] = [
                {"label": "Inventory", "icon": "📋", "hash": "#/inventory"},
                {"label": "Reports", "icon": "📈", "hash": "#/reports"},
                {"label": "Diagrams", "icon": "📉", "hash": "#/diagrams"},
                {"label": "To-Dos (More)", "icon": "✅", "hash": "#/more/todos"},
                {"label": "ADR-Register", "icon": "⚖️", "hash": "#/more/decisions"},
                {"label": "Command Palette", "icon": "⌘", "hash": "#cmdk"},
            ]

            # ---------- Kennzahlen (Header-KPIs) ----------
            kpi_row = await conn.fetchrow(
                """
                SELECT count(*) AS total,
                       count(*) FILTER (WHERE lx_state = 'APPROVED') AS seals_approved,
                       count(*) FILTER (WHERE business_owner_id IS NOT NULL
                                          OR data_owner_id IS NOT NULL
                                          OR it_owner_id IS NOT NULL
                                          OR ai_owner_id IS NOT NULL) AS with_owner,
                       -- t_b64a9b23: Apps-Gesamtzahl + Apps ohne AI-Owner
                       -- (Actionable Empty States, Konzept 11 §1: „346 ohne AI-Owner“)
                       count(*) FILTER (WHERE node_type = 'Application') AS apps,
                       count(*) FILTER (WHERE node_type = 'Application'
                                          AND ai_owner_id IS NULL) AS apps_without_ao,
                       -- completion_score ist gemischt skaliert (dev-works: 0-1,
                       -- LeanIX-Import: 0-100) — normalize auf 0-100.
                       avg(CASE WHEN completion_score <= 1
                                THEN completion_score * 100
                                ELSE completion_score END) AS avg_completion
                  FROM architecture_nodes
                 WHERE workspace_id = $1 AND deleted_at IS NULL
                """,
                workspace_id,
            )
            kpis = {
                "total_nodes": kpi_row["total"],
                "seals_approved": kpi_row["seals_approved"],
                "with_owner": kpi_row["with_owner"],
                "owner_coverage": round((kpi_row["with_owner"] / kpi_row["total"]) * 100, 1) if kpi_row["total"] else 0.0,
                "apps": kpi_row["apps"],
                "apps_without_ao": kpi_row["apps_without_ao"],
                # completion_score ist in der DB bereits 0-100 (z.B. 88.0), nicht 0-1
                "avg_completion": round(float(kpi_row["avg_completion"] or 0), 1),
            }

        return {
            "dashboard": dashboard,
            "workspace_id": workspace_id,
            "kpis": kpis,
            "widgets": {
                "my_todos": my_todos,
                "quality_seal_breakdown": seal_breakdown,
                "lifecycle_distribution": lifecycle_distribution,
                "latest_updates": latest_updates,
                "quick_links": quick_links,
                **widgets_ai_act,
            },
        }

    stats: dict = {}
    return await eam_cache.cached_json_async(
        workspace_id, "dashboard", f"{key}:{user.get('id', '')}",
        _produziere, ttl=eam_cache.TTL_STD, hit_stat=stats)


# =============================================================================
# EAM Activity Stream (t_d517b528) — Audit-Log-Erkennung + Stream-Endpoint
# =============================================================================

# Prozess-Cache: Existenz von julyve_enterprise.eam_audit_log (Migration 0015).
# Mit 30s-TTL statt dauerhaft: Deployment-/Drop-Szenarien heilen sich selbst,
# ohne dass die Worker neu starten müssen.
_eam_audit_bereit_cache: bool | None = None
_eam_audit_bereit_ts: float = 0.0
_EAM_AUDIT_CACHE_TTL = 30.0


async def _eam_audit_log_bereit(conn: asyncpg.Connection) -> bool:
    """Existiert die eam_audit_log-Tabelle im Meta-Schema? (Prozess-Cache, 30s).

    Die Tabelle liegt fest in julyve_enterprise (Meta-Schema) — der Aufrufer
    fragt über den qualifizierten Namen unabhängig vom WS-search_path.
    """
    global _eam_audit_bereit_cache, _eam_audit_bereit_ts
    if _eam_audit_bereit_cache is not None \
            and (_time_audit.monotonic() - _eam_audit_bereit_ts) < _EAM_AUDIT_CACHE_TTL:
        return _eam_audit_bereit_cache
    try:
        row = await conn.fetchrow(
            """SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'julyve_enterprise'
                  AND table_name = 'eam_audit_log' LIMIT 1""")
        _eam_audit_bereit_cache = row is not None
        _eam_audit_bereit_ts = _time_audit.monotonic()
    except Exception:  # noqa: BLE001 — Prüf-Fehl = Fallback-Pfad
        _eam_audit_bereit_cache = False
        _eam_audit_bereit_ts = _time_audit.monotonic()
    return _eam_audit_bereit_cache


_EVENT_DOMAINS = {
    "seal_change", "owner_assigned", "adr_decision", "l2_deployment",
}


def _audit_row_zu_event(r: asyncpg.Record) -> dict:
    """Audit-Row → Frontend-Event (Feldnamen wie latest_updates Widget)."""
    d = r["details"] or {}
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except (ValueError, json.JSONDecodeError):
            d = {}
    return {
        "node_id": str(r["node_id"]) if r["node_id"] else None,
        "name": d.get("node_name", ""),
        "node_type": d.get("node_type", ""),
        "event_domain": r["event_domain"],
        "action": r["action"],
        "change_type": r["action"],
        "changed_by": r["user_id"],
        "details": d,
        "changed_at": r["created_at"].isoformat(),
    }


@router.get("/dashboards/{key}/stream")
async def get_dashboard_stream(
    key: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    limit: int = Query(50, ge=1, le=200),
    event_domain: Optional[str] = Query(
        None,
        description="Filter: seal_change | owner_assigned | adr_decision | "
                    "l2_deployment (mehrfach via Komma)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Activity-Stream NUR Business-Events (t_d517b528).

    Quelle: julyve_enterprise.eam_audit_log (Migration 0015 — Trigger schreiben
    Seal-Änderungen, Owner-Zuweisungen, ADR-/Board-Statuswechsel und
    L2-Deployments). Container-/RunEnv-Revisionen tauchen hier bewusst nicht
    auf (LAYER_0-Import-Noise). Ohne Tabelle (0015 nicht gelaufen): gefilterter
    Revision-Fallback auf LAYER_1/2-Knoten (kein Container-Noise).
    """
    dashboard = _validiere_dashboard_key(key)

    domains: list[str] = []
    if event_domain:
        for d in event_domain.split(","):
            d = d.strip()
            if d in _EVENT_DOMAINS:
                domains.append(d)
            else:
                raise HTTPException(400, f"Unbekanntes event_domain: {d}")

    async with _eam_conn(workspace_id, user) as conn:
        try:
            audit_ok = await _eam_audit_log_bereit(conn)
        except Exception:  # noqa: BLE001
            audit_ok = False
        if audit_ok:
            try:
                bedingungen = ["a.workspace_id = $1::uuid"]
                params: list[Any] = [workspace_id]
                if domains:
                    bedingungen.append(
                        f"a.event_domain = ANY(${len(params) + 1}::text[])")
                    params.append(domains)
                rows = await conn.fetch(
                    f"""
                    SELECT a.event_domain, a.node_id, a.action, a.user_id,
                           a.details, a.created_at
                      FROM julyve_enterprise.eam_audit_log a
                     WHERE {' AND '.join(bedingungen)}
                     ORDER BY a.created_at DESC
                     LIMIT {int(limit)}
                    """,
                    *params,
                )
            except asyncpg.exceptions.UndefinedTableError:
                # Race (Tabelle frisch gedroppt, Prozess-Cache noch True) →
                # identischer Fallback wie ohne Audit-Tabelle
                audit_ok = False
            else:
                events = [_audit_row_zu_event(r) for r in rows]
                quelle = "eam_audit_log"
        if not audit_ok:
            # Fallback (0015 fehlt): Revisionen LAYER_1/2 — kein Container-Noise
            rows = await conn.fetch(
                f"""
                SELECT r.node_id, r.change_type, r.changed_at,
                       n.name, n.node_type, n.layer
                  FROM architecture_node_revisions r
                  JOIN architecture_nodes n
                    ON n.workspace_id = $1 AND n.id = r.node_id
                   AND n.deleted_at IS NULL
                 WHERE r.workspace_id = $1
                   AND n.layer IN ('LAYER_1_EAM', 'LAYER_2_EXECUTION')
                 ORDER BY r.changed_at DESC
                 LIMIT {int(limit)}
                """,
                workspace_id,
            )
            events = [
                {"node_id": str(r["node_id"]), "name": r["name"],
                 "node_type": r["node_type"], "event_domain": "node_revision",
                 "action": r["change_type"], "change_type": r["change_type"],
                 "changed_by": None, "details": {},
                 "changed_at": r["changed_at"].isoformat()}
                for r in rows
            ]
            quelle = "revisions_fallback"

    return {
        "dashboard_key": key,
        "dashboard_name": dashboard["name"],
        "workspace_id": workspace_id,
        "quelle": quelle,
        "event_domains": domains or list(_EVENT_DOMAINS),
        "count": len(events),
        "events": events,
    }


# =============================================================================
# GET /api/eam/inventory — paginierte, filterbare Liste
# =============================================================================


@router.get("/inventory")
async def get_inventory(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    type: Optional[str] = Query(None, description="Filter nach node_type"),
    layer: Optional[str] = Query(None, description="Filter nach architecture_layer"),
    status: Optional[str] = Query(None, description="Filter nach lifecycle_state"),
    lx_state: Optional[str] = Query(None, description="Filter nach quality_seal_state"),
    owner: Optional[str] = Query(None, description="Filter nach Owner-UUID"),
    missing_owner: Optional[str] = Query(None, description="t_b64a9b23: Apps ohne Owner-Pfeiler — ao|bo|do|it|any (t_b64a9b23 Dashboard-CTAs)"),
    root_path: Optional[str] = Query(None, description="Sub-Tree-Filter (ltree): hierarchy_path <@ root_path (§4.1 Sprint 1.2)"),
    q: Optional[str] = Query(None, description="Volltext-Suche in Name/Beschreibung (case-insensitive, Table View)", max_length=200),
    ai_act_risk: Optional[str] = Query(None, description="Filter nach AI-Act-Risikoklasse (high-risk / limited-risk / minimal-risk / prohibited)"),
    ai_act_status: Optional[str] = Query(None, description="Filter nach AI-Act-Status (not-started / in-progress / completed / not-applicable)"),
    sort_by: Optional[str] = Query(None, description="Sortier-Spalte: name|node_type|lx_state|status|completion_score|updated_at|created_at"),
    sort_dir: Optional[str] = Query(None, description="Sortierrichtung: asc|desc (default asc)"),
    limit: int = Query(40, ge=1, le=200),
    cursor: Optional[str] = Query(None, description="Keyset-Cursor (id des letzten Elements)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Keyset-paginierte Inventory-Liste mit optionaler Facetten-Aggregation.

    Table View (t_9aeca3cf): + Volltext-Suche (q), + Server-Sortierung
    (sort_by/sort_dir). Sortierung verdraengt die Keyset-Id-Sortierung —
    die Pagination bleibt trotzdem stabil: bei Gleichstand sortiert id als
    Tie-Breaker, der Cursor (id des letzten Elements) bleibt eindeutig.
    """
    async with _eam_conn(workspace_id, user) as conn:

        # WHERE-Bedingungen dynamisch aufbauen
        bedingungen = ["workspace_id = $1", "deleted_at IS NULL"]
        params: list[Any] = [workspace_id]
        p_idx = 2

        if type:
            bedingungen.append(f"node_type = ${p_idx}")
            params.append(type)
            p_idx += 1
        if layer:
            bedingungen.append(f"layer = ${p_idx}")
            params.append(layer)
            p_idx += 1
        if status:
            bedingungen.append(f"status = ${p_idx}")
            params.append(status)
            p_idx += 1
        if lx_state:
            bedingungen.append(f"lx_state = ${p_idx}")
            params.append(lx_state)
            p_idx += 1
        if owner:
            bedingungen.append(
                f"(${p_idx}::uuid = ANY(ARRAY[business_owner_id, data_owner_id, it_owner_id, ai_owner_id]))"
            )
            params.append(owner)
            p_idx += 1
        # t_b64a9b23: Dashboard-CTA-Filter „Apps ohne Owner-Pfeiler X".
        # missing_owner=ao|bo|do|it → Owner-UUID-Filter (Pillar-Spalte IS NULL);
        # missing_owner=any → alle 4 Pfeiler NULL. AND-verknüpft wie der Rest.
        if missing_owner:
            pfeiler = {
                "ao": "ai_owner_id",
                "bo": "business_owner_id",
                "do": "data_owner_id",
                "it": "it_owner_id",
            }.get(missing_owner)
            if pfeiler:
                bedingungen.append(f"{pfeiler} IS NULL")
            elif missing_owner == "any":
                bedingungen.append(
                    "business_owner_id IS NULL AND data_owner_id IS NULL "
                    "AND it_owner_id IS NULL AND ai_owner_id IS NULL"
                )
            else:
                raise HTTPException(
                    400,
                    "Ungültiger missing_owner-Wert: ao|bo|do|it|any",
                )
        # EU AI Act (t_b61098f8): Filter über die Spiegel-Spalten.
        if ai_act_risk:
            bedingungen.append(f"ai_act_risk = ${p_idx}")
            params.append(ai_act_risk)
            p_idx += 1
        if ai_act_status:
            bedingungen.append(f"ai_act_status = ${p_idx}")
            params.append(ai_act_status)
            p_idx += 1
        if q:
            # Volltext-Suche (konzept §20-Muster): ILIKE auf Name + Beschreibung.
            # Platzhalter escapen (User-Eingabe, _/% sind ILIKE-Wildcards).
            such = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            bedingungen.append(
                f"(name ILIKE ${p_idx} OR description ILIKE ${p_idx})"
            )
            params.append(f"%{such}%")
            p_idx += 1
        if root_path:
            if not _gueltiger_ltree_pfad(root_path):
                raise HTTPException(
                    400,
                    "Ungültiger root_path: nur Labels aus [A-Za-z0-9_], getrennt durch '.' "
                    "(ltree-Pfadsyntax, §4.1 Sprint 1.2)",
                )
            bedingungen.append((f"hierarchy_path <@ (${p_idx})::ltree"))
            params.append(root_path)
            p_idx += 1

        # Keyset-Pagination: id > cursor (nach id sortiert)
        if cursor and _ist_uuid(cursor):
            bedingungen.append(f"id > ${p_idx}::uuid")
            params.append(cursor)
            p_idx += 1

        where_clause = " AND ".join(bedingungen)

        # Server-Sortierung (Table View): Whitelist, kein Injektionsvektor.
        _SORT_SPALTEN = {
            "name", "node_type", "lx_state", "status",
            "completion_score", "updated_at", "created_at",
        }
        richtung = "ASC" if (sort_dir or "asc").lower() != "desc" else "DESC"
        if sort_by in _SORT_SPALTEN:
            order_clause = f"ORDER BY {sort_by} {richtung}, id ASC"
        else:
            order_clause = "ORDER BY id ASC"

        # Facetten-Aggregation (für Sidebar) — nur auf gefilterte Menge
        facetten_sql = f"""
            SELECT
                (SELECT jsonb_object_agg(node_type, cnt) FROM (
                    SELECT node_type, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {where_clause}
                     GROUP BY node_type
                ) t) AS by_type,
                (SELECT jsonb_object_agg(layer, cnt) FROM (
                    SELECT layer, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {where_clause}
                     GROUP BY layer
                ) l) AS by_layer,
                (SELECT jsonb_object_agg(lx_state, cnt) FROM (
                    SELECT lx_state, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {where_clause}
                     GROUP BY lx_state
                ) q) AS by_quality_seal,
                (SELECT jsonb_object_agg(ai_act_risk, cnt) FROM (
                    SELECT ai_act_risk, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {where_clause} AND ai_act_risk IS NOT NULL
                     GROUP BY ai_act_risk
                ) a) AS by_ai_act_risk,
                (SELECT count(*) FROM architecture_nodes WHERE {where_clause}) AS total_count
        """
        facetten_row = await conn.fetchrow(facetten_sql, *params)

        # Haupt-Query: keyset-paginiert (id > cursor) mit Server-Sortierung;
        # id bleibt Tie-Breaker, der Cursor bleibt eindeutig.
        items_sql = f"""
            SELECT id, workspace_id, node_type, layer, name, description,
                   hierarchy_path, status, lx_state, properties, category,
                   na_fields, lx_milestones, completion_score, rev,
                   business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
                   ownership_governance,
                   ai_act_risk, ai_act_status, ai_act_in_scope,
                   ai_act_fria_required, ai_act_fria_status,
                   created_at, updated_at
              FROM architecture_nodes
             WHERE {where_clause}
             {order_clause}
             LIMIT ${p_idx}
        """
        params.append(limit + 1)  # +1 für has_more
        rows = await conn.fetch(items_sql, *params)

        has_more = len(rows) > limit
        items = [_row_zu_dict(r, workspace_id) for r in rows[:limit]]
        next_cursor = items[-1]["id"] if items and has_more else None

        return {
            "items": items,
            "count": len(items),
            "has_more": has_more,
            "next_cursor": next_cursor,
            "total_count": facetten_row["total_count"] if facetten_row else 0,
            "facets": _parse_jsonb_strings({
                "by_type": facetten_row["by_type"] if facetten_row else {},
                "by_layer": facetten_row["by_layer"] if facetten_row else {},
                "by_quality_seal": facetten_row["by_quality_seal"] if facetten_row else {},
                "by_ai_act_risk": facetten_row["by_ai_act_risk"] if facetten_row else {},
            }),
        }


# =============================================================================
# Table View (t_9aeca3cf) — CSV-Export der Tabellenansicht
#
# GET /api/eam/inventory/export.csv — exportiert ALLE Knoten des Workspaces
# (kein Limit/Cursor) mit den VOM FRONTEND GEWÄHLTEN Spalten in GEWÄHLTER
# Reihenfolge, mit denselben Filtern wie die Inventory-Liste (type/layer/
# status/lx_state/owner/root_path/q) und optionaler Server-Sortierung.
# Wichtig: Spaltenwahl/-reihenfolge kommt als expliziter `columns`-Param —
# der Export enthält EXAKT die sichtbaren Spalten (Akzeptanzkriterium),
# nicht einfach die Tabellendefinition.
# Registriert VOR /inventory/{node_id} (s.o.) — FastAPI matcht in
# Deklarationsreihenfolge, sonst schluckt der Pfad-Parameter den Request.
# ==============================================================================

import csv as _csv
import datetime as datetime_mod
import io as _io

# Erlaubte Export-/Spalten-Schlüssel (Whitelist — keine Injektion/Leak-Risiken).
_CSV_SPALTEN: dict[str, str] = {
    "name": "Name",
    "node_type": "Type",
    "layer": "Layer",
    "status": "Lifecycle",
    "lx_state": "Quality Seal",
    "completion_score": "Completion",
    "owner_ids": "Owner-IDs",          # B/D/I/A-UUIDs, ;-separiert
    "category": "Category",
    "hierarchy_path": "Hierarchy Path",
    "description": "Description",
    "updated_at": "Updated",
    "created_at": "Created",
    "id": "ID",
}

_CSV_SORTIERBAR = {"name", "node_type", "lx_state", "status",
                   "completion_score", "updated_at", "created_at"}


def _csv_zelle(wert: Any) -> str:
    """Wert csv-sicher machen: None → leer, Zeitstempel → ISO."""
    if wert is None:
        return ""
    if hasattr(wert, "isoformat"):
        return wert.isoformat()
    return str(wert)


@router.get("/inventory/export.csv")
async def get_inventory_export_csv(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    columns: Optional[str] = Query(
        None, description="Komma-separierte Spalten in Anzeigereihenfolge "
        "(aus Whitelist). Default: name,node_type,lx_state,status,completion_score"),
    type: Optional[str] = Query(None),
    layer: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    lx_state: Optional[str] = Query(None),
    owner: Optional[str] = Query(None),
    missing_owner: Optional[str] = Query(None, description="ao|bo|do|it|any — Apps ohne Owner-Pfeiler (t_b64a9b23)"),
    root_path: Optional[str] = Query(None),
    q: Optional[str] = Query(None, max_length=200),
    sort_by: Optional[str] = Query(None),
    sort_dir: Optional[str] = Query(None),
    user: dict = Depends(get_current_user),
) -> Response:
    """Tabellenansicht als CSV-Download mit EXAKT den geforderten Spalten."""
    # 1) Spalten-Normalisierung: Whitelist + Duplikate raus, Reihenfolge bewahrt
    if columns:
        gewaehlt = [c.strip() for c in columns.split(",") if c.strip()]
    else:
        gewaehlt = ["name", "node_type", "lx_state", "status", "completion_score"]
    spalten: list[str] = []
    for c in gewaehlt:
        if c in _CSV_SPALTEN and c not in spalten:
            spalten.append(c)
    if not spalten:
        raise HTTPException(400, "Keine gültigen Spalten angegeben "
                                 f"(erlaubt: {', '.join(_CSV_SPALTEN)})")
    if len(spalten) > 20:
        raise HTTPException(400, "Maximal 20 Spalten pro Export")

    async with _eam_conn(workspace_id, user) as conn:
        # 2) Dieselben WHERE-Bedingungen wie /inventory (AND-kombiniert)
        bedingungen = ["workspace_id = $1", "deleted_at IS NULL"]
        params: list[Any] = [workspace_id]
        p_idx = 2
        if type:
            bedingungen.append(f"node_type = ${p_idx}")
            params.append(type)
            p_idx += 1
        if layer:
            bedingungen.append(f"layer = ${p_idx}")
            params.append(layer)
            p_idx += 1
        if status:
            bedingungen.append(f"status = ${p_idx}")
            params.append(status)
            p_idx += 1
        if lx_state:
            bedingungen.append(f"lx_state = ${p_idx}")
            params.append(lx_state)
            p_idx += 1
        if owner:
            bedingungen.append(
                f"(${p_idx}::uuid = ANY(ARRAY[business_owner_id, data_owner_id, "
                f"it_owner_id, ai_owner_id]))"
            )
            params.append(owner)
            p_idx += 1
        # t_b64a9b23: Gleicher missing_owner-Filter wie /inventory (Konsistenz
        # List↔Export). ao|bo|do|it → Pfeiler-Spalte IS NULL; any → alle 4 NULL.
        if missing_owner:
            _pfeiler = {
                "ao": "ai_owner_id",
                "bo": "business_owner_id",
                "do": "data_owner_id",
                "it": "it_owner_id",
            }.get(missing_owner)
            if _pfeiler:
                bedingungen.append(f"{_pfeiler} IS NULL")
            elif missing_owner == "any":
                bedingungen.append(
                    "business_owner_id IS NULL AND data_owner_id IS NULL "
                    "AND it_owner_id IS NULL AND ai_owner_id IS NULL"
                )
            else:
                raise HTTPException(
                    400,
                    "Ungültiger missing_owner-Wert: ao|bo|do|it|any",
                )
        if q:
            such = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            bedingungen.append(f"(name ILIKE ${p_idx} OR description ILIKE ${p_idx})")
            params.append(f"%{such}%")
            p_idx += 1
        if root_path:
            if not _gueltiger_ltree_pfad(root_path):
                raise HTTPException(
                    400,
                    "Ungültiger root_path: nur Labels aus [A-Za-z0-9_], "
                    "getrennt durch '.' (ltree-Pfadsyntax, §4.1 Sprint 1.2)",
                )
            bedingungen.append("hierarchy_path <@ ($" + str(p_idx) + ")::ltree")
            params.append(root_path)
            p_idx += 1
        where_clause = " AND ".join(bedingungen)

        # 3) Sortierung (Whitelist) oder id-Stabilsortierung
        richtung = "ASC" if (sort_dir or "asc").lower() != "desc" else "DESC"
        if sort_by in _CSV_SORTIERBAR:
            order_clause = f"ORDER BY {sort_by} {richtung}, id ASC"
        else:
            order_clause = "ORDER BY id ASC"

        # 4) Export ohne LIMIT: Audit-Dumps wollen ALLE gefilterten Zeilen.
        rows = await conn.fetch(
            f"""
            SELECT id, node_type, layer, name, description, hierarchy_path,
                   status, lx_state, category, completion_score,
                   business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
                   updated_at, created_at
              FROM architecture_nodes
             WHERE {where_clause}
             {order_clause}
            """,
            *params,
        )

    def _zeile(r: asyncpg.Record) -> dict[str, Any]:
        d = {k: _csv_zelle(r[k]) for k in r.keys()}
        # owner_ids ableiten (B/D/I/A — Reihenfolge fix)
        d["owner_ids"] = ";".join(
            str(r[k]) for k in ("business_owner_id", "data_owner_id",
                                "it_owner_id", "ai_owner_id") if r[k]
        )
        return d

    buf = _io.StringIO()
    writer = _csv.writer(buf, lineterminator="\n")
    # UTF-8-BOM voranstellen — Excel-DE öffnet die Datei damit korrekt (Umlaute).
    buf.write("\ufeff")  # UTF-8-BOM — Excel-DE öffnet Umlaute korrekt
    writer.writerow([_CSV_SPALTEN[c] for c in spalten])
    for r in rows:
        d = _zeile(r)
        writer.writerow([d[c] for c in spalten])

    content = buf.getvalue().encode("utf-8")
    stamp = datetime_mod.datetime.now(datetime_mod.timezone.utc).strftime("%Y%m%d")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
                f'attachment; filename="eam-inventory-export_{stamp}.csv"',
        },
    )


# =============================================================================
# GET /api/eam/inventory/{node_id} — Full View eines Knotens
# =============================================================================


@router.get("/inventory/{node_id}")
async def get_inventory_node(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    # UUID-Validierung: asyncpg wirft DataError (→ 500) bei ungültiger UUID,
    # da die id-Spalte vom Typ UUID ist. Hier validieren und 404 zurückgeben.
    try:
        uuid_mod.UUID(node_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(404, f"Knoten {node_id} nicht gefunden") from exc

    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # Edges (ausgehend + eingehend)
        edges_rows = await conn.fetch(
            """
            SELECT id, source_id, target_id, source_type, target_type,
                   edge_type, properties, created_at
              FROM architecture_edges
             WHERE workspace_id = $1
               AND (source_id = $2 OR target_id = $2)
               AND deleted_at IS NULL
            ORDER BY edge_type, id
            """,
            workspace_id,
            node_id,
        )
        edges = [_row_zu_dict(r, workspace_id) for r in edges_rows]

        # Ownership
        own_rows = await conn.fetch(
            """
            SELECT id, pillar, owner_user_id, deputy_user_id,
                   owning_user_group_id, is_inherited, inherited_from_node_id,
                   signoff_state, signoff_timestamp, signoff_comment,
                   valid_until, assigned_by_user_id, created_at
              FROM node_ownership_assignments
             WHERE workspace_id = $1 AND node_id = $2
            """,
            workspace_id,
            node_id,
        )
        ownerships = [_row_zu_dict(r, workspace_id) for r in own_rows]

        # Revisions (letzte 20)
        rev_rows = await conn.fetch(
            """
            SELECT id, rev, change_type, patch, snapshot, changed_by, changed_at
              FROM architecture_node_revisions
             WHERE workspace_id = $1 AND node_id = $2
             ORDER BY rev DESC
             LIMIT 20
            """,
            workspace_id,
            node_id,
        )
        revisions = []
        for r in rev_rows:
            d = _row_zu_dict(r, workspace_id)
            # Audit-Trail (t_auditrail): patch jsonb kommt ohne Codec als str —
            # für die API zum Array normalisieren (Feld-Diff der Full View).
            if isinstance(d.get("patch"), str):
                try:
                    d["patch"] = json.loads(d["patch"])
                except (ValueError, json.JSONDecodeError):
                    pass
            revisions.append(d)

        return {
            "node": node,
            "edges": edges,
            "ownerships": ownerships,
            "revisions": revisions,
        }


# =============================================================================
# POST /api/eam/nodes — Neuen Knoten anlegen
# =============================================================================


# ==============================================================================
# MT Phase 4 (t_e65fd7d6): Write-Pfad-Envelope - properties/ownership_governance
# werden beim Schreiben pro-Workspace verschluesselt (06_technologie_stack.md §4).
# Backend 'none': Durchlass (Plaintext-Mode, Bestand bis Altdaten-Migration).
# ==============================================================================


async def _feldverpacke_wert(wert: dict, workspace_id: str) -> dict:
    """Write-Pfad: sensibles JSONB-Feld als Envelope verpacken (Backend 'config').

    key_id kommt aus der Tenant-DEK-Registry (gecached via database-
    dek_key_id_holen); ohne aktive key_id (Backend 'none' oder Registry-Loch)
    Plaintext-Durchlass.
    """
    from .. import crypto as _crypto
    if not isinstance(wert, dict) or _crypto.backend_aktiv() != "config":
        return wert
    key_id = await database.dek_key_id_holen(workspace_id)
    if not key_id:
        return wert
    _env = _crypto.verpacke_dict(wert, workspace_id, key_id)
    return _env if _env is not wert else wert


def _pruefe_ai_act_properties(
    properties: dict,
    vorhandene_properties: dict | None = None,
) -> None:
    """AI-Act-Felder in properties validieren (Task t_b61098f8).

    Ungültiger Enum-Wert/Format → HTTP 400 (mit Feldname im Text). Nicht-AI-Act-
    Keys werden ignoriert (bleiben freie Properties).
    """
    fehler = _aiact.validiere_ai_act_properties(
        properties, vorhanden=vorhandene_properties)
    if fehler:
        raise HTTPException(400, "AI-Act-Feld-Validierung: " + "; ".join(fehler))


def _merge_properties_fuer_spiegel(
    neuer_stand: dict,
    alte_properties: dict | None,
) -> dict[str, str | None]:
    """Spiegel-Spalten-Updates für den KOMPLETTEN neuen properties-Stand.

    properties ist beim PATCH ein Voll-Replace — Spiegel-Spalten müssen also
    auch Werte verlieren, deren Key im neuen Stand fehlt. Merge-Logik:
    - Key im neuen Stand  → Wert daraus (oder None bei leer)
    - Key nur im Alt-Stand → None (Feld wurde entfernt)
    """
    updates = _aiact.ai_act_spiegel_updates(neuer_stand)
    alt = alte_properties or {}
    for key in alt:
        if key in _aiact.SPIEGEL_SPALTEN and key not in neuer_stand:
            updates[_aiact.SPIEGEL_SPALTEN[key]] = None
    return updates


def _ai_act_meta_aus_payload(
    meta_model: EamAiActMeta | None,
    alte_meta: dict | None = None,
) -> dict:
    """Triage-Meta-Patch auf den neuen Gesamtstand mergen (Task t_015bc73e).

    Partial-Update: Felder aus dem Payload überschreiben den Alt-Stand;
    weggelassene Felder behalten ihren Alt-Wert (freundlich für das
    Triage-Assistent-UI, das nur geänderte Felder sendet). Explizites
    Zurücksetzen geschieht via null. meta_model=None → Alt-Stand unverändert.
    """
    if meta_model is None:
        return dict(alte_meta or {})
    zusammen = dict(alte_meta or {})
    zusammen.update(meta_model.model_dump(exclude_unset=True))
    return zusammen


@router.post("/nodes", status_code=201)
async def post_node(
    body: NodeCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    await _gate_schreibschutz(body.workspace_id)
    await _gate_schreibrechte(body.workspace_id, user)
    async with _eam_conn(body.workspace_id, user) as conn:

        # Layer/Type-Validierung (zusätzlich zum DB-Constraint)
        layer_map = {
            "LAYER_0_INFRA": ["RunEnvironment"],
            "LAYER_1_EAM": [
                "Objective", "Application", "ITComponent", "Interface",
                "BusinessCapability", "Process", "TechnicalStack", "Provider",
                "DataObject", "ITArchitecture", "UserGroup", "Project",
                "Projekt",  # IPD-Projektdemand (0022)
            ],
            "LAYER_2_EXECUTION": [
                "idee", "attribut", "konzept", "design", "prozess",
                "entscheidungstabelle", "datenmodell", "modul", "code", "test",
            ],
        }
        erlaubte_typen = layer_map.get(body.layer, [])
        if body.node_type not in erlaubte_typen:
            raise HTTPException(
                400,
                f"Layer/Type-Kombination unzulässig: {body.layer} erlaubt {erlaubte_typen}, "
                f"aber nicht {body.node_type}",
            )

        # Lifecycle-Klassen-Default (Sprint 1.4 §2.2): Klasse C (Governance
        # Stage-Gate: ITArchitecture, Project) startet bei BOARD_DRAFT —
        # 'PLAN' wäre ein Klasse-A-Status und würde vom Trigger abgelehnt.
        # Klasse A/D akzeptieren 'PLAN' als Startstatus, daher kein Override.
        klasse_c = {"ITArchitecture", "Project", "Projekt"}
        default_status = "BOARD_DRAFT" if body.node_type in klasse_c else "PLAN"

        # Task t_e90ffc76: pii_classification validieren (400 mit klarer
        # Meldung — der DB-Check aus Migration 0018 bleibt als Backstop).
        pii_wert = body.pii_classification or "none"
        if pii_wert not in PII_KLASSEN:
            raise HTTPException(
                400,
                f"pii_classification ungueltig: {pii_wert!r} — erlaubt: "
                f"{', '.join(PII_KLASSEN)}",
            )

        # EU AI Act (t_b61098f8): AI-Act-Keys in properties validieren.
        neue_props = dict(body.properties or {})
        _pruefe_ai_act_properties(neue_props)

        # Triage-Meta (t_015bc73e): Validierung passiert im EamAiActMeta-
        # Modell (Pydantic), MERGE hier (POST: kein Alt-Stand).
        neue_meta = _ai_act_meta_aus_payload(body.ai_act_meta, None)

        # Spiegel-Spalten aus properties ableiten (Kern-Enums filterbar).
        # Ohne AI-Act-Keys: klassischer 10-Param-INSERT (leerer Spiegel-Teil).
        spiegel = _merge_properties_fuer_spiegel(neue_props, None)
        spiegel_namen = list(spiegel.keys())
        spiegel_sql = ""
        spiegel_werte_sql = ""
        if spiegel_namen:
            spiegel_sql = ",\n                    " + ", ".join(spiegel_namen)
            # VALUES: Spiegel-Platzhalter zwischen $9 (category) und created_by
            spiegel_werte_sql = (
                ", " + ", ".join(f"${10 + i}" for i in range(len(spiegel_namen))))
        # Die 9 LeanIX-Felder kommen HINTER die (dynamischen) Spiegel-Werte.
        # Fix im Zuge von Task t_e90ffc76 (Regression-Probe): war $10-$18
        # fest verdrahtet -> bei nicht-leerem Spiegel waren $19-$21
        # unreferenziert (IndeterminateDatatypeError: "could not determine
        # data type of parameter $19" -> 500 in post_node) UND die
        # LeanIX-Spalten bekamen Spiegel-Werte zugewiesen. Dynamisch:
        # keine Luecken, korrekte Werte.
        leanix_werte_sql = ", ".join(
            f"${10 + len(spiegel_namen) + i}" for i in range(9))
        # created_by/updated_by: Parameter NACH den Spiegel-Werten (Hotfix:
        # ohne Spiegel fehlten hier 2 Expressions → 500 in post_node; mit
        # Spiegel referenzierte das alte ", $10, $10" den ersten Spiegel-Wert).
        # Reihenfolge jetzt: [9 Basis-Params $1-$9, Spiegel-Werte,
        # 9 LeanIX-Felder (dynamisch ab $10+len), ai_act_meta=$<user_idx - 1>,
        # pii_classification=$<user_idx>, created_by=updated_by=<user_idx + 1>].
        # 9 LeanIX-Felder + pii_classification (Task t_e90ffc76) verschieben
        # user_idx um 10 — neue Felder HINTER ai_act_meta, VOR den User-IDs.
        user_idx = 10 + len(spiegel_namen) + 10

        try:
            row = await conn.fetchrow(
                f"""
                INSERT INTO architecture_nodes (
                    workspace_id, node_type, layer, name, description,
                    hierarchy_path, status, properties, category{spiegel_sql},
                    business_criticality, application_type, kritis_status,
                    lx_ai_usage, lx_ai_risk, lx_ai_type,
                    rto, rpo, personal_data_processing,
                    ai_act_meta,
                    pii_classification,
                    created_by, updated_by
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9{spiegel_werte_sql},
                          {leanix_werte_sql},
                          ${user_idx - 1},
                          ${user_idx},
                          ${user_idx + 1}, ${user_idx + 1})
                RETURNING id, workspace_id, node_type, layer, name, description,
                          hierarchy_path, status, lx_state, properties, category,
                          na_fields, lx_milestones, completion_score, rev,
                          business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
                          ownership_governance,
                          business_criticality, application_type, kritis_status,
                          lx_ai_usage, lx_ai_risk, lx_ai_type,
                          rto, rpo, personal_data_processing,
                          ai_act_risk, ai_act_status, ai_act_in_scope,
                          ai_act_fria_required, ai_act_fria_status,
                          ai_act_meta,
                          pii_classification,
                          created_at, updated_at
                """,
                body.workspace_id,
                body.node_type,
                body.layer,
                body.name,
                body.description,
                body.hierarchy_path,
                body.status or default_status,
                json.dumps(await _feldverpacke_wert(
                    neue_props, body.workspace_id)),
                body.category,
                *[spiegel[k] for k in spiegel_namen],
                body.business_criticality,
                body.application_type,
                body.kritis_status,
                body.lx_ai_usage,
                body.lx_ai_risk,
                body.lx_ai_type,
                body.rto,
                body.rpo,
                body.personal_data_processing,
                json.dumps(neue_meta),
                pii_wert,
                user.get("id") if _ist_uuid(user.get("id", "")) else None,
            )
        except asyncpg.exceptions.InsufficientPrivilegeError as exc:
            raise HTTPException(403, "Keine Berechtigung für diesen Workspace") from exc
        except asyncpg.exceptions.RaiseError as exc:
            # Trigger-Fehler (z.B. Quality-Seal-Gate)
            raise HTTPException(400, str(exc)) from exc
        except asyncpg.exceptions.CheckViolationError as exc:
            # Trigger ERRCODE='23514' (check_violation)
            raise HTTPException(400, str(exc)) from exc

        # Sprint 3.3: Cache-Invalidierung (Generation-Counter, O(1)).
        eam_cache.invalidate_workspace(body.workspace_id)

        return _row_zu_dict(row, body.workspace_id)


# =============================================================================
# GET /api/eam/nodes/{node_id} — einzelner Knoten
# =============================================================================


@router.get("/nodes/{node_id}")
async def get_node(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")
        return node


# =============================================================================
# DELETE /api/eam/nodes/{node_id} — Soft-Delete (t_2a4387b4, §2.1 Audit-Pfad)
#
# Setzt deleted_at = NOW() statt physischem DELETE:
#   - revisions-Trigger schreibt die Änderung in die Audit-Historie,
#   - alle Lese-Queries (Inventory/Search/Subtree/Graph) filtern
#     deleted_at IS NULL — das Node verschwindet sofort aus der UI,
#   - Relationships (edges zu/von dem Node) werden mit-soft-gelöscht,
#   - Live-Kinder unter dem hierarchy_path blockieren (409) — der Subtree
#     würde sonst verwaist.
# RBAC: Admin-Rollen ODER 4-Säulen-Owner (Mirror der DB-Policies siehe oben).
# =============================================================================


@router.delete("/nodes/{node_id}")
async def delete_node(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    await _gate_schreibschutz(workspace_id)
    await _gate_schreibrechte(workspace_id, user)
    if not _ist_uuid(node_id):
        raise HTTPException(400, f"Ungültige node_id: {node_id}")
    async with _eam_conn(workspace_id, user) as conn:

        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # RBAC (App-Level-Mirror der RLS-Policies, Pool = BYPASSRLS-Owner)
        if not _darf_node_loeschen(node, workspace_id, user):
            raise HTTPException(
                403,
                "Löschen nur durch Admin oder Owner (Business/Data/IT/AI-Owner)",
            )

        # Guard: live Nachkommen unter dem Pfad → 409 statt Verwaistung.
        pfad = node.get("hierarchy_path")
        if pfad:
            kinder_row = await conn.fetchrow(
                """
                SELECT count(*) AS n
                  FROM architecture_nodes
                 WHERE workspace_id = $1
                   AND deleted_at IS NULL
                   AND hierarchy_path < $2::ltree
                   AND id <> $3::uuid
                """,
                workspace_id,
                pfad,
                uuid_mod.UUID(node_id),
            )
            if kinder_row and int(kinder_row["n"] or 0) > 0:
                raise HTTPException(
                    409,
                    f"Knoten hat {kinder_row['n']} aktive(r) Kind-Knoten — "
                    "erst Kinder löschen oder umziehen",
                )

        user_uuid = user.get("id") if _ist_uuid(user.get("id", "")) else None

        # Soft-Delete des Nodes (bump-rev-Trigger setzt rev/updated_at,
        # Audit-Trigger schreibt die Revision in die Historie).
        row = await conn.fetchrow(
            """
            UPDATE architecture_nodes
               SET deleted_at = NOW(), updated_by = $3::uuid
             WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
             RETURNING id, rev
            """,
            workspace_id,
            uuid_mod.UUID(node_id),
            user_uuid,
        )
        if row is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # Audit-Trail: die Soft-Delete-Revision (Trigger-Typ 'UPDATE', patch
        # bleibt NULL) kenntlich als DELETE machen (t_auditrail).
        await conn.execute(
            """
            UPDATE architecture_node_revisions
               SET change_type = 'DELETE'
             WHERE workspace_id = $1 AND node_id = $2 AND rev = $3
            """,
            workspace_id,
            uuid_mod.UUID(node_id),
            int(row["rev"]),
        )

        # Relationships (edges zu/von dem Node) mit-soft-löschen (§2.1:
        # architecture_edges trägt dieselbe deleted_at-Spalte).
        kanten = await conn.fetch(
            """
            UPDATE architecture_edges
               SET deleted_at = NOW(), updated_at = NOW()
             WHERE workspace_id = $1
               AND (source_id = $2::uuid OR target_id = $2::uuid)
               AND deleted_at IS NULL
             RETURNING id
            """,
            workspace_id,
            uuid_mod.UUID(node_id),
        )

        # Sprint 3.3: Cache-Invalidierung (Generation-Counter, O(1)).
        eam_cache.invalidate_workspace(workspace_id)

        return {
            "geloescht": True,
            "id": node_id,
            "edges_geloescht": len(kanten),
        }


# =============================================================================
# Audit-Trail: Feld-Diff für die Revisions-Historie (patch-Spalte t_auditrail)
#
# Der trg_node_audit-Trigger schreibt jede UPDATE-Revision mit patch=NULL.
# Der app-seitige Feld-Diff (alt → neu pro geändertem Feld, inkl. Säule)
# wird in patch_node gebaut und nach dem UPDATE in die Revision nachgezogen.
# =============================================================================

# Reihenfolge = Display-Reihenfolge im patch-JSON (FullViewPage §10).
_PATCH_SKALAR_FELDER = [
    "name", "description", "category",
    "status", "lx_state",
    "business_criticality", "application_type", "kritis_status",
    "personal_data_processing", "rto", "rpo",
    "lx_ai_usage", "lx_ai_risk", "lx_ai_type",
    "pii_classification",
]

# Feldname → Säule (Business / Data / IT / AI) für die Änderungshistorie.
_FELD_SAEULE: dict[str, str] = {
    "name": "Grunddaten",
    "description": "Grunddaten",
    "category": "Grunddaten",
    "na_fields": "Grunddaten",
    "status": "Lifecycle",
    "lx_state": "Lifecycle",
    "lx_milestones": "Lifecycle",
    "business_criticality": "Business",
    "application_type": "Business",
    "kritis_status": "Business",
    "personal_data_processing": "Data",
    "rto": "IT",
    "rpo": "IT",
    "lx_ai_usage": "AI",
    "lx_ai_risk": "AI",
    "lx_ai_type": "AI",
    "ai_act_meta": "AI",
    "pii_classification": "AI",
}


def _saeule_fuer_feld(feld: str) -> str:
    """Säule für ein Feld inkl. Präfix-Regeln (properties.*, ai_act_meta.*)."""
    if feld in _FELD_SAEULE:
        return _FELD_SAEULE[feld]
    basis = feld.split(".", 1)[0]
    if basis.startswith("business_") or basis.startswith("ownership_"):
        return "Business"
    if basis.startswith("data_"):
        return "Data"
    if basis.startswith("it_"):
        return "IT"
    if basis.startswith("ai_") or basis.startswith("ai_act"):
        return "AI"
    return _FELD_SAEULE.get(basis, "Grunddaten")


def _werte_gleich(alt: Any, neu: Any) -> bool:
    """JSON-normalisierter Vergleich (dicts reihenfolge-insensitiv)."""
    return (json.dumps(alt, sort_keys=True, default=str)
            == json.dumps(neu, sort_keys=True, default=str))


def _diff_wert(wert: Any) -> str:
    """Wert als kompakter String für alt/neu im patch (dict/list → JSON)."""
    if wert is None:
        return ""
    if isinstance(wert, (dict, list)):
        return json.dumps(wert, ensure_ascii=False, default=str)
    return str(wert)


def _dict_felddiff(alt_dict: dict, neu_dict: dict,
                   praefix: str, saeule: str) -> list[dict]:
    """Key-weißer Diff zweier Dicts → patch-Einträge ({feld, saeule, alt, neu})."""
    alt_dict = alt_dict or {}
    neu_dict = neu_dict or {}
    eintraege: list[dict] = []
    for key in sorted(set(alt_dict) | set(neu_dict)):
        a = alt_dict.get(key)
        n = neu_dict.get(key)
        if _werte_gleich(a, n):
            continue
        eintraege.append({
            "feld": f"{praefix}.{key}",
            "saeule": _saeule_fuer_feld(praefix),
            "alt": _diff_wert(a),
            "neu": _diff_wert(n),
        })
    return eintraege


async def _revision_patch_nachziehen(
    conn: asyncpg.Connection,
    workspace_id: str,
    node_id: str,
    revision_rev: int,
    patch_eintraege: list[dict],
) -> None:
    """patch-JSON in die Revision schreiben, die der Audit-Trigger soeben
    eingefügt hat (Trigger schreibt selbst immer patch=NULL, Rev = NEW.rev
    nach dem bump). Kein Insert: die Revision existiert bereits."""
    if not patch_eintraege:
        return
    await conn.execute(
        """
        UPDATE architecture_node_revisions
           SET patch = $3::jsonb
         WHERE workspace_id = $1 AND node_id = $2 AND rev = $4
        """,
        workspace_id,
        uuid_mod.UUID(node_id) if _ist_uuid(node_id) else node_id,
        json.dumps(patch_eintraege, ensure_ascii=False, default=str),
        int(revision_rev),
    )


# =============================================================================
# PATCH /api/eam/nodes/{node_id} — Knoten aktualisieren (Optimistic Concurrency)
# =============================================================================


@router.patch("/nodes/{node_id}")
async def patch_node(
    node_id: str,
    body: NodeUpdate,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    await _gate_schreibschutz(workspace_id)
    await _gate_schreibrechte(workspace_id, user)
    async with _eam_conn(workspace_id, user) as conn:

        # Optimistic Concurrency: rev muss übereinstimmen
        current = await _fetch_node(conn, workspace_id, node_id)
        if current is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")
        if current["rev"] != body.rev:
            raise HTTPException(
                409,
                f"Konflikt: Knoten wurde zwischenzeitlich geändert "
                f"(erwartet rev={body.rev}, aktuell rev={current['rev']})",
            )

        # Task t_e90ffc76: pii_classification validieren (400 mit klarer
        # Meldung — der DB-Check aus Migration 0018 bleibt als Backstop).
        if (body.pii_classification is not None
                and body.pii_classification not in PII_KLASSEN):
            raise HTTPException(
                400,
                f"pii_classification ungueltig: "
                f"{body.pii_classification!r} — erlaubt: "
                f"{', '.join(PII_KLASSEN)}",
            )

        # Felder zusammenbauen (nur gesetzte aktualisieren)
        set_clause: list[str] = []
        params: list[Any] = [workspace_id, node_id]
        p_idx = 3

        if body.name is not None:
            set_clause.append(f"name = ${p_idx}")
            params.append(body.name)
            p_idx += 1
        if body.description is not None:
            set_clause.append(f"description = ${p_idx}")
            params.append(body.description)
            p_idx += 1
        if body.status is not None:
            set_clause.append(f"status = ${p_idx}")
            params.append(body.status)
            p_idx += 1
        if body.lx_state is not None:
            set_clause.append(f"lx_state = ${p_idx}")
            params.append(body.lx_state)
            p_idx += 1
        if body.properties is not None:
            # EU AI Act (t_b61098f8): AI-Act-Keys validieren (gegen Alt-Stand,
            # damit unveränderte Werte nicht neu angemeckert werden).
            _pruefe_ai_act_properties(
                body.properties, (current.get("properties") or {}))
            set_clause.append(f"properties = ${p_idx}")
            params.append(json.dumps(await _feldverpacke_wert(
                body.properties, workspace_id)))
            p_idx += 1
        if body.category is not None:
            set_clause.append(f"category = ${p_idx}")
            params.append(body.category)
            p_idx += 1
        # LeanIX-Parität: neue Felder
        if body.business_criticality is not None:
            set_clause.append(f"business_criticality = ${p_idx}")
            params.append(body.business_criticality)
            p_idx += 1
        if body.application_type is not None:
            set_clause.append(f"application_type = ${p_idx}")
            params.append(body.application_type)
            p_idx += 1
        if body.kritis_status is not None:
            set_clause.append(f"kritis_status = ${p_idx}")
            params.append(body.kritis_status)
            p_idx += 1
        if body.lx_ai_usage is not None:
            set_clause.append(f"lx_ai_usage = ${p_idx}")
            params.append(body.lx_ai_usage)
            p_idx += 1
        if body.lx_ai_risk is not None:
            set_clause.append(f"lx_ai_risk = ${p_idx}")
            params.append(body.lx_ai_risk)
            p_idx += 1
        if body.lx_ai_type is not None:
            set_clause.append(f"lx_ai_type = ${p_idx}")
            params.append(body.lx_ai_type)
            p_idx += 1
        if body.rto is not None:
            set_clause.append(f"rto = ${p_idx}")
            params.append(body.rto)
            p_idx += 1
        if body.rpo is not None:
            set_clause.append(f"rpo = ${p_idx}")
            params.append(body.rpo)
            p_idx += 1
        if body.personal_data_processing is not None:
            set_clause.append(f"personal_data_processing = ${p_idx}")
            params.append(body.personal_data_processing)
            p_idx += 1
        if body.na_fields is not None:
            set_clause.append(f"na_fields = ${p_idx}")
            params.append(body.na_fields)
            p_idx += 1
        if body.lx_milestones is not None:
            set_clause.append(f"lx_milestones = ${p_idx}")
            params.append(json.dumps(body.lx_milestones))
            p_idx += 1
        if body.completed_score is not None:
            set_clause.append(f"completion_score = ${p_idx}")
            params.append(body.completed_score)
            p_idx += 1
        if body.ai_act_meta is not None:
            # Triage-Meta (t_015bc73e): Partial-Update über den Alt-Stand
            # (Alt-Feld behalten, wenn der Payload es weglässt).
            set_clause.append(f"ai_act_meta = ${p_idx}::jsonb")
            params.append(json.dumps(_ai_act_meta_aus_payload(
                body.ai_act_meta, current.get("ai_act_meta"))))
            p_idx += 1
        if body.pii_classification is not None:
            # Task t_e90ffc76: PII-Klassifikation (Validierung s. oben).
            set_clause.append(f"pii_classification = ${p_idx}")
            params.append(body.pii_classification)
            p_idx += 1

        if not set_clause:
            raise HTTPException(400, "Keine Felder zum Aktualisieren angegeben")

        # EU AI Act (t_b61098f8): Spiegel-Spalten nachziehen, wenn properties
        # im Patch waren — JSONB bleibt Single Source of Truth, Spalten sind
        # die filterbare Ableitung (auch Entfernen von Keys → NULL).
        if body.properties is not None:
            spiegel = _merge_properties_fuer_spiegel(
                body.properties, (current.get("properties") or {}))
            for spalte, wert in spiegel.items():
                set_clause.append(f"{spalte} = ${p_idx}")
                params.append(wert)
                p_idx += 1

        # Audit-Trail (t_auditrail): Feld-Diff alt → neu vor dem UPDATE
        # aus `current` (Alter Stand) und `body` (neue Werte) bauen. patch
        # bleibt leer, wenn sich nichts wirklich geändert hat.
        patch_eintraege: list[dict] = []
        for feld in _PATCH_SKALAR_FELDER:
            neu = getattr(body, feld, None)
            if neu is None:
                continue
            alt = current.get(feld)
            if _werte_gleich(alt, neu):
                continue
            patch_eintraege.append({
                "feld": feld,
                "saeule": _saeule_fuer_feld(feld),
                "alt": _diff_wert(alt),
                "neu": _diff_wert(neu),
            })
        if body.properties is not None:
            patch_eintraege += _dict_felddiff(
                current.get("properties") or {}, body.properties,
                "properties", "Grunddaten")
        if body.na_fields is not None and not _werte_gleich(
                current.get("na_fields"), body.na_fields):
            patch_eintraege.append({
                "feld": "na_fields",
                "saeule": "Grunddaten",
                "alt": _diff_wert(current.get("na_fields")),
                "neu": _diff_wert(body.na_fields),
            })
        if body.lx_milestones is not None and not _werte_gleich(
                current.get("lx_milestones"), body.lx_milestones):
            patch_eintraege.append({
                "feld": "lx_milestones",
                "saeule": "Lifecycle",
                "alt": _diff_wert(current.get("lx_milestones")),
                "neu": _diff_wert(body.lx_milestones),
            })
        if body.completed_score is not None and not _werte_gleich(
                current.get("completion_score"), body.completed_score):
            patch_eintraege.append({
                "feld": "completion_score",
                "saeule": "Grunddaten",
                "alt": _diff_wert(current.get("completion_score")),
                "neu": _diff_wert(body.completed_score),
            })
        if body.ai_act_meta is not None:
            # Triage-Meta: Diff gegen den MERGED Stand (_ai_act_meta_aus_payload),
            # da Payload-Felder fehlen dürfen (Alt-Feld bleibt erhalten).
            gemerged = _ai_act_meta_aus_payload(
                body.ai_act_meta, current.get("ai_act_meta"))
            patch_eintraege += _dict_felddiff(
                current.get("ai_act_meta") or {}, gemerged,
                "ai_act_meta", "AI")

        # updated_by immer setzen
        user_uuid = user.get("id") if _ist_uuid(user.get("id", "")) else None
        set_clause.append(f"updated_by = ${p_idx}::uuid")
        params.append(user_uuid)
        p_idx += 1

        sql = f"""
            UPDATE architecture_nodes
               SET {', '.join(set_clause)}
             WHERE workspace_id = $1 AND id = $2
             RETURNING id, workspace_id, node_type, layer, name, description,
                       hierarchy_path, status, lx_state, properties, category,
                       na_fields, lx_milestones, completion_score, rev,
                       business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
                       ownership_governance,
                       ai_act_risk, ai_act_status, ai_act_in_scope,
                       ai_act_fria_required, ai_act_fria_status,
                       ai_act_meta,
                       pii_classification,
                       created_at, updated_at
        """
        try:
            row = await conn.fetchrow(sql, *params)
        except asyncpg.exceptions.RaiseError as exc:
            raise HTTPException(400, str(exc)) from exc
        except asyncpg.exceptions.CheckViolationError as exc:
            # Trigger ERRCODE='23514' (check_violation)
            raise HTTPException(400, str(exc)) from exc

        if row is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # Audit-Trail: Feld-Diff in die Revision des Audit-Triggers
        # nachziehen (Trigger schreibt patch=NULL, rev = NEW.rev nach bump).
        await _revision_patch_nachziehen(
            conn, workspace_id, node_id, row["rev"], patch_eintraege)

        # Sprint 3.3: Cache-Invalidierung (Generation-Counter, O(1)).
        eam_cache.invalidate_workspace(workspace_id)

        return _row_zu_dict(row, workspace_id)


# =============================================================================
# GET /api/eam/nodes/{node_id}/relationships — alle Beziehungen eines Knotens
# =============================================================================


@router.get("/nodes/{node_id}/relationships")
async def get_node_relationships(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    async with _eam_conn(workspace_id, user) as conn:

        # Ausgehend (source = dieser Knoten)
        out_rows = await conn.fetch(
            """
            SELECT e.id, e.edge_type, e.properties,
                   n.id AS target_id, n.node_type AS target_type, n.name AS target_name
              FROM architecture_edges e
              JOIN architecture_nodes n
                ON n.workspace_id = e.workspace_id AND n.id = e.target_id
             WHERE e.workspace_id = $1 AND e.source_id = $2 AND e.deleted_at IS NULL
               AND n.deleted_at IS NULL
             ORDER BY e.edge_type
            """,
            workspace_id,
            node_id,
        )
        outgoing = [_row_zu_dict(r, workspace_id) for r in out_rows]

        # Eingehend (target = dieser Knoten)
        in_rows = await conn.fetch(
            """
            SELECT e.id, e.edge_type, e.properties,
                   n.id AS source_id, n.node_type AS source_type, n.name AS source_name
              FROM architecture_edges e
              JOIN architecture_nodes n
                ON n.workspace_id = e.workspace_id AND n.id = e.source_id
             WHERE e.workspace_id = $1 AND e.target_id = $2 AND e.deleted_at IS NULL
               AND n.deleted_at IS NULL
             ORDER BY e.edge_type
            """,
            workspace_id,
            node_id,
        )
        incoming = [_row_zu_dict(r, workspace_id) for r in in_rows]

        return {
            "node_id": node_id,
            "outgoing": outgoing,
            "incoming": incoming,
        }


# =============================================================================
# GET /api/eam/stats/ai-act — Triage-Zähler über ALLE Workspaces
# (Dashboard Phase 1, Task t_015bc73e; Konzept 11_dashboard_konzept §4.2/§5.1)
# =============================================================================

# Triage-Domänen für risk_distribution (feste Reihenfolge der Ausgabe)
_AI_ACT_META_RISIKO_REIHENFOLGE = [
    "unacceptable", "high", "limited", "minimal", "unclassified"]


@router.get("/stats/ai-act")
async def get_stats_ai_act(
    user: dict = Depends(get_current_user),
) -> dict:
    """Dünner Endpoint: zählt Workspaces + delegiert an _ai_act_stats_global().

    Die eigentliche Zähl-Logik (inkl. Owner-Gap-Liste für das Phase-1-
    Dashboard) liegt dort und wird auch von GET /dashboards/{key}/data
    für das eu-ai-act-grc-Bento verwendet (t_43a1c491).
    """
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "Datenbank nicht verfügbar")
    schema_rows = await pool.fetch(
        "SELECT nspname FROM pg_namespace "
        "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
        "ORDER BY nspname")
    return await _ai_act_stats_global(
        pool, [r["nspname"] for r in schema_rows])


async def _ai_act_stats_global(
    pool, schema_namen: list[str],
) -> dict:
    """AI-Act-Triage-Zähler global (alle Workspaces, alle Data-Schemata).

    Bewusster Scope-Unterschied zu _ai_act_kennzahlen(): Die dortigen
    Triage-Widget-Anzeigen sind per-Workspace (Bento-Grid), diese Zähler
    sind der GLOBALE Triage-Zähler für das Phase-1-Dashboard (ungeprüft-
    Balken) und deduplizieren Migration-Doppelstände über Schemata hinweg:
    Eine (workspace_id, id)-Node-Zeile zählt einmal — die Kopie im migrierten
    ws-Schema verdrängt die enterprise-Kopie (Migration = Wahrheit).
    Liest ai_act_meta (0016) zuerst; risk_class-Ersatz aus der 0011-Spiegel-
    Spalte ai_act_risk, wenn die Triage-Meta risk_class noch nicht trägt
    (LeanIX-Vokabular 'high-risk' → Konzept-Vokabular 'high').
    RLS: Der Pool läuft als DB-Superuser (postgres) — policies greifen hier
    nicht; Ändert das Backend-DB-Roll someday, muss dieser Endpoint auf
    Meta-Ebene (GUC-freie Read-View) umstellen.
    """
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "Datenbank nicht verfügbar")

    schema_rows = await pool.fetch(
        "SELECT nspname FROM pg_namespace "
        "WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%' "
        "ORDER BY nspname")

    app_zeilen: dict[tuple[str, str], asyncpg.Record] = {}
    for schema in schema_namen:
        try:
            rows = await pool.fetch(
                f"""
                SELECT workspace_id::text AS workspace_id, id::text AS id,
                       name AS name,
                       COALESCE(
                           NULLIF(ai_act_meta->>'risk_class', ''),
                           CASE ai_act_risk
                               WHEN 'high-risk'       THEN 'high'
                               WHEN 'limited-risk'    THEN 'limited'
                               WHEN 'minimal-risk'    THEN 'minimal'
                               WHEN 'prohibited'      THEN 'unacceptable'
                               ELSE 'unclassified' END
                       ) AS risk_class,
                       it_owner_id::text AS it_owner_id,
                       ai_owner_id::text AS ai_owner_id
                  FROM {schema}.architecture_nodes
                 WHERE node_type = 'Application' AND deleted_at IS NULL
                """,
            )
        except Exception as e:  # noqa: BLE001 — Schema ohne Tabelle überspringen
            logger.warning("stats/ai-act: Schema %s nicht lesbar: %s",
                           schema, e)
            continue
        for row in rows:
            key = (row["workspace_id"], row["id"])
            vorhanden = app_zeilen.get(key)
            if vorhanden is not None and schema == "julyve_enterprise":
                # ws-Schema-Kopie (migriert) gewinnt über die enterprise-
                # Kopie — ws-Schemata werden erst NACH enterprise iteriert.
                continue
            app_zeilen[key] = row

    total_apps = len(app_zeilen)
    classified = 0
    ai_owner_count = 0
    risk_distribution = {k: 0 for k in _AI_ACT_META_RISIKO_REIHENFOLGE}
    for row in app_zeilen.values():
        risk = row["risk_class"]
        if risk not in risk_distribution:
            # Meta-Wert außerhalb der bekannten Domäne (DB-fremd gesetzt) —
            # robust als unclassified zählen, nicht crashen.
            risk_distribution["unclassified"] += 1
        else:
            risk_distribution[risk] += 1
        if risk and risk != "unclassified":
            classified += 1
        if row["ai_owner_id"]:
            ai_owner_count += 1

    # Owner-Gap-Liste (Dashboard Phase 1, t_43a1c491): Top-Apps ohne AI-Owner
    # als Inline-Aktionsliste im Dashboard — Name, Workspace und IT-Owner-
    # Hinweis (Button „IT-Owner = AI-Owner setzen" greift nur, wenn einer
    # existiert). Kritikalität heuristisch: AI-Owner fehlt + Risiko > minimal
    # zuerst, dann Alphabet. Capped auf 50 (Konzept §5.1 „Top-50").
    def _gap_kritikalitaet(row: asyncpg.Record) -> tuple[int, str]:
        risk = row["risk_class"] or "unclassified"
        prio = {"unacceptable": 0, "high": 1, "limited": 2}.get(risk, 3)
        return (prio, row["name"].lower())

    apps_ohne_ao = sorted(
        (r for r in app_zeilen.values() if not r["ai_owner_id"]),
        key=_gap_kritikalitaet,
    )[:50]
    owner_gaps = [{
        "node_id": r["id"],
        "workspace_id": r["workspace_id"],
        "name": r["name"],
        "risk_class": r["risk_class"] or "unclassified",
        "has_it_owner": bool(r["it_owner_id"]),
    } for r in apps_ohne_ao]

    return {
        "total_apps": total_apps,
        "classified": classified,
        "unclassified": total_apps - classified,
        "ai_owner_count": ai_owner_count,
        "ai_owner_missing": total_apps - ai_owner_count,
        "risk_distribution": risk_distribution,
        "owner_gaps": owner_gaps,
    }


# =============================================================================
# POST /api/eam/edges — Beziehung anlegen
# =============================================================================


@router.post("/edges", status_code=201)
async def post_edge(
    body: EdgeCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    await _gate_schreibschutz(body.workspace_id)
    await _gate_schreibrechte(body.workspace_id, user)
    async with _eam_conn(body.workspace_id, user) as conn:

        # Edge-Type-Whitelist (v007 Phase 1, Konzept §5/A.2.5): edge_type war
        # bisher unvalidierten TEXT — erstmals serverseitige Gültigkeitsmatrix.
        # Enthält die neuen Prozess-Kanten relProcessTo*/relApplicationToProcess.
        if body.edge_type not in _EDGE_TYPE_WHITELIST:
            raise HTTPException(
                400,
                f"Unbekannter edge_type: {body.edge_type!r} — erlaubt sind: "
                + ", ".join(sorted(_EDGE_TYPE_WHITELIST)),
            )

        # Quell- und Zielknoten müssen existieren
        for nid, label in [(body.source_id, "source_id"), (body.target_id, "target_id")]:
            exists = await conn.fetchval(
                "SELECT 1 FROM architecture_nodes WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL",
                body.workspace_id,
                nid,
            )
            if not exists:
                raise HTTPException(404, f"{label} {nid} nicht gefunden")

        try:
            # SAVEPOINT: nach UniqueViolationError ist die Transaktion
            # abgebrochen — Rollback auf den Savepoint macht sie wieder
            # brauchbar, bevor die Wiederbelebung läuft (Phase 2
            # Entlinken/Verlinken-Zyklus).
            await conn.execute("SAVEPOINT edge_insert_sp")
            row = await conn.fetchrow(
                """
                INSERT INTO architecture_edges (
                    workspace_id, source_id, target_id, edge_type, properties
                ) VALUES ($1, $2, $3, $4, $5)
                RETURNING id, workspace_id, source_id, target_id,
                          source_type, target_type, edge_type, properties,
                          created_at, updated_at
                """,
                body.workspace_id,
                body.source_id,
                body.target_id,
                body.edge_type,
                # MT Phase 4 (Review-R1 F3): Edge-Properties identisch zum
                # Node-Write-Pfad verpacken (crypto.py-Spezifikation listet
                # Edge-Properties als Envelope-Feld; Backend 'none' → Durchlass)
                json.dumps(await _feldverpacke_wert(
                    body.properties or {}, body.workspace_id)),
            )
            await conn.execute("RELEASE SAVEPOINT edge_insert_sp")
        except asyncpg.exceptions.UniqueViolationError as exc:
            await conn.execute("ROLLBACK TO SAVEPOINT edge_insert_sp")
            # Phase 2: Soft-deleted Kante (z. B. nach Entlinken) WIEDERBELEBEN —
            # sonst kollidiert der Verlinken/Entlinken-Zyklus mit dem Unique-
            # Constraint (gelöschte Zeile zählt mit) und die Verknüpfung lässt
            # sich nicht wiederherstellen. Nur echte Live-Kollision → 409.
            wiederbelebt = await conn.fetchrow(
                """
                UPDATE architecture_edges
                   SET deleted_at = NULL, updated_at = NOW()
                 WHERE workspace_id = $1 AND source_id = $2 AND target_id = $3
                   AND edge_type = $4 AND deleted_at IS NOT NULL
                RETURNING id, workspace_id, source_id, target_id,
                          source_type, target_type, edge_type, properties,
                          created_at, updated_at
                """,
                body.workspace_id,
                body.source_id,
                body.target_id,
                body.edge_type,
            )
            if wiederbelebt is None:
                raise HTTPException(
                    409, "Beziehung existiert bereits (gleiche Quelle/Ziel/Typ)") from exc
            row = wiederbelebt
        except asyncpg.exceptions.RaiseError as exc:
            raise HTTPException(400, str(exc)) from exc

        # Sprint 3.3: Cache-Invalidierung (Generation-Counter, O(1)).
        eam_cache.invalidate_workspace(body.workspace_id)

        return _row_zu_dict(row, body.workspace_id)


@router.delete("/edges/{edge_id}")
async def delete_edge(
    edge_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Kante soft-löschen (Phase 2: Prozess-Verknüpfungen entlinken).

    Konvention wie DELETE /nodes: deleted_at IS NULL-Filter überall auf dem
    Lesepfad, Soft-Delete setzt deleted_at (+ updated_at). RBAC über RLS im
    _eam_conn-Kontext, identisch zu POST /edges (anlegen ⇒ entfernen erlaubt).
    """
    await _gate_schreibschutz(workspace_id)
    await _gate_schreibrechte(workspace_id, user)
    if not _ist_uuid(edge_id):
        raise HTTPException(400, f"Ungültige edge_id: {edge_id}")
    async with _eam_conn(workspace_id, user) as conn:
        row = await conn.fetchrow(
            """
            UPDATE architecture_edges
               SET deleted_at = NOW(), updated_at = NOW()
             WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
            RETURNING id, edge_type
            """,
            workspace_id,
            uuid_mod.UUID(edge_id),
        )
        if row is None:
            raise HTTPException(404, f"Kante {edge_id} nicht gefunden")
        eam_cache.invalidate_workspace(workspace_id)
        return {
            "geloescht": True,
            "id": str(row["id"]),
            "edge_type": row["edge_type"],
        }


# =============================================================================
# GET /api/eam/facets — aggregierte Filter-Facetten
# =============================================================================


@router.get("/facets")
async def get_facets(
    workspace_id: str = Query(...),
    q: Optional[str] = Query(None, description="Volltext-Suche (Name/Beschreibung) — Facetten widerspiegeln die aktive Suche", max_length=200),
    user: dict = Depends(get_current_user),
) -> dict:
    bedingungen = ["workspace_id = $1", "deleted_at IS NULL"]
    params: list[Any] = [workspace_id]
    if q:
        such = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        bedingungen.append("(name ILIKE $2 OR description ILIKE $2)")
        params.append(f"%{such}%")
    ws_filter = " AND ".join(bedingungen)

    async with _eam_conn(workspace_id, user) as conn:

        # Facetten: Type, Layer, Quality Seal, Owner, Lifecycle — auf der
        # (optional such-gefilterten) Menge, damit die Sidebar-Zahlen zur
        # aktiven Search passen (Table View t_9aeca3cf).
        row = await conn.fetchrow(
            f"""
            SELECT
                (SELECT jsonb_object_agg(node_type, cnt) FROM (
                    SELECT node_type, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {ws_filter}
                     GROUP BY node_type ORDER BY node_type
                ) t) AS by_type,
                (SELECT jsonb_object_agg(layer, cnt) FROM (
                    SELECT layer, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {ws_filter}
                     GROUP BY layer ORDER BY layer
                ) l) AS by_layer,
                (SELECT jsonb_object_agg(lx_state, cnt) FROM (
                    SELECT lx_state, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {ws_filter}
                     GROUP BY lx_state ORDER BY lx_state
                ) q) AS by_quality_seal,
                (SELECT jsonb_object_agg(owner_id, cnt) FROM (
                    SELECT owner_id, count(*) AS cnt
                      FROM architecture_nodes
                     CROSS JOIN LATERAL unnest(ARRAY[business_owner_id, data_owner_id,
                                                     it_owner_id, ai_owner_id]) AS owner_id
                     WHERE {ws_filter}
                       AND owner_id IS NOT NULL
                     GROUP BY owner_id
                ) o) AS by_owner,
                (SELECT jsonb_object_agg(status, cnt) FROM (
                    SELECT status, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {ws_filter}
                     GROUP BY status ORDER BY status
                ) s) AS by_lifecycle,
                (SELECT jsonb_object_agg(ai_act_risk, cnt) FROM (
                    SELECT ai_act_risk, count(*) AS cnt
                      FROM architecture_nodes
                     WHERE {ws_filter} AND ai_act_risk IS NOT NULL
                     GROUP BY ai_act_risk ORDER BY ai_act_risk
                ) a) AS by_ai_act_risk,
                (SELECT count(*) FROM architecture_nodes WHERE {ws_filter}) AS total_count
            """,
            *params,
        )
        by_owner_raw = (
            {str(k): v for k, v in (row["by_owner"] or {}).items()}
            if not isinstance(row["by_owner"], str)
            else json.loads(row["by_owner"]))
        # B7-Fix: Owner-UUIDs zusätzlich als Namens-Map zurückgeben — keys
        # bleiben die UUIDs (Filter-Semantik unverändert), das Frontend zeigt
        # die Namen an (InventorySidebar → by_owner_names).
        owner_namen = await _user_anzeigenamen(conn, by_owner_raw.keys())

        return _parse_jsonb_strings({
            "by_type": row["by_type"] or {},
            "by_layer": row["by_layer"] or {},
            "by_quality_seal": row["by_quality_seal"] or {},
            "by_owner": by_owner_raw,
            "by_owner_names": owner_namen,
            "by_lifecycle": row["by_lifecycle"] or {},
            "by_ai_act_risk": row["by_ai_act_risk"] or {},
            "total_count": row["total_count"],
        })


# =============================================================================
# GET /api/eam/ownerships/{node_id} — 4-Säulen-Ownership
# =============================================================================


@router.get("/ownerships/{node_id}")
async def get_ownerships(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    async with _eam_conn(workspace_id, user) as conn:

        # Node-Info (Fast-Path)
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # Detaillierte Assignments
        rows = await conn.fetch(
            """
            SELECT id, pillar, owner_user_id, deputy_user_id,
                   owning_user_group_id, is_inherited, inherited_from_node_id,
                   signoff_state, signoff_timestamp, signoff_comment,
                   valid_until, assigned_by_user_id, created_at, updated_at
              FROM node_ownership_assignments
             WHERE workspace_id = $1 AND node_id = $2
             ORDER BY pillar
            """,
            workspace_id,
            node_id,
        )
        assignments = [_row_zu_dict(r, workspace_id) for r in rows]

        # B7-Muster (Anzeige statt UUID): Anzeigenamen der zugewiesenen Owner
        # auflösen (Fast-Path-Spalten ∪ Assignment-Owner). Das Full View zeigt
        # Namen statt gekürzter IDs; Fehlversuch liefert leeres Mapping.
        fast_owner_ids = {
            node.get("business_owner_id"),
            node.get("data_owner_id"),
            node.get("it_owner_id"),
            node.get("ai_owner_id"),
        }
        assign_owner_ids = {a.get("owner_user_id") for a in assignments}
        owner_names = await _user_anzeigenamen(
            conn, {str(i) for i in (fast_owner_ids | assign_owner_ids) if i})

        # FullViewPage-Edit-Modus: wählbare Owner (User-Select) = Workspace-
        # Members ∪ alle User, die im Workspace einen Pillar besitzen
        # (Assignments + Fast-Path-Spalten). Namen via B7-Muster, Fallback
        # kurze UUID.
        try:
            member_rows = await database.workspace_members_auflisten(
                workspace_id, limit=200)
        except Exception:  # noqa: BLE001 — Options-Feature darf nie 500n
            member_rows = []
        zeilen = await conn.fetch(
            """
            SELECT owner FROM (
                SELECT owner_user_id AS owner
                  FROM node_ownership_assignments
                 WHERE workspace_id = $1
                UNION
                SELECT business_owner_id AS owner FROM architecture_nodes
                 WHERE workspace_id = $1
                UNION
                SELECT data_owner_id AS owner FROM architecture_nodes
                 WHERE workspace_id = $1
                UNION
                SELECT it_owner_id AS owner FROM architecture_nodes
                 WHERE workspace_id = $1
                UNION
                SELECT ai_owner_id AS owner FROM architecture_nodes
                 WHERE workspace_id = $1
            ) t
             WHERE owner IS NOT NULL
            """,
            workspace_id,
        )
        member_ids = {
            str(m.get("user_id")) for m in member_rows if m.get("user_id")}
        owner_pool_ids = {str(z["owner"]) for z in zeilen if z["owner"]}
        # Instanz-User als Basispool: verliert ein User seine letzte Ownership,
        # bleibt er dennoch wählbar (kleine Instanz — Owner-Auswahl darf das
        # Nutzer-Verzeichnis sehen; Schreiben bleibt durch RLS geregelt).
        try:
            user_rows = await conn.fetch(
                f"SELECT id::text AS uid FROM {_USERS_TABLE_REF} LIMIT 500")
        except Exception:  # noqa: BLE001 — Options-Feature darf nie 500n
            user_rows = []
        user_pool_ids = {str(r["uid"]) for r in user_rows if r["uid"]}
        alle_option_ids = {
            i for i in (member_ids | owner_pool_ids | user_pool_ids)
            if _ist_uuid(i)}
        option_namen = await _user_anzeigenamen(conn, alle_option_ids)
        # Reihenfolge: Members zuerst, dann Owner, dann der Rest (jeweils
        # alphabetisch nach Anzeigename bzw. UUID).
        leg1 = sorted(member_ids & alle_option_ids)
        leg2 = sorted((owner_pool_ids & alle_option_ids) - member_ids)
        leg3 = sorted(
            (user_pool_ids & alle_option_ids) - member_ids - owner_pool_ids)
        member_optionen = [
            {"id": uid, "name": option_namen.get(uid) or uid[:8]} for uid in leg1]
        weiter_optionen = [
            {"id": uid, "name": option_namen.get(uid) or uid[:8]} for uid in leg2 + leg3]

        return {
            "node_id": node_id,
            "fast_path": {
                "business_owner_id": node.get("business_owner_id"),
                "data_owner_id": node.get("data_owner_id"),
                "it_owner_id": node.get("it_owner_id"),
                "ai_owner_id": node.get("ai_owner_id"),
                "ownership_governance": node.get("ownership_governance"),
            },
            "assignments": assignments,
            # B7-Muster: Owner-UUID → Anzeigename (View-Modus) + wählbare
            # Owner (Edit-Modus, User-Select).
            "owner_names": owner_names,
            "owner_options": member_optionen + weiter_optionen,
        }


# =============================================================================
# POST /api/eam/ownerships — Owner zuweisen (RACI-Sync via Trigger)
# =============================================================================


@router.post("/ownerships", status_code=201)
async def post_ownership(
    body: OwnershipCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    erlaubte_pillars = {"BUSINESS_OWNER", "DATA_OWNER", "IT_OWNER", "AI_OWNER"}
    if body.pillar not in erlaubte_pillars:
        raise HTTPException(400, f"Ungültiger pillar: {body.pillar}. Erlaubt: {erlaubte_pillars}")

    await _gate_schreibschutz(body.workspace_id)
    await _gate_schreibrechte(body.workspace_id, user)
    async with _eam_conn(body.workspace_id, user) as conn:
        # Node muss existieren
        exists = await conn.fetchval(
            "SELECT 1 FROM architecture_nodes WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL",
            body.workspace_id,
            body.node_id,
        )
        if not exists:
            raise HTTPException(404, f"Knoten {body.node_id} nicht gefunden")

        # Upsert-Vorgänger: ist der Pillar bereits besetzt und wechselt
        # der Owner, wandert die ACCOUNTABLE-Subscription sonst als
        # Residuum beim alten Owner zurück (DELETE-Branch des Triggers
        # greift bei UPDATE nicht). Vorgänger-Subscription sauber löschen.
        alter_owner = await conn.fetchval(
            """
            SELECT owner_user_id
              FROM node_ownership_assignments
             WHERE workspace_id::text = $1
               AND node_id = $2
               AND pillar::text = $3
            """,
            body.workspace_id,
            body.node_id,
            body.pillar,
        )
        if alter_owner is not None and str(alter_owner) != body.owner_user_id:
            await conn.execute(
                """
                DELETE FROM node_subscriptions
                 WHERE workspace_id::text = $1
                   AND node_id = $2
                   AND user_id::text = $3
                   AND raci_role = 'ACCOUNTABLE'
                   AND custom_role_detail::text = $4
                """,
                body.workspace_id,
                body.node_id,
                str(alter_owner),
                body.pillar,
            )

        try:
            # ON CONFLICT (uq_node_pillar_per_workspace): erneutes Zuweisen
            # eines besetzten Pillars ersetzt den Owner (Upsert) — der
            # RACI-Sync-Trigger feuert auch bei UPDATE (Fast-Path-Spalten +
            # Governance-Patch + Subscription-Upsert). Vorher 409 auf
            # UniqueViolationError, was jede Owner-Änderung unmöglich machte.
            row = await conn.fetchrow(
                """
                INSERT INTO node_ownership_assignments (
                    workspace_id, node_id, pillar, owner_user_id, deputy_user_id,
                    owning_user_group_id, signoff_state, signoff_comment, valid_until,
                    assigned_by_user_id
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                ON CONFLICT (workspace_id, node_id, pillar) DO UPDATE SET
                    owner_user_id = EXCLUDED.owner_user_id,
                    deputy_user_id = EXCLUDED.deputy_user_id,
                    owning_user_group_id = EXCLUDED.owning_user_group_id,
                    signoff_state = EXCLUDED.signoff_state,
                    signoff_comment = EXCLUDED.signoff_comment,
                    valid_until = EXCLUDED.valid_until,
                    assigned_by_user_id = EXCLUDED.assigned_by_user_id,
                    is_inherited = FALSE,
                    updated_at = NOW()
                RETURNING id, workspace_id, node_id, pillar, owner_user_id,
                          deputy_user_id, owning_user_group_id, is_inherited,
                          inherited_from_node_id, signoff_state, signoff_timestamp,
                          signoff_comment, valid_until, assigned_by_user_id,
                          created_at
                """,
                body.workspace_id,
                body.node_id,
                body.pillar,
                body.owner_user_id,
                body.deputy_user_id,
                body.owning_user_group_id,
                body.signoff_state or "PENDING",
                body.signoff_comment,
                body.valid_until,
                user.get("id") if _ist_uuid(user.get("id", "")) else None,
            )
        except asyncpg.exceptions.RaiseError as exc:
            raise HTTPException(400, str(exc)) from exc
        except asyncpg.exceptions.CheckViolationError as exc:
            raise HTTPException(400, str(exc)) from exc

        # Sprint 3.3: Cache-Invalidierung (Generation-Counter, O(1)).
        eam_cache.invalidate_workspace(body.workspace_id)

        return _row_zu_dict(row, body.workspace_id)


# =============================================================================
# POST /api/eam/nodes/{node_id}/owners — Owner-Zuweisung im Pfad-Stil
# (Sprint 1.3 §6.4: delegiert auf die pillar-validierte /ownerships-Logik)
# =============================================================================


@router.post("/nodes/{node_id}/owners", status_code=201)
async def post_node_owner(
    node_id: str,
    body: NodeOwnerCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    """Pillar-Zuweisung für einen Knoten im Pfad-Stil (`POST /api/eam/nodes/{id}/owners`).

    Delegiert an die bestehende `/ownerships`-Logik (pillar-Whitelist, Existenz-
    prüfung, RACI-Sync via Trigger) — node_id kommt aus dem Pfad.
    """
    delegiert = OwnershipCreate(
        workspace_id=body.workspace_id,
        node_id=node_id,
        pillar=body.pillar,
        owner_user_id=body.owner_user_id,
        deputy_user_id=body.deputy_user_id,
        owning_user_group_id=body.owning_user_group_id,
        signoff_state=body.signoff_state,
        signoff_comment=body.signoff_comment,
        valid_until=body.valid_until,
    )
    return await post_ownership(delegiert, user)


# =============================================================================
# GET /api/eam/quality-seal/{node_id} — Quality Seal Status + Completion Score
# =============================================================================


@router.get("/quality-seal/{node_id}")
async def get_quality_seal(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        return {
            "node_id": node_id,
            "lx_state": node["lx_state"],
            "completion_score": node["completion_score"],
            "na_fields": node["na_fields"],
            "business_owner_id": node["business_owner_id"],
            "it_owner_id": node["it_owner_id"],
            "data_owner_id": node["data_owner_id"],
            "ai_owner_id": node["ai_owner_id"],
        }


# =============================================================================
# PATCH /api/eam/quality-seal/{node_id} — Quality Seal setzen (Trigger-Validierung)
# =============================================================================


@router.patch("/quality-seal/{node_id}")
async def patch_quality_seal(
    node_id: str,
    body: QualitySealUpdate,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    await _gate_schreibschutz(workspace_id)
    await _gate_schreibrechte(workspace_id, user)
    async with _eam_conn(workspace_id, user) as conn:

        current = await _fetch_node(conn, workspace_id, node_id)
        if current is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")
        if current["rev"] != body.rev:
            raise HTTPException(
                409,
                f"Konflikt: erwartet rev={body.rev}, aktuell rev={current['rev']}",
            )

        user_uuid = user.get("id") if _ist_uuid(user.get("id", "")) else None

        try:
            row = await conn.fetchrow(
                """
                UPDATE architecture_nodes
                   SET lx_state = $3, updated_by = $4::uuid
                 WHERE workspace_id = $1 AND id = $2
                 RETURNING id, lx_state, rev
                """,
                workspace_id,
                node_id,
                body.lx_state,
                user_uuid,
            )
        except asyncpg.exceptions.RaiseError as exc:
            # Trigger-Fehler (z.B. Pflicht-Owner fehlt)
            raise HTTPException(400, str(exc)) from exc
        except asyncpg.exceptions.CheckViolationError as exc:
            # Trigger nutzt ERRCODE='23514' (check_violation) — ebenfalls 400
            raise HTTPException(400, str(exc)) from exc

        if row is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # Sprint 3.3: Cache-Invalidierung (Generation-Counter, O(1)).
        eam_cache.invalidate_workspace(workspace_id)

        return _row_zu_dict(row, workspace_id)


# =============================================================================
# GET /api/eam/search?q=... — Volltext-Suche über alle Knoten
# =============================================================================


@router.get("/search")
async def get_search(
    workspace_id: str = Query(...),
    q: str = Query(..., min_length=2, description="Suchbegriff (mind. 2 Zeichen)"),
    limit: int = Query(10, ge=1, le=100, description="Type-Ahead-Dropdown (v005 Sprint 5): default 10"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Volltext- + Fuzzy-Suche ueber alle Knoten (v005 Sprint 5: Global Search Bar).

    - pg_trgm similarity() fuer Tippfehler-Toleranz ("s4han" findet "SAP S/4HANA").
      GIN trgm-Indizes (Migration 0005) beschleunigen LIKE + %-Operator.
    - Ranking: name-exact-match-first → Hierarchie top-down (nlevel, Ebene 0
      Run Environment vor Ebene 1 EAM vor Ebene 2 KI-Execution) → similarity
      absteigend → Name alphabetisch.
    - Response um hierarchy_path + nlevel()-Tiefe + similarity_score erweitert,
      damit das Frontend ohne Zusatz-Request nach Layer sortieren/labeln kann.
    """
    async with _eam_conn(workspace_id, user) as conn:
        suchbegriff = f"%{q}%"
        suchbegriff_lower = q.lower()
        # Fuzzy-Schwelle unter dem pg_trgm-Default (0.3): type-ahead soll Tipp-
        # fehler finden, ohne jede fluechtige Aehnlichkeit als Treffer zu werten.
        # set_config(..., true) = transaktionslokal (TX aus _eam_conn).
        await conn.execute(
            "SELECT set_config('pg_trgm.similarity_threshold', '0.25', true)")
        rows = await conn.fetch(
            """
            SELECT id, workspace_id, node_type, layer, name, description,
                   status, lx_state, completion_score, rev,
                   business_owner_id, it_owner_id, hierarchy_path,
                   greatest(
                       similarity(lower(name), $2),
                       COALESCE(similarity(lower(description), $2), 0)
                   ) AS similarity_score,
                   CASE WHEN hierarchy_path IS NULL THEN NULL
                        ELSE nlevel(hierarchy_path) END AS pfad_tiefe
              FROM architecture_nodes
             WHERE workspace_id = $1
               AND deleted_at IS NULL
               AND (
                   lower(name) LIKE lower($3)
                   OR lower(description) LIKE lower($3)
                   OR lower(name) % $2
                   OR lower(description) % $2
               )
             ORDER BY
                   CASE WHEN lower(name) = $2 THEN 0
                        WHEN lower(name) LIKE lower($2) || '%' THEN 1
                        ELSE 2 END,
                   pfad_tiefe ASC NULLS LAST,
                   similarity_score DESC,
                   name
             LIMIT $4
            """,
            workspace_id,
            suchbegriff_lower,
            suchbegriff,
            limit,
        )
        items = [_row_zu_dict(r, workspace_id) for r in rows]
        return {"query": q, "count": len(items), "items": items}


# =============================================================================
# GET /api/eam/subtree/{node_id} — Sub-Tree via ltree (Sprint 1.2, §4.1)
# =============================================================================


@router.get("/subtree/{node_id}")
async def get_subtree(
    node_id: str,
    workspace_id: str = Query(...),
    type: Optional[str] = Query(None, description="Optional: nur diesen node_type im Teilbaum"),
    limit: int = Query(200, ge=1, le=1000),
    user: dict = Depends(get_current_user),
) -> dict:
    """Sub-Tree des Knotens via `hierarchy_path <@` (ltree GiST, §4.1 Sprint 1.2).

    Der Knoten selbst muss einen hierarchy_path haben; alle Nachkommen (Pfad
    beginnt mit dem Pfad des Knotens) werden effizient über den GiST-Index
    `idx_nodes_path_gist` gefunden.
    """
    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")
        if not node.get("hierarchy_path"):
            raise HTTPException(409, f"Knoten {node_id} hat keinen hierarchy_path (ltree)")

        # ---- Rust-Schnellpfad (julyve_ltree, Task t_7327cf07) ----------------
        # Alle hierarchy_paths des Workspace laden, Menge der betroffenen IDs
        # in Rust bestimmen (<@-Semantik inkl. Root); die Detail-Attribute und
        # die SQL-ORDER-BY-hierarchy_path/LIMIT-Semantik bleiben im SQL.
        if ltree_engine is not None and ltree_engine.ENGINE == "rust":
            pfad_zeilen = await conn.fetch(
                "SELECT id::text, hierarchy_path::text"
                "  FROM architecture_nodes"
                " WHERE workspace_id = $1 AND deleted_at IS NULL",
                workspace_id,
            )
            pfad_liste: list[str] = []
            id_liste: list[str] = []
            for r in pfad_zeilen:
                id_liste.append(str(r["id"]))
                pfad_liste.append(str(r["hierarchy_path"]))
            cache_key = (
                f"{workspace_id}:r{eam_cache.revision(str(workspace_id))}"
            )
            erg = ltree_engine.subtree_indices(
                pfad_liste, node["hierarchy_path"], cache_key=cache_key
            )
            betroffene: list[str] = []
            for idx in erg.get("indices") or []:
                if 0 <= idx < len(id_liste):
                    betroffene.append(id_liste[idx])
            if type:
                type_zeilen = await conn.fetch(
                    "SELECT id::text FROM architecture_nodes"
                    " WHERE workspace_id = $1 AND deleted_at IS NULL"
                    "   AND node_type = $2",
                    workspace_id, type,
                )
                typ_filter = {str(r["id"]) for r in type_zeilen}
                betroffene = [i for i in betroffene if i in typ_filter]
            if not betroffene:
                return {
                    "node_id": node_id,
                    "root_path": node.get("hierarchy_path"),
                    "count": 0,
                    "items": [],
                    "engine": "rust",
                    "cached": erg.get("cached", False),
                }
            rows = await conn.fetch(
                f"""
                SELECT id, node_type, layer, name, description, status, lx_state,
                       hierarchy_path, nlevel(hierarchy_path) AS pfad_tiefe
                  FROM architecture_nodes
                 WHERE workspace_id = $1 AND deleted_at IS NULL
                   AND id = ANY($2::uuid[])
                 ORDER BY hierarchy_path
                 LIMIT $3
                """,
                workspace_id, betroffene, limit,
            )
            items = [_row_zu_dict(r, workspace_id) for r in rows]
            return {
                "node_id": node_id,
                "root_path": node.get("hierarchy_path"),
                "count": len(items),
                "items": items,
                "engine": "rust",
                "cached": bool(erg.get("cached", False)),
            }

        # ---- SQL-Fallback (ltree GiST) ---------------------------------------
        bedingungen = [
            "workspace_id = $1",
            "deleted_at IS NULL",
            "hierarchy_path <@ ($2)::ltree",
        ]
        params: list[Any] = [workspace_id, node["hierarchy_path"]]
        if type:
            params.append(type)
            bedingungen.append(f"node_type = ${len(params)}")

        # LIMIT-Platzhalter ergeben sich aus der Zahl der gebundenen Parameter
        params.append(limit)
        limit_ph = f"${len(params)}"

        rows = await conn.fetch(
            f"""
            SELECT id, node_type, layer, name, description, status, lx_state,
                   hierarchy_path, nlevel(hierarchy_path) AS pfad_tiefe
              FROM architecture_nodes
             WHERE {' AND '.join(bedingungen)}
             ORDER BY hierarchy_path
             LIMIT {limit_ph}
            """,
            *params,
        )
        items = [_row_zu_dict(r, workspace_id) for r in rows]
        return {
            "node_id": node_id,
            "root_path": node.get("hierarchy_path"),
            "count": len(items),
            "items": items,
        }


# =============================================================================
# GET /api/eam/graph/{node_id} — Blast-Radius / Nachbarschafts-Graph (Sprint 3.2)
# =============================================================================


@router.get("/graph/{node_id}")
async def get_graph(
    node_id: str,
    workspace_id: str = Query(...),
    depth: int = Query(2, ge=1, le=6, description="Traversal-Tiefe (1 = direkte Nachbarn)"),
    direction: str = Query("both", description="out | in | both"),
    limit: int = Query(500, ge=1, le=5000, description="Max. Knoten im Ergebnis"),
    user: dict = Depends(get_current_user),
) -> dict:
    """BFS-Traversierung von `node_id` aus über `architecture_edges`.

    Liefert nodes + edges für AntV G6 / React Flow. Die Tiefe ist bewusst
    klein gehalten (Default 2, max 6), damit die Query auch bei 10.000+
    Knoten im Graphen performant bleibt (§6.4 Performance-Budget).
    """
    if direction not in ("out", "in", "both"):
        raise HTTPException(400, f"Ungültige direction: {direction}")

    async with _eam_conn(workspace_id, user) as conn:
        # Start-Knoten muss existieren
        start = await _fetch_node(conn, workspace_id, node_id)
        if start is None:
            raise HTTPException(404, f"Knoten {node_id} nicht gefunden")

        # Richtungs-Filter für die rekursive CTE
        if direction == "out":
            join_cond = "e.source_id = g.id"
            next_col = "e.target_id"
        elif direction == "in":
            join_cond = "e.target_id = g.id"
            next_col = "e.source_id"
        else:  # both
            join_cond = "(e.source_id = g.id OR e.target_id = g.id)"
            next_col = (
                "CASE WHEN e.source_id = g.id THEN e.target_id ELSE e.source_id END"
            )

        # BFS via rekursiver CTE — sammelt Kanten und Knoten-Level
        rows = await conn.fetch(
            f"""
            WITH RECURSIVE bfs AS (
                -- Startknoten (Tiefe 0)
                SELECT $2::uuid AS id, 0 AS lvl
                UNION ALL
                -- Nächste Ebene: alle Nachbarn über architecture_edges
                SELECT {next_col} AS id, g.lvl + 1
                  FROM bfs g
                  JOIN architecture_edges e
                    ON e.workspace_id = $1 AND e.deleted_at IS NULL
                   AND {join_cond}
                 WHERE g.lvl < $3
            ),
            edges_in_graph AS (
                SELECT DISTINCT e.id, e.source_id, e.target_id,
                       e.source_type, e.target_type, e.edge_type, e.properties
                  FROM architecture_edges e
                  JOIN bfs a ON a.id = e.source_id
                  JOIN bfs b ON b.id = e.target_id
                 WHERE e.workspace_id = $1 AND e.deleted_at IS NULL
            )
            SELECT
                (SELECT jsonb_agg(DISTINCT jsonb_build_object(
                    'id', n.id,
                    'node_type', n.node_type,
                    'layer', n.layer,
                    'name', n.name,
                    'status', n.status,
                    'depth', b.lvl
                ))
                  FROM bfs b
                  JOIN architecture_nodes n
                    ON n.workspace_id = $1 AND n.id = b.id AND n.deleted_at IS NULL
                ) AS nodes,
                (SELECT jsonb_agg(DISTINCT jsonb_build_object(
                    'id', e.id,
                    'source', e.source_id,
                    'target', e.target_id,
                    'source_type', e.source_type,
                    'target_type', e.target_type,
                    'edge_type', e.edge_type,
                    'properties', e.properties
                ))
                  FROM edges_in_graph e
                ) AS edges
            """,
            workspace_id,
            node_id,
            depth,
        )

        row = rows[0] if rows else {"nodes": None, "edges": None}
        nodes_raw = row["nodes"] or []
        edges_raw = row["edges"] or []

        # asyncpg kann jsonb_agg als str liefern — normalisieren
        if isinstance(nodes_raw, str):
            nodes_raw = json.loads(nodes_raw)
        if isinstance(edges_raw, str):
            edges_raw = json.loads(edges_raw)

        # UUID → str (orjson kann UUID nicht nativ)
        nodes = [
            {**n, "id": str(n["id"])}
            for n in nodes_raw[:limit]
        ]
        node_ids = {n["id"] for n in nodes}
        edges = [
            {
                **e,
                "id": str(e["id"]),
                "source": str(e["source"]),
                "target": str(e["target"]),
            }
            for e in edges_raw
            # Nur Kanten zwischen zwei sichtbaren Knoten behalten (Limit-Schutz)
            if str(e["source"]) in node_ids and str(e["target"]) in node_ids
        ]

        return {
            "root_id": node_id,
            "depth": depth,
            "direction": direction,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "truncated": len(nodes_raw) > limit,
            "nodes": nodes,
            "edges": edges,
        }


# =============================================================================
# GET /api/eam/export — JSON-Voll-Export (MT Phase 4, Konzept §9.3 Punkt 3)
#
# 90-Tage-Schonfrist: gekündigte Workspaces dürfen ihre Daten MITNEHMEN.
# Bewusst KEIN _gate_schreibschutz (Read-Pfad — funktioniert auch canceled).
# Envelope-Felder (properties/ownership_governance) werden dekodiert geliefert,
# solange der Tenant-Key aktiv ist — nach Crypto-Shredding existiert das Schema
# ohnehin nicht mehr.
# =============================================================================


@router.get("/export")
async def get_export(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """JSON-Export: alle architecture_nodes + edges + ownership + subscriptions.

    pg_dump-ähnlicher Voll-Export für die Kündigungspipeline (B13): Der Owner
    bekommt einen konsolidierten JSON-Dump aller EAM-Daten seines Workspaces —
    auch (oder gerade!) im Read-Only-Modus der 90-Tage-Schonfrist.
    """
    import datetime as _dt
    from .. import crypto as _crypto  # Envelope-Entpackung (Review-R1 F2)

    async with _eam_conn(workspace_id, user) as conn:
        nodes_rows = await conn.fetch(
            """
            SELECT id, node_type, layer, name, description, hierarchy_path,
                   status, lx_state, properties, category, na_fields,
                   lx_milestones, completion_score, rev,
                   business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
                   ownership_governance, created_at, updated_at
              FROM architecture_nodes
             WHERE workspace_id = $1 AND deleted_at IS NULL
             ORDER BY created_at
            """, workspace_id)
        edges_rows = await conn.fetch(
            """
            SELECT id, source_id, target_id, source_type, target_type,
                   edge_type, properties, created_at
              FROM architecture_edges
             WHERE workspace_id = $1 AND deleted_at IS NULL
             ORDER BY created_at
            """, workspace_id)
        ownership_rows = await conn.fetch(
            """
            SELECT id, node_id, pillar, owner_user_id, deputy_user_id,
                   owning_user_group_id, is_inherited, inherited_from_node_id,
                   signoff_state, signoff_timestamp, signoff_comment,
                   valid_until, created_at
              FROM node_ownership_assignments
             WHERE workspace_id = $1
             ORDER BY created_at
            """, workspace_id)
        subscription_rows = await conn.fetch(
            """
            SELECT id, node_id, user_id, raci_role, custom_role_detail,
                   notify_on_change, created_at AS subscribed_at
              FROM node_subscriptions
             WHERE workspace_id = $1
             ORDER BY created_at
            """, workspace_id)

    def _iso(v):  # asyncpg-Felder json-sicher machen
        if v is None or isinstance(v, (str, int, float, bool, list, dict)):
            return v
        if hasattr(v, "isoformat"):
            return v.isoformat()
        return str(v)

    def _zeile(r):
        d = {_k: _iso(_v) for _k, _v in dict(r).items()}
        for feld in ("properties", "ownership_governance"):
            # JSON-Strings aus asyncpg-Legacy-Fall normalisieren
            if isinstance(d.get(feld), str):
                try:
                    d[feld] = json.loads(d[feld])
                except (ValueError, json.JSONDecodeError):
                    pass
        # MT Phase 4 (Review-R1 F2): JSON-Envelope-Dicts (Backend 'config')
        # auf Plaintext auflösen — der 90-Tage-Export muss lesbar sein;
        # Ciphertext wäre für DSGVO-Auskunft/Weiterverwendung wertlos
        # (analog _row_zu_dict; nach Shredding bleibt der Envelope als
        # Ciphertext sichtbar — Schredder-Semantik unangetastet).
        if _crypto.backend_aktiv() == "config":
            from .. import lifecycle as _lifecycle
            for feld in ("properties", "ownership_governance"):
                wert = d.get(feld)
                if isinstance(wert, dict) and _crypto.ENVELOPE_MARKER in wert:
                    d[feld] = _crypto.entpacke_wert(
                        wert, workspace_id, _lifecycle.dek_resolver)
        return d

    nodes = [_zeile(r) for r in nodes_rows]
    edges = [_zeile(r) for r in edges_rows]
    ownerships = [_zeile(r) for r in ownership_rows]
    subscriptions = [_zeile(r) for r in subscription_rows]

    info = await database.workspace_info_holen(workspace_id) or {}
    return {
        "format": "julyve-eam-export",
        "version": 1,
        "exported_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "workspace": {
            "id": workspace_id,
            "name": info.get("name"),
            "tier": info.get("tier"),
            "schema_name": info.get("schema_name"),
        },
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "ownership": len(ownerships),
            "subscriptions": len(subscriptions),
        },
        "architecture_nodes": nodes,
        "architecture_edges": edges,
        "node_ownership_assignments": ownerships,
        "node_subscriptions": subscriptions,
    }


# =============================================================================
# Table View (t_9aeca3cf) — Gespeicherte Inventory-Views
#
# POST /api/eam/views         — View speichern (Upsert auf (ws,user,name))
# GET  /api/eam/views         — Views des User im Workspace listen
# DELETE /api/eam/views/{id}  — View löschen (nur der Besitzer, RLS erzwingt)
# Persistenz: julyve_enterprise.workspace_inventory_views (Migration 0011),
# RLS bindet Zeilen an app.current_workspace_id + app.current_user_id.
# =============================================================================


# Prozess-Cache: Existenz der Views-Tabelle (Migration 0011). None = ungeprüft.
_inv_views_tabelle_bereit: bool | None = None


async def _inv_views_meta_bereit(conn: asyncpg.Connection) -> bool:
    """Existiert die Views-Tabelle im Meta-Schema? (Ergebnis pro Prozess gecacht.)"""
    global _inv_views_tabelle_bereit
    if _inv_views_tabelle_bereit is not None:
        return _inv_views_tabelle_bereit
    try:
        row = await conn.fetchrow(
            """SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'julyve_enterprise'
                  AND table_name = 'workspace_inventory_views' LIMIT 1""")
        _inv_views_tabelle_bereit = row is not None
    except Exception:  # noqa: BLE001
        _inv_views_tabelle_bereit = False
    return _inv_views_tabelle_bereit


async def _require_inv_views(conn: asyncpg.Connection) -> None:
    """501 wenn die Tabelle fehlt (Migration 0011 nicht gelaufen)."""
    if not await _inv_views_meta_bereit(conn):
        raise HTTPException(
            501,
            "Gespeicherte Views nicht verfügbar — Migration 0011 "
            "(workspace_inventory_views) nicht deployed.")


@router.get("/views")
async def get_saved_views(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Gespeicherte Inventory-Views des aktuellen Users im Workspace."""
    async with _eam_conn(workspace_id, user) as conn:
        await _require_inv_views(conn)
        rows = await conn.fetch(
            """
            SELECT id, workspace_id, user_id, name, columns, filters,
                   sort_state, created_at, updated_at
              FROM workspace_inventory_views
             WHERE workspace_id = $1
             ORDER BY lower(name)
            """,
            workspace_id,
        )
    def _j(v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except (ValueError, json.JSONDecodeError):
                return []
        return v
    return {
        "views": [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "columns": _j(r["columns"]) or [],
                "filters": _j(r["filters"]) or {},
                "sort_state": _j(r["sort_state"]) or [],
                "created_at": r["created_at"].isoformat(),
                "updated_at": r["updated_at"].isoformat(),
            }
            for r in rows
        ],
        "count": len(rows),
    }


@router.post("/views")
async def save_saved_view(
    body: SavedViewCreate,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """View speichern (Upsert auf (workspace, user, name))."""
    await _gate_schreibrechte(workspace_id, user)
    async with _eam_conn(workspace_id, user) as conn:
        await _require_inv_views(conn)
        row = await conn.fetchrow(
            """
            INSERT INTO workspace_inventory_views
                (workspace_id, user_id, name, columns, filters, sort_state)
            VALUES ($1, $2, $3, $4::jsonb, $5::jsonb, $6::jsonb)
            ON CONFLICT (workspace_id, user_id, name)
            DO UPDATE SET columns = EXCLUDED.columns,
                         filters = EXCLUDED.filters,
                         sort_state = EXCLUDED.sort_state,
                         updated_at = now()
            RETURNING id, created_at, updated_at
            """,
            workspace_id,
            user.get("id", ""),
            body.name,
            json.dumps(body.columns or []),
            json.dumps(body.filters or {}),
            json.dumps(body.sort_state or []),
        )
    return {
        "id": str(row["id"]),
        "name": body.name,
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "updated": True,
    }


@router.delete("/views/{view_id}")
async def delete_saved_view(
    view_id: str,
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """View löschen (RLS stellt sicher: nur die eigenen Zeilen im Workspace)."""
    if not _ist_uuid(view_id):
        raise HTTPException(400, "Ungültige view_id")
    await _gate_schreibrechte(workspace_id, user)
    async with _eam_conn(workspace_id, user) as conn:
        await _require_inv_views(conn)
        row = await conn.fetchrow(
            """
            DELETE FROM workspace_inventory_views
             WHERE workspace_id = $1 AND id = $2::uuid
            RETURNING id
            """,
            workspace_id,
            view_id,
        )
        if row is None:
            raise HTTPException(404, f"View {view_id} nicht gefunden")
    return {"deleted": True, "id": view_id}


# =============================================================================
# GET /api/landscape — Landscape Explorer (unified Baum: EAM + KI-Objekte)
#
# Ein Baum über beide Welten:
#   Wurzel            = Workspace (Name aus der Registry)
#   Ebene 1           = Business Capabilities (aus den EAM-Kanten) +
#                       Pseudo-Knoten 'Unassigned' (Apps ohne BC-Kante) +
#                       Pseudo-Knoten '💡 Entwicklungsideen' (objekte_index-Baum)
#   Ebene 2 je BC     = Applications (gruppiert über relApplicationToBusinessCapability)
#   Ebene 3 je App    = ITComponents, Interfaces, Providers (aus den Edge-Typen)
#
# Eigener Router OHNE Prefix: der Endpoint exakt unter /api/landscape (die
# üblichen EAM-Endpoints leben unter /api/eam/*; main.py bindet diesen Router
# zusätzlich ein). Auth- und RLS-Kontext identisch zu den /api/eam-Endpoints.
# =============================================================================

landscape_router = APIRouter(tags=["eam"])

_LANDSCAPE_IDEEN_ROOT_ID = "entwicklungsideen"
_LANDSCAPE_UNASSIGNED_ID = "unassigned"

# Phase 2: eigener 🔄-Branch (identische Konvention zum 💡-Ideen-Branch).
LANDSCAPE_PROZESSE_ROOT_ID = "prozesse"


def _landscape_knoten(gid: str, name: str, node_type: str,
                      status: Optional[str],
                      children: Optional[list[dict]] = None) -> dict:
    """Baum-Knoten im Frontend-Contract:
    {id, name, node_type, status, children, has_children}."""
    kinder = children if children is not None else []
    return {
        "id": gid,
        "name": name,
        "node_type": node_type,
        "status": status,
        "children": kinder,
        "has_children": bool(kinder),
    }


# Task t_5635aab2: Technische Artefakte, die NICHT in den Landscape-Explorer
# gehören (der Baum ist fachlich — idee/konzept/prozess/attribut). Jeder
# Konzept-Generierungslauf erzeugt laufend neue datenmodell-Kinder ("Request"/
# "Entitaet"), code/test/modul/design/entscheidungstabelle ebenso — ein
# Endpoint-Filter ist die einzige dauerhafte Lösung (Cleanup allein reicht
# nicht). 'attribut' bleibt bewusst SICHTBAR: Attribute sind fachliche
# Merkmale eines Objekts (z.B. "Kundennr"), keine technischen Artefakte —
# nur Generator-Nebenprodukte wären technisch. Mit Julian abgestimmt (21.12.).
LANDSCAPE_TECHNISCHE_TYPEN = frozenset({
    "datenmodell", "code", "test", "modul", "design", "entscheidungstabelle",
})


async def _landscape_idee_baum(
    conn: asyncpg.Connection,
    workspace_id: str,
    user: dict,
) -> tuple[list[dict], int]:
    """KI-Entwicklungsobjekte (objekte_index) als Parent/Child-Baum.

    Qualifizierter Tabellen-Name (database.PG_SCHEMA, wie database.py
    _t_objekte), da der search_path innerhalb der _eam_conn auf das
    Workspace-Schema zeigt. Fehlt die Tabelle (Index nie gebaut) → leere Liste.

    Multi-Tenant-Isolation (t_262ebf4d, Konzept §17 / AD-v009-17-01):
    Der Ideen-Baum ist STRENG auf die angefragte `workspace_id` gefiltert.
    Bindung eines Objekts = workspace_id seiner BAUM-WURZEL (Vererbung über
    die parent-Kette, Konzept §17.2.2 — die je-Zeile geführte workspace_id-
    Spalte von Kindern kann veraltet sein, die Wurzel ist maßgeblich).
    Objekte mit Wurzel OHNE workspace_id (echter Altbestand) und Objekte
    fremder Workspaces werden NICHT gezeigt — der Legacy-Fallback der
    Lesepfade ("ohne workspace_id = immer sichtbar") gilt hier ausdrücklich
    NICHT. Zusätzlich prüft §19.3 den User-Zugriff auf die Projekt-Wurzel
    (analog /api/objekte): ein Workspace-Mitglied ohne Projekt-Zugriff sieht
    den Teilbaum nicht.

    Technische Typen (LANDSCAPE_TECHNISCHE_TYPEN) werden ausgeblendet: ein
    Kind dessen direkter Parent gefiltert wurde, hängt sich an den nächsten
    sichtbaren Vorfahren (Verwaisten-Ketten heilen so selbst); hat es keinen
    sichtbaren Vorfahren, wird es Wurzel. idee_gesamt zählt nur sichtbare
    fachliche Objekte.
    """
    schema = getattr(database, "PG_SCHEMA", "") or ""
    tabelle = f'"{schema}".objekte_index' if schema else "objekte_index"
    try:
        rows = await conn.fetch(
            f"SELECT id, type, title, status, parent, workspace_id "
            f"FROM {tabelle}")
    except (asyncpg.exceptions.UndefinedTableError,
            asyncpg.exceptions.UndefinedColumnError):
        # Tabelle nie gebaut oder Migration 0026 noch nicht gelaufen
        # → leerer Ideen-Zweig statt 500.
        return [], 0

    # Alle Parent-Beziehungen + Workspace-Bindungen merken (auch für
    # gefilterte Objekte — der Vorfahren-/Wurzel-Walkup braucht die
    # komplette Kette), aber nur fachliche Objekte des ANGEFRAGTEN
    # Workspaces in den Baum aufnehmen.
    alle_parents: dict[str, str | None] = {}
    eigene_ws: dict[str, str | None] = {}
    for r in rows:
        oid = str(r["id"])
        alle_parents[oid] = str(r["parent"]) if r["parent"] is not None else None
        ws = r["workspace_id"]
        eigene_ws[oid] = str(ws) if ws is not None else None

    def _wurzel(oid: str) -> str:
        """Baum-Wurzel von oid (parent-Kette hoch, Zyklus-sicher)."""
        gesehen = {oid}
        cur = alle_parents.get(oid)
        root = oid
        while cur and cur not in gesehen:
            gesehen.add(cur)
            root = cur
            cur = alle_parents.get(cur)
        return root

    # §19.3: Projekt-Zugriff des Users auf die Wurzel (viewer genügt zum
    # Sehen). Wurzeln OHNE projekt.json (Altbestand) bleiben offen —
    # identisch zu _pruefe_zugriff im API-Layer. Gecacht je Wurzel.
    from .. import storage as _storage
    _zugriff_cache: dict[str, bool] = {}

    def _wurzel_sichtbar(root_id: str) -> bool:
        sichtbar = _zugriff_cache.get(root_id)
        if sichtbar is None:
            # t_f793e903: geschützt? zentral über storage.projekt_geschuetzt
            # (Datei fehlt ODER Leeres Materialisierungs-Artefakt = offen) —
            # identisch zu _pruefe_zugriff im API-Layer.
            if not _storage.projekt_geschuetzt(root_id):
                sichtbar = True  # Altbestand/Dev-Modus: kein Zugriffsschutz
            else:
                sichtbar = _storage.hat_zugriff(
                    root_id, str(user.get("id") or "user"), "viewer")
            _zugriff_cache[root_id] = sichtbar
        return sichtbar

    objekte: dict[str, dict] = {}
    for r in rows:
        oid = str(r["id"])
        if str(r["type"]) in LANDSCAPE_TECHNISCHE_TYPEN:
            continue  # technisches Artefakt → nicht im Landscape-Baum
        # Workspace-Filter: Bindung über die Baum-Wurzel, strikt.
        # Wurzel ohne workspace_id (Altbestand) oder fremder Workspace
        # → Objekt bleibt unsichtbar (Isolation geht vor Anzeige).
        root_id = _wurzel(oid)
        if eigene_ws.get(root_id) != workspace_id:
            continue
        if not _wurzel_sichtbar(root_id):
            continue
        objekte[oid] = _landscape_knoten(
            oid, str(r["title"] or oid), str(r["type"]), r["status"])

    def _sichtbarer_vorfahre(oid: str) -> str | None:
        """Nächster sichtbarer Vorfahre: Parent-Kette hochlaufen (Zyklus-
        sicher via Tiefenlimit)."""
        gesehen = {oid}
        parent = alle_parents.get(oid)
        while parent and parent not in gesehen:
            if parent in objekte:
                return parent
            gesehen.add(parent)
            parent = alle_parents.get(parent)
        return None

    kinder: dict[str, list[str]] = {}
    wurzeln: list[str] = []
    for oid in objekte:
        vorfahre = _sichtbarer_vorfahre(oid)
        if vorfahre:
            kinder.setdefault(vorfahre, []).append(oid)
        else:
            # kein Parent ODER kein sichtbarer Vorfahre (komplett gefilterte
            # Kette / verwaistes Ziel-Objekt) → Wurzel
            wurzeln.append(oid)

    def _baue(oid: str, laufend: set[str]) -> dict:
        knoten = objekte[oid]
        if oid in laufend:
            return knoten  # Zyklus-Schutz (korrupte Parent-Kette)
        laufend.add(oid)
        for kind in sorted(kinder.get(oid, []),
                           key=lambda kid: str(objekte[kid]["name"]).lower()):
            knoten["children"].append(_baue(kind, laufend))
        laufend.discard(oid)
        knoten["has_children"] = bool(knoten["children"])
        return knoten

    baum = [
        _baue(oid, set())
        for oid in sorted(
            wurzeln, key=lambda oid: str(objekte[oid]["name"]).lower())
    ]
    return baum, len(objekte)


@landscape_router.get("/api/landscape")
async def get_landscape(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Landscape Explorer: EAM-Landschaft UND KI-Entwicklungsideen in EINEM Baum.

    Jeder Knoten: {id, name, node_type, status, children, has_children}.
    Edges steuern die Gruppierung (LeanIX-Typen, Quelle=Application):
    relApplicationToBusinessCapability / ToITComponent / ToInterface /
    ToProvider. Apps ohne BC-Kante landen unter 'Unassigned'.
    """
    try:
        uuid_mod.UUID(workspace_id)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {workspace_id}") from exc

    async with _eam_conn(workspace_id, user) as conn:
        # Workspace-Name (Meta-Schema) — best-effort, ein Registry-Fehler darf
        # den Baum nicht mit 500 blockieren.
        ws_name = "Workspace"
        try:
            info = await database.workspace_info_holen(workspace_id)
            if info and info.get("name"):
                ws_name = str(info["name"])
        except Exception:  # noqa: BLE001 — Fail-open auf generischen Namen
            pass

        # ---- EAM Knoten + Kanten (Workspace-Schema via search_path) ----
        rows = await conn.fetch(
            """
            SELECT id, node_type, layer, name, status
              FROM architecture_nodes
             WHERE workspace_id = $1 AND deleted_at IS NULL
            """,
            workspace_id,
        )
        edge_rows = await conn.fetch(
            """
            SELECT source_id, target_id, edge_type
              FROM architecture_edges
             WHERE workspace_id = $1 AND deleted_at IS NULL
            """,
            workspace_id,
        )
        # ---- idee-Baum (PG-Schema z.B. 'aistudio_test') ----
        # t_262ebf4d: workspace-scoped + §19.3 — fremde Workspace-Objekte
        # bleiben draußen; ein leerer 💡-Zweig wird ganz weggelassen
        # (Frontend sucht 'idee-root' per find() und fechtet undefined ab).
        idee_wurzeln, idee_gesamt = await _landscape_idee_baum(
            conn, workspace_id, user)

    by_id: dict[str, dict] = {
        str(r["id"]): {
            "id": str(r["id"]),
            "name": str(r["name"]),
            "node_type": r["node_type"],
            "status": r["status"],
        }
        for r in rows
    }

    # Kanten indizieren: edge_type → app_id → {ziel_ids}. Kanten auf Knoten,
    # die nicht (mehr) existieren, werden übersprungen.
    # Phase 2: zusätzlich relProcessTo* (Quelle = Process) — verlinken
    # Prozesse mit Applications/ITComponents für den 🔄-Branch.
    edges: dict[str, dict[str, set[str]]] = {}
    for er in edge_rows:
        quelle, ziel, et = str(er["source_id"]), str(er["target_id"]), er["edge_type"]
        if et not in ("relApplicationToBusinessCapability",
                      "relApplicationToITComponent",
                      "relApplicationToInterface",
                      "relApplicationToProvider",
                      "relProcessToApplication",
                      "relProcessToITComponent"):
            continue
        if quelle not in by_id or ziel not in by_id:
            continue
        edges.setdefault(et, {}).setdefault(quelle, set()).add(ziel)

    def _ziel_knoten(zid: str) -> dict:
        z = by_id[zid]
        return _landscape_knoten(z["id"], z["name"], z["node_type"], z["status"])

    def _app_kinder(app_id: str) -> list[dict]:
        """Ebene 3 je Application — feste Reihenfolge ITC → Interface → Provider."""
        kinder: list[dict] = []
        for et in ("relApplicationToITComponent",
                   "relApplicationToInterface",
                   "relApplicationToProvider"):
            ziele = edges.get(et, {}).get(app_id, set())
            for zid in sorted(ziele, key=lambda z: by_id[z]["name"].lower()):
                kinder.append(_ziel_knoten(zid))
        return kinder

    # ---- Ebene 1+2: Apps je BusinessCapability gruppieren ----
    bc_map = edges.get("relApplicationToBusinessCapability", {})
    bc_ids = sorted(
        (nid for nid, n in by_id.items() if n["node_type"] == "BusinessCapability"),
        key=lambda nid: by_id[nid]["name"].lower())
    apps = sorted(
        (nid for nid, n in by_id.items() if n["node_type"] == "Application"),
        key=lambda nid: by_id[nid]["name"].lower())

    zugewiesen: set[str] = set()
    bc_knoten: list[dict] = []
    for bc in bc_ids:
        bc_node = by_id[bc]
        kinder: list[dict] = []
        # bc_map ist app-keyed (Quelle der Kante ist die Application) —
        # also pro BC die Apps sammeln, die genau diese BC als Ziel haben.
        for a in (a for a in apps if bc in bc_map.get(a, ())):
            kinder.append(_landscape_knoten(
                a, by_id[a]["name"], by_id[a]["node_type"],
                by_id[a]["status"], _app_kinder(a)))
            zugewiesen.add(a)
        bc_knoten.append(_landscape_knoten(
            bc, bc_node["name"], bc_node["node_type"],
            bc_node["status"], kinder))

    # Apps ohne BC-Kante → 'Unassigned'
    unassigned = [a for a in apps if a not in zugewiesen]
    if unassigned:
        kinder_un = []
        for a in unassigned:
            kinder_un.append(_landscape_knoten(
                a, by_id[a]["name"], by_id[a]["node_type"],
                by_id[a]["status"], _app_kinder(a)))
        bc_knoten.append(_landscape_knoten(
            _LANDSCAPE_UNASSIGNED_ID, "Unassigned", "BusinessCapability",
            None, kinder_un))

    # ---- Phase 2: 🔄 Prozesse-Branch + Prozess-Verknüpfungen ----
    # Process-Knoten als eigenen Branch (wie 💡 Ideen); die Verknüpfungen zu
    # Applications/ITComponents werden NICHT als Baum-Kinder gemountet (doppelt
    # gemoppelte IDs im ReactFlow-Baum), sondern als separate `verbindungen`-
    # Liste geliefert — der Explorer rendert sie als Querverbindungen.
    prozess_ids = sorted(
        (nid for nid, n in by_id.items() if n["node_type"] == "Process"),
        key=lambda nid: by_id[nid]["name"].lower())
    prozess_kinder: list[dict] = []
    verbindungen: list[dict] = []
    for pid in prozess_ids:
        # Verbindungen dieses Prozesses (App zuerst, dann ITC, alphabetisch).
        for et in ("relProcessToApplication", "relProcessToITComponent"):
            for zid in sorted(edges.get(et, {}).get(pid, ()),
                              key=lambda z: by_id[z]["name"].lower()):
                verbindungen.append({
                    "source": pid, "target": zid, "edge_type": et,
                    "target_name": by_id[zid]["name"],
                })
        prozess_kinder.append(_landscape_knoten(
            pid, by_id[pid]["name"], by_id[pid]["node_type"],
            by_id[pid]["status"]))
    prozess_branch: list[dict] = []
    if prozess_kinder:
        prozess_branch.append(_landscape_knoten(
            LANDSCAPE_PROZESSE_ROOT_ID, "🔄 Prozesse", "process-root",
            "active", prozess_kinder))

    # t_262ebf4d: 💡 Entwicklungsideen nur als Zweig, wenn der Workspace
    # Ideen hat — leerer Pseudo-Knoten ("💡 Entwicklungsideen" ohne Kinder)
    # verwirrt im Explorer (Zweig entfällt komplett, keine leere Hülle).
    ast_zweige: list[dict] = bc_knoten + prozess_branch
    if idee_wurzeln:
        ast_zweige.append(_landscape_knoten(
            _LANDSCAPE_IDEEN_ROOT_ID, "💡 Entwicklungsideen", "idee-root",
            "active", idee_wurzeln))

    wurzel = _landscape_knoten(
        str(workspace_id), ws_name, "workspace", "active",
        ast_zweige)

    def _typ_zaehler(typ: str) -> int:
        return sum(1 for n in by_id.values() if n["node_type"] == typ)

    return {
        "workspace_id": workspace_id,
        "name": ws_name,
        "wurzel": wurzel,
        "verbindungen": verbindungen,
        "anzahl": len(rows) + idee_gesamt,
        "stats": {
            "business_capabilities": _typ_zaehler("BusinessCapability"),
            "applications": _typ_zaehler("Application"),
            "it_components": _typ_zaehler("ITComponent"),
            "interfaces": _typ_zaehler("Interface"),
            "providers": _typ_zaehler("Provider"),
            "processes": _typ_zaehler("Process"),
            "ideas": idee_gesamt,
        },
    }


# =============================================================================
# Grafische Prozess-Modellierung (v007 Phase 1 MVP) — Konzept:
# prozess_modellierung_konzept_v007_argon_validiert.md (Teil B §3/§5)
#
# Ein Prozess = 1 architecture_nodes-Zeile (node_type='Process',
# layer='LAYER_1_EAM', Lifecycle-Klasse B). Der BPMN-artige Graph lebt als
# JSONB in properties.process_graph {schema_version, nodes[], edges[]}.
# RLS/Revisionen/Envelope erben sich — keine neuen Tabellen, keine Migration.
# =============================================================================

# Spalten-Projektion analog _fetch_node (keine deleted-Spalten in RETURNING).
_NODE_PROJECTION = """
    id, workspace_id, node_type, layer, name, description, hierarchy_path,
    status, lx_state, properties, category, na_fields, lx_milestones,
    completion_score, rev, business_owner_id, data_owner_id, it_owner_id,
    ai_owner_id, ownership_governance, business_criticality, application_type,
    kritis_status, lx_ai_usage, lx_ai_risk, lx_ai_type, rto, rpo,
    personal_data_processing, ai_act_risk, ai_act_status, ai_act_in_scope,
    ai_act_fria_required, ai_act_fria_status, ai_act_meta,
    created_by, updated_by, created_at, updated_at
"""

# BPMN-artige React-Flow-Knotentypen (Phase 1: genau 6, Konzept §2/§4.1).
_PROCESS_NODE_TYPES = frozenset({
    "startEvent", "endEvent", "userTask", "serviceTask",
    "exclusiveGateway", "parallelGateway",
})

# Phase 2 (v007 §5): EAM-Verknüpfungen im data-Block eines Graph-Knotens.
# UUID-Referenzen — beim Speichern des Graphs werden aus je Referenz echte
# architecture_edges (relProcessToApplication / relProcessToITComponent)
# erzeugt; read-seitig löst der Editor die UUIDs in Namen auf (Badges).
_PROCESS_LINK_FELDER = ("linked_application", "linked_it_component")

_EDGE_TYPE_WHITELIST = frozenset({
    # Hierarchy (Migration 0003: relToChild/relToParent, ltree-Backfill)
    "relToChild", "relToParent",
    # KI-Entwicklungsbaum (Closed-Loop-Trigger 0001)
    "relApplicationToIdee", "relITArchitectureToIdee",
    # L0/L1-Beziehungen (0001/0013 Deployment-Instances, Importer)
    "relApplicationToRunEnvironment", "relApplicationToInterface",
    "relApplicationToDataObject", "relApplicationToITComponent",
    "relApplicationToProvider", "relApplicationToBusinessCapability",
    "relApplicationToDeployment", "relRunEnvToDeployment",
    "relCodeToDeployment", "relDeploymentToITComponent",
    "relToProvider", "relInterfaceToITComponent", "relInterfaceToProvider",
    "relTechnicalStackToApplication",
    # Phase 1, NEU (v007 Konzept §5/A.2.5): Prozess-Verknüpfungen.
    # relApplicationToProcess = LeanIX-Richtungskanon, die drei relProcess*
    # sind die Editor-Kanten (Task → App/ITC/Subprozess).
    "relProcessToApplication", "relProcessToITComponent",
    "relProcessToProcess", "relApplicationToProcess",
})

# Prozess-Kategorie (Konzept §3.2, englische Werte statt Umlaut-Enum — S−9).
_PROCESS_KATEGORIEN = frozenset({"main", "sub", "supporting"})


class ProcessCreate(BaseModel):
    """Body für POST /api/eam/processes — Node + leerer Graph atomar."""
    workspace_id: str
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = None  # main | sub | supporting
    status: Optional[str] = None    # Klasse B: Default PLAN (Backend-Trigger)


class ProcessGraphUpdate(BaseModel):
    """Body für PATCH /api/eam/processes/{id}/graph — Graph-Speicher."""
    rev: int  # Optimistic Concurrency (409 bei Abweichung)
    process_graph: dict


def _valide_process_graph(graph: Any) -> dict:
    """Serverseitige Graph-Validierung (Konzept §3.5).

    Regeln: schema_version unterstützt; genau 1 startEvent; ≥ 1 endEvent
    (nur bei nicht-leerem Graph); Kanten referenzieren existierende Node-IDs;
    keine Selbstreferenz; keine doppelten IDs. Leerer Graph = zulässig
    (Initial-Speichern). > 200 Elemente → nur Warnung (kein Block, R7).
    """
    if not isinstance(graph, dict):
        raise HTTPException(400, "process_graph muss ein JSON-Objekt sein")
    version = graph.get("schema_version", 1)
    if not isinstance(version, int) or version != 1:
        raise HTTPException(400, f"process_graph.schema_version={version!r} nicht unterstützt")

    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise HTTPException(400, "process_graph.nodes/edges müssen Arrays sein")
    if len(nodes) + len(edges) > 200:
        logger.warning("process_graph: %d Elemente (> 200) — nur Warnung, kein Block",
                       len(nodes) + len(edges))

    ids: set[str] = set()
    sauber_nodes: list[dict] = []
    for n in nodes:
        if not isinstance(n, dict):
            raise HTTPException(400, "process_graph.nodes[]: Knoten muss ein Objekt sein")
        nid = n.get("id")
        if not nid or not isinstance(nid, str):
            raise HTTPException(400, "process_graph.nodes[]: Knoten ohne gültige id")
        if nid in ids:
            raise HTTPException(400, f"process_graph: doppelte Node-ID {nid!r}")
        if n.get("type") not in _PROCESS_NODE_TYPES:
            raise HTTPException(
                400,
                f"process_graph: unbekannter Node-Type {n.get('type')!r} — "
                f"erlaubt: {', '.join(sorted(_PROCESS_NODE_TYPES))}")
        pos = n.get("position")
        if (not isinstance(pos, dict)
                or not isinstance(pos.get("x"), (int, float))
                or not isinstance(pos.get("y"), (int, float))):
            raise HTTPException(400, f"process_graph: Knoten {nid!r} ohne gültige position (x/y)")
        data = n.get("data")
        if data is not None and not isinstance(data, dict):
            raise HTTPException(400, f"process_graph: Knoten {nid!r} data muss ein Objekt sein")
        sauber_data = {**(data or {})}
        # Phase 2: Verknüpfungs-Referenzen normalisieren — None/'' entfernen
        # (Zielwert beim Entlinken), sonst UUID-Pflicht. Existenz im Workspace
        # prüft _valide_prozess_links auf dem Write-Pfad (Edge-Konvention).
        for feld in _PROCESS_LINK_FELDER:
            wert = sauber_data.get(feld)
            if wert is None or wert == "":
                sauber_data.pop(feld, None)
            elif not (isinstance(wert, str) and _ist_uuid(wert)):
                raise HTTPException(
                    400,
                    f"process_graph: Knoten {nid!r} data.{feld} muss eine UUID "
                    f"sein (war {wert!r})")
        ids.add(nid)
        sauber_nodes.append({
            "id": nid,
            "type": n["type"],
            "label": str(n.get("label") or ""),
            "position": {"x": pos["x"], "y": pos["y"]},
            "data": sauber_data,
        })

    starts = [n for n in sauber_nodes if n["type"] == "startEvent"]
    ends = [n for n in sauber_nodes if n["type"] == "endEvent"]
    if sauber_nodes and len(starts) != 1:
        raise HTTPException(400,
                            f"process_graph: genau 1 startEvent erwartet, gefunden {len(starts)}")
    if sauber_nodes and len(ends) < 1:
        raise HTTPException(400, "process_graph: mindestens 1 endEvent erforderlich")

    sauber_edges: list[dict] = []
    edge_ids: set[str] = set()
    for e in edges:
        if not isinstance(e, dict):
            raise HTTPException(400, "process_graph.edges[]: Kante muss ein Objekt sein")
        eid = e.get("id")
        if not eid or not isinstance(eid, str):
            raise HTTPException(400, "process_graph.edges[]: Kante ohne gültige id")
        if eid in edge_ids:
            raise HTTPException(400, f"process_graph: doppelte Edge-ID {eid!r}")
        quelle = e.get("source")
        ziel = e.get("target")
        if quelle not in ids or ziel not in ids:
            raise HTTPException(
                400,
                f"process_graph: Kante {eid!r} referenziert unbekannte Node-ID "
                f"({quelle!r} → {ziel!r})")
        if quelle == ziel:
            raise HTTPException(400, f"process_graph: Kante {eid!r} ist eine Selbstreferenz")
        edge_ids.add(eid)
        sauber_edges.append({
            "id": eid, "source": quelle, "target": ziel,
            "type": str(e.get("type") or "sequenceFlow"),
            **({"label": str(e["label"])} if e.get("label") else {}),
        })

    ergebnis: dict[str, Any] = {
        "schema_version": 1, "nodes": sauber_nodes, "edges": sauber_edges,
    }
    # Phase 2: optionales Prozess-Meta (Owner-Name als Freitext-Fallback,
    # wenn die Members-API nicht verfügbar ist) TOLERANT prüfen — nur
    # bekannte Keys mit gültigem Typ wandern in den Speicherstand.
    meta = graph.get("meta")
    if isinstance(meta, dict):
        owner = meta.get("owner")
        if isinstance(owner, str) and owner.strip():
            ergebnis["meta"] = {"owner": owner.strip()[:200]}
    return ergebnis


async def _valide_prozess_links(
    conn: asyncpg.Connection,
    workspace_id: str,
    graph: dict,
) -> dict[str, str]:
    """Phase 2: data.linked_application / linked_it_component müssen im
    Workspace existieren (Existenz-Check-Konvention wie POST /api/eam/edges).
    Wird im Write-Pfad NACH der strukturellen Graph-Validierung gerufen; nur
    echte UUID-Referenzen (durch _valide_process_graph normalisiert) werden
    gegen architecture_nodes geprüft. Rückschlag: 400 bei fehlendem Knoten.
    Rückgabe: {uuid: name} der verbleibenden gültigen Referenzen.
    """
    referenzen: set[str] = set()
    for n in graph.get("nodes", []):
        data = n.get("data") or {}
        for feld in _PROCESS_LINK_FELDER:
            wert = data.get(feld)
            if isinstance(wert, str) and _ist_uuid(wert):
                referenzen.add(wert)
    if not referenzen:
        return {}
    rows = await conn.fetch(
        """
        SELECT id::text, name
          FROM architecture_nodes
         WHERE workspace_id = $1 AND id = ANY($2::uuid[]) AND deleted_at IS NULL
        """,
        workspace_id,
        [uuid_mod.UUID(u) for u in sorted(referenzen)],
    )
    gefunden = {str(r["id"]) for r in rows}
    fehlen = sorted(referenzen - gefunden)
    if fehlen:
        raise HTTPException(
            400,
            "process_graph: verknüpfte EAM-Objekte fehlen im Workspace: "
            + ", ".join(fehlen),
        )
    return {str(r["id"]): str(r["name"]) for r in rows}


def _prozess_graph_aus_props(props: Any) -> dict:
    """process_graph aus (bereits dekodierten) properties lesen — geduldig.

    Read-Pfad ist bewusst LENTIERT (leerer Graph als Default): streng valide
    Speicherung erledigt _valide_process_graph im Write-Pfad, ein Legacy-Stand
    soll die UI nicht zu500n. Konzept §3.5 Regel 1 (backward-compatible lesen).
    """
    if isinstance(props, dict):
        graph = props.get("process_graph")
        if isinstance(graph, dict) and isinstance(graph.get("nodes"), list):
            graph.setdefault("schema_version", 1)
            if not isinstance(graph.get("edges"), list):
                graph["edges"] = []
            return graph
    return {"schema_version": 1, "nodes": [], "edges": []}


@router.get("/processes")
async def get_processes(
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Liste aller Prozesse des Workspaces (node_type='Process', L1)."""
    async with _eam_conn(workspace_id, user) as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_NODE_PROJECTION}
              FROM architecture_nodes
             WHERE workspace_id = $1 AND node_type = 'Process' AND deleted_at IS NULL
             ORDER BY COALESCE(updated_at, created_at) DESC
            """,
            workspace_id,
        )
        items: list[dict] = []
        for row in rows:
            d = _row_zu_dict(row, workspace_id)
            if d is None:
                continue
            graph = _prozess_graph_aus_props(d.get("properties"))
            items.append({
                "id": d["id"],
                "workspace_id": d["workspace_id"],
                "name": d.get("name"),
                "description": d.get("description"),
                "status": d.get("status"),
                "lx_state": d.get("lx_state"),
                "category": d.get("category"),
                "rev": d.get("rev"),
                "business_owner_id": d.get("business_owner_id"),
                "node_count": len(graph.get("nodes") or []),
                "edge_count": len(graph.get("edges") or []),
                "has_graph": bool(graph.get("nodes")),
                "created_at": d.get("created_at"),
                "updated_at": d.get("updated_at"),
            })
        return {"items": items, "count": len(items)}


@router.post("/processes", status_code=201)
async def post_process(
    body: ProcessCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    """Neuer Prozess: architecture_nodes-Zeile (Process/L1) + leerer Graph
    atomar in einer Transaktion (RLS via _eam_conn). hierarchy_path bleibt
    NULL (Root-Knoten, gleiche Konvention wie POST /nodes via Inventory) —
    der 0003-Backfill behandelt Top-Level-Knoten.
    """
    await _gate_schreibschutz(body.workspace_id)
    await _gate_schreibrechte(body.workspace_id, user)
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Prozess-Name ist leer")
    if body.category is not None and body.category not in _PROCESS_KATEGORIEN:
        raise HTTPException(
            400, f"category muss main|sub|supporting sein, war {body.category!r}")

    # Initiale Struktur (Konzept §3.4): schema_version + leere Listen.
    start_graph = {"schema_version": 1, "nodes": [], "edges": []}
    props = {"process_graph": start_graph}

    async with _eam_conn(body.workspace_id, user) as conn:
        try:
            row = await conn.fetchrow(
                f"""
                INSERT INTO architecture_nodes (
                    workspace_id, node_type, layer, name, description,
                    hierarchy_path, status, properties, category,
                    created_by, updated_by
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $10)
                RETURNING {_NODE_PROJECTION}
                """,
                body.workspace_id,
                "Process",
                "LAYER_1_EAM",
                name,
                body.description,
                None,  # hierarchy_path: Root-Knoten (Konvention wie POST /nodes)
                body.status or "PLAN",  # Klasse-B-Default (eam.py:1897)
                json.dumps(await _feldverpacke_wert(props, body.workspace_id)),
                body.category,
                user.get("id") if _ist_uuid(user.get("id", "")) else None,
            )
        except asyncpg.exceptions.InsufficientPrivilegeError as exc:
            raise HTTPException(403, "Keine Berechtigung für diesen Workspace") from exc
        except asyncpg.exceptions.RaiseError as exc:
            # Lifecycle-Trigger (Klasse B): ungültiger Status → 400
            raise HTTPException(400, str(exc)) from exc
        except asyncpg.exceptions.CheckViolationError as exc:
            raise HTTPException(400, str(exc)) from exc

        eam_cache.invalidate_workspace(body.workspace_id)
        node = _row_zu_dict(row, body.workspace_id)
    return {"node": node, "process_graph": start_graph}


@router.get("/processes/{node_id}")
async def get_process(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Prozess mit Graph (properties dekodiert — Envelope-Entpackung in
    _row_zu_dict), plus Node-Metadaten für das Properties-Panel."""
    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Prozess {node_id} nicht gefunden")
        if node["node_type"] != "Process":
            raise HTTPException(400, f"Knoten {node_id} ist kein Process (war {node['node_type']})")
    return {"node": node, "process_graph": _prozess_graph_aus_props(node.get("properties"))}


@router.patch("/processes/{node_id}/graph")
async def patch_process_graph(
    node_id: str,
    body: ProcessGraphUpdate,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Graph speichern — GEZIELTER Merge von properties.process_graph.

    Bewusst NICHT PATCH /nodes/{id}: jener ersetzt properties komplett
    (eam.py:2164) und würde lx_*/gdpr-Blöcke im selben JSONB stumm löschen
    (Konzept-Risiko R1 → Server-Merge). rev-Check zuerst (409-Konvention
    eam.py:2131); der bump-rev-Trigger zählt rev/updated_at hoch und schreibt
    die RFC-6902-Revision in die Historie.
    """
    await _gate_schreibschutz(workspace_id)
    await _gate_schreibrechte(workspace_id, user)
    if not _ist_uuid(node_id):
        raise HTTPException(400, f"Ungültige node_id: {node_id}")
    graph = _valide_process_graph(body.process_graph)
    user_uuid = user.get("id") if _ist_uuid(user.get("id", "")) else None

    async with _eam_conn(workspace_id, user) as conn:
        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Prozess {node_id} nicht gefunden")
        if node["node_type"] != "Process":
            raise HTTPException(
                400, f"Knoten {node_id} ist kein Process (war {node['node_type']})")
        if node["rev"] != body.rev:
            raise HTTPException(
                409,
                f"Konflikt: Prozess wurde zwischenzeitlich geändert "
                f"(erwartet rev={body.rev}, aktuell rev={node['rev']}) — "
                "Editor neuladen oder überschreiben",
            )

        # Phase 2: data.linked_*-Referenzen müssen existierende Workspace-
        # Knoten sein (gleiche Existenz-Check-Konvention wie POST /edges).
        await _valide_prozess_links(conn, workspace_id, graph)

        from .. import crypto as _crypto  # lazy (gleiche Konvention wie _row_zu_dict)
        if _crypto.backend_aktiv() == "config":
            # Envelope aktiv: SQL-Merge auf den verpackten Block wäre stumm
            # (Konzept-Risiko R3). Merge deshalb im App-Layer auf dem
            # DEKODIERTEN Stand und Gesamtpaket wieder verpacken.
            merged = dict(node.get("properties") or {})
            merged["process_graph"] = graph
            row = await conn.fetchrow(
                f"""
                UPDATE architecture_nodes
                   SET properties = $3::jsonb,
                       updated_by = $4::uuid
                 WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
                 RETURNING {_NODE_PROJECTION}
                """,
                workspace_id,
                uuid_mod.UUID(node_id),
                json.dumps(await _feldverpacke_wert(merged, workspace_id)),
                user_uuid,
            )
        else:
            # Plaintext-Backend: gezielter JSONB-Merge NUR auf process_graph —
            # alle übrigen Properties-Keys bleiben unangetastet.
            row = await conn.fetchrow(
                f"""
                UPDATE architecture_nodes
                   SET properties = properties || jsonb_build_object('process_graph', $3::jsonb),
                       updated_by = $4::uuid
                 WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
                 RETURNING {_NODE_PROJECTION}
                """,
                workspace_id,
                uuid_mod.UUID(node_id),
                json.dumps(graph),
                user_uuid,
            )
        if row is None:
            raise HTTPException(404, f"Prozess {node_id} nicht gefunden")

        eam_cache.invalidate_workspace(workspace_id)
        return {"node": _row_zu_dict(row, workspace_id), "process_graph": graph}


@router.delete("/processes/{node_id}")
async def delete_process(
    node_id: str,
    workspace_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Prozess löschen — Soft-Delete (Konvention deleted_at IS NULL)
    + Kaskaden-Soft-Delete aller Kanten des Prozesses, in derselben
    Transaktion (_eam_conn): der bump-rev-Trigger schreibt die Revision,
    alle Lese-Queries filtern deleted_at IS NULL (verschwindet sofort).
    RBAC-Mirror wie DELETE /nodes/{node_id}.
    """
    await _gate_schreibschutz(workspace_id)
    await _gate_schreibrechte(workspace_id, user)
    if not _ist_uuid(node_id):
        raise HTTPException(400, f"Ungültige node_id: {node_id}")
    async with _eam_conn(workspace_id, user) as conn:

        node = await _fetch_node(conn, workspace_id, node_id)
        if node is None:
            raise HTTPException(404, f"Prozess {node_id} nicht gefunden")
        if node["node_type"] != "Process":
            raise HTTPException(
                400, f"Knoten {node_id} ist kein Process (war {node['node_type']})")

        # RBAC (App-Level-Mirror der RLS-Policies, Pool = BYPASSRLS-Owner)
        if not _darf_node_loeschen(node, workspace_id, user):
            raise HTTPException(
                403,
                "Löschen nur durch Admin oder Owner (Business/Data/IT/AI-Owner)",
            )

        row = await conn.fetchrow(
            """
            UPDATE architecture_nodes
               SET deleted_at = NOW(), updated_by = $3::uuid
             WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
             RETURNING id
            """,
            workspace_id,
            uuid_mod.UUID(node_id),
            user.get("id") if _ist_uuid(user.get("id", "")) else None,
        )
        if row is None:
            raise HTTPException(404, f"Prozess {node_id} nicht gefunden")

        kanten = await conn.fetch(
            """
            UPDATE architecture_edges
               SET deleted_at = NOW(), updated_at = NOW()
             WHERE workspace_id = $1
               AND (source_id = $2::uuid OR target_id = $2::uuid)
               AND deleted_at IS NULL
             RETURNING id
            """,
            workspace_id,
            uuid_mod.UUID(node_id),
        )

        eam_cache.invalidate_workspace(workspace_id)
        return {
            "geloescht": True,
            "id": node_id,
            "edges_geloescht": len(kanten),
        }


# =============================================================================
# v008 §4.2: Public Workspace — Deep-Clone in den Arbeitsbereich
# =============================================================================

# Feste UUID des Public Workspace (bereits in der Registry; Konzept v008 §4.2).
_PUBLIC_WS_ID = "a1b2c3d4-0000-0000-0000-000000000001"


class PublicCloneAnfrage(BaseModel):
    """Body für POST /api/eam/public-clone (Ziel = eigener Workspace).

    t_e6bb502e: `node_id` optional — ist es gesetzt, wird NUR der
    ltree-Teilbaum dieses Public-Knotens geklont (Per-Knoten-Button,
    Konzept §4.2 Schritt 1); ohne `node_id` werden alle Vorlagen-Wurzel-
    bäume kopiert (bisheriges Verhalten, UserMenu-Button).
    """
    workspace_id: str
    node_id: str | None = None


@router.post("/public-clone")
async def public_vorlagen_kopieren(
    anfrage: PublicCloneAnfrage,
    user: dict = Depends(get_current_user),
) -> dict:
    """Public-Vorlagen atomar in den Ziel-Workspace kopieren.

    v008 §4.2 „In meinen Workspace kopieren": liest aus dem Public-Schema
    (a1b2c3d4-...) die Nicht-gelöschten Knoten samt Kanten — bei gegebener
    `node_id` nur deren ltree-Teilbaum, sonst alle —, erzeugt einen
    deterministischen UUID-Mapping-Table und schreibt die Kopien in das
    Schema des Ziel-Workspaces. Der aufrufende Nutzer wird als Business-/
    IT-Owner gesetzt. RLS-Policies werden auf BEIDEN Seiten sauber bedient:
    Lesen mit GUC 'public', Schreiben mit GUC des Ziel-Workspaces.

    t_e6bb502e (Konzept §4.2 Schritt 3): Erzeugt im Ziel-Workspace einen
    abgeschlossenen eam_kanban_tasks-Audit-Eintrag
    (DEV_MUTATION / COMPLETED, Titel „Importiert aus Public Vorlagen: <Name>")
    für den lückenlosen Audit-Trail.
    """
    ziel_ws = str(anfrage.workspace_id or "").strip()
    try:
        uuid_mod.UUID(ziel_ws)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {ziel_ws}") from exc
    if ziel_ws == _PUBLIC_WS_ID:
        # Der Public Workspace selbst bleibt read-only für alle.
        raise HTTPException(403,
                            "Der Public Workspace kann nicht in sich selbst kopiert werden")
    # t_e6bb502e: Der Aufrufer braucht Schreibrechte im ZIEL-Workspace
    # (Membership admin/owner/member) — sonst könnte jeder in fremde
    # Workspaces klonen.
    await _gate_schreibrechte(ziel_ws, user)

    # t_e6bb502e: Optionaler Per-Knoten-Clone — node_id muss im Public-
    # Workspace existieren (und darf nicht gelöscht sein).
    knoten_id: str | None = None
    vorlage_name = "Public Vorlagen"
    if anfrage.node_id:
        try:
            knoten_id = str(uuid_mod.UUID(str(anfrage.node_id).strip()))
        except ValueError as exc:
            raise HTTPException(400, f"Ungültige node_id: {anfrage.node_id}") from exc

    pub_schema = await database.workspace_schema_name(_PUBLIC_WS_ID)
    if pub_schema == database._SHARED_DATA_SCHEMA or not database.workspace_schema_gueltig(pub_schema):
        raise HTTPException(404, "Public Workspace (Schema) nicht verfügbar")
    ziel_schema = await database.workspace_schema_name(ziel_ws)
    if ziel_schema in (database._SHARED_DATA_SCHEMA, pub_schema) \
            or not database.workspace_schema_gueltig(ziel_schema):
        raise HTTPException(404, "Ziel-Workspace (Schema) nicht verfügbar")

    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "PostgreSQL nicht konfiguriert")

    # ---- 1) Lesen: Public-Knoten + Kanten (RLS-GUC auf public) ----
    async with pool.acquire() as con:
        async with con.transaction():
            await _set_rls_gucs(con, _PUBLIC_WS_ID, user)
            if knoten_id is not None:
                wurzel = await con.fetchrow(
                    f"SELECT id, hierarchy_path, name FROM \"{pub_schema}\".architecture_nodes "
                    "WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL",
                    uuid_mod.UUID(_PUBLIC_WS_ID), uuid_mod.UUID(knoten_id))
                if wurzel is None:
                    raise HTTPException(404, "Vorlagen-Knoten nicht im Public Workspace gefunden")
                vorlage_name = str(wurzel["name"] or "Vorlage")
                # ltree-Teilbaum des Wurzelknotens (Konzept §4.2 Schritt 1)
                quell_nodes = await con.fetch(
                    f"SELECT * FROM \"{pub_schema}\".architecture_nodes "
                    "WHERE workspace_id = $1 AND deleted_at IS NULL "
                    "AND hierarchy_path <@ $2::ltree",
                    uuid_mod.UUID(_PUBLIC_WS_ID), wurzel["hierarchy_path"])
            else:
                quell_nodes = await con.fetch(
                    f"SELECT * FROM \"{pub_schema}\".architecture_nodes "
                    "WHERE workspace_id = $1 AND deleted_at IS NULL",
                    uuid_mod.UUID(_PUBLIC_WS_ID))
            quell_edges = await con.fetch(
                f"SELECT * FROM \"{pub_schema}\".architecture_edges "
                "WHERE workspace_id = $1 AND deleted_at IS NULL",
                uuid_mod.UUID(_PUBLIC_WS_ID))
    if not quell_nodes:
        return {"kopiert": 0, "edges_kopiert": 0,
                "source_workspace_id": _PUBLIC_WS_ID,
                "target_workspace_id": ziel_ws,
                "vorlage": vorlage_name}

    # ---- 2) Ziel-Kurzname für frische hierarchy_path-Erzeugung ----
    ziel_short = ziel_schema.removeprefix("julyve_ws_") or "ziel"
    # t_e6bb502e: Bei Per-Knoten-Clone bleibt die relative Verschachtelung
    # des Teilbaums erhalten (Konzept §4.2 Schritt 2: „ltree-Pfade auf das
    # Ziel-Schema umgeschrieben") — nur der Wurzel-Präfix wird ersetzt.
    quelle_root_pfad: str | None = None
    if knoten_id is not None and quell_nodes:
        for _n in quell_nodes:
            if str(_n["id"]) == knoten_id:
                quelle_root_pfad = str(_n["hierarchy_path"])
                break

    def _props_dict(roh) -> dict:
        """asyncpg liefert JSONB als String — tolerant dekodieren."""
        if roh is None:
            return {}
        if isinstance(roh, dict):
            return roh
        if isinstance(roh, str):
            try:
                d = json.loads(roh)
                return d if isinstance(d, dict) else {}
            except ValueError:
                return {}
        return {}

    erstellt_von = user.get("id", "")
    owner_uuid = uuid_mod.UUID(erstellt_von) if _ist_uuid(erstellt_von) else None

    # ---- 3a) Idempotenz (D3-Fix): bereits geklonte Vorlagen-Knoten erkennen.
    # Jede Kopie trägt `clone_source_workspace_id` + `clone_quelle_id` in den
    # properties; existiert ein Eintrag mit derselben Quell-ID im Ziel-Workspace,
    # wird er NICHT erneut erzeugt (2. Klick auf 'Public Vorlagen kopieren'
    # erzeugt keine Duplikate mehr). Das Mapping verbindet die Kanten dann mit
    # den BESTEHENDEN Kopien.
    bestand: dict[str, uuid_mod.UUID] = {}
    async with _eam_conn(ziel_ws, user) as zcon:
        zeilen = await zcon.fetch(
            f"""SELECT id, properties->>'clone_quelle_id' AS quelle_id
                  FROM "{ziel_schema}".architecture_nodes
                 WHERE workspace_id = $1 AND deleted_at IS NULL
                   AND properties->>'clone_source_workspace_id' = $2
                   AND properties->>'clone_quelle_id' IS NOT NULL""",
            uuid_mod.UUID(ziel_ws), _PUBLIC_WS_ID)
        for z in zeilen:
            qid = z["quelle_id"]
            if qid:
                try:
                    bestand[qid] = uuid_mod.UUID(str(z["id"]))
                except ValueError:
                    continue

    mapping: dict[uuid_mod.UUID, uuid_mod.UUID] = {}
    kopiert = 0
    uebersprungen = 0
    edges_kopiert = 0

    # ---- 3) Schreiben: Kopien ins Ziel-Schema (RLS-GUC auf Ziel) ----
    async with _eam_conn(ziel_ws, user) as zcon:
        for n in quell_nodes:
            alt_id = n["id"]
            vorhanden = bestand.get(str(alt_id))
            if vorhanden is not None:
                # D3-Fix: Quelle war schon geklont — keine zweite Kopie.
                mapping[alt_id] = vorhanden
                uebersprungen += 1
                continue
            neu_id = uuid_mod.uuid4()
            if neu_id in mapping.values():
                neu_id = uuid_mod.uuid4()
            mapping[alt_id] = neu_id
            # Frischer Pfad: Wurzel neu (root.<ws>.<typ>.<hex>) — Nachfahren
            # behalten ihre relative Verschachtelung unter der neuen Wurzel
            # (t_e6bb502e, Konzept §4.2 „ltree-Pfade umgeschrieben").
            neuer_pfad = f"root.{ziel_short}.{n['node_type']}.{neu_id.hex}"
            if quelle_root_pfad:
                _qp = str(n["hierarchy_path"] or "")
                if _qp.startswith(quelle_root_pfad) and len(_qp) > len(quelle_root_pfad):
                    neuer_pfad = neuer_pfad + _qp[len(quelle_root_pfad):]
            props = _props_dict(n["properties"])
            # D3-Fix: Herkunft stempeln, damit künftige Klicks idempotent sind.
            props["clone_source_workspace_id"] = _PUBLIC_WS_ID
            props["clone_quelle_id"] = str(alt_id)
            await zcon.execute(
                f"""
                INSERT INTO "{ziel_schema}".architecture_nodes
                    (id, workspace_id, node_type, layer, name, description,
                     hierarchy_path, status, properties,
                     business_owner_id, it_owner_id, created_by, updated_by)
                VALUES ($1, $2, $3, $4, $5, $6, $7::ltree, $8,
                        COALESCE($9::jsonb, '{{}}'::jsonb),
                        $10, $10, $10, $10)
                """,
                neu_id,
                uuid_mod.UUID(ziel_ws),
                n["node_type"], n["layer"], n["name"], n["description"],
                neuer_pfad, n["status"],
                json.dumps(props),
                owner_uuid,
            )
            kopiert += 1
        for e in quell_edges:
            src = mapping.get(e["source_id"])
            tgt = mapping.get(e["target_id"])
            if src is None or tgt is None:
                continue  # Kante verlässt den kopierten Teilbaum
            # D3-Fix: RETURNING zählt nur tatsächlich neu eingefügte Kanten —
            # ON-CONFLICT-Skips (schon vorhanden) laufen nicht in den Zähler.
            eingefuegt = await zcon.fetchval(
                f"""
                INSERT INTO "{ziel_schema}".architecture_edges
                    (workspace_id, source_id, target_id, source_type,
                     target_type, edge_type, properties)
                VALUES ($1, $2, $3, $4, $5, $6, COALESCE($7::jsonb, '{{}}'::jsonb))
                ON CONFLICT (workspace_id, source_id, target_id, edge_type) DO NOTHING
                RETURNING id
                """,
                uuid_mod.UUID(ziel_ws), src, tgt,
                e["source_type"], e["target_type"], e["edge_type"],
                json.dumps(_props_dict(e["properties"])),
            )
            if eingefuegt is not None:
                edges_kopiert += 1

    eam_cache.invalidate_workspace(ziel_ws)

    # ---- 4) Audit-Trail (Konzept §4.2 Schritt 3, t_e6bb502e) ----
    # Abgeschlossener DEV_MUTATION-Task im Ziel-Workspace:
    # „Importiert aus Public Vorlagen: <Name>". Nur wenn tatsächlich
    # neue Knoten kopiert wurden (Idempotenz-Klicks erzeugen keinen
    # Audit-Spam). Tabelle liegt im App-Schema (PG_SCHEMA), NICHT im
    # Workspace-Schema — daher schema-qualifiziert.
    ziel_wurzel_id = None
    if knoten_id is not None:
        neu_root = mapping.get(uuid_mod.UUID(knoten_id))
        ziel_wurzel_id = str(neu_root) if neu_root is not None else None

    if kopiert > 0:
        app_schema = getattr(database, "PG_SCHEMA", "") or "public"
        titel = f"Importiert aus Public Vorlagen: {vorlage_name}"
        try:
            async with pool.acquire() as acon:
                await acon.execute(
                    f"""
                    INSERT INTO "{app_schema}".eam_kanban_tasks
                        (workspace_id, task_type, status, title, description,
                         created_by, assignee_id, task_payload, completed_at)
                    VALUES ($1::uuid, 'DEV_MUTATION', 'COMPLETED', $2, $3,
                            $4, $4, $5::jsonb, NOW())
                    """,
                    uuid_mod.UUID(ziel_ws), titel,
                    "Automatischer Deep-Clone aus dem Public Vorlagen-Workspace "
                    "(v009 §4.2): ltree-Teilbaum + Kanten, Aufrufer wurde "
                    "Business-/IT-Owner.",
                    str(user.get("id") or "user"),
                    json.dumps({
                        "public_clone": True,
                        "source_workspace_id": _PUBLIC_WS_ID,
                        "target_workspace_id": ziel_ws,
                        "vorlage": vorlage_name,
                        "quelle_knoten_id": knoten_id,
                        "knoten_kopiert": kopiert,
                        "kanten_kopiert": edges_kopiert,
                        "bereits_vorhanden": uebersprungen,
                    }),
                )
        except Exception as exc:  # noqa: BLE001 — Audit darf Clone nicht kippen
            logger.warning("public-clone Audit-Task fehlgeschlagen: %s", exc)

    return {
        "kopiert": kopiert,
        "edges_kopiert": edges_kopiert,
        "bereits_vorhanden": uebersprungen,
        "source_workspace_id": _PUBLIC_WS_ID,
        "target_workspace_id": ziel_ws,
        "vorlage": vorlage_name,
        "ziel_wurzel_id": ziel_wurzel_id,
    }
