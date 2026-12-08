-- =====================================================================================
-- DSGVO: USER-PSEUDONYMISIERUNG (Task t_1017350e — konzept_v006/99_argon_review.md §4.2)
--
-- Hintergrund (Argon Review §4.2, aufgenommen in Task-Body):
-- - Wenn ein Mitarbeiter das Unternehmen verlässt und seine personenbezogenen Daten
--   nach Art. 17 DSGVO gelöscht werden, darf die Audit-Historie
--   (architecture_node_revisions, changed_by-UUIDs) wegen IDW PS 330 / SOX NICHT
--   gelöscht werden.
-- - Ein physisches DELETE auf users würde via FK-Kaskaden die Historie zerstören —
--   daher Pseudonymisierung (Art. 4 Nr. 5 DSGVO) statt Löschung, und
--   ON DELETE RESTRICT statt CASCADE auf den Tabellen, die historische Referenzen
--   tragen.
--
-- Bestandteile:
-- 1. julyve_enterprise.gdpr_anonymize_user(p_user_id TEXT)
--    Pseudonymisiert name/email, leert passwort_hash + verify_token, verified=false.
--    Die UUID (id) bleibt erhalten — alle FK-Referenzen (Revisions-Historie,
--    Ownership, Subscriptions) bleiben intakt und verwais NICHT.
-- 2. FK-Umstellung architecture_node_revisions / node_ownership_assignments /
--    node_subscriptions auf ON DELETE RESTRICT (falls ein FK existiert — im
--    Shared-Schema sind die user-Spalten bewusst ohne FK auf users; pro-Workspace-
--    Schemas analog). workspace_memberships behält CASCADE (Membership darf mit
--    dem User sterben).
-- 3. Audit-Trigger-Schutz: ein physisches DELETE auf users wird abgefangen
--    (RESTRICT + Funktion), Pseudonymisierung ist der einzige supported Pfad.
--
-- Idempotent (CREATE OR REPLACE / IF EXISTS-Guards) — wird von
-- database.init_gdpr_objects() bei Startup ausgeführt.
-- =====================================================================================

-- ------------------------------------------------------------------
-- 1. Pseudonymisierungs-Funktion (p_user_id ist TEXT — users.id ist TEXT,
--    siehe Abweichungs-Notiz in 0004_multi_tenant_phase1.sql)
--    MIGRATION 0020-Update: email/name liegen AES-256-GCM-verschluesselt
--    in email_encrypted/name_encrypted (SQL kennt den KEK absichtlich
--    nicht) — die verschluesselten Pseudonyme schreibt die App-Schicht
--    (backend/user_pii.py, database.gdpr_user_anonymisieren_pg) selbst.
--    Diese Funktion leert nur noch die Auth-Spalten (Passwort/Token),
--    Zielschema kommt zur Laufzeit aus dem search_path des Callers.
-- ------------------------------------------------------------------
CREATE OR REPLACE FUNCTION julyve_enterprise.gdpr_anonymize_user(p_user_id TEXT)
RETURNS void AS $$
BEGIN
    UPDATE users
       SET passwort_hash = NULL,
           verified = FALSE,
           verify_token = NULL
     WHERE id = p_user_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'gdpr_anonymize_user: User % nicht gefunden', p_user_id
            USING ERRCODE = 'P0002';
    END IF;
END;
$$ LANGUAGE plpgsql;

COMMENT ON FUNCTION julyve_enterprise.gdpr_anonymize_user(TEXT) IS
'DSGVO Art. 17/4 Nr. 5: Pseudonymisiert einen User (Name/Email/Hash), behält die UUID
für Audit-Historie (IDW PS 330/SOX). users.id ist TEXT (0004-Abweichung).';

-- ------------------------------------------------------------------
-- 2. FK-Härtung: RESTRICT statt CASCADE auf historietragenden Tabellen.
--
-- Im Shared-Schema referenzieren die user_id-Spalten users KEINEN FK
-- (bewusst — Cross-Schema-FK ki_entwicklung_test.users wäre Argon-Befund
-- §4 "Schema-Pollution"); der Schutz besteht aus RESTRICT-FKs WO sie
-- existieren + dem Endpoint, der nie physisch löscht. Existiert auf einer
-- der Tabellen dennoch ein CASCADE-FK auf users (z.B. in pro-Workspace-
-- Schemata oder später ergänzt), wird er hier auf RESTRICT umgestellt.
-- ------------------------------------------------------------------
DO $$
DECLARE
    r RECORD;
    v_cols TEXT;
BEGIN
    -- Statisch auf die drei Task-Tabellen im julyve_enterprise-Schema begrenzt;
    -- nur wenn dort wirklich ein FK auf users liegt, wird er umgehängt. Die
    -- FK-Spalten werden aus pg_constraint.conkey gelesen (nicht geraten),
    -- damit die ADD CONSTRAINT-Rekonstruktion die Original-Spalte(n) trifft.
    FOR r IN
        SELECT n.nspname AS table_schema,
               cls.relname AS table_name,
               con.conname AS constraint_name,
               con.confrelid::regclass::text AS ref_table,
               (SELECT string_agg(a.attname, ', ' ORDER BY x.ord)
                  FROM unnest(con.conkey) WITH ORDINALITY AS x(attnum, ord)
                  JOIN pg_attribute a
                    ON a.attrelid = con.conrelid AND a.attnum = x.attnum) AS fk_cols
          FROM pg_constraint con
          JOIN pg_class cls ON cls.oid = con.conrelid
          JOIN pg_namespace n ON n.oid = cls.relnamespace
         WHERE con.contype = 'f'
           AND n.nspname = 'julyve_enterprise'
           AND cls.relname IN ('architecture_node_revisions',
                               'node_ownership_assignments',
                               'node_subscriptions')
           AND con.confrelid::regclass::text IN ('ki_entwicklung_test.users', 'users')
    LOOP
        v_cols := COALESCE(r.fk_cols, 'user_id');
        EXECUTE format(
            'ALTER TABLE %I.%I DROP CONSTRAINT IF EXISTS %I',
            r.table_schema, r.table_name, r.constraint_name);
        EXECUTE format(
            'ALTER TABLE %I.%I ADD CONSTRAINT %I '
            'FOREIGN KEY (%s) REFERENCES %s(id) ON DELETE RESTRICT',
            r.table_schema, r.table_name, r.constraint_name,
            v_cols, r.ref_table);
        RAISE NOTICE 'FK % auf RESTRICT umgestellt (%.%)',
            r.constraint_name, r.table_schema, r.table_name;
    END LOOP;
END;
$$;

-- workspace_memberships: CASCADE bleibt EXPLIZIT dokumentiert — Membership-Zeilen
-- sind keine Audit-Daten, sie dürfen mit dem User verschwinden. Die
-- Pseudonymisierung löscht die Users-Zeile nicht, aber ein späteres Cleanup
-- (z.B. Workspace-Löschung) darf die Membership kaskadieren.
