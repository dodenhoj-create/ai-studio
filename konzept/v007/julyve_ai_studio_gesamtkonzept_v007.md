# Julyve & AI Studio — Konsolidierte Master-Architekturspezifikation (v007)

**Status:** Verbindliche Master-Spezifikation (Single Source of Truth)  
**Version:** v007 (ersetzt und vereint die Dokumente `00` bis `12` sowie `99_argon_review` aus v006)  
**Datum:** 12.11.2026  
**Autoren:** Julian Dodenhoff + Hermes Agent + Gemini Argon Architecture Review  
**Domains:**  
- **Dachmarke & Marketing-Portal:** `https://julyve.de` (Staging: `https://test.julyve.de`)  
- **Produktiv-Plattform (Julyve AI Studio):** `https://aistudio.julyve.de`  
- **Test- & QA-Plattform (Julyve AI Studio Test):** `https://aistudio-test.julyve.de`

---

## Inhaltsverzeichnis

1. **Kapitel 00 — Zielbild, Vision & Strategieprinzipien (Kanban First & Rust First)**
2. **Kapitel 01 — Kanonisches 3-Ebenen-Datenmodell (24 Typen), RLS & 4-Säulen-Ownership**
3. **Kapitel 02 — UI-Konzept: 100 % SAP-LeanIX-Parität, Global Search & Split-Screen-Bridge**
4. **Kapitel 03 — KI-Software-Factory (Ebene 2), Deterministischer $2^n$-ET-Validator, Sovereign AI Gateway & MCP**
5. **Kapitel 04 — Multi-Tenant-Architektur (Schema-pro-Tenant), Zweistufiges RBAC & API-Keys**
6. **Kapitel 05 — Bezahlmodell, Free-Viewer-Hebel, Micro-Cent-Credit-Ledger & BYOK**
7. **Kapitel 06 — High-Scale Technologie-Stack, PgBouncer (`SET LOCAL`), Redis-Split & DSGVO-Betrieb**
8. **Kapitel 07 — Kanban-Orchestrierte Entwicklung, Pre-Flight Conflict Check & Deployment Pipeline (`DeploymentInstance`)**
9. **Kapitel 08 — Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5) & EU-AI-Act-Triage**
10. **Kapitel 09 — Autonomes Zero-Token E2E-Testsystem (Ephemeral Schema Cloning & Sidecar-Auditor)**
11. **Kapitel 10 — Umsetzungsstand, Harmonisierungs-Protokoll (v006 → v007) & Roadmap**

---

## Kapitel 00: Zielbild, Vision & Strategieprinzipien

### 0.1 Die Vision: Von der Dokumentation zur Ausführungsmaschine

**Julyve AI Studio** (`https://aistudio.julyve.de`) transformiert Enterprise Architecture Management (EAM) von einer passiven Dokumentationsdisziplin in eine aktive, KI-gestützte Ausführungsmaschine. Als weltweit erste Plattform vereint Julyve **drei Ebenen mit 24 kanonischen Knoten-Typen in einem einzigen, transaktionalen PostgreSQL-17-Graphen**:

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ EBENE 0: RUNTIME, INFRASTRUCTURE & FINOPS LAYER (2 Typen: RunEnvironment, DeploymentInst.) │
│  • Azure | AWS | GCP | On-Premises (OEDIV) | Local Docker  ──► FinOps, SBOM, Drift, A2A    │
│  • Physischer Drill-Down via ltree: RunEnvironment ──► DeploymentInstance (v1.2.0, PROD)   │
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ stellt Laufzeit, Netzwerk & Guardrails bereit        │ 4. Auto-Deploy
                     ▼                                                      │ (Kanban + A2A)
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 1: EAM INVENTORY & GOVERNANCE LAYER (12 SAP-LeanIX-paritätische Typen)               │
│  • Objective | ITArchitecture | BusinessCapability | Process | UserGroup | Project         │
│  • Application | Interface | DataObject | ITComponent | Provider | TechnicalStack          │
│  • Verbindliches 4-Säulen-Ownership (Business, Data, IT & AI Owner) + Quality Seal Gate    │
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ 1. Board-Beschluss + Graph-RAG Kontext               │ 5. Closed-Loop
                     ▼    (Single Unified PostgreSQL Graph — ACID!)         │    & Drift-Check
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 2: TOGAF KI-ENTWICKLUNGS- & TRANSFORMATIONS-LAYER (10 Typen)                         │
│  • idee ──► attribut / konzept / design ──► prozess / entscheidungstabelle /               │
│    datenmodell / modul ──► code & test (inkl. 9-Phasen Legacy Reverse Engineering)         │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Der **Closed Loop** arbeitet vollständig deterministisch:
1. **Architektur-Board-Beschluss (Ebene 1):** Identifikation einer Lücke oder Legacy-Ablösung (z. B. im TIME-Report), Blast-Radius-Analyse und Freigabe (`BOARD_APPROVED_WITH_CONDITIONS`).
2. **KI-Generierung & Mathematische Verifikation (Ebene 2):** Aufbau des TOGAF-Objektbaums unter strikten Ebene-1-Guardrails (Graph-RAG), deterministische $2^n$-Entscheidungstabellen-Prüfung (0 LLM-Tokens) und automatische Ableitung parametrisierter Pytest-Suites (1 Regel = 1 Testfall).
3. **Kanban-Orchestrierte Pipeline & Runtime-Rollout (Ebene 0):** Build einmalig (`ARTIFACT_BUILT` inkl. CycloneDX-SBOM), stufenweise Promotion (`DEV` → `TEST` → `STAGING` → `PROD`) als `DeploymentInstance` unter Durchsetzung des 4-Augen-Prinzips (Segregation of Duties nach IDW PS 330).
4. **Closed-Loop-Rückkopplung (Ebene 0 → Ebene 1 & 2):** Erreicht eine `DeploymentInstance` auf einer `PROD`-`RunEnvironment` den Status `ACTIVE` (`RUNNING`), setzt ein PostgreSQL-Trigger die Vorgänger-Instanz auf `END_OF_LIFE`, den `code`-Knoten auf `DEPLOYED_PRODUCTION`, die logische `Application` auf `ACTIVE` und das Board-Ticket auf `BOARD_VERIFIED`.

### 0.2 Markenkern & Namenskonvention (v007 Standard)

Um Markenrechtskonflikte im deutschen Softwaremarkt (Nizza-Klasse 9) auszuschließen und die Dachmarke zu stärken, gilt ab v007 verbindlich:
- **Unternehmens- & Dachmarke:** **Julyve — Architekturbüro für KI** (`https://julyve.de`)
- **Plattform- & Produktname:** **Julyve AI Studio** (kurz: **AI Studio**)
- **Produktiv-Instanz:** `https://aistudio.julyve.de` (interner Container: `aistudio-prod:8080`)
- **Test- & Staging-Instanz:** `https://aistudio-test.julyve.de` (interner Container: `aistudio-test:8081`)
- *(Hinweis: Der frühere Arbeitstitel „LeanAI“ sowie die Subdomain `ki-entwicklung.julyve.de` werden vollständig durch `AI Studio` bzw. `aistudio.julyve.de` abgelöst; bestehende Aufrufe auf `ki-entwicklung.julyve.de` leiten per HTTP 301 permanent auf `aistudio.julyve.de` weiter.)*

### 0.3 Zielgruppe & Referenz-Pilot (AHD / GEHE)

**Alliance Healthcare Deutschland (AHD)** und **GEHE** bilden den Referenz- und Pilot-Maßstab:
- **Bestands-Volumen (Test-/Referenz-Cluster):** Bis zu **14.463 reale Architektur-Knoten** (354 Applications, 13.203 IT-Components, 501 Interfaces, 107 Business Capabilities, 89 Data Objects, 57 Run Environments), 28+ Enterprise-Reports und 28+ Architektur-Diagramme.
- **Compliance-Rahmen:** DSGVO (Art. 30 VVT), KRITIS (§ 8a BSIG), Pharma-GDP, SOX, EU AI Act sowie IDW PS 330.
- **Drei Zielsegmente im Vertrieb:**
  1. **Konzerne mit bestehendem SAP LeanIX** (1-Klick-Migrationspfad, identische UX, drastischer TCO-Vorteil + integrierte KI-Software-Factory).
  2. **Mittelstand ohne EAM-System** (Self-Registration ohne Kreditkarten-Schranke, `LIGHT`-Governance-Profil für schnelle Ergebnisse).
  3. **Regulierte Branchen / Air-Gapped** (Sovereign AI Gateway mit Mistral EU als Default, BYOK für Azure/AWS EU oder 100 % In-House On-Prem vLLM).

### 0.4 Die zwei verbindlichen Strategieprinzipien: Kanban First & Rust First

#### Prinzip 1: Kanban First
**Jede schreibende Mutation am System — ob Graph-Knoten, KI-Verfeinerung, Zero-Trust-Änderungsvorschlag, Code-Review, Build, Stage-Promotion oder Rollback — wird zwingend als Kanban-Auftrag (`kanban_tasks`) kanalisiert.**
- **Der Graph ist Zustand, das Kanban ist Bewegung:** `architecture_nodes` und `architecture_edges` bleiben frei von flüchtigen Lock-, Workflow- oder Pipeline-Zuständen.
- **Pre-Flight Conflict Detection statt Merge-Hölle:** Konflikte werden nicht erst beim Speichern (HTTP 409) entdeckt, sondern bereits beim Anlegen eines Tasks über die `ltree`-Berührungsmatrix (`task_touched_nodes`) erkannt und verhindert.
- **Pipeline = Task-Kette:** CI/CD ist kein separates Subsystem; Build, Promote, Approval-Gate und Rollback sind verkettete Kanban-Tasks (`task_dependencies`).

#### Prinzip 2: Rust First (wo es messbar zählt)
**Performance-kritische Algorithmen und sicherheitsrelevante Kernkomponenten werden als native Rust-Extensions (PyO3) implementiert**, während API-Routing, Orchestrierung und UI produktiv in Python (FastAPI) und TypeScript (React) verbleiben:
- `julyve_graph` — Blast-Radius-BFS über zehntausende Kanten ($42\text{--}93\times$ schneller als Python).
- `julyve_ltree` — Subtree-, Ancestor- und LCA-Traversierung für $>10.000$ Knoten.
- `julyve_mcp` — Stateless Streamable-HTTP MCP-Server inkl. Zero-Trust-Mutation-Gate.
- `julyve_pii` — Reversibler In-Memory PII-Scrubber & Secret-Redactor im Sovereign AI Gateway.
- `julyve_kanban_conflict` *(ab v007)* — Sub-5ms Pre-Flight-Overlap-Berechnung auf der Berührungsmatrix sowie SHA-256-Hash-Verkettung (`audit_signature`).

---

## Kapitel 01: Kanonisches 3-Ebenen-Datenmodell (24 Typen), RLS & 4-Säulen-Ownership

### 1.1 Unified PostgreSQL 17 Graph Schema (24 Knoten-Typen)

Alle **24 Knoten-Typen** über Ebene 0, 1 und 2 leben in der Tabelle `architecture_nodes` sowie der Kantentabelle `architecture_edges` des jeweiligen Tenant-Schemas (`julyve_ws_{uuid_short}`). Jede Mutation inkrementiert `rev` (Optimistic Concurrency Control) und schreibt einen RFC-6902-JSON-Diff in `architecture_node_revisions`.

| Ebene | Layer-Konstante | Anzahl | Kanonische `node_type`-Werte |
|---|---|---|---|
| **Ebene 0** | `LAYER_0_INFRA` | **2** | `RunEnvironment`, `DeploymentInstance` |
| **Ebene 1** | `LAYER_1_EAM` | **12** | `Objective`, `ITArchitecture`, `BusinessCapability`, `Process`, `UserGroup`, `Project`, `Application`, `Interface`, `DataObject`, `ITComponent`, `Provider`, `TechnicalStack` *(UI-Alias: Tech Category)* |
| **Ebene 2** | `LAYER_2_EXECUTION` | **10** | `idee`, `attribut`, `konzept`, `design`, `prozess` *(Micro-Workflow)*, `entscheidungstabelle`, `datenmodell`, `modul`, `code`, `test` |

```sql
-- Verbindlicher DB-Constraint auf architecture_nodes (alle 24 Typen):
ALTER TABLE architecture_nodes ADD CONSTRAINT chk_layer_type_consistency CHECK (
    (layer = 'LAYER_0_INFRA' AND node_type IN (
        'RunEnvironment', 'DeploymentInstance'
    )) OR
    (layer = 'LAYER_1_EAM' AND node_type IN (
        'Objective', 'ITArchitecture', 'BusinessCapability', 'Process',
        'UserGroup', 'Project', 'Application', 'Interface',
        'DataObject', 'ITComponent', 'Provider', 'TechnicalStack'
    )) OR
    (layer = 'LAYER_2_EXECUTION' AND node_type IN (
        'idee', 'attribut', 'konzept', 'design', 'prozess',
        'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test'
    ))
);
```

### 1.2 Sub-Millisekunden-Hierarchien via `ltree`

Alle drei Ebenen nutzen die PostgreSQL-Extension `ltree` (`hierarchy_path` mit GiST-Index):
- **Ebene 0 (Physischer Infrastruktur-Baum):** `root.<ws>.RunEnvironment.<env_uuid>.DeploymentInstance.<deploy_uuid>` — erlaubt den sofortigen Infrastruktur-Drill-Down (*Rechenzentrum → Laufende Releases*).
- **Ebene 1 (Fachliche & Applikations-Hierarchien):** z. B. `BusinessCapability` (`L1.L2.L3.L4.L5`) oder `root.<ws>.Application.<app_uuid>`.
- **Ebene 2 (TOGAF-Entwicklungsbaum):** hängt im `ltree` direkt unter der zugehörigen `Application` bzw. Wurzel-`idee` (`WHERE hierarchy_path <@ 'root.ws.idee_uuid'` liefert den gesamten Teilbaum in $< 1{,}5\text{ ms}$ ohne rekursive CTE).

### 1.3 Polymorpher 4-Klassen-Lifecycle

| Lifecycle-Klasse | Zugeordnete Knoten-Typen | Erlaubte Status-Übergänge (`lifecycle_status`) |
|---|---|---|
| **Klasse A — Temporal Asset** | `RunEnvironment`, `DeploymentInstance`, `Application`, `ITComponent`, `Interface`, `TechnicalStack`, `Provider`, `DataObject` | `PLAN` → `PHASE_IN` → `ACTIVE` → `PHASE_OUT` → `END_OF_LIFE` |
| **Klasse B — Structural** | `Objective`, `BusinessCapability`, `Process`, `UserGroup` | `PLAN` → `ACTIVE` → `PHASE_OUT` → `END_OF_LIFE` |
| **Klasse C — Governance & Board** | `ITArchitecture`, `Project` | `BOARD_DRAFT` → `BOARD_PRESENTATION` → `BOARD_APPROVED` / `BOARD_APPROVED_WITH_CONDITIONS` / `BOARD_REJECTED` → `BOARD_IMPLEMENTED` → `BOARD_VERIFIED` |
| **Klasse D — TOGAF Engineering** | Alle 10 Ebene-2-Typen (`idee` .. `test`) | `PLAN` → `AI_GENERATING` → `AI_REFINED` → `ET_VALIDATED` → `TEST_PASSED` / `TEST_FAILED` → **`ARTIFACT_BUILT`** → `DEPLOYED_PRODUCTION` |

### 1.4 Das 4-Säulen-Ownership-Modell & Quality-Seal-Gate

Anstelle unverbindlicher Beobachter-Listen erzwingt Julyve AI Studio vier typisierte Verantwortungs-Säulen (Single-Point-of-Accountability nach IDW PS 330 und Art. 26 EU AI Act):

| Säule | Spalte auf `architecture_nodes` | Kern-Verantwortung & Feld-Hoheit | Pflicht für Quality Seal `APPROVED` |
|---|---|---|---|
| **1. 👑 Business Owner (BO)** | `business_owner_id` | Business Case, Fachlichkeit, OpEx/CapEx, Abnahme `idee`/`konzept` | Pflicht bei `Objective`, `BusinessCapability`, `Process`, `Project`, `Application`, `idee` |
| **2. 🛡️ Data Owner (DO)** | `data_owner_id` | Datenklassifizierung, DSGVO/VVT (Art. 30), Löschkonzept, Abnahme `datenmodell` | Pflicht bei `DataObject` sowie bei jeder `Application`/jedem `Interface` mit Personenbezug (`gdpr`, `soxRelevant`, `gdpRelevant`) |
| **3. ⚙️ IT Owner (IO)** | `it_owner_id` | Technischer Betrieb, RTO/RPO, KRITIS, Patching/SBOM, Abnahme `design`/`modul`/`code`/`test` & `DeploymentInstance` | Pflicht bei `RunEnvironment`, `DeploymentInstance`, `ITArchitecture`, `Application`, `Interface`, `ITComponent`, `TechnicalStack`, `Provider` + L2-Code |
| **4. 🤖 AI Owner (AO)** | `ai_owner_id` | EU-AI-Act-Risikoklasse (`ai_act_meta`), Modell-Freigabe, Pflicht-Entscheidungstabellen | **Conditional Mandatory:** Pflicht sobald `ai_act_meta->>'is_ai_system' = 'true'`, `lxAiUsage != 'none'`, `category == 'aiModel'` oder ein aktiver L2-Baum existiert |

Der Trigger `trg_validate_owners_before_seal_approval` verhindert das Setzen von `quality_seal_state = 'APPROVED'`, solange eine für den Knoten verpflichtende Säule unbesetzt ist. Fällt ein Pflicht-Owner nachträglich weg, bricht das Siegel (`BROKEN`).

### 1.5 Defense-in-Depth Security & Transaktionslokaler RLS-Kontext

1. **Row-Level Security (`FORCE ROW LEVEL SECURITY`) mit `workspace_id`-Check:** Auch wenn jeder Mandant ein eigenes Schema `julyve_ws_{uuid_short}` besitzt, behält jede Tabelle die Spalte `workspace_id` und prüft in der RLS-Policy zwingend `workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid`. Selbst bei einem fehlerhaft gesetzten `search_path` ist ein Cross-Tenant-Zugriff im Datenbank-Kernel unmöglich.
2. **Transaktionslokale Initialisierung (`init_request_context`):** Zu Beginn jeder Datenbank-Transaktion ruft FastAPI als erstes Statement `SELECT julyve_enterprise.init_request_context(p_schema_name, p_workspace_id, p_user_id, p_eam_role, p_is_agent)` auf. Diese Funktion setzt den `search_path` sowie alle RLS-Variablen ausschließlich über `set_config(..., is_local => true)` (`SET LOCAL`). Bei `COMMIT` oder `ROLLBACK` setzt PostgreSQL sämtliche Einstellungen automatisch zurück — volle Kompatibilität mit **PgBouncer im `transaction`-Modus**.

---

## Kapitel 02: UI-Konzept — 100 % SAP-LeanIX-Parität, Global Search & Split-Screen-Bridge

### 2.1 Globale Top-Navigationsleiste (`https://aistudio.julyve.de`)

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [J] JULYVE AI STUDIO   Dashboards | Inventory | Reports | Diagrams | ⚡ AI Studio & Board | More ▾   🔍 [Suchen...   ] │
│ Workspace: AHD / GEHE Prod (/w/ahd-prod) ▾                       [✨ EA & AI Assistant] [🔔 4] [✅ Seal: 68%] [👤 JD] │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **URL-verankerter Workspace-Kontext (`/w/{workspace_slug}/...`):** Der aktive Mandant ist strikt in der URL kodiert (niemals nur im `localStorage`), sodass ein Architekt oder Berater problemlos mehrere Workspaces parallel in verschiedenen Browser-Tabs bearbeiten kann.
- **Immer sichtbare Global Search Bar (Type-ahead) + Command Palette (`Ctrl+Shift+K`):**
  - *Global Search Bar:* Ab 2 Zeichen debounced (~150 ms) über `/api/v1/search?q=...` mit 24-Typen-Icons und hierarchischen `ltree`-Breadcrumbs unter jedem Treffer.
  - *Command Palette (`Ctrl+Shift+K`):* Für Power-User mit Quick-Actions (`> new app`, `> blast radius SAP FICO`) und direktem KI-Prompting per `?`-Präfix.

### 2.2 Die 6 Hauptbereiche im Überblick

1. **`Dashboards` (`/w/{slug}/dashboards`):** 12-Spalten-Bento-Grid mit Apache ECharts 5.5, 5 vordefinierten Cockpits (*AHD Executive*, *GEHE Application & Dataflow*, *CIO FinOps & RunEnv*, *EU AI Act & GRC Compliance*, *Architecture Board & AI Delivery*) und Actionable Empty States (Details in Kapitel 08).
2. **`Inventory` (`/w/{slug}/inventory`):** Hochperformante **AG Grid v32** Tabelle mit Server-Side Row Model, Live-Facetten-Sidebar (inkl. Layer-Switch L0 / L1 / L2), 4-Owner-Spalte, `Set Your Role`-Popover, `Data Quality Insights`-Drawer und direkter Brücke `🔗 L2-App / ➕ Init KI-Spec`.
3. **`Reports` (`/w/{slug}/reports`):** Alle **28+ LeanIX-paritätischen Enterprise-Reports** auf Basis von Apache ECharts 5.5 (TIME-Portfolio, Capability Maps, Technology Radar, Interface Circle Map, TCO, Lifecycle & Obsolescence).
4. **`Diagrams` (`/w/{slug}/diagrams`):** 5 Diagramm-Modi (*Data Flow*, *Free Draw*, *Lucidchart Integration*, *HLD*, *HLD Phoenix As-Is/To-Be*) über `<JulyveUnifiedCanvas />` (AntV G6 v5 WebGL für große Graphen mit $>10.000$ Knoten; React Flow v12 für interaktive HLD- und TOGAF-Bäume).
5. **`⚡ AI Studio & Board` (`/w/{slug}/studio` & `/board`):** Architecture Board, Kanban-Orchestrator, Split-Screen-Bridge (links EAM-Guardrails aus Ebene 1, rechts TOGAF-Entwicklungsbaum aus Ebene 2), $2^n$-Entscheidungstabellen-Editor, 9-Phasen-Reverse-Engineering-Wizard und Pipeline-Monitor.
6. **`More ▾`:** *To-Dos & Action Items*, *Surveys*, *Presentations*, *Architecture Decisions (ADR)*, *SBOM Explorer (CycloneDX)*, *Reference Catalog*, *Portals*, *Projekt-Forum (`#forum`)* sowie *Extension Hub & MCP Registry*.

### 2.3 Zwei kritische Governance-Dialoge im UI

1. **Side-by-Side Diff-Approval-Dialog (für `PROPOSED_CHANGE`- und `CODE_REVIEW`-Tasks):**
   - Zeigt links den aktuell genehmigten Stand (`APPROVED`, `rev N`) und rechts den Änderungsvorschlag des KI-Agenten oder Entwicklers mit feldweiser Diff-Markierung, Agenten-/PAT-Herkunft und Begründung.
   - Aktionen für den zuständigen Säulen-Owner (BO/DO/IO/AO): `[✅ Approve]`, `[✏️ Edit & Approve]`, `[❌ Reject]`.
2. **Erzwungener Ownership-Handover-Dialog beim Entfernen von Mitgliedern:**
   - Bevor ein Mitglied aus einem Workspace entfernt werden kann, prüft das Backend `node_ownership_assignments`. Hält die Person aktive Owner-Rollen, erzwingt ein Modal die atomare Übergabe an einen Nachfolger oder die hinterlegten Stellvertreter (`deputy_user_id`), damit keine führerlosen Applikationen oder ungewollten Seal-Brüche entstehen.

---

## Kapitel 03: KI-Software-Factory (Ebene 2), Deterministischer $2^n$-ET-Validator & Sovereign AI Gateway

### 3.1 Die 10 TOGAF-Objekt-Typen & Harmonisierte Beziehungsmatrix

Auf Ebene 2 (`LAYER_2_EXECUTION`) wird Software von der Vision bis zum Container-Image in drei TOGAF-Domänen dekomponiert:
- **Business Architecture:** `idee` (Wurzel), `konzept` (fachlich, technikfrei), `design` (technische Architektur & Stack-Varianten).
- **Information Systems Architecture:** `prozess` (Geschäftsprozess bis max. `prozess_ebene = 4` — Mensch-zu-Maschine-Hand-over), `entscheidungstabelle` (Governance Policy), `datenmodell` (Entitäten & Relationen), `modul` (API- & Service-Einheit).
- **Technology Architecture:** `attribut` (qualitative/quantitative Constraints mit vertikaler Transformation), `code` (Quellcode & Docker-Artefakte auf Disk), `test` (automatisch abgeleitete Testfälle).

| Eltern \ Kind | `idee` | `attribut` | `konzept` | `design` | `prozess` | `entsch.` | `datenm.` | `modul` | `code` | `test` |
|---|---|---|---|---|---|---|---|---|---|---|
| **`idee`** | X | **OK** | **OK** | **OK** | **OK** | X | X | **OK\*** | X | X |
| **`attribut`** | X | **OK** | X | X | X | X | X | X | X | X |
| **`konzept`** | X | **OK** | **OK** | **OK** | **OK** | **OK** | **OK** | X | X | X |
| **`design`** | X | X | X | **OK** | **OK** | X | **OK** | **OK** | **OK\*** | X |
| **`prozess`** | X | X | X | X | **OK (≤4)** | **OK** | **OK** | **OK** | **OK** | X |
| **`entsch.`** | X | X | X | X | X | X | X | X | **OK** | **OK** |
| **`datenm.`** | X | X | X | X | X | X | **OK** | **OK** | **OK** | X |
| **`modul`** | X | X | X | X | X | **OK** | X | **OK** | **OK** | **OK** |
| **`code`** | X | X | X | X | X | X | X | X | X | X |
| **`test`** | X | X | X | X | X | X | X | X | **OK** | X |

*(Legende: `OK` = regulär erlaubt; `OK (≤4)` = Prozess-Hierarchie bis max. Ebene 4; `OK*` = Shortcut für statische Built-in-Templates und Open-Source-Blueprint-Volltreffer; `X` = durch Backend-Validator gesperrt.)*

### 3.2 Drei-Stufen-Verfeinerung & 9-Phasen Reverse Engineering

1. **Drei-Stufen-Pre-Check bei Neuentwicklung (`verfeinern_vollstaendig`):**
   - **Stufe 1 (Built-in-Template):** Prüft passende Vorlagen (`rest-api-postgres`, `static-website`, `n8n-workflow`, `wiki-cms`) nach dem strikten Docker Build Standard (Healthchecks, benannte Volumes, JSON-Log-Rotation, `.env.example`, kein `latest`-Tag).
   - **Stufe 2 (Open-Source-Blueprint via Sidecar):** Prüft per `pruefe_blueprint_match()`, ob eine etablierte OSS-Lösung auf GitHub existiert; der Hermes-Sidecar klont und analysiert das Repo isoliert.
   - **Stufe 3 (Novel Eigenentwicklung):** Generiert die volle TOGAF-Hierarchie unter Injektion der Ebene-1-Guardrails (Graph-RAG verhindert den Einsatz verbotener `Hold`-Technologien).
2. **Deterministischer $2^n$-Entscheidungstabellen-Validator (`et_validator.py`):**
   - Prüft in $< 5\text{ ms}$ ohne LLM-Tokens auf mathematische Vollständigkeit ($2^n$), Widerspruchsfreiheit und Redundanzfreiheit.
   - Erst nach Status `ET_VALIDATED` wird Code generiert; jede Regelspalte erzeugt **exakt 1 parametrisierten Pytest-Fall** (plus DB-Anti-Pattern-Checks gegen SQL-Injection, Connection-Leaks und fehlerhafte `last_insert_rowid()`-Aufrufe).
3. **9-Phasen Reverse Engineering (Zwei-Agenten-Modell):**
   - Unterstützt Multi-Input-Uploads (`.accdb`/`.mdb` via `mdbtools` + Windows-COM `win32com` für Forms/Reports/VBA, Quellcode, Binaries und Live-URLs via REA MCP).
   - Extrahiert Schema und Geschäftslogik, baut den Baum Bottom-Up (`abstrahieren_vollstaendig`) bis zur `idee` auf und bietet am `design`-Knoten per `transformieren` moderne Ziel-Stacks als Varianten-Kartenstapel an.

### 3.3 Sovereign AI Gateway, Reversibler PII-Scrubber & MCP-Server (Streamable HTTP)

- **DSGVO-Souveränes Standard-Routing (Produktion):**
  - **Mistral AI (EU / Paris, DPA abgeschlossen, ZDR aktiv):** `mistral-large-latest` / `mistral-small-2603` für EAM-Assistent, Chat und Konzeption; `codestral-2508` (bzw. EU-gehostete Code-Modelle) für Code-Generierung. DeepSeek-Endpunkte in China sind in Produktion strikt gesperrt.
  - **BYOK & Air-Gapped Optionen (ab Business/Enterprise):** Azure OpenAI (Frankfurt/Schweden), AWS Bedrock (`eu-central-1` mit Claude Sonnet/Opus) oder On-Premises vLLM im Kunden-Rechenzentrum.
  - **Region-Allowlist:** `allow_non_eu_endpoints` ist standardmäßig `false` und kann nur mit digitalem Sign-Off des `security_compliance_officer` geändert werden.
- **Reversibler In-Memory PII-Scrubber (`julyve_pii`):** Ersetzt vor jedem externen API-Call Klarnamen/E-Mails durch Pseudonym-Tokens (`Max Müller` → `<PERSON_01>`) über eine rein im Worker-RAM gehaltene Map und re-hydriert die Antwort vor Auslieferung an den Browser. Secrets (API-Keys, Passwörter) werden irreversibel geschwärzt.
- **Nativer MCP-Server über Stateless Streamable HTTP (`/mcp/v1/http`):** Exponiert 7 typisierte Enterprise-Tools (`eam_search_graph`, `eam_calculate_blast_radius`, `eam_check_architecture_compliance`, `board_propose_decision_draft`, `togaf_validate_decision_table`, `togaf_initialize_from_board`, `infra_report_discovery_state`) für Cursor, VS Code und Claude Code ohne blockierende Dauer-SSE-Sockets.

---

## Kapitel 04: Multi-Tenant-Architektur, Zweistufiges RBAC & API-Keys

### 4.1 Gehärtetes Schema-pro-Tenant-Modell & Warm-Standby-Pool

- **Meta-Schema (`julyve_enterprise`):** Hält die globalen Tabellen `users`, `workspaces`, `workspace_memberships`, `user_api_keys`, `workspace_credit_ledger` und `qa_test_runs`.
- **Tenant-Data-Schema (`julyve_ws_{uuid_short}`):** Hält pro Workspace die Tabellen `architecture_nodes`, `architecture_edges`, `architecture_node_revisions`, `node_ownership_assignments`, `node_subscriptions`, `kanban_tasks`, `task_touched_nodes`, `task_dependencies`, `surveys`, `todos`, `portals` und `user_dashboard_prefs` — **ohne** internes 16-fach-Hash-Partitioning, um Katalog-Bloat (`pg_class`) zu vermeiden.
- **Warm-Standby-Schema-Pool (`julyve_ws_pool_01` .. `10`):** Ein Hintergrund-Worker hält 10 fertig initialisierte Leerschemata bereit. Nach der E-Mail-Verifizierung eines neuen Workspace-Owners wird ein Pool-Schema via `ALTER SCHEMA julyve_ws_pool_XX RENAME TO julyve_ws_a1b2c3d4` in **$< 1\text{ ms}$** ohne Katalog-Lock zugewiesen.

### 4.2 Zweistufiges RBAC-Modell (Plattform-Privileg vs. Fachliche EAM-Rolle)

In `julyve_enterprise.workspace_memberships` sind administrative Plattform-Rechte und fachliche Architektur-Rechte strikt getrennt (Segregation of Duties nach IDW PS 330):

1. **`workspace_privilege` (Stufe 1 — Plattform-Verwaltung):** `owner`, `admin`, `member`, `billing_only`, `service_account`.
2. **`eam_role` (Stufe 2 — 8 kanonische Fachrollen):**
   - `org_super_admin` (System-/Workspace-Konfiguration)
   - `chief_architect` (Exklusives Board-Freigaberecht `BOARD_APPROVED` und Pflicht-Sign-Off vor `PROD`-Deployments — ohne Billing-/Schema-Drop-Recht)
   - `domain_architect` (Architekturpflege in der Domäne)
   - `security_compliance_officer` (GRC-Audits, VVT-/KRITIS-/AI-Act-Exporte, CVE-Veto, Region-Allowlist-Freigabe)
   - `finops_controller` (TCO-, Cloud-Cost- und Credit-Kontrolle)
   - `lead_developer` (Ebene-2-Entwicklung, Code-Review, Build-Trigger)
   - `application_owner` (Verantwortlich für zugewiesene Applikationen & Pflicht-Sign-Off vor `PROD`)
   - `stakeholder_viewer` (Lesezugriff + Owner-Sign-Offs, ab Professional-Tier unbegrenzt kostenlos)

### 4.3 API-Keys: User-Proxy (`personal_proxy`) & Maschinen-Identitäten (`service_account`)

- **Token-Format:** `jve_pat_<32-Bytes-Base64URL>` (256 Bit Entropie, gespeichert ausschließlich als SHA-256-Hash).
- **Strikte Übergaberegel:** Nur per `Authorization: Bearer jve_pat_...` oder `X-Julyve-Api-Key`. Die Übergabe als URL-Query-Parameter (`?token=...`) ist verboten; für Browser-WebSockets stellt `POST /api/auth/ws-ticket` ein 30 Sekunden gültiges Einmal-Ticket (`jve_wst_...` in Redis) aus.
- **Zwei Key-Typen:**
  1. `personal_proxy`: Erbt 1:1 Rolle und Ownership des Users, läuft aber immer mit `app.is_agentic_session = 'true'` (Zero-Trust-Gate aktiv).
  2. `service_account` (`user_id IS NULL`, gebunden an den Workspace und einen expliziten Purpose wie CI/CD-Callback oder CMDB-Discovery): Überlebt das Ausscheiden einzelner Mitarbeiter und protokolliert maschinelle Läufe sauber im Audit-Trail.

---

## Kapitel 05: Bezahlmodell, Free-Viewer-Hebel, Micro-Cent-Credit-Ledger & BYOK

### 5.1 Verbindliche Pricing-Matrix (v007 — Harmonisiert für Plattform & Website)

| Tier | Preis / Monat | Schreibende Nutzer (Editors\*) | Kostenlose Viewer (`stakeholder_viewer`\*\*) | EAM-Knoten-Limit (Ebene 1\*\*\*) | Run Envs (Ebene 0) | API-Keys (`personal_proxy`) | Inkl. KI-Credits / Monat | Schlüssel-Features & Governance |
|---|---|---|---|---|---|---|---|---|
| **Kostenlos** | **0 €** | 1 | 0 | 25 | 1 (Lokal) | 1 (max. 1 par. Req.) | **20,00 €** (`q_free`) | Sofort-Einstieg ohne Kreditkarte, Basis-Inventory, 5 Core-Reports, AI Studio Basis |
| **Starter** | **49 €** | 1 (Solo) | 0 | 100 | bis 3 | 2 (max. 2 par. Req.) | **200,00 €** (`q_paid`) | 12 Reports, Free-Draw-Diagrams, Top-Down KI-Entwicklung, DockerHub-Export |
| **Professional** | **149 €** | bis 5 | **Unbegrenzt** | 500 | bis 10 | 5 (max. 4 par. Req.) | **600,00 €** (`q_paid`) | **Alle 28+ Reports & Diagrams**, 4-Säulen-Ownership, EU-AI-Act-Dashboard, Reverse Engineering, MCP Read, **Free Viewer aktiv** |
| **Business** | **399 €** | bis 25 | **Unbegrenzt** | 2.500 | Unbegrenzt | 25 (max. 8 par. Req.) | **1.800,00 €** (`q_paid`) | **1-Klick-LeanIX-Importer**, Full MCP, **BYOK** (Azure/AWS EU ohne Credit-Abzug), Surveys, SBOM, GRC/DSGVO-Exporte |
| **Enterprise** | **ab 999 €** | Verhandelbar | **Unbegrenzt** | 10.000 bis ∞ | Unbegrenzt | Verhandelbar + Custom Service PATs | **5.000,00 €+** (`q_paid` / dedicated) | **SAML/OIDC-SSO (Entra ID)**, On-Prem vLLM (Air-Gapped), AG Grid Enterprise, `ENTERPRISE` Pipeline-SoD, Run Hub Hosting, SLA |

*(\*Editors = `owner`/`admin`/`member` mit Schreibrechten; `billing_only` belegt keinen Seat. \*\*Unbegrenzte kostenlose `stakeholder_viewer` ab Professional ermöglichen das Ausrollen von Sign-Offs und Portalen im gesamten Unternehmen ohne Lizenz-Reibung. \*\*\*`UserGroup`- und `Provider`-Knoten zählen analog LeanIX nicht gegen das Kontingent.)*

### 5.2 Atomares Micro-Cent-Credit-Ledger (`NUMERIC(12,4)`) & BYOK-Freistellung

1. **Präzise Abrechnung:** `workspaces.credits_total` und `credits_remaining` sind als `NUMERIC(12,4)` (Euro-Credits mit 4 Nachkommastellen) definiert; jede Buchung wird unveränderlich in `julyve_enterprise.workspace_credit_ledger` protokolliert.
2. **Atomarer Abzug & Pre-Auth-Reservation:** Kein Read-then-Write-Race-Fenster — Credits werden atomar via `UPDATE ... SET credits_remaining = credits_remaining - $cost WHERE id = $ws AND credits_remaining >= $cost RETURNING credits_remaining` reserviert. Mehrstufige Ebene-2-Generierungs-Jobs reservieren ihr geschätztes Budget vorab (Pre-Auth) und laufen dank Soft-Overdraft-Puffer niemals mitten im Baum in einen `AI_GENERATING`-Zombie-Zustand.
3. **BYOK ohne Credit-Abzug:** Nutzt ein Business- oder Enterprise-Kunde eigene API-Keys (BYOK für Azure OpenAI, AWS Bedrock oder eigenes vLLM), wird der Token-Verbrauch zwar zu FinOps-Zwecken in `token_usage_stats` gezählt, das Plattform-Guthaben `credits_remaining` wird jedoch **nicht** belastet (`delta = 0`).

---

## Kapitel 06: High-Scale Technologie-Stack, PgBouncer, Redis-Split & DSGVO-Betrieb

1. **Application Tier:** Traefik v3 / Envoy Ingress vor horizontal skalierten FastAPI-Containern under **Gunicorn + `UvicornWorker`** ($W = 2 \times \text{vCPU} + 1$, `uvloop`, `httptools`) und durchgängiger Rust-JSON-Serialisierung via **`ORJSONResponse`** (~2,1 ms für 500 Fact Sheets).
2. **Database Tier & PgBouncer Transaction Pooling:**
   - **PgBouncer 1.23** im `transaction`-Modus bündelt hunderte App-/Worker-Connections auf ~80 physische PostgreSQL-17-Verbindungen.
   - Verbindliche Parameter: `statement_cache_size=0` in `asyncpg.create_pool(...)`, `ignore_startup_parameters = extra_float_digits,search_path` in `pgbouncer.ini` sowie `SET LOCAL` für `search_path` und alle RLS-Variablen über `init_request_context()`.
3. **Zweigeteilte Redis-7.4-Architektur:**
   - **Redis A (Cache — `allkeys-lru`):** Sub-5ms Graph-, Facetten- und Dashboard-Cache mit $O(1)$-Invalidierung über den pro Workspace geführten Generation-Counter `INCR ws:{workspace_id}:rev`.
   - **Redis B (Jobs & Koordination — `noeviction` + AOF):** Persistente **arq**-Job-Queues (`q_paid` / `q_free`), Rate-Limiter und der 30-Sekunden-WebSocket-Ticket-Store.
4. **DSGVO-Betrieb (Crypto-Shredding & Pseudonymisierung):**
   - **Crypto-Shredding für Backups (Art. 17 DSGVO):** Jeder Workspace besitzt einen eigenen KMS-verwalteten Data-Encryption-Key (`data_key_id`) für sensible JSONB-Felder. Nach Ablauf der 90-tägigen Kündigungs-Schonfrist wird nach dem `DROP SCHEMA` auch der Tenant-KMS-Schlüssel vernichtet, womit alle sensiblen Daten in historischen WAL-Archiven und Full-Backups kryptografisch unlesbar sind.
   - **Revisionssichere User-Pseudonymisierung (`gdpr_anonymize_user`):** Statt `ON DELETE CASCADE` (was die nach IDW PS 330 / SOX geschützte Audit-Historie zerstören würde) gilt `ON DELETE RESTRICT`. Beim Ausscheiden eines Nutzers schwärzt `julyve_enterprise.gdpr_anonymize_user(user_id)` nach erfolgtem Ownership-Handover E-Mail und Klarnamen (`Ehemaliger Nutzer #8f9a`), während UUID und Revisionskette intakt bleiben.

---

## Kapitel 07: Kanban-Orchestrierte Entwicklung, Pre-Flight Check & Deployment Pipeline (`DeploymentInstance`)

### 7.1 Das kanonische Kanban-Schema im Tenant-Schema (`julyve_ws_{uuid_short}`)

*(Hinweis: Alle Tabellen- und Spaltennamen sind in v007 vollständig auf `architecture_nodes` und `custom_fields` harmonisiert. Separate Tabellen wie `proposed_node_changes`, `eam_node_locks` oder `eam_pipeline_runs` entfallen komplett zugunsten dieses einheitlichen Kanban-Kerns.)*

```sql
-- 1. Kanonische Enums für Tasks, Status und Berührungs-Intent
CREATE TYPE kanban_task_type AS ENUM (
    'DEV_MUTATION',       -- Manuelle oder KI-gestützte Graph-/Code-Änderung
    'PROPOSED_CHANGE',    -- Zero-Trust Draft auf APPROVED/ET_VALIDATED-Knoten durch KI/Agent
    'CODE_REVIEW',        -- Expliziter 4-Augen-Review-Task (Batch-/Subtree-fähig)
    'PIPELINE_BUILD',     -- Artefakt-Build (Docker + CycloneDX SBOM) + DEV-Deploy
    'PIPELINE_PROMOTE',   -- Stage-Transition (DEV -> TEST -> STAGING -> PROD)
    'APPROVAL_GATE',      -- Formales Rollen-Sign-Off vor STAGING/PROD-Promotion
    'PIPELINE_ROLLBACK'   -- Fast-Track Notfall-Wiederherstellung einer Vorgänger-Instanz
);

CREATE TYPE kanban_task_status AS ENUM (
    'BACKLOG', 'BLOCKED', 'READY', 'IN_PROGRESS',
    'IN_REVIEW', 'APPROVED', 'COMPLETED', 'FAILED', 'CANCELLED'
);

CREATE TYPE node_touch_intent AS ENUM (
    'READ_CONTEXT',       -- Nur Lese-/Prompt-Kontext (erzeugt niemals einen Konflikt)
    'MODIFY_NODE',        -- Direkte Änderung an custom_fields / Attributen dieses Knotens
    'MODIFY_SUBTREE',     -- Änderung des Knotens und seines gesamten ltree-Teilbaums
    'CREATE_CHILD'        -- Anlegen neuer Kind-Knoten ohne Mutation des Eltern-Knotens
);

-- 2. Zentrale Kanban-Task-Tabelle (inkl. Zero-Trust-Drafts & Pipeline-Runs)
CREATE TABLE kanban_tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    application_id  UUID REFERENCES architecture_nodes(id) ON DELETE SET NULL,
    
    task_type       kanban_task_type NOT NULL,
    status          kanban_task_status NOT NULL DEFAULT 'BACKLOG',
    title           VARCHAR(255) NOT NULL,
    description     TEXT,
    
    -- Akteure & harte Segregation of Duties (IDW PS 330)
    created_by      VARCHAR(128) NOT NULL,   -- User-UUID oder 'agent:hermes'
    assignee_id     VARCHAR(128),            -- Ausführender User oder 'agent:hermes'
    reviewer_id     VARCHAR(128),            -- Prüfer (darf bei SoD niemals = assignee_id sein!)
    required_role   VARCHAR(64),             -- z.B. 'chief_architect', 'application_owner'
    target_pillar   VARCHAR(32),             -- BUSINESS_OWNER | DATA_OWNER | IT_OWNER | AI_OWNER
    
    -- Strukturierter Payload: hält RFC-6902-Diffs (bei PROPOSED_CHANGE),
    -- commit_hash, image_digest, sbom_uri, drift_check_result, pipeline_trace_id
    task_payload    JSONB NOT NULL DEFAULT '{}'::jsonb,
    audit_signature VARCHAR(128),            -- SHA-256 Hash-Chain (berechnet via Rust/PyO3)
    
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    
    CONSTRAINT chk_sod_enforcement CHECK (
        reviewer_id IS NULL OR assignee_id IS NULL OR reviewer_id != assignee_id
    )
);

-- 3. Berührungsmatrix für Sub-5ms Pre-Flight Conflict Detection
CREATE TABLE task_touched_nodes (
    task_id          UUID NOT NULL REFERENCES kanban_tasks(id) ON DELETE CASCADE,
    node_id          UUID NOT NULL REFERENCES architecture_nodes(id) ON DELETE CASCADE,
    node_path        ltree NOT NULL,
    touch_intent     node_touch_intent NOT NULL,
    initial_node_rev INTEGER NOT NULL,
    PRIMARY KEY (task_id, node_id)
);

CREATE INDEX idx_touched_nodes_path ON task_touched_nodes USING GIST (node_path);
CREATE INDEX idx_touched_nodes_active ON task_touched_nodes (node_id, touch_intent);

-- 4. Gerichteter Abhängigkeitsgraph (DAG) für Task-Sequenzierung & Pipelines
CREATE TABLE task_dependencies (
    dependent_task_id    UUID NOT NULL REFERENCES kanban_tasks(id) ON DELETE CASCADE,
    prerequisite_task_id UUID NOT NULL REFERENCES kanban_tasks(id) ON DELETE CASCADE,
    dependency_type      VARCHAR(32) NOT NULL DEFAULT 'BLOCKS'
                         CHECK (dependency_type IN ('BLOCKS', 'PIPELINE_CHAIN', 'APPROVAL_FOR')),
    PRIMARY KEY (dependent_task_id, prerequisite_task_id),
    CONSTRAINT chk_no_self_dependency CHECK (dependent_task_id != prerequisite_task_id)
);
```

### 7.2 Pre-Flight Conflict Detection & Batch-Subtree-Review

1. **Konflikt-Prüfung vor dem ersten Token:** Beim Anlegen eines Tasks prüft `julyve_kanban_conflict` über den GiST-Index auf `task_touched_nodes.node_path`, ob ein aktiver Task (`READY`, `IN_PROGRESS`, `IN_REVIEW`) denselben Knoten oder einen überlappenden `ltree`-Pfad schreibend (`MODIFY_NODE`, `MODIFY_SUBTREE`) berührt.
   - Paralleles `READ_CONTEXT` sowie paralleles `CREATE_CHILD` unter demselben Modul erzeugen **keinen** Konflikt.
   - Bei einem Schreib-Overlap wählt der Nutzer/Sidecar im Dialog zwischen **Option A (Abbrechen)**, **Option B (Als `BLOCKED` hinter den laufenden Task einreihen — automatischer Start nach dessen Abschluss)** oder **Option C (Auf einer neuen, isolierten Knoten-Variante `is_active_variant = false` sofort starten)**.
2. **Natürliches Batch-/Subtree-Review:** Da der Review-Status am Kanban-Task und nicht am einzelnen Knoten hängt, kann ein Reviewer einen `CODE_REVIEW`-Task, der via `MODIFY_SUBTREE` 15 Ebene-2-Knoten umfasst, in einer konsolidierten Diff-Ansicht mit **einem einzigen Klick** freigeben.

### 7.3 `DeploymentInstance` (24. Typ auf Ebene 0) & Build-Once-Promote-Many Pipeline

Eine `DeploymentInstance` (`layer = 'LAYER_0_INFRA'`, Lifecycle-Klasse A) repräsentiert ein konkretes, versioniertes Release einer logischen `Application` auf einer physischen/virtuellen `RunEnvironment`:
- **Pflichtfelder in `architecture_nodes.custom_fields`:** `version_tag` (`"v1.2.0"`), `environment_stage` (`DEV` | `TEST` | `STAGING` | `PROD` | `DR`), `operational_status` (`RUNNING` | `STARTING` | `STOPPED` | `DEGRADED` | `CRASH_LOOP` | `UNKNOWN`), `drift_status` (`IN_SYNC` | `VERSION_DRIFT` | `CONFIG_DRIFT` | `MISSING_IN_RUNTIME` | `UNTRACKED`), `is_implicit` (`boolean`), `image_digest` (`sha256:...`), `sbom_uri`.
- **Die 5 kanonischen Kanten:**
  1. `relApplicationToDeployment` (`Application` [L1] → `DeploymentInstance` [L0])
  2. `relRunEnvToDeployment` (`RunEnvironment` [L0] → `DeploymentInstance` [L0] — deckungsgleich mit dem `ltree`-Pfad)
  3. `relCodeToDeployment` (`code` [L2] → `DeploymentInstance` [L0])
  4. `relDeploymentToITComponent` (`DeploymentInstance` [L0] → `ITComponent` [L1])
  5. `relDeploymentPromotedFrom` (`DeploymentInstance` [Ziel-Stage] → `DeploymentInstance` [Quell-Stage])
- **Progressive Governance (`LIGHT` vs. `ENTERPRISE` am `Application`-Knoten):**
  - **`LIGHT` (Mittelstand / Schnellstart):** Direkte Kette `PIPELINE_BUILD` (inkl. DEV) → `PIPELINE_PROMOTE` (PROD) mit nur 1 `APPROVAL_GATE` (`application_owner`).
  - **`ENTERPRISE` (Reguliert / KRITIS):** Volle 4-Stufen-Kette (`DEV` → `TEST` → `STAGING` → `PROD`), zweistufiger Drift-Detector (Pre-Build & Pre-Promotion inkl. DSGVO-Region-Allowlist) sowie 2 verpflichtende `APPROVAL_GATE`-Tasks (`application_owner` + `chief_architect` unter harter SoD-Prüfung) vor `PROD`.

---

## Kapitel 08: Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5) & EU-AI-Act-Triage

1. **Einheitliche Visualisierungs-Engine:** Alle analytischen Dashboard-Widgets nutzen **Apache ECharts 5.5 (`echarts-for-react`)** in einem responsiven **12-Spalten-Bento-Grid** (Größen `XS` bis `XL`, Drag-&-Drop über `@dnd-kit/core`, persistiert in `user_dashboard_prefs`). Daten werden über die Materialized View `mv_workspace_dashboard_stats` in $< 8\text{ ms}$ geliefert.
2. **Zero-Dead-End-Prinzip & Quick-Drawer:** Jeder Klick auf ein Chart-Segment führt entweder mit exakt gesetzten Facetten-Filtern ins Inventory (`#/w/{slug}/inventory?seal=BROKEN&type=Application`) oder öffnet direkt rechts über dem Dashboard das **480px Fact-Sheet Slide-Over-Panel** zur sofortigen Bearbeitung ohne Seitenwechsel.
3. **Bereinigter Governance Activity Stream:** Das Widget `eam-activity` zeigt ausschließlich fachliche Architektur- und Governance-Ereignisse (Seal-Freigaben, Owner-Zuweisungen, Board-Entscheide, PROD-Deployments); technische Container-Logs werden in das Infrastruktur-Widget `run-env-health` auf dem FinOps-Dashboard getrennt.
4. **Lösung des EU-AI-Act-Compliance-Gaps (1-Klick-Triage-Wizard):**
   - Statt bei unklassifizierten Bestands-Applikationen (z. B. 346 von 354 Apps ohne `ai_owner_id`) „Keine Daten“ anzuzeigen, visualisieren die Widgets `ai-act-triage-funnel` und `ai-act-risk-pyramid` diese explizit als **orangen Grauzonen-Balken (`Unclassified`)**.
   - Über den Button **`✨ KI-gestützte Massen-Klassifizierung starten`** analysiert das Backend alle Applikationen anhand ihrer Beschreibung, `ITComponents` und `BusinessCapabilities`, schlägt im Review-Modal die Einstufung (z. B. 336× *Kein KI-System / Minimal Risk*, 18× *KI-Kandidat zur Einzelprüfung*) sowie den bestehenden IT-Owner als kommissarischen AI-Owner vor und schließt die Lücke per Sammel-Freigabe (`POST /api/eam/nodes/batch-patch`) in unter 15 Minuten.

---

## Kapitel 09: Autonomes Zero-Token E2E-Testsystem (`aistudio-test`)

1. **Paradigma:** *Zero-LLM Deterministic Execution + Single-Shot Post-Run Sidecar Audit*.
2. **Ephemeral Schema Cloning in $< 1{,}5\text{ s}$:** Vor jedem nächtlichen Lauf (Hermes Cron um 02:30 Uhr) klont das Orchestrator-Skript `run_e2e.sh` die 14.463 realen Knoten des Referenz-Bestands per `CREATE TABLE ... (LIKE ... INCLUDING ALL)` in ein isoliertes Test-Schema `julyve_ws_e2e_sandbox` (Workspace-UUID `99999999-9999-9999-9999-999999999999`, User `qa-bot@aistudio.julyve.de`). Ein `trap cleanup EXIT ERR INT TERM` garantiert das restlose `DROP SCHEMA julyve_ws_e2e_sandbox CASCADE` nach jedem Lauf; ein Prod-Guard bricht bei Port `:8080` sofort hart ab.
3. **10 Deterministische Playwright-Journeys (0 LLM-Tokens):**
   - Testen Login/Search (`01`), alle 5 ECharts-Dashboards (`02`), Inventory inkl. `Set Your Role` und `Data Quality Insights` (`03`), Reports (`04`), AntV-G6-Diagramme (`05`), AI Studio React-Flow-Baum & Varianten-Kartenstapel mit Header `X-E2E-Mock-LLM: true` (`06`), Kanban-Orchestrierung (`07`), Forum (`08`), Settings/API-Keys (`09`) und Governance-Module (`10`).
   - Bekannte offene Bugs werden als `test.fail()` deklariert (kein Fehlalarm; automatische Meldung, sobald der Bug behoben ist).
4. **Single-Shot Sidecar Meta-Audit (~3.000 Tokens):** Nach Abschluss des Playwright-Laufs wertet `sidecar-test` den gesamten JSON-Report + DOM-Snapshots in einem einzigen Aufruf auf semantische Plausibilität aus und speichert den `sidecar_health_score` in `julyve_enterprise.qa_test_runs`.

---

## Kapitel 10: Harmonisierungs-Protokoll (v006 → v007) & Roadmap

### 10.1 Aufgelöste Widersprüche in v007 (Vollständige Konsistenz)

| Bereich | Frühere Divergenz in den v006-Einzeldateien | Verbindliche Harmonisierung in v007 |
|---|---|---|
| **Produktname & Domains** | Mix aus `LeanAI` (Markenkonflikt!), `ki-entwicklung.julyve.de` und `Julyve` | Dachmarke: **Julyve** (`julyve.de`) · Plattform: **Julyve AI Studio** (`aistudio.julyve.de` / `aistudio-test.julyve.de`) |
| **Anzahl Knoten-Typen** | `00`/`01` nannten 23 Typen (1 auf L0); `08`/`10` führten den 24. Typ ein | Durchgängig **24 kanonische Typen** (`RunEnvironment` + `DeploymentInstance` auf Ebene 0, 12 auf Ebene 1, 10 auf Ebene 2) |
| **SQL-Tabellen & JSONB-Spalte** | `01`/`04` nutzten `architecture_nodes` & `custom_fields`; `09`/`10`/`11` nutzten `eam_nodes` & `properties` | Verbindlich **`architecture_nodes`**, **`architecture_edges`** und **`custom_fields`** (plus `ai_act_meta`, `ownership_governance`) in allen Schemata |
| **Zero-Trust Agentic Drafts** | `03`/`04` nutzten separate Tabelle `proposed_node_changes`; `10` nutzte Kanban-Task `PROPOSED_CHANGE` | Vereinheitlicht in **`kanban_tasks`** (`task_type = 'PROPOSED_CHANGE'`, Diff in `task_payload`, Freigabe im Side-by-Side Diff-Approval-Modal) |
| **Lifecycle Klasse D** | `01`/`03` sprangen von `TEST_PASSED` direkt zu `DEPLOYED_PRODUCTION` | Erweitert um **`ARTIFACT_BUILT`** zwischen `TEST_PASSED` und `DEPLOYED_PRODUCTION`; Closed-Loop feuert über `DeploymentInstance (PROD, ACTIVE)` |

### 10.2 Nächste Meilensteine (Umsetzungs-Reihenfolge)

1. **M1 — Domain- & Website-Sync (`julyve.de` & `aistudio.julyve.de`):** DNS/Cloudflare-Tunnel für `aistudio.julyve.de` und `aistudio-test.julyve.de` aktivieren (inkl. 301-Redirect von `ki-entwicklung.julyve.de`); Website-Texte auf `/preise`, `/impressum`, `/leistungen` und `/` gemäß `website_audit_und_copy_julyve_v007.md` aktualisieren.
2. **M2 — Multi-Tenant & Kanban-First Core (MT Phase 1 + 2):** Rollout von `init_request_context()` (`SET LOCAL`), Warm-Standby-Pool (`julyve_ws_pool_01..10`), `kanban_tasks` + `task_touched_nodes` + `DeploymentInstance`-Migration der 26 bestehenden Laufzeit-Kanten.
3. **M3 — Dashboard v2 & EU-AI-Act-Triage-Wizard:** Rollout des 12-Spalten-Bento-Grids mit Apache ECharts 5.5, Fact-Sheet Slide-Over-Drawer und 1-Klick-AI-Act-Massen-Klassifizierung für die 346 unklassifizierten Applikationen.
4. **M4 — Nächtliches Zero-Token E2E-System:** Aktivierung des Hermes-Cronjobs (`02:30 Uhr`) mit Ephemeral Schema Cloning (`julyve_ws_e2e_sandbox`) und Single-Shot Sidecar-Auditor.