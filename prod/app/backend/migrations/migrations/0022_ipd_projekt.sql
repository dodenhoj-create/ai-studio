-- =====================================================================================
-- 0022 (IPD-Projektdemand, konzept/v009/ipd_projektdemand_workflow.md v1.4):
-- node_type='Projekt' — 25. kanonischer Typ (LAYER_1_EAM, Lifecycle-Klasse C).
--
-- Ein IPD-Projekt ist ein EAM-Knoten (Typ 'Projekt', deutsche Schreibweise,
-- getrennt vom kanonischen LeanIX-Typ 'Project') mit allen Feldern in
-- properties JSONB (keine neuen Spalten — properties-Driven wie DeploymentInstance).
--
-- Bestandteile:
--   1. ALTER TYPE ... ADD VALUE IF NOT EXISTS 'Projekt' (muss AUSSERHALB der
--      Transaction-DO-Blöcke laufen → Startup-Hook init_ipd_projekt() führt
--      es separat aus, analog init_deployment_instance/0013).
--      In diesem psql-File läuft jedes Statement autocommit — hier direkt ok.
--   2. chk_layer_type_consistency auf julyve_enterprise + ALLEN julyve_ws_*-Schemata
--      neu bauen (Projekt auf LAYER_1_EAM erlaubt).
--   3. Lifecycle-Trigger-Funktion trg_fn_enforce_lifecycle_rules pro Schema:
--      'Projekt' in die Klasse-C-Zeile (ITArchitecture, Project, Projekt).
--      Die Funktion wird aus dem JEWEILIGEN prosrc abgeleitet (Enterprise- und
--      WS-Varianten unterscheiden sich — qualifizierte/lokale Typen, Klassen-Unterschiede),
--      deshalb ersetzt diese Migration nur die Klassen-C-Zeile im bestehenden Quelltext.
--   4. Hilfsfunktion julyve_enterprise.ipd_child_status_erkennen() — Kanban-Task-
--      Status → IPD-Status-Mapping (dokumentarisch; compute im Router).
--
-- Idempotent. Startup-Hook: database.init_ipd_projekt() (best-effort, main._pg_startup).
-- ASCII-only Modul (Projekt-Konvention).
-- =====================================================================================

ALTER TYPE julyve_enterprise.canonical_node_type ADD VALUE IF NOT EXISTS 'Projekt' AFTER 'Project';

-- -------------------------------------------------------------------------------------
-- 2. chk_layer_type_consistency: Projekt auf LAYER_1_EAM (alle Schemas neu bauen)
-- -------------------------------------------------------------------------------------
DO $mig$
DECLARE
    schema_name TEXT;
BEGIN
    FOR schema_name IN
        SELECT nspname FROM pg_namespace
         WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%'
         ORDER BY nspname
    LOOP
        IF EXISTS (SELECT 1 FROM information_schema.tables
                    WHERE table_schema = schema_name
                      AND table_name = 'architecture_nodes') THEN
            EXECUTE format('ALTER TABLE %I.architecture_nodes
                DROP CONSTRAINT IF EXISTS chk_layer_type_consistency', schema_name);
            EXECUTE format(
                'ALTER TABLE %I.architecture_nodes ADD CONSTRAINT chk_layer_type_consistency CHECK (
    (layer = ''LAYER_0_INFRA'' AND node_type IN (
        ''RunEnvironment'', ''DeploymentInstance'')) OR
    (layer = ''LAYER_1_EAM'' AND node_type IN (
        ''Objective'', ''Application'', ''ITComponent'', ''Interface'', ''BusinessCapability'',
        ''Process'', ''TechnicalStack'', ''Provider'', ''DataObject'', ''ITArchitecture'',
        ''UserGroup'', ''Project'', ''Projekt'')) OR
    (layer = ''LAYER_2_EXECUTION'' AND node_type IN (
        ''idee'', ''attribut'', ''konzept'', ''design'', ''prozess'',
        ''entscheidungstabelle'', ''datenmodell'', ''modul'', ''code'', ''test''))
)', schema_name);
        END IF;
    END LOOP;
END $mig$;

-- -------------------------------------------------------------------------------------
-- 3. Lifecycle-Trigger: 'Projekt' auf Klasse C (Governance-Stage-Gate).
--    Abgeleitet aus der je-Schema bestehenden Funktion — nur die Klassen-C-Zeile
--    wird im Quelltext ersetzt, der Rest bleibt variantengetreu erhalten.
-- -------------------------------------------------------------------------------------
DO $mig$
DECLARE
    schema_name TEXT;
    fn_sql TEXT;
BEGIN
    FOR schema_name IN
        SELECT nspname FROM pg_namespace
         WHERE nspname = 'julyve_enterprise' OR nspname LIKE 'julyve_ws_%'
         ORDER BY nspname
    LOOP
        IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON p.pronamespace = n.oid
                    WHERE n.nspname = schema_name
                      AND p.proname = 'trg_fn_enforce_lifecycle_rules'
                      AND position('ITArchitecture'',''Project'')' IN p.prosrc) > 0) THEN
            -- search_path wie beim Erst-Erstellen setzen (die Enterprise-Variante
            -- kennt den unqualifizierten Typ lifecycle_state[] — ohne Pfad gibt
            -- es einen CREATE-Fehler).
            EXECUTE format('SET search_path TO %I, public', schema_name);
            SELECT format(
                'CREATE OR REPLACE FUNCTION %I.trg_fn_enforce_lifecycle_rules() RETURNS trigger LANGUAGE plpgsql AS $fnbody$%s$fnbody$',
                schema_name,
                replace(
                    (SELECT prosrc FROM pg_proc p JOIN pg_namespace n ON p.pronamespace = n.oid
                      WHERE n.nspname = schema_name
                        AND p.proname = 'trg_fn_enforce_lifecycle_rules'),
                    '''ITArchitecture'',''Project'')',
                    '''ITArchitecture'',''Project'',''Projekt'')'))
            INTO fn_sql;
            EXECUTE fn_sql;
        END IF;
    END LOOP;
END $mig$;

-- -------------------------------------------------------------------------------------
-- 4. Kanban-Kindstatus → IPD-Status-Mapping (dokumentarische SQL-Hilfsfunktion;
--    der autoritative Compute lebt im Router routers/projekttdemand.py).
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION julyve_enterprise.ipd_kind_status_erkennen(kanban_status TEXT)
RETURNS TEXT LANGUAGE plpgsql IMMUTABLE AS $fn$
BEGIN
    IF kanban_status IN ('COMPLETED','APPROVED') THEN
        RETURN 'umgesetzt';
    ELSIF kanban_status IN ('READY','IN_PROGRESS','IN_REVIEW') THEN
        RETURN 'in_bearbeitung';
    ELSIF kanban_status = 'CANCELLED' THEN
        RETURN NULL;  -- eingefroren (pausiert/canceled) → aus dem Compute ignoriert
    ELSE  -- BACKLOG/BLOCKED/FAILED
        RETURN 'geplant';
    END IF;
END;
$fn$;
