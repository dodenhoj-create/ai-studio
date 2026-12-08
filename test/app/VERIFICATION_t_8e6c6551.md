# VERIFICATION — t_8e6c6551: Multi-Tenant Phase 3 (Workspace-Verwaltung + Billing)

Task 3.1 (Workspace-Verwaltung), 3.2 (Billing/Credits), 3.3 (UserMenu), 3.4 (Workspace-Switcher).
Konzept: konzept_enterprise_workspaces_v3.md §5 / konzept_v006/04_multi_tenant.md

## Deliverables

Backend (app/backend/):
- migrations/0009_multi_tenant_phase3_workspace_admin.sql — workspace_invitations
  (Fall-A-Einladungen, token_hash einmalig, expires_at 24h, ON CONFLICT
  (workspace_id, email) REPLACE), Index auf token_hash; Tier/Credit-Felder
  bestätigt; idempotent (IF NOT EXISTS).
- database.py — workspace_einladen (token_hash-Param + COALESCE-Conflict-Update),
  workspace_einladung_token_burnen (atomarer Claim: status+hash+expires IN EINEM
  UPDATE-Schritt → Membership accepted_at=now, revoked_at=NULL, Rolle übernommen;
  2. Aufruf = 1 Row → None → 410), workspace_aktualisieren (name, erlaube
  Tier-/Credit-Felder), workspace_info_holen erweitert,
  workspace_memberships_eines_users (_T_USERS → _USERS_TABLE_REF Bugfix),
  workspace_tier_setzen.
- auth.py — erstelle_invite_token (eigener JWT-Payload typ=workspace_invitation,
  sub=invite:<ws>:<email>, 24h), einladung_sub_verified (signatur+exp+typ,
  E-Mail-Normalisierung), hash_invite_token (SHA-256).
- auth_middleware.py — Memberships in get_current_user best-effort geladen
  (RLS-Fallback intakt).
- main.py — 8 neue Endpoints:
  GET  /api/auth/workspaces/{id}                     (Info, Credits-Anzeige)
  PATCH /api/auth/workspaces/{id}                    (Name umbenennen)
  GET  /api/auth/workspaces/{id}/members             (Admin/Owner-Gate 403)
  PATCH /api/auth/workspaces/{id}/members/{user_id}  (Rolle admin|member|viewer)
  DELETE /api/auth/workspaces/{id}/members/{user_id} (entfernen, letzter-Owner-Schutz)
  POST /api/auth/workspaces/{id}/invite              (Fall A/B, token_im_response)
  POST /api/auth/workspaces/{id}/einladung/annehmen  (Fall B JWT / Fall A Invite-Token;
        Endpoint verifiziert BEARER SELBST — get_current_user würde Invite-Sub mit
        401 abweisen bevor der Fall-A-Pfad läuft; Token einmalig via DB-Claim)
  GET  /api/auth/workspaces/{id}/usage               (geschlossene 14-Tage-Serie)
  GET  /api/auth/subscription                        ({tier, status, credits}, Stripe-frei)
  POST /api/stripe/checkout + /api/stripe/portal-link (ehrliche 501 ohne STRIPE_SECRET_KEY)
- /api/auth/me liefert jetzt workspaces (Switcher-Grundlage) — vorher nur via
  Dependency, nicht im Me-Body.
- stripe_webhook.py — checkout.session.completed mit metadata.workspace_id:
  Workspace-Tier-Upgrade (user-path unverändert); Testevent-Endpunkt unverändert.
- token_tracker.py — get_usage_daily(user, tage): geschlossene Serie aus
  daily-Buckets, keine Historie vor Deploy; track_usage schreibt Buckets.

Frontend (app/frontend/src/):
- WorkspaceSettings.tsx (#/settings/workspace) — Workspace-Info, Name editierbar
  (Admin-Gate), Credits-Karte, Mitgliederliste-Tab, Einladungs-Dialog (Rolle,
  E-Mail, Token-Anzeige bei token_im_response), Rollen-Dropdown, Entfernen.
- BillingPage.tsx (#/settings/billing) — Credits remaining/total + Balken +
  Reset-Tag, ECharts-Usage-Serie (14 Tage), "Geschätzte Kosten" nur bei
  aktiver Subscription (pre-deploy-Zeiträume sind unbekannt → Hinweistext),
  Tier-Verwaltung → Stripe-Checkout/Portal (ehrliche Fehlermeldung ohne Keys).
- UserMenu.tsx — UserMenu (Avatar → Dropdown Profil | API Keys | Workspace nur
  Admin/Owner | Abmelden; Admin-Status via /me-Memberships) +
  WorkspaceSwitcher (nur ≥2 Memberships, localStorage-Kontext, Event) +
  WorkspaceUserLeiste (beide im TopNav rechts).
- App.tsx — userHeader ersetzt durch WorkspaceUserLeiste (Logout inklusive),
  Routes #/settings/workspace + #/settings/billing, WORKSPACE_CHANGED_EVENT
  → window.location.reload() (sichtbarer Kontextwechsel, kein stiller
  Mandanten-Konflikt), hartkodierte Dev-Workspace-IDs in Inventory/Dashboards/
  FullView/CommandPalette → aktiveWorkspaceId() || Dev-Fallback.
- api.ts — workspaceInfo/aktualisieren/members/rolle/entfernen/einladen/
  annahme (Bearer-Fall-Kontext dokumentiert), subscription, usage, checkout,
  portal-link.

## Verifikation (alle gegen laufenden Container aistudio-test)

Unit (docker exec … pytest):
- test_multi_tenant_phase3.py: 16/16 PASS (Invite-Token-Zyklus inkl.
  abgelaufen/kein-User-JWT/Hash-Trennschärfе, Admin-Check 6 Fälle inkl.
  API-Key-Abweisung, Daily-Bucket-Serie)
- Regression: test_multi_tenant_phase1+2+3, test_auth, test_collab_auth → 52 PASS;
  test_e2e_ownership_env + test_zugriff → 11 PASS
- e2e_api_keys_phase2.py: ALLE OK (Phase-2-Pfad unberührt)

Live-E2E (backend/tests/e2e_workspace_phase3.py, 30/30 PASS):
- Owner-Login, /me-Memberships n=3, Workspace-Info-Felder, ist_admin
- Fall B: Einladen existierenden Users (201, status=eingeladen) → Annahme mit
  User-JWT (200, weg=membership) → Doppel-Annahme 409
- 403-Gates: Member sieht keine Mitgliederliste, kann nicht einladen
- Fall A: Einladen unbekannter E-Mail (201 + Invite-Token im Response) →
  Registrierung → Annahme mit Invite-Token (200, weg=invitation) →
  2. Annahme 409/410 (Token einmalig) → Membership in /me sichtbar (n=2)
- Rollen-Änderung member→admin 200, ungültige Rolle 422
- Workspace-Umbenennen: PATCH 200, Name persisted
- Usage-Serie: GET ?tage=7 → 7 geschlossene Tage
- Stripe ehrlich: portal-link 409 (kein Customer), checkout 501 (kein Key)
- Cleanup: entfernte Mitglieder revoked

Migration: 0009 idempotent angewendet → julyve_enterprise.{workspaces,
workspace_memberships, workspace_invitations, user_api_keys, …} vorhanden.

Frontend: npx tsc --noEmit CLEAN; npm run build OK (vite 5.4.21, dist neu).

Bekannte Grenzen (dokumentiert im Konzept):
- Usage-Historie vor Deploy = 0 (Buckets starten beim Rollout).
- Stripe-Flows im Test-Setup 501/409 statt echtem Checkout (keine Keys);
  Webhook-Pfad (metadata.workspace_id → workspace_tier_setzen) unit-testbar
  verdrahtet, E2E erst mit Live-Keys.
- Doppel-Annahme mit Zweit-Token desselben (ws, email)-Paares: 409 statt 410 —
  beides zeigt "nicht mehr gültig", UI-Behandlung identisch.
