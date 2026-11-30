# Konzept: Enterprise Multi-User Workspaces & API-Key-Bindung

**Version:** 1.0 (Draft)
**Datum:** 07.11.2026
**Status:** Zur Abstimmung

---

## 1. Problemstellung

Aktuell ist die Plattform ein Single-Workspace-System:
- Es existiert genau ein Workspace (`11111111-1111-1111-1111-111111111111`)
- Alle User teilen sich diesen Workspace
- Rollen sind simpel: `admin`, `editor`, `viewer` (3 Werte)
- Die RLS-Policies referenzieren jedoch bereits 7 Enterprise-Rollen (`org_super_admin`, `chief_architect`, `domain_architect`, `lead_developer`, `security_compliance_officer`, `finops_controller` + Owner-basiert)
- Es gibt keine Workspace-Membership-Tabelle — User sind nicht explizit Workspaces zugeordnet

Im Enterprise-Umfeld arbeiten **10-200+ Architekten, Entwickler, Security-Officer und FinOps-Controller** auf derselben Unternehmens-IT-Landschaft. Das erfordert:

1. **Ein Workspace pro Unternehmen** — alle User arbeiten auf demselben Datenbestand
2. **Feingranulare Rollen** — nicht nur admin/editor/viewer, sondern die 7 Rollen die RLS bereits kennt
3. **Explizite Workspace-Membership** — User muessen einem Workspace zugeordnet sein
4. **API-Keys als User-Proxy** — ein Key ist an einen User gebunden, erbt dessen Rechte 1:1

## 2. Paradigma: API-Key = User-Proxy (nicht generischer MCP-Zugang)

### 2.1 Was Julian richtig beobachtet hat

Viele Enterprise-Tools (GitHub, GitLab, Jira, Linear) binden API-Keys an einen konkreten User, nicht an einen generischen "Service-Account". Der Grund:

> **Ein API-Key ist kein zweiter Authentifizierungsweg — es ist ein Stellvertreter des Users.**

Das bedeutet:
- Der Key **erbt die Rolle** des Users (z.B. `domain_architect`)
- Der Key **erbt die Workspace-Membership** des Users
- Der Key **erbt die Ownership-Rechte** (business_owner, data_owner, etc.)
- Der Key **erbt die RACI-Subscriptions** (RESPONSIBLE, ACCOUNTABLE)
- RLS filtert **identisch** wie bei einem manuellen Login des Users
- Im Audit-Log steht "User X via API-Key 'Hermes Agent'" — nicht "Service-Account"

### 2.2 Vorteil: Kein separates Rechte-System

| Ohne User-Bindung | Mit User-Bindung |
|---|---|
| API-Keys brauchen eigenes Scope-System | Key erbt RLS-Rollen + Ownership des Users |
| Scopes muessen pro Endpoint gepflegt werden | RLS-Policies gelten automatisch auch fuer API-Keys |
| "Was darf dieser Key?" = separate DB-Abfrage | "Was darf dieser Key?" = "Was darf dieser User?" |
| Agent kann Rechte haben die der User nicht hat | Agent kann **niemals** mehr als der User |

### 2.3 Konsequenz fuer Scopes

Die urspruenglich geplanten 3 Scopes (`read`, `write`, `mcp`) werden **vereinfacht**:

| Alt (generisch) | Neu (User-Proxy) |
|---|---|
| `read` — generisches Leserecht | **Entfaellt** — RLS regelt was der User lesen darf |
| `write` — generisches Schreibrecht | **Entfaellt** — RLS regelt was der User schreiben darf |
| `mcp` — MCP-Server Zugriff | **Bleibt** — steuert nur ob der Key den MCP-Endpoint nutzen darf |

**Ein API-Key hat also nur noch einen Scope: `mcp` (ja/nein).**

Alles andere (welche Objekte lesbar/schreibbar) regelt die RLS-Policy ueber die User-Rolle und Ownership. Das ist eleganter, sicherer und weniger Wartung.

## 3. Datenmodell: Enterprise Workspace Membership

### 3.1 Neue Tabelle: `workspace_memberships`

```sql
CREATE TABLE julyve_enterprise.workspace_memberships (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    user_id         UUID NOT NULL REFERENCES ki_entwicklung_test.users(id) ON DELETE CASCADE,
    role            TEXT NOT NULL DEFAULT 'viewer',
    invited_by      UUID REFERENCES ki_entwicklung_test.users(id),
    invited_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at     TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,

    UNIQUE(workspace_id, user_id)
);

CREATE INDEX idx_wsm_workspace ON julyve_enterprise.workspace_memberships(workspace_id) WHERE revoked_at IS NULL;
CREATE INDEX idx_wsm_user ON julyve_enterprise.workspace_memberships(user_id) WHERE revoked_at IS NULL;
```

### 3.2 Rollen-Mapping

Die Users-Tabelle hat aktuell nur `admin`, `editor`, `viewer`. Die RLS-Policies erwarten jedoch Enterprise-Rollen. Wir brauchen ein Mapping:

| Users-Tabelle (`rolle`) | RLS-Rolle (`app.current_user_role`) | RLS-Rechte |
|---|---|---|
| `admin` | `org_super_admin` | Vollzugriff (read + write + delete) |
| `editor` | `domain_architect` | Read + Write (Owner-basiert + ACL) |
| `viewer` | `viewer` | Read-only |

**Langfristig** (Phase 2): Die Users-Tabelle bekommt die echten 7 Rollen als Enum. Kurzfristig reicht das Mapping.

### 3.3 Workspace-Modell

```
Workspace (Enterprise AHD)
├── Membership: Julian Dodenhoff → role: admin (org_super_admin)
├── Membership: Anna-Maria Schmidt → role: editor (domain_architect)
├── Membership: IT-Security Team → role: viewer (security_compliance_officer)
├── Membership: FinOps Controller → role: viewer (finops_controller)
│
├── architecture_nodes (4454+ Knoten)
│   ├── Node "SAP S/4HANA" → business_owner: Julian, it_owner: Anna-Maria
│   ├── Node "Azure Data Lake" → data_owner: Anna-Maria
│   └── ...
├── architecture_edges
├── node_ownership_assignments (4-Spalten-Ownership)
└── node_subscriptions (RACI: RESPONSIBLE, ACCOUNTABLE, CONSULTED, INFORMED)
```

## 4. API-Key-Konzept (revidiert)

### 4.1 Datenmodell: `user_api_keys` (vereinfacht)

```sql
CREATE TABLE julyve_enterprise.user_api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES ki_entwicklung_test.users(id) ON DELETE CASCADE,
    workspace_id    UUID NOT NULL,  -- Workspace aus Membership

    name            TEXT NOT NULL,           -- "Hermes Agent", "Claude Desktop"
    key_prefix      TEXT NOT NULL,           -- "jve_pat_abc..." (erste 12 Zeichen)
    key_hash        TEXT NOT NULL UNIQUE,    -- SHA-256(vollstaendiger Key)

    mcp_enabled     BOOLEAN NOT NULL DEFAULT false,  -- MCP-Endpoint ja/nein

    expires_at      TIMESTAMPTZ NOT NULL,
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_api_keys_hash ON julyve_enterprise.user_api_keys(key_hash) WHERE revoked_at IS NULL;
CREATE INDEX idx_api_keys_user ON julyve_enterprise.user_api_keys(user_id) WHERE revoked_at IS NULL;
```

### 4.2 Was bei der Validierung passiert

```
1. Request kommt mit: Authorization: Bearer jve_pat_xxx...

2. Middleware sucht key_hash in user_api_keys
   → gefunden? user_id = X, workspace_id = Y, mcp_enabled = true/false

3. Middleware laedt User aus users-Tabelle
   → user.id, user.rolle, user.name, user.email

4. Middleware laedt Membership aus workspace_memberships
   → WHERE workspace_id = Y AND user_id = X AND revoked_at IS NULL
   → role = 'domain_architect' (z.B.)

5. Middleware setzt RLS-GUCs:
   SET LOCAL app.current_user_id = X
   SET LOCAL app.current_workspace_id = Y
   SET LOCAL app.current_user_role = 'domain_architect'
   SET LOCAL app.current_user_acl_groups = '...'

6. RLS filtert automatisch:
   - User darf nur Knoten in Workspace Y sehen
   - User darf nur Knoten schreiben wo er Owner ist oder Rolle erlaubt
   - User darf nicht loeschen (nur org_super_admin)
   - MCP-Endpoint nur wenn mcp_enabled = true
```

### 4.3 Was der API-Key **nicht** braucht

- ~~Scopes~~ — RLS regelt das
- ~~Per-Endpoint-Berechtigungen~~ — RLS regelt das
- ~~Separates Permission-System~~ — RLS regelt das
- ~~Service-Account~~ — Key ist an echten User gebunden

### 4.4 Was der API-Key **braucht**

- `mcp_enabled` (boolean) — einziger echter Scope: darf der Key den MCP-Server nutzen?
- `expires_at` — Ablaufdatum vom User gesetzt
- `last_used_at` — fuer UI-Anzeige
- `revoked_at` — Soft-Delete

## 5. UI-Konzept (revidiert)

### 5.1 API-Keys Seite

```
┌─────────────────────────────────────────────────────────────────────┐
│  API Keys                                            [+ Neuer Key]   │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Name           │ MCP    │ Erstellt  │ Laeuft ab  │ Zuletzt genutzt  │
│─────────────────┼────────┼───────────┼────────────┼──────────────────│
│  Hermes Agent   │ ✓ ja   │ 07.11.26  │ 07.02.27   │ 06.11. 14:23     │
│  Claude Desktop │ ✓ ja   │ 05.11.26  │ 05.02.27   │ 07.11. 09:15     │
│  Backup-Script  │ ✗ nein │ 01.10.26  │ 01.01.27   │ 31.10. 22:08     │
│                                                                     │
│  [Loeschen] pro Zeile                                               │
│                                                                     │
│  Hinweis: API-Keys erben deine Rollen- und Objekt-Rechte im         │
│  Workspace. Ein Agent kann niemals mehr als du selbst.             │
└─────────────────────────────────────────────────────────────────────┘
```

### 5.2 "Neuer Key" Dialog (vereinfacht)

```
┌──────────────────────────────────────────────────┐
│  Neuen API-Key erstellen                          │
├──────────────────────────────────────────────────┤
│                                                    │
│  Name:                                             │
│  ┌────────────────────────────────────┐           │
│  │ z.B. "Hermes Agent"                │           │
│  └────────────────────────────────────┘           │
│                                                    │
│  MCP-Server Zugriff:                               │
│  ☐ Ja — dieser Key darf den MCP-Server nutzen     │
│    (fuer Agenten-Integration, SSE-Endpoint)       │
│                                                    │
│  Ablaufdatum:                                      │
│  ┌──────────────┐                                 │
│  │ 07.02.2027   │  (max. 365 Tage)                │
│  └──────────────┘                                 │
│  Schnellauswahl: [30T] [90T] [180T] [365T]        │
│                                                    │
│  ⚠️ Der Key erbt deine Rechte im Workspace.       │
│     Er kann genau das was du kannst — nicht mehr.  │
│                                                    │
│              [Abbrechen]  [Key erstellen]          │
└──────────────────────────────────────────────────┘
```

### 5.3 Show-Once Ergebnis

Unveraendert zum vorigen Konzept: Key einmal anzeigen, Copy-Button, Fertig.

### 5.4 Loeschung

Unveraendert: Klick → Bestaetigung → `revoked_at = now()` → sofort invalide.

## 6. Workspace-Management UI (neu)

### 6.1 Workspace-Settings

Neuer Bereich "Workspace" in den Settings:

```
┌─────────────────────────────────────────────────────────────────────┐
│  Workspace: AHD Enterprise Architecture                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Mitglieder (4):                                                    │
│  Name                  │ Rolle              │ Status    │ Aktion     │
│────────────────────────┼────────────────────┼───────────┼────────────│
│  Julian Dodenhoff      │ Admin              │ Aktiv     │ —          │
│  Anna-Maria Schmidt    │ Domain Architect   │ Aktiv     │ [Entfernen]│
│  IT-Security Team      │ Security Officer   │ Aktiv     │ [Entfernen]│
│  FinOps Controller     │ FinOps Controller  │ Eingeladen│ [Widerrufen│
│                                                                     │
│  [+ User einladen]                                                  │
│                                                                     │
│  Workspace-ID: 11111111-1111-1111-1111-111111111111                │
│  Erstellt: 01.10.2026                                               │
└─────────────────────────────────────────────────────────────────────┘
```

### 6.2 User einladen

```
┌──────────────────────────────────────────────────┐
│  User in Workspace einladen                       │
├──────────────────────────────────────────────────┤
│                                                    │
│  E-Mail:                                           │
│  ┌────────────────────────────────────┐           │
│  │ anna.schmidt@gehe.de               │           │
│  └────────────────────────────────────┘           │
│                                                    │
│  Rolle:                                            │
│  ○ Admin (Vollzugriff)                            │
│  ● Domain Architect (Read + Write, Owner-basiert) │
│  ○ Lead Developer (Read + Write, Owner-basiert)   │
│  ○ Security & Compliance Officer (Read + Audit)   │
│  ○ FinOps Controller (Read + Cost-Data)           │
│  ○ Viewer (Read-only)                             │
│                                                    │
│              [Abbrechen]  [Einladung senden]       │
└──────────────────────────────────────────────────┘
```

## 7. Implementierungs-Reihenfolge

### Phase 1: Workspace Membership (Voraussetzung fuer API-Keys)

1. `workspace_memberships` Tabelle erstellen
2. Rollen-Mapping: users.rolle → RLS-Rolle (in auth_middleware.py)
3. Membership-Endpoints: POST/GET/DELETE `/api/workspaces/{id}/members`
4. Bestehende User dem Default-Workspace zuordnen (Migration)
5. RLS-GUC-Setting erweitern: Rolle aus Membership statt aus users.rolle

### Phase 2: API-Keys (User-Proxy)

1. `user_api_keys` Tabelle erstellen
2. `verify_api_key()` in auth.py
3. Auth-Middleware: API-Key Branch
4. 3 Endpoints: POST/GET/DELETE `/api/auth/api-keys`
5. Frontend: `ApiKeys.tsx` + Route + TopNav

### Phase 3: Workspace-Management UI

1. `WorkspaceSettings.tsx` — Mitgliederliste, Einladen, Entfernen
2. Rollen-Auswahl im Einladen-Dialog
3. Settings-Bereich im TopNav

## 8. Offene Fragen

1. **Self-Registration vs. Invite-only?** Soll sich jeder selbst registrieren koennen, oder nur per Einladung in einen Workspace?
   Vorschlag: Invite-only fuer Enterprise, Self-Registration fuer Solo-Workspaces

2. **Ein User in mehreren Workspaces?** Ein Berater arbeitet evtl. fuer mehrere Unternehmen.
   Vorschlag: Ja, aber API-Key ist an genau 1 Workspace gebunden (User waehlt beim Generieren)

3. **Workspace-Erstellung?** Kann jeder User einen neuen Workspace erstellen (Solo), oder nur Admin?
   Vorschlag: Admin kann Unternehmens-Workspace erstellen, User kann Solo-Workspace erstellen

4. **Rollen-Enum in users-Tabelle?** Sollen wir langfristig die 7 Enterprise-Rollen direkt in der users-Tabelle speichern, oder beim Mapping (Phase 2) bleiben?
   Vorschlag: Phase 2 = Mapping, Phase 3 = echter Enum

5. **Default-Workspace bei Registrierung?** Bekommt jeder neue User automatisch einen Solo-Workspace, oder wird er in einen bestehenden eingeladen?
   Vorschlag: Solo-Workspace bei Self-Registration, Membership bei Invite
