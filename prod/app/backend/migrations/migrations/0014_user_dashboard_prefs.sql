-- =====================================================================================
-- DASHBOARD LAYOUT-PERSISTENZ (t_78290a91) — user_dashboard_prefs
--
-- Idempotent — wird bei Startup (database.init_enterprise_meta) ausgefuehrt.
--
-- user_dashboard_prefs speichert pro User + Workspace + Dashboard-Key das
-- Widget-Layout (Reihenfolge + Span-Groessen), das der User per Drag & Drop
-- im Bento-Grid veraendert hat. Ohne diese Tabelle geht das Layout bei F5
-- verloren (localStorage hilft nur offline/gleichem Browser).
--
-- layout_json Aufbau (Phase 1):
--   {
--     "widgetReihenfolge": ["my-todos", "latest-updates", ...],
--     "spanGroessen": { "latest-updates": 2, ... }   // optional
--   }
--
-- user_id ist TEXT (gleiche Abweichung wie 0004/0011: users.id ist TEXT in
-- der Realitaet — UUID-FK waere unmoeglich). Die RLS-Policy bindet die
-- Tabelle an app.current_workspace_id + app.current_user_id
-- (Defense-in-Depth, Schicht 1): ein User sieht/nutzt nur seine eigenen
-- Prefs im aktuellen Workspace.
-- =====================================================================================

CREATE TABLE IF NOT EXISTS julyve_enterprise.user_dashboard_prefs (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id   UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    user_id        TEXT NOT NULL,
    dashboard_key  TEXT NOT NULL,
    layout_json    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, user_id, dashboard_key)
);

CREATE INDEX IF NOT EXISTS idx_ws_dash_prefs_ws_user
    ON julyve_enterprise.user_dashboard_prefs (workspace_id, user_id);

-- Defense-in-Depth: RLS FORCE — Pool verbindet als postgres (Tabellen-Owner),
-- FORCE bindet auch den Owner an die Policies.
ALTER TABLE julyve_enterprise.user_dashboard_prefs ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.user_dashboard_prefs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pol_dash_prefs_tenant_read  ON julyve_enterprise.user_dashboard_prefs;
DROP POLICY IF EXISTS pol_dash_prefs_tenant_write ON julyve_enterprise.user_dashboard_prefs;
DROP POLICY IF EXISTS pol_dash_prefs_tenant_update ON julyve_enterprise.user_dashboard_prefs;
DROP POLICY IF EXISTS pol_dash_prefs_tenant_delete ON julyve_enterprise.user_dashboard_prefs;

CREATE POLICY pol_dash_prefs_tenant_read ON julyve_enterprise.user_dashboard_prefs
    FOR SELECT
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );

CREATE POLICY pol_dash_prefs_tenant_write ON julyve_enterprise.user_dashboard_prefs
    FOR INSERT WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );

CREATE POLICY pol_dash_prefs_tenant_update ON julyve_enterprise.user_dashboard_prefs
    FOR UPDATE
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    )
    WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );

CREATE POLICY pol_dash_prefs_tenant_delete ON julyve_enterprise.user_dashboard_prefs
    FOR DELETE
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );
