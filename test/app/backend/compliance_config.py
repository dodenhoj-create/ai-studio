# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Compliance-Config (Phase 2C Backend-Persistenz, 'Secure by Design' v1.1).

Konzept: C:/Data/privat/AI/projekte/AI-Studio/konzept/v009/
secure_by_design_konzept.md (v1.1, Kapitel 5) — Menuepunkt 1
"Compliance & Standards": Tier 2 Industry Preset + Tier 3 Company Rules.

Pro Workspace GENAU EINE Zeile in julyve_enterprise.compliance_config
(Migration 0019, idempotent via psql). Loest das localStorage-only Frontend
ab; das Frontend behaelt localStorage NUR NOCH als Fallback bei API-Fehlern
(complianceShared.ts Phase 2C).

Regeln (konzept Kapitel 7 "Was Secure by Design NICHT ist"):
- preset NUR logistik|pharma|finanzen|custom (Default: logistik, DB-CHECK
  + Modul-Validierung doppelt abgesichert).
- custom_rules NUR bekannte Baustein-IDs des Tier-3-Katalogs (KEIN
  Freitext — Bausteine werden zu deterministischen Policy-Regeln),
  dedupliziert, max 50.
- updated_by IMMER pseudonymisiert (audit_log.pseudonymisiere() —
  UUID-Pseudonym, nie Klarnamen, Saeule 4).
- RLS FORCE auf der Tabelle (0014-Muster): Policies binden an
  app.current_workspace_id — jede Query im Backend setzt diesen GUC
  transaktionslokal (SET LOCAL, init_request_context, Argon-Fix #2:
  Connection-Pooling-sicher).

Funktionen:
- get_config(workspace_id)                -> dict (Default-Row on-demand)
- update_config(workspace_id, preset, custom_rules, actor) -> dict
- init_default_config()                   -> dict (Startup-Hook in main.py)

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import json
import logging
import uuid as uuid_mod

from . import audit_log
from . import database

log = logging.getLogger(__name__)

# Tier-2-Presets (Frontend complianceShared.ts PRESETS; DB-CHECK in 0019).
_VALIDE_PRESETS = ("logistik", "pharma", "finanzen", "custom")
DEFAULT_PRESET = "logistik"

# Tier-3-Grenzwert: 15 Bausteine im Katalog, Puffer fuer kuenftige Kategorien.
MAX_CUSTOM_RULES = 50

# Baustein-Katalog (Tier 3) — IDENTISCH zum Frontend complianceShared.ts
# (BAUSTEIN_KATEGORIEN, Kategorien Netzwerk/Datenbank/Logging/Verschluesselung).
# custom_rules duerfen NUR diese IDs enthalten: jedes Element wird zu einer
# deterministischen Policy-Regel, Freitext ist konzept-fern ausgeschlossen.
BAUSTEIN_IDS = frozenset({
    # Netzwerk (mTLS/PKI-Erweiterung: Internal CA, Konzept v1.1 Saeule 5)
    "netz_mtls", "netz_ca_required", "netz_cert_rotation", "a2a_mtls",
    "netz_https", "netz_whitelist",
    # Datenbank
    "db_onprem", "db_no_cloud", "db_pooling",
    # Logging
    "log_worm", "log_pseudonym", "log_retention_7j",
    # Verschluesselung
    "enc_rotation_90", "enc_byok", "enc_no_shared_keys",
})

_CONFIG_SQL = (
    "SELECT workspace_id::text AS workspace_id, preset, custom_rules, "
    "updated_by, updated_at, created_at "
    "FROM julyve_enterprise.compliance_config "
)


class ConfigFehler(ValueError):
    """Ungueltiger Preset/custom_rules/workspace_id -> HTTP 422 im Router."""


# ---------------------------------------------------------------------------
# Validierung
# ---------------------------------------------------------------------------

def valide_workspace_id(workspace_id: str) -> str:
    """workspace_id streng als UUID validieren (kein Slug/Freitext in DB-FK)."""
    text = str(workspace_id or "").strip()
    try:
        uuid_mod.UUID(text)
    except (ValueError, AttributeError) as e:
        raise ConfigFehler(
            "workspace_id muss eine gueltige UUID sein "
            f"(bekommen: {text[:32]!r})") from e
    return text


def normalisiere(preset: str | None,
                 custom_rules: list | None) -> tuple[str, list[str], list[str]]:
    """Preset + custom_rules validieren/deduplizieren (kein Freitext).

    Returns (preset, regeln, duplikate) — duplikate nur fuer Audit-Details;
    Reihenfolge der Erst-Wahl bleibt erhalten.
    """
    preset_text = str(preset or "").strip().lower()
    if preset_text not in _VALIDE_PRESETS:
        raise ConfigFehler(
            f"Ungueltiger Preset {preset_text!r} — erlaubt: "
            f"{', '.join(_VALIDE_PRESETS)}")
    roh = list(custom_rules or [])
    if not all(isinstance(r, str) for r in roh):
        raise ConfigFehler("custom_rules muessen eine Liste von Strings sein "
                           "(Baustein-IDs, kein Freitext)")
    if len(roh) > MAX_CUSTOM_RULES:
        raise ConfigFehler(
            f"Zu viele custom_rules ({len(roh)}) — max {MAX_CUSTOM_RULES} "
            "Bausteine erlaubt")
    unbekannt = sorted({r for r in roh if r not in BAUSTEIN_IDS})
    if unbekannt:
        raise ConfigFehler(
            "Unbekannte Baustein-IDs (kein Freitext erlaubt, nur Katalog): "
            + ", ".join(unbekannt[:8]))
    regeln: list[str] = []
    duplikate: list[str] = []
    for baustein in roh:
        if baustein in regeln:
            duplikate.append(baustein)
        else:
            regeln.append(baustein)
    return preset_text, regeln, duplikate


# ---------------------------------------------------------------------------
# Interne Helfer
# ---------------------------------------------------------------------------

async def _pool():
    """DB-Pool (oder ConfigFehler — die Tabelle lebt ohnehin in PostgreSQL)."""
    pool = await database.get_pool()
    if pool is None:
        raise ConfigFehler(
            "PostgreSQL-Pool nicht verfuegbar (compliance_config braucht "
            "DATABASE_URL)")
    return pool


async def _kontext_setzen(con, workspace_id: str) -> None:
    """RLS-GUC transaktionslokal setzen (0019-FORCE: ohne GUC liefert
    SELECT nichts). init_request_context (0006) vorziehen; Fallback:
    direkte set_config-Calls (is_local=true — identische Semantik)."""
    try:
        await con.execute(
            "SELECT julyve_enterprise.init_request_context("
            "$1, $2::uuid, $3, $4, $5, $6)",
            "julyve_enterprise", workspace_id, "", "viewer", "", False)
    except Exception as e:  # noqa: BLE001 — 0006 evtl. nicht bereit
        log.warning("init_request_context nicht nutzbar (%s) — Fallback auf "
                    "set_config (SET LOCAL).", e)
        await con.execute(
            "SELECT set_config('app.current_workspace_id', $1, true)",
            workspace_id)


def _iso(wert) -> str | None:
    """asyncpg-Datetime -> ISO-String (+00:00 -> Z, Router-Vertrag)."""
    if wert is not None and hasattr(wert, "isoformat"):
        return wert.isoformat().replace("+00:00", "Z")
    return wert


def _row_config(row) -> dict:
    """asyncpg-Zeile -> dict-Vertrag des Routers (custom_rules als Liste)."""
    regeln = row["custom_rules"]
    if isinstance(regeln, str):
        try:
            regeln = json.loads(regeln)
        except json.JSONDecodeError:
            regeln = []
    if not isinstance(regeln, list):
        regeln = []
    return {
        "workspace_id": row["workspace_id"],
        "preset": row["preset"],
        "custom_rules": regeln,
        "updated_by": row["updated_by"],
        "updated_at": _iso(row["updated_at"]),
        "created_at": _iso(row["created_at"]),
    }


def _diff_vorher_nachher(vorher: dict, preset: str,
                         regeln: list[str]) -> dict:
    """Vorher/Nachher-Difference fuer die Audit-Details (Saeule 4)."""
    alte_regeln = vorher.get("custom_rules") or []
    alte_set = set(alte_regeln)
    neue_set = set(regeln)
    return {
        "preset_vorher": vorher.get("preset"),
        "preset_nachher": preset,
        "rules_added": [r for r in regeln if r not in alte_set],
        "rules_removed": [r for r in alte_regeln if r not in neue_set],
    }


# ---------------------------------------------------------------------------
# OEffentliche API (Router compliance.py + Startup-Hook main.py)
# ---------------------------------------------------------------------------

async def get_config(workspace_id: str) -> dict:
    """Konfiguration eines Workspaces laden; Default-Row on-demand anlegen.

    Keine Zeile + Workspace bekannt -> Default (logistik, leere Rules)
    anlegen (ON CONFLICT DO NOTHING, dann neu lesen — paralleler Insert).
    Workspace unbekannt/nicht-UUID -> ConfigFehler (Router: 422).
    """
    ws = valide_workspace_id(workspace_id)
    pool = await _pool()
    async with pool.acquire() as con:
        async with con.transaction():
            await _kontext_setzen(con, ws)
            row = await con.fetchrow(_CONFIG_SQL + "WHERE workspace_id = $1::uuid", ws)
            if row is None:
                bekannt = await con.fetchval(
                    "SELECT 1 FROM julyve_enterprise.workspaces "
                    "WHERE id = $1::uuid AND deleted_at IS NULL", ws)
                if bekannt is None:
                    raise ConfigFehler(f"Workspace nicht gefunden: {ws[:8]}…")
                row = await con.fetchrow(
                    "INSERT INTO julyve_enterprise.compliance_config "
                    "(workspace_id) VALUES ($1::uuid) "
                    "ON CONFLICT (workspace_id) DO NOTHING "
                    "RETURNING workspace_id::text AS workspace_id, preset, "
                    "custom_rules, updated_by, updated_at, created_at", ws)
                if row is None:
                    row = await con.fetchrow(
                        _CONFIG_SQL + "WHERE workspace_id = $1::uuid", ws)
    if row is None:  # defensiv — transaction-committed Row verpflichtend
        raise ConfigFehler(f"compliance_config-Zeile fehlt fuer {ws[:8]}…")
    return _row_config(row)


async def update_config(workspace_id: str, preset: str | None,
                        custom_rules: list | None, actor: str | None) -> dict:
    """Preset + custom_rules speichern (updated_by pseudonymisiert) + Audit.

    Validierung VOR dem Schreiben (ConfigFehler -> Router 422); der
    audit-Eintrag ('compliance.config_updated', pseudonymisierter Actor)
    entsteht NUR bei erfolgreichem Commit.
    """
    preset_text, regeln, duplikate = normalisiere(preset, custom_rules)
    ws = valide_workspace_id(workspace_id)
    pool = await _pool()
    async with pool.acquire() as con:
        async with con.transaction():
            await _kontext_setzen(con, ws)
            vorher_zeile = await con.fetchrow(
                _CONFIG_SQL + "WHERE workspace_id = $1::uuid", ws)
            if vorher_zeile is None:
                bekannt = await con.fetchval(
                    "SELECT 1 FROM julyve_enterprise.workspaces "
                    "WHERE id = $1::uuid AND deleted_at IS NULL", ws)
                if bekannt is None:
                    raise ConfigFehler(f"Workspace nicht gefunden: {ws[:8]}…")
                row = await con.fetchrow(
                    "INSERT INTO julyve_enterprise.compliance_config "
                    "(workspace_id, preset, custom_rules, updated_by) "
                    "VALUES ($1::uuid, $2, $3::jsonb, $4) "
                    "RETURNING workspace_id::text AS workspace_id, preset, "
                    "custom_rules, updated_by, updated_at, created_at",
                    ws, preset_text, json.dumps(regeln),
                    audit_log.pseudonymisiere(actor))
                diff = {"preset_vorher": None, "preset_nachher": preset_text,
                        "rules_added": list(regeln), "rules_removed": []}
            else:
                diff = _diff_vorher_nachher(_row_config(vorher_zeile),
                                            preset_text, regeln)
                row = await con.fetchrow(
                    "UPDATE julyve_enterprise.compliance_config "
                    "SET preset = $2, custom_rules = $3::jsonb, "
                    "updated_by = $4, updated_at = now() "
                    "WHERE workspace_id = $1::uuid "
                    "RETURNING workspace_id::text AS workspace_id, preset, "
                    "custom_rules, updated_by, updated_at, created_at",
                    ws, preset_text, json.dumps(regeln),
                    audit_log.pseudonymisiere(actor))
    if row is None:
        raise ConfigFehler(f"compliance_config-Zeile fehlt fuer {ws[:8]}…")
    erg = _row_config(row)
    details = {**diff, "custom_rules_count": len(erg["custom_rules"]),
               "dedupliziert": duplikate}
    audit_log.log_event(
        ws, actor, "compliance.config_updated", details, severity="info")
    log.info("[compliance-config] ws=%s preset=%s rules=%d", ws[:8],
             erg["preset"], len(erg["custom_rules"]))
    return erg


async def init_default_config() -> dict:
    """Default-Zeilen fuer ALLE Workspaces idempotent anlegen (Startup-Hook).

    Workspace-Loop mit je eigener Transaktion + Tenant-GUC: die RLS-INSERT-
    Policy prueft app.current_workspace_id gegen die neue Zeile. Bestehende
    Zeilen werden NICHT angeruehrt (ON CONFLICT DO NOTHING — gespeicherte
    Nutzer-Konfiguration bleibt unberuehrt).
    """
    pool = await database.get_pool()
    if pool is None:
        log.warning("init_default_config: kein Pool — compliance_config "
                    "Defaults nicht angelegt.")
        return {"workspaces": 0, "erstellt": 0, "kein_pool": True}
    async with pool.acquire() as con:
        ws_zeilen = await con.fetch(
            "SELECT id::text AS id FROM julyve_enterprise.workspaces "
            "WHERE deleted_at IS NULL ORDER BY id")
    erstellt = 0
    for ws_zeile in ws_zeilen:
        ws = str(ws_zeile["id"])
        try:
            async with pool.acquire() as con:
                async with con.transaction():
                    await _kontext_setzen(con, ws)
                    status = await con.execute(
                        "INSERT INTO julyve_enterprise.compliance_config "
                        "(workspace_id) VALUES ($1::uuid) "
                        "ON CONFLICT (workspace_id) DO NOTHING", ws)
                    if status == "INSERT 0 1":
                        erstellt += 1
        except Exception as e:  # noqa: BLE001 — pro Workspace isoliert
            log.error("compliance_config-Default fuer %s… fehlgeschlagen: %s",
                      ws[:8], e)
    log.info("compliance_config-Defaults geprueft: %d Workspaces, "
             "%d Zeilen neu angelegt", len(ws_zeilen), erstellt)
    return {"workspaces": len(ws_zeilen), "erstellt": erstellt}
