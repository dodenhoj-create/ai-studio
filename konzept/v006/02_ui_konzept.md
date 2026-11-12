# Julyve v006 — Dokument 02: UI-Konzept (LeanIX-Parität + KI-Brücke)

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [02_ui_konzept.md ← Sie befinden sich hier] · 00_zielbild · 01_eam_datenmodell · 03_ki_entwicklung · 04_multi_tenant · 05_bezahllmodell · 06_technologie_stack · 07_roadmap · 99_argon_review
**Querverweise:** Canvas-Engine-Entscheidung (G6 vs. React Flow) siehe `06_technologie_stack.md § 3` · Workspace-Switcher siehe `04_multi_tenant.md § 8`

---

## 1. Design-Philosophie: „Familiarity First, AI-Supercharged Second"

Wenn ein Architekt, CIO oder Applikationsverantwortlicher der AHD/GEHE-Gruppe Julyve öffnet, darf er **keine Lernkurve** bei der EAM-Bestandspflege erleben. Alle aus SAP LeanIX gelernten mentalen Modelle, Navigationspfade, Filter-Facetten, Quality Seals und Tastaturkürzel (`Ctrl+Shift+K` bzw. `Cmd+K`) funktionieren exakt wie gewohnt. Gleichzeitig erweitert Julyve die Oberfläche organisch um Ebene 2 (KI-Entwicklung) und Ebene 0 (Infrastruktur/FinOps).

## 2. Globale Top-Navigationsleiste

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [J] JULYVE   Dashboards | Inventory | Reports | Diagrams | ⚡ AI Studio & Board | More ▾    [🔍 Ctrl+Shift+K]    │
│ Workspace: AHD / GEHE Prod ▾                            [✨ EA & AI Assistant] [🔔 4] [✅ Seal: 68%] [👤 JD]     │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

Zusätzlich zur Command-Palette-Hotkey (§ 8) enthält die TopNav die durchgängige **Global Search Bar** (§ 9 — NEU in v006).

Die 6 Hauptnavigationspunkte:

1. **`Dashboards` (`/dashboards`)** — 100 % LeanIX-paritätisch: `All Dashboards | Predefined | User-Defined | Shared with Me`. Vordefinierte Mandanten-Dashboards: *AHD Executive*, *GEHE Application & Dataflow*, *CIO FinOps & Cloud Cost*, *EU AI Act & GRC Compliance*, *Architecture Board & AI Delivery*. Konfigurierbare Bento-Grid-Widgets: *My To-Dos & Ownership Sign-Offs*, *My Surveys*, *Meine aktiven Anwendungen*, *Quality Seal Breakdown* (Donut), *Lifecycle-Verteilung* (Stacked Bar über 5 Phasen), *Subscribed Fact Sheets*, *Activity Stream* (Live-Feed aller manuellen Edits, Board-Entscheidungen, KI-Deployments), *Quick Links*.
2. **`Inventory` (`/inventory`)** — tabellarische Schaltzentrale für alle Fact Sheets (§ 3).
3. **`Reports` (`/reports`)** — alle 28+ Enterprise-Reports inkl. persönlicher Sektion (`Shared with Me`, `Recently Used`, `My Reports`, `Favorites`) (§ 4).
4. **`Diagrams` (`/diagrams`)** — 5 Diagramm-Modi, 28+ gespeicherte Architektur-Views (§ 5).
5. **`⚡ AI Studio & Board` (`/studio` & `/board`)** — der Julyve-USP: Architecture-Board-Kanban (`BOARD_DRAFT` → `BOARD_APPROVED`), TOGAF-KI-Canvas (`idee` bis `code`/`test`), $2^n$-Entscheidungstabellen-Editor, 9-Phasen Legacy-Reverse-Engineering-Wizard, Run Environments (Ebene 0). Details: `03_ki_entwicklung.md`.
6. **`More ▾`** — Governance-Erweiterungen, 100 % LeanIX-paritätisch: *To-Dos & Action Items* (aus gebrochenen Seals, Board-Auflagen, fehlenden Ownern, Drift-Alerts), *Surveys* (Kampagnen-Engine an BO/DO), *Presentations* (Live-Präsentationsmappen ohne PowerPoint-Export-Verlust), *Architecture Decisions* (ADR-Register), *SBOM* (CycloneDX/SPDX-Explorer, Log4j-/CVE-Blast-Radius in 1 Klick), *Reference Catalog* (Vendor-Lifecycles, Standard-Capabilities), *Portals* (Fachbereichs-Self-Service), *Extension Hub & MCP Registry* (Azure, AWS, OEDIV, BMC Helix, Signavio, Lucidchart + MCP-Server-Tools/A2A-Runner), *EA & AI Assistant* (globaler Slide-Over per `Alt+A`).

## 3. Inventory (`/inventory`) — AG Grid

Repliziert das AHD-Sandbox-Layout und erweitert es um Ownership- und KI-Funktionen:

```
┌──────────────────────────────┬───────────────────────────────────────────────────────────────────────────────────┐
│ FILTER FACETS (Left Sidebar) │ INVENTORY HEADER: Showing 40 of 4.375 Results   [🛠 Data Quality Insights] [+ New]│
├──────────────────────────────┼───────────────────────────────────────────────────────────────────────────────────┤
│ 🔍 Search in results...      │ [x] Type: All  [x] Active Only  | Sort: Updated (desc) ▾ | View: Table | Matrix  │
│ ▾ LAYER SWITCH (Julyve)      ├────┬─────────────────────────┬──────────────┬───────────────┬──────────┬──────────┤
│  [ ] Layer 0: Run Envs (14)  │Ty. │ Name & Tags             │ Beschreibung │ Ownership     │ Quality  │ KI-Build │
│  [x] Layer 1: EAM (4.375)    │ 🟦 │ SAP FICO (GEHE)  [ERP]  │ Zentrales FI │ 👑 BO / 🛡️ DO │ ✅ 94 %   │ 🔗 L2-App│
│  [ ] Layer 2: KI-Dev (842)   │    │                         │              │ ⚙️ IO / 🤖 AO  │ 04.11.26 │  [✨ Open]│
│ ▾ TYPE (12 Typen, je Icon +  │ 🟦 │ Phoenix WWS Core [KRITIS]│ Warenwirt-   │ 🛡️ DO: Fehlt! │ ⚠️ 62 %  │ 🚀 In KI │
│   Live-Trefferzahl)          │    │                         │ schaftssystem│ 🤖 AO: J.Dod. │          │ (82 % rdy)│
│ ▾ HIERARCHY LEVEL (L1…L5)    │ 🟧 │ Schnittstelle Habel-Id. │ Dokumenten-  │ ⚙️ IO: R.Schm.│ 📝 45 %  │ ➕ Init  │
│ ▾ OWNERSHIP & SUBSCRIPTIONS  │    │                         │ übergabe     │               │          │ KI-Spec  │
│ ▾ DATA QUALITY / SEAL / TRASH│ 🟪 │ Mistral Large 2411 EU   │ aiModel      │ ⚙️ IO / 🤖 AO  │ ❌ 78 %  │ —        │
└──────────────────────────────┴────┴─────────────────────────┴──────────────┴───────────────┴──────────┴──────────┘
```

- **Facetten-Sidebar:** Live-Trefferzahlen hinter jeder Facette (`Application (328)`, `Quality Seal: Broken (2.950)` …) über gecachte Facetten-Aggregationen, Filterlatenz < 15 ms. **Layer-Switch** erlaubt, auch Ebene 0/2 in derselben Tabelle zu filtern.
- **Engine:** AG Grid v32 Enterprise mit Server-Side Row Model und Viewport-Virtualization (4.375 bis 100.000 Zeilen) — Entscheidung: `06_technologie_stack.md § 3`. TanStack Table bleibt nur für leichtgewichtige Dialog-Tabellen.
- **Type-Icon & Farbcodierung** für alle 23 Typen (LeanIX/TOGAF-Standards).
- **Set Your Role (1-Klick-Self-Assignment):** Popover zur sofortigen Eintragung als BO/DO/IO/AO oder RACI-Subscriber (`Responsible`/`Observer`).
- **Spalten:** Completion % (deterministisch, `na_fields`-bewusst), Lebenszyklus-Datum, Quality-Seal-Badge, 4-Owner-Leiste.
- **KI-Build-Spalte (Brücke nach Ebene 2):** zeigt gekoppelten TOGAF-Baum (`🔗 L2-App: 12 Nodes`) oder 1-Klick-Init (`➕ Init KI-Spec`).
- **Data Quality Insights:** aufklappbares Cockpit mit personalisierten Kacheln (*„My Applications with missing: Description (14) | Lifecycle (8) | Mandatory Owner (23)"*); Klick filtert + aktiviert Inline-Edit-Modus inkl. „✨ Mit KI aus Kontext vorschlagen".

## 4. Reports (`/reports`) — 28+ LeanIX-Reports out-of-the-box

Jeder Report nutzt denselben globalen Filter-Header (Zeitraum / Time-Travel-Stichtag, `UserGroup` wie AHD/GEHE, `BusinessCapability`, Tags, Lifecycle) und persönliche Sektionen. Alle Reports laufen auf Apache ECharts 5.5 (Canvas/WebGL) — Engine-Begründung: `06_technologie_stack.md § 3`.

| Kategorie | Reports (Parität zur AHD/GEHE-Sandbox) | Julyve-Mehrwert |
|---|---|---|
| Application Portfolio (8) | Landscape, Landscape with TCO, Landscape with TIME, Matrix, Portfolio TIME-Bubble, Radar, Roadmap, Sourcing & Usage | Rechtsklick auf `Eliminate`/`Migrate`-App startet direkt einen `ITArchitecture`-Ablöse-Entwurf fürs Board |
| Architektur-Board (3) | Board Matrix, Board Radar, Board Roadmap | Live-Fortschritt der Ebene-2-KI-Generierung im Zeitstrahl |
| Business Capability (3) | Cost, Map, Overview | Kosten/Reifegrad/`aiPotential` bis Tiefe L5 via `ltree` |
| IT Component & Tech (5) | Landscape, Location, Matrix, Roadmap, Technology Radar | ThoughtWorks-Style-Radar (`Adopt/Trial/Assess/Hold`), Vendor-Lifecycle |
| Interfaces & Projects (5) | Interface Circle Map, Project Landscape/Matrix/Portfolio/Roadmap | Chord-Graph aller Schnittstellenflüsse; NPV; blockierende Projekte |
| Provider, Lifecycle & Explorer (4+) | Provider Cost, Provider Portfolio, Lifecycle & Age, Inventory Explorer | Kritikalität, AVV-Status, End-of-Support-Risiken |

## 5. Diagrams (`/diagrams`) — 5 Modi

1. **`Data Flow`** — automatischer/kuratierter Datenfluss über `Application`, `Interface`, `DataObject`, `ITComponent` (Protokolle: REST, SOAP, IDoc, Kafka, SFTP).
2. **`Free Draw`** — freies Zeichnen mit Live-Fact-Sheet-Bindung (per Drag-&-Drop mit echten Knoten verknüpft; Auto-Update bei Inventory-Änderungen).
3. **`Lucidchart Integration`** — bidirektionaler Connector/Importer (`.vsdx`/Lucid-API), Shapes verknüpft mit Julyve-UUIDs.
4. **`HLD`** — standardisierte Schichten-Blueprints (Client → API-Gateway → Services → Data → `RunEnvironment`).
5. **`HLD Phoenix`** — As-Is/To-Be-Split oder Diff-Layer (grün = neu, gelb = geändert, rot = abgelöst) für Transformationsprogramme.

Render-Engine: AntV G6 v5 WebGL für großskalige Views (Blast-Radius, Dataflow-Gesamtübersicht), React Flow v12 für Free Draw/HLD und den Ebene-2-Baum — siehe `06_technologie_stack.md § 3` und `03_ki_entwicklung.md § 3`.

Importierte AHD/GEHE-Referenzdiagramme (Auswahl der 28+): *GIA Production/Test Environment*, *Datenfluss Habel-Ident*, *DWH Dataflow*, *GEHE Overview Application Dataflow*, *GEWOS Systemübersicht*, *SAP FICO Schnittstellen*, *Phoenix as-is/to-be*, *WIN as-is*, *Scan-PC Architektur*, *Alteryx Server Infrastructure*.

## 6. Full View (`/inventory/:type/:id`)

Klick auf ein Objekt öffnet die Full View (Slide-Over-Drawer oder Vollbild):

- **Sticky Header:** Typ-Icon, Name, `full_name`-Pfad, Quality-Seal-Button (inkl. 1-Klick-Bestätigung berechtigter Owner, `01_eam_datenmodell.md § 6.3`), Completion-Ring mit Feld-Popover + `Mark as N/A`, 4-Owner-Leiste, Action-Button **„⚡ Open in KI-Studio (Ebene 2)"**.
- **Linke Sprung-Navigation (10 Sections):** (1) Overview & Naming · (2) Ownership & RACI Governance · (3) Lifecycle & Transformation Milestones · (4) Business Context & Processes · (5) Functional/Technical Fit & Obsolescence-Risk · (6) Interfaces & Data Objects (Mini-Dataflow + CRUD-Matrix) · (7) Infrastructure & FinOps (Ebene 0) · (8) Compliance/GRC/GDPR-VVT/KRITIS/SOX/AI Act · (9) ⚡ Linked AI Execution Tree (Ebene 2, inkl. Drift-Status) · (10) Documents, SBOM, Comments & Audit History (Revision-Diff-Viewer über `architecture_node_revisions`).

## 7. Command Palette (`Ctrl+Shift+K` / `Cmd+K`)

Globales Spotlight-Modal (< 10 ms Aufbauzeit):

- **Instant Hybrid Search:** durchsucht parallel alle 4.375+ EAM-Fact-Sheets, alle 840+ KI-Objekte, alle 28+ Reports und 28+ Diagramme per Trigram- & Volltext-Index.
- **Quick Actions:** `> new app`, `> approve seal`, `> blast radius SAP FICO`, `> switch to studio` — Ausführung ohne Maus.
- **Direct AI Prompting:** Eingabebeginn `?` (z. B. `? Welche Schnittstellen von Phoenix WWS übertragen personenbezogene Daten ohne Verschlüsselung?`) → der EA & AI Assistant antwortet im Modal mit klickbaren Quell-Badges.

## 8. NEU in v006: Global Search Bar (Type-ahead)

Die Command Palette bleibt das Power-User-Tool (Hotkey + Actions + AI-Prompting). Für die **breite Nutzerbasis** (Stakeholder-Viewer, Fachbereich über Portals, Free-Viewer nach `05_bezahllmodell.md § 3`) kommt eine **immer sichtbare Suchleiste** in die TopNav — Suche ohne Shortcut-Wissen:

```
┌─────────────────────────────────────────────────────┐
│ 🔍  [phoenix____]                                   │
└─────────────────────────────────────────────────────┘
   ┌─────────────────────────────────────────────────────────────────────────┐
   │ 🏛️ Phoenix WWS Core                                                     │
   │    Auftragsmanagement (L2) › Handelssysteme (L1) ‧ Application ‧ KRITIS │
   │ 💡 Phoenix Order Service v2                                             │
   │    Phoenix WWS Core ‧ Ebene-2-Baum ‧ idee                               │
   │ 🟦 Phoenix Order Legacy                                                 │
   │    Auftragsmanagement (L2) › Handelssysteme (L1) ‧ Application          │
   │ 🟧 IF-104 Phoenix ↦ SAP FICO Buchungs-API                               │
   │    Phoenix WWS Core ‧ Interface ‧ REST                                  │
   │ ─── Weitere Treffer in Reports/Diagrams (3) ─────────────  Enter ▾ ───  │
   └─────────────────────────────────────────────────────────────────────────┘
```

1. **Type-ahead:** Ab 2 Zeichen debounced (~150 ms) Nachladen über denselben Trigram-/FTS-Suchdienst wie die Command Palette; ein gemeinsames Backend (`/api/v1/search?q=…`), zwei Präsentations-Modi.
2. **Typ-Icons:** Jedes Ergebnis führt das standardisierte 23-Typen-SVG-Icon — Typ-Erkennung vor dem Klick.
3. **Hierarchie-Sortierung:** Ergebnisse werden nicht nur nach Relevanz, sondern **hierarchisch geordnet** zurückgegeben: exakte Namens-Treffer → Parent-Kette (`BusinessCapability` L1→L2→L3 via `ltree`) als Breadcrumb unter dem Namen → Gruppierung nach Knotentyp (Applications vor Interfaces vor L2-Bäumen). Die Breadcrumbs machen die Filter-Facettierung überflüssig für den 80-%-Suchfall.
4. **Keyboard & Mouse:** `↑`/`↓`-Navigation, `Enter` öffnet die Full View, `Tab+Enter` öffnet den Split-Screen-Bridge (§ 10), Mehrfach-Treffer gruppiert nach Layer.
5. **Berechtigt:** Ergebnisse respektieren RLS/Autogen-ACL (`04_multi_tenant.md § 7`) — ein Viewer sieht nur lesbare Objekte.

## 9. NEU (Argon-Fix): UI für Proposed Change Drafts — Side-by-Side Diff-Approval

Das Zero-Trust Agentic Mutation Gate (`03_ki_entwicklung.md § 4`) erzeugt bei Agenten-Schreibzugriff auf genehmigte Objekte einen **Proposed Change Draft** (`app.is_agentic_session`-Trigger, siehe `04_multi_tenant.md § 7.2`). v006 spezifiziert jetzt, **wo** der Owner ihn sieht und **wie** er freigibt:

**Sichtbarkeit (3 Kanäle):**
1. **Full View:** Badge `⚡ Proposed Changes (2)` am Sticky Header — alle offenen Drafts zu diesem Objekt.
2. **Kachel im Dashboards-Widget *My To-Dos & Ownership Sign-Offs*:„2 KI-Änderungsvorschläge erwarten deine Freigabe"**.
3. **Benachrichtigungen (🔔)** + E-Mail/Teams-Link (`04_multi_tenant.md § 9`), adressiert an den Owner der jeweiligen Säule (technische Felder → IT Owner, `aiGovernance`-Felder → AI Owner usw.).

**Approval-Dialog (Side-by-Side):**

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ ⚡ Proposed Change — Phoenix Order Service v2 (Application)          ✅ Seal: APPROVED         │
├──────────────────────────────────────┬──────────────────────────────────────────────┬─────────┤
│ AKTUELL (APPROVED, Rev 84)           │ VORSCHLAG (Agent: claude-code, PAT jve_pat_9f2a…, 07.11. 14:32)        │
│                                      │                                                        │
│ technicalSuitability:  appropriate   │ technicalSuitability:  ❌ unreasonable    [feld-diff]  │
│ RTO: 1h                              │ RTO: 1h (unverändert)                                  │
│ Begründung des Agents:               │                                                        │
│   „Abhängig von Oracle Forms 11g     │                                                        │
│   (END_OF_LIFE) treibt Patching-     │                                                        │
│   Risiko die Technical Fit unter     │                                                        │
│   Schwelle" (Quelle: Drift-Scan #341)│                                                        │
├──────────────────────────────────────┴──────────────────────────────────────────────┬─────────┤
│ [✅ Approve]   [✏️ Edit & Approve]   [❌ Reject]   (nur IT Owner / Deputy — 1 Klick, mit Sign-Off)        │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Links** der aktuelle genehmigte Stand, **rechts** der Agentenvorschlag — feldweise diff-markiert, unveränderte Felder grau.
2. **Agenten-Transparenz:** welcher Agent/Key, wann, aus welchem Kontext (z. B. Drift-Scan-Quelle, verknüpfte ET-Knoten).
3. **Berechtigung:** Freigabe nur durch den zuständigen Ownership-Säulen-Owner (oder Deputy, `01_eam_datenmodell.md § 6.3`); Approve setzt den Owner-Sign-Off und schreibt die Revision regulär in die History.
4. **Edit & Approve:** Owner übernimmt den Vorschlag mit eigener Korrektur — der Diff-Dialog wird zum Edit.
5. **Reject:** Draft wird archiviert (Audit-Trail bleibt), Agent erhält keine Silent-Failure-Meldung.
6. **Multi-Draft:** mehrere Agentenvorschläge stapeln sich pro Objekt; Massen-Approve nur je Säule und nur gleichartiger Vorschläge.

## 10. Split-Screen Bridge (EAM ↔ KI-Studio)

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│ SPLIT-SCREEN BRIDGE MODE: [Links: Ebene 1 EAM Context & Guardrails] <===> [Rechts: Ebene 2] │
├──────────────────────────────────────────────┬──────────────────────────────────────────────┤
│ 🏛️ EAM CONTEXT (Application: Phoenix Order)  │ ⚡ KI-STUDIO CANVAS (React Flow - TOGAF Tree)│
│ • Board-Vorgabe: ADR-042 (Approved w/Cond.)  │      ┌──────────────────────────┐           │
│ • Ziel-RunEnv: Azure-EU-Central-1 (AKS)      │      │ 💡 idee: Phoenix Order   │           │
│ • Erlaubter Stack (Adopt): Python/FastAPI,   │      └────────────┬─────────────┘           │
│   PostgreSQL 16 · 🚫 Verboten: MySQL 5.7     │   [📏 attribut] [📐 design] [🔄 prozess]    │
│ • Schnittstellen-Verträge: IF-104, IF-209    │        [🧮 ET: Rabatt 2^4] [🧩 modul] →     │
│ • 🔒 Geerbte Vorgaben: RTO<1h, RPO=0, GDP    │              [💻 code] & [🧪 test: 24/24 ✅]│
│ [🔄 Sync Schema → DataObject] [🛡️ Drift: OK] │                                             │
└──────────────────────────────────────────────┴──────────────────────────────────────────────┘
```

- **Top-Down:** Button „🚀 In KI-Entwicklung öffnen/initialisieren" im `ITArchitecture`-/`Application`-Fact-Sheet → lädt links die verbindlichen Guardrails, rechts den TOGAF-Baum.
- **In-Place Context Bar:** im KI-Studio permanent sichtbar: gekoppelte Application, RunEnvironment, Live-Drift-Status (`🛡️ 0 Drift Violations`), 4 Owner.
- **Bottom-Up Auto-Sync:** neue `datenmodell`/`modul`-Knoten oder Reverse-Engineering-Importe bieten 1-Klick-Generierung eines `DataObject`-/`Interface`-Fact-Sheets in Ebene 1 an.

Fluss-Details und Agenten-Gate im Studio: `03_ki_entwicklung.md § 3–4`.

## 11. NEU (Argon-Fix): Ownership-Handover-Dialog beim Entfernen von Mitgliedern

Löscht ein Admin in `WorkspaceSettings.tsx` ein Mitglied, prüft das Backend zuerst `node_ownership_assignments` auf aktive Zuordnungen. Ist die Person noch Owner, poppt zwingend folgendes Modal auf (kein Blind-Entfernen möglich):

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ ⚠️ Ownership-Handover erforderlich                                                            │
│                                                                                               │
│ Thomas K. ist aktuell bei 14 Applikationen als ⚙️ IT Owner und                                │
│ bei 3 Applikationen als 🤖 AI Owner eingetragen.                                              │
│                                                                                               │
│ Nachfolger wählen:  [ Dropdown: Workspace-Mitglieder ▾ ]  — oder —                            │
│ [→ An hinterlegte Stellvertreter übertragen (Deputy-Failover, 17 Zuordnungen)]                │
│                                                                                               │
│ ☑ 4-Säulen-Zuordnungen atomar übertragen (Sign-Off-Zustände bleiben PENDING beim Nachfolger)  │
│ ☐ Zuordnungen stattdessen lösen  →  betroffene Quality Seals wechseln auf BROKEN              │
│   (⚠️ 14 Applikationen verlieren ihr APPROVED-Siegel!)                                        │
│                                                                                               │
│ [Übertragen & Mitglied entfernen]   [Abbrechen]                                               │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Nachfolger-Wahl:** Dropdown aller Workspace-Mitglieder; oder ein Klick auf **Deputy-Failover**, das die hinterlegten `deputy_user_id`-Stellvertreter übernimmt und nur die Restzuordnungen manuell verlangt.
2. **Transaktion:** Übertragung (alle `owner_user_id` → Nachfolger, `signoff_state → PENDING` beim Nachfolger, Rezertifizierungs-`valid_until` neu) und Membership-Revocation laufen in **einer** DB-Transaktion — keine Geister-Owner-UUIDs (Cross-Schema-FK existiert bewusst nicht, siehe `04_multi_tenant.md § 3`), kein Seal-Break als Nebeneffekt.
3. **Explizite Alternative:** Wer bewusst ohne Nachfolger löscht, sieht die Konsequenz vorab (Seals → `BROKEN`, To-Dos entstehen, `01_eam_datenmodell.md § 6.3`).
4. **Onboarding-Workflow danach:** Der entfernte User wird pseudonymisiert, nicht gelöscht (`gdpr_anonymize_user`, siehe `06_technologie_stack.md § 5`); der Audit-Trail bleibt revisionssicher.

---

**Weiter:** `03_ki_entwicklung.md` — AI Studio, Code-Generierung, ET-Validator, MCP-Server (Streamable HTTP) und das Zero-Trust Agentic Gate.
