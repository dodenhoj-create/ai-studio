-- =============================================================================
-- 0008: Zero-Trust Agentic Mutation Gate — proposed_node_changes (Argon-Fix #3)
-- =============================================================================
-- Task t_1f7b0875 (Rust MCP Server, Streamable HTTP):
-- Audit-/Freigabe-Spur fuer Proposed Changes, die das Zero-Trust-Gate am
-- Mutation-Gate (MCP, agentic Session + lx_state=APPROVED) erzeugt hat.
--
-- Der Draft selbst bleibt am Knoten (properties.proposed_change — Schema wie
-- der Legacy-SSE-Server, der Human-Freigabe-Endpoint
-- POST /api/eam/bridge/nodes/{id}/proposed-changes liest genau das).
-- Diese Tabelle ist die UNABHAENGIGE Audit-Spur (wer beantragte was, wann):
-- sie ueberlebt, wenn der Draft am Knoten angewendet/abgelehnt wird, und
-- macht Agent-Mutationen auf APPROVED Fact Sheets revisionssicher nachweisbar.
-- =============================================================================

CREATE TABLE IF NOT EXISTS julyve_enterprise.proposed_node_changes (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id          UUID NOT NULL,
    node_id               UUID NOT NULL,
    draft_id              TEXT NOT NULL,                -- 'draft-<12hex>'
    agent_user_id         TEXT NOT NULL,                -- 'mcp-agent' oder User-UUID
    properties_patch      JSONB,                        -- der angefragte Patch
    begruendung           TEXT NOT NULL DEFAULT '',
    typ                   TEXT NOT NULL DEFAULT 'MCP_MUTATION',
    gate                  TEXT NOT NULL DEFAULT 'ZERO_TRUST_MUTATION',
    status                TEXT NOT NULL DEFAULT 'PENDING',  -- PENDING|APPLIED|REJECTED
    engine                TEXT NOT NULL DEFAULT 'rust',     -- Gate-Engine: rust|python
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at            TIMESTAMPTZ,                  -- Bridge-Entscheid
    decided_by            TEXT                          -- Human-User, der entschied
);

CREATE INDEX IF NOT EXISTS idx_pnc_ws_created
    ON julyve_enterprise.proposed_node_changes (workspace_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pnc_node
    ON julyve_enterprise.proposed_node_changes (node_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pnc_agent
    ON julyve_enterprise.proposed_node_changes (agent_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pnc_status
    ON julyve_enterprise.proposed_node_changes (status)
    WHERE status = 'PENDING';

-- Workspace-Isolation (RLS FORCE, Defense-in-Depth wie alle julyve-Tabellen):
ALTER TABLE julyve_enterprise.proposed_node_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.proposed_node_changes FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pol_pnc_tenant_read ON julyve_enterprise.proposed_node_changes;
CREATE POLICY pol_pnc_tenant_read ON julyve_enterprise.proposed_node_changes
    FOR SELECT
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
    );

DROP POLICY IF EXISTS pol_pnc_tenant_insert ON julyve_enterprise.proposed_node_changes;
CREATE POLICY pol_pnc_tenant_insert ON julyve_enterprise.proposed_node_changes
    FOR INSERT
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
    );

-- Updates durch das Gate: nur innerhalb des gesetzten Workspace-Contexts
-- (Bridge-Entscheid: status/decided_at/decided_by synchronisieren).
DROP POLICY IF EXISTS pol_pnc_tenant_update ON julyve_enterprise.proposed_node_changes;
CREATE POLICY pol_pnc_tenant_update ON julyve_enterprise.proposed_node_changes
    FOR UPDATE
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
    )
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
    );

-- Kommentare (Verlauf):
COMMENT ON TABLE julyve_enterprise.proposed_node_changes IS
    'Zero-Trust Agentic Mutation Gate (Argon-Fix #3): Audit-Spur der '
    'Proposed Changes, die KI-Agenten an APPROVED Fact Sheets beantragt '
    'haben (MCP /mcp/v1/http). Draft selbst am Knoten '
    '(properties.proposed_change), Freigabe via Human-Endpoint '
    'POST /api/eam/bridge/nodes/{id}/proposed-changes.';
