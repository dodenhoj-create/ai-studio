## Kapitel 04: Multi-Tenant-Architektur, Public Workspace (Vorlagen-Gallery), Zweistufiges RBAC & API-Keys

### 4.1 Gehärtetes Schema-pro-Tenant-Modell & Warm-Standby-Pool

- **Meta-Schema (`julyve_enterprise`):** Hält die globalen Tabellen `users`, `workspaces`, `workspace_memberships`, `user_api_keys`, `workspace_credit_ledger` und `qa_test_runs`.
- **Tenant-Data-Schema (`julyve_ws_{uuid_short}`):** Hält pro Workspace die Tabellen `architecture_nodes`, `architecture_edges`, `architecture_node_revisions`, `node_ownership_assignments`, `node_subscriptions`, `kanban_tasks`, `task_touched_nodes`, `task_dependencies`, `chat_sessions`, `chat_messages`, `chat_attachments`, `surveys`, `todos`, `portals` und `user_dashboard_prefs` — **ohne** internes 16-fach-Hash-Partitioning, um Katalog-Bloat (`pg_class`) zu vermeiden.
- **Warm-Standby-Schema-Pool (`julyve_ws_pool_01` .. `10`):** Ein Hintergrund-Worker hält 10 fertig initialisierte Leerschemata bereit. Nach der E-Mail-Verifizierung eines neuen Workspace-Owners wird ein Pool-Schema via `ALTER SCHEMA julyve_ws_pool_XX RENAME TO julyve_ws_a1b2c3d4` in **$< 1\text{ ms}$** ohne Katalog-Lock zugewiesen.

### 4.2 Public Workspace („Public Vorlagen“ Gallery — Neu in v008)

Um neuen und bestehenden Nutzern sofort lauffähige Referenz-Architekturen, Docker-Compose-Stacks, Entscheidungstabellen und vollständige TOGAF-Bäume an die Hand zu geben, stellt Julyve AI Studio ab v008 einen mandantenübergreifend lesbaren **Public Workspace** bereit:

- **Feste Parameter (produktiv eingerichtet auf Test und Prod, 21.12.2026):**
  - **Workspace-UUID:** `a1b2c3d4-0000-0000-0000-000000000001`
  - **Name & Slug:** `"Public Vorlagen"` (`/w/public-vorlagen`)
  - **Schema:** `julyve_ws_a1b2c3d4` (mit aktivem RLS, FORCE ROW LEVEL SECURITY)
  - **Tier:** `public` (Spezial-Tier: Read-Only für alle authentifizierten Plattform-Nutzer; Schreibrechte exklusiv für Plattform-Admins wie Julian Dodenhoff).
- **Zugriffs- & Sicherheitsmodell (RLS für Tier `public`):**
  - Jeder registrierte Nutzer der Plattform erhält impliziten Lesezugriff (`stakeholder_viewer`-Äquivalent) auf `a1b2c3d4-0000-0000-0000-000000000001`, ohne dass für jeden neuen User manuell eine Zeile in `workspace_memberships` angelegt werden muss.
  - Schreibende API-Calls (`POST`/`PATCH`/`DELETE` auf Knoten, Kanban-Tasks oder Deployments) sind im `public`-Workspace durch die RLS-Policy und das Backend strikt auf Mitglieder mit `workspace_privilege IN ('owner', 'admin')` beschränkt.
  - **Enforcement-Realität (t_e6bb502e, 21.12.2026):** Der App-Pool verbindet sich als DB-Superuser — PostgreSQL-RLS greift für Superuser-Verbindungen nicht. Die *wirksame* Enforcement-Schicht sind daher die **App-Level-Gates** in `routers/eam.py` (`_gate_lesezugriff` in `_eam_conn`: Lesen nur mit aktiver Membership ODER Tier `public`; `_gate_schreibrechte` auf allen EAM-/Kanban-Mutations-Endpunkten: Tier `public` → nur Membership admin/owner, normale Workspaces → Membership admin/owner/member; das JWT-Rollen-Fallback `users.rolle='admin'` berechtigt ohne Membership-Zeile nicht mehr). Die Migration `0027_public_workspace_rls.sql` verschärft zusätzlich die DB-Policies des Public-Schemas (INSERT/UPDATE/DELETE nur `org_super_admin`/`chief_architect`) als Defense-in-Depth für den Fall, dass der Pool je als unprivilegierter DB-User verbindet. Dev-Mode-Fallback-User (`id='user'`) bleibt von den Gates ausgenommen.
- **„Kopieren in meinen Workspace“-Mechanismus (implementiert als `POST /api/eam/public-clone`, Body `{workspace_id, node_id?}`):**
  - An jedem Projekt (`idee` / `Application`) im Public Workspace sowie in der `💬 Chat`-Sidebar und in der `📦 Public Vorlagen-Gallery` im `More ▾`-Menü (v008 §5.1) befindet sich der Button **`[📥 In meinen Workspace kopieren]`** (Detailansicht: FullView/FullViewPage-Header; Per-Knoten-Button klont nur den ltree-Teilbaum dieses Knotens, ohne `node_id` alle Vorlagen-Wurzelbäume).
  - **Atomarer Deep-Clone Algorithmus:**
    1. Liest den ausgewählten Wurzel-Knoten und seinen gesamten `ltree`-Teilbaum (`WHERE hierarchy_path <@ $source_path`) inkl. aller internen Kanten (`architecture_edges`) aus `julyve_ws_a1b2c3d4`. Die relative Teilbaum-Verschachtelung bleibt beim Umschreiben der Pfade erhalten (nur der Wurzel-Präfix wird ersetzt).
    2. Generiert eine deterministische UUID-Mapping-Tabelle (`old_uuid → new_uuid`), schreibt die neuen `ltree`-Pfade auf das Ziel-Schema `julyve_ws_{target}` um und setzt den aufrufenden Nutzer als initialen `business_owner_id` und `it_owner_id`. Idempotent: bereits geklonte Knoten (Stempel `properties.clone_source_workspace_id` + `clone_quelle_id`) werden übersprungen, keine Duplikate.
    3. Erzeugt im Ziel-Workspace einen abgeschlossenen `kanban_tasks`-Eintrag (`DEV_MUTATION`, Status `COMPLETED`, Titel `"Importiert aus Public Vorlagen: <Name>"`) für den lückenlosen Audit-Trail und leitet den Nutzer direkt in sein `⚡ AI Studio` weiter (aktiver Workspace wird umgeschaltet, die Kopie öffnet sich).
  - **Ziel-Gate:** Der Aufrufer benötigt Schreibrechte im ZIEL-Workspace (Membership admin/owner/member) — Klonen in fremde Workspaces ist untersagt.
- **Vorlagen-Startinhalt (Seed, `backend/scripts/public_vorlagen_seed.py`, deterministische UUIDs, idempotent):**
  1. *Referenz: KI-Plattform (DSGVO + AI Act konform)* — Application + 3 ITComponents (LLM-Gateway EU, PostgreSQL 17 RLS, Redis) + REST-Interface + Prompt-Log-DataObject + 5 Kanten.
  2. *Vorlage: Docker-Compose-Stack FastAPI + PostgreSQL + Redis* — TechnicalStack mit fertiger `compose.yaml` in den Properties.
  3. *Vorlage: Cloud-Region-Auswahl (2^n Entscheidungstabelle, DSGVO)* — idee-Wurzel + vollständige 8-Regeln-Entscheidungstabelle im nativen Frontend-Schema.
  4. *Vorlage: TOGAF-Zielbild Enterprise Architecture Management* — Objective-Wurzel + 4 BusinessCapabilities + 2 Beispiel-Prozesse.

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
