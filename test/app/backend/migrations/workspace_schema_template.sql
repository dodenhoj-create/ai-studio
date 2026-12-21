-- =====================================================================================
-- MULTI-TENANT PHASE 1 (t_a23bfe77) — Task 1.2: Pro-Workspace Data-Schema-Template
-- Konzept: docs/konzept_enterprise_workspaces_v3.md §4.2
--
-- Wird von database.create_workspace_schema() mit {SCHEMA} = julyve_ws_{uuid_short}
-- ersetzt und pro Workspace ausgefuehrt. KEIN HASH-Partitioning (pro Schema nur
-- 1 Workspace, Konzept §4.2). Die 23-Typen-ENUMs liegen in julyve_enterprise und
-- werden via qualified references genutzt (ENUMs sind clusterweit registriert,
-- aber schema-qualifiziert deklariert).
--
-- Ein Workspace hat keinen workspace_scoped workspace_id mehr (Spalten bleiben
-- fuer Abwaertskompatibilitaet und RLS-GUC erhalten — die Policies pruefen
-- workspace_id = app.current_workspace_id,Defense-in-Depth wie im Shared-Schema).
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS {SCHEMA};

-- ---------------------------------------------------------------------------------
-- architecture_nodes (unpartitioniert — pro Schema nur 1 Workspace)
-- ---------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS {SCHEMA}.architecture_nodes (
    id            UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,

    -- Typisierung & Layer (ENUMs aus julyve_enterprise)
    node_type julyve_enterprise.canonical_node_type NOT NULL,
    layer     julyve_enterprise.architecture_layer  NOT NULL,
    name      TEXT NOT NULL,
    description TEXT,

    -- ltree-Hierarchie (GiST-Index, Teilbaum via hierarchy_path <@ ...)
    hierarchy_path ltree,

    -- Status & Quality Seal
    status   julyve_enterprise.lifecycle_state      NOT NULL DEFAULT 'PLAN',
    lx_state julyve_enterprise.quality_seal_state   NOT NULL DEFAULT 'DRAFT',

    -- LeanIX-Paritaet: typ-spezifische Felder als JSONB-Properties
    properties      JSONB NOT NULL DEFAULT '{{}}'::jsonb,
    category        TEXT,
    na_fields       TEXT[] NOT NULL DEFAULT '{{}}',
    lx_milestones   JSONB NOT NULL DEFAULT '[]'::jsonb,
    completion_score NUMERIC(5,2) NOT NULL DEFAULT 0,

    -- Revisionierung / Optimistic Concurrency
    rev         INTEGER NOT NULL DEFAULT 1,
    created_by  UUID,
    updated_by  UUID,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at  TIMESTAMPTZ,

    -- Objekt-ACLs (NULL = offen auf Workspace-Ebene)
    permitted_read_acl  UUID[],
    permitted_write_acl UUID[],

    -- 4-Saeulen-Ownership Fast-Path
    business_owner_id UUID,
    data_owner_id     UUID,
    it_owner_id       UUID,
    ai_owner_id       UUID,
    ownership_governance JSONB NOT NULL DEFAULT '{{
        "BUSINESS_OWNER": {{"state": "PENDING", "signed_at": null, "inherited_from": null}},
        "DATA_OWNER":     {{"state": "PENDING", "signed_at": null, "inherited_from": null}},
        "IT_OWNER":       {{"state": "PENDING", "signed_at": null, "inherited_from": null}},
        "AI_OWNER":       {{"state": "NOT_APPLICABLE", "signed_at": null, "inherited_from": null}}
    }}'::jsonb,

    -- Sprint 3 (Sovereign Gateway): Token-Usage je Knoten (v005 §4.2.5)
    token_usage_stats JSONB NOT NULL DEFAULT '{{}}'::jsonb,

    -- B1-Fix: LeanIX-Feldspalten — wurden bisher NUR per ALTER auf dem
    -- Erst-Workspace nachgezogen und fehlten derfor in jedem NEUEN
    -- Workspace-Schema → UndefinedColumnError 500 in eam.py (post_node,
    -- inventory, facets). Ab sofort im Template (Identität mit
    -- migrations/0017_workspace_column_sync.sql).
    business_criticality   TEXT,
    application_type       TEXT,
    kritis_status           TEXT,
    lx_ai_usage             TEXT,
    lx_ai_risk              TEXT,
    lx_ai_type              TEXT,
    rto                     TEXT,
    rpo                     TEXT,
    personal_data_processing TEXT,

    -- EU AI Act Compliance (Migrationen 0011/0016 — hier im Template, damit
    -- neue Workspaces ohne Bootstrap-Restart vollständig sind; 0011/0016
    -- nutzen ADD COLUMN IF NOT EXISTS und sind damit idempotent)
    ai_act_risk             TEXT,
    ai_act_status           TEXT,
    ai_act_in_scope         TEXT,
    ai_act_fria_required    TEXT,
    ai_act_fria_status      TEXT,
    ai_act_meta             JSONB NOT NULL DEFAULT '{{}}'::jsonb,

    -- PII-Klassifikation (Migration 0018, Task t_e90ffc76): datenmodell-
    -- Knotentyp, Konzept v009 02_eam_datenmodell.md 1.4.2 — identisch zum
    -- ALTER in migrations/0018_pii_classification.sql (idempotent), damit
    -- neu provisionierte Workspaces vollstaendig sind (Schema-Drift-Fix
    -- analog B1/0017).
    pii_classification      VARCHAR(20) DEFAULT 'none'
                            CHECK (pii_classification IN
                                   ('none', 'personal', 'special_category')),

    PRIMARY KEY (workspace_id, id)
);

ALTER TABLE {SCHEMA}.architecture_nodes DROP CONSTRAINT IF EXISTS chk_layer_type_consistency;
ALTER TABLE {SCHEMA}.architecture_nodes ADD CONSTRAINT chk_layer_type_consistency CHECK (
    (layer = 'LAYER_0_INFRA' AND node_type = 'RunEnvironment') OR
    (layer = 'LAYER_1_EAM' AND node_type IN (
        'Objective', 'Application', 'ITComponent', 'Interface', 'BusinessCapability', 'Process',
        'TechnicalStack', 'Provider', 'DataObject', 'ITArchitecture', 'UserGroup', 'Project',
        'Projekt'  -- IPD-Projektdemand (0022), Konzept ipd_projektdemand_workflow.md
    )) OR
    (layer = 'LAYER_2_EXECUTION' AND node_type IN (
        'idee', 'attribut', 'konzept', 'design', 'prozess',
        'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test'
    ))
);

-- ---------------------------------------------------------------------------------
-- architecture_edges
-- ---------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS {SCHEMA}.architecture_edges (
    id           UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,

    source_id   UUID NOT NULL,
    target_id   UUID NOT NULL,
    source_type julyve_enterprise.canonical_node_type,
    target_type julyve_enterprise.canonical_node_type,

    edge_type  TEXT NOT NULL,
    properties JSONB NOT NULL DEFAULT '{{}}'::jsonb,
    rev        INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ,

    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_edge UNIQUE (workspace_id, source_id, target_id, edge_type)
);

-- ---------------------------------------------------------------------------------
-- node_subscriptions (RACI)
-- ---------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS {SCHEMA}.node_subscriptions (
    id           UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id      UUID NOT NULL,
    user_id      UUID NOT NULL,

    raci_role          julyve_enterprise.raci_role_type NOT NULL,
    custom_role_detail TEXT,

    notify_on_change BOOLEAN NOT NULL DEFAULT TRUE,
    created_by  UUID,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_subscription UNIQUE (workspace_id, node_id, user_id, raci_role),
    CONSTRAINT fk_subscription_node FOREIGN KEY (workspace_id, node_id)
        REFERENCES {SCHEMA}.architecture_nodes(workspace_id, id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------------------
-- architecture_node_revisions (Audit-Historie)
-- ---------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS {SCHEMA}.architecture_node_revisions (
    id           UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id      UUID NOT NULL,

    rev         INTEGER NOT NULL,
    change_type TEXT NOT NULL,
    patch       JSONB,
    snapshot    JSONB,
    changed_by  UUID,
    changed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (workspace_id, id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_node_rev ON {SCHEMA}.architecture_node_revisions (workspace_id, node_id, rev);

-- ---------------------------------------------------------------------------------
-- node_ownership_assignments (4-Saeulen-Ownership, relationale Governance-Tabelle)
-- ---------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS {SCHEMA}.node_ownership_assignments (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id UUID NOT NULL,

    pillar julyve_enterprise.ownership_pillar_type NOT NULL,
    owner_user_id UUID NOT NULL,
    deputy_user_id UUID,
    owning_user_group_id UUID,

    is_inherited BOOLEAN NOT NULL DEFAULT FALSE,
    inherited_from_node_id UUID,

    signoff_state julyve_enterprise.owner_signoff_state NOT NULL DEFAULT 'PENDING',
    signoff_timestamp TIMESTAMPTZ,
    signoff_comment TEXT,
    valid_until TIMESTAMPTZ,

    assigned_by_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_node_pillar_per_workspace UNIQUE (workspace_id, node_id, pillar),
    CONSTRAINT fk_ownership_node FOREIGN KEY (workspace_id, node_id)
        REFERENCES {SCHEMA}.architecture_nodes(workspace_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_ownership_user_group FOREIGN KEY (workspace_id, owning_user_group_id)
        REFERENCES {SCHEMA}.architecture_nodes(workspace_id, id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------------------
-- Triggers (identisch zum Shared-Schema — rev-Bump, Audit-Row, Lifecycle-Klassen,
-- Ownership-Sync, Quality-Seal-Gate)
-- ---------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_node_bump_rev() RETURNS TRIGGER LANGUAGE plpgsql AS $fn$
BEGIN
    NEW.rev := OLD.rev + 1;
    NEW.updated_at := NOW();
    RETURN NEW;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_node_bump_rev ON {SCHEMA}.architecture_nodes;
CREATE TRIGGER trg_node_bump_rev
BEFORE UPDATE ON {SCHEMA}.architecture_nodes
FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.trg_fn_node_bump_rev();

CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_node_revision() RETURNS TRIGGER LANGUAGE plpgsql AS $fn$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        INSERT INTO {SCHEMA}.architecture_node_revisions (workspace_id, node_id, rev, change_type, patch, snapshot, changed_by)
        VALUES (NEW.workspace_id, NEW.id, NEW.rev, 'UPDATE', NULL, to_jsonb(NEW), NEW.updated_by);
    ELSIF TG_OP = 'INSERT' THEN
        INSERT INTO {SCHEMA}.architecture_node_revisions (workspace_id, node_id, rev, change_type, patch, snapshot, changed_by)
        VALUES (NEW.workspace_id, NEW.id, NEW.rev, 'INSERT', NULL, to_jsonb(NEW), NEW.created_by);
    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO {SCHEMA}.architecture_node_revisions (workspace_id, node_id, rev, change_type, patch, snapshot, changed_by)
        VALUES (OLD.workspace_id, OLD.id, OLD.rev + 1, 'DELETE', NULL, to_jsonb(OLD), OLD.updated_by);
        RETURN OLD;
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$fn$;

DROP TRIGGER IF EXISTS trg_node_audit ON {SCHEMA}.architecture_nodes;
CREATE TRIGGER trg_node_audit
AFTER INSERT OR UPDATE OR DELETE ON {SCHEMA}.architecture_nodes
FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.trg_fn_node_revision();

CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_enforce_lifecycle_rules() RETURNS TRIGGER LANGUAGE plpgsql AS $fn$
DECLARE
    v_allowed julyve_enterprise.lifecycle_state[];
    v_class   CHAR;
BEGIN
    IF NEW.node_type IN ('RunEnvironment','Application','ITComponent','Interface','TechnicalStack','Provider','DataObject') THEN
        v_allowed := ARRAY['PLAN','PHASE_IN','ACTIVE','PHASE_OUT','END_OF_LIFE']::julyve_enterprise.lifecycle_state[];
        v_class := 'A';
    ELSIF NEW.node_type IN ('Objective','BusinessCapability','Process','UserGroup') THEN
        v_allowed := ARRAY['PLAN','ACTIVE','PHASE_OUT','END_OF_LIFE']::julyve_enterprise.lifecycle_state[];
        v_class := 'B';
    ELSIF NEW.node_type IN ('ITArchitecture','Project','Projekt') THEN
        v_allowed := ARRAY['BOARD_DRAFT','BOARD_PRESENTATION','BOARD_APPROVED',
                           'BOARD_APPROVED_WITH_CONDITIONS','BOARD_REJECTED',
                           'BOARD_IMPLEMENTED','BOARD_VERIFIED']::julyve_enterprise.lifecycle_state[];
        v_class := 'C';
    ELSE
        v_allowed := ARRAY['PLAN','AI_GENERATING','AI_REFINED','ET_VALIDATED',
                           'TEST_PASSED','TEST_FAILED','DEPLOYED_PRODUCTION']::julyve_enterprise.lifecycle_state[];
        v_class := 'D';
    END IF;

    IF NOT (NEW.status = ANY(v_allowed)) THEN
        RAISE EXCEPTION 'Lifecycle-Klasse %: Status % ist für Knotentyp % nicht zulässig.',
            v_class, NEW.status, NEW.node_type USING ERRCODE = '23514';
    END IF;

    -- Klasse D Closed Loop: idee -> DEPLOYED_PRODUCTION propagiert nach Ebene 1
    IF TG_OP = 'UPDATE' AND v_class = 'D' AND NEW.node_type = 'idee'
       AND NEW.status = 'DEPLOYED_PRODUCTION' AND OLD.status IS DISTINCT FROM 'DEPLOYED_PRODUCTION' THEN
        UPDATE {SCHEMA}.architecture_nodes a
           SET status = 'ACTIVE', updated_at = NOW()
          FROM {SCHEMA}.architecture_edges e
         WHERE e.workspace_id = NEW.workspace_id
           AND e.target_id = NEW.id
           AND e.edge_type = 'relApplicationToIdee'
           AND a.workspace_id = e.workspace_id
           AND a.id = e.source_id
           AND a.node_type = 'Application'
           AND a.status IN ('PLAN','PHASE_IN','ACTIVE','PHASE_OUT','END_OF_LIFE');
        UPDATE {SCHEMA}.architecture_nodes a
           SET status = 'BOARD_VERIFIED', updated_at = NOW()
          FROM {SCHEMA}.architecture_edges e
         WHERE e.workspace_id = NEW.workspace_id
           AND e.target_id = NEW.id
           AND e.edge_type = 'relITArchitectureToIdee'
           AND a.workspace_id = e.workspace_id
           AND a.id = e.source_id
           AND a.node_type = 'ITArchitecture'
           AND a.status IN ('BOARD_DRAFT','BOARD_PRESENTATION','BOARD_APPROVED',
                            'BOARD_APPROVED_WITH_CONDITIONS','BOARD_IMPLEMENTED','BOARD_VERIFIED');
    END IF;

    RETURN NEW;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_enforce_lifecycle_rules ON {SCHEMA}.architecture_nodes;
CREATE TRIGGER trg_enforce_lifecycle_rules
BEFORE INSERT OR UPDATE OF status ON {SCHEMA}.architecture_nodes
FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.trg_fn_enforce_lifecycle_rules();

CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_sync_ownership_to_node_and_raci() RETURNS TRIGGER LANGUAGE plpgsql AS $fn$
DECLARE
    v_gov_patch JSONB;
BEGIN
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        v_gov_patch := jsonb_build_object(
            'state', NEW.signoff_state::text,
            'signed_at', NEW.signoff_timestamp,
            'inherited_from', NEW.inherited_from_node_id
        );

        UPDATE {SCHEMA}.architecture_nodes
        SET business_owner_id = CASE WHEN NEW.pillar = 'BUSINESS_OWNER' THEN NEW.owner_user_id ELSE business_owner_id END,
            data_owner_id     = CASE WHEN NEW.pillar = 'DATA_OWNER'     THEN NEW.owner_user_id ELSE data_owner_id END,
            it_owner_id       = CASE WHEN NEW.pillar = 'IT_OWNER'       THEN NEW.owner_user_id ELSE it_owner_id END,
            ai_owner_id       = CASE WHEN NEW.pillar = 'AI_OWNER'       THEN NEW.owner_user_id ELSE ai_owner_id END,
            ownership_governance = jsonb_set(
                coalesce(ownership_governance, '{{}}'::jsonb),
                ARRAY[NEW.pillar::text],
                v_gov_patch,
                true
            ),
            updated_at = NOW()
        WHERE workspace_id = NEW.workspace_id AND id = NEW.node_id;

        INSERT INTO {SCHEMA}.node_subscriptions (workspace_id, node_id, user_id, raci_role, custom_role_detail)
        VALUES (NEW.workspace_id, NEW.node_id, NEW.owner_user_id, 'ACCOUNTABLE', NEW.pillar::text)
        ON CONFLICT (workspace_id, node_id, user_id, raci_role)
        DO UPDATE SET custom_role_detail = EXCLUDED.custom_role_detail;

        RETURN NEW;

    ELSIF TG_OP = 'DELETE' THEN
        UPDATE {SCHEMA}.architecture_nodes
        SET business_owner_id = CASE WHEN OLD.pillar = 'BUSINESS_OWNER' THEN NULL ELSE business_owner_id END,
            data_owner_id     = CASE WHEN OLD.pillar = 'DATA_OWNER'     THEN NULL ELSE data_owner_id END,
            it_owner_id       = CASE WHEN OLD.pillar = 'IT_OWNER'       THEN NULL ELSE it_owner_id END,
            ai_owner_id       = CASE WHEN OLD.pillar = 'AI_OWNER'       THEN NULL ELSE ai_owner_id END,
            ownership_governance = jsonb_set(
                coalesce(ownership_governance, '{{}}'::jsonb),
                ARRAY[OLD.pillar::text, 'state'],
                '"PENDING"'::jsonb,
                true
            ),
            -- Pflicht-Owner geloescht, waehrend Quality Seal APPROVED war -> Seal bricht
            lx_state = CASE WHEN lx_state = 'APPROVED' THEN 'BROKEN'::julyve_enterprise.quality_seal_state ELSE lx_state END,
            updated_at = NOW()
        WHERE workspace_id = OLD.workspace_id AND id = OLD.node_id;

        DELETE FROM {SCHEMA}.node_subscriptions
        WHERE workspace_id = OLD.workspace_id
          AND node_id = OLD.node_id
          AND user_id = OLD.owner_user_id
          AND raci_role = 'ACCOUNTABLE'
          AND custom_role_detail = OLD.pillar::text;

        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_sync_ownership_assignments ON {SCHEMA}.node_ownership_assignments;
CREATE TRIGGER trg_sync_ownership_assignments
AFTER INSERT OR UPDATE OR DELETE ON {SCHEMA}.node_ownership_assignments
FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.trg_fn_sync_ownership_to_node_and_raci();

CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_enforce_mandatory_owners_for_quality_seal() RETURNS TRIGGER LANGUAGE plpgsql AS $fn$
DECLARE
    v_requires_ai_owner BOOLEAN := FALSE;
    v_requires_data_owner BOOLEAN := FALSE;
BEGIN
    v_requires_ai_owner := (
        NEW.category = 'aiModel'
        OR COALESCE(NEW.properties #>> '{{aiGovernance,lxAiUsage}}', 'none') IN ('embeddedAi', 'coreAiSystem')
        OR NEW.layer = 'LAYER_2_EXECUTION'
        OR EXISTS (
            SELECT 1 FROM {SCHEMA}.architecture_edges e
            WHERE e.workspace_id = NEW.workspace_id
              AND e.source_id = NEW.id
              AND e.target_type = 'idee'
        )
    );

    v_requires_data_owner := (
        NEW.node_type = 'DataObject'
        OR COALESCE(NEW.properties #>> '{{gdprAndCompliance,personalDataProcessing}}', 'no') = 'yes'
        OR COALESCE(NEW.properties #>> '{{gdprAndCompliance,sarbanesOxleyAct}}', 'nonSox') = 'soxRelevant'
        OR COALESCE(NEW.properties #>> '{{gdprAndCompliance,GoodDistributionPractice}}', 'nonGdp') = 'gdpRelevant'
    );

    IF NEW.lx_state = 'APPROVED' THEN
        IF NEW.node_type IN ('Objective', 'BusinessCapability', 'Process', 'Project', 'Application', 'idee')
           AND NEW.business_owner_id IS NULL AND NOT ('business_owner_id' = ANY(NEW.na_fields)) THEN
            RAISE EXCEPTION 'Quality Seal APPROVED verweigert: Für % (%) ist ein Business Owner zwingend erforderlich.',
                NEW.name, NEW.node_type USING ERRCODE = '23514';
        END IF;

        IF NEW.node_type IN ('RunEnvironment', 'ITArchitecture', 'Application', 'Interface', 'ITComponent', 'TechnicalStack', 'Provider')
           AND NEW.it_owner_id IS NULL AND NOT ('it_owner_id' = ANY(NEW.na_fields)) THEN
            RAISE EXCEPTION 'Quality Seal APPROVED verweigert: Für % (%) ist ein IT Owner zwingend erforderlich.',
                NEW.name, NEW.node_type USING ERRCODE = '23514';
        END IF;

        IF v_requires_data_owner AND NEW.data_owner_id IS NULL AND NOT ('data_owner_id' = ANY(NEW.na_fields)) THEN
            RAISE EXCEPTION 'Quality Seal APPROVED verweigert: Objekt "%" verarbeitet regulierte Daten (DSGVO/SOX/GDP) und benötigt zwingend einen Data Owner.',
                NEW.name USING ERRCODE = '23514';
        END IF;

        IF v_requires_ai_owner AND NEW.ai_owner_id IS NULL THEN
            RAISE EXCEPTION 'Quality Seal APPROVED verweigert (EU AI Act Compliance): Objekt "%" nutzt KI oder ist KI-generiert und benötigt zwingend einen AI Owner!',
                NEW.name USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_validate_owners_before_seal_approval ON {SCHEMA}.architecture_nodes;
CREATE TRIGGER trg_validate_owners_before_seal_approval
BEFORE INSERT OR UPDATE OF lx_state, properties, category, business_owner_id, data_owner_id, it_owner_id, ai_owner_id
ON {SCHEMA}.architecture_nodes
FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.trg_fn_enforce_mandatory_owners_for_quality_seal();

-- ---------------------------------------------------------------------------------
-- Indizes
-- ---------------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_nodes_ws_type    ON {SCHEMA}.architecture_nodes (workspace_id, node_type, status);
CREATE INDEX IF NOT EXISTS idx_nodes_ws_name     ON {SCHEMA}.architecture_nodes (workspace_id, lower(name));
CREATE INDEX IF NOT EXISTS idx_nodes_path_gist   ON {SCHEMA}.architecture_nodes USING GiST (hierarchy_path);
CREATE INDEX IF NOT EXISTS idx_nodes_path_btree  ON {SCHEMA}.architecture_nodes (hierarchy_path);
CREATE INDEX IF NOT EXISTS idx_nodes_props_gin   ON {SCHEMA}.architecture_nodes USING GIN (properties jsonb_path_ops);
CREATE INDEX IF NOT EXISTS idx_nodes_ws_business_owner ON {SCHEMA}.architecture_nodes (workspace_id, business_owner_id) WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ws_data_owner     ON {SCHEMA}.architecture_nodes (workspace_id, data_owner_id)     WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ws_it_owner       ON {SCHEMA}.architecture_nodes (workspace_id, it_owner_id)       WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ws_ai_owner       ON {SCHEMA}.architecture_nodes (workspace_id, ai_owner_id)       WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ownership_gov_gin ON {SCHEMA}.architecture_nodes USING GIN (ownership_governance jsonb_path_ops);

CREATE INDEX IF NOT EXISTS idx_edges_source ON {SCHEMA}.architecture_edges (workspace_id, source_id);
CREATE INDEX IF NOT EXISTS idx_edges_target ON {SCHEMA}.architecture_edges (workspace_id, target_id);
CREATE INDEX IF NOT EXISTS idx_edges_type   ON {SCHEMA}.architecture_edges (workspace_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edges_props_gin ON {SCHEMA}.architecture_edges USING GIN (properties jsonb_path_ops);

CREATE INDEX IF NOT EXISTS idx_subs_node ON {SCHEMA}.node_subscriptions (workspace_id, node_id, raci_role);
CREATE INDEX IF NOT EXISTS idx_subs_user ON {SCHEMA}.node_subscriptions (workspace_id, user_id);

CREATE INDEX IF NOT EXISTS idx_revs_node ON {SCHEMA}.architecture_node_revisions (workspace_id, node_id, rev DESC);

CREATE INDEX IF NOT EXISTS idx_ownership_user_lookup   ON {SCHEMA}.node_ownership_assignments (workspace_id, owner_user_id, pillar, signoff_state);
CREATE INDEX IF NOT EXISTS idx_ownership_deputy_lookup ON {SCHEMA}.node_ownership_assignments (workspace_id, deputy_user_id, pillar);

-- Sprint 5 (v005): pg_trgm GIN für die globale Suche (Fuzzy + ILIKE-Schnellpfad).
CREATE INDEX IF NOT EXISTS idx_nodes_name_trgm ON {SCHEMA}.architecture_nodes USING GIN (lower(name) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_nodes_desc_trgm ON {SCHEMA}.architecture_nodes USING GIN (lower(description) gin_trgm_ops);

-- ---------------------------------------------------------------------------------
-- RLS (Defense-in-Depth, Konzept §1.3) — Policies wie im Shared-Schema, aber FORCE
-- ---------------------------------------------------------------------------------
ALTER TABLE {SCHEMA}.architecture_nodes          ENABLE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.architecture_edges          ENABLE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.node_subscriptions          ENABLE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.architecture_node_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.node_ownership_assignments  ENABLE ROW LEVEL SECURITY;

ALTER TABLE {SCHEMA}.architecture_nodes          FORCE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.architecture_edges          FORCE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.node_subscriptions          FORCE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.architecture_node_revisions FORCE ROW LEVEL SECURITY;
ALTER TABLE {SCHEMA}.node_ownership_assignments  FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pol_nodes_tenant_read ON {SCHEMA}.architecture_nodes;
CREATE POLICY pol_nodes_tenant_read ON {SCHEMA}.architecture_nodes
    FOR SELECT
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
        AND (
            permitted_read_acl IS NULL
            OR permitted_read_acl && string_to_array(current_setting('app.current_user_acl_groups', true), ',')::uuid[]
        )
    );

DROP POLICY IF EXISTS pol_nodes_tenant_insert ON {SCHEMA}.architecture_nodes;
CREATE POLICY pol_nodes_tenant_insert ON {SCHEMA}.architecture_nodes
    FOR INSERT
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
    );

DROP POLICY IF EXISTS pol_nodes_tenant_and_acl_write ON {SCHEMA}.architecture_nodes;
CREATE POLICY pol_nodes_tenant_and_acl_write ON {SCHEMA}.architecture_nodes
    FOR UPDATE
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
        AND (
            current_setting('app.current_user_role', true) IN ('org_super_admin', 'chief_architect')
            OR (
                (permitted_write_acl IS NULL OR permitted_write_acl && string_to_array(current_setting('app.current_user_acl_groups', true), ',')::uuid[])
                AND (
                    current_setting('app.current_user_role', true) IN ('domain_architect', 'lead_developer', 'security_compliance_officer', 'finops_controller')
                    OR NULLIF(current_setting('app.current_user_id', true), '')::uuid IN (
                        business_owner_id, data_owner_id, it_owner_id, ai_owner_id
                    )
                    OR EXISTS (
                        SELECT 1 FROM {SCHEMA}.node_subscriptions ns
                        WHERE ns.workspace_id = {SCHEMA}.architecture_nodes.workspace_id
                          AND ns.node_id = {SCHEMA}.architecture_nodes.id
                          AND ns.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                          AND ns.raci_role IN ('RESPONSIBLE', 'ACCOUNTABLE')
                    )
                )
            )
        )
    );

DROP POLICY IF EXISTS pol_nodes_tenant_delete ON {SCHEMA}.architecture_nodes;
CREATE POLICY pol_nodes_tenant_delete ON {SCHEMA}.architecture_nodes
    FOR DELETE
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
        AND current_setting('app.current_user_role', true) IN ('org_super_admin', 'chief_architect')
    );

DROP POLICY IF EXISTS pol_edges_tenant ON {SCHEMA}.architecture_edges;
CREATE POLICY pol_edges_tenant ON {SCHEMA}.architecture_edges
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

DROP POLICY IF EXISTS pol_subs_tenant ON {SCHEMA}.node_subscriptions;
CREATE POLICY pol_subs_tenant ON {SCHEMA}.node_subscriptions
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

DROP POLICY IF EXISTS pol_revs_tenant ON {SCHEMA}.architecture_node_revisions;
CREATE POLICY pol_revs_tenant ON {SCHEMA}.architecture_node_revisions
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

DROP POLICY IF EXISTS pol_ownership_tenant ON {SCHEMA}.node_ownership_assignments;
CREATE POLICY pol_ownership_tenant ON {SCHEMA}.node_ownership_assignments
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

-- ---------------------------------------------------------------------------------
-- EAM Activity Stream (t_d517b528, Migration 0015): Audit-Trigger für Business-
-- Events (Seal-Wechsel, Owner-Zuweisung, ADR/Board-Status, L2-Deployment). Die
-- Trigger-FUNKTION trg_fn_eam_audit_business_events() wird in jedem neuen
-- Workspace-Schema mitangelegt; die Meta-Tabelle julyve_enterprise.eam_audit_log
-- + Policies kommen aus 0015 (init_enterprise_meta). Der Trigger selbst wird
-- vom 0015-SQL-DO-Block für BESTEHende Schemata gehängt — hier für NEUE.
-- ---------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION {SCHEMA}.trg_fn_eam_audit_business_events() RETURNS TRIGGER
LANGUAGE plpgsql AS $fn_audit$
BEGIN
    -- 1) Quality Seal Übergänge (APPROVED/DRAFT/BROKEN/REJECTED...)
    IF TG_OP = 'UPDATE' AND OLD.lx_state IS DISTINCT FROM NEW.lx_state THEN
        INSERT INTO julyve_enterprise.eam_audit_log
            (workspace_id, event_domain, node_id, action, user_id, details)
        VALUES (
            NEW.workspace_id, 'seal_change', NEW.id,
            OLD.lx_state || '→' || NEW.lx_state,
            COALESCE(NEW.updated_by::text, 'system'),
            jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type,
                               'alt', OLD.lx_state, 'neu', NEW.lx_state)
        );
    END IF;

    -- 2) Owner-Zuweisungen (4 Säulen, Fast-Path-Spalten)
    IF TG_OP = 'UPDATE' THEN
        IF OLD.business_owner_id IS DISTINCT FROM NEW.business_owner_id
           OR OLD.data_owner_id    IS DISTINCT FROM NEW.data_owner_id
           OR OLD.it_owner_id      IS DISTINCT FROM NEW.it_owner_id
           OR OLD.ai_owner_id      IS DISTINCT FROM NEW.ai_owner_id THEN
            INSERT INTO julyve_enterprise.eam_audit_log
                (workspace_id, event_domain, node_id, action, user_id, details)
            VALUES (
                NEW.workspace_id, 'owner_assigned', NEW.id,
                CASE
                    WHEN OLD.business_owner_id IS DISTINCT FROM NEW.business_owner_id THEN 'business_owner ' || COALESCE(NEW.business_owner_id::text, 'cleared')
                    WHEN OLD.data_owner_id     IS DISTINCT FROM NEW.data_owner_id     THEN 'data_owner '     || COALESCE(NEW.data_owner_id::text, 'cleared')
                    WHEN OLD.it_owner_id       IS DISTINCT FROM NEW.it_owner_id       THEN 'it_owner '       || COALESCE(NEW.it_owner_id::text, 'cleared')
                    ELSE 'ai_owner ' || COALESCE(NEW.ai_owner_id::text, 'cleared')
                END,
                COALESCE(NEW.updated_by::text, 'system'),
                jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type,
                    'business_owner', NEW.business_owner_id,
                    'data_owner', NEW.data_owner_id,
                    'it_owner', NEW.it_owner_id,
                    'ai_owner', NEW.ai_owner_id)
            );
        END IF;
    END IF;

    -- 3) ADR-Entscheide (Klasse C: ITArchitecture/Project) + L2-Deployment
    --    (Klasse D: idee/code/modul → DEPLOYED_PRODUCTION)
    IF TG_OP = 'UPDATE' AND OLD.status IS DISTINCT FROM NEW.status THEN
        IF NEW.node_type IN ('ITArchitecture', 'Project') THEN
            INSERT INTO julyve_enterprise.eam_audit_log
                (workspace_id, event_domain, node_id, action, user_id, details)
            VALUES (
                NEW.workspace_id, 'adr_decision', NEW.id,
                OLD.status || '→' || NEW.status,
                COALESCE(NEW.updated_by::text, 'system'),
                jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type)
            );
        ELSIF NEW.node_type IN ('idee', 'code', 'modul') AND NEW.layer = 'LAYER_2_EXECUTION'
              AND NEW.status = 'DEPLOYED_PRODUCTION' THEN
            INSERT INTO julyve_enterprise.eam_audit_log
                (workspace_id, event_domain, node_id, action, user_id, details)
            VALUES (
                NEW.workspace_id, 'l2_deployment', NEW.id,
                OLD.status || '→' || NEW.status,
                COALESCE(NEW.updated_by::text, 'system'),
                jsonb_build_object('node_name', NEW.name, 'node_type', NEW.node_type,
                                   'layer', NEW.layer)
            );
        END IF;
    END IF;

    RETURN COALESCE(NEW, OLD);
END;
$fn_audit$;

DROP TRIGGER IF EXISTS trg_eam_audit_business_events ON {SCHEMA}.architecture_nodes;
CREATE TRIGGER trg_eam_audit_business_events
AFTER INSERT OR UPDATE ON {SCHEMA}.architecture_nodes
FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.trg_fn_eam_audit_business_events();

-- =====================================================================================
-- File-Storage (Migration 0025, AD-v009-07): RE-Upload pro Workspace
-- =====================================================================================
CREATE TABLE IF NOT EXISTS {SCHEMA}.file_storage (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id     UUID NOT NULL,
    objekt_id        UUID NOT NULL,
    storage_key       TEXT NOT NULL,
    virtual_path      TEXT NOT NULL DEFAULT 'input/',
    filename          VARCHAR(255) NOT NULL,
    sha256_hash       CHAR(64) NOT NULL,
    mime_type         VARCHAR(100),
    detected_type     VARCHAR(50),
    size_bytes        BIGINT NOT NULL DEFAULT 0,
    analyse_status    VARCHAR(20) NOT NULL DEFAULT 'bereit',
    analyse_error     TEXT,
    link_art          VARCHAR(30) NOT NULL DEFAULT 'source_document',
    uploaded_by       UUID,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    analysed_at       TIMESTAMPTZ,
    UNIQUE(workspace_id, objekt_id, virtual_path, filename)
);

ALTER TABLE {SCHEMA}.file_storage
    DROP CONSTRAINT IF EXISTS file_storage_objekt_fk;
ALTER TABLE {SCHEMA}.file_storage
    ADD CONSTRAINT file_storage_objekt_fk
    FOREIGN KEY (workspace_id, objekt_id)
    REFERENCES {SCHEMA}.architecture_nodes(workspace_id, id)
    ON DELETE CASCADE;

CREATE INDEX IF NOT EXISTS file_storage_objekt_idx
    ON {SCHEMA}.file_storage (objekt_id);
CREATE INDEX IF NOT EXISTS file_storage_hash_idx
    ON {SCHEMA}.file_storage (workspace_id, sha256_hash);

ALTER TABLE {SCHEMA}.file_storage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON {SCHEMA}.file_storage;
CREATE POLICY tenant_isolation ON {SCHEMA}.file_storage
    USING (workspace_id = current_setting('app.current_workspace_id', true)::uuid);
