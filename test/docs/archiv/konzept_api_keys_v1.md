# Konzept: API-Key-Verwaltung fuer die EAM-Plattform

**Version:** 1.0 (Draft)
**Datum:** 07.11.2026
**Status:** Zur Abstimmung

---

## 1. Ziel

Jeder registrierte Anwender kann selbststaendig API-Keys generieren, um ueber externe Agenten (Hermes, Claude Desktop, MCP-Clients, eigene Skripte) mit der Plattform zu interagieren. Die Keys sind:

- **Selbstverwaltet** -- Generierung, Anzeige, Loeschung durch den User im UI
- **Befristet** -- Ablaufdatum vom User waehlbar
- **Scoped** -- Zugriff nur auf Objekte des jeweiligen Users (Workspace + RLS)
- **Widerrufbar** -- Ein-Klick-Loeschung

## 2. Design-Prinzipien

### 2.1 State-of-the-Art: PAT (Personal Access Token) Pattern

Orientiert an GitHub Fine-Grained PATs und GitLab Personal Access Tokens:

| Prinzip | Umsetzung |
|---|---|
| **Show-once** | Key wird bei Generierung genau einmal im Klartext angezeigt. Danach nur noch SHA-256-Hash gespeichert. |
| **Prefix-basiert** | Key beginnt mit `jve_pat_` zur Identifikation in Logs und Unterscheidbarkeit von JWTs. |
| **High-Entropy** | 32 Bytes CSPRNG -> Base64-URL = 43 Zeichen + Prefix = 51 Zeichen. Brute-Force-resistent. |
| **Hash-only Storage** | DB speichert nur SHA-256(key). Kompromittierung der DB != kompromittierte Keys. |
| **Scopes** | User waehlt beim Generieren, was der Key darf: `read`, `write`, `mcp`. |
| **Expiration** | User setzt Ablaufdatum (max. 365 Tage). Abgelaufene Keys automatisch invalide. |
| **Last-Used Tracking** | Letzte Nutzung wird gespeichert (Datum, nicht IP). |
| **Name/Label** | Jeder Key bekommt einen Namen (z.B. "Hermes Agent", "Claude Desktop"). |

### 2.2 Security-Haerte

- **Rate-Limiting**: Key-Generierung auf 5/Tag pro User begrenzt (Redis Instanz B)
- **Audit-Log**: Jede Key-Aktion (create/delete/use) wird in audit_log geschrieben
- **Kein Key-Rotation** -- bei Verlust -> loeschen + neu generieren
- **Workspace-Isolation**: Key ist an Workspace des Users gebunden
- **RLS-Durchgriff**: Auth-Middleware setzt `app.current_user_id` + `app.current_workspace_id` -> PostgreSQL RLS filtert automatisch

## 3. Datenmodell

### 3.1 Neue Tabelle: `user_api_keys`

```sql
CREATE TABLE julyve_enterprise.user_api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES ki_entwicklung_test.users(id) ON DELETE CASCADE,
    workspace_id    UUID NOT NULL,

    -- Identifikation
    name            TEXT NOT NULL,
    key_prefix      TEXT NOT NULL,           -- erste 12 Zeichen zur UI-Anzeige
    key_hash        TEXT NOT NULL UNIQUE,    -- SHA-256(vollstaendiger Key)

    -- Berechtigung
    scopes          TEXT[] NOT NULL DEFAULT '{read}',

    -- Lebenszyklus
    expires_at      TIMESTAMPTZ NOT NULL,
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT scopes_valid CHECK (scopes <@ ARRAY['read','write','mcp']::text[])
);

CREATE INDEX idx_api_keys_hash ON julyve_enterprise.user_api_keys(key_hash) WHERE revoked_at IS NULL;
CREATE INDEX idx_api_keys_user ON julyve_enterprise.user_api_keys(user_id) WHERE revoked_at IS NULL;
```

### 3.2 Integration in bestehendes RLS

Die bereits aktiven RLS-Policies auf `architecture_nodes` nutzen `app.current_user_id`. Die API-Key-Auth setzt dieselbe GUC:

- `app.current_user_id` -> user_id aus der API-Key-Validierung
- `app.current_workspace_id` -> workspace_id aus der API-Key-Validierung
- `app.current_user_role` -> Rolle des Users (aus users-Tabelle)
- `app.current_user_acl_groups` -> ACL-Gruppen des Users

**Keine Aenderung an RLS-Policies noetig** -- die Filterung passiert bereits auf PostgreSQL-Ebene.

## 4. API-Endpoints

### 4.1 Key-Verwaltung (JWT-authentifiziert)

| Method | Path | Beschreibung |
|---|---|---|
| `POST` | `/api/auth/api-keys` | Neuen Key generieren (Body: name, scopes, expires_at) |
| `GET` | `/api/auth/api-keys` | Alle Keys des Users auflisten (ohne Klartext-Key) |
| `DELETE` | `/api/auth/api-keys/{id}` | Key widerrufen (soft-delete, revoked_at setzen) |

### 4.2 Key-Validierung (im Auth-Middleware)

```
Authorization: Bearer jve_pat_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Middleware erkennt `jve_pat_`-Prefix, validiert gegen key_hash, prueft expires_at > now() und revoked_at IS NULL, setzt dann RLS-GUCs.

### 4.3 MCP-Server-Kompatibilitaet

MCP-Server akzeptiert bereits `?token=` als Query-Param. API-Key kann direkt verwendet werden:

```
GET /mcp/v1/sse?token=jve_pat_xxxxx...
```

Wenn Key den Scope `mcp` hat, wird der SSE-Stream freigegeben.

## 5. Frontend / UI

### 5.1 Menuepunkt: "API Keys"

Neuer Menuepunkt im TopNav (Settings -> "API Keys" oder direkt als Tab).

### 5.2 API-Keys-Uebersicht

Tabelle mit Spalten:
- Name (z.B. "Hermes Agent")
- Scopes (read, write, mcp als Badges)
- Erstellt (Datum)
- Laeuft ab (Datum, rot wenn abgelaufen)
- Zuletzt genutzt (Datum/Uhrzeit)
- Loeschen-Button pro Zeile

Button: "+ Neuer Key"

### 5.3 "Neuer Key" Dialog

- **Name**: Freitext (z.B. "Hermes Agent")
- **Berechtigungen (Scopes)**:
  - [x] Lesen (read) -- Objekte abrufen, Reports, Diagramme
  - [ ] Schreiben (write) -- Objekte erstellen/aendern
  - [ ] MCP-Tools (mcp) -- Agent-Zugriff via MCP-Server
- **Ablaufdatum**: Date-Picker (max. 365 Tage)
  - Schnellauswahl: [30 Tage] [90 Tage] [180 Tage] [365 Tage]
- Buttons: [Abbrechen] [Key erstellen]

### 5.4 Show-Once Ergebnis

Nach Klick auf "Key erstellen":
- Warnung: "Dieser Key wird nur einmal angezeigt. Kopiere ihn jetzt und speichere ihn sicher."
- Key in Read-Only-Input-Feld (monospace)
- [In Zwischenablage kopieren] Button (Clipboard API)
- Verwendungshinweis: `Authorization: Bearer jve_pat_...` oder `?token=jve_pat_...`
- [Fertig] Button

### 5.5 Loeschung

- Klick auf "Loeschen" -> Bestaetigungsdialog "Key '{name}' wirklich widerrufen?"
- Nach Bestaetigung: revoked_at = now(), Key sofort invalide
- Zeile verschwindet aus Uebersicht

## 6. Auth-Middleware Erweiterung

### 6.1 Neue Logik

```python
schema, _, token = authz.partition(" ")

# Branch 1: API-Key (Prefix-basiert)
if token.startswith("jve_pat_"):
    user = await auth.verify_api_key(token)
    # Setzt RLS-GUCs: app.current_user_id, app.current_workspace_id, etc.
    # Prueft: key_hash, expires_at, revoked_at, scopes vs. endpoint

# Branch 2: JWT (bestehend)
elif schema.lower() == "bearer":
    auth.verify_token(token)

else:
    return 401
```

### 6.2 Scope-Enforcement

| Endpoint-Typ | Erforderlicher Scope |
|---|---|
| `GET /api/eam/*` | `read` |
| `POST/PUT/PATCH /api/eam/*` | `write` |
| `GET /mcp/v1/sse` + `POST /mcp/v1/messages` | `mcp` |
| `GET /api/auth/api-keys` | (immer, JWT-only -- Key-Verwaltung geht nicht mit API-Key) |

## 7. Zugriffsbegrenzung: "Nur Objekte dieses Users"

### 7.1 Wie es funktioniert

Die Plattform nutzt bereits PostgreSQL Row-Level-Security (RLS) mit 4 Policies:

1. **Read-Policy**: permitted_read_acl IS NULL OR permitted_read_acl && user_acl_groups + Workspace-Isolation
2. **Write-Policy**: Owner-Check (business_owner_id, data_owner_id, it_owner_id, ai_owner_id) oder Role-Check oder ACL-Group-Check
3. **Delete-Policy**: Nur org_super_admin und chief_architect
4. **Insert-Policy**: Workspace-Isolation

Wenn ein API-Key validiert wird, setzt die Middleware:

```sql
SET LOCAL app.current_user_id = '<user_id>';
SET LOCAL app.current_workspace_id = '<workspace_id>';
SET LOCAL app.current_user_role = '<rolle>';
SET LOCAL app.current_user_acl_groups = '<acl_groups>';
```

Der Agent sieht und modifiziert genau die Objekte, fuer die der User berechtigt ist. RLS filtert auf PostgreSQL-Ebene, nicht im Application-Layer.

### 7.2 Workspace-Isolation

API-Keys sind an den Workspace gebunden, in dem sie erstellt wurden. Ein Key fuer Workspace A kann nicht auf Workspace B zugreifen.

## 8. Implementierungs-Umfang

### Backend (Python/FastAPI)

| Datei | Aenderung |
|---|---|
| `auth.py` | `verify_api_key()`, `generate_api_key()` |
| `auth_middleware.py` | API-Key Branch in `dispatch()`, Scope-Check |
| `main.py` | 3 neue Endpoints (POST/GET/DELETE `/api/auth/api-keys`) |
| `database.py` | `user_api_keys` Tabelle (Migration) |

### Frontend (React/TypeScript)

| Datei | Aenderung |
|---|---|
| `ApiKeys.tsx` | NEU -- Uebersichtsseite, Generierungsdialog, Show-Once, Loeschung |
| `App.tsx` | Route `#/settings/api-keys` |
| `TopNav.tsx` | Menuepunkt "API Keys" |
| `api.ts` | API-Key CRUD-Funktionen |

### Datenbank

- `user_api_keys` Tabelle (wie in 3.1)
- Index auf `key_hash` fuer schnelle Lookup

## 9. Token-Format

```
jve_pat_aB3xK9mN2pQ7rStUvWxYz123456789abcdefghi

|      | └────── 32 Bytes Base64-URL (43 Zeichen) ──────┘
|      └── "pat" = Personal Access Token
└── "jve_" = Julyve Enterprise Prefix
```

- Gesamllaenge: 51 Zeichen
- Entropy: 256 Bit (32 Bytes CSPRNG)
- Speicherung: Nur SHA-256(full_key) in DB, key_prefix (erste 12 Zeichen) fuer UI-Anzeige

## 10. Abgrenzung zum Sovereign AI Gateway

| Feature | API-Key (dieses Konzept) | Sovereign AI Gateway (Sprint 3) |
|---|---|---|
| Zweck | Authentifizierung eines Agenten bei der Plattform | Multi-LLM-Routing fuer KI-Features |
| Richtung | Externer Agent -> Plattform API | Plattform -> Externe LLM-Provider |
| Auth | PAT validiert gegen DB-Hash | Provider-API-Keys (serverseitig) |
| Scope | User-Objekte via RLS | Token-Accounting pro Workspace |

Beide Systeme sind orthogonal: Ein Agent authentifiziert sich mit PAT, und wenn er eine KI-Funktion aufruft, routet das Gateway die Anfrage zum LLM-Provider.

---

## 11. Offene Fragen

1. **Maximale Anzahl Keys pro User?** Vorschlag: 10 aktive Keys
2. **Workspace-Auswahl bei Generierung?** Wenn User in mehreren Workspaces ist -- Key pro Workspace. Vorschlag: 1 Key = 1 Workspace
3. **IP-Whitelisting?** Optionaler extra-Schutz? Vorschlag: Phase 2, nicht im ersten Sprint
4. **Key-Naming-Konvention?** Vorschlag: Frei waehlbar, max. 50 Zeichen
5. **Audit-Log-Detailgrad?** Vorschlag: create/delete/last_used (kein pro-Request-Log)
