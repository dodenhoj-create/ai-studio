-- =====================================================================================
-- MULTI-TENANT PHASE 1 (t_a23bfe77) — Task 1.1: Meta-Tabellen + Task 1.5: RLS FORCE
-- Konzept: docs/konzept_enterprise_workspaces_v3.md §4.1
--
-- Idempotent — wird bei Startup (database.init_enterprise_meta) und Migration
-- (migrate_workspaces.py) ausgefuehrt.
--
-- Abweichung vom Konzept (bewusst): owner_user_id / user_id sind TEXT statt UUID,
-- da users.id in der Realitaet TEXT ist (ki_entwicklung_test.users.id TEXT PRIMARY
-- KEY). PostgreSQL-FKs verlangen identische Typen — UUID-FK auf users.id waere
-- unmoeglich.
-- =====================================================================================

CREATE TABLE IF NOT EXISTS julyve_enterprise.workspaces (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    TEXT NOT NULL DEFAULT 'Mein Workspace',
    schema_name             TEXT,                -- NULL = noch nicht migriert (Shared julyve_enterprise)
                                                 --      'julyve_ws_{uuid_short}' = pro-Workspace-Schema
    owner_user_id           TEXT NOT NULL REFERENCES {USERS_TABLE}(id),
    stripe_customer_id      TEXT,
    stripe_subscription_id  TEXT,
    tier                    TEXT NOT NULL DEFAULT 'starter',
    tier_status             TEXT NOT NULL DEFAULT 'trial',
    -- Credits (Workspace-Level)
    credits_total           INTEGER NOT NULL DEFAULT 200,
    credits_remaining       INTEGER NOT NULL DEFAULT 200,
    credits_reset_day       INTEGER NOT NULL DEFAULT 1,
    settings                JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at              TIMESTAMPTZ             -- Soft-Delete (Schema wird gedroppt)
);

CREATE INDEX IF NOT EXISTS idx_workspaces_owner ON julyve_enterprise.workspaces (owner_user_id) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_workspaces_stripe_customer ON julyve_enterprise.workspaces (stripe_customer_id);
CREATE INDEX IF NOT EXISTS idx_workspaces_stripe_subscription ON julyve_enterprise.workspaces (stripe_subscription_id);

CREATE TABLE IF NOT EXISTS julyve_enterprise.workspace_memberships (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    user_id         TEXT NOT NULL REFERENCES {USERS_TABLE}(id) ON DELETE CASCADE,
    role            TEXT NOT NULL DEFAULT 'viewer'
                    CHECK (role IN ('admin', 'member', 'viewer')),
    invited_by      TEXT REFERENCES {USERS_TABLE}(id),
    invited_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at     TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    -- Nur ein aktiver Membership-Datensatz pro (Workspace, User): UNIQUE deckt
    -- revoked Zeilen ab, daher schraenken die partiellen Indizes aktive ein
    UNIQUE (workspace_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_memberships_user_active
    ON julyve_enterprise.workspace_memberships (user_id)
    WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_memberships_ws_active
    ON julyve_enterprise.workspace_memberships (workspace_id)
    WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS julyve_enterprise.user_api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         TEXT NOT NULL REFERENCES {USERS_TABLE}(id) ON DELETE CASCADE,
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    key_prefix      TEXT NOT NULL,               -- erste 12 Zeichen zur UI-Anzeige
    key_hash        TEXT NOT NULL UNIQUE,        -- SHA-256 vollstaendiger Key
    mcp_enabled     BOOLEAN NOT NULL DEFAULT false,
    expires_at      TIMESTAMPTZ NOT NULL,
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indizes laut Task 1.1: key_hash (WHERE revoked_at IS NULL), user_id, workspace_id
CREATE INDEX IF NOT EXISTS idx_api_keys_hash_active
    ON julyve_enterprise.user_api_keys (key_hash)
    WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_api_keys_user
    ON julyve_enterprise.user_api_keys (user_id);
CREATE INDEX IF NOT EXISTS idx_api_keys_ws
    ON julyve_enterprise.user_api_keys (workspace_id);

-- =====================================================================================
-- Task 1.5: RLS FORCE auf bestehenden Tabellen (Konzept §1.3: Defense-in-Depth;
-- aktuell relforcerowsecurity=false). FORCE bindet auch den Tabellen-Owner an die
-- Policies (Superuser bypass bleibt — Pool verbindet als postgres).
-- Idempotent: ALTER TABLE ENABLE/FORCE sind idempotent.
-- =====================================================================================

ALTER TABLE julyve_enterprise.architecture_nodes           ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.architecture_edges           ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.node_ownership_assignments   ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.node_subscriptions           ENABLE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.architecture_node_revisions  ENABLE ROW LEVEL SECURITY;

ALTER TABLE julyve_enterprise.architecture_nodes           FORCE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.architecture_edges           FORCE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.node_ownership_assignments   FORCE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.node_subscriptions           FORCE ROW LEVEL SECURITY;
ALTER TABLE julyve_enterprise.architecture_node_revisions  FORCE ROW LEVEL SECURITY;
