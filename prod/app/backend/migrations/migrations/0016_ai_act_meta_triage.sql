-- =============================================================================
-- 0016: AI Act Triage-Meta (Dashboard Phase 1 — Task t_015bc73e)
-- =============================================================================
-- (Nummer 0016 statt 0015: 0015_eam_activity_stream.sql wurde parallel von
-- Task t_d517b528 vergeben.)
-- Komplementäres Triage-Feld für das EU AI Act & GRC Dashboard (Konzept
-- 11_dashboard_konzept.md §4.2/§5.1): `ai_act_meta` nimmt die Triage-Entscheidung
-- pro Application auf (risk_class in Konzept-Vokabular, conformity_status,
-- fria_status, post_market_monitoring, annex_iii_category, is_ai_system).
--
-- Abgrenzung zu Migration 0011 (t_b61098f8): Die 5 KERN-Enum-Spalten
-- (ai_act_risk/ai_act_status/…) spiegeln die LeanIX-QA-Feld-Registry
-- (properties.lxEuAiAct*) in LeanIX-Vokabular ("high-risk", "not-started", …)
-- und bleiben die filterbare Ableitung des Compliance-Editors. ai_act_meta ist
-- das NEUE Kanonische Triage-Feld mit eigener Vokabular-Domäne
-- ("high" / "not_started" / Snake-Case, siehe backend/ai_act_fields.py
-- TRIAGE_*-Konstanten). Beide Koexistieren — der Stats-Endpoint
-- (GET /api/eam/stats/ai-act) liest meta zuerst, fällt auf die Spiegel-Spalte
-- zurück.
--
-- BEWUSSTE ABWEICHUNG vom Task-Body: Kein FOREIGN KEY
--   ai_owner_id REFERENCES users(id)
-- — die Spalte existiert seit Migration 0001/Workspace-Template (ohne FK) und
-- trägt aktuell verwaiste Werte (15 Zeilen mit ai_owner_id, die es in
-- public.users nicht gibt). Ein ADD CONSTRAINT würde die Migration an diesen
-- Zeilen hart scheitern lassen. FK-Fähigkeit wird später separat nachgezogen
-- (Cleanup der Orphans + VALIDATE), nicht im Rahmen dieses Dashboard-Tasks.
--
-- Ausführung: idempotent (IF NOT EXISTS), auf allen Data-Schemata
-- (julyve_enterprise + alle julyve_ws_* — Runner: database.init_ai_act_meta_columns,
-- Startup-Hook analog Migration 0011).
-- =============================================================================

ALTER TABLE architecture_nodes
    ADD COLUMN IF NOT EXISTS ai_act_meta JSONB NOT NULL DEFAULT '{}'::jsonb;

-- GIN-Index für Meta-Extraktion (risk_class/conformity Filter im Stats-Endpoint
-- und spätere Inventory-Facetten).
CREATE INDEX IF NOT EXISTS idx_nodes_ai_act_meta
    ON architecture_nodes USING gin (ai_act_meta);
