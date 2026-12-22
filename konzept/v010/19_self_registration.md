# Kapitel 18 — Self-Registration und JML-Lebenszyklus

**Objekt-ID:** `konzept-self-reg-19` | **Typ:** konzept | **Status:** Entwurf | **Konzept-Version:** v010
**Referenzierte Kernkonzepte:** `konzept-c4e3e9` (IDM-System: JML + RBAC + PII), Kapitel 15 (Workspace-Invite), Kapitel 16 (Zentraler SSO-Broker), Kapitel 04 (Multi-Tenant, §5.1 Registrierung)

---

## 18.1 Problem und Ziel

### Ist-Zustand

Die Self-Registration existiert in zwei parallelen, nicht integrierten Wegen:

1. **Legacy-Register (`POST /api/auth/register` im AI Studio):** Legt den User in `aistudio_prod.users` an (Passwort-Hash, E-Mail-Bidx), erzeugt einen Workspace aus dem Warm-Standby-Pool und setzt die Owner-Membership. Sendet — wenn `KI_MAIL_ENABLED=true` — eine Verifizierungs-Mail. Erstellt **keinen** User im IDM (`julyve_enterprise.users`).

2. **IDM-SSO Auto-Provisioning (`login_via_idm()` in `idm_sso.py`):** Ein Nutzer loggt sich über das IDM ein (OIDC). `login_via_idm()` sucht den User per `email_bidx` in `julyve_enterprise.users`. Findet er keinen, legt er ihn über `auth.register()` an (Auto-Provisioning, `KI_IDM_AUTO_PROVISION=true`). Findet er ihn, gibt er ein Studio-Token zurück.

**Der Bruch:** Die beiden Tabellen `aistudio_prod.users` (3 Zeilen, Legacy) und `julyve_enterprise.users` (20 Zeilen, IDM) sind nicht gesynct. Ein User kann in der einen Tabelle stehen, ohne in der anderen zu existieren — und umgekehrt. Das erklärt die Lücke, die Julian festgestelt hat: Sein Konto `b9be87fc…` existiert in beiden Tabellen, aber die Workspace-Zuordnung stamtmt aus `julyve_enterprise.workspace_memberships`, und dort ist sein Default-Workspace `953768bf…` (Mein Workspace) eingetragen — nicht der Workspace „ahd", den er im Browser sieht.

### Zielbild

Ein einheitlicher Self-Service-Registrierungsflow, der den JML-Join-Prozess des IDM nutzt und Studio-User + Workspace atomar anlegt. Die Legacy-`register()`-Route bleibt für Dev/Test erhalten, wird aber für produktive Nutzer an das IDM delegiert.

---

## 18.2 Self-Registration-Flow (Zielbild)

### Ablauf

```
┌──────────────┐     ┌──────────────────┐     ┌──────────────┐     ┌──────────────┐
│  Nutzer      │     │  julyve.de /     │     │  IDM Service  │     │  PostgreSQL │
│  (Browser)   │     │  AI Studio UI    │     │  (JML/PII)    │     │  (IDM+Studio) │
└──────┬───────┘     └────────┬─────────┘     └──────┬───────┘     └──────┬───────┘
       │                        │                      │                    │
  1. Klick "Registrieren"     │                      │                    │
     {Name, E-Mail, Passwort}  │                      │                    │
       ├──────────────────────>│                      │                    │
       │                      │ 2. POST /api/auth/   │                    │
       │                      │    register           │                    │
       │                      │  3. _pg_finde_user_   │                    │
       │                      │    by_email(bidx)      │                    │
       │                      │    → 409 Duplikat    │                    │
       │                      │    ODER 201 neu     │                    │
       │                      ├─────────────────────>│                    │
       │                      │                      │ 4. JML Joiner:       │
       │                      │                      │  POST /api/users/     │
       │                      │                      │  jml/join-invite     │
       │                      │                      │  5. User + PII +     │
       │                      │                      │  Membership in       │
       │                      │                      │  julyve_enterprise  │
       │                      │                      │  .users + worksp.    │
       │                      │                      │  _memberships        │
       │                      │<─────────────────────│  (Status=invited) │
       │                      │                      │  6. Mail mit Link     │
       │                      │                      │  zum Passwort-Setzen │
       │<─────────────────────│                      │                    │
  7. Klick im Mail-Link     │                      │                    │
       ├──────────────────────>│                      │                    │
       │                      │ 8. GET /verify?     │                    │
       │                      │    token=…           │                    │
       │                      │  9. User → verified  │                    │
       │                      │    Workspace → active │                    │
       │                      │    Membership →      │                    │
       │                      │    active + owner    │                    │
       │                      │<──────────────────   │                    │
  10. Login → JWT +       │                      │                    │
      Workspace-Switcher    │                      │                    │
       │<─────────────────────│                      │                    │
```

### Schritte im Detail

1. **Nutzer klickt „Registrieren"** auf der Login-Maske (Tab existiert bereits in `LoginDialog.tsx`).
2. **AI Studio Backend** nimt `POST /api/auth/register` entgegen (`{name, email, password}`).
3. **Duplikat-Pruefung** per `email_bidx` (HMAC-SHA256-Blind-Index) in `julyve_enterprise.users` — nicht nur in `aistudio_prod.users`.
4. **JML Joiner-Aufruf:** Das AI Studio Backend ruft den IDM-Endpunkt `POST /api/users/jml/join-invite` auf (S2S, mit Service-Account-Token). Das IDM legt:
   - Den User in `julyve_enterprise.users` mit PII-Verschlüsselung (AES-256-GCM, `email_encrypted`, `name_encrypted`, `email_bidx`).
   - Eine `workspace_membership` im Status `invited`.
   - Versendet eine Transaktions-Mail mit Link zum Setzen des Passworts.
5. **Fallback (Test/Dev):** Ist `KI_MAIL_ENABLED=false`, wird der User direkt als `verified=True` angelegt (kein Mailversand). Das Passwort aus dem Register-Formular wird gesetzt.
6. **Verifizierung:** Nutzer klickt den Link in der Mail → `GET /api/auth/verify?token=…` → setzt `verified=True`, `accepted_at=NOW()`, Membership auf `active`.
7. **Erster Login:** Nutzer meldet sich an → `POST /api/auth/login` (oder OIDC über IDM) → erhält JWT mit `user_id`, `workspaces`-Liste.
8. **Workspace-Aktivierung:** Beim Übergang `invited → active` wird der Workspace aus dem Warm-Standby-Pool endgültig zugewiesen (`ALTER SCHEMA julyve_ws_pool_XX RENAME TO julyve_ws_{uuid_short}`).

---

## 18.3 JML-Lebenszyklus (Joiner · Mover · Leaver)

### Joiner (User-Erstellung)

- **Auslöser:** Self-Registration (§19.2) oder Workspace-Invite (Kapitel 15, R-01…R-07).
- **IDM-Aktion:** Legt User + PII + Membership an, versendet Mail.
- **Studio-Aktion:** Auto-Provisioning bei erstem OIDC-Login (falls über `register()` angestossen, ohne das IDM zwischenzeitlich anzurufen).

### Mover (Rollen-Änderung / Workspace-Wechsel)

- **Auslöser:** Workspace-Owner ändert die Rolle eines Mitglieds (`PATCH /api/auth/workspaces/{ws_id}/members/{user_id}`).
- **IDM-Aktion:** JML-Mover aktualisiert die Rolle in `workspace_memberships`.
- **Studio-Aktion:** RBAC-Gate prüft Caller-Rolle, _set_rls_gucs übernimmt die neue Rolle.

### Leaver (Deaktivierung / Löschung)

- **Auslöser:** User klickt „Abmelden" (Self-Service) oder Admin löst Leaver-Workflow im IDM aus.
- **IDM-Aktion:** Setzt `status = deactivated` in `julyve_enterprise.users`; Refresh-Token wird `invalid_grant` (HTTP 401).
- **Studio-Aktion:** Back-Channel-Logout invalidiert die Studio-Session; bei näachstem Request → 401 → Logout.
- **Löschung (Hard Delete):** Nach Ablauf einer Karenzzeit (DSGVO-konform): `DELETE` auf `aistudio_prod.users` UND `julyve_enterprise.users`. Workspace-Schema wird geDROPed (per `workspace_lifecycle_mails`-Job).

---

## 18.4 Implementierungs-Lücken

| Lücke | Ist-Zustand | Ziel-Zustand |
|-------|-------------|-------------|
| `register()` legt nur in `aistudio_prod.users` an | Kein IDM-User | `register()` ruft JML Joiner auf, legt in beiden Tabellen an |
| Kein Sync zwischen `aistudio_prod.users` und `julyve_enterprise.users` | Drift, doppelt angelegte User | `julyve_enterprise.users` wird Single Source of Truth; `aistudio_prod.users` wird migriert oder abgeschaltet |
| Workspace-Erstellung in `register()` ohne Warm-Standby-Pool | `CREATE SCHEMA` bei jeder Registration | Warm-Standby-Pool (§19.2 Schritt 8) |
| `get_user_by_email()` sucht in `aistudio_prod.users` | Legacy-User ohne IDM-Entry | Einheitliches Lookup per `email_bidx` in `julyve_enterprise.users` |
| Keine Rate-Limiting auf `POST /api/auth/register` | Bot-Angriff auf Katalog | Argon-Fix 8: Rate-Limit + CAPTCHA |
| `PATCH /api/auth/me` ohne JWT bei OIDC-Login | OIDC-BFF-Session authentifiziert Seitenaufruf, aber Frontend hat keinen Bearer-Token für PATCH/POST-Aufrufe → Profil ändern unmöglich | BFF-Session muss Token an Frontend durchreichen, oder Frontend muss JWT aus BFF-Session extrahieren |
| Profildaten nicht synchronisiert | `PATCH /api/auth/me` aktualisiert nur `aistudio_prod.users`, nicht `julyve_enterprise.users` | Profiländerung muss in beiden Tabellen synchronisiert werden (oder nur noch in `julyve_enterprise.users`) |
| Kein User-Lösch-Endpunkt (Self-Service) | Workspace-Löschung entfernt Workspace + Memberships, aber User-Datensätze bleiben in beiden Tabellen | `DELETE /api/auth/user` (Self-Service) oder Integration in Workspace-Löschung: User + Workspace + Memberships atomar entfernen |
| `CREATE OR REPLACE POLICY` im Schema-Template | PostgreSQL 16 unterstützt OR REPLACE nicht für POLICIES (nur für FUNCTIONS/VIEWS) | `DROP POLICY IF EXISTS` + `CREATE POLICY` (gefixt 19.12. im Test-Repo) |

---

## 18.5 Test-Plan

### Test-Konto

- **E-Mail:** `dodenhoj@gmail.com`
- **Passwort:** `Julyve2026!`
- **Name:** `Julian Test`

### Phase 1: Test-Container (Port 8081, `test.julyve.de`) ✅ getestet 19.12.

Auf Test ist `KI_MAIL_ENABLED=false`: User wird direkt verifiziert, keine Mail.

1. **Register:** `POST /api/auth/register` → ✅ 201 + Token (auto-verified).
2. **Login:** `POST /api/auth/login` → ✅ 200 + JWT.
3. **Workspace pruefen:** `GET /api/auth/me` → ✅ 2 Workspaces („Mein Workspace" + „Public Vorlagen").
4. **Browser-Flow:** ✅ Login-Maske → Tab „Registrieren" → einloggen → Workspace-Switcher.
5. **Profil ändern:** ✅ Name geändert, gespeichert in `aistudio_test.users` (⚠️ nicht in `julyve_enterprise.users` synchronisiert).
6. **Objekt anlegen:** ✅ Projekt „Testprojekt Kreditvergabe" + Kind-Objekt „Kreditlimit" erstellt.
7. **Workspace-Verwaltung:** ✅ Zeigt 2 Workspaces mit korrekten Rollen, Löschen-Button für eigenen Workspace.
8. **Projekt löschen:** ✅ 🗑-Button → Bestätigungsdialog → Projekt gelöscht, DB bestätigt.
9. **User-Löschung:** ⚠️ Kein Self-Service-Endpunkt; manuelle DB-Löschung erforderlich.

**Fixes im Test-Repo:**
- `workspace_schema_template.sql`: `CREATE OR REPLACE POLICY` → `DROP POLICY IF EXISTS` + `CREATE POLICY`
- `auth.py` `register()`: zusätzlicher INSERT in `julyve_enterprise.users` (mit `.encode('utf-8')` für `bytea`-Spalten)
- `ProjectDashboard.tsx`: 🗑-Löschen-Button mit Bestätigungsdialog
- `App.tsx`: `onGeloescht`-Callback durchgereicht

### Phase 2: Prod-Container (Port 8080, `aistudio.julyve.de`) ✅ getestet 19.12.

Auf Prod ist `KI_MAIL_ENABLED=true`: Mail wird versendet.

1. **Register:** `POST /api/auth/register` → ✅ 201 ohne Token (Mail-Pendenz).
2. **Mail abrufen:** ✅ Gmail-API (`dodenhoj@gmail.com`), Verifizierungs-Link extrahiert.
3. **Verifizierung:** ✅ Link aufrufen → 200 + Token.
4. **Login:** ✅ OIDC-BFF-Session (nimmt Vorrang vor Passwort-Login). User = Julians IDM-Account (`julian.dodenhoff@gehe.de`), nicht der Test-Account.
5. **Profil ändern:** ❌ „Authorization-Header fehlt" — OIDC-Session liefert kein JWT für PATCH-Aufruf.
6. **AI Studio:** ✅ Projektliste zeigt 0 Projekte (eigener Workspace ist leer).
7. **Workspace-Verwaltung:** ✅ Zeigt „ahd" (admin, nicht Owner) + „Mein Workspace" (Owner, Löschen-Button).

**Auf Prod gefundene Bugs (neu):**
- OIDC-Login liefert kein JWT für PATCH/POST-Aufrufe → Profil ändern unmöglich
- `register()`-Fix fehlt auf Prod (nur auf Test angewendet) → 0 Workspaces bei Self-Registration
- Profildaten nicht synchronisiert zwischen `aistudio_prod.users` und `julyve_enterprise.users`
---

## 18.7 Fix #2: OIDC-BFF-Session liefert kein JWT für Frontend-Aufrufe

### Problem

Beim Login via OIDC (BFF-Cookie-Session) authentifiziert die Middleware den Seitenaufruf über das `aistudio_session`-Cookie. Das Frontend erhält aber **keinen Bearer-JWT** für API-Aufrufe (PATCH, POST, DELETE). Folglich scheitern alle schreibenden Operationen mit „Authorization-Header fehlt" — Profil ändern, Objekt anlegen, Workspace-Einstellungen etc.

### Root Cause

Der OIDC-Callback (`oidc_callback` in `auth_oidc.py`) erzeugt ein Studio-JWT via `idm_sso.login_via_idm()` → `mapped["token"]`. Dieses Token wird aber **nicht in die Redis-BFF-Session gespeichert** (`sess_mapping` enthält `access_token`/`refresh_token`/`id_token` des IDM, aber nicht das Studio-JWT). Der BFF-Me-Endpoint (`oidc_bff_me`) liefert `{user, authentication}` — **ohne Token**.

### Fix (3 Schichten)

1. **`oidc_callback` (Backend):** Studio-JWT in Redis-Session speichern:
   ```python
   sess_mapping["studio_token"] = mapped.get("token", "")
   ```
2. **`session_user()` und `oidc_bff_me()` (Backend):** Studio-JWT aus Session zurückgeben:
   ```python
   # session_user return dict:
   "token": sess.get("studio_token", ""),
   # oidc_bff_me return dict:
   "token": sess.get("studio_token", ""),
   ```
3. **`App.tsx` (Frontend):** BFF-User-Token an Frontend durchreichen:
   ```typescript
   if (bff_user?.token) {
     setAuthToken(bff_user.token)
   }
   ```

### Diagnose

- `GET /api/auth/bff` liefert `{user, authentication: "oidc_bff"}` — kein `token`-Feld
- `PATCH /api/auth/me` mit BFF-Cookie → 401 „Authorization-Header fehlt"
- `PATCH /api/auth/me` mit Passwort-Login-JWT → 200 (funktioniert, aber OIDC-Login hat Vorrang)

---

## 18.8 Fix #3: Profildaten-Synchronisation

### Problem

`PATCH /api/auth/me` (→ `auth.update_user_felder()`) aktualisiert NUR `aistudio_*.users` (Legacy-Tabelle), NICHT `julyve_enterprise.users` (IDM-Tabelle). Ein im UI geänderter Name steht in der Legacy-Tabelle, aber nicht in der IDM-Tabelle — die Drift entsteht bei jedem Profil-Edit.

### Fix

`update_user_felder()` muss beide Tabellen schreiben, oder die IDM-Tabelle wird zur Single Source of Truth und die Legacy-Spalte wird migriert.

---

## 18.9 Fix #4: User-Lösch-Endpunkt (Self-Service)

### Problem

Weder `DELETE /api/auth/me` noch `DELETE /api/auth/user` existiert (beide 405). Workspace-Löschung (`DELETE /api/workspaces/{id}`) entfernt Workspace-Schema + Memberships, aber die User-Datensätze in `aistudio_*.users` und `julyve_enterprise.users` bleiben stehen.

### Fix

`DELETE /api/auth/user` (Self-Service) implementieren: lösche User aus beiden Tabellen + Workspace-Schema + Memberships atomar. Reihenfolge: `default_workspace_id = NULL` → Memberships → Workspace-Schema DROP → Workspace → User.

---

## 18.10 Implementierungs-Reihenfolge

| # | Fix | Dateien | Status |
|---|-----|---------|--------|
| 1 | `register()` IDM-Eintrag + Schema-Template + Delete-Button | `auth.py`, `workspace_schema_template.sql`, `ProjectDashboard.tsx`, `App.tsx`, `file_storage.py` | ✅ Test + Prod deployed |
| 2 | OIDC-BFF-Session → JWT | `auth_oidc.py`, `auth_middleware.py`?, `App.tsx`, `api.ts` | ✅ im Code (Test + Prod): `/api/auth/bff` liefert `token` |
| 3 | Profildaten-Synchronisation | `auth.py` (`update_user_felder()`) | ✅ im Code (Test + Prod): schreibt auch `julyve_enterprise.users` |
| 4 | User-Lösch-Endpunkt | `main.py` (`DELETE /api/auth/user`) | ✅ im Code (Test + Prod) — ⚠️ Dev-Modus-Fallback siehe Sicherheitsbefund 20.12. |

- **IDM JML Joiner-Endpunkt:** `POST /api/users/jml/join-invite` (erfordert S2S-Service-Token)
- **Warm-Standby-Pool:** `julyve_ws_pool_01 … julyve_ws_pool_10` (v006/04 §6)
- **PII-Verschlüsselung:** KMS-KEK, `email_encrypted`, `email_bidx` (Migration 0020)
- **Mailversand:** `KI_MAIL_ENABLED` (Prod: true, Test: false)
- **Gmail-API:** OAuth-Token in `.env` (`GOOGLE_OPENCLAW_*`), Scope `gmail.readonly`


---

## 18.11 v010 Ergänzungen: Website-Plan-Übergabe (`?plan=`) & Ausarbeitung von Fix #3 und Fix #4

### A. Durchgängiger Direkt-Einstieg von `julyve.de` (V005 → AI Studio v010)
Die Website V005 verzichtet bewusst auf „Demoversion anfordern“ und leitet Besucher direkt auf die Registrierung weiter:

**Design-Entscheidung Julian (21.12.2026): Website-/register als vollwertiger Self-Service-Einstieg.**
Die Website hat eine eigene `/register`-Seite (`pages/register.tsx`), die den IDM-JML-Join über die Website-API (`POST /api/register`) auslöst — analog der AI-Studio-Register, aber hosted auf `julyve.de`. Dies ersetzt die bisherige Weiterleitung auf `aistudio.julyve.de/register`. Beide Wege (Website-/register und AI-Studio-/register) nutzen denselben IDM-JML-Join; die Website-Variante ist der kanonische Einstieg für Marketing-CTAs.

- `https://julyve.de/register?plan=free` → legt Nutzer + Workspace mit `tier = 'free'` (20 € Monats-Freikontingent) an, leitet nach Erfolg auf OIDC-Login (`/api/auth/login`) weiter.
- `https://aistudio.julyve.de/register?plan=free` → legt Nutzer + Workspace mit `tier = 'free'` (20 € Monats-Freikontingent) an und öffnet nach Verifizierung direkt `/w/{slug}/chat` inkl. Onboarding-Banner auf die `Public Vorlagen`.
- `https://aistudio.julyve.de/register?plan=starter` → legt Nutzer + Workspace initial als `free` an, speichert `intended_plan = 'starter'` in der Session und leitet nach Verifizierung/Login automatisch zur Stripe Checkout Session (49 €/Monat bzw. 490 €/Jahr) weiter; bei Webhook `checkout.session.completed` wird der Workspace atomar auf `starter` hochgestuft.
- `https://aistudio.julyve.de/register?plan=team` → analoger Flow (490 €/Monat bzw. 4.900 €/Jahr, Karte/SEPA/Rechnung); nach Aktivierung stehen 5 Editors, 25 Viewer, 1.000 EAM-Knoten und 2 Managed Run Apps bereit.
- `https://aistudio.julyve.de/register?plan=business_cloud` → analoger Flow mit B2B-Checkout (4.900 €/Monat bzw. 49.000 €/Jahr, Karte/SEPA/Rechnung + USt-IdNr.-Feld); nach Aktivierung stehen 25 Editors, 5.000 EAM-Knoten, 10 Managed Run Apps und BYOK sofort bereit.

### B. Ausarbeitung Fix #3 — Profildaten-Synchronisation (`julyve_enterprise.users` als Single Source of Truth)
Gemäß Architekten-Entscheid **`AD-v010-04`** wird die Dual-Write-Drift wie folgt dauerhaft eliminiert:
1. **Primärer Schreibpfad (`PATCH /api/auth/me`):**
   - Schreibt Profiländerungen (`display_name`, `locale`, `notification_prefs`) **zuerst** per S2S-Call (bzw. direkt im IDM-Service) verschlüsselt (`name_encrypted` via KMS-KEK) in `julyve_enterprise.users`.
   - Aktualisiert in derselben Orchestrierung (solange die Legacy-Tabelle noch existiert) den Spiegel-Eintrag in `aistudio_*.users` über die gemeinsame `user_id` (UUID).
2. **Lesepfad (`GET /api/auth/me` & `oidc_bff_me`):**
   - Liest Profildaten ausschließlich aus `julyve_enterprise.users` (entschlüsselt über KMS-KEK) + zugehörige Workspaces und Tier-Quotas aus `julyve_enterprise.workspace_memberships JOIN workspaces`.
3. **Abkündigung Legacy-Tabelle:** Nach erfolgreichem Backfill aller historischen Einträge aus `aistudio_*.users` nach `julyve_enterprise.users` wird `aistudio_*.users` auf Read-Only gesetzt und in M5 per Migration entfernt.

### C. Ausarbeitung Fix #4 — Self-Service User-Löschung (`DELETE /api/auth/user`) im Einklang mit DSGVO & IDW PS 330
Um Self-Service-Löschung (Art. 17 DSGVO) ohne Verletzung der revisionssicheren Audit-Kette (Kapitel 06 / IDW PS 330) zu ermöglichen, implementiert `DELETE /api/auth/user` (geschützt durch frische Re-Authentifizierung / Passwort- oder OIDC-Confirmation) folgende deterministische Kaskade:
1. **Owner-Prüfung (gemäß `AD-v009-17-09` aus Kapitel 17):**
   - Für jeden Workspace, in dem der Nutzer `workspace_privilege = 'owner'` hält:
     - Existiert ein weiterer aktiver `admin`? → Automatischer Ownership-Transfer auf den dienstältesten `admin` (E-Mail-Benachrichtigung an neuen Owner).
     - Ist der Nutzer der einzige Benutzer (z. B. persönlicher `free`-/`starter`-Workspace)? → Aktive Stripe-Subscription wird zum Periodenende gekündigt, laufende Managed-Run-Container werden gestoppt, und der Workspace wird für `DROP SCHEMA` + KMS-Key-Vernichtung (Crypto-Shredding) markiert (`status = 'pending_deletion'`).
2. **Entkopplung & DSGVO-Bereinigung:**
   - Entfernen aller `workspace_memberships` und Revoke aller `user_api_keys` + Redis-BFF-Sessions (Back-Channel-Logout im IDM).
   - **Fall A — Reines Test-/Free-Konto ohne produktive Audit-Bindung (`has_prod_audit_trail = FALSE`):** Atomares Hard-Delete (`default_workspace_id = NULL` → Memberships löschen → Solo-Workspace-Schema droppen → User in `julyve_enterprise.users` & `aistudio_*.users` löschen).
   - **Fall B — Enterprise-/Audit-Konto mit produktiven Freigabe-Signaturen (`has_prod_audit_trail = TRUE`):** Aufruf von `julyve_enterprise.gdpr_anonymize_user(user_id)` — löscht unwiderruflich alle PII-Felder (`email_encrypted`, `name_encrypted`, `email_bidx`, Passwort-Hash) und setzt den Anzeigenamen auf `Ehemaliger Nutzer #<short_hash>`, während die unveränderliche IDW-PS-330-Signaturkette intakt bleibt.
3. **Rate-Limiting & Bot-Schutz auf `POST /api/auth/register`:**
   - Redis-Sliding-Window-Limiter: max. 5 Registrierungen pro IP / Stunde (`rl:reg:ip:{ip}`) sowie Turnstile/ALTCHA (EU-DSGVO-konformes Proof-of-Work-Captcha ohne Google-Tracking) auf dem Registrierungsformular.
