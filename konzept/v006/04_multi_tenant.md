# Julyve v006 — Dokument 04: Multi-Tenant-Architektur & API-Keys

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [04_multi_tenant.md ← Sie befinden sich hier] · 00_zielbild · 01_eam_datenmodell · 02_ui_konzept · 03_ki_entwicklung · 05_bezahllmodell · 06_technologie_stack · 07_roadmap · 99_argon_review
**Querverweise:** RLS-Grundlagen & `init_request_context()` siehe `01_eam_datenmodell.md § 4` · PgBouncer-/asyncpg-Parameter siehe `06_technologie_stack.md § 2` · Credits siehe `05_bezahllmodell.md § 4`

---

## 1. Architektur-Entscheidung: Schema-pro-Tenant für alle Tiers (gehärtet)

Jeder Workspace (Free, Starter, Professional, Business, Enterprise) bekommt ein eigenes PostgreSQL-Data-Schema. Kein Shared-Schema, keine Hybrid-Lösung.

### 1.1 Namenskonvention

```
julyve_enterprise              -- Plattform-Meta-Schema (users, workspaces, memberships, user_api_keys)
julyve_ws_{uuid_short}         -- Pro-Workspace Data-Schema (architecture_nodes, edges, revisions, ...)
```

Beispiel: `julyve_ws_a1b2c3d4` (erste 8 Zeichen der Workspace-UUID).

### 1.2 Warum Schema-pro-Tenant

1. **DSGVO für alle** — `DROP SCHEMA` = physikalische Löschung im Live-System (Backups via Crypto-Shredding, `06_technologie_stack.md § 4`)
2. **Security by Design** — Isolation durch Schema (physikalisch) + RLS als Defense-in-Depth mit `workspace_id`-Check (Argon-Fix 2)
3. **Kein Schema-Wechsel beim Tier-Upgrade** — Datenstruktur bleibt identisch, nur Credits/Limits ändern sich
4. **Per-Tenant Backup/Restore** — `pg_dump -n julyve_ws_{uuid}` pro Kunde
5. **Ein Code-Pfad** — dynamischer `search_path` pro Request statt Branching

### 1.3 Gehärtet gegen Katalog-Bloat (Argon-Fix 8) und gegen die „5-Tabellen"-Illusion

Die Realität pro Tenant-Schema sind **nicht 5 Tabellen**, sondern ~8 Tabellen (`architecture_nodes`, `architecture_edges`, `architecture_node_revisions`, `node_ownership_assignments`, `node_subscriptions`, `surveys`, `todos`, `portals`) plus je Tabelle 5–8 Indizes (B-Tree, GIN, GiST für `ltree`, Trigram), Sequenzen und Materialized Views — **~65 `pg_class`-Objekte pro Tenant**. Bei 1.000 Kunden ~65.000 Relationen; ab ~50.000 Tabellen im Cluster explodiert der `relcache`/`catcache`-RAM der Postgres-Backends, `pg_dump` skaliert schlecht und `autovacuum` verhungert.

Konsequenzen in v006:

1. **Kein Hash-Partitioning *innerhalb* des Tenant-Schemas** — 1 Tabelle `architecture_nodes` pro Schema statt 16 Partitionen reduziert die Katalog-Objekte pro Tenant um Faktor ~10. (Das 16-fache Hash-Partitioning bleibt nur **im Meta-Schema** für plattformweite Tabellen relevant.)
2. **Schema-pro-Tenant nur für Workspace-Inhaber** — also alle Tiers, aber die Registrierung erzeugt das physische Schema **erst nach E-Mail-Verifizierung**; unbestätigte Accounts belegen keines (§ 5.1).
3. **Warm-Standby-Pool statt `CREATE SCHEMA` im Request** — Argon-Fix 8, siehe § 6.
4. **Skalierungs-Grenze benannt:** Schema-pro-Tenant funktioniert bis ~500–1.500 zahlende B2B-Kunden sauber. Sollte Julyve deutlich darüber wachsen, ist der Übergang zu „Shared Partitioned Schema + Dedicated Schema für Enterprise" im roadmap-fähigen Backlog (`07_roadmap.md § 4`) — nicht als Umbau, sondern als zusätzliche Tier-Klasse.

---

## 2. Workspace-Hierarchie und zweistufiges RBAC (Argon-Fix 1)

### 2.1 Self-Registration = Owner + Workspace; Members nur per Invite

1. Neuer User wird in `julyve_enterprise.users` erstellt (E-Mail-Verifikation, § 5.1)
2. Neuer Workspace in `julyve_enterprise.workspaces`
3. Warm-Standby-Schema zugewiesen (§ 6, nicht `CREATE SCHEMA` im Request)
4. User wird Workspace-Owner (`workspace_memberships`, `workspace_privilege = 'owner'`)
5. Stripe-Abo (oder Free-Tier) am Workspace
6. Credits/Token-Budget gelten für den gesamten Workspace (alle Member teilen, `05_bezahllmodell.md § 2`)

Keine Self-Registration für Members — nur Invite.

### 2.2 Das zweistufige Rollen-Modell

`workspace_memberships` trennt sauber zwei Ebenen (beide Spalten ersetzen die alte Einzel-Spalte `role`):

```sql
ALTER TABLE julyve_enterprise.workspace_memberships
    ADD COLUMN workspace_privilege TEXT NOT NULL DEFAULT 'member'
        CHECK (workspace_privilege IN ('owner', 'admin', 'member', 'billing_only', 'service_account')),
    ADD COLUMN eam_role TEXT NOT NULL DEFAULT 'stakeholder_viewer'
        CHECK (eam_role IN (
            'org_super_admin', 'chief_architect', 'domain_architect',
            'security_compliance_officer', 'finops_controller',
            'lead_developer', 'application_owner', 'stakeholder_viewer'
        ));
```

- **Stufe 1 — `workspace_privilege` (Plattform-Administration):** regelt, wer User einladen, API-Keys verwalten, Workspace-Settings ändern, Billing sehen darf (`owner`, `admin`, `member`, `billing_only`, `service_account`). `owner`/`admin` dürfen **nicht** automatisch Board-Entscheidungen fassen oder Schema löschen im Namen der Fachrolle — SoD nach IDW PS 330.
- **Stufe 2 — `eam_role` (fachliche EAM-Rolle):** die **8 kanonischen Rollen** aus `01_eam_datenmodell.md § 3`, inkl. `chief_architect` (fällt Board-Entscheidungen, hat aber keine Plattform-Admin-Rechte), `security_compliance_officer` (Sabine W., Journey 4) und `finops_controller`.

**Standard-Invite-UX bleibt einfach:** Der Invite-Dialog bietet *Admin / Architect / Developer / Owner / Viewer* an und mappt intern:

| Invite-Auswahl | `workspace_privilege` | `eam_role` |
|---|---|---|
| Admin | `admin` | `org_super_admin` |
| Architect | `member` | `domain_architect` |
| Developer | `member` | `lead_developer` |
| Owner | `member` | `application_owner` |
| Viewer | `member` | `stakeholder_viewer` |

Chief Architect, Security/Compliance Officer und FinOps Controller werden separat zugewiesen (Settings → Mitglieder → Fachrolle) — ein einfacher Invite erzeugt sie nie versehentlich.

### 2.3 Rollen-Verhalten im Überblick

| Persona | Plattform-Rechte | Fachliche Rechte |
|---|---|---|
| Workspace-Owner (Self-Registration) | zahlt Stripe, lädt ein, generiert Keys, ändert Settings | Standard: `chief_architect` oder `org_super_admin` (Owner wählt) |
| Workspace-Admin (eingeladen) | lädt User ein, Keys, Settings | je nach `eam_role` |
| Member (Architect/Developer/Owner) | eigene API-Keys | Objekte erstellen/bearbeiten wo Owner/ACL |
| `billing_only` | Stripe-Portal, Usage-Sicht | kein Datenzugriff (FinOps-trennscharf) |
| `service_account` | maschineller Zugang (§ 4.2) | je nach Purpose-Bind |
| Viewer (`stakeholder_viewer`) | eigene (read-only) Keys | nur Lesen + Sign-Off |

Konsistenz-Hinweis: Die lesende Fachrolle heißt überall `stakeholder_viewer` — die alte Bezeichnung `viewer` aus v3 ist aufgelöst.

### 2.4 Workspace-Kontext ist URL-verankert (Argon-Befund 3.5)

Ein Berater mit zwei offenen Tabs (Workspace AHD und GEHE) darf den Kontext **nie** aus `localStorage` ziehen. Die Workspace-Auswahl ist strikt in der URL: `/w/{workspace_slug}/inventory`. Der Workspace-Switcher der TopNav schreibt beim Wechsel die URL und triggert einen vollständigen Kontext-Reload — ein Speichern in Tab 1 kann nie im Mandanten von Tab 2 landen.

---

## 3. Datenmodell

### 3.1 Meta-Schema `julyve_enterprise` (Plattform-Tabellen)

```sql
-- Users (migriert von ki_entwicklung_test; siehe 06_technologie_stack.md § 5 / Argon-Fix 5)
CREATE TABLE julyve_enterprise.users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT NOT NULL UNIQUE,
    name            TEXT,
    password_hash   TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
    -- keine ON DELETE CASCADE-Referenzen von Audit-Tabellen auf users!
    -- Loeschung nur via gdpr_anonymize_user() (06_technologie_stack.md § 5)
);

-- Workspace-Registry
CREATE TABLE julyve_enterprise.workspaces (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL DEFAULT 'Mein Workspace',
    slug                TEXT NOT NULL UNIQUE,       -- URL-Verankerung /w/{slug}/... (§ 2.4)
    schema_name         TEXT NOT NULL,              -- 'julyve_ws_a1b2c3d4'
    owner_user_id       UUID NOT NULL REFERENCES julyve_enterprise.users(id),   -- kein ki_entwicklung_test!

    -- Bezahlmodell
    stripe_customer_id      TEXT,
    stripe_subscription_id  TEXT,
    tier                TEXT NOT NULL DEFAULT 'free',           -- free|starter|professional|business|enterprise
    tier_status         TEXT NOT NULL DEFAULT 'active',         -- active|trial|past_due|canceled|purging

    -- Credits (NUMERIC statt INTEGER; Argon-Fix aus 05_bezahllmodell.md § 4)
    credits_total       NUMERIC(12,4) NOT NULL DEFAULT 0,
    credits_remaining   NUMERIC(12,4) NOT NULL DEFAULT 0,
    credits_reset_day   INTEGER NOT NULL DEFAULT 1,

    -- Settings (u.a. ai_routing mit Region-Allowlist, 03_ki_entwicklung.md § 5)
    settings            JSONB NOT NULL DEFAULT '{}',

    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ               -- Soft-Delete; Schema-Drop nach Schonfrist (§ 9)
);

-- Workspace-Memberships (zweistufig, Argon-Fix 1)
CREATE TABLE julyve_enterprise.workspace_memberships (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    user_id             UUID NOT NULL REFERENCES julyve_enterprise.users(id),
    workspace_privilege TEXT NOT NULL DEFAULT 'member'
        CHECK (workspace_privilege IN ('owner','admin','member','billing_only','service_account')),
    eam_role            TEXT NOT NULL DEFAULT 'stakeholder_viewer'
        CHECK (eam_role IN ('org_super_admin','chief_architect','domain_architect',
                            'security_compliance_officer','finops_controller',
                            'lead_developer','application_owner','stakeholder_viewer')),
    invited_by          UUID REFERENCES julyve_enterprise.users(id),
    invited_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at         TIMESTAMPTZ,
    revoked_at          TIMESTAMPTZ,
    UNIQUE(workspace_id, user_id)
);

-- API-Keys (User-Proxy + Service-Accounts, Argon-Fix 3)
CREATE TABLE julyve_enterprise.user_api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    key_type        TEXT NOT NULL DEFAULT 'personal_proxy'
                    CHECK (key_type IN ('personal_proxy','service_account')),
    user_id         UUID REFERENCES julyve_enterprise.users(id),           -- NULL bei service_account
    service_label   TEXT,                                                  -- 'CI-CD GitHub Actions', 'BMC Helix Sync'
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    key_prefix      TEXT NOT NULL,          -- erste 12 Zeichen (UI-Anzeige)
    key_hash        TEXT NOT NULL UNIQUE,   -- SHA-256(vollstaendiger Key)
    mcp_enabled     BOOLEAN NOT NULL DEFAULT false,
    expires_at      TIMESTAMPTZ NOT NULL,
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Proposed Changes (Ziel-Tabelle des Zero-Trust Gates, 03_ki_entwicklung.md § 8)
CREATE TABLE julyve_enterprise.proposed_node_changes (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    node_id         UUID NOT NULL,
    origin          JSONB NOT NULL,   -- {agent, key_prefix, session, tool, context_ref, created_at}
    diff            JSONB NOT NULL,   -- RFC-6902-Patch-Vorschlag
    status          TEXT NOT NULL DEFAULT 'open',   -- open|approved|rejected|expired
    decided_by      UUID REFERENCES julyve_enterprise.users(id),
    decided_at      TIMESTAMPTZ,
    target_pillar   TEXT              -- BUSINESS_OWNER|DATA_OWNER|IT_OWNER|AI_OWNER (Routing der Freigabe)
);
```

### 3.2 Pro-Workspace Data-Schema `julyve_ws_{uuid_short}`

Enthält die EAM-Tabellen (23 Typen, `ltree`, Ownership — Details `01_eam_datenmodell.md`):

```sql
architecture_nodes, architecture_edges, architecture_node_revisions,
node_ownership_assignments, node_subscriptions, surveys, todos, portals
```

- **Ohne Hash-Partitionierung** innerhalb des Tenant-Schemas (§ 1.3).
- **RLS bleibt FORCE-aktiviert auf allen Tabellen** — als Defense-in-Depth **mit** `workspace_id`-Spalte und `workspace_id = current_setting('app.current_workspace_id')::uuid` in allen Policies (Argon-Fix 2). „Der workspace_id-Filter entfällt" ist gestrichen.
- **Bewusst kein Cross-Schema-FK** von Tenant-Owner-Spalten auf `julyve_enterprise.users` — Owner-Integrität wird prozedural gehalten (Handover-Zwang, `02_ui_konzept.md § 11`; Pseudonymisierung statt FK-Kaskade, `06_technologie_stack.md § 5`).

### 3.3 Subscription-Verschiebung: User → Workspace

Alt: `users.subscription = {"tier": "professional", "credits_remaining": 600}` — Neu: `workspaces.tier` und `workspaces.credits_remaining`. Die `users`-Tabelle behält `subscription` nur als denormalisierten Cache für schnelle JWT-Validierung.

---

## 4. API-Keys: User-Proxy + Service-Accounts (Argon-Fix 3)

### 4.1 Paradigma

Ein `personal_proxy`-Key ist kein zweiter Authentifizierungsweg — er ist ein Stellvertreter des Users:

- Key erbt 1:1 die zweistufige Rolle des Users (`workspace_privilege` + `eam_role`)
- Key erbt Membership und Workspace-Kontext
- Key erbt die 4-Säulen-Ownership (BO/DO/IO/AO) und RACI-Subscriptions
- RLS filtert identisch wie beim manuellen Login — **aber:** jede Key-Session läuft als agentic (§ 7.2), damit greift das Zero-Trust-Gate (`03_ki_entwicklung.md § 8`)
- Ein Agent kann niemals mehr als der User

### 4.2 Service-Accounts (maschinelle Identitäten)

`key_type = 'service_account'` löst das Enterprise-Problem aus Argon-Befund 2.4: Wenn *Lukas M.* den CI/CD-Key generiert hat und 6 Monate später das Unternehmen verlässt, dürfen die nächtlichen Pipelines nicht sterben.

- `user_id IS NULL`, identifiziert durch `service_label` (z. B. *„CI-CD GitHub Actions"*, *„BMC Helix Sync"*, *„Azure Nightly Discovery"*)
- Wird vom Workspace-Owner/Admin erstellt; gehört dem **Workspace**, nicht einer Person
- Kein User-Rollen-Erbgut; Rechte über explizite Purpose-Bindung (read-only Discovery, write-only Deploy-Status)
- Erscheint im Audit-Trail als maschineller Akteur ( revisions-sauber: kein nächtlicher Azure-Scan im Namen einer natürlichen Person)
- Kein persönlicher Owner-Sign-Off möglich; erzeugt bei genehmigten Objekten denselben Proposed-Change-Draft

### 4.3 Scopes reduziert

Keine generischen read/write/mcp-Scopes. Nur `mcp_enabled` (boolean) — darf der Key den MCP-Server nutzen? Alles andere regeln RLS über Rolle + Ownership; Service-Accounts über ihre Purpose-Bindung.

### 4.4 Token-Format

```
jve_pat_aB3xK9mN2pQ7rStUvWxYz123456789abcdefghi

|      | └────── 32 Bytes Base64-URL ──────┘
|      └── "pat" = Personal Access Token
└── "jve_" = Julyve Enterprise Prefix
```

51 Zeichen, 256 Bit Entropy; Speicherung nur als SHA-256(full_key), `key_prefix` für UI.

### 4.5 API-Key-Limits & Missbrauchsschutz (Argon-Befund 5.2)

Ohne Limits könnte ein Starter-Abo (1 Seat) 20 Keys an 20 IDE-Entwickler verteilen. Gegenmaßnahmen (Limits-Konkretisierung: `05_bezahllmodell.md § 6`):

1. **Key-Limit pro Tier** je `workspace_privilege`-Klasse (z. B. Free: 1 Key total · Starter: 2 Keys · Professional: 5 · Business: 25 · Enterprise: verhandelbar)
2. **Concurrency-Rate-Limit pro Key** (parallele aktive Requests)
3. **Client-Fingerprint-Detection:** simultane Nutzung eines `personal_proxy`-Keys aus unterschiedlichen IPs/IDE-Fingerprints löst Warnung/Temp-Ban aus
4. Service-Account-Keys sind davon abweichend pro Purpose limitiert (und dokumentieren ihren Maschinenkontext gegen Audit-Zweifel)

---

## 5. Authentifizierung & Login-Flows

### 5.1 Registrierung ohne Stripe-Wall (Argon-Befund 6.1)

1. E-Mail + Passwort (Enterprise-Kunden: nachfolgend SSO)
2. **E-Mail-Verifikation** (signierter Token)
3. Workspace + Owner-Membership entstehen; physisches Schema kommt aus dem Warm-Standby-Pool (§ 6)
4. Kostenloser Sofort-Einstieg: Free-Tier (25 Knoten, `05_bezahllmodell.md § 2`) oder 14-Tage-Trial mit 1-Klick-Demo-Template (Mini-AHD-Sandbox) — **ohne Zahlungsdaten**
5. Stripe-Checkout erst beim bewussten Upgrade (in-App-Banner, nicht Wall)

### 5.2 JWT-Login (E-Mail/Passwort)

1. Login → JWT mit `user_id`, `email`, aktiver Workspace-Kontext
2. Middleware lädt Memberships: `SELECT ... FROM workspace_memberships WHERE user_id = X AND revoked_at IS NULL`
3. Bei mehreren Workspaces: Frontend wählt via Workspace-Switcher, sendet `workspace_id` als Header
4. Middleware lädt `workspace.schema_name` und `eam_role`
5. Transaktionssicherer Context-Wrapper (`init_request_context()`, § 7.1)
6. Credits-Check bei KI-Funktionen: atomar (`05_bezahllmodell.md § 4`)

### 5.3 Enterprise SSO (OIDC/SAML)

Wie die Journeys zeigen (`00_zielbild.md § 4`), loggt sich CIO Dr. Stefan H. per Microsoft Entra ID (OIDC/SAML) ein. v006 verankert das: Enterprise-Tier erhält OIDC/SAML-SSO (Entra ID, optional SCIM-Provisionierung); E-Mail/Passwort bleibt für Free–Business Standard. Beim SSO-Login wird der User in das Meta-Schema-Verzeichnis gemappt (JIT-Provisionierung per Domain-Matching), der Rest des Flows ist identisch (§ 5.2 ab Schritt 2).

### 5.4 Invite-Flow (bestehende vs. neue User)

- **Fall A — E-Mail noch nicht in `users`:** E-Mail mit signiertem Invite-Token (`/accept-invite?token=…`), Passwortvergabe (oder SSO-Login), automatisches Setzen von `accepted_at = NOW()` und Membership-Aktivierung.
- **Fall B — E-Mail existiert:** In-App-Benachrichtigung (🔔) + E-Mail; beim Annehmen wechselt der URL-basierte Workspace-Switcher (`§ 2.4`) auf den neuen Mandanten.

Das Invite-Token in der E-Mail-URL ist ein Einmal-Token mit kurzer TTL — nicht mit den langlebigen API-Key-PATs zu verwechseln (§ 7.3).

---

## 6. Warm-Standby-Schema-Pool statt `CREATE SCHEMA` bei Registration (Argon-Fix 8)

**Fix begründet:** `CREATE SCHEMA` + 8 Tabellen + ~45 Indizes + 12 Trigger + RLS-Policies dauert 300–800 ms unter exklusiven Katalog-Locks; ein Bot-Angriff mit 500 Registrierungen kann den PostgreSQL-Katalog lahmlegen.

1. In der Ruhephase hält der Provisioner einen Pool von **10 leeren Warm-Standby-Schemata** vor: `julyve_ws_pool_01 .. julyve_ws_pool_10` (komplett ausgerollt: Tabellen, Indizes, Trigger, RLS-Policies, verifiziert per Smoke-Check).
2. Bei Registration (nach E-Mail-Verifizierung, § 5.1) wird aus dem Pool via `ALTER SCHEMA julyve_ws_pool_07 RENAME TO julyve_ws_a1b2c3d4` in **< 1 ms** ohne DDL-Lock zugewiesen.
3. Die `workspaces.schema_name`-Registrierung und Owner-Membership laufen in derselben Transaktion.
4. Ein Hintergrund-Job füllt den Pool asynchron wieder auf (as `arq`-Job, kein Request-Timing-Impact). Der Pool-Umfang (10) ist auf die legitime Anmelderate getuned; Rate-Limiting auf `/api/auth/register` (z. B. 5/h pro IP + CAPTCHA ab Schwellwert) schützt zusätzlich.
5. Monitoring: Pool-Mindeststand 3 Schemata; bei Unterschreiten Alarm und Anmeldesperre für Neuregistrierungen (nicht für bestehende Tenants).

---

## 7. Auth-Middleware Flow

### 7.1 JWT- und API-Key-Pfad (vereint)

```
1. Request: Authorization: Bearer <jwt oder jve_pat_...>
2. Key-/JWT-Lookup → user_id (oder service_account), workspace_id, mcp_enabled, expires_at
3. Membership laden: workspace_privilege + eam_role
4. Workspace laden: schema_name, tier, credits_remaining
5. init_request_context(p_schema_name, p_workspace_id, p_user_id, p_eam_role, p_is_agent)
   → SET LOCAL auf ALLES (search_path + RLS-GUCs), 01_eam_datenmodell.md § 4.2
6. MCP-Check: Wenn /mcp/v1/* → mcp_enabled muss true sein
7. Credits-Check (KI-Funktionen): atomare Reservation, 05_bezahllmodell.md § 4
```

### 7.2 `app.is_agentic_session` für jeden Key-Zugriff (Argon-Fix 3+4)

Jeder PAT/API-Key-Request läuft mit `p_is_agent => true` — die Middleware setzt `app.is_agentic_session = 'true'` innerhalb derselben Transaktion. Der DB-Trigger des Zero-Trust-Gates (`03_ki_entwicklung.md § 8`) fängt Schreibzugriffe auf `APPROVED`-Objekte ab und erzeugt `proposed_node_changes`-Drafts mit vollständiger Agenten-Transparenz (`02_ui_konzept.md § 9`). Ein Browser-JWT-Login läuft mit `p_is_agent => false` — außer bewusst bei KI-Flows im Produkt (z. B. EA-Assistant-Schreibvorschläge), die denselben Draft-Pfad nehmen müssen.

### 7.3 Token-Übergabe: `?token=` verboten (Argon-Fix 6)

**Fix begründet:** PATs in URL-Query-Parametern landen in Traefik/Envoy-Access-Logs, Browser-Historien, Proxy-Logs und Referer-Headern — schwerer OWASP-API-Security-Verstoß.

- Gültig: ausschließlich `Authorization: Bearer jve_pat_…` oder Header `X-Julyve-Api-Key`
- Verboten: `?token=jve_pat_...` in jedweder URL (Dokumentation, Code, Dialoge); der v3-UI-Hinweis „oder ?token=…" ist gestrichen
- **WebSocket-Ausnahme (30-s-One-Time-Ticket):** Browser-WebSockets akzeptieren nur ein kurzlebiges Einmal-Ticket:

```
POST /api/auth/ws-ticket        (Authorization: Bearer jve_pat_… bzw. JWT)
→ { "ticket": "jve_wst_9f31c4…", "ttl": 30 }          -- Redis TTL 30s, einmal nutzbar
→ WebSocket: wss://…/ws?ticket=jve_wst_9f31c4…
```

Das langlebige 365-Tage-PAT selbst erscheint **nie** in einer URL.

---

## 8. UI-Konzept (Settings-Bereich)

```
Settings
├── Mein Profil (Name, Email, Passwort)
├── API Keys (meine Keys, generieren, loeschen)
├── Workspace (nur fuer Admin/Owner sichtbar)
│   ├── Allgemein (Name, Slug, Schema-Info, Tier)
│   ├── Mitglieder (Liste, einladen, Rollen, entfernen + Handover-Dialog)
│   ├── Abrechnung (Stripe-Portal-Link, Credits, Usage)
│   └── AI-Routing (Provider-Config + Region-Allowlist)
└── Abmelden
```

- **Workspace-Mitglieder:** Tabelle mit Name, `workspace_privilege`, `eam_role`, Status (Aktiv/Eingeladen), API-Keys-Anzahl, Aktionen. Entfernen öffnet den Ownership-Handover-Dialog (`02_ui_konzept.md § 11`) sobald aktive Owner-Zuordnungen existieren.
- **API-Keys:** Tabelle mit Name, Typ (`personal_proxy`/`service_account` + Label), MCP (ja/nein), Erstellt, Läuft ab, Zuletzt genutzt, Löschen. Hinweis-Text: *„API-Keys erben deine Rollen- und Objekt-Rechte. Ein Agent kann genau das, was du kannst — nicht mehr. Jede Key-Session zählt als Agenten-Session: Änderungen an genehmigten Objekten erzeugen einen Freigabe-Draft."*
- **Neuer-Key-Dialog:** Typ (User-Proxy/Service-Account), Name, MCP-Checkbox, Ablaufdatum (max 365 Tage; Schnellauswahl 30/90/180/365), bei `service_account`: Purpose-Bindung.
- **Show-Once-Ergebnis:** Warnung, Read-Only-Mono-Input, Copy-Button; Verwendung ausschließlich `Authorization: Bearer jve_pat_…` oder `X-Julyve-Api-Key` (kein `?token=`, § 7.3).

---

## 9. Workspace-Lebenszyklus

### 9.1 Erstellung (Self-Registration)

Siehe § 5.1 und § 6: Pool-Schema-Rename, Owner-Membership, Free-Tier/Trial vor Stripe.

### 9.3 Kündigung & Löschung

1. Stripe-Webhook `customer.subscription.deleted`
2. Workspace read-only (`tier_status = 'canceled'`, Credits pausiert; Export bleibt möglich)
3. **90 Tage Schonfrist** mit Export-Wegweiser (1-Klick: `pg_dump`-ähnlicher JSON/XLSX-Export aller Fact Sheets + Diagramme) und **Erinnerungsmail-Weg** (Tag 1, 30, 60, 85 — inkl. Owner- und Admin-Verteiler)
4. Vor dem Drop: `tier_status = 'purging'`, aktive Sessions des Workspace beenden, Redis-Cache-Generation (`ws:{id}:rev`-Keys) und arq-Queue-Einträge des Workspace leeren (verhindert `AccessExclusiveLock`-Deadlock mit `arq`-Workern, Argon-Befund 3.4)
5. `DROP SCHEMA julyve_ws_{uuid_short} CASCADE` im Wartungsfenster; `workspaces.deleted_at = now()`
6. DSGVO: Live-Daten physisch gelöscht; Backup-Sicht via Crypto-Shredding des Tenant-Schlüssels (`06_technologie_stack.md § 4`)

### 9.4 Tier-Upgrade

1. Stripe-Webhook `customer.subscription.updated`
2. `workspaces.tier`, `credits_total` anpassen (`NUMERIC(12,4)`)
3. Keine Schema-Änderung — Struktur bleibt identisch

---

## 10. Migration bestehender Daten

1. Neues Meta-Schema mit `users` (aus `ki_entwicklung_test` migriert, Argon-Fix 5), `workspaces`, `workspace_memberships`, `user_api_keys`, `proposed_node_changes`
2. Default-Workspace `11111111-1111-1111-1111-111111111111` (4.383 Knoten): eigenes Schema `julyve_ws_11111111`, Daten über `INSERT … SELECT WHERE workspace_id = '…'`, RLS-Policies, Membership für julian.dodenhoff als `owner`/`org_super_admin` bzw. `member`
3. Test-Workspaces (10.001/79 Knoten): migrieren oder als Test-Data löschen (Entscheidung beim Umsetzungs-Task)
4. Bestehende API-Keys (falls vorhanden): zu `key_type = 'personal_proxy'` migrieren, `?token=`-Nutzung deaktivieren

---

## 11. Entschieden (v006)

1. **Schema-pro-Tenant für alle Tiers**, aber gehärtet: kein In-Tenant-Hash-Partitioning, Warm-Standby-Pool, Schema erst nach E-Mail-Verifizierung
2. **RLS als Defense-in-Depth mit `workspace_id`-Check** in allen Policies (`FORCE` aktiv)
3. **Zweistufiges RBAC:** `workspace_privilege` + `eam_role` (8 kanonische Rollen bleiben)
4. **API-Key = User-Proxy**, erweitert um `key_type`: `personal_proxy` | `service_account`
5. **Kein `?token=`**, nur Bearer-Header + 30-s-One-Time-WS-Ticket
6. **`init_request_context()` mit `SET LOCAL` für alles** inklusive `search_path`
7. **Credits auf Workspace-Level**, alle Member teilen; Ledger/NUMERIC statt INTEGER (`05_bezahllmodell.md § 4`)
8. **Self-Registration = Owner + Workspace + Pool-Schema**; Members nur per Invite; SSO für Enterprise; kein Stripe-Wall
9. **users im Meta-Schema** (`julyve_enterprise.users`), Pseudonymisierung statt CASCADE (`06_technologie_stack.md § 5`)

---

**Weiter:** `05_bezahllmodell.md` — eine einheitliche Pricing-Matrix, Credit-Ledger, BYOK-Regeln und API-Key-Limits.
