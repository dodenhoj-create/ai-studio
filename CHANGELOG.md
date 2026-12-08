# Changelog

Alle nennenswerten Änderungen an Julyve AI Studio werden in dieser Datei dokumentiert.

Das Format basiert auf [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
und dieses Projekt hält sich an [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

### Hinzugefügt
- **PQC: Quantensichere Verschlüsselung implementiert** (konzept/v009/15, v1.0, Gemini-validiert) — Proof-of-Concept im Test-Backend:
  - `pqc-py` als Dependency (Rust/maturin; ML-KEM-768 = FIPS 203, ML-DSA-65 = FIPS 204) + gcc im Dockerfile
  - Backend-Modul `pqc.py`: Algorithmus-Adapter (ES256, ML-DSA-65, ML-KEM-768, HKDF-SHA256, AES-256-GCM), Key-Persistenz KEK-versiegelt unter `/app/data/kms/pqc/` (O_EXCL-Prozesssperre + atomare Writes, Multi-Worker-sicher)
  - Hybrid-JWT (konzept §6.3): Composite-Signatur **ES256 (64 B) + ML-DSA-65 (3309 B)**, alg-Header `ES256+ML-DSA-65`; Verifikation verlangt **beide** Signaturen (Tamper/Expiry fail-closed); Legacy-HS256-Tokens bleiben bis Ablauf gültig (Gradual Transition); Abschalter `KI_PQC_JWT=0`; HS256-Fallback bei PQC-Init-Fehler
  - KMS hybrider Key-Exchange (konzept §6.2): `QuantumSafeKMSClient` (X25519 + ML-KEM-768, HKDF-Context-Binding, AES-256-GCM-Wrap), KMS-seitige Decapsulation statischer KEK-versiegelter Keys, `pqc_kms_*`-API (Public Keys, Recover, Wrap, Status)
  - Neuer Endpoint `GET /api/pqc/status` (JWT + KMS-Status, ohne Key-Material)
- **Website: Quantum-Ready by Design** (julyve.de):
  - Neue Unterseite `/quantum-ready` (NIST FIPS 203/204/205 erklärt auf Business-Level, hybride Übergangsstrategie Phase 1/2, Trust-Badge, FAQ mit FAQPage-JSON-LD)
  - Trust-Badge-Komponente `QuantumBadge` (Hero- + Chip-Variante), kompakte PQC-Karte auf der Startseite, Footer-Link "Quantum-Ready"
  - SEO: `keywords`-Prop in Seo.tsx (u. a. "quantensichere verschluesselung", "post-quantum cryptography"), Sitemap-Eintrag `/quantum-ready`
- **Konzept-Kreislauf** — renderung.md + source_files + Quelldatei-Links im Links-Tab + Pipeline-Hook (Backend schreibt Konzept-Markdown selbst)
- **Health-Status im Landscape Explorer** — grün/gelb/rot/grau Statusanzeige je Application
- **Schrittweiser Zurück-Button** — Details → Baum → Liste (Navigation-Trail)

### Geändert
- **TopNav-Umstrukturierung** — Reports/Diagrams unter More zusammengefasst; Landscape/Prozesse in die Hauptnav
- **Kompakte User/Workspace-Anzeige** — Avatar statt voller Name in der Topbar
- **"Alles aufklappen"** — schließt Entwicklungsideen bewusst aus
- **Quelldatei-Links** — von separater Box in den Links-Tab verschoben

### Daten/Inhalt
- **10 neue Projekte + 29 Pipeline-Objekte** im Test-Workspace angelegt
- **13 RE:AVS-Konzepte** nachgetragen

### Deployment
- **Test-Rebuild** — aistudio-test mit PQC-Backend neu gebaut (pqc-py im Image)
- **Website-Deploy** — julyve-web (:3000) + julyve-web-staging (:3003) mit /quantum-ready neu gebaut
- **Prod-Sync** — alle Änderungen (UI-Features dieser Session)

## [1.1.0] — 2026-12-02

### Hinzugefügt
- **Julyve IDM** — Zentraler Identity Provider mit OIDC, RBAC, JML (Joiner-Mover-Leaver), PII-Verschluesselung, Token-Revocation via Redis
- **SSO (Single Sign-On)** — Ein Login fuer Website + AI Studio (kein doppeltes Login mehr)
- **OIDC Provider** — Discovery, JWKS (RS256), Token-Issuance, UserInfo, Authorization Flow
- **Prod-IDM** — Zweite IDM-Instanz auf Port 8091 fuer Produktiv-Services
- **Test-IDM** — Erste IDM-Instanz auf Port 8090 fuer Test-Services
- **JML Multi-Service Hooks** — Join/Move/Leave triggert Service-Hooks (AI Studio, Website, Wiki)
- **RBAC Mandatory Bearer** — POST/PUT/DELETE verlangen zwingend Bearer-Token
- **Token-Revocation** — JML Leave widerruft Access + Refresh Tokens sofort (Redis JTI)
- **Umlaut-Fix** — E-Mail-Header jetzt RFC 2047-kodiert (=?utf-8?B?...?=)
- **IPD-Projektdemand-Workflow** — Parent-Child-Kanban mit Governance-Gates, Status-Machine (computed/overridden)
- **GitHub Repo** — Public auf github.com/dodenhoj-create/ai-studio, JASL v1.0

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
