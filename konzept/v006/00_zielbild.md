# Julyve v006 — Dokument 00: Zielbild & Vision

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [00_zielbild.md ← Sie befinden sich hier] · 01_eam_datenmodell · 02_ui_konzept · 03_ki_entwicklung · 04_multi_tenant · 05_bezahllmodell · 06_technologie_stack · 07_roadmap · 99_argon_review

---

## 1. Die Vision: Von der Dokumentation zur Ausführungsmaschine

Julyve transformiert Enterprise Architecture Management (EAM) von einer passiven Dokumentationsdisziplin in eine aktive, KI-gestützte Ausführungsmaschine. Als weltweit erste Plattform vereint Julyve **drei Ebenen in einem einzigen, transaktionalen PostgreSQL-Graphen**:

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ EBENE 0: INFRASTRUCTURE & FINOPS LAYER (1 Typ: RunEnvironment)                             │
│  • Azure | AWS | GCP | On-Premises (OEDIV) | Local Docker  ──► FinOps, Compliance, A2A-Node│
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ stellt Laufzeit, Netzwerk & Guardrails bereit        │ 4. Auto-Deploy
                     ▼                                                      │ (Hermes A2A)
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 1: EAM INVENTORY & GOVERNANCE LAYER (12 LeanIX-paritätische Typen)                   │
│  • Objective | ITArchitecture | BusinessCapability | Process | UserGroup | Project         │
│  • Application | Interface | DataObject | ITComponent | Provider | TechnicalStack          │
│  • Verbindliches 4-Säulen-Ownership (Business, Data, IT & AI Owner)                        │
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ 1. Board-Beschluss + Graph-RAG Kontext               │ 5. Auto-Sync
                     ▼    (Single Unified PostgreSQL Graph — ACID!)         │    & Drift-Check
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 2: TOGAF KI-ENTWICKLUNGS- & TRANSFORMATIONS-LAYER (10 Typen)                         │
│  • idee ──► attribut / konzept / design ──► prozess / entscheidungstabelle /               │
│    datenmodell / modul ──► code & test (inkl. 9-Phasen Legacy Reverse Engineering)         │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Der **Closed Loop** arbeitet vollständig deterministisch: Architektur-Board-Beschluss (Ebene 1) → KI-Generierung mit mathematischer $2^n$-Entscheidungstabellen-Verifikation (Ebene 2) → Deployment auf Run Environments (Ebene 0) → Auto-Sync und Drift-Check zurück ins Inventory (Ebene 1).

## 2. Enterprise-Positionierung: EAM-Plattform + KI-Entwicklung

Julyve ist **kein** LeanIX-Klon mit KI-Buzzword-Attachment, sondern eine Zweikern-Plattform:

- **EAM-System-of-Record mit 100 % SAP-LeanIX-Funktionsparität** (Detail siehe `02_ui_konzept.md`): Inventory, Dashboards, 28+ Reports, 28+ Diagramme, Governance-Tools. Ein Kunde, der von LeanIX migriert, verliert am ersten Tag nichts — die Informationsarchitektur, Filter-Facetten, Quality Seals und Tastaturkürzel verhalten sich exakt wie gewohnt.
- **KI-Software-Factory mit deterministischer Verifikation** (Detail siehe `03_ki_entwicklung.md`): Aus getroffenen Architekturentscheidungen heraus entwirft die Plattform neue Anwendungen, verifiziert die Geschäftslogik mathematisch über $2^n$-Entscheidungstabellen (0 LLM-Tokens), testet und deployt in die Zielumgebung.

Die Multi-Tenant-Architektur (`04_multi_tenant.md`) macht daraus eine **verkaufbare SaaS-Plattform**: Schema-pro-Tenant-Isolation, API-Keys für IDE-Integration (Cursor, VS Code, Claude Code) und ein zweistufiges RBAC-Modell, das Enterprise-Governance (Segregation of Duties nach IDW PS 330) nicht den vereinfachten Self-Service-UX-Zielen opfert.

## 3. Zielgruppe & Pilot: AHD

**Alliance Healthcare Deutschland (AHD) ist der Pilot-Kunde** und Referenz-Datensatz:

| Kontext-Fakt | Wert |
|---|---|
| AHD SAP LeanIX Sandbox | 4.375 Fact Sheets, 28+ Reports, 28+ Diagramme, 12 Inventory-Typen |
| Abteilungen | EAM-Organisation mit Chief Architect, Domain Architects, Security/Compliance, FinOps, Lead Developer, Application Owner, Stakeholder |
| Compliance-Rahmen | DSGVO (Art. 30 VVT), KRITIS (§ 8a BSIG), Pharma-GDP, SOX, EU AI Act ab August 2026, IDW PS 330 |
| Migrations-Ziel | Verlustfreier Import der 4.375 Fact Sheets und 28+ Diagramme per 1-Klick-LeanIX-Importer |

Neben AHD gilt **GEHE** (Konzernschwester, eigene UserGroup) als Pilot-Scope. Die AHD-Sandbox-Analyse ist der Urheber der ontologischen Vervollständigung auf 23 kanonische Typen (siehe `01_eam_datenmodell.md § 2`): Der 12. LeanIX-Typ **`Objective`** (*„Cloud-First 2027"*, *„Ablösung Legacy-WWS"*) wurde aus der Live-Analyse ergänzt — so wie `Tech Category` in LeanIX dem Julyve-Typ `TechnicalStack` und `IT-Architecture` dem Typ `ITArchitecture` entspricht.

Jenseits von AHD adressiert Julyve drei Segmente:

1. **Konzerne mit bestehendem LeanIX-EAM** (Migrations-Pfad, Free-Viewer-Hebel — siehe `05_bezahllmodell.md § 3`).
2. **Mittelstand ohne EAM-System** (Self-Registration mit Free-Tier-Soforteinstieg — siehe `04_multi_tenant.md § 5`, `05_bezahllmodell.md § 2`).
3. **Regulierte Branchen / Air-Gapped** — On-Prem vLLM-Endpunkt zur 100 %-In-House-Verarbeitung, DSGVO-Data-Residency per Region-Allowlist (siehe `03_ki_entwicklung.md § 5`, `04_multi_tenant.md § 6`).

## 4. User Journeys (4 Kernrollen)

Vier lückenlose End-to-End-Journeys mit exakten Screen-Wechseln, Shortcuts (`Ctrl+Shift+K`), API-Payloads und Systemreaktionen sind die **Klickpfad-Verifikation** des Konzepts. Vollständige Ausformulierung inkl. aller Dialoge: v005 § 5.1–5.4. Hier die Journey-Architektur:

### Journey 1 — Der EAM Architect (Thomas K., Senior Enterprise Architect AHD/GEHE)
`[1. Report: TIME Matrix] → [2. Diagram: Blast Radius] → [3. Board: ADR Draft & KI-Alternativen] → [4. Board Sign-Off & L2-Init]`

Ablöse eines Subsystems (*Phoenix Auftrags-Erfassung*): TIME-Report identifiziert (`Eliminate` + Obsolescence-Risk `Critical`), Blast-Radius über 454 Schnittstellen in ~18 ms via AntV-G6-WebGL (siehe `06_technologie_stack.md § 3`), ADR-Draft mit EA-Assistant-Alternativen (3 Optionen inkl. TCO), Board-Freigabe `BOARD_APPROVED_WITH_CONDITIONS` durch den `chief_architect`, transaktionale Erzeugung des Ebene-2-Baums mit Owner-Vererbung.

### Journey 2 — Der Developer (Lukas M., Lead Software Engineer)
`[1. Notification / IDE] → [2. Split-Screen KI-Studio] → [3. 2^n ET-Verifikation] → [4. Code-Gen, Pytest & Auto-Sync]`

Umsetzung des vom Board freigegebenen *Phoenix Order Service*: Split-Screen (siehe `02_ui_konzept.md § 6`) mit EAM-Guardrails links (erlaubter Stack, Schnittstellen-Verträge, KRITIS/GDPR-Auflagen) und React-Flow-Objektbaum rechts, KI-Verfeinerung ohne verbotene Bibliotheken (Graph-RAG-Kontext-Injection), $2^4 = 16$-Regeln-Entscheidungstabelle durch den deterministischen Validator in ~4 ms geprüft (0 LLM-Tokens), Code-Generierung mit 16 parametrisierten Pytest-Fällen (1 Test pro ET-Spalte), Drift-Check `PASSED`, A2A-Deployment, Closed-Loop: `Application` → `ACTIVE`, Board → `BOARD_VERIFIED`.

### Journey 3 — Der CIO / Executive (Dr. Stefan H., Konzern-CIO)
`[1. Executive Dashboard] → [2. TCO & FinOps Drilldown] → [3. AI Act & Risk Portfolio] → [4. Live Board Presentation]`

Login per Microsoft Entra ID (OIDC SSO — Pflicht im Enterprise-Tier, siehe `04_multi_tenant.md § 5.3`), Executive-Dashboard aus Materialized View `mv_workspace_executive_kpis` (Laden < 5 ms): Top-KPIs (aktive Applikationen, Quality-Seal-Quote, IT-Run-Rate, KI-Transformations-Velocity), FinOps-Treemap mit Time-Travel-Slider, AI-Act-Risiko-Query per `?`-Prompt in der Command Palette, Live-Präsentation ohne PowerPoint-Bruch.

### Journey 4 — Der Auditor / CISO / DPO (Sabine W., Internal Audit & Compliance)
`[1. Inventory Compliance Filter] → [2. Survey Campaign] → [3. Audit Trail & ET-Beweis] → [4. Signierter GRC-Export]`

Rolle `security_compliance_officer` — existiert nur im **zweistufigen RBAC** (siehe `04_multi_tenant.md § 2`), nicht in der gekürzten 3-Rollen-Membership-UX. Kombinierte Facettenfilter (`KRITIS = yes` ODER `GDPR = yes` ODER `AI != none` UND `Seal = broken`) reduzieren 4.375 → 11 kritische Apps in ~8 ms, Survey-Kampagne an Data-/AI-Owner, Audit-Dossier mit lückenlosem Revisions-Pfad, ET-Beweis und sha256-Hash der Test-Reports, 1-Klick-Export: VVT nach Art. 30 DSGVO, KRITIS-Register § 8a BSIG, EU-AI-Act-Hochrisiko-Register mit kryptografischem Zeitstempel und digitalen Owner-Signaturen.

## 5. Warum das ein Ganzes ist (Faden durch die Dokument-Sammlung)

| Ebene des Konzepts | Dokument |
|---|---|
| Was und für wen (Vision, Journeys) | 00_zielbild.md ← Sie sind hier |
| Datenkern (23 Typen, RLS, Ownership) | 01_eam_datenmodell.md |
| Bedienung (LeanIX-Parität, Search, Diff-Approval) | 02_ui_konzept.md |
| KI-Fabrik (Gateway, MCP, Zero-Trust-Gate) | 03_ki_entwicklung.md |
| Mandantentrennung und Plattformbetrieb | 04_multi_tenant.md |
| Monetarisierung (Tiers, Credits, BYOK) | 05_bezahllmodell.md |
| Infrastruktur (Deployment, Pooling, DSGVO-Betrieb) | 06_technologie_stack.md |
| Umsetzungsplan (Status + Backlog) | 07_roadmap.md |
| Externe Prüfung (Argon 8 Fixes + Status) | 99_argon_review.md |
| Kanban-Orchestrierung & Deployment Pipeline | 10_kanban_deployment_overall.md |

Jedes Dokument ist für sich verständlich; die Querverweise verankern jedes Detail in seinem Heimat-Dokument.

## 6. Strategieprinzipien: Kanban First & Rust First

Zwei Prinzipien sind ab v006 verbindlich für die gesamte Julyve/LeanAI-Entwicklung. Sie sind nicht dogmatisch, sondern leiten Architekturentscheidungen dort, wo sie messbaren Wert schaffen.

### 6.1 Kanban First

**Jede Mutation am System — Graph-Knoten, Code, Deployment, Review, Konfiguration — wird als Kanban-Auftrag kanalisiert.** Es gibt keinen direkten Schreibpfad in den Graphen außerhalb des Kanban-Task-Kontexts.

- **Koordination ohne Komplexität:** Eine einzige Koordinationsschicht (das Kanban) erkennt Konflikte bevor Arbeit beginnt (Pre-Flight Check via ltree-Berührungsmatrix). Keine verteilten Locks, keine Review-States auf Graph-Knoten.
- **Vollständige Auditierbarkeit:** Jede Änderung hat einen Task-Ursprung mit Autor, Reviewer, Zeitstempel und Abhängigkeiten. Revisionssicherheit (IDW PS 330, SOX, EU AI Act) ist strukturell eingebaut.
- **KI-native Orchestrierung:** Der Sidecar ist ein First-Class-Akteur im Kanban. KI erstellt und schließt Tasks — immer innerhalb der gleichen Governance-Gates wie menschliche Entwickler.
- **Pipeline = Task-Kette:** CI/CD ist kein separates Subsystem. Build, Promote, Approve und Rollback sind spezialisierte Task-Typen mit typisierten Dependencies.

**Grenzen:** Read-Only-Queries, automatische Lifecycle-Trigger und System-Administration laufen ohne Task.

### 6.2 Rust First (wo es Sinn macht)

**Performance-kritische Pfade und sicherheitsrelevante Komponenten werden in Rust (PyO3) implementiert.** Business-Logik, API-Routing und UI bleiben in Python/TypeScript.

- **Bereits implementiert:** julyve_graph (Blast-Radius BFS, 42-93x faster), julyve_mcp (MCP Server + Zero-Trust Gate), julyve_pii (PII-Scrubber), julyve_ltree (ltree-Traversierung bei 10k+ Knoten).
- **Geplant:** Kanban Pre-Flight Conflict Checker, Deployment Pipeline Validator, Audit-Trail Hash Chain.
- **Entscheidungsregel:** Rust nur dort, wo messbarer Performance- oder Sicherheitsgewinn entsteht — nicht "weil es cool ist".

Detaillierte Ausführung: `10_kanban_deployment_overall.md § 4.3`.

---

**Weiter:** `01_eam_datenmodell.md` — die 23 Typen, das Unified PostgreSQL Graph Schema und das 4-Säulen-Ownership-Modell.
