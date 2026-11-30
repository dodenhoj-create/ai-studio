# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Workspace-Management API (v008) — Erstellen, Löschen, Mitglieder.

Endpoints (Prefix /api/workspaces, alle JWT-geschützt via get_current_user):
  POST   /api/workspaces                          — Workspace erstellen (name + tier)
  GET    /api/workspaces                          — Liste eigener Workspaces
                                                  (Rolle, Tier, Credits, Node-Count)
  DELETE /api/workspaces/{workspace_id}           — Workspace löschen (nur Owner,
                                                  DROP SCHEMA CASCADE; public ist
                                                  NIEMALS löschbar)
  GET    /api/workspaces/{workspace_id}/members   — Mitgliederliste (Member sichtbar)
  POST   /api/workspaces/{workspace_id}/invite    — Mitglied einladen (email + role)
  DELETE /api/workspaces/{workspace_id}/members/{user_id} — Mitglied entfernen
  PATCH  /api/workspaces/{workspace_id}/members/{user_id} — Rolle ändern

Die Member-Endpunkte nutzen die gleiche DB-Schicht wie die Phase-3-Verwaltung
unter /api/auth/workspaces/* (database.workspace_*), sind aber an den
v008-Workspace-Management-Flow (UserMenu) gekoppelt.
"""
from __future__ import annotations

import logging
import re
import uuid as uuid_mod

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import audit_log
from .. import database
from .eam import _user_anzeigenamen
from ..auth_middleware import get_current_user

router = APIRouter(prefix="/api/workspaces", tags=["workspace-mgmt"])

logger = logging.getLogger(__name__)

# Public Workspace (v008 §4.2, feste UUID) ist systemseitig read-only —
# er darf von NIEMANDEM gelöscht werden, auch nicht vom Owner-Konstrukt.
_PUBLIC_WORKSPACE_ID = "a1b2c3d4-0000-0000-0000-000000000001"

_ERLAUBTE_TIER = ("starter", "pro", "enterprise")
_ERLAUBTE_ROLLEN = ("admin", "member", "viewer")

# Phase 3 Feature 5 (Rollen-Delegation, OPTIONAL):
# Default = Owner macht alles. Optional delegiert der Owner Rollen an
# Workspace-Member:
#   owner              = alles (gebunden an workspaces.owner_user_id,
#                        virtuell angezeigt — Membership-Zeile bleibt 'admin')
#   admin              = alles ausser User-Verwaltung
#   compliance_officer = Compliance-Config editieren
#   developer          = Apps bauen
#   viewer             = nur lesen
# 'member' bleibt als Legacy-Wert der 0004-Migration setzbar (alter
# PATCH-Endpoint schreibt ihn weiter).
ROLLEN_DELEGATION = (
    "owner", "admin", "compliance_officer", "developer", "viewer", "member",
)
ROLLEN_DELEGATION_SETZBAR = ("admin", "compliance_officer", "developer",
                             "viewer", "member")

_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class WorkspaceCreateAnfrage(BaseModel):
    name: str
    tier: str = "starter"          # starter | pro | enterprise


class WorkspaceInviteAnfrage(BaseModel):
    email: str
    role: str = "member"           # admin | member | viewer


class WorkspaceRolleanfrage(BaseModel):
    role: str                      # admin | member | viewer


class WorkspaceRolleDelegationAnfrage(BaseModel):
    """PUT /api/workspaces/members/{member_id} — Feature 5 Rollen-Delegation."""
    role: str                      # owner|admin|compliance_officer|developer|viewer
    workspace_id: str | None = Field(None, max_length=64)  # Fallback falls nicht Query


# ---------------------------------------------------------------- Helfer


def _ws_id_validieren(workspace_id: str) -> str:
    """Workspace-ID als UUID validieren (400 bei Müll statt 500 in asyncpg)."""
    try:
        uuid_mod.UUID(workspace_id)
    except (ValueError, AttributeError, TypeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    return workspace_id


async def _ws_laden(workspace_id: str) -> dict:
    """Workspace aus der Registry laden (404 wenn unbekannt/gelöscht)."""
    info = await database.workspace_info_holen(workspace_id)
    if info is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    return info


async def _meine_membership(workspace_id: str, user_id: str) -> dict | None:
    """Aktive Membership des aufrufenden Users (None = kein Mitglied)."""
    return await database.workspace_membership_holen(workspace_id, user_id)


def _ist_verwalter(
    info: dict,
    membership: dict | None,
    user: dict,
) -> bool:
    """Admin-Check: Workspace-Owner, Membership-Rolle 'admin' oder globaler Admin."""
    if str(info.get("owner_user_id") or "") == str(user.get("id") or ""):
        return True
    if str(user.get("rolle") or "") == "admin":
        return True
    return bool(membership) and str(membership.get("role") or "") == "admin"  # type: ignore[return-value]


async def _node_zaehlen(pool: asyncpg.Pool, schema_name: str | None) -> int:
    """Anzahl aktiver Knoten im Workspace-Schema (best-effort, 0 bei Fehlern).

    Filter `deleted_at IS NULL`: Soft-Deleted-Knoten (t_2a4387b4) zählen
    nicht mit — konsistent zur Inventory-Anzeige.
    """
    if not schema_name:
        return 0
    name = str(schema_name)
    try:
        if database.workspace_schema_gueltig(name):
            return int(await pool.fetchval(
                f'SELECT count(*) FROM "{name}".architecture_nodes '
                f"WHERE deleted_at IS NULL"))
        return 0
    except Exception as e:  # noqa: BLE001 — Anzeige darf nie 500n
        logger.warning("Node-Count für %s fehlgeschlagen: %s", name[:32], e)
        return 0


# ---------------------------------------------------------------- CRUD


@router.post("", status_code=201)
async def post_workspace(
    anfrage: WorkspaceCreateAnfrage,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Neuen Workspace erstellen (§9.1).

    Legt Registry-Row (julyve_enterprise.workspaces) + Data-Schema
    (create_workspace_schema → julyve_ws_<uuid8>) + Owner-Membership
    (role='admin') in einem Rutsch an — komplett via
    database.workspace_erstellen().
    """
    name = (anfrage.name or "").strip()
    if not name or len(name) > 100:
        raise HTTPException(422, "Name erforderlich (max. 100 Zeichen)")
    if anfrage.tier not in _ERLAUBTE_TIER:
        raise HTTPException(
            422, f"Ungültiges Tier: {anfrage.tier} "
                 f"(erlaubt: {', '.join(_ERLAUBTE_TIER)})")
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")

    user_id = str(aktueller.get("id") or "")
    if not user_id:
        raise HTTPException(401, "Kein gültiger User")

    tier_status = "active"
    ergebnis = await database.workspace_erstellen(
        name, user_id, tier=anfrage.tier, tier_status=tier_status)
    logger.info("Workspace erstellt: id=%s name=%r tier=%s durch=%s",
                ergebnis.get("id", "")[:8], name, anfrage.tier, user_id[:8])
    return ergebnis


@router.get("")
async def get_workspaces(
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Workspaces des Users mit Rolle, Tier, Credits und Node-Count.

    Zusätzlich wird der Public Workspace (tier='public') als implizite
    Lese-Membership (role='viewer') angehängt — dieselbe Konvention wie
    database.workspace_memberships_eines_users (v008 §4.2).
    """
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    user_id = str(aktueller.get("id") or "")

    rows = await pool.fetch(
        """
        SELECT w.id::text AS id, w.name AS name, w.tier::text AS tier,
               w.tier_status::text AS tier_status, w.schema_name AS schema_name,
               w.owner_user_id AS owner_user_id,
               w.credits_total, w.credits_remaining, w.created_at,
               m.role::text AS role
          FROM julyve_enterprise.workspaces w
          JOIN julyve_enterprise.workspace_memberships m
            ON m.workspace_id = w.id AND m.user_id = $1
           AND m.revoked_at IS NULL
         WHERE w.deleted_at IS NULL
         ORDER BY w.created_at
        """,
        user_id)

    liste: list[dict] = []
    for r in rows:
        d = dict(r)
        d["node_count"] = await _node_zaehlen(pool, d.get("schema_name"))
        if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
            d["created_at"] = d["created_at"].isoformat().replace("+00:00", "Z")
        for feld in ("credits_total", "credits_remaining"):
            d[feld] = int(d[feld]) if d.get(feld) is not None else None
        liste.append(d)

    # Public Workspace implizit (read-only) — fehlt er, als letzter Eintrag.
    try:
        pub = await pool.fetchrow(
            """
            SELECT w.id::text AS id, w.name AS name, w.tier::text AS tier,
                   w.tier_status::text AS tier_status,
                   w.schema_name AS schema_name,
                   w.owner_user_id AS owner_user_id,
                   w.credits_total, w.credits_remaining, w.created_at,
                   'viewer'::text AS role
              FROM julyve_enterprise.workspaces w
             WHERE w.tier = 'public' AND w.deleted_at IS NULL
             LIMIT 1
            """)
        if pub is not None:
            known = {str(w.get("id")) for w in liste}
            if str(pub["id"]) not in known:
                d = dict(pub)
                d["node_count"] = await _node_zaehlen(pool, d.get("schema_name"))
                if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
                    d["created_at"] = d["created_at"].isoformat().replace(
                        "+00:00", "Z")
                for feld in ("credits_total", "credits_remaining"):
                    d[feld] = int(d[feld]) if d.get(feld) is not None else None
                liste.append(d)
    except Exception as e:  # noqa: BLE001 — Public ist Zusatz, nicht Pflicht
        logger.warning("Public-Workspace-Liste fehlgeschlagen: %s", e)

    return {"workspaces": liste, "anzahl": len(liste)}


@router.delete("/{workspace_id}")
async def delete_workspace(
    workspace_id: str,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Workspace endgültig löschen.

    Nur der Owner (owner_user_id == aktueller User). Der Public Workspace
    (tier='public') kann NIEMALS gelöscht werden (403). Ablauf:
      1. Registry-Row laden (404 wenn unbekannt),
      2. DROP SCHEMA CASCADE (alle Data-Tabellen des Workspace),
      3. DELETE FROM workspaces — Memberships/Invitations/API-Keys werden via
         FK-CASCADE entfernt.
    """
    _ws_id_validieren(workspace_id)
    info = await _ws_laden(workspace_id)

    if str(info.get("tier") or "") == "public" or workspace_id == _PUBLIC_WORKSPACE_ID:
        raise HTTPException(403,
                            "Der Public Workspace (Vorlagen, read-only) kann "
                            "nicht gelöscht werden")
    if str(info.get("owner_user_id") or "") != str(aktueller.get("id") or ""):
        raise HTTPException(403, "Nur der Workspace-Owner darf den Workspace "
                                 "löschen")

    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")

    schema_name = info.get("schema_name") or None
    schema_gedroppt = False
    if (schema_name
            and database.workspace_schema_gueltig(str(schema_name))):
        # DROP SCHEMA CASCADE — Data-Tabellen (architecture_nodes etc.) +
        # Trigger/Policies verschwinden vollständig.
        try:
            async with pool.acquire() as con:
                await con.execute(
                    f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE')
            schema_gedroppt = True
        except Exception as e:  # noqa: BLE001 — DDL-Fehler = Abbruch
            logger.error("DROP SCHEMA %s fehlgeschlagen: %s", schema_name, e)
            raise HTTPException(
                500, f"Workspace-Schema konnte nicht gelöscht werden: {e}") from e

    # Befund im Test-DB-Schema: die Membership-Tabelle trägt in bestehenden
    # DBs KEINE FK zu workspaces (0004-Zielzustand wird erst bei frischen
    # DBs wirksam) — deshalb Membership-Zeilen EXPLIZIT löschen. Auf DBs mit
    # FK ist der DELETE ein harmloser No-Op (die Cascade hat sie schon weg).
    try:
        await pool.execute(
            "DELETE FROM julyve_enterprise.workspace_memberships "
            "WHERE workspace_id = $1::uuid",
            workspace_id)
    except Exception as e:  # noqa: BLE001 — falls Tabelle in Altbeständen fehlt
        logger.warning("Membership-Cleanup %s fehlgeschlagen: %s",
                       workspace_id[:8], e)

    await pool.execute(
        "DELETE FROM julyve_enterprise.workspaces WHERE id = $1::uuid",
        workspace_id)
    # Caches invalidieren (Schema-Lookup + Read-Only-Gate + DEK-Registry).
    database.schema_cache_leeren()
    database.dek_key_cache_leeren(workspace_id)
    database._ro_cache_leeren(workspace_id)

    logger.warning(
        "Workspace gelöscht: id=%s name=%r schema=%s gedroppt=%s durch=%s",
        workspace_id[:8], info.get("name"), schema_name, schema_gedroppt,
        str(aktueller.get("id"))[:8])
    return {
        "status": "deleted",
        "workspace_id": workspace_id,
        "name": info.get("name"),
        "schema_name": schema_name,
        "schema_gedroppt": schema_gedroppt,
    }


# ---------------------------------------------------------------- Members


@router.get("/{workspace_id}/members")
async def get_members(
    workspace_id: str,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Mitgliederliste des Workspaces (jedes aktive Mitglied darf lesen).

    Spalten je Reihe: user_id, email, name, member_role, status
    ('aktiv'|'eingeladen'), invited_at, accepted_at, api_keys_count.
    """
    _ws_id_validieren(workspace_id)
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    user_id = str(aktueller.get("id") or "")
    await _ws_laden(workspace_id)  # 404 für unbekannte Workspaces
    membership = await _meine_membership(workspace_id, user_id)
    # Globale Admins dürfen mitlesen; normale Nicht-Mitglieder nicht.
    if membership is None and str(aktueller.get("rolle") or "") != "admin":
        raise HTTPException(403, "Nur Workspace-Mitglieder sehen die "
                                 "Mitgliederliste")
    members = await database.workspace_members_auflisten(workspace_id)
    # Anzeigenamen mitliefern (B7-Muster) — das UI zeigt Namen statt IDs.
    pool = await database.get_pool()
    namen: dict[str, str] = {}
    if pool is not None:
        async with pool.acquire() as con:
            namen = await _user_anzeigenamen(con, [m.get("user_id") for m in members])
    for m in members:
        m["display_name"] = namen.get(str(m.get("user_id") or "")) or m.get("name")
    return {"members": members, "anzahl": len(members)}


# ---------------------------------------------------------------- Members
# Phase 3 Feature 5 (Rollen-Delegation, OPTIONAL). Default bleibt
# 'Owner macht alles'; die Endpunkte machen das Delegieren MOEGLICH.
# Der Owner eines Workspaces bleibt an workspaces.owner_user_id gebunden und
# wird in der Mitgliederliste virtuell als role='owner' angezeigt (die
# Membership-Zeile behält den 0004-Wert 'admin').


async def _normiere_owner_rolle(members: list[dict], owner_user_id: str) -> None:
    """Owner-Zeile virtuell auf role='owner' heben (Anzeige-Ebene)."""
    for m in members:
        if str(m.get("user_id") or "") == str(owner_user_id or ""):
            m["member_role"] = "owner"


@router.get("/members")
async def get_members_mit_rolle(
    workspace_id: str = Query(..., min_length=1, max_length=64,
                              description="Workspace-UUID"),
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """GET /api/workspaces/members?workspace_id=X — Mitgliederliste MIT Rollen.

    - sichtbar für jedes aktive Mitglied (und globale Admins)
    - Rollen der Delegation: owner | admin | compliance_officer | developer
      | viewer (+ Legacy 'member')
    - der Workspace-Owner erscheint als role='owner'
    """
    _ws_id_validieren(workspace_id)
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    user_id = str(aktueller.get("id") or "")
    info = await _ws_laden(workspace_id)  # 404 für unbekannte Workspaces
    membership = await _meine_membership(workspace_id, user_id)
    # Globale Admins dürfen mitlesen; normale Nicht-Mitglieder nicht.
    if membership is None and str(aktueller.get("rolle") or "") != "admin":
        raise HTTPException(403, "Nur Workspace-Mitglieder sehen die "
                                 "Mitgliederliste")
    owner_id = str(info.get("owner_user_id") or "")
    members = await database.workspace_members_auflisten(workspace_id)
    await _normiere_owner_rolle(members, owner_id)
    pool = await database.get_pool()
    namen: dict[str, str] = {}
    if pool is not None:
        async with pool.acquire() as con:
            namen = await _user_anzeigenamen(con, [m.get("user_id") for m in members])
    for m in members:
        m["display_name"] = namen.get(str(m.get("user_id") or "")) or m.get("name")
    logger.info("Workspace-Members (Delegation-View): ws=%s durch=%s (n=%d)",
                workspace_id[:8], user_id[:8] or "-", len(members))
    return {
        "workspace_id": workspace_id,
        "workspace_name": info.get("name"),
        "owner_user_id": owner_id,
        "ist_owner": owner_id == user_id,
        "rollen": list(ROLLEN_DELEGATION),
        "members": members,
        "anzahl": len(members),
    }


@router.put("/members/{member_id}")
async def put_member_rolle_delegation(
    member_id: str,
    anfrage: WorkspaceRolleDelegationAnfrage,
    workspace_id: str = Query(None, min_length=1, max_length=64,
                              description="Workspace-UUID"),
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """PUT /api/workspaces/members/{member_id} — Rolle aendern (Feature 5).

    VALIDIERUNG: NUR der Workspace-Owner (owner_user_id) darf Rollen
    aendern — delegierte Admins bekommen 403. member_id darf die
    Membership-Zeilen-ID ODER die user_id sein. 'owner' ist an den
    Workspace-Owner gebunden und kann nicht delegiert werden
    (Lock-out-Schutz; Ziel=Owner + role='owner' ist ein No-Op).
    """
    if not workspace_id:
        workspace_id = str(anfrage.workspace_id or "")
    if not workspace_id:
        raise HTTPException(422, "workspace_id erforderlich "
                                 "(Query oder Body)")
    _ws_id_validieren(workspace_id)
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    info = await _ws_laden(workspace_id)  # 404 für unbekannte Workspaces
    if str(info.get("tier") or "") == "public" or \
            workspace_id == _PUBLIC_WORKSPACE_ID:
        raise HTTPException(403, "Im Public Workspace können keine Rollen "
                                 "verändert werden")
    user_id = str(aktueller.get("id") or "")
    owner_id = str(info.get("owner_user_id") or "")
    if user_id != owner_id:
        raise HTTPException(403, "Nur der Workspace-Owner darf Rollen "
                                 "delegieren (Feature 5)")

    rolle = str(anfrage.role or "").strip().lower()
    # Owner-Erreichbarkeit: Ziel = Owner-Zeile?
    ist_owner_zeile = False
    target = await database.workspace_membership_holen(workspace_id, member_id)
    if target is not None:
        ist_owner_zeile = str(target.get("user_id") or "") == owner_id
    elif member_id == owner_id or owner_id.endswith(member_id):
        ist_owner_zeile = True  # owner_user_id-Präfix-Match (kurz-IDs)

    if ist_owner_zeile:
        if rolle == "owner":
            return {"status": "unveraendert", "workspace_id": workspace_id,
                    "user_id": owner_id, "member_id": member_id, "role": "owner"}
        raise HTTPException(400, "Die Rolle des Workspace-Owners bleibt "
                                 "immer 'owner' (Lock-out-Schutz)")
    if rolle == "owner":
        raise HTTPException(422, "Die Owner-Rolle ist an "
                                 "workspaces.owner_user_id gebunden und kann "
                                 "nicht delegiert werden")
    if rolle not in ROLLEN_DELEGATION_SETZBAR:
        raise HTTPException(422, f"Ungültige Rolle: {anfrage.role} "
                                 f"(erlaubt: {', '.join(ROLLEN_DELEGATION_SETZBAR)})")

    try:
        row = await database.workspace_membership_rolle_setzen_flex(
            workspace_id, member_id, rolle)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if row is None:
        raise HTTPException(404, "Membership nicht gefunden (oder bereits "
                                 "entfernt)")
    # Audit-Log pseudonymisiert (Saeule 4): Actor-UUID, nie Klartext.
    audit_log.log_event(
        workspace_id, user_id, "workspace.role_changed",
        {"user_id": row.get("user_id"), "role": rolle,
         "member_id": member_id}, severity="info")
    logger.info("Workspace-Rolle delegiert: ws=%s user=%s role=%s durch=%s",
                workspace_id[:8], str(row.get("user_id"))[:8], rolle,
                user_id[:8] or "-")
    return {
        "status": "aktualisiert",
        "workspace_id": workspace_id,
        "member_id": member_id,
        "user_id": row.get("user_id"),
        "membership_id": row.get("membership_id"),
        "role": rolle,
    }


async def _assert_verwalter(workspace_id: str, aktueller: dict) -> dict:
    """403, wenn der aufrufende User dem Workspace nicht verwalten darf."""
    info = await _ws_laden(workspace_id)
    membership = await _meine_membership(
        workspace_id, str(aktueller.get("id") or ""))
    if not _ist_verwalter(info, membership, aktueller):
        raise HTTPException(403,
                            "Nur Workspace-Admin/Owner darf Mitglieder "
                            "verwalten")
    return info


@router.post("/{workspace_id}/invite", status_code=201)
async def post_invite(
    workspace_id: str,
    anfrage: WorkspaceInviteAnfrage,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Mitglied einladen (email + role; Workspace-Admin/Owner erforderlich)."""
    _ws_id_validieren(workspace_id)
    if anfrage.role not in _ERLAUBTE_ROLLEN:
        raise HTTPException(422, f"Ungültige Rolle: {anfrage.role} "
                                 f"(erlaubt: {', '.join(_ERLAUBTE_ROLLEN)})")
    email = (anfrage.email or "").strip().lower()
    if not _EMAIL_RE.fullmatch(email):
        raise HTTPException(422, "Ungültige E-Mail-Adresse")
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    info = await _assert_verwalter(workspace_id, aktueller)
    if str(info.get("tier") or "") == "public":
        raise HTTPException(403, "In den Public Workspace kann nicht "
                                 "eingeladen werden (read-only Vorlagen)")
    try:
        ergebnis = await database.workspace_einladen(
            workspace_id, email, anfrage.role,
            str(aktueller.get("id") or "") or None)
    except ValueError as e:
        msg = str(e)
        if "nicht gefunden" in msg:
            raise HTTPException(404, msg)
        if "already exists" in msg or "duplicate" in msg:
            # Membership existiert bereits (UNIQUE workspace_id+user_id) —
            # konfliktfrei als 409 meldbar statt generischem 422.
            raise HTTPException(409, "Dieser User ist bereits Mitglied "
                                     "des Workspaces (Doppel-Einladung)")
        raise HTTPException(422, msg)

    # Mail-Flow ist bewusst nicht Teil dieses MVP-Endpoints (die Phase-3-
    # Einladung unter /api/auth/workspaces/*/invite deckt Mail ab).
    logger.info("Workspace-Einladung: ws=%s email=%s*** role=%s durch=%s",
                workspace_id[:8], email[:3], anfrage.role,
                str(aktueller.get("id"))[:8])
    return ergebnis


@router.post("/{workspace_id}/einladung/annehmen")
async def post_einladung_annehmen(
    workspace_id: str,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Eigene (offene) Membership aktivieren (accepted_at = now())."""
    _ws_id_validieren(workspace_id)
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    user_id = str(aktueller.get("id") or "")
    ok = await database.workspace_membership_akzeptieren(workspace_id, user_id)
    if not ok:
        raise HTTPException(
            409, "Keine offene Einladung für diesen Account in diesem "
                 "Workspace")
    memb = await database.workspace_membership_holen(workspace_id, user_id)
    return {"status": "aktiv", "workspace_id": workspace_id,
            "role": (memb or {}).get("role"), "user_id": user_id}


@router.delete("/{workspace_id}/members/{user_id}")
async def delete_member(
    workspace_id: str,
    user_id: str,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Mitglied entfernen (Workspace-Admin/Owner erforderlich).

    - Der Owner kann sich NICHT selbst entfernen (letzte Instanz).
    - Die Owner-Zeile (workspace.owner_user_id) kann nicht entfernt werden —
      das wäre ein Lock-out.
    """
    workspace_id = _ws_id_validieren(workspace_id)
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    info = await _assert_verwalter(workspace_id, aktueller)
    if info.get("tier") == "public":
        raise HTTPException(403, "Im Public Workspace können keine Mitglieder "
                                 "verwaltet werden")

    me = str(aktueller.get("id") or "")
    if user_id == me:
        raise HTTPException(400, "Der Owner kann sich nicht selbst entfernen "
                                 "(Workspace stattdessen löschen)")
    if user_id == str(info.get("owner_user_id") or ""):
        raise HTTPException(400, "Der Workspace-Owner kann nicht entfernt "
                                 "werden")
    membership = await database.workspace_membership_holen(workspace_id, user_id)
    if membership is None:
        raise HTTPException(404, "Membership nicht gefunden (oder bereits "
                                 "entfernt)")

    revoked = await database.workspace_membership_revoken(workspace_id, user_id)
    if not revoked:
        raise HTTPException(500, "Membership konnte nicht entfernt werden")
    logger.info("Workspace-Member entfernt: ws=%s user=%s durch=%s",
                workspace_id[:8], user_id[:8], me[:8])
    return {"status": "removed", "workspace_id": workspace_id,
            "user_id": user_id}


@router.patch("/{workspace_id}/members/{user_id}")
async def patch_member_rolle(
    workspace_id: str,
    user_id: str,
    anfrage: WorkspaceRolleanfrage,
    aktueller: dict = Depends(get_current_user),
) -> dict:
    """Rolle eines Mitglieds ändern (admin | member | viewer)."""
    _ws_id_validieren(workspace_id)
    if anfrage.role not in _ERLAUBTE_ROLLEN:
        raise HTTPException(422, f"Ungültige Rolle: {anfrage.role} "
                                 f"(erlaubt: {', '.join(_ERLAUBTE_ROLLEN)})")
    if await database.get_pool() is None:
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL")
    info = await _assert_verwalter(workspace_id, aktueller)
    if info.get("tier") == "public":
        raise HTTPException(403, "Im Public Workspace können keine Rollen "
                                 "geändert werden")

    if user_id == str(info.get("owner_user_id") or ""):
        if anfrage.role != "admin":
            raise HTTPException(400, "Die Rolle des Workspace-Owners bleibt "
                                     "immer 'admin' (Lock-out-Schutz)")

    ok = await database.workspace_membership_rolle_setzen(
        workspace_id, user_id, anfrage.role)
    if not ok:
        raise HTTPException(404, "Membership nicht gefunden (oder bereits "
                                 "entfernt)")
    logger.info("Workspace-Rolle geändert: ws=%s user=%s role=%s durch=%s",
                workspace_id[:8], user_id[:8], anfrage.role,
                str(aktueller.get("id"))[:8])
    return {"status": "aktualisiert", "workspace_id": workspace_id,
            "user_id": user_id, "role": anfrage.role}
