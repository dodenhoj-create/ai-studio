-- =====================================================================================
-- PHASE 2C BACKEND-PERSISTENZ (Konzept: konzept/v009/secure_by_design_konzept.md,
-- v1.1 Kapitel 5, Menuepunkt 1 "Compliance & Standards") — compliance_config
--
-- Idempotent — via psql direkt ausgefuehrt (Backend bind-mount; Startup-Hook
-- compliance_config.init_default_config() legt fehlende Default-Zeilen nach).
--
-- Pro Workspace GENAU EINE Zeile: Tier 2 Industry Preset + Tier 3 Company
-- Rules (Baustein-IDs, kein Freitext). Loest das localStorage-only Frontend
-- ab (Phase 2C; Frontend behaelt localStorage als Offline-/Fallback-Speicher).
--
-- Regeln:
-- - preset nur logistik|pharma|finanzen|custom (CHECK); Default logistik.
-- - custom_rules JSONB, Default '[]' — leeres Array (Baustein-Katalog-
--   Validierung passiert im Backend-Modul compliance_config.py: nur bekannte
--   Baustein-IDs, dedupliziert, max 50; SQL prueft nur Array-of-Strings).
-- - updated_by IMMER pseudonymisiert (UUID-Pseudonym, audit_log.
--   pseudonymisiere()) — nie Klarnamen (Saeule 4).
-- - RLS FORCE wie user_dashboard_prefs (0014): Policies binden an
--   app.current_workspace_id (SET LOCAL Transaktionskontext, Argon-Fix #2).
-- Defense-in-Depth Schicht 1: das Backend ruft julyve_enterprise.
-- init_request_context() pro Transaktion — ohne GUC liefert SELECT nichts.
-- =====================================================================================

-- Array-of-Strings-Garantie: CHECK darf KEINE Subqueries enthalten
-- (PG: "cannot use subquery in check constraint") — deshalb eine IMMUTABLE
-- Hilfsfunktion, die der CHECK sicher aufrufen darf.
CREATE OR REPLACE FUNCTION julyve_enterprise.compliance_rules_sind_strings(rules JSONB)
RETURNS BOOLEAN
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT jsonb_typeof(rules) = 'array'
       AND NOT EXISTS (
           SELECT 1
             FROM jsonb_array_elements(rules) AS el
            WHERE jsonb_typeof(el) <> 'string'
       )
$$;

CREATE TABLE IF NOT EXISTS julyve_enterprise.compliance_config (
    workspace_id  UUID PRIMARY KEY
        REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    preset        TEXT NOT NULL DEFAULT 'logistik'
        CHECK (preset IN ('logistik', 'pharma', 'finanzen', 'custom')),
    custom_rules  JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_by    TEXT,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT compliance_config_custom_rules_array
        CHECK (julyve_enterprise.compliance_rules_sind_strings(custom_rules))
);

COMMENT ON TABLE julyve_enterprise.compliance_config IS
    'Phase 2C: Tier-2-Preset + Tier-3-Bausteine pro Workspace (Secure by Design v1.1 Kapitel 5).';

-- Defense-in-Depth: RLS FORCE — Pool verbindet als postgres (Tabellen-Owner),
-- FORCE bindet auch den Owner an die Policies.
ALTER TABLE julyve_enterprise.compliance_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.compliance_config FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pol_compliance_config_tenant_read   ON julyve_enterprise.compliance_config;
DROP POLICY IF EXISTS pol_compliance_config_tenant_insert ON julyve_enterprise.compliance_config;
DROP POLICY IF EXISTS pol_compliance_config_tenant_update ON julyve_enterprise.compliance_config;
DROP POLICY IF EXISTS pol_compliance_config_tenant_delete ON julyve_enterprise.compliance_config;

-- Workspace-gemeinsame Konfiguration (Owner + Mitglieder bearbeiten) —
-- Bewusst OHNE user-Bindung (anders als user_dashboard_prefs): die RLS
-- Sperrent nur TENANT (app.current_workspace_id), nicht den Bearbeiter.
CREATE POLICY pol_compliance_config_tenant_read ON julyve_enterprise.compliance_config
    FOR SELECT
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    );

CREATE POLICY pol_compliance_config_tenant_insert ON julyve_enterprise.compliance_config
    FOR INSERT WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    );

CREATE POLICY pol_compliance_config_tenant_update ON julyve_enterprise.compliance_config
    FOR UPDATE
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    )
    WITH CHECK (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    );

CREATE POLICY pol_compliance_config_tenant_delete ON julyve_enterprise.compliance_config
    FOR DELETE
    USING (
        workspace_id::text = current_setting('app.current_workspace_id', true)
    );

-- Default-Zeilen fuer bestehende Workspaces (logistik, leere custom_rules).
INSERT INTO julyve_enterprise.compliance_config (workspace_id)
SELECT w.id
  FROM julyve_enterprise.workspaces w
 WHERE w.deleted_at IS NULL
ON CONFLICT (workspace_id) DO NOTHING;
