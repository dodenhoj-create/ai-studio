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

### 7.4 v010 Erweiterung: Laufzeit-Provider & Managed-Run-Hub-Quota-Gate

Um das neue v010-Preismodell (`Starter` = Code-Export & Eigenbetrieb, `Team` = bis zu 2 produktive Managed Run Apps, `Business Cloud` = bis zu 10 produktive Managed Run Apps im Julyve EU Run Hub, `Enterprise Sovereign` = unbegrenzter Inhouse-Betrieb) technisch wasserdicht in der Pipeline durchzusetzen, erhält jede `RunEnvironment` (Ebene 0) ab v010 das Pflichtattribut `runtime_provider`:

- **`JULYVE_MANAGED_RUN_HUB`:** Verwaltete EU-Laufzeitumgebung von Julyve (`*.apps.julyve.de`). Unterliegt dem `workspace.max_managed_apps + workspace.addon_managed_apps` Kontingent.
- **`JULYVE_SANDBOX_PREVIEW`:** Zeitlich und ressourcenseitig begrenzte Preview-Umgebung (für `free` und `starter`; maximal 1 Instanz, automatischer Idle-Sleep nach 30 Minuten).
- **`CUSTOMER_BYO_CLOUD`:** Kundeneigene Cloud-Zielumgebung (AWS/Azure/GCP/Kubernetes) — via ODDS-Treiber oder GitOps-Export; zählt **nicht** gegen das Managed-Run-App-Limit.
- **`ON_PREM_AIRGAPPED`:** Kundeneigenes Rechenzentrum (exklusiv `enterprise_sovereign`) — zählt **nicht** gegen Cloud-Quotas.

**Verbindliches Pre-Promotion Quota-Gate (`PIPELINE_PROMOTE` → `PROD` auf `JULYVE_MANAGED_RUN_HUB`):**
1. Vor Erstellung bzw. Freigabe eines `PIPELINE_PROMOTE`-Tasks auf eine `RunEnvironment` mit `runtime_provider = 'JULYVE_MANAGED_RUN_HUB'` und `environment_stage = 'PROD'` zählt das Backend alle aktiven `PROD`-`DeploymentInstance`-Knoten dieses Workspaces auf dem Managed Run Hub (ausgenommen eine Vorgänger-Instanz derselben logischen `Application`, die durch dieses Release auf `END_OF_LIFE` abgelöst wird!).
2. Ist `workspace.tier IN ('free', 'starter')` → Ablehnung mit HTTP `402` und Hinweis: *„Produktiv-Hosting im Managed Run Hub ist ab Team inklusive. Alternativ können Sie den vollständigen App-Quellcode (ab Starter) exportieren und auf Ihrer eigenen Infrastruktur betreiben.“*
3. Ist `workspace.tier IN ('team', 'business_cloud')` und `active_managed_apps >= (max_managed_apps + addon_managed_apps)` → Ablehnung mit HTTP `402` und 1-Klick-Option im UI, eine weitere Managed Run App (+350 €/Monat) bzw. ein 5er-Paket (+1.500 €/Monat) zuzubuchen oder die Anwendung per ODDS-Export auf eigener Infrastruktur zu betreiben.

---

### 7.5 Deployment-Artefakt als Standard-Output jeder vollständigen Generierung (v010-Erweiterung, 22.12.2026)

**Problemstellung (KMU-User-Test 22.12.2026):** Zwei Verfeinerungsläufe auf der Wochen-Essensplan-Idee erzeugten 65 fachliche Objekte — aber kein deploybares Artefakt. Der Deploy-Button hat kein Ziel (`Deploy gilt nur für code-Objekte mit docker-compose-Inhalt`). Der USP „Vom Konzept zum Code" endet vor dem Deploy — der Kunde muss selbst Hand anlegen.

**Regel (verbindlich):** Jede vollständige Generierung (`verfeinern_vollstaendig`) erzeugt als Abschluss ein **deploybares Compose-Stack-Artefakt** — ein `code`-Objekt mit `docker-compose.yaml`-Inhalt, konsistent zur Deploy-Prüfung (§18.15: code-Objekt mit docker-compose-Inhalt + `validated`).

**Konsolidierung statt Explosion:** Die generierten Einzel-Fragmente (REST-Endpoint, Frontend-Komponenten, Zustands-Mappings) fließen in EINEN lauffähigen App-Stack: `docker-compose.yaml` + App-Code (`app.py` / `index.html` / `Dockerfile`) als Geschwister-code-Objekte unter dem Wurzel-`design`-Knoten. Nicht 15 lose code-Objekte, sondern ein konsolidierter Stack.

**Template-Orientierung:** Der generierte Stack orientiert sich an der Public-Vorlage „Docker-Compose-Stack FastAPI + PostgreSQL + Redis" (`tpl_compose_stack`, 3-Service-Stack: api + db + cache, Healthcheck, benannte Volumes).

**Hochgeladene Bestandsdaten:** Wenn am Projekt `data.source_files` hängen (z.B. `alle_rezepte.json`), werden diese als Volume-Mount oder COPY-Referenz in der Compose-Datei berücksichtigt — der Kunde bringt Daten, die App soll sie nutzen.

**owner-Konsistenz:** Das generierte Compose-Objekt muss in einem Projekt mit korrektem `owner` landen (Abstimmung mit t_f793e903-Fix: `projekt.json` `owner:null` bricht Deploy frisch angelegter Projekte).

**Erfolgsmäß:** Ein Kunde kommt von „Ich will X" bis „App läuft" OHNE manuelles Compose-Schreiben. Der Deploy-Button hat immer ein Ziel.
