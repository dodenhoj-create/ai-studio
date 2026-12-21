# Umsetzungsplan: Kapitel 17 — Objekt-Workspace-Binding

**Konzept:** `konzept/v009/18_objekt_workspace_binding.md`
**Status:** Entwarf (in Gemini-Validierung)
**Datum:** 19.12.2026
**Verantwortlich:** Julian Dodenhoff + Hermes Agent

---

## Übersicht

5 sequenzielle Phasen, zuerst auf TEST (`aistudio-test`), dann PROD (`aistudio-prod`).
Zwischen jeder Phase: manuelle Verifikation durch Julian.

```
[Phase 1: DB & IDM Sync] → [Phase 2: FS-Migration] → [Phase 3: Backend-Filter] → [Phase 4: UI-Scoping] → [Phase 5: QA-Gate]
```

---

## Phase 1: julyve_enterprise befüllen (IDM-Reconciliation & Default-Workspaces)

**Ziel:** Die zentralen Tabellen (users, workspaces, workspace_memberships) sind auf PROD und TEST leer. Diese müssen aus dem IDM befüllt werden.

> **Cutover-Strategie (AD-v009-17-11):** Phase 2+3 auf PROD im Maintenance-Window oder Dual-Write-Mode (siehe Konzept 17.6).

### Tasks

2. **T1.2 — DDL-Härtung: DEFERRABLE INITIALLY DEFERRED**
   - `ALTER TABLE julyve_enterprise.users ADD COLUMN default_workspace_id UUID REFERENCES julyve_enterprise.workspaces(id) DEFERRABLE INITIALLY DEFERRED;`
   - `ALTER TABLE julyve_enterprise.workspaces ADD CONSTRAINT owner_fk FOREIGN KEY (owner_user_id) REFERENCES julyve_enterprise.users(id) DEFERRABLE INITIALLY DEFERRED;`
   - Löst den Zirkelbezug (AD-v009-17-06)

2. **T1.2 — Public Workspace Seed**
   - Sicherstellen, dass `a1b2c3d4-0000-0000-0000-000000000001` in `julyve_enterprise.workspaces` eingetragen ist
   - Name="Public Vorlagen", slug="public-vorlagen", tier="public"

3. **T1.3 — IDM-Backfill-Job (mit Saga-Compensation, AD-v009-17-03.4)**
   - Python-Script `scripts/backfill_julyve_enterprise.py`
   - Idempotenter Compensation-Handler: bei Fehlschlag just-in-Time beim nächsten OIDC-Login nachprovisionieren
   - Liest alle 4 User aus IDM (`julyve-idm-api:8090`)
   - Für jeden User:
     a. Anlage in `julyve_enterprise.users` (id, default_workspace_id, status='active')
     b. Zuweisung Default-WS aus Warm-Standby-Pool (für User ohne Workspace)
     c. Eintrag `workspace_memberships` (workspace_privilege='owner', eam_role='org_super_admin')
     d. Rückschreiben der `workspace_ids` und `default_workspace_id` in IDM
   - Für User mit bestehendem Workspace (z.B. Julian → ahd): Membership auf bestehenden Workspace
   - **Dry-Run-Modus:** `--dry-run` zeigt Tabelle, `--apply` schreibt

5. **T1.5 — Quarantäne-Workspace anlegen**
   - `legacy-quarantine` Workspace anlegen (slug="legacy-quarantine", tier="internal")
   - Owner = Julian Dodenhoff (Plattorm-Admin)

### Verifikation
- `SELECT count(*) FROM julyve_enterprise.users` → 4
- `SELECT count(*) FROM julyve_enterprise.workspaces` → ≥3 (Public + ahd + Quarantäne + neue Default-WS)
- `SELECT count(*) FROM julyve_enterprise.workspace_memberships` → ≥4 (einmal pro User)
- Jeder User hat `default_workspace_id IS NOT NULL`

---

## Phase 2: workspace_id auf bestehenden AI-Studio-Objekten setzen

**Ziel:** 43 (PROD) / 58 (TEST) Root-Projekte und 2.408 Verzeichnisse bekommen `workspace_id` und `owner_user_id`.

### Tasks

1. **T2.1 — Migrations-Skript `migrate_v009_workspace_binding.py`**
   - 4-stufige Identifikations-Kaskade (siehe Konzept 17.5.1):
     - Stufe 1: Explizite Metadaten / Git-Blame / Ersteller-Spur → matche gegen IDM-User
     - Stufe 2: EAM-Bridge-Rückschluss (eam_node_id → Schema → workspace_id)
     - Stufe 3: Public-Template-Klassifikation (Allowlist `PUBLIC_TEMPLATE_ROOT_IDS`)
     - Stufe 4: Quarantäne-Fallback
   - `--dry-run`: Erstellt Zuordnungstabelle (CSV), kein Schreiben
   - `--apply`: Atomares Update aller `objekt.json`-Dateien

2. **T2.2 — Dry-Run auf TEST**
   - `python3 migrate_v009_workspace_binding.py --dry-run --root /app/data/objekte`
   - Manuelles Review der Zuordnungstabelle durch Julian
   - Validierung: Sind die vorgeschlagenen workspace_id/owner_user_id korrekt?

3. **T2.3 — Backup auf TEST**
   - `docker exec aistudio-test tar -czf /tmp/objekte_pre_v009_backup.tar.gz /app/data/objekte/`

4. **T2.4 — Produktiver Lauf auf TEST**
   - `python3 migrate_v009_workspace_binding.py --apply --root /app/data/objekte`
   - Verifikation: `grep -r "workspace_id" /app/data/objekte/idee-*/objekt.json | wc -l` → 58

5. **T2.5 — Dry-Run + Apply auf PROD**
   - Gleicher Prozess, aber mit 43 Root-Projekten
   - Backup vor Apply: `docker exec aistudio-prod tar -czf /tmp/objekte_pre_v009_backup.tar.gz /app/data/objekte/`

### Verifikation
- Audit-Skript `audit_filesystem_workspace_binding.py` → 0 Violations
- Jedes `idee-*/objekt.json` hat `workspace_id` und `owner_user_id`

---

## Phase 3: API-Layer — Strikte workspace_id-Filterung & PostgreSQL-Index

**Ziel:** Alle API-Endpunkte filtern strikt nach workspace_id. PostgreSQL als Single Source of Truth (nicht In-Memory, AD-v009-17-05).

### Tasks

1. **T3.1 — PostgreSQL-Index-Tabelle**
   - `fs_object_index` je Tenant-Schema (`julyve_ws_{short}.fs_object_index`)
   - Spalten: `objekt_id`, `workspace_id`, `owner_user_id`, `parent_id`, `type`, `title`, `updated_at`
   - Beim Booten: `ObjektIndexService` liest Index-Tabelle → RAM-Cache
   - Schreiboperationen: synchron in PostgreSQL + RAM aktualisiert

2. **T3.2 — Härtung der Lese-Endpunkte**
   - `baum(workspace_id)`: Nur Root-Objekte mit matching workspace_id
   - `alleObjekte(workspace_id, typ?)`: Strikter Filter
   - `ladeObjekt(workspace_id, objekt_id)`: Prüft workspace_id, 404 bei Mismatch
   - Bereits teilweise implementiert (siehe Auth-Middleware-Fix in dieser Session)

3. **T3.3 — Härtung der Schreib-Endpunkte**
   - `neuesObjekt(workspace_id, ...)`: Setzt workspace_id + owner_user_id aus Auth-Context
   - Parent-Konsistenzprüfung (parent.workspace_id == workspace_id)
   - Bereits implementiert in storage.py (workspace_id Parameter)

4. **T3.4 — Legacy-Routen abschalten**
   - `/api/objekte` ohne Workspace-Bezug → `HTTP 410 Gone`
   - Oder zwingend `X-Workspace-Id` Header validierung

### Verifikation
- `curl /api/baum?workspace_id=<ws_a>` → nur Objekte aus ws_a
- `curl /api/baum?workspace_id=<ws_b>` → nur Objekte aus ws_b
- Cross-Workspace-Zugriff → 404

---

## Phase 4: Frontend — Workspace-scoped Projektliste

**Ziel:** Frontend operiert durchgängig unter `/w/{workspace_slug}/studio`.

### Tasks

1. **T4.1 — Routing**
   - `/` → Redirect auf `/w/{user.default_workspace_slug}/studio`
   - URL-verankerter Workspace-Kontext (nicht nur localStorage)
   - Bereits teilweise implementiert (Workspace-Switcher im UserMenu)

2. **T4.2 — API-Client-Interceptor**
   - `X-Workspace-Id` Header bei allen AI-Studio-API-Calls
   - `queryClient.invalidateQueries` bei Workspace-Wechsel
   - Bereits implementiert (workspace_id in api.baum/alleObjekte/neu)

3. **T4.3 — Public Workspace UI**
   - Erstellungs-/Bearbeitungs-Buttons für Nicht-Admins ausgeblendet
   - `[📥 In meinen Workspace kopieren]` Button
   - Noch nicht implementiert

### Verifikation
- Browser-Test: Workspace A zeigt nur A-Projekte, Workspace B nur B-Projekte
- Mobile-Test (390px): Workspace-Switcher funktioniert

---

## Phase 5: QA-Audit & Kontinuierliche Qualitätssicherung

**Ziel:** 0 Violations, E2E-Isolationstest, Nightly-Audit.

### Tasks

1. **T5.1 — Filesystem-Audit**
   - `audit_filesystem_workspace_binding.py` auf TEST und PROD
   - Abnahmekriterium: 0 Violations

2. **T5.2 — SQL-Audit**
   - Query: Jeder aktive User hat validen Default-WS + aktive Membership
   - Query: 0 Zeilen = bestanden

3. **T5.3 — E2E-Penetrationstest (Playwright + Pytest)**
   - Testfall 1 (Isolation): User A's Objekt unsichtbar für User B
   - Testfall 2 (Kollaboration): Invite → User B sieht A's Objekte
   - Testfall 3 (EAM-Bridge): Knoten landet im korrekten Schema

4. **T5.4 — Nightly-Audit in CI/CD**
   - `julyve_enterprise.qa_test_runs` erweitert
   - Cron-Job prüft nächtlich: 0 ungebundene Objekte

### Verifikation
- Alle Tests grün
- Audit-Report: 0 Violations auf PROD und TEST

---

## Abhängigkeiten

```
Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5
  (DB)     (FS)     (API)    (UI)    (QA)
```

- Phase 1 muss abgeschlossen sein, bevor Phase 2 startet (workspace_ids müssen in DB existieren)
- Phase 2 muss abgeschlossen sein, bevor Phase 3 startet (Objekte müssen workspace_id haben)
- Phase 3 muss abgeschlossen sein, bevor Phase 4 startet (API muss filtern)
- Phase 4 muss abgeschlossen sein, bevor Phase 5 startet (UI muss scoped sein)

## Aufwandsschätzung

| Phase | Aufwand | Abhängigkeit |
|---|---|---|
| 1: DB & IDM Sync | 2-3 Tage | IDM-Backfill-Job, DDL, Seeds |
| 2: FS-Migration | 1-2 Tage | Migrations-Skript, Dry-Run, Backup |
| 3: Backend-Filter | 1-2 Tage | In-Memory-Index, Endpoint-Härtung |
| 4: UI-Scoping | 1 Tag | Routing, Interceptor, Public-WS-UI |
| 5: QA-Gate | 1 Tag | Audit, E2E, Nightly |
| **Total** | **6-9 Tage** | |

## Risiken

1. **IDM-User-Matching:** Die 4-stufige Kaskade könnte bei Usern ohne klare Metadaten falsche Zuordnungen treffen → Dry-Run-Review durch Julian ist Pflicht
2. **2.408 Verzeichnisse:** Große Migration könnte dauern → Backup + atomares Update
3. **Cross-Workspace-Baum:** Verwaiste Kind-Objekte mit Broken-Parent-Link → Quarantäne-Mechanismus
4. **Leaver-Handling:** Objekte von ausgeschiedenen Usern → Auto-Transfer auf Workspace-Owner
5. **Performance:** In-Memory-Index für 2.408+ Verzeichnisse → Startup-Zeit, RAM-Nutzung
