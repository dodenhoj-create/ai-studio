# LeanAI (Julyve v006) — Enterprise Dashboard & UX-Architekturkonzept

**Status:** Target Architecture Specification  
**Fokus:** Beseitigung der „Empty Shell“-Problematik, ECharts-Visualisierung, Actionable Governance (EU AI Act) und nahtlose Brücke zwischen EAM (Ebene 1), KI-Entwicklung (Ebene 2) und Run-Environments (Ebene 0).

---

## 1. Widget-Katalog (Inhalt & Daten-Architektur)

Um das Problem der „leeren Hüllen“ zu lösen, wird jedes Widget an konkrete SQL-Aggregationen auf den 14.463 Bestandsknoten gebunden und erhält einen **Actionable Empty State** (Call-to-Action mit Deep-Link oder 1-Klick-KI-Assistent).

### 1.1 Kern-Widget-Spezifikation

| Widget-ID | Name | EAM-Metrik / Inhalt | Datenquelle (Backend-Query / Endpoint) | Empty State Action (CTA) |
| :--- | :--- | :--- | :--- | :--- |
| `kpi-ribbon` | **Executive KPI Ribbon** | 1. Total Fact Sheets (14.463)<br>2. Quality Seal % (`APPROVED`/`TOTAL`)<br>3. 4-Pillar Owner Coverage %<br>4. Ø Completion Score | `GET /api/eam/dashboards/{key}/kpis`<br>`SELECT count(*), avg(completion_score) FROM architecture_nodes WHERE ...` | Button: `⚡ Start Data Quality Campaign` (öffnet Survey-Wizard für Top-Lücken) |
| `my-todos` | **Action Items & Sign-Offs** | Gebrochene Seals (`BROKEN`), fehlende Pflicht-Owner bei eigenen Apps, offene Board-Reviews (`BOARD_DRAFT`) | `GET /api/eam/todos?assigned_to=me`<br>Filtert auf `owner_bo/do/io/ao = current_user` OR `seal_state = 'BROKEN'` | `🎉 Inbox Zero!`<br>Sub-CTA: `🔍 Unassigned Apps prüfen (346 ohne AI-Owner)` -> Filtert Inventory |
| `seal-breakdown` | **Quality Seal & Data Health** | Verteilung: `APPROVED`, `DRAFT`, `BROKEN`, `REJECTED` getrennt nach den 5 Haupt-Typen (App, ITC, Interface, BC, DataObject) | `GET /api/eam/stats/seals`<br>`GROUP BY node_type, lx_state` | `📊 Noch keine Seals vergeben.`<br>CTA: `✅ Auto-Approve Rules konfigurieren` |
| `lifecycle-dist` | **Lifecycle & Obsolescence** | Phasenverteilung (Plan, PhaseIn, Active, PhaseOut, EndOfLife) für Klasse A (Apps + 13.203 ITCs) | `GET /api/eam/stats/lifecycle`<br>Extrahiert `properties->>'lifecycle_phase'` | `📅 Keine Lifecycle-Daten.`<br>CTA: `🔄 Aus Reference Catalog (EOL) synchronisieren` |
| `eam-activity` | **Governance Activity Stream** | **Kein Docker-Log!** Nur Fach-Events: Seal-Änderungen, Owner-Zuweisungen, ADR-Entscheide, L2-Code-Deployments | `GET /api/eam/audit-stream?types=SEAL,OWNER,BOARD,DEPLOY` (Tabelle `eam_audit_log`, gefiltert `source != 'container_daemon'`) | `🕘 Keine Governance-Aktivitäten im Zeitraum.`<br>CTA: `📝 Erste Architektur-Entscheidung (ADR) anlegen` |
| `app-time-matrix` | **TIME-Quadrant Portfolio** | 354 Applications nach *Technical Fit* vs. *Business Value* + TCO-Blasengröße | `GET /api/eam/reports/app-portfolio-time` (ECharts Scatter-Payload) | `🎯 0 von 354 Apps bewertet.`<br>CTA: `📋 TIME-Assessment Survey an Business Owner senden` |
| `itc-sprawl` | **IT-Component Sprawl & EOL** | Verhältnis 13.203 ITCs zu 354 Apps (Ø 37,3 ITCs/App); Top-10 Provider mit EOL-Risiko | `GET /api/eam/stats/itc-sprawl`<br>Join `Application` -> `architecture_edges` -> `ITComponent` | `🧩 Keine Verknüpfungen App <-> ITC.`<br>CTA: `✨ KI-Auto-Discovery aus SBOM/RunEnv starten` |
| `interface-blast` | **Interface Blast Radius** | Top-10 vernetzte Apps (aus 501 Interfaces) + ungeklärte `DataObject`-Flüsse (89 Objekte) | `GET /api/eam/reports/interface-circle`<br>Degree-Centrality Query auf `architecture_edges` | `🟧 Keine Schnittstellen-Topologie.`<br>CTA: `➕ CSV/API-Gateway Import starten` |
| `l2-pipeline` | **AI Studio Delivery Funnel** | Konversion Ebene 2: `idee` → `konzept` → `design` → `entscheidungstabelle` → `code` → `test` → `RunEnvironment` | `GET /api/eam/studio/funnel`<br>`WHERE layer = 2 GROUP BY node_type, status` | `💡 Keine aktiven KI-Entwicklungsprojekte.`<br>CTA: `⚡ Neue App-Idee im AI Studio starten` |

---

## 2. Visualisierung & Layout-System

Statt einfacher CSS-Progress-Bars (wie im aktuellen `Dashboards.tsx`) wird **Apache ECharts 5.5** als einheitliche Rendering-Engine für alle analytischen Widgets eingesetzt.

### 2.1 Zuordnung: Metrik → Chart-Typ

| Metrik-Typ | Aktuell (Ist) | Ziel-Visualisierung (Soll) | Begründung (UX) |
| :--- | :--- | :--- | :--- |
| **Quality Seals** | Simpler Balken (`div` width %) | **ECharts Nested Donut + Center-KPI** | Zeigt Gesamt-Approval-% in der Mitte, innen die Status, außen die Aufteilung nach `Application` vs. `ITComponent`. |
| **Lifecycle (Klasse A–D)** | Text-Badges (`span`) | **100% Stacked Horizontal Bar Chart** | Macht sofort sichtbar, wie viele der 13.203 IT-Components in `PhaseOut` / `EOL` stecken. |
| **Business Capability × App** | Fehlt im Dashboard | **Interaktive ECharts Heatmap / Treemap** | 107 Capabilities als Kacheln, eingefärbt nach App-Dichte oder Kritikalität. |
| **Datenflüsse (501 Interfaces)**| Fehlt im Dashboard | **Sankey-Diagramm / Chord-Graph** | Zeigt Quelle → `Interface` → Ziel inkl. übertragener `DataObjects` (DSGVO/KRITIS-Relevanz). |
| **Ebene-2 KI-Generierung** | Fehlt im Dashboard | **Stage-Gate Funnel / Kanban-Minimap** | Visualisiert Durchlaufzeiten von `idee` bis `deploy`. |

### 2.2 Bento-Grid-System & Widget-Größen (12-Spalten-Raster)

Abkehr vom starren `repeat(3, minmax(280px, 1fr))` hin zu einem **12-Column CSS Grid** (`grid-template-columns: repeat(12, 1fr)`, `grid-auto-rows: minmax(110px, auto)`):

*   **Size XS (KPI-Tile):** `col-span: 3`, `row-span: 1` (110px Höhe) — Große Zahl, Sparkline (30-Tage-Trend), Delta-Badge (`+4.2%`).
*   **Size S (Kompakt-Chart):** `col-span: 4`, `row-span: 2` (234px Höhe) — Donuts, Owner-Coverage-Gauge, Quick-Links.
*   **Size M (Standard-Panel):** `col-span: 6`, `row-span: 2` (234px Höhe) — Stacked Bars, To-Do-Listen mit Inline-Actions, AI-Act-Artikel-Grid.
*   **Size L (Deep-Dive / Matrix):** `col-span: 8`, `row-span: 3` (358px Höhe) — TIME-Bubble-Chart, Capability-Heatmap, Activity-Stream.
*   **Size XL (Full-Width Canvas):** `col-span: 12`, `row-span: 3` — Sankey-Dataflow, Roadmap-Gantt.

**Responsive Breakpoints:**
*   `>= 1440px (Desktop XL)`: 12 Spalten
*   `1024px – 1439px (Laptop)`: 8 Spalten (Span 6 wird zu Span 4, Span 8 zu Span 8)
*   `< 768px (Mobile/Tablet)`: 1 Spalte (`flex-direction: column`), komplexe Heatmaps/Sankeys werden durch Top-5-Summary-Listen ersetzt.

---

## 3. Interaktivität & User-Flows (Zero-Dead-End-Prinzip)

**Problem im Ist-Code:** `onOeffnen={() => { window.location.hash = '#/inventory' }}` verwirft den kompletten Kontext. Der User landet im ungefilterten Inventory mit 14.463 Knoten.

### 3.1 Kontextsensitives Drill-Down-Routing
Jeder Klick auf ein Chart-Segment (ECharts `on('click', params)`) navigiert mit **URL-codierten Facetten-Filtern** oder öffnet das **Global Slide-Over Drawer**:

1.  **Chart-Segment → Gefiltertes Inventory:**
    *   *Klick auf Donut-Segment „Quality Seal: BROKEN“*:  
        `#/inventory?seal=BROKEN&type=Application`
    *   *Klick auf AI-Owner-Lücke*:  
        `#/inventory?type=Application&missing_owner=ao&edit_mode=inline` (aktiviert sofort den Inline-Edit-Modus in AG Grid).
2.  **Listen-Eintrag → Fact-Sheet Quick-Drawer (Kein Seitenwechsel!):**
    *   Klick auf ein Item in `My To-Dos` oder `Latest Updates` öffnet rechts ein **Slide-Over-Panel (480px breit)** direkt über dem Dashboard.
    *   Darin editierbar: 4 Owner-Felder, Quality-Seal-Bestätigung, AI-Act-Klassifizierung. Nach dem Speichern aktualisiert sich das Dashboard im Hintergrund (Optimistic UI).

### 3.2 Globale Dashboard-Filterleiste (Sub-Header)
Unterhalb des Dashboard-Titels wird eine persistente Filterleiste eingefügt, die alle Widgets des aktiven Dashboards gleichzeitig steuert:
*   **Time-Travel-Stichtag:** `Heute (Live)` | `Q1/2026` | `Q4/2026` | `+12 Monate (Plan-Architektur)`
*   **Org-Unit / UserGroup:** `Alle` | `AHD` | `GEHE`
*   **Business Capability (L1):** Dropdown über die Top-Level-Capabilities
*   **Layer-Toggle:** `[x] L0 RunEnv` `[x] L1 EAM` `[x] L2 AI-Dev`

### 3.3 Direkte Quick-Actions im Widget-Header
Jeder `WidgetRahmen` erhält neben dem Drag-Handle (`⠿`) ein Kontext-Aktionsmenü:
*   `➕ Daten erfassen` (öffnet Batch-Edit-Modal für die im Widget gezeigte Lücke)
*   `✨ KI-Vorschlag generieren` (startet LLM-Inferenz, z.B. „Schlage AI-Owner basierend auf IT-Owner und Git-Commits vor“)
*   `📊 Als Vollbild-Report öffnen` (leitet zu `#/reports/{matching_report_id}` weiter)

---

## 4. Datenfluss & Backend-Architektur

### 4.1 Fehlende & zu erweiternde API-Endpoints

| Methode & Pfad | Zweck | Wichtige Query-Logik / Fix |
| :--- | :--- | :--- |
| `PUT /api/eam/dashboards/{key}/layout` | **Persistiert Drag-&-Drop** | Speichert `widgetReihenfolge` + `span`-Größen in `user_dashboard_prefs (user_id, workspace_id, dashboard_key, layout_json)`. Aktuell geht das Layout bei F5 verloren! |
| `POST /api/eam/dashboards/custom` | **User-Defined Dashboards** | Erstellt eigene Dashboards aus dem Widget-Baukasten + Teilen-Funktion (`shared_with_me`). |
| `POST /api/eam/nodes/batch-patch` | **Inline-Quick-Fix vom Dashboard** | Erlaubt das Setzen von `ai_owner`, `risk_class`, `seal_state` für $N$ Knoten direkt aus einem Dashboard-Modal heraus. |
| `GET /api/eam/dashboards/{key}/stream` | **Gefilterter Activity-Feed** | **Fix für Problem #4:** Filtert strikt auf `event_domain IN ('EAM_FACT_SHEET', 'BOARD_DECISION', 'AI_STUDIO_BUILD')`. Docker-/RunEnv-Container-Logs werden in eine separate Metrik `l0_health_incidents` aggregiert, statt den Activity-Stream zu fluten. |

### 4.2 Datenbank-Migration für den EU AI Act Gap
Um die im Kontext genannten Lücken (`risk_class`, `conformity_status`, `FRIA`, `post_market_monitoring` fehlen) zu schließen, ohne das Schema pro Tenant zu brechen, wird das JSONB-Feld `properties` auf `architecture_nodes` durch einen **funktionalen GIN-Index** ergänzt und über Pydantic validiert:

```sql
-- In jedem Tenant-Schema (via Migration):
ALTER TABLE architecture_nodes
  ADD COLUMN IF NOT EXISTS ai_owner_id UUID REFERENCES users(id),
  ADD COLUMN IF NOT EXISTS ai_act_meta JSONB DEFAULT '{}'::jsonb;

-- Struktur von ai_act_meta:
-- {
--   "is_ai_system": true,
--   "risk_class": "unacceptable" | "high" | "limited" | "minimal" | "unclassified",
--   "conformity_status": "not_started" | "in_progress" | "completed" | "not_applicable",
--   "fria_status": "required" | "in_progress" | "completed" | "not_required",
--   "post_market_monitoring": boolean,
--   "annex_iii_category": "biometrics" | "critical_infra" | "employment" | "credit_scoring" | null
-- }

CREATE INDEX IF NOT EXISTS idx_nodes_ai_act_meta ON architecture_nodes USING gin (ai_act_meta);
```

### 4.3 Caching & Realtime-Strategie
*   **Server-Side Aggregation via Materialized Views:** Bei 14.463 Knoten (davon 13.203 IT-Components) dauern `GROUP BY`-Queries über JSONB-Felder ca. 80–200 ms. Eine Materialized View `mv_workspace_dashboard_stats` wird alle 60 Sekunden (`CONCURRENTLY`) oder per Trigger nach Bulk-Edits aktualisiert. Antwortzeit sinkt auf **< 8 ms**.
*   **Hybrid-Kommunikation (REST + SSE):**
    *   Initialer Load: `GET /api/eam/dashboards/{key}/data` (gecacht in Redis mit Key `dash:{workspace_id}:{key}:{filter_hash}`, TTL 30s).
    *   Realtime-Updates: **Server-Sent Events (`GET /api/eam/events/sse`)** für den Activity-Stream, Seal-Brüche und KI-Build-Fortschritte im AI Studio. (Kein schwergewichtiger WebSocket nötig, da unidirektionaler Push).

---

## 5. Deep-Dive: EU AI Act & GRC Dashboard (Lösung des Compliance-Gaps)

**Ist-Zustand laut Kontext:** 354 Applications, davon nur **8 mit AI Owner** (2,26 % Abdeckung), **0 mit `risk_class`**, keine `conformity_status`/`FRIA`/`post_market_monitoring`-Felder. Das aktuelle Dashboard zeigt überall „Keine Daten“.

### 5.1 Spezifische AI-Act-Widgets & Visualisierung

| Widget-ID | Titel | Visualisierung (ECharts) | Umgang mit dem aktuellen Daten-Gap (346 unklassifizierte Apps) |
| :--- | :--- | :--- | :--- |
| `ai-act-triage-funnel` | **AI System Discovery & Triage** | **Horizontaler 3-Stufen-Balken:**<br>1. Gesamt-Apps (354)<br>2. KI-Relevanz geprüft ($X$)<br>3. Klassifiziert nach EU AI Act ($Y$) | Zeigt **„346 Apps ungeprüft (Grauzone)“** als dominanten orangen Balken. Klick auf den Balken öffnet den **1-Klick Triage-Assistenten**. |
| `ai-act-risk-pyramid` | **EU AI Act Risiko-Pyramide** | **4-Stufen-Pyramide (ECharts Funnel):**<br>🔴 Verboten (Art. 5)<br>🟠 High-Risk (Art. 6 / Annex III)<br>🔵 Transparenzpflicht (Art. 50)<br>🟢 Minimal Risk + ⚪ Unclassified (346) | Statt `gesamt === 0 -> "Keine Daten"` wird die Kategorie `Unclassified (346)` explizit als Risiko-Kategorie gerendert! |
| `ai-act-owner-gap` | **AI Ownership Gap (8 / 354)** | **Gauge-Chart (2,3%) + Action-Table** der Top-50 kritischen Apps ohne AI-Owner (sortiert nach Kritikalität / KRITIS-Tag) | Jede Zeile hat 2 Inline-Buttons:<br>1. `[👤 Übernehmen (Ich)]`<br>2. `[🔄 IT-Owner = AI-Owner setzen]` (Batch-Action!) |
| `ai-act-compliance-matrix` | **High-Risk Readiness Matrix** | **Heatmap:** Zeilen = High-Risk-Apps, Spalten = Pflichten (*FRIA*, *Conformity Assessment*, *Tech. Doc (Ebene 2)*, *Post-Market Monitoring*, *Human Oversight*) | Wenn noch 0 High-Risk-Apps existieren: Zeigt Vorschau-Kandidaten (Apps mit Tags `KRITIS`, `HR`, `Scoring`, `LLM` oder gekoppelten `aiModel`-IT-Components). |

### 5.2 Der „Actionable Owner & Risk Triage“-Workflow (direkt im Dashboard)
Um von **8/354** in unter 15 Minuten auf **100% Abdeckung** zu kommen, enthält das Widget `ai-act-owner-gap` den Button **`✨ KI-gestützte Massen-Klassifizierung starten`**:
1. Backend analysiert alle 354 Applications anhand ihrer Beschreibung, verknüpften `ITComponents` (z.B. Mistral, OpenAI, Python-ML-Libraries) und `BusinessCapabilities` (z.B. HR, Kreditvergabe).
2. Dashboard zeigt ein Review-Modal: *„LeanAI hat 18 potenzielle KI-Systeme erkannt und 336 Apps als ‚Kein KI-System / Minimal Risk‘ eingestuft. Für 142 Apps wird der bestehende IT-Owner als kommissarischer AI-Owner vorgeschlagen.“*
3. Mit **`[Alle 336 Unkritischen bestätigen]`** und **`[18 KI-Kandidaten einzeln prüfen]`** ist das Dashboard sofort mit validen Echtzeitdaten gefüllt.

---

## 6. Konkrete Definition der 5 Predefined Dashboards

### 6.1 Dashboard 1: `ahd-executive` — AHD Executive Cockpit
*Zielgruppe: C-Level, Enterprise Architects. Fokus: Gesamtbestand (14.463 Knoten), Datenqualität, Governance-Reife.*

*   **Row 1 (4× XS KPI-Tiles, Span 3):**
    1. `Total EAM Footprint`: **14.463** (Aufschlüsselung: 354 Apps, 13.203 ITCs, 501 Interfaces)
    2. `Quality Seal Ratio`: **X % Approved** (Zielwert: >80%)
    3. `4-Pillar Ownership`: **X % komplett** (BO/DO/IO/AO)
    4. `AI Transformation Rate`: **X Apps** mit aktivem Ebene-2-Build
*   **Row 2:**
    *   `bc-app-heatmap` (Size L, Span 8): **Business Capability Map (107 BCs)** eingefärbt nach Anzahl unterstützender Applications und Quality-Seal-Status.
    *   `seal-breakdown` (Size S, Span 4): **Nested Donut** der Quality Seals über alle 23 Typen.
*   **Row 3:**
    *   `my-todos` (Size M, Span 6): **Executive Sign-Offs & Broken Seals** (mit 1-Klick-Approve).
    *   `eam-activity` (Size M, Span 6): **Governance Activity Stream** (nur Business-Events: neue ADRs, freigegebene Architekturen, abgeschlossene Surveys).

### 6.2 Dashboard 2: `gehe-app-dataflow` — GEHE Application & Dataflow
*Zielgruppe: Solution Architects, Integration Leads, Datenschutz (DSGVO/KRITIS). Fokus: 354 Apps, 501 Interfaces, 89 DataObjects.*

*   **Row 1 (KPI-Ribbon):** `354 Applications` | `501 Interfaces` | `89 Data Objects` | `Ø Interfaces pro App (2.8)`
*   **Row 2:**
    *   `dataflow-sankey` (Size L, Span 8): **Sankey-/Chord-Diagramm** der Top-Datenflüsse zwischen Kernsystemen (z.B. *SAP FICO* ↔ *Phoenix WWS*) über die 501 Interfaces, filterbar nach den 89 `DataObjects`.
    *   `orphan-nodes` (Size S, Span 4): **Integrations-Lücken:** Interfaces ohne Quell-/Ziel-App, DataObjects ohne Data Owner (`DO`).
*   **Row 3:**
    *   `app-time-matrix` (Size M, Span 6): **TIME-Bubble-Chart** (Tolerate, Invest, Migrate, Eliminate) der 354 Apps. *Rechtsklick auf „Eliminate“-App startet Ebene-2-Ablöseprojekt.*
    *   `interface-blast` (Size M, Span 6): **KRITIS Blast Radius Table** — Welche Applikationen haben die meisten eingehenden/ausgehenden Abhängigkeiten?

### 6.3 Dashboard 3: `cio-finops` — CIO FinOps, Tech Obsolescence & RunEnv (Ebene 0 + 1)
*Zielgruppe: CIO, FinOps Manager, Infrastructure Leads. Fokus: 13.203 IT-Components, Provider, Ebene 0 (`RunEnvironment`).*

*   **Row 1 (KPI-Ribbon):** `Total Run Cost / TCO` | `13.203 IT-Components` | `EOL / PhaseOut Components (Risiko)` | `Active Run Environments (L0)`
*   **Row 2:**
    *   `itc-lifecycle-bars` (Size M, Span 6): **Stacked Bar Chart** der 13.203 IT-Components nach Lifecycle-Phase (`Plan`, `Active`, `PhaseOut`, `EndOfLife`). Klick auf `EndOfLife` zeigt betroffene Applications.
    *   `provider-tco-treemap` (Size M, Span 6): **Provider Concentration & Cost Treemap** (AWS, Azure, SAP, Microsoft, OpenSource-Anteil).
*   **Row 3:**
    *   `run-env-health` (Size M, Span 6): **Ebene 0 RunEnvironment Status** — Auslastung, Cloud-Cost-Drift und Deployment-Targets (Hier – und *nur* hier – gehören aggregierte Infrastruktur-/Container-Metriken hin!).
    *   `itc-redundancy` (Size M, Span 6): **Redundanz-Detektor:** Capabilities/Kategorien mit >3 gleichartigen IT-Components (Konsolidierungspotenzial).

### 6.4 Dashboard 4: `eu-ai-act-grc` — EU AI Act & GRC Compliance
*Zielgruppe: AI Officer, Legal/Compliance, CISO. Fokus: Regulierung, Risiko-Klassen, FRIA, AI Ownership (siehe Sektion 5).*

*   **Row 1 (KPI-Ribbon):** `AI Owner Coverage: 2.3% (8/354) [⚠️ Action]` | `Klassifizierte Systeme: 0/354` | `High-Risk (Art. 6): 0` | `Offene FRIAs: 0`
*   **Row 2:**
    *   `ai-act-triage-funnel` (Size M, Span 6): **Discovery & Classification Funnel** inkl. Button `✨ KI-Auto-Triage für 346 Apps`.
    *   `ai-act-risk-pyramid` (Size M, Span 6): **Risiko-Pyramide** (Unacceptable, High, Limited, Minimal, Unclassified).
*   **Row 3:**
    *   `ai-act-artikel-grid` (Size M, Span 6): **Interaktive Artikel-Kacheln** (Art. 5 Verbotene Praktiken, Art. 6 High-Risk, Art. 50 Transparenz, Annex III) + `Post-Market-Monitoring` Status.
    *   `ai-act-owner-gap` (Size M, Span 6): **Action-Liste der 346 Apps ohne AI-Owner** mit 1-Klick-Zuweisung (`Set Your Role: 🤖 AO`).

### 6.5 Dashboard 5: `arch-board-ai-delivery` — Architecture Board & AI Delivery (Ebene 1 ↔ Ebene 2 Brücke)
*Zielgruppe: Chief Architect, Lead Developers, Product Owners. Fokus: Der Julyve-USP (Idea → TOGAF-Baum → Code → Deploy).*

*   **Row 1 (KPI-Ribbon):** `Offene Board-Entwürfe (BOARD_DRAFT)` | `Aktive L2 KI-Projekte` | `Generierte Module / Code-Nodes` | `Test-Coverage (L2)`
*   **Row 2:**
    *   `l2-delivery-funnel` (Size L, Span 8): **Stage-Gate Pipeline über alle 10 Ebene-2-Typen:** Wie viele Objekte befinden sich in `idee` 💡 → `konzept` 📐 → `design` 🎨 → `prozess` ⚙️ → `entscheidungstabelle` 📊 → `datenmodell` 🗂️ → `modul` 🧱 → `code` 💻 → `test` 🧪?
    *   `board-kanban-mini` (Size S, Span 4): **Architecture Board Queue:** Karten im Status `BOARD_DRAFT` mit Direkt-Button `[🏛️ Im Board prüfen]`.
*   **Row 3:**
    *   `legacy-modernization` (Size M, Span 6): **Legacy-to-AI Bridge:** Welche der 354 Bestands-Apps (Ebene 1) haben bereits einen gekoppelten Ebene-2-TOGAF-Baum? Button: `[➕ Für Bestands-App KI-Modernisierung starten]`.
    *   `adr-log` (Size M, Span 6): **Letzte Architecture Decision Records (ADRs)** & gebrochene Architektur-Regeln.

---

## 7. Technologie-Empfehlungen & Performance-Architektur

### 7.1 Visualisierungs-Stack (Konsolidierung)
Da laut `02_ui_konzept.md` bereits Top-Level-Entscheidungen getroffen wurden, gilt für die Dashboards strikt:
1.  **Apache ECharts 5.5 (`echarts-for-react`):** Für **alle** Dashboard-Charts (Donut, Bar, Heatmap, Sankey, Funnel, Gauge, Treemap).
    *   *Vorteil:* Bereits für die 28+ Reports (`eam_reports.py`) gesetzt. Einziges Charting-Bundle, unterstützt Canvas/WebGL-Rendering und Dark-Mode-Themes (`#1e2128` Background) nativ.
    *   *Wiederverwendung:* Ein Report aus `/reports` kann als `<EChartWidget reportId="app-portfolio-time" compact={true} />` ohne doppelten Code direkt in jedes Dashboard eingebettet werden!
2.  **AG Grid v32 (Light-Mode / Mini-Grid):** Für tabellarische Dashboard-Widgets (`ai-act-owner-gap`, `interface-blast`) mit Inline-Editing.
3.  **`@dnd-kit/core` + `@dnd-kit/sortable`:** Ablösung des fragilen nativen HTML5-Drag-&-Drop in `Dashboards.tsx` (Zeile 168–215), um Touch-Support, flüssige Grid-Animationen und dynamisches Resizing (`span 4` ↔ `span 6`) zu ermöglichen.

### 7.2 Performance-Optimierung bei 14.463+ Knoten
*   **Kein Client-Side-Filtering von Rohdaten:** Das Dashboard lädt niemals alle 13.203 IT-Components ins Frontend, sondern ausschließlich voraggregierte ECharts-Series-Payloads (`< 15 KB` JSON pro Dashboard).
*   **IntersectionObserver Lazy-Loading:** Widgets außerhalb des initialen Viewports (Row 3+) rendern ihre ECharts-Canvas-Instanz erst, wenn sie in den sichtbaren Bereich scrollen.
*   **Stale-While-Revalidate (TanStack Query / SWR):** Wechsel zwischen Tabs (`All` | `Predefined` | Dashboard-Detail) zeigt gecachte Daten sofort (0 ms gefühlte Latenz) und aktualisiert im Hintergrund.

---

## 8. Priorisierte Umsetzungs-Roadmap (3 Phasen)

### Phase 1: MVP — „Quick Wins mit echten Daten & Zero Empty States“ (Sprint 1 — 1 Woche)
*Ziel: Sofortiger Mehrwert auf den bestehenden 14.463 Knoten ohne neue externe Libraries.*

1.  **Activity-Stream bereinigen (Backend):** Filter in `/api/eam/dashboards/{key}/data` anpassen, sodass Container-/System-Events ausgeblendet und echte Änderungen an `architecture_nodes` + `architecture_edges` geladen werden.
2.  **Kontext-Links statt Blind-Links:** `onOeffnen(id)` in `MyTodosWidget` und `LatestUpdatesWidget` übergibt die echte `node_id` (`#/inventory?select=${id}`) statt pauschal `#/inventory`.
3.  **Actionable Empty States:** Alle `Keine Daten`-Texte in `Dashboards.tsx` durch klickbare Call-to-Action-Buttons ersetzen (z.B. Sprung in den gefilterten Inline-Edit-Modus).
4.  **AI Act Datenbank-Felder & Triage-Zähler:** JSONB-Struktur `ai_act_meta` aktivieren; im AI-Act-Dashboard die **346 unklassifizierten Apps** und **346 fehlenden AI-Owner** explizit als rote/orange Action-Balken statt als `0 / Keine Daten` anzeigen.
5.  **Layout-Persistenz:** Widget-Reihenfolge nach Drag-&-Drop in `localStorage` (Sofort-Fix) und via `PUT /api/eam/dashboards/{key}/layout` in PostgreSQL speichern.

### Phase 2: Echte ECharts-Visualisierung & 12-Spalten-Bento-Grid (Sprint 2 — 2 Wochen)
*Ziel: Visuelle EA-Standard-Dashboards und Einbettung der bestehenden `eam_reports.py`-Endpunkte.*

1.  **ECharts-Integration in `Dashboards.tsx`:** Ersetzen der manuellen CSS-Balken durch wiederverwendbare Komponenten (`<DonutWidget />`, `<StackedBarWidget />`, `<HeatmapWidget />`, `<FunnelWidget />`).
2.  **Report-als-Widget-Brücke:** Einbindung der bereits im Backend vorhandenen 28+ Reports (`app-landscape`, `app-portfolio-time`, `bc-map`, `itc-tech-radar`) als konfigurierbare Dashboard-Widgets.
3.  **12-Column CSS Grid:** Umstellung des Bento-Grids auf die 5 Standardgrößen (`XS` bis `XL`) inkl. Widget-Größen-Umschalter (`1x` / `2x` Breite).

### Phase 3: Deep Interactivity, Batch-Governance & AI-Triage (Sprint 3 — 2 Wochen)
*Ziel: Vom passiven Reporting-Dashboard zur aktiven Governance-Schaltzentrale.*

1.  **Fact-Sheet Quick-Drawer:** Klick auf Knoten im Dashboard öffnet das rechte Slide-Over-Panel zum direkten Editieren von Ownern, Lifecycle und Quality Seal ohne Seitenwechsel.
2.  **Globale Dashboard-Filterleiste:** Time-Travel-Stichtag, `UserGroup` (AHD/GEHE) und `BusinessCapability`-Filter im Dashboard-Header.
3.  **KI-gestützter AI-Act-Triage-Wizard:** 1-Klick-Batch-Workflow direkt aus dem `eu-ai-act-grc`-Dashboard, um für die 354 Applications automatisch Risiko-Klassen und AI-Owner vorzuschlagen und per Sammel-Freigabe zu übernehmen.
4.  **Custom Dashboard Builder (`+ New Dashboard`):** Freies Zusammenstellen und Teilen (`Shared with Me`) eigener Dashboards aus dem 20+ Widgets umfassenden Katalog.