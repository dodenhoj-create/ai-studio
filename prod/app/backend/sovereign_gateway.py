# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Sovereign AI Gateway (Sprint 3.1, v005 §4.2.4).

Multi-Provider-LLM-Routing für das KI-Entwicklung-Backend:
- Aufgaben-Klassen (chat/verfeinern/codegen/...) → Provider-Kette.
- Default: ollama-cloud (Dev-Ersatz für Mistral EU — im Test-Container
  ist kein Mistral-Key konfiguriert; das Routing-Framework akzeptiert
  mistral-eu als Provider, sobald der Key existiert).
- BYOK-Provider: azure-openai (GPT-6), aws-bedrock (Claude 4.5),
  on-prem-vllm, openrouter (bestehender Fallback).
- Workspace-Settings: `workspaces.settings.ai_routing` pro Task-Typ
  (JSON-Dokument — Provider-Override pro Workspace).
- PII-Scrubber & Secret-Redactor vor jedem externen Call (pii_scrubber.py).
- Token-Accounting in `architecture_nodes.token_usage_stats` (JSONB).
- Circuit Breaker pro Provider (Timeout/429 → OPEN für COOLDOWN-Sekunden;
  Fallback zum nächsten Provider — Ziel < 200 ms Umschaltzeit).

Schnittstelle (rückwärtskompatibel):
- `route(nachrichten, task_type, workspace_id, temperatur, max_tokens, user_id)`
  → (content, route_info)
- Bestehende Aufrufer (chat/generator/main) rufen weiterhin llm.chat*;
  die Endpunkte /api/ai/gateway/* und /api/more/assistant nutzen route().

Circuit-Breaker-State: in-process (dict) — Redis-Sync ist bewusst NICHT
Teil des Sprints (Multi-Node-Breaker-SharedState folgt bei Multi-Host).
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import database, pii_scrubber, pii_tokenizer
from .config import (LLM_BASE_URL, LLM_MAX_TOKENS_CHAT, LLM_TIMEOUT,
                     OPENROUTER_API_KEY, OPENROUTER_BASE_URL)
from .llm import LLMFehler, chat as _llm_chat, call_openrouter, list_ollama_models

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- Konstanten

# Aufgaben-Klassen (v005 §4.2.4): keys = task_type in ai_routing-Settings.
TASK_TYPES = ("chat", "verfeinern", "codegen", "analyse")

# Provider-Registry: id → (Beschreibung, konfigurierender ENV-Key-Name).
# Ein Provider ist "verfügbar", wenn sein ENV-Key gesetzt ist (BYOK) bzw.
# der Default-Provider immer (ollama-cloud im Dev, mistral-eu in Prod).
PROVIDER_INFO: dict[str, dict[str, str]] = {
    "ollama-cloud": {
        "beschreibung": "ollama-cloud (Dev/Default, OpenAI-kompatibel)",
        "env_key": "OLLAMA_API_KEY",
        "base_url_env": "KI_LLM_BASE_URL",
        "default_model_env": "KI_LLM_MODEL",
    },
    "mistral-eu": {
        "beschreibung": "Mistral EU (Paris, ZDR) — Prod-Default",
        "env_key": "MISTRAL_API_KEY",
        "base_url_env": "MISTRAL_BASE_URL",
        "default_model_env": "MISTRAL_MODEL",
    },
    "azure-openai": {
        "beschreibung": "Azure OpenAI (BYOK, GPT-6/5.4)",
        "env_key": "AZURE_OPENAI_API_KEY",
        "base_url_env": "AZURE_OPENAI_BASE_URL",
        "default_model_env": "AZURE_OPENAI_MODEL",
    },
    "aws-bedrock": {
        "beschreibung": "AWS Bedrock (BYOK, Claude 4.5)",
        "env_key": "AWS_BEDROCK_API_KEY",
        "base_url_env": "AWS_BEDROCK_BASE_URL",
        "default_model_env": "AWS_BEDROCK_MODEL",
    },
    "on-prem-vllm": {
        "beschreibung": "On-Prem vLLM (air-gapped, Qwen/Llama)",
        "env_key": "VLLM_API_KEY",
        "base_url_env": "VLLM_BASE_URL",
        "default_model_env": "VLLM_MODEL",
    },
    "openrouter": {
        "beschreibung": "OpenRouter (Fallback, kostenpflichtig)",
        "env_key": "OPENROUTER_API_KEY",
        "base_url_env": "OPENROUTER_BASE_URL",
        "default_model_env": "OPENROUTER_MODEL",
    },
}

# Default-Kette je Aufgaben-Klasse (ohne Workspace-Override).
DEFAULT_CHAINS: dict[str, list[str]] = {
    "chat": ["ollama-cloud", "openrouter"],
    "verfeinern": ["ollama-cloud", "openrouter"],
    "codegen": ["ollama-cloud", "openrouter"],
    "analyse": ["ollama-cloud", "openrouter"],
}

# ---------------------------------------------------------------- Argon-Fix B15
# Region-Allowlist (konzept_v006/03_ki_entwicklung.md §5, 07_roadmap.md B15):
# Verhindert, dass ein Workspace-Admin US-Endpunkte für LLM-Calls konfiguriert
# und damit personenbezogene Daten in Drittländer schickt (DSGVO/AVV-Verstoß).

# Provider-Region-Map: EU-Regionen (ZDR/DPA) vs. non-EU. "local" = On-Prem,
# immer erlaubt. Konfigurierbare Provider (azure-openai, aws-bedrock,
# openrouter) werden über das region-Feld der Provider-Config im
# Workspace-Override gesetzt — OHNE region-Feld gilt EU-Default
# (Rückwärtskompatibilität: bestehende BYOK-Overrides brechen nicht;
# B15 blockiert nur EXPLIZIT non-EU konfigurierte Regionen wie us-east-1).
PROVIDER_REGIONEN: dict[str, str] = {
    "ollama-cloud": "eu",        # Dev-Default; Prod-Routing läuft über mistral-eu
    "mistral-eu": "eu",          # Mistral EU (Paris, ZDR) ✅
    "azure-openai": "eu",        # konfigurierbar — region-Feld im Override
    "aws-bedrock": "eu",         # konfigurierbar — region-Feld im Override
    "on-prem-vllm": "local",     # immer erlaubt
}

# Region-Werte, die im ai_routing-Dokument pro Provider-Config gesetzt werden
# können. EU-Regionen: Call geht durch. Alles andere: blockiert, wenn
# allow_non_eu_endpoints false ist.
EU_REGIONEN = {"eu", "eu-central-1", "eu-west-1", "eu-west-2", "eu-west-3"}
# Regionen, die die Allowlist-Prüfung immer passieren lassen:
# local (On-Prem, kein Datentransfer ins Ausland) + modell-abhängig wird
# STRENG behandelt (non-EU) — siehe _region_ist_erlaubt.
IMMER_ERLAUBT = {"local"}

_FELD_ALLOW_NON_EU = "allow_non_eu_endpoints"


def _region_ist_eu(region: str | None) -> bool:
    """EU-Region? 'local' zählt als EU-äquivalent (kein Datentransfer)."""
    if not region:
        return True   # Kein region-Feld konfiguriert → Provider-Default, EU
    r = str(region).strip().lower()
    if r in EU_REGIONEN or r in IMMER_ERLAUBT:
        return True
    # eu-<irgendwas>-<n>-Präfix-Heuristik (z.B. eu-north-1) — defensiv
    return r.startswith("eu-")


def _workspace_allow_non_eu(ai_routing: dict[str, Any]) -> bool:
    """allow_non_eu_endpoints aus dem ai_routing-Dokument lesen (Default False)."""
    return bool(ai_routing.get(_FELD_ALLOW_NON_EU) is True)

# Circuit Breaker
_CB_THRESHOLD = int(os.environ.get("KI_AI_CB_THRESHOLD", "3"))
_CB_COOLDOWN = float(os.environ.get("KI_AI_CB_COOLDOWN", "60"))
_CB_HALFOPEN_MAX = int(os.environ.get("KI_AI_CB_HALFOPEN", "1"))

# Fallback-Trigger-HTTP-Codes (Timeout/429 aus §4.2.4; 5xx auch).
_CIRCUIT_TRIGGER_STATUS = {429, 500, 502, 503, 504}

# ---------------------------------------------------------------- Routing-DB

_AI_ROUTING_DDL = """
CREATE TABLE IF NOT EXISTS ki_workspaces (
    id TEXT PRIMARY KEY,
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""


async def _workspace_routing(workspace_id: str | None) -> dict[str, Any]:
    """`workspaces.settings.ai_routing` lesen (ki_workspaces.settings).

    Fehlt die Tabelle/DB → {} (Default-Kette läuft weiter). Ein Routing-
    Dokument sieht so aus:
        {"chat": {"provider": "azure-openai", "model": "gpt-6"},
         "codegen": {"provider": "on-prem-vllm", "model": "qwen-3-72b-coder"}}
    Argon-Fix B15: zusätzlich (optional)
        {"allow_non_eu_endpoints": true,          # Default false
         "routing_audit": [{event, actor, provider, region, ts}, ...]}
    """
    if not workspace_id:
        return {}
    from . import config

    if not config.PG_ENABLED:
        return {}
    try:
        pool = await database.get_pool()
        if pool is None:
            return {}
        schema = config.PG_SCHEMA or "public"
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT settings->'ai_routing' AS ai_routing
                  FROM {schema}.ki_workspaces
                 WHERE id = $1
                """,
                workspace_id,
            )
        if not rows:
            return {}
        raw = rows[0]["ai_routing"]
        if isinstance(raw, str):
            raw = json.loads(raw)
        return raw if isinstance(raw, dict) else {}
    except Exception as e:  # noqa: BLE001 — Routing-DB-Fail = Default-Kette
        logger.warning("ai_routing nicht lesbar (workspace=%s): %s",
                       workspace_id, e)
        return {}


async def _ensure_routing_table() -> None:
    """ki_workspaces idempotent anlegen (Startup)."""
    from . import config

    if not config.PG_ENABLED:
        return
    try:
        pool = await database.get_pool()
        if pool is None:
            return
        schema = config.PG_SCHEMA or "public"
        async with pool.acquire() as conn:
            await conn.execute(_AI_ROUTING_DDL.replace(
                "CREATE TABLE IF NOT EXISTS ki_workspaces",
                f'CREATE TABLE IF NOT EXISTS {schema}.ki_workspaces'))
    except Exception as e:  # noqa: BLE001
        logger.warning("ki_workspaces-Tabelle nicht anlegbar: %s", e)


async def set_workspace_routing(workspace_id: str, task_type: str,
                                provider: str, model: str | None = None,
                                region: str | None = None) -> dict:
    """Provider für eine Aufgaben-Klasse im Workspace setzen (jsonb_set)."""
    from . import config

    if task_type not in TASK_TYPES:
        raise ValueError(f"Unbekannter task_type: {task_type}")
    if provider not in PROVIDER_INFO:
        raise ValueError(f"Unbekannter Provider: {provider}")
    pool = await database.get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL nicht konfiguriert")
    schema = config.PG_SCHEMA or "public"
    async with pool.acquire() as conn:
        await conn.execute(_AI_ROUTING_DDL.replace(
            "CREATE TABLE IF NOT EXISTS ki_workspaces",
            f'CREATE TABLE IF NOT EXISTS {schema}.ki_workspaces'))
        await conn.execute(
            f"""
            INSERT INTO {schema}.ki_workspaces (id, settings)
            VALUES ($1, jsonb_build_object('ai_routing',
                        jsonb_build_object($2::text,
                            jsonb_build_object('provider', $3::text,
                                               'model', COALESCE($4::text, ''),
                                               'region', COALESCE($5::text, '')))))
            ON CONFLICT (id) DO UPDATE
               SET settings = jsonb_set(
                       ki_workspaces.settings,
                       ARRAY['ai_routing', $2::text],
                       jsonb_build_object('provider', $3::text,
                                          'model', COALESCE($4::text, ''),
                                          'region', COALESCE($5::text, '')),
                       true),
                   updated_at = NOW()
            """,
            workspace_id, task_type, provider, model, region,
        )
    return await _workspace_routing(workspace_id)


# ------------------------------------------------------- Argon-Fix B15: DPO
#
# allow_non_eu_endpoints + routing_audit leben im selben ai_routing-Dokument.
# Segregation of Duties: nur security_compliance_officer darf den Toggle
# umschalten — NICHT org_super_admin/Admin (der Endpoint prüft die übergebene
# DPO-Rolle; users.rolle='admin' genügt NICHT).


async def set_allow_non_eu_endpoints(workspace_id: str, erlauben: bool,
                                     actor_id: str | None = None) -> dict:
    """allow_non_eu_endpoints setzen (NUR vom security_compliance_officer
    aufgerufen — Rollen-Prüfung passiert im Endpoint). Schreibt einen
    Audit-Eintrag ins ai_routing-Dokument und gibt das neue Routing zurück.
    """
    from . import config

    if not config.PG_ENABLED:
        raise RuntimeError("PostgreSQL nicht konfiguriert")
    pool = await database.get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL nicht konfiguriert")
    schema = config.PG_SCHEMA or "public"
    async with pool.acquire() as conn:
        await conn.execute(_AI_ROUTING_DDL.replace(
            "CREATE TABLE IF NOT EXISTS ki_workspaces",
            f'CREATE TABLE IF NOT EXISTS {schema}.ki_workspaces'))
        async with conn.transaction():
            # Zwei-Statement-Form: asyncpg kann einen bool-Parameter, der in
            # MEHREREN SQL-Kontexten vorkommt, nicht eindeutig typisieren
            # (IndeterminateDatatypeError). CTE-Referenz im DO-UPDATE scheidet
            # aus (kein FROM-Bezug im ON-CONFLICT-Zweig). Lösung: der boolean
            # wird EINMAL als $2::text::boolean referenziert; im DO-UPDATE
            # wird derselbe Wert über jsonb_build_object($2::text)::jsonb
            # geholt ('true'/'false' als Text → boolean-Cast → jsonb).
            await conn.execute(
                f"""
                INSERT INTO {schema}.ki_workspaces (id, settings)
                VALUES ($1, jsonb_build_object('ai_routing',
                            jsonb_build_object('allow_non_eu_endpoints',
                                               $2::text::boolean)))
                ON CONFLICT (id) DO UPDATE
                   SET settings = jsonb_set(
                           ki_workspaces.settings,
                           ARRAY['ai_routing', 'allow_non_eu_endpoints'],
                           ($2::text::boolean)::text::jsonb,
                           true),
                       updated_at = NOW()
                """,
                workspace_id, "true" if bool(erlauben) else "false",
            )
            # Audit-Eintrag in settings.ai_routing.routing_audit vorne anfügen
            # (neuester zuerst; Bestand wird nicht unbegrenzt — >200 Einträge
            # werden unten abgeschnitten).
            await conn.execute(
                f"""
                WITH v AS (SELECT $2::jsonb AS eintrag)
                UPDATE {schema}.ki_workspaces
                   SET settings = jsonb_set(
                           settings,
                           ARRAY['ai_routing', 'routing_audit'],
                           jsonb_path_query_array(
                               v.eintrag
                               || COALESCE(settings->'ai_routing'
                                             ->'routing_audit', '[]'::jsonb),
                               '$[0 to 199]'),
                           true),
                       updated_at = NOW()
                  FROM v
                 WHERE ki_workspaces.id = $1
                """,
                workspace_id,
                json.dumps({
                    "event": "allow_non_eu_changed",
                    "allow": bool(erlauben),
                    "actor": str(actor_id or "unknown"),
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }),
            )
    return await _workspace_routing(workspace_id)


async def _routing_audit_anhaengen(workspace_id: str | None, event: str,
                                   provider: str, region: str | None,
                                   blocked: bool) -> None:
    """blocked_non_eu_call/non_eu_call erlaubt in das ai_routing-Dokument
    schreiben (best-effort — Audit darf Call-Verlauf nie blockieren)."""
    if not workspace_id:
        return
    from . import config

    if not config.PG_ENABLED:
        return
    try:
        pool = await database.get_pool()
        if pool is None:
            return
        schema = config.PG_SCHEMA or "public"
        eintrag = json.dumps({
            "event": ("blocked_non_eu_call" if blocked else "non_eu_call_allowed"),
            "provider": str(provider),
            "region": str(region or "unknown"),
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })
        async with pool.acquire() as conn:
            await conn.execute(
                f"""
                WITH v AS (SELECT $2::jsonb AS eintrag)
                UPDATE {schema}.ki_workspaces
                   SET settings = jsonb_set(
                           settings,
                           ARRAY['ai_routing', 'routing_audit'],
                           jsonb_path_query_array(
                               v.eintrag
                               || COALESCE(settings->'ai_routing'
                                             ->'routing_audit', '[]'::jsonb),
                               '$[0 to 199]'),
                           true),
                       updated_at = NOW()
                  FROM v
                 WHERE ki_workspaces.id = $1
                """,
                workspace_id, eintrag,
            )
    except Exception as e:  # noqa: BLE001
        logger.warning("routing_audit nicht beschreibbar (ws=%s): %s",
                       str(workspace_id)[:8], e)

_TOKEN_DDL = """
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS token_usage_stats
    JSONB NOT NULL DEFAULT '{}'::jsonb
"""


async def _ensure_token_column() -> None:
    from . import config

    if not config.PG_ENABLED:
        return
    try:
        pool = await database.get_pool()
        if pool is None:
            return
        async with pool.acquire() as conn:
            # Bootstrap-DDL auf Shared-Schema (bewusst hartkodiert): die
            # token_usage_stats-Spalte existiert bereits im WS-Template
            # (workspace_schema_template.sql); fuer NICHT-migrierte WS bleibt
            # dieses ALTER noetig. Pro-WS-ALTER-Loop ist Phase-3-Sache.
            await conn.execute(
                "SET search_path TO julyve_enterprise, public")
            await conn.execute(_TOKEN_DDL)
    except Exception as e:  # noqa: BLE001
        logger.warning("token_usage_stats-Spalte nicht anlegbar: %s", e)


async def _record_token_usage(node_key: str, workspace_id: str | None,
                              provider: str, model: str, task_type: str,
                              usage: dict) -> dict:
    """Token-Nutzung in architecture_nodes.token_usage_stats akkumulieren.

    node_key: ID eines architecture_nodes (Knoten, der den Aufruf veranlasst
    hat) ODER 'workspace:<uuid>' als Pseudo-Knoten-Behälter pro Workspace.
    Struktur im JSONB:
        {provider:model:task_type: {"calls": n, "prompt_tokens": n,
                                    "completion_tokens": n, "total_tokens": n,
                                    "last_used": iso}}
    """
    from . import config

    if not config.PG_ENABLED:
        return {}
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    total = int(usage.get("total_tokens") or (prompt + completion))
    bucket = f"{provider}:{model}:{task_type}"
    entry = {
        "calls": 1, "prompt_tokens": prompt, "completion_tokens": completion,
        "total_tokens": total,
        "last_used": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    try:
        pool = await database.get_pool()
        if pool is None:
            return {}
        # Phase-1-Flag schema_drift: Schema aus workspace_id ableiten wenn
        # mitgeliefert; 'workspace:<uuid>'-Pseudo-Key zaehlt als WS-Kontext.
        ws_kontext = (workspace_id or "").strip()
        if ws_kontext.startswith("workspace:"):
            ws_kontext = ws_kontext[len("workspace:"):]
        async with pool.acquire() as conn:
            if ws_kontext:
                try:
                    await conn.execute(
                        await database._search_path_anweisung_async(ws_kontext))
                except Exception:  # noqa: BLE001 — Fallback Shared-Schema
                    await conn.execute(
                        "SET search_path TO julyve_enterprise, public")
            else:
                await conn.execute(
                    "SET search_path TO julyve_enterprise, public")
            await conn.execute("BEGIN")
            # Spalte notfalls nachziehen (idempotent, sprint-freiwaehrend)
            await conn.execute(_TOKEN_DDL)
            row = await conn.fetchrow(
                """
                SELECT token_usage_stats AS s
                  FROM architecture_nodes
                 WHERE id::text = $1
                """,
                node_key,
            )
            if row is None:
                # Pseudo-Behälter anlegen — kein architecture_node-Fremd-
                # Schlüssel nötig, weil token_usage_stats ein JSONB-Attribut
                # des zugehörigen Knotens ist. Ohne Knoten: nur Log-Aufwand.
                await conn.execute("ROLLBACK")
                return {}
            stats = row["s"] or {}
            if isinstance(stats, str):
                stats = json.loads(stats)
            stats[bucket] = {
                k: (stats.get(bucket, {}).get(k, 0) + v)
                if isinstance(v, int) and k != "last_used" else v
                for k, v in entry.items()
            }
            await conn.execute(
                """
                UPDATE architecture_nodes
                   SET token_usage_stats = $2::jsonb
                 WHERE id::text = $1
                """,
                node_key, json.dumps(stats),
            )
            await conn.execute("COMMIT")
        return stats
    except Exception as e:  # noqa: BLE001 — Accounting darf nie bremsen
        logger.warning("Token-Accounting fehlgeschlagen (%s): %s",
                       node_key, e)
        return {}


# ------------------------------------------------------------ Circuit Breaker


@dataclass
class _BreakerState:
    failures: int = 0
    open_until: float = 0.0
    halfopen_inflight: int = 0
    last_error: str = field(default="", )


_BREAKERS: dict[str, _BreakerState] = {}


def breaker_status() -> dict[str, dict]:
    """Breaker-Zustand für /api/ai/gateway/status (Diagnostik)."""
    jetzt = time.time()
    out = {}
    for pid, st in _BREAKERS.items():
        out[pid] = {
            "state": ("open" if st.open_until > jetzt else
                      ("half-open" if st.failures > 0 else "closed")),
            "failures": st.failures,
            "cooldown_s": max(0.0, round(st.open_until - jetzt, 3)),
            "last_error": st.last_error[:120],
        }
    return out


def _breaker_eroeffnen(provider_id: str, fehler: str) -> float:
    """Fehler verbuchen; OPEN setzen wenn Threshold erreicht. Returns ms bis
    zum nächsten Versuch (für Diagnostik)."""
    st = _BREAKERS.setdefault(provider_id, _BreakerState())
    st.failures += 1
    st.last_error = fehler
    if st.failures >= _CB_THRESHOLD:
        st.open_until = time.time() + _CB_COOLDOWN
        st.halfopen_inflight = 0
        logger.warning("Circuit Breaker OPEN: %s (%d Fehler, %ss Cooldown)",
                       provider_id, st.failures, _CB_COOLDOWN)
    return max(0.0, _CB_COOLDOWN)


def _breaker_erlaubt(provider_id: str) -> bool:
    st = _BREAKERS.get(provider_id)
    if st is None:
        return True
    jetzt = time.time()
    if st.open_until > jetzt:
        return False
    if st.open_until and st.open_until <= jetzt:
        # HALF-OPEN: einmalig einen Test-Request durchlassen
        if st.halfopen_inflight >= _CB_HALFOPEN_MAX:
            return False
        st.halfopen_inflight += 1
    return True


def _breaker_erfolg(provider_id: str) -> None:
    st = _BREAKERS.get(provider_id)
    if st:
        st.failures = 0
        st.open_until = 0.0
        st.halfopen_inflight = 0


def _breaker_fehler(provider_id: str, fehler: str,
                    status: int | None = None) -> None:
    """Circuit-Trigger: Timeout/429/5xx zählt; Auth-Fehler auch (schwer
    heilbar), 400/422 nicht (Anfragefehler, nicht Provider-Fail)."""
    uebernommen = status is None or status in _CIRCUIT_TRIGGER_STATUS
    if uebernommen:
        _breaker_eroeffnen(provider_id, fehler)
    else:
        st = _BREAKERS.setdefault(provider_id, _BreakerState())
        st.last_error = fehler


# ---------------------------------------------------------------- Provider-IO


def _provider_config(provider_id: str) -> dict[str, str]:
    """ENV-gestützte Provider-Konfiguration lesen."""
    info = PROVIDER_INFO.get(provider_id)
    if not info:
        raise LLMFehler(f"Unbekannter Provider: {provider_id}")
    base_url = os.environ.get(info["base_url_env"], "").strip()
    api_key = os.environ.get(info["env_key"], "").strip()
    model = os.environ.get(info["default_model_env"], "").strip()
    # Fallback-Konfigurationen:
    if provider_id in ("ollama-cloud", "mistral-eu") and (
            not base_url or not api_key):
        base_url = base_url or LLM_BASE_URL
        api_key = api_key or _ollama_key()
        model = model or _default_model()
    if provider_id == "openrouter" and (not base_url or not api_key):
        base_url = base_url or OPENROUTER_BASE_URL
        api_key = api_key or OPENROUTER_API_KEY
    if not base_url:
        raise LLMFehler(f"Provider {provider_id} nicht konfiguriert (base_url)")
    if provider_id not in ("on-prem-vllm",) and not api_key:
        raise LLMFehler(f"Provider {provider_id} nicht konfiguriert (api_key)")
    return {"base_url": base_url.rstrip("/"), "api_key": api_key,
            "model": model or "default"}


def _provider_model_sicher(provider_id: str) -> str:
    """Default-Modell des Providers — ohne Exception bei fehlender Konfig
    (model nur informativ; der Call selbst ist schon geglückt)."""
    try:
        return _provider_config(provider_id)["model"]
    except Exception:  # noqa: BLE001
        return provider_id


def _ollama_key() -> str:
    from .llm import _key
    try:
        return _key()
    except LLMFehler:
        return ""


def _default_model() -> str:
    from .config import LLM_MODEL
    return LLM_MODEL


def _available(provider_id: str) -> bool:
    """Konfiguration da UND (für ollama-cloud) Modell tatsächlich gelistet."""
    try:
        _provider_config(provider_id)
    except LLMFehler:
        return False
    if provider_id == "ollama-cloud":
        modelle = list_ollama_models()
        # leeres Set = Abfrage fehlgeschlagen → optimistisch true (alter
        # chat_with_fallback-Verhalten), sonst explizit prüfen.
        if modelle:
            return _default_model() in modelle
    return True


def _call_via_llm_module(provider_id: str, nachrichten: list[dict],
                         model_hint: str | None, temperatur: float,
                         max_tokens: int) -> tuple[str, dict]:
    """Provider-Call über die bestehende llm-Infrastruktur (Dev-Provider)
    oder generischen OpenAI-kompatiblen Call (BYOK-Provider)."""
    if provider_id == "ollama-cloud":
        t0 = time.perf_counter()
        content = _llm_chat(nachrichten, max_tokens=max_tokens,
                           model=model_hint or None, temperatur=temperatur)
        return content, {"latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
    if provider_id == "openrouter":
        cfg = _provider_config(provider_id)
        if not cfg["api_key"]:
            raise LLMFehler("OPENROUTER_API_KEY nicht gesetzt")
        return call_openrouter(nachrichten, max_tokens=max_tokens,
                               model=model_hint or cfg["model"],
                               temperatur=temperatur)
    # Generisch:BYOK-Provider mit OpenAI-kompatibler HTTP-API
    cfg = _provider_config(provider_id)
    body = {
        "model": model_hint or cfg["model"],
        "messages": nachrichten,
        "temperature": temperatur,
        "max_tokens": max_tokens,
    }
    t0 = time.perf_counter()
    try:
        r = httpx.post(
            f"{cfg['base_url']}/chat/completions",
            headers={"Authorization": f"Bearer {cfg['api_key']}",
                     "Content-Type": "application/json"},
            json=body, timeout=LLM_TIMEOUT)
    except httpx.TimeoutException as e:
        raise LLMFehler(f"{provider_id} Timeout: {e}") from e
    except httpx.HTTPError as e:
        raise LLMFehler(f"{provider_id} Netzwerkfehler: {e}") from e
    if r.status_code in _CIRCUIT_TRIGGER_STATUS:
        raise LLMFehler(f"{provider_id} HTTP {r.status_code}: {r.text[:200]}")
    if r.status_code != 200:
        raise LLMFehler(f"{provider_id} HTTP {r.status_code}: {r.text[:200]}")
    try:
        msg = r.json()["choices"][0]["message"]
        inhalt = msg.get("content") or ""
    except (KeyError, IndexError, TypeError) as e:
        raise LLMFehler(f"{provider_id} unerwartete Antwort: {e}") from e
    if not inhalt.strip():
        raise LLMFehler(f"{provider_id} leerer Content")
    return inhalt, {"latency_ms": round((time.perf_counter() - t0) * 1000, 1)}


# ---------------------------------------------------------------- Gateway-API


async def _build_pii_tokenizer_map(workspace_id: str | None) -> Any:
    """Pro-Request-Map der reversiblen Pseudonymisierung bauen.

    known_names = users.name der Workspace-Owner (business/data/it/ai_owner_id
    der architecture_nodes des Workspaces) — nur wenn PG aktiv ist; die Map
    selbst lebt nur im RAM dieses Requests (Argon-Fix #4).
    """
    known_names: list[str] | None = None
    from . import config

    if workspace_id and config.PG_ENABLED:
        try:
            pool = await database.get_pool()
            if pool is not None:
                schema = config.PG_SCHEMA or "public"
                async with pool.acquire() as conn:
                    await conn.execute("SET search_path TO julyve_enterprise, public")
                    rows = await conn.fetch(
                        """
                        SELECT DISTINCT u.name
                          FROM architecture_nodes n
                          JOIN users u
                            ON u.id IN (n.business_owner_id, n.data_owner_id,
                                        n.it_owner_id, n.ai_owner_id)
                         WHERE n.workspace_id = $1
                           AND u.name IS NOT NULL
                        """,
                        workspace_id,
                    )
                known_names = [r["name"] for r in rows if r["name"]]
        except Exception as e:  # noqa: BLE001 — Namen-Query darf nie bremsen
            logger.warning("known_names-Query fehlgeschlagen: %s", e)
    return pii_tokenizer.build_pii_map(known_names)


def gateway_katalog() -> dict[str, Any]:
    """Provider-Status + Default-Ketten für /api/ai/gateway/status."""
    provider = {}
    for pid, info in PROVIDER_INFO.items():
        konfiguriert = bool(os.environ.get(info["env_key"], "").strip())
        if pid in ("ollama-cloud", "openrouter"):
            konfiguriert = konfiguriert or True  # Dev-Provider immer angezeigt
        provider[pid] = {
            "beschreibung": info["beschreibung"],
            "konfiguriert": konfiguriert,
            "verfuegbar": _available(pid) if konfiguriert else False,
            "circuit": breaker_status().get(pid, {"state": "closed"}),
            "region": PROVIDER_REGIONEN.get(pid, "eu"),
            "ist_eu": _region_ist_eu(PROVIDER_REGIONEN.get(pid, "eu")),
        }
    return {
        "task_types": list(TASK_TYPES),
        "default_chains": DEFAULT_CHAINS,
        "provider": provider,
        "pii_scrubber": "aktiv (vor jedem externen Call)",
        "pii_pseudonymisierung": pii_tokenizer.pii_status(),
        "circuit_breaker": {"threshold": _CB_THRESHOLD,
                            "cooldown_s": _CB_COOLDOWN},
        "region_allowlist": {
            "eu_regionen": sorted(EU_REGIONEN),
            "immer_erlaubt": sorted(IMMER_ERLAUBT),
            "allow_non_eu_endpoints": "workspace-weit, Default false — "
                                      "Freigabe nur durch "
                                      "security_compliance_officer (B15)",
        },
    }


def route_sync(nachrichten: list[dict], task_type: str,
               workspace_id: str | None = None,
               temperatur: float = 0.4, max_tokens: int | None = None,
               model_hint: str | None = None,
               node_key: str | None = None,
               user_id: str | None = None) -> tuple[str, dict]:
    """Gateway-Routing (sync-Wrapper): delegiert auf die async-route(),
    damit Workspace-Settings (asyncpg) dieselbe Wahrheit nutzen. Außerhalb
    eines laufenden Loops via asyncio.run; IN einem Loop ist das verboten
    (FastAPI-Endpoints nutzen direkt `route()`)."""
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(route(
            nachrichten, task_type, workspace_id=workspace_id,
            temperatur=temperatur, max_tokens=max_tokens,
            model_hint=model_hint, node_key=node_key, user_id=user_id))
    raise RuntimeError("route_sync innerhalb eines Event-Loops nicht "
                       "möglich — nutze sovereign_gateway.route()")


async def route(nachrichten: list[dict], task_type: str,
                workspace_id: str | None = None,
                temperatur: float = 0.4, max_tokens: int | None = None,
                model_hint: str | None = None,
                node_key: str | None = None,
                user_id: str | None = None) -> tuple[str, dict]:
    """Async Gateway-Routing — Endpunkt-Pfad (FastAPI)."""
    if task_type not in TASK_TYPES:
        task_type = "chat"
    ai_routing = await _workspace_routing(workspace_id)
    # Argon-Fix B15: DPO-Allowlist — non-EU-Endpunkte blockieren, wenn
    # allow_non_eu_endpoints nicht explizit vom security_compliance_officer
    # auf true gesetzt wurde (Default: false = nur EU/local).
    allow_non_eu = _workspace_allow_non_eu(ai_routing)
    override = ai_routing.get(task_type) or {}
    kette: list[str] = []
    erstes = override.get("provider")
    if erstes and erstes in PROVIDER_INFO:
        kette.append(erstes)
    for pid in DEFAULT_CHAINS[task_type]:
        if pid not in kette:
            kette.append(pid)
    mt = max_tokens or LLM_MAX_TOKENS_CHAT
    # Argon-Fix #4: Reversible Pseudonymisierung (pii_tokenizer) VOR dem
    # Einweg-Scrubber — Tokens + Map bleiben rehydrierbar; der Einweg-
    # Scrubber nachgeschaltet maskiert eventuelle Reste irreversibel.
    pii_map = await _build_pii_tokenizer_map(workspace_id)
    scrubbed = pii_tokenizer.scrub_messages(nachrichten, pii_map)
    scrubbed = pii_scrubber.scrub_messages(scrubbed)
    # Override-Modell gilt nur für den Override-Provider selbst — beim
    # Fallback auf einen anderen Provider würde das fremde Modell 404 werfen
    # (aufgedeckt durch B15-Region-Block: azure(us-east-1) geblockt →
    # ollama-cloud bekam 'gpt-6' als Hint → LLM-HTTP 404).
    override_provider = erstes if (erstes and erstes in PROVIDER_INFO) else None
    override_model_hint = override.get("model") or None

    fehler: list[str] = []
    for pid in kette:
        # Region-Allowlist (B15): override-Region ODER Provider-Map-Default.
        # Unkonfigurierte Provider gelten als EU (kein region-Feld = EU-Default).
        override_region = (override.get("provider") == pid
                           and (override.get("region") or "").strip()) or None
        region = override_region or PROVIDER_REGIONEN.get(pid, "eu")
        hint_pid = override_model_hint if pid == override_provider else None
        if not _region_ist_eu(region) and not allow_non_eu:
            logger.warning(
                "blocked_non_eu_call: ws=%s provider=%s region=%s "
                "(allow_non_eu_endpoints=false)",
                str(workspace_id or "")[:8], pid, region)
            fehler.append(
                f"{pid}: Non-EU endpoint blocked by DPO policy. "
                "Contact your security_compliance_officer.")
            await _routing_audit_anhaengen(
                workspace_id, "blocked_non_eu_call", pid, region, True)
            continue
        if not _breaker_erlaubt(pid):
            fehler.append(f"{pid}: circuit-open")
            continue
        if not _available(pid):
            fehler.append(f"{pid}: nicht konfiguriert")
            continue
        t0 = time.perf_counter()
        try:
            content, infos = _call_via_llm_module(
                pid, scrubbed, hint_pid, temperatur, mt)
            dauer_ms = round((time.perf_counter() - t0) * 1000, 1)
            _breaker_erfolg(pid)
            # Argon-Fix #4: Antwort rehydrieren (Tokens → Originale), bevor
            # sie den Request verlässt. Map wurde pro Request neu gebaut
            # und wird hiermit verworfen (RAM-only, keine Persistenz).
            content = pii_tokenizer.rehydrate_text(content, pii_map)
            if not _region_ist_eu(region):
                # non-EU-Call, aber per DPO freigegeben → ebenfalls auditieren
                await _routing_audit_anhaengen(
                    workspace_id, "non_eu_call_allowed", pid, region, False)
            route_info = {
                "provider": pid,
                "model": (hint_pid if hint_pid
                          else _provider_model_sicher(pid)),
                "task_type": task_type,
                "latency_ms": infos.get("latency_ms", dauer_ms),
                "scrubbed": True,
                "pseudonymisiert": not pii_tokenizer.map_is_empty(pii_map),
                "region": region,
                "fallback_chain_rest": [p for p in kette if p != pid],
                "usage": infos.get("usage") or {},
            }
            _breaker_erfolg(pid)
            if node_key:
                usage = route_info["usage"]
                if usage:
                    await _record_token_usage(
                        node_key, workspace_id, pid, route_info["model"],
                        task_type, usage)
            return content, route_info
        except LLMFehler as e:
            _breaker_fehler(pid, str(e))
            fehler.append(f"{pid}: {e}")
            continue
    raise LLMFehler(
        f"Sovereign Gateway: alle Provider fehlgeschlagen ({task_type})"
        + (f" — {fehler}" if fehler else ""))
