# Changelog

Alle nennenswerten Änderungen an Julyve AI Studio werden in dieser Datei dokumentiert.

Das Format basiert auf [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
und dieses Projekt hält sich an [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

## [1.0.0] — 2026-11-30

### Hinzugefügt
- **v009 Pipeline** — KI-gestützte Code-Generierung: Idee → Konzept → Datenmodell → Entscheidungstabelle → Design → Modul → Code → Test → Deployment
- **EAM Inventory** — 24 Enterprise-Architecture-Knotentypen (Application, Interface, DataObject, ITComponent, etc.), Canvas + Diagram View
- **Compliance Dashboard** — Secure by Design mit 7 Säulen: PII-Verschlüsselung (AES-256-GCM + Blind Index), KMS mit Key-Rotation, Internal CA (mTLS), Audit-Log, SBOM (CycloneDX), AI-Act-Triage, Approval Gate (MFA)
- **IPD-Projektdemand-Workflow** — Parent-Child-Kanban-Modell mit Governance-Gates (Impact, HLD, Compliance, AI-Act, Board), Status-Machine (computed bottom-up + top-down override)
- **A2A Agent Mesh** — Agent-to-Agent Kommunikation via Hermes Sidecar, Tool-Ausführung (web_search, git, terminal, browser)
- **Kanban Board** — Task CRUD, Dependencies (BLOCKS), Pre-Flight Conflict Check
- **Rust PyO3 Extensions** — julyve_graph, julyve_mcp, julyve_pii, julyve_ltree für performance-kritische Pfade
- **Multi-Workspace** — Workspace-Isolation mit PostgreSQL Schemata, RBAC (Owner, Admin, Compliance Officer, Developer, Viewer)
- **Public Template Workspace** — Vorlagen klonbar in eigene Workspaces
- **LLM-Routing** — zentrale `llm_config.yaml` (OpenAI, Anthropic, Ollama, OpenRouter, custom)
- **Julyve AI Studio License (JASL) v1.0** — vertrauensbasiert, kostenlos für Privat/Bildung/Nonprofit, 0,5% IT OpEx für kommerzielle Nutzung

### Technologie-Stack
- **Backend:** Python, FastAPI, asyncpg, PostgreSQL 16, Redis 7
- **Frontend:** React, TypeScript, React Flow, AntV G6, AG Grid, Apache ECharts
- **LLM:** OpenAI / Anthropic / Ollama / OpenRouter (user-wählbar)
- **Deployment:** Docker / Docker Compose
- **Sidecar:** Hermes Agent (A2A-Protokoll)

### Sicherheit
- PII-Verschlüsselung: AES-256-GCM + HMAC-SHA256 Blind Index, Plaintext-Spalten gedroppt
- KMS: KEK-Rotation, Worker running, Versioning
- Internal CA: Python-basiert, 365-Tage-Rotation, mTLS für `/_agent/self` (fail-closed)
- Audit-Log: pseudonymisiert, workspace-scoped, immutable
- Compliance Pre-Check: PII-Klassifizierung, Secret-Detection
- AI-Act-Triage: Risikoklassifizierung (minimal/limited/high/unacceptable)
- SBOM: CycloneDX-Format pro App
- Approval Gate: MFA-TOTP mit Auto-Rollback

### Migrationen
- 0001–0018: Basis-Schema, EAM, Kanban, Deployment Instance, AI-Act-Felder
- 0019: Compliance Config Tabelle (`julyve_enterprise.compliance_config`)
- 0020: PII-Verschlüsselung (email_encrypted, email_bidx, name_encrypted)
- 0022: IPD-Projekt Knotentyp (`node_type='Projekt'`)
