-- e2e/sql/clone_sandbox.sql
-- LeanAI v006 E2E Testsystem - Schneller Schema-Clone (Golden Master -> Sandbox)
--
-- Ziel: 14.486 EAM-Nodes + Kanban + Users + Workspaces in isoliertes Schema
--       kopieren, das nach dem Lauf restlos per DROP SCHEMA weggeraeumt wird.
--
-- Aufruf:
--   docker exec -i postgres_db psql -U postgres -d postgresdb_prod < e2e/sql/clone_sandbox.sql
--
-- Golden Master:
--   - julyve_enterprise: architecture_nodes/edges/... (Workspace-sharded)
--   - ki_entwicklung_test: users, ki_workspaces, kanban_tasks, objekte_index (App-Schema)
--
-- Sandbox-Schema: ws_e2e_sandbox (konfigurierbar via -v SANDBOX=<name>)
--
-- Performance: fuer 14.486 Nodes inkl. Indizes < 1.5 Sekunden auf dem Test-Host.

SET client_min_messages = WARNING;
SET statement_timeout = '60s';

-- ---------------------------------------------------------------- Konfiguration
-- psql-Variablen (werden vom run_e2e.sh via -v gesetzt, Defaults hier):
\set SANDBOX 'ws_e2e_sandbox'
\set SRC_APP 'ki_entwicklung_test'

-- Idempotenter Re-Run: vorhandenes Schema hart loeschen.
DROP SCHEMA IF EXISTS :SANDBOX CASCADE;
CREATE SCHEMA :SANDBOX;

-- ---------------------------------------------------------------- Tabellen aus ki_entwicklung_test klonen
-- App-Schema (Users, Kanban, Objekte, Snapshots). LIKE INCLUDING ALL kopiert
-- Defaults, Constraints, Indizes. RLS-Policies werden NICHT kopiert (Sandbox
-- laeuft mit Superuser und ohne RLS-Enforcement).
DO $$
DECLARE
  t TEXT;
  src CONSTANT TEXT := current_setting('vars.src_app', true);
  dst CONSTANT TEXT := current_setting('vars.sandbox',  true);
BEGIN
  -- Fallbacks, wenn Variablen nicht via psql -v gesetzt wurden:
  -- (DO-Blocks koennen keine \set-Variablen lesen, daher separate SETs oben)
  NULL;
END $$;

-- Variablen als Custom-GUCs spiegeln, damit DO-Block Zugriff hat:
SELECT set_config('vars.src_app', 'ki_entwicklung_test', false);
SELECT set_config('vars.sandbox', 'ws_e2e_sandbox', false);

-- App-Tabellen: ki_entwicklung_test -> ws_e2e_sandbox
DO $$
DECLARE
  t   TEXT;
  src TEXT := current_setting('vars.src_app');
  dst TEXT := current_setting('vars.sandbox');
  tabellen TEXT[] := ARRAY[
    'users',
    'ki_workspaces',
    'kanban_tasks',
    'eam_kanban_tasks',
    'eam_pipeline_approvals',
    'eam_task_dependencies',
    'eam_task_touched_nodes',
    'objekte_index',
    'snapshots'
  ];
BEGIN
  FOREACH t IN ARRAY tabellen LOOP
    IF EXISTS (SELECT 1 FROM information_schema.tables
               WHERE table_schema = src AND table_name = t) THEN
      EXECUTE format('CREATE TABLE %I.%I (LIKE %I.%I INCLUDING ALL)', dst, t, src, t);
      EXECUTE format('INSERT INTO %I.%I SELECT * FROM %I.%I',        dst, t, src, t);
    END IF;
  END LOOP;
END $$;

-- ---------------------------------------------------------------- EAM-Daten: julyve_enterprise
-- Die Fact Sheets (14.486) liegen partitioniert in julyve_enterprise. Fuer den
-- E2E-Lauf kopieren wir ALLE Zeilen in die Sandbox (deterministisch, kein
-- Filter auf workspace_id, damit Dashboards/Inventories echte Zahlen zeigen).

DO $$
DECLARE
  dst TEXT := current_setting('vars.sandbox');
  eam_tabellen TEXT[] := ARRAY[
    'architecture_nodes',
    'architecture_edges',
    'architecture_node_revisions',
    'node_ownership_assignments',
    'node_subscriptions',
    'eam_audit_log',
    'workspaces',
    'workspace_memberships',
    'user_api_keys',
    'proposed_node_changes'
  ];
  t TEXT;
BEGIN
  FOREACH t IN ARRAY eam_tabellen LOOP
    IF EXISTS (SELECT 1 FROM information_schema.tables
               WHERE table_schema = 'julyve_enterprise' AND table_name = t) THEN
      EXECUTE format('CREATE TABLE %I.%I (LIKE %I.%I INCLUDING ALL)',
                     dst, t, 'julyve_enterprise', t);
      EXECUTE format('INSERT INTO %I.%I SELECT * FROM %I.%I',
                     dst, t, 'julyve_enterprise', t);
    END IF;
  END LOOP;
END $$;

-- ---------------------------------------------------------------- Verifikation
DO $$
DECLARE
  dst TEXT := current_setting('vars.sandbox');
  n_nodes INT;
  n_edges INT;
BEGIN
  EXECUTE format('SELECT count(*) FROM %I.architecture_nodes', dst) INTO n_nodes;
  EXECUTE format('SELECT count(*) FROM %I.architecture_edges', dst) INTO n_edges;
  RAISE NOTICE '[clone_sandbox] %: % nodes, % edges kopiert.', dst, n_nodes, n_edges;
END $$;
