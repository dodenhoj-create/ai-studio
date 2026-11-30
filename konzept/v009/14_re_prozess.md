## Kapitel 13: Der RE-Prozess für Legacy-Systeme — Import, Konsolidierung, DB-Sync, Variant-Entwicklung & Verifikation

### 13.1 Motivation: Vom Fragment-Wald zum Gesamtkonzept

Die Legacy-Modernisierung ist einer der Kerneinstiege von Julyve AI Studio: Nutzer laden im `💬 Chat` oder im `⚡ AI Studio` Alt-Datenbanken (`.accdb`, `.mdb`), Binaries (`.exe`, `.dll`, `.so`, `.elf`) oder Quellcode hoch, und die Plattform rekonstruiert daraus einen verständlichen, weiterverwendbaren Architektur-Baum. Kapitel 03 (Abschnitt 3.5) definiert die technischen Bausteine hierfür — die isolierte RE-Sandbox (`julyve-re-sandbox`), das Tooling (`mdbtools`, COM-Worker, `Ghidra`, `radare2`) und die 9-Phasen-Pipeline.

Dieses Kapitel fixiert den **verbindlichen End-to-End-Prozess** über die gesamte Strecke — vom Upload bis zur verifizierten, modernisierten Anwendung — und schließt die Lücke, die bislang zwischen RE-Import und Entwicklung klaffte: Der RE-Import endete bisher in einer **unsortierten Menge lokal analysierter Fragment-Knoten** (ein `konzept`-Objekt je Theme-Gruppe: Schema, Stammdaten, Forms & VBA-Logik, Reports, Relationen, …), aus denen sich die Weiterentwicklung Bausteine einzeln herausgriff. Es fehlten (a) ein konsolidiertes **Gesamtbild** des Legacy-Systems und (b) ein effizienter, stabiler **Kontextanker** für den Sidecar. Beides wird mit **Schritt 1.5 — Konsolidierung (AD-v009-06)** verbindlich eingeführt.

### 13.2 Prozess-Übersicht

Der Prozess ist fünfstufig (4 Schritte + der neue Konsolidierungs-Zwischenschritt 1.5). Die Durchlaufrichtung ist strikt sequenziell; Schritt 2 (DB-Sync) läuft für den Nutzer unsichtbar automatisch ab:

```text
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ SCHRITT 1: RE-IMPORT — Upload, isolierte Analyse & Fragment-Erzeugung                        │
│ 📎 Upload via 💬 Chat / ⚡ AI Studio (.accdb, .mdb, .exe/.dll/.so/.elf, Quellcode, URL)         │
│    ──► julyve-re-sandbox: ephemeral, --network=none, --read-only, --cap-drop=ALL             │
│    ├─ mdbtools          : Tabellen, Spalten, Row-Counts, Abfragen (0 LLM-Tokens)             │
│    ├─ COM-Worker (Win)   : Forms, Reports, Macros, VBA, Relationen (A2A-Delegation)          │
│    └─ Ghidra / radare2   : Binaries → Signaturen, Call-Graph, dekompilierter Pseudo-C        │
│ Ergebnis: N konzept-Fragmente (objekt.json) + DB-Nodes (seit Task-14-Fix)                    │
└─────────────────────────────────────────────┬────────────────────────────────────────────────┐
                                             ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ SCHRITT 1.5: KONSOLIDIERUNG — NEU (AD-v009-06)                                               │
│ LLM konsolidiert ALLE fertig-Fragmente ──► genau 1 Knoten: „Gesamtkonzept“                   │
│    Deduplizierung · Konflikt-Auflösung · Querverweise · Abstraktion auf System-Ebene         │
│ Human-in-the-Loop: Review + Freigabe durch den Nutzer (verbindlicher Startpunkt)             │
└─────────────────────────────────────────────┬────────────────────────────────────────────────┐
                                             ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ SCHRITT 2: DB-SYNC — automatisch nach Task-14-Fix                                            │
│ Write-Through: objekt.json ──► julyve_ws_{short}.architecture_nodes + edges                  │
│ RE-Ergebnisse werden im 📋 Inventory sichtbar (Facetten, Blast-Radius, Reports)               │
└─────────────────────────────────────────────┬────────────────────────────────────────────────┐
                                             ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ SCHRITT 3: VARIANT-ROOT & SIDECAR-ENTWICKLUNG — top-down vom Gesamtkonzept                   │
│ Gesamtkonzept = Kontextanker ──► design-Knoten = Variant-Root (Kartenstapel)                 │
│ verfeinern: design ► datenmodell / prozess / modul ► ET (2^n) ► code & test                  │
│ 7 tpl-* Templates (Kapitel 12) · Smart-Default-Sprachwahl · Kanban-Orchestrierung            │
└─────────────────────────────────────────────┬────────────────────────────────────────────────┐
                                             ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ SCHRITT 4: VERIFIKATION — deterministisch + Sidecar-Audit                                    │
│ et_validator (0 Token, 1 Regel = 1 Testfall) · RE-Coverage-Check (Quelle vs. Ziel)           │
│ Zero-Token-E2E (Kapitel 09) · Single-Shot Sidecar-Audit · Deploy-Verifikation                │
└──────────────────────────────────────────────────────────────────────────────────────────────┘```

Ein-/Ausgänge im Überblick:

| Schritt | Auslöser | Ergebnis | Nutzersicht |
|---|---|---|---|
| 1 — RE-Import | Datei-Upload (`POST /api/import`) | N Fragment-Objekte (Filesystem) + DB-Nodes | Status-Matrix pro Fragment |
| 1.5 — Konsolidierung | Bewusster Klick „🧩 Konsolidieren“ (asynchroner Sidecar-Job; der Sidecar schlägt ihn proaktiv als Action-Card vor, sobald alle Fragmente `fertig` sind) | Genau 1 `Gesamtkonzept`-Knoten (freigabepflichtig) | Review + Freigabe |
| 2 — DB-Sync | Automatisch (importseitig, Task-14-Fix) | EAM-Graph aktualisiert | unsichtbar |
| 3 — Variant-Root & Sidecar-Entwicklung | Klick am Gesamtkonzept | Variant-Baum (`design` → `datenmodell`/`prozess`/`modul` → `code` & `test`) | Varianten-Auswahl |
| 4 — Verifikation | Automatisch nach Codegen/Deploy | Verifikations-Report, `sidecar_health_score` | Ampel-Meldung |

### 13.3 Schritt 1: RE-Import — Upload, isolierte Analyse, Fragment-Erzeugung

**Ablauf (kanalisiert am Beispiel `.accdb`):**

1. **Upload & Identification (0 LLM-Tokens):** `POST /api/import` erkennt den Eingabetyp (`access_db`), erzeugt genau ein `idee`-Wurzel-Objekt (Titel: „Reverse Engineering: <Datei>“) und leitet die Strategie (`phasiert`) ab; `data.import_pfad` wird beim Upload gesetzt.
2. **Isolierte Extraktion im `julyve-re-sandbox`:** kurzlebiger Ephemeral-Container (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--pids-limit=128`, `--memory=2g`, Timeout 180 s, Queue `q_re_sandbox`). Es findet **niemals** ein direkter LLM-Read auf Binaries/Datenbanken statt — die Sandbox schreibt ausschließlich bereinigte Text-Extrakte (JSON):
   - `mdbtools` (im App-Container): Tabellen, Spalten, Row-Counts, Abfragen (`mdb-tables -1`, `mdb-schema`, `mdb-export`),
   - **COM-Worker** (Windows-Host, A2A-Delegation `com_extract`): Forms, Reports, Macros, VBA-Module, Relationen — mit graceful degradation, wenn kein Access/pywin32 verfügbar ist,
   - `Ghidra` / `radare2` / `objdump` / `binwalk` (Binaries): Funktionssignaturen, Call-Graph, dekompilierter Pseudo-C.
3. **Theme-Grouping & Fragment-Erzeugung (0 LLM-Tokens):** generische Gruppierung nach Namens- und Fremdschlüssel-Mustern (Stammdaten & Domänenmodell, Kern-Entities, Auswertungen, Forms & VBA-Logik, Reports, Beziehungen) — ein `konzept`-Fragment je Theme-Gruppe unter der Wurzel.
4. **LLM-Analyse je Fragment (lokal im App-Container):** `_generiere_llm_zusammenfassung()` je Kind mit Statusübergängen `bereit → verarbeitung → fertig/fehler`; ein fehlgeschlagenes Kind wird einzeln nach-analysiert (`POST /api/import/{id}/analyse/{kid}`), ohne die Gesamt-Pipeline zu wiederholen.
5. **Objekt- und Node-Erzeugung:** Die Analyseergebnisse liegen **parallel in zwei Systemen**:
   - **Filesystem:** `/app/data/objekte/{objekt-id}/objekt.json` — der vollständige RE-Baum inkl. aller Analysen,
   - **DB-Nodes:** `julyve_ws_{short}.architecture_nodes` — **seit dem Task-14-Fix**: Der Import-Handler schreibt den RE-Baum synchron in den EAM-Graphen. Davor bestand eine belegte Lücke: Der Import erzeugte ausschließlich Filesystem-Objekte, die v009-Entwicklungspipeline (die DB-Nodes liest) konnte die RE-Ergebnisse nicht konsumieren.

Status je Fragment (`GET /api/import/{id}/status-matrix`):

| Status | Bedeutung | Aktion |
|---|---|---|
| `bereit` | Objekt angelegt, Sub-Phasen offen | warten oder `analyse` triggern |
| `verarbeitung` | LLM-Analyse läuft | — |
| `fertig` | Analyse abgeschlossen | freigegeben für Konsolidierung |
| `fehler` | Malformed-JSON vom LLM o. ä. | Einzel-Child per `analyse` retry |

**Vorbedingung für Schritt 1.5:** Die Konsolidierung startet erst, wenn **alle relevanten Fragmente `fertig`** gemeldet haben; `fehler`-Kinder blockieren die Freigabe und werden in der Status-Matrix namentlich benannt.

### 13.4 Schritt 1.5: Konsolidierung — der neue Dreh- und Angelpunkt (NEU)

**Was der Schritt tut:** Der Sidecar liest alle `fertig`-Fragmente des RE-Baums, konsolidiert sie zu **einem** kohärenten Geschäftsarchitektur-Dokument des Legacy-Systems und erzeugt dazu genau einen neuen Knoten im Objektbaum.

- **Endpunkt (Konzept):** `POST /api/import/{id}/konsolidieren` — asynchroner LLM-Job, idempotent: Wiederholung aktualisiert den bestehenden Gesamtkonzept-Knoten, statt einen zweiten anzulegen.
- **Eingabe:** alle Fragment-`konzept`-Objekte (Zusammenfassungen + Metadaten), das Wurzel-Objekt, ggf. COM-Extrakte.
- **Konsolidierungs-Leistungen (LLM):**
  1. **Deduplizierung:** dieselbe Entität/dieselbe Tabelle im Schema-, Stammdaten- und Forms-Fragment → genau eine Aussage,
  2. **Konflikt-Auflösung:** widersprüchliche Interpretationen zwischen Fragmenten werden benannt und konservativ aufgelöst (mit Querverweis auf die Quelle),
  3. **Querverweise:** Form `frmKunde` ↔ Tabelle `tbl_kunde` ↔ Abfrage `qry_kundenliste` ↔ Use Case „Kundenpflege“ werden zu einer Logik-Referenz verknüpft,
  4. **Abstraktion auf System-Ebene:** Geschäftsprozesse, Domänen-Kern, äußere Schnittstellen, technische Schulden.
- **Ausgabe:** genau ein neuer `konzept`-Knoten **„Gesamtkonzept: <Legacy-System>“** direkt unter der Wurzel mit fixer Gliederung:

```markdown
# Gesamtkonzept: <Legacy-System>
## 1. Systemüberblick (Zweck, Owner-Domäne, Architektur-Muster, Umfang)
## 2. Geschäftsprozesse & Use-Cases (aus Forms/VBA/Reports abgeleitet)
## 3. Kanonisches Datenmodell (Kern-Entities, Beziehungen, Domänen)
## 4. UI-Logik & Workflows (Forms, Reports, Excel-Exporte)
## 5. Schnittstellen & äußere Abhängigkeiten
## 6. Technische Schulden, Risiken & Modernisierungshinweise
```

- **Provenance:** Der Gesamtkonzept-Knoten verlinkt `data.konsolidiert_aus` (Liste der Fragment-IDs). Die Fragmente bleiben **unverändert** als Detail-Ebene und Beleg erhalten — nichts wird gelöscht oder umgeschrieben.
- **Human-in-the-Loop (AD-v009-02-Konsistenz):** Der Nutzer prüft das Gesamtkonzept und **gibt es frei** (Freigabe-Pflicht); erst danach ist Schritt 3 startbar. Die Freigabe kann mit Anmerkungen versehen sein (Korrektur-Loop über den `💬 Chat`, erneute idempotente Konsolidierung).

Der Gesamtkonzept-Knoten ist ab v009 **der einzige zulässige Startpunkt der Weiterentwicklung** — die Fragment-Ebene ist für die Entwicklung inaktiv (AD-v009-06).

### 13.5 Schritt 2: DB-Sync — automatische Spiegelung in den EAM-Graphen

Der DB-Sync stellt die Verbindung der RE-Welt (Filesystem-Objekte) zum dreiebenigen EAM-Graphen (Kapitel 01) her. Mit dem **Task-14-Fix** ist dies kein manueller Schritt mehr, sondern ein automatischer Write-Through:

- **Vor dem Fix (belegte Lücke):** Der Import erzeugte Filesystem-Objekte, aber **keine** DB-Nodes — die RE-Ergebnisse waren im `📋 Inventory` unsichtbar und konnten von der v009-Pipeline nicht konsumiert werden.
- **Ab dem Fix (automatisch):** Der Import-Handler spiegelt den RE-Baum write-through in `julyve_ws_{short}.architecture_nodes` (+ `architecture_edges`): Wurzel → `Application`-Node (Ebene 1, Typ „Legacy-System“), Fragmente → fachlich passende Knoten (z. B. `DataObject`, `Process`) bzw. Ebene-2-Entsprechungen.
- **Zeitpunkt:** läuft automatisch am Ende der Import-Pipeline (Schritt 1) und erneut nach der Freigabe des Konsolidierungsschritts — auch der Gesamtkonzept-Knoten wird gespiegelt. Der Nutzer sieht nur das Ergebnis im `📋 Inventory` (Facetten, Data Quality Insights, Blast-Radius über `eam_calculate_blast_radius`).
- **Idempotenz & Re-Import:** Re-Läufe aktualisieren bestehende Nodes, statt Duplikate anzulegen. Für einen sauberen Neustart gilt das dokumentierte Clean-Slate-Verfahren: Filesystem-Objekte entfernen (Uploads behalten), fragliche DB-Nodes per `deleted_at` soft-deleten, dann neu importieren.
- **Governance:** RE-Nodes landen als `DRAFT`; der Quality Seal `APPROVED` bleibt erst nach Zuordnung der Pflicht-Owner (Business Owner + IT Owner) möglich — der kanonische Importer-Pattern (DRAFT → Ownership-Prepass → APPROVED) gilt unverändert.

### 13.6 Schritt 3: Variant-Root & Sidecar-Entwicklung — top-down vom Gesamtkonzept

- **Kontextanker:** Der Sidecar lädt die Entwicklung als gezielten File-Load aus dem **Gesamtkonzept** (3-Schichten-Wissens-Injektion, Kapitel 03) — **nicht** aus der Fragment-Menge. Details, die der Inline-Kontext nicht braucht, holt er sich über Hybrid-RAG (gBrain) bzw. Fragment-Geziellade.
- **Variant-Root:** Der Sidecar erzeugt am `design`-Knoten den **Varianten-Kartenstapel** (§3.5 / §18.5b-Infrastruktur): ★ empfohlener Ziel-Stack (z. B. Python + FastAPI + PostgreSQL + React) · • Alternativen (z. B. Node.js/Express, C#/ASP.NET). Die Auswahl fixiert den Variant-Baum (`transformieren`).
- **Top-down-Entwicklung:** `verfeinern` entlang der Zielhierarchie — `design → datenmodell / prozess / modul → entscheidungstabelle → code & test`. Jede Entscheidungstabelle wird deterministisch ($2^n$, 0 LLM-Tokens) validiert; jede Regelspalte erzeugt exakt einen parametrisierten Pytest-Fall.
- **Code-Generierung:** Der generierte Code entsteht über die 7 `tpl-*`-Template-Kategorien (Kapitel 12) — 3-Schichten Clean Architecture (AD-v009-05), Compliance Floor nicht verhandelbar. Die Sprachwahl folgt dem Smart Default (domänenabhängig, nicht dogmatisch „Rust First“).
- **Orchestrierung:** Jede Sidecar-Aktion erzeugt einen `kanban_tasks`-Eintrag (Kapitel 07) — Pre-Flight Conflict Check, Segregation of Duties und Audit-Signatur gelten unverändert.

Objekt-/Node-Baum nach Schritt 3:

```text
idee: „Legacy-System: lager_alt.accdb“ (RE-Wurzel; DB-Node: Application)
├── konzept: Database Schema
├── konzept: Stammdaten & Domänenmodell         ┐
├── konzept: Kern-Entities & Beziehungen        │  N Fragmente — unverändert
├── konzept: Forms & VBA-Logik                  │  erhalten (Provenance/Detail-Ebene)
├── konzept: Reports & Auswertungen             ┘
├── konzept: „Gesamtkonzept“  ◄── Schritt 1.5 (freigabepflichtig, Konsolidierung)
│   └── design: Variant-Root  ◄── Schritt 3 (Varianten-Kartenstapel, Ziel-Stack)
│       ├── datenmodell ──► code: schema.sql, models.py
│       ├── prozess     ──► code: routers/*.py   (+ test: ET-abgeleitete Pytests)
│       └── modul       ──► code: App.tsx, *.tsx
└── konzept: … (weitere Fragmente)
```

### 13.7 Schritt 4: Verifikation

Die Verifikation ist mehrstufig und nutzt LLM-Tokens nur am Schluss:

| Ebene | Mechanismus | Token-Kosten | Referenz |
|---|---|---|---|
| 1. Deterministisch (Baum) | `$2^n$`-Entscheidungstabellen-Validator (`et_validator.py`): Vollständigkeit, Widerspruchsfreiheit, Redundanzfreiheit; 1 Regel = 1 Testfall | 0 | Kapitel 03, §3.5 |
| 2. RE-Coverage (deterministisch) | (a) Alle Fragmente `fertig` gemäß Status-Matrix; (b) jedes Fragment als DB-Node vorhanden (`deleted_at IS NULL`); (c) Quell-Abgleich: Tabellen-/Spalten-/Row-Counts der Quelle vs. Zielschema (`mdbtools`-Baseline vs. generierte DDL/`schema.sql`) | 0 | dieses Kapitel |
| 3. Zero-Token-E2E | Deterministische Playwright-Journeys (inkl. Upload an einen Mock-RE-Container in Journey `00`) auf dem ephemeren Schema-Klon; kein Prod-System wird berührt | 0 | Kapitel 09 |
| 4. Sidecar-Audit | Single-Shot Meta-Audit über JSON-Report + DOM-Snapshots (~3.000 Tokens); `sidecar_health_score` landet in `julyve_enterprise.qa_test_runs` | ~3.000 | Kapitel 09 |
| 5. Deployment-Verifikation | Sidecar → HermesLokal (A2A, Execution Layer): Compose-Validierung, Deploy, Healthcheck, ggf. Daten-Rekonziliation nach Migration | agent-seitig | Kapitel 07, Kapitel 03 |

**Definition of Done des gesamten RE-Prozesses** (Ampel im RE-Wizard):

| # | Kriterium | Prüfung |
|---|---|---|
| 1 | Alle Fragmente `fertig` (keine `fehler`) | Status-Matrix |
| 2 | Gesamtkonzept existiert, verlinkt am Wurzel-Objekt (`data.gesamtkonzept_id`), vom Nutzer freigegeben | DB-Node + Freigabe-Flag |
| 3 | DB-Sync vollständig: jedes RE-Fragment als `architecture_node` vorhanden, Kanten konsistent | SQL-Abgleich (Coverage-Query) |
| 4 | Variant-Root gewählt, Ziel-Stack fixiert, alle ETs `$2^n$`-valide | `et_validator`-Status `ET_VALIDATED` |
| 5 | Code & Test generiert; deterministische + E2E-Verifikation bestanden (`sidecar_health_score` ≥ Schwelle) | Verifikations-Report |
| 6 | Deployment-Verifikation protokolliert (Healthcheck + Rekonziliation) | Audit-Log / `qa_test_runs` |

### 13.8 Warum die Konsolidierung den Prozess besser macht

**1. Gesamtbild statt Fragmenten (Qualität):** Architekturentscheidungen für die Modernisierung müssen über das **ganze** Legacy-System konsistent sein — welche Entitäten es gemeinsam gibt, wie Forms/Reports/VBA zusammen wirksam werden, wo sich Fragmente widersprechen. Ohne Konsolidierung trifft der Sidecar Entscheidungen pro Fragment (je ein isoliertes Analyse-Fenster); Inkonsistenzen zeigen sich erst im generierten Code, wo sie am teuersten zu beheben sind. Mit Konsolidierung werden Widersprüche und Redundanzen **einmalig und früh** im `konzept`-Stadium aufgelöst — mit unmittelbarer Wirkung auf `design`, Entscheidungstabellen und Code.

**2. LLM-Token-Effizienz (Kosten & Stabilität):** Der Sidecar lädt je Verfeinerungs-/Generierungs-Call einen Kontextanker. Fragment-getrieben wächst dieser Kontext mit der Anzahl der Fragmente — $O(N)$ je Aufruf, realiter mehrere Kilobyte pro Fragment, mit hohem Duplikat-Anteil. Mit dem Gesamtkonzept bleibt der Kontextanker konstant klein — $O(1)$: ein verdichtetes Dokument, einmal verfasst, identisch in jedem Aufruf. Das ist die konsequente Fortsetzung der Wissens-Injektions-Philosophie aus Kapitel 03 (Kompakt-Prompt + On-Demand RAG + gezielter File-Load): Das Gesamtkonzept **ist** der gezielte File-Load, die Fragmente bleiben als RAG-Detail-Ebene erhalten.

| Aspekt | Vorher (fragment-getrieben) | Nachher (konsolidiert, ab v009) |
|---|---|---|
| Kontext für den Sidecar | N Fragment-Loads je Call (Beispiel AVS: 41 Tabellen-Gruppen, 49 Forms, 41 Reports, VBA-Fragmente; jeder Call lädt erneut ein Subset) | 1 Gesamtkonzept-Knoten (~6–10 KB), identisch in jedem Call |
| Architekturentscheidungen | pro Fragment lokal → Inkonsistenzrisiko | über das Gesamtsystem konsistent (Querverweise, aufgelöste Konflikte) |
| Token-Kosten der Entwicklung | O(N) je Call, wächst mit Fragmentzahl | O(1) je Call — konstanter Kontextanker |
| Nachvollziehbarkeit | Analyse-Splitter im Objektbaum | eine Quelle der Wahrheit + Provenance-Links |
| Wiederverwendbarkeit | gering | Gesamtkonzept als Blueprint (Public Workspace, Vorlagen) |

**3. Auditierbarkeit & Governance:** Die Provenance-Kette (Gesamtkonzept → `data.konsolidiert_aus` → Fragmente → Quell-Extrakte → `.accdb`-Upload) macht nachvollziehbar, aus welcher Quelle jede Aussage stammt — wichtig für den Quality Seal, den 4-Augen-Review (Kapitel 07) und die Rechtfertigung von Modernisierungsentscheidungen gegenüber Business- und IT-Owner.

### 13.9 Verbindliche Entscheide & Querverweise

### AD-v009-06: Konsolidierung als verbindlicher Zwischenschritt des RE-Prozesses

```text
+----------------------------------------------------------------------------------+
| AD-v009-06: Konsolidierung als verbindlicher Zwischenschritt des RE-Prozesses    |
|                                                                                  |
| Status:       ANGENOMMEN (verbindlich)                                           |
| Datum:        2026-11-21                                                         |
| Entscheider:  Julian Dodenhoff (Lead Architect)                                  |
| Betrifft:     RE-Wizard, import_handler, Sidecar, Kapitel 03/07/09/12            |
+----------------------------------------------------------------------------------+```

*   **Kontext:** Der RE-Import erzeugt eine große Menge lokal analysierter Fragment-Knoten (ein `konzept`-Objekt je Theme-Gruppe). Ohne konsolidiertes Gesamtkonzept startet die Weiterentwicklung fragmentweise: kein Gesamtbild des Legacy-Systems, redundantes und mit der Fragmentzahl wachsendes LLM-Kontextfenster, inkonsistente Architekturentscheidungen zwischen den `design`-Knoten.
*   **Entscheidung:** Schritt 1.5 „Konsolidierung“ ist verbindlicher Bestandteil des RE-Prozesses. Der Gesamtkonzept-Knoten (Ausgabe von `POST /api/import/{id}/konsolidieren`) ist der einzige zulässige Startpunkt der Weiterentwicklung (Schritte 2–4). Auslöser ist ein bewusster Nutzer-Klick („🧩 Konsolidieren“, asynchroner Sidecar-Job); die Freigabe des Ergebnisses durch den Nutzer ist Pflicht (Konsistenz mit AD-v009-02).
*   **Begründung:**
    1. *Gesamtbild statt Fragmenten:* Architekturentscheidungen werden über das ganze Legacy-System konsistent getroffen; Widersprüche und Redundanzen werden einmalig und früh im `konzept`-Stadium aufgelöst — nicht erst im generierten Code.
    2. *Token-Effizienz:* Ein stabiler Kontextanker ($O(1)$ je LLM-Call) statt N Fragment-Loads ($O(N)$); das Gesamtkonzept ist der gezielte File-Load der 3-Schichten-Wissens-Injektion (Kapitel 03).
    3. *Provenance-Erhalt:* Die Fragmente bleiben unverändert als Detail-Ebene erhalten und sind über `data.konsolidiert_aus` vollständig nachvollziehbar.

Querverweise der Prozess-Schritte:

| Schritt | Mechanismus | Primäre Referenzen |
|---|---|---|
| 1. RE-Import | `POST /api/import` + RE-Sandbox-Tooling + Fragment-Analyse | Kapitel 03 (§3.5, 9-Phasen-RE), Kapitel 10 (RE-Tooling-Entscheid) |
| 1.5 Konsolidierung | `POST /api/import/{id}/konsolidieren` → Gesamtkonzept-Knoten | AD-v009-06 (dieses Kapitel), AD-v009-02 (Human-in-the-Loop) |
| 2. DB-Sync | Write-Through Filesystem → `architecture_nodes` (Task-14-Fix) | Kapitel 01 (Datenmodell), Kapitel 07 (Kanban-Schema) |
| 3. Variant-Root & Sidecar | Varianten-Kartenstapel, `verfeinern`, `transformieren`, `tpl-*`-Templates | Kapitel 03 (§3.5), Kapitel 07, Kapitel 12 (AD-v009-05) |
| 4. Verifikation | `et_validator`, RE-Coverage, Zero-Token-E2E, Deploy-Check | Kapitel 03 (§3.5), Kapitel 09 |

---

*Querverweise: Kapitel 01 (Datenmodell), Kapitel 03 (§3.5 RE & Sidecar), Kapitel 07 (Kanban & Deployment), Kapitel 09 (E2E-Testsystem), Kapitel 12 (Agent-native Software & Templates).*
