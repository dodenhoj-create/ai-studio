# Julyve v006 — Dokument 01: EAM-Datenmodell

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [01_eam_datenmodell.md ← Sie befinden sich hier] · 00_zielbild · 02_ui_konzept · 03_ki_entwicklung · 04_multi_tenant · 05_bezahllmodell · 06_technologie_stack · 07_roadmap · 99_argon_review
**Querverweise:** Tenant-Aufteilung der Schemata siehe `04_multi_tenant.md § 3` · Deployment/Pooling-Kontext siehe `06_technologie_stack.md`

---

## 1. Unified PostgreSQL 17 Graph Schema

**Single Source of Truth:** JSON-Flat-Files sind vollständig abgeschafft. Alle **23 Knoten-Typen** über Ebene 0, 1 und 2 leben in der Tabelle `architecture_nodes` sowie der Kantentabelle `architecture_edges`. Vollständige Historisierung: Jede Änderung inkrementiert `rev` (Optimistic Concurrency Control) und schreibt einen RFC-6902-JSON-Diff-Patch in die Audit-Tabelle `architecture_node_revisions`.

### 1.1 Die 23 kanonischen Typen

- **EBENE 0 — INFRASTRUCTURE & FINOPS LAYER (1 Typ):** `RunEnvironment` — Azure, AWS, GCP, On-Premises (OEDIV), Local Docker.
- **EBENE 1 — EAM INVENTORY & GOVERNANCE LAYER (12 Typen, 100 % AHD-LeanIX-paritätisch):** `Objective`, `ITArchitecture`, `BusinessCapability`, `Process`, `UserGroup`, `Project`, `Application`, `Interface`, `DataObject`, `ITComponent`, `Provider`, `TechnicalStack` (UI-Alias: *Tech Category*).
- **EBENE 2 — TOGAF KI-ENTWICKLUNGS- & TRANSFORMATIONS-LAYER (10 Typen):** `idee`, `attribut`, `konzept`, `design`, `prozess` *(Micro-Workflow)*, `entscheidungstabelle`, `datenmodell`, `modul`, `code`, `test`.

Der 23. Typ **`Objective`** (12. EAM-Typ) wurde aus der Live-Analyse der AHD-Sandbox ergänzt (z. B. *„Cloud-First 2027"*, *„Ablösung Legacy-WWS"*), um 100 %ige Parität mit dem AHD-Inventory zu garantieren. Mapping zu LeanIX: `Tech Category` → `TechnicalStack`, `IT-Architecture` → `ITArchitecture`.

```sql
-- Layer-Type-Consistency als DB-Constraint:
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
```

### 1.2 Sub-Millisekunden-Hierarchien via `ltree`

Sowohl Business-Capability-Hierarchien (`L1.L2.L3.L4`), Applikations-Hierarchien als auch der 10-stufige TOGAF-Objektbaum in Ebene 2 nutzen die PostgreSQL-Extension `ltree` (`hierarchy_path`). Ein Abruf des gesamten Teilbaums einer `idee` (inkl. 150 Kind-Objekten) erfolgt über `WHERE hierarchy_path <@ 'root.ws_ahd.idee_uuid'` mit GiST-Index in **< 1,5 ms** ohne rekursive CTE.

### 1.3 Vollständige LeanIX-Feldparität

Vollständige Unterstützung aller AHD/GEHE-Produktionsfelder inkl.:

- **DSGVO/VVT (Art. 30)**: `gdprAndCompliance`-Block (`PurposeOfDataProcessing`, `LegalBasis`, `TOMs`, `dataRetentionAndDeletion`, `GDP`, `SOX`)
- **KRITIS**: `kritis`-Flags, § 8a-BSIG-Register-Export
- **SOX, Pharma-GDP**: `sarbanesOxleyAct`, `GoodDistributionPractice`
- **RTO/RPO**, **Obsoleszenz-Risiko-Rollup** (aus `ITComponent`), **CMDB/Helix-Hardware-Felder** (`ipaddresses`, `ram`, `cpuCores`, `hostname`)
- **EU-AI-Act-Taxonomie**: `lxAiUsage`, `lxAiRisk`, `lxAiType`, `lxAiTaxonomyDescription`
- **`na_fields`** (Not-Applicable-Fields bei der `completion_score`-Berechnung) und **`lx_milestones`**
- **Quality Seal** (`quality_seal_state`: `APPROVED` / `DRAFT` / `BROKEN` / `REJECTED`)

---

## 2. Die 4 Schichten des Security-Modells (Defense in Depth)

| Schicht | Mechanismus | Detail |
|---|---|---|
| 1 | PostgreSQL Row-Level Security (RLS) mit `FORCE` | Mandantentrennung im DB-Kernel — siehe § 4 |
| 2 | RBAC mit **8 kanonischen Rollen** in **2-stufigem Modell** | — siehe § 3 |
| 3 | Objekt-ACLs: `permitted_read_acl` / `permitted_write_acl` (UUID-Arrays + GIN-Index) | — |
| 4 | RACI- & Ownership-Governance (`node_subscriptions`, `node_ownership_assignments`) | — siehe § 5 |

Schicht 2 ist in v006 explizit **zweistufig** (Argon-Fix 1): `workspace_privilege` (Plattform-Admin: `owner`/`admin`/`member`/`billing_only`/`service_account`) in `workspace_memberships` ist **getrennt** von der fachlichen `eam_role` (die 8 kanonischen Rollen). Definitive Definition: `04_multi_tenant.md § 2.2`.

## 3. 8 RBAC-Rollen, 2-stufiges Modell (Argon-Fix 1)

**Fix begründet:** Das Multi-Tenant-Dokument v3 hatte alles auf 3 Rollen (`admin`/`member`/`viewer`) reduziert und damit `chief_architect` (Board-Gate), `security_compliance_officer` (Journey-4-Auditorin Sabine W.!) und `finops_controller` zerstört — plus einen SoD-Verstoß: Admin wäre gleich `org_super_admin` mit Schema-Drop- und Billing-Rechten gewesen.

v006 behält die **8 kanonischen RBAC-Rollen** unverändert bei:

| Rolle | Fachliche Zuständigkeit |
|---|---|
| `org_super_admin` | Workspace-/Schema-Administration, User-Management |
| `chief_architect` | Board-Entscheidungen (`BOARD_APPROVED` setzen) — **ohne** Schema-/Billing-Rechte (SoD nach IDW PS 330!) |
| `domain_architect` | Objektpflege in der Domäne |
| `security_compliance_officer` | GRC-Audits, Region-Allowlist-Sign-Off (DSGVO, `04_multi_tenant.md § 6`) |
| `finops_controller` | TCO-, Budget- und Credit-Sicht |
| `lead_developer` | Ebene-2-Entwicklung, Umsetzung freigegebener ADRs |
| `application_owner` | Einzelne Applications |
| `stakeholder_viewer` | Lesen + Sign-Off — **nicht** `viewer` genannt (Konsistenz) |

Das Invite-UX bleibt simpel: Im Standard-Invite wählt man *Admin / Architect / Developer / Owner / Viewer*, dahinter wird beides korrekt gemappt. Die 4-Säulen-Ownership (`business_owner_id`, `data_owner_id`, `it_owner_id`, `ai_owner_id`) ist unabhängig davon auf Objektebene verankert.

## 4. RLS & Request-Kontext

### 4.1 `workspace_id` bleibt in allen Tabellen und Policies (Argon-Fix 2)

Das Multi-Tenant-Dokument v3 hatte den `workspace_id`-Filter aus den RLS-Policies streichen wollen („pro Schema nur 1 Workspace"). **v006 behält ihn als Defense-in-Depth bei.** Begründung: Bei einem verirrten `search_path` (falsches Tenant-Schema) schützt RLS sonst **nichts** — der angreifende User ist z. B. in seinem eigenen Workspace `org_super_admin`, aber die Policy des fremden Schemas hätte keinen Mandanten-Check mehr. Mit `workspace_id == current_setting('app.current_workspace_id')` bleibt der Schutz im DB-Kernel bestehen, auch wenn Schema-Isolation versagt.

Beispiel-Policy (Tenant + ACL + Owner-Write, v005 § 6.4):

```sql
CREATE POLICY pol_nodes_tenant_and_acl_write ON architecture_nodes
    FOR UPDATE
    USING (
        workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid
        AND (
            current_setting('app.current_user_role', true) IN ('org_super_admin', 'chief_architect')
            OR ( … ACL / 4-Owner-Fast-Path / RACI-Responsible-Checks … )
        )
    );
```

### 4.2 `init_request_context()` mit `SET LOCAL` überall (Argon-Fix 5)

**Fix begründet:** `SET search_path` ohne `LOCAL` ist ein Session-Level-Befehl — unter PgBouncer im `transaction`-Modus wird die physische Verbindung nach `COMMIT` an den Pool zurückgegeben und der Context von Request A kann zum Kontext von Request B werden → **Cross-Tenant-Leseweg**. v006 setzt **alles** — `search_path` *und* alle RLS-Variablen — transaktionslokal:

```sql
-- Wird in FastAPI zu Beginn jeder DB-Transaktion als erstes Statement gerufen:
SELECT julyve_enterprise.init_request_context(
    p_schema_name  => 'julyve_ws_a1b2c3d4',
    p_workspace_id => '11111111-1111-1111-1111-111111111111',
    p_user_id      => '…',
    p_eam_role     => 'domain_architect',
    p_is_agent     => true        -- true bei Zugriff via PAT / MCP (Zero-Trust Gate)!
);
-- Innerhalb der Funktion: set_config(..., is_local => true) fuer ALLE Parameter,
-- inklusive search_path. Bei COMMIT/ROLLBACK setzt PostgreSQL alles zurueck.
```

Details zum FastAPI-Wrapper und zu PgBouncer-Parametern: `06_technologie_stack.md § 2` und `04_multi_tenant.md § 7`.

## 5. Polymorpher 4-Klassen-Lifecycle

Der Trigger `trg_enforce_lifecycle_rules` erzwingt vier semantisch präzise Lifecycle-Klassen:

| Klasse | Typen | Phasen |
|---|---|---|
| **A — Temporal Asset** (Datums-Meilensteine) | `RunEnvironment`, `Application`, `ITComponent`, `Interface`, `TechnicalStack`, `Provider`, `DataObject` | `PLAN` → `PHASE_IN` → `ACTIVE` → `PHASE_OUT` → `END_OF_LIFE` |
| **B — Structural & Capability** | `Objective`, `BusinessCapability`, `Process`, `UserGroup` | `PLAN` → `ACTIVE` → `PHASE_OUT` → `END_OF_LIFE` |
| **C — Governance & Stage-Gate** | `ITArchitecture`, `Project` | `BOARD_DRAFT` → `BOARD_PRESENTATION` → `BOARD_APPROVED` / `BOARD_APPROVED_WITH_CONDITIONS` / `BOARD_REJECTED` → `BOARD_IMPLEMENTED` → `BOARD_VERIFIED` |
| **D — TOGAF Engineering State Machine** | 10 Ebene-2-Typen | `PLAN` → `AI_GENERATING` → `AI_REFINED` → `ET_VALIDATED` → `TEST_PASSED` / `TEST_FAILED` → `DEPLOYED_PRODUCTION` |

Springt `idee` auf `DEPLOYED_PRODUCTION`, setzt der Closed-Loop-Trigger automatisch die verknüpfte `Application` in Ebene 1 auf `ACTIVE` und das `ITArchitecture`-Objekt auf `BOARD_VERIFIED`.

## 6. Das 4-Säulen-Ownership-Modell

### 6.1 Warum 4 Owner statt LeanIX-Subscriptions

SAP LeanIX kennt nur generische Subscriptions (`Responsible`, `Observer`) — ein Sammelbehälter ohne eindeutige Verantwortlichkeit. Für Wirtschaftsprüfer (IDW PS 330 / SOX / KRITIS) und den EU AI Act (Art. 26: Pflicht zur menschlichen Aufsicht) schafft Julyve **4 typisierte Owner-Säulen** als Single-Point-of-Accountability (SPoA), während die flexible RACI-Liste (`node_subscriptions`) erhalten bleibt.

### 6.2 Die 4 kanonischen Ownership-Rollen

| Säule | Kern-Verantwortung | Feld-Hoheit | Pflicht für Quality Seal `APPROVED` |
|---|---|---|---|
| **1. 👑 Business Owner (BO)** | Fachliche & wirtschaftliche Gesamtverantwortung (Business Case, OpEx/CapEx, `functionalSuitability`) | `description`, `BusinessCapability`/`Process`-Zuordnung, Budget, Abnahme `idee`/`konzept` (L2) | Pflicht bei `Objective`, `BusinessCapability`, `Process`, `Project`, `Application`, `idee` |
| **2. 🛡️ Data Owner (DO)** | Datenqualität, Klassifizierung, DSGVO-Verantwortung (VVT, DSFA, Löschkonzept) | `DataObject`-Relationen + CRUD-Matrix, `gdprAndCompliance`-Block, Abnahme `datenmodell` (L2) | Pflicht bei `DataObject` sowie bei jeder `Application`/jedem `Interface` mit `personalDataProcessing == 'yes'`, `gdpr`, `soxRelevant`, `gdpRelevant` |
| **3. ⚙️ IT Owner (IO)** | Technische Betriebs-, Architektur- & Sicherheits-Verantwortung (RTO/RPO, KRITIS, Patching, SBOM/CVE) | `RunEnvironment`, `ITComponent`, `TechnicalStack`, `Interface`-Technik, `obsolescenceAndRisk`, Abnahme `design`/`modul`/`code`/`test` (L2) | Pflicht bei `RunEnvironment`, `ITArchitecture`, `Application`, `Interface`, `ITComponent`, `TechnicalStack`, `Provider` + allen L2-Code-Artefakten |
| **4. 🤖 AI Owner (AO)** | KI-Governance, Modell-Risiko & EU-AI-Act-Verantwortung (`lxAiRisk`, Halluzination-Guardrails, Modell-Routing) | Block `aiGovernance`, Verknüpfung zu `ITComponent[category='aiModel']`, Abnahme ET-Guardrails (L2) | Pflicht sobald `lxAiUsage != 'none'` ODER `category == 'aiModel'` ODER ein aktives L2-KI-Projekt existiert |

**Conditional-Mandatory-Regel (kein Bürokratie-Overhead):** Bei klassischen Nicht-KI-Objekten (z. B. Netzwerk-Switch, rein CRUD-Datenbank mit `lxAiUsage == 'none'`) ist `AI_OWNER` `NOT_APPLICABLE` bzw. fällt auf den IT Owner zurück. Erst bei KI-Bezug wird AO zum harten Pflichtfeld.

### 6.3 Datenbank-Verankerung (Dual-Design)

**Fast-Path-Spalten** auf `architecture_nodes` (Sub-ms-Filter für die Inventory-Sidebar, kein 4-fach-JOIN über 220.000 Knoten):

```sql
ALTER TABLE architecture_nodes
    ADD COLUMN business_owner_id UUID,
    ADD COLUMN data_owner_id     UUID,
    ADD COLUMN it_owner_id       UUID,
    ADD COLUMN ai_owner_id       UUID,
    ADD COLUMN ownership_governance JSONB NOT NULL DEFAULT '{ … }'::jsonb;

CREATE INDEX idx_nodes_ws_business_owner ON architecture_nodes (workspace_id, business_owner_id) WHERE status = 'ACTIVE';
CREATE INDEX idx_nodes_ws_data_owner     ON architecture_nodes (workspace_id, data_owner_id)     WHERE status = 'ACTIVE';
CREATE INDEX idx_nodes_ws_it_owner       ON architecture_nodes (workspace_id, it_owner_id)       WHERE status = 'ACTIVE';
CREATE INDEX idx_nodes_ws_ai_owner       ON architecture_nodes (workspace_id, ai_owner_id)       WHERE status = 'ACTIVE';
CREATE INDEX idx_nodes_ownership_gov_gin ON architecture_nodes USING GIN (ownership_governance jsonb_path_ops);
```

**Governance-Tabelle** `node_ownership_assignments` (revisionssicher, mit Deputy, Vererbung, Sign-Off-Zyklus):

```sql
CREATE TABLE node_ownership_assignments (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    node_id UUID NOT NULL,
    pillar ownership_pillar_type NOT NULL,          -- ENUM: BUSINESS_OWNER | DATA_OWNER | IT_OWNER | AI_OWNER
    owner_user_id UUID NOT NULL,
    deputy_user_id UUID,                            -- Stellvertreter bei Abwesenheit/Eskalation (Handover-Dialog: 02_ui_konzept.md § 7)
    owning_user_group_id UUID,                      -- z.B. UserGroup AHD / GEHE
    is_inherited BOOLEAN NOT NULL DEFAULT FALSE,
    inherited_from_node_id UUID,                    -- z.B. Vererbung L1-Application -> L2-Baum
    signoff_state owner_signoff_state NOT NULL DEFAULT 'PENDING',  -- ENUM: PENDING|APPROVED|NEEDS_REVIEW|REJECTED|NOT_APPLICABLE
    signoff_timestamp TIMESTAMPTZ,
    signoff_comment TEXT,
    valid_until TIMESTAMPTZ,                        -- jaehrliche KRITIS/DSGVO/AI-Act-Rezertifizierung
    PRIMARY KEY (workspace_id, id),
    CONSTRAINT uq_node_pillar_per_workspace UNIQUE (workspace_id, node_id, pillar),
    CONSTRAINT fk_ownership_node FOREIGN KEY (workspace_id, node_id)
        REFERENCES architecture_nodes(workspace_id, id) ON DELETE CASCADE
) PARTITION BY HASH (workspace_id);                 -- 16 Partitionen
```

Der Trigger `trg_sync_ownership_assignments` hält beide Repräsentationen atomar synchron und schreibt jede Owner-Zuordnung als `ACCOUNTABLE`-Eintrag (`custom_role_detail` = Säule) in die RACI-Tabelle `node_subscriptions`.

**Quality-Seal-Gate** (`trg_validate_owners_before_seal_approval`): Ein Fact Sheet erreicht `APPROVED` nur dann, wenn alle für den Typ verpflichtenden Owner besetzt sind (siehe Spalte „Pflicht" oben; dynamische KI- und Data-Owner-Erkennung über `lxAiUsage`, `personalDataProcessing`, SOX/GDP-Flags und die L2-Kante `relITArchitectureToIdee`). Wird ein Pflicht-Owner nachträglich entfernt, bricht das Siegel gezielt für die betroffene Säule (`signoff_state = 'NEEDS_REVIEW'`) bzw. ganz (`lx_state = 'BROKEN'`).

### 6.4 RACI-Kopplung

Die 4 Owner sind die domänenspezifischen **`ACCOUNTABLE` (A)-Anker** im RACI-Modell; `RESPONSIBLE` (R) sind Bearbeiter, `CONSULTED`/`INFORMED` ergänzen. Im Architektur-Board greift das **4-Owner-Board-Gate**: Automatische Stakeholder-Ermittlung über den Graphen, Veto-Recht jeder Säule (Business: Business Case · Data: Datenschutz-Auflage als Condition → wird zu unveränderlichem `attribut`-Knoten in Ebene 2 · IT: Ziel-RunEnvironment/Stack · AI: Einsatz generativer KI + Pflicht-ETs), finaler Beschluss nur durch den `chief_architect`.

### 6.5 Drift-Eskalation an die Owner

Der Architecture Drift Detector (siehe `03_ki_entwicklung.md § 4`) eskaliert nach Betroffenheit: Tech-/Infra-Drift → `IT_OWNER.state = 'NEEDS_REVIEW'` · Daten-/PII-Drift (z. B. neue Spalte `iban` ohne VVT-Eintrag) → `DATA_OWNER.state = 'NEEDS_REVIEW'` · KI-Modell-/Logik-Drift → Deployment-Block + `AI_OWNER`-Alarm.

---

**Weiter:** `02_ui_konzept.md` — TopNav, Inventory (AG Grid), Dashboards, Reports, Diagrams, Command Palette und die Global Search Bar.
