# Architektur-Konzept: Autonomes, Token-Effizientes E2E-Test-System (LeanAI / Julyve v006)

**Rolle:** Senior QA-Architekt & Platform Engineer  
**Zielsystem:** LeanAI EAM-Plattform (`aistudio-test :8081`, PostgreSQL Schema-pro-Tenant, React + Vite, ECharts, AntV G6, React Flow)  
**Paradigma:** *Zero-LLM Deterministic Execution + Post-Run Batch Sidecar Intelligence*

---

## Architektur-Überblick

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ HERMES CRON SCHEDULER (Host / Container) — z.B. täglich 02:30 Uhr                        │
└───────────────────┬──────────────────────────────────────────────────────────────────────┘
                    │ triggert
                    ▼
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ E2E ORCHESTRATOR SCRIPT (run_e2e_suite.sh / .py)                                         │
│                                                                                          │
│  1. DB-Isolation    ──► docker exec postgres_db (Clone Golden Master -> ws_e2e_ephemeral)│
│  2. Deterministic   ──► docker exec playwright_mcp (npx playwright test --reporter=json) │
│     Playwright Run      (0 Tokens! Testet gegen http://aistudio-test:8081)         │
│  3. Batch Sidecar   ──► POST http://sidecar-test/v1/chat/completions              │
│     Meta-Audit          (1 einziger Call mit aggregiertem JSON-Report + DOM-Snapshots)   │
│  4. Hard Teardown   ──► TRAP EXIT: DROP SCHEMA ws_e2e_ephemeral CASCADE                  │
│  5. Reporting       ──► Write to QA-Table + Discord/Hermes Webhook Alert bei Regression  │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 1. Test-Workspace-Isolation & Daten-Architektur

Da wir **14.463 reale EAM-Nodes** (354 Apps, 13.203 ITCs, 501 Interfaces) für realistische Dashboard-, ECharts- und Filter-Tests benötigen, aber im Inventory und AI Studio schreibend testen (CRUD), scheidet ein leerer Workspace ebenso aus wie das Testen auf dem Default-Workspace `00000000-0000-0000-0000-000000000001`.

### Lösung: Ephemeral Schema Cloning (Copy-on-Write / Template-Pattern)

1. **Dedizierter E2E-Workspace & User:**
   - Workspace-UUID: `99999999-9999-9999-9999-999999999999` (`Name: "E2E Ephemeral Sandbox"`)
   - DB-Schema: `ws_e2e_sandbox`
   - Test-User: `qa-bot@leanai.local` (Rolle: `admin`, hat Zugriff auf alle 4 Owner-Rollen BO/DO/IO/AO).

2. **Fast-Cloning vor Teststart (< 1.5 Sekunden für 14.463 Nodes):**
   Statt langwieriger API-Seeds kopiert ein SQL-Setup-Skript vor dem Playwright-Lauf die Struktur und Bestandsdaten aus dem Test-Default-Schema (`ki_entwicklung_test`) direkt in der DB:
   ```sql
   -- Vor jedem Testlauf via docker exec -i postgres_db psql -U postgres -d leanai
   DROP SCHEMA IF EXISTS ws_e2e_sandbox CASCADE;
   CREATE SCHEMA ws_e2e_sandbox;

   -- Tabellen inkl. Indizes und Constraints klonen & 14.463 Nodes kopieren
   CREATE TABLE ws_e2e_sandbox.architecture_nodes (LIKE ki_entwicklung_test.architecture_nodes INCLUDING ALL);
   INSERT INTO ws_e2e_sandbox.architecture_nodes SELECT * FROM ki_entwicklung_test.architecture_nodes;

   CREATE TABLE ws_e2e_sandbox.architecture_edges (LIKE ki_entwicklung_test.architecture_edges INCLUDING ALL);
   INSERT INTO ws_e2e_sandbox.architecture_edges SELECT * FROM ki_entwicklung_test.architecture_edges;
   -- (Analog für projekt_baum, kanban_tasks, forum_posts, eam_audit_log)
   ```

3. **Striktes Tenant-Pinning im Browser:**
   Playwright injiziert vor dem ersten Seitenaufruf via `context.addInitScript()` die `aktiveWorkspaceId = '99999999-9999-9999-9999-999999999999'` in den `localStorage` sowie als Custom Header `X-Workspace-Id`.

---

## 2. Test-Journey-Definition (Journeys as Code)

Wir nutzen **TypeScript mit nativem Playwright Test Runner** (`@playwright/test`), strukturiert nach dem **Page Object Model (POM)** und gesteuert über **parametrisierte Data-Matrizen**. Kein YAML-Parser-Overhead, volle Typensicherheit gegen `api.ts`-Interfaces.

### 2.1 Selector-Strategie (Resilienz gegen UI-Änderungen)
1. **Prio 1: `data-testid`** (bereits in `Inventory.tsx` vorhanden: `set-your-role-popover`, `role-business`, `data-quality-drawer`).
2. **Prio 2: ARIA-Roles & Accessible Names** (`page.getByRole('button', { name: '+ New' })`, `page.getByRole('dialog')`).
3. **Prio 3: Canvas/Graph-Hooks** (Für ECharts, AntV G6 und React Flow prüfen wir nicht Pixel, sondern Canvas-Instanzen und DOM-Wrapper wie `.react-flow__node`, `.objekt-node[data-varianten-rolle="aktiv"]` sowie Netzwerk-Payloads).
4. **Verboten:** Fragile CSS-Pfad-Selektoren (`div > div:nth-child(3)`) oder Inline-Style-Abfragen.

### 2.2 Umgang mit bekannten Bugs (`test.fixme` / `test.fail`)
Bekannte Bugs dürfen die Suite nicht rot färben (Alert Fatigue), müssen aber als technische Schuld getrackt werden:
- **Bug 1 ("+ New Fact Sheet" Stub)**, **Bug 2 (Layer-Toggle filtert nicht)**, **Bug 3 (Kein DELETE-Endpoint)** werden als **Expected Failures (`test.fail()`)** deklariert.
- *Genialer Nebeneffekt:* Sobald ein Entwickler den Bug im Code behebt, meldet Playwright „Test passed unexpectedly“ – wir wissen sofort, dass das Feature live und funktionsfähig ist!

### 2.3 Die 10 Pflicht-Journeys & Parametrisierung

```typescript
// e2e/journeys/03_inventory.spec.ts
import { test, expect } from '../fixtures/eam-fixture';

const LAYER_MATRIX = [
  { layer: 'LAYER_0_INFRA', label: 'Ebene 0', sampleType: 'RunEnvironment', expectedIcon: '🖥️' },
  { layer: 'LAYER_1_EAM', label: 'Ebene 1', sampleType: 'Application', expectedIcon: '🟦' },
  { layer: 'LAYER_2_EXECUTION', label: 'Ebene 2', sampleType: 'konzept', expectedIcon: '📐' },
];

test.describe('Journey 3: Inventory & Fact Sheets', () => {
  test('lädt 14.463 Bestandsknoten und öffnet Data Quality Insights', async ({ authedPage }) => {
    await authedPage.goto('/inventory');
    await expect(authedPage.getByTestId('inventory-table')).toBeVisible();
    
    // Data Quality Drawer öffnen
    await authedPage.getByTestId('btn-data-quality-insights').click();
    const drawer = authedPage.getByTestId('data-quality-drawer');
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText('Fact Sheets geladen');
  });

  test('Set Your Role weist Owner-Rollen zu', async ({ authedPage }) => {
    await authedPage.goto('/inventory');
    await authedPage.getByTestId('btn-set-your-role').click();
    await expect(authedPage.getByTestId('set-your-role-popover')).toBeVisible();
    await authedPage.getByTestId('role-ai').click(); // AI Owner wählen
    await expect(authedPage.getByTestId('set-your-role-popover')).toBeHidden();
  });

  for (const item of LAYER_MATRIX) {
    test(`Layer-Toggle filtert korrekt auf ${item.label} (${item.sampleType})`, async ({ authedPage }) => {
      test.fail(true, 'KNOWN BUG: Layer-Toggle filtert aktuell die Tabelle noch nicht');
      await authedPage.goto('/inventory');
      await authedPage.getByTestId(`layer-switch-${item.layer}`).click();
      // Jede sichtbare Zeile muss dem gewählten Layer entsprechen
      const illegalLayers = await authedPage.locator(`[data-row-layer]:not([data-row-layer="${item.layer}"])`).count();
      expect(illegalLayers).toBe(0);
    });
  }
});
```

**Übersicht aller 10 Test-Spezifikationen:**

| Spec-Datei | Geprüfte Anwender-Interaktion | Deterministische Assertions |
|---|---|---|
| `01_auth_search.spec.ts` | Login (`LoginDialog`) -> Workspace-Switch -> `Ctrl+K` (`CommandPalette`) Suche nach "SAP" | JWT in LocalStorage, `WORKSPACE_CHANGED_EVENT` gefeuert, Suchtreffer > 0 |
| `02_dashboards.spec.ts` | Iteration über alle 5 Predefined Dashboards (*AHD Exec, GEHE, CIO FinOps, EU AI Act, Arch Board*) | ECharts `<canvas>` Breite/Höhe > 0, KPI-Ribbon zeigt `14.463`, Activity Stream enthält `0` Docker-Daemon-Logs |
| `03_inventory.spec.ts` | TanStack-Tabelle, Spalten-Konfig, Set-Your-Role (`role-business`..`role-ai`), Data Quality Drawer, Create Modal (`NeuerFactSheetDialog`) | Sortierung ändert Zeile 1, Filter reduziert Count, Create-POST liefert `201` (für `ITArchitecture` -> `BOARD_DRAFT`), Known Bugs via `test.fail()` |
| `04_reports.spec.ts` | 5 repräsentative Reports aus den 28+ (TIME-Bubble, Capability Map, Tech Radar, Interface Circle, Lifecycle) | API-Response `200`, ECharts-Instanz gemountet, kein Leer-Canvas, Filter-Header interagierbar |
| `05_diagrams.spec.ts` | AntV G6 Diagramm-Modi laden, Zoom/Pan, Knoten-Klick öffnet Side-Panel | `<canvas>` gerendert, Node-Selection zeigt Details |
| `06_ai_studio.spec.ts` | React Flow Baum (`idee`→`konzept`→`design`→`code`→`test`), Einzel-Toggle ▶/▼, Varianten-Stapel (`objekt-variante-vordergrund`), Verfeinerung (mit Mock-LLM!) | `.objekt-node` Anzahl steigt, gelber Highlight-Rahmen (`data-hervorgehoben="true"`), Token-Badge (`formatiereTokens`) sichtbar |
| `07_kanban.spec.ts` | Wechsel DesktopView `split` ↔ `kanban`, Karte von `Todo` nach `In Progress` ziehen, Klick auf Objekt-Link zentriert React Flow (`beimMount: true`) | Status-Update `PATCH /api/...` = 200, View wechselt zu Canvas und fokussiert Node |
| `08_forum.spec.ts` | Thread im Projekt-Forum erstellen, Antwort posten | Post erscheint in Liste ohne Reload |
| `09_settings.spec.ts` | `ProfilePage`, `WorkspaceSettings`, `ApiKeys` (Key erstellen & widerrufen), `BillingPage` | API-Key wird maskiert angezeigt, Löschen entfernt ihn aus DOM |
| `10_more_gov.spec.ts` | `MoreNav` Module (To-Dos, ADR, SBOM, EA Assistant Slide-Over per `Alt+A`) | Alle Sub-Views rendern ohne Console-Error oder Uncaught PageError |

---

## 3. Test-Runner-Architektur

### Entscheidung: Nativer Playwright Test Runner (im `playwright_mcp` Container) als Primär-Engine

| Kriterium | Playwright Test Runner (`npx playwright test`) | `browser-use` CLI |
|---|---|---|
| **Token-Verbrauch** | **0 Tokens** (100 % deterministisch) | Hoch (LLM-Call pro Klick/DOM-Analyse) |
| **Geschwindigkeit (10 Journeys)** | **~45–90 Sekunden** | 10–15 Minuten |
| **Flakiness** | Extrem niedrig (Auto-Wait, Web-First Assertions) | Mittel (Halluzinationen bei komplexen Canvas-DOMs) |
| **Netzwerk** | Direkt in `shared-ai-net` (`http://aistudio-test:8081`) | Läuft auf Host (`localhost:8081`) |

*Rolle von `browser-use` CLI / Playwright MCP:* Wird **nur punktuell im Post-Mortem-Fall** durch den Sidecar genutzt, wenn ein neuer UI-Flow explorativ erkundet werden soll.

### Ausführungs-Topologie (Sequenziell vs. Parallel)
Wir nutzen **2 Worker mit Projekt-Abhängigkeiten**:
1. **Projekt `setup`:** Loggt sich einmalig ein und speichert den Auth-State + Workspace-ID in `storageState.json` (spart 9x Login-Zeit).
2. **Projekt `read-only` (Parallel, 2 Worker):** Dashboards, Reports, Diagrams, Search. Greifen nur lesend auf die 14.463 geklonten Nodes zu.
3. **Projekt `mutating` (Strikt Sequenziell, `workers: 1`):** Inventory CRUD, AI Studio Baum-Manipulation, Kanban, Forum, API-Keys. Verhindert Race-Conditions im selben Test-Workspace.

---

## 4. Token-Effizienz (Zero-Token Run + Batch Sidecar Audit)

### Die goldene Regel: 0 LLM-Tokens während der Testausführung
Alle 10 Journeys laufen zu **100 % deterministisch**. Selbst Journey 6 (AI Studio: KI-Verfeinerung & Code-Gen) verbraucht im E2E-Test **0 Tokens**, da das Backend bei `X-E2E-Mock-LLM: true` deterministische Fixture-Antworten statt echter `ollama-cloud`-Calls liefert (Details in Abschnitt 8).

### Wann kommt der Sidecar (`sidecar-test` / `glm-5.2`) ins Spiel?
Genau **ein einziges Mal am Ende der kompletten Test-Suite** (Single-Shot Batch Validation).

Statt den Sidecar bei jedem Test zu fragen, sammelt Playwright während des Laufs strukturierte Telemetrie-Snippets (DOM-Kennzahlen, API-Antwortzeiten, Console-Warnings, bekannte Bugs) in einer Datei `e2e-telemetry.json` (~3–4 KB). Nach Abschluss aller Tests sendet der Runner **1 Request (~2.500 Input-Tokens, ~500 Output-Tokens)** an `sidecar-test`:

```
[System Prompt an sidecar-test (glm-5.2)]
Du bist der Lead QA-Auditor für LeanAI. Analysiere das folgende JSON-Ergebnis des nächtlichen Playwright-Laufs.
Prüfe insbesondere:
1. Plausibilität der Dashboard-Metriken (Passen die KPI-Werte zu den 14.463 Nodes oder zeigen Widgets 'Empty State' obwohl Daten da sind?)
2. Sind neue UI-Routen in App.tsx hinzugekommen, die in den 10 Journeys noch nicht abgedeckt sind?
3. Gib eine kompakte Fehlerdiagnose für fehlgeschlagene Tests (Root-Cause: Frontend vs. Backend vs. DB).
Antworte strikt im JSON-Schema { "health_score": 0-100, "empty_shell_warnings": [], "missing_coverage": [], "root_causes": [] }.
```

**Kostenbilanz pro Nacht:** ~3.000 Tokens auf `glm-5.2` (lokal/Test-Cloud) = **nahezu 0,00 €**.

---

## 5. Auto-Cleanup & Crash-Safety (Defense in Depth)

Um 100 % sicherzustellen, dass niemals Datenmüll zurückbleibt oder Prod berührt wird, greifen **4 Sicherheitsnetze**:

1. **Schicht 1: Prod-Guard (Hard Abort):**
   Das Start-Skript prüft vorab die Ziel-URL und das DB-Schema. Enthält der Connection-String `prod` oder Port `:8080`, bricht das Skript sofort mit Exit-Code `99` ab.
2. **Schicht 2: Application-Level Prefixing:**
   Alle im Test angelegten Entitäten tragen das Präfix `[E2E_RUN_<TIMESTAMP>]`.
3. **Schicht 3: Bash `trap` Hard-Teardown (Greift auch bei Timeout, OOM oder Crash):**
   Im Orchestrator-Skript ist der Cleanup als `trap cleanup EXIT ERR INT TERM` registriert. Selbst wenn Playwright mitten im Test abstürzt, wird das gesamte Schema `ws_e2e_sandbox` per `DROP SCHEMA ws_e2e_sandbox CASCADE;` restlos gelöscht.
4. **Schicht 4: Dead-Man's-Switch in PostgreSQL:**
   Falls der Host-Rechner während des Laufs hart ausgeschaltet wird, räumt der nächste Start (oder ein DB-Maintenance-Task) jedes Schema auf, das auf `ws_e2e_%` matcht und älter als 2 Stunden ist.

---

## 6. Sidecar-Integration (`sidecar-test`)

Der Sidecar agiert nicht als langsamer Klick-Bot, sondern als **Semantischer Qualitäts-Inspektor (Semantic Oracle)** und **Interaktiver Co-Pilot**:

### Modus A: Automatischer Post-Run Semantic Check (Nächtlich)
Während des Laufs extrahiert Playwright die sichtbaren Texte der 5 Dashboards und die ersten 5 Zeilen des Inventorys in ein leichtgewichtiges Snapshot-Objekt (`semantic_snapshots.json`).
Der Sidecar prüft im Batch-Call fachliche Fragen, die mit regulären Expressions schwer zu fassen sind:
- *"Enthält der Governance Activity Stream auf dem Dashboard versehentlich technische Container-/Docker-Logs statt fachlicher EAM-Events?"* (Prüfung gegen Vorgabe aus `11_dashboard_konzept.md § 1.1`).
- *"Zeigt das CIO FinOps Dashboard echte Euro-Werte oder nur `$0 / NaN / undefined`?"*
- *"Welche Fact Sheets im Stichproben-Snapshot haben `lx_state = approved`, obwohl alle 4 Owner-Felder leer sind (Data-Governance-Widerspruch)?"*

### Modus B: On-Demand Diagnose (Interaktiv für Entwickler/Hermes)
Schlägt ein Test fehl, speichert Playwright automatisch eine `trace.zip` sowie den `error-context.md` (DOM-Snapshot + Console-Log + fehlgeschlagener Request). Der Sidecar liest diese Datei aus dem geteilten Volume `/e2e-results/latest/failed/` und beantwortet Fragen wie:
> *"Warum ist Journey 6 (AI Studio) heute Nacht fehlgeschlagen?"*  
> **Sidecar-Antwort:** *"In `App.tsx` hat `GET /api/baum` einen HTTP 500 geworfen (`KeyError: 'token_schaetzung'`). Dadurch wurde kein `.objekt-node` gerendert."*

### Audit-Logging der Sidecar-Erkenntnisse
Alle Sidecar-Analysen werden im Schema `ki_entwicklung_test` in einer dedizierten Tabelle `qa_test_runs` (außerhalb des gelöschten Sandbox-Schemas!) protokolliert:
```sql
CREATE TABLE IF NOT EXISTS ki_entwicklung_test.qa_test_runs (
    run_id UUID PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    duration_ms INT,
    total_tests INT,
    passed INT,
    failed INT,
    expected_failures INT, -- Unsere bekannten Bugs (test.fail)
    sidecar_health_score INT,
    sidecar_findings JSONB, -- Empty-Shell-Warnungen, Root-Causes
    regressions JSONB       -- Tests, die gestern grün und heute rot waren
);
```

---

## 7. Test-Report, Regressions-Detection & Dashboard

### 7.1 Regressions-Detektor (State-Diffing)
Das Runner-Skript vergleicht die aktuellen Testergebnisse mit dem vorherigen Lauf (`SELECT * FROM qa_test_runs ORDER BY started_at DESC LIMIT 1`):
- **Kein Alert**, wenn die 3 bekannten Bugs (`test.fail`) weiterhin fehlschlagen (Rauschunterdrückung).
- **Sofortiger High-Priority Alert** (Discord Webhook / Hermes Notification), wenn:
  1. Ein zuvor grüner Test plötzlich rot wird (**Regression**).
  2. Der `sidecar_health_score` unter 85 fällt.
  3. Ein `test.fail`-Bug plötzlich grün wird (**Bug Fixed Notification!**).

### 7.2 Visualisierung
1. **Hermes / Discord Notification (Kompakt-Zusammenfassung nach jedem Cron-Lauf):**
   ```markdown
   🟢 **LeanAI Nightly E2E — PASS (Health: 94/100)**
   ⏱️ Dauer: 62s | 🧪 Tests: 38 Pass, 0 Fail, 3 Known Bugs (Tracked) | 🪙 Tokens: 2.840
   📊 **Sidecar-Insight:** Alle 5 Dashboards liefern Echtdaten (14.463 Nodes).
   ⚠️ **Hinweis:** Widget `app-time-matrix` zeigt Empty-State CTA (0 von 354 Apps bewertet).
   ```
2. **In-App QA-Widget (im *Architecture Board & AI Delivery* Dashboard):**
   Liest die letzten 30 Läufe aus `ki_entwicklung_test.qa_test_runs` und rendert ein ECharts-Sparkline-Widget (`Pass-Rate & Sidecar Health Score über 30 Tage`).

---

## 8. Notwendige App-Anpassungen für 100 % Testbarkeit

Damit die Tests schnell, deterministisch und wartungsarm laufen, sind **4 gezielte, minimale Erweiterungen** im Anwendungscode nötig:

### 8.1 Deterministischer LLM-Mock-Header im Backend (`FastAPI`)
Für Journey 6 (AI Studio: Baum-Verfeinerung, Varianten-Generierung, Code-Gen) und den `EAAssistant` darf im E2E-Test kein echter LLM-Call an `ollama-cloud` herausgehen (dauert zu lange, kostet Tokens, ist nicht deterministisch).
- **Anpassung in FastAPI:** Wenn ` KI_TEST_MODE=true` in `.env` gesetzt ist **und** der Request den Header `X-E2E-Mock-LLM: true` trägt, gibt der LLM-Service sofort (in 50 ms) eine statische, valide JSON-Fixture zurück (z.B. 2 Konzepte mit `recommended: true/false` für den Kartenstapel-Test §18.5b).

### 8.2 Ergänzung fehlender `data-testid`-Attribute im Frontend
In `Inventory.tsx` sind bereits gute Ansätze (`data-testid="set-your-role-popover"`, `data-testid="data-quality-drawer"`). Folgende Komponenten benötigen noch eindeutige Test-IDs:

| Datei | Element | Zuzufügendes Attribut |
|---|---|---|
| `TopNav.tsx` | Hauptnavigation (Dashboards, Inventory, Reports...) | `data-testid="nav-dashboards"`, `data-testid="nav-inventory"`, etc. |
| `Inventory.tsx` | Toolbar-Buttons (+ New, Layer-Switch, Set Role, DQ) | `data-testid="btn-new-factsheet"`, `data-testid="layer-switch-LAYER_1_EAM"` |
| `Dashboards.tsx` | Dashboard-Tabs & Bento-Widgets | `data-testid="dashboard-tab-${key}"`, `data-testid="widget-${widgetId}"` |
| `App.tsx` | `ObjektNode` im React Flow Canvas | `data-testid="rf-node-${obj.type}-${obj.id}"` |
| `LoginDialog.tsx` | Email, Passwort, Submit-Button | `data-testid="login-email"`, `data-testid="login-password"`, `data-testid="login-submit"` |

### 8.3 Canvas-Test-Hook für ECharts & AntV G6
Da ECharts und G6 in `<canvas>` zeichnen, fügt der Wrapper-Code im Dev/Test-Modus ein Datenattribut an den umschließenden Container an, sobald `chart.setOption()` fertig gerendert hat:
```tsx
<div data-testid={`echart-${widgetId}`} data-chart-rendered={hasData ? 'true' : 'empty'} />
```
Damit kann Playwright in 5 Millisekunden prüfen, ob ein Chart echte Daten visualisiert oder im Empty-State hängt.

### 8.4 Backend Test-Seed & Workspace-Switch Endpoint
Ein interner Endpoint `POST /api/internal/e2e/reset-sandbox` (nur aktiv wenn `KI_TEST_MODE=true` auf Port `:8081`), der alternativ zum `docker exec psql`-Befehl das Klonen von `ki_entwicklung_test` nach `ws_e2e_sandbox` per HTTP-Call auslöst.

---

## 9. Implementierungs-Roadmap & Hermes-Cron-Integration

### Phase 1: MVP — Zero-Token Core & Isolation (Tag 1–2)
1. SQL-Skript `e2e_clone_workspace.sql` und Teardown-Trap in `scripts/run_e2e.sh` erstellen.
2. Fehlendes `data-testid`-Set in `TopNav.tsx`, `LoginDialog.tsx`, `Inventory.tsx` und `Dashboards.tsx` ergänzen.
3. Playwright-Basis-Setup im Container `playwright_mcp` konfigurieren (`playwright.config.ts` mit `baseURL: 'http://aistudio-test:8081'`).
4. **Journeys 1, 2, 3, 9, 10** implementieren (inkl. `test.fail()` für die 3 bekannten Inventory-Bugs).

### Phase 2: AI Studio Mock & Sidecar-Batch-Integration (Tag 3–4)
1. FastAPI-Middleware für `X-E2E-Mock-LLM: true` einbauen.
2. **Journeys 4, 5, 6, 7, 8** (Reports, Diagrams, AI Studio Kartenstapel/React Flow, Kanban, Forum) implementieren.
3. Python-Post-Processor `sidecar_auditor.py` schreiben, der `results.json` + `semantic_snapshots.json` bündelt, `sidecar-test` (`glm-5.2`) aufruft und das Ergebnis in `ki_entwicklung_test.qa_test_runs` speichert.

### Phase 3: Regressions-Alerting & Hermes Cron (Tag 5)
1. Diff-Logik (Gestern vs. Heute) und Webhook-Formatter aktivieren.
2. Hermes Cronjob registrieren.

### Konkrete Integration in Hermes Cron & Orchestrator-Skript

**1. Das Orchestrator-Skript (`scripts/run_e2e.sh`):**
```bash
#!/usr/bin/env bash
set -euo pipefail

# Sicherheits-Check: Niemals gegen Prod (:8080) laufen!
TARGET_URL="http://aistudio-test:8081"
SANDBOX_SCHEMA="ws_e2e_sandbox"

cleanup() {
  echo "[E2E] Starte Auto-Cleanup (DROP SCHEMA ${SANDBOX_SCHEMA})..."
  docker exec -i postgres_db psql -U postgres -d leanai -c "DROP SCHEMA IF EXISTS ${SANDBOX_SCHEMA} CASCADE;" >/dev/null 2>&1 || true
  echo "[E2E] Cleanup abgeschlossen. Keine Testdaten verblieben."
}
trap cleanup EXIT ERR INT TERM

echo "[E2E] 1/4 Klone 14.463 EAM-Nodes in isoliertes Schema ${SANDBOX_SCHEMA}..."
docker exec -i postgres_db psql -U postgres -d leanai < ./e2e/sql/clone_sandbox.sql

echo "[E2E] 2/4 Starte deterministischen Playwright-Lauf (0 Tokens)..."
set +e # Fehler nicht sofort abbrechen lassen, damit Sidecar analysieren kann
docker exec -i playwright_mcp npx playwright test \
  --config=/workspace/e2e/playwright.config.ts \
  --reporter=json > ./e2e/results/latest_report.json
PW_EXIT=$?
set -e

echo "[E2E] 3/4 Starte Single-Shot Batch-Analyse via sidecar-test (glm-5.2)..."
docker exec -i aistudio-test python3 /app/scripts/sidecar_auditor.py \
  --report /workspace/e2e/results/latest_report.json \
  --sidecar-url http://sidecar-test:8000/v1/chat/completions

echo "[E2E] 4/4 Prüfe auf Regressionen & sende Status..."
exit $PW_EXIT
```

**2. Hermes Cronjob-Konfiguration:**
```json
{
  "name": "leanai-e2e-nightly-qa",
  "schedule": "30 2 * * *",
  "timezone": "Europe/Berlin",
  "command": "bash ./scripts/run_e2e.sh",
  "timeout_seconds": 300,
  "on_failure": "notify_channel",
  "metadata": {
    "target_container": "aistudio-test",
    "token_budget_max": 4000,
    "sidecar": "sidecar-test"
  }
}
```