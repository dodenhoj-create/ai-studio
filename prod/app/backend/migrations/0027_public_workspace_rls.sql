-- =============================================================================
-- 0027: Public-Workspace RLS-Härtung (t_e6bb502e, v009 Kapitel 04 §4.2)
-- =============================================================================
-- Tier-'public'-Workspaces (z.B. "Public Vorlagen", feste UUID
-- a1b2c3d4-0000-0000-0000-000000000001) sind für ALLE registrierten Nutzer
-- implizit LESBAR (stakeholder_viewer-Äquivalent) — Schreibrechte liegen
-- STRIKT bei den Plattform-Admins (Membership admin/owner → RLS-Rolle
-- org_super_admin / chief_architect).
--
-- Diese Migration verschärft die RLS-Policies der Workspace-Schemata,
-- deren Registry-Zeile tier='public' trägt:
--   architecture_nodes: INSERT/UPDATE nur mit Admin-Rolle
--     (SELECT unverändert: jeder mit passendem Workspace-GUC liest;
--      DELETE war bereits admin-only — pol_nodes_tenant_delete).
--   architecture_edges: SELECT für alle, INSERT/UPDATE/DELETE nur Admin.
--
-- Defense-in-Depth: Der App-Pool verbindet sich als DB-Superuser und
-- umgeht RLS damit vollständig — die WIRKSAME Enforcement-Schicht sind die
-- App-Level-Gates (_gate_lesezugriff/_gate_schreibrechte in
-- routers/eam.py). Diese Policies greifen, sobald der Pool (oder ein
-- Reporting-/Readonly-User) als unprivilegierter DB-User verbindet.
--
-- Idempotent: DROP POLICY IF EXISTS + CREATE POLICY je Lauf, DO-Block
-- iteriert über die Registry (auch nach Pool-Rename/Neuanlage korrekt).

DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT schema_name
          FROM julyve_enterprise.workspaces
         WHERE tier = 'public'
           AND deleted_at IS NULL
           AND schema_name IS NOT NULL
           AND schema_name LIKE 'julyve\_ws\_%'
    LOOP
        -- ----- architecture_nodes: INSERT nur Plattform-Admins -----
        EXECUTE format(
            'DROP POLICY IF EXISTS pol_nodes_tenant_insert ON %I.architecture_nodes',
            r.schema_name);
        EXECUTE format(
            'CREATE POLICY pol_nodes_tenant_insert ON %I.architecture_nodes
             FOR INSERT WITH CHECK (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             )', r.schema_name);

        -- ----- architecture_nodes: UPDATE nur Plattform-Admins -----
        EXECUTE format(
            'DROP POLICY IF EXISTS pol_nodes_tenant_and_acl_write ON %I.architecture_nodes',
            r.schema_name);
        EXECUTE format(
            'CREATE POLICY pol_nodes_tenant_and_acl_write ON %I.architecture_nodes
             FOR UPDATE USING (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             ) WITH CHECK (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             )', r.schema_name);

        -- ----- architecture_edges: FOR ALL aufteilen —
        -- SELECT bleibt für alle offen (impliziter Lesezugriff §4.2),
        -- Schreiboperationen nur Plattform-Admins. -----
        EXECUTE format(
            'DROP POLICY IF EXISTS pol_edges_tenant ON %I.architecture_edges',
            r.schema_name);
        EXECUTE format(
            'CREATE POLICY pol_edges_tenant ON %I.architecture_edges
             FOR SELECT USING (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
             )', r.schema_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS pol_edges_public_write ON %I.architecture_edges',
            r.schema_name);
        EXECUTE format(
            'CREATE POLICY pol_edges_public_write ON %I.architecture_edges
             FOR INSERT WITH CHECK (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             )', r.schema_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS pol_edges_public_update ON %I.architecture_edges',
            r.schema_name);
        EXECUTE format(
            'CREATE POLICY pol_edges_public_update ON %I.architecture_edges
             FOR UPDATE USING (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             ) WITH CHECK (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             )', r.schema_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS pol_edges_public_delete ON %I.architecture_edges',
            r.schema_name);
        EXECUTE format(
            'CREATE POLICY pol_edges_public_delete ON %I.architecture_edges
             FOR DELETE USING (
                 workspace_id = NULLIF(current_setting(''app.current_workspace_id'', true), '''')::uuid
                 AND current_setting(''app.current_user_role'', true)
                     IN (''org_super_admin'', ''chief_architect'')
             )', r.schema_name);
    END LOOP;
END $$;
