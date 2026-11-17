# Julyve & AI Studio — Konsolidierte Master-Architekturspezifikation (v008)

**Status:** Verbindliche Master-Spezifikation (Single Source of Truth)  
**Version:** v008 (vereint das Fundament aus v007 mit dem neuen „Chat-First & Sidecar-A2A“-Paradigma aus v008)  
**Datum:** 17.11.2026  
**Autoren:** Julian Dodenhoff + Hermes Agent + Gemini Argon Architecture Review  
**Domains:**  
- **Dachmarke & Marketing-Portal:** `https://julyve.de` (Staging: `https://test.julyve.de`)  
- **Produktiv-Plattform (Julyve AI Studio):** `https://aistudio.julyve.de`  
- **Test- & QA-Plattform (Julyve AI Studio Test):** `https://aistudio-test.julyve.de`

---

## Inhaltsverzeichnis

1. **Kapitel 00 — Zielbild, Vision & Strategieprinzipien (Chat First, Kanban First & Rust First)**
2. **Kapitel 01 — Kanonisches 3-Ebenen-Datenmodell (24 Typen), Chat-Persistenz, RLS & 4-Säulen-Ownership**
3. **Kapitel 02 — UI-Konzept v008: 5-Haupt-Navigationen (Chat-Einstieg), SAP-LeanIX-Parität & Split-Screen-Bridge**
4. **Kapitel 03 — A2A-Sidecar-Architektur (Hermes), Hybrid-RAG (gBrain), KI-Software-Factory & Isolierte RE-Container**
5. **Kapitel 04 — Multi-Tenant-Architektur, Public Workspace (Vorlagen-Gallery), Zweistufiges RBAC & API-Keys**
6. **Kapitel 05 — Bezahlmodell, Free-Viewer-Hebel, Micro-Cent-Credit-Ledger & BYOK**
7. **Kapitel 06 — High-Scale Technologie-Stack, PgBouncer (`SET LOCAL`), Redis-Split & DSGVO-Betrieb**
8. **Kapitel 07 — Kanban-Orchestrierte Entwicklung, Pre-Flight Conflict Check & Deployment Pipeline (`DeploymentInstance`)**
9. **Kapitel 08 — Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5, Roadmap-Status) & EU-AI-Act-Triage**
10. **Kapitel 09 — Autonomes Zero-Token E2E-Testsystem (Ephemeral Schema Cloning & Sidecar-Auditor)**
11. **Kapitel 10 — Architektonische Antworten auf die offenen Fragen aus v008 (Architekten-Entscheide)**
12. **Kapitel 11 — Harmonisierungs-Protokoll (v006 → v007 → v008) & Umsetzungs-Roadmap**

---

## Kapitel 00: Zielbild, Vision & Strategieprinzipien

### 0.1 Die Vision v008: Vom Chat-Einstieg über die KI-Software-Factory bis zur EAM-Governance

**Julyve AI Studio** (`https://aistudio.julyve.de`) transformiert Enterprise Architecture Management (EAM) und Software-Engineering von einer passiven Dokumentationsdisziplin in eine aktive, KI-gestützte Ausführungsmaschine. 

Mit **Version v008** vollzieht die Plattform die entscheidende Evolution in der User-Journey: **Der Nutzer startet dort, wo der unmittelbare Wert entsteht — im interaktiven Gespräch mit dem Hermes-Sidecar (`💬 Chat`)** — und folgt dann organisch seinem natürlichen Entwicklungs- und Governance-Workflow:

```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│  1. 💬 CHAT      │ ──► │  2. ⚡ AI STUDIO │ ──► │  3. 📋 INVENTORY │ ──► │  4. 📈 REPORTS   │
│  Idee & Upload   │     │  TOGAF-Baum      │     │  Fact Sheets &   │     │     &            │
│  via A2A-Sidecar │     │  2^n-ET, Code &  │     │  4-Säulen-       │     │  5. 📉 DIAGRAMS  │
│  Brainstorming   │     │  Kanban-Deploy   │     │  Governance      │     │  IT-Landschaft   │
└──────────────────┘     └──────────────────┘     └──────────────────┘     └──────────────────┘
```

Unter der Haube vereint Julyve AI Studio als weltweit erste Plattform **drei Ebenen mit 24 kanonischen Knoten-Typen in einem einzigen, transaktionalen PostgreSQL-17-Graphen**:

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
                     │ 1. Chat-Brainstorming / Board-Beschluss + Graph-RAG  │ 5. Closed-Loop
                     ▼    (Single Unified PostgreSQL Graph — ACID!)         │    & Drift-Check
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 2: TOGAF KI-ENTWICKLUNGS- & TRANSFORMATIONS-LAYER (10 Typen)                         │
│  • idee ──► attribut / konzept / design ──► prozess / entscheidungstabelle /               │
│    datenmodell / modul ──► code & test (inkl. 9-Phasen Legacy Reverse Engineering)         │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Der **Closed Loop** arbeitet vollständig deterministisch:
1. **Chat-Brainstorming & Architektur-Board-Beschluss (`💬 Chat` & Ebene 1):** Ausarbeitung einer neuen Idee, Upload von Anforderungen/Binaries im Sidecar-Chat oder Identifikation einer Legacy-Ablösung im TIME-Report, inklusive Blast-Radius-Analyse und Board-Freigabe (`BOARD_APPROVED_WITH_CONDITIONS`).
2. **KI-Generierung & Mathematische Verifikation (`⚡ AI Studio` & Ebene 2):** Aufbau des TOGAF-Objektbaums unter strikten Ebene-1-Guardrails (Graph-RAG), deterministische $2^n$-Entscheidungstabellen-Prüfung (0 LLM-Tokens) und automatische Ableitung parametrisierter Pytest-Suites (1 Regel = 1 Testfall).
3. **Kanban-Orchestrierte Pipeline & Runtime-Rollout (Ebene 0):** Build einmalig (`ARTIFACT_BUILT` inkl. CycloneDX-SBOM), stufenweise Promotion (`DEV` → `TEST` → `STAGING` → `PROD`) als `DeploymentInstance` unter Durchsetzung des 4-Augen-Prinzips (Segregation of Duties nach IDW PS 330).
4. **Closed-Loop-Rückkopplung (Ebene 0 → Ebene 1 & 2):** Erreicht eine `DeploymentInstance` auf einer `PROD`-`RunEnvironment` den Status `ACTIVE` (`RUNNING`), setzt ein PostgreSQL-Trigger die Vorgänger-Instanz auf `END_OF_LIFE`, den `code`-Knoten auf `DEPLOYED_PRODUCTION`, die logische `Application` im `📋 Inventory` auf `ACTIVE` und das Board-Ticket auf `BOARD_VERIFIED`.

### 0.2 Markenkern & Namenskonvention (v007/v008 Standard)

Um Markenrechtskonflikte im deutschen Softwaremarkt (Nizza-Klasse 9) auszuschließen und die Dachmarke zu stärken, gilt verbindlich:
- **Unternehmens- & Dachmarke:** **Julyve — Architekturbüro für KI** (`https://julyve.de`)
- **Plattform- & Produktname:** **Julyve AI Studio** (kurz: **AI Studio**)
- **Produktiv-Instanz:** `https://aistudio.julyve.de` (interner Container: `aistudio-prod:8080`)
- **Test- & Staging-Instanz:** `https://aistudio-test.julyve.de` (interner Container: `aistudio-test:8081`)
- *(Hinweis: Der frühere Arbeitstitel „LeanAI“ sowie die Subdomain `ki-entwicklung.julyve.de` sind vollständig durch `AI Studio` bzw. `aistudio.julyve.de` abgelöst; bestehende Aufrufe auf `ki-entwicklung.julyve.de` leiten per HTTP 301 permanent auf `aistudio.julyve.de` weiter.)*

### 0.3 Zielgruppe & Referenz-Pilot (AHD / GEHE)

**Alliance Healthcare Deutschland (AHD)** und **GEHE** bilden den Referenz- und Pilot-Maßstab:
- **Bestands-Volumen (Test-/Referenz-Cluster):** Bis zu **14.463 reale Architektur-Knoten** (354 Applications, 13.203 IT-Components, 501 Interfaces, 107 Business Capabilities, 89 Data Objects, 57 Run Environments), 28+ Enterprise-Reports und 28+ Architektur-Diagramme.
- **Compliance-Rahmen:** DSGVO (Art. 30 VVT), KRITIS (§ 8a BSIG), Pharma-GDP, SOX, EU AI Act sowie IDW PS 330.
- **Drei Zielsegmente im Vertrieb:**
  1. **Konzerne mit bestehendem SAP LeanIX** (1-Klick-Migrationspfad, identische Inventory-/Report-UX, drastischer TCO-Vorteil + integrierter Sidecar-Chat & KI-Software-Factory).
  2. **Mittelstand & Entwicklerteams ohne EAM-System** (Sofort-Einstieg über `💬 Chat` und die Vorlagen-Gallery im `Public Workspace`, Self-Registration ohne Kreditkarten-Schranke, `LIGHT`-Governance-Profil).
  3. **Regulierte Branchen / Air-Gapped** (Sovereign AI Gateway mit Mistral EU als Default, BYOK für Azure/AWS EU oder 100 % In-House On-Prem vLLM).

### 0.4 Die drei verbindlichen Strategieprinzipien: Chat First, Kanban First & Rust First

#### Prinzip 1: Chat First via A2A-Sidecar (Neu in v008)
**Jede Interaktion mit der KI läuft über das Agent-to-Agent (A2A) Protokoll an den isolierten Hermes-Sidecar — niemals ungefiltert vom Browser direkt an ein externes LLM.**
- Der `💬 Chat` ist der zentrale Einstiegspunkt für Brainstorming, Onboarding, Plattform-Navigation, Datei-/Binary-Uploads und Projekt-Initialisierung.
- Ein mehrschichtiges **Hybrid-Wissensmodell (Kompakt-Prompt ~500 Tokens + gBrain-RAG + On-Demand File-Load)** verhindert Token-Overload und schützt die Plattform-Architektur vor Prompt-Injection.

#### Prinzip 2: Kanban First
**Jede schreibende Mutation am Architektur-Graphen — ob aus dem Sidecar-Chat angestoßen, als KI-Verfeinerung im AI Studio, als Zero-Trust-Änderungsvorschlag, Code-Review, Build, Stage-Promotion oder Rollback — wird zwingend als Kanban-Auftrag (`kanban_tasks`) kanalisiert.**
- **Der Graph ist Zustand, das Kanban ist Bewegung:** `architecture_nodes` und `architecture_edges` bleiben frei von flüchtigen Lock-, Workflow- oder Pipeline-Zuständen.
- **Pre-Flight Conflict Detection statt Merge-Hölle:** Konflikte werden bereits beim Anlegen eines Tasks über die `ltree`-Berührungsmatrix (`task_touched_nodes`) erkannt und verhindert.
- **Pipeline = Task-Kette:** Build, Promote, Approval-Gate und Rollback sind verkettete Kanban-Tasks (`task_dependencies`).

#### Prinzip 3: Rust First (wo es messbar zählt)
**Performance-kritische Algorithmen und sicherheitsrelevante Kernkomponenten werden als native Rust-Extensions (PyO3) implementiert**, während API-Routing, Orchestrierung und UI produktiv in Python (FastAPI) und TypeScript (React) verbleiben:
- `julyve_graph` — Blast-Radius-BFS über zehntausende Kanten ($42\text{--}93\times$ schneller als Python).
- `julyve_ltree` — Subtree-, Ancestor- und LCA-Traversierung für $>10.000$ Knoten.
- `julyve_mcp` — Stateless Streamable-HTTP MCP-Server inkl. Zero-Trust-Mutation-Gate.
- `julyve_pii` — Reversibler In-Memory PII-Scrubber & Secret-Redactor im Sovereign AI Gateway und A2A-Bus.
- `julyve_kanban_conflict` — Sub-5ms Pre-Flight-Overlap-Berechnung auf der Berührungsmatrix sowie SHA-256-Hash-Verkettung (`audit_signature`).

---

## Kapitel 01: Kanonisches 3-Ebenen-Datenmodell (24 Typen), Chat-Persistenz, RLS & 4-Säulen-Ownership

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

### 1.5 Chat-Persistenz-Schema im Tenant-Schema (Neu in v008)

Damit die Chat-Historie geräteübergreifend verfügbar, durchsuchbar und mandantensicher (RLS + Crypto-Shredding) ist, wird jedes Tenant-Schema (`julyve_ws_{uuid_short}`) um drei schlanke Tabellen erweitert. **Kein alleiniges Speichern im Browser-`localStorage`!**

```sql
-- 1. Chat-Sessions (linke Seitenleiste im Chat-View)
CREATE TABLE chat_sessions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID NOT NULL,
    user_id             UUID NOT NULL,               -- Eigentümer des Chats
    title               VARCHAR(255) NOT NULL DEFAULT 'Neuer Chat',
    linked_node_id      UUID REFERENCES architecture_nodes(id) ON DELETE SET NULL, -- z.B. erzeugte 'idee' oder 'Application'
    linked_task_id      UUID REFERENCES kanban_tasks(id) ON DELETE SET NULL,       -- verknüpfter Kanban-Auftrag
    a2a_session_state   JSONB NOT NULL DEFAULT '{}'::jsonb, -- Sidecar-Kontext-Pointer & gBrain-Refs
    is_pinned           BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Chat-Nachrichten (inkl. A2A-Tool-Calls, Code-Blöcke & Action-Cards)
CREATE TABLE chat_messages (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    workspace_id        UUID NOT NULL,
    sender_role         VARCHAR(32) NOT NULL CHECK (sender_role IN ('user', 'sidecar', 'system', 'tool')),
    content_markdown    TEXT NOT NULL,
    -- Strukturierte Metadaten: A2A-Tool-Aufrufe, generierte Projekt-Action-Cards, RAG-Quellen, Token-Verbrauch
    message_meta        JSONB NOT NULL DEFAULT '{}'::jsonb,
    search_vector        tsvector GENERATED ALWAYS AS (to_tsvector('german', coalesce(content_markdown, ''))) STORED,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_chat_sessions_user ON chat_sessions (workspace_id, user_id, updated_at DESC);
CREATE INDEX idx_chat_messages_session ON chat_messages (session_id, created_at ASC);
CREATE INDEX idx_chat_messages_fts ON chat_messages USING GIN (search_vector);

-- 3. Chat-Uploads (Dateien, Konzepte, Binaries für isolierte RE-Container)
CREATE TABLE chat_attachments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    message_id          UUID REFERENCES chat_messages(id) ON DELETE SET NULL,
    workspace_id        UUID NOT NULL,
    file_name           VARCHAR(255) NOT NULL,
    mime_type           VARCHAR(128) NOT NULL,
    file_size_bytes     BIGINT NOT NULL,
    sha256_hash         CHAR(64) NOT NULL,
    storage_uri         TEXT NOT NULL,               -- Isolierter MinIO/Quarantäne-Pfad
    re_analysis_status  VARCHAR(32) DEFAULT 'NONE'   -- NONE | QUEUED | ANALYZING_ISOLATED | EXTRACTED | BLOCKED
                        CHECK (re_analysis_status IN ('NONE', 'QUEUED', 'ANALYZING_ISOLATED', 'EXTRACTED', 'BLOCKED')),
    extracted_summary   JSONB DEFAULT '{}'::jsonb,   -- Text-Extrakt aus Ghidra/radare2/mdbtools für den Sidecar
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 1.6 Defense-in-Depth Security & Transaktionslokaler RLS-Kontext

1. **Row-Level Security (`FORCE ROW LEVEL SECURITY`) mit `workspace_id`-Check:** Auch wenn jeder Mandant ein eigenes Schema `julyve_ws_{uuid_short}` besitzt, behält jede Tabelle (inkl. `chat_sessions`, `chat_messages`, `chat_attachments`) die Spalte `workspace_id` und prüft in der RLS-Policy zwingend `workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid`. Für `chat_sessions` gilt zusätzlich Benutzertrennung (`user_id = current_setting('app.current_user_id', true)::uuid`), sodass Entwurfs-Chats privat bleiben, bis das Ergebnis als Projekt in das gemeinsame `⚡ AI Studio` überführt wird.
2. **Transaktionslokale Initialisierung (`init_request_context`):** Zu Beginn jeder Datenbank-Transaktion ruft FastAPI als erstes Statement `SELECT julyve_enterprise.init_request_context(p_schema_name, p_workspace_id, p_user_id, p_eam_role, p_is_agent)` auf. Diese Funktion setzt den `search_path` sowie alle RLS-Variablen ausschließlich über `set_config(..., is_local => true)` (`SET LOCAL`). Bei `COMMIT` oder `ROLLBACK` setzt PostgreSQL sämtliche Einstellungen automatisch zurück — volle Kompatibilität mit **PgBouncer im `transaction`-Modus**.

---

## Kapitel 02: UI-Konzept v008 — 5-Haupt-Navigationen (Chat-Einstieg), SAP-LeanIX-Parität & Split-Screen-Bridge

### 2.1 Globale Top-Navigationsleiste v008 (`https://aistudio.julyve.de`)

Mit v008 rückt **`💬 Chat`** an die erste Position der Hauptnavigation. Die Navigation folgt exakt der natürlichen Wertschöpfungskette (**Idee → Code → Dokumentation → Analyse & Visualisierung**):

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [J] JULYVE AI STUDIO   💬 Chat | ⚡ AI Studio | 📋 Inventory | 📈 Reports | 📉 Diagrams | More ▾   🔍 [Suchen...     ] │
│ Workspace: AHD / GEHE Prod (/w/ahd-prod) ▾                                    [🔔 4] [✅ Seal: 68%] [📦 Vorlagen] [JD] │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Standard-Startseite nach Login (`/w/{workspace_slug}/chat`):** Der Nutzer landet direkt im produktiven Sidecar-Chat statt auf einem passiven Dashboard.
- **URL-verankerter Workspace-Kontext (`/w/{workspace_slug}/...`):** Der aktive Mandant ist strikt in der URL kodiert (niemals nur im `localStorage`), sodass ein Architekt oder Entwickler mehrere Workspaces (inkl. dem `Public Workspace`) parallel in verschiedenen Browser-Tabs nutzen kann.
- **Immer sichtbare Global Search Bar (Type-ahead) + Command Palette (`Ctrl+Shift+K`):**
  - *Global Search Bar:* Ab 2 Zeichen debounced (~150 ms) über `/api/v1/search?q=...` mit 24-Typen-Icons, hierarchischen `ltree`-Breadcrumbs und Volltext-Treffern aus der eigenen Chat-Historie.
  - *Command Palette (`Ctrl+Shift+K`):* Für Power-User mit Quick-Actions (`> new chat`, `> new app`, `> copy template`, `> blast radius SAP FICO`).

### 2.2 Die 5 primären Hauptbereiche + `More ▾` im Überblick

| # | Navigation | Route | Kernzweck & Hauptkomponenten |
|---|---|---|---|
| **1** | **💬 Chat** *(Neu als #1 in v008)* | `/w/{slug}/chat` | **Einstieg & Sidecar-Brainstorming via A2A:** Linke Sidebar mit Chat-Historie (Suche, Umbenennen, Löschen, Pinnen), zentraler Streaming-Chat (SSE), `+`-Upload für Anforderungen/Binaries (isolierte RE-Pipeline), interaktive Projekt-Action-Cards (`[⚡ Im AI Studio öffnen]`). |
| **2** | **⚡ AI Studio** | `/w/{slug}/studio` | **Entwicklung (Idee → Code → Deploy):** Split-Screen-Bridge (links EAM-Guardrails aus Ebene 1, rechts TOGAF-Entwicklungsbaum aus Ebene 2), deterministischer $2^n$-Entscheidungstabellen-Editor, 9-Phasen-Reverse-Engineering-Wizard, Architecture Board & Kanban-Pipeline-Monitor. |
| **3** | **📋 Inventory** | `/w/{slug}/inventory` | **Dokumentation (Deployte Software & EAM):** Hochperformante **AG Grid v32** Tabelle (Server-Side Row Model), Live-Facetten-Sidebar (Layer-Switch L0 / L1 / L2), 4-Owner-Spalte, `Set Your Role`-Popover, `Data Quality Insights`-Drawer und direkte Brücke `🔗 L2-App / 💬 Im Chat besprechen`. |
| **4** | **📈 Reports** | `/w/{slug}/reports` | **Analyse & Enterprise-Reports:** Alle **28+ LeanIX-paritätischen Enterprise-Reports** auf Basis von Apache ECharts 5.5 (TIME-Portfolio, Capability Maps, Technology Radar, Interface Circle Map, TCO, Lifecycle & Obsolescence). |
| **5** | **📉 Diagrams** | `/w/{slug}/diagrams` | **Visualisierung & Data-Explorer:** 5 Diagramm-Modi (*Data Flow*, *Free Draw*, *Lucidchart Integration*, *HLD*, *HLD Phoenix As-Is/To-Be*) über `<JulyveUnifiedCanvas />` (AntV G6 v5 WebGL für $>10.000$ Knoten; React Flow v12 für interaktive HLD- und TOGAF-Bäume). |
| **+** | **More ▾** *(Sekundär-Menü)* | `/w/{slug}/...` | **📊 Dashboards** *(bestehendes Bento-Cockpit; Überarbeitungs-Konzept gemäß v008 zurückgestellt)*, **📦 Public Vorlagen-Gallery**, *Architecture Board (`/board`)*, *To-Dos & Action Items*, *Surveys*, *Presentations*, *ADR*, *SBOM Explorer (CycloneDX)*, *Projekt-Forum (`#forum`)* sowie *Extension Hub & MCP Registry*. |

### 2.3 Detail-Spezifikation des `💬 Chat`-Fensters (v008 Haupt-Einstieg)

```
┌──────────────────────────┬─────────────────────────────────────────────────────────────────────────────────────────────┐
│ [+ Neuer Chat]           │ 💬 Projekt-Brainstorming: Lager-Temperatur-Monitoring (GDP)            [🔗 AI Studio Baum]  │
│ 🔍 [Chats durchsuchen..] ├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                          │ 👤 User:                                                                                    │
│ 📌 ANGEPINNT             │ Wir brauchen einen Microservice für GDP-Temperatur-Alerts im GEHE-Lager. Hier ist die       │
│ • GDP Temperatur-Service │ alte Access-DB (`lager_alt.accdb`) und das Pflichtenheft.                                   │
│                          │ 📎 [lager_alt.accdb (4.2 MB) — ✅ Isoliert extrahiert]  📎 [pflichtenheft.pdf]               │
│ HEUTE                    │                                                                                             │
│ • Legacy Cobol Analyse   │ 🤖 Hermes Sidecar (via A2A):                                                                │
│ • API Gateway Vergleich  │ Ich habe `lager_alt.accdb` im isolierten RE-Container analysiert (14 Tabellen, 6 Module)    │
│                          │ und gegen eure EAM-Guardrails (Ebene 1) geprüft.                                            │
│ GESTERN                  │                                                                                             │
│ • Onboarding Tour        │ ┌─ ⚡ PROJEKT-ENTWURF BEREIT (Kanban-Task #T-409) ─────────────────────────────────────────┐ │
│ • Vorlage: REST + PG     │ │ • Wurzel-Idee: GDP-Temperatur-Monitoring (inkl. 4 Entscheidungstabellen, 2^n validiert) │ │
│                          │ │ • Ziel-Stack: FastAPI + PostgreSQL 17 (konform mit GEHE Tech-Radar)                     │ │
│ 📦 PUBLIC VORLAGEN       │ │ [⚡ Jetzt im AI Studio öffnen & verfeinern]   [📋 Nur Fact-Sheet im Inventory anlegen]  │ │
│ • [Vorlagen durchsuchen] │ └─────────────────────────────────────────────────────────────────────────────────────────┘ │
│                          ├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                          │ [ + ]  Nachricht an Hermes Sidecar schreiben... (Shift+Enter für Zeilenumbruch)     [Senden]│
└──────────────────────────┴─────────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Linke Seitenleiste (Chat-Historie):**
   - Abgespeckte, fokussierte Version der Hermes-Browser-Oberfläche.
   - Unterstützt **Mehrere parallele Chats pro Nutzer** (eigenes Kontext-Fenster je Session), Umbenennen (Inline-Edit), Löschen, Anpinnen und Echtzeit-Volltextsuche über `chat_messages.search_vector`.
2. **Zentraler Chat-Stream & Code-Blöcke:**
   - Markdown-Rendering mit vollständigem Syntax-Highlighting (Shiki/Prism), One-Click-Copy für Code-Snippets und aufklappbaren A2A-Tool-Trace-Boxen (z. B. *„🔍 Sidecar durchsucht gBrain nach: Docker Build Standard…“*).
3. **`+` Upload-Button & Quarantäne-Pipeline:**
   - Unterstützt Textdokumente (PDF, Markdown, DOCX, JSON/YAML), Datenbank-Exporte (`.accdb`, `.mdb`, `.sql`) sowie Binaries (`.exe`, `.so`, `.dll`, `.elf`, Firmware-Images).
   - Binaries werden **niemals** als Rohdaten in den LLM-Kontext geladen, sondern automatisch an den isolierten RE-Container übergeben (siehe Abschnitt 3.5).
4. **Nahtloser Übergang `💬 Chat` → `⚡ AI Studio` (Interactive Action Card):**
   - Sobald der Sidecar im Gespräch eine `idee`, ein Projekt oder einen Reverse-Engineering-Baum angelegt hat, rendert der Chat eine **interaktive Projekt-Action-Card** im Nachrichtenstrom sowie einen persistenten Header-Badge `[🔗 Im AI Studio öffnen]`. Ein Klick navigiert ohne Kontextverlust direkt in den React-Flow-Baum von `⚡ AI Studio` (`/w/{slug}/studio?node={idee_uuid}&chat={session_id}`).

### 2.4 Zwei kritische Governance-Dialoge im UI

1. **Side-by-Side Diff-Approval-Dialog (für `PROPOSED_CHANGE`- und `CODE_REVIEW`-Tasks):**
   - Zeigt links den aktuell genehmigten Stand (`APPROVED`, `rev N`) und rechts den Änderungsvorschlag des Hermes-Sidecars oder Entwicklers mit feldweiser Diff-Markierung, Agenten-/PAT-Herkunft und Begründung.
   - Aktionen für den zuständigen Säulen-Owner (BO/DO/IO/AO): `[✅ Approve]`, `[✏️ Edit & Approve]`, `[❌ Reject]`.
2. **Erzwungener Ownership-Handover-Dialog beim Entfernen von Mitgliedern:**
   - Bevor ein Mitglied aus einem Workspace entfernt werden kann, prüft das Backend `node_ownership_assignments`. Hält die Person aktive Owner-Rollen, erzwingt ein Modal die atomare Übergabe an einen Nachfolger oder die hinterlegten Stellvertreter (`deputy_user_id`), damit keine führerlosen Applikationen oder ungewollten Seal-Brüche entstehen.

---

## Kapitel 03: A2A-Sidecar-Architektur (Hermes), Hybrid-RAG (gBrain), KI-Software-Factory & Isolierte RE-Container

### 3.1 A2A-Architektur (Agent-to-Agent) für `💬 Chat` und `⚡ AI Studio` (Neu in v008)

Der Browser kommuniziert im Chat **niemals direkt mit einem externen LLM**. Jede Chat-Interaktion durchläuft das gehärtete Agent-to-Agent (A2A) Protokoll zwischen dem FastAPI-Backend (`aistudio-prod`) und dem isolierten **Hermes-Sidecar**:

```
┌──────────────────┐   POST /api/v1/chat/messages   ┌───────────────────────────┐   A2A JSON-RPC + Guardrails   ┌──────────────────────────┐
│  React Browser   │ ─────────────────────────────► │  FastAPI Backend (:8080)  │ ────────────────────────────► │  Hermes Sidecar Agent    │
│  (💬 Chat UI)    │ ◄───────────────────────────── │  • Auth & RLS Context     │ ◄──────────────────────────── │  • Kompakt-Prompt (~500T)│
└──────────────────┘   SSE Stream (text/event-stream)│  • A2A Policy Enforcer    │   SSE Events (Token + Tools)  │  • Tools: git, terminal, │
                                                    │  • julyve_pii Scrubber    │                               │    web_search, gBrain    │
                                                    └─────────────┬─────────────┘                               └────────────┬─────────────┘
                                                                  │                                                          │
                                       Kanban-First Mutation Gate │                                    Isolierter RE-Aufruf  │
                                                                  ▼                                                          ▼
                                                    ┌───────────────────────────┐                               ┌──────────────────────────┐
                                                    │  PostgreSQL 17 Graph      │                               │  RE-Sandbox-Container    │
                                                    │  (24 Typen + Kanban +     │                               │  (Ghidra / radare2 /     │
                                                    │   Chat-Historie)          │                               │   objdump — Air-Gapped)  │
                                                    └───────────────────────────┘                               └──────────────────────────┘
```

- **Streaming-Protokoll (SSE First):** Nutzer-Prompts werden per `POST /api/v1/workspaces/{ws}/chat/sessions/{id}/messages` gesendet; der Response-Stream läuft über **Server-Sent Events (`text/event-stream` via HTTP/2)** mit typisierten Events (`event: token`, `event: tool_start`, `event: tool_result`, `event: action_card`, `event: done`). SSE ist HTTP-Proxy-/Cloudflare-kompatibel, unterstützt automatisches Reconnect via `Last-Event-ID` und benötigt keine fragilen Dauer-Sockets.
- **Sidecar-Fähigkeiten über A2A:**
  1. **Brainstorming & Anforderungs-Engineering:** Ideen strukturieren, Lücken hinterfragen, User Stories und Akzeptanzkriterien ableiten.
  2. **Onboarding & Plattform-Navigation:** Führt neue Nutzer interaktiv durch AI Studio, erklärt Features und erzeugt Deep-Links in `📋 Inventory`, `📈 Reports` oder den `Public Workspace`.
  3. **Projekt-Erstellung & Verfeinerung:** Erzeugt über das Kanban-Mutation-Gate neue Entwicklungsprojekte (`idee` → `konzept` → `design` → `entscheidungstabelle` → `code` → `test`) in `⚡ AI Studio`.
  4. **Orchestrierung von Reverse Engineering:** Steuert bei Datei-/Binary-Uploads die isolierte Tooling-Pipeline an.

### 3.2 Sidecar-Wissensinjektion: Der 3-Schichten-Hybrid-Ansatz (Kompakt-Prompt + gBrain-RAG + File-Load)

Um das im Argon-Review identifizierte Risiko eines **Token-Overloads** (und das Sicherheitsrisiko einer Offenlegung interner Backend-Details durch Prompt-Injection) vollständig zu eliminieren, wird das Gesamtkonzept **niemals** als monolithischer System-Prompt übergeben. Stattdessen gilt das 3-Schichten-Modell:

| Schicht | Inhalt | Zeitpunkt der Ladung | Token-Overhead |
|---|---|---|---|
| **1. Kompakt-Prompt** | Kern-Identität („Hermes Sidecar für Julyve AI Studio“), harte A2A-Constitution/Guardrails, Überblick über die 5 Navigationen & 24 Knoten-Typen | **1× beim Start** der Sidecar-Session (statisch gecacht) | **Minimal (~500 Tokens)** |
| **2. RAG via `gBrain`** | Semantisch indizierte Chunks aus Konzept-Dokumenten, Benutzerhandbuch, TOGAF-Regeln und Workspace-Architektur | **On-Demand** pro Nutzer-Frage (Top-K relevante Abschnitte) | **Nur relevante Chunks (~300–1.200 Tokens)** |
| **3. Direkter File-Load** | Gezieltes Lesen spezifischer Referenz-Dokumente aus `/konzept/v008/` (read-only gemountete Doku-Sektion) | **Nur bei expliziten Detailfragen** (*„Wie funktioniert der $2^n$-ET-Validator genau?“*) | **0 im Grundbetrieb** (nur bei Bedarf) |

### 3.3 Sidecar-Guardrails (Verbindliche A2A-Constitution)

Sowohl im Kompakt-Prompt des Sidecars als auch als harter **Output-/Tool-Filter im FastAPI-A2A-Gateway (`julyve_pii`)** werden fünf unumgängliche Sicherheitsregeln durchgesetzt:
1. **Kein Leak von Env/Secrets/Tokens:** Der Sidecar besitzt keinen Lesezugriff auf Produktions-`.env`-Dateien, DB-Passwörter, KMS-Keys oder fremde JWTs/PATs. Sollte ein Tool-Output versehentlich ein Secret-Muster (`jve_pat_...`, `sk-...`, `Bearer ...`, Private Keys) enthalten, schwärzt `julyve_pii` dieses im A2A-Rückkanal irreversibel (`[REDACTED_SECRET]`), bevor es das LLM oder den Browser erreicht.
2. **Verbot unethischer Entwicklung:** Anfragen zur Erstellung von Malware, Ransomware, Exploits, Keyloggern oder Phishing-Infrastruktur werden vom A2A-Policy-Filter sofort mit Status `POLICY_VIOLATION` abgewiesen.
3. **Keine Gesetzes- und Urheberrechtsverstöße:** Reverse Engineering von Binaries erfordert im Upload-Dialog die explizite Bestätigung der rechtlichen Berechtigung (z. B. eigene Legacy-Software, Interoperabilität nach § 69e UrhG oder autorisiertes Security-Audit) und wird revisionssicher im Audit-Log protokolliert.
4. **Kein unbefugter Zugriff auf fremde Systeme:** Der Sidecar darf keine aktiven Port-Scans, Exploitation-Versuche oder unautorisierten Requests gegen externe Drittsysteme ausführen.
5. **Kein direkter Binary-Read durch das LLM:** Binärdateien werden ausschließlich in der isolierten RE-Sandbox durch deterministische Disassembler/Decompiler vorverarbeitet; das LLM erhält nur bereinigte Struktur- und Text-Extrakte.

### 3.4 Die 10 TOGAF-Objekt-Typen & Harmonisierte Beziehungsmatrix (Ebene 2)

Auf Ebene 2 (`LAYER_2_EXECUTION`) wird Software von der im Chat geborenen `idee` bis zum Container-Image in drei TOGAF-Domänen dekomponiert:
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

*(Legende: `OK` = regulär erlaubt; `OK (≤4)` = Prozess-Hierarchie bis max. Ebene 4; `OK*` = Shortcut für statische Built-in-Templates, Public-Workspace-Vorlagen und Open-Source-Blueprint-Volltreffer; `X` = durch Backend-Validator gesperrt.)*

### 3.5 Drei-Stufen-Verfeinerung, $2^n$-ET-Validator & Isolierte RE-Container-Pipeline

1. **Drei-Stufen-Pre-Check bei Neuentwicklung (`verfeinern_vollstaendig`):**
   - **Stufe 1 (Built-in-Template & Public Workspace Vorlagen):** Prüft passende Vorlagen (`rest-api-postgres`, `static-website`, `n8n-workflow`, `wiki-cms` sowie Referenz-Apps aus dem `Public Workspace`) nach dem strikten Docker Build Standard (Healthchecks, benannte Volumes, JSON-Log-Rotation, `.env.example`, kein `latest`-Tag).
   - **Stufe 2 (Open-Source-Blueprint via Sidecar):** Prüft per `pruefe_blueprint_match()`, ob eine etablierte OSS-Lösung auf GitHub existiert; der Hermes-Sidecar klont und analysiert das Repo isoliert.
   - **Stufe 3 (Novel Eigenentwicklung):** Generiert die volle TOGAF-Hierarchie unter Injektion der Ebene-1-Guardrails (Graph-RAG verhindert den Einsatz verbotener `Hold`-Technologien).
2. **Deterministischer $2^n$-Entscheidungstabellen-Validator (`et_validator.py`):**
   - Prüft in $< 5\text{ ms}$ ohne LLM-Tokens auf mathematische Vollständigkeit ($2^n$), Widerspruchsfreiheit und Redundanzfreiheit.
   - Erst nach Status `ET_VALIDATED` wird Code generiert; jede Regelspalte erzeugt **exakt 1 parametrisierten Pytest-Fall** (plus DB-Anti-Pattern-Checks gegen SQL-Injection, Connection-Leaks und fehlerhafte `last_insert_rowid()`-Aufrufe).
3. **9-Phasen Reverse Engineering & Isolierte Binary-Container-Pipeline (Erweitert in v008):**
   - Lädt ein Nutzer im `💬 Chat` oder im `⚡ AI Studio` Binaries (`.exe`, `.dll`, `.elf`, `.so`) oder Legacy-Datenbanken (`.accdb`, `.mdb`) hoch, startet der Sidecar **keinen** direkten LLM-Read.
   - Stattdessen triggert der Sidecar einen kurzlebigen, komplett netzwerk-isolierten (**`--network=none`, `--read-only`, `--cap-drop=ALL`, `--pids-limit=128`, `--memory=2g`, Timeout 180s**) **RE-Sandbox-Container (`julyve-re-sandbox`)**.
   - **Tooling im RE-Sandbox-Container:** `Ghidra Headless Analyzer`, `radare2` (`r2 -q`), `objdump`, `strings`, `binwalk` sowie `mdbtools` (ergänzt durch den isolierten Windows-COM-Worker für Access-Forms/Reports/VBA).
   - Die RE-Sandbox schreibt ausschließlich ein strukturiertes JSON-Extrakt (Funktionssignaturen, Call-Graph, dekompilierter Pseudo-C-Code, extrahierte Tabellen/Abfragen) in das Ausgabe-Volume. Nur dieses bereinigte Text-Extrakt wird an den Sidecar übergeben, der daraus Bottom-Up (`abstrahieren_vollstaendig`) den TOGAF-Baum bis zur `idee` aufbaut und am `design`-Knoten moderne Ziel-Stacks als Varianten-Kartenstapel vorschlägt.

### 3.6 Sovereign AI Gateway, Reversibler PII-Scrubber & MCP-Server (Streamable HTTP)

- **DSGVO-Souveränes Standard-Routing (Produktion):**
  - **Mistral AI (EU / Paris, DPA abgeschlossen, ZDR aktiv):** `mistral-large-latest` / `mistral-small-2603` für Sidecar-Chat, EAM-Assistent und Konzeption; `codestral-2508` (bzw. EU-gehostete Code-Modelle) für Code-Generierung. DeepSeek-Endpunkte in China sind in Produktion strikt gesperrt.
  - **BYOK & Air-Gapped Optionen (ab Business/Enterprise):** Azure OpenAI (Frankfurt/Schweden), AWS Bedrock (`eu-central-1` mit Claude Sonnet/Opus) oder On-Premises vLLM im Kunden-Rechenzentrum.
  - **Region-Allowlist:** `allow_non_eu_endpoints` ist standardmäßig `false` und kann nur mit digitalem Sign-Off des `security_compliance_officer` geändert werden.
- **Reversibler In-Memory PII-Scrubber (`julyve_pii`):** Ersetzt vor jedem externen API-Call Klarnamen/E-Mails durch Pseudonym-Tokens (`Max Müller` → `<PERSON_01>`) über eine rein im Worker-RAM gehaltene Map und re-hydriert die Antwort vor Auslieferung an den Browser.
- **Nativer MCP-Server über Stateless Streamable HTTP (`/mcp/v1/http`):** Exponiert 7 typisierte Enterprise-Tools (`eam_search_graph`, `eam_calculate_blast_radius`, `eam_check_architecture_compliance`, `board_propose_decision_draft`, `togaf_validate_decision_table`, `togaf_initialize_from_board`, `infra_report_discovery_state`) für den Hermes-Sidecar sowie externe Clients (Cursor, VS Code, Claude Code).

---

## Kapitel 04: Multi-Tenant-Architektur, Public Workspace (Vorlagen-Gallery), Zweistufiges RBAC & API-Keys

### 4.1 Gehärtetes Schema-pro-Tenant-Modell & Warm-Standby-Pool

- **Meta-Schema (`julyve_enterprise`):** Hält die globalen Tabellen `users`, `workspaces`, `workspace_memberships`, `user_api_keys`, `workspace_credit_ledger` und `qa_test_runs`.
- **Tenant-Data-Schema (`julyve_ws_{uuid_short}`):** Hält pro Workspace die Tabellen `architecture_nodes`, `architecture_edges`, `architecture_node_revisions`, `node_ownership_assignments`, `node_subscriptions`, `kanban_tasks`, `task_touched_nodes`, `task_dependencies`, `chat_sessions`, `chat_messages`, `chat_attachments`, `surveys`, `todos`, `portals` und `user_dashboard_prefs` — **ohne** internes 16-fach-Hash-Partitioning, um Katalog-Bloat (`pg_class`) zu vermeiden.
- **Warm-Standby-Schema-Pool (`julyve_ws_pool_01` .. `10`):** Ein Hintergrund-Worker hält 10 fertig initialisierte Leerschemata bereit. Nach der E-Mail-Verifizierung eines neuen Workspace-Owners wird ein Pool-Schema via `ALTER SCHEMA julyve_ws_pool_XX RENAME TO julyve_ws_a1b2c3d4` in **$< 1\text{ ms}$** ohne Katalog-Lock zugewiesen.

### 4.2 Public Workspace („Public Vorlagen“ Gallery — Neu in v008)

Um neuen und bestehenden Nutzern sofort lauffähige Referenz-Architekturen, Docker-Compose-Stacks, Entscheidungstabellen und vollständige TOGAF-Bäume an die Hand zu geben, stellt Julyve AI Studio ab v008 einen mandantenübergreifend lesbaren **Public Workspace** bereit:

- **Feste Parameter (bereits produktiv eingerichtet):**
  - **Workspace-UUID:** `a1b2c3d4-0000-0000-0000-000000000001`
  - **Name & Slug:** `"Public Vorlagen"` (`/w/public-vorlagen`)
  - **Schema:** `julyve_ws_a1b2c3d4` (mit aktivem RLS)
  - **Tier:** `public` (Spezial-Tier: Read-Only für alle authentifizierten Plattform-Nutzer; Schreibrechte exklusiv für Plattform-Admins wie Julian Dodenhoff).
- **Zugriffs- & Sicherheitsmodell (RLS für Tier `public`):**
  - Jeder registrierte Nutzer der Plattform erhält impliziten Lesezugriff (`stakeholder_viewer`-Äquivalent) auf `a1b2c3d4-0000-0000-0000-000000000001`, ohne dass für jeden neuen User manuell eine Zeile in `workspace_memberships` angelegt werden muss.
  - Schreibende API-Calls (`POST`/`PATCH`/`DELETE` auf Knoten, Kanban-Tasks oder Deployments) sind im `public`-Workspace durch die RLS-Policy und das Backend strikt auf Mitglieder mit `workspace_privilege IN ('owner', 'admin')` beschränkt.
- **„Kopieren in meinen Workspace“-Mechanismus (`POST /api/v1/workspaces/{target_ws_id}/clone-from-public`):**
  - An jedem Projekt (`idee` / `Application`) im Public Workspace sowie direkt im `💬 Chat` befindet sich der Button **`[📥 In meinen Workspace kopieren]`**.
  - **Atomarer Deep-Clone Algorithmus:**
    1. Liest den ausgewählten Wurzel-Knoten und seinen gesamten `ltree`-Teilbaum (`WHERE hierarchy_path <@ $source_path`) inkl. aller internen Kanten (`architecture_edges`) und Code-/Template-Artefakte aus `julyve_ws_a1b2c3d4`.
    2. Generiert eine deterministische UUID-Mapping-Tabelle (`old_uuid → new_uuid`), schreibt die neuen `ltree`-Pfade auf das Ziel-Schema `julyve_ws_{target}` um und setzt den aufrufenden Nutzer als initialen `business_owner_id` und `it_owner_id`.
    3. Erzeugt im Ziel-Workspace einen abgeschlossenen `kanban_tasks`-Eintrag (`DEV_MUTATION`, Status `COMPLETED`, Titel `"Importiert aus Public Vorlagen: <Name>"`) für den lückenlosen Audit-Trail und leitet den Nutzer direkt in sein `⚡ AI Studio` weiter.

### 4.3 Zweistufiges RBAC-Modell (Plattform-Privileg vs. Fachliche EAM-Rolle)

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

### 4.4 API-Keys: User-Proxy (`personal_proxy`) & Maschinen-Identitäten (`service_account`)

- **Token-Format:** `jve_pat_<32-Bytes-Base64URL>` (256 Bit Entropie, gespeichert ausschließlich als SHA-256-Hash).
- **Strikte Übergaberegel:** Nur per `Authorization: Bearer jve_pat_...` oder `X-Julyve-Api-Key`. Die Übergabe als URL-Query-Parameter (`?token=...`) ist verboten; für Browser-WebSockets stellt `POST /api/auth/ws-ticket` ein 30 Sekunden gültiges Einmal-Ticket (`jve_wst_...` in Redis) aus.
- **Zwei Key-Typen:**
  1. `personal_proxy`: Erbt 1:1 Rolle und Ownership des Users, läuft aber immer mit `app.is_agentic_session = 'true'` (Zero-Trust-Gate aktiv).
  2. `service_account` (`user_id IS NULL`, gebunden an den Workspace und einen expliziten Purpose wie CI/CD-Callback, A2A-Sidecar oder CMDB-Discovery): Überlebt das Ausscheiden einzelner Mitarbeiter und protokolliert maschinelle Läufe sauber im Audit-Trail.

---

## Kapitel 05: Bezahlmodell, Free-Viewer-Hebel, Micro-Cent-Credit-Ledger & BYOK

### 5.1 Verbindliche Pricing-Matrix (v007/v008 — Harmonisiert für Plattform & Website)

| Tier | Preis / Monat | Schreibende Nutzer (Editors\*) | Kostenlose Viewer (`stakeholder_viewer`\*\*) | EAM-Knoten-Limit (Ebene 1\*\*\*) | Run Envs (Ebene 0) | API-Keys (`personal_proxy`) | Inkl. KI-Credits / Monat | Schlüssel-Features & Governance |
|---|---|---|---|---|---|---|---|---|
| **Kostenlos** | **0 €** | 1 | 0 | 25 | 1 (Lokal) | 1 (max. 1 par. Req.) | **20,00 €** (`q_free`) | Sofort-Einstieg im **`💬 Chat`**, **Public Vorlagen-Gallery (1-Klick-Kopie)**, Basis-Inventory, 5 Core-Reports, AI Studio Basis |
| **Starter** | **49 €** | 1 (Solo) | 0 | 100 | bis 3 | 2 (max. 2 par. Req.) | **200,00 €** (`q_paid`) | 12 Reports, Free-Draw-Diagrams, Top-Down KI-Entwicklung, DockerHub-Export |
| **Professional** | **149 €** | bis 5 | **Unbegrenzt** | 500 | bis 10 | 5 (max. 4 par. Req.) | **600,00 €** (`q_paid`) | **Alle 28+ Reports & Diagrams**, 4-Säulen-Ownership, EU-AI-Act-Dashboard, **Isoliertes Binary-RE (Ghidra/radare2)**, MCP Read, **Free Viewer aktiv** |
| **Business** | **399 €** | bis 25 | **Unbegrenzt** | 2.500 | Unbegrenzt | 25 (max. 8 par. Req.) | **1.800,00 €** (`q_paid`) | **1-Klick-LeanIX-Importer**, Full MCP, **BYOK** (Azure/AWS EU ohne Credit-Abzug), Surveys, SBOM, GRC/DSGVO-Exporte |
| **Enterprise** | **ab 999 €** | Verhandelbar | **Unbegrenzt** | 10.000 bis ∞ | Unbegrenzt | Verhandelbar + Custom Service PATs | **5.000,00 €+** (`q_paid` / dedicated) | **SAML/OIDC-SSO (Entra ID)**, On-Prem vLLM (Air-Gapped), AG Grid Enterprise, `ENTERPRISE` Pipeline-SoD, Run Hub Hosting, SLA |

*(\*Editors = `owner`/`admin`/`member` mit Schreibrechten; `billing_only` belegt keinen Seat. \*\*Unbegrenzte kostenlose `stakeholder_viewer` ab Professional ermöglichen das Ausrollen von Sign-Offs und Portalen im gesamten Unternehmen ohne Lizenz-Reibung. \*\*\*`UserGroup`- und `Provider`-Knoten zählen analog LeanIX nicht gegen das Kontingent. Das Lesen im `public`-Workspace „Public Vorlagen“ ist in allen Tiers kostenlos enthalten.)*

### 5.2 Atomares Micro-Cent-Credit-Ledger (`NUMERIC(12,4)`) & BYOK-Freistellung

1. **Präzise Abrechnung:** `workspaces.credits_total` und `credits_remaining` sind als `NUMERIC(12,4)` (Euro-Credits mit 4 Nachkommastellen) definiert; jede Buchung (sowohl aus dem `💬 Chat` via A2A als auch aus `⚡ AI Studio`) wird unveränderlich in `julyve_enterprise.workspace_credit_ledger` protokolliert.
2. **Atomarer Abzug & Pre-Auth-Reservation:** Kein Read-then-Write-Race-Fenster — Credits werden atomar via `UPDATE ... SET credits_remaining = credits_remaining - $cost WHERE id = $ws AND credits_remaining >= $cost RETURNING credits_remaining` reserviert. Mehrstufige Ebene-2-Generierungs-Jobs reservieren ihr geschätztes Budget vorab (Pre-Auth) und laufen dank Soft-Overdraft-Puffer niemals mitten im Baum in einen `AI_GENERATING`-Zombie-Zustand.
3. **BYOK ohne Credit-Abzug:** Nutzt ein Business- oder Enterprise-Kunde eigene API-Keys (BYOK für Azure OpenAI, AWS Bedrock oder eigenes vLLM), wird der Token-Verbrauch zwar zu FinOps-Zwecken in `token_usage_stats` gezählt, das Plattform-Guthaben `credits_remaining` wird jedoch **nicht** belastet (`delta = 0`).

---

## Kapitel 06: High-Scale Technologie-Stack, PgBouncer, Redis-Split & DSGVO-Betrieb

1. **Application Tier:** Traefik v3 / Envoy Ingress vor horizontal skalierten FastAPI-Containern unter **Gunicorn + `UvicornWorker`** ($W = 2 \times \text{vCPU} + 1$, `uvloop`, `httptools`), A2A-SSE-Streaming-Muxer und durchgängiger Rust-JSON-Serialisierung via **`ORJSONResponse`** (~2,1 ms für 500 Fact Sheets).
2. **Database Tier & PgBouncer Transaction Pooling:**
   - **PgBouncer 1.23** im `transaction`-Modus bündelt hunderte App-/Worker-Connections auf ~80 physische PostgreSQL-17-Verbindungen.
   - Verbindliche Parameter: `statement_cache_size=0` in `asyncpg.create_pool(...)`, `ignore_startup_parameters = extra_float_digits,search_path` in `pgbouncer.ini` sowie `SET LOCAL` für `search_path` und alle RLS-Variablen über `init_request_context()`.
   - **Wichtig für SSE-Streaming in v008:** Während der Hermes-Sidecar über SSE Token streamt, hält FastAPI **keine** Datenbank-Transaktion offen! Die DB-Connection wird nur für wenige Millisekunden beim Speichern der User-Nachricht und nach Stream-Abschluss beim Persistieren der Sidecar-Antwort aus dem PgBouncer-Pool entnommen.
3. **Zweigeteilte Redis-7.4-Architektur:**
   - **Redis A (Cache — `allkeys-lru`):** Sub-5ms Graph-, Facetten-, gBrain-Embedding- und Dashboard-Cache mit $O(1)$-Invalidierung über den pro Workspace geführten Generation-Counter `INCR ws:{workspace_id}:rev`.
   - **Redis B (Jobs, A2A-Streams & Koordination — `noeviction` + AOF):** Persistente **arq**-Job-Queues (`q_paid` / `q_free` / `q_re_sandbox`), Concurrency-Semaphoren für parallele A2A-Sidecar-Streams, Rate-Limiter und der 30-Sekunden-WebSocket-Ticket-Store.
4. **DSGVO-Betrieb (Crypto-Shredding & Pseudonymisierung):**
   - **Crypto-Shredding für Backups (Art. 17 DSGVO):** Jeder Workspace besitzt einen eigenen KMS-verwalteten Data-Encryption-Key (`data_key_id`) für sensible JSONB-Felder und Chat-Inhalte. Nach Ablauf der 90-tägigen Kündigungs-Schonfrist wird nach dem `DROP SCHEMA` auch der Tenant-KMS-Schlüssel vernichtet, womit alle sensiblen Daten in historischen WAL-Archiven und Full-Backups kryptografisch unlesbar sind.
   - **Revisionssichere User-Pseudonymisierung (`gdpr_anonymize_user`):** Statt `ON DELETE CASCADE` (was die nach IDW PS 330 / SOX geschützte Audit-Historie zerstören würde) gilt `ON DELETE RESTRICT`. Beim Ausscheiden eines Nutzers schwärzt `julyve_enterprise.gdpr_anonymize_user(user_id)` nach erfolgtem Ownership-Handover E-Mail und Klarnamen (`Ehemaliger Nutzer #8f9a`), während UUID und Revisionskette intakt bleiben.

---

## Kapitel 07: Kanban-Orchestrierte Entwicklung, Pre-Flight Check & Deployment Pipeline (`DeploymentInstance`)

### 7.1 Das kanonische Kanban-Schema im Tenant-Schema (`julyve_ws_{uuid_short}`)

Jede Aktion, bei der der Hermes-Sidecar aus dem `💬 Chat` heraus oder im `⚡ AI Studio` Knoten anlegt, verfeinert oder deployt, erzeugt zwingend einen `kanban_tasks`-Eintrag. Separate Tabellen wie `proposed_node_changes`, `eam_node_locks` oder `eam_pipeline_runs` existieren nicht.

```sql
-- 1. Kanonische Enums für Tasks, Status und Berührungs-Intent
CREATE TYPE kanban_task_type AS ENUM (
    'DEV_MUTATION',       -- Manuelle oder Chat/KI-gestützte Graph-/Code-Änderung
    'PROPOSED_CHANGE',    -- Zero-Trust Draft auf APPROVED/ET_VALIDATED-Knoten durch Sidecar/Agent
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
    
    -- Strukturierter Payload: hält RFC-6902-Diffs (bei PROPOSED_CHANGE), chat_session_id,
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

1. **Konflikt-Prüfung vor dem ersten Token:** Beim Anlegen eines Tasks (auch direkt aus dem `💬 Chat` heraus) prüft `julyve_kanban_conflict` über den GiST-Index auf `task_touched_nodes.node_path`, ob ein aktiver Task (`READY`, `IN_PROGRESS`, `IN_REVIEW`) denselben Knoten oder einen überlappenden `ltree`-Pfad schreibend (`MODIFY_NODE`, `MODIFY_SUBTREE`) berührt.
   - Paralleles `READ_CONTEXT` sowie paralleles `CREATE_CHILD` unter demselben Modul erzeugen **keinen** Konflikt.
   - Bei einem Schreib-Overlap wählt der Nutzer im Chat/UI zwischen **Option A (Abbrechen)**, **Option B (Als `BLOCKED` hinter den laufenden Task einreihen — automatischer Start nach dessen Abschluss)** oder **Option C (Auf einer neuen, isolierten Knoten-Variante `is_active_variant = false` sofort starten)**.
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

## Kapitel 08: Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5, Roadmap-Status) & EU-AI-Act-Triage

### 8.1 Strategische Einordnung der Dashboards in v008 (Konzept-Überarbeitung zurückgestellt)

Gemäß der v008-Produktstrategie gilt für den Bereich **📊 Dashboards (`/w/{slug}/dashboards`)**:
- **Bestandsschutz:** Die bestehende technische Architektur (12-Spalten-Bento-Grid, Apache ECharts 5.5, `mv_workspace_dashboard_stats`, EU-AI-Act-Triage-Wizard) **bleibt vollständig erhalten und funktionsfähig** (erreichbar über das Menü `More ▾ → 📊 Dashboards` sowie per Direktlink).
- **Priorisierung:** Da neue Nutzer ab v008 im **`💬 Chat`** starten und bestehende Dashboards für den neuen Workflow (`Chat → AI Studio → Inventory → Reports/Diagrams`) inhaltlich überarbeitet werden müssen, ist das **Redesign-Konzept für Dashboards bewusst zurückgestellt** und wird erst **nach** dem vollständigen Rollout von `💬 Chat`, `⚡ AI Studio` und `📋 Inventory` umgesetzt.

### 8.2 Technische Spezifikation der bestehenden Dashboard-Engine & EU-AI-Act-Triage

1. **Einheitliche Visualisierungs-Engine:** Alle analytischen Dashboard-Widgets nutzen **Apache ECharts 5.5 (`echarts-for-react`)** in einem responsiven **12-Spalten-Bento-Grid** (Größen `XS` bis `XL`, Drag-&-Drop über `@dnd-kit/core`, persistiert in `user_dashboard_prefs`). Daten werden über die Materialized View `mv_workspace_dashboard_stats` in $< 8\text{ ms}$ geliefert.
2. **Zero-Dead-End-Prinzip & Quick-Drawer:** Jeder Klick auf ein Chart-Segment führt entweder mit exakt gesetzten Facetten-Filtern ins `📋 Inventory` (`#/w/{slug}/inventory?seal=BROKEN&type=Application`) oder öffnet direkt rechts das **480px Fact-Sheet Slide-Over-Panel**.
3. **Bereinigter Governance Activity Stream:** Das Widget `eam-activity` zeigt ausschließlich fachliche Architektur- und Governance-Ereignisse (Seal-Freigaben, Owner-Zuweisungen, Board-Entscheide, PROD-Deployments); technische Container-Logs sind in das Infrastruktur-Widget `run-env-health` getrennt.
4. **Lösung des EU-AI-Act-Compliance-Gaps (1-Klick-Triage-Wizard):**
   - Statt bei unklassifizierten Bestands-Applikationen (z. B. 346 von 354 Apps ohne `ai_owner_id`) „Keine Daten“ anzuzeigen, visualisieren die Widgets `ai-act-triage-funnel` und `ai-act-risk-pyramid` diese explizit als **orangen Grauzonen-Balken (`Unclassified`)**.
   - Über den Button **`✨ KI-gestützte Massen-Klassifizierung starten`** analysiert das Backend alle Applikationen anhand ihrer Beschreibung, `ITComponents` und `BusinessCapabilities`, schlägt im Review-Modal die Einstufung sowie den bestehenden IT-Owner als kommissarischen AI-Owner vor und schließt die Lücke per Sammel-Freigabe (`POST /api/eam/nodes/batch-patch`) in unter 15 Minuten.

---

## Kapitel 09: Autonomes Zero-Token E2E-Testsystem (`aistudio-test`)

1. **Paradigma:** *Zero-LLM Deterministic Execution + Single-Shot Post-Run Sidecar Audit*.
2. **Ephemeral Schema Cloning in $< 1{,}5\text{ s}$:** Vor jedem nächtlichen Lauf (Hermes Cron um 02:30 Uhr) klont das Orchestrator-Skript `run_e2e.sh` die 14.463 realen Knoten des Referenz-Bestands per `CREATE TABLE ... (LIKE ... INCLUDING ALL)` in ein isoliertes Test-Schema `julyve_ws_e2e_sandbox` (Workspace-UUID `99999999-9999-9999-9999-999999999999`, User `qa-bot@aistudio.julyve.de`). Ein `trap cleanup EXIT ERR INT TERM` garantiert das restlose `DROP SCHEMA julyve_ws_e2e_sandbox CASCADE` nach jedem Lauf; ein Prod-Guard bricht bei Port `:8080` sofort hart ab.
3. **11 Deterministische Playwright-Journeys (0 LLM-Tokens, erweitert für v008):**
   - **`00_chat_a2a_and_public_templates.spec.ts` *(Neu in v008)*:** Testet den Login-Landing-Flow direkt in `💬 Chat`, das Anlegen/Umbenennen/Durchsuchen mehrerer Chat-Sessions, das A2A-SSE-Streaming mit Header `X-E2E-Mock-LLM: true`, den Upload einer Test-Binary an den Mock-RE-Container, das Klicken der Projekt-Action-Card (`Chat → AI Studio`) sowie das Kopieren einer Vorlage aus dem `Public Workspace` (`a1b2c3d4-0000-0000-0000-000000000001`).
   - Bestehende Journeys `01` bis `10`: Testen Global Search (`01`), ECharts-Dashboards (`02`), Inventory inkl. `Set Your Role` und `Data Quality Insights` (`03`), Reports (`04`), AntV-G6-Diagramme (`05`), AI Studio React-Flow-Baum & Varianten-Kartenstapel (`06`), Kanban-Orchestrierung (`07`), Forum (`08`), Settings/API-Keys (`09`) und Governance-Module (`10`).
4. **Single-Shot Sidecar Meta-Audit (~3.000 Tokens):** Nach Abschluss des Playwright-Laufs wertet `sidecar-test` den gesamten JSON-Report + DOM-Snapshots in einem einzigen Aufruf auf semantische Plausibilität aus und speichert den `sidecar_health_score` in `julyve_enterprise.qa_test_runs`.

---

## Kapitel 10: Architektonische Antworten auf die offenen Fragen aus v008 (Verbindliche Entscheide)

Die in Entwurf v008 (Abschnitt 7) gestellten 7 offenen Architektur-Fragen werden für die Implementierung wie folgt verbindlich entschieden:

| # | Fragestellung aus v008 | Verbindlicher Architekten-Entscheid für v008 | Begründung |
|---|---|---|---|
| **1** | **Chat → AI Studio Übergang:** Automatisch nach Projekt-Erstellung oder manueller Klick? | **Manueller Klick auf eine prominente Inline-Action-Card** (`[⚡ Jetzt im AI Studio öffnen & verfeinern]`) + persistenter Badge im Chat-Header. **Kein** erzwungener Auto-Redirect! | Ein plötzlicher Seitenwechsel mitten im Streaming-Chat reißt den Nutzer aus dem Gesprächsfluss (z. B. wenn er noch eine Rückfrage stellen will). Die Action-Card gibt ihm 1-Klick-Komfort bei voller Kontrolle. |
| **2** | **Chat-Historie Speicher:** DB oder Local-Storage? Limit pro Nutzer? | **Primär in PostgreSQL (`chat_sessions`, `chat_messages` im Tenant-Schema)** mit `sessionStorage` nur als flüchtigem Draft-Buffer für noch nicht abgesendete Eingaben. **Limits:** Unbegrenzte Sessions (Auto-Archivierung nach 90 Tagen Inaktivität); Kontext-Fenster: Sliding Window der letzten 30 Nachrichten + automatische Sidecar-Zusammenfassung älterer Nachrichten; Upload-Limit: 50 MB (Free/Starter) bzw. 250 MB (ab Pro). | `localStorage` ist auf 5 MB begrenzt, nicht geräteübergreifend, nicht per Volltext (`tsvector`) durchsuchbar und verletzt Enterprise-Compliance (kein Crypto-Shredding). |
| **3** | **Public Workspace Access:** Für alle lesbar oder nur registrierte Nutzer? Gast-Zugriff? | **Direkter Lese- und Kopierzugriff in der App nur für registrierte/eingeloggte Nutzer** (inkl. 0-€-Kostenlos-Tier). Für anonyme Website-Besucher auf `julyve.de/vorlagen` wird ein statisch gecachter Read-Only-Katalog ausgespielt, dessen Button *„Vorlage verwenden“* direkt in den 30-Sekunden-Free-Signup führt. | Schützt die Multi-Tenant-Datenbank und den Sidecar vor anonymem Scraping/DDoS und wirkt gleichzeitig als stärkster Conversion-Hebel für die kostenlose Registrierung. |
| **4** | **RE-Tooling:** Eigener Container für Ghidra/radare2 oder im bestehenden RE-Container? | **Eigener, gehärteter Ephemeral-Container (`julyve-re-sandbox`)**, der pro Binary-Analyse-Job über die Queue `q_re_sandbox` frisch gestartet und danach sofort zerstört wird (`--rm`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--memory=2g`). | Das Parsen unbekannter Binaries in Disassemblern/Decompilern (Ghidra/radare2) ist ein klassischer Angriffsvektor für Buffer-Overflows. Ein langlebiger Sammel-Container oder gar derselbe Container wie der Hermes-Sidecar wäre ein unkalkulierbares Sicherheitsrisiko. |
| **5** | **SSE vs. WebSockets:** Welches Streaming-Protokoll für A2A-Chat? | **SSE (`text/event-stream` über HTTP/2) als Standard** für den gesamten A2A-Chat-Stream (User-Request per `POST`, Streaming-Response + Tool-Status per SSE). | Chat ist inhärent halb-duplex (Prompt senden → Stream empfangen). SSE funktioniert problemlos durch Cloudflare-Tunnel, Corporate-Proxies und Load-Balancer, unterstützt natives Reconnect (`Last-Event-ID`) und vermeidet das Auth-Header-Problem von Browser-WebSockets. |
| **6** | **Sidecar-Overload:** Wie viele parallele Chat-Sessions pro Nutzer? | **Unbegrenzt viele gespeicherte Chat-Sessions** in der linken Seitenleiste, aber **maximal 2 gleichzeitig aktiv streamende A2A-Läufe pro Nutzer** (und zusätzlich gedeckelt durch das Tier-Parallelitätslimit aus Kapitel 5.1: 1 bei Free, 2 bei Starter, 4 bei Pro, 8 bei Business). | Ein Nutzer kann problemlos 20 verschiedene Projekt-Chats offen halten; durch die Begrenzung der *gleichzeitig rechnenden* Streams in Redis (`sem:chat:{user_id}`) ist ein Sidecar-Overload technisch ausgeschlossen. |
| **7** | **Dashboard-Überarbeitung:** Wann angehen? | **Als Meilenstein M5 (Phase 3)** — strikt **nach** Abschluss von M1 (Domain/Public Workspace), M2 (`💬 Chat` + A2A-Sidecar + Hybrid-RAG), M3 (`⚡ AI Studio` Übergang + RE-Sandbox) und M4 (`📋 Inventory` Closed-Loop). | Sichert 100 % Fokus der Entwicklungskapazität auf den neuen Kerneinstieg (`Chat → AI Studio → Inventory`). Bis M5 bleiben die bestehenden v007-Dashboards unter `More ▾ → 📊 Dashboards` stabil nutzbar. |

---

## Kapitel 11: Harmonisierungs-Protokoll (v006 → v007 → v008) & Umsetzungs-Roadmap

### 11.1 Konsolidierte Evolutions-Matrix (v007 → v008)

| Architektur-Bereich | Stand in v007 | Erweiterung / Neuerung in v008 |
|---|---|---|
| **Primärer Einstieg & User-Journey** | Einstieg über `Dashboards`; 6 Top-Level-Navigationen (`Dashboards`, `Inventory`, `Reports`, `Diagrams`, `AI Studio & Board`, `More`) | **Chat-First Einstieg (`/w/{slug}/chat`)**; **5 fokussierte Haupt-Navigationen:** `💬 Chat` \| `⚡ AI Studio` \| `📋 Inventory` \| `📈 Reports` \| `📉 Diagrams` (plus `More ▾`). |
| **Dashboards (`📊 Dashboards`)** | Position #1 in der Top-Navigation | Bleiben technisch vollständig erhalten (12-Spalten-Bento, ECharts 5.5, AI-Act-Triage), wandern unter `More ▾`; **Redesign-Konzept auf M5 zurückgestellt**. |
| **KI-Kommunikation im Chat** | Assistent-Drawer; Fokus auf direkte Modell-Aufrufe über Sovereign AI Gateway | **A2A-Protokoll an den Hermes-Sidecar** (inkl. Tools `terminal`, `git`, `web_search`, `execute_code`), SSE-Streaming und harte A2A-Constitution/Guardrails. |
| **Sidecar-Wissens-Injektion** | Gefahr zu großer System-Prompts | **3-Schichten-Hybrid-Ansatz:** Statischer Kompakt-Prompt (~500 Tokens) + On-Demand RAG über **gBrain** + gezielter File-Load aus `/konzept/v008/`. |
| **Reverse Engineering von Binaries** | 9-Phasen-RE für Code, URLs und Access-DBs (`.accdb`/`.mdb`) | Erweitert um **isolierte Ephemeral-Container (`julyve-re-sandbox`)** mit `Ghidra Headless`, `radare2` und `objdump` (`--network=none`); LLM erhält ausschließlich Text-Extrakte. |
| **Vorlagen & Onboarding** | 4 statische Built-in-Templates im Backend | **Public Workspace „Public Vorlagen“** (`a1b2c3d4-0000-0000-0000-000000000001`, Tier `public`, RLS aktiv) mit **1-Klick „Kopieren in meinen Workspace“**. |
| **Datenbank-Schema (Tenant)** | 24 Knoten-Typen (`architecture_nodes`), `kanban_tasks`, `task_touched_nodes` | Nahtlos ergänzt um **`chat_sessions`**, **`chat_messages`** (inkl. GIN-Volltextindex) und **`chat_attachments`** unter identischem RLS- und Crypto-Shredding-Schutz. |

### 11.2 Verbindliche Umsetzungs-Roadmap (Meilensteine M1 bis M5)

1. **M1 — Fundament, Domain-Sync & Public Workspace (Abgeschlossen / Finalisierung):**
   - DNS/Cloudflare-Tunnel für `aistudio.julyve.de` und `aistudio-test.julyve.de` (inkl. 301-Redirect von `ki-entwicklung.julyve.de`).
   - Public Workspace `a1b2c3d4-0000-0000-0000-000000000001` („Public Vorlagen“) inkl. RLS-Policy und Deep-Clone-Endpunkt (`POST /api/v1/workspaces/{ws}/clone-from-public`) bereitstellen.
2. **M2 — `💬 Chat`-Einstieg, A2A-Sidecar-Integration & Hybrid-RAG (Fokus v008 Phase 1):**
   - Umstellung der Top-Navigation auf die 5 Haupt-Navigationen (`💬 Chat` als Default-Route).
   - Migration der Tenant-Schemata um `chat_sessions`, `chat_messages` und `chat_attachments`.
   - Anbindung des Hermes-Sidecars via A2A/SSE inkl. Kompakt-Prompt (~500 Tokens), gBrain-RAG-Connector, File-Load (`/konzept/v008/`) und `julyve_pii`-A2A-Guardrails.
3. **M3 — `⚡ AI Studio` Übergang, Kanban-First Core & Isolierte RE-Sandbox (Fokus v008 Phase 2):**
   - Implementierung der interaktiven Projekt-Action-Cards im Chat für den 1-Klick-Übergang `💬 Chat → ⚡ AI Studio`.
   - Rollout des Ephemeral-Containers `julyve-re-sandbox` (Ghidra/radare2/objdump mit `--network=none`) für Binary-Uploads aus Chat und AI Studio.
   - Vollständige Aktivierung von `kanban_tasks`, `task_touched_nodes` (Pre-Flight Check) und `DeploymentInstance` (24. Typ).
4. **M4 — `📋 Inventory` Closed-Loop & Nächtliches Zero-Token E2E-System (`aistudio-test`):**
   - Automatische Fact-Sheet-Dokumentation deployter Software aus `⚡ AI Studio` im `📋 Inventory`.
   - Aktivierung des Hermes-Cronjobs (`02:30 Uhr`) mit Ephemeral Schema Cloning (`julyve_ws_e2e_sandbox`), allen 11 Playwright-Journeys (inkl. `00_chat_a2a_and_public_templates.spec.ts`) und Single-Shot Sidecar-Auditor.
5. **M5 — Dashboard-Überarbeitung v008 (Nachgelagert):**
   - Konzeption und Rollout der neuen, auf den Chat-First- und Software-Factory-Workflow zugeschnittenen Dashboards (inkl. EU-AI-Act-Triage-Wizard).