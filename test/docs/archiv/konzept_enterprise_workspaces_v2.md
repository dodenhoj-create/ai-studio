# Konzept: Enterprise Multi-Tenant Architektur & API-Keys

**Version:** 2.0 (Draft) | **Datum:** 07.11.2026 | **Status:** Zur Abstimmung

## 1. Julians Vorgabe

- Self-Registration erzeugt eigenen Workspace, an dem das Bezahllmodell haengt
- Owner kann User einladen als Admin/Member/Viewer
- Ggf. eigener Tablespace pro Enterprise

## 2. Schema-Isolation vs. Shared-Schema

### Aktuell: Shared-Schema mit RLS + HASH-Partitioning (16 Partitionen)

### Empfehlung: Hybrid-Modell

- **Solo/Small-Business (90%):** Shared-Schema `julyve_enterprise`, RLS filtert
- **Enterprise (10%):** Eigenes Schema `julyve_enterprise_{slug}`, RLS als Backup

**Tablespace** ist I/O-Optimierung (eigene Disken), nicht Tenant-Isolation. **Schema** ist das richtige Level: DROP SCHEMA = DSGVO-konforme Loeschung, pg_dump -n = per-Tenant-Backup.

**WICHTIG:** RLS muss auf FORCE gesetzt werden (aktuell `relforcerowsecurity = false`).

## 3. Workspace-Hierarchie

- **Owner** (Self-Registration): org_super_admin, zahlt Stripe-Abo, kann User einladen
- **Admin** (eingeladen): org_super_admin, kann User einladen
- **Member** (eingeladen): domain_archarchitect, Read + Write (Owner-basiert)
- **Viewer** (eingeladen): viewer, Read-only

## 4. API-Key = User-Proxy

Key erbt 1:1 die Rechte des Users (Rolle, Ownership, RACI). RLS filtert identisch. Agent kann niemals mehr als der User.

Scopes reduziert auf: `mcp_enabled` (ja/nein) — alles andere regelt RLS.

## 5. Datenmodell

- `julyve_enterprise.workspaces` (id, name, schema_name, owner_user_id, stripe_customer_id, tier, credits)
- `julyve_enterprise.workspace_memberships` (workspace_id, user_id, role, invited_by)
- `julyve_enterprise.user_api_keys` (user_id, workspace_id, name, key_hash, mcp_enabled, expires_at)

Subscription verschiebt von User-Level auf Workspace-Level.

## 6. Bezahllmodell

| Tier | Preis | Credits | Max User | Eigenes Schema |
|---|---|---|---|---|
| Starter | 49€ | 200 | 1 (Solo) | Nein |
| Professional | 149€ | 600 | 5 | Nein |
| Business | 399€ | 1.800 | 25 | Nein |
| Enterprise | 999€ | 5.000 | unbegrenzt | Ja |

Credits sind Workspace-global (alle Member teilen sich).

## 7. UI

Settings-Bereich: Profil, API Keys, Workspace (Mitglieder, Einladen, Abrechnung, AI-Routing).

## 8. Implementierung: 4 Phasen

1. Workspace-Modell (Fundament) — Tabellen, Self-Reg, Stripe, RLS FORCE
2. API-Keys (User-Proxy) — Tabelle, Middleware, UI
3. Workspace-Management UI — Mitglieder, Einladen, Billing
4. Enterprise Schema-Isolation — CREATE SCHEMA, Migration, search_path

## 9. Offene Fragen

1. Solo-Workspace-Name automatisch? -> "Mein Workspace"
2. User in mehreren Workspaces? -> Ja, API-Key pro Workspace
3. Credits-Reset monatlich? -> Ja
4. Abo-Kuendigung? -> Read-only 90 Tage, dann Loeschung
5. Member-Limit pro Tier durchsetzen? -> Ja
6. Eigenes Schema ab Enterprise-Tier? -> Ja
