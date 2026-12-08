-- =============================================================================
-- 0011: EU AI Act Compliance — Kern-Enum-Spalten auf architecture_nodes
-- =============================================================================
-- Task t_b61098f8 (EU AI Act Feld-Modell, LeanIX-QA-Parität):
--
-- Die ~88 AI-Act-Felder leben in architecture_nodes.properties (JSONB) —
-- validiert über backend/ai_act_fields.py (FELDER-Registry). Die 5 KERN-Enum-
-- Felder werden zusätzlich in eigene Spalten gespiegelt (Einzel-Quelle bleibt
-- properties; Spalten sind die filterbare/sortierbare Ableitung):
--   properties.lxEuAiActRisk        → ai_act_risk
--   properties.lxEuAiActStatus      → ai_act_status
--   properties.lxEuAiActInScope     → ai_act_in_scope
--   properties.lxEuAiActFriaRequired → ai_act_fria_required
--   properties.lxEuAiActFriaStatus  → ai_act_fria_status

-- Backfill: bestehende Knoten bekommen den Spiegel aus properties nachgezogen;
-- Write-Pfad (routers/eam.py) hält beide Stellen ab jetzt synchron.
-- Ausführung: idempotent (IF NOT EXISTS), auf allen Data-Schemata
-- (julyve_enterprise + alle julyve_ws_* — siehe Runner-Logik unten).
-- =============================================================================

-- ---------------------------------------------------------------------------
-- Spalten + Backfill + Indizes je Schema
-- ---------------------------------------------------------------------------

ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_risk TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_status TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_in_scope TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_fria_required TEXT;
ALTER TABLE architecture_nodes ADD COLUMN IF NOT EXISTS ai_act_fria_status TEXT;

-- Backfill aus properties (nur Spalten, die noch NULL sind — danach trägt
-- der Write-Pfad beide Stellen synkron):
UPDATE architecture_nodes
   SET ai_act_risk = properties->>'lxEuAiActRisk'
 WHERE ai_act_risk IS NULL
   AND properties->>'lxEuAiActRisk' IS NOT NULL;

UPDATE architecture_nodes
   SET ai_act_status = properties->>'lxEuAiActStatus'
 WHERE ai_act_status IS NULL
   AND properties->>'lxEuAiActStatus' IS NOT NULL;

UPDATE architecture_nodes
   SET ai_act_in_scope = properties->>'lxEuAiActInScope'
 WHERE ai_act_in_scope IS NULL
   AND properties->>'lxEuAiActInScope' IS NOT NULL;

UPDATE architecture_nodes
   SET ai_act_fria_required = properties->>'lxEuAiActFriaRequired'
 WHERE ai_act_fria_required IS NULL
   AND properties->>'lxEuAiActFriaRequired' IS NOT NULL;

UPDATE architecture_nodes
   SET ai_act_fria_status = properties->>'lxEuAiActFriaStatus'
 WHERE ai_act_fria_status IS NULL
   AND properties->>'lxEuAiActFriaStatus' IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Indizes (Filter performance: Inventory ai_act_risk-Filter + Facetten-Drill)
-- ---------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_nodes_ws_ai_act_risk
    ON architecture_nodes (workspace_id, ai_act_risk)
    WHERE ai_act_risk IS NOT NULL AND deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_nodes_ws_ai_act_status
    ON architecture_nodes (workspace_id, ai_act_status)
    WHERE ai_act_status IS NOT NULL AND deleted_at IS NULL;
