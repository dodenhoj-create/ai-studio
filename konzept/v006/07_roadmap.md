# Julyve v006 — Dokument 07: Roadmap

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [07_roadmap.md ← Sie befinden sich hier] · 00_zielbild · 01_eam_datenmodell · 02_ui_konzept · 03_ki_entwicklung · 04_multi_tenant · 05_bezahllmodell · 06_technologie_stack · 99_argon_review
**Querverweise:** Argon-Fix-Status-Tabelle siehe `99_argon_review.md § 2`

---

## 1. Umsetzungsstand (Stand 07.11.2026)

**v005 Sprints 1–4: ABGESCHLOSSEN** (Test-Container 8081, jeweils E2E-verifiziert):

| Sprint | Inhalt | Status |
|---|---|---|
| **Sprint 1** | Schema-Erweiterung: 23 Typen (inkl. 23. Typ `Objective` + Router-Validierung + Icon-Map), `ltree`, 4-Säulen-Ownership, polymorpher Lifecycle | ✅ done |
| **Sprint 2** | LeanIX-Paritäts-UI: Dashboards (Katalog mit 4 Unter-Tabs, 5 vordefinierte Dashboards, Bento-Grid mit Widgets), Command Palette, Full View — E2E auf Test-Container verifiziert | ✅ done |
| **Sprint 3.1** | 28+ Reports (ECharts) — Katalog, Filter-Header, ECharts-Viewer mit Deep-Links; 13/13 Playwright-E2E-Checks, 28/28 Report-APIs 200 | ✅ done |
| **Sprint 3** | Sovereign AI Gateway (Multi-Provider-Routing, PII-Scrubber, Token-Accounting, Circuit Breaker) + Backend-Härtung: Gunicorn + 3 UvicornWorker, orjson, Redis-Split (Cache `allkeys-lru` vs. Queue `noeviction`). 29/29 Tests PASS inkl. Live-Backend-Integration | ✅ done |
| **Sprint 4** | Split-Screen Bridge (Top-Down-Init + idempotenter Bottom-Up-Sync mit relToChild-Pfaden), Drift Detector v2 mit 3 Drift-Klassen + AI-Owner-Deployment-Gate, More-Module, MCP Server, EA Assistant | ✅ done |
| **Phasen 3/6/7** | Redis+arq-Queue (Batch-Operationen, Tier-Priorisierung, Fallback) · Snapshots/Undo · IDOR-Security-Tests (36 Endpoints abgesichert) | ✅ done (Git-Historie) |

**In Queue (nicht begonnen):** Multi-Tenant Phase 1–4 (siehe § 3) + Search Bar (siehe v006-Dok `02_ui_konzept.md § 8`).

## 2. v005-Sprint-Rückblick (Plan ↔ Delivery)

Der ursprüngliche v005-Roadmap-Plan (§ 9 aus konzept_julyve_005.md: 4 Sprints à 2 Wochen mit Schema → UI → Reports/Gateway → Bridge/Governance) wurde als Sprint-Kette realisiert. Was v005 als Plan sah, ist heute live: Unified Graph, LeanIX-Paritäts-UI, 28+ Reports, Sovereign Gateway, Split-Screen-Bridge mit Drift-Gate.

## 3. Multi-Tenant Chain (aus Multi-Tenant v3 § 11, v006-korrigiert)

| Phase | Inhalt | v006-Korrektur gegenüber v3 |
|---|---|---|
| **MT Phase 1** | Meta-Schema-Tabellen (users, workspaces, workspace_memberships, user_api_keys), create_workspace_schema, Self-Registration, Stripe-Webhooks, RLS FORCE, database.py Search-Path, auth_middleware, Migration Bestandsdaten | ✚ users nach `julyve_enterprise` migriert (kein `ki_entwicklung_test.users`, Fix 5) · ✚ Workspace-Membership zweistufig (`workspace_privilege` + `eam_role`, Fix 1) · ✚ `SET LOCAL search_path` statt `SET` (Fix 2) · ✚ Warm-Standby-Pool statt CREATE SCHEMA im Request (Fix 8) · ✚ Registration ohne Stripe-Wall (`04_multi_tenant.md § 5.1`) · ✚ schema_name in URL-Verankerung mit Slug (`/w/{slug}/…`) |
| **MT Phase 2** | API-Keys: generate/verify in auth.py, Middleware-Branch, 3 Endpoints, Frontend ApiKeys.tsx | ✚ `key_type` personal_proxy \| service_account (Fix 3) · ✚ `app.is_agentic_session` bei jedem Key-Zugriff (Fix 3+4) · ✚ `?token=` entfernt, nur Bearer-Header + 30-s-WS-Ticket (Fix 6) · ✚ Key-Limits pro Tier (`05_bezahllmodell.md § 6`) |
| **MT Phase 3** | Workspace-Management-UI: WorkspaceSettings.tsx, BillingPage.tsx, Settings-Bereich TopNav | ✚ Ownership-Handover-Dialog beim Entfernen (`02_ui_konzept.md § 11`) · ✚ Invite-Flow A/B (neu vs. bestehend, `04_multi_tenant.md § 5.4`) · ✚ Rolle im Invite = 5-Optionen-UX gemappt auf 2-stufiges Modell |
| **MT Phase 4** | Abo-Kündigung, 90-Tage-Frist, Export, Schema-Drop | ✚ Purge-Ordnung: `purging`-Phase, Redis/Queue-Drain vor DROP (`04_multi_tenant.md § 9.3`) · ✚ Crypto-Shredding der Tenant-Schlüssel (`06_technologie_stack.md § 4`) · ✚ Pseudonymisierung statt CASCADE (`06_technologie_stack.md § 5`) · ✚ Erinnerungsmail-Kette (Tag 1/30/60/85) |

## 4. v006 Korrektur-Backlog (aus Argon Review; Reihenfolge = Abhängigkeits-chain)

| # | Backlog-Item | Betrifft | Phase |
|---|---|---|---|
| B1 | `init_request_context()` mit `SET LOCAL` auf alles + asyncpg `statement_cache_size=0` + PgBouncer `ignore_startup_parameters` | `01 § 4.2`, `06 § 2` | MT Phase 1 |
| B2 | RLS-Policies behalten `workspace_id`-Check in allen Tenant-Schemata (FORCE) | `01 § 4.1`, `04 § 3.2` | MT Phase 1 |
| B3 | users-Migration + FK-RESTRICT + `gdpr_anonymize_user()` | `04 § 3.1`, `06 § 5` | MT Phase 1 |
| B4 | Warm-Standby-Pool (10 Schemata) + Registration-Flow ohne Stripe-Wall | `04 § 6`, `04 § 5.1` | MT Phase 1 |
| B5 | Zweistufiges RBAC + Rollen-Mapping im Invite + Service-Account-Bindung | `04 § 2`, `04 § 4` | MT Phase 1+2 |
| B6 | Agenten-Session-Flag + DB-Trigger `trg_agentic_mutation_gate` + `proposed_node_changes` | `03 § 8`, `04 § 7.2` | MT Phase 2 |
| B7 | MCP-Server auf Streamable-HTTP umstellen (stateless, `/mcp/v1/http`) | `03 § 7` | MT Phase 2 |
| B8 | `?token=` entfernen + `POST /api/auth/ws-ticket` (30-s-Ticket) | `04 § 7.3` | MT Phase 2 |
| B9 | Credit-Ledger NUMERIC(12,4) + atomarer Abzug + Reservation + BYOK-Regel | `05 § 4`, `05 § 5` | MT Phase 2 |
| B10 | API-Key-Limits + Fingerprint-Detection | `05 § 6` | MT Phase 2 |
| B11 | Handover-Dialog + Proposed-Change-Diff-Approval-UI | `02 § 9`, `02 § 11` | MT Phase 3 |
| B12 | Global Search Bar (Type-ahead, Typ-Icons, Hierarchie-Sortierung) | `02 § 8` | MT Phase 3 (parallel) |
| B13 | Kündigungspipeline: purging, Queue/Cache-Drain, Crypto-Shredding, Erinnerungsmails | `04 § 9.2` | MT Phase 4 |
| B14 | PII-Re-Hydration im Gateway (reversible Tokenisierung) | `03 § 6` | Backlog (mit Gateway-Rework) |
| B15 | Region-Allowlist im AI-Routing (`allow_non_eu_endpoints=false`, DPO-Sign-Off) | `03 § 5` | Backlog (Business-Tier-Einführung) |
| B16 | SSO OIDC/SAML + SCIM für Enterprise | `04 § 5.3` | Enterprise-GA |
| B17 | Skalierungs-Checkpoint: >1.500 Tenants → Evaluation „Shared Partitioned + Dedicated" | `04 § 1.3` | Strategie-Meeting nach MT Phase 4 |

## 5. Meilensteine nach v006

1. **M1 — MT Fundament (Phase 1 + B1–B5):** Meta-Schema, Warm-Pool, Auth-Middleware mit `SET LOCAL`-Kontext, Migration des AHD-Workspaces. Abnahme: Migration 4.383 Knoten verlustfrei, 2 parallele Tenants ohne Kontext-Lekage (Negative-Test: falscher search_path + RLS).
2. **M2 — Keys & Gate (Phase 2 + B6–B10):** PAT/Service-Accounts, agentic Gate live, Streamable-HTTP-MCP, Credit-Ledger atomar. Abnahme: Agent-Write auf APPROVED-Objekt erzeugt Draft ≠ Silent-Write; Race-Test 50 Paralleler-Requests ohne Negativsaldo.
3. **M3 — Workspace-UX (Phase 3 + B11/B12):** Settings/Member/Handover, Billing-Page, Search Bar. Abnahme: Handover-Dialog blockt Blind-Remove; Search Bar liefert hierarchisch sortierte Treffer < 200 ms P95.
4. **M4 — Lifecycle & Compliance (Phase 4 + B13–B15):** Kündigungspipeline mit Crypto-Shredding, Erinnerungsmails, Region-Allowlist. Abnahme: DROP-Ordnung ohne Lock-Deadlock; Schlüsselvernichtung macht Backup-Ciphertext unlesbar (Test-Report), Allowlist-Verstoß blockt Call.
5. **Enterprise-GA (nach M4):** SSO/SCIM (B16), Read-Replica-SLA, Custom Service PATs; AHD-Pilot-Migration produktiv.

## 6. Token-Management-Hinweis (Arbeitsvereinbarung)

Implementierungs-Tasks laufen mit glm-5.3-flash als Default (glm-5.2 für komplexe Architektur-Tasks); bei 70 % Session-Usage Pause — die Umsetzungs-Tasks je Phase werden als eigene Kanban-Cards vergeben (Test-first, Sync nach Prod gemäß Arbeitsstil, `07_roadmap`-Backlog als Card-Spec).
