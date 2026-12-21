## Kapitel 02: UI-Konzept v008 — 5-Haupt-Navigationen (Chat-Einstieg), EA-Inventory & Split-Screen-Bridge

### 2.1 Globale Top-Navigationsleiste v008 (`https://aistudio.julyve.de`)

Mit v008 rückt **`💬 Chat`** an die erste Position der Hauptnavigation. Die Navigation folgt exakt der natürlichen Wertschöpfungskette (**Idee → Code → Dokumentation → Analyse & Visualisierung**):

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [J] JULYVE AI STUDIO   💬 Chat | ⚡ AI Studio | 📋 Inventory | 📈 Reports | 📉 Diagrams | More ▾   🔍 [Suchen...     ] │
│ Workspace: AHD / GEHE Prod (/w/ahd-prod) ▾                                    [🔔 4] [✅ Seal: 68%] [📦 Vorlagen] [JD] │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Standard-Startseite nach Login (`/w/{workspace_slug}/chat`):** Der Nutzer landet direkt im produktiven Sidecar-Chat statt auf einem passiven Dashboard.
- **URL-verankerter Workspace-Kontext (`/w/{workspace_slug}/...`):** Der aktive Mandant ist strikt in der URL kodiert (niemals nur im `localStorage`), sodass ein Architekt oder Entwickler mehrere Workspaces (inkl. dem `Public Workspace`) parallel in verschiedenen Browser-Tabs nutzen kann.
- **Immer sichtbare Global Search Bar (Type-ahead) + Command Palette (`Ctrl+Shift+K`):**
  - *Global Search Bar:* Ab 2 Zeichen debounced (~150 ms) über `/api/v1/search?q=...` mit 24-Typen-Icons, hierarchischen `ltree`-Breadcrumbs und Volltext-Treffern aus der eigenen Chat-Historie.
  - *Command Palette (`Ctrl+Shift+K`):* Für Power-User mit Quick-Actions (`> new chat`, `> new app`, `> copy template`, `> blast radius SAP FICO`).

### 2.2 Die 5 primären Hauptbereiche + `More ▾` im Überblick

| # | Navigation | Route | Kernzweck & Hauptkomponenten |
|---|---|---|---|
| **1** | **💬 Chat** *(Neu als #1 in v008)* | `/w/{slug}/chat` | **Einstieg & Sidecar-Brainstorming via A2A:** Linke Sidebar mit Chat-Historie (Suche, Umbenennen, Löschen, Pinnen), zentraler Streaming-Chat (SSE), `+`-Upload für Anforderungen/Binaries (isolierte RE-Pipeline), interaktive Projekt-Action-Cards (`[⚡ Im AI Studio öffnen]`). |
| **2** | **⚡ AI Studio** | `/w/{slug}/studio` | **Entwicklung (Idee → Code → Deploy):** Split-Screen-Bridge (links EAM-Guardrails aus Ebene 1, rechts TOGAF-Entwicklungsbaum aus Ebene 2), deterministischer $2^n$-Entscheidungstabellen-Editor, 9-Phasen-Reverse-Engineering-Wizard, Architecture Board & Kanban-Pipeline-Monitor. |
| **3** | **📋 Inventory** | `/w/{slug}/inventory` | **Dokumentation (Deployte Software & EAM):** Hochperformante **AG Grid v32** Tabelle (Server-Side Row Model), Live-Facetten-Sidebar (Layer-Switch L0 / L1 / L2), 4-Owner-Spalte, `Set Your Role`-Popover, `Data Quality Insights`-Drawer und direkte Brücke `🔗 L2-App / 💬 Im Chat besprechen`. |
| **4** | **📈 Reports** | `/w/{slug}/reports` | **Analyse & Enterprise-Reports:** **28+ EA-Standard-Reports** auf Basis von Apache ECharts 5.5 (TIME-Portfolio, Capability Maps, Technology Radar, Interface Circle Map, TCO, Lifecycle & Obsolescence). |
| **5** | **📉 Diagrams** | `/w/{slug}/diagrams` | **Visualisierung & Data-Explorer:** 5 Diagramm-Modi (*Data Flow*, *Free Draw*, *Lucidchart Integration*, *HLD*, *HLD Phoenix As-Is/To-Be*) über `<JulyveUnifiedCanvas />` (AntV G6 v5 WebGL für $>10.000$ Knoten; React Flow v12 für interaktive HLD- und TOGAF-Bäume). |
| **+** | **More ▾** *(Sekundär-Menü)* | `/w/{slug}/...` | **📊 Dashboards** *(bestehendes Bento-Cockpit; Überarbeitungs-Konzept gemäß v008 zurückgestellt)*, **📦 Public Vorlagen-Gallery**, *Architecture Board (`/board`)*, *To-Dos & Action Items*, *Surveys*, *Presentations*, *ADR*, *SBOM Explorer (CycloneDX)*, *Projekt-Forum (`#forum`)* sowie *Extension Hub & MCP Registry*. |

### 2.3 Detail-Spezifikation des `💬 Chat`-Fensters (v008 Haupt-Einstieg)

```
┌──────────────────────────┬─────────────────────────────────────────────────────────────────────────────────────────────┐
│ [+ Neuer Chat]           │ 💬 Projekt-Brainstorming: Lager-Temperatur-Monitoring (GDP)            [🔗 AI Studio Baum]  │
│ 🔍 [Chats durchsuchen..] ├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                          │ 👤 User:                                                                                    │
│ 📌 ANGEPINNT             │ Wir brauchen einen Microservice für GDP-Temperatur-Alerts im GEHE-Lager. Hier ist die       │
│ • GDP Temperatur-Service │ alte Access-DB (`lager_alt.accdb`) und das Pflichtenheft.                                   │
│                          │ 📎 [lager_alt.accdb (4.2 MB) — ✅ Isoliert extrahiert]  📎 [pflichtenheft.pdf]               │
│ HEUTE                    │                                                                                             │
│ • Legacy Cobol Analyse   │ 🤖 Hermes Sidecar (via A2A):                                                                │
│ • API Gateway Vergleich  │ Ich habe `lager_alt.accdb` im isolierten RE-Container analysiert (14 Tabellen, 6 Module)    │
│                          │ und gegen eure EAM-Guardrails (Ebene 1) geprüft.                                            │
│ GESTERN                  │                                                                                             │
│ • Onboarding Tour        │ ┌─ ⚡ PROJEKT-ENTWURF BEREIT (Kanban-Task #T-409) ─────────────────────────────────────────┐ │
│ • Vorlage: REST + PG     │ │ • Wurzel-Idee: GDP-Temperatur-Monitoring (inkl. 4 Entscheidungstabellen, 2^n validiert) │ │
│                          │ │ • Ziel-Stack: FastAPI + PostgreSQL 17 (konform mit GEHE Tech-Radar)                     │ │
│ 📦 PUBLIC VORLAGEN       │ │ [⚡ Jetzt im AI Studio öffnen & verfeinern]   [📋 Nur Fact-Sheet im Inventory anlegen]  │ │
│ • [Vorlagen durchsuchen] │ └─────────────────────────────────────────────────────────────────────────────────────────┘ │
│                          ├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                          │ [ + ]  Nachricht an Hermes Sidecar schreiben... (Shift+Enter für Zeilenumbruch)     [Senden]│
└──────────────────────────┴─────────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Linke Seitenleiste (Chat-Historie):**
   - Abgespeckte, fokussierte Version der Hermes-Browser-Oberfläche.
   - Unterstützt **Mehrere parallele Chats pro Nutzer** (eigenes Kontext-Fenster je Session), Umbenennen (Inline-Edit), Löschen, Anpinnen und Echtzeit-Volltextsuche über `chat_messages.search_vector`.
2. **Zentraler Chat-Stream & Code-Blöcke:**
   - Markdown-Rendering mit vollständigem Syntax-Highlighting (Shiki/Prism), One-Click-Copy für Code-Snippets und aufklappbaren A2A-Tool-Trace-Boxen (z. B. *„🔍 Sidecar durchsucht gBrain nach: Docker Build Standard…“*).
3. **`+` Upload-Button & Quarantäne-Pipeline:**
   - Unterstützt Textdokumente (PDF, Markdown, DOCX, JSON/YAML), Datenbank-Exporte (`.accdb`, `.mdb`, `.sql`) sowie Binaries (`.exe`, `.so`, `.dll`, `.elf`, Firmware-Images).
   - Binaries werden **niemals** als Rohdaten in den LLM-Kontext geladen, sondern automatisch an den isolierten RE-Container übergeben (siehe Abschnitt 3.5).
4. **Nahtloser Übergang `💬 Chat` → `⚡ AI Studio` (Interactive Action Card):**
   - Sobald der Sidecar im Gespräch eine `idee`, ein Projekt oder einen Reverse-Engineering-Baum angelegt hat, rendert der Chat eine **interaktive Projekt-Action-Card** im Nachrichtenstrom sowie einen persistenten Header-Badge `[🔗 Im AI Studio öffnen]`. Ein Klick navigiert ohne Kontextverlust direkt in den React-Flow-Baum von `⚡ AI Studio` (`/w/{slug}/studio?node={idee_uuid}&chat={session_id}`).

### 2.4 Zwei kritische Governance-Dialoge im UI

1. **Side-by-Side Diff-Approval-Dialog (für `PROPOSED_CHANGE`- und `CODE_REVIEW`-Tasks):**
   - Zeigt links den aktuell genehmigten Stand (`APPROVED`, `rev N`) und rechts den Änderungsvorschlag des Hermes-Sidecars oder Entwicklers mit feldweiser Diff-Markierung, Agenten-/PAT-Herkunft und Begründung.
   - Aktionen für den zuständigen Säulen-Owner (BO/DO/IO/AO): `[✅ Approve]`, `[✏️ Edit & Approve]`, `[❌ Reject]`.
2. **Erzwungener Ownership-Handover-Dialog beim Entfernen von Mitgliedern:**
   - Bevor ein Mitglied aus einem Workspace entfernt werden kann, prüft das Backend `node_ownership_assignments`. Hält die Person aktive Owner-Rollen, erzwingt ein Modal die atomare Übergabe an einen Nachfolger oder die hinterlegten Stellvertreter (`deputy_user_id`), damit keine führerlosen Applikationen oder ungewollten Seal-Brüche entstehen.

### 2.5 Design-Konsistenz-Prinzipien (v009-Ergänzung)

Die v008-Navigation definiert **was** jeder View zeigt. Die Konsistenz-Prinzipien definieren **wo** grundlegende Aktionen konsistent platziert sind — unabhängig davon, über welchen Menüpunkt der Nutzer das Objekt erreicht.

#### Prinzip 1: Editieren dort wo man das Objekt sieht

Eine Editier-Funktion ist immer am Ort der Objekt-Ansicht:

| View | Editier-Ort | Mechanismus |
|------|-------------|------------|
| **Inventory** | Inline in der Tabelle | Klick auf Zelle → Dropdown/Input |
| **FullView** | Sticky-Header Toggle | "✏️ Bearbeiten" / "✕ Schließen" |
| **Landscape** | Doppelklick → FullView | Landscape selbst hat keine Inline-Edit (bewusst: Graph bleibt statisch) |
| **AI Studio** | DetailPanel rechts | "⊕ Kind-Objekt" im Baum, Felder im Panel |

**Konsistenz-Regel:** Der Nutzer editiert dort, wo er das Objekt sieht — niemals in einem versteckten Submenü. Ausname: Landscape (Graph bleibt statisch, Editieren nur über FullView-Doppelklick).

#### Prinzip 2: Zurück führt dorthin wo man herkam

Der Zurück-Button ist **kontext-aware**: er führt zurück zur Ansicht, aus der der Nutzer gekommen ist — nicht immer zur selben Seite.

| Herkommen | Zurück-Button führt zu | Text |
|-----------|----------------------|------|
| Landscape → FullView | `#/landscape` | "← Landscape" |
| Inventory → FullView | `#/inventory` | "← Inventory" |
| AI Studio → Projekt | `#/ai-studio` | "← Zurück" (Projektliste) |

**Konsistenz-Regel:** `history.back()` als Fallback, Hash-basiertes Routing als Primärpfad. Der Zurück-Button zeigt auf den Herkunfts-View, nicht auf einen fixen Default.

#### Prinzip 3: Suche ist global oder gar nicht

Die Global Search Bar (`Ctrl+Shift+K`) in der TopNav ist die **einzige** Such-Leiste. Pro-View-Suchfelder (z.B. nur in Inventory) werden vermieden — sie verwirren Nutzer, die die Suche bereits aus der TopNav kennen.

| View | Eigene Suche? | Begründung |
|------|---------------|-----------|
| Inventory | ✅ ja (Facetten-Sidebar) | Inventory ist die Durchsuche-Ansicht, Facetten brauchen eigene Filter |
| FullView | ❌ nein | Global Search findet das Objekt, FullView ist Detail-Ansicht |
| Landscape | ❌ nein | Global Search findet Nodes, Landscape ist visuelle Übersicht |
| AI Studio | ❌ nein | Global Search findet Projekte/Objekte, Baum ist Navigation |

**Konsistenz-Regel:** Eine Suche — die Global Search Bar. Ausname: Inventory-Facetten sind kein eigenes Suchfeld, sondern Filter für die bereits sichtbare Tabelle.

#### Prinzip 4: Neuanlegen an einem Ort

Das Anlegen neuer Objekte passiert an **einem** definierten Ort pro Ebene:

| Ebene | Anlege-Ort | Mechanismus |
|------|-------------|------------|
| EAM (Inventory) | "+ New Fact Sheet" Button | Modal mit Type-Auswahl |
| Entwicklung (AI Studio) | "+ Kind-Objekt" im Baum | Baum-Insert am ausgewählten Parent |
| FullView/Landscape | ❌ nein | Neuanlegen nur über Inventory oder AI Studio |

**Konsistenz-Regel:** FullView und Landscape sind Ansichts-Modi, keine Anlege-Modi. Anlegen passiert in der Verwaltenden Ansicht (Inventory für EAM, AI Studio für Entwicklung).

#### Prinzip 5: Löschen mit Bestätigung

Löschen ist immer ein **expliziter Akt** mit Bestätigungs-Dialog — niemals versehentlich:

| View | Löschen-Ort | Bestätigung |
|------|-------------|------------|
| FullView | "🗑 Löschen" im Header | Modal: "Wirklich löschen?" |
| Inventory | ❌ nein (nur View) | — (Löschen über FullView) |
| AI Studio | ❌ nein (nur View) | — (Löschen über FullView) |

**Konsistenz-Regel:** Kein Löschen ohne Bestätigung. Kein Löschen in Ansichts-Modi die nur Daten zeigen (Inventory, Landscape). Löschen nur in der Detail-Ansicht (FullView).

---

### 2.6 KI-Entwicklung: Baumansicht + lokaler Baumfilter (v010)

**Motivation:** Der Landscape Explorer hat einen lokalen Baumfilter bewährt (Treffer hervorgehoben, Nicht-Treffer gedimmt, Vorfahren-Kontext sichtbar). Julian: *"Das ist mega hilfreich — könnten oder sollten wir das auch im ai-studio so machen?"* → Ja, als **Interaktionsmuster**, nicht als Canvas-Kopie.

#### Darstellung: Datei-Explorer-Stil, KEIN ReactFlow-Canvas

Das AI-Studio ist ein **Workflow-Cockpit** (Anlegen, Verfeinern, Generieren, Deployen) — nicht eine visuelle Graph-Sicht. Die Baumansicht daher im **Datei-Explorer-Stil**:

- Kollabierbare Knoten mit **Typ-Icons** (`TYP_ICON` aus `api.ts`) und **Statusfarben** (`STATUS_FARBE`) — gleiche Optik-Familie wie Landscape.
- Pro Zeile: Icon, Titel, Status-Badge, Aktions-Buttons (mindestens: Öffnen; weitere wie im Bestand verfügbar: ⊕ Kind, 👥 Mitglieder, 🗑 Löschen).
- Kompakt: ~28 px Zeilenhöhe Desktop, ~44 px Mobile (Touch-Targets ≥ 36 px).
- Einzug pro Ebene (14 px Desktop / 12 px Mobile), Chevron ▶/▼ zum Auf-/Zuklappen.

#### Toggle Liste ↔ Baum

Die bestehende **Projektliste** (Kachel-Grid `ProjectDashboard`) bleibt der Einstieg. Ein **Toggle-Button** in der Header-Leiste schaltet zwischen:

| Modus | Komponente | Layout |
|-------|-----------|--------|
| **Liste** (Default) | `ProjectDashboard` | Kachel-Grid mit Projekt-Karten |
| **Baum** | `AiStudioBaum` | Datei-Explorer-Hierarchie aller Projekte + Kinder |

Der Toggle ist ein reiner Frontend-Switch (`localStorage`-persistiert als `ai-studio-view-mode`). Beide Modi nutzen denselben Daten-Pfad (`GET /api/baum` → `baum.wurzeln`).

#### Filter-Semantik (exakt wie Landscape Explorer)

| Zustand | Verhalten |
|---------|-----------|
| Leerer Filter | Alle Knoten normal, Auf-/Zuklapp-Status manuell |
| Aktiver Filter | **Match** auf Titel + Beschreibung (case-insensitive, substring). Treffer: normale Opazität. Nicht-Treffer: **gedimmt** (opacity 0.25). **Vorfahren** von Treffern: sichtbar + aufgeklappt (Kontextpfad). |

Der Filter ist ein **lokales Suchfeld** im Baum-Header (`🔍 Baum filtern (lokal)`) — analog zum Landscape Explorer, nicht die Global Search Bar (§2.5 Prinzip 3).

Implementierung: Baum-Rekursion wie `LandscapeExplorer.tsx` `suchFilter`-Memo (matches/ancestors-Sets), effektive Aufklapp-Set = manuell aufgeklappt ∪ ancestors der Treffer.

#### Performance-Grenzen

GAIN als Härtetest: 273 Objekte, 3 Ebenen. Die Baumansicht muss performant bleiben:

- **`KINDER_SICHTBAR_MAX = 50`** (wie Landscape): ohne aktiven Filter max. 50 Kinder pro aufgeklapptem Knoten; mit Filter die Treffer-Pfade ungekürzt.
- **Lazy Rendering**: nur sichtbare (aufgeklappte) Knoten werden gerendert — zugeklappte Teilbäume werden nicht ins DOM gehängt.
- Kinder werden synchron aus dem bereits geladenen `baum.wurzeln`-Baum gelesen (Frontend-only, keine zusätzlichen API-Calls).

#### Abgrenzung zum Landscape Explorer

| | Landscape Explorer | AI-Studio-Baum |
|--|-------------------|----------------|
| **Scope** | Werkplatzübergreifend (EAM + KI in einem Canvas) | In-Projekt-Arbeitssicht (nur KI-Objekte) |
| **Technik** | ReactFlow-Canvas (Dagre-Layout, Zoom/Pan/MiniMap) | Datei-Explorer-Liste (DOM, kein Canvas) |
| **Editierbarkeit** | Read-only (Graph bleibt statisch) | Workflow-Cockpit (Öffnen, Verfeinern, Generieren) |
| **Health-Status** | Applications mit 60s-Poll | — (nicht relevant) |
| **Filter-Logik** | `suchFilter`-Memo in `LandscapeExplorer.tsx` | Gleiche Semantik, eigene Implementierung (kleinerer Baum, kein Canvas-Overhead) |

**Keine Duplikat-Logik wo vermeidbar** — die Dimm/Match-Helper sind trivial ( Rekursion + Set-Operationen); eine Extraktion in ein gemeinsames Modul ist optional und nur bei weiterer Wiederverwendung zu ergänzen.

#### data-testids

| Element | testid |
|---------|--------|
| Baum-Container | `ai-studio-baum` |
| Filter-Input | `ai-studio-baum-filter` |
| Toggle Liste/Baum | `ai-studio-view-toggle` |
| Baum-Knoten | `ai-studio-baum-node-{id}` |
| Knoten Öffnen-Button | `ai-studio-baum-open-{id}` |
| Alles aufklappen | `ai-studio-baum-alles-aufklappen` |
| Alles zuklappen | `ai-studio-baum-alles-zuklappen` |

#### Mobile-Tauglichkeit

Baum + Filter auch mobil benutzbar (Julians Mobile-Test-Devise):
- Touch-Targets ≥ 36 px (Zeilenhöhe 44 px, Buttons 36×36).
- Filter-Input vollbreit (über `flex-wrap` im Header).
- Einzug reduziert (12 px/Ebene), kein horizontales Scrollen bis Ebene 5.
- Toggle Liste/Baum als prominentes Control im Header, nicht in einem Overflow-Menü.

---
