-- =====================================================================================
-- MIGRATION 0020: USER-PII-VERSCHLUESSELUNG (Saeule 1 'Secure by Design', DSGVO Art. 32)
--
-- aistudio_test.users: email + name im Klartext -> AES-256-GCM-Spalten
--   email_encrypted  TEXT   'v<n>:<base64(nonce||ct||tag)>' (KEK aus /app/data/kms/)
--   email_bidx       TEXT   HMAC-SHA256-Blind-Index (WHERE email_bidx = hash(input))
--   name_encrypted   TEXT   AES-256-GCM Envelope
--
-- Klartext-Spalten werden VORERST nach email_plain / name_plain umbenannt
-- (Fallback/Quelle fuer das Python-Backfill in database.init_pii_columns()).
-- Nach erfolgreichem Backfill droppt der Python-Layer die Klartext-Spalten
-- (Saeule 1: kein personenbezogener Klartext in der DB).
--
-- Idempotent (DO-IF-Guards). Wird von database.init_pii_columns() ausgefuehrt.
-- SQL kann KEAESGCM — die eigentliche Verschluesselung passiert in Python
-- (backend/user_pii.py), dieses File legt nur die Struktur an.
-- =====================================================================================

-- ------------------------------------------------------------------
-- 1. Klartext-Spalten umbenennen (Basis fuer das Backfill)
-- ------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'email')
       AND NOT EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'email_plain') THEN
        ALTER TABLE aistudio_test.users RENAME COLUMN email TO email_plain;
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'name')
       AND NOT EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'name_plain') THEN
        ALTER TABLE aistudio_test.users RENAME COLUMN name TO name_plain;
    END IF;
END $$;

-- ------------------------------------------------------------------
-- 2. Verschluesselte Spalten anlegen (Guard je Spalte — idempotent)
-- ------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'email_encrypted') THEN
        ALTER TABLE aistudio_test.users ADD COLUMN email_encrypted TEXT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'email_bidx') THEN
        ALTER TABLE aistudio_test.users ADD COLUMN email_bidx TEXT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'aistudio_test'
                 AND table_name = 'users' AND column_name = 'name_encrypted') THEN
        ALTER TABLE aistudio_test.users ADD COLUMN name_encrypted TEXT;
    END IF;
END $$;

-- ------------------------------------------------------------------
-- 3. Blind-Index-Index (Suche ohne Klartext; kein UNIQUE — die
--    Duplikatpruefung bei Registrierung macht der Code via bidx-lookup
--    plus UNIQUE(email_plain) im Legacy-Zeitraum)
-- ------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_users_email_bidx
    ON aistudio_test.users (email_bidx);
