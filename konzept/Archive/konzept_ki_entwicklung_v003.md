# Konzept: KI-gestützte Anwendungsentwicklung mit grafischer Objekt-Hierarchie

**Status:** Konsolidierte Master-Spezifikation (v7.0 Produktiv-Stand)  
**Letzte Aktualisierung:** 04.11.2026  
**Dokumentversion:** 003 (vollständig harmonisierte Fassung auf Basis von 001, 002 und Plattform-Konzept v3.0)  
**Autor:** Julian Dodenhoff + Hermes Agent

---

## 1. Vision

Unter dem Leitmotiv **„Softwareentwicklung wird Architektur.“** (`https://julyve.de/`) verschiebt sich die professionelle Anwendungsentwicklung vom manuellen Schreiben einzelner Codezeilen zum **Leiten und Verfeinern von Konzepten**. Statt in einem Texteditor Zeile für Zeile zu tippen, arbeitet der Entwickler oder Architekt in einer grafischen Oberfläche (`https://ki-entwicklung.julyve.de/`) mit **aufklappbaren Objekten**, die eine Idee Schritt für Schritt nach ingenieursmäßigen Maßstäben bis zum getesteten, lauffähigen Quellcode und Docker-Container verfeinern.

Die KI begleitet diesen Prozess auf jeder Abstraktionsebene: Ein kontextbezogenes **Chat-Objekt pro Knoten** hilft dabei, das jeweilige Objekt zu detaillieren, Lücken zu finden, Widersprüche zwischen Ebenen aufzulösen und den nächsten Verfeinerungsschritt vorzuschlagen.

---

## 2. Grundprinzip

### 2.1 Hierarchische Objekt-Struktur

Ein Projekt ist ein gerichteter **Baum von Objekten** aus exakt **10 standardisierten Objekt-Typen** (siehe § 3 und Anhang A). Jedes Objekt besitzt:

- **Typ** (`idee`, `attribut`, `konzept`, `design`, `prozess`, `entscheidungstabelle`, `datenmodell`, `modul`, `code`, `test`)
- **Abhängige Objekte** (Kind-Knoten, im Canvas auf- und zuklappbar)
- **AI-Chat** (eigene Konversationshistorie zur Verfeinerung und Validierung dieses Objekts)
- **Status** (`entwurf`, `verfeinert`, `generiert`, `verifiziert`, `deployed`, `published`)
- **Querverweise & Traceability** (typisierte Verlinkungen zu anderen Objekten im Baum, z. B. `ersetzt`, `abstrahiert_von`, `depends_on_ids`)

### 2.2 Progressive Verfeinerung (10-Typen-Hierarchie)

```
Idee (Wurzel, Ebene 3)
├── Attribute (Qualitätsmerkmale & Constraints, z. B. "schnell", "DSGVO-konform")
├── Konzept (Fachliche Spezifikation — WAS tut die Anwendung?)
│   ├── Prozesse (Geschäftsprozesse & Workflows, Ebene 2, max. 4 Ebenen tief)
│   │   ├── Prozess A (z. B. Kreditprüfung)
│   │   │   └── Entscheidungstabelle 1: Kreditvergabe (Governance Policy)
│   │   │       ├── Code (Regel-Implementierung, Ebene 1)
│   │   │       └── Tests (1 Regel = 1 automatischer Testfall, Ebene 1)
│   │   └── Prozess B
│   └── Datenmodell (Entitäten & Beziehungen, Ebene 2)
│       └── Code (Schema-Migrationen / SQL-DDL, Ebene 1)
└── High-Level Design (Technische Architektur & Stack — WIE wird gebaut?, Ebene 3)
    └── Module / Komponenten (Implementierungs-Einheiten, Ebene 2)
        ├── Modul A (API-Design & Service-Logik)
        │   ├── Entscheidungstabelle 2: CRUD-Berechtigung
        │   ├── Code (generierter Quellcode & Docker-Artefakte, Ebene 1)
        │   └── Tests (API- & Integrations-Tests, Ebene 1)
        └── Modul B
```

### 2.3 Verfeinerungs-Workflow

1. **Idee (`idee`)** → Der Nutzer beschreibt die Vision und das Ziel der Anwendung.
2. **Attribute (`attribut`)** → Im Dialog mit dem AI-Chat werden funktionale und nicht-funktionale Rahmenbedingungen (Constraints) identifiziert.
3. **Konzept (`konzept`)** → Die fachlichen Anforderungen werden technikfrei strukturiert (*Was* tut die Anwendung?).
4. **High-Level Design (`design`)** → Die KI schlägt passende Architektur-Varianten und Technologie-Stacks als Kartenstapel vor; der Nutzer wählt oder modifiziert.
5. **Prozesse (`prozess`)** → Geschäftsprozesse und Benutzer-Workflows werden bis zur Mensch-Maschine-Grenze (maximal 4 Prozessebenen) modelliert.
6. **Entscheidungstabellen (`entscheidungstabelle`)** → Für Geschäftsregeln werden Bedingungen, Aktionen und Regeln deterministisch definiert.
7. **Datenmodell (`datenmodell`)** → Entitäten, Felder und Relationen werden aus Konzept, Prozessen und Tabellen abgeleitet.
8. **Module (`modul`)** → Die Systemarchitektur wird in klar abgegrenzte Implementierungseinheiten und APIs zerlegt.
9. **Code (`code`)** → Die KI generiert produktionsreifen Quellcode sowie standardisierte Docker-Artefakte (`docker-compose.yml`, `.env.example`, Build-Skripte).
10. **Tests (`test`) & Deployment** → Aus Entscheidungstabellen (1 Regel = 1 Test) und Modulen werden automatisierte Regressionstests abgeleitet, ausgeführt und als Container deployed.

Jeder Schritt ist **iterativ und bidirektional**: Man kann jederzeit auf höhere Ebenen zurückkehren, Objekte anpassen und abhängige Knoten über den Propagations-Mechanismus (§ 10.2, § 18.14) neu validieren oder aktualisieren lassen.

---

## 3. Die 10 Objekt-Typen im Detail

*(Die formale Engineering-Spezifikation mit Eltern-/Kind-Matrizen und Pflichtfeldern befindet sich in **Anhang A**.)*

### 3.1 Idee (`idee` — Wurzel-Objekt, TOGAF Ebene 3)
- **Beschreibung:** Freitext-Beschreibung der Anwendungsidee (Vision, Geschäftsziel).
- **Inhalt:** Schlüsselwörter, Zielgruppe, Plattform sowie das projektweite *Architecture Repository* (`data.build_standard`, `data.max_prozess_ebene`).
- **AI-Chat:** „Was genau soll die Anwendung tun? Wer nutzt sie? Welche Probleme löst sie?“
- **Verfeinerung zu:** `attribut`, `konzept`, `design`, `prozess` (bei Templates/Blueprint-Volltreffern auch direkter Shortcut auf `modul`/`code`).

### 3.2 Attribut (`attribut` — Constraint & Merkmal, TOGAF Ebene 1/übergreifend)
- **Beschreibung:** Eigenschaft, Qualitätsmerkmal oder Felddefinition eines Objekts.
- **Typen:** Funktional, Nicht-funktional, Constraint, Qualitätsmerkmal, Umgebungsvariable.
- **AI-Chat:** „Ist dieses Attribut messbar? Wie übersetzen wir es in konkrete SLA- oder Konfigurationswerte?“
- **Verfeinerung zu:** `attribut` (rekursive Verschachtelung und vertikale Transformation über Ebenen hinweg, siehe § 11).

### 3.3 Konzept (`konzept` — Fachliche Architektur, TOGAF Ebene 3)
- **Beschreibung:** Technikfreie, funktionale Konkretisierung der Idee (*Was* leistet das System fachlich?).
- **Inhalt:** Fachliche Domänen, Use-Case-Gruppen, Akteure, fachliche Abgrenzung.
- **AI-Chat:** „Welche fachlichen Teilbereiche müssen abgedeckt werden? Fehlen Use Cases?“
- **Verfeinerung zu:** `prozess`, `datenmodell`, `attribut`, `konzept`, `design`.

### 3.4 High-Level Design (`design` — Technische Architektur, TOGAF Ebene 3)
- **Beschreibung:** Technische Architektur-Übersicht (*Wie* wird das System technisch realisiert?).
- **Inhalt:** Schichtenmodell, Technologie-Stack (`data.stack`), Systemgrenzen, Datenfluss.
- **AI-Chat:** „Welche Architektur-Pattern passen? Monolith vs. Microservices? Welcher Stack ist optimal?“
- **Verfeinerung zu:** `modul`, `datenmodell`, `prozess`, `design` (sowie `code` bei statischen Templates/Blueprint-Patterns).

### 3.5 Prozess (`prozess` — Steuerung & Workflow, TOGAF Ebene 2)
- **Beschreibung:** Geschäftsprozess oder Benutzer-Workflow bis zum Mensch-zu-Maschine-Hand-over (§ 18.13).
- **Inhalt:** Prozess-Schritte, Akteure, Eingaben/Ausgaben, Prozessebene (`data.prozess_ebene`, begrenzt auf max. 4 Ebenen).
- **AI-Chat:** „Welche Entscheidungspunkte gibt es? Wo endet der manuelle Schritt und wo beginnt die Software-Automatisierung?“
- **Verfeinerung zu:** `prozess` (solange `prozess_ebene < max_prozess_ebene`), `entscheidungstabelle`, `datenmodell`, `modul`, `code`.

### 3.6 Entscheidungstabelle (`entscheidungstabelle` — Governance Policy, TOGAF Ebene 2)
- **Beschreibung:** Tabellarische, mathematisch prüfbare Darstellung von Bedingungs-Kombinationen und daraus folgenden Aktionen.
- **Struktur:**
  - **Bedingungen (Condition Stub):** Eingangsvariablen der Entscheidung.
  - **Bedingungseinträge (Condition Entries):** Werte pro Regel (`j`/`n`, mehrwertig, Don't-Care `-`).
  - **Aktionen (Action Stub):** Mögliche Operationen oder Ergebnisse.
  - **Aktionseinträge (Action Entries):** Zuordnung, welche Aktion pro Regel ausgeführt wird.
  - **Regeln:** Spalten (jeweils eine eindeutige Wenn-Dann-Kombination).
  - **Else-Regel:** Fängt alle nicht explizit spezifizierten Kombinationen sicher ab.
- **Deterministische Eigenschaften (geprüft durch `et_validator.py` ohne LLM):**
  - Vollständigkeit (Abdeckung aller $2^n$ Kombinationen bei $n$ binären Bedingungen bzw. Wertebereichen).
  - Konsistenz und Redundanzfreiheit (keine widersprüchlichen oder doppelten Regeln).
- **Verfeinerung zu:** `code` (if-else/switch/Rule-Engine), `test` (1 Regel = 1 automatischer Testfall).

### 3.7 Datenmodell (`datenmodell` — Informationsarchitektur, TOGAF Ebene 2)
- **Beschreibung:** Entitäten, Felder, Datentypen, Primär-/Fremdschlüssel und Beziehungen.
- **AI-Chat:** „Welche Entitäten benötigen wir? Sind alle Relationen und Legacy-Schlüssel sauber abgebildet?“
- **Verfeinerung zu:** `modul`, `datenmodell`, `code` (direkte SQL-Schemata, DDL, ORM-Migrationen).

### 3.8 Modul / Komponente (`modul` — Implementierungs-Einheit, TOGAF Ebene 2)
- **Beschreibung:** Logisch gekapselte Software-Einheit (Brücke zwischen Design und Quellcode).
- **Inhalt:** API-Endpunkte, Service-Klassen, Schnittstellenverträge, interne Abhängigkeiten.
- **AI-Chat:** „Wie sieht das REST-API-Design aus? Welche Berechtigungsregeln gelten für dieses Modul?“
- **Verfeinerung zu:** `code`, `entscheidungstabelle`, `modul`, `test`.

### 3.9 Code (`code` — Solution Building Block, TOGAF Ebene 1)
- **Beschreibung:** Aus den übergeordneten Objekten generierter oder per Reverse Engineering importierter Quellcode (Blatt-Knoten).
- **Status-Kette:** `generiert` → `validated` → `verifiziert` → `deployed` → `published` (startet niemals bei `entwurf`).
- **Speicherung:** Referenz auf Datei auf Disk (`data.pfad`, `data.sprache`) oder Inline-Snippet (`data.code`).
- **Verfeinerung zu:** Keine (Blatt-Knoten).

### 3.10 Test (`test` — Architecture View & Verifikation, TOGAF Ebene 1)
- **Beschreibung:** Automatisch aus Entscheidungstabellen (1 Regel = 1 Testfall) oder Modulen (Endpoint-Regressionstests) abgeleiteter Testfall.
- **Erlaubte Eltern:** `entscheidungstabelle`, `modul`.
- **Verfeinerung zu:** `code` (ausführbarer Test-Code, z. B. `pytest`-Suite).

---

## 4. AI-Chat pro Objekt

Jedes Objekt im Hierarchie-Baum besitzt einen **eigenen, persistenten Chat-Verlauf** (`chat.jsonl`). Der Chat arbeitet strikt kontextbezogen:

- Dem Sprachmodell werden der **Objekt-Typ**, der **aktuelle Datenstand** (`objekt.json`) sowie etwaige Validierungswarnungen (`data.validation_warnings`) übergeben.
- Die KI kennt den **Pfad der übergeordneten Objekte** (Kontext von der Wurzel-Idee bis zum aktuellen Knoten) sowie die **direkten Kind-Objekte**.
- Der Chat unterstützt den Nutzer dabei, das Objekt zu **detaillieren, auf Konsistenz zu prüfen und gezielt zu verfeinern**.

### Beispiel-Interaktion (Entscheidungstabelle)
```
User: "Ich brauche eine Entscheidungstabelle für die Kreditvergabe."
AI:   "Welche Bedingungen beeinflussen die Entscheidung?"
User: "Alter, Bonität, Einkommen."
AI:   "Sollen alle binär sein oder gibt es mehrstufige Wertebereiche?"
User: "Alter binär (>18), Bonität dreistufig (gut/mittel/schlecht), Einkommen binär."
AI:   "Das ergibt 2 * 3 * 2 = 12 Kombinationen. Soll ich alle 12 Regeln generieren?"
User: "Ja."
AI:   [generiert Entscheidungstabelle mit 12 Regeln und führt deterministischen ET-Validator aus]
AI:   "Ich habe Widersprüche gefunden: Regel 3 und 7 haben identische Bedingungen, aber unterschiedliche Aktionen. Regel 5 ist redundant mit Regel 9. Soll ich konsolidieren?"
```

---

## 5. Technologie-Entscheidungen & Architektur-Überblick

### 5.1 Frontend (Produktiv-Entscheidung)
- **React + TypeScript + Vite** mit **React Flow (`@xyflow/react`)** und **Dagre Auto-Layout** als produktive Canvas-Engine für die Baum- und Swim-Lane-Visualisierung (Evaluierungs-Alternativen aus der Frühphase wie `tldraw SDK` oder `Whiteboard` wurden zugunsten von React Flow verworfen).
- **Migrationspfad:** Bei Bedarf nahtloser Wechsel der Render-Schicht auf `react-infinite-canvas` (OffscreenCanvas für $>5.000$ gleichzeitige Knoten).

### 5.2 Backend & Persistenz
- **API-Server:** Python mit **FastAPI** (asynchron, REST + WebSockets).
- **Primärer Objekt- & User-Store:** **PostgreSQL** (`postgres_db` Container, Schema `ki_entwicklung_prod` bzw. `ki_entwicklung_test`, `asyncpg` Connection-Pool) für `users`, `kanban_tasks`, `objekte_index` und `snapshots`, kombiniert mit **kanonischen Flat-Files** (`objekt.json`, `chat.jsonl`, `historie.jsonl`) auf Disk.
- **Lokaler Fallback:** Automatischer Fallback auf SQLite (`index.db`, `kanban.db`) und `users.json`, sobald keine `DATABASE_URL` gesetzt ist (Gradual Migration für lokale Entwicklung).
- **Queue-System:** **Redis + arq** (`redis-prod` / `ki-redis`) für asynchrone Batch-Operationen (Verfeinerung, Code-Generierung, Datenbank-Import) mit Abo-Tier-Priorisierung (`q_paid` vor `q_free`). Interaktive Chat-Requests laufen direkt ohne Queue-Latenz.

### 5.3 DSGVO-konforme KI-Integration
- **Produktion (`julyve.de` / `ki-entwicklung.julyve.de`):** **Mistral EU** (`mistral-small-2603` für Chat und fachliche Verfeinerung, `codestral-2508` für technische Architektur und Code-Generierung). Vollständig EU-gehostet und DSGVO-konform; keine Datenübermittlung an chinesische Endpunkte (DeepSeek ist aus Prod vollständig entfernt).
- **Test-System:** **ollama-cloud** (über lokalen Headroom-Proxy `:8787`, 0 € Token-Kosten für Entwicklungs- und Integrationstests).
- **Fallback:** **OpenRouter** mit technisch erzwungenem **ZDR-Enforcement (Zero Data Retention)** — Subprovider ohne ZDR-Garantie werden strikt abgelehnt.

---

## 6. Verwandte Ansätze (Stand 2026)

| Ansatz | Nähe zum Konzept | Was übernommen wurde / Abgrenzung |
|---|---|---|
| **Athena** (Apple Research, IUI 2026) | Hoch — Intermediate Representations + Chat | IR-Konzept: Strukturierte Zwischenrepräsentationen als typisierte Objekt-Knoten |
| **BonsAIDE** (ACM TOSEM, Aug 2026) | Mittel — Baum-Metapher mit Branching/Pruning | Branching: Alternative Verfeinerungspfade als Kartenstapel, Pruning nicht gewählter Zweige |
| **Whiteboard** (YC W26) | Mittel — Canvas + Agent SDK | Semantic Diff für Code-Vergleiche und Decision Logging |
| **tldraw Make Real** | Niedrig — Draw→Code für UI | Iterativer Validierungs-Loop: Entwerfen → Generieren → Prüfen → Korrigieren |
| **Vibe Kanban** (BloopAI) | Niedrig — Kanban für AI-Agenten | Orchestrierung paralleler KI-Subagenten über ein integriertes Projekt-Kanban |

### Alleinstellungsmerkmale der Julyve-Plattform
- **Idee als Wurzel-Objekt (TOGAF Top-Down):** Durchgängige Kette von der Geschäftsidee über das fachliche Konzept bis zum Container-Image.
- **Deterministische Entscheidungstabellen als Governance Policies:** Mathematische Vollständigkeitsprüfung ($2^n$) ohne LLM-Halluzinationen und automatische Testableitung (1 Regel = 1 Testfall).
- **Bidirektionales Reverse Engineering:** 9-Phasen-Import für gewachsene Legacy-Systeme (MS Access `.accdb`/VBA, Binaries, Quellcode, Websites) mit Bottom-Up-Abstraktion und anschließender Technologie-Transformation.
- **DSGVO-konformer Managed Service:** EU-Hosting (Mistral EU + ZDR-Fallback) ohne eigenes API-Key- oder Modell-Chaos für den Endkunden.

---

## 7. Erreichte Meilensteine & Aktueller Reifegrad

- [x] **10 Objekt-Typen & Stammdaten-Matrix** final spezifiziert und mit deterministischer Eltern-/Kind-Validierung hinterlegt (Anhang A).
- [x] **React-Flow-Canvas & Detail-Panel** mit Kartenstapel-Varianten, Code-Viewer, Entscheidungstabellen-Editor und Snapshot-Undo-Modal produktiv.
- [x] **DSGVO- & Security-Release v7.0** (Mistral EU in Prod, JWT-HS256-SSO-Cookies, 36 Endpoints mit 33/33 IDOR-Security-Tests gehärtet).
- [x] **PostgreSQL- & Redis/arq-Architektur** mit Tier-Priorisierung (`q_paid`/`q_free`) in Test und Prod live.
- [x] **9-Phasen Reverse Engineering & Execution Layer** (mdbtools, win32com, REA, Docker-Validierung, Deployment und DockerHub-Publish via Hermes A2A) implementiert.
- [x] **SSO, Stripe-Abo-Synchronisation & integriertes Forum** auf `julyve.de` und `ki-entwicklung.julyve.de` im Produktivbetrieb.

---

## 8. Datenspeicherung

### 8.1 Architektur: Hybrid (Flat-Files kanonisch, PostgreSQL als primärer Index- und App-Store)

Die Datenhaltung kombiniert die Revisionssicherheit textbasierter Dateien mit der Abfragegeschwindigkeit und Nebenläufigkeit einer relationalen Datenbank:

```
Ki-Entwicklung/
├── konzept_ki_entwicklung_v003.md
├── .ki-dev/
│   └── index.db                     ← SQLite-Index (nur lokaler Fallback ohne DATABASE_URL)
├── objekte/
│   ├── idee-001/
│   │   ├── objekt.json              ← Kanonische Strukturdaten (Typ, Attribute, Status, Links)
│   │   ├── chat.jsonl               ← Chat-Historie pro Objekt (JSON Lines, append-only)
│   │   ├── historie.jsonl           ← Fein-Versionierung / Audit-Log pro Objekt
│   │   └── renderung.md             ← Mensch-lesbare Markdown-Darstellung
│   └── ...
└── generiert/                       ← Aus Objekten generierter Quellcode & Tests
    └── ...
```

**PostgreSQL (Primärer Store im `shared-ai-net` — Container `postgres_db`):**
- **Schemata:** `ki_entwicklung_prod` (Produktion) / `ki_entwicklung_test` (Testumgebung).
- **Tabellen:** `users` (Kundenkonten, Rollen, Stripe-Tier, Token-Credits), `kanban_tasks` (Projekt-Aufgaben), `objekte_index` (Graph-Index & Volltextsuche), `snapshots` (Undo-/Restore-Punkte).
- **Connection-Pooling:** `asyncpg` (Minimum 2, Maximum 10 Connections).
- **Gradual Migration:** Ist `DATABASE_URL` gesetzt, nutzt das Backend PostgreSQL; fehlt die Variable (z. B. lokale Entwicklung ohne Docker), fällt das System transparent auf SQLite (`index.db`, `kanban.db`) und `users.json` zurück.

### 8.2 Design-Prinzipien
- **Flat-Files als Source of Truth für Objekte:** Jedes Objekt im Baum wird als `objekt.json` persistiert. Der Datenbank-Index (`objekte_index`) kann jederzeit verlustfrei aus den Flat-Files neu aufgebaut werden.
- **Append-only JSONL für Chats und Historie:** `chat.jsonl` und `historie.jsonl` speichern jedes Ereignis zeilenweise und sind dadurch konfliktfrei in Git diff- und mergebar.
- **Auto-Snapshots vor Änderungen:** Vor jeder fachlichen Änderung über `update_objekt` legt `snapshots.py` automatisch einen Wiederherstellungspunkt (Flat-File + PostgreSQL) an (§ 14.5, § 22.4).

### 8.3 `objekt.json` Schema (Beispiel)

```json
{
  "id": "entscheidungstabelle-001",
  "type": "entscheidungstabelle",
  "title": "Kreditvergabe",
  "status": "verfeinert",
  "parent": "prozess-001",
  "children": ["code-001", "test-001"],
  "links": ["datenmodell-001#entitaet-kredit"],
  "created": "2026-09-25T22:00:00+02:00",
  "modified": "2026-11-04T10:15:00+01:00",
  "data": {
    "bedingungen": ["Alter > 18", "Bonität", "Einkommen stabil"],
    "aktionen": ["Kredit genehmigen", "Manuelle Prüfung", "Ablehnen"],
    "regeln": [...],
    "else_regel": {"aktionen": ["Ablehnen"]},
    "validation_warnings": []
  }
}
```

---

## 9. Technologie-Stack

### 9.1 Gesamtarchitektur

| Schicht | Technologie | Zweck |
|---|---|---|
| **Marketing & Account-Portal** | Next.js (Standalone) + Directus CMS | `julyve.de` — Landingpage, Preise, `/konto`, Stripe-Checkout, SSO-Identity-Provider |
| **Entwicklungs-Portal (Frontend)** | React 18 + TypeScript + Vite + `@xyflow/react` | `ki-entwicklung.julyve.de` — Hierarchie-Canvas, Detail-Panel, ET-Editor, Kanban, Forum |
| **Entwicklungs-Portal (Backend)** | Python 3.12 + FastAPI + Uvicorn | REST-API, WebSocket-Kollaboration, ET-Validator, Import-Pipeline, Auth-Middleware |
| **Datenbank & Queue** | PostgreSQL 16 (`asyncpg`) + Redis 7 (`arq`) | Primärer Daten-/Index-Store + priorisierte Job-Queue (`q_paid` / `q_free`) |
| **LLM-Backend (Prod)** | Mistral EU API (`mistral-small-2603`, `codestral-2508`) | DSGVO-konforme KI-Verfeinerung, Chat und Code-Generierung in der EU |
| **LLM-Backend (Fallback / Test)** | OpenRouter (mit ZDR-Pflicht) / `ollama-cloud` (Test) | Ausfallsicherheit ohne Datenspeicherung (Prod) bzw. kostenfreie Testläufe (Test) |
| **Agenten- & Execution-Layer** | Hermes Sidecar (`:9903`) & Hermes Desktop (`:9900`) | A2A 1.0 (JSON-RPC) für Recherche/Analyse sowie Host-seitige Docker-Builds & Tests |

### 9.2 Frontend-Komponenten (`ki-entwicklung.julyve.de`)

| Komponente | Technologie | Zweck |
|---|---|---|
| **Canvas (Baum-Visualisierung)** | React Flow + Dagre | Pan/Zoom/Auto-Fit, aufklappbarer Hierarchie-Baum & TOGAF-Swim-Lanes |
| **Custom Node & Kartenstapel** | React-Komponente | Objekt-Box mit Typ, Status-Badges, Token-Schätzung und Varianten-Stapel (§ 18.5b) |
| **Detail-Panel & Chat** | React + Markdown-Renderer | Bearbeitung von Attributen, kontextbezogener Objekt-Chat, Snapshot-Restore |
| **Entscheidungstabellen-Editor** | React-Tabelle + Validator-Badges | Bedingungen, Aktionen und Regeln interaktiv bearbeiten inkl. Live-Warnungen |
| **Code-Viewer / Editor** | Code-Preview (Migration auf Monaco geplant) | Anzeige und Bearbeitung von `data.pfad`-Dateien mit Syntax-Highlighting |
| **Kanban-Board & Projekt-Chat** | React-View | Aufgabenverwaltung verknüpft mit Objekt-Knoten + projektweiter Orchestrator-Chat |
| **Forum-View (`Forum.tsx`)** | React-Komponente (`/#forum`) | Integriertes Community- und Support-Forum mit Volltextsuche (§ 20) |

---

## 10. KI-Transformationen und Propagation

### 10.1 Gerichtete Transformationen (Top-Down & Bottom-Up)

**Top-Down (Verfeinerung ↓):**
- **Schrittweise (Default — `POST /api/objekte/{id}/verfeinern`):** Generiert ausschließlich die nächste Hierarchie-Ebene (Kind-Objekte) inklusive Varianten-Kartenstapel (`data.recommended: true/false`). Maximale Kontrolle bei minimalem Token-Einsatz.
- **Vollständig (Express — `POST /api/objekte/{id}/verfeinern_vollstaendig`):** Baut rekursiv den gesamten Teilbaum entlang der jeweils empfohlenen Variante (`recommended: true`) bis zu den Blättern (`code`/`test`) auf. Die Rekursion endet organisch, sobald keine weiteren Kinder erforderlich sind, oder an harten Systemgrenzen (max. 4 Prozessebenen, Notfall-Stopp bei Tiefe 20).

**Bottom-Up (Abstraktion ↑):**
- **Einzelschritt (`POST /api/objekte/{id}/abstrahieren`):** Analysiert untergeordnete Objekte (z. B. importierten Code) und leitet daraus das nächsthöhere Architektur-Objekt (`datenmodell`, `prozess`, `design`, `konzept`) ab.
- **Vollständig (`POST /api/objekte/{id}/abstrahieren_vollstaendig`):** Baut aus importierten Code-Blättern vollautomatisch die gesamte TOGAF-Pyramide über `datenmodell`/`prozess` → `design` → `konzept` bis zur Wurzel `idee` auf (§ 18.9.5b).

### 10.2 Bidirektionale Propagation & Stale-State-Management

Jede Änderung an einem Objekt propagiert ihre Auswirkungen durch den Baum:
- **Abwärts-Propagation (↓):** Wird ein übergeordnetes Objekt (z. B. eine Entscheidungstabelle oder ein Datenmodell) geändert, markiert das System alle abhängigen `code`- und `test`-Objekte (inklusive Querverweisen über `data.depends_on_ids`) automatisch mit `data.stale = true` und einem präzisen Grund (`data.stale_reason = "Governance Policy <ID> geändert"`).
- **Aufwärts-Propagation (↑):** Schlägt ein Test fehl oder weicht manuell geänderter Code von der übergeordneten Entscheidungstabelle ab, werden die Eltern-Knoten als validierungsbedürftig markiert.

### 10.3 Widerspruchserkennung und Verifikations-Loop

Die KI prüft Ebenen-Übergänge auf vier Widerspruchsklassen:
1. **Fehlende Regeln** (z. B. fehlender Else-Zweig in Tabelle oder Code).
2. **Widersprüchliche Regeln** (Entscheidungstabelle und Code liefern bei gleichen Eingaben unterschiedliche Aktionen).
3. **Veraltete Struktur** (Design definiert 3 Module, Code enthält 5).
4. **Inkonsistente Attribute** (Wurzel-Constraint „Offline-fähig“ kollidiert mit Cloud-API-Aufruf im Code).

Bei Konflikten erzeugt das System einen strukturierten Konflikt-Bericht mit 1–3 Auflösungsvorschlägen.

---

## 11. Attribute: Vererbung, Verschiebung, Transformation

Attribute existieren auf verschiedenen Hierarchie-Ebenen in unterschiedlicher Konkretisierung (Constraint Propagation):

```
Ebene 3 (Idee):    "schnell" (qualitativ)
Ebene 3 (Design):  "Antwortzeit < 200ms" (quantitativ, messbares SLA)
Ebene 1 (Code):    "timeout=5s, pool=10, cache=Redis" (konkrete Konfiguration)
```

| Mechanismus | Richtung | Funktionsweise |
|---|---|---|
| **Vererbung (Inheritance)** | ↓ automatisch | Attribute eines Eltern-Knotens gelten implizit für alle Kinder (dort sichtbar, aber nur am Ursprungsknoten editierbar). |
| **Verschiebung (Promotion/Demotion)** | ↑ oder ↓ | Zu spezifische Attribute auf Ideen-Ebene (z. B. „PostgreSQL 16“) werden auf Design/Modul herabgestuft (Demotion) und oben durch „relationale DB“ ersetzt; globale Parameter aus dem Code werden hochgezogen (Promotion). |
| **Transformation (Vertical Mapping)** | vertikal (Kette) | Die KI pflegt die Übersetzungskette in `transformations[]` und schlägt Alarm, wenn eine Code-Änderung (`timeout=60s`) das Design-SLA (`< 200ms`) verletzt. |

---

## 12. Navigation und UX

### 12.1 Hybrid-Modell: Hierarchie-Canvas + Detail-Panel

Analog zu modernen Entwicklungsumgebungen (VS Code) trennt die Oberfläche strikt zwischen **Struktur (links)** und **Inhalt (rechts)**:

- **Hierarchie-Canvas / Baum (links):** Zeigt alle aufgeklappten Knoten mit Typ-Icon, Titel, Status-Badge (`✅`, `⚠️ Stale`, `📦 deployed`), Prozessebene (`P1`–`P4`) und geschätzten Token-Kosten (`🪙 ~3k`). Unterstützt Auto-Fit, Pan/Zoom und das gleichzeitige Aufklappen mehrerer Zweige zum direkten Vergleich.
- **Detail-Panel (rechts):** Öffnet den vollständigen Arbeitsbereich für das ausgewählte Objekt (Attribute, Entscheidungstabellen-Editor, Code-Viewer, Snapshot-Historie und Objekt-Chat).

---

## 13. Multi-User und Kollaboration

- **Authentifizierte Echtzeit-Präsenz:** Über WebSockets (`/ws/collab/{projekt_id}?token=<JWT>`) sehen Team-Mitglieder live, wer im Projekt aktiv ist (deterministische Benutzerfarbe, Live-Cursor im Canvas und Sperr-Indikator wie *„Julian bearbeitet Modul Auth“*).
- **Konfliktfreies Arbeiten:** Gleichzeitige Änderungen an verschiedenen Objekten oder unterschiedlichen Feldern desselben Objekts werden ohne Datenverlust zusammengeführt; bei konkurrierender Code-Generierung auf demselben Modul wird ein Konflikt-Dialog angezeigt.

---

## 14. Versionsverwaltung & Snapshots/Undo

### 14.1 Drei Sicherheitsnetze für jede Änderung

1. **Git-Versionierung (Grob-Granular):** Sowohl die kanonischen Flat-Files (`objekte/`) als auch der generierte Quellcode (`generiert/`) sind vollständig textbasiert und Git-versioniert.
2. **Objekt-Historie (`historie.jsonl` — Audit-Log):** Jede Feldänderung wird mit Zeitstempel, Benutzer (`julian`, `yvonne` oder `ki`) und Begründung (`reason`) protokolliert.
3. **Auto-Snapshots & 1-Klick-Undo (`snapshots.py` — v7.0 Phase 6):**
   - Vor jeder fachlichen Änderung an einem Objekt (`update_objekt`) erstellt das Backend automatisch einen Snapshot in PostgreSQL (`snapshots`-Tabelle) sowie als Backup-File.
   - Über `GET /api/objekte/{id}/snapshots` und `POST /api/objekte/{id}/restore/{snapshot_id}` (bzw. das History-Modal im Frontend) kann jedes Objekt jederzeit mit einem Klick auf einen früheren Zustand zurückgesetzt werden.

---

## 15. Verzweigung (Branching) & Varianten-Vergleich

Objekte können **alternative Verfeinerungen** besitzen (z. B. drei verschiedene Technologie-Stacks unter einem `design`-Knoten oder zwei unterschiedlich detaillierte Entscheidungstabellen).

- **Kartenstapel-Visualisierung (§ 18.5b):** Varianten liegen im Canvas als leicht versetzter Kartenstapel übereinander; die empfohlene bzw. gewählte Variante (`recommended: true`) liegt vollfarbig im Vordergrund.
- **Isolation inaktiver Zweige:** Nur die aktive Variante im Vordergrund propagiert Änderungen nach oben und unten.
- **Side-by-Side-Diff:** Varianten können regelweise (bei Entscheidungstabellen) oder auf Code-/Attribut-Ebene miteinander verglichen und anschließend aktiviert, archiviert oder geprunt (gelöscht) werden.

---

## 16. Automatisiertes Testen & DB-Anti-Pattern-Bibliothek

### 16.1 Deterministische Test-Ableitung

| Objekt-Typ | Test-Quelle | Generierter Test-Typ |
|---|---|---|
| `entscheidungstabelle` | Jede RegelSpalte = 1 Testfall + Else-Regel | Unit-Tests der gesamten Business-Logik ($100\,\%$ Regelabdeckung) |
| `prozess` | Jeder Prozess-Schritt & Übergang | Workflow- und Integrations-Tests |
| `datenmodell` | Entity-Constraints & Relationen | Schema- und Validierungs-Tests |
| `modul` | REST-Endpoint-Spezifikation | Vollständige API-Regressionstests (`pytest` / `TestClient`) |
| `attribut` | Quantitative SLA-Constraints | Performance- und Assertion-Tests |

### 16.2 Validiertes Regression-Test-Template (AVS-Standard)

Jede generierte Backend-Applikation erhält automatisch ein `tests/`-Verzeichnis mit `conftest.py` (arbeitet auf einer isolierten Temp-Kopie der Datenbank) und testet pro Router standardmäßig:
- **List:** Default, Pagination, Filter, Sortierung, Schutz gegen SQL-Injection im `sort_by`-Parameter, Page-Size-Limits (`422`).
- **Get / Create / Update:** Existierende Datensätze inkl. Relationen, `404` bei Nichtexistenz, `409` bei Duplikaten, automatische History-Einträge bei Updates.
- **Soft-Delete & Status-Transitionen:** Deaktivierung über `boolActive=0` statt hartem `DELETE`, Ausschluss aus aktiven Listen, Prüfung erlaubter Status-Übergänge.

### 16.3 Statische DB-Anti-Pattern-Checks vor Verifikation

Generierter Datenbank-Code wird vor der Markierung als `verifiziert` automatisiert gegen vier aus der Praxis (AVS-Migration) abgeleitete Anti-Patterns geprüft:
1. **`cursor.lastrowid` in derselben Transaktion** statt fehlerhaftem `SELECT last_insert_rowid()` über getrennte Connections.
2. **Striktes Whitelisting dynamischer Sortier- und Spaltennamen** gegen SQL-Injection.
3. **Access-kompatible Boolean-Abfragen** (`WHERE ("boolActive" = 'True' OR "boolActive" = 1 OR "boolActive" = -1)`).
4. **Erzwungene Context-Manager (`with get_db() as conn:`)** mit automatischem `commit()`/`rollback()`/`close()` gegen Connection-Leaks.

---

## 17. Templates

### 17.1 Konzept & Implementierung in Produktion

Templates (`app/backend/templates.py`, `TemplateDialog.tsx`) ermöglichen einen Schnellstart ohne LLM-Aufruf (`modell: null`, 0 Token-Kosten). Sie liegen als strikt validierte JSON-Dateien unter `/templates` und werden über `GET /api/templates` gelistet sowie über `POST /api/templates/apply/{template_id}` auf ein Ziel-Objekt (typischerweise die Wurzel-`idee`) angewendet.

**Platzhalter-Auflösung:** Tokens wie `{{projekt}}`, `{{name}}`, `{{slug}}` oder `{{db_passwort}}` werden rekursiv ersetzt. Noch offene Pflicht-Variablen (z. B. Passwörter) werden in `offene_variablen` sowie am erzeugten Objekt unter `data.variablen_offen` ausgewiesen.

### 17.2 Mitgelieferte Built-in-Templates (konform mit Docker Build Standard § 18.12.2)

| Template-ID | Name | Objekte | Enthaltene Struktur |
|---|---|---|---|
| `rest-api-postgres` | REST-API mit PostgreSQL | 9 | `modul` (CRUD-Endpunkte) + `main.py` + `test_api.py`, `datenmodell` + `schema.sql`, `entscheidungstabelle` „CRUD-Berechtigung“, `docker-compose.yml`, `.env.example`, `attribut` |
| `static-website` | Static Website | 9 | `design` (3 Schichten), `modul` mit `index.html`/`styles.css`/`app.js`, `nginx.conf`, `docker-compose.yml`, `.env.example`, `attribut` |
| `n8n-workflow` | n8n Workflow | 4 | `modul`, `docker-compose.yml`, `.env.example`, `attribut` |
| `wiki-cms` | Wiki/CMS (Wiki.js) | 4 | `modul` (Wiki.js), `docker-compose.yml` (App + PostgreSQL), `.env.example`, `attribut` |

*(Architektur-Hinweis: Da Templates vorgefertigte Foundation-Architekturen sind, greift für Knoten mit `data.herkunft == "template"` in Anhang A die Shortcut-Regel `OK*`, sodass `modul` bzw. `design` direkt unter `idee` eingehängt werden dürfen.)*

---

## 18. Hermes-Integration, TOGAF-Modell, Execution Layer & Reverse Engineering

### 18.1 Architektur: Hermes als Sidecar & Desktop-Execution-Agent

Die Plattform nutzt eine zweistufige Agenten-Architektur über das **A2A 1.0 Protokoll (JSON-RPC über HTTP)**:

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Docker-Netzwerk (shared-ai-net / aistudio-net)                          │
│                                                                          │
│  ┌──────────────────────────────┐     A2A (:9903)   ┌──────────────────┐ │
│  │ aistudio-prod (FastAPI/React)│◄────────────────►│ Hermes Sidecar   │ │
│  │  • REST API & WebSockets     │                   │ (Container)      │ │
│  │  • PostgreSQL & Redis (arq)  │                   │  • web_search    │ │
│  │  • Mistral EU (Prod)         │                   │  • git / terminal│ │
│  └──────────────┬───────────────┘                   │  • REA MCP       │ │
│                 │                                   └──────────────────┘ │
└─────────────────┼────────────────────────────────────────────────────────┘
                  │ A2A (:9900)
                  ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ Windows-Host                                                             │
│  ┌──────────────────────────────┐     docker compose / pywin32           │
│  │ Hermes Desktop (HermesLokal) │───────────────────────────────────────►│
│  │  • Execution Agent (:9900)   │  • Validierung, Deploy & Pytest        │
│  │  • MS Access COM-Extraktion  │  • DockerHub Build & Publish           │
│  └──────────────────────────────┘  • /opt/data/projects/{prod|test}/     │
└──────────────────────────────────────────────────────────────────────────┘
```

### 18.2 DSGVO-konformes LLM-Routing im Sidecar
- **In Produktion:** Sowohl das App-Backend als auch der Hermes-Sidecar nutzen in der Produktionsumgebung **Mistral EU** (`mistral-small-2603` / `codestral-2508`) bzw. den ZDR-geschützten OpenRouter-Fallback. Es findet in Prod kein Rückgriff auf nicht-DSGVO-konforme Drittstaaten-Modelle statt.
- **In Test:** Das Test-System (`:8081`) und dessen Sidecar nutzen kostenfrei `ollama-cloud` über Headroom (`:8787`).

### 18.3 Drei-stufige Chat-Hierarchie
1. **Ebene 1: Objekt-Chat (Detail-Panel):** Fokussiert auf genau ein Objekt, seinen Eltern-Pfad und seine direkten Kinder.
2. **Ebene 2: Projekt-Chat (Kanban-Board):** Kennt das gesamte Projekt, alle Objekte, Tasks und Token-Budgets; agiert als Orchestrator und erzeugt strukturierte **Agentic Actions** (§ 18.5).
3. **Ebene 3: Globaler Chat (Dashboard, geplant):** Projektübergreifende Architekturvergleiche.

### 18.4 Kanban-Board in der App
Integrierte Projekt-View (`Todo` → `Ready` → `Running` → `Done`), gespeichert in der PostgreSQL-Tabelle `kanban_tasks` (mit SQLite-Fallback). Tasks sind direkt mit Objekt-Knoten (`task.objekt_id`) verknüpft und können vom Projekt-Chat angelegt sowie von Hermes-Subagenten abgearbeitet werden.

### 18.5 Agentic Actions & 18.5b Varianten-Kartenstapel
Der Chat liefert strukturierte JSON-Befehle (`navigate`, `expand`, `create_child`, `create_task`, `highlight`, `validate`, `deploy`, `test_run`, `build_publish`), die das Frontend live im Canvas ausführt.

**Kartenstapel-Modell (18.5b):** Alternative Varianten eines Knotens werden im Canvas ohne Transparenz leicht versetzt (`x + 20`, `y - 15`, `scale(0.96)`) hinter der aktiven Karte (`recommended: true`) gestapelt. Ein erster Klick holt eine Hintergrund-Variante mit einer `200ms`-Transition nach vorn; ein zweiter Klick öffnet ihr Detail-Panel.

### 18.6 A2A-Kommunikation & 18.7 Implementierungs-Stufen
Die A2A-Bridge (`a2a_client.py`) authentifiziert sich per Bearer-Token gegenüber dem Sidecar (`:9903`) und Hermes Desktop (`:9900`). Kanban (Schritt 1), Sidecar-Anbindung (Schritt 2) und Execution-Actions (Schritt 3) sind produktiv verzahnt.

### 18.8 Harmonisierte Modell-Routing-Tabelle (Stand v7.0 — 04.11.2026)

| Aufgabe | Modell (Produktion — DSGVO/EU) | Modell (Test — Kostenlos) | Begründung |
|---|---|---|---|
| **Objekt- & Projekt-Chat** | `mistral-small-2603` (Mistral EU) | `glm-5.3-flash` (`ollama-cloud`) | Schnelle Antwortzeit, direkt ohne Queue |
| **Fachliche Verfeinerung (`idee`, `konzept`)** | `mistral-small-2603` (Mistral EU) | `glm-5.3-flash` (`ollama-cloud`) | Starkes Reasoning auf Deutsch, EU-gehostet |
| **Technische Verfeinerung (`design`, `modul`, `datenmodell`)** | `codestral-2508` (Mistral EU) | `glm-5.3-flash` (`ollama-cloud`) | Spezialisiert auf Software-Architektur & Schemata |
| **Code- & Test-Generierung (`code`, `test`)** | `codestral-2508` (Mistral EU) | `glm-5.3-flash` (`ollama-cloud`) | Höchste Code-Qualität bei strikter DSGVO-Konformität |
| **Ausfall-Fallback (Automatisch)** | OpenRouter (mit **ZDR-Enforcement**) | OpenRouter (mit **ZDR-Enforcement**) | Zero Data Retention garantiert keine Speicherung beim Provider |

Konfiguration in Produktion über `LLM_API_KEY`, `LLM_BASE_URL=https://api.mistral.ai/v1`, `LLM_MODEL=mistral-small-2603` und `LLM_CODE_MODEL=codestral-2508`.

### 18.9 Reverse Engineering: Bottom-Up-Abstraktion & Legacy-Patterns

Bestehende Altsysteme (MS Access, VBA, Java, PHP, Cobol, C#) werden von unten nach oben abstrahiert und anschließend in moderne Zielarchitekturen transformiert:

- **18.9.1 – 18.9.6 Workflow & Vollständige Abstraktion:** Der Endpoint `POST /api/objekte/{id}/abstrahieren_vollstaendig` zieht importierte `code`-Blätter über `datenmodell` und `prozess` → `design` → `konzept` bis zur Wurzel `idee` hoch und verknüpft alle Ebenen über `abstrahiert_von` bzw. `ersetzt`.
- **18.9.7 VBA→Python Geschäftslogik-Migration (`POST /api/objekte/{code_id}/migriere-vba`):** Konvertiert VBA-Funktionen in typisierte Python-Module und wandelt bestehende VBA-`Test()`-Routinen automatisch in `pytest`-Testfälle gegen den Original-Output um.
- **18.9.8 Parametrische Report-Generierung:** Konsolidiert Dutzende Access-Reports (z. B. 56 Reports im AVS-System) in einen parametrischen FastAPI-Report-Router (`GET /api/reports/{report_id}?variant=list|short|detail&format=pdf|csv`) inkl. `reportlab`-PDF- und deutschem Semikolon-CSV-Export.
- **18.9.9 History-Browser:** Erkennt `*History`-Tabellen automatisch und generiert SQLAlchemy-Event-Listener sowie Browse- und Summary-Endpoints (`GET /api/history/...`).
- **18.9.10 Soft-Delete-Pattern:** Ersetzt harte `DELETE`-Operationen standardmäßig durch `boolActive = 0` inkl. automatischer `active_only`-Filterung.
- **18.9.11 Legacy-Schema-Workarounds:** Erkennt fehlerhafte Legacy-Primärschlüssel (z. B. Foreign-Key als alleiniger String-PK in 1:n-Tabellen) beim Import mit einer Warnung und generiert automatisch datenverlustfreie Upsert-Helper.

### 18.10 Code-Objekte: Quellcode-Speicherung auf Disk
`code`-Objekte halten großen Quellcode nicht im Datenbank-Index, sondern als Datei unter `data.pfad` (mit `data.sprache` für Syntax-Highlighting; `data.code` dient nur für kurze Inline-Snippets). Das Frontend lädt und speichert Dateien direkt über `GET` bzw. `PUT /api/objekte/{id}/code`.

### 18.11 Drei-Ebenen-Modell (TOGAF-Architektur-Domains für alle 10 Objekt-Typen)

Die **10 Objekt-Typen** gliedern sich in drei horizontale TOGAF-Architektur-Domains (im Canvas darstellbar als Swim-Lanes):

| Ebene | TOGAF Domain | Leitfrage | Building Block Typ | Zugeordnete Objekt-Typen (10) |
|---|---|---|---|---|
| **3** | **Business Architecture** | *Was soll entstehen, warum und mit welchem Grundaufbau?* | ABB (Spezifikation) | `idee`, `konzept`, `design` |
| **2** | **Information Systems Architecture** | *Wie werden Prozesse, Regeln, Daten und Module strukturiert?* | ABB (Spezifikation) & Governance Policy | `prozess`, `entscheidungstabelle`, `datenmodell`, `modul` |
| **1** | **Technology Architecture** | *Wie sieht die konkrete, ausführbare und getestete Umsetzung aus?* | SBB (Implementierung) & Architecture View | `code`, `test`, `attribut` |

### 18.12 Default Blueprint & Docker Build Standard
- **18.12.1 Open-Source-Check (`data.blueprint_match`):** Vor einer Verfeinerung prüft die KI, ob die Anforderung ein **Volltreffer** (Standard-OSS wie Wiki.js → direkter Shortcut auf ausführbare Docker-SBBs), ein **Teiltreffer** (OSS-Basis + individuelle Integrations-Module) oder **Novel** (volle 3-Ebenen-Hierarchie) ist.
- **18.12.2 Striker Docker Build Standard (`data.build_standard`):** Jede generierte `docker-compose.yml` erzwingt Service-Naming (`<app>-<rolle>`), feste Image-Tags (kein `latest`), eigene Netzwerke, benannte Volumes, verpflichtende `healthcheck`-Blöcke, `depends_on: condition: service_healthy`, JSON-Log-Rotation (`max-size: 10m, max-file: 3`), `.env.example` sowie optional Traefik-Reverse-Proxy-Labels.

### 18.13 Prozess-Hierarchie mit deterministischer Tiefen-Begrenzung
Ein `prozess` beschreibt menschliche/fachliche Abläufe bis zum **Mensch-zu-Maschine-Hand-over**. Über den Zähler `data.prozess_ebene` (Default-Maximum: `data.max_prozess_ebene = 4`, analog zu SAP/ERP: Landschaft → Hauptprozess → Teilprozess → Arbeitsschritt) erzwingt das Backend spätestens auf Ebene 4 den Übergang in technische Objekte (`entscheidungstabelle`, `modul`, `datenmodell`, `code`). Eine Endlos-Rekursion von Prozessen ist damit ausgeschlossen.

### 18.14 Validation-Loop und Propagation (`data.stale`)
- **Pre-Generation (Blueprint-Validation-Loop):** Generierte Docker-Artefakte werden vor Freigabe via `docker compose config` und `docker compose up --dry-run` geprüft. Bei Fehlern wird `data.stale = true` und `data.validation_error` gesetzt, sodass die KI den Fehler im nächsten Schritt gezielt repariert.
- **Post-Generation (ET- & Schema-Propagation):** Änderungen an Entscheidungstabellen, Datenmodellen oder Build-Standards markieren alle abhängigen `code`- und `test`-Knoten (auch über `data.depends_on_ids`) automatisch als `⚠️ Stale`.

### 18.15 Execution Layer: 4 A2A-Flows mit Hermes Desktop (`:9900`)
Da die Portal-Container aus Sicherheitsgründen keinen direkten Docker-Socket besitzen, delegiert das Backend alle Host-Ausführungen per A2A an Hermes Desktop (mit strikter Pfad-Restriktion auf `/opt/data/projects/{prod|test}/` bzw. `KI_EXEC_PROJECTS_DIR`):

1. **Flow 1 (`validate_docker_compose`):** Automatischer Syntax- und Dry-Run-Check bei Code-Generierung.
2. **Flow 2 (`deploy_docker_compose`):** Startet den Container nach Nutzer-Bestätigung (`docker compose up -d`), wartet auf `healthy` und speichert Port (Prod ab `:3010`, Test ab `:3020`) sowie Container-ID am `code`-Objekt.
3. **Flow 3 (`run_tests`):** Führt `pytest` bzw. `npm test` im Projektverzeichnis aus und schreibt `passed`/`failed`-Ergebnisse zurück an das `test`-Objekt.
4. **Flow 4 (`build_and_publish`):** Führt die standardisierten PowerShell-Skripte `setup-and-push.ps1` aus, baut das Image mit BuildKit, pusht es auf DockerHub (`juliandodenhoff/<projekt>:<version>`) und hinterlegt Image-Name, SHA256-Digest und Größe am Wurzel-Objekt (`status = "published"`). Mit `setup-from-image.ps1` kann der Kunde das Image anschließend überall eigenständig starten.

### 18.16 Phasierter Datenbank-Import (mdbtools — Implementiert)
Große Access-Datenbanken (`.accdb`/`.mdb`) werden lokal im Container ohne LLM-Kosten via `mdbtools` (`mdb-tables`, `mdb-schema`, `mdb-export`) ausgelesen, automatisch nach Namenskonventionen (`tblSelection*`, `*History`, `qry*`, Fremdschlüssel-Cluster) in thematische `konzept`-Kind-Objekte gruppiert und anschließend sequenziell analysiert (`GET /api/import/{wurzel_id}/schema`, `GET /api/import/{wurzel_id}/phasen`).

### 18.17 REA Integration: Generisches Reverse Engineering (Implementiert)
Über den REA MCP-Server (`rea-agents`) im Sidecar analysiert das System neben Datenbanken auch Live-Websites (`POST /api/import/url`), Quellcode-Verzeichnisse (`POST /api/import/quellcode`), JavaScript/Electron-Pakete (`.asar`), `.NET`-Assemblies (`.dll`/`.exe`), Netzwerk-Mitschnitte (`.har`) und optional native Binaries via Ghidra.

### 18.18 win32com Access Forms/Reports/VBA Extraktion (Implementiert)
Da `mdbtools` unter Linux keine Access-Formulare, Reports, Makros und VBA-Module aus `MSysObjects` lesen kann, extrahiert `extrahiere_access_com.py` diese Artefakte auf dem Windows-Host über `win32com.client` (`POST / GET /api/import/{wurzel_id}/com-extras`). Im Live-Test mit `AVS.accdb` wurden so 66 Forms, 56 Reports und 14 VBA-Module (~13.000 Zeilen Code) erfolgreich extrahiert und auf 64-Bit portiert.

### 18.19 Unified Multi-Input Import (Implementiert)
Der Redesign-Import (`POST /api/import`, `POST /api/import/mixed`) akzeptiert mehrere Dateien unterschiedlichster Typen (z. B. `.accdb`-Datenbank + `.pdf`-Spezifikation + Quellcode + Screenshots) in einem einzigen Upload, erkennt die Rollen (primäre Implementierung vs. sekundäre Spezifikation) automatisch und legt **ein gemeinsames Projekt** inklusive Strategie-Ableitung (z. B. *DB + Spec-Abgleich*) an.

### 18.20 Benutzerkonten, Zugriffskontrolle & IDOR-Schutz (Implementiert)
- **Persistenz:** Benutzer liegen primär in der PostgreSQL-Tabelle `users` (mit Fallback auf `users.json`).
- **JWT- & Rollen-System:** HS256-JWTs (24h Laufzeit) schützen alle `/api/`-Endpunkte. Projekte prüfen strikt die Rollen `admin` (Vollzugriff), `editor` (Lesen/Schreiben ohne Löschen) und `viewer` (Nur-Lesen).
- **IDOR-Härtung (§ 22.5):** 36 Endpunkte sind gegen projektfremde Zugriffe (Insecure Direct Object References) über Projekt-, Kanban-, Chat- und Snapshot-Grenzen hinweg abgesichert (33/33 Security-Tests grün).

### 18.21 Reverse Engineering Workflow in 9 Phasen (Zwei-Agenten-Modell)

Der gesamte Reverse-Engineering-Prozess verbindet App-Container, Sidecar (`:9903`) und Hermes Desktop (`:9900`) in 9 klar definierten Phasen:

| Phase | Name | Ausführungsort | LLM? | A2A? | Referenz / Endpoint |
|---|---|---|---|---|---|
| **1** | Upload & Identifikation | App-Backend | nein | nein | Unified Import & Typ-Erkennung (§ 18.19) — `POST /api/import` |
| **2** | Schema-Extraktion | App-Container | nein | nein | `mdbtools` (§ 18.16) — `POST /api/import/{id}/schema` |
| **3** | Theme-Gruppierung | App-Container | nein | nein | Thematische `konzept`-Kinder (§ 18.16) — `POST /api/import/{id}/phasen` |
| **4** | COM-Extraktion | Hermes Desktop (`:9900`) | nein | **A2A** | Forms/Reports/VBA via `pywin32` (§ 18.18, § 18.23) — `POST /api/import/{id}/com-extras` |
| **5** | KI-Analyse pro Kind | Sidecar (`:9903`) / Lokal | **ja** | **A2A** | Strikte JSON-Analyse pro Thema (§ 18.22) — `POST /api/import/{id}/analyse` |
| **6** | Abstraktion (Bottom-Up) | App-Backend + LLM | **ja** | nein | Aufbau der TOGAF-Pyramide (§ 18.9) — `POST /api/objekte/{id}/abstrahieren` |
| **7** | Transformation | App-Backend + LLM | **ja** | nein | Technologie-Alternativen am Design (§ 18.23) — `POST /api/objekte/{id}/transformieren` |
| **8** | Code-Generierung | App-Backend + LLM | **ja** | nein | Code & Tests aus Ziel-Stack (§ 5.3) — `POST /api/objekte/{id}/generieren` |
| **9** | Validierung & Deployment | Hermes Desktop (`:9900`) | nein | **A2A** | Docker-Check, Deploy, Pytest & Publish (§ 18.15) |

### 18.22 Sidecar-Fix: Deterministische JSON-Response statt JWT-Callback
Bei der Phasen-Analyse (Phase 5) schreibt der Sidecar nicht mehr selbst per PATCH-Callback in die App-API, sondern liefert ein strikt validiertes JSON-Schema (`{beschreibung, datenmodell_kinder[], entscheidungstabellen[]}`) im A2A-Response zurück. Das Backend prüft die Antwort über `_validiere_sidecar_json()` und legt die Objekte deterministisch an (mit automatischem Fallback auf die lokale Analyse bei A2A-Timeouts).

### 18.23 RE-A2A-Delegation (Phase 4) und Transformations-Endpoint (Phase 7)
- **Phase 4 (`com_extract_via_hermeslokal`):** Delegiert das Auslesen von Access-Formularen und VBA-Code aus dem Linux-Container per A2A an Hermes Desktop (`:9900`) und fällt nur bei lokaler Windows-Ausführung ohne Docker auf `subprocess.run` zurück.
- **Phase 7 (`POST /api/objekte/{id}/transformieren`):** Erzeugt am `design`-Knoten drei moderne Ziel-Architekturen als Kartenstapel:
  - ★ **Python + FastAPI + PostgreSQL + React** (`recommended: true`)
  - • **Node.js + Express + MongoDB + Vue.js** (`recommended: false`)
  - • **C# + ASP.NET + SQL Server + Blazor** (`recommended: false`)

### 18.24 Idempotente REST-Endpoints pro RE-Schritt & Status-Matrix
Jede der Phasen 2 bis 8 besitzt einen einzeln nachtriggerbaren, idempotenten REST-Endpoint (asynchrone Schritte liefern `202 Accepted`). Über `GET /api/import/{id}/status-matrix` fragt das Frontend jederzeit den Echtzeit-Fortschritt aller Phasen und Kind-Objekte ab.

---

## 19. Skalierung, Last-Handling, SSO, Stripe & LLM-Backend

### 19.1 Aktuelle Produktions-Topologie (Stand 04.11.2026)

```
Cloudflare Tunnel → aistudio-prod:8080 (FastAPI)
                      ├── PostgreSQL (postgres_db, Schema: ki_entwicklung_prod, asyncpg Pool 2..10)
                      ├── Redis (redis-prod, arq Queue mit q_paid / q_free Priorisierung)
                      ├── Mistral EU API (mistral-small-2603 + codestral-2508, DSGVO-konform)
                      └── OpenRouter Fallback (striktes ZDR-Enforcement)
```

### 19.2 Erreichte Kapazität & Skalierungs-Phasen

| Phase | Maßnahmen | Status | Kapazität (Gleichzeitige User / Editoren) |
|---|---|---|---|
| **Phase 1 (Quick Wins)** | Docker Resource-Limits, Rate-Limiting (`slowapi`) vorbereitet; SQLite-WAL durch PostgreSQL abgelöst | ✅ Umgesetzt (Rate-Limiter vorbereitet) | 100–200 User |
| **Phase 2 (Horizontal Base)** | **PostgreSQL** (`asyncpg` Pool), **JWT-HS256 Auth/SSO**, **Redis + arq Queue** mit Tier-Priorisierung (`q_paid`/`q_free`) | ✅ **IMPLEMENTIERT (04.11.2026)** | **200–500 gleichzeitige Leser, 50–100 queued LLM-Jobs/min** |
| **Phase 3 (Multi-Worker & Enterprise)** | Redis Pub/Sub als WebSocket-Backplane für `uvicorn --workers 4`, Traefik Load-Balancer, Multiple Replicas, Prometheus/Grafana | ⬜ Geplant für Enterprise-Rollout | 1.000+ User |

*(Hinweis: Im Gegensatz zu früheren Planungen wird für die Hintergrund-Verarbeitung **arq** statt Celery verwendet; interaktive Chat-Anfragen bleiben bewusst außerhalb der Queue, um Antwortzeiten im Sekundenbereich zu garantieren.)*

### 19.3 Single Sign-On (SSO) mit `julyve.de` (Implementiert & Gehärtet)

`julyve.de` fungiert als zentraler Identity Provider für alle Dienste der Plattform:
1. Nach dem Login auf `julyve.de` (Directus) setzt der Server das Cookie `julyve_user` auf der Domain `.julyve.de` (`HttpOnly`, `Secure`).
2. **Sicherheits-Upgrade v7.0 (§ 22.1):** Das Cookie enthält kein bloßes Base64-JSON mehr, sondern ist kryptografisch als **JWT mit HS256 (`KI_SESSION_SECRET`) signiert**, wodurch jede Manipulation ausgeschlossen ist.
3. Beim Aufruf von `https://ki-entwicklung.julyve.de` verifiziert `GET /api/auth/sso` die Signatur, sucht bzw. provisioniert den User in der PostgreSQL-Tabelle `users` und stellt das Sitzungs-JWT aus.

### 19.4 Stripe-Integration & Abo-Tiers (Implementiert)

Über den Webhook `POST /api/stripe/webhook` synchronisiert das Portal alle Abo-Abschlüsse, Upgrades, Downgrades und Kündigungen von `julyve.de` in Echtzeit mit der PostgreSQL-Tabelle `users` und steuert darüber auch die Queue-Priorisierung (`q_paid` vs. `q_free`):

| Abo-Tier | Monatspreis | Token-Credits / Monat | Queue-Priorität | Stripe Price ID | Kalkulierte Bruttomarge |
|---|---|---|---|---|---|
| **Kostenlos** | 0,00 € | 20 | `q_free` (Standard) | — | — (Lead-Generierung) |
| **Starter** | 49,00 € | 200 | `q_paid` (Priorisiert) | `price_1UVeqVFj4QNEREuL45dJyWdo` | 60 % – 80 % |
| **Professional** | 149,00 € | 600 | `q_paid` (Priorisiert) | `price_1UVeqWFj4QNEREuLScsjz5dn` | 60 % – 80 % |
| **Business** | 399,00 € | 1.800 | `q_paid` (Priorisiert) | `price_1UVeqWFj4QNEREuLLUNVWwba` | 55 % – 77 % |
| **Enterprise** | 999,00 € | 5.000 | `q_paid` (Priorisiert) | `price_1UVeqXFj4QNEREuLDwjoKfof` | 50 % – 75 % |

---

## 20. Forum (Integriertes Community- & Support-System — Implementiert)

Das Forum ist ohne separaten Container direkt in das KI-Entwicklungsportal (`backend/forum.py`, `frontend/src/Forum.tsx`, erreichbar über `https://ki-entwicklung.julyve.de/#forum`) integriert:
- **Kategorien:** *Allgemein*, *Projekte*, *Support*, *Feature Requests*.
- **Zugriffsmodell:** Lesen und Volltextsuche (`GET /api/forum/suche?q=...`) sind öffentlich ohne Login möglich (ideal für SEO und Kunden-Onboarding); das Erstellen neuer Threads und Posts erfordert ein gültiges JWT; Löschen ist nur dem Autor oder einem `admin` erlaubt.

---

## 21. Verfeinerungs-Strategie: Template → GitHub → Eigenentwicklung

### 21.1 Das Drei-Stufen-Modell bei der Wurzel-Verfeinerung

Um zu verhindern, dass die KI bei bekannten Standard-Anforderungen (wie einem Team-Wiki) Dutzende Knoten von Grund auf neu erfindet, wird `verfeinern_vollstaendig(oid)` an der Wurzel (`type == "idee"`) durch ein dreistufiges Entscheidungsmodell gesteuert:

```
Idee verfeinern ("Vollständig verfeinern")
  │
  ├─► Stufe 1: TEMPLATE-CHECK (_finde_passendes_template)
  │     Passt eines der Built-in-Templates (§ 17.2)?
  │     └─► JA: Erzeuge Kartenstapel: [Karte 1: Template anwenden (recommended), Karte 2: Eigenentwicklung]
  │
  ├─► Stufe 2: OPEN-SOURCE-BLUEPRINT-CHECK (pruefe_blueprint_match, § 18.12.1)
  │     Gibt es eine etablierte Open-Source-Lösung auf GitHub (Volltreffer / Teiltreffer)?
  │     └─► JA: Erzeuge Kartenstapel: [Karte 1: OSS-Import via Sidecar (recommended), Karte 2: Eigenentwicklung]
  │
  └─► Stufe 3: EIGENENTWICKLUNG (Novel)
        Volle Top-Down-Hierarchie durch alle 3 TOGAF-Ebenen generieren
```

### 21.2 GitHub-Analyse & Tool-gestützter Chat über den Sidecar (`sidecar_client.py`)
- Wählt der Nutzer bei einem Blueprint-Treffer die Karte **OSS-Import**, beauftragt das Backend den Hermes-Sidecar (`http://sidecar-prod:9903/a2a`) per `message/send`.
- Der Sidecar sucht das Repository via `web_search`, klont es isoliert im Container (`git clone`), analysiert die Struktur ohne Code-Ausführung (`find`, `cat`, `grep`) und liefert die Objektstruktur unter Nutzung des jeweiligen Umgebungs-LLMs (in **Prod: Mistral EU**; in **Test: Headroom/ollama-cloud**) zurück.
- Ebenso erhält der Projekt-Chat über das Sidecar-Routing Zugriff auf Live-Web-Recherche und GitHub-Analysen.

---

## 22. v7.0 Produktions-Release (04.11.2026): Sicherheit, DSGVO & Skalierung

Am **04.11.2026** wurden folgende fünf Architektur-Säulen erfolgreich in Test und Produktion ausgerollt:

1. **S0 — DSGVO-Konformität & Security-Hardening:**
   - Umstellung des produktiven LLM-Backends auf **Mistral EU** (`mistral-small-2603` + `codestral-2508`).
   - Vollständige Entfernung von DeepSeek aus der Produktionsumgebung.
   - Erzwingung von **Zero Data Retention (ZDR)** für alle OpenRouter-Fallback-Aufrufe.
   - Signierung des SSO-Cookies (`julyve_user`) mittels **JWT HS256**.
   - Veröffentlichung der 6-teiligen DSGVO-Transparenzerklärung auf `https://julyve.de/` (Technische Verarbeitung, Subprozessoren, AVV-Hinweis, Betroffenenrechte).
2. **Phase 2 — PostgreSQL-Migration:** Primäre Speicherung von `users`, `kanban_tasks`, `objekte_index` und `snapshots` in PostgreSQL (`asyncpg`-Pool) mit nahtlosem SQLite/JSON-Fallback.
3. **Phase 3 — Redis + arq Queue:** Asynchrone Verarbeitung rechenintensiver Operationen mit Priorisierung zahlender Abonnenten (`q_paid` vor `q_free`) und Status-API (`GET /api/queue/status`, `GET /api/queue/jobs/{id}`).
4. **Phase 6 — Auto-Snapshots & Undo:** Automatische Sicherung vor jedem `update_objekt` mit 3 Restore-Endpoints und Frontend-Historien-Modal.
5. **Phase 7 — IDOR-Security-Suite:** Härtung aller 36 datenbezogenen API-Endpoints gegen unberechtigte Fremdzugriffe; Verifikation durch 33 automatisierte Security-Tests (**33/33 bestanden**).

---

## 23. Implementierungsstatus & Roadmap

### Vollständig implementiert und in Produktion (Stand 04.11.2026)
- ✅ **Kern-Plattform & TOGAF-Hierarchie** (§ 1 – § 17, 10 Objekt-Typen, ET-Validator ohne LLM, 4 Built-in-Templates)
- ✅ **Hermes Sidecar, Kanban, Execution Layer & 9-Phasen Reverse Engineering** (§ 18.1 – § 18.24 inkl. `mdbtools`, `win32com`, REA, Unified Import, Transformation und DockerHub-Publish)
- ✅ **SSO mit `julyve.de` (JWT HS256), Stripe-Webhook-Synchronisation & integriertes Forum** (§ 19.3, § 19.4, § 20)
- ✅ **v7.0 Release:** Mistral EU (DSGVO), OpenRouter-ZDR, PostgreSQL-Store, Redis/arq-Queue (`q_paid`/`q_free`), Auto-Snapshots/Undo und 33/33 IDOR-Security-Tests (§ 22)
- ✅ **Gesamte Test-Suite grün:** 667/667 Backend-Tests + 33/33 IDOR-Security-Tests + 39/39 RE-Import-Tests + 37/37 Template-Tests bestanden.

### Nächste geplante Ausbauschritte
- ⬜ **Formales DPA/AVV-Paket:** Abschluss des Data Processing Agreements mit Mistral EU, Bereitstellung eines herunterladbaren B2B-AVV-Templates auf `julyve.de` sowie Prüfung von Cloudflare EU Data Residency.
- ⬜ **Verfeinerungs-Strategie (§ 21):** Aktivierung des 3-Stufen-Pre-Checks (`_finde_passendes_template` + `pruefe_blueprint_match`) direkt in `verfeinern_vollstaendig()` inkl. `sidecar_client.py`.
- ⬜ **Phase 4 (Multi-Worker):** Redis Pub/Sub als WebSocket-Backplane für `uvicorn --workers 4`.
- ⬜ **Phase 5 (Streaming):** SSE/WebSocket-Token-Streaming für Chat- und Verfeinerungs-Antworten.
- ⬜ **Phase 8 (Monaco-Editor):** Einbettung des Monaco-Editors für `code`-Objekte im Detail-Panel.

---

## Anhang A: Objektstammdatentabelle (Harmonisierte Engineering Specification)

### A.1 Zweck
Diese Spezifikation definiert für alle **10 Objekt-Typen** deterministische Regeln hinsichtlich Eltern-Kind-Beziehungen, Pflichtfeldern und Status-Übergängen. Sie verhindert strukturelle Fehlgenerierungen (wie Sub-Ideen unter Ideen oder fehlende Tests unter Entscheidungstabellen) bereits auf Validierungsebene.

### A.2 Vollständige Definition der 10 Objekt-Typen

#### A.2.1 `idee` (TOGAF Ebene 3 — Wurzel)
- **Definition:** Wurzel-Objekt des Projekts (*Was* soll gebaut werden und *warum*?). Trägt das *Architecture Repository* (`data.build_standard`, `data.max_prozess_ebene`).
- **Pflicht:** Ja (genau 1 Wurzel pro Projekt, `parent = null`).
- **Erlaubte Eltern:** `[]` (keine).
- **Erlaubte Kinder:** `attribut`, `konzept`, `design`, `prozess` (sowie `modul` bei statischen Templates / Blueprint-Volltreffern gemäß Regel `OK*`).
- **Pflicht-Kinder:** Mindestens 1 von `[konzept, design, prozess]` (bzw. `modul` bei Template/Blueprint-Volltreffer).
- **Regeln:** Genau 1 Wurzel-Idee pro Projekt | Keine Sub-Ideen (`idee` unter `idee` verboten; Abstraktion erzeugt `konzept`) | Varianten-Kartenstapel der Wurzel liegen auf gleicher Ebene.
- **Token-Richtwert:** 100.

#### A.2.2 `attribut` (TOGAF Ebene 1 / Ebenenübergreifend)
- **Definition:** Nicht-funktionales Qualitätsmerkmal, Constraint, SLA-Vorgabe oder Umgebungsvariable.
- **Pflicht:** Nein (optional).
- **Erlaubte Eltern:** `idee`, `konzept`, `design`, `prozess`, `attribut`.
- **Erlaubte Kinder:** `attribut` (rekursive Detaillierung).
- **Pflicht-Kinder:** Keine.
- **Token-Richtwert:** 50.

#### A.2.3 `konzept` (TOGAF Ebene 3 — Fachliche Architektur)
- **Definition:** Funktionale, technikfreie Konkretisierung der Idee (*Was* tut die Anwendung fachlich?).
- **Pflicht:** Ja (mindestens 1 pro Standard-/Novel-Projekt).
- **Erlaubte Eltern:** `idee`, `konzept`.
- **Erlaubte Kinder:** `attribut`, `konzept`, `design`, `prozess`, `entscheidungstabelle`, `datenmodell`.
- **Pflicht-Kinder:** Mindestens 1 von `[prozess, datenmodell, design, konzept]`.
- **Regeln:** Strikt technikfrei | Keine `modul`-, `code`- oder `test`-Objekte als direkte Kinder unter `konzept`.
- **Token-Richtwert:** 150.

#### A.2.4 `design` (TOGAF Ebene 3 — Technische Architektur)
- **Definition:** High-Level Design (*Wie* wird das System technisch gebaut? Architektur-Pattern, Technologie-Stack, Datenfluss).
- **Pflicht:** Optional bei trivialen Blueprints, Standard bei regulären Projekten.
- **Erlaubte Eltern:** `idee`, `konzept`, `design`.
- **Erlaubte Kinder:** `design`, `prozess`, `datenmodell`, `modul` (sowie `code` direkt bei statischen Blueprint-/Template-Patterns gemäß `OK*`).
- **Pflicht-Kinder:** Mindestens 1 von `[modul, datenmodell]` (sofern kein direkter Pattern-Shortcut auf `code`).
- **Token-Richtwert:** 150.

#### A.2.5 `prozess` (TOGAF Ebene 2 — Geschäftsprozess & Workflow)
- **Definition:** Fachlicher Ablauf oder Workflow bis zur Mensch-Maschine-Übergabegrenze (§ 18.13).
- **Pflicht:** Optional (aber Standard für Prozess-Anwendungen).
- **Erlaubte Eltern:** `idee`, `konzept`, `design`, `prozess`.
- **Erlaubte Kinder:**
  - Solange `prozess_ebene < max_prozess_ebene` (Default 4): `prozess`, `entscheidungstabelle`, `datenmodell`, `modul`, `code`.
  - Bei `prozess_ebene >= max_prozess_ebene`: `entscheidungstabelle`, `datenmodell`, `modul`, `code` (`prozess` wird systemseitig gesperrt).
- **Pflicht-Kinder:** Mindestens 1 von `[entscheidungstabelle, prozess, modul, code]`.
- **Data-Schema:** `prozess_ebene` (`int`), `max_prozess_ebene` (`int`, Default 4).
- **Token-Richtwert:** 150.

#### A.2.6 `entscheidungstabelle` (TOGAF Ebene 2 — Governance Policy)
- **Definition:** Deterministische Matrix aus Bedingungen, Aktionen und Regeln ($2^n$-Vollständigkeit, 1 Regel = 1 Testfall).
- **Pflicht:** Ja (mindestens 1 pro Standard-/Novel-Projekt).
- **Erlaubte Eltern:** `konzept`, `prozess`, `modul`.
- **Erlaubte Kinder:** `code`, `test`.
- **Pflicht-Kinder:** Mindestens 1 `test` (sowie zugehöriger `code`).
- **Data-Schema (Pflicht):** `bedingungen[]`, `aktionen[]`, `regeln[]`, optional `else_regel`.
- **Regeln:** Niemals direkt unter `idee` | Wird deterministisch durch `et_validator.py` geprüft | Reine SQL-Auswahlabfragen (Access Queries) werden als `prozess`/`code` und nicht als Entscheidungstabelle gemappt.
- **Token-Richtwert:** 300.

#### A.2.7 `datenmodell` (TOGAF Ebene 2 — Informationsarchitektur)
- **Definition:** Entitäten, Felder, Datentypen, Schlüssel und Relationen.
- **Pflicht:** Ja (mindestens 1 pro Standard-/Novel-Projekt).
- **Erlaubte Eltern:** `konzept`, `design`, `prozess`, `datenmodell`.
- **Erlaubte Kinder:** `datenmodell`, `modul`, `code` (direkter `code` erlaubt für SQL-DDL, Schema-Migrationen und Dumps).
- **Pflicht-Kinder:** Keine (kann als reine Spezifikation enden oder in `modul`/`code` übergehen).
- **Token-Richtwert:** 100.

#### A.2.8 `modul` (TOGAF Ebene 2 — Implementierungs-Einheit)
- **Definition:** Abgegrenzte Software-Komponente, Service-Schicht oder REST-API-Einheit (Brücke zum Code).
- **Pflicht:** Ja (mindestens 1 pro Projekt).
- **Erlaubte Eltern:** `design`, `prozess`, `datenmodell`, `modul` (sowie `idee` ausschließlich bei statischen Templates/Blueprint-Volltreffern `OK*`).
- **Erlaubte Kinder:** `entscheidungstabelle`, `modul`, `code`, `test`.
- **Pflicht-Kinder:** Mindestens 1 `code`.
- **Regeln:** Niemals direkt unter `konzept`.
- **Token-Richtwert:** 200.

#### A.2.9 `code` (TOGAF Ebene 1 — Solution Building Block)
- **Definition:** Ausführbarer Quellcode, SQL-Schema oder Docker-Infrastruktur-Artefakt (Blatt-Knoten).
- **Pflicht:** Ja (mindestens 1 pro Projekt).
- **Erlaubte Eltern:** `prozess`, `entscheidungstabelle`, `datenmodell`, `modul`, `test` (für generierten Test-Code) sowie `design` bei statischen Templates/Blueprints (`OK*`).
- **Erlaubte Kinder:** `[]` (strikter Blatt-Knoten).
- **Data-Schema (Pflicht):** `sprache` (`str`) sowie entweder `pfad` (`str`, Datei auf Disk) oder `code` (`str`, Inline-Snippet).
- **Status-Kette:** Startet zwingend bei `generiert` (niemals `entwurf`) → `validated` → `verifiziert` → `deployed` → `published`.
- **Token-Richtwert:** 500.

#### A.2.10 `test` (TOGAF Ebene 1 — Architecture View)
- **Definition:** Testfall zur Verifikation von Entscheidungstabellen (1 Regel = 1 Test) oder Modul-Endpunkten.
- **Pflicht:** Ja (mindestens 1 pro Entscheidungstabelle bzw. Standard-Projekt).
- **Erlaubte Eltern:** `entscheidungstabelle`, `modul`.
- **Erlaubte Kinder:** `code` (konkrete Test-Implementierungsdatei, z. B. `test_api.py`).
- **Data-Schema:** Optional `regel_id` (`str`), `results` (`{passed, failed, output}`).
- **Token-Richtwert:** 100.

---

### A.3 Harmonisierte Beziehungsmatrix (Eltern $\times$ Kind)

| Eltern \ Kind | `idee` | `attribut` | `konzept` | `design` | `prozess` | `entsch.` | `datenm.` | `modul` | `code` | `test` |
|---|---|---|---|---|---|---|---|---|---|---|
| **`idee`** | X | **OK** | **OK** | **OK** | **OK** | X | X | **OK\*** | X | X |
| **`attribut`** | X | **OK** | X | X | X | X | X | X | X | X |
| **`konzept`** | X | **OK** | **OK** | **OK** | **OK** | **OK** | **OK** | X | X | X |
| **`design`** | X | X | X | **OK** | **OK** | X | **OK** | **OK** | **OK\*** | X |
| **`prozess`** | X | X | X | X | **OK (≤4)** | **OK** | **OK** | **OK** | **OK** | X |
| **`entsch.`** | X | X | X | X | X | X | X | X | **OK** | **OK** |
| **`datenm.`** | X | X | X | X | X | X | **OK** | **OK** | **OK** | X |
| **`modul`** | X | X | X | X | X | **OK** | X | **OK** | **OK** | **OK** |
| **`code`** | X | X | X | X | X | X | X | X | X | X |
| **`test`** | X | X | X | X | X | X | X | X | **OK** | X |

- **OK:** Regulär erlaubte Eltern-Kind-Beziehung.
- **OK (≤4):** Intra-Ebenen-Verfeinerung `prozess` → `prozess` bis maximal `prozess_ebene = 4` (Default).
- **OK\*:** Shortcut-Beziehung für statische Built-in-Templates (`data.herkunft == "template"`, § 17.2) und Open-Source-Blueprint-Volltreffer (`data.blueprint_match == "volltreffer"`, § 18.12.1).
- **X:** Verbotene Beziehung (wird vom Backend-Validator abgewiesen).

---

### A.4 Pflicht-Objekte pro Projekt & Harmonisierte Beschlüsse

1. **Standard- & Novel-Projekte (`blueprint_match == "novel"`):** Müssen genau 1 `idee` sowie mindestens je 1 `konzept`, `entscheidungstabelle`, `datenmodell`, `modul`, `code` und `test` enthalten (`attribut`, `design` und `prozess` sind kontextabhängig optional).
2. **Template- & Blueprint-Volltreffer-Projekte (`herkunft == "template"` oder `blueprint_match == "volltreffer"`):** Dürfen als Foundation-Architecture-Shortcut die Ebene-2-Spezifikationen überspringen und direkt aus `idee` → `modul`/`design` → `code` (+ `attribut`) bestehen.
3. **Keine Sub-Ideen:** Bottom-Up-Abstraktion erzeugt unterhalb der Wurzel immer `konzept`-Knoten, niemals verschachtelte `idee`-Knoten.
4. **Kein `modul` unter `konzept`:** Zwischen fachlichem `konzept` und technischem `modul` steht regulär ein `design`, `prozess` oder `datenmodell`.
5. **Direkter Code unter `prozess`, `datenmodell`, `entscheidungstabelle`, `modul` und `test`:** Ist in allen fünf Fällen konsistent erlaubt und beginnt immer im Status `generiert`.