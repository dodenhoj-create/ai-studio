# Kapitel 15 — Workspace-Invite und Rollen-Delegation

**Objekt-ID:** `konzept-ws-invite-15` | **Typ:** konzept | **Status:** verfeinert | **Konzept-Version:** v009  
**Referenzierte Kernkonzepte:** `konzept-c4e3e9` (IDM-System), Kapitel 02 (UI-Konzept v008), Kapitel 04 (Multi-Tenant-Architektur & Zweistufiges RBAC)

---

## 15.1 Problem und Ziel

### Ist-Zustand (Lückenanalyse)
In der aktuellen Ausbaustufe von Julyve AI Studio (v008/v009) ist der Self-Service-Registrierungsprozess über `julyve.de` produktiv: Ein neuer Nutzer durchläuft den JML-Join-Prozess (`Joiner`), wobei im zentralen IDM (`julyve_enterprise.users`) ein Datensatz mit PII-Verschlüsselung (Migration 0020: `email_encrypted`, `name_encrypted`, `email_bidx`) angelegt und ein initialer Workspace aus dem Warm-Standby-Pool (`julyve_ws_pool_XX`) zugewiesen wird.

Für die kollaborative Arbeit innerhalb eines Mandanten existiert im AI Studio unter `/w/{workspace_slug}/settings/members` bereits die **Workspace-Members-Ansicht** inkl. UI zur Rollen-Delegation (`owner`, `admin`, `user`, `viewer`) und der Darstellung des Mitgliedsstatus (`aktiv`, `eingeladen`). 

Es besteht jedoch ein kritischer Bruch im Funktionsumfang:
1. **Fehlender Trigger im UI:** Der Hinweistext in der Members-Ansicht verweist auf *„Lade User unter Workspace einladen ein“*, es existieren jedoch weder ein Action-Button noch ein Modal-Formular zum Auslösen einer Einladung.
2. **Fehlende API-Orchestrierung:** Die AI-Studio-Backend-API bietet aktuell keinen Endpunkt (`POST /api/v1/workspaces/{workspace_id}/members/invite`), der eine Einladung entgegennimmt und an den JML-Joiner-Prozess des IDM delegiert.
3. **Unvollständige Status-Aggregation:** Die GET-Route der Workspace-Members filtert bzw. verknüpft den Status `invited` (ausstehende Passwort-Initialisierung im IDM bzw. ausstehende Einladungsannahme) nicht durchgängig mit der Tabelle `julyve_enterprise.workspace_memberships`.

### Zielbild
Ein Workspace-Owner (sowie berechtigte Workspace-Admins gemäß RBAC-Matrix) kann direkt auf der Workspace-Members-Seite über den Button **`+ User einladen`** Kollegen per E-Mail-Adresse und definierter Zielrolle (Default: `viewer`) in den aktuellen Workspace einladen. 

Die Implementierung erfindet keinen parallelen Auth-Mechanismus im AI Studio, sondern nutzt zwingend den bestehenden **IDM JML-Join-Prozess**. Das IDM übernimmt die PII-verschlüsselte Anlage (falls der Nutzer global noch nicht existiert), die Zuordnung zur `workspace_id`, die Generierung eines kryptografisch gesicherten Einladungs-/Passwort-Setzen-Tokens sowie den Versand der Transaktions-E-Mail.

---

## 15.2 Invite-Flow (JML Join-basiert)

Der Invite-Flow unterscheidet technisch zwei Pfade im IDM, die für den einladenden Workspace-Owner im Frontend transparent über denselben API-Aufruf abgewickelt werden:
* **Pfad A (New Global User / JML Joiner):** Die E-Mail-Adresse (geprüft über den deterministischen Blind-Index `email_bidx`) existiert noch nicht in `julyve_enterprise.users`. Das IDM legt den User im Status `invited` an, erzeugt die `workspace_membership` im Status `invited` und versendet eine E-Mail mit einem Link zum initialen Setzen des Passworts.
* **Pfad B (Existing Global User / JML Mover):** Der `email_bidx` existiert bereits als aktiver Nutzer im IDM (z. B. aus einem anderen Workspace). Das IDM legt lediglich den neuen Datensatz in `workspace_memberships` an (oder setzt ihn auf `invited`/`active` gemäß Policy) und versendet eine Benachrichtigungs-E-Mail mit direktem Link in den Workspace `/w/{workspace_slug}/chat`.

### Sequenz- und Architektur-Diagramm (Invite-Flow)

```
┌──────────────────┐          ┌────────────────────────┐          ┌────────────────────────┐          ┌──────────────────┐
│  AI Studio UI    │          │   AI Studio Backend    │          │      IDM Service       │          │   PostgreSQL     │
│ (Members Page)   │          │   (FastAPI / RBAC)     │          │ (JML / PII / Mailer)   │          │ (julyve_enterpr.)│
└────────┬─────────┘          └───────────┬────────────┘          └───────────┬────────────┘          └────────┬─────────┘
         │                                │                                   │                                │
         │ 1. Klick "+ User einladen"     │                                   │                                │
         │    POST /workspaces/{id}/invite│                                   │                                │
         │    {email, name, role:"viewer"}│                                   │                                │
         ├───────────────────────────────>│                                   │                                │
         │                                │ 2. _pruefe_zugriff()              │                                │
         │                                │    Prüfe Caller-Rolle (owner/adm) │                                │
         │                                │    Prüfe Role-Ceiling             │                                │
         │                                ├──────────┐                        │                                │
         │                                │<─────────┘                        │                                │
         │                                │                                   │                                │
         │                                │ 3. S2S-Call: POST /api/users/jml/join-invite                       │
         │                                │    Header: X-Service-Token + Caller-JWT                            │
         │                                │    Body: {email, name, ws_id, role, invited_by}                    │
         │                                ├──────────────────────────────────>│                                │
         │                                │                                   │ 4. Berechne email_bidx         │
         │                                │                                   │    (HMAC-SHA256 mit KMS-Pepper)│
         │                                │                                   ├───────────────────────────────>│
         │                                │                                   │    SELECT id, status FROM users│
         │                                │                                   │    WHERE email_bidx = $1       │
         │                                │                                   │<───────────────────────────────┤
         │                                │                                   │                                │
         │                                │                                   │ 5a. [User neu]: AES-256-GCM    │
         │                                │                                   │     Encrypt(email, name)       │
         │                                │                                   │     INSERT INTO users (invited)│
         │                                │                                   ├───────────────────────────────>│
         │                                │                                   │                                │
         │                                │                                   │ 5b. INSERT INTO                │
         │                                │                                   │     workspace_memberships      │
         │                                │                                   │     (status='invited', role)   │
         │                                │                                   ├───────────────────────────────>│
         │                                │                                   │                                │
         │                                │                                   │ 6. Generiere Invite-Token      │
         │                                │                                   │    (Redis TTL: 72h + DB-Hash)  │
         │                                │                                   │    Sende E-Mail (Async Queue)  │
         │                                │                                   ├──────────┐                     │
         │                                │                                   │<─────────┘                     │
         │                                │ 7. HTTP 201 Created               │                                │
         │                                │    {member_id, status: "invited"} │                                │
         │                                │<──────────────────────────────────┤                                │
         │ 8. HTTP 201 Created            │                                   │                                │
         │    UI-Update: Zeile "eingeladen"                                   │                                │
         │<───────────────────────────────┤                                   │                                │
         ┴                                ┴                                   ┴                                ┴
```

### JML-Integration im Detail
Nach Migration `0020` ist ein direkter SQL-Insert mit Klartext-E-Mail-Adressen in die Tabelle `julyve_enterprise.users` auf Datenbankebene unmöglich (Spalten `email` und `name` wurden zugunsten von `email_encrypted`, `name_encrypted` und `email_bidx` entfernt). Das AI Studio Backend darf daher **niemals** direkt schreibend auf `julyve_enterprise.users` zugreifen. Jede Einladung wird über den internen IDM-Endpunkt `/api/users/jml/join-invite` geroutet, der den KMS-gestützten Key Encryption Key (KEK) hält.

---

## 15.3 Rollen-Matrix bei Einladung

In Julyve AI Studio gilt das zweistufige RBAC-Modell (siehe Kapitel 04). Innerhalb eines Workspaces existieren die vier Rollen `owner`, `admin`, `user` und `viewer`. 

Bei der Einladung eines neuen Mitglieds gilt das **Prinzip der minimalen Rechtevergabe (Least Privilege)** sowie das **Eskalationsverbot (Privilege Escalation Prevention)**:
1. **Default-Rolle im UI und Backend:** `viewer` (Lesezugriff auf Inventory, Diagrams, Reports und Chat-Historie; keine Schreibrechte auf Architektur-Knoten oder Kanban-Tasks).
2. **Auswählbare Rollen bei Einladung:** Ein Einladender kann maximal die Rolle vergeben, die er selbst im Workspace innehat. Die Rolle `owner` kann nicht direkt im Invite-Dialog vergeben werden, sondern erfordert einen expliziten Ownership-Transfer durch einen bestehenden `owner` an ein bereits `aktives` Mitglied.

### Entscheidungstabelle: Berechtigungsmatrix für Einladungen (`_pruefe_invite_zugriff`)

*Hinweis gemäß IDM-Konvention: 1 Regel = 1 atomarer Pytest-Testfall.*

```
┌───────┬────────────────────┬──────────────────────┬───────────────────────┬──────────────────┬────────────────────────────────────────────┐
│ Regel │ Caller-Rolle (WS)  │ Ziel-Rolle (Invite)  │ Aktion                │ HTTP-Statuscode  │ Audit-Log / Fehlercode                     │
├───────┼────────────────────┼──────────────────────┼───────────────────────┼──────────────────┼────────────────────────────────────────────┤
│ R-01  │ owner              │ viewer               │ Invite / Resend       │ 201 Created      │ JML_INVITE_CREATED                         │
│ R-02  │ owner              │ user                 │ Invite / Resend       │ 201 Created      │ JML_INVITE_CREATED                         │
│ R-03  │ owner              │ admin                │ Invite / Resend       │ 201 Created      │ JML_INVITE_CREATED                         │
│ R-04  │ owner              │ owner                │ Invite                │ 422 Unproc. Ent. │ ERR_INVITE_OWNER_FORBIDDEN (Nur Transfer)  │
│ R-05  │ admin              │ viewer               │ Invite / Resend       │ 201 Created      │ JML_INVITE_CREATED                         │
│ R-06  │ admin              │ user                 │ Invite / Resend       │ 201 Created      │ JML_INVITE_CREATED                         │
│ R-07  │ admin              │ admin                │ Invite / Resend       │ 201 Created      │ JML_INVITE_CREATED                         │
│ R-08  │ admin              │ owner                │ Invite                │ 403 Forbidden    │ ERR_PRIVILEGE_ESCALATION                   │
│ R-09  │ user               │ * (beliebig)         │ Invite                │ 403 Forbidden    │ ERR_INSUFFICIENT_ROLE                      │
│ R-10  │ viewer             │ * (beliebig)         │ Invite                │ 403 Forbidden    │ ERR_INSUFFICIENT_ROLE                      │
│ R-11  │ * (Public WS)      │ * (beliebig)         │ Invite in Public WS   │ 403 Forbidden    │ ERR_PUBLIC_WS_READONLY (Ausnahme: SysAdmin)│
└───────┴────────────────────┴──────────────────────┴───────────────────────┴──────────────────┴────────────────────────────────────────────┘
```

### Berechtigungen der Ziel-Rollen im Workspace (Überblick für das UI-Dropdown)

| Rolle | Kurzbeschreibung im UI-Dropdown | Rechte im Tenant-Schema (`julyve_ws_{uuid_short}`) |
| :--- | :--- | :--- |
| **`viewer`** *(Default)* | Nur Lesezugriff auf Architektur, Diagramme & Berichte | `SELECT` auf `architecture_nodes`, `kanban_tasks`, `portals`, `reports`. Kein Sidecar-Write. |
| **`user`** | Standard-Mitarbeiter (Chat, Kanban, EA-Modellierung) | `SELECT`, `INSERT`, `UPDATE` auf Fachobjekte, A2A-Sidecar-Nutzung, eigene API-Keys verwalten. |
| **`admin`** | Workspace-Verwaltung & Mitglieder-Einladung | Wie `user` + Mitglieder einladen (`viewer`, `user`, `admin`), Rollen ändern, Integrationen verwalten. |
| **`owner`** | *(Nicht im Invite-Modal wählbar)* Vollzugriff & Billing | Wie `admin` + Workspace löschen, Credit-Ledger verwalten, `owner`-Rolle delegieren. |

---

## 15.4 Status-Flow (`eingeladen` -> `aktiv`)

Der Lebenszyklus einer Workspace-Mitgliedschaft wird in der Tabelle `julyve_enterprise.workspace_memberships` im Feld `status` (`ENUM: 'invited', 'active', 'expired', 'revoked', 'suspended'`) abgebildet und mit dem globalen Nutzerstatus in `julyve_enterprise.users` synchronisiert.

### Zustandsautomat (State Machine)

```
                                   [Owner/Admin klickt "+ User einladen"]
                                                     │
                                                     ▼
                    ┌─────────────────────────────────────────────────────────────────┐
                    │                        STATUS: invited                          │
                    │               (UI-Badge: "eingeladen" / Gelb)                   │
                    │   Token gültig für 72h | Kein Zugriff auf Tenant-Data-Schema    │
                    └───────┬────────────────────────┬────────────────────────┬───────┘
                            │                        │                        │
     [Klick auf E-Mail-Link │                        │ [TTL > 72h abgelaufen] │ [Owner klickt
      + Passwort gesetzt]   │                        │                        │  "Einladung widerrufen"]
                            │                        ▼                        │
                            │        ┌──────────────────────────────┐         │
                            │        │       STATUS: expired        │         │
                            │        │ (UI: "abgelaufen" / Orange)  │         │
                            │        └───────────────┬──────────────┘         │
                            │                        │                        │
                            │                        │ [Owner klickt          │
                            │                        │  "Erneut senden"]      │
                            │                        ├────────────────────────┐│
                            │                        │ (Neuer Token, TTL 72h) ││
                            ▼                        ▼                        │▼
            ┌───────────────────────────────┐        │        ┌───────────────┴──────────────┐
            │         STATUS: active        │        │        │       STATUS: revoked        │
            │  (UI-Badge: "aktiv" / Grün)   │        │        │ (Aus Membership entfernt /   │
            │ Vollzugriff gemäß RBAC-Rolle  │        │        │  Audit-Tombstone im IDM)     │
            └───────────────┬───────────────┘        │        └──────────────────────────────┘
                            │                        │
     [JML Leaver-Prozess /  │                        │
      Mitglied entfernen]   │                        │
                            ▼                        │
            ┌───────────────────────────────┐        │
            │       STATUS: suspended       │        │
            │ (Deaktiviert gemäß Audit-Regel│        │
            │  Kein hartes DELETE in users) │        │
            └───────────────────────────────┘        │
                            ▲                        │
                            └────────────────────────┘ (Zurück zu STATUS: invited)
```

### Details zu den Zustandsübergängen

1. **`invited` (Eingeladen):**
   * Der Datensatz in `workspace_memberships` besitzt `status = 'invited'`, `invited_by = {caller_user_id}`, `invited_at = NOW()` und `invite_expires_at = NOW() + INTERVAL '72 hours'`.
   * Solange der Status `invited` ist, blockiert die RLS-Policy (Row-Level Security) bzw. der API-Guard `_pruefe_zugriff` jeden Zugriff auf das Tenant-Data-Schema `julyve_ws_{uuid_short}`.
   * **Rollen-Änderung während `invited`:** Der Workspace-Owner kann die zugewiesene Rolle eines eingeladenen Nutzers bereits vor dessen Aktivierung in der Tabelle ändern (z. B. Korrektur von `user` auf `viewer`).
2. **`invited` $\rightarrow$ `active` (Aktivierung durch JML-Join-Completion):**
   * Der Eingeladene öffnet den Link aus der E-Mail (`https://idm.julyve.de/accept-invite?token=...` bzw. über die SSO-Fassade `https://aistudio.julyve.de/auth/accept-invite?token=...`).
   * **Fall A (Neuer Nutzer):** Der Nutzer vergibt ein Passwort (mind. 12 Zeichen, NIST-konform) und bestätigt optional seinen Namen. Das IDM setzt `users.status = 'active'`, speichert den Argon2id-Passwort-Hash, setzt `workspace_memberships.status = 'active'` sowie `joined_at = NOW()`, invalidiert den Einladungs-Token in Redis/PostgreSQL und stellt ein reguläres IDM-JWT (RS256, verifizierbar gegen IDM JWKS) aus.
   * **Fall B (Bereits aktiver Nutzer in anderem Workspace):** Nach Verifikation des Tokens (und ggf. bestehender SSO-Session oder Login) wird `workspace_memberships.status` sofort auf `'active'` gesetzt.
   * Nach erfolgreichem Abschluss erfolgt der HTTP-302-Redirect direkt auf die Standard-Startseite des Ziel-Workspaces: `/w/{workspace_slug}/chat` (siehe Kapitel 02.1).
3. **`invited` $\rightarrow$ `expired` (Ablauf nach 72 Stunden):**
   * Ein Einladungs-Token hat eine strikte Time-to-Live (TTL) von **72 Stunden**.
   * Wird der Token nicht eingelöst, wechselt der effektive Status (berechnet über `status = 'invited' AND invite_expires_at < NOW()`) auf `expired`.
   * Im UI wird neben dem Status-Badge `abgelaufen` die Aktion **`Erneut senden`** (`POST /api/v1/workspaces/{id}/members/{member_id}/resend-invite`) angeboten, welche den alten Token verwirft, einen neuen 72h-Token erzeugt und die E-Mail erneut versendet.
4. **`invited` $\rightarrow$ `revoked` (Widerruf der Einladung):**
   * Ein Owner oder Admin kann eine ausstehende Einladung jederzeit stornieren (`DELETE /api/v1/workspaces/{id}/members/{member_id}`).
   * Gemäß IDM-Audit-Regel (*Deaktivierung statt Löschen*) wird der Token sofort gesperrt und die Membership auf `revoked` gesetzt; hatte der globale User-Datensatz noch keinen anderen Workspace und war nie aktiv, verbleibt er als deaktivierter Tombstone-Eintrag ohne aktiven Login-Vektor.

---

## 15.5 E-Mail-Notification

Der Versand der Einladungs-E-Mail erfolgt asynchron über den Mailer-Worker des IDM-Systems, nachdem die Entschlüsselung bzw. Verwendung der Klartext-E-Mail im Arbeitsspeicher während des `/jml/join-invite`-Requests stattgefunden hat. Die E-Mail-Adresse wird niemals im Klartext in Log-Dateien oder Queue-Payloads persistiert (die Queue erhält entweder die `user_id` zur Just-in-Time-Entschlüsselung über den KMS-Key oder versendet direkt im Transaktionskontext).

### Aufbau des Einladungs-Links
```
https://aistudio.julyve.de/auth/invite?token={opaque_256bit_base64url_token}&ws={workspace_slug}
```
* Der `token` ist ein kryptografisch zufälliger 32-Byte-Wert (`secrets.token_urlsafe(32)`).
* In der Datenbank (`julyve_enterprise.workspace_invites`) wird ausschließlich der **SHA-256-Hash** des Tokens (`token_hash`) gespeichert. Selbst bei einem Datenbank-Leak können ausstehende Einladungen nicht übernommen werden.

### E-Mail-Template (Text/HTML-Struktur, Deutsch)

**Betreff:** `[Julyve AI Studio] {inviter_name} hat Sie in den Workspace „{workspace_name}“ eingeladen`

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ [J] JULYVE AI STUDIO                                                         │
├──────────────────────────────────────────────────────────────────────────────┤
│ Hallo {invitee_name_or_greeting},                                            │
│                                                                              │
│ {inviter_name} ({inviter_email_masked}) hat Sie eingeladen, dem Workspace    │
│ „{workspace_name}“ im Julyve AI Studio beizutreten.                          │
│                                                                              │
│   • Zugewiesene Rolle: {role_label} ({role_code})                            │
│   • Workspace-URL:     https://aistudio.julyve.de/w/{workspace_slug}/chat    │
│   • Gültigkeit:        72 Stunden (bis {expires_at_formatted} Uhr)           │
│                                                                              │
│ Um die Einladung anzunehmen und Ihr Passwort festzulegen, klicken Sie        │
│ bitte auf die folgende Schaltfläche:                                         │
│                                                                              │
│              ┌────────────────────────────────────────────────┐              │
│              │   Einladung annehmen & Passwort festlegen →    │              │
│              └────────────────────────────────────────────────┘              │
│                                                                              │
│ Falls Sie bereits ein Julyve-Konto besitzen, wird dieser Workspace nach      │
│ dem Klick direkt Ihrem bestehenden Konto hinzugefügt.                        │
│                                                                              │
│ Sicherheitshinweis: Dieser Link ist persönlich und nur einmalig verwendbar.  │
│ Wenn Sie diese Einladung nicht erwartet haben, können Sie diese E-Mail       │
│ gefahrlos ignorieren.                                                        │
├──────────────────────────────────────────────────────────────────────────────┤
│ Julyve Enterprise Identity Management (IDM) • Audit-Ref: {invite_audit_id}   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 15.6 UI-Komponenten

Die Benutzeroberfläche fügt sich nahtlos in das UI-Konzept v008 (Kapitel 02) ein. Die Seite ist unter `/w/{workspace_slug}/settings/members` (erreichbar über das Workspace-Dropdown in der globalen Top-Navigationsleiste oder unter `More ▾ -> Workspace-Mitglieder`) verankert.

### 15.6.1 Wireframe: Workspace-Members-Seite mit `+ User einladen`-Button

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [J] JULYVE AI STUDIO   💬 Chat | ⚡ AI Studio | 📋 Inventory | 📈 Reports | 📉 Diagrams | More ▾   🔍 [Suchen...     ] │
│ Workspace: AHD / GEHE Prod (/w/ahd-prod) ▾                                    [🔔 4] [✅ Seal: 68%] [📦 Vorlagen] [JD] │
├────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                                        │
│  Workspace-Mitglieder & Rollen-Delegation                                                       [ + User einladen ]    │
│  Verwalten Sie den Zugriff auf den Workspace „AHD / GEHE Prod“. Neue Mitglieder werden über                            │
│  das zentrale Julyve IDM eingeladen und erhalten eine E-Mail zum Setzen ihres Passworts.                               │
│                                                                                                                        │
│  ┌──────────────────────────────────────────────────┐  Filter: [ Alle Status (4) ▾ ]  [ Alle Rollen ▾ ]                │
│  │ 🔍 Mitglied nach Name oder E-Mail filtern...     │                                                                  │
│  └──────────────────────────────────────────────────┘                                                                  │
│                                                                                                                        │
│  ┌──────────────────────────────┬─────────────────────────────┬──────────────────┬──────────────────┬────────────────┐ │
│  │ NAME                         │ E-MAIL                      │ ROLLE            │ STATUS           │ AKTIONEN       │ │
│  ├──────────────────────────────┼─────────────────────────────┼──────────────────┼──────────────────┼────────────────┤ │
│  │ Julian D. (Sie)              │ julian@julyve.de            │ [ Owner      🔒] │ ● aktiv          │ —              │ │
│  ├──────────────────────────────┼─────────────────────────────┼──────────────────┼──────────────────┼────────────────┤ │
│  │ Yvonne M.                    │ yvonne@julyve.de            │ [ Admin      ▾ ] │ ● aktiv          │ [Entfernen]    │ │
│  ├──────────────────────────────┼─────────────────────────────┼──────────────────┼──────────────────┼────────────────┤ │
│  │ Harald K.                    │ harald@julyve.de            │ [ User       ▾ ] │ ◌ eingeladen     │ [Erneut senden]│ │
│  │                              │ Eingeladen vor 4 Std.       │                  │   (läuft ab 68h) │ [Widerrufen]   │ │
│  ├──────────────────────────────┼─────────────────────────────┼──────────────────┼──────────────────┼────────────────┤ │
│  │ — (Noch nicht gesetzt)       │ gast.architekt@partner.de   │ [ Viewer     ▾ ] │ ◌ eingeladen     │ [Erneut senden]│ │
│  │                              │ Eingeladen vor 10 Min.      │                  │   (läuft ab 71h) │ [Widerrufen]   │ │
│  └──────────────────────────────┴─────────────────────────────┴──────────────────┴──────────────────┴────────────────┘ │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 15.6.2 Wireframe: Invite-Modal (`WorkspaceInviteModal`)

```
┌──────────────────────────────────────────────────────────────────────────┐
│  User in Workspace „AHD / GEHE Prod“ einladen                      [ ✕ ] │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  E-Mail-Adresse *                                                        │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │ kollege@unternehmen.de                                             │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│                                                                          │
│  Name (optional)                                                         │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │ Dr. Markus Weber                                                   │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│  Wird im IDM AES-256-GCM-verschlüsselt gespeichert und in der            │
│  Einladungs-E-Mail zur persönlichen Ansprache genutzt.                   │
│                                                                          │
│  Rolle im Workspace *                                                    │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │ 👁️ Viewer (Standard) — Nur Lesezugriff auf Inventory & Diagramme ▾ │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│    ├─ 👁️ Viewer (Standard) — Nur Lesezugriff auf Inventory & Diagramme   │
│    ├─ 🛠️ User — Vollzugriff auf Chat, Kanban & Architektur-Modellierung  │
│    └─ 🛡️ Admin — Wie User + Mitglieder einladen & Rollen verwalten       │
│                                                                          │
│  ℹ️ Der Kollege erhält eine E-Mail mit einem 72 Stunden gültigen Link    │
│     zum Festlegen des Passworts (JML-Join-Prozess).                      │
│                                                                          │
│                                       [ Abbrechen ]  [ Einladung senden ]│
└──────────────────────────────────────────────────────────────────────────┘
```

### 15.6.3 Frontend-Implementierung (TypeScript / React)

```tsx
// frontend/src/features/workspaces/components/WorkspaceInviteModal.tsx
import React, { useState } from 'react';

export type WorkspaceRole = 'owner' | 'admin' | 'user' | 'viewer';
export type InvitableRole = Exclude<WorkspaceRole, 'owner'>;

export interface WorkspaceMemberDTO {
  membership_id: string;
  user_id: string;
  email: string;
  name: string | null;
  role: WorkspaceRole;
  status: 'active' | 'invited' | 'expired';
  invited_at: string | null;
  invite_expires_at: string | null;
  joined_at: string | null;
}

interface WorkspaceInviteModalProps {
  workspaceId: string;
  workspaceName: string;
  callerRole: WorkspaceRole;
  isOpen: boolean;
  onClose: () => void;
  onInviteSuccess: (newMember: WorkspaceMemberDTO) => void;
}

const ROLE_OPTIONS: Array<{
  value: InvitableRole;
  label: string;
  description: string;
}> = [
  {
    value: 'viewer',
    label: 'Viewer (Standard)',
    description: 'Nur Lesezugriff auf Inventory, Diagramme, Reports und Chat-Verläufe.',
  },
  {
    value: 'user',
    label: 'User',
    description: 'Arbeiten im Sidecar-Chat, Kanban-Tasks und EA-Modellierung.',
  },
  {
    value: 'admin',
    label: 'Admin',
    description: 'Mitglieder einladen, Rollen delegieren und Workspace konfigurieren.',
  },
];

export const WorkspaceInviteModal: React.FC<WorkspaceInviteModalProps> = ({
  workspaceId,
  workspaceName,
  callerRole,
  isOpen,
  onClose,
  onInviteSuccess,
}) => {
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [role, setRole] = useState<InvitableRole>('viewer'); // Striktes Default: viewer
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!isOpen) return null;

  const canInvite = callerRole === 'owner' || callerRole === 'admin';
  if (!canInvite) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setErrorMsg('Bitte geben Sie eine gültige E-Mail-Adresse ein.');
      return;
    }

    setIsSubmitting(true);
    try {
      const response = await fetch(
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/members/invite`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          credentials: 'include',
          body: JSON.stringify({
            email: normalizedEmail,
            name: name.trim() ? name.trim() : null,
            role,
          }),
        }
      );

      if (!response.ok) {
        const errBody = await response.json().catch(() => ({}));
        throw new Error(
          errBody.detail || `Einladung fehlgeschlagen (HTTP ${response.status})`
        );
      }

      const createdMember: WorkspaceMemberDTO = await response.json();
      setEmail('');
      setName('');
      setRole('viewer');
      onInviteSuccess(createdMember);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unbekannter Fehler');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="ws-invite-modal-title"
    >
      <div className="w-full max-w-lg rounded-lg border border-slate-700 bg-slate-900 p-6 text-slate-100 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <h2 id="ws-invite-modal-title" className="text-lg font-semibold">
            User in Workspace „{workspaceName}“ einladen
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-sm p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            aria-label="Schließen"
          >
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          {errorMsg && (
            <div
              role="alert"
              className="rounded-md border border-red-500/40 bg-red-950/50 p-3 text-sm text-red-200"
            >
              {errorMsg}
            </div>
          )}

          <div>
            <label htmlFor="invite-email" className="block text-sm font-medium text-slate-300">
              E-Mail-Adresse <span className="text-red-400">*</span>
            </label>
            <input
              id="invite-email"
              type="email"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="kollege@unternehmen.de"
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="invite-name" className="block text-sm font-medium text-slate-300">
              Name (optional)
            </label>
            <input
              id="invite-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Vor- und Nachname"
              maxLength={120}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
            <p className="mt-1 text-xs text-slate-400">
              Wird im IDM AES-256-GCM-verschlüsselt gespeichert.
            </p>
          </div>

          <div>
            <label htmlFor="invite-role" className="block text-sm font-medium text-slate-300">
              Rolle im Workspace <span className="text-red-400">*</span>
            </label>
            <select
              id="invite-role"
              value={role}
              onChange={(e) => setRole(e.target.value as InvitableRole)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
            >
              {ROLE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label} — {opt.description}
                </option>
              ))}
            </select>
          </div>

          <div className="rounded-md border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
            Der Kollege erhält über das Julyve IDM eine E-Mail mit einem 72 Stunden gültigen
            Link zum Festlegen des Passworts. Bis zur Bestätigung erscheint der Status als{' '}
            <span className="font-semibold text-amber-400">eingeladen</span>.
          </div>

          <div className="flex justify-end gap-3 border-t border-slate-800 pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="rounded-md border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              Abbrechen
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {isSubmitting ? 'Sende Einladung...' : 'Einladung senden'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
```

---

## 15.7 Backend-Endpoints

### 15.7.1 Datenbank-Erweiterung im Meta-Schema (`julyve_enterprise`)

Die bestehende Tabelle `julyve_enterprise.workspace_memberships` wird um die für das Einladungs-Tracking notwendigen Metadaten ergänzt (Migration `0024_workspace_invite_lifecycle.sql`):

```sql
-- Migration 0024: Workspace-Invite-Lifecycle & Token-Hash-Speicher
ALTER TABLE julyve_enterprise.workspace_memberships
    ADD COLUMN IF NOT EXISTS status VARCHAR(24) NOT NULL DEFAULT 'active'
        CHECK (status IN ('invited', 'active', 'expired', 'revoked', 'suspended')),
    ADD COLUMN IF NOT EXISTS invited_by UUID REFERENCES julyve_enterprise.users(id),
    ADD COLUMN IF NOT EXISTS invited_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS invite_expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS invite_token_hash CHAR(64),
    ADD COLUMN IF NOT EXISTS joined_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_ws_memberships_token_hash
    ON julyve_enterprise.workspace_memberships (invite_token_hash)
    WHERE status = 'invited' AND invite_token_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ws_memberships_ws_status
    ON julyve_enterprise.workspace_memberships (workspace_id, status);
```

### 15.7.2 API-Spezifikation (AI Studio Backend & IDM)

| Service | Methode & Pfad | Beschreibung | RBAC-Guard |
| :--- | :--- | :--- | :--- |
| **AI Studio** | `GET /api/v1/workspaces/{workspace_id}/members` | Liefert alle Mitglieder des Workspaces inkl. Status `active`, `invited` und `expired` (entschlüsselt über IDM-Projection/PII-Service). | `viewer`, `user`, `admin`, `owner` |
| **AI Studio** | `POST /api/v1/workspaces/{workspace_id}/members/invite` | Lädt einen Nutzer per E-Mail und Rolle (Default: `viewer`) in den Workspace ein; delegiert an IDM JML-Join. | `admin`, `owner` |
| **AI Studio** | `POST /api/v1/workspaces/{workspace_id}/members/{member_id}/resend-invite` | Erzeugt einen neuen 72h-Einladungs-Token für einen `invited`/`expired`-Eintrag und triggert den E-Mail-Versand erneut. | `admin`, `owner` |
| **AI Studio** | `PATCH /api/v1/workspaces/{workspace_id}/members/{member_id}/role` | Ändert die Rolle eines Mitglieds (funktioniert sowohl im Status `invited` als auch `active`; JML-Mover). | `admin`, `owner` |
| **AI Studio** | `DELETE /api/v1/workspaces/{workspace_id}/members/{member_id}` | Widerruft eine Einladung (`revoked`) oder deaktiviert die Mitgliedschaft (`suspended`; JML-Leaver). | `admin`, `owner` |
| **IDM** | `POST /api/users/jml/join-invite` | Interner/S2S JML-Joiner-Endpunkt: Berechnet `email_bidx`, verschlüsselt PII (`AES-256-GCM`), legt User + Membership im Status `invited` an und versendet Einladungs-Mail. | S2S + Caller-JWT (`admin`/`owner`) |
| **IDM** | `POST /api/auth/invite/accept` | Öffentlicher Endpunkt zum Einlösen des Einladungs-Tokens + initiales Setzen des Passworts; setzt Status auf `active`. | Public (Token-Hash-geschützt + Rate-Limit) |

### 15.7.3 Backend-Implementierung (Python / FastAPI)

```python
# backend/app/api/v1/endpoints/workspace_members.py
from datetime import datetime, timedelta, timezone
from enum import Enum
import hashlib
import secrets
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthenticatedUser, get_current_idm_user
from app.core.crypto_pii import compute_email_blind_index, decrypt_pii, encrypt_pii
from app.core.db import get_enterprise_db
from app.services.idm_mailer import enqueue_workspace_invite_email

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/members", tags=["workspace-members"])


class WorkspaceRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    USER = "user"
    VIEWER = "viewer"


InvitableRole = Literal["viewer", "user", "admin"]


class WorkspaceInviteRequest(BaseModel):
    email: EmailStr
    name: Optional[str] = Field(default=None, max_length=120)
    role: InvitableRole = Field(default="viewer", description="Default ist strikt viewer")


class WorkspaceMemberResponse(BaseModel):
    membership_id: UUID
    user_id: UUID
    email: str
    name: Optional[str]
    role: WorkspaceRole
    status: Literal["active", "invited", "expired"]
    invited_at: Optional[datetime]
    invite_expires_at: Optional[datetime]
    joined_at: Optional[datetime]


ROLE_HIERARCHY: dict[str, int] = {
    "viewer": 10,
    "user": 20,
    "admin": 30,
    "owner": 40,
}


async def _pruefe_workspace_zugriff(
    db: AsyncSession,
    workspace_id: UUID,
    caller_user_id: UUID,
    min_role: WorkspaceRole,
) -> tuple[str, str, bool]:
    """
    Prüft die aktive Mitgliedschaft des Callers im Ziel-Workspace.
    Gibt (caller_role, workspace_name, is_public_template_ws) zurück.
    """
    query = text("""
        SELECT wm.role, w.name, w.slug, COALESCE(w.is_public_gallery, FALSE) AS is_public
        FROM julyve_enterprise.workspace_memberships wm
        JOIN julyve_enterprise.workspaces w ON w.id = wm.workspace_id
        WHERE wm.workspace_id = :ws_id
          AND wm.user_id = :user_id
          AND wm.status = 'active'
    """)
    row = (await db.execute(query, {"ws_id": workspace_id, "user_id": caller_user_id})).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ERR_NO_ACTIVE_WORKSPACE_MEMBERSHIP",
        )

    caller_role: str = row["role"]
    if ROLE_HIERARCHY.get(caller_role, 0) < ROLE_HIERARCHY[min_role.value]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ERR_INSUFFICIENT_ROLE",
        )
    return caller_role, row["name"], bool(row["is_public"])


@router.get("", response_model=list[WorkspaceMemberResponse])
async def list_workspace_members(
    workspace_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_idm_user),
    db: AsyncSession = Depends(get_enterprise_db),
) -> list[WorkspaceMemberResponse]:
    """
    Liefert sowohl aktive als auch eingeladene (invited / expired) Mitglieder des Workspaces.
    Entschlüsselt PII-Felder (email_encrypted, name_encrypted) aus Migration 0020.
    """
    await _pruefe_workspace_zugriff(db, workspace_id, current_user.user_id, WorkspaceRole.VIEWER)

    rows = (
        await db.execute(
            text("""
                SELECT
                    wm.id AS membership_id,
                    wm.user_id,
                    wm.role,
                    wm.status AS raw_status,
                    wm.invited_at,
                    wm.invite_expires_at,
                    wm.joined_at,
                    u.email_encrypted,
                    u.name_encrypted
                FROM julyve_enterprise.workspace_memberships wm
                JOIN julyve_enterprise.users u ON u.id = wm.user_id
                WHERE wm.workspace_id = :ws_id
                  AND wm.status IN ('active', 'invited', 'expired')
                ORDER BY
                    CASE wm.status WHEN 'active' THEN 0 ELSE 1 END,
                    wm.invited_at DESC NULLS LAST
            """),
            {"ws_id": workspace_id},
        )
    ).mappings().all()

    now = datetime.now(timezone.utc)
    result: list[WorkspaceMemberResponse] = []

    for r in rows:
        effective_status: Literal["active", "invited", "expired"] = r["raw_status"]
        if (
            effective_status == "invited"
            and r["invite_expires_at"] is not None
            and r["invite_expires_at"] < now
        ):
            effective_status = "expired"

        decrypted_email = decrypt_pii(r["email_encrypted"])
        decrypted_name = decrypt_pii(r["name_encrypted"]) if r["name_encrypted"] else None

        result.append(
            WorkspaceMemberResponse(
                membership_id=r["membership_id"],
                user_id=r["user_id"],
                email=decrypted_email,
                name=decrypted_name,
                role=WorkspaceRole(r["role"]),
                status=effective_status,
                invited_at=r["invited_at"],
                invite_expires_at=r["invite_expires_at"],
                joined_at=r["joined_at"],
            )
        )

    return result


@router.post("/invite", response_model=WorkspaceMemberResponse, status_code=status.HTTP_201_CREATED)
async def invite_workspace_member(
    workspace_id: UUID,
    payload: WorkspaceInviteRequest,
    current_user: AuthenticatedUser = Depends(get_current_idm_user),
    db: AsyncSession = Depends(get_enterprise_db),
) -> WorkspaceMemberResponse:
    """
    Lädt einen Kollegen per E-Mail in den Workspace ein (JML-Join-Integration).
    Default-Rolle ist 'viewer'. Legt bei neuen Nutzern einen PII-verschlüsselten
    IDM-User im Status 'invited' an und versendet den Passwort-Setzen-Link.
    """
    caller_role, workspace_name, is_public = await _pruefe_workspace_zugriff(
        db, workspace_id, current_user.user_id, WorkspaceRole.ADMIN
    )

    if is_public:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ERR_PUBLIC_WS_READONLY",
        )

    # Eskalationsschutz: Caller darf keine Rolle vergeben, die über seiner eigenen liegt
    if ROLE_HIERARCHY[payload.role] > ROLE_HIERARCHY[caller_role]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ERR_PRIVILEGE_ESCALATION",
        )

    normalized_email = payload.email.strip().lower()
    email_bidx = compute_email_blind_index(normalized_email)

    # 1. Prüfe über deterministischen Blind-Index (Migration 0020), ob User im IDM existiert
    existing_user = (
        await db.execute(
            text("""
                SELECT id, status, name_encrypted
                FROM julyve_enterprise.users
                WHERE email_bidx = :bidx
                FOR UPDATE
            """),
            {"bidx": email_bidx},
        )
    ).mappings().first()

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=72)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    if existing_user is None:
        # JML Joiner-Pfad: Neuen globalen User mit PII-Verschlüsselung im Status 'invited' anlegen
        email_enc = encrypt_pii(normalized_email)
        name_enc = encrypt_pii(payload.name.strip()) if payload.name else None

        new_user_row = (
            await db.execute(
                text("""
                    INSERT INTO julyve_enterprise.users (
                        email_encrypted,
                        name_encrypted,
                        email_bidx,
                        status,
                        created_at
                    )
                    VALUES (:email_enc, :name_enc, :bidx, 'invited', :now)
                    RETURNING id
                """),
                {
                    "email_enc": email_enc,
                    "name_enc": name_enc,
                    "bidx": email_bidx,
                    "now": now,
                },
            )
        ).mappings().one()
        target_user_id: UUID = new_user_row["id"]
        resolved_name = payload.name.strip() if payload.name else None
    else:
        target_user_id = existing_user["id"]
        resolved_name = (
            decrypt_pii(existing_user["name_encrypted"])
            if existing_user["name_encrypted"]
            else (payload.name.strip() if payload.name else None)
        )

    # 2. Prüfe bestehende Membership im Workspace
    existing_membership = (
        await db.execute(
            text("""
                SELECT id, status
                FROM julyve_enterprise.workspace_memberships
                WHERE workspace_id = :ws_id AND user_id = :u_id
                FOR UPDATE
            """),
            {"ws_id": workspace_id, "u_id": target_user_id},
        )
    ).mappings().first()

    if existing_membership and existing_membership["status"] == "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ERR_MEMBER_ALREADY_ACTIVE",
        )

    if existing_membership:
        # Re-Invite bei Status 'invited', 'expired' oder 'revoked'
        membership_row = (
            await db.execute(
                text("""
                    UPDATE julyve_enterprise.workspace_memberships
                    SET role = :role,
                        status = 'invited',
                        invited_by = :invited_by,
                        invited_at = :now,
                        invite_expires_at = :expires_at,
                        invite_token_hash = :token_hash
                    WHERE id = :m_id
                    RETURNING id
                """),
                {
                    "role": payload.role,
                    "invited_by": current_user.user_id,
                    "now": now,
                    "expires_at": expires_at,
                    "token_hash": token_hash,
                    "m_id": existing_membership["id"],
                },
            )
        ).mappings().one()
    else:
        membership_row = (
            await db.execute(
                text("""
                    INSERT INTO julyve_enterprise.workspace_memberships (
                        workspace_id,
                        user_id,
                        role,
                        status,
                        invited_by,
                        invited_at,
                        invite_expires_at,
                        invite_token_hash
                    )
                    VALUES (
                        :ws_id,
                        :u_id,
                        :role,
                        'invited',
                        :invited_by,
                        :now,
                        :expires_at,
                        :token_hash
                    )
                    RETURNING id
                """),
                {
                    "ws_id": workspace_id,
                    "u_id": target_user_id,
                    "role": payload.role,
                    "invited_by": current_user.user_id,
                    "now": now,
                    "expires_at": expires_at,
                    "token_hash": token_hash,
                },
            )
        ).mappings().one()

    # 3. Audit-Log schreiben (keine Klartext-PII im Audit-Log, nur user_id + bidx-Präfix)
    await db.execute(
        text("""
            INSERT INTO julyve_enterprise.idm_audit_log (
                actor_user_id, target_user_id, workspace_id, event_type, metadata_json, created_at
            )
            VALUES (
                :actor, :target, :ws_id, 'JML_INVITE_CREATED',
                jsonb_build_object('role', :role, 'bidx_prefix', :bidx_prefix),
                :now
            )
        """),
        {
            "actor": current_user.user_id,
            "target": target_user_id,
            "ws_id": workspace_id,
            "role": payload.role,
            "bidx_prefix": email_bidx[:12],
            "now": now,
        },
    )

    await db.commit()

    # 4. E-Mail mit Einladungs-/Passwort-Setzen-Link versenden
    await enqueue_workspace_invite_email(
        recipient_email=normalized_email,
        recipient_name=resolved_name,
        inviter_name=current_user.display_name,
        workspace_name=workspace_name,
        role=payload.role,
        raw_invite_token=raw_token,
        expires_at=expires_at,
    )

    return WorkspaceMemberResponse(
        membership_id=membership_row["id"],
        user_id=target_user_id,
        email=normalized_email,
        name=resolved_name,
        role=WorkspaceRole(payload.role),
        status="invited",
        invited_at=now,
        invite_expires_at=expires_at,
        joined_at=None,
    )
```

---

## 15.8 Security und Datenschutz

### 1. PII-Verschlüsselung nach Migration 0020 (AES-256-GCM + Blind-Index)
* Auch für eingeladene Nutzer (`status = 'invited'`), die ihr Konto noch nicht aktiviert haben, gilt ausnahmslos der Datenschutz-Standard aus `konzept-c4e3e9`: Weder die E-Mail-Adresse noch der optionale Name dürfen im Klartext in `julyve_enterprise.users` oder `workspace_memberships` abgelegt werden.
* Die Dublettenprüfung beim Einladen erfolgt ausschließlich über den deterministischen Blind-Index `email_bidx = HMAC-SHA256(lower(trim(email)), KMS_PEPPER)`.
* Im `idm_audit_log` werden nur die `target_user_id` und die ersten 12 Hex-Zeichen des `email_bidx` protokolliert, niemals die Klartext-E-Mail.

### 2. Token-Kryptografie & Einmal-Einlösung (Single-Use)
* Der per E-Mail versendete Token besitzt 256 Bit Entropie (`secrets.token_urlsafe(32)`).
* In PostgreSQL wird lediglich `SHA-256(token)` (`invite_token_hash`) gespeichert.
* Beim Aufruf von `POST /api/auth/invite/accept` wird `invite_token_hash` in derselben Datenbank-Transaktion auf `NULL` gesetzt (`UPDATE ... SET status = 'active', invite_token_hash = NULL WHERE invite_token_hash = :hash AND status = 'invited' AND invite_expires_at > NOW()`). Ein Replay des Links ist ausgeschlossen.

### 3. Strikte Authentifizierungs-Hoheit beim IDM
* Gemäß IDM-Architektur (`konzept-c4e3e9`) sind AI-Studio-interne HS256-Tokens **nicht** für JML-Operationen gültig (führen zu HTTP `401 Unauthorized`).
* Sowohl das Auslösen der Einladung als auch das Setzen des Passworts und der darauffolgende Login-Flow laufen gegen die IDM-JWKS-verifizierten RS256-Tokens.

### 4. Rate-Limiting & Anti-Enumeration (Missbrauchsschutz)
* Um zu verhindern, dass ein kompromittierter Workspace-Account als Spam-Relay missbraucht wird, erzwingt Redis ein Sliding-Window-Rate-Limit auf `/members/invite` und `/resend-invite`:
  * Maximal **20 Einladungen pro Stunde** pro `workspace_id`.
  * Maximal **3 Resend-Vorgänge pro 24 Stunden** pro `membership_id`.
* Der öffentliche Endpunkt `/api/auth/invite/accept` ist per IP-basiertem Rate-Limit (10 Requests / Minute) gegen Brute-Force-Versuche abgesichert.

---

## 15.9 Cross-References

* **`konzept-c4e3e9` (IDM-System: JML + RBAC + PII-Verschlüsselung):** Definiert das Datenmodell nach Migration `0020` (`email_encrypted`, `name_encrypted`, `email_bidx`), die KMS-Schlüsselhierarchie, die JML-Prozesse (`Joiner`, `Mover`, `Leaver`) sowie die Audit-Regel (*Deaktivierung statt Löschen*). Kapitel 15 setzt direkt auf dem IDM-Joiner-Prozess auf.
* **Kapitel 02 (UI-Konzept v008 — 5-Haupt-Navigationen & URL-verankerter Workspace-Kontext):** Nach Annahme der Einladung und dem Setzen des Passworts leitet das IDM den neuen Nutzer direkt auf die URL-verankerte Standard-Startseite `/w/{workspace_slug}/chat` weiter.
* **Kapitel 04 (Multi-Tenant-Architektur, Public Workspace & Zweistufiges RBAC):** Definiert die Trennung zwischen dem Meta-Schema `julyve_enterprise` (enthält `users` und `workspace_memberships`) und dem Tenant-Data-Schema `julyve_ws_{uuid_short}`. Während beim initialen Self-Service-Register eines neuen Workspace-Owners ein Schema aus dem Warm-Standby-Pool (`julyve_ws_pool_01..10`) umbenannt wird, weist der Workspace-Invite aus Kapitel 15 dem eingeladenen Nutzer ein bereits existierendes Tenant-Schema zu. Für den `Public Workspace` (Vorlagen-Gallery) sind Einladungen durch reguläre Mandanten-Nutzer gesperrt (Regel `R-11`).
* **Kapitel 09 / Deployment-Konzept:** Gemäß IDM-Deployment-Vorgabe erfolgt das Ausrollen der Migration `0024` und der Invite-Endpunkte zwingend zuerst auf dem `avs-neo`/aistudio-Test-Stack gegen `postgresdb_test` vor der Freigabe für Produktion.

---

## 15.10 Implementation-Phasen

### Phase 1: Datenbank-Migration & IDM JML-Join-Invite-Erweiterung
* [ ] **Task 1.1:** Erstellen und Ausführen der Alembic-/SQL-Migration `0024_workspace_invite_lifecycle.sql` auf `postgresdb_test` (Erweiterung von `julyve_enterprise.workspace_memberships` um `status`, `invited_by`, `invited_at`, `invite_expires_at`, `invite_token_hash`, `joined_at`).
* [ ] **Task 1.2:** Implementierung des IDM-Endpunkts `POST /api/users/jml/join-invite` inkl. Blind-Index-Lookup (`email_bidx`) und AES-256-GCM-Verschlüsselung für neue Nutzer im Status `invited`.
* [ ] **Task 1.3:** Implementierung des öffentlichen IDM-Endpunkts `POST /api/auth/invite/accept` zum Verifizieren des `invite_token_hash`, Setzen des Argon2id-Passworts und Umschalten von `invited` auf `active`.

### Phase 2: AI-Studio Workspace-Members-API & Mailer-Integration
* [ ] **Task 2.1:** Erweiterung von `GET /api/v1/workspaces/{workspace_id}/members` um die Rückgabe von Mitgliedern im Status `invited` und `expired` inkl. PII-Entschlüsselung.
* [ ] **Task 2.2:** Implementierung von `POST /api/v1/workspaces/{workspace_id}/members/invite` und `POST .../resend-invite` inkl. RBAC-Entscheidungstabelle (`R-01` bis `R-11`) und Redis-Rate-Limiting.
* [ ] **Task 2.3:** Anbindung des asynchronen E-Mail-Versands (`enqueue_workspace_invite_email`) mit dem deutschen Einladungs-Template.

### Phase 3: Frontend UI (Workspace-Members-Seite & Accept-Invite-View)
* [ ] **Task 3.1:** Integration des Buttons **`+ User einladen`** im Header der Workspace-Members-Seite (`/w/{workspace_slug}/settings/members`), sichtbar für `owner` und `admin`.
* [ ] **Task 3.2:** Bau der Komponente `WorkspaceInviteModal.tsx` mit E-Mail-Validierung, optionalem Namensfeld und Rollen-Dropdown (Default: `viewer`).
* [ ] **Task 3.3:** Erweiterung der Members-Tabellenzeilen um die Status-Badges (`aktiv`, `eingeladen`, `abgelaufen`) sowie die Aktions-Buttons `Erneut senden` und `Widerrufen`.
* [ ] **Task 3.4:** Implementierung der Zielseite `/auth/invite` zum Setzen des Passworts mit anschließendem Auto-Redirect nach `/w/{workspace_slug}/chat`.

### Phase 4: Verifikation & Rollout (`postgresdb_test` $\rightarrow$ Prod)
* [ ] **Task 4.1:** Automatisierte Pytest-Suite für alle 11 Regeln der RBAC-Entscheidungstabelle (`R-01` bis `R-11`) sowie für den Token-Ablauf nach 72 Stunden.
* [ ] **Task 4.2:** End-to-End-Playwright-Test auf dem `avs-neo`/aistudio-Test-Stack (Owner lädt neuen User als `viewer` ein $\rightarrow$ Status `eingeladen` in Tabelle sichtbar $\rightarrow$ Token-Einlösung + Passwort-Vergabe $\rightarrow$ Status wechselt auf `aktiv`).
* [ ] **Task 4.3:** Produktions-Rollout nach erfolgreicher Test-Verifikation.

---

## ArchitekturEntscheide (ADs)

### AD-v009-15: Wiederverwendung des IDM JML-Join-Prozesses statt separater Invite-Tabellen im Tenant-Schema
* **Kontext:** Für Workspace-Einladungen könnte entweder eine isolierte Tabelle `pending_invites` im jeweiligen Tenant-Schema `julyve_ws_{uuid_short}` angelegt oder der zentrale JML-Join-Prozess im Meta-Schema `julyve_enterprise` (`users` + `workspace_memberships`) genutzt werden.
* **Entscheidung:** Alle Einladungen laufen zwingend über den JML-Join-Prozess des IDM. Ein neuer eingeladener Nutzer wird sofort als Datensatz mit `status = 'invited'` in `julyve_enterprise.users` (PII-verschlüsselt nach Migration 0020) und `julyve_enterprise.workspace_memberships` angelegt.
* **Begründung & Konsequenzen:**
  * Verhindert unverschlüsselte Klartext-E-Mail-Spalten in Tenant-Schemata (strikte Einhaltung von Migration 0020).
  * Ermöglicht es dem Workspace-Owner, bereits während des Status `eingeladen` die Rolle über dieselbe `membership_id` zu ändern oder Objekt-Ownerships vorzubereiten.
  * Kein zusätzliches Warm-Standby-Schema aus `julyve_ws_pool_01..10` wird verbraucht, da der eingeladene Nutzer direkt dem bestehenden Workspace zugeordnet wird.

### AD-v009-16: Striktes Default `viewer` und Ausschluss der Rolle `owner` beim Invite
* **Kontext:** Bei der Einladung eines neuen Kollegen muss eine initiale Workspace-Rolle zugewiesen werden.
* **Entscheidung:** Die Vorauswahl im Frontend-Modal und der Default-Parameter im Pydantic-Schema (`WorkspaceInviteRequest.role`) sind strikt auf `viewer` gesetzt. Die Rolle `owner` ist im Invite-Endpunkt technisch gesperrt (`HTTP 422 ERR_INVITE_OWNER_FORBIDDEN`).
* **Begründung & Konsequenzen:**
  * Erzwingt *Least Privilege by Default*: Ein versehentlicher Klick auf „Einladung senden“ ohne Rollenänderung gewährt lediglich Lesezugriff und keinen Zugriff auf das A2A-Sidecar oder das Löschen von Architektur-Knoten.
  * Die Übergabe der `owner`-Rolle bleibt ein expliziter zweistufiger Vorgang (erst Einladung + Aktivierung des Kontos, danach dedizierter Ownership-Transfer durch einen bestehenden Owner).

### AD-v009-17: Speicherung als SHA-256-Token-Hash mit 72 Stunden TTL
* **Kontext:** Einladungs-Links per E-Mail stellen einen sensitiven Authentifizierungs-Vektor dar, da sie das initiale Setzen des Passworts ohne vorheriges Passwort erlauben.
* **Entscheidung:** Der Einladungs-Token (256 Bit Entropie) wird nur in der ausgehenden E-Mail im Klartext übertragen; in `julyve_enterprise.workspace_memberships.invite_token_hash` wird ausschließlich der SHA-256-Hash mit einer Ablaufzeit (`invite_expires_at`) von 72 Stunden gespeichert und beim Einlösen atomar auf `NULL` gesetzt.
* **Begründung & Konsequenzen:**
  * Selbst ein vollständiger Lesezugriff auf die Datenbank erlaubt keinem Angreifer das Konstruieren gültiger Einladungs-URLs.
  * Abgelaufene Einladungen (`> 72h`) erfordern keinen manuellen Lösch- und Neuanlage-Prozess durch den Owner, sondern können mit einem Klick auf `Erneut senden` mit einem frischen Token reaktiviert werden.