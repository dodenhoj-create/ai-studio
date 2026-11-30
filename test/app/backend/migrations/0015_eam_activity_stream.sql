-- =====================================================================================
-- EAM ACTIVITY STREAM (t_d517b528) — eam_audit_log
--
-- Phase 1 MVP Dashboard: Das "Latest Updates"-Widget soll NUR Business-Events
-- zeigen (Seal-Änderungen, Owner-Zuweisungen, ADR-Entscheide, L2-Deployments) —
-- keine Container-/RunEnv-Revisionen aus dem Landscape-Import.
--
-- Diese Migration legt die Business-Events-Audit-Tabelle im Meta-Schema an.
-- Sie ist RLS-geschützt (an Workspace + User gebunden, Defense-in-Depth wie
-- user_dashboard_prefs, Migration 0014) und wird idempotent bei Startup
-- (database.init_eam_activity_stream) angelegt.
--
-- event_domain Werte:
--   seal_change      — Quality Seal Übergang (lx_state alt → neu)
--   owner_assigned   — Business/Data/IT/AI Owner zugewiesen (4-Säulen)
--   adr_decision     — Architecture Decision Record Entscheidung (Status-Wechsel)
--   l2_deployment    — Ebene-2-KI-Projekt Deployment (Klasse-D CLOSED LOOP)
--
-- user_id ist TEXT (gleiche Realität wie 0014: users.id ist TEXT) — Dev-Mode
-- schreibt "user" (kein UUID). details trägt den Kontext (alt/neu, Namen).
--
-- Die Tabelle lebt im Meta-Schema (julyve_enterprise), NICHT pro Workspace —
-- Activity-Stream-Queries joinen über workspace_id, RLS filtert nach dem
-- aktuellen Workspace-Kontext (app.current_workspace_id).
-- =====================================================================================

CREATE TABLE IF NOT EXISTS julyve_enterprise.eam_audit_log (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id   UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    event_domain   TEXT NOT NULL,             -- seal_change | owner_assigned | adr_decision | l2_deployment
    node_id        UUID,                      -- betroffener EAM-Knoten (NULL = workspace-weit)
    action         TEXT NOT NULL,             -- z.B. 'APPROVED→BROKEN', 'business_owner SET', 'deployed'
    user_id        TEXT NOT NULL DEFAULT 'system',  -- wer hat es veranlasst
    details        JSONB NOT NULL DEFAULT '{}'::jsonb,  -- Kontext: alt/neu, node_name, pillar...
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_eam_audit_ws_time
    ON julyve_enterprise.eam_audit_log (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_eam_audit_domain
    ON julyve_enterprise.eam_audit_log (workspace_id, event_domain, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_eam_audit_node
    ON julyve_enterprise.eam_audit_log (workspace_id, node_id);

-- Defense-in-Depth: RLS FORCE — Pool verbindet als postgres (Tabellen-Owner),
-- FORCE bindet auch den Owner an die Policies (wie 0014).
ALTER TABLE julyve_enterprise.eam_audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.eam_audit_log FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pol_eam_audit_tenant_read  ON julyve_enterprise.eam_audit_log;
DROP POLICY IF EXISTS pol_eam_audit_tenant_write ON julyve_enterprise.eam_audit_log;

CREATE POLICY pol_eam_audit_tenant_read ON julyve_enterprise.eam_audit_log
    FOR SELECT
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    );

CREATE POLICY pol_eam_audit_tenant_write ON julyve_enterprise.eam_audit_log
    FOR INSERT WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    );

-- =====================================================================================
-- Audit-Trigger in ALLEN existierenden Workspace-Schemata + Meta.
-- Die Trigger-Funktion wird in jedem Schema angelegt (search_path-sicher, via
-- {SCHEMA}-Platzhalter in workspace_schema_template.sql für NEW Workspaces —
-- dieser SQL-Block läuft bei Startup über alle bekannten Schemata).
-- =====================================================================================

-- Trigger-Funktion: schreibt Audit-Rows bei Seal-, Owner- und Klasse-D-Status-
-- Änderungen. INSERT in die Meta-Tabelle (qualifiziert — der Trigger läuft
-- innerhalb der WS-Schema-Transaktion, search_path zeigt aufs WS-Schema).
-- Diese Funktion wird VOM PYTHON-STARTUP pro Schema {SCHEMA}-ersetzt ausgeführt
-- (database.init_enterprise_meta) — NICHT von diesem File direkt.
CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_eam_audit_business_events() RETURNS TRIGGER
LANGUAGE plpgsql AS $fn$
BEGIN
    -- 1) Quality Seal Übergänge (APPROVED/DRAFT/BROKEN/REJECTED...)
    IF TG_OP = 'UPDATE' AND OLD.lx_state IS DISTINCT FROM NEW.lx_state THEN
        INSERT INTO julyve_enterprise.eam_audit_log
            (workspace_id, event_domain, node_id, action, user_id, details)
        VALUES (
            NEW.workspace_id, 'seal_change', NEW.id,
            OLD.lx_state || '→' || NEW.lx_state,
            COALESCE(NEW.updated_by::text, 'system'),
            jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type,
                               'alt', OLD.lx_state, 'neu', NEW.lx_state)
        );
    END IF;

    -- 2) Owner-Zuweisungen (4 Säulen, Fast-Path-Spalten)
    IF TG_OP = 'UPDATE' THEN
        IF OLD.business_owner_id IS DISTINCT FROM NEW.business_owner_id
           OR OLD.data_owner_id    IS DISTINCT FROM NEW.data_owner_id
           OR OLD.it_owner_id      IS DISTINCT FROM NEW.it_owner_id
           OR OLD.ai_owner_id      IS DISTINCT FROM NEW.ai_owner_id THEN
            INSERT INTO julyve_enterprise.eam_audit_log
                (workspace_id, event_domain, node_id, action, user_id, details)
            VALUES (
                NEW.workspace_id, 'owner_assigned', NEW.id,
                CASE
                    WHEN OLD.business_owner_id IS DISTINCT FROM NEW.business_owner_id THEN 'business_owner ' || COALESCE(NEW.business_owner_id::text, 'cleared')
                    WHEN OLD.data_owner_id     IS DISTINCT FROM NEW.data_owner_id     THEN 'data_owner '     || COALESCE(NEW.data_owner_id::text, 'cleared')
                    WHEN OLD.it_owner_id       IS DISTINCT FROM NEW.it_owner_id       THEN 'it_owner '       || COALESCE(NEW.it_owner_id::text, 'cleared')
                    ELSE 'ai_owner ' || COALESCE(NEW.ai_owner_id::text, 'cleared')
                END,
                COALESCE(NEW.updated_by::text, 'system'),
                jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type,
                    'business_owner', NEW.business_owner_id,
                    'data_owner', NEW.data_owner_id,
                    'it_owner', NEW.it_owner_id,
                    'ai_owner', NEW.ai_owner_id)
            );
        END IF;
    END IF;

    -- 3) ADR-Entscheide / Klasse-D-Closed-Loop (idee → DEPLOYED_PRODUCTION)
    --    ITArchitecture/Project (Klasse C) = Board-Entscheidungen; Klasse D
    --    (Ebene 2 KI-Projekte) = Deployment. Beides Business-Events.
    IF TG_OP = 'UPDATE' AND OLD.status IS DISTINCT FROM NEW.status THEN
        IF NEW.node_type IN ('ITArchitecture', 'Project') THEN
            INSERT INTO julyve_enterprise.eam_audit_log
                (workspace_id, event_domain, node_id, action, user_id, details)
            VALUES (
                NEW.workspace_id, 'adr_decision', NEW.id,
                OLD.status || '→' || NEW.status,
                COALESCE(NEW.updated_by::text, 'system'),
                jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type)
            );
        ELSIF NEW.node_type IN ('idee', 'code', 'modul') AND NEW.layer = 'LAYER_2_EXECUTION'
              AND NEW.status = 'DEPLOYED_PRODUCTION' THEN
            INSERT INTO julyve_enterprise.eam_audit_log
                (workspace_id, event_domain, node_id, action, user_id, details)
            VALUES (
                NEW.workspace_id, 'l2_deployment', NEW.id,
                OLD.status || '→' || NEW.status,
                COALESCE(NEW.updated_by::text, 'system'),
                jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type,
                                   'layer', NEW.layer)
            );
        END IF;
    END IF;

    RETURN COALESCE(NEW, OLD);
END;
$fn$;

-- Trigger an alle Workspace-Schemata hängen (idempotent). julyve_enterprise
-- hat einen eigenen Shared-Schema-Trigger (siehe unten).
DO $mig$
DECLARE
    s text;
BEGIN
    FOR s IN SELECT nspname FROM pg_namespace
              WHERE nspname LIKE 'julyve_ws_%'
    LOOP
        EXECUTE format(
            'DROP TRIGGER IF EXISTS trg_eam_audit_business_events ON %I.architecture_nodes', s);
        EXECUTE format(
            'CREATE TRIGGER trg_eam_audit_business_events
             AFTER INSERT OR UPDATE ON %I.architecture_nodes
             FOR EACH ROW EXECUTE FUNCTION %I.trg_fn_eam_audit_business_events()', s, s);
    END LOOP;
END $mig$;

-- Shared-Schema (julyve_enterprise) bekommt denselben Trigger.
DROP TRIGGER IF EXISTS trg_eam_audit_business_events ON julyve_enterprise.architecture_nodes;
CREATE TRIGGER trg_eam_audit_business_events
AFTER INSERT OR UPDATE ON julyve_enterprise.architecture_nodes
FOR EACH ROW EXECUTE FUNCTION julyve_enterprise.trg_fn_eam_audit_business_events();
