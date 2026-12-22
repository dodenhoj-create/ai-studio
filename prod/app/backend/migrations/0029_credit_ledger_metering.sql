-- 0029_credit_ledger_metering.sql
-- v010 §06: Token-Metering + Free-Plan-Hard-Cap
-- adds NUMERIC(12,4) credit columns to workspaces, creates workspace_credit_ledger,
-- migrates legacy integer credits_remaining → credits_monthly_remaining.

-- 1. Neue Credit-Spalten (NUMERIC(12,4) — Euro-Credits mit 4 Nachkommastellen)
ALTER TABLE julyve_enterprise.workspaces
    ADD COLUMN IF NOT EXISTS credits_monthly_remaining NUMERIC(12,4) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS credits_topup_remaining   NUMERIC(12,4) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS monthly_credits_eur        NUMERIC(12,4) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS credits_reset_date         DATE;

-- 2. Bestands-Migration: alte integer credits_remaining → credits_monthly_remaining
--    credits_total → monthly_credits_eur (das monatliche Inklusiv-Kontingent)
--    Nur wo die neuen Spalten noch 0 sind (idempotent).
UPDATE julyve_enterprise.workspaces
   SET credits_monthly_remaining = COALESCE(credits_remaining, 0),
       monthly_credits_eur = COALESCE(credits_total, 0),
       credits_reset_date = DATE_TRUNC('month', NOW() + INTERVAL '1 month')::date
 WHERE credits_monthly_remaining = 0
   AND COALESCE(credits_remaining, 0) > 0;

-- 3. Workspace Credit Ledger (unveränderliche Buchungssätze)
CREATE TABLE IF NOT EXISTS julyve_enterprise.workspace_credit_ledger (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    user_id         TEXT,
    betrag_eur      NUMERIC(12,4) NOT NULL,   -- positiv = Abbuchung, negativ = Gutschrift
    quelle          VARCHAR(32) NOT NULL,      -- chat, verfeinerung, codegen, konsolidierung, import, topup, reset, admin
    modell          TEXT,                       -- LLM-Modell (bei LLM-Buchungen)
    total_tokens    INTEGER,                    -- Provider-Tokens (bei LLM-Buchungen)
    referenz        TEXT,                       -- Job-ID / Objekt-ID / Session-ID
    erstellt_am     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ledger_workspace
    ON julyve_enterprise.workspace_credit_ledger (workspace_id, erstellt_am DESC);
CREATE INDEX IF NOT EXISTS idx_ledger_user
    ON julyve_enterprise.workspace_credit_ledger (user_id, erstellt_am DESC);
CREATE INDEX IF NOT EXISTS idx_ledger_quelle
    ON julyve_enterprise.workspace_credit_ledger (quelle, erstellt_am DESC);

-- 4. Platform-Admin-Flag (intern Kontingent-Befreiung, v010 §06 Abgrenzung)
ALTER TABLE julyve_enterprise.users
    ADD COLUMN IF NOT EXISTS is_platform_admin BOOLEAN NOT NULL DEFAULT false;

-- 5. monthly_credits_eur für Bestand nach tier setzen (falls noch 0)
UPDATE julyve_enterprise.workspaces
   SET monthly_credits_eur = CASE tier
       WHEN 'free' THEN 20.0
       WHEN 'starter' THEN 200.0
       WHEN 'team' THEN 500.0
       WHEN 'business_cloud' THEN 1500.0
       WHEN 'public' THEN 0.0
       ELSE 0.0
   END
 WHERE monthly_credits_eur = 0
   AND tier IS NOT NULL;

-- 6. credits_monthly_remaining für free-tier Bestand auf monthly_credits_eur setzen
--    (alte 'starter' workspaces behalten ihren übernommenen Wert)
UPDATE julyve_enterprise.workspaces
   SET credits_monthly_remaining = monthly_credits_eur
 WHERE tier = 'free'
   AND credits_monthly_remaining = 0;
