-- =====================================================================================
-- 0025 (Konzept v009 Kapitel 14a, AD-v009-07): File-Storage fuer RE-Upload
-- =====================================================================================
-- Projektbezogener RE-Upload via DetailPanel-Links-Tab.
-- File-Storage pro Workspace-Schema mit SHA-256-Deduplizierung,
-- Analyse-Status-Tracking und Objekt-Link-Bindung.
--
-- Tabelle: file_storage (pro Workspace-Schema)
--   storage_key      — "<ws_id>/blobs/<sha256>" (unabhaengig vom EAM-Baum)
--   virtual_path      — nur fuer UI/Anzeige (aus hierarchy_path abgeleitet)
--   sha256_hash       — Deduplizierung & Change-Detection
--   analyse_status    — bereit/queued/verarbeitung/fertig/fehler/abgebrochen
--   analyse_error      — Fehlergrund fuer UI-Tooltip
--   link_art          — source_document / source_code
--
-- Security:
--   RLS aktiviert (Multi-Tenant Isolation)
--   workspace_id aus JWT/Session (nicht aus Query-Parameter)
--   ON DELETE CASCADE auf architecture_nodes (Objekt geloescht → Dateien loeschen)
--
-- Idempotent. Wird pro Workspace-Schema ausgefuehrt (analog 0004/0009).
-- Startup-Hook: database.init_file_storage() (best-effort).
-- ASCII-only Modul (Projekt-Konvention).
-- =====================================================================================

-- -------------------------------------------------------------------------------------
-- 1. file_storage-Tabelle pro Workspace-Schema (in DO-Block ueber alle Schemas)
-- -------------------------------------------------------------------------------------
DO $mig$
DECLARE
    schema_name TEXT;
BEGIN
    FOR schema_name IN
        SELECT nspname FROM pg_namespace
         WHERE nspname LIKE 'julyve_ws_%'
         ORDER BY nspname
    LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS %I.file_storage (
                id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                workspace_id     UUID NOT NULL,
                objekt_id        UUID NOT NULL,
                storage_key       TEXT NOT NULL,
                virtual_path      TEXT NOT NULL DEFAULT ''input/'',
                filename          VARCHAR(255) NOT NULL,
                sha256_hash       CHAR(64) NOT NULL,
                mime_type         VARCHAR(100),
                detected_type     VARCHAR(50),
                size_bytes        BIGINT NOT NULL DEFAULT 0,
                analyse_status    VARCHAR(20) NOT NULL DEFAULT ''bereit'',
                analyse_error     TEXT,
                link_art          VARCHAR(30) NOT NULL DEFAULT ''source_document'',
                uploaded_by       UUID,
                created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                analysed_at       TIMESTAMPTZ,
                UNIQUE(workspace_id, objekt_id, virtual_path, filename)
            )', schema_name);

        -- Foreign Key auf architecture_nodes (composite PK: workspace_id + id)
        -- NUR solange objekt_id UUID ist: seit Migration 0028 ist die Spalte
        -- TEXT (KI-Objekt-String-IDs, Konzept 14a §12) — dann bleibt der FK
        -- gelöscht, die Objekt-Existenz prüft der App-Code (t_7b194f1e).
        IF EXISTS (
            SELECT 1 FROM information_schema.columns
             WHERE table_schema = schema_name
               AND table_name = 'file_storage'
               AND column_name = 'objekt_id'
               AND data_type = 'uuid'
        ) THEN
            EXECUTE format(
                'ALTER TABLE %I.file_storage
                 DROP CONSTRAINT IF EXISTS file_storage_objekt_fk;
                 ALTER TABLE %I.file_storage
                 ADD CONSTRAINT file_storage_objekt_fk
                 FOREIGN KEY (workspace_id, objekt_id)
                 REFERENCES %I.architecture_nodes(workspace_id, id)
                 ON DELETE CASCADE', schema_name, schema_name, schema_name);
        END IF;

        -- Index fuer Lookup pro Objekt
        EXECUTE format(
            'CREATE INDEX IF NOT EXISTS file_storage_objekt_idx
             ON %I.file_storage (objekt_id)', schema_name);

        -- Index fuer Deduplizierung (sha256 pro Workspace)
        EXECUTE format(
            'CREATE INDEX IF NOT EXISTS file_storage_hash_idx
             ON %I.file_storage (workspace_id, sha256_hash)', schema_name);

        -- RLS aktivieren
        EXECUTE format(
            'ALTER TABLE %I.file_storage ENABLE ROW LEVEL SECURITY', schema_name);

        -- RLS Policy (Tenant-Isolation). HINWEIS: CREATE OR REPLACE POLICY
        -- existiert in Postgres nicht — der Fehler liess 0025 bisher bei
        -- JEDEM Startup mittendrin abbrechen (Fix t_7b194f1e, analog
        -- Template: DROP IF EXISTS + CREATE).
        EXECUTE format(
            'DROP POLICY IF EXISTS tenant_isolation ON %I.file_storage;
             CREATE POLICY tenant_isolation ON %I.file_storage
             USING (workspace_id = current_setting(''app.current_workspace_id'', true)::uuid)',
            schema_name, schema_name);

        RAISE NOTICE 'file_storage erstellt/aktualisiert in Schema %', schema_name;
    END LOOP;
END $mig$;

-- -------------------------------------------------------------------------------------
-- 2. Storage-Verzeichnis auf Disk anlegen (wird vom Backend verwendet)
-- -------------------------------------------------------------------------------------
-- Das Backend erstellt das Verzeichnis zur Laufzeit (data/storage/<workspace_schema>/blobs/).
-- Hier nur Schema-Tracking.

-- -------------------------------------------------------------------------------------
-- 3. (Kein Migrations-Log — diese Migration wird via database.py Startup-Hook
--    init_file_storage() ausgefuehrt, analog 0024. Idempotent durch
--    CREATE TABLE IF NOT EXISTS und CREATE INDEX IF NOT EXISTS.)
-- -------------------------------------------------------------------------------------
