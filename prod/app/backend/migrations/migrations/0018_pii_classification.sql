-- =============================================================================
-- 0018: pii_classification on architecture_nodes (Task t_e90ffc76)
-- =============================================================================
-- Datenschutz-Klassifikation fuer den datenmodell-Knotentyp
-- (Konzept v009, 02_eam_datenmodell.md §1.4.2): Kennzeichnet, ob ein
-- Datenmodell personenbezogene Daten ('personal') oder spezielle
-- Kategorien nach Art. 9 GDPR / § 22 BDSG ('special_category') verarbeitet.
-- 'none' = keine PII.
--
-- Domain: ('none', 'personal', 'special_category'), DEFAULT 'none' —
-- bestehende Zeilen werden beim ADD COLUMN mit 'none' gebackfilled.
--
-- Ausfuehrung: idempotent (ADD COLUMN IF NOT EXISTS) auf allen Data-Schemata
-- (julyve_enterprise + alle julyve_ws_*). Runner: database.init_pii_classification
-- (Startup-Hook in main.py, analog Migration 0016/0017 — SET LOCAL
-- search_path pro Schema, Transaktion pro Schema). Das
-- workspace_schema_template.sql traegt die Spalte ebenfalls, damit neu
-- provisionierte Workspaces ohne Bootstrap-Restart vollstaendig sind.
-- =============================================================================

ALTER TABLE architecture_nodes
    ADD COLUMN IF NOT EXISTS pii_classification VARCHAR(20)
        DEFAULT 'none'
        CHECK (pii_classification IN
               ('none', 'personal', 'special_category'));
