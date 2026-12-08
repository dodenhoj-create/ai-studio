-- =====================================================================================
-- MULTI-TENANT PHASE 3 (t_8e6c6551) — Task 3.1/3.2: Workspace-Verwaltung
-- Konzept: konzept_v006/04_multi_tenant.md §4/§5.4/§6
--
-- Idempotent — wird bei Startup (database.init_enterprise_meta) ausgefuehrt.
--
-- 1) workspaces: billing_email (Stripe-Customer-Portal/Checkout-Ziel).
--    Tier/Credits/credits_reset_day existieren seit 0004.
-- 2) workspace_invitations: Fall-A-Einladungen (E-Mail noch KEIN User).
--    workspace_memberships.user_id ist NOT NULL + FK auf users — eine
--    'eingeladen'-Zeile ohne existierenden User ist dort unmoeglich. Einladungen
--    an noch nicht registrierte E-Mails leben daher in dieser eigenen Tabelle;
--    beim Annehmen (token) entsteht der User bzw. die Membership-Zeile.
--    Das Invite-Token selbst ist ein kurzlebiger signierter JWT (24h, sub=
--    'invite:{workspace_id}:{email}') — konzeptkonform als Einmal-Token in
--    der Mail-URL (v006 §5.4: "nicht mit langlebigen API-Key-PATs zu
--    verwechseln"); wir speichern nur SHA-256(token) zur Einmal-Nutzung.
-- =====================================================================================

ALTER TABLE julyve_enterprise.workspaces
    ADD COLUMN IF NOT EXISTS billing_email TEXT;

CREATE TABLE IF NOT EXISTS julyve_enterprise.workspace_invitations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    email           TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'viewer'
                    CHECK (role IN ('admin', 'member', 'viewer')),
    invited_by      TEXT,
    token_hash      TEXT,                -- SHA-256 des aktuellen Invite-JWT (Einmal-Nutzung)
    invited_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at     TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    UNIQUE (workspace_id, email)
);

CREATE INDEX IF NOT EXISTS idx_ws_invitations_email
    ON julyve_enterprise.workspace_invitations (email) WHERE accepted_at IS NULL AND revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_ws_invitations_ws
    ON julyve_enterprise.workspace_invitations (workspace_id) WHERE accepted_at IS NULL AND revoked_at IS NULL;
