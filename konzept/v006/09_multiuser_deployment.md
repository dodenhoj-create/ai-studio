> **⚠️ DEPRECATED — Superseded by `10_kanban_deployment_overall.md`**
> Inhalte vollständig integriert und radikal vereinfacht.

# Julyve v006 — Konzept-Erweiterung: Multi-User Entwicklung & Deployment Pipeline

**Datum:** 09.11.2026  
**Autor:** Gemini Argon (Senior Enterprise Architect & Product Strategist)  
**Status:** ARCHITECTURE VALIDATION & DESIGN SPECIFICATION  
**Kontext:** Prerequisite für `08_deployment_instance.md` (24. Typ)

---

## Executive Summary (Argon-Urteil vorab)

Die Analyse des aktuellen v006-Standes zeigt eine gefährliche Lücke: Wir haben mit `DeploymentInstance` ein hochmodernes EAM-Laufzeit-Tracking geschaffen, behandeln aber den Weg dorthin (Ebene-2-Entwicklung und Deployment) noch wie ein Single-Player-Spiel. Ein direkter Übergang von `TEST_PASSED` zu `DEPLOYED_PRODUCTION` ohne mehrstufiges Staging und ohne erzwingbares 4-Augen-Prinzip (Segregation of Duties, SoD) bricht jede Enterprise-Compliance (IDW PS 330, ISO 27001, DORA).

**Aber Vorsicht:** Wir dürfen Julyve **nicht** zu einem schlechten Jira-Klon oder einer zweiten GitLab-CI-Engine aufblähen! Dieses Konzept schließt die Lücke nach dem Prinzip **"Orchestrate & Govern, Don't Duplicate"**:
1. **Multi-User auf Ebene 2:** Kein schwerfälliges Git-Branching im Graphen, sondern **Optimistic Concurrency + Echtzeit-Presence (Soft-Lock)** kombiniert mit einer harten, DB-seitig erzwungenen **4-Augen-Review-State-Machine**.
2. **Deployment Pipeline:** Einführung eines **Promotion-Modells (Build-Once, Promote-Many)**. Der Code-Knoten kompiliert genau einmal zu einem unverwüstlichen Artefakt (`ARTIFACT_BUILT`), das dann über Stages (`DEV` → `TEST` → `STAGING` → `PROD`) als `DeploymentInstance` weitergereicht wird.

---

## AUFGABE 1: Multi-User Development Konzept

### 1.1 Concurrent Edit Strategy: Optimistic + Ephemeral Presence

Pessimistic Locking (hartes Auschecken von Knoten in der Datenbank) ist in modernen Cloud-Architekturen ein Anti-Pattern (Gefahr von "Orphaned Locks" bei Browser-Absturz oder abgebrochenen KI-Sessions).

**Die Lösung für Julyve:**
1. **Datenbank-Ebene (Hard Gate):** Wir behalten das bestehende `rev`-Feld (Optimistic Concurrency Control). Wenn User A (arbeitet auf `rev=4`) speichert, wird daraus `rev=5`. Speichert User B (ebenfalls auf Basis von `rev=4`) zwei Sekunden später, wirft die API `409 Conflict`.
2. **Applikations-Ebene (Soft-Lock / Presence):** Über WebSockets (oder Redis/Postgres UNLOGGED Tables mit 60s TTL) wird ein **Ephemeral Presence Lock** gestreamt. Öffnet ein Developer den Editor eines `datenmodell`-Knotens, sehen alle anderen User im Graphen ein pulsierendes Avatar-Badge: *"🔒 In Bearbeitung durch Max M. (seit 2 Min)"*.
3. **Parallel Work auf verschiedenen Ästen:** Da `rev` pro Knoten (`eam_nodes`) und **nicht** global für den gesamten `ltree`-Baum gilt, können Entwickler A (`modul` "Checkout") und Entwickler B (`modul` "Inventory") völlig konfliktfrei parallel im selben Baum arbeiten.
4. **Kein Git-Branching im Graphen:** Wir führen **keine** Baum-Branches ein! Für alternative Ansätze reichen die bestehenden **Varianten** (`is_active_variant`, max. 3 pro Knoten). Parallele Feature-Entwicklung findet auf verschiedenen `modul`- und `code`-Knoten statt.

### 1.2 Review-System & Segregation of Duties (SoD)

Um IDW PS 330 (4-Augen-Prinzip vor Produktivsetzung) zu erfüllen, trennen wir den technischen Reifegrad (`lifecycle_status` Klasse D) vom organisatorischen Prüfzustand (`review_state`).

#### State-Machine: `review_state` (für Ebene-2-Knoten)

```
                  ┌──────────────────────────────────────┐
                  ▼                                      │ (Edit / rev++)
               [DRAFT] ──────────────────────────┐       │
                  │                              │       │
                  │ submit_for_review()          │       │
                  ▼                              │       │
             [IN_REVIEW]                         │       │
              /       \                          │       │
   approve() /         \ request_changes()       │       │
   (SoD!)   ▼           ▼                        │       │
      [APPROVED]    [CHANGES_REQUESTED] ─────────┼───────┘
          │                                      │
          └──────────────────────────────────────┘
```

#### SoD-Regeln (Segregation of Duties):
1. **Autor != Reviewer:** Der User, der die Änderung durchgeführt oder das Review angefordert hat (`review_requested_by`), darf **niemals** der Freigeber (`reviewed_by`) sein. Dies wird per PostgreSQL `CHECK`-Constraint bzw. Trigger hart erzwungen!
2. **Auto-Reset bei Mutation:** Jede inhaltliche Änderung am Knoten (`content`, `properties`) erhöht `rev` und setzt `review_state` sofort automatisch auf `DRAFT` zurück.
3. **Gate für Lifecycle Klasse D:** Ein `code`-Knoten kann den Status `TEST_PASSED` zwar automatisch durch den Hermes-Runner erhalten, aber er darf **nicht** in den neuen Status `ARTIFACT_BUILT` (oder eine `STAGING`/`PROD` Promotion) übergehen, solange `review_state != 'APPROVED'`.

### 1.3 KI + Mensch Kollaboration

Wenn Mensch und KI (z.B. via `verfeinern_vollstaendig`) gleichzeitig im Baum agieren, gelten folgende eiserne Vorrangregeln:

1. **Human First (Vorrang-Regel):** Hat ein menschlicher User einen aktiven Soft-Lock (Presence) auf einem Knoten, überspringt der KI-Agent diesen Knoten oder legt seine Arbeit zwingend als **inaktive Variante** (`is_active_variant = false`) ab. Ein KI-Job darf niemals den laufenden Editor-Buffer eines Menschen mit einem `rev`-Update abschießen.
2. **KI-Autonomie mit Sicherheitsnetz:** Die Kaskade `verfeinern_vollstaendig` (`idee` → `konzept` → `datenmodell` → `modul` → `code`) darf **ohne** menschliches Zwischen-Gate durchlaufen, **solange** die Zielknoten im Status `DRAFT` sind. Das bereits existierende *Zero-Trust Agentic Mutation Gate* schützt alle Knoten, die bereits `APPROVED` sind (dort erzeugt die KI nur *Proposed-Change-Drafts*).
3. **Varianten-Lifecycle (Garbage Collection):** Erzeugt die KI 3 Varianten und der Lead Developer wählt Variante 2 (`is_active_variant = true`) und setzt den Knoten auf `IN_REVIEW`, werden Variante 1 und 3 beim Übergang auf `APPROVED` automatisch archiviert (`is_archived = true`), um den Graphen sauber zu halten.
4. **AI Session Context:** Jede KI-Operation erhält eine `ai_session_id`. Im UI gibt es einen "AI Activity Feed" (*"🤖 Claude-3.5-Sonnet hat im Lauf #a8f9 vor 3 Min. 8 Knoten unter 'Phoenix Order Service' generiert – [Alle im Diff-Viewer prüfen]"*).

### 1.4 Team-Struktur und Assignment (Kein Jira-Bloat!)

Wir bauen **kein** separates Sprint- oder Ticket-System. Die bestehenden Ebene-2-Knoten (`konzept`, `datenmodell`, `modul`, `code`) **sind** die Arbeitspakete!

* **Zuweisung:** Jeder Knoten erhält zwei leichtgewichtige Felder: `assigned_to` (Bearbeiter) und `reviewer_id` (Prüfer).
* **Arbeitssicht:** Ein `modul`-Knoten mit `lifecycle_status = 'PLAN'` und `assigned_to = <user_uuid>` ist automatisch ein "Offener Task" für diesen Entwickler.

### 1.5 SQL-DDL: Multi-User, Locking & Review

```sql
-- ============================================================================
-- MIGRATION: 09_multi_user_and_review.sql
-- ============================================================================

-- 1. Review State Enum
CREATE TYPE eam_review_state AS ENUM (
    'DRAFT',
    'IN_REVIEW',
    'CHANGES_REQUESTED',
    'APPROVED'
);

-- 2. Erweiterung der Haupttabelle eam_nodes
ALTER TABLE eam_nodes
    ADD COLUMN assigned_to UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN review_state eam_review_state NOT NULL DEFAULT 'DRAFT',
    ADD COLUMN review_requested_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN reviewed_at TIMESTAMPTZ,
    ADD COLUMN review_comment TEXT,
    ADD COLUMN last_ai_session_id UUID;

-- 3. Harte Segregation of Duties (SoD) Constraint (IDW PS 330)
ALTER TABLE eam_nodes
    ADD CONSTRAINT chk_sod_four_eyes
    CHECK (
        review_state != 'APPROVED' 
        OR (
            reviewed_by IS NOT NULL 
            AND review_requested_by IS NOT NULL 
            AND reviewed_by != review_requested_by
        )
    );

-- 4. Trigger: Auto-Reset von APPROVED auf DRAFT bei inhaltlicher Änderung
CREATE OR REPLACE FUNCTION trg_fn_reset_review_on_mutation()
RETURNS TRIGGER AS $$
BEGIN
    -- Wenn sich Inhalt oder relevante Properties ändern, erlischt das Review-Approval
    IF (OLD.name IS DISTINCT FROM NEW.name OR 
        OLD.description IS DISTINCT FROM NEW.description OR 
        OLD.properties IS DISTINCT FROM NEW.properties) 
       AND OLD.review_state = 'APPROVED' 
       AND NEW.review_state = 'APPROVED' THEN
        
        NEW.review_state := 'DRAFT';
        NEW.reviewed_by := NULL;
        NEW.reviewed_at := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_reset_review_on_mutation
BEFORE UPDATE ON eam_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_reset_review_on_mutation();

-- 5. Ephemeral Soft-Locks (UNLOGGED für maximale Performance ohne WAL-Overhead)
CREATE UNLOGGED TABLE eam_node_locks (
    node_id UUID PRIMARY KEY REFERENCES eam_nodes(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL,
    locked_by_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    locked_by_agent_session UUID,
    lock_type VARCHAR(20) NOT NULL CHECK (lock_type IN ('HUMAN_EDIT', 'AI_REFINEMENT')),
    acquired_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '2 minutes')
);

CREATE INDEX idx_node_locks_expires ON eam_node_locks(expires_at);
```

### 1.6 UI-Konzept: Multi-User & Review

1. **Kanban / Review-Queue ("My Work"-Tab):**
   Eine gefilterte Ansicht auf `eam_nodes` (Ebene 2), gruppiert nach Spalten:
   * `To Do (PLAN / DRAFT)` (Gefiltert auf `assigned_to = me`)
   * `In Progress (AI_REFINED / ET_VALIDATED)`
   * `Needs My Review (IN_REVIEW)` (Gefiltert auf `reviewer_id = me` ODER meine Rolle = `lead_developer` & `review_requested_by != me`)
   * `Ready for Build (TEST_PASSED & APPROVED)`
2. **Conflict-Resolution-Dialog (bei 409 Conflict):**
   Statt einer Fehlermeldung öffnet sich der bereits vom *Zero-Trust Gate* bekannte **Side-by-Side Diff-Viewer**: Links *"Deine ungespeicherte Version"*, Rechts *"Version rev+1 aus der Datenbank (von Kollege X / KI)"*. Aktionen: `[Meine Änderungen verwerfen]`, `[Abschnitte manuell mergen & als rev+2 speichern]`.

---

## AUFGABE 2: Deployment Pipeline Konzept

### 2.1 Stage-Definition & Build-Lifecycle

Der bisherige Sprung `TEST_PASSED` → `DEPLOYED_PRODUCTION` wird durch das Enterprise-Prinzip **"Build Once, Promote Many"** ersetzt.

#### Erweiterung Lifecycle Klasse D (für `code`-Knoten):
Wir fügen exakt **einen** neuen Status zwischen `TEST_PASSED` und `DEPLOYED_PRODUCTION` ein: **`ARTIFACT_BUILT`**.

```
PLAN → AI_GENERATING → AI_REFINED → ET_VALIDATED → TEST_PASSED ──(Gate: Review=APPROVED)──► ARTIFACT_BUILT ──(Erst bei PROD-Deploy)──► DEPLOYED_PRODUCTION
```
*Warum keine Status wie `DEPLOYED_DEV` oder `DEPLOYED_STAGING` am `code`-Knoten?*  
Weil derselbe Code-Stand gleichzeitig auf `STAGING` (v1.2.0) und `PROD` (v1.1.0) sein kann oder auf 3 verschiedenen `TEST`-Umgebungen läuft! Wo was läuft, wird **ausschließlich** über die `DeploymentInstance`-Knoten und deren `environment_stage` abgebildet. Der `code`-Knoten wechselt erst dann final auf `DEPLOYED_PRODUCTION`, wenn mindestens eine `DeploymentInstance` mit `environment_stage = 'PROD'` den Status `ACTIVE` erreicht.

#### Flexible Stage-Kette pro Workspace:
Standardmäßig gibt es 4 Stages: `DEV` → `TEST` → `STAGING` → `PROD` (plus `DR` für Disaster Recovery).
Über die Workspace-Policy (`workspace_settings.pipeline_stages`) kann ein Mittelständler die Kette verkürzen (z.B. nur `DEV` → `PROD`), während eine Bank die volle 4er-Kette erzwingt.

#### Pipeline Flow-Diagramm (End-to-End)

```
[code: TEST_PASSED & review=APPROVED]
       │
       ▼ (1) Drift Detector (Code-Scan: requirements.txt / Dockerfile vs. EAM)
[Build Engine: Hermes / GitHub Actions]
       │  Erzeugt Docker Image (sha256:8f4a...) + SBOM (CycloneDX)
       ▼
[code: ARTIFACT_BUILT]
       │
       ├──► [Deploy DEV] ──► DeploymentInstance (DEV, v1.2.0) ──► Smoke Tests (Auto)
       │                                                               │ (Pass)
       │    ┌──────────────────────────────────────────────────────────┘
       │    ▼ (Promotion: Gleiches Image sha256:8f4a..., neue Env-Config)
       ├──► [Promote TEST] ──► DeploymentInstance (TEST, v1.2.0) ──► Integration Tests
       │                                                               │ (Pass)
       │    ┌──────────────────────────────────────────────────────────┘
       │    ▼ (Promotion + Config Drift Check)
       ├──► [Promote STAGING] ──► DeploymentInstance (STAGING, v1.2.0) ──► UAT
       │                                                                     │
       │    ┌────────────────────────────────────────────────────────────────┘
       │    ▼
       │  ╔══════════════════════════════════════════════════════════════════╗
       │  ║ APPROVAL GATE: chief_architect + application_owner (4-Augen SoD) ║
       │  ╚══════════════════════════════════════════════════════════════════╝
       │    │
       │    ▼ (Promotion to PROD)
       └──► [Promote PROD] ──► DeploymentInstance (PROD, v1.2.0, operational=ACTIVE)
                                      │
                                      ├──► Setzt Vorgänger-PROD-Instanz (v1.1.0) auf END_OF_LIFE
                                      └──► CLOSED LOOP TRIGGER:
                                             ├──► code       → DEPLOYED_PRODUCTION
                                             ├──► Application → ACTIVE
                                             └──► Board      → BOARD_VERIFIED
```

### 2.2 RBAC-Matrix für die Deployment Pipeline

| Aktion / Gate | `lead_developer` | `domain_architect` | `application_owner` | `chief_architect` | `security_compliance` | `org_super_admin` |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| Code Review (`IN_REVIEW` → `APPROVED`) | ✅ (SoD!) | ✅ (SoD!) | ❌ | ✅ | ❌ | ❌ |
| Trigger Build (`TEST_PASSED` → `ARTIFACT_BUILT`) | ✅ | ✅ | ❌ | ✅ | ❌ | ❌ |
| Deploy / Promote to **DEV** | ✅ | ✅ | ❌ | ✅ | ❌ | ❌ |
| Promote `DEV` → **TEST** | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ |
| Promote `TEST` → **STAGING** | ❌ | ✅ | ✅ | ✅ | ❌ | ❌ |
| **PROD Approval Gate** (Sign-Off) | ❌ | ❌ | ✅ (Pfl. 1) | ✅ (Pfl. 2) | 🔍 (Veto-Recht) | ❌ (SoD!) |
| Execute Promote `STAGING` → **PROD** | ❌ | ❌ | ✅* | ✅* | ❌ | ✅* |
| **Emergency Rollback** (auf PROD) | ❌ | ❌ | ✅ | ✅ | ❌ | ✅ |

*\*Nach erfolgreichem PROD Approval Gate (beide Pflicht-Sign-Offs liegen vor).*  
*Hinweis zu `org_super_admin`: Darf aus SoD-Gründen (IDW PS 330) kein fachliches PROD-Approval geben, darf aber nach erfolgtem Approval die technische Promotion triggern oder Notfall-Rollbacks ausführen.*

### 2.3 Promotion-Prozess, Build & Drift Detection

1. **Reproduzierbarer Build & Artifact Storage:**
   Hermes A2A (oder ein externer Runner) baut das Image aus `commit_hash` + `Dockerfile`. Das Image wird in die hinterlegte OCI-Registry (z.B. Harbor, AWS ECR, GHCR) gepusht. Wichtig: In der `DeploymentInstance` speichern wir neben dem `version_tag` (`v1.2.0`) zwingend den **unveränderlichen `image_digest`** (`sha256:...`).
2. **SBOM (Software Bill of Materials):**
   Beim Build-Schritt generiert Trivy/Syft automatisch eine **CycloneDX SBOM (JSON)**. Diese wird am Build-Run gespeichert und mit der `DeploymentInstance` verknüpft. Damit kann der `security_compliance_officer` später auf Knopfdruck abfragen: *"Welche PROD-Deployments enthalten Log4j oder FastAPI < 0.109?"*
3. **Technischer Ablauf einer Promotion (z.B. `TEST` → `STAGING`):**
   * Es wird **kein** neuer Build gestartet!
   * Die Pipeline nimmt die `artifact_uri` + `image_digest` der `TEST`-DeploymentInstance.
   * Sie verbindet dieses Image mit der Ziel-`RunEnvironment` (die für `STAGING` markiert ist).
   * Environment-spezifische Konfigurationen (Env-Vars, Secrets-Referenzen aus Vault/K8s-Secrets) werden von der Ziel-`RunEnvironment` bezogen.
   * Es entsteht ein **neuer** `DeploymentInstance`-Knoten auf der `STAGING`-RunEnvironment, verknüpft über die neue Kante **`relDeploymentPromotedFrom`** mit der `TEST`-Instanz.
4. **Zweistufiger Drift Detector:**
   * **Gate 1 (Pre-Build):** Scannt den Quellcode (`requirements.txt`, `package.json`, `docker-compose.yml`) gegen erlaubte `ITComponent`-Knoten im EAM. Bei Verstoß: Build bricht ab.
   * **Gate 2 (Pre-Promotion):** Prüft vor jedem Stage-Wechsel, ob die Ziel-`RunEnvironment` alle benötigten Infrastruktur-Services (z.B. PostgreSQL 16, Redis) bereitstellt und ob die Region-Allowlist der `RunEnvironment` zur Data-Classification der `Application` passt (DSGVO/Cloud-Act-Check!).
5. **Deployment-Strategie (Keep it Simple):**
   Standard ist **Rolling Update** (über den darunterliegenden Orchestrator wie K8s/Docker Swarm). Volles Canary/Blue-Green-Traffic-Splitting im ersten Wurf in Julyve selbst zu bauen, wäre massives Over-Engineering. Wenn der Kunde Argo Rollouts nutzt, meldet Argo den Status einfach per Webhook an Julyve zurück.

### 2.4 Rollback & Incident Management

Was passiert, wenn `v1.2.0` auf `PROD` (oder bei Smoke-Tests auf `DEV`) crasht?

1. **Fehlschlag auf DEV/TEST (Smoke-Test Failure):**
   Die neue `DeploymentInstance` geht auf `operational_status = 'FAILED'` und `lifecycle_status = 'END_OF_LIFE'`. Die Pipeline stoppt sofort (Auto-Abort). War dort vorher `v1.1.0` aktiv, bleibt `v1.1.0` unangetastet auf `ACTIVE`.
2. **Rollback auf PROD (Der Ernstfall):**
   * **Prozess:** Ein `chief_architect` oder `application_owner` klickt auf der fehlgeschlagenen PROD-Instanz (`v1.2.0`) auf **`[Rollback to v1.1.0]`** (oder der Health-Check triggert nach 3 Fehlversuchen beim Start einen Auto-Rollback).
   * **Auswirkung auf `DeploymentInstance` (`v1.2.0`):** `operational_status` → `'ROLLED_BACK'`, `lifecycle_status` → `'END_OF_LIFE'`.
   * **Auswirkung auf Vorgänger-`DeploymentInstance` (`v1.1.0`):** Wird reaktiviert! `lifecycle_status` wechselt von `'END_OF_LIFE'` zurück auf `'ACTIVE'`, `operational_status` → `'RUNNING'`.
   * **Auswirkung auf `Application`:** Bleibt auf **`ACTIVE`**! Warum? Weil durch das Reaktivieren von `v1.1.0` die Applikation in Produktion weiterhin läuft (kein Grund, die ganze App im EAM auf `PHASE_OUT` zu setzen). Nur wenn es *überhaupt keine* lauffähige Vorgänger-Instanz gibt (Erst-Deployment gescheitert), fällt die `Application` zurück auf `PLAN`.
   * **Auswirkung auf `code`-Knoten (von `v1.2.0`):** Fällt von `DEPLOYED_PRODUCTION` zurück auf `TEST_FAILED` (mit Vermerk des PROD-Incidents), damit die Entwickler wissen, dass der Code gefixt werden muss.
3. **Incident Dokumentation (Ohne 25. Knoten-Typ!):**
   Wir führen **keinen** neuen EAM-Knoten-Typ `Incident` ein (Julyve ist kein ServiceNow!). Stattdessen erhält die `DeploymentInstance` ein JSONB-Feld `incident_meta` (mit `incident_id`, `external_ticket_url`, `root_cause_summary`, `rolled_back_at`, `triggered_by`) und wir schreiben einen unveränderlichen Eintrag in die Audit-Tabelle.

### 2.5 CI/CD Integration (Internal Hermes vs. External GitHub/GitLab)

Julyve unterstützt zwei Modi nahtlos über dasselbe Datenmodell:
* **Modus 1: Julyve Internal (Hermes A2A):** Für KI-generierte Microservices und schnelle Prototypen. Julyve steuert Build, Sandbox-Test und Container-Push direkt.
* **Modus 2: External CI/CD (GitHub Actions / GitLab CI / Azure DevOps):** Für bestehende Enterprise-Repos.
  * **Outbound (Julyve → CI/CD):** Klickt der Architect in Julyve auf *"Promote to STAGING"*, feuert Julyve einen Webhook (`repository_dispatch`) an GitHub Actions.
  * **Inbound (CI/CD → Julyve):** Die externe Pipeline sendet Status-Updates per Webhook (`POST /api/v1/pipelines/events`) mit HMAC-SHA256 Signatur an Julyve. Im UI wird der Status per **Server-Sent Events (SSE) / WebSocket** live an den Browser gestreamt (kein Polling!).

### 2.6 SQL-DDL: Pipeline, Promotions & Approvals

```sql
-- ============================================================================
-- MIGRATION: 10_deployment_pipeline.sql
-- ============================================================================

-- 1. Erweiterung Lifecycle Klasse D um ARTIFACT_BUILT
ALTER TYPE eam_lifecycle_class_d ADD VALUE IF NOT EXISTS 'ARTIFACT_BUILT' AFTER 'TEST_PASSED';

-- 2. Neuer Edge-Typ für Promotion-Tracking (Lineage zwischen Stages)
--    Verbindet DeploymentInstance (Ziel, z.B. STAGING) -> DeploymentInstance (Quelle, z.B. TEST)
INSERT INTO eam_edge_types (name, source_type, target_type, description)
VALUES ('relDeploymentPromotedFrom', 'DeploymentInstance', 'DeploymentInstance', 'Zeigt an, aus welcher vorherigen Stage-Instanz dieses Deployment promoted wurde.');

-- 3. Tabelle für Pipeline-Runs (Build & Deployment Tracking + SBOM)
CREATE TABLE eam_pipeline_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    code_node_id UUID NOT NULL REFERENCES eam_nodes(id) ON DELETE CASCADE,
    deployment_instance_id UUID REFERENCES eam_nodes(id) ON DELETE SET NULL,
    
    run_type VARCHAR(30) NOT NULL CHECK (run_type IN ('BUILD', 'DEPLOY', 'PROMOTE', 'ROLLBACK')),
    target_stage VARCHAR(20) CHECK (target_stage IN ('DEV', 'TEST', 'STAGING', 'PROD', 'DR')),
    runner_provider VARCHAR(30) NOT NULL DEFAULT 'HERMES_A2A' CHECK (runner_provider IN ('HERMES_A2A', 'GITHUB_ACTIONS', 'GITLAB_CI', 'AZURE_DEVOPS', 'CUSTOM_WEBHOOK')),
    external_run_id VARCHAR(255),
    external_logs_url TEXT,
    
    status VARCHAR(30) NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'AWAITING_APPROVAL', 'PASSED', 'FAILED', 'ABORTED', 'ROLLED_BACK')),
    
    -- Reproduzierbarkeit & Security
    commit_hash VARCHAR(64) NOT NULL,
    image_digest VARCHAR(128), -- z.B. sha256:8f4a...
    artifact_uri TEXT,
    sbom_cyclonedx JSONB,      -- Software Bill of Materials
    drift_check_result JSONB,  -- Ergebnis des Pre-Build / Pre-Promote Drift Detectors
    incident_meta JSONB,       -- Falls Rollback/Failure: Grund, Ticket-URL, etc.
    
    triggered_by UUID NOT NULL REFERENCES users(id),
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX idx_pipeline_runs_code ON eam_pipeline_runs(code_node_id);
CREATE INDEX idx_pipeline_runs_deploy ON eam_pipeline_runs(deployment_instance_id);

-- 4. Revisionssichere Approval-Gates (IDW PS 330 / SOX Audit-Trail)
CREATE TABLE eam_pipeline_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_run_id UUID NOT NULL REFERENCES eam_pipeline_runs(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    target_stage VARCHAR(20) NOT NULL,
    
    required_role VARCHAR(50) NOT NULL, -- z.B. 'chief_architect', 'application_owner'
    approved_by UUID REFERENCES users(id),
    decision VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    comment TEXT,
    decided_at TIMESTAMPTZ,
    
    -- Kryptografischer Hash über (pipeline_run_id + image_digest + approved_by + decided_at) für Manipulationsschutz
    audit_signature VARCHAR(128),
    
    UNIQUE(pipeline_run_id, required_role)
);

-- 5. SoD-Trigger für Pipeline Approvals: Der gleiche User darf nicht zwei Pflichtrollen im selben Gate abhaken!
CREATE OR REPLACE FUNCTION trg_fn_enforce_pipeline_approval_sod()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.decision = 'APPROVED' THEN
        -- Prüfe, ob derselbe User in diesem Pipeline-Run schon eine andere Rolle approved hat
        IF EXISTS (
            SELECT 1 FROM eam_pipeline_approvals
            WHERE pipeline_run_id = NEW.pipeline_run_id
              AND id != NEW.id
              AND approved_by = NEW.approved_by
              AND decision = 'APPROVED'
        ) THEN
            RAISE EXCEPTION 'Segregation of Duties Violation: User % cannot sign off multiple required roles for the same deployment gate.', NEW.approved_by;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_enforce_pipeline_approval_sod
BEFORE UPDATE ON eam_pipeline_approvals
FOR EACH ROW EXECUTE FUNCTION trg_fn_enforce_pipeline_approval_sod();
```

### 2.7 UI-Konzept: Pipeline-View & Approval-Dialog

1. **Stage-Board (auf Applikations-Ebene):**
   Öffnet man eine `Application` (z.B. *"Phoenix Order Service"*), zeigt der Tab **"Deployments & Pipeline"** 4 horizontale Karten für `DEV`, `TEST`, `STAGING`, `PROD`:
   * **DEV:** `🟢 v1.3.0-rc1` (Commit `a91f2`, vor 10 Min, RunEnv: `k8s-dev-eu`) → Button: `[Promote to TEST ➔]`
   * **TEST:** `🟢 v1.2.0` (Commit `7b3d1`, vor 2 Std, RunEnv: `k8s-test-eu`) → Button: `[Promote to STAGING ➔]`
   * **STAGING:** `🟢 v1.2.0` (Commit `7b3d1`, UAT Passed, Drift: `CLEAN`) → Button: `[🔒 Request PROD Promotion]`
   * **PROD:** `🟢 v1.1.0` (Commit `3c9e0`, seit 14 Tagen aktiv, 3 Replicas) → Button: `[⏪ Rollback]`
2. **PROD Approval-Gate Modal:**
   Ein klickbares Sicherheits-Checklisten-Dialogfeld:
   * ✅ **Code Review (4-Augen):** Approved by *Sarah L. (Lead Dev)*
   * ✅ **Architecture & Region Drift:** `CLEAN` (RunEnv `k8s-prod-frankfurt` ist DSGVO-konform)
   * ✅ **SBOM Vulnerability Scan:** `0 Critical, 0 High`
   * ⏳ **Sign-Off 1 (`application_owner`):** `[ Jetzt digital signieren ]`
   * ⏳ **Sign-Off 2 (`chief_architect`):** `[ Warte auf Chief Architect... ]`

---

## AUFGABE 3: Integration mit `DeploymentInstance` (`08_deployment_instance.md`)

Wie greifen Multi-User-Review, Pipeline und das bereits validierte `DeploymentInstance`-Modell ineinander? Hier ist das exakte Zusammenspiel der Ebenen:

```
EBENE 2 (Entwicklung)                  PIPELINE ENGINE                     EBENE 0 (EAM Inventory)
─────────────────────                  ───────────────                     ───────────────────────
[code: rev=5]
  ├─ review_state: APPROVED (SoD!)
  └─ status: TEST_PASSED
        │
        ├────────────────────────────► [Pipeline Run: BUILD]
        │                                ├─ Image: sha256:8f4a...
        │                                └─ SBOM: CycloneDX
        ▼                                      │
[code: ARTIFACT_BUILT] ◄───────────────────────┘
        │
        │                              [Pipeline Run: DEPLOY DEV]
        │                                      │
        │  relCodeToDeployment                 ▼
        ├────────────────────────────► [DeploymentInstance: DEV] ────────► [RunEnvironment: DEV]
        │                                (v1.2.0, sha256:8f4a, ACTIVE)
        │                                      │
        │                                      ▼ (relDeploymentPromotedFrom)
        │                              [DeploymentInstance: STAGING] ────► [RunEnvironment: STAGING]
        │                                (v1.2.0, sha256:8f4a, ACTIVE)
        │                                      │
        │                                      ▼ (PROD Approval Gate: 2x Sign-Off)
        │  relCodeToDeployment         [DeploymentInstance: PROD] ───────► [RunEnvironment: PROD]
        └────────────────────────────►   (v1.2.0, sha256:8f4a, ACTIVE)
                                               │
                                               ▼
                                 ╔═══════════════════════════╗
                                 ║   CLOSED-LOOP-TRIGGER     ║
                                 ╚═══════════════════════════╝
                                   1. Alte PROD-Instanz (v1.1.0) → END_OF_LIFE
                                   2. code (Ebene 2)             → DEPLOYED_PRODUCTION
                                   3. Application (Ebene 0)      → ACTIVE
                                   4. Architektur-Board          → BOARD_VERIFIED
```

### Die 3 zentralen Integrations-Gesetze:

1. **Wie erzeugt eine Promotion eine neue `DeploymentInstance`?**
   Bei jeder Promotion (z.B. von `STAGING` nach `PROD`) kopiert die Pipeline die unveränderlichen Artefakt-Daten (`version_tag`, `commit_hash`, `artifact_uri`, `image_digest`) der Quell-`DeploymentInstance` in einen **neuen** `DeploymentInstance`-Knoten unter dem `ltree`-Pfad der Ziel-`RunEnvironment` (`root.ws.RunEnvironment.<prod_env_uuid>.DeploymentInstance.<new_deploy_uuid>`). Beide Knoten werden über `relDeploymentPromotedFrom` verbunden, und beide zeigen über `relCodeToDeployment` auf denselben `code`-Knoten.
2. **Wie hängen Review-States mit Pipeline-Stages zusammen?**
   * Auf `DEV` darf zu Testzwecken auch ein `code`-Knoten deployed werden, der noch `review_state = 'DRAFT'` oder `'IN_REVIEW'` hat (Feature-Preview / Sandbox).
   * Ab Stage **`TEST`** (und zwingend für `STAGING` und `PROD`) prüft die Datenbank als Hard-Gate: `code.review_state == 'APPROVED'`. Ohne 4-Augen-Code-Review keine Promotion!
3. **Wo greift der Closed-Loop-Trigger jetzt?**
   Exakt wie in `08_deployment_instance.md` spezifiziert, aber nun abgesichert durch die Pipeline: Der Trigger feuert **ausschließlich**, wenn eine `DeploymentInstance` mit `environment_stage = 'PROD'` (und `is_implicit = false`) den Status `operational_status = 'RUNNING'` und `lifecycle_status = 'ACTIVE'` erreicht – was technisch nur noch möglich ist, wenn zuvor das `eam_pipeline_approvals`-Gate passiert wurde.

---

## AUFGABE 4: Kritische Validierung (Argon-Style)

Als Enterprise Architect lege ich den Finger in die Wunde dieses Entwurfs:

### 1. Ist das Konzept über-engineered für den Mittelstand oder genau richtig für Enterprise?
* **Für regulierte Enterprises (Banken, Versicherungen, KRITIS, Automotive):** **Genau richtig.** Ohne nachweisbares 4-Augen-Prinzip auf Code- UND Deployment-Ebene (`chk_sod_four_eyes` + `eam_pipeline_approvals`) sowie SBOM-Tracking wird Julyve bei keinem CISO oder Wirtschaftsprüfer (IDW PS 330 / DORA / NIS-2) durchkommen.
* **Für den Mittelstand (50–500 Mitarbeiter, 5 Entwickler):** **In der Vollausbaustufe zu schwerfällig!** Wenn ein 3-Mann-Entwicklerteam für jeden Bugfix 4 Stages (`DEV` → `TEST` → `STAGING` → `PROD`) durchklicken und auf zwei Manager-Freigaben warten muss, schalten sie Julyve nach einer Woche ab.
* **Architektur-Lösung ("Progressive Governance"):** Wir führen auf Workspace-Ebene einen Schalter `governance_profile` ein:
  * `LIGHT (Agile/SME)`: Stages sind nur `DEV` → `PROD`. `PROD`-Promotion braucht nur das Code-Review (`lead_developer`), kein separates 2-Rollen-Gate.
  * `ENTERPRISE (Regulated)`: Volle 4 Stages, harte SoD-Constraints, Pflicht-Approval-Gate vor `PROD`.

### 2. Wo liegen die größten Risiken?
* **Risiko 1: Die "CI/CD-Falle" (Scope Creep):** Das größte Produkt-Risiko ist, dass Kunden plötzlich verlangen, komplexe Build-Skripte, Caching-Strategien oder Matrix-Builds *in* Julyve zu konfigurieren. **Gegenmaßnahme:** Julyve ist eine **Deployment-Governance-Plane**, keine Build-Farm! Hermes A2A baut nur standardisierte Docker-Container aus Ebene-2-Code. Alles, was komplexer ist, läuft in GitHub Actions / GitLab CI und meldet nur Artefakt + Status per Webhook an Julyve.
* **Risiko 2: Review-Bottleneck bei KI-Massenproduktion:** Wenn ein Developer mit `verfeinern_vollstaendig` in 2 Minuten 25 Knoten generiert, stirbt der zweite Developer, wenn er 25 Knoten einzeln auf `APPROVED` klicken muss. **Gegenmaßnahme:** Wir brauchen ein **"Batch/Subtree-Review"**! Ein Reviewer kann auf einem `modul`-Knoten klicken: *"Approve Subtree (inkl. 4 Code-Knoten)"* in einer einzigen konsolidierten Diff-Ansicht, solange er selbst an keinem der Kind-Knoten der Autor war.

### 3. Gibt es einfachere Alternativen, die gleich viel Wert liefern?
* Ja, beim **Team-Assignment** und **Incident-Management** haben wir uns bereits für die radikal einfachere Alternative entschieden:
  * **Kein Task-/Sprint-Board-Objektmodell:** `assigned_to` direkt auf `eam_nodes` spart uns 4 Tabellen und 3 Monate UI-Entwicklung bei 95% gleichem Nutzen.
  * **Kein `Incident`-Knoten-Typ:** Das Speichern von Rollback-Gründen in `incident_meta` (JSONB) hält das 24-Typen-EAM-Modell sauber.

### 4. Kompatibilität mit LeanIX-Migration (Kunde hat keine Pipeline / kein Ebene 2)
Ein klassischer Enterprise-Kunde migriert 500 `Application`-Knoten und 200 `ITComponent`-Knoten aus LeanIX nach Julyve. Er nutzt für 480 dieser Apps weder den Julyve KI-Code-Generator (Ebene 2) noch unsere Pipeline. Bricht unser Konzept?
* **Nein, es ist zu 100% abwärtskompatibel durch 3 Mechanismen:**
  1. **Implicit Deployments (`is_implicit = true`):** Wie in `08_deployment_instance.md` definiert, erhalten importierte LeanIX-Apps beim Import automatisch eine implizite `DeploymentInstance` (`PROD`), damit sie sofort als `ACTIVE` gelten, ohne je eine Pipeline gesehen zu haben.
  2. **Optionale `code_node_id` für Bestands-Apps:** Für Apps, die nicht in Julyve auf Ebene 2 entwickelt werden, aber trotzdem über GitHub Actions deployed werden, machen wir `code_node_id` in `eam_pipeline_runs` optional (bzw. erlauben die direkte Verknüpfung mit `application_id`). So kann ein LeanIX-Bestandskunde schon am ersten Tag den GitHub-Webhook (`POST /api/v1/deployments/register`) einbinden und sieht live seine Promotions von `STAGING` nach `PROD` im EAM-Graphen – ganz ohne Ebene-2-Baum!
  3. **Graduelle Adoption:** Der Kunde startet mit reinem EAM (LeanIX-Ersatz) → aktiviert dann das Webhook-Tracking für bestehende CI/CD-Pipelines (Ebene 0 `DeploymentInstance`) → und nutzt schließlich für *neue* Microservices die KI-Entwicklung auf Ebene 2 inkl. Multi-User-Review und Hermes-Pipeline.

---

### Fazit & Freigabe durch Gemini Argon
Mit dieser Spezifikation sind alle Vorbedingungen für `08_deployment_instance.md` erfüllt. Das Zusammenspiel aus **Ephemeral Presence + 4-Augen-Review (Aufgabe 1)** und dem **Build-Once-Promote-Many Pipeline-Modell (Aufgabe 2)** hebt Julyve v006 von einem innovativen KI-Prototyping-Tool auf das Niveau einer **prüfsicheren Enterprise Architecture & Delivery Platform**. 

**Empfehlung:** SQL-Migrationen `09` und `10` gemeinsam mit der `DeploymentInstance`-Migration ausrollen und im UI zwingend das *Subtree-Batch-Review* sowie das *Governance-Profil (Light vs. Enterprise)* implementieren.