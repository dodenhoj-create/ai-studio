## Kapitel 04: Multi-Tenant-Architektur, Public Workspace (Vorlagen-Gallery), Zweistufiges RBAC & API-Keys

### 4.1 Gehärtetes Schema-pro-Tenant-Modell & Warm-Standby-Pool

- **Meta-Schema (`julyve_enterprise`):** Hält die globalen Tabellen `users`, `workspaces`, `workspace_memberships`, `user_api_keys`, `workspace_credit_ledger` und `qa_test_runs`.
- **Tenant-Data-Schema (`julyve_ws_{uuid_short}`):** Hält pro Workspace die Tabellen `architecture_nodes`, `architecture_edges`, `architecture_node_revisions`, `node_ownership_assignments`, `node_subscriptions`, `kanban_tasks`, `task_touched_nodes`, `task_dependencies`, `chat_sessions`, `chat_messages`, `chat_attachments`, `surveys`, `todos`, `portals` und `user_dashboard_prefs` — **ohne** internes 16-fach-Hash-Partitioning, um Katalog-Bloat (`pg_class`) zu vermeiden.
- **Warm-Standby-Schema-Pool (`julyve_ws_pool_01` .. `10`):** Ein Hintergrund-Worker hält 10 fertig initialisierte Leerschemata bereit. Nach der E-Mail-Verifizierung eines neuen Workspace-Owners wird ein Pool-Schema via `ALTER SCHEMA julyve_ws_pool_XX RENAME TO julyve_ws_a1b2c3d4` in **$< 1\text{ ms}$** ohne Katalog-Lock zugewiesen.

### 4.2 Public Workspace („Public Vorlagen“ Gallery — Neu in v008)

Um neuen und bestehenden Nutzern sofort lauffähige Referenz-Architekturen, Docker-Compose-Stacks, Entscheidungstabellen und vollständige TOGAF-Bäume an die Hand zu geben, stellt Julyve AI Studio ab v008 einen mandantenübergreifend lesbaren **Public Workspace** bereit:

- **Feste Parameter (bereits produktiv eingerichtet):**
  - **Workspace-UUID:** `a1b2c3d4-0000-0000-0000-000000000001`
  - **Name & Slug:** `"Public Vorlagen"` (`/w/public-vorlagen`)
  - **Schema:** `julyve_ws_a1b2c3d4` (mit aktivem RLS)
  - **Tier:** `public` (Spezial-Tier: Read-Only für alle authentifizierten Plattform-Nutzer; Schreibrechte exklusiv für Plattform-Admins wie Julian Dodenhoff).
- **Zugriffs- & Sicherheitsmodell (RLS für Tier `public`):**
  - Jeder registrierte Nutzer der Plattform erhält impliziten Lesezugriff (`stakeholder_viewer`-Äquivalent) auf `a1b2c3d4-0000-0000-0000-000000000001`, ohne dass für jeden neuen User manuell eine Zeile in `workspace_memberships` angelegt werden muss.
  - Schreibende API-Calls (`POST`/`PATCH`/`DELETE` auf Knoten, Kanban-Tasks oder Deployments) sind im `public`-Workspace durch die RLS-Policy und das Backend strikt auf Mitglieder mit `workspace_privilege IN ('owner', 'admin')` beschränkt.
- **„Kopieren in meinen Workspace“-Mechanismus (`POST /api/v1/workspaces/{target_ws_id}/clone-from-public`):**
  - An jedem Projekt (`idee` / `Application`) im Public Workspace sowie direkt im `💬 Chat` befindet sich der Button **`[📥 In meinen Workspace kopieren]`**.
  - **Atomarer Deep-Clone Algorithmus:**
    1. Liest den ausgewählten Wurzel-Knoten und seinen gesamten `ltree`-Teilbaum (`WHERE hierarchy_path <@ $source_path`) inkl. aller internen Kanten (`architecture_edges`) und Code-/Template-Artefakte aus `julyve_ws_a1b2c3d4`.
    2. Generiert eine deterministische UUID-Mapping-Tabelle (`old_uuid → new_uuid`), schreibt die neuen `ltree`-Pfade auf das Ziel-Schema `julyve_ws_{target}` um und setzt den aufrufenden Nutzer als initialen `business_owner_id` und `it_owner_id`.
    3. Erzeugt im Ziel-Workspace einen abgeschlossenen `kanban_tasks`-Eintrag (`DEV_MUTATION`, Status `COMPLETED`, Titel `"Importiert aus Public Vorlagen: <Name>"`) für den lückenlosen Audit-Trail und leitet den Nutzer direkt in sein `⚡ AI Studio` weiter.

### 4.3 Zweistufiges RBAC-Modell (Plattform-Privileg vs. Fachliche EAM-Rolle)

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
   - `stakeholder_viewer` (Lesezugriff + Owner-Sign-Offs, ab Professional-Tier unbegrenzt kostenlos)

### 4.4 API-Keys: User-Proxy (`personal_proxy`) & Maschinen-Identitäten (`service_account`)

- **Token-Format:** `jve_pat_<32-Bytes-Base64URL>` (256 Bit Entropie, gespeichert ausschließlich als SHA-256-Hash).
- **Strikte Übergaberegel:** Nur per `Authorization: Bearer jve_pat_...` oder `X-Julyve-Api-Key`. Die Übergabe als URL-Query-Parameter (`?token=...`) ist verboten; für Browser-WebSockets stellt `POST /api/auth/ws-ticket` ein 30 Sekunden gültiges Einmal-Ticket (`jve_wst_...` in Redis) aus.
- **Zwei Key-Typen:**
  1. `personal_proxy`: Erbt 1:1 Rolle und Ownership des Users, läuft aber immer mit `app.is_agentic_session = 'true'` (Zero-Trust-Gate aktiv).
  2. `service_account` (`user_id IS NULL`, gebunden an den Workspace und einen expliziten Purpose wie CI/CD-Callback, A2A-Sidecar oder CMDB-Discovery): Überlebt das Ausscheiden einzelner Mitarbeiter und protokolliert maschinelle Läufe sauber im Audit-Trail.

---
