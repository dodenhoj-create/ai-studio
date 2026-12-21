#!/usr/bin/env python3
"""Public-Vorlagen Startinhalt anlegen (t_e6bb502e, v009 Kapitel 04 §4.2).

Legt die konzeptgemäße Startmenge an Vorlagen im Tier-'public'-Workspace
(feste UUID a1b2c3d4-0000-0000-0000-000000000001, Schema julyve_ws_a1b2c3d4)
an — identisch auf Test und Prod einsetzbar:

  1. Referenz-Architektur „KI-Plattform (DSGVO + AI Act konform)“
     (Application + 3 ITComponents + Interface + DataObject + Kanten)
  2. Docker-Compose-Stack „FastAPI + PostgreSQL + Redis“ (TechnicalStack
     mit fertiger compose.yaml in den Properties)
  3. 2^n-Entscheidungstabelle „Cloud-Region-Auswahl (DSGVO)“ (idee-Wurzel
     + entscheidungstabelle-Kind im nativen Frontend-Schema)
  4. TOGAF-Zielbild „Enterprise Architecture Management“ (Objective-Wurzel
     + 4 BusinessCapabilities + 2 Prozesse)

t_710b0da8 (Erweiterung): 5 ausgewählte Anwendungen aus dem
AI-Studio-Test-Workspace (julyve_ws_bbbbbbbb) als Vorlagen:

  5. „n8n Workflow Vorlage“ (Application, ACTIVE) — Export aus TEST
  6. „REST-API + PostgreSQL Vorlage“ (Application, ACTIVE) — Export aus TEST
  7. „Static Website Vorlage“ (Application, ACTIVE) — Export aus TEST
  8. „Julyve Website (Referenz-Deploy)“ — ANONYMISIERT: nur die fachlichen
     Knoten (Application + CMS-Interface), Ports/Hostnamen/Tunnel-Config
     entfernt; Staging- und CMS-Instanzen bewusst NICHT exportiert
  9. „AI Studio — Enterprise AI Software Factory (Open Source)“ — Showcase,
     verweist nur auf das öffentliche GitHub-Repo (dodenhoj-create/ai-studio,
     JASL); keine internen Konzept-Details

Nicht übernommen (bewusst): Kanten auf BusinessCapability-Strukturknoten
des Test-Workspace (Workflow Automation, Data Infrastructure, Web & CMS) —
Vorlagen bleiben self-contained. Exclude-Liste (AVS, IDM, Hermes, Trading,
Ngrok, RE-Reste, Betriebs-Infrastruktur) unberührt.

Eigenschaften:
  - Idempotent: deterministische UUIDs (uuid5 über NAMESPACE + vorlage_id)
    + ON CONFLICT (id) DO NOTHING — erneuter Lauf ändert nichts.
  - Owner: business_owner_id/it_owner_id/created_by = Workspace-Owner
    (Registry owner_user_id) — auf Test Julian (143f78e0-…), auf Prod der
    dortige Owner.
  - Läuft als Plattform-Operator direkt gegen die DB (DB-Superuser), nicht
    über die HTTP-API — der Public-Workspace ist App-seitig read-only.

Aufruf (im aistudio-Container):
  PYTHONPATH=/app python3 -m backend.scripts.public_vorlagen_seed \
      [--db postgresdb_test|postgresdb_prod]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import uuid

import asyncpg

# Feste Parameter aus dem Konzept (v009 Kapitel 04 §4.2)
PUBLIC_WS_ID = "a1b2c3d4-0000-0000-0000-000000000001"
PUBLIC_SCHEMA = "julyve_ws_a1b2c3d4"
WS_SHORT = "a1b2c3d4"
META_SCHEMA = "julyve_enterprise"

# Deterministische Vorlagen-UUIDs (gleich auf Test+Prod, idempotent)
_NS = uuid.UUID("a1b2c3d4-0000-0000-0000-0000000000e6")  # t_e6bb502e-Seed


def vid(vorlage_id: str) -> str:
    return str(uuid.uuid5(_NS, vorlage_id))


COMPOSE_YAML = """version: "3.9"
services:
  api:
    build: ./api
    environment:
      DATABASE_URL: postgresql://app:app@db:5432/app
      REDIS_URL: redis://cache:6379/0
    depends_on:
      db:
        condition: service_healthy
      cache:
        condition: service_started
    ports: ["8080:8080"]
  db:
    image: postgres:17
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: app
      POSTGRES_DB: app
    volumes: ["pgdata:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app"]
      interval: 5s
      retries: 10
  cache:
    image: redis:7-alpine
volumes:
  pgdata:
"""


def node(vorlage_id: str, node_type: str, layer: str, name: str,
         pfad: str, beschreibung: str = "",
         props: dict | None = None, status: str = "PLAN") -> dict:
    return {
        "id": vid(vorlage_id),
        "vorlage_id": vorlage_id,
        "node_type": node_type,
        "layer": layer,
        "name": name,
        "pfad": pfad,
        "beschreibung": beschreibung,
        "props": props or {},
        "status": status,
    }


def edge(vorlage_id: str, quelle: str, ziel: str, edge_type: str) -> dict:
    return {
        "id": vid(vorlage_id),
        "quelle": vid(quelle),
        "ziel": vid(ziel),
        "edge_type": edge_type,
    }


def vorlagen() -> tuple[list[dict], list[dict]]:
    """Alle Vorlagen-Knoten + Kanten (deterministische IDs)."""
    t1 = "tpl_ki_plattform"
    t2 = "tpl_compose_stack"
    t3 = "tpl_region_entscheidung"
    t4 = "tpl_togaf_zielbild"

    nodes: list[dict] = []
    edges: list[dict] = []

    # ---------- T1: Referenz-Architektur KI-Plattform ----------
    nodes.append(node(
        t1, "Application", "LAYER_1_EAM",
        "Referenz: KI-Plattform (DSGVO + AI Act konform)",
        f"root.{WS_SHORT}.Application.{vid(t1).replace('-', '')}",
        "Lauffähige Referenz-Architektur für eine produktive KI-Plattform: "
        "EU-gehostetes LLM-Gateway, PostgreSQL mit Row-Level-Security, Redis "
        "für Cache/Jobs, OIDC-gesicherte REST-API und PII-verschlüsseltes "
        "Prompt-Logging. Abbildung der AI-Act-Pflichten (Risiko-Klassifizierung, "
        "FRIA, Human Oversight) über die EAM-Felder der Application.",
        {"vorlage": True, "vorlage_kategorie": "Referenz-Architektur",
         "lx_ai_usage": "inference", "kritis_hint": "moderate"}))
    for vid_name, typ, name, beschr in [
        ("llm_gateway", "ITComponent",
         "LLM Gateway (EU-gehostet, Zero-Retention)",
         "Provider-agnostisches Gateway (z.B. Mistral EU / zai-glm-EU) mit "
         "Token-Limits, Kostenmetriken und Zero-Retention-Modus."),
        ("postgres_rls", "ITComponent",
         "PostgreSQL 17 — Multi-Tenant mit Row-Level-Security",
         "Ein Schema pro Tenant (julyve_ws_*), RLS FORCE auf allen "
         "Daten-Tabellen, PII-Spalten AES-256-GCM verschlüsselt mit "
         "Blind-Index."),
        ("redis_queue", "ITComponent",
         "Redis 7 — Cache & Job-Queue",
         "Session-Cache, Rate-Limit-Zähler und arq-Job-Queue für "
         "Langläufer (Code-Generierung, RE-Importe)."),
    ]:
        nodes.append(node(
            f"{t1}_{vid_name}", typ, "LAYER_1_EAM", name,
            f"root.{WS_SHORT}.Application.{vid(t1).replace('-', '')}"
            f".{typ}.{vid_name}",
            beschr,
            {"vorlage": True, "vorlage_root": t1}))
    nodes.append(node(
        f"{t1}_rest_api", "Interface", "LAYER_1_EAM",
        "REST API (FastAPI, OIDC-gesichert)",
        f"root.{WS_SHORT}.Application.{vid(t1).replace('-', '')}"
        f".Interface.rest_api",
        "Öffentliche API-Schicht: Bearer-JWT (HS256/RS256) + API-Keys "
        "(jve_pat_*), Rate-Limiting, OpenAPI/Spezifikation für Agenten.",
        {"vorlage": True, "vorlage_root": t1}))
    nodes.append(node(
        f"{t1}_prompt_log", "DataObject", "LAYER_1_EAM",
        "Prompt- & Response-Log (PII-verschlüsselt)",
        f"root.{WS_SHORT}.Application.{vid(t1).replace('-', '')}"
        f".DataObject.prompt_log",
        "Vollständiger Prompt/Response-Kreislauf für Auditierbarkeit "
        "(AI-Act Art. 12 Transparenz): PII-klassifiziert, AES-GCM "
        "verschlüsselt, Aufbewahrung konfigurierbar.",
        {"vorlage": True, "vorlage_root": t1, "pii_classification": "confidential"}))
    edges += [
        edge(f"{t1}_e1", t1, f"{t1}_llm_gateway", "relApplicationToITComponent"),
        edge(f"{t1}_e2", t1, f"{t1}_postgres_rls", "relApplicationToITComponent"),
        edge(f"{t1}_e3", t1, f"{t1}_redis_queue", "relApplicationToITComponent"),
        edge(f"{t1}_e4", t1, f"{t1}_rest_api", "relApplicationToInterface"),
        edge(f"{t1}_e5", t1, f"{t1}_prompt_log", "relApplicationToDataObject"),
    ]

    # ---------- T2: Docker-Compose-Stack ----------
    nodes.append(node(
        t2, "TechnicalStack", "LAYER_1_EAM",
        "Vorlage: Docker-Compose-Stack FastAPI + PostgreSQL + Redis",
        f"root.{WS_SHORT}.TechnicalStack.{vid(t2).replace('-', '')}",
        "Produktionstauglicher 3-Service-Stack inkl. Healthcheck und "
        "persistentem Volume — als Startpunkt für eigene Services. Die "
        "fertige compose.yaml steckt in den Properties (Feld 'vorlage_compose').",
        {"vorlage": True, "vorlage_kategorie": "Docker-Compose-Stack",
         "vorlage_compose": COMPOSE_YAML}))
    edges.append(edge(
        f"{t2}_e1", t2, t1, "relTechnicalStackToApplication"))

    # ---------- T3: 2^n-Entscheidungstabelle ----------
    nodes.append(node(
        t3, "idee", "LAYER_2_EXECUTION",
        "Vorlage: Cloud-Region-Auswahl (2^n Entscheidungstabelle, DSGVO)",
        f"root.{WS_SHORT}.idee.{vid(t3).replace('-', '')}",
        "Vollständig validierte 2^n-Entscheidungstabelle zur Cloud-Region-"
        "Auswahl unter DSGVO/AI-Act-Restriktionen: drei Bedingungen (EU-Hosting "
        "vertraglich, Subprozessoren EU-only, Kostenbudget) → acht Regelzeilen "
        "mit eindeutigen Region-Empfehlungen. In 2^n-Punkt-geprüft.",
        {"vorlage": True, "vorlage_kategorie": "Entscheidungstabelle"}))
    nodes.append(node(
        f"{t3}_et", "entscheidungstabelle", "LAYER_2_EXECUTION",
        "Entscheidungstabelle: Cloud-Region-Auswahl",
        f"root.{WS_SHORT}.idee.{vid(t3).replace('-', '')}"
        f".entscheidungstabelle.region_auswahl",
        "2^n-vollständige Tabelle (3 binäre Bedingungen = 8 Zeilen). "
        "Aktionen: EU-Region empfohlen / EU-Region mit Auflagen / "
        "Alternative prüfen (On-Prem/Sovereign Cloud).",
        {"vorlage": True, "vorlage_root": t3,
         "bedingungen": [
             {"name": "EU-Hosting vertraglich zugesichert (ZDR)"},
             {"name": "Subprozessoren alle EU-only"},
             {"name": "Kostenbudget erfüllt"},
         ],
         "regeln": [
             {"id": "r1", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "j",
                                          "Subprozessoren alle EU-only": "j",
                                          "Kostenbudget erfüllt": "j"},
              "aktionen": ["EU-Region uneingeschränkt empfohlen (z.B. Frankfurt)"]},
             {"id": "r2", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "j",
                                          "Subprozessoren alle EU-only": "j",
                                          "Kostenbudget erfüllt": "n"},
              "aktionen": ["EU-Region mit Kosten-Freigabe des FinOps-Controllers"]},
             {"id": "r3", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "j",
                                          "Subprozessoren alle EU-only": "n",
                                          "Kostenbudget erfüllt": "j"},
              "aktionen": ["EU-Region nur nach Subprozessoren-Freigabe des DSB"]},
             {"id": "r4", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "j",
                                          "Subprozessoren alle EU-only": "n",
                                          "Kostenbudget erfüllt": "n"},
              "aktionen": ["EU-Region erst nach DSB- und FinOps-Freigabe"]},
             {"id": "r5", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "n",
                                          "Subprozessoren alle EU-only": "j",
                                          "Kostenbudget erfüllt": "j"},
              "aktionen": ["EU-Hosting vertraglich nachverhandeln — bis dahin On-Prem/Sovereign Cloud"]},
             {"id": "r6", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "n",
                                          "Subprozessoren alle EU-only": "j",
                                          "Kostenbudget erfüllt": "n"},
              "aktionen": ["On-Prem/Sovereign Cloud — Budget für EU-Vertrag prüfen"]},
             {"id": "r7", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "n",
                                          "Subprozessoren alle EU-only": "n",
                                          "Kostenbudget erfüllt": "j"},
              "aktionen": ["On-Prem/Sovereign Cloud + Subprozessoren-Audit"]},
             {"id": "r8", "bedingungen": {"EU-Hosting vertraglich zugesichert (ZDR)": "n",
                                          "Subprozessoren alle EU-only": "n",
                                          "Kostenbudget erfüllt": "n"},
              "aktionen": ["Kein Cloud-Betrieb — fachliche Alternative prüfen"]},
         ]}))

    # ---------- T4: TOGAF-Zielbild ----------
    nodes.append(node(
        t4, "Objective", "LAYER_1_EAM",
        "Vorlage: TOGAF-Zielbild Enterprise Architecture Management",
        f"root.{WS_SHORT}.Objective.{vid(t4).replace('-', '')}",
        "Referenz-Zielbaum für den EAM-Ausbau nach TOGAF: vier "
        "Business Capabilities mit Beispiel-Prozessen. Als Startpunkt für "
        "die unternehmenseigene Capability-Landkarte gedacht.",
        {"vorlage": True, "vorlage_kategorie": "TOGAF-Baum"}))
    for cap_id, cap_name, cap_beschr in [
        ("strategie", "Strategie & Governance",
         "Architektur-Governance: Standards, Boards, Lenkungskreise."),
        ("prozess", "Prozess-Exzellenz",
         "Prozesslandkarte, Standardisierung und Automatisierungsgrad."),
        ("technologie", "Technologie & Daten",
         "Technologie-Radar, Datenmodell-Governance, Integrationsarchitektur."),
        ("compliance", "Compliance & Risiko",
         "DSGVO, KRITIS, AI Act: Risikoregister, Audits, Nachweisführung."),
    ]:
        nodes.append(node(
            f"{t4}_bc_{cap_id}", "BusinessCapability", "LAYER_1_EAM",
            f"Capability: {cap_name}",
            f"root.{WS_SHORT}.Objective.{vid(t4).replace('-', '')}"
            f".BusinessCapability.{cap_id}",
            cap_beschr,
            {"vorlage": True, "vorlage_root": t4}))
    nodes.append(node(
        f"{t4}_p_review", "Process", "LAYER_1_EAM",
        "Prozess: Anwendungsportfolio-Review (quartalsweise)",
        f"root.{WS_SHORT}.Objective.{vid(t4).replace('-', '')}"
        f".BusinessCapability.strategie.Process.portfolio_review",
        "Quartalsweiser Review des Anwendungsportfolios: Lifecycle-Status, "
        "TCO, Risiken, Standardisierungskandidaten. Ergebnis = Board-Bericht.",
        {"vorlage": True, "vorlage_root": t4}))
    nodes.append(node(
        f"{t4}_p_board", "Process", "LAYER_1_EAM",
        "Prozess: Standardisierungs-Board (Technologie-Radar)",
        f"root.{WS_SHORT}.Objective.{vid(t4).replace('-', '')}"
        f".BusinessCapability.technologie.Process.standard_board",
        "Monatliches Board über Technology-Radar-Ein-/-Ausgaben: neue "
        "Stacks zulassen, veraltete auslaufen, Duplikate konsolidieren.",
        {"vorlage": True, "vorlage_root": t4}))

    # ---------- T5-T9: Anwendungs-Vorlagen aus TEST (t_710b0da8; anonymisiert) ----------
    t5 = "tpl_n8n_workflow"
    t6 = "tpl_restapi_postgres"
    t7 = "tpl_static_website"
    t8 = "tpl_julyve_website"
    t9 = "tpl_ai_studio_showcase"

    # 5/6/7: Single-Node-Vorlagen (Application, ACTIVE) — Export aus dem
    # Test-Workspace; Properties = Compliance-Flags der Quelle (ohne
    # _v008_template-Metadaten), keine Secrets/Endpunkte enthalten.
    nodes.append(node(
        t5, "Application", "LAYER_1_EAM",
        "n8n Workflow Vorlage",
        f"root.{WS_SHORT}.Application.{vid(t5).replace('-', '')}",
        "Automatisierungs-Vorlage: n8n-Workflow-Container mit Webhook-"
        "Entrypoint und Postgres-Backend.",
        {"vorlage": True, "vorlage_kategorie": "Workflow-Automatisierung",
         "has_rls": False, "has_sbom": True, "agent_type": "orchestrator",
         "has_audit_log": True, "has_agent_self": True, "has_encryption": False,
         "ai_act_category": "limited_risk", "compliance_floor": False,
         "secure_by_design": False, "agentic_by_design": True,
         "pii_classification": "none", "has_decision_tables": False,
         "human_approval_required": False},
        "ACTIVE"))
    nodes.append(node(
        t6, "Application", "LAYER_1_EAM",
        "REST-API + PostgreSQL Vorlage",
        f"root.{WS_SHORT}.Application.{vid(t6).replace('-', '')}",
        "Standard-Vorlage: FastAPI + PostgreSQL 17, Healthcheck, "
        "benannte Volumes, .env.example, kein latest-Tag.",
        {"vorlage": True, "vorlage_kategorie": "REST-API-Stack",
         "has_rls": True, "has_sbom": True, "has_audit_log": True,
         "has_agent_self": False, "has_encryption": True,
         "ai_act_category": "limited_risk", "application_type": "Referenz",
         "compliance_floor": True, "secure_by_design": True,
         "agentic_by_design": False, "pii_classification": "personal",
         "has_decision_tables": False, "business_criticality": "low",
         "human_approval_required": False},
        "ACTIVE"))
    nodes.append(node(
        t7, "Application", "LAYER_1_EAM",
        "Static Website Vorlage",
        f"root.{WS_SHORT}.Application.{vid(t7).replace('-', '')}",
        "Statische Website mit CDN-Kanten, Build-Pipeline und "
        "Health-Check-Deployment.",
        {"vorlage": True, "vorlage_kategorie": "Static Website",
         "has_rls": False, "has_sbom": False, "has_audit_log": False,
         "has_agent_self": False, "has_encryption": False,
         "ai_act_category": "minimal_risk", "compliance_floor": False,
         "secure_by_design": False, "agentic_by_design": False,
         "pii_classification": "none", "has_decision_tables": False,
         "human_approval_required": False},
        "ACTIVE"))

    # 8: Julyve-Website als anonymisierter Referenz-Deploy — nur die
    # fachlichen Knoten (Application + CMS-Interface). Entfernt: interne
    # Ports, Staging-Hostname, Cloudflare-Tunnel-Details; julyve.de
    # (oeffentliche Domain) bleibt genannt.
    nodes.append(node(
        t8, "Application", "LAYER_1_EAM",
        "Julyve Website (Referenz-Deploy, anonymisiert)",
        f"root.{WS_SHORT}.Application.{vid(t8).replace('-', '')}",
        "Referenz-Deploy einer Firmenwebsite: julyve.de (Next.js mit "
        "Headless-CMS). Anonymisiert — Ports, interne Hostnamen und "
        "Tunnel-Konfigurationen entfernt, fachliche Struktur unverändert.",
        {"vorlage": True, "vorlage_kategorie": "Referenz-Deploy (anonymisiert)",
         "anonymisiert": True,
         "has_rls": False, "has_sbom": True, "has_audit_log": True,
         "has_agent_self": False, "has_encryption": False,
         "ai_act_category": "limited_risk", "compliance_floor": True,
         "secure_by_design": True, "agentic_by_design": False,
         "pii_classification": "personal", "has_decision_tables": False,
         "human_approval_required": False},
        "ACTIVE"))
    nodes.append(node(
        f"{t8}_cms", "Interface", "LAYER_1_EAM",
        "Website → Directus CMS",
        f"root.{WS_SHORT}.Application.{vid(t8).replace('-', '')}"
        f".Interface.directus_cms",
        "Headless-CMS-Anbindung (Directus REST API) für Content-"
        "Delivery auf der Website.",
        {"vorlage": True, "vorlage_root": t8}))
    edges.append(edge(
        f"{t8}_e1", t8, f"{t8}_cms", "relApplicationToInterface"))

    # 9: AI-Studio-Showcase — verweist ausschließlich auf das öffentliche
    # GitHub-Repo (dodenhoj-create/ai-studio, JASL v1.0). Keine internen
    # Konzept-Details (Pricing, Roadmap, interne IPs).
    nodes.append(node(
        t9, "Application", "LAYER_1_EAM",
        "AI Studio — Enterprise AI Software Factory (Open Source)",
        f"root.{WS_SHORT}.Application.{vid(t9).replace('-', '')}",
        "Showcase-Referenz auf das öffentliche GitHub-Repo "
        "(dodenhoj-create/ai-studio, Lizenz JASL v1.0): Plattform für "
        "KI-gestützte Softwarefabrikation und Enterprise Architecture "
        "Management — Reverse Engineering, Konzept- und Code-Generierung "
        "über agent-native Schnittstellen, Multi-Tenant PostgreSQL mit "
        "Row-Level Security.",
        {"vorlage": True, "vorlage_kategorie": "Showcase (Open Source)",
         "github_url": "https://github.com/dodenhoj-create/ai-studio",
         "lizenz": "JASL v1.0"},
        "ACTIVE"))

    return nodes, edges


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="postgresdb_test",
                        help="Zieldatenbank (postgresdb_test|postgresdb_prod)")
    args = parser.parse_args()

    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        host = os.environ.get("POSTGRES_HOST", "postgres_db")
        pw = os.environ.get("POSTGRES_PASSWORD", "")
        dsn = f"postgresql://postgres:{pw}@{host}:5432/{args.db}"
    if args.db == "postgresdb_prod" and os.environ.get("KI_SEED_PROD") != "1":
        raise SystemExit("Prod-Seed braucht --db postgresdb_prod UND "
                         "KI_SEED_PROD=1 als explizite Bestätigung.")

    conn = await asyncpg.connect(dsn)
    # DB-/Rollen-Default des DSN kann z.B. 'julyve_wiki' sein — dann findet
    # der ltree-Cast den Typ nicht. search_path explizit (wie der App-Pool).
    await conn.execute("SET search_path TO public")
    try:
        # Registry prüfen: Public-Workspace + Owner vorhanden?
        ws = await conn.fetchrow(
            f'SELECT id::text, name, schema_name, owner_user_id::text '
            f'FROM {META_SCHEMA}.workspaces WHERE id=$1::uuid AND deleted_at IS NULL',
            uuid.UUID(PUBLIC_WS_ID))
        if ws is None:
            raise SystemExit("FEHLER: Public-Workspace ist nicht in der Registry "
                             "anglegt — erst Registry+Schema anlegen.")
        if str(ws["schema_name"] or "") != PUBLIC_SCHEMA:
            raise SystemExit(f"FEHLER: Registry zeigt auf Schema "
                             f"{ws['schema_name']!r}, erwartet {PUBLIC_SCHEMA!r}.")
        owner = ws["owner_user_id"]

        # Schema vorhanden?
        exists = await conn.fetchval(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name=$1",
            PUBLIC_SCHEMA)
        if not exists:
            raise SystemExit(f"FEHLER: Schema {PUBLIC_SCHEMA} existiert nicht.")

        nodes, edges = vorlagen()
        knoten_neu = kanten_neu = 0
        async with conn.transaction():
            for n in nodes:
                r = await conn.fetchval(
                    f'INSERT INTO "{PUBLIC_SCHEMA}".architecture_nodes '
                    f'(id, workspace_id, node_type, layer, name, description, '
                    f' hierarchy_path, status, properties, '
                    f' business_owner_id, it_owner_id, created_by, updated_by) '
                    f'VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, '
                    f' $7::ltree, $8, $9::jsonb, $10::uuid, $10::uuid, '
                    f' $10::uuid, $10::uuid) '
                    f'ON CONFLICT (workspace_id, id) DO NOTHING RETURNING id',
                    uuid.UUID(n["id"]), uuid.UUID(PUBLIC_WS_ID),
                    n["node_type"], n["layer"], n["name"],
                    n["beschreibung"], n["pfad"], n["status"],
                    json.dumps(n["props"]),
                    uuid.UUID(owner) if owner else None)
                if r is not None:
                    knoten_neu += 1
            for e in edges:
                try:
                    r = await conn.fetchval(
                        f'INSERT INTO "{PUBLIC_SCHEMA}".architecture_edges '
                        f'(id, workspace_id, source_id, target_id, '
                        f' source_type, target_type, edge_type, properties) '
                        f'SELECT $1::uuid, $2::uuid, $3::uuid, $4::uuid, '
                        f' n.node_type, m.node_type, $5, \'{{}}\'::jsonb '
                        f'FROM "{PUBLIC_SCHEMA}".architecture_nodes n, '
                        f'      "{PUBLIC_SCHEMA}".architecture_nodes m '
                        f'WHERE n.id=$3::uuid AND m.id=$4::uuid '
                        f'ON CONFLICT (workspace_id, id) DO NOTHING RETURNING id',
                        uuid.UUID(e["id"]), uuid.UUID(PUBLIC_WS_ID),
                        uuid.UUID(e["quelle"]), uuid.UUID(e["ziel"]),
                        e["edge_type"])
                    if r is not None:
                        kanten_neu += 1
                except asyncpg.UniqueViolationError:
                    pass  # uq_edge (workspace,source,target,edge_type) schon da

        gesamt = await conn.fetchval(
            f'SELECT count(*) FROM "{PUBLIC_SCHEMA}".architecture_nodes '
            f'WHERE deleted_at IS NULL')
        print(f"OK: {knoten_neu} Knoten neu, {kanten_neu} Kanten neu; "
              f"Public-Workspace enthält jetzt {gesamt} Knoten "
              f"(Owner={str(owner)[:8]}…).")
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
