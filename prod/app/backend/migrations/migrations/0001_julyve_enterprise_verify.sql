-- Verifikation EAM Sprint 1.1: julyve_enterprise Schema
\set ON_ERROR_STOP off
SET search_path TO julyve_enterprise, public;

\echo '=== 1. Extensions ==='
SELECT extname, extversion FROM pg_extension WHERE extname IN ('ltree','pgcrypto','uuid-ossp') ORDER BY extname;

\echo '=== 2. Tabellen ==='
SELECT tablename FROM pg_tables WHERE schemaname='julyve_enterprise'
  AND tablename !~ '_p[0-9]+$' AND tablename !~ '_p[0-9]{2}$' ORDER BY tablename;

\echo '=== 3. Partitionen (architecture_nodes) ==='
SELECT count(*) AS node_partitions FROM pg_tables
 WHERE schemaname='julyve_enterprise' AND tablename LIKE 'architecture\_nodes\_p%';

\echo '=== 4. Enum canonical_node_type (23 Werte) ==='
SELECT count(*) AS enum_values FROM pg_enum e JOIN pg_type t ON t.oid=e.enumtypid
 WHERE t.typname='canonical_node_type';

\echo '=== 5. Test-Inserts: RunEnvironment, Application, idee ==='
SELECT set_config('app.current_workspace_id','11111111-1111-1111-1111-111111111111',false);

BEGIN;
INSERT INTO architecture_nodes (workspace_id,node_type,layer,name,hierarchy_path)
VALUES ('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA','Azure-EU-Central-1','root.ws_test.azure_eu_central_1')
RETURNING id,node_type,status,lx_state;

INSERT INTO architecture_nodes (workspace_id,node_type,layer,name,hierarchy_path)
VALUES ('11111111-1111-1111-1111-111111111111','Application','LAYER_1_EAM','Phoenix Order Service','root.ws_test.app_phoenix')
RETURNING id,node_type,status,lx_state;

INSERT INTO architecture_nodes (workspace_id,node_type,layer,name,hierarchy_path)
VALUES ('11111111-1111-1111-1111-111111111111','idee','LAYER_2_EXECUTION','Idee: Order-Service Neuaufbau','root.ws_test.idee_phoenix')
RETURNING id,node_type,status,lx_state;
COMMIT;

\echo '=== 6. Revision-Historie automatisch geschrieben? ==='
SELECT node_type_snapshot, cnt FROM (
  SELECT snapshot->>'node_type' AS node_type_snapshot, count(*) cnt
    FROM architecture_node_revisions
   WHERE workspace_id='11111111-1111-1111-1111-111111111111'
   GROUP BY 1) t;

\echo '=== 7. Quality-Seal-Trigger: idee APPROVED ohne Owner -> muss FEHLEN ==='
BEGIN;
SAVEPOINT s1;
UPDATE architecture_nodes SET lx_state='APPROVED'
 WHERE workspace_id='11111111-1111-1111-1111-111111111111' AND node_type='idee';
ROLLBACK TO SAVEPOINT s1;
\echo '(Fehlermeldung oben erwartet: Missing Business/AI Owner)'
COMMIT;

\echo '=== 8. Ownership insert + Sync-Trigger ==='
BEGIN;
INSERT INTO node_ownership_assignments
  (workspace_id,node_id,pillar,owner_user_id,signoff_state)
SELECT workspace_id,id,'BUSINESS_OWNER','aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee','APPROVED'
  FROM architecture_nodes
 WHERE workspace_id='11111111-1111-1111-1111-111111111111' AND node_type='Application';
SELECT business_owner_id IS NOT NULL AS bo_synced,
       ownership_governance->'BUSINESS_OWNER'->>'state' AS bo_gov_state
  FROM architecture_nodes
 WHERE workspace_id='11111111-1111-1111-1111-111111111111' AND node_type='Application';
SELECT raci_role,custom_role_detail FROM node_subscriptions
 WHERE workspace_id='11111111-1111-1111-1111-111111111111' AND raci_role='ACCOUNTABLE';
COMMIT;

\echo '=== 9. RLS-Test: non-superuser, falscher Workspace sieht nichts ==='
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='julyve_app_nobypass') THEN
        CREATE ROLE julyve_app_nobypass LOGIN PASSWORD 'julyve_test_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END $$;
GRANT USAGE ON SCHEMA julyve_enterprise TO julyve_app_nobypass;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA julyve_enterprise TO julyve_app_nobypass;
ALTER DEFAULT PRIVILEGES IN SCHEMA julyve_enterprise GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO julyve_app_nobypass;
SET ROLE julyve_app_nobypass;
SELECT set_config('app.current_workspace_id','22222222-2222-2222-2222-222222222222',false);
SELECT count(*) AS should_be_0_wrong_ws FROM architecture_nodes;
SELECT set_config('app.current_workspace_id','11111111-1111-1111-1111-111111111111',false);
SELECT count(*) AS should_be_1_app FROM architecture_nodes WHERE node_type='Application';
RESET ROLE;

\echo '=== 10. ltree GiST ==='
SELECT indexname,indexdef FROM pg_indexes
 WHERE schemaname='julyve_enterprise' AND indexname='idx_nodes_path_gist';

-- Cleanup Test-Daten (Rollback ueber alles, Workspace unberuehrt)
SELECT set_config('app.current_workspace_id','11111111-1111-1111-1111-111111111111',false);
DELETE FROM architecture_nodes WHERE workspace_id='11111111-1111-1111-1111-111111111111';
SELECT count(*) AS after_cleanup_0 FROM architecture_nodes
 WHERE workspace_id='11111111-1111-1111-1111-111111111111';
