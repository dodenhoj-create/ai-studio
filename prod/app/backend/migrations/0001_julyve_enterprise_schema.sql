-- =====================================================================================
-- EAM SPRINT 1.1 (JULYVE REV2): UNIFIED POSTGRESQL 16 GRAPH SCHEMA `julyve_enterprise`
-- Quelle: konzept_julyve_005.md §2.1 (Basis-Graphen-Schema), §2.2 (Lifecycle-Klassen A–D),
--         §6.4 (4-Säulen-Ownership-DDL, Trigger, RLS)
-- Da das Basis-DDL aus Revision 1 nicht im Repo vorliegt (§6.4 baut darauf auf), wird das
-- Basisshema aus den §2.1/2.2-Spezifikationen rekonstruiert — exakt so, dass das
-- §6.4-DDL unverändert darauf läuft. Idempotent (IF NOT EXISTS / DO-Blöcke).
-- =====================================================================================

-- 1. Extensions konnten nicht im Ziel-Schema angelegt werden -> public (Superuser),
--    der Schema-search_path (§6.4: SET search_path TO julyve_enterprise, public) macht
--    die ltree-Operatoren transparent verfügbar.
CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS "pgcrypto"   WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS "ltree"      WITH SCHEMA public;

CREATE SCHEMA IF NOT EXISTS julyve_enterprise;
SET search_path TO julyve_enterprise, public;

-- =====================================================================================
-- 2. ENUMS
-- =====================================================================================

-- 23 kanonische Typen ('Objective' ist bereits enthalten, §6.4 Z.566 = no-op)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'canonical_node_type' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE canonical_node_type AS ENUM (
            -- Ebene 0 (1)
            'RunEnvironment',
            -- Ebene 1 (12)
            'Objective', 'Application', 'ITComponent', 'Interface', 'BusinessCapability',
            'Process', 'TechnicalStack', 'Provider', 'DataObject', 'ITArchitecture',
            'UserGroup', 'Project',
            -- Ebene 2 (10, TOGAF-KI-Baum)
            'idee', 'attribut', 'konzept', 'design', 'prozess',
            'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test'
        );
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'architecture_layer' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE architecture_layer AS ENUM ('LAYER_0_INFRA', 'LAYER_1_EAM', 'LAYER_2_EXECUTION');
    END IF;
END $$;

-- Quality Seal (LeanIX-Parität, §3.3: Broken, Draft, Rejected, Approved)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'quality_seal_state' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE quality_seal_state AS ENUM ('DRAFT', 'APPROVED', 'REJECTED', 'BROKEN');
    END IF;
END $$;

-- Lifecycle: Superset der 4 Klassen aus §2.2 (Trigger trg_enforce_lifecycle_rules
-- erzwingt die Klassen-Semantik je nach node_type)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'lifecycle_state' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE lifecycle_state AS ENUM (
            -- Klasse A: Temporal Asset (5 LeanIX-Phasen)
            'PLAN', 'PHASE_IN', 'ACTIVE', 'PHASE_OUT', 'END_OF_LIFE',
            -- Klasse C: Governance & Stage-Gate
            'BOARD_DRAFT', 'BOARD_PRESENTATION', 'BOARD_APPROVED',
            'BOARD_APPROVED_WITH_CONDITIONS', 'BOARD_REJECTED',
            'BOARD_IMPLEMENTED', 'BOARD_VERIFIED',
            -- Klasse D: TOGAF Engineering State Machine
            'AI_GENERATING', 'AI_REFINED', 'ET_VALIDATED',
            'TEST_PASSED', 'TEST_FAILED', 'DEPLOYED_PRODUCTION'
        );
    END IF;
END $$;

-- RACI-Rollen (§6.3: ACCOUNTABLE/RESPONSIBLE/CONSULTED/INFORMED + OBSERVER)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'raci_role_type' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE raci_role_type AS ENUM ('RESPONSIBLE', 'ACCOUNTABLE', 'CONSULTED', 'INFORMED', 'OBSERVER');
    END IF;
END $$;

-- 4-Säulen-Ownership (§6.4 Z.569)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ownership_pillar_type' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE ownership_pillar_type AS ENUM (
            'BUSINESS_OWNER',  -- Fachliche & wirtschaftliche Gesamtverantwortung
            'DATA_OWNER',      -- Datenqualität, DSGVO/VVT, SOX- & GDP-Verantwortung
            'IT_OWNER',        -- Technischer Betrieb, RTO/RPO, KRITIS & Security
            'AI_OWNER'         -- KI-Governance, EU-AI-Act, Modell-Risiko
        );
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'owner_signoff_state' AND typnamespace = 'julyve_enterprise'::regnamespace) THEN
        CREATE TYPE owner_signoff_state AS ENUM (
            'PENDING', 'APPROVED', 'NEEDS_REVIEW', 'REJECTED', 'NOT_APPLICABLE'
        );
    END IF;
END $$;

-- =====================================================================================
-- 3. KERNTABELLE: architecture_nodes (16 Hash-Partitionen nach workspace_id)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS architecture_nodes (
    id            UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,

    -- Typisierung & Layer
    node_type canonical_node_type NOT NULL,
    layer     architecture_layer  NOT NULL,
    name      TEXT NOT NULL,
    description TEXT,

    -- ltree-Hierarchie (§2.1: GiST-Index, Teilbaum via hierarchy_path <@ ...)
    hierarchy_path ltree,

    -- Status & Quality Seal
    status   lifecycle_state    NOT NULL DEFAULT 'PLAN',
    lx_state quality_seal_state NOT NULL DEFAULT 'DRAFT',

    -- LeanIX-Parität (§2.4): alle typ-spezifischen Felder als JSONB-Properties,
    -- category (u.a. 'aiModel' bei ITComponent), na_fields, Meilensteine, Completion
    properties      JSONB NOT NULL DEFAULT '{}'::jsonb,
    category        TEXT,
    na_fields       TEXT[] NOT NULL DEFAULT '{}',
    lx_milestones   JSONB NOT NULL DEFAULT '[]'::jsonb,
    completion_score NUMERIC(5,2) NOT NULL DEFAULT 0,

    -- Revisionierung / Optimistic Concurrency (§2.1)
    rev         INTEGER NOT NULL DEFAULT 1,
    created_by  UUID,
    updated_by  UUID,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at  TIMESTAMPTZ,

    -- 4-Schichten-Security, Schicht 3: Objekt-ACLs (NULL = offen auf Workspace-Ebene)
    permitted_read_acl  UUID[],
    permitted_write_acl UUID[],

    -- §6.4: Fast-Path 4-Säulen-Ownership (Sub-Millisekunden-Filter)
    business_owner_id UUID,
    data_owner_id     UUID,
    it_owner_id       UUID,
    ai_owner_id       UUID,
    ownership_governance JSONB NOT NULL DEFAULT '{
        "BUSINESS_OWNER": {"state": "PENDING", "signed_at": null, "inherited_from": null},
        "DATA_OWNER":     {"state": "PENDING", "signed_at": null, "inherited_from": null},
        "IT_OWNER":       {"state": "PENDING", "signed_at": null, "inherited_from": null},
        "AI_OWNER":       {"state": "NOT_APPLICABLE", "signed_at": null, "inherited_from": null}
    }'::jsonb,

    PRIMARY KEY (workspace_id, id)
) PARTITION BY HASH (workspace_id);

DO $$
BEGIN
    FOR i IN 0..15 LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS architecture_nodes_p%s PARTITION OF architecture_nodes FOR VALUES WITH (MODULUS 16, REMAINDER %s);',
            i, i
        );
    END LOOP;
END $$;

-- Layer/Typ-Konsistenz (§6.4 Z.602, inkl. Objective = 23. Typ)
ALTER TABLE architecture_nodes DROP CONSTRAINT IF EXISTS chk_layer_type_consistency;
ALTER TABLE architecture_nodes ADD CONSTRAINT chk_layer_type_consistency CHECK (
    (layer = 'LAYER_0_INFRA' AND node_type = 'RunEnvironment') OR
    (layer = 'LAYER_1_EAM' AND node_type IN (
        'Objective', 'Application', 'ITComponent', 'Interface', 'BusinessCapability', 'Process',
        'TechnicalStack', 'Provider', 'DataObject', 'ITArchitecture', 'UserGroup', 'Project'
    )) OR
    (layer = 'LAYER_2_EXECUTION' AND node_type IN (
        'idee', 'attribut', 'konzept', 'design', 'prozess',
        'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test'
    ))
);

-- =====================================================================================
-- 4. `architecture_edges` (Kanten/Beziehungen, LeanIX rel*-Relationen in `properties`)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS architecture_edges (
    id           UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,

    source_id   UUID NOT NULL,
    target_id   UUID NOT NULL,
    source_type canonical_node_type,
    target_type canonical_node_type,

    edge_type  TEXT NOT NULL,            -- z.B. 'relApplicationToIdee', 'relToProvider'
    properties JSONB NOT NULL DEFAULT '{}'::jsonb,
    rev        INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ,

    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_edge UNIQUE (workspace_id, source_id, target_id, edge_type)
) PARTITION BY HASH (workspace_id);

DO $$
BEGIN
    FOR i IN 0..15 LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS architecture_edges_p%s PARTITION OF architecture_edges FOR VALUES WITH (MODULUS 16, REMAINDER %s);',
            i, i
        );
    END LOOP;
END $$;

-- =====================================================================================
-- 5. `node_subscriptions` (RACI-Subskriptionsliste, §6.3)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS node_subscriptions (
    id           UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id      UUID NOT NULL,
    user_id      UUID NOT NULL,

    raci_role          raci_role_type NOT NULL,
    custom_role_detail TEXT,          -- z.B. 'BUSINESS_OWNER' (Trigger-Sync aus Ownership)

    notify_on_change BOOLEAN NOT NULL DEFAULT TRUE,
    created_by  UUID,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_subscription UNIQUE (workspace_id, node_id, user_id, raci_role),
    CONSTRAINT fk_subscription_node FOREIGN KEY (workspace_id, node_id)
        REFERENCES architecture_nodes(workspace_id, id) ON DELETE CASCADE
) PARTITION BY HASH (workspace_id);

DO $$
BEGIN
    FOR i IN 0..15 LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS node_subscriptions_p%s PARTITION OF node_subscriptions FOR VALUES WITH (MODULUS 16, REMAINDER %s);',
            i, i
        );
    END LOOP;
END $$;

-- =====================================================================================
-- 6. `architecture_node_revisions` (Audit-Historie, partitioniert, RFC-6902 JSON-Patch)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS architecture_node_revisions (
    id           UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id      UUID NOT NULL,

    rev         INTEGER NOT NULL,        -- rev des Knotens NACH der Änderung
    change_type TEXT NOT NULL,           -- 'INSERT' | 'UPDATE' | 'DELETE'
    patch       JSONB,                   -- RFC-6902-Diff zum Vorzustand
    snapshot    JSONB,                   -- Vollständiges Bild nach der Änderung (Time-Travel)
    changed_by  UUID,
    changed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (workspace_id, id)
) PARTITION BY HASH (workspace_id);

DO $$
BEGIN
    FOR i IN 0..15 LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS architecture_node_revisions_p%s PARTITION OF architecture_node_revisions FOR VALUES WITH (MODULUS 16, REMAINDER %s);',
            i, i
        );
    END LOOP;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_node_rev ON architecture_node_revisions (workspace_id, node_id, rev);

-- =====================================================================================
-- 7. REVISIONS-TRIGGER (§2.1: jede Änderung inkrementiert rev + schreibt Audit-Row)
-- =====================================================================================

--    rev-Inkrement in separatem BEFORE-Trigger (Zuweisung an NEW wirkt im AFTER nicht
--    auf die gespeicherte Zeile); Audit-Insert im AFTER-Teil.
CREATE OR REPLACE FUNCTION trg_fn_node_bump_rev() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.rev := OLD.rev + 1;
    NEW.updated_at := NOW();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_node_bump_rev ON architecture_nodes;
CREATE TRIGGER trg_node_bump_rev
BEFORE UPDATE ON architecture_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_node_bump_rev();

CREATE OR REPLACE FUNCTION trg_fn_node_revision() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        INSERT INTO architecture_node_revisions (workspace_id, node_id, rev, change_type, patch, snapshot, changed_by)
        VALUES (NEW.workspace_id, NEW.id, NEW.rev, 'UPDATE', NULL, to_jsonb(NEW), NEW.updated_by);
    ELSIF TG_OP = 'INSERT' THEN
        INSERT INTO architecture_node_revisions (workspace_id, node_id, rev, change_type, patch, snapshot, changed_by)
        VALUES (NEW.workspace_id, NEW.id, NEW.rev, 'INSERT', NULL, to_jsonb(NEW), NEW.created_by);
    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO architecture_node_revisions (workspace_id, node_id, rev, change_type, patch, snapshot, changed_by)
        VALUES (OLD.workspace_id, OLD.id, OLD.rev + 1, 'DELETE', NULL, to_jsonb(OLD), OLD.updated_by);
        RETURN OLD;
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$;

DROP TRIGGER IF EXISTS trg_node_audit ON architecture_nodes;
CREATE TRIGGER trg_node_audit
AFTER INSERT OR UPDATE OR DELETE ON architecture_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_node_revision();

-- =====================================================================================
-- 8. LIFECYCLE-TRIGGER (§2.2: 4 Klassen, Klasse D setzt Application ACTIVE /
--    ITArchitecture BOARD_VERIFIED, wenn idee -> DEPLOYED_PRODUCTION)
-- =====================================================================================

CREATE OR REPLACE FUNCTION trg_fn_enforce_lifecycle_rules() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_allowed lifecycle_state[];
    v_class   CHAR;
BEGIN
    -- Klassen-Zuordnung gemäß §2.2
    IF NEW.node_type IN ('RunEnvironment','Application','ITComponent','Interface','TechnicalStack','Provider','DataObject') THEN
        v_allowed := ARRAY['PLAN','PHASE_IN','ACTIVE','PHASE_OUT','END_OF_LIFE']::lifecycle_state[];
        v_class := 'A';
    ELSIF NEW.node_type IN ('Objective','BusinessCapability','Process','UserGroup') THEN
        v_allowed := ARRAY['PLAN','ACTIVE','PHASE_OUT','END_OF_LIFE']::lifecycle_state[];
        v_class := 'B';
    ELSIF NEW.node_type IN ('ITArchitecture','Project') THEN
        v_allowed := ARRAY['BOARD_DRAFT','BOARD_PRESENTATION','BOARD_APPROVED',
                           'BOARD_APPROVED_WITH_CONDITIONS','BOARD_REJECTED',
                           'BOARD_IMPLEMENTED','BOARD_VERIFIED']::lifecycle_state[];
        v_class := 'C';
    ELSE
        v_allowed := ARRAY['PLAN','AI_GENERATING','AI_REFINED','ET_VALIDATED',
                           'TEST_PASSED','TEST_FAILED','DEPLOYED_PRODUCTION']::lifecycle_state[];
        v_class := 'D';
    END IF;

    -- Übergänge nur innerhalb der Klasse zulässig
    IF NOT (NEW.status = ANY(v_allowed)) THEN
        RAISE EXCEPTION 'Lifecycle-Klasse %: Status % ist für Knotentyp % nicht zulässig.',
            v_class, NEW.status, NEW.node_type USING ERRCODE = '23514';
    END IF;

    -- Klasse D Closed Loop: idee -> DEPLOYED_PRODUCTION propagiert nach Ebene 1
    IF TG_OP = 'UPDATE' AND v_class = 'D' AND NEW.node_type = 'idee'
       AND NEW.status = 'DEPLOYED_PRODUCTION' AND OLD.status IS DISTINCT FROM 'DEPLOYED_PRODUCTION' THEN
        -- Verknüpfte Application: relApplicationToIdee (target = diese idee)
        UPDATE architecture_nodes a
           SET status = 'ACTIVE', updated_at = NOW()
          FROM architecture_edges e
         WHERE e.workspace_id = NEW.workspace_id
           AND e.target_id = NEW.id
           AND e.edge_type = 'relApplicationToIdee'
           AND a.workspace_id = e.workspace_id
           AND a.id = e.source_id
           AND a.node_type = 'Application'
           AND a.status IN ('PLAN','PHASE_IN','ACTIVE','PHASE_OUT','END_OF_LIFE');
        -- Verknüpfte ITArchitecture: relITArchitectureToIdee
        UPDATE architecture_nodes a
           SET status = 'BOARD_VERIFIED', updated_at = NOW()
          FROM architecture_edges e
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
$$;

DROP TRIGGER IF EXISTS trg_enforce_lifecycle_rules ON architecture_nodes;
CREATE TRIGGER trg_enforce_lifecycle_rules
BEFORE INSERT OR UPDATE OF status ON architecture_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_enforce_lifecycle_rules();

-- =====================================================================================
-- 9. INDICES (B-Tree, GIN, GiST für ltree; §2.1 + §6.4 Z.615)
-- =====================================================================================

CREATE INDEX IF NOT EXISTS idx_nodes_ws_type    ON architecture_nodes (workspace_id, node_type, status);
CREATE INDEX IF NOT EXISTS idx_nodes_ws_name     ON architecture_nodes (workspace_id, lower(name));
CREATE INDEX IF NOT EXISTS idx_nodes_path_gist   ON architecture_nodes USING GiST (hierarchy_path);
CREATE INDEX IF NOT EXISTS idx_nodes_path_btree  ON architecture_nodes (hierarchy_path);
CREATE INDEX IF NOT EXISTS idx_nodes_props_gin   ON architecture_nodes USING GIN (properties jsonb_path_ops);
CREATE INDEX IF NOT EXISTS idx_nodes_ws_business_owner ON architecture_nodes (workspace_id, business_owner_id) WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ws_data_owner     ON architecture_nodes (workspace_id, data_owner_id)     WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ws_it_owner       ON architecture_nodes (workspace_id, it_owner_id)       WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ws_ai_owner       ON architecture_nodes (workspace_id, ai_owner_id)       WHERE status = 'ACTIVE';
CREATE INDEX IF NOT EXISTS idx_nodes_ownership_gov_gin ON architecture_nodes USING GIN (ownership_governance jsonb_path_ops);

CREATE INDEX IF NOT EXISTS idx_edges_source ON architecture_edges (workspace_id, source_id);
CREATE INDEX IF NOT EXISTS idx_edges_target ON architecture_edges (workspace_id, target_id);
CREATE INDEX IF NOT EXISTS idx_edges_type   ON architecture_edges (workspace_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edges_props_gin ON architecture_edges USING GIN (properties jsonb_path_ops);

CREATE INDEX IF NOT EXISTS idx_subs_node ON node_subscriptions (workspace_id, node_id, raci_role);
CREATE INDEX IF NOT EXISTS idx_subs_user ON node_subscriptions (workspace_id, user_id);

CREATE INDEX IF NOT EXISTS idx_revs_node ON architecture_node_revisions (workspace_id, node_id, rev DESC);

-- =====================================================================================
-- 10. §6.4 — RELATIONALE GOVERNANCE-TABELLE: node_ownership_assignments
-- =====================================================================================

CREATE TABLE IF NOT EXISTS node_ownership_assignments (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id UUID NOT NULL,

    pillar ownership_pillar_type NOT NULL,
    owner_user_id UUID NOT NULL,
    deputy_user_id UUID,                     -- Stellvertreter bei Abwesenheit / Eskalation
    owning_user_group_id UUID,               -- Optional: Verweis auf UserGroup-Knoten

    -- Vererbungs-Logik (Ebene-2-Knoten erben initial die 4 Owner der Ebene-1-Application)
    is_inherited BOOLEAN NOT NULL DEFAULT FALSE,
    inherited_from_node_id UUID,

    -- Formeller Sign-Off & Rezertifizierungs-Zyklus
    signoff_state owner_signoff_state NOT NULL DEFAULT 'PENDING',
    signoff_timestamp TIMESTAMPTZ,
    signoff_comment TEXT,
    valid_until TIMESTAMPTZ,                 -- jährliche KRITIS / DSGVO / AI-Act Rezertifizierung

    assigned_by_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_node_pillar_per_workspace UNIQUE (workspace_id, node_id, pillar),
    CONSTRAINT fk_ownership_node FOREIGN KEY (workspace_id, node_id)
        REFERENCES architecture_nodes(workspace_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_ownership_user_group FOREIGN KEY (workspace_id, owning_user_group_id)
        REFERENCES architecture_nodes(workspace_id, id) ON DELETE SET NULL
) PARTITION BY HASH (workspace_id);

DO $$
BEGIN
    FOR i IN 0..15 LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS node_ownership_assignments_p%s PARTITION OF node_ownership_assignments FOR VALUES WITH (MODULUS 16, REMAINDER %s);',
            i, i
        );
    END LOOP;
END $$;

CREATE INDEX IF NOT EXISTS idx_ownership_user_lookup   ON node_ownership_assignments (workspace_id, owner_user_id, pillar, signoff_state);
CREATE INDEX IF NOT EXISTS idx_ownership_deputy_lookup ON node_ownership_assignments (workspace_id, deputy_user_id, pillar);

-- =====================================================================================
-- 11. §6.4 — TRIGGER 1: SYNC Ownership <-> Fast-Path-Spalten + RACI-ACCOUNTABLE
-- =====================================================================================

CREATE OR REPLACE FUNCTION trg_fn_sync_ownership_to_node_and_raci()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_gov_patch JSONB;
BEGIN
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        v_gov_patch := jsonb_build_object(
            'state', NEW.signoff_state::text,
            'signed_at', NEW.signoff_timestamp,
            'inherited_from', NEW.inherited_from_node_id
        );

        UPDATE architecture_nodes
        SET business_owner_id = CASE WHEN NEW.pillar = 'BUSINESS_OWNER' THEN NEW.owner_user_id ELSE business_owner_id END,
            data_owner_id     = CASE WHEN NEW.pillar = 'DATA_OWNER'     THEN NEW.owner_user_id ELSE data_owner_id END,
            it_owner_id       = CASE WHEN NEW.pillar = 'IT_OWNER'       THEN NEW.owner_user_id ELSE it_owner_id END,
            ai_owner_id       = CASE WHEN NEW.pillar = 'AI_OWNER'       THEN NEW.owner_user_id ELSE ai_owner_id END,
            ownership_governance = jsonb_set(
                coalesce(ownership_governance, '{}'::jsonb),
                ARRAY[NEW.pillar::text],
                v_gov_patch,
                true
            ),
            updated_at = NOW()
        WHERE workspace_id = NEW.workspace_id AND id = NEW.node_id;

        INSERT INTO node_subscriptions (workspace_id, node_id, user_id, raci_role, custom_role_detail)
        VALUES (NEW.workspace_id, NEW.node_id, NEW.owner_user_id, 'ACCOUNTABLE', NEW.pillar::text)
        ON CONFLICT (workspace_id, node_id, user_id, raci_role)
        DO UPDATE SET custom_role_detail = EXCLUDED.custom_role_detail;

        RETURN NEW;

    ELSIF TG_OP = 'DELETE' THEN
        UPDATE architecture_nodes
        SET business_owner_id = CASE WHEN OLD.pillar = 'BUSINESS_OWNER' THEN NULL ELSE business_owner_id END,
            data_owner_id     = CASE WHEN OLD.pillar = 'DATA_OWNER'     THEN NULL ELSE data_owner_id END,
            it_owner_id       = CASE WHEN OLD.pillar = 'IT_OWNER'       THEN NULL ELSE it_owner_id END,
            ai_owner_id       = CASE WHEN OLD.pillar = 'AI_OWNER'       THEN NULL ELSE ai_owner_id END,
            ownership_governance = jsonb_set(
                coalesce(ownership_governance, '{}'::jsonb),
                ARRAY[OLD.pillar::text, 'state'],
                '"PENDING"'::jsonb,
                true
            ),
            -- Pflicht-Owner gelöscht, während das Quality Seal APPROVED war -> Seal bricht!
            lx_state = CASE WHEN lx_state = 'APPROVED' THEN 'BROKEN'::quality_seal_state ELSE lx_state END,
            updated_at = NOW()
        WHERE workspace_id = OLD.workspace_id AND id = OLD.node_id;

        DELETE FROM node_subscriptions
        WHERE workspace_id = OLD.workspace_id
          AND node_id = OLD.node_id
          AND user_id = OLD.owner_user_id
          AND raci_role = 'ACCOUNTABLE'
          AND custom_role_detail = OLD.pillar::text;

        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_ownership_assignments ON node_ownership_assignments;
CREATE TRIGGER trg_sync_ownership_assignments
AFTER INSERT OR UPDATE OR DELETE ON node_ownership_assignments
FOR EACH ROW EXECUTE FUNCTION trg_fn_sync_ownership_to_node_and_raci();

-- =====================================================================================
-- 12. §6.4 — TRIGGER 2: QUALITY-SEAL-GATE (Pflicht-Owner vor lx_state='APPROVED')
-- =====================================================================================

CREATE OR REPLACE FUNCTION trg_fn_enforce_mandatory_owners_for_quality_seal()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_requires_ai_owner BOOLEAN := FALSE;
    v_requires_data_owner BOOLEAN := FALSE;
BEGIN
    -- KI-Governance (EU AI Act / Ebene-2-Kopplung)
    v_requires_ai_owner := (
        NEW.category = 'aiModel'
        OR COALESCE(NEW.properties #>> '{aiGovernance,lxAiUsage}', 'none') IN ('embeddedAi', 'coreAiSystem')
        OR NEW.layer = 'LAYER_2_EXECUTION'
        OR EXISTS (
            SELECT 1 FROM architecture_edges e
            WHERE e.workspace_id = NEW.workspace_id
              AND e.source_id = NEW.id
              AND e.target_type = 'idee'
        )
    );

    -- Dedizierter Data Owner erforderlich?
    v_requires_data_owner := (
        NEW.node_type = 'DataObject'
        OR COALESCE(NEW.properties #>> '{gdprAndCompliance,personalDataProcessing}', 'no') = 'yes'
        OR COALESCE(NEW.properties #>> '{gdprAndCompliance,sarbanesOxleyAct}', 'nonSox') = 'soxRelevant'
        OR COALESCE(NEW.properties #>> '{gdprAndCompliance,GoodDistributionPractice}', 'nonGdp') = 'gdpRelevant'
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
$$;

DROP TRIGGER IF EXISTS trg_validate_owners_before_seal_approval ON architecture_nodes;
CREATE TRIGGER trg_validate_owners_before_seal_approval
BEFORE INSERT OR UPDATE OF lx_state, properties, category, business_owner_id, data_owner_id, it_owner_id, ai_owner_id
ON architecture_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_enforce_mandatory_owners_for_quality_seal();

-- =====================================================================================
-- 13. ROW-LEVEL SECURITY (§2.4 Schicht 1: Mandantentrennung im DB-Kernel +
--     §6.4 Ownership-/RACI-eingebettete UPDATE-Policy)
-- =====================================================================================

ALTER TABLE architecture_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE architecture_edges ENABLE ROW LEVEL SECURITY;
ALTER TABLE node_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE node_ownership_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE architecture_node_revisions ENABLE ROW LEVEL SECURITY;

-- SELECT: Workspace-Isolation + Read-ACL
DROP POLICY IF EXISTS pol_nodes_tenant_read ON architecture_nodes;
CREATE POLICY pol_nodes_tenant_read ON architecture_nodes
    FOR SELECT
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
        AND (
            permitted_read_acl IS NULL
            OR permitted_read_acl && string_to_array(current_setting('app.current_user_acl_groups', true), ',')::uuid[]
        )
    );

-- INSERT: nur im gesetzten Workspace
DROP POLICY IF EXISTS pol_nodes_tenant_insert ON architecture_nodes;
CREATE POLICY pol_nodes_tenant_insert ON architecture_nodes
    FOR INSERT
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
    );

-- UPDATE (§6.4 Z.817): Tenant + (Admin-Rolle ODER (Write-ACL + (Rolle ODER 4-Owner ODER RACI R/A)))
DROP POLICY IF EXISTS pol_nodes_tenant_and_acl_write ON architecture_nodes;
CREATE POLICY pol_nodes_tenant_and_acl_write ON architecture_nodes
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
                        SELECT 1 FROM node_subscriptions ns
                        WHERE ns.workspace_id = architecture_nodes.workspace_id
                          AND ns.node_id = architecture_nodes.id
                          AND ns.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                          AND ns.raci_role IN ('RESPONSIBLE', 'ACCOUNTABLE')
                    )
                )
            )
        )
    );

-- DELETE: nur Admins
DROP POLICY IF EXISTS pol_nodes_tenant_delete ON architecture_nodes;
CREATE POLICY pol_nodes_tenant_delete ON architecture_nodes
    FOR DELETE
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
        AND current_setting('app.current_user_role', true) IN ('org_super_admin', 'chief_architect')
    );

-- Nebentabellen: strikte Workspace-Isolation
DROP POLICY IF EXISTS pol_edges_tenant ON architecture_edges;
CREATE POLICY pol_edges_tenant ON architecture_edges
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

DROP POLICY IF EXISTS pol_subs_tenant ON node_subscriptions;
CREATE POLICY pol_subs_tenant ON node_subscriptions
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

DROP POLICY IF EXISTS pol_ownership_tenant ON node_ownership_assignments;
CREATE POLICY pol_ownership_tenant ON node_ownership_assignments
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

DROP POLICY IF EXISTS pol_revs_tenant ON architecture_node_revisions;
CREATE POLICY pol_revs_tenant ON architecture_node_revisions
    FOR ALL
    USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid)
    WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid);

-- App-User mit BYPASSRLS-Recht (Pool verbindet als DB-Owner; Backend setzt GUCs und
-- nutzt später dedizierte Nicht-Owner-Rolle — für Sprint 1.1 dokumentiert):
COMMENT ON SCHEMA julyve_enterprise IS 'Julyve V005 Rev2 Unified Graph (EAM Sprint 1.1) — konzept_julyve_005.md §2.1/§2.2/§6.4';
