-- =============================================================================
-- 0021 (Phase 3 Features 5/7): Rollen-Delegation auf workspace_memberships
-- =============================================================================
-- Konzept (Phase 3 'Secure by Design', Feature 5 "Rollen-Delegation",
-- optional): Default bleibt "Owner macht alles" — der Owner KANN Rollen an
-- Workspace-Member delegieren:
--   owner              = Workspace-Owner (gebunden an workspaces.owner_user_id)
--   admin              = alles ausser User-Verwaltung
--   compliance_officer = Compliance-Config editieren
--   developer          = Apps bauen
--   viewer             = nur lesen
--
-- Die Spalte workspace_memberships.role existiert seit 0004 mit CHECK
-- ('admin','member','viewer'). Die Migration ersetzt diese CHECK-Constraint
-- (unbenannt angenommen wird der Standard-Name workspace_memberships_role_check;
-- robust via Definitions-Suche) durch die 6er-Menge: die 5 Delegation-Rollen
-- + 'member' als Legacy-Wert (bestehende Zeilen + alter PATCH-Endpoint).
--
-- Bestehende Zeilen werden NICHT umgeschrieben — der Workspace-Owner bleibt in
-- der Registry (workspaces.owner_user_id) und wird im UI virtuell als
-- role='owner' angezeigt (GET /api/workspaces/members).
--
-- Idempotent — Startup-Hook database.init_enterprise_meta() (best-effort,
-- analog 0009/0010/0011).
-- ASCII-only Modul (Projekt-Konvention).
-- =============================================================================

DO $$
DECLARE
    alte_constraint TEXT;
BEGIN
    SELECT conname INTO alte_constraint
      FROM pg_constraint
     WHERE conrelid = 'julyve_enterprise.workspace_memberships'::regclass
       AND contype = 'c'
       AND (conname = 'workspace_memberships_role_check'
            OR pg_get_constraintdef(oid) LIKE '%role%')
     LIMIT 1;
    IF alte_constraint IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE julyve_enterprise.workspace_memberships DROP CONSTRAINT %I',
            alte_constraint);
    END IF;
END $$;

ALTER TABLE julyve_enterprise.workspace_memberships
    ADD CONSTRAINT workspace_memberships_role_check
    CHECK (role IN ('owner', 'admin', 'compliance_officer', 'developer',
                    'viewer', 'member'));
