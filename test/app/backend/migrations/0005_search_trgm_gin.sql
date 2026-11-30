-- Migration 0005 (v005 Sprint 5): pg_trgm GIN-Indizes für die globale Suche.
--
-- Der Search-Endpoint (/api/eam/search, routers/eam.py) nutzt seit Sprint 5
-- pg_trgm similarity() + %-Operator für Fuzzy-Matching. Ohne trgm-GIN-Index
-- liefe beides als Seq-Scan (Performance-Budget §6.4: < 200 ms bei 4.000+
-- Knoten). Die Indizes ergänzen die bestehenden B-Tree/GIN/GiST-Indizes aus
-- 0001 und bleiben idempotent (IF NOT EXISTS).
--
-- Ausführung: einmalig je Workspace-Schema. Das Migration-Skript läuft über
-- alle julyve_ws_*-Schemas + julyve_enterprise (siehe Schema-Template bzw.
-- manuell je neuem Workspace — workspace_schema_template.sql enthält denselben
-- Block für künftige Workspaces).

-- Pro Schema (search_path wird vom Runner gesetzt):
CREATE INDEX IF NOT EXISTS idx_nodes_name_trgm
    ON architecture_nodes USING GIN (lower(name) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_nodes_desc_trgm
    ON architecture_nodes USING GIN (lower(description) gin_trgm_ops);
