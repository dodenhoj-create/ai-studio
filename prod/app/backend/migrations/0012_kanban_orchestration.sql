-- ============================================================================
-- Migration 0012: Kanban-Orchestrierungs-Tabellen
-- Konzept: 10_kanban_deployment_overall.md (Teil 1)
-- Erstellt: 09.11.2026
-- Idempotent: CREATE TYPE IF NOT EXISTS, CREATE TABLE IF NOT EXISTS
-- ============================================================================

-- 1. Task-Typen Enum (idempotent — skip if exists)
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type t JOIN pg_namespace n ON t.typnamespace = n.oid 
                   WHERE t.typname = 'eam_task_type' AND n.nspname = current_schema()) THEN
        CREATE TYPE eam_task_type AS ENUM (
            'DEV_MUTATION',
            'PROPOSED_CHANGE',
            'CODE_REVIEW',
            'PIPELINE_BUILD',
            'PIPELINE_PROMOTE',
            'APPROVAL_GATE',
            'PIPELINE_ROLLBACK'
        );
    END IF;
END $$;

-- 2. Task-Status Enum (idempotent)
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type t JOIN pg_namespace n ON t.typnamespace = n.oid 
                   WHERE t.typname = 'eam_task_status' AND n.nspname = current_schema()) THEN
        CREATE TYPE eam_task_status AS ENUM (
            'BACKLOG',
            'BLOCKED',
            'READY',
            'IN_PROGRESS',
            'IN_REVIEW',
            'APPROVED',
            'COMPLETED',
            'FAILED',
            'CANCELLED'
        );
    END IF;
END $$;

-- 3. Touch-Intent Enum (idempotent)
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type t JOIN pg_namespace n ON t.typnamespace = n.oid 
                   WHERE t.typname = 'eam_touch_intent' AND n.nspname = current_schema()) THEN
        CREATE TYPE eam_touch_intent AS ENUM (
            'READ_CONTEXT',
            'MODIFY_NODE',
            'MODIFY_SUBTREE',
            'CREATE_CHILD'
        );
    END IF;
END $$;

-- 4. Zentrale Kanban-Task-Tabelle (im Enterprise-Meta-Schema)
CREATE TABLE IF NOT EXISTS eam_kanban_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    application_id UUID,
    
    task_type eam_task_type NOT NULL,
    status eam_task_status NOT NULL DEFAULT 'BACKLOG',
    title VARCHAR(255) NOT NULL,
    description TEXT,
    
    -- Akteure & Segregation of Duties (SoD)
    created_by VARCHAR(128) NOT NULL,
    assignee_id VARCHAR(128),
    reviewer_id VARCHAR(128),
    required_role VARCHAR(64),
    
    -- Spezifische Metadaten (Build, Pipeline, Review, Proposed Changes)
    task_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    
    -- Pipeline Trace ID (gruppiert Tasks einer Pipeline-Kette)
    pipeline_trace_id UUID,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    
    -- Harte SoD-Durchsetzung: Reviewer != Assignee
    CONSTRAINT chk_sod_enforcement CHECK (
        reviewer_id IS NULL OR assignee_id IS NULL OR reviewer_id != assignee_id
    )
);

CREATE INDEX IF NOT EXISTS idx_kanban_tasks_ws ON eam_kanban_tasks(workspace_id);
CREATE INDEX IF NOT EXISTS idx_kanban_tasks_app ON eam_kanban_tasks(application_id);
CREATE INDEX IF NOT EXISTS idx_kanban_tasks_status ON eam_kanban_tasks(workspace_id, status);
CREATE INDEX IF NOT EXISTS idx_kanban_tasks_assignee ON eam_kanban_tasks(assignee_id, status);
CREATE INDEX IF NOT EXISTS idx_kanban_tasks_trace ON eam_kanban_tasks(pipeline_trace_id) WHERE pipeline_trace_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_kanban_tasks_reviewer ON eam_kanban_tasks(reviewer_id, status) WHERE status = 'IN_REVIEW';

-- 5. Berührungsmatrix (welche Graph-Nodes berührt ein Task?)
CREATE TABLE IF NOT EXISTS eam_task_touched_nodes (
    task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    node_id UUID NOT NULL,
    node_path ltree,
    touch_intent eam_touch_intent NOT NULL,
    initial_node_rev INTEGER NOT NULL,
    PRIMARY KEY (task_id, node_id)
);

CREATE INDEX IF NOT EXISTS idx_touched_nodes_path ON eam_task_touched_nodes USING GIST (node_path);
CREATE INDEX IF NOT EXISTS idx_touched_nodes_node ON eam_task_touched_nodes(node_id, touch_intent);
CREATE INDEX IF NOT EXISTS idx_touched_nodes_active ON eam_task_touched_nodes(task_id) WHERE touch_intent IN ('MODIFY_NODE', 'MODIFY_SUBTREE');

-- 6. Task-Dependencies (DAG für Sequenzierung & Pipeline-Verkettung)
CREATE TABLE IF NOT EXISTS eam_task_dependencies (
    dependent_task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    prerequisite_task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    dependency_type VARCHAR(32) NOT NULL DEFAULT 'BLOCKS'
        CHECK (dependency_type IN ('BLOCKS', 'PIPELINE_CHAIN', 'APPROVAL_FOR')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dependent_task_id, prerequisite_task_id),
    CONSTRAINT chk_no_self_dependency CHECK (dependent_task_id != prerequisite_task_id)
);

CREATE INDEX IF NOT EXISTS idx_task_deps_prereq ON eam_task_dependencies(prerequisite_task_id);
CREATE INDEX IF NOT EXISTS idx_task_deps_dependent ON eam_task_dependencies(dependent_task_id);

-- 7. Revisionssichere Audit-Signatur für Pipeline-Approvals (SHA-256 Hash)
--    Wird berechnet über (pipeline_run_id + image_digest + approved_by + decided_at)
CREATE TABLE IF NOT EXISTS eam_pipeline_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_task_id UUID NOT NULL REFERENCES eam_kanban_tasks(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL,
    target_stage VARCHAR(20) NOT NULL CHECK (target_stage IN ('DEV', 'TEST', 'STAGING', 'PROD', 'DR')),
    
    required_role VARCHAR(50) NOT NULL,
    approved_by VARCHAR(128),
    decision VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    comment TEXT,
    decided_at TIMESTAMPTZ,
    
    -- Kryptografischer Hash für Manipulationsschutz (IDW PS 330 / SOX)
    audit_signature VARCHAR(128),
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    UNIQUE(pipeline_task_id, required_role)
);

-- 8. SoD-Trigger: Gleicher User darf nicht zwei Pflichtrollen im selben Gate abzeichnen
CREATE OR REPLACE FUNCTION trg_fn_enforce_pipeline_approval_sod()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.decision = 'APPROVED' THEN
        IF EXISTS (
            SELECT 1 FROM eam_pipeline_approvals
            WHERE pipeline_task_id = NEW.pipeline_task_id
              AND id != NEW.id
              AND approved_by = NEW.approved_by
              AND decision = 'APPROVED'
        ) THEN
            RAISE EXCEPTION 'SoD Violation: User % cannot sign off multiple required roles for the same deployment gate.', NEW.approved_by;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_enforce_pipeline_approval_sod ON eam_pipeline_approvals;
CREATE TRIGGER trg_enforce_pipeline_approval_sod
BEFORE UPDATE ON eam_pipeline_approvals
FOR EACH ROW EXECUTE FUNCTION trg_fn_enforce_pipeline_approval_sod();

-- 9. Auto-Dependency-Check: Wenn ein Task auf COMPLETED wechselt,
--    werden wartende (BLOCKED) Tasks re-geprüft
CREATE OR REPLACE FUNCTION trg_fn_unblock_dependent_tasks()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status = 'COMPLETED' THEN
        UPDATE eam_kanban_tasks t
        SET status = 'READY'
        WHERE t.status = 'BLOCKED'
          AND EXISTS (
              SELECT 1 FROM eam_task_dependencies d
              WHERE d.dependent_task_id = t.id
                AND d.prerequisite_task_id = NEW.id
                AND d.dependency_type IN ('BLOCKS', 'PIPELINE_CHAIN')
          )
          AND NOT EXISTS (
              SELECT 1 FROM eam_task_dependencies d2
              JOIN eam_kanban_tasks t2 ON d2.prerequisite_task_id = t2.id
              WHERE d2.dependent_task_id = t.id
                AND d2.dependency_type IN ('BLOCKS', 'PIPELINE_CHAIN')
                AND t2.status NOT IN ('COMPLETED', 'APPROVED')
          );
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_unblock_dependent_tasks ON eam_kanban_tasks;
CREATE TRIGGER trg_unblock_dependent_tasks
AFTER UPDATE OF status ON eam_kanban_tasks
FOR EACH ROW EXECUTE FUNCTION trg_fn_unblock_dependent_tasks();
