# Kapitel 17 — Durchgängiges Workspace- und User-Binding für AI-Studio-Objekte (Filesystem) & EAM-Inventory (PostgreSQL)

**Objekt-ID:** `konzept-ws-binding-17` | **Typ:** konzept | **Status:** verbindlich | **Konzept-Version:** v010  
**Referenzierte Kernkonzepte:** Kapitel 04 (Multi-Tenant-Architektur & Zweistufiges RBAC), Kapitel 15 (`konzept-ws-invite-15`, Workspace-Invite), Kapitel 16 (`konzept-sso-16`, Zentraler SSO-Session-Broker), `konzept-c4e3e9` (IDM-System)

---

## 17.1 Problem und Ziel

### 17.1.1 Ist-Zustand: Zwei getrennte Objektwelten ohne gemeinsame Isolation
Das Julyve AI Studio operiert aktuell mit einer gespaltenen Persistenz- und Mandanten-Architektur. Während das EAM-Inventory strikt mandantenfähig aufgebaut ist, agiert das AI Studio auf Dateisystemebene vollständig global:

1. **Welt 1 — EAM-Inventory (PostgreSQL):** Architekturknoten (`architecture_nodes`), Kanten (`architecture_edges`) und Kanban-Tasks liegen physisch getrennt in Tenant-Data-Schemata (`julyve_ws_{uuid_short}`) und sind zusätzlich durch PostgreSQL Row-Level Security (RLS) abgesichert (vgl. Kapitel 04).
2. **Welt 2 — AI-Studio-Objekte (Filesystem):** Sämtliche Entwicklungsartefakte der Typen `idee`, `konzept`, `modul`, `code`, `test` und `prozess` liegen flach bzw. hierarchisch unter `/app/data/objekte/`. Die Metadaten-Dateien (`objekt.json`) besitzen weder ein Pflichtfeld `workspace_id` noch eine durchgängige `owner_user_id`.

Zusätzlich besteht ein kritischer Synchronisationsbruch zwischen dem Identity Management (IDM, vgl. Kapitel 16) und dem zentralen Enterprise-Meta-Schema:
* **Ungebundene Filesystem-Bestände:** Auf `PROD` existieren 43 Root-Projekte (`idee-*`), auf `TEST` 58 Root-Projekte mit insgesamt **2.408 Objekt-Verzeichnissen** ohne `workspace_id`. Jeder authentifizierte Nutzer sieht im AI Studio potenziell den gesamten globalen Objektbaum.
* **Leeres Meta-Schema:** Die zentralen Steuerungstabellen `julyve_enterprise.users`, `julyve_enterprise.workspaces` und `julyve_enterprise.workspace_memberships` im AI-Studio-Cluster sind leer.
* **Fehlende Workspace-Zuweisung im IDM:** Nutzer existieren ausschließlich in der IDM-Datenbank; 3 von 4 bestehenden IDM-Nutzern führen ein leeres Array `workspace_ids = []`.

```
+---------------------------------------------------------------------------------------------------+
|                        IST-ZUSTAND: GESPALTENE OBJEKTWELTEN & LEERES META-SCHEMA                  |
+---------------------------------------------------------------------------------------------------+

  [IDM Service (Port 8090)]                 [PostgreSQL: julyve_enterprise]
  - 4 User vorhanden                        - users:                 0 Zeilen (LEER!)
  - 3/4 User mit workspace_ids=[]           - workspaces:            0 Zeilen (LEER!)
            |                               - workspace_memberships: 0 Zeilen (LEER!)
            | (Kein Sync / Kein SSO-Token)
            v
  +-----------------------------------------+-----------------------------------------+
  | WELT 1: EAM-Inventory (PostgreSQL)      | WELT 2: AI-Studio-Objekte (Filesystem)  |
  +-----------------------------------------+-----------------------------------------+
  | Schema: julyve_ws_{uuid_short}          | Pfad: /app/data/objekte/{id}/objekt.json|
  | - architecture_nodes (RLS aktiv)        | - 43 (PROD) / 58 (TEST) Root-Projekte   |
  | - business_owner_id / it_owner_id       | - 2.408 Verzeichnisse gesamt            |
  | - Strikt Workspace-isoliert             | - KEINE workspace_id, global sichtbar!  |
  +-----------------------------------------+-----------------------------------------+
```

### 17.1.2 Zielbild: Durchgängiges Workspace- und User-Binding
Gemäß den verbindlichen Architekturvorgaben wird die Trennung der Mandantenisolation zwischen Filesystem und Datenbank vollständig aufgehoben:

1. **Default-Workspace-Garantie:** Jeder User erhält bei der Registrierung (JML-Joiner) deterministisch einen persönlichen bzw. unternehmensbezogenen Default-Workspace zugewiesen (`default_workspace_id NOT NULL`).
2. **Multi-Workspace-Berechtigung:** Ein User kann über `julyve_enterprise.workspace_memberships` Berechtigungen auf beliebig viele weitere Workspaces (inkl. implizitem Lesezugriff auf den Public Workspace `a1b2c3d4-0000-0000-0000-000000000001`, Kap. 4.2) besitzen.
3. **Kollaboration per Einladung:** Workspace-Owners und Admins können weitere Anwender ihrer Organisation in einen gemeinsamen Workspace einladen und rollenbasiert berechtigen (Kap. 15).
4. **Getrennte Domänen, identische Klammer:** AI-Studio-Objekte (Filesystem) und EAM-Knoten (PostgreSQL) bleiben technisch getrennte Domänenobjekte mit eigenem Lebenszyklus, teilen sich jedoch zwingend dieselbe Mandanten- und Eigentümerklammer.
5. **Lückenlose Zuordnungsinvariante:** Ausnahmslos jedes Objekt — sowohl im Filesystem (`objekt.json`) als auch im PostgreSQL-Schema — besitzt eine valide `workspace_id` (UUID v4) und gehört zu genau einem verantwortlichen User (`owner_user_id`).

> **Architekten-Entscheid `AD-v009-17-01` (Strikte Objekt-Invariante):**  
> Es existieren im gesamten System keine mandantenlosen („globalen“) oder herrenlosen Objekte. Ein Lese- oder Schreibzugriff auf ein AI-Studio-Objekt ohne gültige `workspace_id` und `owner_user_id` wird vom Backend-Service mit `HTTP 403 Forbidden` (bzw. `HTTP 500 Data Integrity Violation` im Audit-Modus) abgewiesen. Für Vorlagen dient ausschließlich der dedizierte Public Workspace (`a1b2c3d4-0000-0000-0000-000000000001`).

---

## 17.2 AI-Studio-Objekt-Modell (Filesystem)

### 17.2.1 Speicherung der Bindung in `objekt.json`
Die physische Verzeichnisstruktur unter `/app/data/objekte/` bleibt aus Gründen der Abwärtskompatibilität zu Build-Runnern, Git-Worktrees und relativen Pfadreferenzen unverändert flach bzw. baumartig über Eltern-Kind-Zeiger organisiert. Die Mandantenisolation erfolgt über das kanonische Metadaten-Manifest `objekt.json` in jedem Objektverzeichnis sowie einen darauf aufbauenden **PostgreSQL-Metadaten-Index** des AI-Studio-Backends (Single Source of Truth, siehe 17.6 Phase 3).

> **Architekten-Entscheid `AD-v009-17-05` (Filesystem-Isolation bei Agenten-/Runner-Zugriff):**
> Da AI-Agenten, Test-Runner (`pytest`) und Build-Prozesse direkt auf das OS-Filesystem zugreifen können (am FastAPI vorbei), muss die flache Struktur zwingend durch **Path-Jail-Validierung** im Tool-Executor abgesichert werden: Jeder Tool-Aufruf, der einen Dateipfad unter `/app/data/objekte/` enthält, wird against die `workspace_id` des auslösenden Nutzers validiert — ein Prozess aus Workspace A darf keine Verzeichnisse aus Workspace B lesen oder manipulieren. Zusätzlich müssen Prozesse, die **nutzergenerierten Code ausführen** (`pytest`, Build-Runner), auf OS-/Container-Ebene isoliert werden (z. B. `bubblewrap` / `bwrap --ro-bind` oder ephemärer Runner-Container, in den ausschließlich `/app/data/objekte/{projekt_baum_ids}` gemountet wird). Symlinks innerhalb von `/app/data/objekte/` sind verboten und werden vom Nightly-Audit (`audit_filesystem_workspace_binding.py` via `p.is_symlink()` + `rglob` für rekursive Checks) als `SYMLINK_VIOLATION` gemeldet. Mittelfristig ist ein physisches Sharding (`/app/data/workspaces/{workspace_id}/objekte/`) zu evaluieren.

Jede `objekt.json` für die sechs Kerntypen (`idee`, `konzept`, `modul`, `code`, `test`, `prozess`) wird verbindlich um den Block Ownership & Workspace erweitert:

```json
{
  "id": "idee-f8a9c2",
  "typ": "idee",
  "titel": "Kundenportal Self-Service",
  "status": "in_arbeit",
  "parent_id": null,
  "workspace_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "owner_user_id": "d290f1ee-6c54-4b01-90e6-d701748f0851",
  "created_by_user_id": "d290f1ee-6c54-4b01-90e6-d701748f0851",
  "eam_node_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "erstellt_am": "2026-04-06T09:15:00Z",
  "aktualisiert_am": "2026-04-06T10:42:11Z"
}
```

> **Architekten-Entscheid `AD-v009-17-02` (Vererbungsgesetz im Objektbaum):**  
> Ein Kind-Objekt (`konzept`, `modul`, `code`, `test`, `prozess`) erbt bei seiner Anlage **immer und unveränderlich** die `workspace_id` seines Eltern-Objekts (`parent_id`). Ein objektübergreifender Baum über Workspace-Grenzen hinweg (`parent.workspace_id != child.workspace_id`) ist strukturell verboten. Die `owner_user_id` eines Kind-Objekts wird initial auf den erstellenden Nutzer gesetzt (kann innerhalb desselben Workspaces an ein anderes Mitglied übertragen werden).

### 17.2.2 Objekt-Erstellung: Trigger, Context-Resolution und API-Call
Alle mutierenden Endpunkte des AI-Studio-Backends operieren unter einem strikten Workspace-Kontext. Der aktive Workspace wird über den HTTP-Header `X-Workspace-Id` (oder die Workspace-gescopte Route `/api/v1/workspaces/{workspace_id}/objekte`) übergeben und gegen das RS256-JWT des IDM (Kapitel 16) sowie `julyve_enterprise.workspace_memberships` geprüft.

**Ablauf bei `POST /api/v1/workspaces/{workspace_id}/objekte`:**
1. **Token- & Membership-Prüfung:** Extrahiere `sub` (`user_id`) aus dem OIDC-Access-Token. Prüfe in `julyve_enterprise.workspace_memberships`, ob `(workspace_id, user_id)` den Status `active` besitzt und die Rolle Schreibrechte erlaubt (`workspace_privilege IN ('owner', 'admin', 'member')` und `eam_role != 'stakeholder_viewer'`).
2. **Parent-Konsistenzprüfung:** Ist `parent_id != None`, lade `parent/objekt.json`. Stimmt `parent.workspace_id` nicht mit der Pfad-`workspace_id` überein, brich mit `HTTP 409 Conflict` (`CrossWorkspaceParentError`) ab.
3. **Atomarer Filesystem-Write:** Schreibe `objekt.json` mit `workspace_id = workspace_id` und `owner_user_id = current_user.id` mittels Write-Temp-and-Rename (`objekt.json.tmp` → `os.replace()`), um korrupte JSON-Stände bei konkurrierenden Agenten-Zugriffen auszuschließen.

```python
# AI Studio Backend: FastAPI Dependency & Objekt-Anlage (Python 3.12)
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/objekte")

class NeuesObjektRequest(BaseModel):
    typ: str  # idee | konzept | modul | code | test | prozess
    titel: str
    parent_id: str | None = None

@router.post("", status_code=status.HTTP_201_CREATED)
async def neues_objekt_anlegen(
    workspace_id: UUID,
    payload: NeuesObjektRequest,
    ctx: WorkspaceAuthContext = Depends(require_workspace_write_access),
    fs_repo: ObjektFilesystemRepository = Depends(get_fs_repo),
):
    if payload.parent_id is not None:
        parent = fs_repo.lade_objekt_ungefiltert(payload.parent_id)
        if parent is None or UUID(parent.workspace_id) != workspace_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Eltern-Objekt existiert nicht im Ziel-Workspace."
            )

    objekt = fs_repo.erstelle_objekt_atomar(
        typ=payload.typ,
        titel=payload.titel,
        parent_id=payload.parent_id,
        workspace_id=str(workspace_id),
        owner_user_id=str(ctx.user_id),
        created_by_user_id=str(ctx.user_id),
    )
    return objekt
```

### 17.2.3 Verhalten beim Klonen aus dem Public Workspace
Wird ein Template-Projekt aus dem Public Workspace (`a1b2c3d4-0000-0000-0000-000000000001`, Kap. 4.2) über `[📥 In meinen Workspace kopieren]` geklont, kopiert der Deep-Clone-Service neben dem PostgreSQL-`ltree`-Teilbaum synchron auch den zugehörigen Filesystem-Teilbaum unter neuen Objekt-IDs (`idee-{neu}` usw.) und schreibt in jeder geklonten `objekt.json` die `workspace_id` auf den Ziel-Workspace sowie `owner_user_id` auf den aufrufenden Nutzer um.

---

## 17.3 User-Workspace-Binding

### 17.3.1 Default-Workspace bei Registrierung (JML-Joiner)
Durchläuft ein neuer Nutzer den Self-Service-Registrierungsprozess (JML-Joiner), stellt das System atomar sicher, dass der Nutzer niemals ohne Workspace existiert:

1. **IDM-User-Anlage:** Anlage des Users in der IDM-Datenbank mit AES-256-GCM-verschlüsselten PII-Feldern (`email_encrypted`, `name_encrypted`, `email_bidx`).
2. **Enterprise-Sync & Pool-Claim:** In derselben verteilten Transaktion (bzw. synchronen S2S-Orchestrierung mit Saga-Compensation, siehe 17.3.4) wird:
   * der User-Stub (`id`, `default_workspace_id`, `status = 'active'`) in `julyve_enterprise.users` eingetragen,
   * ein vorbereitetes Schema aus dem Warm-Standby-Pool (`julyve_ws_pool_XX`, Kap. 4.1) in `< 1 ms` via `ALTER SCHEMA ... RENAME TO julyve_ws_{uuid_short}` zugewiesen,
   * der Workspace in `julyve_enterprise.workspaces` registriert (`owner_user_id = user.id`),
   * die initiale Mitgliedschaft in `julyve_enterprise.workspace_memberships` mit `workspace_privilege = 'owner'` und `eam_role = 'org_super_admin'` angelegt,
   * `users.default_workspace_id` auf diesen neuen Workspace gesetzt.

> **Architekten-Entscheid `AD-v009-17-06` (DDL-Zirkelbezug: DEFERRABLE INITIALLY DEFERRED):**
> `users.default_workspace_id NOT NULL` (FK auf `workspaces.id`) und `workspaces.owner_user_id NOT NULL` (FK auf `users.id`) bilden einen Zirkelbezug. Beide Foreign Keys müssen als `DEFERRABLE INITIALLY DEFERRED` angelegt werden, damit User und Workspace innerhalb einer `BEGIN ... COMMIT`-Transaktion in beliebiger Reihenfolge eingetragen werden können. Bei Löschung eines Workspaces muss `ON DELETE RESTRICT` greifen — der Workspace kann erst gelöscht werden, wenn alle User auf einen neuen Default-Workspace umgebunden wurden (siehe Leaver-Handling `AD-v009-17-04`).

> **Architekten-Entscheid `AD-v009-17-03` (Default-Workspace bei Einladungs-Joinern):**  
> Wird ein noch nicht registrierter Mitarbeiter direkt per Einladung (Kapitel 15, Pfad A — New Global User) in einen **bestehenden Firmen-Workspace** eingeladen, wird bei Annahme der Einladung genau dieser Firmen-Workspace als sein `default_workspace_id` gesetzt. Es wird kein überflüssiger leerer Schatten-Workspace aus dem Standby-Pool verbraucht. Ein eigener Workspace wird nur bei eigenständiger Self-Service-Registrierung ohne Invite-Token provisioniert.

### 17.3.2 Workspace-Memberships & Einladungs-Flow
Ein Nutzer besitzt genau einen `default_workspace_id` (für den initialen Redirect nach dem OIDC-Login über Kapitel 16: `/login` → `/w/{default_ws_slug}/studio`), aber $1..N$ Einträge in `julyve_enterprise.workspace_memberships`.

```
+-----------------------------------+       1 : N       +----------------------------------------+
| julyve_enterprise.users           |------------------>| julyve_enterprise.workspace_memberships|
+-----------------------------------+                   +----------------------------------------+
| PK id (UUID, identisch zu IDM sub)|                   | PK,FK workspace_id (UUID)              |
| FK default_workspace_id (NOT NULL)|                   | PK,FK user_id (UUID)                   |
|    status ('invited'|'active'|..) |                   |       workspace_privilege (Stufe 1)    |
|    created_at                     |                   |       eam_role (Stufe 2)               |
+-----------------------------------+                   |       status ('invited'|'active')      |
                  |                                     |       invited_by_user_id (UUID)        |
                  | 1 : N (als Owner)                   +----------------------------------------+
                  v                                                         |
+-----------------------------------+                                       | N : 1
| julyve_enterprise.workspaces      |<--------------------------------------+
+-----------------------------------+
| PK id (UUID)                      |
|    slug (UNIQUE, z.B. 'acme-prod')|
|    schema_name ('julyve_ws_...')  |
| FK owner_user_id (NOT NULL)       |
|    tier ('free'|'starter'|'team'|'business_cloud'|'enterprise_sovereign'|'public'|'internal')   |
+-----------------------------------+
```

Lädt ein `owner` oder `admin` eines Firmen-Workspaces über `POST /api/v1/workspaces/{workspace_id}/members/invite` (Kapitel 15.2) einen Kollegen ein:
1. Prüft das Backend das **Role-Ceiling** (ein `admin` darf maximal `admin`/`member` vergeben, niemals `owner`).
2. Delegiert an den IDM-Endpunkt `POST /api/users/jml/join-invite`.
3. Nach Passwort-Initialisierung (Pfad A) bzw. Direktannahme (Pfad B) wechselt der Status in `workspace_memberships` auf `active`. Der eingeladene User sieht ab sofort im Workspace-Switcher des AI Studios den gemeinsamen Firmen-Workspace und alle darin liegenden Filesystem-Objekte und EAM-Knoten.

### 17.3.3 Kanonisches Rollen-Mapping: IDM ↔ Plattform-Privileg ↔ EAM-Rolle ↔ AI Studio
Um Brüche zwischen den groben UI-/IDM-Einladungsrollen aus Kapitel 15 (`owner`, `admin`, `user`, `viewer`) und dem zweistufigen RBAC-Modell aus Kapitel 4.3 zu verhindern, gilt folgendes deterministisches Mapping:

| Invite-/UI-Kurzrolle (Kap. 15) | `workspace_privilege` (Stufe 1, Kap. 4.3) | Default `eam_role` (Stufe 2, Kap. 4.3) | Rechte auf AI-Studio-Objekte (Filesystem) |
| :--- | :--- | :--- | :--- |
| **`owner`** | `owner` | `org_super_admin` | Vollzugriff: Lesen, Erstellen, Bearbeiten, Löschen aller Objekte im Workspace; Ownership-Transfer; Workspace-Löschung. |
| **`admin`** | `admin` | `chief_architect` *(anpassbar)* | Lesen, Erstellen, Bearbeiten, Löschen aller Objekte im Workspace; Mitglieder einladen; Ownership-Transfer. |
|| **`user`** | `member` | `lead_developer` *(anpassbar)* | Lesen aller Objekte im Workspace; neue Objekte erstellen; **alle Objekte im Workspace bearbeiten** (ausgenommen Root-Projekte löschen); Löschen nur für eigene Entwürfe (`owner_user_id == sub`). Root-Projekte löschen darf nur `owner`/`admin`. |
| **`viewer`** | `member` | `stakeholder_viewer` | Strikter Read-Only-Zugriff auf alle Filesystem-Objekte (`GET /baum`, `GET /objekte/{id}`) im Workspace; kein Schreibzugriff. |
| *(Maschine)* | `service_account` | `lead_developer` | CI/CD- & Runner-Zugriff gemäß API-Key-Scope (Kap. 4.4); `owner_user_id` bei generierten Artefakten wird auf den auslösenden Auftraggeber oder Workspace-Owner gesetzt. |

> **Architekten-Entscheid `AD-v009-17-07` (Authoritative Membership-Source & JWT-Staleness):**
> `julyve_enterprise.workspace_memberships` ist zur Laufzeit die **autoritative Quelle** für Autorisierung — nicht ein potenziell veraltetes `workspaces`-Array im JWT-Claim. Ein User, der per Invite einem Workspace beitritt, hat bis zum Token-Refresh ein Access-Token ohne den neuen Workspace. Die Middleware prüft daher immer gegen `workspace_memberships` (Datenbank), nicht gegen JWT-Claims.

> **Architekten-Entscheid `AD-v009-17-08` (Tier-Enum Erweiterung):**
> Das `CHECK`-Constraint / Enum in `julyve_enterprise.workspaces.tier` umfasst verbindlich (v010-harmonisiert mit `AD-v010-01` & Kapitel 04/05): `'public'`, `'internal'`, `'free'`, `'starter'`, `'team'`, `'business_cloud'`, `'enterprise_sovereign'`.

### 17.3.4 Verteilte Transaktionssicherung (Saga-Pattern)

Die Schritte 17.3.1 (JML-Joiner: IDM-Anlage → Enterprise-Sync → Pool-Claim) und 17.4.2 (EAM-Bridge: Filesystem-Write ↔ PostgreSQL-Write) überschreiten Systemgrenzen (IDM-DB, AI-Studio-PostgreSQL, Filesystem). Über HTTP/REST gibt es keine 2-Phase-Commits. Daher gilt:

1. **Idempotente Compensation (Saga):** Jeder verteilt ausgeführte Schritt hat einen definierten Compensation-Handler, der bei Fehlschlag den Zustand wiederherstellt oder just-in-Time beim nächsten OIDC-Login nachprovisioniert (Outbox/Reconciliation-Loop).
2. **JML-Joiner-Fehler:** Bricht der S2S-Call nach IDM-User-Anlage ab (Netzwerk-Timeout, Pool-Schema leer), wird beim ersten OIDC-Login des Users just-in-Time provisisioniert (gültiges IDM-JWT ankomment → User in `julyve_enterprise.users` fehlt → Default-WS wird nachträglich angelegt).
3. **EAM-Bridge-Fehler:** Reihenfolge: erst Filesystem-Staging-Ordner schreiben, dann DB-Transaktion committen. Bei DB-Rollback Staging-Ordner löschen. Das Audit-Skript prüft zusätzlich **Cross-Store-Integrität** (jede `objekt.json.eam_node_id` existiert im Schema `julyve_ws_{short}`, und umgekehrt).

---

## 17.4 Objekt-Workspace-Verknüpfung (EAM-Bridge)

### 17.4.1 Getrennte Objekte, synchrone Mandanten- und User-Klammer
AI-Studio-Objekte und EAM-Knoten erfüllen komplementäre Aufgaben und werden **nicht** zu einer einzigen Datenstruktur verschmolzen:
* **AI-Studio-Objekt (Filesystem):** Repräsentiert den iterativen Software-Factory-Arbeitsstand (Prompts, Markdown-Konzepte, generierter Quellcode, Testläufe, Datei-Diffs).
* **EAM-Knoten (PostgreSQL `julyve_ws_{short}.architecture_nodes`):** Repräsentiert das regierte Enterprise-Architecture-Asset im TOGAF-/ArchiMate-Graphen (Lifecycle-State, Compliance-Sign-Offs, TCO, `ltree`-Hierarchie, Kanten zu Infrastruktur und Geschäftsprozessen).

### 17.4.2 Bidirektionale Verknüpfung über die EAM-Bridge
Wird aus einem AI-Studio-Projekt (`idee` oder `modul`) über die **EAM-Bridge** ein Architektur-Knoten publiziert (oder umgekehrt aus einem EAM-Knoten ein Entwicklungsprojekt im AI Studio abgeleitet), werden beide Welten über folgende Fremdschlüssel und Invarianten gekoppelt:

```
+--------------------------------------------+         EAM-Bridge         +-----------------------------------------------+
| AI Studio Objekt (Filesystem)              |  ( Strikte Invariante: )   | EAM Inventory Node (PostgreSQL)               |
| /app/data/objekte/idee-f8a9c2/objekt.json  |  ( WS_A  ===  WS_B     )   | Schema: julyve_ws_7c9e6679.architecture_nodes |
+--------------------------------------------+                            +-----------------------------------------------+
| id:             "idee-f8a9c2"              |<-------------------------->| ai_studio_object_id: "idee-f8a9c2"            |
| eam_node_id:    "9b1deb4d-3b7d-..."        |<-------------------------->| id:                  "9b1deb4d-3b7d-..."      |
| workspace_id:   "7c9e6679-7425-..."  [WS_A]|===========================>| (Implizit über Schema julyve_ws_7c9e6679)[WS_B]|
| owner_user_id:  "d290f1ee-6c54-..."        |--------------------------->| it_owner_id / business_owner_id: "d290f1ee-.."|
+--------------------------------------------+                            +-----------------------------------------------+
```

**Verbindliche Konsistenzregeln der EAM-Bridge (`AD-v009-17-04`):**
1. **Schema-Identität:** Ein Filesystem-Objekt mit `workspace_id = X` darf ausschließlich mit einem `architecture_node` im korrespondierenden Tenant-Schema `julyve_ws_{short(X)}` verknüpft werden. Cross-Tenant-Bridges sind ausgeschlossen.
2. **User-Propagation:** Bei der Erst-Synchronisation eines AI-Studio-Objekts in das EAM-Inventory wird `objekt.owner_user_id` automatisch als initialer `it_owner_id` (und sofern nicht anders angegeben als `business_owner_id`) in `architecture_nodes` sowie `node_ownership_assignments` eingetragen.
3. **Leaver-Handling (JML-Leaver):** Scheidet ein **Mitglied** (nicht Owner) aus dem Workspace aus (`status = 'disabled'` / Membership entfernt), bleiben seine Filesystem-Objekte und EAM-Knoten im Workspace erhalten. Ein JML-Leaver-Hook überträgt `owner_user_id` bzw. `it_owner_id` verwaister Objekte automatisch auf den `owner_user_id` des Workspaces (`julyve_enterprise.workspaces.owner_user_id`).
4. **Leaver-Handling für Workspace-Owner (`AD-v009-17-09`):** Scheidet der **Workspace-Owner** selbst aus (3-stufige Kaskade):
   * **Stufe 1 — Existiert ein aktiver `admin`?** → Automatischer Ownership-Transfer auf den dienstältesten `admin` des Workspaces (`workspaces.owner_user_id = admin.id`, `workspace_memberships` des alten Owners wird entfernt). Alle Objekte und EAM-Knoten des alten Owners bleiben im Workspace erhalten.
   * **Stufe 2 — Kein `admin`, aber aktive `member`?** → Entweder wird der JML-Leaver-Request mit `HTTP 409 Conflict` blockiert (*„Owner muss vor Deaktivierung einen Nachfolger ernennen oder Mitglieder entfernen“*) **ODER** der dienstälteste aktive `member` (`eam_role != 'stakeholder_viewer'`) wird automatisch zum `owner` hochgestuft.
   * **Stufe 3 — Weder `admin` noch aktive `member` (verwaister Workspace):** → Vor dem physischen `rm -rf` / `DROP SCHEMA` eine 14–30 Tage **Soft-Delete-Frist** (`status = 'pending_deletion'`) setzen, um versehentliche Leaver-Trigger im IDM abzufangen. Nach Ablauf der Frist: Workspace komplett löschen — inklusive aller Filesystem-Objekte, des PostgreSQL-Tenant-Schemas (`DROP SCHEMA CASCADE`) und der Workspace-Registry (`DELETE FROM julyve_enterprise.workspaces`). Der Default-Workspace aller verbleibenden Mitglieder wird auf ihren jeweiligen persönlichen Workspace umgebunden. Ein Lösch-Ereignis wird im `eam_audit_log` protokolliert.
5. **EAM-Bridge-Konsistenz bei Workspace-Transfer (`AD-v009-17-10`):** Wird ein Root-Baum per `POST /api/v1/admin/objekte/{root_id}/transfer-workspace` in einen anderen Workspace verschoben und die betroffenen Objekte besitzen bereits `eam_node_id`s, müssen die korrespondierenden EAM-Knoten samt Kanten per Cross-Schema-Transaktion (`INSERT INTO julyve_ws_{new}.architecture_nodes SELECT ... FROM julyve_ws_{old}...` gefolgt von `DELETE FROM julyve_ws_{old}...`) migriert werden. Die `ai_studio_object_id`-Referenz in `architecture_nodes` bleibt unverändert (nur die `workspace_id` im JSON wird umgebunden). Bei einem Transfer-Konflikt (z. B. Name kollidiert mit bestehendem Knoten im Zielschema) bricht die Transaktion atomar ab (`HTTP 409 Conflict`).

> **Architekten-Entscheid `AD-v009-17-09` (Workspace-Löschung bei Owner-Leaver ohne Nachfolger):**
> Ein Workspace-Owner, der ausscheidet, kann seinen Workspace nur dann an einen Nachfolger übergeben, wenn mindestens ein weiterer `admin` existiert. Gibt es keinen weiteren Admin, wird der Workspace **gelöscht** — nicht an einen Plattform-Admin oder in Quarantäne übertragen. Begründung: Ein Workspace ohne aktiven Owner ist ein verwaister Mandant; ein Plattform-Admin, der den Workspace übernimmt, würde zum ungewollten Owner fremder Unternehmensdaten. Konsequenz: Die Löschung ist irreversibel (Audit-Tombstone im `eam_audit_log`), aber die Daten waren nach Definition verwaist — der Owner hat das Unternehmen verlassen.

---

## 17.5 Migration bestehender Objekte (PROD: 43 / TEST: 58 Root-Projekte, 2.408 Verzeichnisse)

Da aktuell 2.408 Verzeichnisse ohne durchgängige `workspace_id` im Filesystem liegen und `julyve_enterprise` leer ist, erfolgt die Bestandsmigration über ein idempotentes, zweistufiges Migrations-Skript (`scripts/migrate_v009_workspace_binding.py`) mit verpflichtendem Dry-Run-Report vor dem produktiven Schreiblauf.

### 17.5.1 Identifikation und Zuordnungs-Heuristik (Kaskade)
Die Migration arbeitet strikt Top-Down von den Root-Projekten (`parent_id == null`, typischerweise `idee-*`) über den gesamten Objektbaum nach unten. Sobald das Root-Projekt einem Workspace und User zugeordnet ist, erben alle Kind- und Enkel-Verzeichnisse deterministisch dieselbe `workspace_id` (gemäß `AD-v009-17-02`).

Für jedes der 43 (PROD) bzw. 58 (TEST) Root-Projekte wendet der Migrator folgende **4-stufige Identifikations-Kaskade** an:

1. **Stufe 1 — Explizite Metadaten / Git-Blame / Ersteller-Spur:** Prüfe vorhandene Felder in `objekt.json` (`erstellt_von`, `autor`, `user_email`, `user_id`) oder Chat-/Session-Logs und matche diese über den Blind-Index `email_bidx` bzw. die User-UUID gegen die aus dem IDM synchronisierten User. Setze `owner_user_id = matched_user.id` und `workspace_id = matched_user.default_workspace_id`.
2. **Stufe 2 — EAM-Bridge-Rückschluss:** Besitzt das Objekt bereits eine `eam_node_id` (oder referenziert ein `architecture_node` in einem existierenden `julyve_ws_*`-Schema die `idee-*`-ID), wird der Workspace aus dem Schema-Namen und der User aus `it_owner_id` abgeleitet.
3. **Stufe 3 — Public-Template-Klassifikation:** Handelt es sich um ein offizielles Referenz-/Vorlagenprojekt (gemäß kuratierter Allowlist `PUBLIC_TEMPLATE_ROOT_IDS`), wird `workspace_id = 'a1b2c3d4-0000-0000-0000-000000000001'` (Public Workspace) und `owner_user_id = <Julian Dodenhoff Platform-Admin-UUID>` gesetzt.
4. **Stufe 4 — Quarantäne-Fallback für Unassigned-Objekte:** Kann ein Root-Projekt über Stufe 1–3 keinem User eindeutig zugeordnet werden, greift der Quarantäne-Mechanismus (siehe 17.5.2).

### 17.5.2 Behandlung von Unassigned-Objekten & verwaisten Teilbäumen
Objekte ohne klaren Eigentümer dürfen **weder** im Public Workspace landen (Gefahr von Datenlecks vertraulicher Konzepte) **noch** gelöscht werden:

* Es wird einmalig ein nicht-öffentlicher Administrations-Workspace **`"Legacy Quarantine (v009 Migration)"`** (`slug: legacy-quarantine`, `tier: internal`) angelegt.
* Als `owner_user_id` dieses Workspaces und aller darin abgelegten Unassigned-Objekte wird der Plattform-Owner (**Julian Dodenhoff**) eingetragen. Nur Plattform-Admins besitzen eine `workspace_membership` auf diesen Workspace.
* Verwaiste Kind-Objekte (`parent_id` zeigt auf ein nicht mehr existierendes Verzeichnis — *Broken Parent Link*) werden im Dry-Run markiert, mit einem synthetischen Quarantäne-Root oder `parent_id = null` repariert und ebenfalls in `legacy-quarantine` isoliert.
* Über einen Admin-Endpunkt (`POST /api/v1/admin/objekte/{root_id}/transfer-workspace`) können falsch oder in Quarantäne einsortierte Root-Bäume nachträglich samt aller Unterverzeichnisse atomar in den Ziel-Workspace eines Kunden verschoben werden.

### 17.5.3 Qualitätssicherung: Audit-Skript & SQL-Integritäts-Queries
Nach Abschluss der Migration muss die Anzahl ungebundener Objekte im Filesystem und in PostgreSQL exakt **`0`** betragen. Dies wird in die CI/CD- und Nightly-QA-Suite (`julyve_enterprise.qa_test_runs`) aufgenommen:

```python
# scripts/audit_filesystem_workspace_binding.py
import json
from pathlib import Path
from uuid import UUID

OBJEKTE_ROOT = Path("/app/data/objekte")

def audit_objekte(valid_workspace_ids: set[str], valid_user_ids: set[str]) -> list[str]:
    violations: list[str] = []
    objekt_dirs = [p for p in OBJEKTE_ROOT.iterdir() if p.is_dir()]

    manifest_cache: dict[str, dict] = {}
    for d in objekt_dirs:
        manifest_path = d / "objekt.json"
        if not manifest_path.exists():
            violations.append(f"MISSING_MANIFEST: {d.name}")
            continue
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_cache[d.name] = data

        ws_id = data.get("workspace_id")
        owner_id = data.get("owner_user_id")

        if not ws_id or ws_id not in valid_workspace_ids:
            violations.append(f"INVALID_OR_MISSING_WORKSPACE: {d.name} (ws={ws_id})")
        if not owner_id or owner_id not in valid_user_ids:
            violations.append(f"INVALID_OR_MISSING_OWNER: {d.name} (owner={owner_id})")

    # Prüfe Vererbungs-Invariante (AD-v009-17-02): Kind.workspace_id == Parent.workspace_id
    for obj_id, data in manifest_cache.items():
        parent_id = data.get("parent_id")
        if parent_id:
            parent = manifest_cache.get(parent_id)
            if not parent:
                violations.append(f"ORPHAN_PARENT_REF: {obj_id} -> {parent_id}")
            elif parent.get("workspace_id") != data.get("workspace_id"):
                violations.append(
                    f"CROSS_WORKSPACE_TREE: {obj_id} ({data.get('workspace_id')}) "
                    f"!= parent {parent_id} ({parent.get('workspace_id')})"
                )
    return violations
```

Ergänzende SQL-Audit-Query gegen `julyve_enterprise` zur Sicherstellung der User-Workspace-Vollständigkeit:

```sql
-- Muss 0 Zeilen liefern: Jeder aktive User braucht einen validen Default-Workspace + aktive Membership darauf
SELECT u.id AS user_id, u.default_workspace_id
FROM julyve_enterprise.users u
LEFT JOIN julyve_enterprise.workspaces w
       ON w.id = u.default_workspace_id
LEFT JOIN julyve_enterprise.workspace_memberships wm
       ON wm.workspace_id = u.default_workspace_id AND wm.user_id = u.id AND wm.status = 'active'
WHERE u.status = 'active'
  AND (u.default_workspace_id IS NULL OR w.id IS NULL OR wm.user_id IS NULL);
```

---

## 17.6 Implementation-Phasen

Die Umsetzung erfolgt kontrolliert in fünf sequenziellen Phasen auf `TEST` (`aistudio-test.julyve.de`) mit anschließender Abnahme vor dem Rollout auf `PROD` (`aistudio.julyve.de`).

> **Architekten-Entscheid `AD-v009-17-11` (Zero-Downtime-Cutover-Strategie):**
> Phase 2 (Migration) und Phase 3 (API-Härtung) müssen auf `PROD` in einem kurzen **Maintenance-Window (Read-Only-Mode)** gemeinsam ausgerollt werden. Würde Phase 2 laufen, während das alte Backend (ohne Phase 3) noch aktiv ist, erzeugen Nutzer im laufenden Betrieb weiterhin neue Objekte ohne `workspace_id`. Alternative: Phase 3 wird vorab im **Dual-Write-Mode** deployed (schreibt bereits `workspace_id`, filtert aber erst per Feature-Flag nach Abschluss von Phase 2).

```
[Phase 1: DB & IDM Sync] ──> [Phase 2: FS-Migration] ──> [Phase 3: Backend-Filter] ──> [Phase 4: UI-Scoping] ──> [Phase 5: QA-Gate]
 julyve_enterprise füllen     2.408 Verzeichnisse         baum / alleObjekte /          /w/{slug}/studio          0 Violations Audit
 Default-WS je IDM-User       mit ws_id + owner_id        neuesObjekt härten            Workspace-Switcher        E2E-Isolationstest
```

### Phase 1: `julyve_enterprise` befüllen (IDM-Reconciliation & Default-Workspaces)
1. **DDL-Härtung:** Ergänzung der Spalte `default_workspace_id UUID REFERENCES julyve_enterprise.workspaces(id)` in `julyve_enterprise.users`.
2. **Public Workspace Seed:** Sicherstellen, dass `a1b2c3d4-0000-0000-0000-000000000001` (`Public Vorlagen`, Schema `julyve_ws_a1b2c3d4`) in `julyve_enterprise.workspaces` eingetragen ist.
3. **IDM-Backfill-Job:** Auslesen aller 4 bestehenden User aus dem IDM (`julyve-idm-api:8090`). Für jeden User (insbesondere die 3 User mit `workspace_ids = []`):
   * Anlage des Eintrags in `julyve_enterprise.users`,
   * Zuweisung eines eigenen Default-Workspaces aus dem Warm-Standby-Pool (`julyve_ws_pool_XX`),
   * Eintrag von `workspace_privilege = 'owner'` / `eam_role = 'org_super_admin'` in `julyve_enterprise.workspace_memberships`,
   * Rückschreiben der zugewiesenen `workspace_ids` und `default_workspace_id` in die IDM-Datenbank, damit OIDC-Claims (Kapitel 16) konsistent sind.
4. **Quarantäne-Workspace anlegen:** Bereitstellung von `legacy-quarantine` für Phase 2.

### Phase 2: `workspace_id` und `owner_user_id` auf bestehenden AI-Studio-Objekten setzen
1. Ausführung von `migrate_v009_workspace_binding.py --dry-run` auf `TEST` (58 Root-Projekte / 2.408 Verzeichnisse) und manuelles Review der Zuordnungstabelle durch Julian Dodenhoff.
2. Backup von `/app/data/objekte/` (`tar -czf objekte_pre_v009_backup.tar.gz`).
3. Produktiver Lauf `--apply` mit atomarem Update aller `objekt.json`-Dateien.
4. Wiederholung desselben Prozesses für die 43 Root-Projekte auf `PROD`.

### Phase 3: API-Layer — Strikte `workspace_id`-Filterung & PostgreSQL-Index
1. **PostgreSQL-Metadaten-Index (Single Source of Truth):** Statt eines fehleranfälligen In-Memory-Index (Split-Brain bei Multi-Worker/Replicas) wird eine leichtgewichtige Index-Tabelle `fs_object_index` je Tenant-Schema (`julyve_ws_{short}.fs_object_index`: `objekt_id`, `workspace_id`, `owner_user_id`, `parent_id`, `type`, `title`, `updated_at`) als Single Source of Truth angelegt. Lesezugriffe lesen direkt aus PostgreSQL (`< 0.5 ms` pro indizierter Abfrage — kein lokaler Worker-RAM-Cache, der stale Data liefern könnte). Schreiboperationen aktualisieren PostgreSQL synchron. Bei Multi-Worker-Setups ist PostgreSQL die autoritative Quelle.
2. **Härtung aller Lese- und Schreiboperationen:**
   * `baum(workspace_id)`: Liefert ausschließlich Root-Objekte und Teilbäume, deren `objekt.workspace_id == workspace_id` entspricht.
   * `alleObjekte(workspace_id, typ?)`: Filtert strikt auf `workspace_id`.
   * `ladeObjekt(workspace_id, objekt_id)`: Prüft `objekt.workspace_id == workspace_id`; wirft andernfalls `HTTP 404 Not Found` (verhindert ID-Enumeration über fremde Mandanten).
   * `neuesObjekt(workspace_id, ...)`: Setzt zwingend `workspace_id` und `owner_user_id` aus dem validierten Auth-Context (siehe 17.2.2).
3. Abschaltung sämtlicher ungescopter Legacy-Routen (`/api/objekte` ohne Workspace-Bezug liefert `HTTP 410 Gone` bzw. wird zwingend über `X-Workspace-Id` validiert).

### Phase 4: Frontend — Workspace-scoped Projektliste & Switcher
1. **Routing & State:** Das AI Studio Frontend operiert durchgängig unter der URL-Struktur `/w/{workspace_slug}/studio` (analog zu `/w/{workspace_slug}/settings/members` aus Kapitel 15). Ruft der User `/` auf, leitet der Router automatisch auf `/w/{user.default_workspace_slug}/studio` weiter.
2. **API-Client-Interceptor (TypeScript):**

```typescript
// frontend/src/api/studioClient.ts
export async function fetchWorkspaceObjektBaum(workspaceId: string): Promise<ObjektNode[]> {
  const response = await apiClient.get<ObjektNode[]>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/objekte/baum`,
    { headers: { "X-Workspace-Id": workspaceId } }
  );
  return response.data;
}
```

3. **Workspace-Wechsel:** Wechselt der Nutzer oben links im Header über den Workspace-Switcher in einen zweiten Workspace (z. B. den per Invite geteilten Firmen-Workspace oder `"Public Vorlagen"`), wird der lokale Projektbaum-Cache invalidiert (`queryClient.invalidateQueries(['objekte', newWorkspaceId])`) und die Projektliste des Ziel-Workspaces neu geladen. Im Public Workspace werden alle Erstellungs- und Bearbeitungs-Buttons für Nicht-Admins ausgeblendet und durch **`[📥 In meinen Workspace kopieren]`** ersetzt.

### Phase 5: QA-Audit & Kontinuierliche Qualitätssicherung
1. Ausführung des Filesystem-Audits (`audit_filesystem_workspace_binding.py`) und der SQL-Audit-Queries auf `TEST` und `PROD` (Abnahmekriterium: **0 Verstöße**).
2. **Automatisierter Multi-Tenant-Penetrationstest (Playwright + Pytest):**
   * *Testfall 1 (Isolation):* User A legt in Workspace A `idee-geheim` an. User B (Mitglied in Workspace B) fragt `/workspaces/{ws_B}/objekte/baum` und direkt `/workspaces/{ws_B}/objekte/idee-geheim` sowie `/workspaces/{ws_A}/objekte/idee-geheim` ab → Erwartung: `idee-geheim` ist im Baum unsichtbar, Direktzugriffe enden mit `404` bzw. `403`.
   * *Testfall 2 (Kollaboration per Invite):* User A (Admin in Workspace A) lädt User B als `user` (`member` / `lead_developer`) in Workspace A ein (Kapitel 15). User B wechselt in Workspace A → Erwartung: `idee-geheim` ist sichtbar; User B legt darunter `konzept-1` an (`workspace_id == ws_A`, `owner_user_id == user_B`).
   * *Testfall 3 (EAM-Bridge-Konsistenz):* Synchronisation von `idee-geheim` ins EAM-Inventory → Erwartung: Knoten landet ausschließlich in `julyve_ws_{short(ws_A)}.architecture_nodes` mit `it_owner_id == user_A`.

#### Build-Block (t_262ebf4d, 21.12.2026): `objekte_index.workspace_id` — implementierte Scoping-Regel

Das implementierte System führt den Metadaten-Index REAL als global per Platform-Schema (`aistudio_test` / `aistudio_prod`, Tabelle `objekte_index`) — nicht als `fs_object_index` je Tenant-Schema wie oben skizziert. Die Mandanten-Klammer ist deshalb auf die Tabelle selbst zu legen; folgende Regeln gelten verbindlich für alle künftigen abgeleiteten Endpoints (Build-Blocks):

| Baustein | Regel |
| --- | --- |
| **Spalte** | `objekte_index.workspace_id TEXT NULL` (Migration 0026, idempotent `ADD COLUMN IF NOT EXISTS`; `database.init_schema()` heilt bei jedem Startup). NULL = Altbestand ohne nachweisbare Bindung. |
| **Write-Path** | Jeder Index-Write (`_pg_index_upsert`, `_pg_index_neuaufbau`, SQLite-Fallback, `migrate_index`) führt `workspace_id` aus `objekt.json` mit — der Index bleibt deckungsgleich zur Quelle (Flat-File ist Single Source of Truth). |
| **Bindungs-Auflösung** | Bindung eines Objekts = `workspace_id` seiner **Baum-Wurzel** (parent-Kette, Zyklus-sicher; §17.2.2-Vererbung). Kinder-Spalten dürfen veraltet sein (Verschieben von Teilbäumen) — aufgelöst wird zur **Leszeit**, nie gespeichert pro abgeleiteter Zeile. |
| **Lesepfad (abgeleitete Endpoints)** | `WHERE root-Bindung == angefragte workspace_id`, STRIKT. Der Legacy-Fallback der Primär-Lesepfade (`/api/objekte`, `baum`: „Wurzel ohne `workspace_id` = immer sichtbar“) gilt für abgeleitete Endpoints (**Landscape**) ausdrücklich **NICHT** — NULL-Bindung ist dort unsichtbar (AD-v009-17-01: kein mandantenloses Objekt). |
| **§19.3-Klammer** | Zusätzlich User-Zugriff auf die **Projekt-Wurzel** (viewer genügt zum Sehen; Wurzel ohne `projekt.json` = Altbestand, offen) — identisch zum API-Layer (`_pruefe_zugriff`), gecacht je Wurzel pro Request. |
| **UI** | Ein Workspace ohne sichtbare Ideen bekommt **gar keinen** 💡-Zweig (kein leerer Pseudo-Knoten); `stats.ideas` zählt nur sichtbare fachliche Objekte. |
| **Referenz** | `routers/eam.py::_landscape_idee_baum(conn, workspace_id, user)` — Vorlage für künftige Endpoints auf `objekte_index`. |