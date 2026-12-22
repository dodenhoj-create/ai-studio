# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""FastAPI-Backend für KI-Entwicklung.

REST-API für Objekt-CRUD, Baum, AI-Chat pro Objekt, KI-Transformationen
(Verfeinern/Abstrahieren) und Code-/Test-Generierung (Konzept §9.4).
"""
import asyncio
import json
import logging
import os
import re
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# `a2a_client` nur für den Status-Endpunkt (Diagnose des Sidecar-Routings).
from . import (a2a_client, auth, auth_middleware, branching, chat, config,
               idm_sso,
               et_validierung, forum, generator, import_handler, llm, storage,
               stripe_webhook, snapshots, templates, token_tracker,
               versionierung, file_storage)
from .config import APP_DIR, LLM_BASE_URL, LLM_MODEL, LLM_PROVIDER
from . import drift_detector
from . import models as models
from .models import (ChatAnfrage, KanbanTaskCreate, KanbanTaskUpdate,
                     LinkAnfrage, ObjektCreate, ObjektUpdate,
                     ProjektChatAnfrage, TemplateAnwenden)

# Multi-User-Kollaboration (Konzept §13)
from .collab import manager as collab_manager
from .collab import collab_websocket

from fastapi import WebSocket

# PostgreSQL (Phase 2): asyncpg-Pool + Schema-Init beim Startup. Ohne
# DATABASE_URL ist das ein No-Op (Gradual Migration — SQLite/JSON weiter).
from . import database

# Phase 2C: Backend-Persistenz der Compliance-Konfiguration (Tier 2/3,
# 'Secure by Design' v1.1 Kapitel 5) — compliance_config-Tabelle + Startup-Hook.
from . import compliance_config

# Phase 3.1: Redis/arq Queue (Konzept §19.9) — siehe backend/queue.py.
from . import queue

# Konzept v009 Kapitel 16 (zentraler SSO-Session-Broker): OIDC Authorization-
# Code-Flow mit BFF-Session statt lokale HS256-Login-Maske (Abschnitt 16.5.1).
from . import auth_oidc

# Missbrauchsschutz Self-Registration (Rate-Limit, Honeypot, Captcha-Schalter)
from . import rate_limit

# EAM Sprint 1.4: REST-API für julyve_enterprise (Inventory, Ownership, Quality Seal)
from .routers import eam
from .routers import eam_health

# EAM Sprint 4.1 (v005-rev2 §9.4): Split-Screen Bridge EAM ↔ KI-Studio
from .routers import eam_bridge

# EAM Sprint 3.1: Reports (28+ LeanIX-Standard-Reports mit ECharts)
from .routers import eam_reports

# Sprint 4.4 (v005-rev2 §9.4): MCP-Server (SSE, 7 Enterprise-Tools, Zero-Trust Gate)
from .routers import mcp_server

# v008 Workspace-Management UI (Task: Erstellen/Löschen/Mitglieder via UserMenu)
from .routers import workspace_mgmt

# Phase 1 'Secure by Design' (konzept/v009/secure_by_design_konzept.md v1.1):
# Compliance Pre-Check (Saeule 1), Code-Inspektion Semgrep+Bandit (Saeule 5),
# pseudonymisiertes JSONL-Audit-Log (Saeule 4).
from .routers import compliance
from . import kms as kms_mod
# Phase 2B: Lightweight Internal CA (Saeule 4) - Root-CA unter /app/data/ca/
# (Key KEK-verschluesselt via KMS) + Service-Zertifikate unter /app/data/certs/.
from . import internal_ca as internal_ca_mod
from . import cert_manager as cert_manager_mod
# Phase 2B 'Secure by Design' (Saeule 4): /_agent/self — mTLS-geschuetzter
# Compliance-Status-Endpoint (eigener Router, kein /api/-Prefix, nie public).
from . import agent_self

# v006 Kanban-First Orchestrierung (Migration 0012/0013)
from .routers import eam_kanban

# IPD-Projektdemand (Migration 0022, Konzept ipd_projektdemand_workflow.md v1.4):
# EAM-Knoten 'Projekt' + Parent-Child-Kanban + Status-Machine
from .routers import projekttdemand

# Argon-Fix #7 (Task t_1f7b0875): MCP Streamable HTTP (Rust julyve_mcp PyO3,
# stateless — ersetzt langfristig die SSE-Dual-Endpoint-Blockade).
from .routers import mcp_streamable

# Sprint 4.3 (v005-rev2 §9.4): More-Module mit echten EAM-Daten (Todos,
# Surveys, SBOM, Reference Catalog, Portals, Extensions, Presentations)
from .routers import more_v2

# v008 Sidecar-Chat (Konzept v008 §2.3/§3.1): persistenter Mehr-Session-Chat
# mit A2A-Routing an den Hermes-Sidecar, Guardrails und Datei-Uploads.
from .routers import chat_v008

# RE-Konsolidierung (t_2610834f): POST /api/import/{id}/konsolidieren —
# alle RE-Analyse-Fragmente -> EIN Gesamtkonzept (Sidecar/LLM).
from .routers import import_router

# Sprint 4.2 (v005-rev2 §9.4): Architecture Drift Detector v2 (NEEDS_REVIEW,
# Owner-Alert-Routing, Deployment-Block)
from . import drift_detector_v2

# Sprint 3.1 (v005 §4.2.4): Sovereign AI Gateway (Multi-Provider-LLM-Routing)
from . import sovereign_gateway

# Logging: die LLM-Calls protokollieren, welches Modell tatsächlich benutzt
# wird (llm.chat → "LLM-Call: model=…") — damit ist das Modell-Routing in
# `docker logs` nachprüfbar statt geraten.
logging.basicConfig(
    level=os.environ.get("KI_LOG_LEVEL", "INFO").upper(),
    format="%(levelname)s %(name)s: %(message)s")

# Sprint 3.2 (v005 §4.2.2): orjson als Default-Response — Rust-Serialisierung
# (6x schneller für große JSONB-Payloads wie Inventory/Graph).
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse, ORJSONResponse

app = FastAPI(title="KI-Entwicklung API", version="0.1.0",
              default_response_class=ORJSONResponse)
app.include_router(eam.router)
# RE-Konsolidierung: POST /api/import/{wurzel_id}/konsolidieren (t_2610834f)
app.include_router(import_router.router)
# v008 Sidecar-Chat: /api/chat/sessions|message|upload|stream (Konzept v008 §2.3)
app.include_router(chat_v008.router)
# Landscape Explorer: EAM + KI-Entwicklungsideen in EINEM Baum (GET /api/landscape)
app.include_router(eam.landscape_router)
# EAM Health-Status: GET /api/eam/health — Erreichbarkeit aller Applications
app.include_router(eam_health.router)
app.include_router(eam_bridge.router)
app.include_router(eam_reports.router)
app.include_router(eam_kanban.router)
# IPD-Projektdemand (0022): /api/projekte[/...] — Status-Machine + Governance-Kinder
app.include_router(projekttdemand.router)
# Sprint 4.3: More-Module mit echten Daten — MUSS vor dem Legacy-/api/more/{modul}
# catch-all registriert werden (include oben schlägt @app-Dekorator im Dateiverlauf).
app.include_router(more_v2.router)
# MCP-Server: Pfad ohne /api/ → Auth-Middleware greift hier nicht; der
# SSE-Endpoint validiert den Token selbst (?token= oder Bearer-Header).
app.include_router(mcp_server.router)
# Argon-Fix #7: Streamable HTTP MCP (Rust julyve_mcp — stateless)
app.include_router(mcp_streamable.router)
# v008 Workspace-Management: POST/GET/DELETE /api/workspaces[/{id}/members|invite]
app.include_router(workspace_mgmt.router)
# Konzept v009 Kapitel 15: Public Accept/Verify-Proxies fuer IDM-Invites.
from .routers import idm_invite as _idm_invite  # noqa: E402
app.include_router(_idm_invite.router)
# Phase 1 'Secure by Design': /api/compliance/pre-check|scan|audit-log
app.include_router(compliance.router)
# Phase 2B 'Secure by Design' (Saeule 4): GET /_agent/self (mTLS + 403 ohne
# Client-Zertifikat) + In-Process-Terminator-Start bei vorhandenen Zertifikaten.
app.include_router(agent_self.router)

# Konzept v009 Kapitel 16: OIDC-Routen (login/callback/me/logout/backchannel).
# GET /api/auth/login fuehrt in den IDM-Flow; der Legacy-POST /api/auth/login
# (HS256-Dual-Stack, Konzept 16.7.3 Schritt 2) bleibt unabhaengig bestehen.
app.include_router(auth_oidc.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# §19.1: JWT-Enforcement für /api/* (sobald User existieren).
app.add_middleware(auth_middleware.AuthEnforcementMiddleware)

# Phase 2: PostgreSQL-Startup/Shutdown (FastAPI Lifespan Events). asyncpg verlangt
# einen laufenden Loop — deshalb hier der Event-Handler, nicht Modul-Level.
@app.on_event("startup")
async def _kms_startup() -> None:
    """KMS bereitstellen + 90-Tage-KEK-Rotations-Worker (Saeule 1).

    Kein Database-Zugriff im Handler — der KMS-Worker verwaltet seinen
    eigenen Pool; ein Fehler darf den App-Start nicht blockieren.
    """
    try:
        kek, version = kms_mod.get_kek()
        worker = kms_mod.ensure_rotation_worker()
        logging.getLogger(__name__).info(
            "KMS bereit (KEK v%d, Rotation-Worker=%s, Tage=%d)",
            version, worker.get("running"), worker.get("rotation_days", 0))
    except Exception as e:  # noqa: BLE001 — App startet auch ohne KMS
        logging.getLogger(__name__).error("KMS-Startup fehlgeschlagen: %s", e)


@app.on_event("startup")
async def _internal_ca_startup() -> None:
    """Lightweight Internal CA initialisieren + Service-Zertifikate provisionieren.

    Reihenfolge nach _kms_startup: der CA-Key wird mit dem KMS-KEK
    verschluesselt/entschluesselt. Alles idempotent — ein Fehler darf den
    App-Start nicht blockieren (Terminator faellt sonst auf Legacy-CA
    zurueck bzw. bleibt fail-closed).
    """
    log = logging.getLogger(__name__)
    try:
        ca_info = await asyncio.to_thread(internal_ca_mod.init_ca)
        provision = await asyncio.to_thread(cert_manager_mod.auto_provision)
        worker = await asyncio.to_thread(internal_ca_mod.ensure_rotation_worker)
        log.info(
            "Internal CA bereit, %d Service-Zertifikate provisioniert "
            "(CA v%s, SHA256=%s..., Rotation-Worker=%s, Rotation alle %d Tage)",
            provision.get("ensured", 0),
            ca_info.get("version"),
            (ca_info.get("fingerprint") or "")[:16],
            worker.get("running"),
            internal_ca_mod.ROTIERT_PERIODE)
    except Exception as e:  # noqa: BLE001 — App startet auch ohne CA
        log.error("Internal-CA-Startup fehlgeschlagen: %s", e)


# Konzept v009 Kapitel 16 (OIDC-BFF): globaler httpx.AsyncClient + redis.
@app.on_event("startup")
async def _oidc_startup() -> None:
    """OIDC-Ressourcen bereitstellen (Fix 4: Clients nur beim App-Start)."""
    try:
        await auth_oidc.init_oidc_resources()
    except Exception as e:  # noqa: BLE001 — App startet auch ohne OIDC-Store
        logging.getLogger(__name__).error("OIDC-Startup fehlgeschlagen: %s", e)


@app.on_event("shutdown")
async def _oidc_shutdown() -> None:
    try:
        await auth_oidc.close_oidc_resources()
    except Exception:  # noqa: BLE001
        pass


@app.on_event("startup")
async def _pg_startup() -> None:
    """DB-Pool + Schema aufbauen (CREATE TABLE IF NOT EXISTS, idempotent)."""
    try:
        await database.init_schema()
    except Exception as e:  # noqa: BLE001 — App startet auch ohne DB (Fallback)
        logging.getLogger(__name__).error("PostgreSQL-Startup fehlgeschlagen: %s", e)
    # PII-Verschluesselung (Saeule 1, Migration 0020): users.email/name ->
    # email_encrypted (AES-256-GCM) + email_bidx (HMAC-SHA256) + name_encrypted,
    # Backfill der Bestandszeilen, danach DROP der Klartext-Spalten — best-effort.
    try:
        await database.init_pii_columns()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).error("PII-Migration 0020 fehlgeschlagen: %s", e)
    # Multi-Tenant Phase 1 (Task 1.1/1.5): Meta-Tabellen + RLS FORCE idempotent
    # nachziehen — best-effort, App startet auch ohne Meta-Schema (Fallback
    # auf Shared-Schema bleibt aktiv).
    try:
        await database.init_enterprise_meta()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "Multi-Tenant Meta-Schema nicht bereit: %s", e)
    # DSGVO (Task t_1017350e, 99_argon_review.md §4.2): Pseudonymisierungs-
    # Funktion + FK-RESTRICT-Härtung idempotent anlegen — best-effort.
    try:
        await database.init_gdpr_objects()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).error("DSGVO-Objekte nicht bereit: %s", e)
    # Zero-Trust Gate (Task t_1f7b0875, Argon-Fix #3): Audit-Tabelle
    # proposed_node_changes idempotent anlegen — best-effort.
    try:
        await database.init_proposed_node_changes()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "Zero-Trust-Gate-Audit-Tabelle nicht bereit: %s", e)
    # EU AI Act (Task t_b61098f8): Kern-Enum-Spalten (Migration 0011) auf
    # julyve_enterprise + allen julyve_ws_*-Schemata idempotent anlegen —
    # best-effort.
    try:
        await database.init_ai_act_columns()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "EU-AI-Act-Migration 0011 nicht bereit: %s", e)
    # EU AI Act Triage-Meta (Task t_015bc73e): ai_act_meta (Migration 0016),
    # analog 0011 auf allen Data-Schemata — best-effort.
    try:
        await database.init_ai_act_meta_columns()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "AI-Act-Triage-Meta-Migration 0016 nicht bereit: %s", e)
    # B1-Fix: Workspace-Schema-Spalten-Sync (Migration 0017) — LeanIX-/AI-Act-
    # Feldspalten idempotent auf allen julyve_ws_*-Schemata nachziehen, damit
    # neu provisionierte Workspaces nicht mit einem 28-Spalten-Template alle
    # /api/eam/*-Endpoints mit UndefinedColumnError (500) brechen — best-effort.
    try:
        await database.init_workspace_column_sync()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "Workspace-Spalten-Sync (0017) nicht bereit: %s", e)
    # PII-Klassifikation (Task t_e90ffc76): pii_classification (Migration
    # 0018), analog 0016/0017 auf allen Data-Schemata — best-effort.
    try:
        await database.init_pii_classification()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "PII-Klassifikations-Migration (0018) nicht bereit: %s", e)
    # Phase 2C: Compliance-Konfiguration (Tier 2/3, 'Secure by Design' v1.1
    # Kapitel 5) — Default-Zeilen (logistik + leere Rules) fuer ALLE
    # Workspaces idempotent anlegen (Migration 0019, Tabelle
    # julyve_enterprise.compliance_config) — best-effort.
    try:
        await compliance_config.init_default_config()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "Compliance-Config-Defaults (0019) nicht bereit: %s", e)
    # Kanban-Orchestrierung (Konzept 10): Kanban-Tabellen + SoD-Trigger
    # idempotent anlegen — best-effort.
    try:
        await database.init_kanban_tables()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "Kanban-Tabellen (Migration 0012) nicht bereit: %s", e)
    # DeploymentInstance (24. Typ, Konzept 10): Layer-Constraint, Edge-Typen,
    # Closed-Loop-Trigger, Migration bestehender Edges — best-effort.
    try:
        await database.init_deployment_instance()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "DeploymentInstance-Migration (0013) nicht bereit: %s", e)
    # IPD-Projektdemand (0022): node_type 'Projekt' + chk-Layer-Constraint +
    # Lifecycle-Klasse C auf allen Schemata — best-effort.
    try:
        await database.init_ipd_projekt()
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "IPD-Projektdemand-Migration (0022) nicht bereit: %s", e)
    # Sprint 3.1: ki_workspaces.settings (ai_routing) + token_usage_stats
    # idempotent nachziehen (Gateway-Routing-Datenmodell).
    try:
        await sovereign_gateway._ensure_routing_table()
        await sovereign_gateway._ensure_token_column()
    except Exception as e:  # noqa: BLE001 — Gateway-DB-Fail = Default-Kette
        logging.getLogger(__name__).warning("Gateway-Schema nicht bereit: %s", e)
    # Phase 6: Snapshot-Retention (30 Tage) beim Start aufräumen — best effort.
    try:
        await asyncio.to_thread(snapshots.cleanup_alt, True)
    except Exception as e:  # noqa: BLE001 — Cleanup darf den Start nie sprengen
        logging.getLogger(__name__).warning("Snapshot-Cleanup schlug fehl: %s", e)


@app.on_event("shutdown")
async def _pg_shutdown() -> None:
    """DB-Pool sauber schliessen."""
    await database.close_pool()

# Phase 3.1: arq-Worker im selben Prozess — zwei Tasks (§19.9):
# q_paid zuerst pro Tick (Paid-Tier, schnelle Verarbeitung), dann q_free
# (Free-Tier). Jobs laufen in Worker-Threads (asyncio.to_thread),
# damit die Sync-Storage-Schicht weiter funktionieren kann.
async def _worker_loop() -> None:
    """Ein arq-Worker pro Prioritäts-Queue; q_paid wird bevorzugt bedient."""
    if not queue.QUEUE_ENABLED:
        return
    from arq.worker import Worker
    paid = Worker(
        functions=queue.KiDevWorker.functions,
        queue_name=queue._QUEUE_PAID,
        redis_settings=queue._redis_settings(),
        on_startup=queue.KiDevWorker.on_startup,
        on_shutdown=queue.KiDevWorker.on_shutdown,
        max_jobs=1,
        poll_delay=0.25,
        # Phase 3.3: Import eines 32MB-ACCDB mit Sidecar-Phasen braucht
        # >300s (arq-Default job_timeout=300) — Timeout hat den Job gekillt,
        # obwohl to_thread-Analyse-Threads weiterliefen. 900s = 15min Obergrenze.
        # Befund 22.12.: §10.1a-vollstaendig braucht deutlich mehr (65-Objekt-
        # Idee > 900 s) — per KI_QUEUE_JOB_TIMEOUT ohne Code-Änderung anheben.
        job_timeout=queue.JOB_TIMEOUT,
        # MT Phase 4 (Review-R1 F1): Abort-Protokoll wie beim Free-Worker —
        # Purge markiert laufende Jobs im 'arq:abort'-Sorted-Set.
        allow_abort_jobs=True,
        burst=False,
    )
    free = Worker(
        functions=queue.KiDevWorker.functions,
        queue_name=queue._QUEUE_FREE,
        redis_settings=queue._redis_settings(),
        on_startup=queue.KiDevWorker.on_startup,
        on_shutdown=queue.KiDevWorker.on_shutdown,
        max_jobs=1,
        poll_delay=0.5,
        # Phase 3.3: wie paid — Import-Jobs auch im Free-Tier >300s moeglich.
        # Befund 22.12.: wie paid über KI_QUEUE_JOB_TIMEOUT anhebbar (§10.1a).
        job_timeout=queue.JOB_TIMEOUT,
        # MT Phase 4 (Review-R1 F1): Abort-Protokoll aktivieren — der Purge
        # markiert laufende Workspace-Jobs im 'arq:abort'-Sorted-Set; ohne
        # allow_abort_jobs würde arq das Set NICHT lesen.
        allow_abort_jobs=True,
        burst=False,
    )
    tasks = [asyncio.create_task(paid.main()), asyncio.create_task(free.main())]
    queue._WORKER_TASKS[:] = tasks
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        for t in pending:
            t.cancel()
    except asyncio.CancelledError:
        for t in tasks:
            t.cancel()

async def _worker_loop_task():
    try:
        await _worker_loop()
        await (queue._worker_down_error() if hasattr(queue, '_worker_down_error') else asyncio.sleep(0))
    except Exception as e:
        pass

@app.on_event("startup")
async def _queue_startup() -> None:
    """arq-Worker im selben Prozess starten (§19.9, Gradual Migration)."""
    if not queue.QUEUE_ENABLED:
        logging.getLogger(__name__).info("Queue deaktiviert (REDIS_URL fehlt) — Direktpfad")
        return
    queue._WORKER_TASKS.append(asyncio.create_task(_worker_loop()))

@app.on_event("shutdown")
async def _queue_shutdown() -> None:
    """arq-Worker-Tasks beenden."""
    for t in list(queue._WORKER_TASKS):
        t.cancel()
    queue._WORKER_TASKS.clear()

# Frontend dist einbinden (für Docker/Production — Vite build output)
_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    from starlette.middleware import Middleware
    from starlette.responses import Response

    @app.middleware("http")
    async def asset_cache_headers(request, call_next):
        """Set Cache-Control für /assets/* (immutable, 1 Jahr) — Vite hashed filenames."""
        response: Response = await call_next(request)
        if request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    app.mount("/assets", StaticFiles(
        directory=str(_FRONTEND_DIST / "assets"),
        html=False,
    ), name="assets")


# ---------------------------------------------------------------- Health/Meta

def modell_routing() -> dict:
    """Welches Modell welche Aufgabe übernimmt (Konzept §18.8).

    Zur Laufzeit aus `config` gelesen, damit der Endpoint dieselbe Wahrheit
    zeigt wie die Aufrufpfade — und ein `KI_LLM_MODEL_*`- bzw.
    llm_config.yaml-Wechsel im Container ohne Code-Änderung sichtbar wird.
    """
    return {
        "chat": config.LLM_MODEL_CHAT,
        "verfeinern": config.LLM_MODEL_VERFEINERN,
        "verfeinern_technisch": config.LLM_MODEL_VERFEINERN_TECHNISCH,
        "codegen": config.LLM_MODEL_CODEGEN,
        "technische_typen": sorted(generator.TECHNISCHE_TYPEN),
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "modell": LLM_MODEL,
            "provider": LLM_PROVIDER, "base_url": LLM_BASE_URL,
            "modelle": modell_routing()}


@app.get("/api/pqc/status")
def pqc_status():
    """PQC-Status (konzept/v009/15): hybride JWT + KMS Key-Exchange.

    PoC-Status-Endpoint ohne Key-Material; darf niemals 500 werfen.
    """
    ergebnis: dict = {"phase": "Phase 1: Hybrid (klassisch + PQC parallel)",
                      "standards": {"FIPS 203": "ML-KEM-768",
                                    "FIPS 204": "ML-DSA-65"}}
    try:
        from . import pqc as _pqc
        try:
            ergebnis["jwt"] = _pqc.jwt_status()
        except Exception as fehler:  # noqa: BLE001
            ergebnis["jwt"] = {"available": False,
                               "error": f"{type(fehler).__name__}: {fehler}"}
        try:
            from . import kms as _kms
            ergebnis["kms"] = _kms.pqc_kms_status()
        except Exception as fehler:  # noqa: BLE001
            ergebnis["kms"] = {"available": False,
                               "error": f"{type(fehler).__name__}: {fehler}"}
    except Exception as fehler:  # noqa: BLE001 - Status darf nie 500 werfen
        ergebnis["error"] = f"{type(fehler).__name__}: {fehler}"
    return ergebnis


@app.get("/api/typen")
def typen():
    from dataclasses import asdict

    from .models import (OBJEKT_TYPEN, STATUS, TYPEN,
                         VERFEINERUNG_ZIELE)
    return {"typen": TYPEN, "status": STATUS,
            "verfeinerung_ziele": VERFEINERUNG_ZIELE,
            "objekt_typen_meta": {t: asdict(m)
                                  for t, m in OBJEKT_TYPEN.items()}}


# ---------------------------------------------------------------- Auth (§19.1)

import stripe


class RegisterAnfrage(BaseModel):
    name: str
    email: str
    password: str
    # Missbrauchsschutz (rate_limit.py): Honeypot-Feld (fuer Menschen
    # unsichtbar, muss leer bleiben), Formular-Oeffnungszeit (ms, Client)
    # und ALTCHA-Loesung (nur bei KI_CAPTCHA_ENABLED=true). Alle optional —
    # API-Clients ohne diese Felder werden nicht blockiert.
    website: str | None = None
    form_started_at: int | None = None
    altcha: str | None = None


class LoginAnfrage(BaseModel):
    email: str
    password: str


@app.get("/api/auth/config")
async def get_auth_config():
    """Oeffentliche Client-Konfiguration fuer Login-/Registrierungsformular
    (kein Geheimnis): steuert, ob das Captcha-Widget geladen wird."""
    return {"captcha_enabled": rate_limit.captcha_enabled()}


@app.get("/api/auth/captcha-challenge")
async def get_auth_captcha_challenge():
    """ALTCHA-kompatible Proof-of-Work-Challenge (HMAC-signiert, 5 min gültig).
    Nur bei KI_CAPTCHA_ENABLED=true; sonst 404."""
    if not rate_limit.captcha_enabled():
        raise HTTPException(404, "Captcha ist nicht aktiviert")
    return rate_limit.captcha_challenge()


@app.post("/api/auth/register", status_code=201)
async def post_auth_register(anfrage: RegisterAnfrage, request: Request):
    """User registrieren (§19.1). Gibt {user, verify_token} zurück — KEIN JWT.

    Missbrauchsschutz (rate_limit.py): Rate-Limit je IP (429), Honeypot +
    Mindestausfüllzeit (400, neutral), optional ALTCHA-Captcha (400)."""
    await rate_limit.pruefe_register(request)
    rate_limit.pruefe_honeypot(request, anfrage.website,
                               anfrage.form_started_at)
    await rate_limit.pruefe_captcha(request, anfrage.altcha)
    try:
        ergebnis = await auth.register(anfrage.name, anfrage.email,
                                       anfrage.password)
    except auth.AuthFehler as e:
        raise HTTPException(422, str(e))
    await rate_limit.zaehle_registrierung(request)
    return ergebnis


@app.post("/api/auth/login")
async def post_auth_login(anfrage: LoginAnfrage, request: Request):
    """User einloggen (§19.1). Gibt {token, user} zurück.

    Nur Fehlversuche zählen (je IP und je IP+E-Mail); 429 bei Überschreitung,
    erfolgreicher Login setzt den IP+Konto-Zähler zurück."""
    await rate_limit.pruefe_login(request, anfrage.email)
    try:
        ergebnis = await auth.login(anfrage.email, anfrage.password)
    except auth.AuthFehler as e:
        await rate_limit.login_fehlversuch(request, anfrage.email)
        raise HTTPException(401, str(e))
    await rate_limit.login_erfolg(request, anfrage.email)
    return ergebnis


@app.get("/api/auth/verify")
async def get_auth_verify(token: str):
    """Verifizierungs-Link prüfen. Gibt {token, user} zurück (JWT bei Erfolg)."""
    try:
        return await auth.verify_email(token)
    except auth.AuthFehler as e:
        raise HTTPException(400, str(e))


@app.get("/api/auth/sso")
async def get_auth_sso(request: Request):
    """SSO: liest julyve_user Cookie von julyve.de, findet/erstellt User, gibt JWT.

    Die Website (julyve.de) ist der Auth-Provider. Der Cookie ist ein
    base64-kodiertes JSON mit {id, email, first_name, last_name}.
    Wir suchen den User per Email in users.json. Wenn er existiert,
    stellen wir ein JWT aus. Wenn nicht, erstellen wir ihn (auto-provisioning).
    """
    import base64
    cookie = request.cookies.get("julyve_user")
    if not cookie:
        raise HTTPException(401, "Kein SSO-Cookie vorhanden")
    try:
        user_data = json.loads(base64.b64decode(cookie))
    except Exception:
        raise HTTPException(401, "SSO-Cookie ungültig")
    email = user_data.get("email")
    if not email:
        raise HTTPException(401, "SSO-Cookie: keine Email")
    # User suchen (PG-Spur: PostgreSQL, JSON-Spur: users.json)
    existing = await auth.get_user_by_email(email)
    if existing:
        # Gap §4.11.1: Namen aus Cookie aktualisieren, falls abweichend
        cookie_name = " ".join(filter(None, [
            user_data.get("first_name", ""),
            user_data.get("last_name", "")
        ])) or email
        # Gap §4.11.1: Namen aus Cookie aktualisieren, falls abweichend
        # Gap §4.11.8: password_hash aus Cookie syncen (falls vorhanden)
        cookie_name = " ".join(filter(None, [
            user_data.get("first_name", ""),
            user_data.get("last_name", "")
        ])) or email
        cookie_pw_hash = user_data.get("password_hash")
        needs_update = (cookie_name != existing.get("name")) or                        (cookie_pw_hash and cookie_pw_hash != existing.get("passwort_hash"))
        if needs_update:
            felder = {}
            if cookie_name != existing.get("name"):
                felder["name"] = cookie_name
            if cookie_pw_hash and cookie_pw_hash != existing.get("passwort_hash"):
                felder["passwort_hash"] = cookie_pw_hash
            if felder:
                existing = await auth.update_user_felder(existing["id"], felder)
        # User existiert — JWT ausstellen
        token = auth._erstelle_token(existing)
        return {"token": token, "user": auth._user_ohne_hash(existing)}
    # User existiert noch nicht — auto-provisioning
    name = " ".join(filter(None, [
        user_data.get("first_name", ""),
        user_data.get("last_name", "")
    ])) or email
    # Falls Cookie password_hash enthält (bcrypt von Directus), User direkt anlegen
    # mit dem Hash — NICHT durch register() (sonst doppelt gehasht).
    cookie_pw_hash = user_data.get("password_hash")
    if cookie_pw_hash:
        # User manuell anlegen mit übernommenem Hash
        import time as _time
        user = {
            "id": str(uuid.uuid4()),
            "name": name,
            "email": email,
            "passwort_hash": cookie_pw_hash,
            "rolle": "editor",
            "verified": True,
            "created_at": _time.strftime("%Y-%m-%dT%H:%M:%S", _time.localtime()),
        }
        if auth._pg_aktiv():
            user = await auth.pg_user_speichern(user)
        else:
            users = auth._lade_users()
            users.append(user)
            auth._schreibe_users(users)
        token = auth._erstelle_token(user)
        return {"token": token, "user": auth._user_ohne_hash(user)}
    # Kein password_hash im Cookie → random Passwort (wie bisher)
    try:
        result = await auth.register(
            name=name, email=email,
            password=str(uuid.uuid4()),
        )
        if "token" in result:
            return result
        # Wenn register keinen Token zurückgibt (unverified), User manuell aktivieren
        u = await auth.get_user_by_email(email)
        if u:
            u = await auth.update_user_felder(
                u["id"], {"verified": True, "verify_token": None})
            token = auth._erstelle_token(u)
            return {"token": token, "user": auth._user_ohne_hash(u)}
        raise HTTPException(500, "SSO: User konnte nicht aktiviert werden")
    except auth.AuthFehler as e:
        raise HTTPException(422, str(e))


class IdmLoginAnfrage(BaseModel):
    idm_token: str = ""


@app.post("/api/auth/idm-login")
async def post_auth_idm_login(anfrage: IdmLoginAnfrage | None = None,
                              credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security),
                              ) -> dict:
    """IDM-SSO-Login (echtes SSO, Julyve-IDM als Identity Provider).

    Nimmt einen RS256-IDM-Access-Token (JSON-Body {idm_token} oder als
    Authorization-Bearer), validiert ihn gegen das IDM-JWKS
    (backend/idm_sso.validate_idm_token) und ordnet den Studio-User via
    Email-Blind-Index (email_bidx = gleiche Email = gleicher User) zu -
    mit best-effort Auto-Provisioning. Rueckgabe wie /api/auth/login:
    {token, user} studio-eigenes HS256-Session-JWT.
    Fallback-Regel: IDM nicht erreichbar -> 401 (kein Betriebsbruch).
    """
    token = (credentials.credentials if credentials else "") or \
        ((anfrage.idm_token if anfrage else "") or "")
    if not token.strip():
        raise HTTPException(401, "kein IDM-Token uebergeben "
                                 "(JSON {idm_token} oder Authorization-Bearer)")
    try:
        claims = await idm_sso.validate_idm_token(token.strip())
        ergebnis = await idm_sso.login_via_idm(claims)
    except idm_sso.IdmFehler as fehler:
        raise HTTPException(401, f"IDM-SSO fehlgeschlagen: {fehler}")
    except auth.AuthFehler as fehler:
        raise HTTPException(401, f"IDM-SSO fehlgeschlagen: {fehler}")
    return ergebnis


@app.get("/api/auth/me")
async def get_auth_me(credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security),
                ):
    """Aktuellen User aus Token liefern (§19.1). Erfordert gültiges JWT.

    Multi-Tenant Phase 3 (Task 3.4): über auth_middleware.get_current_user
    geladen → user['workspaces'] enthält die aktiven Memberships als
    Switcher-Grundlage (Workspace-Switcher rendert bei ≥2 Einträgen).
    """
    if credentials is None:
        raise HTTPException(401, "Authorization-Header fehlt")
    try:
        return {"user": await auth_middleware.get_current_user_profil(credentials)}
    except auth.AuthFehler as e:
        raise HTTPException(401, str(e))


class ProfileUpdate(BaseModel):
    """PATCH /api/auth/me — Profil aktualisieren (Passwort-Felder folgen separat)."""
    name: str | None = None
    phone: str | None = None
    firma: str | None = None


@app.get("/api/users/lookup")
async def lookup_user_by_email(
    email: str,
    credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security),
) -> dict:
    """User-ID anhand der E-Mail finden (für Projekt-Einladungen).

    Ersetzt das alte prompt(`User-ID für …`) im Frontend.
    Liefert {id, name, email} ohne Hash — oder 404 wenn nicht gefunden."""
    if credentials is None:
        raise HTTPException(401, "Authorization-Header fehlt")
    try:
        await auth_middleware.get_current_user(credentials)
    except auth.AuthFehler as e:
        raise HTTPException(401, str(e))

    user = await auth.get_user_by_email(email.strip().lower())
    if not user:
        raise HTTPException(404, "Kein User mit dieser E-Mail gefunden")
    return {"id": user["id"], "name": user.get("name", ""), "email": user.get("email", "")}


@app.patch("/api/auth/me")
async def patch_auth_me(
    anfrage: ProfileUpdate,
    credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security),
) -> dict:
    """Aktuellen User aktualisieren (Name, Telefon, Firma). Erfordert gültiges JWT."""
    if credentials is None:
        raise HTTPException(401, "Authorization-Header fehlt")
    try:
        user = await auth_middleware.get_current_user_profil(credentials)
    except auth.AuthFehler as e:
        raise HTTPException(401, str(e))

    felder: dict = {}
    if anfrage.name is not None and anfrage.name.strip():
        felder["name"] = anfrage.name.strip()
    if anfrage.phone is not None:
        felder["phone"] = anfrage.phone.strip()
    if anfrage.firma is not None:
        felder["firma"] = anfrage.firma.strip()

    if not felder:
        return {"user": user}

    aktualisiert = await auth.update_user_felder(user["id"], felder)
    if aktualisiert is None:
        raise HTTPException(404, "User nicht gefunden")

    # Collab-Name im Frontend synchronisieren — der aktualisierte Name
    # wird über GET /api/auth/me beim nächsten App-Reload geholt.
    return {"user": aktualisiert}


# ------------------------------------------------ API-Key-Verwaltung (Phase 2, Task 2.3)
# Konzept: konzept_enterprise_workspaces_v3.md §3 — user-proxy Keys mit
# show-once-Klartext. Die Endpoints sind NUR per JWT erreichbar (Middleware
# blockt jve_pat_*-Bearer hier mit 403 — Key verwaltet keinen Key).

class ApiKeyAnfrage(BaseModel):
    name: str
    mcp_enabled: bool = False
    expires_at: str | None = None   # YYYY-MM-DD oder ISO-8601; None = 10 Jahre


@app.post("/api/auth/api-keys", status_code=201)
async def post_api_key(erstellen: ApiKeyAnfrage,
                       aktueller: dict = Depends(auth_middleware.get_current_user),
                       credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security),
                       ):
    """Neuen API-Key generieren (show-once Klartext in DER Antwort).

    - Body: {name, mcp_enabled, expires_at} (expires_at optional).
    - Workspace-Bindung: erste aktive Membership des Users (Phase 3 macht
      daraus eine explizite Auswahl im Switcher-Kontext).
    - Klartext NUR hier — danach ist er unwiederbringlich weg (SHA-256-hash).
    """
    token = credentials.credentials if credentials else ""
    if token.startswith(auth.API_KEY_PREFIX):
        raise HTTPException(403, "API-Keys dürfen keinen Key verwalten (JWT-Login erforderlich)")
    try:
        ergebnis = await auth.api_keys_erstellen(
            aktueller, erstellen.name, erstellen.mcp_enabled,
            erstellen.expires_at)
    except auth.AuthFehler as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    logging.getLogger(__name__).info(
        "API-Key erstellt: user=%s key=%s mcp=%s expires=%s",
        aktueller.get("id"), ergebnis.get("key_prefix"),
        erstellen.mcp_enabled, ergebnis.get("expires_at"))
    return ergebnis


@app.get("/api/auth/api-keys")
async def get_api_keys(aktueller: dict = Depends(auth_middleware.get_current_user)):
    """Alle API-Keys des Users listen — KEIN Klartext (nur key_prefix)."""
    if aktueller.get("auth_source") == "api_key":
        raise HTTPException(403, "API-Keys dürfen keinen Key verwalten (JWT-Login erforderlich)")
    keys = await auth.api_keys_des_users(aktueller["id"])
    return {"keys": keys, "anzahl": len(keys)}


@app.delete("/api/auth/api-keys/{key_id}")
async def delete_api_key(key_id: str,
                         aktueller: dict = Depends(auth_middleware.get_current_user)):
    """API-Key widerrufen (revoked_at = now()) — sofort unwirksam (401 beim
    nächsten Request). Ownership-Check: nur der Key-Eigentümer selbst."""
    if aktueller.get("auth_source") == "api_key":
        raise HTTPException(403, "API-Keys dürfen keinen Key verwalten (JWT-Login erforderlich)")
    revoked = await auth.api_key_revoken(aktueller["id"], key_id)
    if not revoked:
        raise HTTPException(404, "Key nicht gefunden (oder gehört nicht dir / bereits revoked)")
    logging.getLogger(__name__).info(
        "API-Key revoked: user=%s key_id=%s", aktueller.get("id"), key_id)
    return {"status": "revoked", "key_id": key_id}


# ---------------------------------------------------------------- DSGVO (§4.2)
# Task t_1017350e: Pseudonymisierung statt physischer Löschung — die Audit-
# Historie (architecture_node_revisions, IDW PS 330/SOX) darf nach Art. 17
# DSGVO nicht gelöscht werden, aber personenbezogene Daten müssen verschwinden.

async def _assert_user_verwaltung(aktuer_user: dict, ziel_user_id: str) -> None:
    """Admin/Owner-Autorisierung für User-Verwaltung (Task §3).

    Erlaubt:
    - users.rolle=admin (globaler Admin),
    - Workspace-Admin, der einen Membership-Kontext mit dem Ziel-User teilt,
    - der Ziel-User SELBST (Art. 17 DSGVO: Recht auf Löschung der eigenen PII —
      Self-Service-Account-Löschung ist der eigentliche Betroffenheitsfall).
    Dev-Modus (id='user') → erlaubt (Test-Kompatibilität wie get_current_user).
    """
    if auth.dev_modus_aktiv():
        return  # Dev-Modus: nur mit KI_DEV_MODE=true
    if str(aktuer_user.get("id")) == "user":
        return
    if str(aktuer_user.get("id")) == str(ziel_user_id):
        return  # Self-Service: User löscht den eigenen Account (Art. 17)
    if aktuer_user.get("rolle") == "admin":
        return
    if auth._pg_aktiv():
        from . import database as _db
        eigene = {
            str(m2.get("workspace_id")) for m2 in
            (aktuer_user.get("workspaces") or [])
            if m2.get("role") == "admin"}
        if eigene:
            rows = await _db.workspace_memberships_eines_users(ziel_user_id)
            for m in rows:
                if str(m.get("workspace_id", "")) in eigene:
                    return
    raise HTTPException(403, "Nur admin/Workspace-Admin darf User verwalten")


@app.delete("/api/auth/users/{user_id}", status_code=200)
async def delete_auth_user(
    user_id: str,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """User PSEUDONYMISIEREN (DSGVO Art. 17) statt physisch löschen (Task §3).

    - Nur admin/Workspace-Owner-Admin darf ausführen (403 sonst).
    - Ruft gdpr_anonymize_user() (Stored Function bzw. JSON-Äquivalent):
      Name → 'Ehemaliger Nutzer #<id8>', Email → 'deleted_<id8>@anonymized.local',
      Hash/Token gelöscht, verified=False. Die UUID bleibt — Referenzen (Revisions-
      Historie, Ownership, Subscriptions, Memberships) bleiben intakt.
    - Audit-Log-Eintrag: 'User {name} anonymized by {admin}'.
    """
    await _assert_user_verwaltung(aktueller, user_id)
    vorher = await auth.gdpr_user_anonymisieren(user_id)
    if vorher is None:
        raise HTTPException(404, f"User {user_id} nicht gefunden")
    logging.getLogger(__name__).info(
        "User %s (%s) anonymized by %s",
        vorher.get("name"), user_id, aktueller.get("id"))
    return {
        "status": "anonymized",
        "user_id": user_id,
        "vorher": {"name": vorher.get("name"), "email": vorher.get("email")},
        "audit": f"User {vorher.get('name')} anonymized by {aktueller.get('id')}",
    }


# Fix #4 (Konzept §19.9): Self-Service User-Löschung — der eingeloggte User
# löscht seinen eigenen Account. Anders als der Admin-Endpunkt oben
# (anonymisiert nur), löscht dieser Endpunkt auch die Workspaces und
# Memberships des Users und entfernt ihn aus beiden Tabellen.
@app.delete("/api/auth/user", status_code=200)
async def delete_self_user(
    bestaetigung: str = "",
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Eigenen Account löschen (Self-Service, DSGVO).

    Ablauf (atomar via DB-Transaktionen wo möglich):
      1. default_workspace_id = NULL (FKConstraint users_default_ws_fk)
      2. Memberships des Users in allen Workspaces löschen
      3. Workspaces des Users: Schema DROP CASCADE + Registry-Row löschen
      4. User aus aistudio_*.users und julyve_enterprise.users löschen
    """
    user_id = str(aktueller.get("id") or "")
    if not user_id or user_id == "user":
        # Sicherheitsfix 20.12.2026: der anonyme Dev-Fallback darf nie löschen
        raise HTTPException(401, "Nicht eingeloggt")
    if aktueller.get("auth_source") == "api_key" or aktueller.get("is_agent"):
        raise HTTPException(403, "Account-Löschung nur interaktiv, nicht per API-Key")
    # Explizite Bestätigung: ?bestaetigung=<eigene E-Mail-Adresse>
    email = str(aktueller.get("email") or "").strip().lower()
    if not email or bestaetigung.strip().lower() != email:
        raise HTTPException(400, "Bestätigung fehlt: ?bestaetigung=<eigene E-Mail-Adresse>")

    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(501, "User-Löschung erfordert PostgreSQL")

    try:
        # 1. default_workspace_id auf NULL (sonst FK-Verletzung)
        await pool.execute(
            "UPDATE julyve_enterprise.users SET default_workspace_id = NULL "
            "WHERE id = $1", user_id)

        # 2. Memberships löschen
        await pool.execute(
            "DELETE FROM julyve_enterprise.workspace_memberships "
            "WHERE user_id = $1", user_id)

        # 3. Eigene Workspaces: Schema droppen + Row löschen
        ws_rows = await pool.fetch(
            "SELECT id, schema_name FROM julyve_enterprise.workspaces "
            "WHERE owner_user_id = $1", user_id)
        for ws in ws_rows:
            schema = ws.get("schema_name")
            if schema and database.workspace_schema_gueltig(str(schema)):
                try:
                    await pool.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
                except Exception:
                    pass
            await pool.execute(
                "DELETE FROM julyve_enterprise.workspaces WHERE id = $1",
                ws["id"])

        # 4. User aus beiden Tabellen löschen
        await pool.execute(
            "DELETE FROM julyve_enterprise.users WHERE id = $1", user_id)
        await pool.execute(
            f'DELETE FROM {auth._T_USERS} WHERE id = $1', user_id)
    except Exception as e:
        raise HTTPException(500, f"User-Löschung fehlgeschlagen: {e}")

    logging.getLogger(__name__).info(
        "User %s self-deleted (Self-Service)", user_id[:8])
    auth.cache_aktualisieren([])
    return {
        "status": "deleted",
        "user_id": user_id,
    }


@app.delete("/api/auth/workspaces/{workspace_id}/members/{member_user_id}",
            status_code=200)
async def delete_workspace_member(
    workspace_id: str,
    member_user_id: str,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Member aus einem Workspace entfernen (revoked_at = now()) + Ownership-Warnung (Task §4).

    - Nur Workspace-Admin darf entfernen.
    - Prüft, ob der User als Owner (business/data/it/ai) in architecture_nodes
      eingetragen ist → Warnung 'User ist Owner bei N Objekten — bitte Nachfolger
      wählen' im Response (mit Objektliste je Workspace).
    - Pseudonymisierung passiert hier NICHT — nur die Membership wird revoked.
      Die eigentliche Pseudonymisierung (Art. 17) läuft über
      DELETE /api/auth/users/{id}, wenn keine aktiven Memberships mehr bestehen.
    """
    await _assert_user_verwaltung(aktueller, member_user_id)
    if not auth._pg_aktiv():
        raise HTTPException(501,
                            "Workspace-Members-Verwaltung erfordert PostgreSQL "
                            "(Multi-Tenant Phase 1)")
    from . import database as _db
    membership = await _db.workspace_membership_holen(workspace_id, member_user_id)
    if membership is None:
        raise HTTPException(404, "Membership nicht gefunden (oder bereits revoked)")
    # Workspace-Admin-Prüfung: der AUFRUFENDE muss im ZIEL-Workspace admin sein,
    # oder globaler users.rolle=admin sein (über _assert_user_verwaltung abgedeckt).
    if aktueller.get("rolle") != "admin":
        aufrufer_ws = [m for m in (aktueller.get("workspaces") or [])
                       if str(m.get("workspace_id")) == workspace_id]
        if not aufrufer_ws or aufrufer_ws[0].get("role") != "admin":
            raise HTTPException(403,
                                "Nur Workspace-Admin darf Members entfernen")
    revoked = await _db.workspace_membership_revoken(workspace_id, member_user_id)
    if not revoked:
        raise HTTPException(500, "Membership konnte nicht revoked werden")
    # Ownership-Warnung: Owner-Rollen des Users über alle Workspaces zählen.
    warnung = None
    owner_count = 0
    try:
        owner_count = await _db.gdpr_ownership_zaehlen(member_user_id)
    except Exception as e:  # noqa: BLE001 — Warnung darf nicht blocken
        logging.getLogger(__name__).warning(
            "Ownership-Zählung für %s fehlgeschlagen: %s", member_user_id, e)
    if owner_count > 0:
        warnung = (f"User ist Owner bei {owner_count} Objekten — "
                   "bitte Nachfolger wählen")
    logging.getLogger(__name__).info(
        "Workspace-Member %s aus %s removed by %s (owner_count=%s)",
        member_user_id, workspace_id, aktueller.get("id"), owner_count)
    return {
        "status": "revoked",
        "workspace_id": workspace_id,
        "user_id": member_user_id,
        "owner_count": owner_count,
        "warnung": warnung,
    }


# ------------------------------------------------ Workspace-Verwaltung (Phase 3,
# t_8e6c6551) — Mitglieder, Einladen, Rolle, Info/Update, Billing.
# Konzept: konzept_v006/04_multi_tenant.md §4/§5.4, Task 3.1/3.2.


def _ist_workspace_admin(aktueller: dict, workspace_id: str) -> bool:
    """Admin-Check für Workspace-Verwaltung (Task 3.1: nur für Admin/Owner).

    admin = users.rolle=admin (globaler Admin) ODER aktive Membership mit
    role='admin' im Ziel-Workspace (aus get_current_user.workspaces).
    Owner-Workspace-Besitzer fallen über die Membership-Rolle mit rein.
    Dev-Modus (id='user') und API-Keys: False (Keys verwalten keine Member).
    """
    if aktueller.get("auth_source") == "api_key":
        return False
    if str(aktueller.get("id")) == "user":
        return True  # Dev-Modus — Testkompatibilität wie get_current_user
    if aktueller.get("rolle") == "admin":
        return True
    for m in (aktueller.get("workspaces") or []):
        if (str(m.get("workspace_id") or "") == str(workspace_id)
                and str(m.get("role") or "") == "admin"):
            return True
    return False


_ERLAUBTE_INVITE_ROLLEN = ("admin", "member", "viewer")


class WorkspaceEinladungAnfrage(BaseModel):
    email: str
    role: str = "member"          # admin | member | viewer
    # True: Invite-Token im Response mitliefern (Dev/Test ohne Mail-Infra).
    # Prod (KI_MAIL_ENABLED=true) versendet die Einladung per Mail.
    token_im_response: bool = False


class WorkspaceRolleAnfrage(BaseModel):
    role: str  # admin | member | viewer


class WorkspaceUpdateAnfrage(BaseModel):
    name: str


@app.get("/api/auth/workspaces/{workspace_id}/members")
async def get_workspace_members(
    workspace_id: str,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Mitgliederliste eines Workspaces (NUR Admin/Owner — Task 3.1).

    Spalten: user_id, email, name, member_role (admin/member/viewer),
    status ('aktiv'|'eingeladen'), invited_at, accepted_at, api_keys_count.
    Member bekommen 403 — das UI blendet den Workspace-Tab für sie aus.
    """
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    if not _ist_workspace_admin(aktueller, workspace_id):
        raise HTTPException(403, "Nur Workspace-Admin sieht die Mitgliederliste")
    from . import database as _db
    members = await _db.workspace_members_auflisten(workspace_id)
    logging.getLogger(__name__).info(
        "Workspace-Members gelistet: ws=%s durch=%s (n=%d)",
        workspace_id[:8], aktueller.get("id"), len(members))
    return {"members": members, "anzahl": len(members)}


@app.post("/api/auth/workspaces/{workspace_id}/invite", status_code=201)
async def post_workspace_invite(
    workspace_id: str,
    anfrage: WorkspaceEinladungAnfrage,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """User in einen Workspace einladen (Task 3.1: E-Mail + Rolle).

    - E-Mail existiert bereits als User: Membership-Zeile sofort angelegt
      (accepted_at=NULL, Status 'eingeladen' in der Mitgliederliste) —
      angenommen wird über POST /einladung/annehmen.
    - E-Mail existiert NICHT: Einladung in workspace_invitations (0009) +
      kurzlebiger Invite-JWT (24h). Der User registriert sich mit dieser
      E-Mail und nimmt via /einladung/annehmen (Bearer = Invite-Token) an.
    - Mail-Versand nur bei KI_MAIL_ENABLED=true; sonst ist token_im_response
      der Dev-Weg.
    """
    if anfrage.role not in _ERLAUBTE_INVITE_ROLLEN:
        raise HTTPException(422, f"Ungültige Rolle: {anfrage.role} "
                                 f"(erlaubt: {', '.join(_ERLAUBTE_INVITE_ROLLEN)})")
    email = (anfrage.email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Ungültige E-Mail-Adresse")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    if not _ist_workspace_admin(aktueller, workspace_id):
        raise HTTPException(403, "Nur Workspace-Admin darf User einladen")
    from . import database as _db

    invite_token: str | None = None
    if not await auth.get_user_by_email(email):
        invite_token = auth.erstelle_invite_token(workspace_id, email)
        token_hash = auth.hash_invite_token(invite_token)
    else:
        token_hash = None
    try:
        ergebnis = await _db.workspace_einladen(
            workspace_id, email, anfrage.role,
            str(aktueller.get("id") or "") or None, token_hash=token_hash)
    except ValueError as e:
        msg = str(e)
        raise HTTPException(404 if "nicht gefunden" in msg else 422, msg)

    mail_enabled = os.environ.get("KI_MAIL_ENABLED", "false").lower() == "true"
    if invite_token and mail_enabled:
        ws_info = await _db.workspace_info_holen(workspace_id) or {}
        ws_name = str(ws_info.get("name") or "Workspace")
        try:
            from . import mail
            mail.sende_mail(
                email,
                f"Einladung zu '{ws_name}' auf KI-Entwicklung",
                "Hallo,\n\ndu wurdest als " + anfrage.role + " in den Workspace "
                "'" + ws_name + "' eingeladen.\n\n"
                "Registriere dich mit dieser E-Mail und nimm die Einladung an: "
                "https://ki-entwicklung-test.julyve.de/accept-invite"
                "?token=" + invite_token + "\n\n"
                "Der Link ist 24 Stunden gültig und kann nur einmal verwendet "
                "werden.\n")
            ergebnis["mail_versendet"] = True
        except Exception as e:  # noqa: BLE001 — Mail darf nicht blocken
            logging.getLogger(__name__).warning(
                "Einladungsmail an %s fehlgeschlagen: %s", email[:3] + "***", e)
            ergebnis["mail_versendet"] = False
    if invite_token and anfrage.token_im_response:
        ergebnis["invite_token"] = invite_token
    logging.getLogger(__name__).info(
        "Workspace-Einladung: ws=%s email=%s*** role=%s durch=%s",
        workspace_id[:8], email[:3], anfrage.role, aktueller.get("id"))
    return ergebnis


@app.post("/api/auth/workspaces/{workspace_id}/einladung/annehmen")
async def post_einladung_annehmen(
    workspace_id: str,
    request: Request,
):
    """Eingeladenen User die eigene Membership aktivieren (Verifikation:
    'Eingeladener User kann Einladung annehmen').

    Bearer ist hier KONTEXTABHÄNGIG zweiwertig:
    - Fall B (User existiert + offene Membership): Bearer = normales JWT →
      auth_middleware-Verifikation; Membership accepted_at=now().
    - Fall A (Einladung vor Registration): Bearer = Invite-Token (24h,
      einmalig); der aufrufende Account MUSS mit der eingeladenen E-Mail
      registriert sein (Gleichheitscheck JWT-E-Mail vs. Token-E-Mail).

    Da auth_middleware.get_current_user einen Invite-Sub als ungültigen
    User-JWT mit 401 abweisen würde (bevor der Fall-A-Pfad je erreicht
    wird), verifiziert der Endpoint selbst: ZUERST Invite-Token-Check,
    DANN normale User-Auth. Dev-Modus (id='user') bleibt bewusst
    ausgeschlossen (keine echten Accounts im Flat-File-Fallback).
    """
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    from . import database as _db

    authz = (request.headers.get("authorization") or "")
    schema, _, bearer = authz.partition(" ")
    bearer = bearer.strip()
    if not bearer:
        raise HTTPException(401, "Authorization-Header fehlt")

    aktueller: dict = dict()  # noqa: F841 — unten gesetzt
    invite_payload = auth.einladung_sub_verified(bearer)
    if invite_payload is not None:
        if str(invite_payload.get("workspace_id") or "") != workspace_id:
            raise HTTPException(422, "Invite-Token gehört zu anderem "
                                     "Workspace")
        token_email = str(invite_payload.get("email") or "").strip().lower()
        user = await auth.get_user_by_email(token_email)
        if not user:
            raise HTTPException(401, "Account mit der eingeladenen E-Mail "
                                     "noch nicht registriert — bitte zuerst "
                                     "registrieren, dann erneut annehmen")
        aktueller = {
            "id": str(user.get("id") or ""),
            "email": (user.get("email") or "").strip().lower(),
            "rolle": user.get("rolle") or "editor",
            "auth_source": "invitation",
        }
    else:
        # Fall B: normales JWT verifizieren (Invite-Sub fällt hier mit
        # 401 durch — bewusst: kein gültiger Kontext ohne echten Login).
        token_email = None
        try:
            aktueller = await auth.get_user(bearer)
        except auth.AuthFehler as e:
            raise HTTPException(401, str(e))
        if bearer.startswith(auth.API_KEY_PREFIX):
            raise HTTPException(403, "API-Keys dürfen keine Einladungen "
                                     "annehmen")

    user_id = str(aktueller.get("id") or "")
    if not user_id or user_id == "user":
        raise HTTPException(401, "Annahme erfordert echten Login (kein "
                                 "Dev-Modus)")

    # Fall B: eigene aktive Membership (accepted_at NULL) annehmen.
    # workspace_membership_akzeptieren setzt accepted_at=now(); UPDATE 0
    # heißt: bereits angenommen (oder revoked) → 409.
    if await _db.workspace_membership_holen(workspace_id, user_id):
        ok = await _db.workspace_membership_akzeptieren(workspace_id, user_id)
        if not ok:
            raise HTTPException(409, "Einladung bereits angenommen")
        memb_neu = await _db.workspace_membership_holen(workspace_id, user_id)
        logging.getLogger(__name__).info(
            "Einladung angenommen (Membership): ws=%s user=%s",
            workspace_id[:8], user_id)
        return {"status": "aktiv", "workspace_id": workspace_id,
                "role": (memb_neu or {}).get("role"), "user_id": user_id,
                "weg": "membership"}

    # Fall B-JWT lieferte KEINE offene Membership → 401.
    if token_email is None:
        raise HTTPException(401, "Keine offene Einladung für diesen Account "
                                 "(JWT ohne offene Membership — Annahme nur "
                                 "mit Invite-Token möglich)")
    # Fall A weiter: Token einmalig verbrennen + Membership aktivieren.
    accept = await _db.workspace_einladung_token_burnen(
        workspace_id, token_email, auth.hash_invite_token(bearer), user_id)
    if accept is None:
        raise HTTPException(410, "Einladung nicht mehr gültig (bereits "
                                 "angenommen, widerrufen oder Token veraltet)")
    logging.getLogger(__name__).info(
        "Einladung angenommen (Invitation): ws=%s user=%s",
        workspace_id[:8], user_id)
    return {"status": "aktiv", "workspace_id": workspace_id,
            "role": accept.get("role"), "user_id": user_id,
            "weg": "invitation"}


@app.patch("/api/auth/workspaces/{workspace_id}/members/{member_user_id}")
async def patch_workspace_member_rolle(
    workspace_id: str,
    member_user_id: str,
    anfrage: WorkspaceRolleAnfrage,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Rolle eines Mitglieds ändern (Task 3.1: admin/member/viewer).

    Bewusst KEIN Selbst-Degrade-Schutz im Backend — der Admin kann sich
    selbst degradieren (Risiko-Hinweis im UI). Owner-Besitzer fallen
    über ihre Membership-Rolle admin mit rein (owner_user_id = admin-Zeile).
    """
    if anfrage.role not in _ERLAUBTE_INVITE_ROLLEN:
        raise HTTPException(422, f"Ungültige Rolle: {anfrage.role} "
                                 f"(erlaubt: {', '.join(_ERLAUBTE_INVITE_ROLLEN)})")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    if not _ist_workspace_admin(aktueller, workspace_id):
        raise HTTPException(403, "Nur Workspace-Admin darf Rollen ändern")
    from . import database as _db
    ok = await _db.workspace_membership_rolle_setzen(
        workspace_id, member_user_id, anfrage.role)
    if not ok:
        raise HTTPException(404, "Membership nicht gefunden (oder bereits "
                                 "revoked)")
    logging.getLogger(__name__).info(
        "Workspace-Rolle geändert: ws=%s user=%s role=%s durch=%s",
        workspace_id[:8], member_user_id, anfrage.role, aktueller.get("id"))
    return {"status": "aktualisiert", "workspace_id": workspace_id,
            "user_id": member_user_id, "role": anfrage.role}


@app.get("/api/auth/workspaces/{workspace_id}")
async def get_workspace_info(
    workspace_id: str,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Workspace-Info (Task 3.1: Name, Schema-Name, ID, Tier, Credits,
    Reset-Tag). Für ALLE Mitglieder sichtbar (Credits-Anzeige); Admin-Details
    (owner_user_id, stripe_ids) nur für Admins.
    """
    try:
        uuid.UUID(workspace_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    ist_admin = _ist_workspace_admin(aktueller, workspace_id)
    ist_member = any(
        str(m.get("workspace_id") or "") == workspace_id
        for m in (aktueller.get("workspaces") or []))
    if not (ist_admin or ist_member):
        raise HTTPException(403, "Nur Workspace-Mitglieder sehen Workspace-Details")
    from . import database as _db
    info = await _db.workspace_info_holen(workspace_id)
    if info is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    if not ist_admin:
        info.pop("owner_user_id", None)
        info.pop("stripe_customer_id", None)
        info.pop("stripe_subscription_id", None)
    # MT Phase 4 (t_e65fd7d6): Lifecycle-Felder für das Frontend —
    # Export-Button-Sichtbarkeit + Schonfrist-Countdown (Konzept §9.3).
    # canceled_at ist nach Phase-4-Migration immer da; alter Snapshots können
    # es noch nicht tragen → get-Kernel mit Default None.
    info.setdefault("canceled_at", None)
    rest_tage = None
    if info.get("canceled_at") and info.get("tier_status") == "canceled":
        try:
            import datetime as _dt
            raw = str(info["canceled_at"])
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            cancel_dt = _dt.datetime.fromisoformat(raw)
            if cancel_dt.tzinfo is None:
                cancel_dt = cancel_dt.replace(tzinfo=_dt.timezone.utc)
            verstrichen = (_dt.datetime.now(_dt.timezone.utc) - cancel_dt).days
            rest_tage = max(0, 90 - verstrichen)
        except (ValueError, TypeError):
            rest_tage = None
    info["schonfrist_rest_tage"] = rest_tage
    return {"workspace": info, "ist_admin": ist_admin}


@app.patch("/api/auth/workspaces/{workspace_id}")
async def patch_workspace_info(
    workspace_id: str,
    anfrage: WorkspaceUpdateAnfrage,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Workspace-Name ändern (Task 3.1: Name editierbar, nur Admin/Owner)."""
    if not anfrage.name or not anfrage.name.strip():
        raise HTTPException(422, "Name darf nicht leer sein")
    if len(anfrage.name.strip()) > 100:
        raise HTTPException(422, "Name zu lang (max. 100 Zeichen)")
    try:
        uuid.UUID(workspace_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Verwaltung erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    if not _ist_workspace_admin(aktueller, workspace_id):
        raise HTTPException(403, "Nur Workspace-Admin darf Workspace-Settings ändern")
    from . import database as _db
    info = await _db.workspace_aktualisieren(
        workspace_id, {"name": anfrage.name.strip()})
    if info is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    logging.getLogger(__name__).info(
        "Workspace umbenannt: ws=%s durch=%s", workspace_id[:8],
        aktueller.get("id"))
    return {"workspace": info}


# ------------------------------------------------ Stripe Portal/Checkout
# (Task 3.2). Stripe fehlt im Test-Setup bewusst → 501 mit klarer Meldung
# statt erfundener Links. Prod setzt STRIPE_SECRET_KEY + Price-IDs per env.

class StripeCheckoutAnfrage(BaseModel):
    workspace_id: str
    tier: str  # professional | business | enterprise


def _stripe_secret_vorhanden() -> bool:
    """True wenn STRIPE_SECRET_KEY konfiguriert (lazy geladen)."""
    secret, _ = stripe_webhook._lade_stripe_config()
    return bool(secret)


_STRIPE_RETURN_URL = os.environ.get(
    "KI_STRIPE_RETURN_URL",
    "https://ki-entwicklung-test.julyve.de")


@app.post("/api/stripe/portal-link")
async def post_stripe_portal_link(
    anfrage: dict,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Stripe Customer Portal Session für einen Workspace (Task 3.2).

    Admin-only. 409 wenn der Workspace kein Stripe-Customer ist (kein Abo),
    501 wenn Stripe im Setup nicht konfiguriert ist.
    """
    ws_id = str((anfrage or {}).get("workspace_id") or "")
    if not ws_id:
        raise HTTPException(422, "workspace_id erforderlich")
    try:
        uuid.UUID(ws_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Billing erfordert PostgreSQL (Multi-Tenant "
                                 "Phase 1)")
    if not _ist_workspace_admin(aktueller, ws_id):
        raise HTTPException(403, "Nur Workspace-Admin sieht Billing")
    from . import database as _db
    info = await _db.workspace_info_holen(ws_id)
    if info is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    customer_id = str(info.get("stripe_customer_id") or "")
    if not customer_id:
        raise HTTPException(409, "Workspace hat noch kein Stripe-Customer-Konto "
                                 "(kein Abo) — zuerst Tier-Checkout abschließen")
    if not _stripe_secret_vorhanden():
        raise HTTPException(501, "Stripe nicht konfiguriert (STRIPE_SECRET_KEY "
                                 "fehlt — Test/dev)")
    try:
        session = stripe.billing_portal.Session.create(
            customer=customer_id, return_url=_STRIPE_RETURN_URL + "#/settings/billing")
    except Exception as e:  # noqa: BLE001 — Stripe-API-Fehler sichtbar machen
        logging.getLogger(__name__).warning(
            "Stripe-Portal-Session fehlgeschlagen: %s", e)
        raise HTTPException(502, f"Stripe-Fehler: {e}")
    return {"url": session.url}


@app.post("/api/stripe/checkout")
async def post_stripe_checkout(
    anfrage: StripeCheckoutAnfrage,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Stripe Checkout Session für ein Tier-Upgrade (Task 3.2).

    Tier → Price-ID aus KI_STRIPE_PRICE_{TIER} (env). Nach successful payment
    setzt der bestehende Webhook (checkout.session.completed) Tier+Credits —
    der Phase-2-Handler koppelt bereits an workspace_id via metadata.
    """
    if anfrage.tier not in ("professional", "business", "enterprise"):
        raise HTTPException(422, "Ungültiges Tier (erlaubt: professional, "
                                 "business, enterprise)")
    try:
        uuid.UUID(anfrage.workspace_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Billing erfordert PostgreSQL (Multi-Tenant "
                                 "Phase 1)")
    if not _ist_workspace_admin(aktueller, anfrage.workspace_id):
        raise HTTPException(403, "Nur Workspace-Admin darf upgraden")
    if not _stripe_secret_vorhanden():
        raise HTTPException(501, "Stripe nicht konfiguriert (STRIPE_SECRET_KEY "
                                 "fehlt — Test/dev)")
    price_env = f"KI_STRIPE_PRICE_{anfrage.tier.upper()}"
    price_id = os.environ.get(price_env, "")
    if not price_id:
        raise HTTPException(501, f"Preis für Tier {anfrage.tier} nicht "
                                 f"konfiguriert ({price_env} fehlt)")
    from . import database as _db
    info = await _db.workspace_info_holen(anfrage.workspace_id)
    if info is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    try:
        session = stripe.checkout.Session.create(
            mode="subscription",
            customer_email=str(aktueller.get("email") or "") or None,
            line_items=[{"price": price_id, "quantity": 1}],
            metadata={
                "workspace_id": anfrage.workspace_id,
                "tier": anfrage.tier,
                "invoked_by": str(aktueller.get("id") or ""),
            },
            success_url=_STRIPE_RETURN_URL + "#/settings/billing?checkout=success",
            cancel_url=_STRIPE_RETURN_URL + "#/settings/billing?checkout=cancel",
        )
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "Stripe-Checkout fehlgeschlagen: %s", e)
        raise HTTPException(502, f"Stripe-Fehler: {e}")
    return {"url": session.url}



# ---------------------------------------------------------------- Stripe Webhook

@app.post("/api/stripe/webhook")
async def post_stripe_webhook(request: Request):
    """Stripe-Webhook für Payment-Events von julyve.de.

    WICHTIG: Kein JWT-Auth — wird von Stripe Servern aufgerufen, nicht von Usern.
    Verifizierung erfolgt über Stripe-Signatur (stripe-signature Header).

    Verarbeitet:
    - checkout.session.completed: Neues Abo → User anlegen/aktualisieren
    - customer.subscription.deleted: Abo gekündigt → Credits auf 0
    - customer.subscription.updated: Tier-Wechsel → Credits anpassen
    """
    payload = await request.body()
    signature = request.headers.get("stripe-signature")

    if not signature:
        raise HTTPException(400, "stripe-signature Header fehlt")

    _, webhook_secret = stripe_webhook._lade_stripe_config()
    if not webhook_secret:
        logger.error("STRIPE_WEBHOOK_SECRET nicht konfiguriert")
        raise HTTPException(500, "Stripe-Webhook nicht konfiguriert")

    try:
        event = stripe_webhook.verify_signature(payload, signature, webhook_secret)
    except stripe.error.SignatureVerificationError as e:
        logger.warning("Stripe-Signatur ungültig: %s", e)
        raise HTTPException(400, f"Ungültige Signatur: {e}")

    ergebnis = await stripe_webhook.handle_event(event)
    return {"received": True, **ergebnis}


# ---------------------------------------------------------------- Subscription

@app.get("/api/subscription")
async def get_subscription(current_user: dict = Depends(auth_middleware.get_current_user)):
    """Aktuelle Subscription-Info des Users (Tier, Credits, Usage).

    Returns:
        - subscription: Tier, credits_total, credits_remaining, status (aus users.json)
        - usage: prompt_tokens, completion_tokens, total_tokens, cost_usd, calls (aus usage.json)
    """
    user_id = current_user["id"]

    # User mit Subscription-Daten laden
    user = await auth.get_user_by_id(user_id)
    subscription = user.get("subscription") if user else None

    # Usage-Stats laden
    usage = token_tracker.get_usage(user_id)

    return {
        "subscription": subscription,
        "usage": usage,
        "tier_credits": stripe_webhook.TIER_CREDITS,
    }


@app.get("/api/auth/workspaces/{workspace_id}/usage")
async def get_workspace_usage(
    workspace_id: str,
    tage: int = Query(default=14, ge=1, le=90),
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Token-Usage pro Tag für das Billing-Chart (v010 §06).

    Liest aus dem workspace_credit_ledger (echte Daten, keine JSON-Datei mehr).
    Ehrliche 0-Serie für Tage vor dem Deploy.
    """
    try:
        uuid.UUID(workspace_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Workspace-Usage erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    ist_admin = _ist_workspace_admin(aktueller, workspace_id)
    ist_member = any(
        str(m.get("workspace_id") or "") == workspace_id
        for m in (aktueller.get("workspaces") or []))
    if not (ist_admin or ist_member):
        raise HTTPException(403, "Nur Workspace-Mitglieder sehen Usage")
    from . import token_tracker
    try:
        serie = await token_tracker._pg_workspace_ledger_daily(workspace_id, tage)
    except Exception as e:
        logger.warning("Ledger-Daily-Query fehlgeschlagen: %s", e)
        serie = []
    return {"workspace_id": workspace_id, "tage": tage, "tage_series": serie}


@app.get("/api/auth/workspaces/{workspace_id}/credits")
async def get_workspace_credits(
    workspace_id: str,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """v010 §06: Credit-Kontingent-Status für UI (Kontingent-Balken).

    Returns: {tier, monthly_remaining, topup_remaining, monthly_total,
              verbraucht_eur, verbraucht_tokens, anzahl_buchungen,
              reset_date, total_remaining}
    """
    try:
        uuid.UUID(workspace_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Credits erfordern PostgreSQL")
    ist_member = any(
        str(m.get("workspace_id") or "") == workspace_id
        for m in (aktueller.get("workspaces") or []))
    if not (ist_member or _ist_workspace_admin(aktueller, workspace_id)):
        raise HTTPException(403, "Nur Workspace-Mitglieder sehen Credits")
    from . import token_tracker
    state = await token_tracker._pg_workspace_credit_state(workspace_id)
    if state is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    return state


@app.get("/api/admin/usage")
async def get_admin_usage_summary(
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """v010 §06 Punkt 6: Admin-Ansicht — kumulierter Verbrauch je Workspace.

    Nur Platform-Admins (users.rolle='admin' oder is_platform_admin=true).
    """
    if aktueller.get("rolle") != "admin":
        raise HTTPException(403, "Nur Platform-Admins sehen die Betriebs-Kostensicht")
    from . import token_tracker
    try:
        summary = await token_tracker._pg_admin_usage_summary()
    except Exception as e:
        logger.warning("Admin-Usage-Query fehlgeschlagen: %s", e)
        raise HTTPException(500, f"Query fehlgeschlagen: {e}")
    return {"workspaces": summary}


# ------------------------------------------------ MT Phase 4: Lifecycle / Cron
# (t_e65fd7d6 — Konzept konzept_v006/04_multi_tenant.md §9.3)

@app.post("/api/internal/lifecycle/scan")
async def post_lifecycle_scan(request: Request):
    """Täglicher Lifecycle-Scan (Erinnerungsmail-Kette + Purging nach 90 Tagen).

    Wird vom Host-Cron aufgerufen (nicht von Usern). Schutz: X-Lifecycle-Token
    Header muss KI_LIFECYCLE_TOKEN env matchen — leer/ohne Token = 503 (Scan
    deaktiviert; verhindert versehentliche Mails in Dev/Test).
    Mail-Versand folgt mail.py-Realität im Test-Container (KI_MAIL_ENABLED=false
    → Mail-Versand schlägt fehl und wird als lifecycle_mails-Fehlerzeile
    protokolliert, ohne den Scan abzubrechen).
    """
    from . import lifecycle as _lc
    expected = _lc._cron_token()
    provided = request.headers.get("x-lifecycle-token") or ""
    if not expected or provided != expected:
        raise HTTPException(503, "Lifecycle-Scan nicht konfiguriert "
                                 "(KI_LIFECYCLE_TOKEN fehlt) oder falsches Token")
    try:
        ergebnis = await _lc.lifecycle_scan()
        return {"status": "ok", **ergebnis}
    except Exception as e:  # noqa: BLE001 — Cron-Fehler klar zurückmelden
        logging.getLogger(__name__).error("Lifecycle-Scan fehlgeschlagen: %s", e)
        raise HTTPException(500, f"Lifecycle-Scan fehlgeschlagen: {e}")


@app.get("/api/auth/workspaces/{workspace_id}/lifecycle")
async def get_workspace_lifecycle(
    workspace_id: str,
    aktueller: dict = Depends(auth_middleware.get_current_user),
):
    """Lifecycle-Status eines Workspaces (Read-Only-Modus + Reminder-Status).

    Für die Workspace-Settings-UI: canceled_at, Schonfrist-Resttage,
    versendete Reminder-Etappen. Nur Mitglieder.
    """
    try:
        uuid.UUID(workspace_id)
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, f"Ungültige workspace_id: {e}")
    if not auth._pg_aktiv():
        raise HTTPException(501, "Lifecycle-Status erfordert PostgreSQL "
                                 "(Multi-Tenant Phase 1)")
    ist_admin = _ist_workspace_admin(aktueller, workspace_id)
    ist_member = any(
        str(m.get("workspace_id") or "") == workspace_id
        for m in (aktueller.get("workspaces") or []))
    if not (ist_admin or ist_member):
        raise HTTPException(403, "Nur Workspace-Mitglieder sehen Lifecycle-Status")
    from . import database as _db
    info = await _db.workspace_info_holen(workspace_id)
    if info is None:
        raise HTTPException(404, "Workspace nicht gefunden")
    mails = await _db.workspace_lifecycle_mails_sendstatus(workspace_id)
    readonly = await _db.workspace_readonly_pruefen(workspace_id)
    rest_tage = None
    canceled_at = info.get("canceled_at")
    if canceled_at and info.get("tier_status") == "canceled":
        try:
            import datetime as _dt
            raw = str(canceled_at)
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            cdt = _dt.datetime.fromisoformat(raw)
            if cdt.tzinfo is None:
                cdt = cdt.replace(tzinfo=_dt.timezone.utc)
            rest_tage = max(0, 90 - (_dt.datetime.now(_dt.timezone.utc) - cdt).days)
        except (ValueError, TypeError):
            rest_tage = None
    return {
        "workspace_id": workspace_id,
        "tier_status": info.get("tier_status"),
        "canceled_at": canceled_at,
        "schonfrist_rest_tage": rest_tage,
        "read_only": readonly,
        "reminder_mails": mails,
        "export_endpunkt": "/api/eam/export?workspace_id=" + workspace_id,
    }


# ---------------------------------------------------------------- LLM-Modelle

@app.get("/api/llm/models")
def get_llm_models(current_user: dict = Depends(auth_middleware.get_current_user)):
    """Verfügbare LLM-Modelle (ollama-cloud + OpenRouter).

    Returns:
        - ollama_cloud: Liste der auf ollama-cloud verfügbaren Modelle (0 Kosten)
        - openrouter: Liste der über OpenRouter verfügbaren Modelle (kostenpflichtig)
        - routing: Aktuelles Modell-Routing (welches Modell für welche Aufgabe)
    """
    ollama_modelle = sorted(llm.list_ollama_models())

    # OpenRouter-Modelle (häufig verwendete, keine Live-Abfrage für MVP)
    openrouter_modelle = [
        "anthropic/claude-3.5-sonnet",
        "anthropic/claude-3-opus",
        "openai/gpt-4-turbo",
        "openai/gpt-4o",
        "google/gemini-pro-1.5",
        "meta-llama/llama-3.1-70b-instruct",
    ]

    return {
        "ollama_cloud": ollama_modelle,
        "openrouter": openrouter_modelle,
        "routing": modell_routing(),
    }


# ---------------------------------------------------------------- Projekt-Mitglieder (§19.3)

class MitgliedAnfrage(BaseModel):
    user_id: str
    rolle: str = "viewer"


@app.get("/api/projekte/{projekt_id}/mitglieder")
def get_projekt_mitglieder(projekt_id: str,
                           current_user: dict = Depends(
                               auth_middleware.get_current_user)):
    """Mitgliederliste des Projekts (Owner + Mitglieder)."""
    try:
        _pruefe_zugriff(projekt_id, current_user["id"], "viewer")
        return {"projekt_id": projekt_id,
                "mitglieder": storage.mitglieder(projekt_id)}
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")


@app.post("/api/projekte/{projekt_id}/mitglied", status_code=201)
def post_projekt_mitglied(projekt_id: str, anfrage: MitgliedAnfrage,
                          current_user: dict = Depends(
                              auth_middleware.get_current_user)):
    """Mitglied hinzufuegen. Nur Owner oder admin-Mitglied."""
    try:
        _pruefe_zugriff(projekt_id, current_user["id"], "admin")
        projekt = storage.mitglied_hinzufuegen(
            projekt_id, anfrage.user_id, anfrage.rolle)
        return {"projekt_id": projekt_id,
                "mitglieder": storage.mitglieder(projekt_id)}
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/api/projekte/{projekt_id}/mitglied/{user_id}")
def delete_projekt_mitglied(projekt_id: str, user_id: str,
                            current_user: dict = Depends(
                                auth_middleware.get_current_user)):
    """Mitglied entfernen. Nur Owner oder admin-Mitglied."""
    try:
        _pruefe_zugriff(projekt_id, current_user["id"], "admin")
        storage.mitglied_entfernen(projekt_id, user_id)
        return {"projekt_id": projekt_id,
                "mitglieder": storage.mitglieder(projekt_id)}
    except storage.ObjektNichtGefunden as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


# ---------------------------------------------------------------- Objekte

@app.get("/api/baum")
def get_baum(workspace_id: str | None = None,
             current_user: dict = Depends(auth_middleware.get_current_user)) -> dict:
    return storage.baum(user_id=current_user["id"], workspace_id=workspace_id)


@app.get("/api/objekte")
def get_objekte(workspace_id: str | None = None,
                current_user: dict = Depends(auth_middleware.get_current_user)):
    objekte = storage.alle_objekte(user_id=current_user["id"],
                                   workspace_id=workspace_id)
    # source_files nur für Admins/Owner (t_04934ac7)
    return [_source_files_entfernen(o, current_user["id"]) for o in objekte]


def _projekt_hat_berechtigungsdatei(projekt_id: str) -> bool:
    """Ist das Projekt §19.3-geschützt? Delegiert an storage.projekt_geschuetzt
    (t_f793e903): fehlende projekt.json UND Leere Materialisierungs-Artefakte
    (owner=null, keine Mitglieder) gelten als Altbestand = offen."""
    return storage.projekt_geschuetzt(projekt_id)


def _pruefe_zugriff(oid: str, user_id: str, min_rolle: str = "viewer"):
    """Wurzel des Objekts finden + §19.3-Zugriffscheck durchfuehren.

    Altbestand: Hat das zugehoerige Projekt noch KEINE Berechtigungsdatei
    (data/projekte/<id>/projekt.json), wird der Zugriff nicht eingeschraenkt
    — sonst wuerden alle bisherigen Projekte sofort unzugaenglich.
    """
    wurzel = storage.finde_wurzel(oid)
    if not _projekt_hat_berechtigungsdatei(wurzel["id"]):
        return wurzel  # Altbestand/Dev-Modus: kein Zugriffsschutz
    if not storage.hat_zugriff(wurzel["id"], user_id, min_rolle):
        raise HTTPException(403, "Kein Zugriff auf dieses Projekt")
    return wurzel



def _ist_admin_oder_objekt_owner(oid: str, user_id: str,
                                 obj: dict | None = None) -> bool:
    """Darf user_id source_files von oid sehen? (Admin oder Objekt-Owner).

    Source_files enthalten interne Konzept-Dateien (Preise, Referenzkunden).
    Zugriff nur für Projekt-Admins ODER den Owner des Objekts
    (owner_user_id). Viewer/Editor sehen source_files nicht.
    """
    if obj is None:
        try:
            obj = storage.lade_objekt(oid)
        except storage.ObjektNichtGefunden:
            return False
    # Objekt-Owner-Check
    if obj.get("owner_user_id") == user_id:
        return True
    # Projekt-Admin-Check
    try:
        wurzel = storage.finde_wurzel(oid)
    except (storage.ObjektNichtGefunden, KeyError, TypeError, ValueError):
        return False
    if not _projekt_hat_berechtigungsdatei(wurzel["id"]):
        # Altbestand/Dev-Modus: nur Owner darf (bereits oben geprüft)
        return False
    return storage.ist_admin(wurzel["id"], user_id)


def _source_files_entfernen(obj: dict, user_id: str) -> dict:
    """source_files aus data entfernen, wenn User nicht Admin/Owner."""
    data = obj.get("data")
    if not isinstance(data, dict) or "source_files" not in data:
        return obj
    if _ist_admin_oder_objekt_owner(obj["id"], user_id, obj=obj):
        return obj
    data.pop("source_files", None)
    return obj


def _pruefe_kanban_zugriff(task_id: str, user_id: str, min_rolle: str):
    """§19.3-IDOR: Kanban-Task über sein Projekt absichern.

    Task → Projekt auflösen, dann die gleiche §19.3-Hierarchie wie bei
    Objekten (viewer < editor < admin). Task-nicht-gefunden bleibt dem
    Endpoint überlassen (dort 404).
    """
    try:
        task = storage.kanban_task(task_id)
    except storage.KanbanTaskNichtGefunden:
        return  # 404 im Endpoint
    if not _projekt_hat_berechtigungsdatei(task["projekt_id"]):
        return  # Altbestand/Dev-Modus: kein Zugriffsschutz
    if not storage.hat_zugriff(task["projekt_id"], user_id, min_rolle):
        raise HTTPException(403, "Kein Zugriff auf dieses Projekt")


@app.get("/api/objekte/{oid}")
def get_objekt(oid: str,
               current_user: dict = Depends(auth_middleware.get_current_user)):
    try:
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    # source_files nur für Admins/Owner (t_04934ac7)
    return _source_files_entfernen(obj, current_user["id"])


@app.get("/api/objekte/{oid}/renderung")
def get_objekt_renderung(oid: str,
               current_user: dict = Depends(auth_middleware.get_current_user)):
    """renderung.md des Objekts als text/plain (voller Konzept-Kreislauf).

    Liefert die menschenlesbare Markdown-Darstellung aus
    /app/data/objekte/<oid>/renderung.md. 404 bei unbekanntem Objekt ODER
    fehlender Datei — das Frontend blendet den Rendering-Tab dann aus.
    """
    try:
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)  # Existenzprüfung: Objekt-404 hat Vorrang
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    p = storage.OBJEKTE_DIR / oid / "renderung.md"
    if not p.is_file():
        raise HTTPException(404, f"Keine renderung.md für Objekt: {oid}")
    text = p.read_text(encoding="utf-8", errors="replace")
    return Response(content=text, media_type="text/plain; charset=utf-8")


@app.get("/api/konzept-datei")
def get_konzept_datei(pfad: str,
               objekt_id: str,
               current_user: dict = Depends(auth_middleware.get_current_user)):
    """Quelldatei aus dem Konzept-Verzeichnis (/app/konzept, read-only Mount).

    API-Proxy für die 'Quelldatei öffnen'-Buttons im DetailPanel: das Frontend
    kann gemountete Host-Pfade nicht direkt lesen (Auth via Bearer-Header,
    kein Dateisystemzugriff), daher liest dieser Endpoint die Markdown-Datei
    und liefert sie als text/plain. Pfad-Traversal wird ausgeschlossen.

    Zugriffsschutz (Datenleck-Fix): `objekt_id` ist Pflicht. Der Aufrufer
    braucht mindestens Viewer-Zugriff auf das Objekt, und `pfad` muss exakt
    in `data.source_files` DIESES Objekts stehen — sonst 403/404. Ohne diese
    Bindung könnte jeder eingeloggte User beliebige .md des Plattform-
    Konzeptordners lesen (interne Preise, Referenzkunden-Daten).

    Source_files-Zugriff (t_04934ac7): Zusätzlich muss der User Admin des
    Projekts ODER Owner des Objekts sein. Viewer/Editor bekommen 403.
    """
    try:
        _pruefe_zugriff(objekt_id, current_user["id"], "viewer")
        obj = storage.lade_objekt(objekt_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {objekt_id}")
    # Source_files nur für Admins oder Objekt-Owner
    if not _ist_admin_oder_objekt_owner(objekt_id, current_user["id"], obj=obj):
        raise HTTPException(403, "Kein Zugriff auf Quelldateien (Admin/Owner erforderlich)")
    erlaubt = (obj.get("data") or {}).get("source_files") or []
    if not isinstance(erlaubt, list) or pfad not in [str(p) for p in erlaubt]:
        raise HTTPException(404, f"Quelldatei nicht gefunden: {pfad}")
    basis = Path(config.KI_KONZEPT_DIR).resolve()
    ziel = (basis / pfad).resolve()
    if not str(ziel).startswith(str(basis) + os.sep) or ziel == basis:
        raise HTTPException(404, "Quelldatei nicht gefunden (Pfad abgelehnt)")
    if not ziel.is_file() or ziel.suffix.lower() != ".md":
        raise HTTPException(404, f"Quelldatei nicht gefunden: {pfad}")
    try:
        text = ziel.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(404, f"Quelldatei nicht lesbar: {pfad} ({e})")
    return Response(content=text, media_type="text/plain; charset=utf-8")


@app.post("/api/objekte", status_code=201)
def post_objekt(anfrage: ObjektCreate,
                workspace_id: str | None = None,
                current_user: dict = Depends(auth_middleware.get_current_user)):
    # Wenn ein Parent gesetzt ist, prüfen wir dessen Zugriff (editor nötig,
    # weil das Anlegen eines Kindes eine Bearbeitung des Projekts ist).
    if anfrage.parent:
        try:
            wurzel = storage.finde_wurzel(anfrage.parent)
            # Nur prüfen, wenn das Projekt bereits eine Berechtigungsdatei hat —
            # Altbestand (keine projekt.json) bleibt offen (Dev-Modus).
            if _projekt_hat_berechtigungsdatei(wurzel["id"]):
                if not storage.hat_zugriff(
                        wurzel["id"], current_user["id"], "editor"):
                    raise HTTPException(
                        403, "Kein Zugriff auf dieses Projekt (Editor benötigt)")
        except storage.ObjektNichtGefunden:
            raise HTTPException(404, f"Parent nicht gefunden: {anfrage.parent}")
    try:
        return storage.neues_objekt(
            type_=anfrage.type, title=anfrage.title, parent=anfrage.parent,
            beschreibung=anfrage.beschreibung, data=anfrage.data,
            user=current_user["id"], workspace_id=workspace_id)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/objekte/{oid}")
def patch_objekt(oid: str, anfrage: ObjektUpdate,
                 current_user: dict = Depends(auth_middleware.get_current_user)):
    try:
        _pruefe_zugriff(oid, current_user["id"], "editor")
        return storage.update_objekt(
            oid, anfrage.model_dump(exclude_unset=True),
            user=current_user["id"],
            snapshot_action="manual_edit")
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/api/objekte/{oid}")
def delete_objekt(oid: str,
                  current_user: dict = Depends(auth_middleware.get_current_user)):
    try:
        _pruefe_zugriff(oid, current_user["id"], "admin")
        n = storage.loesche_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    return {"geloescht": n}


@app.get("/api/objekte/{oid}/tokens")
def get_tokens(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Geschätzte Verfeinerungs-Tokens für Objekt + Subtree (Feature: Token-Badge)."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        return storage.schaetze_tokens(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")


@app.get("/api/objekte/{oid}/historie")
def get_historie(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    return storage.historie_lesen(oid)


# ------------------------------------------------------ Branching (§15)

class ForkAnfrage(BaseModel):
    name: str


@app.post("/api/objekte/{oid}/fork", status_code=201)
def post_fork(oid: str, anfrage: ForkAnfrage, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Teilbaum-Fork (§15): Kopie als Hintergrund-Variante (Kartenstapel §18.5b).

    Fork ist Geschwister des Originals (gleicher Parent); jede Kopie bekommt
    eine neue ID, `data.variante_von` zeigt auf das Original, `data.variante_name`
    trägt den Anzeigenamen, `data.recommended=False` rendert das Frontend als
    Hintergrund-Karte. Original bleibt empfohlen (Vordergrund).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        return branching.fork_objekt(oid, anfrage.name)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/objekte/{oid}/varianten")
def get_varianten(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Alle Varianten eines Objekts (Original + Forks), children-frei (§15)."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    try:
        return {"varianten": branching.list_varianten(oid)}
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")


@app.post("/api/objekte/{oid}/promote")
def post_promote(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Variante zur primären machen (§15): recommended-Flags werden umgestellt.

    Das bisher empfohlene Original wird Hintergrund, die angegebene Variante
    Vordergrund. Beide bleiben erhalten (kein Löschen).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        return branching.merge_variante(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")


@app.get("/api/objekte/{oid1}/vergleiche/{oid2}")
def get_varianten_vergleich(oid1: str, oid2: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Struktureller Diff zweier Objekte/Varianten-Wurzeln (§15).

    Verglichen wird die RELATIVE Baum-Position (Pfad aus children-Indizes):
    neu = nur in B vorhanden, geloescht = nur in A, geaendert = beide haben
    unterschiedliche Signatur (Typ/Titel/Beschreibung/Data-Keys).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid1, current_user["id"], "viewer")
        # §19.3-IDOR
        _pruefe_zugriff(oid2, current_user["id"], "viewer")
        storage.lade_objekt(oid1)
        storage.lade_objekt(oid2)
    except storage.ObjektNichtGefunden as e:
        raise HTTPException(404, f"Objekt nicht gefunden: {e}")
    return branching.vergleiche_varianten(oid1, oid2)


# ---------------------------------------------------------------- Chat

@app.post("/api/objekte/{oid}/chat")
def post_chat(oid: str, anfrage: ChatAnfrage, current_user: dict = Depends(auth_middleware.get_current_user)):
    """AI-Chat pro Objekt (Konzept §4). Antwort wird in chat.jsonl angehängt.

    Routing (§18.2): Bei aktivem A2A-Sidecar wird über Hermes geroutet
    (web_search, git, terminal). Fallback auf direkten LLM-Call.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        return generator.objekt_chat(oid, anfrage.text)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))


@app.get("/api/objekte/{oid}/chat")
def get_chat(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    return storage.chat_lesen(oid)


# ---------------------------------------------------------------- KI-Aktionen

def _snapshot_vor_aktion(oid: str, aktion: str, notiz: str = "") -> None:
    """Snapshot des Wurzel-Teilbaums vor einer destruktiven KI-Aktion (§14).

    Fehler beim Snapshot-Schreiben dürfen die eigentliche Aktion NICHT
    sprengen — Versionierung soll Schutz bieten, kein Ausfallrisiko.
    """
    try:
        wurzel = storage.finde_wurzel(oid)
        versionierung.snapshot_speichern(
            wurzel["id"], aktion, ausloeser_oid=oid, notiz=notiz)
    except Exception:  # noqa: BLE001 — Schutz darf nie die Aktion blockieren
        pass


@app.post("/api/objekte/{oid}/verfeinern")
async def post_verfeinern(
        oid: str, wunsch: str = "",
        current_user: dict = Depends(auth_middleware.get_current_user)):
    """'Verfeinern ↓': Objekt per KI in Kind-Objekte zerlegen (Konzept §10.1)."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    _snapshot_vor_aktion(oid, versionierung.AKTION_VERFEINERN,
                         notiz=wunsch[:200] if wunsch else "")
    if queue.QUEUE_ENABLED:
        # §19.9 Batch: Verfeinerung in die Queue (User wartet nicht live).
        # Phase 3.2: Tier aus get_current_user -> subscription.tier (q_paid/q_free)
        job = await queue.queue_verfeinerung(oid, current_user["id"],
                                             wunsch=wunsch,
                                             prio=queue.tier_prio(
                                                 current_user))
        return {"queued": True, "job": job}
    # v010 §06: Sync-Pfad — Metering-Context + 402-Handling
    try:
        obj = storage.lade_objekt(oid)
        llm.set_metering_context(user_id=current_user["id"],
                                 workspace_id=obj.get("workspace_id"),
                                 quelle="verfeinerung", referenz=oid)
        return generator.verfeinere_objekt(oid, wunsch)
    except llm.PaymentRequiredError as e:
        raise HTTPException(402, str(e))
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))
    finally:
        llm.clear_metering_context()


@app.post("/api/objekte/{oid}/verfeinern_vollstaendig")
async def post_verfeinern_vollstaendig(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """'Vollständig verfeinern' (Konzept §10.1a): ganze Hierarchie von oben bauen.

    Geht automatisch von der Wurzel nach unten und verfeinert jeden Knoten, bis
    die KI nichts mehr zu zerlegen hat (organischer Stopp): idee → konzept +
    design → datenmodell/prozess/modul → code. Jede Ebene ist ein eigener
    KI-Call mit Modell-Routing, deshalb dauert der Aufruf deutlich länger als
    ein Einzelschritt — bei großen Ideen MINUTEN bis Stunden (Befund 22.12.:
    65-Objekt-Wochenplan überdauerte die ~100 s des Cloudflare-Tunnels und
    starb mit HTTP 524 OHNE Ergebnis).

    Varianten werden wie beim schrittweisen Verfeinern erzeugt
    (`data.recommended`); abgestiegen wird nur in die empfohlene Variante.
    Es gibt keine feste Blatt-Typ-Liste — Notfall-Stopp erst bei
    `generator.MAX_VERFEINERUNGS_TIEFE_NOTSTOP` (20) Ebenen.

    Kontrakt (Befund 22.12., Punkt 1+2): Mit Queue (§19.9) gibt der Endpoint
    sofort 200 + job_id zurück; der Client pollt /api/queue/jobs/{job_id}.
    Schlägt der Lauf intern fehl, stempelt der Job den Status am Objekt
    (data.verfeinern_voll_status = fehlgeschlagen + fehler) und der Job selbst
    geht als 'fehlgeschlagen' in job_status() auf — kein lautloses Tod mehr.
    Ohne Queue (Gradual Migration) läuft der Direktpfad wie bisher.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    _snapshot_vor_aktion(oid, versionierung.AKTION_VERFEINERN_VOLL)
    if queue.QUEUE_ENABLED:
        # §19.9 Batch: ganze Hierarchie in die Queue — der Lauf überlebt den
        # Client (524 am Tunnel 22.12. darf nicht das einzig sichtbare
        # Ergebnis bleiben), der Client bekommt sofort job_id + Polling.
        job = await queue.queue_verfeinerung_vollstaendig(
            oid, current_user["id"], prio=queue.tier_prio(current_user))
        return {"queued": True, "job": job}
    # v010 §06: Sync-Pfad — Metering-Context + 402-Handling
    try:
        obj = storage.lade_objekt(oid)
        llm.set_metering_context(user_id=current_user["id"],
                                 workspace_id=obj.get("workspace_id"),
                                 quelle="verfeinerung_voll", referenz=oid)
        return generator.verfeinern_vollstaendig(oid)
    except llm.PaymentRequiredError as e:
        raise HTTPException(402, str(e))
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))
    finally:
        llm.clear_metering_context()


@app.post("/api/objekte/{oid}/abstrahieren")
def post_abstrahieren(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """'Abstrahieren ↑': KI erstellt ein Parent-Objekt aus den Kindern.

    Gegenstück zu 'Verfeinern ↓' (Konzept §18.9): die KI liest die Kinder,
    leitet einen übergeordneten Objekt-Typ ab (§18.9.1-Regeln), legt das neue
    Objekt an, hängt die Kinder um und setzt einen `ersetzt`-Traceability-Link
    auf das Original (§18.9.3).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        return generator.abstrahiere_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))


@app.post("/api/objekte/{oid}/abstrahieren_vollstaendig")
def post_abstrahieren_vollstaendig(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """'Vollständig abstrahieren' (Konzept §18.9.5b): ganze Hierarchie aufbauen.

    Geht von der untersten Ebene nach oben durch und erstellt alle Ebenen:
    code → datenmodell + prozess → design → konzept → idee. Jede Ebene ist ein
    eigener KI-Call mit Modell-Routing, deshalb dauert der Aufruf deutlich
    länger als die Einzelschritt-Abstraktion (Frontend zeigt eine Lade-Animation).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        return generator.abstrahieren_vollstaendig(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))


@app.post("/api/objekte/{oid}/transformieren")
def post_transformieren(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """'Transformieren' (Konzept §18.21 Phase 7 / §18.22): Technologie-Varianten.

    Erzeugt am Design-Knoten drei Technologie-Stacks als Kinder
    (★ empfohlen + 2 Alternativen). User wählt Variante → verfeinern nach
    unten → neues Datenmodell / Prozesse / Module / Code.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    if obj.get("type") != "design":
        raise HTTPException(
            400,
            f"Transformieren ist nur am design-Knoten erlaubt, "
            f"nicht für typ={obj.get('type')!r}")
    return generator.transformiere_design(oid)


# ---------------------------------------------------------------- Templates (§17)

@app.get("/api/templates")
def get_templates():
    """Alle wiederverwendbaren Architektur-Pattern (§17).

    Liefert nur die Kurzfassung (id, name, version, beschreibung, typen,
    anzahl_objekte) — der Objekt-Baum (`objekte`) kommt erst beim Anwenden ins
    Spiel. Defekte Template-Dateien werden übersprungen (siehe
    `templates.liste`).
    """
    return {"templates": templates.liste()}


@app.post("/api/templates/apply/{template_id}", status_code=201)
def post_template_apply(template_id: str, anfrage: TemplateAnwenden):
    """Template anwenden: Kind-Baum unter dem Ziel-Objekt erzeugen (§17.5).

    Die Objekte der obersten Template-Ebene werden Kinder von
    `anfrage.objekt_id` (typisch die Idee), deren `kinder` rekursiv darunter.
    Alle Objekte starten mit Status 'entwurf' und `data.herkunft = 'template'`.
    Platzhalter (§17.6) werden aus dem Ziel-Titel und `anfrage.variablen`
    gefüllt; nicht auflösbare landen als `data.variablen_offen` am Objekt.
    """
    try:
        return templates.anwenden(template_id, anfrage.objekt_id,
                                  anfrage.variablen)
    except templates.TemplateNichtGefunden as e:
        raise HTTPException(404, str(e))
    except templates.TemplateUngueltig as e:
        raise HTTPException(422, str(e))


# ---------------------------------------------------------------- Import (§18.9.1)

@app.post("/api/import", status_code=201)
async def post_import(
        request: Request,
        credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security)):
    """Datei-Import §18.13: mehrere Files → EIN Wurzel-Objekt.

    Akzeptiert `file` (einzeln, Altbestand) ODER `files` (multi, neu).
    Alle Dateien in einem Request landen unter derselben Wurzel — das ist
    der Breaking Change zu §18.9.1.
    §18.21: optionales `name`-Feld für frei wählbaren Projektnamen.
    """
    form = await request.form()
    # Multi-File bevorzugen; alter Einzel-Param als Fallback
    uploads: list = []
    for f in form.getlist("files") or []:
        if hasattr(f, "filename"):
            uploads.append(f)
    if not uploads and form.get("file") is not None and \
            hasattr(form["file"], "filename"):
        uploads.append(form["file"])
    if not uploads:
        raise HTTPException(422, "Keine Datei(en) angegeben")

    # §18.21: optionaler Projektname (frei wählbar, nicht auto-abgeleitet)
    name_feld = (form.get("name") or "").strip() if form.get("name") else ""

    dateien: list[tuple[str, bytes]] = []
    for f in uploads:
        if not f.filename:
            continue
        suffix = Path(f.filename).suffix.lower()
        if suffix not in import_handler.ERLAUBTE_ENDUNGEN:
            raise HTTPException(
                422, f"Dateityp nicht unterstützt: {suffix}. Erlaubt: "
                     f"{', '.join(sorted(import_handler.ERLAUBTE_ENDUNGEN))}")
        inhalt = await f.read()
        if not inhalt:
            raise HTTPException(422, f"Datei ist leer: {f.filename}")
        if len(inhalt) > import_handler.MAX_UPLOAD_BYTES:
            raise HTTPException(
                413, f"Datei zu groß ({len(inhalt)} Bytes, max "
                     f"{import_handler.MAX_UPLOAD_BYTES} Bytes)")
        dateien.append((f.filename, inhalt))
    if not dateien:
        raise HTTPException(422, "Keine verwertbare Datei im Upload")
    # §19.9 (Phase 3.2): bei aktiver Queue wird die Analyse in unified_import
    # NICHT sofort gestartet (analyse_starten=False) — der phasierte Access-
    # Import läuft dann als arq-Job. Ohne Queue: alter Direktpfad unveraendert.
    try:
        user = await auth_middleware.get_current_user(credentials=credentials)
        ergebnis = import_handler.unified_import(
            dateien=dateien, urls=[],
            name_override=name_feld or None,
            analyse_starten=not queue.QUEUE_ENABLED,
            user=user["id"])
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"Import fehlgeschlagen: {e}")
    if queue.QUEUE_ENABLED and ergebnis.get("strategie", "").startswith(
            "phasiert") and ergebnis.get("pfad"):
        gequeued = await import_handler.queue_import_laufen(
            ergebnis["wurzel_id"], ergebnis["pfad"], user["id"],
            prio=queue.tier_prio(user))
        if gequeued is None:
            # Queue-Ausfall-Randfall: Analyse direkt als Thread starten,
            # damit der Import-Status-Polling-Vertrag haelt.
            import_handler.starte_import_analyse(
                ergebnis["wurzel_id"], {"primär": "access_db"},
                [], ergebnis, [])
    return ergebnis


@app.post("/api/import/mixed", status_code=201)
async def post_import_mixed(
        request: Request,
        credentials: auth_middleware.HTTPAuthorizationCredentials | None = Depends(auth_middleware.security)):
    """Mixed-Import §18.13: Files + optionale URL + optionaler Name.

    Multipart-Form mit:
      - files: beliebig viele Dateien (0..n)
      - url: optionaler URL-String
      - name: optionale Titel-Überschreibung
    Mindestens eine Datei ODER eine URL muss angegeben sein.
    """
    form = await request.form()
    uploads: list = []
    for f in form.getlist("files") or []:
        if hasattr(f, "filename") and f.filename:
            uploads.append(f)
    url_feld = (form.get("url") or "").strip() if form.get("url") else ""
    name_feld = (form.get("name") or "").strip() if form.get("name") else ""

    if not uploads and not url_feld:
        raise HTTPException(
            422, "Mindestens eine Datei oder eine URL muss angegeben werden")
    if url_feld and not url_feld.startswith(("http://", "https://")):
        raise HTTPException(422, "URL muss mit http:// oder https:// beginnen")

    dateien: list[tuple[str, bytes]] = []
    for f in uploads:
        suffix = Path(f.filename).suffix.lower()
        if suffix not in import_handler.ERLAUBTE_ENDUNGEN:
            raise HTTPException(
                422, f"Dateityp nicht unterstützt: {suffix}")
        inhalt = await f.read()
        if not inhalt:
            raise HTTPException(422, f"Datei ist leer: {f.filename}")
        if len(inhalt) > import_handler.MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"Datei zu groß: {f.filename}")
        dateien.append((f.filename, inhalt))

    urls = [url_feld] if url_feld else []
    # §19.9 (Phase 3.2): phasierter Access-Import über Queue statt Thread —
    # wie /api/import; alle anderen Strategien direkt (unveraendert).
    try:
        user = await auth_middleware.get_current_user(credentials=credentials)
        ergebnis = import_handler.unified_import(
            dateien=dateien, urls=urls,
            name_override=name_feld or None,
            analyse_starten=not queue.QUEUE_ENABLED,
            user=user["id"])
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"Mixed-Import fehlgeschlagen: {e}")
    if queue.QUEUE_ENABLED and ergebnis.get("strategie", "").startswith(
            "phasiert") and ergebnis.get("pfad"):
        gequeued = await import_handler.queue_import_laufen(
            ergebnis["wurzel_id"], ergebnis["pfad"], user["id"],
            prio=queue.tier_prio(user))
        if gequeued is None:
            # Queue-Ausfall-Randfall: Analyse direkt als Thread starten,
            # damit der Import-Status-Polling-Vertrag haelt.
            import_handler.starte_import_analyse(
                ergebnis["wurzel_id"], {"primär": "access_db"},
                [], ergebnis, [])
    return ergebnis


@app.get("/api/import/{wurzel_id}/status")
def get_import_status(wurzel_id: str):
    """Import-Status abfragen (Kind-Anzahl, Status, Fehlertext)."""
    return import_handler.import_status(wurzel_id)


@app.get("/api/import/{wurzel_id}/datei")
def get_import_datei(wurzel_id: str):
    """Hochgeladene Datei ausliefern — Download-Quelle für den Sidecar.

    Der Sidecar ist ein eigener Container und kann den Docker-Volume-Pfad
    `/app/data/uploads/...` nicht öffnen. Er holt die Datei deshalb über
    diesen Endpoint (§18.9.1).
    """
    treffer = import_handler.datei_holen(wurzel_id)
    if treffer is None:
        raise HTTPException(404, "Keine importierte Datei zu diesem Objekt")
    pfad, original = treffer
    return FileResponse(pfad, filename=original,
                        media_type="application/octet-stream")


# ---------------------------------------------------------------- §18.11 REA

class UrlImportAnfrage(BaseModel):
    url: str
    name: str | None = None


class QuellcodeImportAnfrage(BaseModel):
    pfad: str


@app.post("/api/import/url", status_code=201)
def post_import_url(anfrage: UrlImportAnfrage):
    """URL-Import (§18.13): Website mit REA analysieren lassen.

    Optional mit Name-Überschreibung. Spec-Dateien können separat über
    POST /api/import/mixed beigebracht werden.
    """
    url = anfrage.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(422, "URL muss mit http:// oder https:// beginnen")
    try:
        return import_handler.unified_import(
            dateien=[], urls=[url],
            name_override=anfrage.name if anfrage.name else None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"URL-Import fehlgeschlagen: {e}")


@app.post("/api/import/quellcode", status_code=201)
def post_import_quellcode(anfrage: QuellcodeImportAnfrage):
    """Quellcode-Import (§18.11): Verzeichnis mit REA analysieren lassen.

    Der Sidecar analysiert das Quellcode-Verzeichnis mit REA-Tools
    (Module, Copy-Books, Programme, Dependencies). Der Import ist sofort
    fertig; der Fortschritt ist über `GET /api/import/{wurzel_id}/status`
    sichtbar.
    """
    pfad = anfrage.pfad.strip()
    if not pfad:
        raise HTTPException(422, "Kein Pfad angegeben")
    try:
        return import_handler.quellcode_import_verarbeiten(pfad)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"Quellcode-Import fehlgeschlagen: {e}")


@app.get("/api/import/{wurzel_id}/schema")
def get_import_schema(wurzel_id: str):
    """Gibt das extrahierte Datenbank-Schema zurück (§18.10)."""
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")
    data = obj.get("data") or {}
    schema = data.get("schema")
    if schema is None:
        raise HTTPException(404, "Kein schema für dieses Objekt vorhanden")
    return {"wurzel_id": wurzel_id, "schema": schema}


@app.get("/api/import/{wurzel_id}/phasen")
def get_import_phasen(wurzel_id: str):
    """Status aller Phasen-Kinder eines Imports zurückgeben (§18.10)."""
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    phasen: list[dict] = []
    for kind_id in obj.get("children") or []:
        try:
            kind = storage.lade_objekt(kind_id)
        except storage.ObjektNichtGefunden:
            continue
        kind_data = kind.get("data") or {}
        phasen.append({
            "id": kind["id"],
            "title": kind["title"],
            "status": kind_data.get("import_status", "unbekannt"),
            "tabellen": kind_data.get("tabellen", []),
            "fehler": kind_data.get("import_fehler"),
        })
    return {"wurzel_id": wurzel_id, "phasen": phasen}


# ---------------------------------------------------------------- §18.12 COM

@app.post("/api/import/{wurzel_id}/com-extras")
def post_com_extras(wurzel_id: str):
    """COM-Extraktion (Forms/Reports/VBA/Relations) manuell anstoßen (§18.12).

    Läuft synchron auf dem Host (nicht im Docker). Gibt die extrahierten
    COM-Objekte zurück oder 404, wenn keine Access-Datei vorhanden ist.
    """
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    data = obj.get("data") or {}
    import_pfad = data.get("import_pfad")
    if not import_pfad:
        raise HTTPException(404, "Keine importierte Datei zu diesem Objekt")

    pfad = Path(import_pfad)
    if not pfad.is_file():
        raise HTTPException(404, f"Datei nicht gefunden: {pfad}")

    com_daten = import_handler.extrahiere_com_objekte(pfad, wurzel_id=wurzel_id)
    if com_daten is None:
        raise HTTPException(
            503, "COM-Extraktion nicht verfügbar (kein Windows/Access oder "
                 "pywin32 nicht installiert)")

    com_kinder = import_handler.erstelle_com_kinder(wurzel_id, com_daten)

    # COM-Daten am Wurzel-Objekt speichern
    try:
        obj = storage.lade_objekt(wurzel_id)
        data = dict(obj.get("data") or {})
        data["com_objekte"] = {
            k: v for k, v in com_daten.items() if k != "vba_code"
        }
        data["vba_code_vorhanden"] = bool(com_daten.get("vba_code"))
        storage.update_objekt(wurzel_id, {"data": data}, user="ki",
                              snapshot_action="import")
    except storage.ObjektNichtGefunden:
        pass

    return {
        "wurzel_id": wurzel_id,
        "com_objekte": com_daten,
        "kinder_erstellt": len(com_kinder),
        "kinder_ids": [k["id"] for k in com_kinder],
    }


@app.get("/api/import/{wurzel_id}/com-extras")
def get_com_extras(wurzel_id: str):
    """Gibt gespeicherte COM-Objekte (Forms/Reports/VBA/Relations) zurück."""
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    data = obj.get("data") or {}
    com_objekte = data.get("com_objekte")
    if com_objekte is None:
        raise HTTPException(404, "Keine COM-Objekte für dieses Objekt vorhanden")

    return {
        "wurzel_id": wurzel_id,
        "com_objekte": com_objekte,
        "vba_code_vorhanden": data.get("vba_code_vorhanden", False),
    }


# ---------------------------------------------------------------- §18.23 RE-Endpoints

@app.post("/api/import/{wurzel_id}/schema")
def post_import_schema(wurzel_id: str):
    """Schema-Extraktion re-triggern (§18.23 Phase 2).

    Idempotent: Kann mehrfach aufgerufen werden. Extrahiert das Access-Schema
    via mdbtools und speichert es am Wurzel-Objekt. Schnell genug für
    synchronen Aufruf (kein 202 nötig).
    """
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    data = obj.get("data") or {}
    import_pfad = data.get("import_pfad")
    if not import_pfad:
        raise HTTPException(404, "Keine importierte Datei zu diesem Objekt")

    pfad = Path(import_pfad)
    if not pfad.is_file():
        raise HTTPException(404, f"Datei nicht gefunden: {pfad}")

    schema = import_handler.extrahiere_schema(pfad)
    if schema is None:
        raise HTTPException(422, f"Keine Access-Datei: {pfad.name}")

    # Schema am Wurzel-Objekt speichern
    try:
        data = dict(obj.get("data") or {})
        data["schema"] = schema
        storage.update_objekt(wurzel_id, {"data": data}, user="ki",
                              snapshot_action="import")
    except storage.ObjektNichtGefunden:
        pass

    return {
        "wurzel_id": wurzel_id,
        "schema": schema,
        "tabellen": len(schema.get("tabellen", [])),
        "queries": len(schema.get("queries", [])),
    }


@app.post("/api/import/{wurzel_id}/phasen", status_code=202)
def post_import_phasen(wurzel_id: str):
    """Theme-Kinder anlegen / re-triggern (§18.23 Phase 3).

    Idempotent: Bestehende Kinder werden nicht gelöscht, neue werden angelegt.
    Läuft asynchron im Hintergrund (202 Accepted), weil die Anzahl der Kinder
    variieren kann und der Call nicht blockieren soll.
    """
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    data = obj.get("data") or {}
    schema = data.get("schema")
    if schema is None:
        raise HTTPException(
            422, "Kein schema vorhanden — erst POST /api/import/{id}/schema "
                 "aufrufen")

    import threading
    thread = threading.Thread(
        target=import_handler.erstelle_phase_kinder,
        args=(wurzel_id, schema),
        name=f"phasen-{wurzel_id}", daemon=True)
    thread.start()

    return {"wurzel_id": wurzel_id, "status": "phasen_gestartet"}


@app.post("/api/import/{wurzel_id}/analyse", status_code=202)
def post_import_analyse(wurzel_id: str):
    """Alle Kinder analysieren (§18.23 Phase 5).

    Asynchroner Hintergrund-Task: für jedes Kind-Objekt wird die lokale
    Analyse (mdbtools + LLM-Zusammenfassung) durchgeführt. Kinder mit
    Status 'fehler' werden re-analysiert (re-trigger).
    """
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    data = obj.get("data") or {}
    import_pfad = data.get("import_pfad")
    if not import_pfad:
        raise HTTPException(404, "Keine importierte Datei zu diesem Objekt")

    pfad = Path(import_pfad)
    if not pfad.is_file():
        raise HTTPException(404, f"Datei nicht gefunden: {pfad}")

    # Alle Kinder laden (nicht nur die mit Tabellen)
    kinder = []
    for kind_id in obj.get("children") or []:
        try:
            kinder.append(storage.lade_objekt(kind_id))
        except storage.ObjektNichtGefunden:
            continue

    import threading
    thread = threading.Thread(
        target=import_handler.sequenzielle_sidecar_calls,
        args=(wurzel_id, kinder, pfad),
        name=f"analyse-{wurzel_id}", daemon=True)
    thread.start()

    return {
        "wurzel_id": wurzel_id,
        "status": "analyse_gestartet",
        "kinder": len(kinder),
    }


@app.post("/api/import/{wurzel_id}/analyse/{kind_id}", status_code=202)
def post_import_analyse_kind(wurzel_id: str, kind_id: str):
    """Einzelnes Kind analysieren (§18.23 Phase 5).

    Asynchroner Hintergrund-Task für ein spezifisches Kind-Objekt.
    Nützlich zum Re-Trigger nach Fehler.
    """
    try:
        storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Wurzel nicht gefunden: {wurzel_id}")
    try:
        kind = storage.lade_objekt(kind_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Kind nicht gefunden: {kind_id}")
    if kind.get("parent") != wurzel_id:
        raise HTTPException(422, f"{kind_id} ist kein Kind von {wurzel_id}")

    wurzel = storage.lade_objekt(wurzel_id)
    data = wurzel.get("data") or {}
    import_pfad = data.get("import_pfad")
    if not import_pfad:
        raise HTTPException(404, "Keine importierte Datei zu diesem Objekt")

    pfad = Path(import_pfad)
    if not pfad.is_file():
        raise HTTPException(404, f"Datei nicht gefunden: {pfad}")

    import threading
    thread = threading.Thread(
        target=import_handler.sequenzielle_sidecar_calls,
        args=(wurzel_id, [kind], pfad),
        name=f"analyse-{wurzel_id}-{kind_id}", daemon=True)
    thread.start()

    return {
        "wurzel_id": wurzel_id,
        "kind_id": kind_id,
        "status": "analyse_gestartet",
    }


# =============================================================================
# File-Storage Endpoints (Konzept v009 Kapitel 14a, AD-v009-07)
# Projektbezogener RE-Upload via DetailPanel-Links-Tab.
# =============================================================================

def _validiere_objekt_id(objekt_id: str) -> str:
    """objekt_id aus BEIDEN Welten zulassen (Konzept 14a §12, t_7b194f1e).

    - EAM-UUID ('550e8400-...') — wie bisher gültig.
    - KI-Objekt-String-ID ('idee-cb75c4', 'prozess-b00525') — seit Migration
      0028 (file_storage.objekt_id TEXT) auch für den File-Upload nutzbar.
    Alles andere → 400 mit klarer Meldung (graceful, kein 500).
    """
    oid = str(objekt_id or "").strip()
    if not oid:
        raise HTTPException(400, "objekt_id fehlt")
    try:
        uuid.UUID(oid)
        return oid
    except (ValueError, TypeError, AttributeError):
        pass
    if re.fullmatch(r"[a-z][a-z0-9_]*-[0-9a-f]{6}", oid):
        return oid
    raise HTTPException(
        400,
        f"objekt_id muss eine EAM-UUID oder eine KI-Objekt-ID im Format "
        f"'typ-hex6' (z.B. 'idee-cb75c4') sein (erhalten: '{objekt_id}').",
    )


async def _pruefe_file_objekt_zugriff(
    objekt_id: str,
    workspace_id: str,
    schema: str | None,
    user: dict,
    min_rolle: str = "viewer",
) -> None:
    """Zugriffs-/Existenzprüfung für File-Endpoints (Konzept 14a §12).

    - KI-Objekt-String-ID: §19.3-Zugriff auf die Projekt-Wurzel
      (Lesen: 'viewer' · Upload/Löschen/Analyse: 'editor') + 404 bei
      unbekannter ID. Altbestand ohne projekt.json bleibt unbeschränkt
      (gleiche Regel wie bei den übrigen Objekt-Endpoints).
    - EAM-UUID: Existenz im Workspace-Schema prüfen (früher DB-FK —
      seit 0028 objekt_id TEXT → App-Level-Zeile). Der eigentliche
      Zugriff läuft über die Workspace-Membership wie im übrigen EAM.
    """
    try:
        uuid.UUID(objekt_id)
        ist_eam = True
    except (ValueError, TypeError, AttributeError):
        ist_eam = False

    if not ist_eam:
        try:
            _pruefe_zugriff(objekt_id, user.get("id", ""), min_rolle)
            return
        except storage.ObjektNichtGefunden:
            raise HTTPException(404, f"Objekt nicht gefunden: {objekt_id}")

    # EAM-Welt: Existenz der Node im Workspace-Schema (ersetzt den
    # aufgehobenen FK architecture_nodes(workspace_id, id)).
    pool = await database.get_pool() if schema else None
    if pool is None:
        return  # Dev-Modus ohne DB: keine Objekt-Prüfung (wie bisher)
    vorhanden = await pool.fetchval(
        f"SELECT 1 FROM {schema}.architecture_nodes "
        f"WHERE id = $1::uuid AND workspace_id = $2::uuid",
        objekt_id, workspace_id,
    )
    if not vorhanden:
        raise HTTPException(
            404, f"EAM-Objekt {objekt_id} nicht im Workspace-Schema gefunden")


async def _pruefe_file_id_zugriff(
    workspace_id: str,
    schema: str,
    file_id: str,
    user: dict,
    min_rolle: str = "viewer",
) -> dict:
    """Objekt-Bezug einer Datei ermitteln + Zugriffsprüfung durchführen.

    Übergibt das geladene Objekt-Meta an _pruefe_file_objekt_zugriff
    (§19.3 für KI-String-IDs, Workspace-Existenz für EAM-UUIDs).
    """
    meta = await file_storage.get_file_meta(workspace_id, schema, file_id)
    if meta is None:
        raise HTTPException(404, "Datei nicht gefunden")
    await _pruefe_file_objekt_zugriff(
        meta["objekt_id"], workspace_id, schema, user, min_rolle=min_rolle)
    return meta


def _ws_id_from_user(user: dict, workspace_id: str | None = None) -> str:
    """workspace_id aus Query-Parameter oder User-Workspaces.
    TODO (Gemini-Punkt 4): workspace_id strikt aus JWT/Session ableiten,
    nicht aus Query-Parameter (IDOR-Schutz). Vorläufig wie bestehende Endpoints."""
    if workspace_id:
        return workspace_id
    # Fallback: erste Workspace des Users
    workspaces = user.get("workspaces", [])
    if workspaces:
        return workspaces[0].get("workspace_id", "")
    raise HTTPException(400, "Kein aktiver Workspace — workspace_id Query-Parameter fehlt")


@app.post("/api/files/upload")
async def post_file_upload(
    file: UploadFile = File(...),
    objekt_id: str = Query(...),
    virtual_path: str = Query("input/"),
    sofort_analysieren: bool = Query(False),
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Datei hochladen (Phase A: speichern, nicht analysieren)."""
    objekt_id = _validiere_objekt_id(objekt_id)
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_objekt_zugriff(objekt_id, workspace_id, schema,
                                      current_user, min_rolle="editor")

    content = await file.read()
    try:
        result = await file_storage.upload_file(
            workspace_id, schema, objekt_id,
            content, file.filename or "unnamed",
            virtual_path, current_user.get("id"),
        )
    except ValueError as e:
        raise HTTPException(422, str(e))

    if sofort_analysieren:
        await file_storage.trigger_analyse(workspace_id, schema, result["id"])

    return result


@app.post("/api/files/upload-zip")
async def post_file_upload_zip(
    file: UploadFile = File(...),
    objekt_id: str = Query(...),
    virtual_path: str = Query("input/"),
    sofort_analysieren: bool = Query(False),
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """ZIP-Datei entpacken und alle Dateien hochladen (Phase A).
    Bei großen ZIPs: async (HTTP 202)."""
    objekt_id = _validiere_objekt_id(objekt_id)
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_objekt_zugriff(objekt_id, workspace_id, schema,
                                      current_user, min_rolle="editor")

    content = await file.read()
    try:
        result = await file_storage.upload_zip(
            workspace_id, schema, objekt_id,
            content, virtual_path, current_user.get("id"),
        )
    except ValueError as e:
        raise HTTPException(422, str(e))

    if sofort_analysieren and result.get("uploaded", 0) > 0:
        await file_storage.trigger_batch_analyse(workspace_id, schema, objekt_id)

    return result


@app.get("/api/files/list")
async def get_file_list(
    objekt_id: str = Query(...),
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Dateien für ein Objekt auflisten (für Links-Tab: EAM + KI-Baum)."""
    objekt_id = _validiere_objekt_id(objekt_id)
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_objekt_zugriff(objekt_id, workspace_id, schema,
                                      current_user, min_rolle="viewer")

    files = await file_storage.list_files(workspace_id, schema, objekt_id)
    return {"files": files, "count": len(files)}


@app.get("/api/files/download/{file_id}")
async def get_file_download(
    file_id: str,
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Datei herunterladen."""
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_id_zugriff(workspace_id, schema, file_id,
                                  current_user, min_rolle="viewer")

    result = await file_storage.download_file(workspace_id, schema, file_id)
    if result is None:
        raise HTTPException(404, "Datei nicht gefunden")

    content, filename, mime_type = result
    return Response(
        content=content,
        media_type=mime_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/files/view/{file_id}")
async def get_file_view(
    file_id: str,
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Datei-Inhalt als Text für Source-Code-Viewer (Read-Only)."""
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_id_zugriff(workspace_id, schema, file_id,
                                  current_user, min_rolle="viewer")

    result = await file_storage.view_file(workspace_id, schema, file_id)
    if result is None:
        raise HTTPException(404, "Datei nicht gefunden")

    text, filename = result
    return {"filename": filename, "content": text}


@app.delete("/api/files/{file_id}")
async def delete_file_endpoint(
    file_id: str,
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Datei löschen (Blob nur wenn kein anderer Eintrag gleichen Hash)."""
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_id_zugriff(workspace_id, schema, file_id,
                                  current_user, min_rolle="editor")

    success = await file_storage.delete_file(workspace_id, schema, file_id)
    if not success:
        raise HTTPException(404, "Datei nicht gefunden")
    return {"deleted": True}


@app.post("/api/files/{file_id}/analyse")
async def post_file_analyse(
    file_id: str,
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Analyse für eine Datei triggern (Phase B: User-getriggert)."""
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_id_zugriff(workspace_id, schema, file_id,
                                  current_user, min_rolle="editor")

    success = await file_storage.trigger_analyse(workspace_id, schema, file_id)
    if not success:
        raise HTTPException(409, "Analyse nicht möglich (Status nicht 'bereit')")
    return {"analyse_status": "queued"}


@app.post("/api/files/analyse-batch")
async def post_file_analyse_batch(
    anfrage: dict,
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Batch-Analyse für alle Dateien eines Objekts triggern."""
    objekt_id = anfrage.get("objekt_id")
    if not objekt_id:
        raise HTTPException(422, "objekt_id fehlt")

    objekt_id = _validiere_objekt_id(objekt_id)

    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_objekt_zugriff(objekt_id, workspace_id, schema,
                                      current_user, min_rolle="editor")

    file_types = anfrage.get("file_types")
    result = await file_storage.trigger_batch_analyse(
        workspace_id, schema, objekt_id, file_types)
    return result


@app.post("/api/files/{file_id}/cancel")
async def post_file_cancel(
    file_id: str,
    workspace_id: str | None = Query(None),
    current_user: dict = Depends(auth_middleware.get_current_user),
):
    """Laufende Analyse abbrechen."""
    workspace_id = _ws_id_from_user(current_user, workspace_id)
    from . import database as _db
    schema = await _db.workspace_schema_name(workspace_id)
    if not schema:
        raise HTTPException(404, "Workspace nicht gefunden")
    await _pruefe_file_id_zugriff(workspace_id, schema, file_id,
                                  current_user, min_rolle="editor")

    success = await file_storage.cancel_analyse(workspace_id, schema, file_id)
    if not success:
        raise HTTPException(409, "Abbruch nicht möglich (Status nicht 'queued'/'verarbeitung')")
    return {"analyse_status": "abgebrochen"}


@app.get("/api/import/{wurzel_id}/status-matrix")
def get_import_status_matrix(wurzel_id: str):
    """Gesamtstatus aller RE-Phasen + Kinder (§18.23).

    Liefert eine Matrix mit dem Status jeder Phase (schema, phasen, com,
    analyse, abstraktion, transformation, code_gen) und den Details
    der Kinder (fertig/fehler/offen).
    """
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        return {"status": "nicht_gefunden"}

    data = obj.get("data") or {}
    kinder = []
    for kind_id in obj.get("children") or []:
        try:
            kind = storage.lade_objekt(kind_id)
        except storage.ObjektNichtGefunden:
            continue
        kind_data = kind.get("data") or {}
        kinder.append({
            "id": kind["id"],
            "title": kind["title"],
            "status": kind_data.get("import_status", "unbekannt"),
            "fehler": kind_data.get("import_fehler"),
        })

    # Phasen-Status ableiten
    schema = data.get("schema")
    hat_schema = schema is not None
    hat_kinder = len(kinder) > 0
    com_daten = data.get("com_objekte")
    hat_com = com_daten is not None
    analyse_fertig = sum(1 for k in kinder if k["status"] == "fertig")
    analyse_fehler = sum(1 for k in kinder if k["status"] == "fehler")
    analyse_offen = sum(1 for k in kinder
                        if k["status"] not in ("fertig", "fehler"))

    # Abstraktion: gibt es Objekte mit abstrahiert_von?
    abstraktion_vorhanden = False
    for o in storage.alle_objekte():
        d = o.get("data") or {}
        if d.get("abstrahiert_von") or d.get("abstrahiert_von_alle"):
            abstraktion_vorhanden = True
            break

    # Transformation: gibt es design-Kinder mit variante_von?
    transformation_vorhanden = False
    for o in storage.alle_objekte():
        d = o.get("data") or {}
        if d.get("variante_von") and d.get("transformation_key"):
            transformation_vorhanden = True
            break

    # Code-Gen: gibt es code-Objekte mit pfad?
    code_gen_vorhanden = False
    for o in storage.alle_objekte():
        if o.get("type") == "code" and (o.get("data") or {}).get("pfad"):
            code_gen_vorhanden = True
            break

    return {
        "wurzel_id": wurzel_id,
        "projekt_name": obj.get("title", ""),
        "phasen": {
            "schema": {
                "status": "fertig" if hat_schema else "nicht_gestartet",
                "tabellen": len(schema.get("tabellen", [])) if hat_schema else 0,
            },
            "phasen": {
                "status": "fertig" if hat_kinder else "nicht_gestartet",
                "kinder": len(kinder),
            },
            "com": {
                "status": "fertig" if hat_com else "nicht_gestartet",
                "forms": len(com_daten.get("forms", [])) if hat_com else 0,
                "reports": len(com_daten.get("reports", [])) if hat_com else 0,
            },
            "analyse": {
                "status": ("fertig" if analyse_fertig == len(kinder) and len(kinder) > 0
                           else "in_arbeit" if hat_kinder
                           else "nicht_gestartet"),
                "fertig": analyse_fertig,
                "fehler": analyse_fehler,
                "offen": analyse_offen,
            },
            "abstraktion": {
                "status": "fertig" if abstraktion_vorhanden else "nicht_gestartet",
            },
            "transformation": {
                "status": "fertig" if transformation_vorhanden else "nicht_gestartet",
            },
            "code_gen": {
                "status": "fertig" if code_gen_vorhanden else "nicht_gestartet",
            },
        },
        "kinder": kinder,
    }


@app.post("/api/objekte/{oid}/generieren")
async def post_generieren(
        oid: str,
        current_user: dict = Depends(auth_middleware.get_current_user)):
    """Code-Generierung (Konzept §5.3): ET -> Code, andere Typen -> allgemeiner Generator."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    _snapshot_vor_aktion(oid, versionierung.AKTION_GENERIEREN)
    if queue.QUEUE_ENABLED:
        # §19.9 Batch: Code-Gen in die Queue (Phase 3.2: Tier-Prioritaet)
        job = await queue.queue_codegen(oid, current_user["id"],
                                        prio=queue.tier_prio(current_user))
        return {"queued": True, "job": job}
    # v010 §06: Sync-Pfad — Metering-Context + 402-Handling
    try:
        llm.set_metering_context(user_id=current_user["id"],
                                 workspace_id=obj.get("workspace_id"),
                                 quelle="codegen", referenz=oid)
        if obj["type"] == "entscheidungstabelle":
            ergebnis = generator.generiere_code_aus_tabelle(oid)
        else:
            ergebnis = generator.generiere_code_allgemein(oid)
    except llm.PaymentRequiredError as e:
        raise HTTPException(402, str(e))
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))
    finally:
        llm.clear_metering_context()
    try:
        storage.update_objekt(oid, {"status": "generiert"}, user="ki",
                              snapshot_action="codegen")
    except ValueError:
        pass
    # Validation-Loop (§18.14.1): wird ein docker-compose-Artefakt generiert,
    # sofort syntaktisch prüfen. Das Ergebnis steht in `ergebnis["validierung"]`,
    # die Flags (`data.validated` / `data.stale` + `validation_error`) sitzen am
    # Objekt. Ist der aktuelle Pfad kein Compose-Artefakt, kommt None zurück.
    ergebnis["validierung"] = generator.validiere_code_objekt(oid)
    return ergebnis


@app.post("/api/objekte/{oid}/generieren_v009")
async def post_generieren_v009(
        oid: str,
        workspace_id: str = None,
        current_user: dict = Depends(auth_middleware.get_current_user)):
    """v009 Pipeline: 7 Templates assemblieren (Domain, Infrastructure, Interface,
    Compliance, Agent-Interface, Deploy, Operate). Generiert agent-native Artefakt.

    C1-Fix: die Pflicht-Knoten (datenmodell, prozess, entscheidungstabelle,
    modul, design) werden per Vollbaum-Suche über den GESAMTEN Subtree
    gesucht — reelle Bäume hängen sie tiefer an (z.B. konzept →
    entscheidungstabelle), nicht nur an Ebene 1/2. Fehlt ein Pflicht-Typ,
    gibt es eine 422 mit konkreter 'Knoten fehlt'-Liste statt einer 500
    aus dem Assembler."""
    from .generators.pipeline import assemble_artifact, PipelineGenerationError
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        root_obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    # Vollbaum-Suche (C1-Fix): erster Treffer je Pflicht-Typ im ganzen Subtree.
    ids = {t: None for t in ("datenmodell", "prozess", "entscheidungstabelle",
                             "modul", "design")}
    for objekt in storage.projekt_teilbaum(oid):
        t = objekt.get("type", "")
        if t in ids and ids[t] is None:
            ids[t] = objekt["id"]
    fehlen = sorted(t for t, nid in ids.items() if nid is None)
    if fehlen:
        vorhanden = sorted({o.get("type", "?")
                            for o in storage.projekt_teilbaum(oid)})
        raise HTTPException(
            422,
            "v009-Assemblierung nicht möglich — Pflicht-Knoten fehlen: "
            + ", ".join(f"Knoten fehlt: {t}" for t in fehlen)
            + ". Gefunden im Projektbaum: " + (", ".join(vorhanden) or "nichts")
            + ". Pflicht-Knoten müssen als Objekte im Subtree liegen "
              "(Verfeinerung vervollständigen, DB-only Konten zählen nicht).")
    dm_id = ids["datenmodell"]
    prozess_id = ids["prozess"]
    et_id = ids["entscheidungstabelle"]
    modul_id = ids["modul"]
    design_id = ids["design"]
    ws = workspace_id or "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    # Load node dicts from filesystem for the pipeline
    def _load_node(node_id):
        if not node_id:
            return None
        try:
            return storage.lade_objekt(node_id)
        except Exception:
            return None
    try:
        result = assemble_artifact(
            datenmodell_node=_load_node(dm_id),
            prozess_node=_load_node(prozess_id),
            entscheidungstabelle_node=_load_node(et_id),
            modul_node=_load_node(modul_id),
            design_node=_load_node(design_id),
            tenant_id="test",
            workspace_id=ws,
            out_dir=f"/app/data/generiert/v009_{oid}",
        )
    except (ValueError, PipelineGenerationError) as e:
        # C1-Fix: reell ungültige Bäume -> 422 mit klarer Fehlermeldung,
        # keine 500 mehr.
        raise HTTPException(
            422, f"v009-Assemblierung fehlgeschlagen: {e}")
    return result


@app.post("/api/objekte/{oid}/validieren")
def post_validieren(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Validation-Loop manuell anstoßen (Konzept §18.14.1).

    Prüft ein `code`-Objekt mit Compose-Inhalt erneut (z.B. nach manueller
    Korrektur im Code-Viewer). Setzt `data.validated` bzw. `data.stale` +
    `data.validation_error`. 422, wenn das Objekt kein Compose-Artefakt ist.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    ergebnis = generator.validiere_code_objekt(oid)
    if ergebnis is None:
        raise HTTPException(
            422, "Validation-Loop gilt nur für code-Objekte mit "
                 "docker-compose-Inhalt (§18.14.1)")
    return ergebnis


@app.post("/api/objekte/{oid}/neu_generieren")
def post_neu_generieren(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """'Neu generieren' auf einem stale Objekt (Konzept §18.14.2 Punkt 5).

    Setzt die Stale-Flags zurück und generiert den Code neu (ET -> Code bzw.
    allgemeiner Generator) — die KI berücksichtigt die aktuellen ET-Regeln, weil
    der Prompt den Objekt-Kontext samt geänderter Entscheidungstabelle liest.
    Danach läuft die Validation-Loop über das Ergebnis.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    _snapshot_vor_aktion(oid, versionierung.AKTION_NEU_GENERIEREN)
    war_stale = storage.loesche_stale(oid)
    try:
        ergebnis = generator.generiere_code_allgemein(oid)
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))
    try:
        storage.update_objekt(oid, {"status": "generiert"}, user="ki",
                              snapshot_action="codegen")
    except ValueError:
        pass
    ergebnis["war_stale"] = war_stale
    ergebnis["validierung"] = generator.validiere_code_objekt(oid)
    return ergebnis


@app.post("/api/objekte/{oid}/tests")
def post_tests(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Testfälle aus Entscheidungstabelle: 1 Regel = 1 Test (Konzept §16.1)."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    if obj["type"] != "entscheidungstabelle":
        raise HTTPException(422, "Tests nur aus Entscheidungstabellen")
    return generator.generiere_tests_aus_tabelle(oid)


@app.post("/api/objekte/{oid}/validieren_et")
def post_validieren_et(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Entscheidungstabelle validieren (Konzept §10.3).

    Prüft Vollständigkeit, Konsistenz, Redundanz und Else-Regel; schreibt
    das Ergebnis in `data.et_validiert` + `data.et_validierung` am Objekt.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    try:
        return et_validierung.validiere_et(oid)
    except ValueError as e:
        raise HTTPException(422, str(e))


# ---------------------------------------------------------------- Versionen (§14)

@app.get("/api/objekte/{oid}/versionen")
def get_versionen(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Alle Snapshots des Projekts, zu dem `oid` gehört (neueste zuerst, §14).

    Snapshots gehören zur Wurzel — egal auf welchem Objekt der Nutzer den
    Versionen-Button klickt, sieht er die Historie des GESAMTEN Projekts.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        wurzel = storage.finde_wurzel(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    return {"wurzel_id": wurzel["id"],
            "versionen": versionierung.versionen_liste(wurzel["id"])}


@app.post("/api/objekte/{oid}/versionen/{vid}/rollback")
def post_version_rollback(oid: str, vid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Teilbaum auf den Snapshot `vid` zurücksetzen (§14).

    Erstellt vorher selbst einen Sicherheits-Snapshot und markiert
    nach dem Snapshot erzeugte Objekte als stale — nichts wird gelöscht.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        wurzel = storage.finde_wurzel(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    try:
        return versionierung.rollback(wurzel["id"], vid)
    except versionierung.VersionNichtGefunden as e:
        raise HTTPException(404, str(e))
    except versionierung.RollbackFehler as e:
        raise HTTPException(422, str(e))


# ------------------------------------------------- Objekt-Snapshots (Phase 6)

@app.get("/api/objekte/{oid}/snapshots")
def get_objekt_snapshots(oid: str,
                         current_user: dict = Depends(
                             auth_middleware.get_current_user)):
    """Alle Undo-Snapshots eines Objekts (Phase 6), neueste zuerst.

    Liefert Metadaten (id, user, action, timestamp, notiz) OHNE die
    data_vorher-Blobs — die holt `snapshot_laden` nur beim Restore.
    """
    try:
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    return {"objekt_id": oid, "snapshots": snapshots.snapshots_lesen(oid)}


@app.post("/api/objekte/{oid}/snapshots/{snap_id}/restore")
def post_objekt_snapshot_restore(oid: str, snap_id: str,
                                 current_user: dict = Depends(
                                     auth_middleware.get_current_user)):
    """Objekt auf den Stand vor Snapshot `snap_id` zurückrollen (Phase 6).

    Sichert vorher den AKTUELLEN Stand als 'restore'-Snapshot — der
    wiederhergestellte Zustand ist damit selbst wieder undo-bar.
    """
    try:
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    try:
        return snapshots.snapshot_wiederherstellen(
            oid, snap_id, user=current_user["id"])
    except snapshots.SnapshotNichtGefunden as e:
        raise HTTPException(404, str(e))


@app.delete("/api/objekte/{oid}/snapshots/{snap_id}")
def delete_objekt_snapshot(oid: str, snap_id: str,
                           current_user: dict = Depends(
                               auth_middleware.get_current_user)):
    """Einen Objekt-Snapshot löschen (Phase 6)."""
    try:
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    try:
        return snapshots.snapshot_loeschen(oid, snap_id)
    except snapshots.SnapshotNichtGefunden as e:
        raise HTTPException(404, str(e))


@app.post("/api/objekte/{oid}/deploy")
def post_deploy(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Execution Layer (§18.15 Flow 2): validiertes Compose-Artefakt deployen.

    Schickt einen `deploy_docker_compose`-Task an Hermes Desktop (Execution
    Agent). Nur für code-Objekte mit Compose-Inhalt UND `data.validated = true`
    — Validierung vor Deployment ist der Sicherheits-Aspekt aus §18.15.
    Setzt bei Erfolg `data.status = "deployed"`, `data.container_id`,
    `data.port`, `data.health`; bei Fehler `data.stale` + `data.validation_error`.

    Sprint 4.2 (v005-rev2 §9.4): KI-Drift → Deployment-Block. Hat das Projekt
    eine EAM-Kopplung (data.eam_bridge oder linked_application_id) und der
    Drift-Scan liefert `deployment_block` (KI-Modell-/Logik-Drift), wird der
    Deploy mit 409 abgelehnt — AI-Owner-Freigabe über Drift-Resolve nötig.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "admin")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")

    # ---- Sprint 4.2: AI-Owner Deployment-Block bei KI-Drift ----
    wurzel = storage.finde_wurzel(oid)
    wurzel_data = wurzel.get("data") or {}
    bridge = wurzel_data.get("eam_bridge") or {}
    eam_ws = bridge.get("linked_workspace_id")
    eam_nid = bridge.get("linked_eam_node_id")
    if eam_ws and eam_nid:
        try:
            drift = drift_detector_v2.pruefe_deployment_block_sync(
                str(eam_ws), str(eam_nid), wurzel["id"])
            if drift.get("deployment_block"):
                raise HTTPException(409, {
                    "fehler": "Deployment-Block: KI-Modell-/Logik-Drift "
                              "festgestellt (AI-Owner-Freigabe nötig)",
                    "drift": drift["drift"],
                    "violations": drift.get("violations", []),
                    "ai_owner_pillar": "AI_OWNER",
                })
            # Drift-Status am Objekt ablegen (UI-Anzeige)
            data = dict(obj.get("data") or {})
            data["drift_status"] = drift.get("drift")
            data["drift_violations"] = len(drift.get("violations") or [])
            storage.update_objekt(oid, {"data": data}, user=current_user["id"],
                                  propagieren=False, snapshot_action=None)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001 — Drift-Scan darf Deploy nicht sprengen
            logging.getLogger(__name__).warning(
                "Drift-Block-Scan fehlgeschlagen (Deploy läuft weiter): %s", e)

    ergebnis = generator.deploye_code_objekt(oid)
    if ergebnis.get("status") == "abgelehnt":
        raise HTTPException(422, ergebnis.get("fehler") or "Deploy abgelehnt")
    if ergebnis.get("status") == "fehler" and not a2a_client.execution_aktiv():
        raise HTTPException(503, ergebnis.get("fehler") or
                            "Execution Layer nicht aktiviert")

    # Closed-Loop Trigger (konzept_julyve_005 §7): Bei erfolgreichem Deploy
    # der idee auf DEPLOYED_PRODUCTION → Application ACTIVE, ITArchitecture BOARD_VERIFIED.
    if ergebnis.get("deployed") and obj.get("type") == "idee":
        try:
            loop_ergebnis = drift_detector.triggere_closed_loop(oid)
            ergebnis["closed_loop"] = loop_ergebnis
        except Exception as e:  # noqa: BLE001 — Closed Loop darf Deploy nicht sprengen
            ergebnis["closed_loop_fehler"] = str(e)

    return ergebnis


@app.post("/api/objekte/{oid}/run_tests")
def post_run_tests(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Execution Layer (§18.15 Flow 3): Tests über Hermes ausführen lassen.

    Sammelt test- und code-Dateien aus dem Subtree und schickt einen
    `run_tests`-Task an Hermes Desktop (pytest/npm test). Das Ergebnis landet
    in `data.results` der betroffenen test-Objekte.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    ergebnis = generator.fuehre_tests_aus(oid)
    if not ergebnis.get("ausgefuehrt"):
        fehler = ergebnis.get("fehler") or "Tests nicht ausgeführt"
        if "nicht aktiviert" in fehler:
            raise HTTPException(503, fehler)
        raise HTTPException(422, fehler)
    return ergebnis


@app.post("/api/objekte/{oid}/build_and_publish")
def post_build_and_publish(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Execution Layer (§18.15 Flow 4): Projekt bauen und auf DockerHub veröffentlichen.

    Schickt einen `build_and_publish`-Task an Hermes Desktop (Execution
    Agent). Hermes führt `setup-and-push.ps1` im Projekt-Verzeichnis aus.
    Setzt bei Erfolg `data.image`, `data.image_digest`,
    `data.image_size_mb`, `data.status = "published"`.
    Nur für Wurzel-Objekte (idee) mit `data.status = "deployed"`.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "admin")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, "Objekt nicht gefunden")
    if obj.get("type") != "idee":
        raise HTTPException(422, "Build & Publish nur für Wurzel-Ideen")
    data = obj.get("data") or {}
    if data.get("status") != "deployed":
        raise HTTPException(422, "Projekt muss zuerst deployed werden (Flow 2)")
    if not a2a_client.execution_aktiv():
        raise HTTPException(503, "Execution Layer nicht aktiviert")
    # Projekt-Pfad aus source ableiten
    source = a2a_client.execution_source()
    bereich = "prod" if "prod" in source else "test"
    projekt_name = obj.get("title", "projekt").lower().replace(" ", "-")
    projekt_pfad = f"/opt/data/projects/{bereich}/{projekt_name}/"
    image_name = f"juliandodenhoff/{projekt_name}"
    tag = str(data.get("version") or "1.0")
    try:
        ergebnis = a2a_client.build_and_publish(
            project_path=projekt_pfad,
            image_name=image_name,
            tag=tag)
    except a2a_client.A2AFehler as e:
        raise HTTPException(502, f"Build & Publish fehlgeschlagen: {e}")
    if ergebnis.get("built") and ergebnis.get("pushed"):
        data["image"] = ergebnis.get("image", f"{image_name}:{tag}")
        data["image_digest"] = ergebnis.get("digest", "")
        data["image_size_mb"] = ergebnis.get("size_mb", 0)
        data["status"] = "published"
        storage.update_objekt(oid, {"data": data}, user="ki",
                              snapshot_action="codegen")
    else:
        data["status"] = "failed"
        data["validation_error"] = str(ergebnis.get("errors", []))
        storage.update_objekt(oid, {"data": data}, user="ki",
                              snapshot_action="codegen")
        raise HTTPException(422, f"Build/Push fehlgeschlagen: {ergebnis.get('errors', [])}")
    return {"status": "published", "image": data.get("image"),
            "size_mb": data.get("image_size_mb"),
            "digest": data.get("image_digest")}


@app.post("/api/index/rebuild")
def post_reindex():
    """SQLite-Index aus Flat-Files regenerieren (Konzept §8)."""
    return {"reindiziert": storage.reindex()}


# ---------------------------------------------------------------- Links

@app.post("/api/objekte/{oid}/links")
def post_link(oid: str, anfrage: LinkAnfrage, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Fügt einen Querverweis von oid auf ziel_id hinzu (Konzept §12).

    `typ` (§18.9.3) ist 'verweis' (Default) oder 'ersetzt' (Traceability).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        # §19.3-IDOR
        _pruefe_zugriff(anfrage.ziel_id, current_user["id"], "viewer")
        return storage.link_hinzufuegen(oid, anfrage.ziel_id,
                                        typ=anfrage.typ,
                                        beschreibung=anfrage.beschreibung)
    except storage.ObjektNichtGefunden as e:
        raise HTTPException(404, f"Objekt nicht gefunden: {e}")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/objekte/{oid}/links")
def get_links(oid: str, typ: str | None = None, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Alle Links eines Objekts — optional nach Typ gefiltert (§18.9.3).

    Jeder Link wird um das aufgelöste Ziel-Objekt (`ziel`) ergänzt, damit das
    Frontend Titel und Typ ohne zweiten Call anzeigen kann; ein gelöschtes Ziel
    ergibt `ziel: null`.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    if typ and typ not in storage.LINK_TYPEN:
        raise HTTPException(422, f"Unbekannter Link-Typ: {typ}")
    ergebnis = []
    for link in storage.links_lesen(oid, typ=typ):
        try:
            ziel = storage.lade_objekt(link["ziel_id"])
        except storage.ObjektNichtGefunden:
            ziel = None
        ergebnis.append({**link, "ziel": ziel})
    return ergebnis


@app.delete("/api/objekte/{oid}/links/{ziel_id}")
def delete_link(oid: str, ziel_id: str, typ: str | None = None, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Querverweis von oid auf ziel_id entfernen.

    Ohne `typ` werden alle Links auf das Ziel entfernt; mit `typ` nur der
    Link dieses Typs (z.B. nur der Traceability-Link, §18.9.3).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        return storage.link_entfernen(oid, ziel_id, typ=typ)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")


# ---------------------------------------------------------------- Code (§18.10)

class CodeAnfrage(BaseModel):
    """Body von PUT /api/objekte/{id}/code."""
    code: str


def _code_pfad_absolut(pfad: str) -> Path:
    """Relativen Pfad in einen absoluten umwandeln (Konzept §18.10).

    Aufgelöst wird in dieser Reihenfolge:
    1. relativ zu APP_DIR (z.B. 'backend/main.py', 'frontend/src/App.tsx')
    2. relativ zu DATA_DIR (z.B. 'generiert/<oid>/datei.py')

    `..` ist ausdrücklich erlaubt — Sidecar-Dateien liegen neben dem
    App-Verzeichnis. `storage.DATA_DIR` wird zur Laufzeit aus dem Modul
    gelesen, damit Tests mit temporärem Datenverzeichnis greifen.
    """
    # Altbestand: data.pfad kann mit Windows-'\\' gespeichert sein -> auf '/' bringen
    pfad = pfad.replace("\\", "/")
    abs_app = (APP_DIR / pfad).resolve()
    if abs_app.is_file():
        return abs_app
    return (storage.DATA_DIR / pfad).resolve()


@app.get("/api/objekte/{oid}/code")
def get_code(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Code-Inhalt eines Code-Objekts liefern (Konzept §18.10).

    Quelle ist `data.pfad` (Datei auf Disk) mit Fallback auf `data.code`
    (kurze Snippets direkt im Objekt).
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    d = obj.get("data") or {}
    pfad = d.get("pfad")
    sprache = d.get("sprache", "text")
    if pfad:
        abs_pfad = _code_pfad_absolut(pfad)
        if abs_pfad.is_file():
            return {"code": abs_pfad.read_text(encoding="utf-8"),
                    "sprache": sprache, "pfad": pfad}
        return {"code": "", "sprache": sprache, "pfad": pfad,
                "warnung": f"Datei nicht gefunden: {pfad}"}
    if d.get("code") is not None:
        return {"code": d.get("code", ""), "sprache": sprache, "pfad": ""}
    return {"code": "", "sprache": sprache, "pfad": "",
            "warnung": "Weder data.pfad noch data.code gesetzt"}


@app.put("/api/objekte/{oid}/code")
def put_code(oid: str, anfrage: CodeAnfrage,
             current_user: dict = Depends(auth_middleware.get_current_user)):
    """Code-Inhalt eines Code-Objekts speichern (Konzept §18.10).

    Mit `data.pfad` wird die Datei auf Disk geschrieben, sonst landet der
    Code als Snippet in `data.code`. Beide Wege aktualisieren den
    `modified`-Timestamp des Objekts.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    d = dict(obj.get("data") or {})
    pfad = d.get("pfad")
    if pfad:
        abs_pfad = _code_pfad_absolut(pfad)
        abs_pfad.parent.mkdir(parents=True, exist_ok=True)
        abs_pfad.write_text(anfrage.code, encoding="utf-8")
    else:
        d["code"] = anfrage.code
    storage.update_objekt(oid, {"data": d}, user=current_user["id"],
                          snapshot_action="manual_edit")
    return {"status": "gespeichert", "pfad": pfad if pfad else "(snippet)"}


@app.post("/api/objekte/{oid}/code_pfade_reparieren")
def post_code_pfade_reparieren(
        oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """B10-Repair-Pass über den gesamten Projekt-Subtree.

    Stellt für ALLE code-Objekte `data.pfad` nach (wenn Inhalt vorhanden ist,
    aber data.code nur als Snippet ohne Pfad liegt) und markiert Objekte
    ohne jeglichen Inhalt als `data.code_fehlt = true` ('fehlerhaft' —
    UI sagt 'Code generieren', statt ein leeres 'generiert' zu zeigen).
    Tote Pfade (Datei fehlt, kein Inhalt) werden aufgeräumt.

    Rückgabe: {ok, geprueft, repariert, markiert}
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "editor")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    geprueft = repariert = markiert = 0
    for objekt in generator._subtree_code_objekte(oid):
        geprueft += 1
        oid_kind = objekt["id"]
        data = dict(objekt.get("data") or {})
        code = str(data.get("code") or "")
        pfad = str(data.get("pfad") or "").replace("\\", "/").strip("/")
        datei_ok = False
        if pfad:
            kandidaten = [Path(pfad)]
            if not str(pfad).startswith("/"):
                kandidaten.append(storage.DATA_DIR / pfad)
            for k in kandidaten:
                try:
                    datei_ok = k.is_file()
                except OSError:
                    datei_ok = False
                if datei_ok:
                    break
        if pfad and datei_ok:
            continue  # konsistent — nichts zu tun
        if code.strip():
            # Inhalt da, aber nur als Snippet (oder toter Pfad): Datei
            # schreiben und data.pfad setzen → Code-Viewer zeigt das Artefakt.
            sprache = str(data.get("sprache") or "python")
            ext = {"python": ".py", "yaml": ".yml", "javascript": ".js",
                   "typescript": ".ts", "json": ".json",
                   "docker-compose": ".yml"}.get(sprache, ".txt")
            if pfad and pfad.rsplit(".", 1)[-1].lower() in (
                    "py", "yml", "yaml", "js", "ts", "json", "txt", "md"):
                dateiname = pfad.rsplit("/", 1)[-1]
            else:
                basis = re.sub(r"[^A-Za-z0-9._-]+", "_",
                               str(objekt.get("title") or "code")).strip("_")[:60]
                # Endung nur anhaengen, wenn der Titel sie nicht schon hat
                if basis and re.search(r"\.(py|yml|yaml|js|ts|json|txt|md)$",
                                       basis, re.I):
                    dateiname = basis
                else:
                    dateiname = (basis or "code") + ext
            neuer_pfad = storage.generierte_datei_schreiben(
                oid_kind, dateiname, code)
            generator._setze_code_pfad(oid_kind, neuer_pfad, sprache)
            repariert += 1
        else:
            data["code_fehlt"] = True
            if pfad and not datei_ok:
                data.pop("pfad", None)  # toter Pfad ohne Inhalt -> aufräumen
            storage.update_objekt(oid_kind, {"data": data}, user="ki",
                                  propagieren=False)
            markiert += 1
    return {"ok": True, "geprueft": geprueft, "repariert": repariert,
            "markiert": markiert}


# ---------------------------------------------------------------- EAM / Drift (§3.6, §7)

class GuardrailsAnfrage(BaseModel):
    """Body von PUT /api/eam/{oid}/guardrails."""
    stack_adopt: list[str] = []
    stack_hold: list[str] = []
    run_env: str = ""
    interfaces: list[dict] = []
    owners: dict[str, str] = {}


class DriftCheckAnfrage(BaseModel):
    """Body von POST /api/drift/check — optionale Einschränkung."""
    code_oids: list[str] | None = None


@app.get("/api/eam/{oid}/guardrails")
def get_eam_guardrails(oid: str,
                       current_user: dict = Depends(auth_middleware.get_current_user)):
    """Guardrails eines EAM-Objekts lesen (konzept_julyve_005 §3.6)."""
    try:
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    if obj.get("type") not in models.EAM_TYPEN:
        raise HTTPException(422, f"Objekt ist kein EAM-Typ: {obj.get('type')}")
    return {
        "oid": oid,
        "type": obj["type"],
        "title": obj["title"],
        "guardrails": drift_detector._lade_guardrails(oid),
    }


@app.put("/api/eam/{oid}/guardrails")
def put_eam_guardrails(oid: str, anfrage: GuardrailsAnfrage,
                       current_user: dict = Depends(auth_middleware.get_current_user)):
    """Guardrails an einem EAM-Objekt setzen/aktualisieren."""
    try:
        _pruefe_zugriff(oid, current_user["id"], "editor")
        obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    if obj.get("type") not in models.EAM_TYPEN:
        raise HTTPException(422, f"Objekt ist kein EAM-Typ: {obj.get('type')}")

    data = dict(obj.get("data") or {})
    data["guardrails"] = {
        "stack_adopt": anfrage.stack_adopt,
        "stack_hold": anfrage.stack_hold,
        "run_env": anfrage.run_env,
        "interfaces": anfrage.interfaces,
        "owners": anfrage.owners,
    }
    storage.update_objekt(oid, {"data": data}, user=current_user["id"],
                          snapshot_action="manual_edit")
    return {"oid": oid, "guardrails": data["guardrails"]}


@app.post("/api/eam/{oid}/link-idee")
def post_eam_link_idee(oid: str, anfrage: dict,
                       current_user: dict = Depends(auth_middleware.get_current_user)):
    """Verknüpft ein EAM-Objekt mit einer KI-Entwicklungs-Idee (Ebene 2).

    Body: {"idee_id": "..."} — setzt data.linked_idee_id am EAM-Objekt
    und umgekehrt data.linked_application_id / data.linked_it_architecture_id
    an der idee.
    """
    idee_id = anfrage.get("idee_id")
    if not idee_id:
        raise HTTPException(422, "idee_id fehlt im Body")
    try:
        _pruefe_zugriff(oid, current_user["id"], "editor")
        _pruefe_zugriff(idee_id, current_user["id"], "editor")
        eam_obj = storage.lade_objekt(oid)
        idee_obj = storage.lade_objekt(idee_id)
    except storage.ObjektNichtGefunden as e:
        raise HTTPException(404, str(e))
    if eam_obj.get("type") not in models.EAM_TYPEN:
        raise HTTPException(422, f"Objekt ist kein EAM-Typ: {eam_obj.get('type')}")
    if idee_obj.get("type") != "idee":
        raise HTTPException(422, f"Ziel ist keine idee: {idee_obj.get('type')}")

    # EAM-Objekt → idee linken
    eam_data = dict(eam_obj.get("data") or {})
    eam_data["linked_idee_id"] = idee_id
    storage.update_objekt(oid, {"data": eam_data}, user=current_user["id"],
                          snapshot_action="manual_edit")

    # idee → EAM-Objekt zurücklinken
    idee_data = dict(idee_obj.get("data") or {})
    if eam_obj["type"] == "application":
        idee_data["linked_application_id"] = oid
    elif eam_obj["type"] == "it_architecture":
        idee_data["linked_it_architecture_id"] = oid
    storage.update_objekt(idee_id, {"data": idee_data}, user=current_user["id"],
                          snapshot_action="manual_edit")

    return {
        "eam_oid": oid,
        "idee_oid": idee_id,
        "eam_type": eam_obj["type"],
        "verknuepft": True,
    }


@app.post("/api/drift/check")
def post_drift_check(anfrage: DriftCheckAnfrage,
                    current_user: dict = Depends(auth_middleware.get_current_user)):
    """Drift-Check für einzelne code-Objekte (konzept_julyve_005 §7.1).

    Vergleicht data.stack / data.code-Patterns mit den Guardrails der
    verknüpften EAM-Objekte (Application/ITArchitecture/TechnicalStack).
    """
    if not anfrage.code_oids:
        raise HTTPException(422, "code_oids fehlt — Liste der zu prüfenden code-Objekte")
    ergebnisse = []
    for cid in anfrage.code_oids:
        try:
            _pruefe_zugriff(cid, current_user["id"], "viewer")
        except storage.ObjektNichtGefunden:
            ergebnisse.append({"code_oid": cid, "drift": "ERROR",
                               "violations": [{"type": "not_found", "detail": f"Objekt nicht gefunden: {cid}"}]})
            continue
        ergebnisse.append(drift_detector.pruefe_drift(cid))
    violation_count = sum(1 for r in ergebnisse if r.get("drift") == "VIOLATION")
    return {
        "drift": "VIOLATION" if violation_count > 0 else "OK",
        "anzahl": len(ergebnisse),
        "anzahl_violations": violation_count,
        "ergebnisse": ergebnisse,
    }


@app.post("/api/drift/check/{projekt_id}")
def post_drift_check_projekt(projekt_id: str,
                             current_user: dict = Depends(auth_middleware.get_current_user)):
    """Drift-Check für ein ganzes Projekt (alle code-Objekte im Baum)."""
    try:
        _pruefe_zugriff(projekt_id, current_user["id"], "viewer")
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    return drift_detector.pruefe_projekt_drift(projekt_id)


@app.get("/api/drift/status/{projekt_id}")
def get_drift_status(projekt_id: str,
                     current_user: dict = Depends(auth_middleware.get_current_user)):
    """Live-Drift-Status für die EAM Context Bar (konzept_julyve_005 §3.6.C)."""
    try:
        _pruefe_zugriff(projekt_id, current_user["id"], "viewer")
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    ergebnis = drift_detector.pruefe_projekt_drift(projekt_id)
    # EAM-Kontext für die Anzeige
    eam_kontext = None
    for r in ergebnis.get("ergebnisse", []):
        if r.get("eam_kontext"):
            eam_kontext = r["eam_kontext"]
            break
    return {
        "drift": ergebnis["drift"],
        "anzahl_code_objekte": ergebnis["anzahl_code_objekte"],
        "anzahl_violations": ergebnis["anzahl_violations"],
        "eam_kontext": eam_kontext,
        "projekt_id": ergebnis["projekt_id"],
        "projekt_title": ergebnis["projekt_title"],
    }


# ---------------------------------------------------------------------------
# Sprint 4.2 (v005-rev2 §9.4): Drift v2 — Full-Scan gegen das v005-Inventory
# ---------------------------------------------------------------------------


class DriftV2CheckAnfrage(BaseModel):
    """Body für POST /api/drift/v2/check."""

    workspace_id: str
    eam_node_id: str
    idee_oid: str


async def _post_drift_v2_check(anfrage: DriftV2CheckAnfrage) -> dict:
    return await drift_detector_v2.pruefe_drift_v2(
        anfrage.workspace_id, anfrage.eam_node_id, anfrage.idee_oid)


@app.post("/api/drift/v2/check")
async def post_drift_v2_check(
    anfrage: DriftV2CheckAnfrage,
    current_user: dict = Depends(auth_middleware.get_current_user)):
    """Drift-v2-Full-Scan: Ebene-2-Artefakte (requirements/compose/LLM/PII)
    gegen den EAM-Kontext (stack_adopt/hold, RunEnvironment, DataObjects).

    Setzt bei Violations ownership_governance.<PILLAR>.state = NEEDS_REVIEW
    auf dem Application-Knoten (Klassen: Technologie/Infra → IT_OWNER,
    Daten-/PII → DATA_OWNER, KI-Modell → AI_OWNER + Deployment-Block)."""
    try:
        _pruefe_zugriff(anfrage.idee_oid, current_user["id"], "viewer")
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {anfrage.idee_oid}")
    return await _post_drift_v2_check(anfrage)


# ---------------------------------------------------------------- Kanban (§18.7)

@app.get("/api/projekte/{projekt_id}/kanban")
def get_kanban(projekt_id: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Alle Kanban-Tasks eines Projekts (sortiert nach Spalte)."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(projekt_id, current_user["id"], "viewer")
        storage.lade_objekt(projekt_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    return storage.kanban_tasks(projekt_id)


@app.get("/api/kanban")
def get_kanban_alle(current_user: dict = Depends(auth_middleware.get_current_user)):
    """Alle Kanban-Tasks über alle zugänglichen Projekte (Übersicht)."""
    tasks = storage.kanban_tasks("", alle_projekte=True)
    # §19.3-IDOR nur zugreifbare Projekte behalten
    gruene = []
    for t in tasks:
        pid = t.get("projekt_id", "")
        if not pid or not _projekt_hat_berechtigungsdatei(pid):
            gruene.append(t)  # Altbestand/Dev-Modus: offen
            continue
        if storage.hat_zugriff(pid, current_user["id"], "viewer"):
            gruene.append(t)
    return gruene


@app.post("/api/projekte/{projekt_id}/kanban", status_code=201)
def post_kanban(projekt_id: str, anfrage: KanbanTaskCreate, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Task in einem Projekt anlegen — optional an ein Objekt geklinkt."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(projekt_id, current_user["id"], "editor")
        return storage.kanban_task_anlegen(
            projekt_id, titel=anfrage.titel, beschreibung=anfrage.beschreibung,
            objekt_id=anfrage.objekt_id, status=anfrage.status)
    except storage.ObjektNichtGefunden as e:
        raise HTTPException(404, f"Projekt/Objekt nicht gefunden: {e}")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/kanban/{task_id}")
def patch_kanban(task_id: str, anfrage: KanbanTaskUpdate, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Task ändern — vor allem der Statuswechsel todo→ready→running→done."""
    try:
        # §19.3-IDOR
        _pruefe_kanban_zugriff(task_id, current_user["id"], "editor")
        return storage.kanban_task_aendern(
            task_id, anfrage.model_dump(exclude_unset=True))
    except storage.KanbanTaskNichtGefunden:
        raise HTTPException(404, f"Task nicht gefunden: {task_id}")
    except storage.ObjektNichtGefunden as e:
        raise HTTPException(422, f"Verknüpftes Objekt nicht im Projekt: {e}")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/api/kanban/{task_id}")
def delete_kanban(task_id: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    try:
        # §19.3-IDOR
        _pruefe_kanban_zugriff(task_id, current_user["id"], "admin")
        n = storage.kanban_task_loeschen(task_id)
    except storage.KanbanTaskNichtGefunden:
        raise HTTPException(404, f"Task nicht gefunden: {task_id}")
    return {"geloescht": n}


@app.get("/api/objekte/{oid}/kanban")
def get_objekt_tasks(oid: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Tasks, die an dieses Objekt geklinkt sind."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(oid, current_user["id"], "viewer")
        storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {oid}")
    return storage.kanban_objekt_tasks(oid)


# ---------------------------------------------------------------- Projekt-Chat (§18.7)

@app.get("/api/projekte/{projekt_id}/kontext")
def get_projekt_kontext(projekt_id: str, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Was die KI sieht: Anzahl Objekte/Tasks und geschätzte Tokens."""
    try:
        # §19.3-IDOR
        _pruefe_zugriff(projekt_id, current_user["id"], "viewer")
        k = chat.projekt_kontext(projekt_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    return {key: k[key] for key in
            ("anzahl_objekte", "anzahl_tasks", "tokens", "projekt")}


@app.post("/api/projekte/{projekt_id}/chat")
def post_projekt_chat(projekt_id: str, anfrage: ProjektChatAnfrage, current_user: dict = Depends(auth_middleware.get_current_user)):
    """Projekt-Chat: KI sieht das gesamte Projekt und kann Tasks vorschlagen.

    Antwort enthält neben `antwort`/`vorgeschlagene_tasks`:
    - `aktionen`: strukturierte Aktionen (Konzept §18.5) — derzeit 'create_task'
      je Vorschlag, das Frontend bestätigt sie (Schritt 3 führt sie aus).
    - `quelle`: 'ollama-cloud' (direkter LLM-Call) oder 'sidecar-a2a'
      (A2A-Routing über den Hermes-Sidecar, §18.2/§18.6).
    - `warnung` (optional): Sidecar nicht erreichbar → Fallback auf direkten Call.
    """
    try:
        # §19.3-IDOR
        _pruefe_zugriff(projekt_id, current_user["id"], "viewer")
        return chat.projekt_chat(projekt_id, anfrage.nachricht,
                                 anfrage.verlauf)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Projekt nicht gefunden: {projekt_id}")
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))


@app.get("/api/a2a/status")
def get_a2a_status():
    """Diagnose des Sidecar-Routings: aktiv? erreichbar? welcher Agent?

    Kurzer Check gegen den Agent-Card des Sidecars — ein Klick im Frontend/curl
    zeigt, ob der Projekt-Chat gerade über A2A läuft oder auf den direkten
    LLM-Call zurückfällt.
    """
    aktiv = a2a_client.aktiv()
    status: dict = {
        "aktiv": aktiv,
        "url": a2a_client.basis_url(),
        "agent": None,
        "erreichbar": False,
        "fehler": None,
    }
    if not aktiv:
        status["fehler"] = "A2A_SIDECAR_ENABLED ist nicht gesetzt"
        return status
    try:
        card = a2a_client.agent_card()
    except a2a_client.A2AFehler as e:
        status["fehler"] = str(e)
        return status
    status["erreichbar"] = True
    status["agent"] = card.get("name")
    status["version"] = card.get("version")
    return status


# ---------------------------------------------------------------- Suche

@app.get("/api/a2a/execution/status")
def get_execution_status():
    """Diagnose des Execution Layers (§18.15): Hermes Desktop erreichbar?

    Prüft den Agent-Card des Hermes-Desktop-A2A-Servers (Port 9900) — zeigt, ob
    validieren/deploy/tests gerade über Hermes laufen oder auf den lokalen
    Fallback (bzw. einen Fehler) treffen.
    """
    aktiv = a2a_client.execution_aktiv()
    status: dict = {
        "aktiv": aktiv,
        "url": a2a_client.execution_url(),
        "source": a2a_client.execution_source(),
        "bereich": generator._projekt_bereich(),
        "timeout": a2a_client.execution_timeout(),
        "agent": None,
        "erreichbar": False,
        "fehler": None,
    }
    if not aktiv:
        status["fehler"] = ("A2A_EXEC_ENABLED ist nicht gesetzt — Execution "
                            "Layer aus, Validierung läuft lokal")
        return status
    try:
        karte = a2a_client.agent_card_an(a2a_client.execution_url(),
                                         a2a_client.execution_token())
    except a2a_client.A2AFehler as e:
        status["fehler"] = str(e)
        return status
    status["erreichbar"] = True
    status["agent"] = karte.get("name")
    status["version"] = karte.get("version")
    return status


# ---------------------------------------------------------------- Suche

@app.websocket("/ws/collab/{projekt_id}")
async def websocket_collab(ws: WebSocket, projekt_id: str):
    """Multi-User-Kollaboration (Konzept §13.1 + §19.4): Echtzeit-Sync per WebSocket.

    Der Pfad-Parameter `projekt_id` ist die Wurzel-ID des Projekts (die Idee).
    §19.4: Auth kommt aus dem JWT — Query-Param `?token=` oder Subprotocol
    `bearer.<jwt>` im sec-websocket-protocol-Header. Das alte `?user=` ist
    nur noch der Dev-Modus-Fallback (keine User registriert).

    Nachrichten-Protokoll (Client → Server und Server → Client):
    - {"type": "op", "op": "create|update|delete|move", ...} — Objekt-Änderung
    - {"type": "presence", "action": "join|leave", "user": "...", "clients": [...]}
    - {"type": "cursor", "user": "...", "x": 0, "y": 0}              (§19.4)
    - {"type": "selection", "user": "...", "node_id": "..."|None}    (§19.4)
    - {"type": "sync", "wurzeln": [...], "anzahl": N} — initialer Doc-Sync
    - {"type": "ping"} / {"type": "pong"}
    """
    await collab_websocket(ws, projekt_id)

@app.get("/api/suche")
def suche(q: str):
    """Einfache Volltextsuche über Objektdaten und Chat-Verläufe."""
    begriff = q.lower().strip()
    if not begriff:
        return []
    treffer = []
    for obj in storage.alle_objekte():
        daten_text = json.dumps(obj, ensure_ascii=False).lower()
        chat_text = " ".join(m.get("text", "")
                             for m in storage.chat_lesen(obj["id"])).lower()
        if begriff in daten_text or begriff in chat_text:
            treffer.append({"id": obj["id"], "type": obj["type"],
                            "title": obj["title"], "status": obj["status"]})
    return treffer


# ---------------------------------------------------------------- Forum (§20)

@app.get("/api/forum/kategorien")
def get_forum_kategorien():
    """Alle Forum-Kategorien mit Thread-Anzahl und letztem Post (öffentlich)."""
    return forum.kategorien()


@app.get("/api/forum/kategorien/{kid}/threads")
def get_forum_threads(kid: str):
    """Alle Threads einer Kategorie, neueste zuerst (öffentlich)."""
    try:
        return forum.threads(kid)
    except forum.ForumNichtGefunden as e:
        raise HTTPException(404, str(e))


@app.get("/api/forum/threads/{tid}")
def get_forum_thread(tid: str):
    """Thread mit allen Posts (öffentlich)."""
    try:
        return forum.thread(tid)
    except forum.ForumNichtGefunden as e:
        raise HTTPException(404, str(e))


@app.post("/api/forum/kategorien/{kid}/threads", status_code=201)
def post_forum_thread(kid: str, anfrage: forum.ThreadCreate,
                      current_user: dict = Depends(
                          auth_middleware.get_current_user)):
    """Neuen Thread in einer Kategorie erstellen (JWT erforderlich)."""
    try:
        return forum.thread_erstellen(kid, anfrage.titel, anfrage.inhalt,
                                      current_user)
    except forum.ForumNichtGefunden as e:
        raise HTTPException(404, str(e))


@app.post("/api/forum/threads/{tid}/posts", status_code=201)
def post_forum_post(tid: str, anfrage: forum.PostCreate,
                    current_user: dict = Depends(
                        auth_middleware.get_current_user)):
    """Neuen Post in einem Thread erstellen (JWT erforderlich)."""
    try:
        return forum.post_erstellen(tid, anfrage.inhalt, current_user)
    except forum.ForumNichtGefunden as e:
        raise HTTPException(404, str(e))


@app.delete("/api/forum/threads/{tid}", status_code=200)
def delete_forum_thread(tid: str,
                        current_user: dict = Depends(
                            auth_middleware.get_current_user)):
    """Thread löschen — nur eigener Thread oder Admin."""
    try:
        n = forum.thread_loeschen(tid, current_user)
    except forum.ForumNichtGefunden as e:
        raise HTTPException(404, str(e))
    return {"geloescht": n}


@app.delete("/api/forum/threads/{tid}/posts/{pid}", status_code=200)
def delete_forum_post(tid: str, pid: str,
                      current_user: dict = Depends(
                          auth_middleware.get_current_user)):
    """Post löschen — nur eigener Post oder Admin."""
    try:
        n = forum.post_loeschen(tid, pid, current_user)
    except forum.ForumNichtGefunden as e:
        raise HTTPException(404, str(e))
    return {"geloescht": n}


@app.get("/api/forum/suche")
def get_forum_suche(q: str):
    """Volltextsuche über Thread-Titel und Post-Inhalte (öffentlich)."""
    return forum.suche(q)


# ---------------------------------------------------------------- Queue (Phase 3.1)

@app.get("/api/queue/status")
def get_queue_status():
    """Anstehende + laufende Queue-Tasks (Konzept §19.9)."""
    return queue.queue_status()

@app.get("/api/queue/jobs/{job_id}")
def get_queue_job(job_id: str):
    """Status eines spezifischen Queue-Jobs (Konzept §19.9)."""
    return queue.job_status(job_id)


# ---------------------------------------------------------------- More-Menü (Sprint 4.2)
#
# Mock-Endpunkte für die Governance-Tools unter "More". Das EAM-Schema
# (Sprint 1.1, Task t_c19967a5) wird parallel gebaut — hier liefern wir
# Mock-Daten mit TODO-Markern, damit das Frontend sofort dagegen bauen kann.
# Sobald das EAM-Schema steht, werden diese Listen durch echte
# `/api/eam/*`-Abfragen ersetzt.

class _MoreTodo(BaseModel):
    id: str
    titel: str
    quelle: str            # 'quality-seal' | 'board-auflage' | 'owner-fehlt' | 'drift-alert'
    status: str            # 'offen' | 'in-arbeit' | 'erledigt'
    prioritaet: str        # 'hoch' | 'mittel' | 'niedrig'
    objekt_id: str | None = None
    beschreibung: str = ""
    erstellt: str = ""
    faellig: str | None = None


class _MoreDecision(BaseModel):
    id: str
    titel: str
    status: str            # 'vorgeschlagen' | 'angenommen' | 'abgelehnt' | 'umgesetzt'
    kontext: str = ""
    entscheidung: str = ""
    folgen: str = ""
    objekt_id: str | None = None
    erstellt: str = ""
    tags: list[str] = []


# Mock-Daten — TODO: durch EAM-Schema ersetzen (Task t_c19967a5)
_MOCK_TODOS: list[dict] = [
    {"id": "todo-001", "titel": "Quality Seal 'Verifiziert' für alle Code-Objekte",
     "quelle": "quality-seal", "status": "offen", "prioritaet": "hoch",
     "beschreibung": "37 Code-Objekte haben noch kein 'verifiziert'-Status — prüfen und nachziehen.",
     "erstellt": "2026-11-04"},
    {"id": "todo-002", "titel": "Board-Auflage: DSGVO-Impact für alle idee-Objekte",
     "quelle": "board-auflage", "status": "offen", "prioritaet": "mittel",
     "beschreibung": "Jede idee muss eine DSGVO-Impact-Checkbox im Datenmodell haben.",
     "erstellt": "2026-11-03"},
    {"id": "todo-003", "titel": "Owner fehlt für 3 Prozesse",
     "quelle": "owner-fehlt", "status": "offen", "prioritaet": "hoch",
     "beschreibung": "Prozesse: Kreditprüfung, Dokumenten-Migration, User-Onboarding haben keinen zugewiesenen Owner.",
     "erstellt": "2026-11-02"},
    {"id": "todo-004", "titel": "Drift-Alert: 5 ETs älter als zugehöriger Code",
     "quelle": "drift-alert", "status": "in-arbeit", "prioritaet": "mittel",
     "beschreibung": "Entscheidungstabellen wurden nach dem Code-Generierungslauf geändert — stale-Check läuft.",
     "erstellt": "2026-11-01"},
    {"id": "todo-005", "titel": "AI Act: Risikoklassifizierung für KI-Komponenten",
     "quelle": "board-auflage", "status": "offen", "prioritaet": "niedrig",
     "beschreibung": "Alle KI-Module (LLM-Calls, Embeddings) müssen einer Risikoklasse zugeordnet werden.",
     "erstellt": "2026-10-28"},
]

_MOCK_DECISIONS: list[dict] = [
    {"id": "adr-001", "titel": "Hash-Routing statt react-router für More-Menü",
     "status": "angenommen",
     "kontext": "Sprint 4.2 benötigt 8 neue Frontend-Seiten. react-router wäre ein großer Umbau.",
     "entscheidung": "Wir bleiben bei Hash-Routing (#/more/...), da es für den Test-Sprint ausreicht.",
     "folgen": "Keine URL-Nesting, keine Lazy-Loading-Boundaries. Bei Produktivierung react-router evaluieren.",
     "erstellt": "2026-11-05", "tags": ["frontend", "routing"]},
    {"id": "adr-002", "titel": "Mock-Daten statt EAM-Schema für Test-Sprint",
     "status": "angenommen",
     "kontext": "Das EAM-Schema (Task t_c19967a5) läuft parallel und ist noch nicht fertig.",
     "entscheidung": "More-Module nutzen Mock-Daten mit TODO-Markern, später ersetzt durch /api/eam/*.",
     "folgen": "Frontend-Komponenten müssen später keine Struktur ändern, nur die Datenquelle wechseln.",
     "erstellt": "2026-11-05", "tags": ["backend", "schema", "mock"]},
    {"id": "adr-003", "titel": "EA & AI Assistant nutzt bestehenden /api/chat-Client",
     "status": "angenommen",
     "kontext": "Ein separater Sovereign AI Gateway (Mistral EU) ist für den Test-Sprint nicht eingerichtet.",
     "entscheidung": "Der EA Assistant sendet Queries an den bestehenden LLM-Client (glm-5.3-flash via ollama-cloud).",
     "folgen": "Später kann das Sovereign AI Gateway als separater Endpoint ergänzt werden.",
     "erstellt": "2026-11-05", "tags": ["llm", "gateway"]},
    {"id": "adr-004", "titel": "ADR-Register als eigenständiger Objekt-Typ",
     "status": "vorgeschlagen",
     "kontext": "Architecture Decisions sollen nachvollziehbar und versioniert werden.",
     "entscheidung": "Vorschlag: Objekt-Typ 'adr' im EAM-Schema einführen, nicht als Untertyp von 'design'.",
     "folgen": "Ermöglicht eigenes Status-Tracking (vorgeschlagen → angenommen → umgesetzt).",
     "erstellt": "2026-10-30", "tags": ["schema", "adr"]},
]


@app.get("/api/more/todos")
def get_more_todos(status: str | None = None):
    """Alle offenen Action Items aus Quality Seals, Board-Auflagen, fehlenden Ownern, Drift-Alerts.

    Mock-Daten mit TODO-Markern — ersetzt durch EAM-Schema-Queries, sobald fertig.
    Query-Param `status` filtert: 'offen' | 'in-arbeit' | 'erledigt' (None = alle).
    """
    if status:
        return [t for t in _MOCK_TODOS if t["status"] == status]
    return _MOCK_TODOS


@app.get("/api/more/decisions")
def get_more_decisions(status: str | None = None):
    """Alle Architektur-Board-Entscheidungen (ADR Register).

    Mock-Daten mit TODO-Markern — ersetzt durch EAM-Schema-Queries, sobald fertig.
    Query-Param `status` filtert: 'vorgeschlagen' | 'angenommen' | 'abgelehnt' | 'umgesetzt'.
    """
    if status:
        return [d for d in _MOCK_DECISIONS if d["status"] == status]
    return _MOCK_DECISIONS


# Stub-Listen für die übrigen 5 More-Module (Coming Soon)
_MORE_STUBS: dict[str, list[dict]] = {
    "surveys": [
        {"id": "srv-001", "titel": "DSGVO-Basis-Check", "status": "entwurf",
         "beschreibung": "Standard-Fragenkatalog für DSGVO-Compliance aller Applikationen."},
        {"id": "srv-002", "titel": "KRITIS-Notfallübung", "status": "geplant",
         "beschreibung": "Q1 2027 — alle KRITIS-relevanten Systeme durchlaufen."},
        {"id": "srv-003", "titel": "AI Act Risiko-Screening", "status": "entwurf",
         "beschreibung": "Kategorisierung aller KI-Systeme nach EU AI Act."},
    ],
    "presentations": [
        {"id": "prd-001", "titel": "Q4 2026 Board Review", "status": "final",
         "beschreibung": "Präsentationsmappe für den Vorstand: Architektur-Roadmap, Kostentreiber, Risiken."},
        {"id": "prd-002", "titel": "EA Strategy 2027", "status": "entwurf",
         "beschreibung": "Strategische Ausrichtung der Enterprise Architecture für 2027."},
    ],
    "sbom": [
        {"id": "sbom-001", "titel": "julyve-backend", "format": "CycloneDX", "komponenten": 142,
         "cve_count": 3, "kritisch": 1, "letzter_scan": "2026-11-04"},
        {"id": "sbom-002", "titel": "julyve-frontend", "format": "SPDX", "komponenten": 89,
         "cve_count": 0, "kritisch": 0, "letzter_scan": "2026-11-04"},
    ],
    "reference-catalog": [
        {"id": "ref-001", "name": "Technopedia", "kategorie": "Technologie-Referenz",
         "einträge": 12500, "quelle": "LeanIX Technopedia"},
        {"id": "ref-002", "name": "SAP Reference", "kategorie": "ERP-Standard",
         "einträge": 3400, "quelle": "SAP Signavio"},
        {"id": "ref-003", "name": "AI Catalog", "kategorie": "KI/ML",
         "einträge": 850, "quelle": "Intern"},
    ],
    "portals": [
        {"id": "prt-001", "name": "Controlling", "zielgruppe": "Fachbereich Controlling",
         "status": "live", "beschreibung": "Self-Service für Berichte, Budget-Übersichten, Forecasts."},
        {"id": "prt-002", "name": "Logistik", "zielgruppe": "Fachbereich Logistik",
         "status": "entwurf", "beschreibung": "Tracking, Routenplanung, Lagerbestand-Übersicht."},
    ],
    "extensions": [
        {"id": "ext-001", "name": "SAP S/4HANA Connector", "kategorie": "Cloud-Connector",
         "status": "live", "version": "2.1.0", "mcp_tools": 12},
        {"id": "ext-002", "name": "Microsoft 365 Graph", "kategorie": "Cloud-Connector",
         "status": "live", "version": "1.4.2", "mcp_tools": 8},
        {"id": "ext-003", "name": "LeanIX Importer", "kategorie": "MCP-Server",
         "status": "beta", "version": "0.3.0", "mcp_tools": 5},
    ],
}


@app.get("/api/more/{modul}")
def get_more_stub(modul: str):
    """Stub-Listen für die übrigen 5 More-Module (Surveys, Presentations, SBOM,
    Reference Catalog, Portals, Extension Hub).

    Gibt Mock-Daten mit 'coming_soon': true zurück. `todos` und `decisions`
    haben eigene Endpunkte (oben) — hier liefern wir 404 für unbekannte Module.
    """
    if modul in ("todos", "decisions"):
        raise HTTPException(404, f"Modul '{modul}' hat einen eigenen Endpunkt: /api/more/{modul}")
    eintraege = _MORE_STUBS.get(modul)
    if eintraege is None:
        raise HTTPException(404, f"Unbekanntes More-Modul: {modul}")
    return {"modul": modul, "coming_soon": True, "eintraege": eintraege}


# ---------------------------------------------------------------------------
# Sprint 4.3: Legacy-More-Endpoints deaktiviert — die echten Module leben in
# routers/more_v2.py (Prefix /api/more, include_router schlägt @app-Routen).
# Der Stub-/api/more/{modul} bleibt für unbekannte Module als 404-Fallback —
# erreicht wird er nur noch für Module, die more_v2 nicht abdeckt.
# ---------------------------------------------------------------------------


class _EAAssistantAnfrage(BaseModel):
    """Request-Body für den EA & AI Assistant (Sprint 4.5)."""

    query: str
    kontext: str | None = None   # z.B. 'more/todos', 'dashboard', 'projekt/<id>'
    workspace_id: str | None = None  # EAM-Workspace für Graph-RAG


def _assistant_graph_boden(workspace_id: str, query: str) -> str:
    """Graph-RAG: Relevante EAM-Knoten zur Query als compact text.

    Läuft synchron mit eigenem Event-Loop (asyncpg-Pool ist loop-gebunden —
    hier ein dedizierter Loop pro Aufruf, identisch zum Drift-Wrapper)."""
    import asyncio
    import re as _re
    import uuid as _uuid

    async def _hole():
        # Der getehlte Haupt-Pool ist an den Haupt-Event-Loop gebunden — aus
        # diesem neuen Loop gegriffen wirft er "another operation is in
        # progress". Eigener Kurzzeit-Pool pro Aufruf (wie Drift-Wrapper).
        import asyncpg as _asyncpg
        from . import database as _db

        db_pool = await _db.get_pool()
        if db_pool is None:
            return None
        try:
            ws = _uuid.UUID(workspace_id)
        except ValueError:
            return None
        dsn = _db._dsn()
        # Der v005-EAM-Graph liegt in julyve_enterprise — der App-Schema-Pfad
        # (ki_entwicklung_test) würde hier 0 Zeilen liefern.
        settings = {"search_path": "julyve_enterprise, public"}
        # KEIN init=_db._connection_init: der Callback würde den search_path
        # auf ki_entwicklung_test zurücksetzen und die julyve_enterprise-
        # Tabellen unsichtbar machen — wir brauchen hier bewusst den EA-Pfad.
        pool = await _asyncpg.create_pool(dsn=dsn, min_size=1, max_size=1,
                                          server_settings=settings)
        try:
            # Query in Einzel-Terme zerlegen (>=3 Zeichen): Patterns-Array mit
            # ILIKE ANY($2) — ganze Phrase + Einzel-Terme, damit "KI-Entwick-
            # lungsportal RunEnv" auch trifft, wenn nur ein Term passt.
            terme = [t for t in _re.split(r"[\s,;]+", query) if len(t) >= 3][:5]
            patterns = [f"%{query}%"] + [f"%{t}%" for t in terme]
            sql = """
                    SELECT id, node_type, name, status, lx_state, description
                      FROM architecture_nodes
                     WHERE workspace_id = $1 AND deleted_at IS NULL
                       AND (name ILIKE ANY($2) OR description ILIKE ANY($2)
                            OR properties::text ILIKE ANY($2))
                     ORDER BY CASE WHEN lower(name) = lower($3) THEN 0
                                   WHEN lower(name) LIKE lower($3) || '%' THEN 1
                                   ELSE 2 END, name
                     LIMIT 12
                    """
            async with pool.acquire() as conn:
                rows = await conn.fetch(sql, ws, patterns, query.lower())
                counts = await conn.fetchrow(
                    "SELECT count(*) AS n FROM architecture_nodes"
                    " WHERE workspace_id = $1 AND deleted_at IS NULL", ws)
            lines = [f"EAM-Workspace: {counts['n']} Knoten insgesamt."]
            for r in rows or []:
                lines.append(
                    f"- {r['node_type']} '{r['name']}' "
                    f"(Status {r['status']}, Seal {r['lx_state']}): "
                    f"{(r['description'] or '')[:200]}")
            return "\n".join(lines)
        except Exception:  # noqa: BLE001
            return None
        finally:
            await pool.close()

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_hole()) or ""
    finally:
        loop.close()


@app.post("/api/more/assistant")
def post_more_assistant(anfrage: _EAAssistantAnfrage,
                        current_user: dict = Depends(auth_middleware.get_current_user)):
    """EA & AI Assistant: natürliche Sprachabfragen AN den Graphen (Sprint 4.5).

    Graph-RAG: Bei gesetztem workspace_idsucht der Assistant zuerst das
    v005-Inventory (architecture_nodes) und ergänzt den gefundene Knoten als
    Graph-Boden im Prompt. Ohne Workspace: reiner LLM-Modus (wie bisher).
    """
    query = anfrage.query.strip()
    if not query:
        raise HTTPException(422, "Query darf nicht leer sein")

    graph_boden = ""
    if anfrage.workspace_id:
        try:
            graph_boden = _assistant_graph_boden(anfrage.workspace_id, query)
        except Exception as e:  # noqa: BLE001 — Graph-Boden ist best-effort
            logging.getLogger(__name__).warning(
                "Assistant-Graph-Boden fehlgeschlagen: %s", e)

    system_msg = (
        "Du bist der EA & AI Assistant im Tool 'KI-Entwicklung' (Enterprise Architecture). "
        "Du beantwortest Fragen zur IT-Landschaft: Applikationen, IT-Komponenten, "
        "Quality Seals, Board-Auflagen, Drift-Alerts, ADRs, SBOMs und Compliance. "
        "Antworte auf Deutsch, präzise und konkret. Wenn du keine Daten hast, sage "
        "das offen und schlage vor, welche More-Seite der Nutzer öffnen sollte."
    )
    teile: list[str] = []
    if graph_boden:
        teile.append("Graph-Kontext (aus dem EAM-Inventory):\n" + graph_boden)
    teile.append(f"Kontext: {anfrage.kontext or 'Allgemein'}")
    teile.append(f"Frage: {query}")
    user_msg = "\n\n".join(teile)
    try:
        # v010 §06: Metering-Context für direkte LLM-Calls
        llm.set_metering_context(
            user_id=aktueller.get("id"),
            workspace_id=anfrage.workspace_id,
            quelle="assistant")
        antwort = llm.chat(
            [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            model=config.LLM_MODEL_CHAT,
            temperatur=0.3,
        )
    except llm.PaymentRequiredError as e:
        raise HTTPException(402, str(e))
    except llm.LLMFehler as e:
        raise HTTPException(502, f"LLM nicht erreichbar: {e}")
    finally:
        llm.clear_metering_context()
    return {"antwort": antwort, "quelle": "ollama-cloud (glm-5.3-flash)",
            "graph_boden_verwendet": bool(graph_boden)}


# ============================================================ Sprint 3.1 (§4.2.4)
# Sovereign AI Gateway REST-API: Status, Routing-Override, Assistant-Proxy

class _GatewayRouteRequest(BaseModel):
    """Body für POST /api/ai/gateway/chat (Gateway-Direktaufruf)."""
    nachrichten: list[dict]
    task_type: str = "chat"
    workspace_id: str | None = None
    temperatur: float = 0.4
    max_tokens: int | None = None
    model: str | None = None
    node_id: str | None = None   # architecture_nodes-Knoten für Token-Accounting


@app.get("/api/ai/gateway/status")
def get_ai_gateway_status():
    """Gateway-Status: Provider-Verfügbarkeit, Circuit-Breaker, Default-Ketten,
    Cache-Status (Sprint 3.3) — Diagnostik-Endpoint."""
    from backend import eam_cache
    status = sovereign_gateway.gateway_katalog()
    status["cache"] = eam_cache.cache_status()
    return status


@app.get("/api/ai/gateway/routing")
async def get_ai_gateway_routing(workspace_id: str | None = None,
                                 current_user: dict = Depends(auth_middleware.get_current_user)):
    """Aktuelles Routing (Default-Kette + Workspace-Overrides + B15-Status)."""
    overrides = {}
    allow_non_eu = False
    routing_audit: list = []
    if workspace_id:
        overrides = await sovereign_gateway._workspace_routing(workspace_id)
        allow_non_eu = sovereign_gateway._workspace_allow_non_eu(overrides)
        audit = overrides.get("routing_audit")
        if isinstance(audit, list):
            routing_audit = audit[:20]
    provider_regionen = {
        pid: {"region": region,
              "ist_eu": sovereign_gateway._region_ist_eu(region)}
        for pid, region in sovereign_gateway.PROVIDER_REGIONEN.items()}
    return {"default_chains": sovereign_gateway.DEFAULT_CHAINS,
            "workspace_overrides": overrides,
            "task_types": list(sovereign_gateway.TASK_TYPES),
            "allow_non_eu_endpoints": allow_non_eu,
            "routing_audit": routing_audit,
            "provider_regionen": provider_regionen}


@app.put("/api/ai/gateway/routing")
async def put_ai_gateway_routing(body: dict,
                                 workspace_id: str = Query(...),
                                 current_user: dict = Depends(auth_middleware.get_current_user)):
    """Provider für eine Aufgaben-Klasse im Workspace setzen (BYOK).

    Body: {"task_type": "chat", "provider": "azure-openai", "model": "gpt-6",
           "region": "eu-central-1"}
    Argon-Fix B15: region-Feld (optional) — nicht-EU-Regionen werden im
    Gateway blockiert, solange allow_non_eu_endpoints=false (DPO).
    """
    task_type = (body.get("task_type") or "").strip()
    provider = (body.get("provider") or "").strip()
    model = (body.get("model") or "").strip() or None
    region = (body.get("region") or "").strip() or None
    if not task_type or not provider:
        raise HTTPException(422, "task_type und provider sind Pflichtfelder")
    try:
        routing = await sovereign_gateway.set_workspace_routing(
            workspace_id, task_type, provider, model, region)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    return {"workspace_id": workspace_id, "ai_routing": routing}


class _AllowNonEuAnfrage(BaseModel):
    """Body für PATCH /api/ai/gateway/routing/allow-non-eu (Argon-Fix B15)."""
    erlauben: bool


@app.patch("/api/ai/gateway/routing/allow-non-eu")
async def patch_allow_non_eu_endpoints(
        workspace_id: str = Query(...),
        anfrage: _AllowNonEuAnfrage = ...,
        current_user: dict = Depends(auth_middleware.get_current_user)):
    """allow_non_eu_endpoints umschalten — NUR security_compliance_officer.

    Segregation of Duties (B15): org_super_admin/Admin dürfen den Toggle
    NICHT umschalten. Freigabe gilt workspace-weit; jeder non-EU-Gateway-Call
    wird (blocked/allowed) ins routing_audit geschrieben.
    """
    if not auth._pg_aktiv():
        raise HTTPException(501, "AI-Routing-Verwaltung erfordert PostgreSQL")
    # DPO-Rolle: über die Subscription (eam_role) ODER explizite admin-
    # Berechtigung via Workspace-Admin-Feld dpo_user_id. Bewusst NICHT
    # users.rolle='admin' / Workspace-Membership-role='admin'.
    dpo_rolle = ""
    sub = current_user.get("subscription") or {}
    if isinstance(sub, dict):
        dpo_rolle = str(sub.get("eam_role") or "")
    dpo_user_id = ""
    try:
        from . import database as _db
        info = await _db.workspace_info_holen(workspace_id)
        dpo_user_id = str((info or {}).get("dpo_user_id") or "")
    except Exception:  # noqa: BLE001 — Registry-Fehler = kein DPO
        pass
    ist_dpo = dpo_rolle == "security_compliance_officer" or (
        dpo_user_id and dpo_user_id == str(current_user.get("id")))
    if not ist_dpo:
        raise HTTPException(
            403, "Non-EU-Endpunkte freigeben darf nur der Security & "
                 "Compliance Officer (eam_role=security_compliance_officer).")
    try:
        routing = await sovereign_gateway.set_allow_non_eu_endpoints(
            workspace_id, bool(anfrage.erlauben),
            actor_id=str(current_user.get("id")))
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    logging.getLogger(__name__).info(
        "allow_non_eu_endpoints geändert: ws=%s erlaubt=%s durch=%s",
        workspace_id[:8], bool(anfrage.erlauben), current_user.get("id"))
    return {"workspace_id": workspace_id,
            "allow_non_eu_endpoints": bool(anfrage.erlauben),
            "ai_routing": routing}


@app.post("/api/ai/gateway/chat")
async def post_ai_gateway_chat(anfrage: _GatewayRouteRequest,
                               current_user: dict = Depends(auth_middleware.get_current_user)):
    """Gateway-Direktaufruf: Routing-Kette + PII-Scrubber + Fallback
    (Sprint 3.1 — nutzt sovereign_gateway.route())."""
    try:
        content, route_info = await sovereign_gateway.route(
            anfrage.nachrichten,
            task_type=anfrage.task_type,
            workspace_id=anfrage.workspace_id,
            temperatur=anfrage.temperatur,
            max_tokens=anfrage.max_tokens,
            model_hint=anfrage.model,
            node_key=anfrage.node_id,
            user_id=current_user.get("id"))
    except llm.LLMFehler as e:
        raise HTTPException(502, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"content": content, "route": route_info}


# ---------------------------------------------------------------- SPA Fallback (Frontend)

# ---------------------------------------------------------------- EAM Sync (§3.6.C)


class SyncToEamAnfrage(BaseModel):
    """Body von POST /api/eam/{oid}/sync-to-eam (aktuell leer)."""
    pass


@app.post("/api/eam/{oid}/sync-to-eam")
def post_sync_to_eam(oid: str, _anfrage: SyncToEamAnfrage,
                     current_user: dict = Depends(auth_middleware.get_current_user)):
    """Sync to EAM (Bottom-Up, konzept_julyve_005 §3.6.C).

    Generiert/aktualisiert aus dem KI-Studio-Projekt (idee → datenmodell → modul → code)
    ein DataObject + Interface auf Ebene 1 und aktualisiert ggf. die Application.
    """
    try:
        _pruefe_zugriff(oid, current_user["id"], "editor")
        eam_obj = storage.lade_objekt(oid)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"EAM-Objekt nicht gefunden: {oid}")
    if eam_obj.get("type") not in models.EAM_TYPEN:
        raise HTTPException(422, f"Objekt ist kein EAM-Typ: {eam_obj.get('type')}")

    # Verknüpfte idee finden
    eam_data = eam_obj.get("data") or {}
    idee_id = eam_data.get("linked_idee_id")
    if not idee_id:
        raise HTTPException(422, "Keine linked_idee_id am EAM-Objekt gesetzt")
    idee_obj = storage.lade_objekt(idee_id)

    # datenmodell im Projektbaum finden (erstes datenmodell unter der idee)
    alle = storage.alle_objekte()
    by_id = {o["id"]: o for o in alle}

    def finde_kinder(pid: str, typ_filter: list) -> list:
        kinder = []
        obj = by_id.get(pid)
        if not obj:
            return kinder
        if obj.get("type") in typ_filter:
            kinder.append(obj)
        for cid in obj.get("children") or []:
            kinder.extend(finde_kinder(cid, typ_filter))
        return kinder

    datenmodelle = finde_kinder(idee_id, ["datenmodell"])
    module = finde_kinder(idee_id, ["modul"])
    codes = finde_kinder(idee_id, ["code"])

    ergebnisse: dict = {"erzeugt": [], "aktualisiert": []}

    # DataObject aus datenmodell ableiten
    if datenmodelle:
        dm = datenmodelle[0]
        dm_data = dm.get("data") or {}
        entitaeten = dm_data.get("entitaeten", dm_data.get("entities", []))

        do_data = {
            "entitaeten": entitaeten,
            "quell_dm": dm["id"],
            "quell_idee": idee_id,
        }
        do_obj = storage.neues_objekt(
            type_="data_object",
            title=f"{dm.get('title', 'Datenmodell')} (aus KI-Entwicklung)",
            parent=oid,
            data=do_data,
        )
        ergebnisse["erzeugt"].append({
            "id": do_obj["id"], "type": "data_object", "title": do_obj["title"],
            "quelle": f"datenmodell:{dm['id']}",
        })

    # Interface aus modul/code ableiten (REST-Endpoints)
    if module or codes:
        import re
        endpoints: list = []
        for code_obj in codes:
            code_data = code_obj.get("data") or {}
            code_text = code_data.get("code", "")
            for m in re.finditer(
                r'@app\.(get|post|put|delete|patch)\s*\(\s*["\']([^"\']+)["\']',
                code_text
            ):
                endpoints.append({
                    "method": m.group(1).upper(),
                    "path": m.group(2),
                    "quell_code": code_obj["id"],
                })

        if endpoints:
            if_data = {
                "endpoints": endpoints,
                "quell_module": [m["id"] for m in module],
                "quell_idee": idee_id,
            }
            iface = storage.neues_objekt(
                type_="interface",
                title="REST-API (aus KI-Entwicklung)",
                parent=oid,
                data=if_data,
            )
            ergebnisse["erzeugt"].append({
                "id": iface["id"], "type": "interface", "title": iface["title"],
                "endpoints": len(endpoints),
            })

    # Application-Status auf ACTIVE setzen (wenn idee deployed)
    if idee_obj.get("data", {}).get("status") == "deployed":
        if eam_obj.get("status") != "ACTIVE":
            storage.update_objekt(oid, {"status": "ACTIVE"}, user=current_user["id"],
                                  snapshot_action="manual_edit")
            ergebnisse["aktualisiert"].append({
                "id": oid, "type": eam_obj["type"],
                "status_alt": eam_obj.get("status"), "status_neu": "ACTIVE",
            })

    return {
        "eam_oid": oid,
        "idee_oid": idee_id,
        "synced": True,
        **ergebnisse,
    }


@app.get("/{pfad:path}")
def spa_fallback(pfad: str):
    """Serviert die React SPA für alle nicht-API Routen (Docker/Production).

    Cache-Strategie:
    - index.html: no-cache (Browser muss immer revalidieren — neue Bundle-Hashes)
    - assets/*: max-age=31536000, immutable (Vite hashed filenames = safe)
    """
    if pfad.startswith("api/"):
        raise HTTPException(404, f"API-Endpoint nicht gefunden: /{pfad}")
    if not _FRONTEND_DIST.is_dir():
        raise HTTPException(404, "Frontend nicht gebaut (dist/ fehlt)")
    # Spezifische Datei (z.B. favicon.ico, vite.svg)
    datei = _FRONTEND_DIST / pfad
    if datei.is_file():
        return FileResponse(str(datei),
                            headers={"Cache-Control": "public, max-age=31536000, immutable"})
    # Sonst index.html (SPA-Routing) — niemals cachen!
    return FileResponse(str(_FRONTEND_DIST / "index.html"),
                        headers={"Cache-Control": "no-cache, no-store, must-revalidate"})