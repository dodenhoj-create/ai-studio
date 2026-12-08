-- =====================================================================================
-- EAM TABLE VIEW (t_9aeca3cf) — Gespeicherte Inventory-Views ("LeanIX-Paritaet")
--
-- Idempotent — wird bei Startup (database.init_enterprise_meta) ausgefuehrt.
--
-- workspace_inventory_views speichert eine Tabellenansicht pro User + Workspace:
-- Spalten-Konfiguration ( Sichtbarkeit + Reihenfolge ), Sortierung und die
-- Sidebar-/Spaltenfilter. Die Frontend-Spaltenkonfiguration bleibt zusaetzlich
-- in localStorage (Offline-Comfort), die Views hier sind teamfaehig ladbar.
--
-- user_id ist TEXT (gleiche Abweichung wie 0004: users.id ist TEXT in der
-- Realitaet — UUID-FK waere unmoeglich). Die RLS-Policy bindet die Tabelle an
-- app.current_workspace_id + app.current_user_id (Defense-in-Depth, Schicht 1):
-- ein User sieht/nutzt nur seine eigenen Views im aktuellen Workspace.
-- =====================================================================================

CREATE TABLE IF NOT EXISTS julyve_enterprise.workspace_inventory_views (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    user_id         TEXT NOT NULL,
    name            TEXT NOT NULL,
    columns         JSONB NOT NULL DEFAULT '[]'::jsonb,   -- Reihenfolge + Sichtbarkeit der Spalten
    filters         JSONB NOT NULL DEFAULT '{}'::jsonb,   -- Sidebar- + Spaltenfilter (AND-kombiniert)
    sort_state      JSONB NOT NULL DEFAULT '[]'::jsonb,   -- TanStack SortingState [{id, desc}]
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, user_id, name)
);

CREATE INDEX IF NOT EXISTS idx_ws_inv_views_ws_user
    ON julyve_enterprise.workspace_inventory_views (workspace_id, user_id);

-- Defense-in-Depth: RLS FORCE — Pool verbindet als postgres (Tabellen-Owner),
-- FORCE bindet auch den Owner an die Policies.
ALTER TABLE julyve_enterprise.workspace_inventory_views ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.workspace_inventory_views FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pol_inv_views_tenant_read  ON julyve_enterprise.workspace_inventory_views;
DROP POLICY IF EXISTS pol_inv_views_tenant_write ON julyve_enterprise.workspace_inventory_views;

CREATE POLICY pol_inv_views_tenant_read ON julyve_enterprise.workspace_inventory_views
    FOR SELECT
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );

CREATE POLICY pol_inv_views_tenant_write ON julyve_enterprise.workspace_inventory_views
    FOR INSERT WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );

CREATE POLICY pol_inv_views_tenant_update ON julyve_enterprise.workspace_inventory_views
    FOR UPDATE
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    )
    WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );

CREATE POLICY pol_inv_views_tenant_delete ON julyve_enterprise.workspace_inventory_views
    FOR DELETE
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
        AND user_id = current_setting('app.current_user_id', true)
    );
