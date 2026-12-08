-- =====================================================================================
-- B1-Fix (t: aistudio_bugfix) — Workspace-Schema-Spalten-Sync (Migration 0017)
--
-- Problem: create_workspace_schema() nutzte workspace_schema_template.sql mit nur
-- 28 Spalten in architecture_nodes, während eam.py 43 erwartet. Die 9 LeanIX-
-- Feldspalten (business_criticality … personal_data_processing) waren nie in einer
-- Migration: sie wurden nur per manuellem ALTER auf dem Erst-Workspace (bbb) nach-
-- gezogen → jeder NEUE Workspace bekam UndefinedColumnError → alle /api/eam/*
-- Endpoints 500 für neue Registrierungen.
--
-- Dieses File fügt ALLE fehlenden Spalten idempotent (ADD COLUMN IF NOT EXISTS,
-- Datentypen identisch zu julyve_ws_bbbbbbbb) hinzu — auf jedem Schema, gegen das
-- es mit SET LOCAL search_path ausgeführt wird. init_workspace_column_sync() in
-- database.py iteriert über julyve_enterprise + alle julyve_ws_*-Schemata bei
-- jedem Boot (Startup-Hook in main.py) → Schema-Drift heilt selbstständig.
-- =====================================================================================

ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS business_criticality    TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS application_type        TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS kritis_status           TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS lx_ai_usage             TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS lx_ai_risk              TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS lx_ai_type              TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS rto                     TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS rpo                     TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS personal_data_processing TEXT;

-- ai_act_* hier mit aufgenommen (identisch zu 0011/0016) → dieses File allein
-- macht ein beliebiges architecture_nodes eam-kompatibel, auch wenn 0011/0016
-- für ein junges Schema noch nicht gelaufen sind.
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_risk          TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_status        TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_in_scope      TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_fria_required TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_fria_status   TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_meta          JSONB NOT NULL DEFAULT '{}'::jsonb;
