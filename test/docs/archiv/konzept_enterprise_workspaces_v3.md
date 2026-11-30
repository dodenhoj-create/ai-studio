# Konzept: Enterprise Multi-Tenant Architektur & API-Keys

**Version:** 3.0
**Datum:** 07.11.2026
**Status:** Zur Umsetzung

---

## 1. Architektur-Entscheidung: Schema-pro-Tenant fuer alle Tiers

Jeder Workspace (Solo, Professional, Business, Enterprise) bekommt ein eigenes PostgreSQL-Schema. Kein Shared-Schema, keine Hybrid-Loesung.

### 1.1 Namenskonvention

```
julyve_enterprise              -- Plattform-Meta-Schema (workspaces, memberships, user_api_keys)
julyve_ws_{uuid_short}         -- Pro-Workspace Data-Schema (architecture_nodes, edges, etc.)
```

Beispiel: `julyve_ws_a1b2c3d4` (erste 8 Zeichen der Workspace-UUID)

### 1.2 Warum Schema-pro-Tenant fuer alle

1. **DSGVO fuer alle** — DROP SCHEMA = saubere Loeschung, nicht nur fuer Enterprise
2. **Security by Design** — Isolation durch Schema (physikalisch) + RLS (defense-in-depth)
3. **Keine Migration beim Tier-Upgrade** — Datenstruktur aendert sich nicht, nur Credits/Limits
4. **Per-Tenant Backup/Restore** — pg_dump -n julyve_ws_{uuid} fuer jeden Kunden
5. **Eine Code-Pfade** — SET search_path immer, kein Branching zwischen shared/isoliert

### 1.3 RLS als Defense-in-Depth

RLS bleibt aktiv auf allen Tabellen in allen Schemata. Falls der search_path mal falsch gesetzt ist, filtert RLS zusaetzlich.

WICHTIG: FORCE ROW LEVEL SECURITY auf allen Tabellen (aktuell false).

### 1.4 Skalierung

- 1000 Kunden = 1000 Schemata x 5 Tabellen = 5000 Tabellen
- PostgreSQL catalog-Eintraege sind leichtgewichtig (Meta-Daten, kein Memory-Problem)
- Connection-Pool: SET search_path pro Request, nicht pro Connection
- Migrationen: Loop ueber alle aktiven Schemata

## 2. Workspace-Hierarchie und Rollen

### 2.1 Self-Registration (Owner)

1. Neuer User wird erstellt (users-Tabelle im Meta-Schema)
2. Neuer Workspace wird erstellt (workspaces-Tabelle im Meta-Schema)
3. Neues Schema `julyve_ws_{uuid_short}` wird erstellt (CREATE SCHEMA + Tabellen + RLS)
4. User wird Workspace-Owner (workspace_memberships, Rolle: admin)
5. Stripe-Abo wird an den Workspace gekoppelt
6. Credits/Token-Budget gilt fuer den gesamten Workspace

### 2.2 Invite-only Members

Owner/Admin laedt User ein mit 3 Rollen:

| Rolle | RLS-Mapping | Rechte |
|---|---|---|
| **Admin** | org_super_admin | Read + Write + Delete + User verwalten + API-Keys |
| **Member** | domain_architect | Read all + Write (Owner-basiert, ACL) |
| **Viewer** | viewer | Read-only |

Keine Self-Registration fuer Members — nur Invite.

### 2.3 Workspace-Rollen-Modell

```
Workspace-Owner (Self-Registration)
  ├── Rolle: admin (org_super_admin)
  ├── Zahlt Stripe-Abo (Tier: Starter/Pro/Business/Enterprise)
  ├── Kann User einladen (Admin/Member/Viewer)
  ├── Kann API-Keys generieren
  └── Kann Workspace-Settings aendern (AI-Routing, etc.)

Workspace-Admin (eingeladen)
  ├── Rolle: admin (org_super_admin)
  ├── Kann weitere User einladen
  ├── Kann API-Keys generieren
  └── Kann Workspace-Settings aendern

Workspace-Member (eingeladen)
  ├── Rolle: member (domain_architect)
  ├── Kann Objekte erstellen/bearbeiten (wo Owner)
  ├── Kann API-Keys generieren (nur fuer sich selbst)
  └── Kann keine User einladen

Workspace-Viewer (eingeladen)
  ├── Rolle: viewer
  ├── Kann Objekte lesen
  ├── Kann API-Keys generieren (nur read-only, da RLS viewer = read)
  └── Kann nichts schreiben
```

## 3. API-Key = User-Proxy

### 3.1 Paradigma

Ein API-Key ist kein zweiter Authentifizierungsweg — es ist ein Stellvertreter des Users.

- Key erbt 1:1 die Rolle des Users (admin/member/viewer)
- Key erbt die Workspace-Membership des Users
- Key erbt die 4-Saeulen-Ownership (business/data/it/ai_owner)
- Key erbt die RACI-Subscriptions (RESPONSIBLE, ACCOUNTABLE)
- RLS filtert identisch wie bei manuellem Login
- Agent kann niemals mehr als der User

### 3.2 Scopes reduziert

Keine generischen read/write/mcp-Scopes. Nur: `mcp_enabled` (boolean) — darf der Key den MCP-Server nutzen?

Alles andere (welche Objekte lesbar/schreibbar) regelt RLS ueber die User-Rolle und Ownership.

## 4. Datenmodell

### 4.1 Meta-Schema: `julyve_enterprise` (Plattform-Tabellen)

```sql
-- Workspace-Registry
CREATE TABLE julyve_enterprise.workspaces (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL DEFAULT 'Mein Workspace',
    schema_name         TEXT NOT NULL,           -- 'julyve_ws_a1b2c3d4'
    owner_user_id       UUID NOT NULL REFERENCES ki_entwicklung_test.users(id),
    
    -- Bezahllmodell
    stripe_customer_id      TEXT,
    stripe_subscription_id   TEXT,
    tier                TEXT NOT NULL DEFAULT 'starter',
    tier_status         TEXT NOT NULL DEFAULT 'trial',
    
    -- Credits (Workspace-Level)
    credits_total       INTEGER NOT NULL DEFAULT 200,
    credits_remaining   INTEGER NOT NULL DEFAULT 200,
    credits_reset_day   INTEGER NOT NULL DEFAULT 1,
    
    -- Settings
    settings            JSONB NOT NULL DEFAULT '{}',
    
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ              -- Soft-Delete (Schema wird gedroppt)
);

-- Workspace-Memberships
CREATE TABLE julyve_enterprise.workspace_memberships (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES ki_entwicklung_test.users(id) ON DELETE CASCADE,
    role            TEXT NOT NULL DEFAULT 'viewer',  -- admin/member/viewer
    invited_by      UUID REFERENCES ki_entwicklung_test.users(id),
    invited_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at     TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    UNIQUE(workspace_id, user_id)
);

-- API-Keys (User-Proxy)
CREATE TABLE julyve_enterprise.user_api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES ki_entwicklung_test.users(id) ON DELETE CASCADE,
    workspace_id    UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    key_prefix      TEXT NOT NULL,           -- erste 12 Zeichen zur UI-Anzeige
    key_hash        TEXT NOT NULL UNIQUE,    -- SHA-256(vollstaendiger Key)
    mcp_enabled     BOOLEAN NOT NULL DEFAULT false,
    expires_at      TIMESTAMPTZ NOT NULL,
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 4.2 Pro-Workspace Data-Schema: `julyve_ws_{uuid_short}`

Wird bei Workspace-Erstellung generiert:

```sql
CREATE SCHEMA julyve_ws_a1b2c3d4;

-- Alle Tabellen aus dem alten julyve_enterprise werden hier erstellt:
-- architecture_nodes (mit HASH-Partitioning nach workspace_id — entfaellt, da pro Schema nur 1 Workspace)
-- architecture_edges
-- architecture_node_revisions
-- node_ownership_assignments
-- node_subscriptions

-- RLS-Policies (defense-in-depth, workspace_id Filter entfaellt da pro Schema nur 1 WS):
-- Read: permitted_read_acl IS NULL OR permitted_read_acl && user_acl_groups
-- Write: Owner-Check oder Role-Check oder ACL-Group-Check
-- Delete: Nur admin (org_super_admin)
```

### 4.3 Subscription-Verschiebung: User → Workspace

Alt: users.subscription = {"tier": "professional", "credits_remaining": 600}
Neu: workspaces.tier = "professional", workspaces.credits_remaining = 600

Users-Tabelle behaelt subscription als Denormalized-Cache fuer schnelle JWT-Validierung.

## 5. Token-Format

```
jve_pat_aB3xK9mN2pQ7rStUvWxYz123456789abcdefghi

|      | └────── 32 Bytes Base64-URL (43 Zeichen) ──────┘
|      └── "pat" = Personal Access Token
└── "jve_" = Julyve Enterprise Prefix
```

- Gesamllaenge: 51 Zeichen
- Entropy: 256 Bit
- Speicherung: Nur SHA-256(full_key) in DB, key_prefix fuer UI

## 6. Auth-Middleware Flow

### 6.1 JWT-Login (bestehend, erweitert)

```
1. User loggt sich ein (email + password)
2. JWT enthaelt: user_id, email, rolle
3. Middleware laedt aktive Memberships: SELECT * FROM workspace_memberships WHERE user_id = X
4. Wenn User in mehreren Workspaces: Frontend waehlt Workspace, sendet workspace_id als Header/Query
5. Middleware laedt workspace.schema_name
6. SET search_path TO schema_name, public
7. SET LOCAL app.current_user_id, app.current_workspace_id, app.current_user_role, app.current_user_acl_groups
```

### 6.2 API-Key (neu)

```
1. Request: Authorization: Bearer jve_pat_xxx...
2. Lookup: SELECT * FROM user_api_keys WHERE key_hash = SHA256(key) AND revoked_at IS NULL
   → user_id, workspace_id, mcp_enabled, expires_at
3. Pruefung: expires_at > now()?
4. User laden + Membership laden + Workspace laden (wie JWT)
5. SET search_path + RLS-GUCs (wie JWT)
6. MCP-Check: Wenn /mcp/v1/* → mcp_enabled muss true sein
7. Credits-Check: Wenn KI-Funktion → credits_remaining > 0?
```

### 6.3 Rollen-Mapping

| Membership-Rolle | RLS-Rolle | API-Rechte |
|---|---|---|
| admin | org_super_admin | Read + Write + Delete + User-Management |
| member | domain_architect | Read + Write (Owner-basiert) |
| viewer | viewer | Read-only |

## 7. Bezahllmodell: Workspace-Level

| Tier | Preis/Monat | Credits | Max User | Max Knoten |
|---|---|---|---|---|
| Starter | 49€ | 200 | 1 (Solo) | 500 |
| Professional | 149€ | 600 | 5 | 2.000 |
| Business | 399€ | 1.800 | 25 | 10.000 |
| Enterprise | 999€ | 5.000 | unbegrenzt | unbegrenzt |

Credits sind Workspace-global (alle Member teilen sich).
Eigenes Schema fuer ALLE Tiers (DSGVO-konform fuer alle).

## 8. UI-Konzept

### 8.1 Settings-Bereich

```
Settings
├── Mein Profil (Name, Email, Passwort)
├── API Keys (meine Keys, generieren, loeschen)
├── Workspace (nur fuer Admin/Owner sichtbar)
│   ├── Allgemein (Name, Schema-Info, Tier)
│   ├── Mitglieder (Liste, einladen, Rollen, entfernen)
│   ├── Abrechnung (Stripe-Portal-Link, Credits, Usage)
│   └── AI-Routing (Provider-Config)
└── Abmelden
```

### 8.2 API-Keys Seite

Tabelle mit: Name, MCP (ja/nein), Erstellt, Laeuft ab, Zuletzt genutzt, Loeschen-Button.
Hinweis: "API-Keys erben deine Rollen- und Objekt-Rechte. Ein Agent kann genau das was du kannst — nicht mehr."

### 8.3 Neuer Key Dialog

- Name (Freitext)
- MCP-Server Zugriff (Checkbox)
- Ablaufdatum (Date-Picker, max 365 Tage, Schnellauswahl 30T/90T/180T/365T)

### 8.4 Show-Once Ergebnis

- Warnung: Key wird nur einmal angezeigt
- Key in Read-Only-Input (monospace)
- Copy-in-Zwischenablage Button
- Verwendung: Authorization: Bearer jve_pat_... oder ?token=jve_pat_...
- [Fertig] Button

### 8.5 Workspace-Mitglieder

Tabelle mit: Name, Rolle, Status (Aktiv/Eingeladen), API-Keys-Anzahl, Aktion (Entfernen).
Button: [+ User einladen]

### 8.6 User einladen

- E-Mail (Freitext)
- Rolle: Admin / Member / Viewer (Radio)
- Hinweis: Eingeladener User erbt Workspace-Credits
- [Einladung senden]

## 9. Workspace-Lebenszyklus

### 9.1 Erstellung (Self-Registration)

1. User registriert sich (email + password)
2. Stripe-Checkout erstellt Customer + Subscription
3. Backend erstellt Workspace (workspaces-Tabelle)
4. Backend erstellt Schema: CREATE SCHEMA julyve_ws_{uuid_short}
5. Backend erstellt Tabellen im Schema (architecture_nodes, edges, revisions, ownership, subscriptions)
6. Backend erstellt RLS-Policies im Schema
7. Backend erstellt Owner-Membership (workspace_memberships, role=admin)

### 9.2 Loeschung (Abo-Kuendigung)

1. Stripe-Webhook: customer.subscription.deleted
2. Workspace wird read-only (tier_status=canceled, credits_remaining=0)
3. 90 Tage Schonfrist (User kann exportieren)
4. Nach 90 Tagen: DROP SCHEMA julyve_ws_{uuid_short} CASCADE
5. workspaces.deleted_at = now()
6. DSGVO-konform: Alle Daten physisch geloescht

### 9.3 Tier-Upgrade

1. Stripe-Webhook: customer.subscription.updated
2. workspaces.tier = neuer_tier
3. workspaces.credits_total = neue_credits
4. Keine Schema-Aenderung — Struktur bleibt identisch

## 10. Migration bestehender Daten

### 10.1 Bestehender Default-Workspace

Der aktuelle Workspace `11111111-1111-1111-1111-111111111111` mit 4.383 Knoten:

1. Neue workspaces-Tabelle erstellen (Meta-Schema)
2. Neues Schema julyve_ws_11111111 erstellen
3. Daten migrieren: INSERT INTO julyve_ws_11111111.architecture_nodes SELECT * FROM julyve_enterprise.architecture_nodes WHERE workspace_id = '11111111-...'
4. RLS-Policies im neuen Schema erstellen
5. Bestehende Users → workspace_memberships (role=admin fuer julian.dodenhoff, role=member fuer rest)
6. Stripe-Subscription an Workspace koppeln

### 10.2 Test-Workspaces

Workspace 00000000-...000000 (10.001 Knoten) und 00000000-...000001 (79 Knoten):
- Entweder migrieren oder als Test-Data loeschen

## 11. Implementierungs-Reihenfolge

### Phase 1: Multi-Tenant Fundament

1. Meta-Schema-Tabellen: workspaces, workspace_memberships, user_api_keys
2. Schema-Erstellung-Funktion: create_workspace_schema(uuid) — CREATE SCHEMA + Tabellen + RLS
3. Self-Registration erweitert: Workspace + Schema + Owner-Membership
4. Stripe-Webhook: Abo an Workspace koppeln
5. RLS FORCE auf allen Tabellen (bestehend + neu)
6. database.py: search_path dynamisch pro Workspace
7. auth_middleware.py: Membership-Loading + Rollen-Mapping
8. Migration: Bestehende Daten in pro-Workspace Schemata

### Phase 2: API-Keys (User-Proxy)

1. generate_api_key() + verify_api_key() in auth.py
2. Auth-Middleware: API-Key Branch
3. 3 Endpoints: POST/GET/DELETE /api/auth/api-keys
4. Frontend: ApiKeys.tsx + Route + TopNav

### Phase 3: Workspace-Management UI

1. WorkspaceSettings.tsx — Mitglieder, Einladen, Rollen
2. BillingPage.tsx — Stripe-Portal, Credits, Usage
3. Settings-Bereich im TopNav

## 12. Entschieden

- Schema-pro-Tenant fuer ALLE Tiers (nicht nur Enterprise)
- RLS als defense-in-depth (FORCE aktivieren)
- API-Key = User-Proxy (erbt Rolle + Ownership + RACI)
- Scopes reduziert auf mcp_enabled (boolean)
- Credits auf Workspace-Level (alle Member teilen)
- Self-Registration = Owner + Workspace + Schema
- Members nur per Invite
