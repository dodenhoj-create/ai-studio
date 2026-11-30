-- ============================================================================
-- Migration 0013: DeploymentInstance (24. Knoten-Typ)
-- Konzept: 10_kanban_deployment_overall.md (Teil 2)
-- Erstellt: 09.11.2026
-- Idempotent: ALTER TABLE ADD CONSTRAINT IF NOT EXISTS via DO blocks
-- ============================================================================

-- 0. canonical_node_type Enum um DeploymentInstance erweitern
--    ALTER TYPE ADD VALUE kann nicht in einer Transaction mit anderen Statements laufen
--    → als separates Statement ausführen (asyncpg führt DO-Blöcke separat aus)
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_enum e 
        JOIN pg_type t ON e.enumtypid = t.oid 
        JOIN pg_namespace n ON t.typnamespace = n.oid
        WHERE t.typname = 'canonical_node_type' 
        AND n.nspname = 'julyve_enterprise'
        AND e.enumlabel = 'DeploymentInstance'
    ) THEN
        ALTER TYPE julyve_enterprise.canonical_node_type ADD VALUE 'DeploymentInstance' AFTER 'RunEnvironment';
    END IF;
END $$;

-- 1. Layer-Constraint aktualisieren (DeploymentInstance in LAYER_0_INFRA)
-- Drop old constraint and add updated one (includes DeploymentInstance)
-- Use plain ALTER TABLE (not DO block) to avoid transaction poisoning
ALTER TABLE architecture_nodes DROP CONSTRAINT IF EXISTS chk_layer_type_consistency;
ALTER TABLE architecture_nodes ADD CONSTRAINT chk_layer_type_consistency CHECK (
    (layer = 'LAYER_0_INFRA' AND node_type IN (
        'RunEnvironment',
        'DeploymentInstance'
    )) OR
    (layer = 'LAYER_1_EAM' AND node_type IN (
        'Objective', 'Application', 'ITComponent', 'Interface', 'BusinessCapability', 'Process',
        'TechnicalStack', 'Provider', 'DataObject', 'ITArchitecture', 'UserGroup', 'Project'
    )) OR
    (layer = 'LAYER_2_EXECUTION' AND node_type IN (
        'idee', 'attribut', 'konzept', 'design', 'prozess',
        'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test'
    ))
);

-- 2. Lifecycle-Class Constraint — SKIPPED (lifecycle_class column not implemented yet)
-- TODO: Add lifecycle_class column in a future migration, then add this constraint.

-- 3. JSONB-Validierung für DeploymentInstance Pflichtfelder
ALTER TABLE architecture_nodes DROP CONSTRAINT IF EXISTS chk_deployment_instance_props;
ALTER TABLE architecture_nodes ADD CONSTRAINT chk_deployment_instance_props CHECK (
    node_type != 'DeploymentInstance' OR (
        properties ? 'version_tag' AND
        properties ? 'environment_stage' AND
        properties->>'environment_stage' IN ('DEV', 'TEST', 'STAGING', 'PROD', 'DR') AND
        properties ? 'operational_status' AND
        properties->>'operational_status' IN ('RUNNING', 'STARTING', 'STOPPED', 'DEGRADED', 'CRASH_LOOP', 'UNKNOWN', 'ROLLED_BACK', 'FAILED') AND
        properties ? 'drift_status' AND
        properties->>'drift_status' IN ('IN_SYNC', 'VERSION_DRIFT', 'CONFIG_DRIFT', 'MISSING_IN_RUNTIME', 'UNTRACKED') AND
        properties ? 'is_implicit'
    )
);

-- 4. Performance-Index für Versions- und Drift-Abfragen
CREATE INDEX IF NOT EXISTS idx_nodes_deployment_version
ON architecture_nodes ((properties->>'version_tag'))
WHERE node_type = 'DeploymentInstance';

CREATE INDEX IF NOT EXISTS idx_nodes_deployment_drift
ON architecture_nodes ((properties->>'drift_status'))
WHERE node_type = 'DeploymentInstance';

CREATE INDEX IF NOT EXISTS idx_nodes_deployment_stage
ON architecture_nodes ((properties->>'environment_stage'))
WHERE node_type = 'DeploymentInstance';

-- 5. Edge-Typen werden als Strings in architecture_edges.edge_type gespeichert
--    Keine separate architecture_edge_types Tabelle vorhanden
--    Neue Edge-Typen: relApplicationToDeployment, relRunEnvToDeployment,
--    relCodeToDeployment, relDeploymentToITComponent, relDeploymentPromotedFrom

-- 6. Closed-Loop-Trigger: PROD-Deployment schließt den Entwicklungszyklus
CREATE OR REPLACE FUNCTION trg_fn_deployment_closed_loop()
RETURNS TRIGGER AS $$
DECLARE
    v_app_id UUID;
    v_env_stage TEXT;
    v_code_id UUID;
BEGIN
    IF NEW.node_type = 'DeploymentInstance'
       AND NEW.status = 'ACTIVE'
       AND (OLD.status IS DISTINCT FROM 'ACTIVE')
       AND NEW.properties->>'is_implicit' = 'false'
       AND NEW.properties->>'environment_stage' = 'PROD'
       AND NEW.properties->>'operational_status' = 'RUNNING' THEN

        v_env_stage := NEW.properties->>'environment_stage';

        -- Finde die zugehörige logische Application
        SELECT source_id INTO v_app_id
        FROM architecture_edges
        WHERE target_id = NEW.id AND edge_type = 'relApplicationToDeployment'
        LIMIT 1;

        -- Finde den verknüpften code-Knoten
        SELECT source_id INTO v_code_id
        FROM architecture_edges
        WHERE target_id = NEW.id AND edge_type = 'relCodeToDeployment'
        LIMIT 1;

        IF v_app_id IS NOT NULL THEN
            -- 1. Alte PROD-Instanzen auf END_OF_LIFE setzen
            UPDATE architecture_nodes n
            SET status = 'END_OF_LIFE',
                properties = jsonb_set(n.properties, '{operational_status}', '"STOPPED"'),
                updated_at = NOW()
            FROM architecture_edges e
            WHERE e.source_id = v_app_id
              AND e.target_id = n.id
              AND e.edge_type = 'relApplicationToDeployment'
              AND n.id != NEW.id
              AND n.status = 'ACTIVE'
              AND n.properties->>'environment_stage' = 'PROD';

            -- 2. Logische Application auf ACTIVE setzen
            UPDATE architecture_nodes
            SET status = 'ACTIVE', updated_at = NOW()
            WHERE id = v_app_id AND status IN ('PLAN', 'PHASE_IN');

            -- 3. code-Knoten auf DEPLOYED_PRODUCTION setzen
            IF v_code_id IS NOT NULL THEN
                UPDATE architecture_nodes
                SET status = 'DEPLOYED_PRODUCTION', updated_at = NOW()
                WHERE id = v_code_id AND status IN ('ARTIFACT_BUILT', 'TEST_PASSED');
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_deployment_closed_loop ON architecture_nodes;
CREATE TRIGGER trg_deployment_closed_loop
AFTER UPDATE OF status ON architecture_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_deployment_closed_loop();

-- 7. Migration bestehender relApplicationToRunEnvironment Edges
--    Konvertiere direkte Edges in implizite DeploymentInstances
--    Nur in Schemata die architecture_edges und architecture_nodes haben
DO $$
DECLARE
    v_has_edges BOOLEAN;
    v_has_nodes BOOLEAN;
    r RECORD;
    v_new_deploy_id UUID;
    v_clean_id TEXT;
    v_new_ltree ltree;
    v_env_stage TEXT;
    v_env_path ltree;
BEGIN
    -- Check if required tables exist in current schema
    SELECT EXISTS (SELECT 1 FROM information_schema.tables 
                    WHERE table_name = 'architecture_edges' AND table_schema = current_schema()) INTO v_has_edges;
    SELECT EXISTS (SELECT 1 FROM information_schema.tables 
                    WHERE table_name = 'architecture_nodes' AND table_schema = current_schema()) INTO v_has_nodes;
    IF NOT (v_has_edges AND v_has_nodes) THEN
        RETURN;
    END IF;
    FOR r IN
        SELECT
            e.id AS edge_id,
            e.workspace_id,
            app.id AS app_id,
            app.name AS app_name,
            env.id AS env_id,
            env.name AS env_name,
            env.hierarchy_path AS env_path
        FROM architecture_edges e
        JOIN architecture_nodes app ON e.source_id = app.id AND app.node_type = 'Application'
        JOIN architecture_nodes env ON e.target_id = env.id AND env.node_type = 'RunEnvironment'
        WHERE e.edge_type = 'relApplicationToRunEnvironment'
    LOOP
        v_new_deploy_id := gen_random_uuid();
        v_clean_id := replace(v_new_deploy_id::text, '-', '_');
        v_env_path := r.env_path;
        v_new_ltree := v_env_path || ('DeploymentInstance.' || v_clean_id)::ltree;

        -- Stage heuristisch aus dem RunEnv-Namen ableiten
        IF r.env_name ILIKE '%test%' OR r.env_name ILIKE '%dev%' THEN
            v_env_stage := 'TEST';
        ELSIF r.env_name ILIKE '%stag%' THEN
            v_env_stage := 'STAGING';
        ELSE
            v_env_stage := 'PROD';
        END IF;

        -- DeploymentInstance Knoten anlegen
        INSERT INTO architecture_nodes (
            id, workspace_id, name, node_type, layer,
            status, hierarchy_path, properties,
            created_at, updated_at
        ) VALUES (
            v_new_deploy_id,
            r.workspace_id,
            r.app_name || ' (' || v_env_stage || ' Instance)',
            'DeploymentInstance',
            'LAYER_0_INFRA',
            'ACTIVE',
            v_new_ltree,
            jsonb_build_object(
                'version_tag', 'untracked',
                'environment_stage', v_env_stage,
                'operational_status', 'RUNNING',
                'drift_status', 'UNTRACKED',
                'is_implicit', true,
                'migrated_from_edge_id', r.edge_id::text
            ),
            NOW(), NOW()

        );

        -- Edge: Application -> DeploymentInstance
        INSERT INTO architecture_edges (id, workspace_id, source_id, target_id, edge_type)
        VALUES (gen_random_uuid(), r.workspace_id, r.app_id, v_new_deploy_id, 'relApplicationToDeployment');

        -- Edge: RunEnvironment -> DeploymentInstance
        INSERT INTO architecture_edges (id, workspace_id, source_id, target_id, edge_type)
        VALUES (gen_random_uuid(), r.workspace_id, r.env_id, v_new_deploy_id, 'relRunEnvToDeployment');

        -- Alte direkte Kante als deprecated markieren (nicht löschen — Audit-Trail)
        UPDATE architecture_edges SET edge_type = edge_type || '_deprecated'
        WHERE id = r.edge_id AND edge_type = 'relApplicationToRunEnvironment';

    END LOOP;
END $$;
