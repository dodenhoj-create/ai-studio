-- =====================================================================================
-- MULTI-TENANT PHASE 4 (t_e65fd7d6) — Kündigungspipeline (Argon-Fix B13)
-- Konzept: konzept_v006/04_multi_tenant.md §9.3 + 06_technologie_stack.md §4
--
-- Idempotent — wird bei Startup (database.init_enterprise_meta) ausgefuehrt.
--
-- Bestandteile:
--   A) workspaces.canceled_at / purge_started_at        (Status-Flow active→canceled→purging→deleted)
--   B) tenant_encryption_keys                            (Crypto-Shredding-Registry — 06 §4)
--   C) workspace_lifecycle_mails                         (Reminder-Kette Tag 1/30/60/85, einmalig)
-- =====================================================================================
-- A) Status-Flow-Felder --------------------------------------------------------------------
-- tier_status-Verlauf: active → canceled → purging → deleted (deleted_at).
-- canceled_at    = Zeitpunkt des Stripe `customer.subscription.deleted` (Schonfrist-Anfang).
-- purge_started_at = Purging-Phase (Queue/Cache-Drain abgeschlossen, vor DROP SCHEMA).
ALTER TABLE julyve_enterprise.workspaces ADD COLUMN IF NOT EXISTS canceled_at    TIMESTAMPTZ;
ALTER TABLE julyve_enterprise.workspaces ADD COLUMN IF NOT EXISTS purge_started_at TIMESTAMPTZ;

-- Tag-1-Recall-Basis: Schonfrist-Anfang muss pro Workspace gesetzt sein.
CREATE INDEX IF NOT EXISTS idx_workspaces_canceled
    ON julyve_enterprise.workspaces (canceled_at)
    WHERE tier_status = 'canceled' AND deleted_at IS NULL;

-- B) Crypto-Shredding-Registry (Konzept 06_technologie_stack.md §4) ------------------------
-- Pro Workspace ein Data-Encryption-Key (DEK):
--   - key_fingerprint   = SHA-256(key_material) — NUR Fingerabdruck, NIE das Material!
--   - Das Material selbst lebt ausschließlich im KMS-Backend (KI_TENANT_KEY_BACKEND).
--   - Backend 'config': material abgeleitet aus KI_TENANT_ENVELOPE_SECRET (env) +
--     HMAC(workspace_id) — deterministisch, im Container-Env; fuer Tests/dev.
--   - Backend 'none'   = kein Envelope-Verschluesselung (bestehende Workspaces bis zur
--     Altdaten-Migration — bewusst Plaintext; Migrations-Task folgt).
-- destroyed_at setzen = Crypto-Shredding ausgefuehrt → alle Backups ciphertext-unlesbar.
CREATE TABLE IF NOT EXISTS julyve_enterprise.tenant_encryption_keys (
    key_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    backend             TEXT NOT NULL DEFAULT 'none',      -- config | none
    key_fingerprint     TEXT,                               -- SHA-256 des Materials (NIE das Material)
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    rotated_at          TIMESTAMPTZ,
    destroyed_at        TIMESTAMPTZ,
    purge_status        TEXT NOT NULL DEFAULT 'active'      -- active | destroyed
);
CREATE INDEX IF NOT EXISTS idx_tek_ws_aktiv
    ON julyve_enterprise.tenant_encryption_keys (workspace_id)
    WHERE destroyed_at IS NULL;

-- C) Reminder-Kette (Konzept §9.3 Punkt 3) ---------------------------------------------------
-- Ein Workspace kann je Etappe genau eine Mail bekommen: UNIQUE(workspace_id, etappe).
-- sent_at IS NOT NULL = versendet; NULL = geplant, aber nicht versendet (Mail-Fehler).
CREATE TABLE IF NOT EXISTS julyve_enterprise.workspace_lifecycle_mails (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    etappe          INTEGER NOT NULL,                    -- 1 | 30 | 60 | 85 (Konzept-Tag)
    sent_at         TIMESTAMPTZ,
    mail_to         TEXT,
    mail_subject    TEXT,
    error           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, etappe)
);
CREATE INDEX IF NOT EXISTS idx_lifecycle_mails_send
    ON julyve_enterprise.workspace_lifecycle_mails (workspace_id, etappe)
    WHERE sent_at IS NULL;
