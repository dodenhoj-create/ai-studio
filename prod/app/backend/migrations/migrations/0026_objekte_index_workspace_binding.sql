-- =====================================================================================
-- t_262ebf4d — Multi-Tenant-Isolation: Workspace-Spalte auf objekte_index (Migration 0026)
--
-- Problem: GET /api/landscape (_landscape_idee_baum, routers/eam.py) las die
-- KOMPLETTE objekte_index-Tabelle — ohne Workspace-Filter, ohne User-Zugriffsprüfung
-- (§19.3). Jeder eingeloggte User sah im Landscape Explorer (💡 Entwicklungsideen-
-- Baum) die Objekte ALLER Workspaces (Multi-Tenant-Isolationslücke, auch auf PROD).
-- Die Tabelle hatte keine Workspace-Spalte; die Zugehörigkeit steckte nur in den
-- objekt.json-Flat-Files (OBJEKTE_DIR) — der Endpoint konnte also gar nicht filtern.
--
-- Lösung (Konzept Kap. 17 — Workspace-/User-Binding, AD-v009-17-01):
--   * objekte_index.workspace_id TEXT NULL — je Zeile die Bindung aus objekt.json.
--   * Bindung eines Objekts = workspace_id seiner BAUM-WURZEL (Vererbung über die
--     parent-Kette, §17.2.2); die Wurzel ist maßgeblich, Kinder-Spalten können
--     veraltet sein (Verschiebe-Fälle) — aufgelöst wird zur Leszeit im Endpoint.
--   * Backfill: python3 -m backend.migrate_index (reindex aus den Flat-Files) —
--     Objekte ohne workspace_id in objekt.json (echter Altbestand) → NULL.
--   * Lesepfad: _landscape_idee_baum filtert STRENG auf die angefragte
--     workspace_id (+ §19.3 User-Zugriff auf die Projekt-Wurzel). NULL-Bindung
--     (Altbestand) ist im Landscape NICHT global sichtbar — der Legacy-Fallback
--     der anderen Lesepfade ("ohne workspace_id = immer sichtbar") gilt dort nicht.
--
-- Idempotent (IF NOT EXISTS): mehrfach ausführbar. Eingespielt via
--   docker exec postgres_db psql -U postgres -d postgresdb_test \
--     -v ON_ERROR_STOP=1 -f /dev/stdin < 0026_objekte_index_workspace_binding.sql
-- zusätzlich heilt database.init_schema() die Spalte bei jedem Container-Startup
-- (ALTER TABLE ... ADD COLUMN IF NOT EXISTS), Migration hier dokumentiert den Cut.
-- Auf PROD identisch gegen postgresdb_prod (Schema aistudio_prod).
-- =====================================================================================

ALTER TABLE objekte_index ADD COLUMN IF NOT EXISTS workspace_id TEXT;

CREATE INDEX IF NOT EXISTS idx_objekte_workspace ON objekte_index(workspace_id);