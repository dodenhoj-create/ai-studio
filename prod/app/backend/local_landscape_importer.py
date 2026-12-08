# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Local Landscape Importer (EAM Lokal, Task t_b23f1132).

Erfasst die lokale Docker-Systemlandschaft (Windows Docker Host) als EAM
Fact Sheets im vereinheitlichten PostgreSQL-Schema `julyve_enterprise`,
Workspace 00000000-0000-0000-0000-000000000001 (Dev-Workspace des Test-
Backends, siehe App.tsx Inventory).

Aufruf:
    cd app && .venv/Scripts/python.exe backend/local_landscape_importer.py

Idempotent: Nodes werden per ON CONFLICT aktualisiert (lx_state bleibt
unberuehrt, damit manuell gesetzte Quality Seals nicht degradiert werden),
Ownerships per Upsert auf APPROVED.

Zielzustand pro Node (Konzept konzept_julyve_005 §6.4):
    BUSINESS_OWNER = IT_OWNER = Julian Dodenhoff (Test-Backend users.json)
    KI-nutzende Systeme zusaetzlich AI_OWNER.
    lx_state = 'APPROVED' (Seal-Gate-Trigger prueft die Pflicht-Owner).

Ablauf pro Node (Seal-Gate): INSERT als DRAFT -> Ownership-Assignments
(spiegeln via Trigger in die Owner-Spalten) -> UPDATE auf APPROVED.

Task-Referenz: t_b23f1132 / konzept_julyve_005 §1.2 (Typen) + §6 (Ownership).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import uuid
from pathlib import Path

_script_dir = str(Path(__file__).resolve().parent)
if _script_dir in sys.path:
    sys.path.remove(_script_dir)

# backend/queue.py ueberschattet stdlib queue, das asyncpg -> concurrent
# .futures.thread braucht (queue.SimpleQueue). Stdlib-queue explizit laden
# (ueber os.__file__, das immer die Referenz-Stdlib ist) und in sys.modules
# installieren, BEVOR asyncpg/asyncio zum ersten Mal `import queue` ausfuehren.
import importlib
import importlib.util

_os_stdlib = Path(os.__file__).parent
_qspec = importlib.util.spec_from_file_location(
    "queue", str(_os_stdlib / "queue.py"))
_queue_mod = importlib.util.module_from_spec(_qspec)
sys.modules["queue"] = _queue_mod
_qspec.loader.exec_module(_queue_mod)
assert hasattr(_queue_mod, "SimpleQueue"), "stdlib queue nicht geladen"

import asyncpg  # noqa: E402

log = logging.getLogger("local_landscape_importer")

WORKSPACE = "00000000-0000-0000-0000-000000000001"
# Julian Dodenhoff (users.json, Test-Backend)
JULIAN = uuid.UUID("143f78e0-dbdf-4639-a3e0-f715dc706dc8")

_NS = uuid.uuid5(uuid.NAMESPACE_DNS, "julyve.local-landscape")


def key_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(_NS, key)


ENV = "local_windows_docker_host"
LANDSCAPE = "Lokale Systemlandschaft (Windows Docker Host)"

# ---------------------------------------------------------------------------
# Container-Inventar (Quelle: docker ps + docker inspect + compose-Dateien)
# lifecycle = lifecycle_state, Klasse A (Application/ITComponent)
# cap = BusinessCapability (Kategorie der Faehigkeit)
# ---------------------------------------------------------------------------

CONTAINERS: list[dict] = [
    # --- KI-Entwicklung ---
    dict(key="aistudio-prod", name="KI-Entwicklungsportal (Prod)", kind="application",
         cap="KI-Entwicklung", status="ACTIVE", ai=True,
         descr="KI-Entwicklung Plattform fuer visuelle Anwendungsentwicklung mit KI-gestuetzter "
               "Verfeinerung (Produktiv-Umgebung). Chat/Verfeinerung: Mistral Small 2603, "
               "Codegen: Codestral 2508. PG-Schema ki_entwicklung_prod."),
    dict(key="aistudio-test", name="KI-Entwicklungsportal (Test)", kind="application",
         cap="KI-Entwicklung", status="ACTIVE", ai=True,
         descr="Test-Instanz der KI-Entwicklung Plattform (Test-first Workflow: alle neuen "
               "Features landen zunaechst hier). Chat/Codegen: glm-5.3-flash via Ollama Cloud. "
               "Hot-Reload Bind-Mount, PG-Schema ki_entwicklung_test."),
    dict(key="sidecar-prod", name="Hermes Agent Sidecar (KI-Entwicklung)", kind="application",
         cap="KI-Entwicklung", status="ACTIVE", ai=True,
         descr="Hermes Agent als Sidecar der KI-Entwicklung Plattform. A2A-Port 9903, "
               "Gateway 8645, Dashboard 9120. Model glm-5.3-flash via ollama-cloud."),
    dict(key="hermes_harald", name="Hermes Agent (Harald)", kind="application",
         cap="KI-Entwicklung", status="ACTIVE", ai=True,
         descr="Persoenlicher Hermes Agent Container von Harald (eigene Hermes-Instanz)."),
    dict(key="hermes_yvonne", name="Hermes Agent (Yvonne)", kind="application",
         cap="KI-Entwicklung", status="ACTIVE", ai=True,
         descr="Persoenlicher Hermes Agent Container von Yvonne."),
    dict(key="playwright_mcp", name="Playwright MCP Hub", kind="application",
         cap="KI-Entwicklung", status="ACTIVE",
         descr="Playwright MCP-Browser-Automatisierung fuer UI-Tests durch KI-Agenten "
               "(Port 8080 container-intern)."),
    dict(key="gbrain-mcp", name="GBrain Knowledge Store (MCP)", kind="application",
         cap="Knowledge Management", status="ACTIVE",
         descr="Persistenter Wissensspeicher auf PostgreSQL + pgvector als MCP-Server "
               "(Port 3131). Schemata gbrain + hermes."),
    dict(key="headroom", name="Headroom (Ollama Cloud LLM Gateway)", kind="application",
         cap="KI-Entwicklung", status="ACTIVE",
         descr="Ollama Cloud LLM Gateway (Port 8787): lokaler Endpunkt fuer "
               "OpenAI-kompatible LLM-Aufrufe an ollama.com."),
    # --- Workflow-Automatisierung ---
    dict(key="N8N", name="N8N Workflow Engine", kind="application",
         cap="Workflow-Automatisierung", status="ACTIVE",
         descr="Low-Code Workflow-Automatisierung (n8n, Port 5678)."),
    dict(key="n8n_whisper", name="N8N Whisper STT", kind="application",
         cap="Workflow-Automatisierung", status="ACTIVE",
         descr="Whisper Spracherkennung-Dienst als Erweiterung fuer n8n Workflows "
               "(Audio-Transkription, Port 9000)."),
    # --- Dokumentation ---
    dict(key="wiki-app", name="Julyve-Wiki (Wiki.js)", kind="application",
         cap="Dokumentation", status="ACTIVE",
         descr="Wiki.js 2.5 fuer Dokumentation (Julyve-Wiki, Port 3010). "
               "Docker-Container wiki-app."),
    dict(key="wiki-db", name="PostgreSQL (Julyve-Wiki)", kind="it_component",
         cap="Dokumentation", status="ACTIVE",
         descr="Datenbank fuer Wiki.js (Julyve-Wiki, Schema julyve_wiki)."),
    # --- Reverse Engineering ---
    dict(key="avs_app", name="AVS Reverse Engineering Suite", kind="application",
         cap="Reverse Engineering", status="ACTIVE", ai=True,
         descr="AVS - Access-Reverse-Engineering-Suite. Extrahiert MS-Access Schema, Forms "
               "und VBA via COM und dokumentiert sie (Port 8901, avs.julyve.de)."),
    # --- Web-Presence ---
    dict(key="architekturbuero-website", name="Architekturbuero Website (Prod)", kind="application",
         cap="Web-Presence", status="ACTIVE",
         descr="Next.js Website des Architekturbueros fuer KI (Port 3000), "
               "oeffentlich via Cloudflare Tunnel."),
    dict(key="architekturbuero-website-staging", name="Architekturbuero Website (Staging)",
         kind="application", cap="Web-Presence", status="PHASE_IN",
         descr="Staging-Instanz der Website zum Test von Anpassungen vor dem Prod-Deploy "
               "(Port 3003)."),
    dict(key="architekturbuero-cms", name="Architekturbuero CMS (Directus, Prod)", kind="application",
         cap="Web-Presence", status="ACTIVE",
         descr="Directus Headless-CMS der Architekturbuero-Website (Port 8055, "
               "Schema directus_architekturbuero)."),
    dict(key="architekturbuero-cms-staging", name="Architekturbuero CMS (Directus, Staging)",
         kind="application", cap="Web-Presence", status="PHASE_IN",
         descr="Staging-Instanz des Directus CMS (Port 8057, "
               "Schema directus_architekturbuero_staging)."),
    dict(key="architekturbuero-tunnel", name="Architekturbuero Cloudflare Tunnel",
         kind="it_component", cap="Web-Presence", status="ACTIVE",
         descr="Cloudflare Tunnel (cloudflared) fuer oeffentlichen Zugang zur "
               "Architekturbuero-Website ohne Port-Forwarding."),
    dict(key="hosta-web-prod", name="Hosta Web (Prod)", kind="application",
         cap="Web-Presence", status="ACTIVE",
         descr="Hosta-Website, Produktion (Port 3001)."),
    dict(key="hosta-web-test", name="Hosta Web (Test)", kind="application",
         cap="Web-Presence", status="PHASE_IN",
         descr="Hosta-Website, Test-Instanz (Port 3005)."),
    dict(key="hosta-cms-prod", name="Hosta CMS (Directus, Prod)", kind="application",
         cap="Web-Presence", status="ACTIVE",
         descr="Directus Headless-CMS der Hosta-Website, Produktion (Port 8056, "
               "Schema directus_hosta)."),
    dict(key="hosta-cms-test", name="Hosta CMS (Directus, Test)", kind="application",
         cap="Web-Presence", status="PHASE_IN",
         descr="Directus Headless-CMS der Hosta-Website, Test (Port 8058, "
               "Schema directus_hosta_staging)."),
    # --- Trading ---
    dict(key="vibe-trading", name="Vibe Trading Bot", kind="application",
         cap="Trading", status="ACTIVE", ai=True,
         descr="Automatisierter Krypto-Trading-Bot auf Bitget Perps (v12). Port 8899. "
               "3 Cron-Jobs: Signale, Entry, Exit-Management."),
    # --- Infrastruktur ---
    dict(key="postgres_db", name="PostgreSQL 16 (Shared)", kind="it_component",
         cap="KI-Entwicklung", status="ACTIVE",
         descr="Gemeinsame PostgreSQL-Datenbank des Docker Hosts. Enthaelt die Schemata "
               "ki_entwicklung_prod/test, julyve_enterprise (EAM), julyve_wiki, "
               "directus_*, gbrain, n8n, openclaw, hermes (Port 5432)."),
    dict(key="ki-redis", name="Redis 7 (KI-Entwicklung)", kind="it_component",
         cap="KI-Entwicklung", status="ACTIVE",
         descr="Redis fuer arq-Job-Queue und Chat-Caching der KI-Entwicklung-Container "
               "(Prod + Test, Port 6379)."),
    dict(key="ngrok-rdp", name="ngrok RDP Gateway", kind="it_component",
         cap="Infrastrukturzugang", status="ACTIVE",
         descr="ngrok Tunnel fuer RDP-Fernzugriff auf den Windows-Host "
               "(Dashboard Port 4040). Sicherheitskritisch: extern exponiert."),
]

CAPABILITIES: list[dict] = [
    dict(name="KI-Entwicklung", status="ACTIVE",
         descr="KI-gestuetzte Software-Entwicklung: KI-Entwicklungsportal, Hermes Agenten, "
               "LLM-Gateway, Playwright-Testautomatisierung."),
    dict(name="Workflow-Automatisierung", status="ACTIVE",
         descr="Automatisierte Workflows und Audio-Transkription via n8n."),
    dict(name="Dokumentation", status="ACTIVE",
         descr="Wissens- und Dokumentationsplattformen (Wiki, Wissensspeicher)."),
    dict(name="Reverse Engineering", status="ACTIVE",
         descr="Dokumentation von Bestandssystemen: MS-Access Anwendungen via AVS."),
    dict(name="Web-Presence", status="ACTIVE",
         descr="Oeffentliche Websites und CMS: Architekturbuero fuer KI, Hosta."),
    dict(name="Knowledge Management", status="ACTIVE",
         descr="Persistenter, durchsuchbarer Wissensspeicher (GBrain)."),
    dict(name="Trading", status="ACTIVE",
         descr="Automatisierter algorithmischer Krypto-Handel."),
    dict(name="Infrastrukturzugang", status="ACTIVE",
         descr="Sicherer Fernzugriff auf die lokale Infrastruktur (Tunnel, RDP)."),
]

PROVIDERS: list[dict] = [
    dict(key="Ollama Cloud", status="ACTIVE",
         descr="LLM-Gateway-Provider (ollama.com). Stellt glm-5.3-flash u.a. fuer "
               "Coding-Tasks bereit (Test-Backend)."),
    dict(key="Mistral AI", status="ACTIVE",
         descr="LLM-Provider (EU-Hosting, DSGVO-konform). Prod-Backend: "
               "mistral-small-2603, Codestral 2508 als Fallback/Codegen."),
    dict(key="Cloudflare", status="ACTIVE",
         descr="CDN- und Tunnel-Provider (cloudflared) fuer den oeffentlichen "
               "Zugang auf lokale Dienste."),
    dict(key="ngrok", status="ACTIVE",
         descr="Tunnel-Provider für RDP-Fernzugriff auf den Docker Host."),
]

# Interfaces: technische Schnittstellen zwischen Applications/ITComponents
INTERFACES: list[dict] = [
    dict(key="IF-KI-DB-Postgres", name="KI-Entwicklung PostgreSQL-Verbindung",
         descr="Persistenz der KI-Entwicklung-Container (Schemata ki_entwicklung_prod/test, "
               "julyve_enterprise). Protokoll PostgreSQL, Port 5432.",
         source="aistudio-test", targets=["aistudio-prod"], protocol="PostgreSQL", port=5432),
    dict(key="IF-KI-QUEUE-Redis", name="KI-Entwicklung arq-Queue (Redis)",
         descr="Job-Queue (arq) und Chat-Caching der KI-Entwicklung Plattform. "
               "Protokoll Redis, Port 6379.",
         source="aistudio-test", targets=["aistudio-prod"], protocol="Redis", port=6379),
    dict(key="IF-KI-CHAT-Sidecar", name="KI-Entwicklung A2A-Sidecar",
         descr="Projekt-Chat der KI-Entwicklung Plattform via A2A-Protokoll zum "
               "Hermes Sidecar. Basis-URL http://sidecar-prod:9903.",
         source="aistudio-test", targets=["sidecar-prod"], protocol="HTTPS/A2A", port=9903),
    dict(key="IF-KI-CODEGEN-Ollama", name="KI-Entwicklung Codegen (Ollama Cloud)",
         descr="LLM-Calls des Test-Backends an Ollama Cloud (https://ollama.com/v1, "
               "Model glm-5.3-flash).",
         source="aistudio-test", targets=["headroom", "Ollama Cloud"], protocol="HTTPS/OpenAI-compatible", port=443,
         provider="Ollama Cloud"),
    dict(key="IF-KI-CODEGEN-Mistral", name="KI-Entwicklung LLM (Mistral AI)",
         descr="LLM-Calls des Prod-Backends an Mistral AI (https://api.mistral.ai/v1, "
               "mistral-small-2603 / codestral-2508).",
         source="aistudio-prod", targets=["Mistral AI"], protocol="HTTPS/OpenAI-compatible", port=443,
         provider="Mistral AI"),
    dict(key="IF-WIKI-DB", name="Julyve-Wiki DB-Verbindung",
         descr="Wiki.js Persistenz auf wiki-db (PostgreSQL, Port 5432).",
         source="wiki-app", targets=["wiki-db"], protocol="PostgreSQL", port=5432),
    dict(key="IF-N8N-DB", name="N8N DB-Verbindung",
         descr="N8N Persistenz (Workflows, Credentials) auf postgres_db (Port 5432).",
         source="N8N", targets=["postgres_db"], protocol="PostgreSQL", port=5432),
    dict(key="IF-CMS-DB", name="Directus CMS DB-Verbindung",
         descr="Directus-Instanzen (Architekturbuero Prod/Staging, Hosta Prod/Test) "
               "persistieren auf postgres_db (Port 5432).",
         source="architekturbuero-cms",
         targets=["architekturbuero-cms-staging", "hosta-cms-prod", "hosta-cms-test", "postgres_db"],
         protocol="PostgreSQL", port=5432),
]

# Docker-Fakten (docker ps / docker inspect Stand 2026-11-06)
DOCKER = {
    "aistudio-prod":             dict(image="juliandodenhoff/aistudio-prod:latest", port=8080,
                                       nets=["aistudio-net", "shared-ai-net"], url="https://ki-entwicklung.julyve.de"),
    "aistudio-test":        dict(image="juliandodenhoff/aistudio-test:latest", port=8081,
                                       nets=["aistudio-net", "shared-ai-net"], url="https://ki-entwicklung-test.julyve.de"),
    "sidecar-prod":      dict(image="nousresearch/hermes-agent:latest", port=9903,
                                       nets=["aistudio-net", "shared-ai-net"], url="http://localhost:9903"),
    "hermes_harald":              dict(image="nousresearch/hermes-agent:v0.21.5", port=9902,
                                       nets=["shared-ai-net"], url="http://localhost:9902"),
    "hermes_yvonne":              dict(image="d4da4a40cd7a", port=9901,
                                       nets=["hermes-yvonne-net", "openclaw-net", "postgres-net", "shared-ai-net"], url="http://localhost:9901"),
    "playwright_mcp":             dict(image="juliandodenhoff/playwright-mcp:latest", port=None,
                                       nets=["playwright-mcp_playwright-net", "shared-ai-net"], url=None),
    "gbrain-mcp":                 dict(image="juliandodenhoff/gbrain-mcp:latest", port=3131,
                                       nets=["hermes-yvonne-net", "openclaw-net", "postgres-net", "shared-ai-net"], url="http://localhost:3131"),
    "headroom":                   dict(image="juliandodenhoff/headroom:latest", port=8787,
                                       nets=["openclaw-net", "shared-ai-net"], url="http://localhost:8787"),
    "N8N":                        dict(image="juliandodenhoff/n8n:latest", port=5678,
                                       nets=["n8n_net", "postgres-net", "shared-ai-net"], url="http://localhost:5678"),
    "n8n_whisper":                dict(image="juliandodenhoff/n8n-whisper:latest", port=9000,
                                       nets=["n8n_net", "shared-ai-net"], url="http://localhost:9000"),
    "wiki-app":                   dict(image="requarks/wiki:2.5.307", port=3010,
                                       nets=["holgers-testwiki_wiki-net"], url="http://localhost:3010"),
    "wiki-db":                    dict(image="postgres:16.4-alpine", port=None,
                                       nets=["holgers-testwiki_wiki-net"], url=None),
    "avs_app":                    dict(image="juliandodenhoff/avs-app:latest", port=8901,
                                       nets=["architekturbuero-network"], url="https://avs.julyve.de"),
    "architekturbuero-website":   dict(image="juliandodenhoff/architekturbuero-website:latest", port=3000,
                                       nets=["architekturbuero-fuer-ki_architekturbuero-network", "shared-ai-net"], url="http://localhost:3000"),
    "architekturbuero-website-staging": dict(image="architekturbuero-fuer-ki-architekturbuero-website-staging", port=3003,
                                       nets=["architekturbuero-fuer-ki_architekturbuero-staging-network", "shared-ai-net"], url="http://localhost:3003"),
    "architekturbuero-cms":       dict(image="directus/directus:12.3", port=8055,
                                       nets=["architekturbuero-fuer-ki_architekturbuero-network", "postgres-net", "shared-ai-net"], url="http://localhost:8055"),
    "architekturbuero-cms-staging": dict(image="directus/directus:12.3", port=8057,
                                       nets=["architekturbuero-fuer-ki_architekturbuero-staging-network", "postgres-net", "shared-ai-net"], url="http://localhost:8057"),
    "architekturbuero-tunnel":    dict(image="cloudflare/cloudflared:2026.10.3", port=None,
                                       nets=["architekturbuero-fuer-ki_architekturbuero-network", "shared-ai-net"], url=None),
    "hosta-web-prod":             dict(image="juliandodenhoff/hosta-website:latest", port=3001,
                                       nets=["hosta-network", "shared-ai-net"], url="http://localhost:3001"),
    "hosta-web-test":             dict(image="hosta-website-hosta-web-test", port=3005,
                                       nets=["hosta-staging-network", "shared-ai-net"], url="http://localhost:3005"),
    "hosta-cms-prod":             dict(image="directus/directus:12.3.1", port=8056,
                                       nets=["hosta-network", "postgres-net", "shared-ai-net"], url="http://localhost:8056"),
    "hosta-cms-test":             dict(image="directus/directus:12.3.1", port=8058,
                                       nets=["hosta-staging-network", "postgres-net", "shared-ai-net"], url="http://localhost:8058"),
    "vibe-trading":               dict(image="3c6cfa6bfec7", port=8899,
                                       nets=["shared-ai-net"], url="http://localhost:8899"),
    "postgres_db":                dict(image="juliandodenhoff/postgresdb", port=5432,
                                       nets=["postgres-net", "shared-ai-net"], url=None),
    "ki-redis":                   dict(image="redis:7-alpine", port=None,
                                       nets=["shared-ai-net"], url=None),
    "ngrok-rdp":                  dict(image="ngrok/ngrok:latest", port=4040,
                                       nets=["shared-ai-net"], url="http://localhost:4040"),
}


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------

class LocalLandscapeImporter:
    def __init__(self, conn: asyncpg.Connection, dry_run: bool = False):
        self.conn = conn
        self.dry_run = dry_run
        self.stats = {"nodes": 0, "edges": 0, "seals_approved": 0, "seals_failed": 0,
                      "ownership": 0}
        self.node_type_cache: dict[str, str] = {}

    async def _node_type(self, key: str) -> str:
        """Echter node_type des Nodes mit dem gegebenen Key (Cache-gespeist)."""
        if not self.node_type_cache:
            rows = await self.conn.fetch(
                "SELECT id, node_type FROM architecture_nodes WHERE workspace_id=$1",
                WORKSPACE)
            key_by_id = {str(key_uuid(k)): k for k in
                         [f"container:{c['key']}" for c in CONTAINERS]
                         + [f"provider:{p['key']}" for p in PROVIDERS]
                         + [f"capability:{x['name']}" for x in CAPABILITIES]
                         + [f"runenv:{c['key']}" for c in CONTAINERS]}
            for r in rows:
                k = key_by_id.get(str(r["id"]))
                if k:
                    self.node_type_cache[k] = r["node_type"]
        return self.node_type_cache.get(key, "ITComponent")

    async def _insert_node(self, node_id, node_type, layer, name, descr, status,
                           properties, category=None) -> None:
        await self.conn.execute(
            """
            INSERT INTO architecture_nodes
              (id, workspace_id, node_type, layer, name, description,
               status, lx_state, properties, category, completion_score, created_by)
            VALUES ($1,$2,$3,$4,$5,$6,$7,'DRAFT',$8::jsonb,$9,100,$10)
            ON CONFLICT (workspace_id, id) DO UPDATE SET
              name = EXCLUDED.name,
              description = EXCLUDED.description,
              status = EXCLUDED.status,
              properties = EXCLUDED.properties,
              category = EXCLUDED.category,
              completion_score = EXCLUDED.completion_score,
              updated_at = NOW()
            """,
            node_id, WORKSPACE, node_type, layer, name, descr, status,
            json.dumps(properties), category, JULIAN,
        )
        self.stats["nodes"] += 1

    async def _insert_edge(self, source_id, target_id, source_type, target_type,
                           edge_type, properties) -> None:
        await self.conn.execute(
            """
            INSERT INTO architecture_edges
              (workspace_id, source_id, target_id, source_type, target_type,
               edge_type, properties)
            VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb)
            ON CONFLICT (workspace_id, source_id, target_id, edge_type) DO NOTHING
            """,
            WORKSPACE, source_id, target_id, source_type, target_type,
            edge_type, json.dumps(properties),
        )
        self.stats["edges"] += 1

    async def _assign_owners(self, node_id, pillars) -> None:
        for pillar in pillars:
            await self.conn.execute(
                """
                INSERT INTO node_ownership_assignments
                  (workspace_id, node_id, pillar, owner_user_id,
                   signoff_state, assigned_by_user_id)
                VALUES ($1,$2,$3,$4,'APPROVED',$4)
                ON CONFLICT (workspace_id, node_id, pillar) DO UPDATE SET
                  owner_user_id = EXCLUDED.owner_user_id,
                  signoff_state = 'APPROVED',
                  updated_at = NOW()
                """,
                WORKSPACE, node_id, pillar, JULIAN,
            )
            self.stats["ownership"] += 1

    async def _approve(self, node_id, name) -> None:
        # Seal-Gate: Trigger trg_fn_enforce_mandatory_owners_for_quality_seal
        # prueft beim UPDATE, ob die Pflicht-Owner gesetzt sind (via
        # Ownership-Commitment 'APPROVED').
        try:
            await self.conn.execute(
                """
                UPDATE architecture_nodes
                   SET lx_state = 'APPROVED', updated_at = NOW()
                 WHERE workspace_id = $1 AND id = $2 AND lx_state <> 'APPROVED'
                """,
                WORKSPACE, node_id,
            )
            self.stats["seals_approved"] += 1
        except Exception as exc:
            self.stats["seals_failed"] += 1
            log.warning("Seal verweigert fuer %s: %s", name, exc)

    async def run(self) -> None:
        # Phase-1-Flag schema_drift: Registry-Lookup statt hartkodiertem
        # julyve_enterprise (t_a23bfe77 Review).
        from . import database as _db
        await self.conn.execute(await _db._search_path_anweisung_async(WORKSPACE))
        await self.conn.execute(
            "SELECT set_config('app.current_workspace_id', $1, false)", WORKSPACE)

        ai_keys = {c["key"] for c in CONTAINERS if c.get("ai")}

        # 0) Ownership-Prepass fuer existierende Nodes: Bei Re-Runs muessen
        #    AI-Owner gesetzt sein, BEVOR aiGovernance-Properties im Upsert
        #    landen — sonst blockt trg_fn_enforce_mandatory_owners_for_quality_seal
        #    das Node-UPDATE (lx_state bleibt APPROVED).
        async def _preassign(node_key: str, pillars: list) -> None:
            exists = await self.conn.fetchval(
                "SELECT 1 FROM architecture_nodes WHERE workspace_id=$1 AND id=$2",
                WORKSPACE, key_uuid(node_key))
            if exists:
                await self._assign_owners(key_uuid(node_key), pillars)

        for c in CONTAINERS:
            pillars = ["BUSINESS_OWNER", "IT_OWNER"]
            if c["key"] in ai_keys:
                pillars.append("AI_OWNER")
            await _preassign("container:" + c["key"], pillars)
            await _preassign("runenv:" + c["key"], ["BUSINESS_OWNER", "IT_OWNER"])
        for x in CAPABILITIES:
            await _preassign("capability:" + x["name"], ["BUSINESS_OWNER", "IT_OWNER"])
        for p in PROVIDERS:
            await _preassign("provider:" + p["key"], ["BUSINESS_OWNER", "IT_OWNER"])
        for i in INTERFACES:
            await _preassign("interface:" + i["key"], ["BUSINESS_OWNER", "IT_OWNER"])

        # 1) Applications + ITComponents (Container)
        for c in CONTAINERS:
            d = DOCKER[c["key"]]
            props = {
                "environment": ENV,
                "landscape": LANDSCAPE,
                "docker_container": c["key"],
                "docker_image": d["image"],
                "host_port": d["port"],
                "docker_networks": d["nets"],
                "url": d["url"],
                "dokumentiert_am": "2026-11-06",
                "dokumentiert_durch": "Hermes Agent (Task t_b23f1132)",
            }
            if c["key"] in ai_keys:
                props["aiGovernance"] = {"lxAiUsage": "embeddedAi"}
            if c["key"] == "ngrok-rdp":
                props["security_notes"] = "Extern exponiert (RDP-Tunnel) - Verschluesselung und 2FA pruefen."
            await self._insert_node(
                key_uuid("container:" + c["key"]),
                "Application" if c["kind"] == "application" else "ITComponent",
                "LAYER_1_EAM", c["name"], c["descr"], c["status"], props,
            )

        # 2) BusinessCapabilities
        for cap in CAPABILITIES:
            await self._insert_node(
                key_uuid("capability:" + cap["name"]), "BusinessCapability",
                "LAYER_1_EAM", cap["name"], cap["descr"], cap["status"],
                {"environment": ENV, "landscape": LANDSCAPE,
                 "node_role": "business_capability"},
            )

        # 3) Provider
        for p in PROVIDERS:
            await self._insert_node(
                key_uuid("provider:" + p["key"]), "Provider", "LAYER_1_EAM",
                p["key"], p["descr"], p["status"],
                {"environment": "external_saas", "landscape": LANDSCAPE,
                 "node_role": "external_provider"},
            )

        # 4) Interfaces
        for i in INTERFACES:
            await self._insert_node(
                key_uuid("interface:" + i["key"]), "Interface", "LAYER_1_EAM",
                i["name"], i["descr"], "ACTIVE",
                {"environment": ENV, "landscape": LANDSCAPE,
                 "protocol": i["protocol"], "port": i["port"],
                 "source_container": i["source"],
                 "target_containers": i["targets"]},
            )

        # 5) RunEnvironment-Knoten (Ebene 0) pro Container
        for c in CONTAINERS:
            d = DOCKER[c["key"]]
            await self._insert_node(
                key_uuid("runenv:" + c["key"]), "RunEnvironment", "LAYER_0_INFRA",
                c["key"], f"Laufzeitumgebung (Docker-Container) fuer {c['name']}.",
                "ACTIVE",
                {"environment": ENV, "landscape": LANDSCAPE,
                 "docker_image": d["image"], "host_port": d["port"],
                 "docker_networks": d["nets"]},
            )

        # 6) Edges
        for c in CONTAINERS:
            app_id = key_uuid("container:" + c["key"])
            app_type = "Application" if c["kind"] == "application" else "ITComponent"
            await self._insert_edge(
                app_id, key_uuid("runenv:" + c["key"]), app_type, "RunEnvironment",
                "relApplicationToRunEnvironment",
                {"relation_type": "runs_on", "import_source": "local_landscape_importer"})
            await self._insert_edge(
                app_id, key_uuid("capability:" + c["cap"]), app_type,
                "BusinessCapability", "relApplicationToBusinessCapability",
                {"relation_type": "supports", "import_source": "local_landscape_importer"})

        for i in INTERFACES:
            src_type = ("Application" if i["source"] in {c["key"] for c in CONTAINERS}
                        else "Provider")
            await self._insert_edge(
                key_uuid("container:" + i["source"]), key_uuid("interface:" + i["key"]),
                src_type, "Interface", "relApplicationToInterface",
                {"relation_type": "exposes", "import_source": "local_landscape_importer"})
            for t in i["targets"]:
                if t == i.get("provider"):
                    await self._insert_edge(
                        key_uuid("interface:" + i["key"]), key_uuid("provider:" + t),
                        "Interface", "Provider", "relInterfaceToProvider",
                        {"relation_type": "consumes", "import_source": "local_landscape_importer"})
                else:
                    tgt_type = await self._node_type("container:" + t)
                    await self._insert_edge(
                        key_uuid("interface:" + i["key"]), key_uuid("container:" + t),
                        "Interface", tgt_type, "relInterfaceToITComponent",
                        {"relation_type": "connects", "import_source": "local_landscape_importer"})

        # 7) Ownership: Julian als Business + IT Owner auf allen Fact Sheets,
        #    AI Owner zusaetzlich auf KI-nutzenden Systemen (§6.4).
        for c in CONTAINERS:
            node_id = key_uuid("container:" + c["key"])
            pillars = ["BUSINESS_OWNER", "IT_OWNER"]
            if c["key"] in ai_keys:
                pillars.append("AI_OWNER")
            await self._assign_owners(node_id, pillars)
            await self._approve(node_id, c["name"])
        for group, node_key in [
            ("capability", CAPABILITIES), ("provider", PROVIDERS),
            ("interface", INTERFACES), ("runenv", CONTAINERS),
        ]:
            for item in group_node(group, node_key):
                node_id = key_uuid(f"{group}:{item}")
                await self._assign_owners(node_id, ["BUSINESS_OWNER", "IT_OWNER"])
                await self._approve(node_id, item)


def group_node(group: str, items: list) -> list:
    """Liefert die Schluessel der Gruppe fuer Owner-Assignment."""
    if group == "capability":
        return [x["name"] for x in items]
    if group == "provider":
        return [x["key"] for x in items]
    if group == "interface":
        return [x["key"] for x in items]
    return [x["key"] for x in items]  # runenv/containers


async def verify(conn: asyncpg.Connection) -> dict:
    out = {}
    rows = await conn.fetch(
        "SELECT node_type, count(*) c FROM architecture_nodes "
        "WHERE workspace_id=$1 GROUP BY node_type ORDER BY c DESC", WORKSPACE)
    out["nodes_by_type"] = {r["node_type"]: r["c"] for r in rows}
    out["edges_total"] = await conn.fetchval(
        "SELECT count(*) FROM architecture_edges WHERE workspace_id=$1", WORKSPACE)
    out["ownership_total"] = await conn.fetchval(
        "SELECT count(*) FROM node_ownership_assignments WHERE workspace_id=$1", WORKSPACE)
    rows = await conn.fetch(
        "SELECT lx_state, count(*) c FROM architecture_nodes "
        "WHERE workspace_id=$1 GROUP BY lx_state", WORKSPACE)
    out["seals"] = {r["lx_state"]: r["c"] for r in rows}
    rows = await conn.fetch(
        "SELECT name FROM architecture_nodes WHERE workspace_id=$1 "
        "AND lx_state <> 'APPROVED' ORDER BY name", WORKSPACE)
    out["not_approved"] = [r["name"] for r in rows]
    return out


async def amain() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s",
                        stream=sys.stderr)
    env_path = Path(r"C:\Data\privat\AI\projekte\Ki-Entwicklung-test\.env")
    pw = None
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("POSTGRES_PASSWORD="):
            pw = line.split("=", 1)[1].strip()
            break
    if not pw:
        raise SystemExit("POSTGRES_PASSWORD nicht gefunden")
    dsn = f"postgresql://postgres:{pw}@localhost:5432/postgresdb_prod"

    conn = await asyncpg.connect(dsn)
    try:
        imp = LocalLandscapeImporter(conn)
        await imp.run()
        sys.stderr.write("--- Statistik ---\n")
        sys.stderr.write(json.dumps(imp.stats, indent=2, default=str) + "\n")
        v = await verify(conn)
        sys.stderr.write("--- Verifikation (Workspace %s) ---\n" % WORKSPACE)
        sys.stderr.write(json.dumps(v, indent=2, default=str) + "\n")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(amain())
