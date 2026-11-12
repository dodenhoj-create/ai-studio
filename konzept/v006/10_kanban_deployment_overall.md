# Julyve v006 — Gesamtkonzept: Kanban-Orchestrierte Entwicklung & Deployment Pipeline

**Datum:** 09.11.2026  
**Autor:** Gemini Argon (Senior Enterprise Architect & Product Strategist)  
**Status:** Architecture Specification (ersetzt `08_deployment_instance.md` und `09_multiuser_deployment.md`)

---

## Executive Summary & Architektonische Paradigmenwechsel

Dieses Dokument vereint und radikalisiert die Konzepte für Multi-User-Koordination und Deployment-Pipelines in Julyve v006. Durch die Entscheidung, **jede Mutation am Architektur- und Entwicklungsgraphen zwingend über den Hermes Sidecar als Kanban-Auftrag zu kanalisieren**, eliminieren wir hochkomplexe, fehleranfällige Echtzeit-Synchronisationsmechanismen auf den Graph-Knoten selbst.

**Was entfällt (De-Bloat):**
* Kein WebSocket Presence Locking oder Ephemeral Lock Tables.
* Keine `review_state`, `assigned_to` oder `reviewer_id` Attribute auf `eam_nodes`.
* Keine separaten Tabellen für Pipeline-Runs (`eam_pipeline_runs`) oder Approvals (`eam_pipeline_approvals`).

**Die neue Architektur-Doktrin:**
1. **Der Graph ist Zustand, das Kanban ist Bewegung:** Graph-Knoten repräsentieren den aktuellen, validierten Architektur- und Entwicklungsstand (geschützt durch ein simples optimistisches `rev`-Feld als letzte technische Verteidigungslinie). Alle Transaktionen, Reviews, Builds und Promotions sind **Kanban-Tasks**.
2. **Pre-Flight Conflict Detection:** Konflikte werden nicht beim Speichern (HTTP 409) gelöst, sondern **vor Arbeitsbeginn** bei der Erstellung des Kanban-Tasks durch eine semantische Berührungsanalyse verhindert oder in sequentielle Abhängigkeiten (Dependencies) überführt.
3. **Die Pipeline ist eine Task-Kette:** CI/CD ist kein separates Subsystem. Build, Test, Promotion und Rollback sind spezialisierte Kanban-Task-Typen, die den 24. Knoten-Typ (`DeploymentInstance`) auf Ebene 0 erzeugen und fortschreiben.

---

## TEIL 1: Kanban-basierte Entwicklungskoordination

### 1.1 Das Kanban-Datenmodell & Berührungsmatrix (SQL-DDL)

Wir benötigen lediglich drei schlanke Tabellen, um Koordination, Abhängigkeiten, 4-Augen-Prinzip und die gesamte Deployment-Pipeline abzubilden.

```sql
-- 1. Task-Typen und Status-Enums
CREATE TYPE eam_task_type AS ENUM (
    'DEV_MUTATION',       -- Manuelle oder KI-gestützte Graph/Code-Änderung
    'PROPOSED_CHANGE',    -- Zero-Trust Draft auf APPROVED-Knoten durch KI-Agent
    'CODE_REVIEW',        -- Expliziter 4-Augen-Review-Task (Batch/Subtree-fähig)
    'PIPELINE_BUILD',     -- Artefakt-Erstellung + DEV-Deploy
    'PIPELINE_PROMOTE',   -- Stage-Transition (DEV->TEST->STAGING->PROD)
    'APPROVAL_GATE',      -- Formales Sign-Off für Staging/Prod Promotions
    'PIPELINE_ROLLBACK'   -- Notfall-Wiederherstellung einer Vorgänger-Instanz
);

CREATE TYPE eam_task_status AS ENUM (
    'BACKLOG',            -- Erstellt, noch nicht eingeplant
    'BLOCKED',            -- Wartet auf Abschluss eines anderen Tasks (Dependency)
    'READY',              -- Keine Konflikte, bereit zur Ausführung
    'IN_PROGRESS',        -- In Bearbeitung durch User oder Hermes Sidecar
    'IN_REVIEW',          -- Arbeit abgeschlossen, wartet auf 4-Augen-Prüfung
    'APPROVED',           -- Review/Gate erfolgreich passiert
    'COMPLETED',          -- Technisch vollständig abgeschlossen (inkl. Graph-Write)
    'FAILED',             -- Build/Test fehlgeschlagen oder Review abgelehnt
    'CANCELLED'           -- Abgebrochen
);

CREATE TYPE eam_touch_intent AS ENUM (
    'READ_CONTEXT',       -- Knoten dient nur als Kontext/Prompt-Input (Kein Lock)
    'MODIFY_NODE',        -- Direkte Änderung der Knoten-Attribute/Payloads
    'MODIFY_SUBTREE',     -- Änderung des Knotens und aller ltree-Kinder
    'CREATE_CHILD'        -- Erzeugt neue Knoten unterhalb dieses Knotens
);

-- 2. Zentrale Kanban-Task-Tabelle
CREATE TABLE eam_kanban_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES eam_workspaces(id) ON DELETE CASCADE,
    application_id UUID REFERENCES eam_nodes(id), -- Kontext-Applikation (Ebene 1)
    
    task_type eam_task_type NOT NULL,
    status eam_task_status NOT NULL DEFAULT 'BACKLOG',
    title VARCHAR(255) NOT NULL,
    description TEXT,
    
    -- Akteure & Segregation of Duties (SoD)
    created_by VARCHAR(128) NOT NULL,  -- User-ID oder 'agent:hermes'
    assignee_id VARCHAR(128),          -- Wer führt aus? (User oder 'agent:hermes')
    reviewer_id VARCHAR(128),          -- Wer prüft? (Darf bei SoD nicht = assignee_id sein)
    required_role VARCHAR(64),         -- Für APPROVAL_GATE (z.B. 'chief_architect')
    
    -- Spezifische Metadaten für KI, Pipeline, Builds, Reviews & Proposed Changes
    -- Ersetzt separate Pipeline-Tabellen!
    task_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    
    -- Technische Durchsetzung des 4-Augen-Prinzips auf DB-Ebene
    CONSTRAINT chk_sod_enforcement CHECK (
        reviewer_id IS NULL OR assignee_id IS NULL OR reviewer_id != assignee_id
    )
);

-- 3. Berührungsmatrix (Welche Graph-Nodes sind von diesem Task betroffen?)
CREATE TABLE eam_task_touched_nodes (
    task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    node_id UUID NOT NULL REFERENCES eam_nodes(id) ON DELETE CASCADE,
    node_path ltree NOT NULL, -- Denormalisierter ltree-Pfad für schnelle Subtree-Checks
    touch_intent eam_touch_intent NOT NULL,
    initial_node_rev INTEGER NOT NULL, -- Snapshot des rev-Feldes bei Task-Start
    PRIMARY KEY (task_id, node_id)
);

CREATE INDEX idx_touched_nodes_path ON eam_task_touched_nodes USING GIST (node_path);
CREATE INDEX idx_touched_nodes_active ON eam_task_touched_nodes (node_id, touch_intent);

-- 4. Task-Dependencies (Sequenzierung & Pipeline-Verkettung)
CREATE TABLE eam_task_dependencies (
    dependent_task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    prerequisite_task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    dependency_type VARCHAR(32) NOT NULL DEFAULT 'BLOCKS', -- 'BLOCKS', 'PIPELINE_CHAIN', 'APPROVAL_FOR'
    PRIMARY KEY (dependent_task_id, prerequisite_task_id),
    CONSTRAINT chk_no_self_dependency CHECK (dependent_task_id != prerequisite_task_id)
);
```

### 1.2 Architektonische Antworten zur Koordination (Fragen 1–7)

1. **Definition der Knoten-Berührung:** Wenn ein User oder der Hermes Sidecar einen Task anlegt, berechnet der Sidecar vorab den **Scope** und schreibt ihn in `eam_task_touched_nodes`. Durch die Speicherung des `node_path` (`ltree`) und des `touch_intent` können sowohl punktuelle Änderungen (`MODIFY_NODE` auf einem `code`-Knoten) als auch komplexe Refactorings (`MODIFY_SUBTREE` ab einem `modul`-Knoten) präzise über den GIST-Index erfasst werden.
2. **Semantische Konflikt-Resolution:** Ein Konflikt liegt **nur** vor, wenn zwei aktive Tasks (`READY`, `IN_PROGRESS`, `IN_REVIEW`) auf denselben Knoten oder überlappende `ltree`-Pfade zugreifen **und** mindestens einer davon schreibend ist (`MODIFY_NODE`, `MODIFY_SUBTREE`). Paralleles Lesen (`READ_CONTEXT`) erzeugt niemals Konflikte. Auch `CREATE_CHILD` auf demselben `modul`-Knoten (z.B. Dev A baut Funktion X, Dev B baut Funktion Y im selben Modul) wird semantisch als `NO CONFLICT` gewertet, solange die Eltern-Metadaten nicht mutiert werden.
3. **Dependency-Modellierung:** Über `eam_task_dependencies` (Directed Acyclic Graph). Wenn Task B auf Knoten zugreift, die Task A gerade modifiziert, kann der User wählen: Entweder Task B wird verworfen (`BLOCK`), oder Task B wird im Status `BLOCKED` angelegt und über eine `BLOCKS`-Kante an Task A gehängt (`DEPENDENCY`).
4. **Dynamische Scope-Erweiterung & Re-Check:** Muss ein aktiver Task A während der Laufzeit seinen Scope erweitern (z.B. KI stellt fest, dass ein weiteres `interface` angepasst werden muss), prüft das System sofort gegen andere aktive Tasks. Wenn Task A abgeschlossen wird (`COMPLETED`), triggert das System einen **Re-Check** für den wartenden Task B: Die `initial_node_rev`-Werte in `eam_task_touched_nodes` von Task B werden auf die neuen `rev`-Werte von Task A aktualisiert, und Task B wechselt automatisch von `BLOCKED` auf `READY`.
5. **4-Augen-Prinzip & SoD:** Sobald ein Entwickler oder Agent fertig ist, wechselt der Task auf `IN_REVIEW`. Um auf `APPROVED` (und damit zum finalen Graph-Merge/Commit) zu wechseln, muss ein `reviewer_id` eingetragen sein. Der DB-Constraint `chk_sod_enforcement` garantiert hart, dass `assignee_id != reviewer_id`. Zusätzlich prüft das Backend die RBAC-Berechtigung des Reviewers.
6. **KI-Sidecar Interaktion & Zero-Trust Gate:** Der Hermes Agent agiert als vollwertiger Akteur (`agent:hermes`). 
   * Bei unkritischen Knoten (`PLAN`, `AI_GENERATING`) ist Hermes der `assignee_id` eines `DEV_MUTATION`-Tasks und schreibt direkt in Arbeitsvarianten (`is_active_variant = false`).
   * **Zero-Trust Gate:** Will Hermes einen bereits `APPROVED` oder `ET_VALIDATED` Knoten ändern, verbietet das System den direkten Graph-Write. Stattdessen legt Hermes einen Task vom Typ `PROPOSED_CHANGE` an. Die vorgeschlagene Änderung liegt komplett als JSON-Diff im `task_payload`. Erst wenn ein menschlicher Reviewer diesen Task auf `APPROVED` setzt, wendet das Backend den Diff auf den Graph-Knoten an (und erhöht `rev`).
7. **Batch/Subtree-Review:** Weil der Review-Status am Kanban-Task hängt und **nicht** am Graph-Knoten, ist Batch-Review der natürliche Standard! Ein Task "Implementiere Payment-Modul" berührt via `MODIFY_SUBTREE` 15 Ebene-2-Knoten (`anforderung`, `logik`, `code`, `test`). Der Reviewer prüft im UI den gesamten Task-Kontext und gibt alle 15 Knoten mit einem einzigen Klick auf den Task-Button "Approve" frei.

### 1.3 Prozess-Flow & Beispiel: Konflikt-Auflösung bei Task-Erstellung

**Szenario:** Entwicklerin Alice arbeitet mit Hermes an der Preisberechnung (`Task T1`). Entwickler Bob möchte parallel über seinen Sidecar die Rabatt-Logik anpassen (`Task T2`), die im selben Code-Knoten liegt.

```
[Bob / Sidecar] ──(1. Request: Erstelle Task T2 "Rabatt-Logik")──> [Kanban Coordinator]
                                                                            │
   ┌────────────────────────────────────────────────────────────────────────┘
   ▼
[Pre-Flight Check] Analysiert Ziel-Knoten von T2:
   ├── Read:  root.ws.App.phoenix.anforderung.req_discount (Intent: READ_CONTEXT)
   └── Write: root.ws.App.phoenix.code.pricing_service     (Intent: MODIFY_NODE)
                                                                            │
[DB-Query] Prüft eam_task_touched_nodes für aktive Tasks (READY, IN_PROGRESS, IN_REVIEW):
   └── Treffer! Task T1 (Alice, Status: IN_PROGRESS) hält MODIFY_NODE auf `code.pricing_service`!
                                                                            │
[Konflikt-Resolution Dialog im Sidecar an Bob]:                             ▼
   "Konflikt erkannt: Task T1 (Alice: 'Preisberechnung Refactoring') modifiziert 
    bereits 'code.pricing_service'. Wie möchtest du fortfahren?"
    
    Option A (Cancel):     Task T2 nicht erstellen.
    Option B (Queue/Wait): Task T2 als BLOCKED anlegen (wartet automatisch auf T1).
    Option C (Branch/Var): Task T2 auf einer neuen Knoten-Variante (is_active_variant=false) 
                           isolieren -> Semantische Auflösung, sofortiger Start möglich!
```

---

## TEIL 2: DeploymentInstance (24. Typ) — Integriertes Laufzeitmodell

`DeploymentInstance` schließt als 24. Knoten-Typ auf **Ebene 0 (`LAYER_0_INFRA`)** die Lücke zwischen logischer Architektur (Ebene 1), KI-Entwicklung (Ebene 2) und physischer/virtueller Infrastruktur.

### 2.1 Spezifikation & SQL-DDL (Payload & Edges)

* **Ebene:** `LAYER_0_INFRA` | **Lifecycle-Klasse:** A (Temporal Asset: `PLAN` → `ACTIVE` → `END_OF_LIFE` / `ROLLED_BACK`)
* **Hierarchie (`ltree`):** `root.<ws_id>.RunEnvironment.<env_uuid>.DeploymentInstance.<deploy_uuid>`

Die fachlichen Attribute werden strikt validiert im JSONB-Feld `properties` von `eam_nodes` (für `node_type = 'DeploymentInstance'`) gehalten:

```sql
-- JSONB Schema-Validierungsfunktion für DeploymentInstance (Auszug für DB-Constraint)
ALTER TABLE eam_nodes ADD CONSTRAINT chk_deployment_instance_props CHECK (
    node_type != 'DeploymentInstance' OR (
        properties ? 'version_tag' AND
        properties ? 'environment_stage' AND 
        properties->>'environment_stage' IN ('DEV', 'TEST', 'STAGING', 'PROD', 'DR') AND
        properties ? 'operational_status' AND
        properties->>'operational_status' IN ('RUNNING', 'STARTING', 'STOPPED', 'DEGRADED', 'CRASH_LOOP', 'UNKNOWN') AND
        properties ? 'drift_status' AND
        properties->>'drift_status' IN ('IN_SYNC', 'VERSION_DRIFT', 'CONFIG_DRIFT', 'MISSING_IN_RUNTIME', 'UNTRACKED') AND
        properties ? 'is_implicit'
    )
);

-- Beispiel-Payload (properties JSONB) einer produktiven DeploymentInstance:
/*
{
  "version_tag": "v1.2.0",
  "environment_stage": "PROD",
  "commit_hash": "a1b2c3d4e5f6...",
  "artifact_uri": "oci://registry.julyve.internal/phoenix/order-service:v1.2.0",
  "image_digest": "sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
  "sbom_uri": "s3://julyve-compliance/sbom/phoenix-v1.2.0-cyclonedx.json",
  "deployed_at": "2026-11-09T14:30:00Z",
  "deployed_by": "task:uuid-of-promote-task",
  "operational_status": "RUNNING",
  "replica_count": 3,
  "endpoint_url": "https://api.julyve.com/orders/v1",
  "drift_status": "IN_SYNC",
  "is_implicit": false,
  "incident_meta": null
}
*/
```

**Die 5 kanonischen Edges der DeploymentInstance:**
1. `relApplicationToDeployment` (`Application` [L1] $\rightarrow$ `DeploymentInstance` [L0]): Welche logische App läuft hier?
2. `relRunEnvToDeployment` (`RunEnvironment` [L0] $\rightarrow$ `DeploymentInstance` [L0]): Korrespondiert mit dem `ltree`-Elternknoten.
3. `relCodeToDeployment` (`code` [L2] $\rightarrow$ `DeploymentInstance` [L0]): Welcher konkrete Entwicklungsstand wurde gebaut?
4. `relDeploymentToITComponent` (`DeploymentInstance` [L0] $\rightarrow$ `ITComponent` [L0]): Genutzte DB-Instanzen, Message Broker etc.
5. `relDeploymentPromotedFrom` (`DeploymentInstance` [L0] $\rightarrow$ `DeploymentInstance` [L0]): Unveränderliche Promotion-Lineage (z.B. PROD-Instanz zeigt auf STAGING-Instanz).

### 2.2 Zwei Sichten (Lenses) & Der Closed-Loop-Trigger

* **Infrastructure Lens (Top-Down):** Navigiert über den `ltree` (`RunEnvironment` $\rightarrow$ `DeploymentInstance`). Zeigt dem Ops-Team sofort: *"Auf dem K8s-Prod-Cluster Frankfurt laufen 42 Container, davon 3 im Status `VERSION_DRIFT`."*
* **Application Lens (Bottom-Up):** Navigiert von der `Application` über `relApplicationToDeployment`. Zeigt dem Product Owner: *"Phoenix Order Service läuft in `v1.1.0` auf PROD (`RUNNING`) und in `v1.2.0-rc1` auf STAGING (`IN_SYNC`)."*

**Closed-Loop-Trigger:** Sobald eine `DeploymentInstance` mit `environment_stage = 'PROD'`, `is_implicit = false` und `operational_status = 'RUNNING'` erstellt wird, feuert ein Backend-Event-Handler und schließt den Entwicklungszyklus über alle 3 Ebenen:
1. Vorgänger-PROD-Instanz der App wird auf Lifecycle `END_OF_LIFE` (`operational_status = 'STOPPED'`) gesetzt.
2. Verknüpfter `code`-Knoten (Ebene 2) wechselt von `ARTIFACT_BUILT` auf `DEPLOYED_PRODUCTION`.
3. Verknüpfte `Application` (Ebene 1) wechselt (falls noch in Planung) auf `ACTIVE`.
4. Verknüpfte `idee` / Architektur-Board-Items wechseln auf `BOARD_VERIFIED`.

### 2.3 Migration bestehender Bestandsdaten (LeanIX-Kompatibilität)

Für den bestehenden Datenbestand (355 Applications, 57 RunEnvironments, 26 direkte `relApplicationToRunEnvironment`-Edges) erzwingen wir keine sofortige Pipeline-Nutzung (Graduelle Adoption):
* Ein einmaliges Migrationsskript iteriert über alle 26 bestehenden `relApplicationToRunEnvironment`-Kanten.
* Für jede Kante wird unterhalb der jeweiligen `RunEnvironment` eine **implizite `DeploymentInstance`** angelegt (`is_implicit = true`, `version_tag = 'untracked'`, `drift_status = 'UNTRACKED'`, `operational_status = 'RUNNING'`).
* Die neuen Kanten `relApplicationToDeployment` und `relRunEnvToDeployment` werden gezogen; die alte direkte Kante wird als `deprecated` markiert. Sobald eine Applikation später erstmalig über die Kanban-Pipeline deployed wird, wird die implizite Instanz durch eine echte (`is_implicit = false`) abgelöst.

---

## TEIL 3: Deployment Pipeline als Kanban-Task-Kette

Die Pipeline existiert nicht neben dem Kanban, **sie ist das Kanban**. Jeder Schritt vom Code-Review bis zum Prod-Rollout ist eine Kette von Tasks, verbunden über `eam_task_dependencies`.

### 3.1 Architektonische Antworten zur Pipeline (Fragen 1–7)

1. **Pipeline-Task-Typen & Metadaten:** Definiert über das Enum `eam_task_type` (`PIPELINE_BUILD`, `PIPELINE_PROMOTE`, `APPROVAL_GATE`, `PIPELINE_ROLLBACK`). Alle Laufzeitdaten (Commit-Hash, Image-Digest, Ziel-RunEnvironment, Test-Reports) liegen strukturiert im `task_payload` JSONB des jeweiligen Kanban-Tasks.
2. **Approval-Gate als Kanban-Dependency (4-Augen / Multi-Sign-Off):** Ein Promotion-Task nach PROD (`PIPELINE_PROMOTE`) wird im Status `BLOCKED` angelegt. Davor hängen in `eam_task_dependencies` (Typ `APPROVAL_FOR`) zwei separate Tasks vom Typ `APPROVAL_GATE`:
   * Gate-Task 1: `required_role = 'application_owner'`
   * Gate-Task 2: `required_role = 'chief_architect'`
   Erst wenn beide Gate-Tasks von unterschiedlichen Personen (SoD!) auf `APPROVED` gesetzt wurden, wechselt der `PIPELINE_PROMOTE`-Task automatisch von `BLOCKED` auf `READY` und triggert das Deployment.
3. **Progressive Governance (`LIGHT` vs. `ENTERPRISE`):** Gesteuert über das Attribut `governance_profile` an der `Application` (Ebene 1):
   * **ENTERPRISE:** Volle Kette. Code-Review zwingend mit SoD. Promotion erfordert `DEV` $\rightarrow$ `TEST` $\rightarrow$ `STAGING` $\rightarrow$ `PROD`. Vor `PROD` sind 2 `APPROVAL_GATE`-Tasks Pflicht. Drift-Detector blockiert bei Warnings.
   * **LIGHT:** Entspannte Dependency-Generierung. `PIPELINE_BUILD` (inkl. DEV) kann direkt von `PIPELINE_PROMOTE` (nach `PROD`) gefolgt werden (`TEST`/`STAGING` optional). Nur 1 `APPROVAL_GATE` (`application_owner`) nötig. Bei `CODE_REVIEW` darf ein `lead_developer` eigene KI-generierte Entwürfe (`assignee_id = 'agent:hermes'`) selbst freigeben.
4. **CI/CD-Integration (Hybrid-Orchestration):** **Kanban ist der Master (Outbound), CI/CD ist der Worker (Inbound Callback).** Wenn ein `PIPELINE_BUILD` oder `PIPELINE_PROMOTE` Task auf `IN_PROGRESS` springt, feuert Julyve einen Webhook an den Hermes A2A Runner (oder GitHub Actions / GitLab CI) und übergibt die `task_id`. Der Runner führt den Build/Deploy aus und meldet den Status + Metadaten (`image_digest`, Logs) per REST-Callback (`PATCH /api/v1/kanban/tasks/{task_id}/webhook`) zurück, was den Task auf `COMPLETED` (oder `FAILED`) setzt und die `DeploymentInstance` im Graphen erzeugt.
5. **Tracking von Pipeline-Runs:** Wir brauchen keine `eam_pipeline_runs`-Tabelle! Eine Pipeline-Ausführung ist schlicht eine Gruppe von Kanban-Tasks, die über `eam_task_dependencies` (`dependency_type = 'PIPELINE_CHAIN'`) verkettet sind und im `task_payload` dieselbe `pipeline_trace_id` teilen. Historie, Dauer (`started_at` bis `completed_at`) und Logs sind direkt am Kanban-Task ablesbar.
6. **SBOM-Tracking (Dual-Binding):** Die SBOM (CycloneDX) wird während des `PIPELINE_BUILD`-Tasks generiert. Die URI und eine Summary der kritischen CVEs (`{"critical": 0, "high": 1}`) werden initial im `task_payload` des Build-Tasks gespeichert (für die Audit-Historie des Builds) **und** bei jeder Promotion in die `properties` der erzeugten `DeploymentInstance` kopiert. So kann der `security_compliance_officer` in der Infrastructure Lens auf Ebene 0 sofort sehen, welche laufenden Container auf PROD von einem neuen Zero-Day-Exploit betroffen sind!
7. **Rollback als Kanban-Task:** Ein `PIPELINE_ROLLBACK`-Task ist ein Fast-Track-Task ohne vorgeschaltete `APPROVAL_GATE`-Dependencies (Notfall-Kompetenz). Er referenziert im `task_payload` die fehlerhafte aktuelle `DeploymentInstance` (`target_instance_id`) und die letzte funktionierende Vorgänger-Instanz (`rollback_to_instance_id`, ermittelt über die Kante `relDeploymentPromotedFrom` bzw. Versionshistorie). Bei Ausführung wird der alte Image-Digest sofort neu ausgerollt, die Vorgänger-Instanz von `END_OF_LIFE` auf `ACTIVE` (`RUNNING`) reaktiviert, die fehlerhafte Instanz auf `ROLLED_BACK` gesetzt und der `code`-Knoten auf `TEST_FAILED` (inkl. Incident-Report) degradiert.

### 3.2 Der 2-stufige Drift Detector in der Pipeline

* **Stufe 1: Pre-Build Gate (am Start von `PIPELINE_BUILD`):** Prüft auf Ebene 2, ob der `code`-Knoten den Status `TEST_PASSED` hat und ob alle im Code deklarierten Abhängigkeiten (Libraries, API-Aufrufe) mit den genehmigten Architektur-Vorgaben auf Ebene 1 (`interface`, `DataObject`) übereinstimmen. Bei Verstoß $\rightarrow$ Task wechselt sofort auf `FAILED`.
* **Stufe 2: Pre-Promotion Gate (am Start von `PIPELINE_PROMOTE` nach STAGING/PROD):** Prüft, ob der `image_digest` exakt mit der Vor-Stage übereinstimmt (Immutability-Check), ob die Ziel-`RunEnvironment` (Ebene 0) für die Datenklassifikation der App zugelassen ist (z.B. DSGVO Region-Allowlist `eu-central-1`) und ob die benötigten `ITComponent`-Knoten (z.B. PostgreSQL 16) auf der Ziel-Umgebung aktiv sind.

---

## TEIL 4: End-to-End Durchstich & Governance

### 4.1 Beispiel-Durchlauf: "Phoenix Order Service" (`v1.2.0`, Enterprise Profile)

```
[EBENE 2: KI-Entwicklung]
1. Task T10 (DEV_MUTATION): Hermes & Dev ändern `code.order_svc` (rev 4 -> 5). Status: COMPLETED.
2. Task T11 (CODE_REVIEW):  Lead Dev prüft T10 (SoD Check OK). Status: APPROVED.
                            └── Setzt `code.order_svc` auf ET_VALIDATED -> TEST_PASSED.

[PIPELINE-KETTE (Automatisch im Kanban generiert nach TEST_PASSED)]
3. Task T12 (PIPELINE_BUILD: "Build v1.2.0 & Deploy DEV") [Status: COMPLETED]
   ├── Prerequisite: T11 (APPROVED)
   ├── Pre-Build Drift Check: OK
   ├── Aktion: Hermes A2A baut Image (sha256:9f86...) + SBOM (0 Critical CVEs)
   ├── Graph-Mutation (Ebene 2): `code.order_svc` -> Lifecycle: ARTIFACT_BUILT
   └── Graph-Mutation (Ebene 0): Erzeugt `DeploymentInstance` (v1.2.0, Stage: DEV, Status: RUNNING)
       └── Zieht Kanten: App->Deploy, RunEnv(DEV)->Deploy, code->Deploy

4. Task T13 (PIPELINE_PROMOTE: "Promote DEV -> STAGING") [Status: COMPLETED]
   ├── Prerequisite: T12 (COMPLETED) + Integrationstests im Payload = PASSED
   ├── Pre-Promotion Drift Check: Region `eu-central-1` OK, Image-Digest identisch (sha256:9f86...)
   └── Graph-Mutation (Ebene 0): Erzeugt `DeploymentInstance` (v1.2.0, Stage: STAGING)
       └── Zieht Lineage-Kante: `relDeploymentPromotedFrom` (STAGING -> DEV)

5. Parallele Freigabe-Gates für PROD (2-Personen-Regel / 4-Augen):
   ├── Task T14a (APPROVAL_GATE: "Business Sign-Off") -> Assignee: Application Owner -> [APPROVED]
   └── Task T14b (APPROVAL_GATE: "Arch/Sec Sign-Off") -> Assignee: Chief Architect   -> [APPROVED]

6. Task T15 (PIPELINE_PROMOTE: "Promote STAGING -> PROD") [Status: COMPLETED]
   ├── Prerequisites: T13 (COMPLETED) AND T14a (APPROVED) AND T14b (APPROVED)
   ├── Aktion: Rollout sha256:9f86... auf K8s-Prod-Cluster
   ├── Graph-Mutation (Ebene 0): Erzeugt `DeploymentInstance` (v1.2.0, Stage: PROD, is_implicit: false)
   │   └── Zieht Lineage-Kante: `relDeploymentPromotedFrom` (PROD -> STAGING)
   └── FEUERT CLOSED-LOOP-TRIGGER:
       ├── Alte PROD-Instanz (v1.1.0) -> Lifecycle: END_OF_LIFE (STOPPED)
       ├── Ebene 2 (`code.order_svc`) -> Lifecycle: DEPLOYED_PRODUCTION
       ├── Ebene 1 (`App: Phoenix`)   -> Lifecycle: ACTIVE
       └── Ebene 2 (`idee.order_opt`) -> Status: BOARD_VERIFIED
```

### 4.2 RBAC- & Ownership-Matrix (Kanban & Pipeline)

Die Matrix definiert, welche der 8 RBAC-Rollen (ergänzt durch die 4-Säulen-Ownership am Knoten) welche Kanban-Tasks erstellen, ausführen (`Assignee`) oder freigeben (`Reviewer` / `Approval Gate`) dürfen.

| Kanban Task-Typ / Aktion | `org_super_admin` | `chief_architect` | `domain_architect` | `security_compliance` | `finops_controller` | `lead_developer` | `application_owner` (IT/Biz Owner) | `stakeholder_viewer` | Hermes Sidecar (`agent:hermes`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`DEV_MUTATION`** (Erstellen & Ausführen) | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ (nur eigene App) | ❌ | ✅ (nur Draft/Variante) |
| **`PROPOSED_CHANGE`** (Erstellen auf APPROVED) | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ❌ | ✅ (Standard für KI) |
| **`CODE_REVIEW` / `PROPOSED_CHANGE`** (Freigabe als Reviewer, **SoD!**) | ✅ | ✅ | ✅ (Ebene 1/2) | ✅ (Security-Scope) | ❌ | ✅ (Ebene 2) | ✅ (Fachlicher Scope) | ❌ | ❌ (**Niemals Reviewer!**) |
| **`PIPELINE_BUILD`** (Triggern) | ✅ | ✅ | ❌ | ❌ | ❌ | ✅ | ✅ | ❌ | ✅ (Auto-Trigger) |
| **`PIPELINE_PROMOTE`** (DEV $\rightarrow$ TEST $\rightarrow$ STAGING) | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ❌ | ✅ (bei `LIGHT` Profil) |
| **`APPROVAL_GATE`** (Sign-Off für PROD) | ✅ | ✅ (Pflicht bei `ENTERPRISE`) | ✅ (Vertretung Chief) | ✅ (Veto-Recht bei CVE > High) | ❌ (Info über Kosten) | ❌ | ✅ (Pflicht bei `LIGHT` & `ENT.`) | ❌ | ❌ (**Zero-Trust!**) |
| **`PIPELINE_ROLLBACK`** (Notfall-Auslösung PROD) | ✅ | ✅ | ❌ | ✅ (bei Sec-Incident) | ❌ | ✅ (On-Call) | ✅ | ❌ | ❌ (Nur Vorschlag) |

### 4.3 Architektonisches Fazit (Argon Review)

Durch die Verschmelzung von Multi-User-Koordination und CI/CD-Pipeline in einer einzigen, deklarativen **Kanban-Orchestrationsschicht** erreichen wir für Julyve v006 ein Höchstmaß an konzeptioneller Eleganz:
1. **Radikale Vereinfachung des Graph-Kerns:** Der Graph (`eam_nodes`, `eam_edges`) bleibt frei von flüchtigen Workflow-, Lock- und Pipeline-Zuständen.
2. **Garantierte Konfliktfreiheit vor Arbeitsbeginn:** Die Kombination aus `ltree`-basierter Berührungsmatrix (`eam_task_touched_nodes`) und semantischem Intent verhindert Merge-Höllen, bevor die erste Zeile Code oder Architektur durch den Sidecar generiert wird.
3. **Lückenlose Compliance (ISO 27001 / SOC2 / EU AI Act):** Jeder KI-Eingriff (`PROPOSED_CHANGE`), jedes 4-Augen-Review (`chk_sod_enforcement`), jede SBOM und jede Promotion bis zur `DeploymentInstance` auf Ebene 0 ist als unveränderliche Kette in `eam_kanban_tasks` revisionssicher dokumentiert.
### 4.3 Strategieprinzipien: Kanban First & Rust First

Dieses Konzept ist die konsequente Umsetzung zweier Strategieprinzipien, die ab v006 verbindlich für die Julyve/LeanAI-Entwicklung gelten:

#### Prinzip 1: Kanban First

**Jede Mutation am System — sei es Graph-Knoten, Code, Deployment, Review oder Konfiguration — wird zwingend als Kanban-Auftrag kanalisiert.** Es gibt keinen direkten Schreibpfad in den Graphen außerhalb des Kanban-Task-Kontexts.

**Warum:**
- **Koordination ohne Komplexität:** Statt verteilter Locks, Review-States und Presence-Indikatoren auf jedem Knoten gibt es eine einzige Koordinationsschicht (das Kanban), die Konflikte erkennt bevor Arbeit beginnt (Pre-Flight Check).
- **Vollständige Auditierbarkeit:** Jede Änderung hat einen Task-Ursprung mit Autor, Reviewer, Zeitstempel und Abhängigkeiten. Revisionssicherheit (IDW PS 330, SOX, EU AI Act) ist strukturell eingebaut, nicht nachträglich aufgepfropft.
- **KI-native Orchestrierung:** Der Sidecar (Hermes Agent) ist ein First-Class-Akteur im Kanban. KI erstellt, bearbeitet und schließt Tasks — aber immer innerhalb der gleichen Governance-Gates wie menschliche Entwickler.
- **Pipeline = Task-Kette:** CI/CD ist kein separates Subsystem. Build, Promote, Approve und Rollback sind spezialisierte Task-Typen mit typisierten Dependencies. Das eliminiert Sync-Probleme zwischen "Pipeline-Engine" und "Task-System".

**Grenzen (wo Kanban First NICHT gilt):**
- Read-Only-Queries (Suche, Reports, Dashboards) laufen direkt ohne Task.
- Automatische Trigger (Lifecycle-Übergänge, Closed-Loop, Drift-Detector) sind Reaktionen auf Task-Abschlüsse, keine eigenen Tasks.
- System-Administration (Schema-Migration, User-Management) bleibt Outside-Band.

#### Prinzip 2: Rust First (wo es Sinn macht)

**Performance-kritische Pfade und sicherheitsrelevante Komponenten werden in Rust (PyO3) implementiert.** Business-Logik, API-Routing und UI bleiben in Python/TypeScript.

**Bereits implementiert (4 PyO3-Extensions):**
- `julyve_graph` — Blast-Radius BFS (42-93x faster als Python)
- `julyve_mcp` — MCP Server mit Streamable HTTP + Zero-Trust Gate
- `julyve_pii` — Reversibler PII-Scrubber fuer Sovereign AI Gateway
- `julyve_ltree` — Subtree/Ancestors/LCA-Traversierung bei 10k+ Knoten

**Wo Rust First ab v006.1 zusaetzlich sinnvoll ist:**
- **Kanban Pre-Flight Conflict Checker:** Die Beruehrungsmatrix-Abfrage (`eam_task_touched_nodes` mit `ltree`-GIST-Overlap gegen alle aktiven Tasks) muss < 5ms bleiben, auch bei 500+ gleichzeitigen Tasks. Eine PyO3-Extension fuer den Konflikt-Check-Algorithmus ist der natuerliche naechste Schritt.
- **Deployment Pipeline Validator:** Die 2-stufige Drift-Detection (Pre-Build + Pre-Promotion) scannt SBOMs, Image-Digests und Region-Allowlists. Rust fuer die Parse- und Match-Engine, Python fuer die Orchestrierung.
- **Audit-Trail Hash Chain:** Die revisionssichere Verkettung von Kanban-Tasks (`audit_signature` SHA-256) sollte in Rust berechnet werden, um Timing-Attack-Sicherheit zu garantieren.

**Grenzen (wo Rust First NICHT gilt):**
- FastAPI-Routing, Pydantic-Validierung, ORJSON-Serialisierung -> Python (reicht voellig).
- React/TypeScript-Frontend -> offensichtlich.
- LLM-Prompt-Konstruktion und Graph-RAG -> Python (Oekosystem-Abhaengigkeit).
- Einfache CRUD-Operationen -> Python (kein Performance-Gewinn).
- Entscheidungsregel: **Rust nur dort, wo messbarer Performance- oder Sicherheitsgewinn entsteht, nicht "weil es cool ist".**

### 4.4 Architektonisches Fazit (Argon Review) — erweitert

Durch die Verschmelzung von Multi-User-Koordination und CI/CD-Pipeline in einer einzigen, deklarativen **Kanban-Orchestrationsschicht** erreichen wir fuer Julyve v006 ein Hoechstmass an konzeptioneller Eleganz:
1. **Radikale Vereinfachung des Graph-Kerns:** Der Graph (`eam_nodes`, `eam_edges`) bleibt frei von fluechtigen Workflow-, Lock- und Pipeline-Zustaenden.
2. **Garantierte Konfliktfreiheit vor Arbeitsbeginn:** Die Kombination aus `ltree`-basierter Beruehrungsmatrix (`eam_task_touched_nodes`) und semantischem Intent verhindert Merge-Hoellen, bevor die erste Zeile Code oder Architektur durch den Sidecar generiert wird.
3. **Lueckenlose Compliance (ISO 27001 / SOC2 / EU AI Act):** Jeder KI-Eingriff (`PROPOSED_CHANGE`), jedes 4-Augen-Review (`chk_sod_enforcement`), jede SBOM und jede Promotion bis zur `DeploymentInstance` auf Ebene 0 ist als unveraenderliche Kette in `eam_kanban_tasks` revisionssicher dokumentiert.
4. **Kanban First als Orchestrierungsparadigma:** Eine einzige Koordinationsschicht fuer Menschen, KI-Agenten und Pipeline-Schritte — keine verteilten Locks, keine separaten Pipeline-Engines, keine Review-States auf Graph-Knoten.
5. **Rust First wo es messbar zaehlt:** Performance-kritische Pfade (Graph-Traversierung, Konflikt-Check, Drift-Detection, Audit-Hash) in PyO3, Business-Logik in Python — pragmatisch, nicht dogmatisch.

---

**Supersedes:** `08_deployment_instance.md` und `09_multiuser_deployment.md` (deren Inhalte sind vollstaendig in dieses Dokument integriert und radikal vereinfacht).
