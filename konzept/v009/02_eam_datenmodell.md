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

### 1.4.1 Quality Seal Gate Erweiterung (v009): AST-Linting & Compliance Floor

Ab v009 prüft das Quality Seal Gate nicht nur die Ownership-Vollständigkeit, sondern zusätzlich zwei weitere Invarianten:

1. **AST-Linting bei Template-Override:** Wird ein Code-Template auf Projekt- oder Workspace-Ebene überschrieben (siehe Kapitel 12.3.2), prüft ein Policy-Linter vor dem Commit ins GitOps-Repository, ob die AST-Struktur des überschriebenen Templates alle Pflicht-Assertions erfüllt. Dies verhindert, dass ein Override den regulatorischen Mindeststandard (Compliance Floor) deaktiviert — z. B. Entfernen des `require_human_approval_token`-Decorators oder der PII-Verschlüsselungs-Hooks.
2. **Compliance Floor-Guardrail:** Das Gate verifiziert maschinell, dass alle vier Layer (0-3) der agent-native Software intakt sind und kein Template-Override gegen den Compliance Floor verstoßen hat. Ein Artefakt ohne validierte Layer-0-PII-Tagging oder ohne Layer-2-Human-Approval-Gate kann nicht `APPROVED` erhalten.

### 1.4.2 `pii_classification` auf `datenmodell` (v009)

Der Ebene-2-Typ `datenmodell` besitzt ab v009 zwingend den Classifier `pii_classification` auf jedem Attribut. Der Code-Generator (Kapitel 12, Layer 0) erzeugt daraus automatisch Datenbank-Verschlüsselung, Maskierungs-Filter für Logs, Consent-Validatoren und Cron-basierte Lösch-Routinen (Data Minimization nach DSGVO Art. 5/17/25).

| `pii_classification` Wert | Generierte Enforcement |
|---|---|
| `none` | Keine Sonderbehandlung |
| `personal` | Transparent Field Encryption (AES-256-GCM), Log-Maskierung, Retention-Worker |
| `special_category` | Zusätzlich: Consent-Token-Pflicht vor Lesezugriff, Envelope-KMS-Verschlüsselung, erweiterter Audit-Trail |

Dies verknüpft die Data Owner-Verantwortung (Säule 2) mit der generierten Code-Ebene: Der Data Owner klassifiziert zur Entwurfszeit, der generierte Code setzt diese Klassifizierung deterministisch um.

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
