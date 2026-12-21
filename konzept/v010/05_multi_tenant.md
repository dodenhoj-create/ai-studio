## Kapitel 04: Multi-Tenant-Architektur, Public Workspace, v010 Tier-Quotas, Zweistufiges RBAC & API-Keys

### 4.1 Gehärtetes Schema-pro-Tenant-Modell & Warm-Standby-Pool

- **Meta-Schema (`julyve_enterprise`):** Hält die globalen Tabellen `users` (Single Source of Truth in v010!), `workspaces`, `workspace_memberships`, `user_api_keys`, `workspace_credit_ledger`, `workspace_subscriptions` (neu in v010), `managed_app_deployments` (neu in v010) und `qa_test_runs`.
- **Tenant-Data-Schema (`julyve_ws_{uuid_short}`):** Hält pro Workspace die Tabellen `architecture_nodes`, `architecture_edges`, `architecture_node_revisions`, `node_ownership_assignments`, `node_subscriptions`, `kanban_tasks`, `task_touched_nodes`, `task_dependencies`, `chat_sessions`, `chat_messages`, `chat_attachments`, `surveys`, `todos`, `portals` und `user_dashboard_prefs` — **ohne** internes 16-fach-Hash-Partitioning, um Katalog-Bloat (`pg_class`) zu vermeiden.
- **Warm-Standby-Schema-Pool (`julyve_ws_pool_01` .. `10`):** Ein Hintergrund-Worker hält 10 fertig initialisierte Leerschemata bereit. Nach der E-Mail-Verifizierung eines neuen Workspace-Owners wird ein Pool-Schema via `ALTER SCHEMA julyve_ws_pool_XX RENAME TO julyve_ws_a1b2c3d4` in **$< 1\text{ ms}$** ohne Katalog-Lock zugewiesen.

### 4.2 Kanonisches v010 Tier-Enum & Quota-Schema (`julyve_enterprise.workspaces`)

Zur 100-%-Harmonisierung zwischen Plattform-Backend, Website V005, Kapitel 05 (`06_bezahlmodell.md`), Kapitel 17 (`18_objekt_workspace_binding.md` / `AD-v009-17-08`) und Kapitel 19 (`20_managed_run_hub_und_inhouse_edition.md`) gilt in v010 verbindlich folgendes Tier- und Quota-Modell:

```sql
-- Verbindliches v010 Tier-Enum (harmonisiert mit AD-v009-17-08 & AD-v010-01)
ALTER TABLE julyve_enterprise.workspaces
    DROP CONSTRAINT IF EXISTS chk_workspaces_tier,
    ADD CONSTRAINT chk_workspaces_tier CHECK (
        tier IN (
            'public',               -- Read-Only Vorlagen-Gallery ("Public Vorlagen")
            'internal',             -- Interne System- & Quarantäne-Workspaces (Legacy-Migration)
            'free',                 -- 0 €/Monat (begrenzte monatliche KI-Tokens, Sandbox)
            'starter',              -- 49 €/Monat (Solo + Code-Export, Add-on Seats)
            'team',                 -- 490 €/Monat (5 Editors, 25 Viewer, 1.000 Knoten, 2 Managed Run Apps)
            'business_cloud',       -- 4.900 €/Monat (25 Editors, Aktives EAM, 10 Managed Run Apps, BYOK)
            'enterprise_sovereign'  -- Auf Anfrage (Inhouse / Air-Gapped, unbegrenzt, JASL-Lizenz + Betrieb/SLA)
        )
    );

-- v010 Quota- & Feature-Flags direkt am Workspace (Override-fähig durch Add-ons / Rahmenvertrag)
ALTER TABLE julyve_enterprise.workspaces
    ADD COLUMN IF NOT EXISTS max_editors            INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS allow_unlimited_viewers BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS max_eam_nodes          INTEGER NOT NULL DEFAULT 25,
    ADD COLUMN IF NOT EXISTS max_managed_apps       INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS addon_managed_apps     INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS addon_editors          INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS monthly_credits_eur    NUMERIC(12,4) NOT NULL DEFAULT 20.0000,
    ADD COLUMN IF NOT EXISTS allow_code_export      BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS allow_byok             BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS allow_re_sandbox       BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS allow_enterprise_sso   BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS deployment_mode        VARCHAR(32) NOT NULL DEFAULT 'EU_CLOUD'
        CHECK (deployment_mode IN ('EU_CLOUD', 'BYOK_HYBRID', 'INHOUSE_AIRGAPPED'));
```

- **Effektive Laufzeit-Quotas:**
  - `effective_max_editors = max_editors + addon_editors` (`-1` = unbegrenzt in `enterprise_sovereign`).
  - `effective_max_managed_apps = max_managed_apps + addon_managed_apps` (`0` in `free`/`starter`, `2 + addon` in `team`, `10 + addon` in `business_cloud`, `-1` = unbegrenzt auf Kunden-Infrastruktur in `enterprise_sovereign`).
  - Migration bestehender v008/v009-Tiers: `'pro'`/`'professional'` → `'starter'` (bzw. `'team'` bei mehr als einem Editor) (oder kulanzweise Bestandsschutz-Flag), `'business'` → `'business_cloud'`, `'enterprise'` → `'enterprise_sovereign'`.

### 4.3 Public Workspace („Public Vorlagen“ Gallery)

Um neuen und bestehenden Nutzern sofort lauffähige Referenz-Architekturen, Docker-Compose-Stacks, Entscheidungstabellen und vollständige TOGAF-Bäume an die Hand zu geben, stellt Julyve AI Studio den mandantenübergreifend lesbaren **Public Workspace** bereit:

- **Feste Parameter (produktiv eingerichtet auf Test und Prod, 21.12.2026):**
  - **Workspace-UUID:** `a1b2c3d4-0000-0000-0000-000000000001`
  - **Name & Slug:** `"Public Vorlagen"` (`/w/public-vorlagen`)
  - **Schema:** `julyve_ws_a1b2c3d4` (mit aktivem RLS, FORCE ROW LEVEL SECURITY)
  - **Tier:** `public` (Read-Only für alle authentifizierten Plattform-Nutzer; Schreibrechte exklusiv für Plattform-Admins).
- **Zugriffs- & Sicherheitsmodell (RLS für Tier `public`):**
  - Jeder registrierte Nutzer der Plattform (ab `free`) erhält impliziten Lesezugriff (`stakeholder_viewer`-Äquivalent) auf `a1b2c3d4-0000-0000-0000-000000000001`, ohne dass manuell eine Zeile in `workspace_memberships` angelegt werden muss.
  - Schreibende API-Calls (`POST`/`PATCH`/`DELETE`) sind auf Mitglieder mit `workspace_privilege IN ('owner', 'admin')` beschränkt.
  - **Enforcement-Realität (t_e6bb502e, 21.12.2026):** Der App-Pool verbindet sich als DB-Superuser — PostgreSQL-RLS greift für Superuser-Verbindungen nicht. Die *wirksame* Enforcement-Schicht sind daher die **App-Level-Gates** in `routers/eam.py` (`_gate_lesezugriff` in `_eam_conn`: Lesen nur mit aktiver Membership ODER Tier `public`; `_gate_schreibrechte` auf allen EAM-/Kanban-Mutations-Endpunkten: Tier `public` → nur Membership admin/owner, normale Workspaces → Membership admin/owner/member; das JWT-Rollen-Fallback `users.rolle='admin'` berechtigt ohne Membership-Zeile nicht mehr). Migration `0027_public_workspace_rls.sql` verschärft zusätzlich die DB-Policies des Public-Schemas als Defense-in-Depth für den Fall, dass der Pool je als unprivilegierter DB-User verbindet. Dev-Mode-Fallback-User (`id='user'`) bleibt von den Gates ausgenommen.
- **„Kopieren in meinen Workspace“-Mechanismus (implementiert als `POST /api/eam/public-clone`, Body `{workspace_id, node_id?}`):**
  - An jedem Projekt (`idee` / `Application`) im Public Workspace sowie in der `💬 Chat`-Sidebar und in der `📦 Public Vorlagen-Gallery` im `More ▾`-Menü (v008 §5.1) befindet sich der Button **`[📥 In meinen Workspace kopieren]`** (Detailansicht: FullView/FullViewPage-Header; Per-Knoten-Button klont nur den ltree-Teilbaum dieses Knotens, ohne `node_id` alle Vorlagen-Wurzelbäume).
  - **Atomarer Deep-Clone Algorithmus:**
    1. Liest den ausgewählten Wurzel-Knoten und seinen gesamten `ltree`-Teilbaum (`WHERE hierarchy_path <@ $source_path`) inkl. aller internen Kanten (`architecture_edges`) aus `julyve_ws_a1b2c3d4`. Die relative Teilbaum-Verschachtelung bleibt beim Umschreiben der Pfade erhalten (nur der Wurzel-Präfix wird ersetzt).
    2. Generiert eine deterministische UUID-Mapping-Tabelle (`old_uuid → new_uuid`), schreibt die neuen `ltree`-Pfade auf das Ziel-Schema `julyve_ws_{target}` um und setzt den aufrufenden Nutzer als initialen `business_owner_id` und `it_owner_id`. Idempotent: bereits geklonte Knoten (Stempel `properties.clone_source_workspace_id` + `clone_quelle_id`) werden übersprungen, keine Duplikate.
    3. Erzeugt im Ziel-Workspace einen abgeschlossenen `kanban_tasks`-Eintrag (`DEV_MUTATION`, Status `COMPLETED`, Titel `"Importiert aus Public Vorlagen: <Name>"`) für den lückenlosen Audit-Trail und leitet den Nutzer direkt in sein `⚡ AI Studio` weiter (aktiver Workspace wird umgeschaltet, die Kopie öffnet sich).
  - **Ziel-Gate:** Der Aufrufer benötigt Schreibrechte im ZIEL-Workspace (Membership admin/owner/member) — Klonen in fremde Workspaces ist untersagt.
- **Vorlagen-Startinhalt (Seed, `backend/scripts/public_vorlagen_seed.py`, deterministische UUIDs, idempotent):**
  1. *Referenz: KI-Plattform (DSGVO + AI Act konform)* — Application + 3 ITComponents (LLM-Gateway EU, PostgreSQL 17 RLS, Redis) + REST-Interface + Prompt-Log-DataObject + 5 Kanten.
  2. *Vorlage: Docker-Compose-Stack FastAPI + PostgreSQL + Redis* (TechnicalStack, fertige `compose.yaml` in den Properties).
  3. *Vorlage: Cloud-Region-Auswahl* (2^n-Entscheidungstabelle, 3 Bedingungen × 8 Regeln, DSGVO).
  4. *Vorlage: TOGAF-Zielbild Enterprise Architecture Management* — Objective + 4 Capabilities + 2 Beispiel-Prozesse.

### 4.4 Zweistufiges RBAC-Modell (Plattform-Privileg vs. Fachliche EAM-Rolle)

In `julyve_enterprise.workspace_memberships` sind administrative Plattform-Rechte und fachliche Architektur-Rechte strikt getrennt (Segregation of Duties nach IDW PS 330):

1. **`workspace_privilege` (Stufe 1 — Plattform-Verwaltung):** `owner`, `admin`, `member`, `billing_only`, `service_account`.
2. **`eam_role` (Stufe 2 — 8 kanonische Fachrollen):**
   - `org_super_admin` (System-/Workspace-Konfiguration)
   - `chief_architect` (Exklusives Board-Freigaberecht `BOARD_APPROVED` und Pflicht-Sign-Off vor `PROD`-Deployments — ohne Billing-/Schema-Drop-Recht)
   - `domain_architect` (Architekturpflege in der Domäne)
   - `security_compliance_officer` (GRC-Audits, VVT-/KRITIS-/AI-Act-Exporte, CVE-Veto, Region-Allowlist-Freigabe)
   - `finops_controller` (TCO-, Cloud-Cost- und Credit-Kontrolle)
   - `lead_developer` (Ebene-2-Entwicklung, Code-Review, Build-Trigger)
   - `application_owner` (Verantwortlich für zugewiesene Applikationen & Pflicht-Sign-Off vor `PROD`)
   - `stakeholder_viewer` (Lesezugriff + Owner-Sign-Offs, ab `business_cloud` unbegrenzt kostenlos)

### 4.5 API-Keys: User-Proxy (`personal_proxy`) & Maschinen-Identitäten (`service_account`)

- **Token-Format:** `jve_pat_<32-Bytes-Base64URL>` (256 Bit Entropie, gespeichert ausschließlich als SHA-256-Hash).
- **Strikte Übergaberegel:** Nur per `Authorization: Bearer jve_pat_...` oder `X-Julyve-Api-Key`. Die Übergabe als URL-Query-Parameter (`?token=...`) ist verboten; für Browser-WebSockets stellt `POST /api/auth/ws-ticket` ein 30 Sekunden gültiges Einmal-Ticket (`jve_wst_...` in Redis) aus.
- **Zwei Key-Typen:**
  1. `personal_proxy`: Erbt 1:1 Rolle und Ownership des Users, läuft aber immer mit `app.is_agentic_session = 'true'` (Zero-Trust-Gate aktiv).
  2. `service_account` (`user_id IS NULL`, gebunden an den Workspace und einen expliziten Purpose wie CI/CD-Callback, A2A-Sidecar oder CMDB-Discovery): Überlebt das Ausscheiden einzelner Mitarbeiter und protokolliert maschinelle Läufe sauber im Audit-Trail.
