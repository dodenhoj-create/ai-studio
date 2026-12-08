-- =============================================================================
-- 0024 (Konzept v009 Kapitel 15): Workspace-Invite-Lifecycle & Token-Hash
-- =============================================================================
-- Erweitert julyve_enterprise.workspace_memberships um die Invite-Lifecycle-
-- Spalten (AD-v009-15: Wiederverwendung des JML-Join, AD-v009-17: SHA-256-
-- Token-Hash mit 72h TTL):
--   status             'active' | 'invited' | 'expired' | 'revoked' | 'suspended'
--   invited_by         TEXT (FK aistudio_test.users) — existiert bereits,
--                      wird NICHT angelegt (Schema-Wahrheit: TEXT statt UUID).
--   invited_at         existiert bereits (NOT NULL DEFAULT now()).
--   invite_expires_at  TIMESTAMPTZ — NOW() + 72h beim Einladen.
--   invite_token_hash  CHAR(64) — SHA-256-Hexdigest des 256-bit-Tokens
--                      (secrets.token_urlsafe(32)); wird beim Einloesen
--                      atomar auf NULL gesetzt (Single-Use).
--   joined_at          TIMESTAMPTZ — Aktivierungszeitpunkt (accept/annehmen).
--
-- Des weiteren wird der 0021-Rollen-CHECK um 'user' erweitert (Konzept-
-- Rollenmodell owner/admin/user/viewer; 'user' = Standard-Mitglied).
--
-- Backfill (Bestand):
--   status = 'active'   wo accepted_at NOT NULL (aktiv), joined_at = accepted_at
--   status = 'invited'  wo accepted_at IS NULL AND revoked_at IS NULL
--                       (offene Phase-3-Einladungen) + invite_expires_at = now()+72h
--   status = 'revoked'  wo revoked_at NOT NULL
--
-- Idempotent — Startup-Hook database.init_enterprise_meta() (best-effort,
-- analog 0009/0010/0011/0021) + manuelle Ausfuehrung gegen postgresdb_test.
-- ASCII-only Modul (Projekt-Konvention).
-- =============================================================================

ALTER TABLE julyve_enterprise.workspace_memberships
    ADD COLUMN IF NOT EXISTS invite_expires_at TIMESTAMPTZ;
ALTER TABLE julyve_enterprise.workspace_memberships
    ADD COLUMN IF NOT EXISTS invite_token_hash CHAR(64);
ALTER TABLE julyve_enterprise.workspace_memberships
    ADD COLUMN IF NOT EXISTS joined_at TIMESTAMPTZ;

-- Status-Spalte mit CHECK (drop/re-add fuer Idempotenz)
ALTER TABLE julyve_enterprise.workspace_memberships
    ADD COLUMN IF NOT EXISTS status VARCHAR(24) NOT NULL DEFAULT 'active';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'julyve_enterprise.workspace_memberships'::regclass
           AND conname = 'workspace_memberships_status_check'
    ) THEN
        ALTER TABLE julyve_enterprise.workspace_memberships
            ADD CONSTRAINT workspace_memberships_status_check
            CHECK (status IN ('invited', 'active', 'expired', 'revoked',
                              'suspended'));
    END IF;
END $$;

-- Rollen-CHECK erweitern: 0021-Menge + Konzept-Rolle 'user'
DO $$
DECLARE
    def TEXT;
BEGIN
    SELECT pg_get_constraintdef(oid) INTO def
      FROM pg_constraint
     WHERE conrelid = 'julyve_enterprise.workspace_memberships'::regclass
       AND conname = 'workspace_memberships_role_check';
    IF def IS NOT NULL AND def NOT LIKE '%''user''%' THEN
        ALTER TABLE julyve_enterprise.workspace_memberships
            DROP CONSTRAINT workspace_memberships_role_check;
        ALTER TABLE julyve_enterprise.workspace_memberships
            ADD CONSTRAINT workspace_memberships_role_check
            CHECK (role IN ('owner', 'admin', 'compliance_officer', 'developer',
                            'viewer', 'member', 'user'));
    END IF;
END $$;

-- Backfill Bestand (idempotent). REIHENFOLGE WICHTIG: erst der
-- invited-Backfill (offene Phase-3-Einladungen), DANN der Owner-Fix —
-- sonst kippt der invited-Backfill die Owner-Zeile wieder zurueck.
UPDATE julyve_enterprise.workspace_memberships
   SET status = 'active',
       joined_at = COALESCE(joined_at, accepted_at)
 WHERE status = 'active' AND accepted_at IS NOT NULL AND joined_at IS NULL;

UPDATE julyve_enterprise.workspace_memberships
   SET status = 'invited',
       invite_expires_at = COALESCE(invite_expires_at,
                                    NOW() + INTERVAL '72 hours')
 WHERE status = 'active' AND accepted_at IS NULL AND revoked_at IS NULL;

-- Owner-Zeile gilt IMMER als aktiv (owner_user_id-gebunden, nicht
-- Invite-Flow-basiert): Status aktivieren + Invite-Marker raeumen.
UPDATE julyve_enterprise.workspace_memberships m
   SET status = 'active',
       joined_at = COALESCE(m.joined_at, m.invited_at),
       invite_expires_at = NULL,
       invite_token_hash = NULL
  FROM julyve_enterprise.workspaces w
 WHERE m.workspace_id = w.id
   AND m.user_id = w.owner_user_id
   AND m.status <> 'active';

UPDATE julyve_enterprise.workspace_memberships
   SET status = 'revoked'
 WHERE status = 'active' AND revoked_at IS NOT NULL;

-- Indizes (Konzept 15.7.1)
CREATE INDEX IF NOT EXISTS idx_ws_memberships_token_hash
    ON julyve_enterprise.workspace_memberships (invite_token_hash)
    WHERE status = 'invited' AND invite_token_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ws_memberships_ws_status
    ON julyve_enterprise.workspace_memberships (workspace_id, status);
