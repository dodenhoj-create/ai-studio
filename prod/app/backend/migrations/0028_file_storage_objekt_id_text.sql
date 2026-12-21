-- Julyve AI Studio - Enterprise AI Software Factory
-- Copyright (c) 2026 Architekturbuero fuer KI / Julyve
-- Licensed under the Julyve AI Studio License (JASL) v1.0
-- Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

-- =============================================================================
-- Migration 0028: file_storage.objekt_id UUID -> TEXT (t_7b194f1e)
-- Konzept 14a §12: File-Upload an KI-Objekt-Baum-IDs (String-IDs wie
-- 'idee-cb75c4') NEBEN EAM-UUIDs.
--
-- Pro Workspace-Schema, idempotent (nur wenn die Spalte noch UUID ist):
--   1. FK file_storage_objekt_fk droppen (kompositer FK auf
--      architecture_nodes(workspace_id, id) — mit TEXT-Spalte unmoeglich;
--      Objekt-Existenz prueft kuenftig der App-Code, t_7b194f1e).
--   2. ALTER COLUMN objekt_id TYPE TEXT USING objekt_id::text
--
-- Abhaengige Indizes (file_storage_objekt_idx, hash_idx, Unique-Key) baut
-- PostgreSQL beim Typwechsel selbst um — kein manuelles Reindex noetig.
-- Das Schema-Template (workspace_schema_template.sql) ist ebenfalls auf
-- TEXT umgestellt, neue Workspace-Schemata werden direkt korrekt erzeugt.
-- ASCII-only Modul (Projekt-Konvention).
-- =============================================================================

DO $mig$
DECLARE
    schema_name TEXT;
BEGIN
    FOR schema_name IN
        SELECT nspname FROM pg_namespace
         WHERE nspname LIKE 'julyve_ws_%'
         ORDER BY nspname
    LOOP
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
             WHERE table_schema = schema_name
               AND table_name = 'file_storage'
               AND column_name = 'objekt_id'
               AND data_type = 'uuid'
        ) THEN
            -- TEXT bereits umgestellt (0028 lief): nichts zu tun.
            CONTINUE;
        END IF;

        EXECUTE format(
            'ALTER TABLE %I.file_storage DROP CONSTRAINT IF EXISTS file_storage_objekt_fk CASCADE',
            schema_name);
        EXECUTE format(
            'ALTER TABLE %I.file_storage ALTER COLUMN objekt_id TYPE TEXT USING objekt_id::text',
            schema_name);

        RAISE NOTICE '0028: file_storage.objekt_id -> TEXT in Schema %', schema_name;
    END LOOP;
END $mig$;
