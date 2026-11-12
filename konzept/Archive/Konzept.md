# Konzept: KI-gestützte Anwendungsentwicklung mit grafischer Objekt-Hierarchie

**Status:** In Arbeit  
**Letzte Aktualisierung:** 25.09.2026  
**Autor:** Julian Dodenhoff + Hermes Agent

---

## 1. Vision

Im KI-Zeitalter verschiebt sich die professionelle Anwendungsentwicklung vom Schreiben von Code zum **Leiten und Verfeinern von Konzepten**. Statt in einem Texteditor Zeile für Zeile zu schreiben, arbeitet der Entwickler in einer grafischen Oberfläche mit **aufklappbaren Objekten**, die eine Idee Schritt für Schritt bis zum lauffähigen Quellcode verfeinern.

Die KI begleitet auf jeder Ebene: ein **Chat-Objekt pro Knoten** hilft, das jeweilige Objekt zu detaillieren, Lücken zu finden, Widersprüche aufzulösen und den nächsten Verfeinerungsschritt vorzuschlagen.

---

## 2. Grundprinzip

### 2.1 Hierarchische Objekt-Struktur

Ein Projekt ist ein **Baum von Objekten**. Jedes Objekt hat:

- **Typ** (Idee, Attribut, Design, Entscheidungstabelle, Prozess, Modul, Komponente, Test, Code, ...)
- **Abhängige Objekte** (Kind-Knoten, aufklappbar)
- **AI-Chat** (Konversation zur Verfeinerung dieses Objekts)
- **Status** (Entwurf, Verfeinert, Generiert, Verifiziert)
- **Querverweise** (Verlinkungen zu anderen Objekten im Baum)

### 2.2 Progressive Verfeinerung

```
Idee (Wurzel)
├── Attribute
├── AI-Chat (Ideen-Detaillierung)
├── High-Level Design
│   ├── Architektur-Entscheidungen
│   └── Modulstruktur
├── Prozesse
│   ├── Prozess A
│   │   ├── Entscheidungstabellen
│   │   └── Prozess-Schritte
│   └── Prozess B
├── Datenmodell
│   ├── Entitäten
│   └── Beziehungen
├── Entscheidungstabellen (zentrales Objekt)
│   ├── Tabelle 1: Kreditvergabe
│   │   ├── Bedingungen
│   │   ├── Aktionen
│   │   └── Regeln
│   └── Tabelle 2: ...
├── Module / Komponenten
│   ├── Modul A
│   │   ├── API-Design
│   │   ├── Komponenten
│   │   └── Code (generiert)
│   └── Modul B
├── Tests
│   ├── Testfälle (aus Entscheidungstabellen abgeleitet)
│   └── Test-Ergebnisse
└── Deployment
```

### 2.3 Verfeinerungs-Workflow

1. **Idee** → User beschreibt grob was die Anwendung tun soll
2. **AI-Chat** → KI hilft, Attribute und erste Struktur zu identifizieren
3. **High-Level Design** → KI schlägt Architektur vor, User modifiziert
4. **Prozesse** → Geschäftsprozesse werden identifiziert und modelliert
5. **Entscheidungstabellen** → Für jeden Prozess: Bedingungen, Aktionen, Regeln definieren
6. **Datenmodell** → Entitäten und Beziehungen aus Prozessen und Tabellen abgeleitet
7. **Module/Komponenten** → Architektur wird in Module zerlegt
8. **Code** → KI generiert Code aus den verfeinerten Objekten
9. **Tests** → Testfälle aus Entscheidungstabellen abgeleitet (jede Regel = ein Test)
10. **Deployment** → Infrastruktur-Konfiguration generiert

Jeder Schritt ist **iterativ** — man kann zurückgehen, Objekte ändern, und abhängige Objekte werden neu generiert.

---

## 3. Objekt-Typen

### 3.1 Idee (Wurzel-Objekt)
- **Beschreibung:** Freitext-Beschreibung der Anwendungsidee
- **Attribute:** Schlüsselwörter, Zielgruppe, Plattform
- **AI-Chat:** "Was genau soll die Anwendung tun? Wer nutzt sie? Welche Probleme löst sie?"
- **Verfeinerung zu:** Attribute, High-Level Design, Prozesse

### 3.2 Attribut
- **Beschreibung:** Eigenschaft oder Charakteristik der Idee
- **Typen:** Funktional, Nicht-funktional, Constraint, Qualitätsmerkmal
- **AI-Chat:** "Ist dieses Attribut messbar? Wie priorisieren wir es?"
- **Verfeinerung zu:** Konkrete Anforderungen

### 3.3 High-Level Design
- **Beschreibung:** Architektur-Übersicht
- **Inhalt:** Modulstruktur, Technologie-Stack, Datenfluss
- **AI-Chat:** "Welche Architektur-Pattern passen? Monolith vs. Microservices?"
- **Verfeinerung zu:** Module, Datenmodell, API-Design

### 3.4 Prozess
- **Beschreibung:** Geschäftsprozess oder Workflow
- **Inhalt:** Prozess-Schritte, Akteure, Eingaben/Ausgaben
- **AI-Chat:** "Welche Entscheidungspunkte gibt es? Welche Randbedingungen?"
- **Verfeinerung zu:** Entscheidungstabellen, Prozess-Schritte

### 3.5 Entscheidungstabelle (zentrales Objekt)
- **Beschreibung:** Tabellarische Darstellung von Bedingungs-Kombinationen und Aktionen
- **Struktur:**
  - **Bedingungen (Condition Stub):** Eingangsvariablen, die die Entscheidung beeinflussen
  - **Bedingungseinträge (Condition Entries):** Werte pro Regel (j/n, mehrwertig, don't-care)
  - **Aktionen (Action Stub):** Mögliche Ergebnisse/Operationen
  - **Aktionseinträge (Action Entries):** Welche Aktion pro Regel auszuführen ist
  - **Regeln:** Spalten — jeweils eine Wenn-Dann-Kombination
  - **Else-Regel:** Fängt nicht abgedeckte Kombinationen ab
- **Eigenschaften:**
  - Vollständigkeit (alle 2ⁿ Kombinationen bei n binären Bedingungen)
  - Konsistenz (keine widersprüchlichen Regeln)
  - Konsolidierung (don't-care-Zeichen → Redundanzreduktion)
  - Redundanzfreiheit
- **AI-Chat:** "Fehlen Bedingungen? Sind alle Kombinationen abgedeckt? Gibt es Widersprüche? Können Regeln konsolidiert werden?"
- **Verfeinerung zu:** Code (if-else/switch/Rule-Engine), Testfälle (1 Regel = 1 Test)
- **Warum zentral:**
  - Vollständigkeitsgarantie — kein vergessener Edge Case
  - Direkt in Code übersetzbar
  - Jede Regel = ein Testfall (automatische Testabdeckung)
  - KI-konsistenzprüfbar
  - Für Nicht-Techniker verständlich
  - Schrittweise verfeinerbar (grob → detailliert)

### 3.6 Datenmodell
- **Beschreibung:** Entitäten, Attribute, Beziehungen
- **AI-Chat:** "Welche Entitäten brauchen wir? Welche Normalform? Welche Beziehungstypen?"
- **Verfeinerung zu:** Schema-Migrationen, ORM-Modelle, API-Endpoints

### 3.7 Modul / Komponente
- **Beschreibung:** Implementierungs-Einheit
- **Inhalt:** API-Design, interne Struktur, Abhängigkeiten
- **AI-Chat:** "Wie soll die API aussehen? Welche Design-Pattern?"
- **Verfeinerung zu:** Code-Dateien

### 3.8 Code (generiert)
- **Beschreibung:** Aus den übergeordneten Objekten generierter Quellcode
- **Status:** Generiert → Verifiziert → Deployed
- **AI-Chat:** "Erkläre diesen Code. Was passiert bei Fehler X?"
- **Verfeinerung zu:** (keine — Blatt-Knoten)

### 3.9 Test
- **Beschreibung:** Testfall, abgeleitet aus Entscheidungstabellen
- **Zuordnung:** 1 Regel = 1 Testfall (automatisch)
- **AI-Chat:** "Welche Edge Cases fehlen? Sind die Testdaten repräsentativ?"
- **Verfeinerung zu:** Test-Code (generiert)

---

## 4. AI-Chat pro Objekt

Jedes Objekt im Baum hat einen **eigenen Chat-Verlauf**. Der Chat ist kontextbezogen:

- Der AI wird der **Objekt-Typ** und der **aktuelle Stand** des Objekts mitgegeben
- Die AI kennt die **übergeordneten Objekte** (Kontext aus dem Baum-Pfad)
- Die AI kennt die **abhängigen Objekte** (was bereits verfeinert wurde)
- Der Chat hilft, das Objekt zu **detaillieren, validieren und verfeinern**

### Beispiel-Interaktion (Entscheidungstabelle):
```
User: "Ich brauche eine Entscheidungstabelle für die Kreditvergabe."
AI: "Welche Bedingungen beeinflieren die Entscheidung?"
User: "Alter, Bonität, Einkommen."
AI: "Sollen alle binär sein oder gibt es Wertebereiche?"
User: "Alter binär (>18), Bonität dreistufig (gut/mittel/schlecht), Einkommen binär."
AI: "Das ergibt 2×3×2 = 12 Kombinationen. Soll ich alle generieren?"
User: "Ja."
AI: [generiert Tabelle mit 12 Regeln]
AI: "Ich habe Widersprüche gefunden: Regel 3 und 7 haben gleiche Bedingungen aber unterschiedliche Aktionen. Regel 5 ist redundant mit Regel 9. Konsolidiere ich?"
```

---

## 5. Technologie-Optionen

### 5.1 Frontend
- **tldraw SDK** — Infinite Canvas, React-basiert, AI-Agent-Integration, Visual Workflows, Branching Chat
- **Whiteboard (YC W26)** — Open Source, Canvas + Claude Code/Codex SDK, Semantic Diff
- **Eigenbau** — React + D3.js / react-flow / react-konva für Baum-Visualisierung

### 5.2 Backend
- **Objekt-Store:** JSON-Baum in SQLite/Postgres (ähnlich Hermes SessionDB)
- **AI-Integration:** LLM API (ollama-cloud, OpenAI, Anthropic) pro Objekt-Chat
- **Code-Generierung:** Aus verfeinerten Objekten → Prompt-Assembly → LLM → Code
- **Versionierung:** Git für generierten Code, objektbezogene Historie für den Baum

### 5.3 Code-Generierung
- Entscheidungstabelle → if-else/switch/Rule-Engine
- Datenmodell → ORM-Schema/Migrationen
- Prozess → State Machine / Workflow-Engine
- Modul → API-Routes + Service-Klassen
- Tests → Automatisch aus Entscheidungstabellen-Regeln

---

## 6. Verwandte Ansätze (Stand 2026)

| Ansatz | Nähe zum Konzept | Was übernommen werden kann |
|---|---|---|
| **Athena** (Apple Research, IUI 2026) | Hoch — Intermediate Representations + Chat | IR-Konzept: Storyboard, Data Model, GUI Skeletons als Objekt-Typen |
| **BonsAIDE** (ACM TOSEM, Aug 2026) | Mittel — Baum-Metapher mit Branching/Pruning | Branching: alternative Verfeinerungspfade, Pruning ungewollter Pfade |
| **Whiteboard** (YC W26) | Mittel — Canvas + Agent SDK | Canvas-Visualisierung, Agent-SDK, Semantic Diff, Decision Log |
| **tldraw Make Real** | Niedrig — Draw→Code für UI | Iterativer Loop: zeichnen→generieren→annotieren→neu generieren |
| **Vibe Kanban** (BloopAI, 28k ⭐) | Niedrig — Kanban für AI-Agenten | Orchestrierung mehrerer paralleler AI-Agenten |
| **Codex Discussion #9230** | Hoch als Vision, keine Implementation | Begründung warum eine höhere visuelle Ebene gebraucht wird |

### Was niemand hat (und wir bauen könnten)
- **Idee als Wurzel-Objekt** — alle bestehenden Tools starten bei Code oder UI, nicht bei der Idee
- **Aufklappbare Hierarchie** — kein Tool hat eine echte Baumstruktur mit aufklappbaren Knoten
- **Entscheidungstabellen als zentrales Bindeglied** — zwischen Design und Code
- **AI-Chat pro Objekt** — kontextbezogen, nicht ein globaler Chat
- **Progressive Verfeinerung Idee→Code** — durchgängig, nicht nur UI-Prototyping

---

## 7. Nächste Schritte

- [ ] Objekt-Typen final definieren (welche, welche Abhängigkeiten, welche Verfeinerungen)
- [ ] JSON-Schema für den Objekt-Baum spezifizieren
- [ ] Prototyp: tldraw-basierte Canvas mit Baum-Visualisierung
- [ ] AI-Chat-Integration pro Objekt (Prompt-Template pro Objekt-Typ)
- [ ] Code-Generierung aus Entscheidungstabellen (Proof of Concept)
- [ ] Beispiel-Projekt durchspielen: "Kreditvergabe-App" von Idee bis Code

---

## 8. Datenspeicherung

### Architektur: Hybrid (Flat-File primär, SQLite als abgeleiteter Index)

```
Ki-Entwicklung/
├── Konzept.md
├── .ki-dev/
│   └── index.db                     ← SQLite-Index (gitignored, aus Dateien regeneriert)
├── objekte/
│   ├── idee-001/
│   │   ├── objekt.json              ← Strukturierte Daten (Typ, Attribute, Status, Links)
│   │   ├── chat.jsonl               ← Chat-Historie (JSON Lines, append-only)
│   │   └── renderung.md             ← Mensch-lesbare Darstellung
│   └── ...
└── generiert/                       ← Aus Objekten generierter Code
    └── ...
```

### Design-Prinzipien

- **Git-nativ:** Alle primären Daten sind textbasiert (JSON, JSONL, Markdown) — diffbar, mergebar, menschenlesbar
- **SQLite als Index, nicht als Source of Truth:** Die DB wird aus den Flat-Files regeneriert. Wenn sie kaputt geht: neu aufbauen. Sie ist `.gitignored`
- **Chat-Historien als JSONL:** Append-only, jede Zeile = eine Nachricht. Zeilenweise diffbar, kein Merge-Konflikt bei gleichzeitigen Chats auf verschiedenen Objekten
- **Objekte als Verzeichnisse:** Jedes Objekt ist ein Ordner mit `objekt.json` (Maschine), `chat.jsonl` (KI-Konversation), `renderung.md` (Mensch)
- **Generierter Code separiert:** `generiert/` kann eigenes Git-Repo oder Submodule sein — die Objekt-Hierarchie und der generierte Code haben unterschiedliche Lifecycles

### SQLite-Index (abgeleitet)

Der Index liefert Performance-Features, die Flat-Files allein nicht bieten:
- **Beziehungs-Graph:** Parent-Child, Querverweise, Abhängigkeiten — querybar als Graph
- **FTS5-Volltextsuche:** Über alle Objekt-Beschreibungen und Chat-Historien
- **Status-Tracking:** Welche Objekte sind verfeinert, generiert, verifiziert?
- **Änderungserkennung:** File-Hashes um Inkonsistenz zwischen Index und Dateien zu erkennen → Re-Index

### objekt.json Schema (Beispiel)

```json
{
  "id": "entscheidungstabelle-001",
  "type": "entscheidungstabelle",
  "title": "Kreditvergabe",
  "status": "entwurf",
  "parent": "prozess-001",
  "children": ["regel-001", "regel-002", ...],
  "links": ["datenmodell-001#entitaet-kredit"],
  "created": "2026-09-25T22:00:00+02:00",
  "modified": "2026-09-25T22:30:00+02:00",
  "data": {
    "conditions": [...],
    "actions": [...],
    "rules": [...]
  }
}
```

### chat.jsonl Format (Beispiel)

```jsonl
{"ts": 1790325245, "role": "user", "text": "Ich brauche eine Entscheidungstabelle für die Kreditvergabe."}
{"ts": 1790325250, "role": "assistant", "text": "Welche Bedingungen beeinflussen die Entscheidung?"}
```

---

## 9. Technologie-Stack

### 9.1 Architektur: Python-Backend + React-Frontend (wie Hermes)

Analog zu Hermes Agent:
- **Backend:** Python (FastAPI/aiohttp) — Objekt-Verwaltung, AI-Chat-Orchestrierung, Code-Generierung, SQLite-Index
- **Frontend:** React + Vite — Canvas-UI, Chat-Panels, Markdown-Rendering
- **Kommunikation:** REST/WebSocket zwischen Frontend und Backend

### 9.2 Canvas: React Flow (`@xyflow/react`)

**Wahl:** React Flow als Canvas-Bibliothek, mit Migrationspfad zu `react-infinite-canvas` (API-kompatibel) falls Performance später zum Engpass wird.

**Gründe:**
- **Auto-Fit eingebaut:** `fitView()` (gesamten Baum im Viewport zentrieren), `setCenter()` (auf einzelnes Objekt fokussieren), `fitBounds()` (Bereich einpassen)
- **Pan & Zoom nativ:** Maus-Ziehen zum Verschieben, Scroll/Zoom zum Skalieren, Pinch-to-Zoom auf Touch
- **Custom Nodes = beliebiges React:** Chat-Panel, Markdown-Rendering, Entscheidungstabellen, Status-Badges — alles als React-Komponente innerhalb eines Knotens
- **Viewport-Culling:** Nur sichtbare Knoten werden ins DOM gemountet — bei aufklappbarer Hierarchie selten >100 gleichzeitig sichtbar
- **Dagre Auto-Layout:** Automatische Baum-Positionierung, keine manuellen Koordinaten
- **MiniMap, Controls, Background:** Eingebaute UI-Komponenten
- **TypeScript:** Vollständig typisiert
- **MIT-Lizenz**

**Performance-Grenze:** ~500 gleichzeitig sichtbare Nodes bei 60fps (DOM-basiert). Für aufklappbare Hierarchie-Bäume ausreichend — man klappt nie alles gleichzeitig auf.

**Migrationspfad:** `react-infinite-canvas` bietet API-kompatible OffscreenCanvas-Rendering (5000+ Nodes bei 60fps), falls nötig.

### 9.3 Frontend-Komponenten

| Komponente | Technologie | Zweck |
|---|---|---|
| Canvas (Baum-Visualisierung) | React Flow + Dagre | Pan/Zoom/Auto-Fit, Hierarchie-Baum |
| Custom Node | React-Komponente | Objekt-Box mit Titel, Typ, Status, aufklappbaren Children |
| Chat-Panel | React + Markdown-Renderer | AI-Chat pro Objekt, seitlich oder im Node |
| Entscheidungstabelle | React-Tabelle | Bedingungen/Aktionen/Regeln editierbar |
| Code-Preview | Monaco Editor / Shiki | Generierten Code anzeigen, Syntax-Highlighting |
| MiniMap | React Flow MiniMap | Übersicht über gesamten Baum |
| Status-Badges | React | Entworfen / Verfeinert / Generiert / Verifiziert |

### 9.4 Backend-Komponenten

| Komponente | Technologie | Zweck |
|---|---|---|
| API-Server | FastAPI oder aiohttp | REST-Endpoints für Objekt-CRUD, Chat, Code-Gen |
| Objekt-Manager | Python | Lädt/speichert Flat-Files, pflegt SQLite-Index |
| AI-Chat-Orchestrierung | Python + LLM API | Prompt-Templates pro Objekt-Typ, Chat-Historie aus JSONL |
| Code-Generator | Python + LLM API | Assembliert Prompt aus Objekt-Hierarchie → generiert Code |
| Index-Synchronisation | Python + SQLite | Re-Index bei Dateiänderungen, FTS5-Suche, Beziehungs-Graph |

---

## 10. KI-Transformationen und Propagation

### 10.1 Gerichtete Transformationen

Die KI arbeitet mit **gerichteten Transformationspfeilen** zwischen Hierarchie-Ebenen. Es gibt zwei Richtungen:

**Top-Down (Verfeinerung ↓):**
- Ein Objekt wird durch die KI in abhängige Objekte auf der nächsten Ebene zerlegt
- Beispiel: Idee → KI generiert High-Level Design; Design → KI generiert Prozesse; Entscheidungstabelle → KI generiert Code
- Der User klickt "Verfeinern ↓" auf einem Objekt → KI liest das Objekt + seinen Kontext (übergeordnete Objekte, Chat-Historie) → generiert Child-Objekte
- **Zwei Modi:** schrittweise (Default) oder vollständig (Express)

#### 10.1a Verfeinerungs-Modi

**Schrittweise (Default):**
- Klick "⬇ Verfeinern" → generiert nur die **nächste Ebene** (Kinder)
- Nach jedem Schritt: Varianten-Vergleich (Kartenstapel), Token-Schätzung, menschliche Entscheidung
- User entscheidet ob und welche Variante weiter verfeinert wird
- Vorteil: Volle Kontrolle, frühzeitiges Erkennen von Fehlabbiegungen, nur 4k Tokens pro Schritt
- Das ist der Standard-Workflow — so wie er heute funktioniert

**Vollständig (Express):**
- Klick "⬇⬇ Vollständig verfeinern" → generiert die **gesamte Hierarchie** bis zum Code in einem Aufruf
- Geht automatisch alle Ebenen durch: Idee → Konzept → Design → Modul → Code
- Nutzt das bestehende `verfeinere_objekt()` für jede Ebene mit Modell-Routing
- Ergebnis: Kompletter Baum mit allen Objekten und Traceability
- Vorteil: Schnell für erfahrene User oder einfache Objekte wo der Pfad klar ist
- Nachteil: Höhere Token-Kosten, Fehler breiten sich ohne Zwischen-Prüfung aus
- **Varianten:** Auch bei vollständiger Verfeinerung generiert die KI Varianten (Kartenstapel). Der User kann danach nicht-gewünschte Varianten löschen. Die automatische Rekursion verfeinert die `recommended` Variante weiter.
- **Rekursionstiefe:** Keine künstliche Grenze und keine feste Blatt-Typ-Liste. Die Rekursion stoppt organisch wenn die KI keine Kinder mehr generiert (leeres Ergebnis). Die KI entscheidet selbst wann die Hierarchie zu Ende ist — je nach Projekt-Typ kann das bei `code`, `modul`, `prozess` oder `entscheidungstabelle` sein. Bei fertigen Git-Projekten (importiert) gibt es nichts mehr zu verfeinern; bei KI-generierten Apps ist `code` das natürliche Ende; bei fachlicher Planung ohne Technik stoppt es früher.

**Wann was nutzen:**
| Szenario | Modus |
|---|---|
| Neues Projekt, unklarer Pfad | Schrittweise |
| Varianten sollen verglichen werden | Schrittweise |
| Einfaches Objekt, Pfad klar | Vollständig |
| Reverse Engineering: abstrahiert, jetzt neu verfeinern | Vollständig |
| Prototyp schnell aufbauen | Vollständig |
| Produktion Code, Qualität wichtig | Schrittweise |

Parallele zur Abstraktion: `abstrahieren` (Einzelschritt) ↔ `abstrahieren_vollstaendig` (komplett). Gleiches Muster für Verfeinerung: `verfeinern` (Einzelschritt) ↔ `verfeinern_vollstaendig` (komplett).

**Bottom-Up (Abstraktion ↑):**
- Bestehender Code oder ein Objekt wird durch die KI in übergeordnete Strukturen extrahiert
- Beispiel: Code mit if/else-Ketten → KI extrahiert Entscheidungstabelle; Module → KI extrahiert High-Level Design; Gesamtsystem → KI formuliert die zugrunde liegende Idee
- Der User klickt "Abstrahieren ↑" → KI analysiert untergeordnete Objekte → generiert übergeordnete Struktur

### 10.2 Bidirektionale Propagation

**Jede Änderung an einem Objekt wirkt sich nach oben und nach unten aus.** Die KI ist verantwortlich dafür, die Konsequenzen durch den gesamten Baum zu transportieren.

**Abwärts-Propagation (↓):**
- Änderung an einem übergeordneten Objekt → alle abhängigen untergeordneten Objekte werden markiert als "validierungsbedürftig"
- Die KI prüft jedes abhängige Objekt: ist es noch konsistent mit dem übergeordneten?
- Wenn nicht: KI schlägt Anpassung vor oder generiert neu (nur den betroffenen Teil)
- Beispiel: Entscheidungstabelle wird um eine Regel ergänzt → Code wird als "validierungsbedürftig" markiert → KI prüft Code → ergänzt den fehlenden else-Pfad → Testfälle werden automatisch erweitert

**Aufwärts-Propagation (↑):**
- Änderung an einem untergeordneten Objekt → übergeordnete Objekte werden markiert als "validierungsbedürftig"
- Die KI prüft: ist das übergeordnete Objekt noch korrekt gegeben der Änderung unten?
- Wenn nicht: KI schlägt Anpassung vor oder markiert Konflikt
- Beispiel: Code wird manuell geändert und enthält jetzt einen neuen Edge Case → KI extrahiert aktualisierte Entscheidungstabelle → vergleicht mit existierender Tabelle → markiert Abweichung

### 10.3 Widerspruchserkennung und -auflösung

Die KI muss in der Lage sein, **Widersprüche zwischen Ebenen** zu erkennen und aufzulösen.

**Widerspruchs-Typen:**

| Typ | Beispiel | Auflösung |
|---|---|---|
| **Fehlende Regel** | Entscheidungstabelle hat 8 Regeln, Code behandelt 9 Fälle (Else-Fall nicht in Tabelle) | KI schlägt vor: Tabelle um Regel ergänzen ODER Code um Else-Block erweitern |
| **Widersprüchliche Regel** | Tabelle sagt "Ablehnen", Code macht "Garant" bei gleicher Bedingungskombination | KI markiert Konflikt, User entscheidet welche Version korrekt ist |
| **Veraltete Struktur** | Design beschreibt 3 Module, Code hat 5 Module (zwei wurden nachträglich hinzugefügt) | KI schlägt vor: Design aktualisieren ODER Code refactoren |
| **Inkonsistente Attribute** | Idee sagt "muss offline funktionieren", generierter Code nutzt cloud-API | KI markiert Constraint-Verletzung, schlägt lokale API vor |

**Auflösungs-Workflow:**
1. KI erkennt Widerspruch bei Propagation oder Verifikation
2. KI markiert beide beteiligten Objekte mit Konflikt-Status
3. KI generiert einen **Konflikt-Bericht**: was widerspricht sich, wo, warum
4. KI schlägt 1–3 Auflösungsmöglichkeiten vor (jeweils mit Begründung)
5. User wählt eine Auflösung ODER entschließt selbst
6. KI propagiert die Auflösung in beide Richtungen

### 10.4 Verifikations-Loop

Die KI kann **zyklisch prüfen** ob der Baum konsistent ist — eine Schleife von oben nach unten und zurück:

```
Für jedes Objekt im Baum:
  1. Prüfe gegen übergeordnetes Objekt: konsistent?
  2. Prüfe gegen abhängige Objekte: vollständig?
  3. Wenn Abweichung gefunden:
     a. Markiere als Konflikt
     b. Schlage Auflösung vor
     c. Warte auf User-Entscheidung (oder auto-resolve wenn eindeutig)
  4. Nach Auflösung: re-propagate in beide Richtungen
```

Dieser Loop kann:
- **Manuell** gestartet werden (User klickt "Baum validieren")
- **Automatisch** nach jeder Änderung laufen (Live-Validierung)
- **Nach Code-Generierung** als Verifikationsschritt laufen

### 10.5 Mapping (Bestand abgleichen)

Wenn die KI ein neues Objekt generiert (Top-Down oder Bottom-Up), muss sie prüfen ob bereits ein **entsprechendes Objekt auf der Ziel-Ebene existiert**:

- **Match:** Generiertes Objekt entspricht existierendem → mergen, Chat-Historie kombinieren, Status synchronisieren
- **Widerspruch:** Generiertes Objekt widerspricht existierendem → Konflikt-Markierung, Auflösungs-Workflow
- **Neu:** Kein entsprechendes Objekt existiert → als neues Child/Parent einfügen

Beispiel: KI extrahiert Entscheidungstabelle aus importiertem Code → findet bereits manuell erstellte Tabelle "Kreditvergabe" → vergleicht regelweise → 4 identisch, 1 fehlt, 1 widersprüchlich → Konflikt-Bericht.

### 10.6 Synthese (mehrere Objekte zusammenfassen)

Die KI kann mehrere untergeordnete Objekte zu einem übergeordneten **synthetisieren**:

- 5 Module → 1 High-Level Design
- 3 Entscheidungstabellen → 1 übergeordnete Prozess-Beschreibung
- 10 Code-Dateien → 1 Modul-Objekt mit API-Übersicht

Dies ist die inverse Operation zur Verfeinerung — statt aufzuspalten wird zusammengefasst.

---

## 11. Attribute: Vererbung, Verschiebung, Transformation

### 11.1 Das Problem

Attribute existieren in der Realität auf mehreren Hierarchie-Ebenen in unterschiedlichen Ausprägungen. Beispiel:

```
Idee:    "schnell" (qualitativ)
Design:  "Antwortzeit < 200ms" (quantitativ, messbar)
Code:    "timeout=5s, pool=10, cache=Redis" (konkret, konfiguriert)
```

Das gleiche Konzept (Performance) existiert auf drei Ebenen unterschiedlich. Änderungen auf einer Ebene müssen auf den anderen Ebenen geprüft werden. Dafür gibt es drei Mechanismen.

### 11.2 Vererbung (Inheritance ↓)

Attribute werden von übergeordneten Objekten **nach unten vererbt**, analog zu CSS-Properties:

- Idee hat Attribut "muss offline funktionieren"
- Alle abhängigen Objekte (Design, Module, Code) **erben** dieses Attribut implizit
- Auf Code-Ebene bedeutet das: keine Cloud-API-Calls, lokale DB
- Die KI muss bei Generierung die geerbten Attribute **berücksichtigen**

**Regel:** Geerbte Attribute sind auf untergeordneten Objekten **sichtbar aber nicht editierbar** — man kann sie nur auf dem Objekt ändern wo sie definiert wurden. Änderung propagiert nach unten (wie in §10 beschrieben).

### 11.3 Verschiebung (Promotion/Demotion)

Attribute können zwischen Ebenen **verschoben** werden:

**Promotion (↑):** Ein Attribut auf einer niedrigen Ebene wird hochgezogen, weil es eigentlich eine übergeordnete Entscheidung ist.
- Beispiel: Im Code steht `timeout=5s` → User erkennt: das ist eigentlich eine Design-Entscheidung → promoviert es zum Design-Attribut "Query-Timeout: 5s"
- Danach ist es auf dem Code-Objekt nur noch geerbt, nicht eigenständig

**Demotion (↓):** Ein Attribut auf einer hohen Ebene wird runtergezogen, weil es zu spezifisch für diese Ebene ist.
- Beispiel: Idee hat "PostgreSQL 16" als Attribut → das ist eigentlich ein Implementierungsdetail → demote es zum Modul- oder Code-Objekt
- Auf der Idee-Ebene bleibt stattdessen "relationale Datenbank" als abstrakteres Attribut

**Was die KI dabei macht:**
- KI schlägt Promotion/Demotion vor wenn sie erkennt dass ein Attribut auf der falschen Ebene ist
- KI ersetzt das verschobene Attribut durch eine abstraktere (bei Demotion) oder konkretere (bei Promotion) Variante auf der Originalebene
- Links zwischen den Attributen bleiben erhalten — man kann zurückverfolgen

### 11.4 Transformation (Vertical Mapping)

Das ist der wichtigste Mechanismus: **das gleiche Attribut existiert auf mehreren Ebenen in unterschiedlichen Ausprägungen**, und die KI pflegt die Abbildung.

Die KI muss:
- Erkennen dass "schnell" → "Antwortzeit < 200ms" → "timeout=5s" **die gleiche Sache** sind
- Eine **Attribut-Kette** pflegen: Änderung auf einer Ebene → KI übersetzt in die anderen Ebenen
- Widersprüche erkennen: wenn auf Code-Ebene `timeout=60s` steht, verletzt das "Antwortzeit < 200ms" → verletzt das "schnell"?

### 11.5 Attribut-Modell im JSON

```json
{
  "id": "attribut-perf",
  "type": "attribut",
  "parent": "idee-001",
  "name": "Performance",
  "value": "schnell",
  "value_type": "qualitative",
  "inherited_by": ["design-001", "modul-001", "code-001"],
  "transformations": [
    {
      "target_objekt": "design-001",
      "target_attribut": "latency-sla",
      "expression": "Antwortzeit < 200ms",
      "value_type": "quantitative",
      "derivation": "KI: 'schnell' → messbar gemacht als 200ms SLA"
    },
    {
      "target_objekt": "code-001",
      "target_attribut": "timeout-config",
      "expression": "timeout=5s, pool=10, cache=Redis",
      "value_type": "config",
      "derivation": "KI: 200ms SLA → konkrete Config-Parameter abgeleitet"
    }
  ]
}
```

### 11.6 Die drei Mechanismen im Überblick

| Mechanismus | Richtung | Was passiert | Wer initiiert |
|---|---|---|---|
| **Vererbung** | ↓ automatisch | Attribut gilt für alle abhängigen Objekte, sichtbar aber nicht editierbar dort | System (implizit) |
| **Verschiebung** | ↑ oder ↓ | Attribut wird auf eine andere Ebene bewegt, Originalebene bekommt abstraktere/konkretere Variante | User oder KI-Vorschlag |
| **Transformation** | vertikal (Kette) | Gleiche Konzept existiert auf mehreren Ebenen in unterschiedlichen Ausprägungen, KI pflegt die Abbildung | KI (bei Generierung/Propagation) |

### 11.7 Praxis-Beispiel: Constraint Propagation

1. User definiert Attribut "schnell" auf Idee-Ebene
2. KI generiert Design → transformiert "schnell" zu "Antwortzeit < 200ms" → hinterlegt Transformation
3. KI generiert Code → transformiert "200ms" zu konkreten Config-Werten → hinterlegt Transformation
4. User ändert Code manuell: `timeout=60s`
5. Aufwärts-Propagation: KI prüft `timeout=60s` gegen Transformation → "200ms SLA potenziell verletzt" → markiert Design-Attribut als "validierungsbedürftig"
6. Weiter hoch: KI prüft "200ms verletzt?" gegen "schnell" → "schnell noch erfüllt? Grenzwertig" → markiert Idee-Attribut mit Warnung
7. User sieht: gelbe Warnung auf Idee ("Performance-Attribut potenziell verletzt durch Code-Änderung")

Dies ist **Constraint Propagation** — bekannt aus Constraint Satisfaction Problems, hier angewendet auf eine Hierarchie von Abstraktionsebenen mit KI als Übersetzer zwischen den Ebenen.

---

## 12. Navigation und UX

### 12.1 Hybrid-Modell: Baum + Detail-Panel

Die Navigation kombiniert einen **aufklappbaren Hierarchie-Baum** (links) mit einem **Detail-Panel** (rechts). Dies ist analog zu VS Code: Klick auf Datei öffnet den Inhalt, Klick auf Pfeil klappt den Ordner auf.

```
┌──────────────────────┬─────────────────────────────┐
│  Baum (links)         │  Detail-Panel (rechts)       │
│                       │                              │
│  ▼ Idee: Kredit-App   │  Idee: Kreditvergabe-App     │
│    ├ Attribut: schnell │  ┌────────────────────────┐ │
│    ├ ▼ Design          │  │ Attribute               │ │
│    │  ├ Modul: Auth    │  │ • schnell               │ │
│    │  └ Modul: Engine  │  │ • sicher                │ │
│    ├ ▼ Prozess         │  │ • offline               │ │
│    │  ├ ▼ Tabelle      │  └────────────────────────┘ │
│    │  │  ├ Regel 1-8   │  ┌────────────────────────┐ │
│    │  └ Schritt        │  │ AI-Chat                 │ │
│    └ ▼ Kapitel 1       │  │ User: Was fehlt noch?   │ │
│       ├ Szene: Login   │  │ AI: Die Fehlerbehandl.. │ │
│       └ Szene: Dash    │  │ ...                     │ │
│                       │  └────────────────────────┘ │
└──────────────────────┴─────────────────────────────┘
```

### 12.2 Interaktions-Modell

| Aktion | Effect |
|---|---|
| **Klick auf Objekt-Name** im Baum | Detail-Panel rechts zeigt Inhalt des Objekts (Attribute, Chat, Tabelle, Code) |
| **Klick auf ▶/▼** vor dem Objekt | Baum klappt auf/zu — zeigt/versteckt Children |
| **Auto-Fit** | Fokussiert den Baum auf den aufgeklappten Pfad — man sieht wo man ist |
| **Pan/Zoom** | Verschieben und Skalieren des Baumes (React Flow) |
| **Zwei Zweige aufklappen** | Möglich — für Seitenvergleich oder Konflikt-Vergleich |

### 12.3 Trennung von Struktur und Inhalt

- **Baum (links):** Zeigt Hierarchie und Struktur — Typ, Titel, Status-Badge, Aufklapp-Indikator. Kompakt, ein Zeile pro Objekt
- **Detail-Panel (rechts):** Zeigt Inhalt des ausgewählten Objekts — Attribute, AI-Chat, Entscheidungstabellen, Code-Preview, Transformations-Pfeile. Vollständige Bearbeitung hier

### 12.4 Warum nicht reine Tab-Liste (wie Videoproduktion)

Die bisherige Videoproduktion nutzt eine Master-Detail-Tabelle mit Tabs: Idee → Tab mit Kapiteln → Tab mit Szenen → Tab mit Sequenzen. Das ist gut für massenhafte Dateneingabe, aber:
- Man sieht nur eine Ebene gleichzeitig — man muss sich erinnern wo man in der Hierarchie ist
- Man verliert den Kontext (was ist oben, was ist unten)
- Kein simultaner Vergleich von zwei Zweigen
- "Tab im Tab im Tab" wird bei tieferen Hierarchien unübersichtlich

Das Hybrid-Modell löst das: der Baum zeigt immer die gesamte Hierarchie (aufklappbar), das Detail-Panel zeigt den Inhalt eines Objekts mit voller Bearbeitungstiefe.

### 12.5 Vergleich zum Datei-Explorer

Das Interaktionsmodell ist bewusst analog zu Datei-Explorern (VS Code, Finder, Explorer):

| Datei-Explorer | Unser Tool |
|---|---|
| Ordner aufklappen | Objekt aufklappen (Children anzeigen) |
| Datei anklicken | Objekt anklicken (Detail-Panel rechts) |
| Dateibaum | Objekt-Hierarchie |
| Dateiinhalt im Editor | Objekt-Inhalt im Detail-Panel |
| Suchfunktion | FTS5-Suche über alle Objekte |

Dies nutzt eine bekannte Interaktions-Metapher — User müssen nicht neu lernen wie man in einer Hierarchie navigiert.

---

## 13. Multi-User und Kollaboration

### 13.1 Live-Kollaboration via Yjs (CRDT)

Das System ist Multi-User: mehrere Entwickler können gleichzeitig am selben Projekt-Baum arbeiten.

**Technologie:** Yjs (CRDT-Engine) — der Standard für Live-Kollaboration 2026, genutzt von tldraw, Excalidraw, Google Docs-ähnliche Editoren.

**Features:**
- Änderungen werden automatisch konfliktfrei gemerged
- Live-Cursor: jeder sieht wo die anderen gerade arbeiten
- Jeder sieht live was der andere ändert (Objekte, Attribute, Chat-Nachrichten)
- Offline-Toleranz: User kann offline arbeiten, Änderungen werden bei Reconnect synchronisiert
- Serialisierbar nach JSON — passt zur Flat-File-Architektur

**Architektur:**
- Yjs-Dokument als in-Memory-Repräsentation des Baums
- Backend als Relay-Server (Yjs WebSocket Provider)
- Flat-Files als Persistenz (Yjs → JSON → Dateien)
- SQLite-Index wird aus den Flat-Files regeneriert

### 13.2 Gleichzeitige Bearbeitung

| Szenario | Verhalten |
|---|---|
| Zwei User bearbeiten **verschiedene** Objekte | Kein Konflikt — beide Änderungen gelten |
| Zwei User bearbeiten **dasselbe** Objekt | Yjs mergt atomar (Feldebene, nicht Objektebene) — kein Datenverlust |
| Ein User schreibt Chat, anderer ändert Attribut | Beide Änderungen koexistieren — Chat und Attribute sind unabhängige Felder |
| Zwei User generieren Code für dasselbe Modul | Konflikt-Markierung — User muss wählen welche Generierung behalten wird |

---

## 14. Versionsverwaltung

### 14.1 Zwei Ebenen

1. **Generierter Code** → eigenes Git-Repo oder Submodule — normale Code-Versionierung
2. **Der Baum selbst** → jede Änderung an jedem Objekt wird historisiert

### 14.2 Git auf Flat-Files (Grob-Versionierung)

Jeder Commit = Snapshot des gesamten Baums. `git diff` zeigt was sich geändert hat. Commits werden automatisch bei signifikanten Änderungen erstellt (z.B. nach Code-Generierung, nach Verifikation, nach manuellem Speichern).

### 14.3 Objekt-Historie (Fein-Versionierung)

Jedes Objekt hat eine Änderungshistorie, gespeichert als `historie.jsonl` im Objekt-Verzeichnis:

```jsonl
{"ts": 1790325245, "user": "julian", "action": "create", "field": "*", "old": null, "new": {...}}
{"ts": 1790325300, "user": "yvonne", "action": "update", "field": "status", "old": "entwurf", "new": "verfeinert"}
{"ts": 1790325400, "user": "ki", "action": "update", "field": "rules", "old": [...8 rules], "new": [...9 rules], "reason": "Else-Regel ergänzt nach Verifikation"}
{"ts": 1790325500, "user": "julian", "action": "branch", "field": "*", "old": null, "new": "variante-b", "reason": "Alternative mit 4 Bedingungen"}
```

**Features:**
- Pro Objekt sichtbar: wann erstellt, von wem geändert, was hat die KI automatisch gemacht
- KI-Änderungen sind markiert (`"user": "ki"`) mit Begründung (`"reason"`)
- Rollback zu beliebigem früheren Stand möglich
- Historie ist selbst eine JSONL-Datei — git-diffbar

### 14.4 Rollback

- **Objekt-Rollback:** Ein einzelnes Objekt auf einen früheren Stand zurücksetzen
- **Baum-Rollback:** Den gesamten Baum auf einen früheren Commit zurücksetzen (Git-Checkout der Flat-Files)
- **Selektives Rollback:** Nur bestimmte Änderungen rückgängig machen (z.B. nur KI-generierte Änderungen der letzten Stunde)

---

## 15. Verzweigung (Branching)

### 15.1 Optionale Alternativen

Objekte können **alternative Verfeinerungen** haben — mehrere Varianten desselben Objekts, die nebeneinander existieren, verglichen und ausgewählt werden.

```
Entscheidungstabelle: Kreditvergabe
├── Variante A (3 Bedingungen, 8 Regeln)  ← aktiv
│   └── Code-Variante A
├── Variante B (4 Bedingungen, 16 Regeln)
│   └── Code-Variante B
```

### 15.2 Workflow

1. User erstellt **Variante** eines Objekts (Kopie mit Status "alternative")
2. Beide Varianten können unabhängig verfeinert, generiert und getestet werden
3. Varianten können **verglichen** werden (Diff-Ansicht: welche Regeln unterscheiden sich, welcher Code ist besser)
4. User wählt eine Variante als **aktiv** — die andere wird **geprunt** (gelöscht) oder **archiviert** (für später)
5. Prunen entfernt den Zweig und alle abhängigen Objekte; Archivieren behält ihn als Referenz

### 15.3 Propagation bei Verzweigungen

- Nur die **aktive** Variante propagiert nach oben und unten
- Inaktive Varianten sind isoliert — Änderungen an ihnen lösen keine Propagation aus
- Bei Wechsel der aktiven Variante: KI re-propagiert die neue Variante durch den Baum

### 15.4 Vergleichsansicht

Die UI bietet eine **Side-by-Side-Diff-Ansicht** für Varianten:
- Entscheidungstabellen: regelweiser Vergleich (welche Regeln gleich, welche verschieden)
- Code: AST-basierter Diff (nur relevante Änderungen, wie Whiteboard's Semantic Diff)
- Attribute: tabellarischer Vergleich

---

## 16. Automatisiertes Testen

### 16.1 Test-Generierung aus Entscheidungstabellen

Jede Regel in einer Entscheidungstabelle = ein Testfall. Dies ist die primäre Testquelle:

- Tabelle hat 8 Regeln → 8 Testfälle automatisch generiert
- Else-Regel → 1 Testfall für den Default-Fall
- Testfall besteht aus: Bedingungswerte als Input, erwartete Aktionen als Expected Output
- Bei Änderung der Tabelle → Testfälle werden automatisch aktualisiert

### 16.2 Test-Generierung aus anderen Objekt-Typen

| Objekt-Typ | Test-Quelle | Was wird getestet |
|---|---|---|
| Entscheidungstabelle | Jede Regel = 1 Testfall | Business-Logik (Bedingungen → Aktionen) |
| Prozess | Jeder Prozess-Schritt = Integration-Test | Ablauf, Reihenfolge, Übergänge |
| Datenmodell | Entity-Constraints = Validation-Tests | Pflichtfelder, Typen, Beziehungen |
| Modul/API | Endpoint-Definition = API-Test | Request/Response, Status-Codes |
| Attribut (Constraint) | Constraint = Assertion-Test | "Antwortzeit < 200ms" → Performance-Test |

### 16.3 Test-Workflow

1. **Generierung:** KI generiert Test-Code aus den Objekten (automatisch nach Code-Generierung)
2. **Ausführung:** Tests laufen automatisch nach jeder Code-Änderung (Watch-Modus) oder manuell
3. **Ergebnis-Mapping:** Test-Ergebnisse werden auf Objekte gemappt:
   - Test für Regel 3 fehlgeschlagen → Entscheidungstabellen-Objekt zeigt roten Status
   - Performance-Test für "schnell" fehlgeschlagen → Attribut-Objekt zeigt Warnung
4. **Propagation:** Test-Fehler triggern Aufwärts-Propagation — übergeordnete Objekte werden validierungsbedürftig markiert

### 16.4 Test-Status im Baum

Jedes Objekt zeigt seinen Test-Status als Badge:

| Badge | Bedeutung |
|---|---|
| ✅ Grün | Alle zugehörigen Tests bestanden |
| ❌ Rot | Mindestens ein Test fehlgeschlagen |
| ⚠️ Gelb | Tests veraltet (Objekt geändert, Tests noch nicht aktualisiert) |
| ⬜ Grau | Keine Tests definiert für diesen Objekt-Typ |

### 16.5 CI/CD-Integration

- Generierter Code hat eigene Test-Suite (aus Objekten generiert)
- Tests können in CI/CD-Pipeline integriert werden (GitHub Actions, etc.)
- Test-Ergebnisse fließen zurück ins Tool → Status-Badges aktualisieren sich
- Deployment-Objekt definiert Infrastruktur und Pipeline-Konfiguration

### 16.6 Regression-Test-Template für generierte Backends

AVS-Learning (105+ Regression-Tests): Statt je Projekt Test-Infrastruktur neu
zu erfinden, stehen zwei generische Templates bereit, aus denen der
Code-Generator projektspezifische Test-Suiten instanziiert:

- `app/backend/tests/conftest_template.py` — Test-Isolation über eine
  **echte DB-Kopie**: die Produktions-SQLite wird session-scoped in ein
  Temp-Verzeichnis kopiert, danach werden `<PREFIX>_DB_PATH` und
  `<PREFIX>_DEV_MODE=true` gesetzt und alle Module, die DB-Pfade beim
  Import einfrieren, per `importlib.reload()` neu gebunden — erst dann
  startet der `TestClient`. Fixtures: `test_db_path` (Kopie), `app`/`client`
  (Env+Reload vor Import), `fresh_db` (Frischkopie je Schreib-Test),
  `sample_data` (Tabellen/Counts aus der kopierten DB als Testdaten).
- `app/backend/tests/test_endpoint_template.py` — generischer Test-Parcours
  pro CRUD-Endpoint: Liste/Get/Create/Update/Delete, 404 (unbekannte ID),
  422 (Validation), Filter nach Titelfeld, Pagination, Sortierung. Solange
  die Platzhalter (`ENDPOINT`, `BEISPIEL`, `TITELFELD`, `ID_FELD`, `LIST_KEY`)
  nicht vom Generator gesetzt sind, skippt die Datei selbst
  (`pytest.mark.skipif`) — sie kann gefahrlos im Repo liegen.

Generator-Instanziierung: nach der Code-Generierung schreibt der Generator
`tests/conftest.py` (ersetzt `APP_PREFIX`, `_SRC_DB`, `_USERS_FILE`,
`_MODULES`) und `tests/test_api.py` (ersetzt die Endpoint-Konstanten, je
Endpoint ein Testaufruf) aus den Templates ab. Die so erzeugten Tests
laufen im §16.3-Workflow (automatisch nach Code-Änderung) und speisen die
Status-Badges aus §16.4.

---

### 16.7 Soft-Delete statt Hard-Delete in generierten CRUD-Endpoints

AVS-Learning (`boolActive = 0` statt DELETE): generierte Endpoints löschen
Entitäten nie physisch — DELETE markiert den Datensatz nur inaktiv,
Listen filtern standardmäßig auf aktiv, mit `active_only=false` bleiben
gelöschte Sätze sichtbar (Revisionsprüfung, Archiv):

- **`boolActive`-Feld:** jede Entität mit Lösch-Operation bekommt
  automatisch ein `boolActive`-Feld — neue Schemas erzwingen
  `INTEGER 0/1`, bei Legacy-Migration deckt der Filter alle Speicherformen
  ab (`"True"`/1/-1, siehe `app/docs/db_antipatterns.md` AP-03).
- **Delete-Endpoint:** `UPDATE … SET boolActive = 0 WHERE pk = ?` statt
  `DELETE FROM`; 0 betroffene Zeilen → 404.
- **List-Endpoint:** Query-Parameter `active_only: bool = True`
  (Default = aktiv-Filter an).
- **Test-Vertrag (gehört in die §16.6-Suite):** gelöschter Satz → nicht
  in der Liste mit `active_only=true`, sichtbar mit `active_only=false`
  mit inaktivem Flag; zweiter DELETE desselben Satzes → 404.

Template: `app/backend/soft_delete_template.py` — SQL-Bausteine +
Boolean-Helfer, die der Generator in jeden generierten CRUD-Endpoint-
Satz übernimmt.

---

## 17. Templates

### 17.1 Zweck

Templates verhindern dass man bei jeder neuen Idee bei null startet. Sie bieten vorausgefüllte Strukturen, Best-Practice-Objekte und Architektur-Pattern, die als Startpunkt dienen und weiter modifiziert werden.

### 17.2 Template-Ebenen

**Objekt-Templates (einzelne Objekte):**
Ein vorausgefülltes Objekt — z.B. eine Standard-Entscheidungstabelle für CRUD-Berechtigung mit Rollen-Check, oder ein Design-Template für Microservices-Architektur.

**Baum-Templates (Teilbäume):**
Ein vorausgefüllter Teilbaum — z.B. "REST-API Modul" mit API-Design (GET/, GET/:id, POST, PUT/:id, DELETE/:id), Datenmodell (Entity mit Standardfeldern: id, created_at, updated_at), Entscheidungstabelle (CRUD-Berechtigung), Code (Controller + Service) und Tests (5 Standard-Tests).

**Projekt-Templates (komplette Start-Bäume):**
Ein kompletter Projekt-Baum als Startpunkt — z.B. "Standard Web-App" mit Idee (Attribute: sicher, responsiv, offline-tauglich), Design (3-Tier: React + FastAPI + PostgreSQL), Auth-Modul, CRUD-Entity-Modul und Deployment (Docker + CI/CD).

### 17.3 Template-Quellen

| Quelle | Beschreibung | Beispiel |
|---|---|---|
| **Built-in** | Mitgelieferte Standard-Templates | CRUD, Auth, REST-API, Microservices |
| **Community** | Geteilte Templates (Template-Hub, ähnlich npm/Docker Hub) | "E-Commerce Checkout", "Booking-System" |
| **Projekt-abgeleitet** | Abgeschlossene Projekte werden zu Templates | "Kredit-App" → Template für zukünftige Finanz-Apps |
| **KI-generiert** | KI schlägt Templates vor basierend auf der Idee | "Du beschreibst eine Booking-App → KI generiert Baum-Template aus ähnlichen existierenden Projekten" |
| **Open-Source-Analyse** | Bestehende Open-Source-Projekte werden analysiert und in Templates umgewandelt (Bottom-Up-Abstraktion §10.1) | Django-Shop analysieren → E-Commerce-Template generieren |

### 17.4 Template-Verwaltung

Templates sind ein eigenes Verzeichnis — ähnlich Skills bei Hermes:

```
Ki-Entwicklung/
├── Konzept.md
├── templates/
│   ├── objekte/
│   │   ├── et-crud-standard.json
│   │   ├── et-auth-rollen.json
│   │   ├── design-microservices.json
│   │   └── design-monolith.json
│   ├── baeume/
│   │   ├── rest-api-modul/
│   │   │   ├── template.json
│   │   │   └── objekte/
│   │   ├── web-app-auth/
│   │   └── crud-entity/
│   └── projekte/
│       ├── standard-web-app/
│       ├── microservices-starter/
│       └── cli-tool/
└── projekte/
    └── kredit-app/
```

### 17.5 Template-Anwendung

Wenn der User eine neue Idee startet:
1. KI analysiert die Idee
2. KI durchsucht Template-Repository nach passenden Templates
3. KI schlägt 1–3 Templates vor: "Das sieht aus wie eine Web-App mit Auth — soll ich das Standard-Web-App-Template laden?"
4. User wählt ein Template → Baum wird vorausgefüllt erstellt
5. Alle Objekte haben Status "Entwurf (aus Template)" — der User modifiziert sie weiter

### 17.6 Template-Variablen

Templates enthalten Platzhalter die beim Laden ersetzt werden:

```json
{
  "template": "rest-api-modul",
  "variables": {
    "{{name}}": "Name des Moduls/der Entity",
    "{{entity_fields}}": "Felder der Entity",
    "{{auth_required}}": "Soll Auth erforderlich sein?"
  }
}
```

Beim Laden fragt die KI: "Wie heißt die Entity? Welche Felder braucht sie?" → füllt die Variablen → generiert den Baum.

### 17.7 Template-Versionierung

Templates sind selbst versioniert:
- Template v1 hatte 6 CRUD-Regeln, v2 hat 8 (mit Soft-Delete)
- Projekte die mit v1 erstellt wurden bleiben unberührt
- Neue Projekte nutzen v2
- KI kann vorschlagen: "Dieses Projekt nutzt Template v1, v2 hat Verbesserungen — aktualisieren?"

### 17.8 Open-Source-Analyse als Template-Quelle

Bestehende Open-Source-Projekte können analysiert und in Templates umgewandelt werden — dies nutzt den Bottom-Up-Abstraktions-Pfeil (§10.1):

1. **Import:** Open-Source-Repo wird importiert (Code als Blatt-Knoten)
2. **Abstraktion:** KI extrahiert Architektur (→ Design-Objekt), Geschäftslogik (→ Entscheidungstabellen), Datenmodell (→ Entity-Objekte), Tests (→ Test-Objekte)
3. **Generalisierung:** KI abstrahiert projektspezifische Namen/details zu Template-Variablen (z.B. "Kredit" → "{{entity_name}}")
4. **Template-Erstellung:** Resultat wird als Baum- oder Projekt-Template gespeichert
5. **Verifikation:** KI prüft ob das generierte Template valide ist (Vollständigkeit, Konsistenz)

**Beispiel:** Ein Django-Shop auf GitHub wird importiert → KI extrahiert: Cart-Logik als Entscheidungstabelle, Product-Model als Entity, Checkout als Prozess → generalisiert zu "E-Commerce-Standard" Template → beim nächsten "Ich brauche einen Online-Shop" bekommt man das Template vorgeschlagen.

Dies schließt den Kreis: statt alles neu zu entwickeln, lernen wir von existierenden Projekten und machen deren Strukturen wiederverwendbar.

### 17.9 Implementierung (Prod)

Der §17-Mechanismus ist in Prod implementiert (`app/backend/templates.py`, Endpoints in `main.py`, `app/frontend/src/TemplateDialog.tsx`).

**Ablage.** Templates liegen als JSON-Dateien unter `templates/` im Repo-Root (neben `Konzept.md`), nicht im Build-Context `app/`. Der Container bekommt sie per Compose-Mount `./templates:/templates:ro`; `templates.templates_dir()` löst in dieser Reihenfolge auf: ENV `KI_TEMPLATES_DIR` → `<APP_DIR>/../templates` (= `/templates` im Container) → `<APP_DIR>/templates` (Fallback, falls je ins Image gebacken).

**Dateiformat** (ein Template = eine Datei `templates/<id>.json`):

```json
{
  "id": "rest-api-postgres",
  "name": "REST-API mit PostgreSQL",
  "version": 1,
  "beschreibung": "…",
  "typen": ["idee", "konzept"],
  "variablen": { "db_passwort": "…" },
  "objekte": [
    { "type": "modul", "title": "REST-API Modul ({{projekt}})", "beschreibung": "…",
      "data": { "sprache": "python" },
      "kinder": [ { "type": "code", "title": "main.py", "data": { "code": "…" } } ] }
  ]
}
```

`id` ist zugleich der Dateiname; der Wert wird strikt auf `^[a-z0-9][a-z0-9._-]{0,63}$` geprüft — sonst wäre `POST /api/templates/apply/../../…` ein Pfad-Ausbruch. `typen` dokumentiert, auf welchen Ideen-Typen das Template fachlich passt (Auswahl-Hilfe im UI, keine harte Sperre). `version` trägt die Versionierung aus §17.7.

**API.**

- `GET /api/templates` → `{templates: [{id, name, version, beschreibung, typen, anzahl_objekte}]}`. Nur die Kurzfassung; der Objekt-Baum bleibt serverseitig. Eine defekte Template-Datei wird übersprungen (mit Log-Sichtbarkeit über den fehlenden Eintrag), statt die ganze Liste unbrauchbar zu machen.
- `POST /api/templates/apply/{template_id}` mit Body `{objekt_id, variablen?}` → `{template, template_name, version, objekt, erzeugt[], anzahl_erzeugt, offene_variablen, modell}`. `objekt_id` ist das Ziel (typisch die Idee); die Objekte der obersten Template-Ebene werden dessen Kinder, deren `kinder` rekursiv darunter. Jedes erzeugte Objekt bekommt eine **neue ID** (`<typ>-<hash>`), Status `entwurf`, `data.herkunft = "template"` und `data.template = <id>` — damit ist später nachvollziehbar, aus welchem Template (welcher Version) ein Objekt stammt. `modell` ist immer `null`: Templates sind statisch, es läuft **kein LLM-Call** (Abgrenzung zu Verfeinerung/Blueprint).
- Fehlerfälle: unbekanntes oder pfad-ungültiges Template → 404, unbekanntes Ziel-Objekt → 404, strukturell defektes Template (unbekannter Objekt-Typ, fehlender Titel, Baum tiefer als 12) → 422.

**Platzhalter (§17.6), wie implementiert.** Ersetzt werden `{{name}}`-Tokens in Titel, Beschreibung und in allen Strings von `data` (rekursiv, auch in Listen und verschachtelten Objekten). Auflösung in dieser Priorität (später gewinnt): Built-ins `{{projekt}}` / `{{name}}` = Titel des Ziel-Objekts, `{{slug}}` = Slug daraus → Template-Defaults aus `variablen` → API-Overrides aus dem Request-Body. Ein nicht auflösbarer Platzhalter bleibt im Text stehen (bewusst: eine `docker-compose.yml` mit `{{db_passwort}}` bricht beim Deploy sichtbar, statt still ein falsches Passwort einzutragen) und die Liste der offenen Namen kommt als `offene_variablen` in der Antwort **und** als `data.variablen_offen` an jedem erzeugten Objekt mit. Das UI meldet sie im Erfolgs-Toast: „Template „…“ angewendet: 9 Objekte erstellt (offen: db_passwort)“.

**Frontend.** `TemplateDialog.tsx` lädt `GET /api/templates` und zeigt die Templates als Karten (Name, Version, Beschreibung, Objekt-Zahl, passende Typen). Der Einstieg sitzt im DetailPanel neben „Verfeinern“: der Button „🧩 Template wählen“ erscheint **nur**, wenn mindestens ein Template existiert (`templatesVorhanden`) — Projekte ohne Templates sehen keinen toten Knopf. Nach dem Anwenden lädt App den Baum, klappt den Pfad zur Idee auf und fokussiert das erste erzeugte Objekt — ohne dieses Aufklappen bliebe der Canvas unverändert, weil beim Projekt-Öffnen standardmäßig nichts aufgeklappt ist.

**Mitgelieferte Templates (Built-in, §17.3).** Vier Vorlagen, alle nach dem Docker Build Standard (§18.12.2) mit Healthcheck, benannten Volumes und json-file-Log-Rotation, plus `.env.example` und `attribut` mit den auszufüllenden Variablen:

| ID | Name | Objekte | Kern |
|---|---|---|---|
| `rest-api-postgres` | REST-API mit PostgreSQL | 9 | Modul (CRUD-Endpunkte) + `main.py` + `test_api.py`, Datenmodell + `schema.sql`, ET „CRUD-Berechtigung“, `docker-compose.yml`, `.env.example` |
| `static-website` | Static Website | 9 | Design (3 Schichten), Modul mit `index.html`/`styles.css`/`app.js`, `nginx.conf`, `docker-compose.yml`, `.env.example` |
| `n8n-workflow` | n8n Workflow | 4 | Modul, `docker-compose.yml`, `.env.example`, attribut |
| `wiki-cms` | Wiki/CMS | 4 | Modul (Wiki.js), `docker-compose.yml` (App + PostgreSQL), `.env.example`, attribut — vereinfachte, anpassbare Fassung des Blueprint-Volltreffers |

**Tests.** `app/backend/tests/test_templates.py`: 37 Fälle — Liste/Kurzfassung, Überspringen defekter Dateien, Pfad-Ausbruch-Abwehr, Kind-Baum-Aufbau (direkte Kinder vs. Rekursion), Platzhalter-Prioritäten, `variablen_offen`, Wiederholbarkeit (zwei getrennte Teilbäume), alle vier Fehlerpfade; zusätzlich für jedes ausgelieferte Template: Gültigkeit, anwendbares Compose als valides YAML mit `restart`/Log-Rotation, Healthcheck je Service und vollständige Verankerung unter der Idee.

---

## 18. Hermes-Integration: Kanban, Agentic Chat, Sidecar-Architektur

### 18.1 Motivation

Die aktuelle Entwicklung der App selbst (Features, Bugfixes) läuft über das Hermes-Kanban-Board mit Subagents. Dieser Workflow hat sich bewährt — er soll in die App selbst integriert werden, sodass Entwicklungsaufgaben direkt in der App sichtbar und steuerbar sind.

### 18.2 Architektur: Hermes als Sidecar

```
Docker Compose:
┌─────────────────────────────────────────────────┐
│  aistudio-prod (App)                           │
│  ├── Frontend (React)                           │
│  │   ├── Dashboard / Baum / Canvas / Detail     │
│  │   ├── Kanban-Board-View (NEU)                │
│  │   └── Agentic Chat (NEU — zeigt Aktionen)    │
│  ├── Backend (FastAPI)                          │
│  │   ├── REST API (Objekte, Links, Tokens)      │
│  │   ├── Kanban API (NEU — Tasks CRUD)          │
│  │   └── Agent Bridge (NEU — → Hermes)          │
│  └── Hermes Container (NEU, Sidecar)            │
│      ├── Agent mit Tools (API, Terminal, Code)  │
│      ├── Kanban Dispatcher → Subagents           │
│      └── A2A Peer (→ andere Hermes-Instanzen)   │
└─────────────────────────────────────────────────┘
```

Der Hermes-Container läuft in der gleichen Docker Compose als Sidecar. Der App-Backend kommuniziert mit Hermes via A2A (JSON-RPC über HTTP, §18.6). Hermes bekommt Zugriff auf die App-REST-API als Tool (Objekte lesen/schreiben, verfeinern, Code generieren).

**Discord-Integration:**
Der Sidecar-Hermes verbindet sich mit Discord und lauscht auf den Channel "Hermes Arbeit" (`1541837417080815786`). Er nutzt einen eigenen Bot-Token (`DISCORD_BOT_TOKEN_HERMESARBEIT`, Bot-ID `1541838547529638060`), der bereits in der Hermes `.env` hinterlegt (aktuell auskommentiert) ist. So ist der Sidecar direkt aus Discord ansprechbar — parallel zum App-internen Chat.

```
Discord "Hermes Arbeit" ←→ Hermes Sidecar ←→ App-Backend
     (Channel 1541837417080815786)    (A2A)        (REST)
```

**Profil/Workspace:**
Der Sidecar bekommt ein eigenes Hermes-Profil (analog Yvonne/Harald) mit:
- Eigenem `aistudio-prod` Skill (App-API-Zugriff, Objekt-Operationen, Verfeinerung)
- Eigener Memory (SQLite, holographic)
- LLM via ollama-cloud (gleicher API-Key, Modell wählbar — z.B. `kimi-k3` für Code-Aufgaben)

### 18.3 Chat-Hierarchie

Drei Ebenen von KI-Chat, mit zunehmendem Kontext-Umfang:

**Ebene 1: Objekt-Chat (im Detail-Panel)** — bereits vorhanden
- Kontext: genau dieses eine Objekt + direkte Kinder
- Aktionen: Verfeinern, Code generieren, Attribut ändern
- Kurz, fokussiert, eine Aktion

**Ebene 2: Projekt-Chat (beim Kanban-Board)** — neu
- Kontext: das gesamte Projekt (alle Objekte, alle Tasks, Token-Summen)
- Aktionen: Tasks erstellen, Objekte anlegen, Canvas navigieren, Zusammenhänge erklären
- Orchestrator-Rolle: delegiert an Subagents, überwacht Fortschritt
- Beispiele: "Welche Use Cases aus dem Konzept sind noch nicht im HLD abgedeckt?", "Erstelle ein Konzept für das Wiki"

**Ebene 3: Globaler Chat (im Dashboard)** — optional, später
- Kontext: alle Projekte
- Beispiele: "Vergleiche die Architektur von Projekt A und B"
- Meta-Ebene, übergreifende Entscheidungen

### 18.4 Kanban in der App

Das Kanban-Board ist eine neue View innerhalb eines Projekts (neben Baum/Canvas/Detail):

- **Spalten:** Todo → Ready → Running → Done
- **Tasks** können an Objekte geklinkt sein (`task.objekt_id`)
- Task-Erstellung: manuell oder durch den Projekt-Chat (KI-generiert)
- Task-Ausführung: Hermes-Subagents arbeiten die Tasks ab
- Status sichtbar in Echtzeit (WebSocket oder Polling)
- Tasks haben: Titel, Beschreibung, Status, verlinktes Objekt, Ergebnis-Summary

```
Projekt: Wiki
├── Baum | Canvas | Detail | Kanban ← neue View
│                          └── [Projekt-Chat] ← übergeordnet
```

### 18.5 Agentic Actions

Der Chat (Ebene 2+3) returns nicht nur Text, sondern **strukturierte Aktionen**, die das Frontend ausführt:

```json
{"aktion": "navigate", "node": "modul-123"}
{"aktion": "expand", "node": "design-456"}
{"aktion": "create_child", "parent": "idee-789", "type": "konzept", "title": "..."}
{"aktion": "create_task", "title": "Docker-Setup implementieren", "objekt_id": "modul-xyz"}
{"aktion": "highlight", "nodes": ["idee-1", "design-2"], "reason": "Diese Objekte sind noch nicht verfeinert"}
```

Das Frontend führt Aktionen aus und visualisiert sie live. Der User sieht: "KI erstellt 3 Kinder... navigiert zu Node X... startet Task Y".

### 18.5b Varianten-Interaktion im Canvas (Kartenstapel-Modell)

Alternative Varianten eines Objekts liegen wie ein Kartenstapel leicht versetzt übereinander. Es gibt immer genau eine Karte im Vordergrund — die "aktive" Variante.

**Visuelle Unterscheidung (keine Transparenz):**

| Position | Aussehen |
|---|---|
| Vordergrund (aktiv) | Normale Darstellung, volle Farbe, normaler z-index, NICHT durchsichtig |
| Hintergrund | Etwas kleiner (scale 0.96), leichter Schatten, grauer Border (1px solid #555), z-index tiefer — voll sichtbar, nicht transparent |

**Klick-Verhalten:**

| Klick auf | Aktion | View |
|---|---|---|
| Hintergrund-Variante | Variante rückt in den Vordergrund, bisherige rückt nach hinten | Canvas bleibt — keine Details |
| Vordergrund-Variante | Details öffnen (Detail-Panel) | Detail-Panel |

Der Wechsel passiert in zwei Schritten: Erst Klick bringt die Variante nach vorne (Canvas bleibt), dann ein zweiter Klick (oder ein `[Details →]` Button auf der aktiven Karte) öffnet die Details.

**State:**
- Pro Variantengruppe wird die aktive Variante gespeichert (`activeVariants: Record<groupKey, objektId>`)
- Initial: `recommended: true` Variante ist aktiv; falls keine recommended: erste Variante
- Variantengruppe = Geschwister-Objekte mit demselben Parent, bei denen mindestens eines `data.recommended: false` hat

**Positionierung:**
- Vordergrund: Original-Position (x, y), z-index normal
- Hintergrund: (x + 20, y - 15), scale(0.96), z-index 5, border 1px solid #555
- Beim Wechsel: neue aktive bekommt Original-Position, bisherige rückt auf versetzte Position

**Animation:**
- 200ms `transition: transform, z-index, border` — Karten "gleiten" beim Tausch

**Token-Anzeige:**
- `🪙 ~3k` Badge bleibt auf allen Varianten sichtbar (auch Hintergrund) — Kosten beim Vergleichen direkt sichtbar

### 18.6 A2A-Kommunikation

App-Backend ↔ Hermes via A2A 1.0 (JSON-RPC über HTTP):
- App schickt Task an Hermes: `{"method": "task/send", "params": {"goal": "Verfeinere Objekt X", "context": {...}}}`
- Hermes antwortet asynchron: Text + Aktionen
- Hermes kann App-API als Tool aufrufen (REST-Calls)
- Authentifizierung: Bearer Token (wie bestehende A2A-Peers)

### 18.7 Implementierungs-Reihenfolge

**Schritt 1: Kanban in der App** — Task-Board als neue View, Tasks an Objekte geklinkt. Backend-only (SQLite/Flat-Files), kein Hermes nötig. Projekt-Chat als vereinfachte Version (direkt zu ollama-cloud, noch ohne Hermes).

**Schritt 2: Hermes Sidecar** — Container in Docker Compose, A2A-Verbindung zum Backend. Per-Objekt-Chat und Projekt-Chat werden über Hermes geroutet. Hermes nutzt App-API als Tool.

**Schritt 3: Agentic Actions** — Chat returns strukturierte Aktionen, Frontend führt sie aus. Canvas-Steuerung, Objekt-Manipulation, Task-Erstellung aus dem Chat heraus. Subagent-Delegation für komplexe Aufgaben.

### 18.8 Modell-Routing je Aufgabe

Verschiedene LLM-Modelle für verschiedene Aufgaben statt ein Modell für alles:

| Aufgabe | Modell (Prod) | Modell (Test) | Warum |
|---|---|---|---|
| Projekt-Chat / Objekt-Chat | glm-5.2 | deepseek-v4.1-flash | Reasoner, gut auf Deutsch |
| Verfeinerung (idee, konzept) | glm-5.2 | deepseek-v4.1-flash | Kreativ, strategisch |
| Verfeinerung (design, modul, datenmodell) | kimi-k3 | kimi-k3 | Architektur, technisch |
| Code-Generierung | kimi-k3 | kimi-k3 | Beste Code-Qualität |

Konfiguration via ENV-Variablen (`KI_LLM_MODEL_CHAT`, `KI_LLM_MODEL_VERFEINERN`, `KI_LLM_MODEL_VERFEINERN_TECHNISCH`, `KI_LLM_MODEL_CODEGEN`), mit Fallback auf `KI_LLM_MODEL`.

### 18.9 Reverse Engineering: Bottom-Up-Abstraktion

Bisher: Top-Down — Idee → Konzept → HLD → Modul → Code (Verfeinerung nach unten).
Neu: Bottom-Up — Code → Datenmodell → Prozess → Design → Konzept → Idee (Abstraktion nach oben), gefolgt von Transformation mit neuen Alternativen.

#### 18.9.1 Workflow

```
Phase 1: Import
  MS Access .accdb / .mdb / ZIP mit Export-Dateien hochladen
  → code-Objekte als Blattknoten (VBA, SQL, Forms, Reports)
  → idee als Wurzel ("Reverse Engineering: Kreditvergabe-App")

Phase 2: Abstraktion (KI arbeitet von unten nach oben)
  code → datenmodell: Tabellen → Entitäten, Felder → Attribute, Beziehungen
  code → prozess: VBA-Logik → Use Cases, Forms → Workflows
  prozess + datenmodell → design: Architektur-Muster erkannt (CRUD, Master-Detail)
  design → konzept: Funktionale Anforderungen extrahiert
  konzept → idee: Kern-Idee formuliert
  (User wählt wie tief abstrahiert wird)

Phase 3: Transformation
  Am design: KI schlägt Technologie-Alternativen vor
    ★ Python + FastAPI + PostgreSQL (empfohlen)
    • Node.js + Express + MongoDB (Alternative)
    • C# + ASP.NET + SQL Server (Alternative)
  Am datenmodell: KI schlägt neue Schemas vor
    ★ PostgreSQL Schema (empfohlen)
    • MongoDB Collections (Alternative)
  Am prozess: KI schlägt neue Frontends vor
    ★ React Frontend (empfohlen)
    • Vue.js Frontend (Alternative)
  → Neue Alternativen nach unten verfeinern → neue Module → neuer Code
```

#### 18.9.2 MS Access Mapping

| Access-Element | → Objekt-Typ | Was die KI extrahiert |
|---|---|---|
| Tabellen (tblKredit, tblKunde) | `datenmodell` | Entitäten, Felder, Typen, Beziehungen |
| Queries (qryOffeneKredite) | `code` | SQL → abstrahiert zu `prozess` (Suche/Filter) |
| Forms (frmKreditEingabe) | `prozess` | UI-Workflow → Use Case |
| Reports (rptKreditUebersicht) | `prozess` | Ausgabe-Workflow |
| VBA-Module (modBerechnung) | `code` | Geschäftslogik → `prozess` oder `entscheidungstabelle` |
| Makros | `prozess` | Automatisierte Abläufe |

**Template: parametrischer Reports-Router** (`app/backend/routers/reports_template.py`)
Access-Reports → statt je Report eine statische Ausgabe wird EIN parametrischer
Endpoint generiert: `GET /api/reports` (Katalog), `GET /api/reports/{id}?format=pdf`
(PDF via reportlab, Lazy-Import), `?format=csv` (Semikolon, Excel-freundlich)
und `GET /api/reports/{id}/count` (Eintragsanzahl vorab als Vorschau).
Instanziierung beim Access-Import: Reports werden als `prozess`-Objekte
importiert (Tabelle oben); der Generator leitet aus jedem Report-`prozess`
einen Katalog-Eintrag `(id, label, dimension, varianten)` ab — die id bleibt
die Objekt-ID, damit die Traceability (`link: "ersetzt"`, §18.9.3) vom
generierten Code zum Report-`prozess` erhalten bleibt. Varianten sind
`list`/`short`/`detail`; der Generator füllt `REPORT_CATALOG`, `_build_query()`
(Dimension → WHERE-Klausel mit Filter-Parameter) und die Spaltenlisten aus
dem verknüpften `datenmodell`.

**Template: History-Tracking + History-Browser** (`app/backend/routers/history_template.py`, `history_browser_template.py`)
Jede Access-Tabelle mit Suffix `History` (z.B. `tblRequestHistory` →
`tblRequest`) definiert im erkannten Schema ein Paar (Quelltabelle,
PK-Spalte); der Generator leitet daraus die `HISTORY_MAP` ab und erzeugt
ein `history.py` plus einen `/api/history/*`-Browser-Router. Der Schreib-
mechanismus (`add_history_entry`) ersetzt das VBA-Pattern
`mdlUtilAddEntries2TableHistory`: append-only Einträge
(Wer/wann/Feld/alt/neu) je fachrelevanter Änderung. Der Browser bietet
`GET /api/history/summary` (Counts je Tabelle, Top-User, neueste Änderungen),
`GET /api/history/{entity}` (Browse mit Filtern: Entitäts-ID, Feld, Wer,
Zeitraum; paginiert) und `GET /api/history/{entity}/{id}` (Detail-History
einer Entität; 404 nur wenn die Quelle selbst fehlt). Die festen
History-Spalten `strField`/`strWho`/`dateModification` (+ Werte) folgen der
Access-Konvention; je Quelle wird ein Endpoint-Slug aus dem Objekttitel
abgeleitet ("AFo" → `afo`).

#### 18.9.3 Traceability

Jedes neue Objekt verweist auf das Original via Link-Typ `"ersetzt"`:

```
Neuer Code (Python: kredit_berechnung.py)
  ↑ link: "ersetzt"
Original Code (VBA: modBerechnung)
```

Zwecke:
- **Migration-Tracking:** Was ist schon migriert, was fehlt?
- **Regression-Tests:** Neuer Code muss dasselbe tun wie alter
- **Audit:** Nachweis dass alle Geschäftslogik übernommen wurde
- **Vergleichs-View:** Side-by-side Original vs. neu, mit Diff

#### 18.9.4 Technische Anforderungen

1. **Import-Endpoint:** `POST /api/import` — Datei-Upload (ZIP, .accdb, Verzeichnis)
2. **Abstraktions-Engine:** `POST /api/objekte/{id}/abstrahieren` — KI analysiert Kinder und erstellt Parent-Objekte (Gegenstück zu `verfeinern`)
3. **MS Access Preprocessor:** Python-Bibliothek die .accdb ausliest (Tabellen, Queries, Forms, VBA). Alternativ: manueller Export (CSV, .bas, .sql) als ZIP.
4. **Transformations-Prompt:** KI schlägt bei design/datenmodell/prozess Technologie-Alternativen vor
5. **Traceability-Links:** Neuer Link-Typ `"ersetzt"` zwischen Original und neuem Objekt
6. **Vergleichs-View:** Side-by-side: Original-Code vs. neuer Code, mit Diff

#### 18.9.5 Abstraktion vs. Verfeinerung

| | Verfeinerung (bestehend) | Abstraktion (neu) |
|---|---|---|
| Richtung | Top-Down (Parent → Kinder) | Bottom-Up (Kinder → Parent) |
| Endpoint | `POST /api/objekte/{id}/verfeinern` | `POST /api/objekte/{id}/abstrahieren` |
| KI-Aufgabe | Detail-Objekte generieren | Übergeordnetes Objekt aus Kindern ableiten |
| Typische Verwendung | Idee → Konzept → HLD → Code | Code → Datenmodell → Design → Konzept → Idee |
| Ergebnis | Kinder-Objekte | Parent-Objekt (eins pro Abstraktions-Schritt) |

#### 18.9.5b Vollständige Abstraktion

Die Einzelschritt-Abstraktion (`abstrahieren`) erstellt jeweils ein Parent-Objekt. Für Reverse Engineering ist aber ein **vollständiger Hierarchie-Aufbau** nötig: Eine importierte Codebasis soll automatisch bis zur Wurzel abstrahiert werden, mit allen Zwischenebenen.

**Neuer Endpoint:** `POST /api/objekte/{id}/abstrahieren_vollstaendig`

Geht die Hierarchie von unten nach oben durch und erstellt automatisch alle Ebenen:

```
code-Objekte (Blätter, aus Import)
    ↓ Abstraktion
datenmodell (Tabellen → Entitäten) + prozess (VBA → Use Cases)
    ↓ Abstraktion
design (technisch: erkannte Architektur)
    ↓ Abstraktion
konzept (fachlich: funktionale Anforderungen)
    ↓ Abstraktion
idee (Wurzel: "Kreditvergabe-App")
```

**Ergebnis-Garantie:** Eine vollständige Abstraktion endet immer mit:
- `idee` als Wurzel (Projekt)
- `konzept` als fachliches Design (was die Anwendung tut)
- `design` als technisches Design (wie sie gebaut ist)
- `datenmodell` und/oder `prozess` als Zwischenebene
- `code` als Blätter (Original-Import)

**Parent-Wechsel korrigiert:** Das abstrahierte Objekt wird Parent der Kinder (nicht Geschwister). Die Kinder werden an den neuen Parent umgehängt.

**Workflow:**
1. KI abstrahiert code → datenmodell (alle Tabellen-Schema-Objekte)
2. KI abstrahiert code → prozess ( alle VBA/Form-Logik-Objekte)
3. KI abstrahiert {datenmodell, prozess} → design
4. KI abstrahiert design → konzept
5. KI abstrahiert konzept → idee (oder nutzt bestehende Wurzel aus Import)
6. KI setzt `abstrahiert_von` Traceability auf jeder Ebene

Jeder Schritt nutzt das Modell-Routing (technisch → kimi-k3, fachlich → glm-5.2/deepseek).

#### 18.9.6 Allgemeingültigkeit

Reverse Engineering funktioniert nicht nur für MS Access sondern für beliebige Codebasen:
- **Java/Spring** → abstrahiert → neues Design mit Python/FastAPI
- **PHP/Laravel** → abstrahiert → neues Design mit Next.js
- **Cobol** → abstrahiert → neues Design mit beliebiger moderner Technologie
- **Excel-Makros** → abstrahiert → echte Web-App

Der Import-Preprocessor ist technologiespezifisch, aber die Abstraktions-Engine und Transformation sind generisch.

#### 18.9.7 VBA→Python-Migration fachlicher Logik

AVS-Learning: `mdlUtilConvertGainVersionName` (139 Zeilen VBA, Modul
mdlUtil) → `version_utils.py`. Nicht jede VBA-Prozedur ist Formular-Backend
(das §18.9.2-Subform-Muster greift nicht) — reine Geschäftslogik
(Format-Konversionen, Berechnungen, Validierungen) wird 1:1 nach Python
migriert, statt sie neu zu erfinden:

- **Identifizieren:** VBA-Function aus der COM-Extraktion (§18.9.1);
  Kandidaten sind Funktionen ohne Formular-Zugriff (kein `Me.`/Controls/
  `Screen`) — nur Parameter → Rückgabe.
- **Übersetzen:** Signatur per Typ-Map mappen (String→str, Long→int,
  Boolean→bool …); VBA-Quirks exakt abbilden — 1-basierte Indizes,
  `Like`-Muster, `Right(x, 1)`, True = -1 — statt sie zu "verbessern".
- **Test gegen Original-Output:** die VBA `Test()`-Funktion dokumentiert
  bekannte Ergebnisse (A12345 → A1.23.45, A10305 → A1.3.5) → als
  Testfälle im Migrationsobjekt fixieren und automatisiert gegen den
  Python-Ersatz laufen lassen.
- **Edge-Cases ergänzen:** ungültige Eingaben, leere Strings, Leading
  Zeros — häufigster Stolperstein ist das `Like "0[0-9]"`-Muster
  (genau EIN führendes Zero wird gestrippt, nicht alle).
- **Traceability:** Python-Objekt führt einen `ersetzt`-Link auf das
  VBA-Objekt (§18.9.3) inkl. Modul, Zeilenzahl und Testfall-Ausgang.

Template: `app/backend/vba_migration_template.py` — Signatur-Mapper,
Test-Runner gegen die dokumentierten Outputs, Traceability-Registry.

---

### 18.10 Code-Objekte: Quellcode-Speicherung

Code-Objekte speichern den Quellcode nicht im `data`-Feld der SQLite, sondern als Datei auf Disk. Das Objekt verweist auf die Datei.

**`data`-Felder bei Code-Objekten:**

| Feld | Typ | Beschreibung |
|---|---|---|
| `data.pfad` | string | Relativer Pfad zur Datei (z.B. `backend/main.py`, `frontend/src/App.tsx`) |
| `data.sprache` | string | Programmiersprache (z.B. `python`, `typescript`, `css`, `yaml`) — für Syntax-Highlighting |
| `data.code` | string? | Optional: Bei kurzen Snippets direkt im Objekt (statt Datei) |

**Frontend: Code-Viewer**

Bei `code`-Objekten zeigt der Daten-Tab keinen generischen JSON-Editor, sondern einen **Code-Viewer**:
- Lädt den Dateiinhalt über `GET /api/objekte/{id}/code`
- Zeigt den Code mit Syntax-Highlighting (basierend auf `data.sprache`)
- Bearbeitbar: Änderungen werden über `PUT /api/objekte/{id}/code` gespeichert
- Bei `data.code` (Snippet): zeigt den Code direkt aus dem Objekt

**Backend: Code-Endpoints**

- `GET /api/objekte/{id}/code` — Liefert den Dateiinhalt (liest `data.pfad` von Disk)
- `PUT /api/objekte/{id}/code` — Schreibt Dateiinhalt auf Disk (aktualisiert `data.pfad`)
- Bei `generiere_code_aus_tabelle()` und `generiere_code_allgemein()`: Setzt `data.pfad` und `data.sprache` nach Generierung

**Vorteile:**
- SQLite bleibt klein — große Dateien (App.tsx = 3.900 Zeilen) nicht in der DB
- Dateien sind direkt ausführbar (Docker-Container kann sie laden)
- Code-Generierung schreibt direkt auf Disk (bestehende `generierte_datei_schreiben()` Funktion)
- Syntax-Highlighting basierend auf `data.sprache`
- Code-Objekte ohne Datei (z.B. Konzept-Code, Snippets) nutzen `data.code` als Fallback

**Bestehende Code-Objekte:**

Wenn Code-Objekte manuell angelegt werden (wie beim KI-Entwicklungsprojekt), wird `data.pfad` und `data.sprache` gesetzt:
- `main.py` → `data.pfad: "backend/main.py"`, `data.sprache: "python"`
- `App.tsx` → `data.pfad: "frontend/src/App.tsx"`, `data.sprache: "typescript"`
- `styles.css` → `data.pfad: "frontend/src/styles.css"`, `data.sprache: "css"`
- `docker-compose.yml` → `data.pfad: "docker-compose.yml"`, `data.sprache: "yaml"`

---

#### 18.10.1 Legacy-Schema-Probleme: Erkennung und Upsert-Strategie

AVS-Learning: Access-Portierungen haben bizarre Primärschlüssel —
`tblCountry` hat `strAfoId` als alleinigen PK (nur ein Land pro AFo
möglich). Ein Import, der blind INSERT fährt, läuft auf Konflikten.
Der sequenzielle Datenbank-Import folgt deshalb einer Erkennungs- und
Workaround-Strategie (Template: `app/backend/legacy_schema_workaround.py`):

- **Erkennung:** einspaltiger PK, der nicht AutoNumber/Integer ist
  (Access-Präfix `str`/`mem`/`bool`/`date`/`txt` oder SQLite-Typ ≠
  `INTEGER`) → Legacy-PK-Verdacht. Komposite PKs sind legitim
  (Junction-Tabellen) und werden nicht markiert.
- **Strategie:** Upsert statt INSERT — Existenzcheck auf dem PK, dann
  `UPDATE`, sonst `INSERT`. Kein `INSERT OR REPLACE`: das löscht die
  bestehende Zeile (DELETE + INSERT in SQLite) und vergibt eine neue
  Rowid — Foreign Keys auf die alte Rowid brechen.
- **Warning im Import:** je betroffener Tabelle gibt der Importlauf
  `"Legacy PK detected — single-row tables may lose data"` aus, damit
  der Import bewusst entschieden wird und nicht still Daten überschreibt.
  Das Ziel-Datenmodell (§18.9.2) sollte solche PKs normalisieren — der
  Upsert ist Workaround für die Migration selbst, nicht fürs Ziel-Schema.

---

### 18.11 Drei-Ebenen-Modell (TOGAF-Architektur-Domains)

Um die Komplexität der KI-gestützten Generierung zu beherrschen, werden die 9 Objekt-Typen nicht als flache Liste, sondern analog zum **TOGAF (The Open Group Architecture Framework)** in drei Architektur-Ebenen (Domains) strukturiert.

Im Gegensatz zum OSI-Modell (welches strenge Schicht-Isolation und Kapselung erzwingt), ist das TOGAF-Modell ein **Dekompositions-Modell**. Es zerlegt eine Architektur von der geschäftlichen Anforderung bis zur technischen Implementierung. Übergänge und das Überspringen von Ebenen sind hierbei reguläre Architektur-Entscheidungen, keine Regelbrüche.

#### 18.11.1 Ebenen-Übersicht

Jede Ebene beantwortet eine spezifische Leitfrage für eine bestimmte Stakeholder-Gruppe und definiert eigene Building Blocks.

| Ebene | TOGAF Domain | Leitfrage | Stakeholder | Objekt-Typen |
|---|---|---|---|---|
| **3** | **Business Architecture** | *Was soll entstehen und warum?* | Product Owner, Management | `idee`, `konzept`, `design` |
| **2** | **Information Systems Architecture** | *Wie wird gesteuert und strukturiert?* | Architekten, Business Analysts | `prozess`, `entscheidungstabelle`, `modul`, `datenmodell` |
| **1** | **Technology Architecture** | *Wie sieht die konkrete Umsetzung aus?* | Entwickler, DevOps | `code`, `test`, `attribut` |

#### 18.11.2 Definition der Building Blocks (ABB vs. SBB)

TOGAF unterscheidet strikt zwischen Spezifikation und Implementierung. Diese Unterscheidung wird direkt auf die Objekt-Typen angewendet:

- **ABB (Architecture Building Block):** Beschreibt *was* benötigt wird und *wie* es logisch funktioniert (Spezifikation). ABBs sind technologie-agnostisch oder abstrakt.
  - *Zugehörige Typen:* `idee`, `konzept`, `design`, `prozess`, `entscheidungstabelle`, `modul`, `datenmodell` (Ebenen 3 und 2).
- **SBB (Solution Building Block):** Die konkrete, ausführbare oder messbare Implementierung eines ABBs.
  - *Zugehörige Typen:* `code`, `attribut` (Ebene 1).

Der Default Blueprint (§18.12) generiert SBBs direkt — bei bekannten Patterns werden ABBs übersprungen. Bei novel Projekten generiert man erst ABBs (Ebenen 3+2) dann SBBs (Ebene 1).

#### 18.11.3 Spezielle Architektur-Konzepte

- **Architecture View (`test`):** Der Typ `test` ist keine eigene Ebene, sondern fungiert im TOGAF-Sinne als *Architecture View* (Beobachtungsperspektive). Eine View betrachtet die Architektur ebenenübergreifend, um zu verifizieren, ob die SBBs (Code) die Anforderungen der ABBs (Prozesse/Regeln) erfüllen. `test` sitzt physisch auf Ebene 1, validiert aber den gesamten Pfad.
- **Governance Policy (`entscheidungstabelle`):** Entscheidungstabellen sind in Ebene 2 verortet. Sie sind nicht nur Datenobjekte, sondern *Governance Policies*. Sie definieren verbindliche Geschäfts- und Implementierungsregeln. Als solche sind sie vollwertige Knoten im Baum, die bei Änderung sofortige Auswirkungen (Propagation) auf die darunterliegenden SBBs haben.
- **Architecture Repository:** Projektübergreifende Metadaten (wie Build-Standards, maximale Rekursionstiefen) werden nicht als Kind-Objekte modelliert, sondern liegen als Attribute direkt auf dem Wurzel-Objekt (`idee`). Sie bilden das Architecture Repository des Projekts. Ein `attribut`-Objekt ist ein Building Block (Felddefinition), kein Metadaten-Container.

#### 18.11.4 Enterprise Continuum → Blueprint-Konzept

TOGAF definiert den **Enterprise Continuum** — ein Spektrum von generischen Lösungsmustern zu organisationsspeziflichen Lösungen. Dies mappt direkt auf den Default Blueprint:

| TOGAF Continuum | KI-Entwicklung | Blueprint-Match |
|---|---|---|
| Foundation Architecture (generische Patterns) | Open-Source-Check (Wiki.js, FastAPI, etc.) | Volltreffer |
| Common Systems Architecture (angepasste Patterns) | OSS-Lösung + Anpassungen | Teiltreffer |
| Organization-Specific Architecture (individuell) | Novel Projekte: volle Hierarchie | Novel |

Der Default Blueprint ist also kein Hack sondern entspricht TOGAFs Foundation Architecture — bewährte generische Patterns die man wiederverwendet. Novel-Projekte entsprechen Organization-Specific Architecture.

#### 18.11.5 Varianten als alternative Solution Patterns

Mehrere Kinder mit `recommended: true/false` = mehrere Pfade zum selben Ziel. Die Weiterverfeinerung folgt dem recommended-Pfad, Alternativen bleiben als Geschwister stehen (Kartenstapel-Modell). In TOGAF entspricht dies alternativen Solution Building Blocks für dasselbe ABB.

#### 18.11.6 Prinzipien der Ebenen-Navigation

1. **Inter-Ebenen-Verfeinerung ist endlich:** Ein Typ auf Ebene N verfeinert sich zu einem Typ auf Ebene N-1. Der längste vertikale Pfad umfasst maximal zwei Hops (3 → 2 → 1). Keine Rekursion über Ebenen-Grenzen möglich.
2. **Intra-Ebenen-Verfeinerung konvergiert deterministisch:** Innerhalb derselben Ebene darf detailliert werden (z.B. `prozess` → `prozess`, `konzept` → `design`). Dies wird durch harte Systemgrenzen terminiert (siehe §18.13 Tiefen-Begrenzung für Prozesse), um Endlosschleifen der KI zu verhindern. Notfall-Stopp bei 20 Ebenen als Sicherheitsnetz bleibt aktiv. Die vage Konvergenzregel ("KI muss weniger erzeugen") wird durch konkrete Tiefen-Begrenzungen ersetzt.
3. **Ebenen-Überspringung ist regulär:** Wenn die Information Systems Architecture (Ebene 2) trivial ist, kann direkt von Ebene 3 auf Ebene 1 gesprungen werden (z.B. `design` → `code`). Dies wird durch den Default Blueprint (§18.12) automatisiert. Im TOGAF-Modell ist das kein Sonderfall sondern ein normaler Architektur-Übergang.
4. **Abstrahierung (Bottom-Up) ist gerichtet:** Reverse Engineering erfolgt strikt von Ebene 1 aufwärts zu Ebene 2 oder 3. Maximum 2 Hops. In TOGAF entspricht dies dem Architecture Reversed Engineering — von der Implementierung zurück zur Geschäftsarchitektur.

#### 18.11.7 Vorteile gegenüber dem flachen 9-Typ-Modell

- **Terminierung wird lösbar** — `prozess→prozess` wird von "Architekturfehler" zu "Konvergenzfrage": intra-Ebenen-Schritte haben deterministische Tiefen-Begrenzungen, inter-Ebenen-Schritte sind per Definition endlich.
- **Klare Verantwortung pro Ebene** — Ebene 3 beantwortet *Was/Why* (Business), Ebene 2 *How* (Information Systems), Ebene 1 *Konkret* (Technology). Die KI weiß pro Ebene, welche Frage sie beantworten muss und für welchen Stakeholder.
- **ABB/SBB-Unterscheidung** — Objekte sind entweder Spezifikationen (ABB, Ebenen 3+2) oder Implementierungen (SBB, Ebene 1). Der Default Blueprint generiert SBBs direkt, novel Projekte generieren erst ABBs dann SBBs.
- **Interface-Verträge werden möglich** — Jede Ebene hat ein definiertes Interface nach unten: Ebene 3 liefert Anforderungen + Architektur, Ebene 2 liefert Steuerungslogik + Struktur, Ebene 1 liefert lauffähigen Code + Tests.
- **Chat-Kontext wird strukturierter** — Statt 9 Typen flach aufzulisten, kann der Projekt-Chat nach Ebenen gruppieren.
- **Weniger Typen-Unschärfe** — 9 Typen mit unscharfer Abgrenzung werden zu 3 Ebenen mit klarer Bedeutung. Innerhalb einer Ebene ist die Typwahl weniger fehleranfällig weil sie nicht den Abstraktionsgrad ändert.

#### 18.11.8 Auswirkung auf die Darstellung

Bei ~50 sichtbaren Objekten im Canvas ermöglicht das Ebenen-Modell eine **Swim-Lane-Darstellung** (drei horizontale Bahnen, eine pro Ebene). Objekte werden in ihrer Ebene platziert; vertikale Kanten sind Ebenen-Übergänge, horizontale Kanten sind intra-Ebenen-Detailierung. Zoom-Level können ebenen-spezifisch sein: weit raus = nur Ebene 3, mittel = 3+2, nah = alle.

Entscheidungstabellen bleiben als sichtbare Objekte in der mittleren Bahn (Ebene 2). Sie sind keine Kanten-Labels, sondern vollwertige Governance Policies.

---

---

### 18.11 REA Integration — Generisches Reverse Engineering

**Ziel:** Das KI-Projekt soll beliebige Ziele analysieren können — nicht nur Access-Datenbanken. REA (Reverse Engineer Anything) wird als MCP-Server im Hermes-Sidecar (`sidecar-prod`) integriert.

**Was ist REA?**
REA ist ein MCP-Server (npm: `rea-agents`) der Agenten Werkzeuge gibt um Software zu inspizieren:
- **Native Binaries** (exe, dll) via Ghidra/Hopper/IDA
- **JavaScript/Electron-Apps** (ASAR, Module, Imports, IPC)
- **Websites** (Page-Structure, Scripts, Network, Screenshots) — nur URL nötig!
- **.NET-Assemblies** (CIL, Metadata, Dependencies)
- **Netzwerk-Captures** (HAR, mitmproxy)
- **Firmware** (Binwalk/Unblob)
- **Packages/Resources** (File-Inventare, plists, Apple bundles)

**Integration in 3 Schritten:**

1. **REA im Sidecar-Container installieren**
   - `npm install -g rea-agents` im Dockerfile oder init-script
   - Node.js ist im Hermes-Image bereits vorhanden
   - `rea setup` im Container ausführen (registriert MCP-Server)
   - Für native Analysis: Ghidra installieren (optional, großer Download)
   - Für JavaScript/.NET/Website-Analysis: keine zusätzlichen Tools nötig

2. **MCP-Server in Hermes config registrieren**
   - In `/opt/data/config.yaml` des Sidecars:
     ```yaml
     mcp_servers:
       rea:
         command: npx
         args: ["-y", "rea-agents@latest", "mcp"]
     ```
   - Sidecar neustarten
   - Hermes lädt die REA-Tools automatisch als deferred tools

3. **Import-Handler erweitern — neue Datei-Typen**
   - Neben `.accdb/.mdb` (mdbtools) auch unterstützen:
     - `.exe`, `.dll` → REA native analysis
     - `.asar`, `.js` → REA JavaScript analysis
     - `.dll` (.NET), `.exe` (.NET) → REA .NET analysis
     - URL-Import (neu!) → REA website analysis
     - `.har` → REA network capture analysis
     - Quellcode-Verzeichnis → REA JavaScript/static analysis
   - Import-Flow: Datei/URL erfassen → REA-Analyse → Kind-Objekte wie bei §18.10

**Neue API-Endpoints:**
- `POST /api/import/url` — {url: "https://example.com"} → Sidecar ruft REA `analyze-website` auf
- `POST /api/import/quellcode` — {pfad: "/path/to/natural/source"} → Sidecar analysiert mit REA

**Voraussetzungen:**
- Node.js + npm im Sidecar (vorhanden ✅)
- REA MCP-Server (`npx rea-agents@latest mcp`)
- Für native Analysis: Ghidra (optional, später)
- Für Website-Analysis: Chrome/Chromium im Container (prüfen)

**Test-Repo:** `C:/Data/privat/AI/projekte/Ki-Entwicklung-test/app/`
- Test-first mit kimi-k3
- REA im Test-Container installieren
- MCP-Server registrieren
- Test: `npx rea-agents@latest analyze-javascript-application /path --json`
- Test: URL-Import mit einer einfachen Website
- `pytest tests/test_rea_import.py` — neue Tests
- Docker rebuild + Live-Test auf :8081

**Nach Implementierung:**
- Sync nach Prod
- Live-Test:
  1. AVS.accdb (bekannt, mdbtools)
  2. Eine URL (z.B. http://localhost:8080 — eigenes KI-Projekt analysieren)
  3. Natural-Quellcode-Verzeichnis

**WICHTIG:**
- Test-first Workflow
- Modell: kimi-k3, Provider: ollama-cloud
- REA läuft als MCP-Server im Sidecar, nicht im App-Container
- Der App-Container sendet A2A-Nachrichten an den Sidecar, der Sidecar nutzt REA-Tools
- Ghidra ist optional — JS/.NET/Website-Analysis funktioniert ohne

### 18.12 Default Blueprint & Docker Build Standard

Das System nutzt das TOGAF-Konzept des **Enterprise Continuums** (von generischen Foundation-Architekturen bis zu organisationsspezifischen Architekturen), um Über-Zerlegung bei Standardproblemen zu vermeiden.

Statt einer statischen Bibliothek nutzt das System einen dynamischen **Default Blueprint**, der bei jeder Verfeinerung der Wurzel (`idee`) als Meta-Strategie greift. Die KI kennt die Open-Source-Welt dynamisch — sie muss nicht vordefiniert wissen, dass Wiki.js, BookStack oder Outline existieren. Sie prüft zur Laufzeit.

#### 18.12.1 Der Open-Source-Check (Blueprint-Routing)

Wird eine `idee` verfeinert, prüft die KI zunächst, ob das Problem durch existierende Foundation-Architekturen (Open-Source-Lösungen) gelöst werden kann. Das LLM liefert im JSON-Response das Feld `data.blueprint_match`.

- **Volltreffer (Foundation Architecture):**
  - *Szenario:* "Erstelle ein Wiki für das Team."
  - *Aktion:* KI wählt eine OSS-Lösung (z.B. Wiki.js), überspringt Ebene 2 komplett und generiert direkt die SBBs (Ebene 1: `docker-compose.yml`, `.env.example`). 2-3 Traceability-Objekte, lauffähig in 5 Minuten. Keine Konzepte, keine Prozesse, keine Entscheidungstabellen.
- **Teiltreffer (Common Systems Architecture):**
  - *Szenario:* "Ein Wiki, das an unser proprietäres CRM angebunden ist."
  - *Aktion:* KI nutzt die OSS-Lösung als Basis (`design`), generiert aber spezifische `module` und `code` für die Integration. Ebene 3 wird durchlaufen (welche OSS-Lösung, welche Anpassungen), Ebene 2 entfällt weitgehend.
- **Novel (Organization-Specific Architecture):**
  - *Szenario:* "Eine neuartige KI-gestützte Anwendungsentwicklung."
  - *Aktion:* Volle Hierarchie-Generierung durch alle drei Ebenen.

Die Entscheidung wird vom LLM in der Verfeinerungs-Antwort als `data.blueprint_match` (volltreffer / teiltreffer / novel) zurückgegeben und im Objekt gespeichert. Der Nutzer kann sie im Chat korrigieren.

**Kurzschluss-Logik:** Der Default Blueprint ist ein Kurzschluss vor der Verfeinerung. Die bestehende `verfeinern` / `verfeinern_vollstaendig`-Logik bleibt erhalten für novel-Probleme und Teiltreffer:

```
verfeinere_objekt(oid):
    1. Default Blueprint prüfen (Open-Source-Check)
       → Volltreffer: nach Docker Build Standard generieren, Traceability-Objekte, return
       → Teiltreffer: OSS-Lösung als Basis in den Prompt einbauen, normal verfeinern
       → Novel: normal verfeinern (wie bisher)
    2. [nur bei Teiltreffer oder Novel] bestehende Logik
```

#### 18.12.2 Der Docker Build Standard

Generiert die KI ausführbare SBBs (Code/Infrastruktur), unterliegt sie einem strikten, systemweiten **Docker Build Standard**. Dieser Standard stellt sicher, dass generierte Applikationen sofort lauffähig, sicher und wartbar sind.

**Konventionen des Standards:**

1. **docker-compose.yml Struktur:**
   - Service-Naming nach `<app>-<rolle>` (z.B. `wiki-app`, `wiki-db`).
   - Eigenes Docker-Netzwerk pro Projekt (`<projekt>-net`).
   - Volume-Naming: `<projekt>_<rolle>_data` (z.B. `wiki_db_data`).
   - Feste Image-Tags (kein `latest`).
   - Restart-Policy: `unless-stopped` als Default.
   - `depends_on` mit `condition: service_healthy`.

2. **Healthchecks:**
   - Jeder Service erfordert einen `healthcheck`-Block.
   - App: HTTP-Check auf `/health` oder `/` (Interval 30s, Timeout 10s, Retries 3).
   - DB: `pg_isready` oder Äquivalent.
   - Start-period: 30s für Cold-Start.

3. **.env-Template:**
   - Generierung einer `.env.example` (commitbar), `.env` ist gitignored.
   - Variablen-Naming: `<SERVICE>_<PARAM>` (z.B. `DB_PASSWORD`, `WIKI_DOMAIN`).
   - Sensible Daten mit `# @secret` markiert.
   - Defaults für nicht-sensitive Variablen direkt in docker-compose.yml.

4. **Reverse Proxy (optional, empfohlen für öffentliche Deployments):**
   - Ein Reverse Proxy (Traefik oder Caddy) nimmt alle Anfragen auf Port 80/443 entgegen und leitet sie nach Domain an die internen Services weiter. Vorteile: automatisches HTTPS (Let's Encrypt), nur ein offener Port, Domain-basiertes Routing.
   - Zwei Modi:
     - **Lokal/Dev:** Services mit `ports:` direkt erreichbar (z.B. `localhost:3000`).
     - **Produktion:** Services ohne `ports:`, stattdessen Traefik-Labels für Domain-Routing.

   ```yaml
   # Produktion mit Traefik (Service nicht direkt erreichbar)
   services:
     wiki-app:
       image: requarks/wiki:2.5
       networks: [wiki-net, proxy-net]
       # KEIN ports: — nur über Reverse Proxy erreichbar
       labels:
         - "traefik.enable=true"
         - "traefik.http.routers.wiki.rule=Host(`wiki.example.com`)"
         - "traefik.http.routers.wiki.tls=true"
         - "traefik.http.routers.wiki.tls.certresolver=letsencrypt"
         - "traefik.http.services.wiki.loadbalancer.server.port=3000"
       environment:
         WIKI_DOMAIN: ${WIKI_DOMAIN}
   ```

   ```yaml
   # Lokal/Dev (direkt erreichbar, kein Reverse Proxy)
   services:
     wiki-app:
       image: requarks/wiki:2.5
       networks: [wiki-net]
       ports:
         - "3000:3000"
       environment:
         WIKI_DOMAIN: localhost:3000
   ```

5. **Backup-Strategie:**
   - Benannte Volumes für alle zustandsbehafteten Daten (`<projekt>_<rolle>_data`).
   - Backup-Volume: `<projekt>_backup` (read-only mount für Backup-Skripte).
   - Optional: Cron-Job-Service für automatisierte Backups.

6. **Logging:**
   - JSON-File-Driver mit Rotation: `max-size: 10m, max-file: 3`.
   - Keine unlimitierten Logs.

**Konfiguration (Architecture Repository):**

Der Build Standard wird im Wurzel-Objekt (`idee`) unter `data.build_standard` gespeichert und kann vom Nutzer im Canvas angepasst werden:

```json
"build_standard": {
  "reverse_proxy": "traefik",
  "healthcheck": "enabled",
  "backup": "enabled",
  "log_rotation": "enabled",
  "network_mode": "bridge"
}
```

Diese Konfiguration ist ein Architecture Repository-Metadatum, kein `attribut`-Kind-Objekt (siehe §18.11.3).

#### 18.12.3 Lösung der Edge Cases (Praktische Umsetzung)

- **Variablen-Erfassung:** Bevor die KI bei einem "Volltreffer" den Code final generiert, erzeugt sie ein `attribut`-Objekt, das die benötigten Umgebungsvariablen (Domain, Passwörter) auflistet. Der Nutzer füllt diese im UI aus, erst dann wird die `docker-compose.yml` generiert.
- **Multi-Service-Projekte:** Die KI ist angewiesen, zusammenhängende Services (z.B. App + DB + Redis) in *einer* kohärenten `docker-compose.yml` (als ein `code`-Objekt) zu generieren, um Netzwerk-Komplexität zu minimieren.
- **Aktualität von OSS:** Die KI nutzt ihr Trainingswissen. Der Nutzer kann im Chat-Prompt explizit Versionen erzwingen (z.B. "Nutze PostgreSQL 16"). Eine optionale Web-Suche für aktuellen Versions-Check ist als Erweiterung vorgesehen.
- **OSS-Check-Granularität:** Die Entscheidung Volltreffer vs. Teiltreffer erfolgt durch LLM-Urteil basierend auf Idee + OSS-Wissen. Bei Unsicherheit tendiert das System zu Teiltreffer (sicherer).
- **Build-Standard-Override:** Der Build Standard kann pro-Projekt angepasst werden (`data.build_standard` auf Wurzel). Pro-Objekt-Override ist nicht vorgesehen.

#### 18.12.4 Verhältnis zu Hermes Skills

Die Architektur ist direkt analog:

| Hermes | KI-Entwicklung |
|---|---|
| Skill | Default Blueprint (Open-Source-Check) |
| Skill-Verzeichnis | Build Standard (Konfiguration auf Wurzel) |
| `skill_view(name)` | Blueprint-Match bei Verfeinerung |
| Skill-Inhalt (SKILL.md) | Docker Build Standard (Konventionen) |
| Skill-Variablen | `data.build_standard` (reverse_proxy, healthcheck, etc.) |
| Novel task ohne Skill | Novel problem → volle Hierarchie |

Der Unterschied: Der Default Blueprint generiert ausführbare Artefakte (docker-compose.yml, .env, config), Skills generieren Anweisungen für einen Agenten. Der Build Standard ist ein Build-Standard für das System selbst — analog zu wie Hermes Skills Build-Standards für wiederkehrende Agenten-Aufgaben sind.

---

### 18.13 Prozess-Hierarchie mit Tiefen-Begrenzung

Die Verfeinerung von `prozess` zu `prozess` (Intra-Ebenen-Verfeinerung auf Ebene 2) ist fachlich notwendig, um Geschäftsprozesse zu strukturieren. Um jedoch eine Endlos-Rekursion der KI in triviale Code-Logiken zu verhindern, wird eine harte Systemgrenze eingeführt: **Das Mensch-zu-Maschine Hand-over**.

#### 18.13.1 Das Hand-over Prinzip

Ein `prozess` definiert Arbeitsschritte, die theoretisch von einem Menschen (Sachbearbeiter) ausgeführt werden könnten. Sobald ein Schritt nur noch maschinell ausführbar ist (z.B. "SQL-Query ausführen", "API-Token validieren"), **muss** die Architektur auf Ebene 1 (SBBs) oder zu spezifischen ABBs (`modul`, `entscheidungstabelle`) wechseln.

| Ausgeführt von | Objekt-Typ | Beispiel |
|---|---|---|
| Abteilung / Team | `prozess` | Order2Cash |
| Sachbearbeiter | `prozess` | Bonität prüfen |
| Software-Modul | `modul` / `code` | CRM-Connector, API-Call |
| Code-Zeile | `code` | SQL-Query, Berechnung |

#### 18.13.2 ERP-Beispiel: Natürliche Prozess-Hierarchie

**Ebene 1 — Geschäftsprozess-Landschaft:** Order2Cash, Procure2Pay, Plan2Produce, Record2Report

**Ebene 2 — Hauptprozesse:** Order2Cash → Angebotserstellung, Auftragsannahme, Auftragsabwicklung, Rechnungsstellung, Zahlungseingang, Mahnwesen

**Ebene 3 — Teilprozesse:** Auftragsannahme → Kundenstamm prüfen, Bonität prüfen, Lieferfähigkeit prüfen, Preis/Konditionen validieren, Auftragsbestätigung senden

**Ebene 4 — Arbeitsschritte (letzter manueller Level):** Bonität prüfen → Kundenklassifikation abrufen, Kreditlimit prüfen, Zahlungshistorie analysieren, Entscheidung: freigeben/ablehnen/prüfen

**Ebene 5 — Übergang zu Implementierung (NICHT mehr prozess):**
```
Kreditlimit prüfen
├── entscheidungstabelle: Freigabe-Regeln (Kundenklasse × Auftragswert → Entscheidung)
├── modul: CRM-Connector (Kundenstamm-Abfrage)
│   └── code: api_client.py
└── modul: Berechnungs-Engine (Limit-Berechnung)
    └── code: limit_calculator.py
```

Der Prozess auf Ebene 4 verfeinert sich nicht in weitere Prozesse, sondern in **Module, Code und Entscheidungstabellen** die ihn implementieren. Die Entscheidungstabelle kapselt die Geschäftsregel (Wann freigeben? Wann ablehnen?).

#### 18.13.3 Deterministische Tiefen-Begrenzung

Das System erzwingt das Hand-over durch einen Zähler:

1. **`data.prozess_ebene`:** Jedes Prozess-Objekt erhält dieses Metadatum. Die Wurzel-Prozesse starten bei 1. Kinder erben `parent.ebene + 1`.
2. **Maximales Limit:** Standardmäßig ist die Tiefe auf **4 Ebenen** begrenzt (analog zu gängigen ERP-Strukturen: Landschaft → Hauptprozess → Teilprozess → Arbeitsschritt). SAP hat ähnliche Strukturen: Process Area → Process Group → Process → Activity.
3. **System-Enforcement:**
   - Solange `prozess_ebene < max_prozess_ebene`, erlaubt das Backend als Verfeinerungsziele: `['prozess', 'modul', 'code', 'entscheidungstabelle', 'datenmodell']`.
   - Erreicht `prozess_ebene >= max_prozess_ebene`, wird `prozess` aus der Liste der erlaubten Ziele **entfernt**. Die KI *muss* in Implementierungs-Objekte verzweigen.
4. **Prompt-Injektion:** Das Backend injiziert den Status in den System-Prompt: *"Du bist auf Prozessebene 4 (Maximum). Der nächste Schritt MUSS ein Modul, Code, eine Entscheidungstabelle oder ein Datenmodell sein. Generiere keine weiteren Prozesse."*

Das Limit kann bei hochkomplexen Domänen über das Architecture Repository (Wurzel-Objekt: `data.max_prozess_ebene`) global angepasst werden. Wenn nicht gesetzt: Default 4.

#### 18.13.4 Verhältnis zum Drei-Ebenen-Modell (§18.11)

Prozess-Hierarchie ist **intra-Ebenen-Verfeinerung** (Ebene 2 → Ebene 2). Das Drei-Ebenen-Modell sagt in Prinzip 2: *"intra-Ebenen-Verfeinerung konvergiert deterministisch."* Die Tiefen-Begrenzung ist das konkrete Konvergenz-Kriterium für Prozesse: nicht "die KI erzeugt weniger pro Schritt" (schwer zu messen), sondern "das System begrenzt die Ebene auf 4" (deterministisch).

Der Übergang Prozess → Modul/Code ist ein **inter-Ebenen-Übergang** (Ebene 2 → Ebene 1). Er ist per Definition endlich (§18.11 Prinzip 1). Damit wird aus einer potentiell unendlichen intra-Ebenen-Rekursion ein endlicher Pfad: 4× intra-Ebenen (prozess→prozess), dann 1× inter-Ebenen (prozess→modul/code), dann organisch beendet.

#### 18.13.5 Verhältnis zum Default Blueprint (§18.12)

Der Default Blueprint löst das gleiche Problem für **bekannte Patterns** — wenn es eine Open-Source-Lösung gibt, wird die Hierarchie kurzgeschlossen und keine Prozesse generiert. Die Tiefen-Begrenzung löst es für **novel Probleme** wo Prozesse legitim sind, aber nicht unendlich zerlegt werden dürfen.

Beide Mechanismen ergänzen sich:
- **Default Blueprint:** "Ist das bekannt? → Direkte Umsetzung, keine Prozesse"
- **Tiefen-Begrenzung:** "Ist das novel? → Volle Hierarchie, aber Prozesse begrenzt auf 4 Ebenen"

#### 18.13.6 Umsetzungs-Details

**Backend (`generator.py`):**

1. `VERFEINERUNG_ZIELE['prozess']` — dynamisch berechnen statt statisch:
   - Wenn `prozess_ebene < max_prozess_ebene`: `['prozess', 'modul', 'code', 'entscheidungstabelle', 'datenmodell']`
   - Wenn `prozess_ebene >= max_prozess_ebene`: `['modul', 'code', 'entscheidungstabelle', 'datenmodell']`

2. `verfeinere_objekt()` — `prozess_ebene` auf neue Prozess-Kinder setzen:
   - `kind['data']['prozess_ebene'] = parent_ebene + 1`
   - Nur für `typ == 'prozess'`, andere Typen brauchen kein `prozess_ebene`

3. `verfeinern_vollstaendig()` — bei `neu=False` (vorhandene Kinder) ebenfalls die Tiefen-Prüfung anwenden

4. `_hat_fremdes_ziel()` — muss die dynamische Ziel-Liste verwenden, nicht die statische

**Frontend:**

- Prozess-Objekte zeigen `prozess_ebene` als Badge (z.B. "P3" für Ebene 3)
- Bei Ebene 4: visueller Hinweis "nächste Verfeinerung → Implementierung"

---

### 18.14 Validation-Loop und Propagation

Um die Konsistenz zwischen den Ebenen (insbesondere zwischen Governance Policies und SBBs) sicherzustellen, implementiert das System zwei automatisierte Feedback-Mechanismen.

#### 18.14.1 Pre-Generation: Blueprint-Validation-Loop

Wenn der Default Blueprint Docker-Artefakte (`code`) generiert, werden diese vom Backend validiert, *bevor* sie dem Nutzer als "Fertig" präsentiert werden.

1. **Syntax-Check:** Ausführung von `docker compose config` auf dem generierten Code.
2. **Dry-Run:** Ausführung von `docker compose up --dry-run` (prüft Image-Verfügbarkeit und Mount-Pfade).
3. **Healthcheck-Plausibilität:** Prüft ob der konfigurierte Healthcheck-Endpoint plausibel ist.
4. **Fehlerbehandlung:** Schlägt ein Test fehl, wird das Objekt nicht verworfen. Es erhält den Status `data.stale = true` und die Fehlermeldung wird in `data.validation_error` geschrieben.
5. **Auto-Korrektur:** Die KI erhält im nächsten automatischen Iterationsschritt (oder beim manuellen Klick auf "Reparieren") den Fehler-Log als Kontext und korrigiert die Datei.

Dies verhindert dass nicht-lauffähige docker-compose.yml-Dateien als "fertig" markiert werden. Die Validation-Loop ist ein Bestandteil des Build Standards, keine optionale Erweiterung.

#### 18.14.2 Post-Generation: ET-Propagation (Stale-State Management)

Entscheidungstabellen (ET) sind Governance Policies. Ändert sich eine Regel in einer ET, muss die zugehörige Implementierung (Code) invalidiert werden.

**Der Mechanismus:**

1. Wird eine ET modifiziert (Regel hinzugefügt/geändert), triggert das Backend einen Propagation-Event.
2. Das System identifiziert alle abhängigen SBBs. Dies umfasst:
   - Direkte `code`-Kinder der ET.
   - `code`-Kinder von `modulen`, die wiederum Kinder der ET sind.
   - **Cross-References:** Objekte, die die ET über das Array `data.depends_on_ids` referenzieren (löst das Problem von Code, der eine ET nutzt, ohne ihr direktes Kind zu sein).
3. Diese Objekte erhalten das Attribut `data.stale = true` sowie `data.stale_reason = "Governance Policy <ID> geändert"`.
4. **UI-Repräsentation:** Im Canvas werden diese Objekte visuell markiert (z.B. gelbes Warn-Badge "⚠️ Stale").
5. **Auflösung:** Der Nutzer kann per Klick auf "Neu generieren" die KI anweisen, den Code unter Berücksichtigung der neuen ET-Regeln zu aktualisieren.

**Limitation:** Die baumbasierte Propagation erfasst nur Parent-Child-Beziehungen. Die `data.depends_on_ids`-Erweiterung deckt explizite Cross-References ab, aber implizite Abhängigkeiten (z.B. Code der eine ET "kennt" ohne sie zu referenzieren) werden nicht erfasst. Falls Cross-References hinzukommen, muss die Propagation erweitert werden.

#### 18.14.3 `data.stale` als generischer Mechanismus

Dieser `data.stale`-Mechanismus ist generisch und wird auch angewendet wenn sich andere Abhängigkeiten ändern:

- **Code nach ET-Änderung** — `stale_reason: "Governance Policy geändert"`
- **Code nach Build-Standard-Änderung** — `stale_reason: "Build Standard geändert"` (alle Docker-Files werden stale)
- **Test nach Code-Änderung** — `stale_reason: "Code geändert"` (zugehörige Tests werden stale)
- **Code nach Datenmodell-Änderung** — `stale_reason: "Datenmodell geändert"`

Das Canvas zeigt stale Objekte immer mit dem gleichen Badge, unabhängig vom Grund.

---

### 18.15 Execution Layer: A2A-Anbindung an Hermes Desktop

#### Problemstellung

Die KI-Entwicklung läuft isoliert in Docker-Containern. Die App generiert Code als Daten (`data.code` oder `data.pfad`), kann aber nichts **damit tun**:

- §18.14 Validation-Loop definiert `docker compose config` und `docker compose up --dry-run` — **das kann der Container nicht ausführen** (kein Docker-in-Docker)
- Der Default Blueprint generiert eine `docker-compose.yml` — **aber niemand baut sie und testet sie**
- Code-Objekte haben `data.pfad` auf Dateien im Container-Filesystem — nach Container-Neustart weg (außer Volumes)
- Das System ist eine Planungs-Tool, kein Build-Tool — genau das was der Blueprint lösen sollte: "Beschreibungen statt lauffähiger Ergebnisse"

#### Lösungsansatz: A2A-Anbindung an Hermes Desktop

Die KI-Entwicklung Container bleiben isoliert. Bei Code-Generierung, Validierung und Deployment schickt die App A2A-Tasks an Hermes Desktop (Port 9900). Hermes hat vollen Docker- und Terminal-Zugriff auf dem Host und führt die eigentlichen Operationen aus.

Dies nutzt die bestehende A2A-Infrastruktur (§18.6) und erweitert sie um Execution-Tasks. Hermes übernimmt die Rolle des **Execution Agents** — die KI-Entwicklung bleibt der **Planning Agent**.

#### Architektur

```
┌─────────────────────────────────────────────────────────┐
│ Host (Windows)                                           │
│                                                          │
│  ┌──────────────┐  A2A (9900)  ┌──────────────────────┐ │
│  │ Hermes Desktop│◄────────────►│ KI-Entwicklung Prod  │ │
│  │ (Execution    │              │ (Port 8080)          │ │
│  │  Agent)       │  A2A (9900)  ├──────────────────────┤ │
│  │               │◄────────────►│ KI-Entwicklung Test  │ │
│  │  Docker ✓     │              │ (Port 8081)          │ │
│  │  Terminal ✓   │              └──────────────────────┘ │
│  │  Skills ✓     │                                        │
│  └──────┬───────┘                                        │
│         │ docker compose                                  │
│         ▼                                                  │
│  ┌──────────────────────────────────────────────────┐    │
│  │ Generierte Projekte (laufen auf dem Host)         │    │
│  │  /opt/data/projects/prod/wiki/     → :3010        │    │
│  │  /opt/data/projects/test/wiki/     → :3011        │    │
│  └──────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘
```

Die generierten Projekte laufen auf dem Host, nicht in den KI-Entwicklung-Containern. Das ist auch besser weil die generierten Apps nicht mit der KI-Entwicklung-App konkurrieren.

#### Drei Execution-Flows

**Flow 1: Validierung (automatisch, bei Generierung)**

```
1. KI-Entwicklung → LLM generiert docker-compose.yml als code-Objekt
2. KI-Entwicklung → A2A-Task an Hermes Desktop:
   {
     "task": "validate_docker_compose",
     "compose_content": "<inhalt der generierten datei>",
     "project": "wiki",
     "source": "aistudio-prod-prod"
   }
3. Hermes Desktop → führt aus:
   - Schreibt Inhalt nach /opt/data/projects/prod/wiki/docker-compose.yml
   - docker compose config (Syntax-Check)
   - docker compose up --dry-run (Image/Mount-Check)
4. Hermes → schickt Ergebnis zurück:
   { "valid": true/false, "errors": [...], "warnings": [...] }
5. KI-Entwicklung →
   → valid=true: code-Objekt data.validated = true
   → valid=false: code-Objekt data.stale = true, data.validation_error = <errors>
     → KI erhält Fehler im nächsten Schritt und korrigiert
```

**Flow 2: Deployment (nutzer-getriggert, mit Bestätigung)**

```
1. Nutzer klickt "Deploy" auf validiertes code-Objekt im Canvas
2. KI-Entwicklung → A2A-Task an Hermes Desktop:
   {
     "task": "deploy_docker_compose",
     "project_path": "/opt/data/projects/prod/wiki/",
     "source": "aistudio-prod-prod"
   }
3. Hermes Desktop → führt aus:
   - cd /opt/data/projects/prod/wiki/
   - docker compose up -d
   - Warte bis Healthcheck grün (max 60s)
4. Hermes → schickt Ergebnis zurück:
   { "deployed": true/false, "container_id": "...", "health": "healthy", "port": 3010 }
5. KI-Entwicklung →
   → deployed=true: code-Objekt data.status = "deployed",
                    data.container_id = <id>, data.port = <port>
   → deployed=false: data.stale = true, data.validation_error = <errors>
```

**Flow 3: Test-Ausführung (nutzer-getriggert oder automatisch nach Deploy)**

```
1. Nutzer klickt "Tests ausführen" auf test-Objekt
2. KI-Entwicklung → A2A-Task an Hermes Desktop:
   {
     "task": "run_tests",
     "test_files": ["<inhalt der test-dateien>"],
     "code_files": ["<inhalt der code-dateien>"],
     "language": "python|typescript",
     "project": "wiki",
     "source": "aistudio-prod-prod"
   }
3. Hermes Desktop → führt aus:
   - Schreibt Dateien nach /opt/data/projects/prod/wiki/
   - pytest / npm test
4. Hermes → schickt Ergebnis zurück:
   { "passed": 8, "failed": 2, "output": "..." }
5. KI-Entwicklung → test-Objekt data.results = { passed, failed, output }
```

#### A2A-Task-Erweiterung

Die bestehende A2A-Kommunikation (§18.6) wird um drei Task-Typen erweitert:

| Task-Typ | Auslöser | Hermes-Aktion | Rückgabe |
|---|---|---|---|
| `validate_docker_compose` | Automatisch bei Generierung | `docker compose config` + `--dry-run` | valid, errors, warnings |
| `deploy_docker_compose` | Nutzer-Klick "Deploy" | `docker compose up -d` + Healthcheck-Wait | deployed, container_id, health, port |
| `run_tests` | Nutzer-Klick oder nach Deploy | `pytest` / `npm test` in Projekt-Verzeichnis | passed, failed, output |

Die Tasks sind asynchron — die KI-Entwicklung zeigt einen Loading-State im UI bis Hermes antwortet. Bei Timeout (60s) wird das Objekt als `data.stale = true` mit `data.validation_error = "Execution timeout"` markiert.

#### Agentic Actions Erweiterung (§18.5)

Die bestehenden Agentic Actions (navigate, expand, highlight, create_child) werden um drei neue erweitert:

| Action | Auslöser | Beschreibung | UI-Effekt |
|---|---|---|---|
| `deploy` | Button auf code-Objekt | Sendet A2A deploy-Task an Hermes | Loading-State → "Deployed ✓" oder "Failed ⚠️" |
| `validate` | Automatisch bei Generierung | Sendet A2A validate-Task | Badge: "validated ✓" oder "stale ⚠️" |
| `test_run` | Button auf test-Objekt | Sendet A2A test-Task | Ergebnis-Panel: passed/failed |

#### Projekt-Pfad-Schema

Generierte Projekte liegen auf dem Host unter `/opt/data/projects/`:

```
/opt/data/projects/
├── prod/
│   └── wiki/                    # Generiert von KI-Entwicklung Prod (8080)
│       ├── docker-compose.yml
│       ├── .env
│       └── ...
└── test/
    └── wiki/                    # Generiert von KI-Entwicklung Test (8081)
        ├── docker-compose.yml
        ├── .env
        └── ...
```

Hermes unterscheidet anhand des A2A `source`-Felds (`aistudio-prod-prod` vs `aistudio-test`) in welchen Pfad deployt wird. Die generierten Container verwenden unterschiedliche Port-Bereiche um Konflikte zu vermeiden:

- Prod-Projekte: Ports ab 3010
- Test-Projekte: Ports ab 3020

#### Code-Objekt Status-Erweiterung

Code-Objekte bekommen zusätzliche Status-Felder:

- `data.status`: `entwurf` → `generated` → `validated` → `deployed` (oder `failed`)
- `data.validated`: boolean (Validation-Loop durchlaufen)
- `data.validation_error`: string (bei Fehlschlag)
- `data.container_id`: string (bei erfolgreichem Deploy)
- `data.port`: integer (Host-Port des deployten Containers)
- `data.health`: `healthy` | `unhealthy` | `unknown` (aktuellster Healthcheck-Status)

Das Canvas zeigt den Status als Badge auf dem Code-Objekt: "📦 deployed :3010 ✓" oder "⚠️ stale: validation failed".

#### Sicherheits-Aspekt

Hermes führt Docker-Befehle aus die von der KI generiert wurden. Das ist ein Risiko — eine bösartige docker-compose.yml könnte volumes mounten die sie nicht sollte. Begrenzungen:

1. **Validierung vor Deployment:** `docker compose config` und `--dry-run` laufen automatisch. Nur bei bestandener Validierung wird "Deploy" freigeschaltet.
2. **Nutzer-Bestätigung für Deploy:** `docker compose up -d` (echtes Deployment) erfordert expliziten Klick — nicht automatisch.
3. **Isolierte Netzwerke:** Generierte Projekte laufen in einem eigenen Docker-Netzwerk, nicht im `host`-Netzwerk und nicht im `shared-ai-net` der KI-Entwicklung.
4. **Pfad-Restriktion:** Hermes schreibt nur nach `/opt/data/projects/{prod|test}/`, nicht in beliebige Pfade.
5. **Kein Docker Socket im KI-Entwicklung-Container:** Die KI-Entwicklung hat keinen direkten Docker-Zugriff — nur über A2A-Tasks an Hermes.

#### Verhältnis zum Default Blueprint (§18.12)

Der Default Blueprint wird durch den Execution Layer erheblich mächtiger:

- **Ohne Execution Layer:** "Wiki.js → generiere docker-compose.yml → 3 Traceability-Objekte → fertig (aber nicht lauffähig)"
- **Mit Execution Layer:** "Wiki.js → generiere docker-compose.yml → Hermes validiert → Nutzer klickt Deploy → Hermes startet Container → Wiki läuft auf :3010, healthy ✓ → 3 Traceability-Objekte + 1 laufender Container"

Der Volltreffer wird zu einem echten "5-Minuten-Erlebnis": Idee eingeben → verfeinern → Wiki läuft.

#### Verhältnis zum A/B-Test (§18.7)

Prod und Test bleiben beide isolierte Container. Beide schicken A2A-Tasks an denselben Hermes Desktop. Die generierten Projekte landen in getrennten Pfaden (`/opt/data/projects/prod/` vs `/opt/data/projects/test/`) mit getrennten Port-Bereichen (3010+ vs 3020+). Der Vergleich erfolgt weiterhin auf Code-Qualität — aber zusätzlich kann man vergleichen: "welche Version produziert einen healthier Container?"

#### Umsetzungs-Details

**Backend (`a2a_client.py`):**

Erweiterung um drei neue Task-Typen:

```python
async def validate_docker_compose(compose_content: str, project: str) -> dict:
    """Sendet compose-Content an Hermes für Validierung."""
    return await self.send_task("validate_docker_compose", {
        "compose_content": compose_content,
        "project": project,
        "source": self.source_id,
    })

async def deploy_docker_compose(project_path: str) -> dict:
    """Sendet Deploy-Task an Hermes."""
    return await self.send_task("deploy_docker_compose", {
        "project_path": project_path,
        "source": self.source_id,
    })

async def run_tests(test_files: list, code_files: list, language: str, project: str) -> dict:
    """Sendet Test-Task an Hermes."""
    return await self.send_task("run_tests", {
        "test_files": test_files,
        "code_files": code_files,
        "language": language,
        "project": project,
        "source": self.source_id,
    })
```

**Hermes Desktop (A2A-Server):**

Neue Task-Handler im A2A-Server (Port 9900):

- `handle_validate_docker_compose` — schreibt Content nach `/opt/data/projects/{source}/`, führt `docker compose config` + `--dry-run` aus
- `handle_deploy_docker_compose` — führt `docker compose up -d` aus, wartet auf Healthcheck
- `handle_run_tests` — schreibt Dateien, führt `pytest`/`npm test` aus

**Frontend:**

- Code-Objekte: Deploy-Button + Status-Badge
- Test-Objekte: "Tests ausführen"-Button + Ergebnis-Panel
- Generelle Loading-States für asynchrone A2A-Tasks

#### Host-Pfad-Mapping (Umsetzungs-Hinweis)

Die Spec schreibt die Projekt-Pfade als `/opt/data/projects/{prod|test}/…` (Container-Sicht des Hermes-Desktop-Containers, dort gemountet auf `/opt/data`). Läuft Hermes Desktop wie hier **nativ auf Windows** (Gateway-Prozess auf dem Host, kein Hermes-Container), existiert `/opt/data` nicht — die App sendet dennoch die Spec-Pfade (`project_path: /opt/data/projects/{area}/<slug>/`), und der Execution-Agent übersetzt sie über `KI_EXEC_PROJECTS_DIR` (Default `C:/Data/privat/AI/projekte/generierte-projekte`) in `<wurzel>/<area>/<slug>/`. Die Pfad-Restriktion (Punkt 4 oben) wird dabei serverseitig durchgesetzt: ein `…/../…`-Ausbruch wird gekappt, das Ziel muss unter der Wurzel liegen. Der Executor ist als Hermes-User-Plugin `aistudio-prod-execution` implementiert (A2A-Handler `validate_docker_compose`/`deploy_docker_compose`/`run_tests`), aktiviert über `plugins.enabled` in der Hermes-`config.yaml`.


---

### 18.21 Reverse Engineering Workflow (9 Phasen)

#### Übersicht

Der Reverse-Engineering-Workflow führt eine bestehende Anwendung (z. B. MS-Access-Datenbank, Website, Quellcode-Verzeichnis) in 9 Phasen vom Upload bis zur lauffähigen modernen Anwendung. Das Konzept-Dokument liegt unter `C:/Data/temp/re_konzept_access.md` und ist als Referenz übernommen.

#### Architektur: Zwei-Agenten-Modell

```
Windows-Host (mit MS Access)
├── HermesLokal (Windows Agent, A2A Port 9900)
│   ✅ MS Access COM (via pywin32)
│   ✅ Win32-Dateizugriff
│   ✅ Docker-Ausführung (Execution Layer §18.15)
└── KI-Entwicklungs-Sidecar (Docker, A2A Port 9903)
    ✅ mdbtools (Schema-Extraktion ohne LLM)
    ✅ LLM-Analyse (glm-5.2)
    ✅ App-API-Zugriff (Kind-Objekte anlegen)
    ❌ Kein COM, kein Docker
```

**Rollenverteilung:** Der Sidecar ist der Orchestrator (Analyse + Objekt-Erzeugung). A2A-Delegation an HermesLokal erfolgt nur für:
- **Phase 4 (COM-Extraktion)**: Access Forms/Reports/VBA via pywin32 (nur auf Windows verfügbar).
- **Phase 9 (Deployment)**: Docker compose up / pytest via Execution Layer §18.15.

Alle anderen Phasen laufen im Sidecar (LLM-Analyse, App-API, Code-Generierung) oder lokal im App-Container (mdbtools).

#### Die 9 Phasen

| Phase | Name | Wo | LLM? | A2A? | Beschreibung |
|---|---|---|---|---|---|
| 1 | Upload & Identifikation | App-Backend | nein | nein | Unified Import, Typ-Erkennung (§18.13), Wurzel-Objekt anlegen |
| 2 | Schema-Extraktion | App-Container | nein | nein | mdbtools (`mdb-tables`, `mdb-schema`, `mdb-export`) — §18.10 |
| 3 | Theme-Gruppierung | App-Container | nein | nein | Tabellen nach Themen gruppieren (`tblSelection*`, `*History`, `qry*`) — §18.10 |
| 4 | COM-Extraktion | HermesLokal | nein | **A2A** | Access Forms/Reports/VBA/Relations via pywin32 — §18.12 |
| 5 | KI-Analyse pro Kind | Sidecar | **ja** | nein | Sequenzielle LLM-Calls pro Kind-Objekt (§18.10.2) |
| 6 | Abstraktion (Bottom-Up) | Sidecar | ja | nein | Kinder → Datenmodell/Prozesse → Design → Konzept (§18.9) |
| 7 | Transformation | Sidecar | ja | nein | Technologie-Alternativen am Design-Knoten (§18.21) |
| 8 | Code-Generierung | Sidecar | ja | nein | Aus transformierten Design-Objekten Code generieren (§5.3) |
| 9 | Validierung & Deployment | HermesLokal | nein | **A2A** | docker compose validate/up, Tests via Execution Layer (§18.15) |

#### Phase 4: COM-Extraktion (A2A-Delegation)

**A2A-Message-Format (Sidecar → HermesLokal, Port 9900):**

```json
{
  "task": "com_extract",
  "accdb_url": "http://host.docker.internal:8080/api/import/{id}/datei",
  "accdb_name": "AVS.accdb",
  "extract": ["forms", "reports", "macros", "modules", "relations"],
  "vba_source": true,
  "return_to": "http://host.docker.internal:8080/api/import/{id}/com-extras",
  "jwt_token": "<generated-jwt>",
  "source": "aistudio-prod-prod|test"
}
```

**HermesLokal führt aus:**
1. `curl -sL -o C:/Data/temp/AVS.accdb {accdb_url}`
2. `python extrahiere_access_com.py C:/Data/temp/AVS.accdb --vba`
3. Antwort als JSON: `{"forms": [...], "reports": [...], "macros": [...], "module": [...], "relations": [...], "vba_code": {...}}`

**Sidecar legt an:** Kind-Objekte `Forms & VBA-Logic`, `Reports`, `Macros`, `VBA-Module`, `Beziehungen (Relations)` (Typ: konzept/datenmodell).

#### Phase 7: Transformation (Technologie-Wechsel)

Am Design-Knoten (`type=design`) bietet der Endpoint `POST /api/objekte/{id}/transformieren` drei Technologie-Varianten an (Varianten-Modell aus §18.5b, Kartenstapel-Modell §10.1a):

- **★ Python + FastAPI + PostgreSQL + React** (empfohlen, `data.recommended=true`)
- **• Node.js + Express + MongoDB + Vue.js** (`data.recommended=false`)
- **• C# + ASP.NET + SQL Server + Blazor** (`data.recommended=false`)

Jede Variante ist ein neues Kind-Objekt des Design-Knotens mit `data.variante_von={design_id}`, `data.recommended` und `data.begruendung`. User wählt Variante → `verfeinern_vollstaendig` auf diesem Zweig → neues Datenmodell/Prozesse/Module/Code (organischer Abstieg).

#### Status der Implementierung

| Phase | Status |
|---|---|
| 1 | ✅ §18.13 (Unified Import + Typ-Erkennung) |
| 2 | ✅ §18.10 (mdbtools-Schema) |
| 3 | ✅ §18.10 (Theme-Kinder) |
| 4 | ✅ §18.12 (extrahiere_access_com.py + A2A-Pfad §18.22) |
| 5 | ✅ §18.10.2 (lokale Analyse statt Sidecar-A2A) |
| 6 | ✅ §18.9 (abstrahieren_vollstaendig) |
| 7 | ✅ §18.22 (transformieren-Endpoint + Frontend-Button) |
| 8 | ✅ §5.3 (generieren-Endpoint) |
| 9 | ✅ §18.15 (Execution Layer validate/deploy/run_tests) |

---

### 18.16 Sidecar-Fix: JSON-Response statt JWT-Callback

**Problem.** §18.10.1-Implementierung ließ den Sidecar per JWT in die App-API
zurückschreiben (PATCH /api/objekte/{id}). Das war fehleranfällig: der Sidecar
lieferte oft leere Antworten ab, JWT/User-Validierung schlug fehl, und die
Kind-Objekte blieben unbefüllt.

**Lösung (§18.16).** Umkehrung der Verantwortung: der Sidecar schreibt
NICHT selbst in die App-API, sondern liefert das Analyse-Ergebnis als
striktes JSON im A2A-Response zurück. Das Backend validiert und legt die
Objekte deterministisch an.

**JSON-Schema (PFICHT):**

```json
{
  "beschreibung": "2–4 Sätze semantische Analyse des Themas",
  "datenmodell_kinder": [
    {"title": "...", "beschreibung": "...", "data": {...}},
    ...
  ],
  "entscheidungstabellen": [
    {"title": "...", "beschreibung": "...", "data": {...}},
    ...
  ]
}
```

**Sequenz:**
1. `sequenzielle_sidecar_calls()` (import_handler.py) iteriert über die
   Phasen-Kinder, ruft für jedes Kind `a2a_client.sende()` mit der
   via `_baue_sidecar_nachricht()` gebauten Nachricht.
2. Nachricht enthält: Rollen-Definition, Tabellen-Liste, kompaktes Schema
   (JSON), optional Download-URL + curl-Kommando für Beispieldaten — aber
   KEIN JWT, KEIN PATCH-Callback.
3. Backend extrahiert JSON aus der Sidecar-Antwort
   (`_extrahiere_json_aus_antwort`) — akzeptiert Markdown-Fenced,
   Prosa-Wrapped, reines JSON.
4. `_validiere_sidecar_json()` prüft Pflichtfelder (`beschreibung: str`),
   Typen (`datenmodell_kinder: list` etc.), Titel in jedem Kind.
5. `_schreibe_sidecar_ergebnis()` legt deterministisch an:
   - update der bestehende konzept-Knoten (neue Beschreibung,
     import_status='fertig', analyse_ergebnis-Zähler)
   - neue datenmodell-Kinder (Typ: datenmodell)
   - neue entscheidungstabelle-Kinder (Typ: entscheidungstabelle)
6. Fehlerbehandlung:
   - A2A-Netzwerkfehler / `TASK_STATE_FAILED` → Fallback auf lokale
     Analyse (§18.10.2).
   - Ungültiges/kein JSON → Kind-Status = "fehler" mit Fehlermeldung.
   - A2A deaktiviert (A2A_SIDECAR_ENABLED=false) → lokale Analyse als
     Normalpfad (§18.10.2, für Tests).

**Konsequenzen:**
- Kein JWT mehr in den Sidecar-Nachrichten (`_generiere_jwt_token` wird
  für Phasen-Analyse nicht mehr aufgerufen; es bleibt in der Datei für
  COM-A2A §18.22, wo HermesLokal zurückschreiben muss).
- Sidecar-Antwortzeiten >310s bleiben weiterhin ein Risiko — sie
  produzieren jetzt aber saubere Fehler-Einträge statt stiller
  leerer Kind-Objekte.
- 39/39 Tests grün (inkl. §18.16-Validierung, JSON-Extraktion,
  Sidecar-Pfad, Fallback-Pfad).

---

### 18.22 RE-A2A-Delegation und Transformations-Endpoint

#### Ziele

§18.21 dokumentiert den 9-Phasen-Workflow, lässt aber zwei Stellen offen, die hier präzisiert werden:

1. **Phase 4: Wie ruft der Sidecar HermesLokal an?** Das ist NICHT derselbe Endpunkt wie der App-Sidecar (9903, beantwortet Projekt-Chats) und NICHT dasselbe wie der Execution Layer (9900, §18.15) — es ist der **HermesLokal-A2A-Server auf Port 9900** mit dem speziellen Task `com_extract`. Der gemeinsame Transport (JSON-RPC `message/send` mit `blocking=true`) liegt in `backend/a2a_client.py`, Funktion `_sende_basis`. Neu hinzu kommt `com_extract_via_hermeslokal(accdb_url, accdb_name, jwt_token)` — kapselt das `com_extract`-Auftragsformat (§18.21) und liefert den JSON-Rumpf der Antwort als Dict.

2. **Phase 7: Wie sähe ein Transformations-Endpoint aus?** `POST /api/objekte/{id}/transformieren` in `main.py`, der via `generator.transformiere_design()` drei Technologie-Varianten als Kinder des Design-Knotens anlegt. Der Frontend-Button "🔀 Transformieren" erscheint im DetailPanel nur für `type=design`.

#### Phase 4 — A2A-Pfad (Implementation)

`backend/a2a_client.py`:

```python
def com_extract_via_hermeslokal(accdb_url: str, accdb_name: str,
                                jwt_token: str,
                                return_to: str | None = None) -> dict | None:
    """A2A-Task an HermesLokal (Port 9900): Access-COM-Objekte extrahieren.

    Returns: {"forms": [...], "reports": [...], "macros": [...],
              "module": [...], "relations": [...], "vba_code": {...}}
    oder None bei Nichterreichbarkeit/Fehler.
    """
```

`backend/import_handler.py`:

`extrahiere_com_objekte(datei_pfad, *, wurzel_id=None)` bekommt einen zweiten Pfad: Ist `A2A_EXEC_ENABLED` gesetzt UND ist `wurzel_id` bekannt, wird **zuerst** versucht, HermesLokal per A2A zu beauftragen. Scheitert dieser Aufruf (Netzwerk, Timeout, Agent-Fehler) oder ist A2A deaktiviert, fällt der Pfad still auf die lokale COM-Extraktion via `subprocess.run(extrahiere_access_com.py)` zurück — das ist der Pfad auf dem Windows-Host ohne Docker. Im Docker-Container (Linux) schlägt der lokale Pfad weiterhin graceful fehl und liefert `None`.

Die Reihenfolge ist wichtig: im Betrieb läuft der Docker-Container auf demselben Host wie HermesLokal — der A2A-Pfad ist der einzige, der auch aus dem Container heraus funktioniert. Der lokale Subprocess-Pfad ist für Entwicklung ohne Docker.

#### Phase 7 — Transformations-Endpoint (Implementation)

`backend/generator.py`:

```python
def transformiere_design(oid: str) -> dict:
    """Phase 7 (§18.21): Technologie-Alternativen am Design-Knoten anlegen.

    Erzeugt 3 Kinder unter oid:
      - ★ Python + FastAPI + PostgreSQL + React  (recommended=true)
      - • Node.js + Express + MongoDB + Vue.js   (recommended=false)
      - • C# + ASP.NET + SQL Server + Blazor     (recommended=false)

    Jedes Kind: type="design", data.variante_von=oid, data.recommended,
    data.begruendung, data.stack={backend, datenbank, frontend}.

    Returns: {"objekt": oid, "varianten": [kind, kind, kind], "modell": str}
    """
```

`backend/main.py`:

```python
@app.post("/api/objekte/{oid}/transformieren")
def post_transformieren(oid: str):
    obj = storage.lade_objekt(oid)
    if obj.get("type") != "design":
        raise HTTPException(400, "Transformieren nur am design-Knoten erlaubt")
    return generator.transformiere_design(oid)
```

Frontend (`DetailPanel.tsx`): Button "🔀 Transformieren" erscheint im Aktionen-Block von `type=design`-Objekten (neben "Verfeinern ↓", "Abstrahieren ↑"). Der Klick ruft den Endpoint und rendert den Kartenstapel mit den drei Varianten.

---

### 18.23 REST-Endpoints pro RE-Schritt

#### Design-Prinzipien

Jeder RE-Schritt bekommt einen eigenen REST-Endpoint — **isoliert testbar**, **re-triggerbar**, **asynchron**:

- **Idempotent:** Jeder Endpoint kann mehrfach aufgerufen werden, ohne dass Duplikate entstehen oder bestehender Zustand zerstört wird.
- **202 Accepted:** Asynchrone Endpoints geben sofort 202 zurück; der Fortschritt wird über `GET /api/import/{id}/status-matrix` gepollt.
- **Fehler pro Kind:** `import_status=fehler` + `import_fehler=<message>` am Kind-Objekt — re-triggerbar über den Analyse-Endpoint.
- **Auth:** JWT erforderlich (wie alle /api/ Endpoints); Dev-Modus ohne User läuft ohne Auth.

#### Endpoint-Übersicht

| Endpoint | Phase | Zweck | Rückgabe |
|---|---|---|---|
| `POST /api/import/{id}/schema` | 2 | Schema extrahieren (re-trigger) | 200 + schema |
| `POST /api/import/{id}/phasen` | 3 | Theme-Kinder anlegen (re-trigger) | 202 Accepted |
| `POST /api/import/{id}/com-extras` | 4 | COM-Extraktion (A2A an HermesLokal) | 200 + com_objekte |
| `POST /api/import/{id}/analyse` | 5 | Alle Kinder analysieren (lokal) | 202 Accepted |
| `POST /api/import/{id}/analyse/{kid}` | 5 | Einzelnes Kind analysieren | 202 Accepted |
| `POST /api/objekte/{id}/abstrahieren` | 6 | Bottom-Up Abstraktion | 200 + erzeugt |
| `POST /api/objekte/{id}/transformieren` | 7 | Technologie-Alternativen vorschlagen | 200 + varianten |
| `POST /api/objekte/{id}/generieren` | 8 | Code generieren | 200 + pfad |
| `GET /api/import/{id}/status-matrix` | alle | Gesamtstatus aller Phasen | 200 + phasen-Matrix |

#### Status-Response-Beispiel (`GET /api/import/{id}/status-matrix`)

```json
{
  "wurzel_id": "idee-f32010",
  "projekt_name": "AVS — Anforderungsverfolgung",
  "phasen": {
    "schema": {"status": "fertig", "tabellen": 41},
    "phasen": {"status": "fertig", "kinder": 10},
    "com": {"status": "nicht_gestartet", "forms": 0, "reports": 0},
    "analyse": {"status": "in_arbeit", "fertig": 6, "fehler": 1, "offen": 3},
    "abstraktion": {"status": "nicht_gestartet"},
    "transformation": {"status": "nicht_gestartet"},
    "code_gen": {"status": "nicht_gestartet"}
  },
  "kinder": [
    {"id": "konzept-d7576a", "title": "Stammdaten", "status": "fertig"},
    {"id": "konzept-b33932", "title": "Datenbankschema", "status": "fehler",
     "fehler": "LLM-Zusammenfassung fehlgeschlagen: ..."}
  ]
}
```

#### Implementation

`backend/main.py` (§18.23):

- `post_import_schema`: ruft `import_handler.extrahiere_schema()` auf, speichert `data.schema` am Wurzel-Objekt. Synchron, weil mdbtools schnell genug ist.
- `post_import_phasen`: startet `import_handler.erstelle_phase_kinder()` in einem Hintergrund-Thread. Erfordert vorhandenes `data.schema` (sonst 422).
- `post_import_analyse`: startet `import_handler.sequenzielle_sidecar_calls()` für alle Kinder in einem Hintergrund-Thread.
- `post_import_analyse_kind`: wie oben, aber nur für ein spezifisches Kind (Parent-Prüfung inklusive).
- `get_import_status_matrix`: liest Wurzel + Kinder, leitet Phasen-Status ab (schema/phasen/com/analyse/abstraktion/transformation/code_gen).

`backend/tests/test_re_endpoints.py`: 19 Tests für alle §18.23-Endpoints (idempotenz, Fehlerfälle, Status-Matrix).
`backend/tests/test_re_workflow.py`: 3 End-to-End-Tests (kompletter Workflow synchron, über API-Endpoints, Re-Trigger nach Fehler).

---

## 19. Offene Fragen

(TODO: offene Fragen aus §18.12.3 und anderen Abschnitten sammeln)