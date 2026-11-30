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

> **v009 Brücke zu Kapitel 12 (Agent-native Software):** Die `DeploymentInstance` auf Ebene 0 nimmt die **Orchestrator-neutrale Declarative Deployment Spec (ODDS)** entgegen, die Layer 2 als Teil der agent-native Software generiert. ODDS ist ein kanonisches, plattformunabhängiges Format (kein K8s-Manifest), das erst auf Ebene 0 durch austauschbare Treiber in das konkrete Zielsystem übersetzt wird (Kubernetes, Docker Compose, AWS ECS, Nomad, Bare-Metal). Die `DeploymentInstance` trackt anschließend den Laufzeitzustand (`operational_status`, `drift_status`) und kommuniziert mit den generierten Layer-1- und Layer-3-Endpunkten (`/_agent/self`, `/_agent/state`) der laufenden Software.

|- **Pflichtfelder in `architecture_nodes.custom_fields`:** `version_tag` (`"v1.2.0"`), `environment_stage` (`DEV` | `TEST` | `STAGING` | `PROD` | `DR`), `operational_status` (`RUNNING` | `STARTING` | `STOPPED` | `DEGRADED` | `CRASH_LOOP` | `UNKNOWN`), `drift_status` (`IN_SYNC` | `VERSION_DRIFT` | `CONFIG_DRIFT` | `MISSING_IN_RUNTIME` | `UNTRACKED`), `is_implicit` (`boolean`), `image_digest` (`sha256:...`), `sbom_uri`.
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
