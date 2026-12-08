# Konzept: KI-gestützte Anwendungsentwicklung mit grafischer Objekt-Hierarchie

**Status:** In Arbeit  
**Letzte Aktualisierung:** 31.10.2026  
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

### 16.6 Regression-Test-Template (aus AVS-Testdurchlauf)

Aus dem AVS-Testdurchlauf validiert: Jede generierte App benötigt eine vollständige Regression-Test-Suite, die gegen eine Test-Kopie der echten DB läuft.

##### conftest.py-Pattern

```python
@pytest.fixture(scope="session")
def test_db_path(tmp_path_factory):
    """Kopiert die echte DB in ein temp-Verzeichnis."""
    db_dir = tmp_path_factory.mktemp("test_db")
    dst = db_dir / "test.sqlite"
    shutil.copy2(REAL_DB, dst)
    return str(dst)

@pytest.fixture(scope="session")
def app(test_db_path):
    """App mit Test-DB erstellen — Module reloaden."""
    os.environ["DB_PATH"] = test_db_path
    os.environ["DEV_MODE"] = "true"
    import importlib, database
    importlib.reload(database)
    # ... alle Router reloaden ...
    import main; importlib.reload(main)
    return main.app

@pytest.fixture(scope="session")
def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app)
```

##### Pro-Endpoint-Test-Pattern

Pro generiertem Endpoint werden Tests geschrieben für:
- **List**: Default, Pagination, Filter, Sort, Invalid-Sort (SQL-Injection), Page-Size-Limit (422)
- **Get**: Existing (mit Relations), Nonexistent (404), Related-Data-Consistency
- **Create**: Success, Duplicate (409), Minimal-Fields, All-Fields
- **Update**: Success (mit History-Entry), No-Changes, Nonexistent (404)
- **Delete**: Soft-Delete (boolActive=0), Nonexistent (404), Excluded-from-active
- **Status-Transitions**: Vorwärts, Rückwärts, GELOE (keine Transition), Nonexistent (404)

##### Automatisierung

Bei Code-Generierung wird automatisch eine `tests/`-Verzeichnis generiert:
- `conftest.py` — DB-Kopie + TestClient + Sample-Data-Fixtures
- `test_{router_name}.py` — Pro Router eine Test-Datei mit obigem Pattern
- `pytest.ini` — Konfiguration (testpaths, addopts, filterwarnings)

### 16.7 DB-Anti-Pattern-Bibliothek (aus AVS-Testdurchlauf)

Aus dem AVS-Testdurchlauf identifizierte Anti-Patterns, die die Code-Generierung vermeiden muss:

##### 1. `last_insert_rowid()` auf falscher Connection

```python
# ❌ FALSCH: execute() öffnet eigene Connection, last_insert_rowid() auf neuer Connection = 0
execute('INSERT INTO ...', params)
rea_id = query_one('SELECT last_insert_rowid() as id')["id"]  # → 0!

# ✅ RICHTIG: cursor.lastrowid in derselben Transaktion
with get_db() as conn:
    cursor = conn.execute('INSERT INTO ...', params)
    rea_id = cursor.lastrowid  # → korrekte ID
```

##### 2. SQL-Injection durch dynamische Spaltennamen

```python
# ❌ FALSCH: Sort-Spalte direkt aus User-Input
sql = f'SELECT * FROM t ORDER BY "{sort_by}"'  # SQL-Injection!

# ✅ RICHTIG: Whitelist-Validierung
VALID_SORT_COLS = {"id", "name", "status", "date"}
if sort_by not in VALID_SORT_COLS:
    sort_by = "id"
```

##### 3. Boolean-Speicherung (Access-Kompatibilität)

Access speichert Booleans als String `"True"`/`"False"` oder Integer `1`/`0`/`-1`. WHERE-Clauses müssen alle Formate abdecken:
```sql
WHERE ("boolActive" = "True" OR "boolActive" = 1 OR "boolActive" = -1)
```

##### 4. Connection-Leaks

```python
# ❌ FALSCH: Connection nicht geschlossen bei Exception
conn = sqlite3.connect(DB_PATH)
rows = conn.execute(sql).fetchall()  # Bei Exception: Connection leaked

# ✅ RICHTIG: contextmanager schließt automatisch
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
```

##### Automatisierung

Diese Anti-Patterns werden als statische Checks bei der Code-Generierung angewendet. Generierter Code wird gegen diese Bibliothek validiert before er als `verifiziert` markiert wird.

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

#### 18.9.7 VBA→Python Geschäftslogik-Migration

Aus dem AVS-Testdurchlauf validiert: VBA-Module (z.B. `mdlUtilConvertGainVersionName`, 139 Zeilen) werden nicht nur als `code`-Objekte importiert, sondern **konkret nach Python migriert** — mit Testabdeckung gegen die Original-Output.

##### Migrations-Pattern

```
1. VBA-Function identifizieren (aus COM-Extraktion §18.12)
   → mdlUtilConvertGainVersionName(strConvertDirection, strVersion) As String

2. Python-Äquivalent schreiben
   → version_utils.py: convert_gain_version(direction, version) -> str | None

3. Test gegen Original-Output
   → VBA Test()-Funktion gibt bekannte Ein-/Ausgaben:
     A123456 → A1.23.56, A10305 → A1.3.5, A10000 → A1.0.0
   → Python-Test validiert dieselben Cases

4. Edge-Cases abdecken
   → Ungültige Versionen (falsche Länge, falscher Prefix) → None
   → Leading Zeros (A10003 → A1.0.3, nicht A1.00.03)
   → Beide Richtungen (Fusr2Short + Short2Fusr)

5. Traceability-Link
   → Link-Typ "ersetzt": Python version_utils.py ← ersetzt ← VBA mdlUtilConvertGainVersionName
```

##### Automatisierung

Die KI erkennt VBA-Module mit `Function ... As <Type>`-Signatur und schlägt automatisch eine Python-Migration vor. VBA-Module mit einer `Test()`-Sub (die bekannte Ein-/Ausgaben enthält) werden automatisch zu Python-Test-Cases konvertiert.

##### Endpoint

| Endpoint | Zweck |
|---|---|
| `POST /api/objekte/{code_id}/migriere-vba` | Startet VBA→Python Migration für ein code-Objekt |

##### Voraussetzungen

- COM-Extraktion muss durchgeführt sein (§18.12) — VBA-Code muss als `code`-Objekt vorliegen
- VBA-Modul muss eine erkennbare Function-Signatur haben
- Bei `Test()`-Sub: bekannte Ein-/Ausgaben werden extrahiert und als Test-Cases generiert

#### 18.9.8 Report-Generierung

Aus dem AVS-Testdurchlauf: 56 Access-Reports wurden zu einem parametrischen Report-Endpoint migriert. Das Pattern ist generisch anwendbar.

##### Pattern

Access-Reports haben typischerweise 3 Varianten pro Dimension:
- **List** — Tabellarische Übersicht (alle Felder)
- **Short** — Kompakte Liste (nur Schlüsselfelder)
- **Detail** — Vollständige Einzelsatz-Ansicht

Dimensionen: Nach AFo-ID, Gruppe, Anforderer, Sponsor, Version, Status, Verantwortlich (Dev/STest), Technische AFos, Aktuelle/Abgelaufene, Patch/Hotfix, VCL.

##### Generierter Endpoint

```
GET /api/reports                    → Report-Katalog (alle verfügbaren Reports)
GET /api/reports/{report_id}        → Report generieren (?variant=list|short|detail&format=pdf|csv)
GET /api/reports/{report_id}/count  → Eintragsanzahl vorab (für Preview)
```

##### Automatisierung

Bei Access-Import werden Reports als `prozess`-Objekte importiert (§18.9.2). Die KI leitet daraus ab:
- Report-ID (aus Report-Namen: `rptGroupList` → `group`, Variante `list`)
- Dimension (aus Report-Namen: Group, Requester, Sponsor, Version, ...)
- Varianten (aus Report-Namen-Suffix: List, Short, Detail)
- Filter-Parameter (aus verknüpften Queries)

Generiert werden:
- `routers/reports.py` — parametrischer Report-Router
- PDF-Generierung via reportlab (SimpleDocTemplate, Table, TableStyle)
- CSV-Generierung (Semikolon-Delimiter, deutsches Format)

#### 18.9.9 History-Browser

Aus dem AVS-Testdurchlauf: 8 History-Tabellen (`*History`-Suffix) wurden zu einem browsbaren History-System migriert.

##### Pattern

Access-Datenbanken tracken Änderungen oft über dedizierte History-Tabellen:
- `tblRequestHistory` — Änderungen an `tblRequest`
- `tblRealisationPartHistory` — Änderungen an `tblRealisationPart`
- `tblApplicationHistory` — Änderungen an `tblApplication`
- etc.

Schema: `{Haupttabelle}History` hat denselben PK wie die Haupttabelle plus `dateModification`, `strWho`, `strField`, `strDescription`, `strValue`, `strOldValue`.

##### Generierter Endpoint

```
GET /api/history/{entity_type}              → Browse mit Filter (entity_id, field, who, date_from/to)
GET /api/history/{entity_type}/{entity_id}  → Detail-History für eine Entity
GET /api/history/summary                   → Aggregierte Counts, Top-User, Recent-Changes
```

##### Automatisierung

Bei Schema-Extraktion (§18.10) werden `*History`-Tabellen erkannt. Die KI leitet ab:
- `HISTORY_MAP`: Haupttabelle → (History-Tabelle, PK-Spalte)
- `add_history_entry()`: Event-Tracking bei INSERT/UPDATE/DELETE
- Browse-Endpoints mit Filterung und Pagination
- Summary-Endpoint mit aggregierten Statistiken

Generiert werden:
- `history.py` — History-Helper (add_history_entry, get_history)
- `routers/history_browser.py` — Browse/Filter/Detail/Summary Endpoints
- SQLAlchemy Event-Listener (automatisches History-Tracking bei UPDATE/INSERT)

#### 18.9.10 Soft-Delete-Pattern

Aus dem AVS-Testdurchlauf: AFos werden nicht hart gelöscht, sondern über `boolActive=0` deaktiviert.

##### Pattern

```python
# Statt: DELETE FROM "tblRequest" WHERE "strAfoId" = ?
# Soft-Delete:
UPDATE "tblRequest" SET "boolActive" = 0 WHERE "strAfoId" = ?

# List-Endpoint hat active_only-Parameter (Default: True):
WHERE ("boolActive" = "True" OR "boolActive" = 1 OR "boolActive" = -1)

# Test-Case verifiziert:
# 1. Gelöscht → nicht in active-only-Liste
# 2. Gelöscht → sichtbar in active_only=false-Liste
```

##### Automatisierung

Bei Code-Generierung erhält jedes generierte Modell automatisch:
- `boolActive` Feld (Default: True/1)
- Delete-Endpoint setzt `boolActive=0` (niemals `DELETE FROM`)
- List-Endpoint hat `active_only` Query-Parameter (Default: True)
- Test-Case: gelöscht → excluded from active, included in inactive

##### Boolean-Speicherung

Access-Datenbanken speichern Booleans als String `"True"`/`"False"` oder als Integer `1`/`0`/`-1`. Die generierte Code muss alle drei Formate in WHERE-Clauses abdecken:
```sql
WHERE ("boolActive" = "True" OR "boolActive" = 1 OR "boolActive" = -1)
```

#### 18.9.11 Legacy-Schema-Workarounds

Aus dem AVS-Testdurchlauf: Access-Schema haben oft kaputte Primärschlüssel (z.B. `strAfoId` als alleiniger PK in `tblCountry` — nur ein Land pro AFo möglich, obwohl semantisch eine 1:n-Beziehung intended).

##### Erkennung

Ein Legacy-PK liegt vor, wenn:
- PK ist kein AutoNumber/Integer, sondern ein String/Text-Feld
- PK ist gleichzeitig Foreign Key zu einer anderen Tabelle
- Tabelle hat keine eigene ID-Spalte

##### Strategie

Bei Legacy-PKs werden INSERTs zu Upserts:
```python
# Statt: INSERT INTO "tblCountry" ("strCountry", "strAfoId") VALUES (?, ?)
# Upsert:
existing = query_one('SELECT 1 FROM "tblCountry" WHERE "strAfoId" = ?', (afo_id,))
if existing:
    execute('UPDATE "tblCountry" SET "strCountry" = ? WHERE "strAfoId" = ?', (country, afo_id))
else:
    execute('INSERT INTO "tblCountry" ("strCountry", "strAfoId") VALUES (?, ?)', (country, afo_id))
```

##### Warning bei Import

Bei Schema-Extraktion wird eine Warning ausgegeben:
```
⚠ Legacy PK detected: tblCountry has strAfoId as sole PK (FK to tblRequest).
  Single-row tables may lose data on INSERT. Using upsert strategy.
```

##### Automatisierung

Die KI erkennt Legacy-PKs aus dem extrahierten Schema und generiert automatisch Upsert-Helper für betroffene Tabellen.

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


### 18.16 Phasierter Datenbank-Import (§18.10 — IMPLEMENTIERT)

Große Datenbank-Dateien (.accdb/.mdb) werden nicht in einem Sidecar-Call analysiert, sondern **phasiert**:

#### Flow

```
Datei-Upload (.accdb/.mdb)
  → Datei speichern + Wurzel-Objekt anlegen
  → Schema extrahieren (lokal via mdbtools, kein LLM)
      - mdb-tables -1: Tabellen auflisten
      - mdb-schema: Spalten + Typen
      - mdb-export: Zeilenzahlen
  → Theme-Gruppen generisch ableiten:
      - tblSelection* → "Stammdaten & Domänenmodell"
      - *History → Historie (zugeordnet zu Haupt-Theme)
      - qry* → "Auswertungen & Reporting"
      - Rest → Kern-Entitäten (nach Fremdschlüssel-Beziehungen gruppiert)
  → Kind-Objekte (Typ: konzept) pro Theme-Gruppe anlegen
  → Sequenzielle Sidecar-Calls pro Kind:
      Call 1: "Analysiere Stammdaten-Tabellen [list], erstelle Konzept"
      Call 2: "Analysiere Anforderungs-Tabellen [list], erstelle Konzept"
      ...
  → Nach jedem Call: Kind-Status updaten (verarbeitung → fertig/fehler)
  → Wurzel-Status: "fertig" wenn alle Kinder fertig
```

#### Neue API-Endpoints

| Endpoint | Zweck |
|---|---|
| `GET /api/import/{wurzel_id}/schema` | Extrahiertes Schema (Tabellen, Spalten, Rowcounts) |
| `GET /api/import/{wurzel_id}/phasen` | Status aller Phasen-Kinder |

#### Implementierung

- `extrahiere_schema(datei_pfad)` — mdbtools-CLI, lokal im App-Container, kein LLM nötig
- `gruppiere_nach_thema(tabellen)` — generische Theme-Gruppierung (nicht AVS-spezifisch)
- `erstelle_phase_kinder(wurzel_id, schema)` — Kind-Objekte pro Theme
- `sequenzielle_sidecar_calls(wurzel_id, kinder)` — fokussierte A2A-Calls pro Kind
- `_baue_sidecar_nachricht()` — A2A-Nachricht mit Rollen-Instruction, Download-URL, Schema-Info, JWT-Token
- `_generiere_jwt_token()` — Token für Sidecar → App-API-Zugriff

#### Voraussetzungen

- `mdbtools` im App-Container (`apt-get install mdbtools`)
- Sidecar-Approval-Mode: `auto` (für unbegrenzte Terminal-Ausführung)
- A2A-Allow-All: `A2A_ALLOW_ALL_USERS=true` (trusted Docker network)


### 18.17 REA Integration: Generisches Reverse Engineering (§18.11 — IMPLEMENTIERT)

REA (Reverse Engineer Anything) als MCP-Server im Sidecar erweitert den Import über Access-Datenbanken hinaus auf beliebige Ziele:

| Ziel | REA-Tool | Was analysiert wird |
|---|---|---|
| **Websites** (nur URL) | `analyze-website` | Page-Structure, Scripts, Network-Calls, Screenshots |
| **JavaScript/Electron** (.asar, .js) | `analyze-javascript-application` | Module, Imports, IPC, Native-Add-ons |
| **.NET-Assemblies** (.dll, .exe) | .NET-Inspektion | CIL, Metadata, Dependencies |
| **Native Binaries** (.exe, .dll, .so) | Ghidra/Hopper/IDA (optional) | Pseudocode, Assembly, Calls |
| **Netzwerk-Captures** (.har) | HAR-Analyse | Requests, Responses, Payloads |
| **Quellcode-Verzeichnis** | Static Analysis | Module, Copy-Books, Programme (z.B. Natural) |

#### Neue API-Endpoints

| Endpoint | Zweck |
|---|---|
| `POST /api/import/url` | URL → Sidecar nutzt REA `analyze-website` |
| `POST /api/import/quellcode` | Quellcode-Pfad → Sidecar nutzt REA Static Analysis |

#### Integration

- REA-Endungen in `ERLAUBTE_ENDUNGEN`: `.exe`, `.dll`, `.asar`, `.js`, `.har`, `.so`, `.dylib`
- `_baue_rea_nachricht()` — REA-spezifische A2A-Nachrichten mit Ziel-URL/Pfad + Analyse-Instruction
- REA MCP-Server im Sidecar: `npx -y rea-agents@latest mcp`
- Ghidra optional für native Binaries (JS/.NET/Website funktioniert ohne)


### 18.18 win32com Access Forms/Reports/VBA (§18.12 — IMPLEMENTIERT)

mdbtools extrahiert Tabellen, Spalten und Daten, aber **nicht** Forms, Reports, Macros, VBA-Module und Relations (gesperrt in MSysObjects). Diese werden über Windows COM extrahiert:

#### COM-Extraktion (`extrahiere_access_com.py`)

```python
access = win32com.client.Dispatch("Access.Application")
access.OpenCurrentDatabase(accdb_pfad)
# Forms, Reports, Macros, VBA-Module, Relations
```

#### Neue API-Endpoints

| Endpoint | Zweck |
|---|---|
| `POST /api/import/{wurzel_id}/com-extras` | Triggert COM-Extraktion auf dem Host |
| `GET /api/import/{wurzel_id}/com-extras` | Gibt Forms/Reports/VBA/Relations zurück |

#### Voraussetzungen

- **Microsoft Access installiert** auf dem Windows-Host (für COM-Dispatch)
- `pip install pywin32` auf dem Host
- COM läuft **nicht im Docker-Container** — graceful degradation (nur mdbtools)
- VBA-Code-Extraktion optional (kann sehr groß sein)


### 18.19 Unified Multi-Input Import (§18.13 — IMPLEMENTIERT)

Redesign des Imports: Mehrere Dateien/URLs in einem Upload erzeugen **ein gemeinsames Projekt** statt einzelner Projekte pro Datei. Das Tool erkennt Input-Typen und leitet die Analyse-Strategie ab.

#### Input-Typ-Erkennung

| Input-Typ | Erkennung | Rolle |
|---|---|---|
| `access_db` | `.accdb`, `.mdb` | Primär: Datenbank-Struktur + Daten |
| `source_code` | `.py`, `.js`, `.ts`, `.nat`, `.bas`, `.java`, `.cs`, `.go`, `.rb` | Primär: Quellcode-Analyse |
| `specification` | `.pdf`, `.docx`, `.md`, `.txt` | Sekundär: Anforderungen/Spec |
| `archive` | `.zip`, `.tar`, `.tar.gz` | Container: entpacken, rekursiv erkennen |
| `url` | URL-String | Primär: Website-RE (REA) |
| `binary` | `.exe`, `.dll`, `.so`, `.dylib` | Primär: Binary-RE (REA) |
| `electron` | `.asar` | Primär: Electron-RE (REA) |
| `data` | `.csv`, `.json`, `.xlsx`, `.xml` | Sekundär: Daten-Kontext |
| `sql` | `.sql` | Sekundär: Schema-Kontext |
| `image` | `.png`, `.jpg`, `.webp` | Sekundär: UI-Screenshots/Design |

#### Strategie-Ableitung

| Kombination | Strategie | Kinder |
|---|---|---|
| `access_db` allein | §18.10 phasiert (mdbtools) | Schema, Stammdaten, Entitäten |
| `access_db` + `specification` | §18.10 + Spec-Abgleich | + "Spec vs. Implementation" |
| `source_code` allein | REA/Static Analysis | Module, Abhängigkeiten, Architektur |
| `source_code` + `specification` | REA + Spec-Abgleich | + "Spec vs. Implementation" |
| `url` allein | REA Website-Analysis | Frontend, API, Scripts, Network |
| `url` + `specification` | REA + Spec-Abgleich | + "Spec vs. Implementation" |
| `binary` allein | REA Native (Ghidra) | Pseudocode, Dependencies |
| `access_db` + `source_code` | DB + Code → Full-Stack-RE | DB-Kinder + Code-Kinder + "Data-Flow" |

#### Neue API-Endpoints

| Endpoint | Zweck |
|---|---|
| `POST /api/import` | Multi-File → 1 Wurzel (Unified) |
| `POST /api/import/mixed` | Files + URL + Spec in einem Request |
| `POST /api/import/url` | URL allein (mit optionalen Spec-Files) |
| `POST /api/import/quellcode` | Quellcode-Verzeichnis |

#### Frontend: ImportDialog (Redesign)

- Multi-File-Dropzone (Drag & Drop mehrere Dateien)
- URL-Feld (optional — Website-RE)
- "Spec hinzufügen" Toggle (zweite Upload-Zone für Spezifikationen)
- Echtzeit-Strategie-Vorschau: "Erkannte Inputs: Access-DB (1), Spezifikation (2 PDFs) → Strategie: DB + Spec-Abgleich"
- 1 Upload → 1 Projekt mit thematischen Kindern

#### Breaking Change

`POST /api/import` erstellt nicht mehr pro Datei ein Projekt. Mehrere Dateien in einem Request landen unter **einer Wurzel**. Titel: "Reverse Engineering: {Stamm}".


### 18.20 Benutzerkonten & Zugriffskontrolle (§19 — IMPLEMENTIERT)

#### Auth-System

- **User-Modell:** `users.json` mit id, name, email, passwort_hash (bcrypt), rolle (admin/editor/viewer)
- **JWT-Auth:** HS256, 24h Expiry, Secret in `~/.ki_jwt_secret`
- **Login/Register:** `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- **Auth-Middleware:** Alle `/api/` Endpoints benötigen JWT (außer `/api/auth/*`, `/api/health`, `/api/typen`)
- **Dev-Modus:** Ohne registrierte User läuft die App ohne Auth (für Tests/frische Installation)

#### Zugriffskontrolle

- **Projekt-JSON:** `owner` (user_id) + `mitglieder` (list of {user_id, rolle})
- **Rollen:** admin (alles), editor (ändern, nicht löschen), viewer (nur lesen)
- **Baum-Filter:** User sieht nur Projekte wo er Owner oder Mitglied ist
- **Altbestand:** Objekte ohne Projekt-JSON bleiben sichtbar (Dev-Kompatibilität)

#### Kollaboration mit echten Usern

- **WebSocket-Auth:** JWT im WS-Handshake (query-param `?token=`)
- **Presence:** Echte User-ID + Name + deterministische Farbe (hash → hue)
- **Remote-Cursor:** Farbiger Cursor mit User-Name Label im Canvas
- **Locking-Indikator:** "Julian bearbeitet K03_S05" (basierend auf Selection)


---


## 19. Skalierung und Last-Handling

### 19.1 Status Quo: Single-Container-Prototyp

Die aktuelle Produktionsumgebung ist ein einzelner Docker-Container auf dem Windows-Host:

```
Cloudflare Tunnel → aistudio-prod:8080 → Uvicorn (1 Worker) → FastAPI → SQLite (File)
```

| Komponente | Aktuelle Konfiguration | Grenze |
|---|---|---|
| **Uvicorn** | 1 Worker, 1 Event Loop (`start_docker.sh`) | Single-Process, kein Multi-Core |
| **FastAPI** | Async (I/O-gebunden) | Framework selbst nicht der Flaschenhals |
| **SQLite** | File-based, pro Request `sqlite3.connect()` (storage.py) | Writes serialisiert — WAL-Mode nicht aktiv |
| **WebSocket (Collab)** | In-Memory `CollabManager`, 1 globale Instanz (collab.py:255) | Alle Connections im RAM eines Prozesses |
| **LLM-Calls** | Synchron mit 300s Timeout (config.py:17), ollama-cloud | 3-5 gleichzeitige Requests, danach Queueing |
| **Docker** | 1 Container, keine `replicas`, keine CPU/RAM-Limits | Keine horizontale Skalierung |
| **Cloudflare Tunnel** | TLS + DDoS-Schutz | Hält Angriffe ab, tunnelt aber alles auf 1 Container |
| **Rate Limiting** | ❌ nicht vorhanden | Fluten der API möglich |
| **Auth/Session** | ❌ nicht vorhanden | Jeder kann alles |

### 19.2 Belastungsgrenzen (gemessen an der aktuellen Architektur)

| Last-Szenario | Kapazität | Bottleneck |
|---|---|---|
| Gleichzeitiges Lesen/Browsen | ~50-100 User | Kein Problem — statische Files + SQLite-Reads sind schnell |
| Gleichzeitiges Editieren (WebSocket) | ~20-50 aktive Clients | In-Memory-Broadcast O(n), SQLite-Write-Serialisierung |
| Gleichzeitige LLM-Chat-Requests | ~3-5 | 300s Timeout blockiert Async-Queue, ollama-cloud-Kapazität |
| Code-Generierung (16K Token) | 1-2 gleichzeitige | Extrem langsam, blockiert jeweils den LLM-Call |

### 19.3 Skalierungs-Phasen

Die Skalierung erfolgt in drei Phasen — jede Phase hebt eine spezifische Grenze auf, ohne die vorherige zu brechen.

#### Phase 1: Vertical Scale (Quick Wins, ~1 Tag)

Minimaler Aufwand, maximale Wirkung. Hebt die Grenze auf ~100-200 gleichzeitige User.

**1a. Uvicorn Multi-Worker:**

```sh
# start_docker.sh — ersetze:
exec uvicorn backend.main:app --host 0.0.0.0 --port 80
# durch:
exec uvicorn backend.main:app --host 0.0.0.0 --port 80 --workers 4
```

Problem: Der in-Memory `CollabManager` (collab.py:255) funktioniert nicht mit mehreren Workern — jeder Worker hat seine eigene Instanz. Broadcasts erreichen nur Clients im gleichen Worker.

Lösung: **Redis Pub/Sub als WebSocket-Backplane** (siehe Phase 2). Bis dahin: `--workers 1` beibehalten und nur Phase 1b/1c umsetzen.

**1b. SQLite WAL-Mode:**

```python
# storage.py — nach jedem sqlite3.connect():
con = sqlite3.connect(INDEX_DB)
con.execute("PRAGMA journal_mode=WAL")   # concurrent reads während writes
con.execute("PRAGMA busy_timeout=5000")   # 5s warten statt sofort SQLITE_BUSY
```

WAL (Write-Ahead Logging) erlaubt gleichzeitige Reads und Writes — löst die Write-Serialisierung für bis zu ~50 gleichzeitige Schreiber. Ohne WAL blockiert jeder Write alle Reads.

**1c. Rate Limiting für LLM-Endpoints:**

```python
# main.py — slowapi Middleware
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter

@app.post("/api/objekte/{oid}/chat")
@limiter.limit("10/minute")          # max 10 Chat-Requests pro User/Minute
async def objekt_chat(oid: str, ...): ...

@app.post("/api/objekte/{oid}/verfeinern")
@limiter.limit("5/minute")           # Verfeinerung ist teurer
async def verfeinern(oid: str, ...): ...

@app.post("/api/objekte/{oid}/code-generieren")
@limiter.limit("2/minute")           # Code-Gen ist am teuersten
async def code_generieren(oid: str, ...): ...
```

Verhindert, dass ein einzelner User die LLM-Queue blockiert. `slowapi` ist eine FastAPI-kompatible Rate-Limiter-Library (in-memory, pro-Worker — für Multi-Worker siehe Phase 2).

**1d. Docker Resource-Limits:**

```yaml
# docker-compose.yml — ergänze:
services:
  aistudio-prod:
    deploy:
      resources:
        limits:
          cpus: '4'
          memory: 4G
        reservations:
          cpus: '2'
          memory: 2G
```

Verhindert, dass der Container den Host lahmlegt (Hermes, andere Container).

#### Phase 2: Horizontal Scale (Mittelfristig, ~3-5 Tage)

Hebt die Grenze auf ~500-1000 gleichzeitige User. Voraussetzung: Auth/Session-Management (sonst macht Skalierung keinen Sinn).

**2a. PostgreSQL statt SQLite:**

SQLite ist für Prototypen ideal, hat aber architektonische Limits:
- Write-Serialisierung auch im WAL-Mode bei hohen Write-Raten
- Keine Connection-Pooling (jeder Request öffnet eine neue Datei-Connection)
- Keine Netzwerk-Datenbank (Container muss Datei lokal haben)

Migration:

```yaml
# docker-compose.yml — neuer Service:
services:
  aistudio-prod-db:
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_DB: ki_entwicklung
      POSTGRES_USER: ki_app
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    volumes:
      - aistudio-prod-pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ki_app"]
      interval: 30s
      timeout: 10s
      retries: 3
    networks:
      - shared-ai-net

  aistudio-prod:
    depends_on:
      aistudio-prod-db:
        condition: service_healthy
    environment:
      - DATABASE_URL=postgresql://ki_app@aistudio-prod-db/ki_entwicklung
```

Backend-Änderung: `storage.py` nutzt `DATABASE_URL` env var. Fallback auf SQLite für lokale Entwicklung (`start.sh` ohne Docker). Schema-Migration via Alembic oder SQL-Skript.

Die Flat-File-Objekte (`data/objekte/<id>/objekt.json`) bleiben erhalten — PostgreSQL ersetzt nur den **Index** (storage.py: `INDEX_DB`). Die Objekt-JSONs sind kanonisch, der Index ist abgeleitet (§8). Das macht die Migration inkrementell: erst Index migrieren, Flat-Files unangetastet.

**2b. Redis als WebSocket-Backplane + Rate-Limiter-Store:**

```yaml
# docker-compose.yml:
services:
  aistudio-prod-redis:
    image: redis:7-alpine
    restart: unless-stopped
    networks:
      - shared-ai-net
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 30s
      timeout: 5s
      retries: 3
```

WebSocket-Backplane — jeder Worker published Broadcasts auf einen Redis-Channel, alle Worker subscriben und leiten an ihre lokalen Clients weiter:

```python
# collab.py — Redis-backed CollabManager
import redis.asyncio as redis

class RedisCollabManager(CollabManager):
    def __init__(self, redis_url: str):
        super().__init__()
        self._redis = redis.from_url(redis_url)
        self._pubsub = None

    async def start(self):
        """Beim App-Startup: Redis-Subscription starten."""
        self._pubsub = self._redis.pubsub()
        await self._pubsub.subscribe("collab:broadcast")
        asyncio.create_task(self._listen_redis())

    async def _listen_redis(self):
        """Broadcasts von anderen Workern empfangen und lokal verteilen."""
        async for msg in self._pubsub.listen():
            if msg["type"] == "message":
                data = json.loads(msg["data"])
                projekt_id = data["projekt_id"]
                nachricht = data["nachricht"]
                # Lokale Clients in diesem Worker bedienen
                raum = self._raum(projekt_id)
                for client in raum["clients"]:
                    if client is not data.get("exclude_ws"):  # kann nicht serialisiert werden
                        try:
                            await client.send_json(nachricht)
                        except Exception:
                            pass

    async def broadcast(self, projekt_id: str, nachricht: dict, exclude=None):
        """Statt lokal zu broadcasten: auf Redis publishen (alle Worker bekommen's)."""
        await self._redis.publish("collab:broadcast", json.dumps({
            "projekt_id": projekt_id,
            "nachricht": nachricht,
        }))
        # Lokal auch direkt (weniger Latenz für Same-Worker-Clients)
        await super().broadcast(projekt_id, nachricht, exclude)
```

Jetzt sind `--workers 4` (oder mehr) möglich — jeder Worker bedient seine eigenen WebSocket-Clients, Broadcasts gehen über Redis an alle.

Rate-Limiter: `slowapi` mit Redis-Storage statt In-Memory:

```python
from slowapi.contrib.redis import RedisLimiter

limiter = RedisLimiter(key_func=get_remote_address, redis_url="redis://aistudio-prod-redis:6379")
```

Jetzt sind Rate-Limits global über alle Worker hinweg gültig.

**2c. Auth/Session-Management:**

Ohne Auth macht horizontale Skalierung keinen Sinn — jeder kann alles, und Rate-Limits können umgangen werden (verschiedene IPs).

Minimaler Auth-Layer:

```python
# auth.py — neu
from fastapi import Depends, HTTPException, Header
import hmac, hashlib, time

# Session-Token = HMAC(User-ID + Timestamp, SECRET)
# Token in app/.env: KI_SESSION_SECRET
# Frontend schickt Token im Authorization-Header

async def require_auth(authorization: str = Header(...)):
    token = authorization.removeprefix("Bearer ").strip()
    if not validate_token(token):
        raise HTTPException(401, "Nicht authentifiziert")
    return decode_user(token)
```

Für AHD-Integration: OAuth2/OIDC gegen AHD-AD (Active Directory Federation Services). Das ist ein separater Workstream, nicht Teil der App-Entwicklung selbst.

**2d. LLM-Request-Queue (Celery oder RQ):**

Aktuell blockieren LLM-Calls den Async-Event-Loop für bis zu 300s. Mit einem Background-Worker-Queue werden LLM-Requests asynchron verarbeitet:

```yaml
# docker-compose.yml — neuer Worker-Service:
services:
  aistudio-prod-worker:
    image: juliandodenhoff/aistudio-prod:latest
    command: ["celery", "-A", "backend.tasks", "worker", "--concurrency=4"]
    depends_on:
      aistudio-prod-redis:
        condition: service_healthy
    environment:
      - CELERY_BROKER_URL=redis://aistudio-prod-redis:6379/0
```

```python
# tasks.py — neu
from celery import Celery

celery = Celery("ki_entwicklung", broker="redis://aistudio-prod-redis:6379/0")

@celery.task
def llm_chat(objekt_id: str, nachricht: str, user: str) -> dict:
    """LLM-Call im Background-Worker — blockiert nicht den API-Server."""
    # ... existing chat logic ...
    return {"antwort": "...", "modell": "..."}

# main.py — Endpoint wird polling-basiert:
@app.post("/api/objekte/{oid}/chat")
async def objekt_chat(oid: str, body: ChatRequest):
    task = llm_chat.delay(oid, body.nachricht, body.user)
    return {"task_id": task.id, "status": "queued"}

@app.get("/api/tasks/{task_id}")
async def task_status(task_id: str):
    result = celery.AsyncResult(task_id)
    if result.ready():
        return {"status": "done", "result": result.result}
    return {"status": "pending"}
```

Frontend: WebSocket oder Polling für Task-Status. Das entlastet den API-Server vollständig — er gibt nur noch Tasks ab und fragt Status ab, statt 300s zu blockieren.

#### Phase 3: Enterprise Scale (Langfristig, AHD-Ausrollung)

Für AHD-breite Ausrollung (100+ User, mehrere Abteilungen) sind weitere Maßnahmen nötig:

**3a. Reverse Proxy (Traefik):**

```yaml
# docker-compose.yml — Traefik davor:
services:
  traefik:
    image: traefik:3.0
    command:
      - --providers.docker=true
      - --entrypoints.web.address=:80
      - --entrypoints.websecure.address=:443
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    networks:
      - shared-ai-net

  aistudio-prod:
    # KEINE ports: — nur über Traefik
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.aistudio-prod.rule=Host(`ki-entwicklung.julyve.de`)"
      - "traefik.http.routers.aistudio-prod.tls=true"
      - "traefik.http.services.aistudio-prod.loadbalancer.server.port=80"
```

Ersetzt Cloudflare Tunnel (oder ergänzt ihn — Tunnel kann auch auf Traefik routen). Vorteil: TLS-Terminierung, Load-Balancing zwischen mehreren App-Containern, automatische Let's-Encrypt-Zertifikate.

**3b. Multiple App-Replicas:**

```yaml
  aistudio-prod:
    deploy:
      replicas: 3
    # Traefik load-balanced zwischen den 3 Replicas
```

Voraussetzung: Phase 2 (PostgreSQL + Redis + Auth) ist vollständig umgesetzt. Mit SQLite und In-Memory-WebSocket würden Replicas auseinanderdriften.

**3c. LLM-Request-Queue mit Prioritäten:**

```python
# Celery mit Priority-Queues:
@celery.task(queue="chat")          # interaktive Chats, hohe Priorität
def llm_chat(...): ...

@celery.task(queue="codegen")       # Code-Generierung, niedrige Priorität
def llm_codegen(...): ...

@celery.task(queue="verfeinern")    # Verfeinerung, mittlere Priorität
def llm_verfeinern(...): ...
```

Chat-Requests werden priorisiert (User wartet), Code-Generierung läuft im Hintergrund. Mit `--concurrency=4` pro Queue und separaten Worker-Containern kann die LLM-Kapazität skaliert werden, unabhängig von der API-Server-Kapazität.

**3d. Monitoring & Observability:**

```yaml
# docker-compose.yml — Prometheus + Grafana:
services:
  prometheus:
    image: prom/prometheus
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml:ro
    networks: [shared-ai-net]

  grafana:
    image: grafana/grafana
    ports: ["3001:3000"]
    networks: [shared-ai-net]
```

FastAPI Prometheus-Metrics (`prometheus-fastapi-instrumentator`):

```python
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)
```

Metriken: Request-Latenz pro Endpoint, WebSocket-Connection-Count, LLM-Request-Queue-Tiefe, SQLite/Postgres-Query-Latenz, Error-Rate. Alerts bei: Queue-Tiefe > 10, Latenz > 5s, Error-Rate > 1%.

### 19.4 Implementierungs-Reihenfolge

```
Phase 1 (Quick Wins)     Phase 2 (Horizontal)    Phase 3 (Enterprise)
~~~~~~~~~~~~~~~~~~~~~    ~~~~~~~~~~~~~~~~~~~~~    ~~~~~~~~~~~~~~~~~~~~
1b. SQLite WAL-Mode  ──→ 2a. PostgreSQL       ──→ 3a. Traefik
1c. Rate Limiting    ──→ 2b. Redis Backplane  ──→ 3b. Multiple Replicas
1d. Docker Limits    ──→ 2c. Auth/Sessions    ──→ 3c. Priority Queues
                        2d. LLM Task Queue    ──→ 3d. Monitoring
                        1a. Uvicorn --workers
                           (erst nach 2b!)
```

**Abhängigkeiten:**
- `--workers N` (1a) erst **nach** Redis-Backplane (2b) — sonst brechen WebSocket-Broadcasts
- PostgreSQL (2a) ist Voraussetzung für Multiple Replicas (3b)
- Auth (2c) ist Voraussetzung für alles in Phase 3 — ohne Auth kann jeder User alles, Rate-Limits sind umgehbar
- LLM Task Queue (2d) ist der größte Hebel für wahrgenommene Performance: User warten nicht mehr auf blockierende Requests, sondern sehen "Wird generiert..." mit Polling-Status

### 19.5 Kapazitäts-Schätzung nach Phase

| Phase | Gleichzeitige User | Aktive Editoren | LLM-Requests/min | Aufwand |
|---|---|---|---|---|
| Status Quo | 50-100 | 20-50 | 3-5 | — |
| Phase 1 | 100-200 | 50-100 | 10-20 (rate-limited) | ~1 Tag |
| Phase 2 | 500-1000 | 200-500 | 50-100 (gequeued) | ~3-5 Tage |
| Phase 3 | 1000+ | 500+ | 200+ (priorisiert) | ~1-2 Wochen |

### 19.6 Was NICHT skaliert werden muss

- **Flat-File-Objekte** (`data/objekte/<id>/objekt.json`): File-Storage skaliert für Tausende Objekte problemlos. Erst bei Millionen Objekten wäre ein Object-Store (S3/MinIO) nötig.
- **Frontend (React/Vite)**: Static Files, von FastAPI served. CDN (Cloudflare) cached die bereits. Kein App-Server nötig.
- **Cloudflare Tunnel**: Skaliert automatisch, kein Config-Aufwand.
- **Templates**: Werden einmal beim Start geladen und im Memory gehalten. Keine DB-Last.

---


## 19.7 SSO mit julyve.de (implementiert 28.10.2026)

Die KI-Entwicklung ist das **Portal** der Julyve-Plattform. Login erfolgt über SSO von julyve.de, nicht direkt in der App.

### SSO-Flow

```
User klickt "Portal öffnen" auf julyve.de
  → Wenn eingeloggt: Redirect zu ki-entwicklung.julyve.de
  → Frontend ruft GET /api/auth/sso auf
  → Backend liest julyve_user Cookie (base64 JSON: {id, email, first_name, last_name})
  → Sucht User per Email in users.json
  → Wenn existiert: JWT ausstellen
  → Wenn nicht existiert: Auto-Provisioning (random password, verified=true)
  → Frontend speichert JWT → User ist eingeloggt
```

### Endpoints

| Endpoint | Methode | Beschreibung |
|----------|---------|--------------|
| `/api/auth/sso` | GET | Liest julyve_user Cookie, erstellt/findet User, gibt JWT |
| `/api/auth/register` | POST | Direkte Registrierung (für Nicht-SSO-Zugriff) |
| `/api/auth/login` | POST | Direkter Login (für Nicht-SSO-Zugriff) |
| `/api/auth/verify` | GET | JWT verifizieren |
| `/api/auth/me` | GET | Aktuelle User-Daten |

**Primärer Login-Weg:** SSO über julyve.de. Direkte Registrierung/Login in der App nur für Edge-Cases.

### Cookie

- Name: `julyve_user`
- Format: base64-kodiertes JSON
- Domain: `.julyve.de` (gilt für alle Subdomains)
- HttpOnly: ja (nicht per JS lesbar)
- Inhalt: `{id, email, first_name, last_name}`
- gesetzt von: julyve.de (Directus) nach Login

---

## 19.8 Stripe Integration (implementiert 28.10.2026)

Die KI-Entwicklung empfängt Stripe-Webhooks von julyve.de, um Abo-Status und Token-Credits zu synchronisieren.

### Webhook-Endpoint

`POST /api/stripe/webhook` — Empfängt Stripe-Events, verifiziert Signatur, aktualisiert User-Daten.

### Verarbeitete Events

| Event | Aktion |
|-------|--------|
| `checkout.session.completed` | User finden/erstellen, Tier setzen, Credits setzen |
| `customer.subscription.updated` | Tier aktualisieren, Credits anpassen |
| `customer.subscription.deleted` | Tier auf "kostenlos", Credits auf 20 |

### Abo-Tiers & Token-Credits

| Tier | Credits/Monat | Stripe Price ID |
|------|---------------|-----------------|
| kostenlos | 20 | — |
| starter | 200 | price_1UVeqVFj4QNEREuL45dJyWdo |
| professional | 600 | price_1UVeqWFj4QNEREuLScsjz5dn |
| business | 1.800 | price_1UVeqWFj4QNEREuLLUNVWwba |
| enterprise | 5.000 | price_1UVeqXFj4QNEREuLDwjoKfof |

### User-Daten-Erweiterung

`users.json` Einträge erweitert um:
```json
{
  "tier": "starter",
  "credits": 200,
  "credits_used": 0,
  "subscription_status": "active"
}
```

### Auto-Provisioning

Wenn ein Stripe-Event für eine Email eintrifft, die noch keinen User hat, wird dieser automatisch erstellt (Tier + Credits aus dem Event).

### Stripe-Webhook-URL

```
https://ki-entwicklung.julyve.de/api/stripe/webhook
```

In Stripe Dashboard als Webhook-Endpoint konfiguriert. Secret in `.env` als `STRIPE_WEBHOOK_SECRET`.

---

## 19.9 LLM-Backend (aktualisiert 31.10.2026)

### Konfiguration

| Parameter | Wert |
|-----------|------|
| OLLAMA_BASE_URL | `https://ollama.com/v1` |
| Default Model | `deepseek-v4.1-flash` |
| Chat Model | `deepseek-v4.1-flash` |
| Verfeinern Model | `deepseek-v4.1-flash` |
| Verfeinern Technisch | `glm-5.3-flash` |
| Codegen Model | `glm-5.3-flash` |
| OpenRouter Fallback | Konfiguriert (glm-5.2 via OpenRouter) |
| OpenRouter API Key | In `.env` |

### Modell-Routing

```
Chat-Requests → deepseek-v4.1-flash
Verfeinerung → deepseek-v4.1-flash
Technische Verfeinerung → glm-5.3-flash
Code-Generierung → glm-5.3-flash
Fallback (bei Fehler) → OpenRouter (glm-5.2)
```

**Keine Kunden-Modellauswahl.** Das System wählt automatisch. ollama-cloud Requests kosten 0€. Nur OpenRouter Fallback wird von Token-Budget abgezogen.

---

## 20. Forum (implementiert 31.10.2026)

Das Forum ist direkt im KI-Entwicklungsprojekt integriert — kein separater Container.

### 20.1 Struktur

- **Kategorien:** Allgemein, Projekte, Support, Feature Requests (geseedt)
- **Threads:** Innerhalb von Kategorien, haben Titel + ersten Post
- **Posts:** Innerhalb von Threads, haben Inhalt + Autor + Zeitstempel

### 20.2 Zugriffskontrolle

- **Lesen:** Öffentlich (kein JWT nötig) — alle Kategorien, Threads, Posts, Suche
- **Schreiben:** Nur eingeloggte User (JWT erforderlich) — neue Threads/Posts erstellen
- **Löschen:** Nur eigener Thread/Post oder Admin

### 20.3 Volltextsuche

- Suche über Thread-Titel + Post-Inhalt (Case-Insensitive Substring-Match)
- Endpoint: `GET /api/forum/suche?q=...`
- Öffentlich zugänglich

### 20.4 Endpoints

| Endpoint | Methode | Auth | Beschreibung |
|-----------|---------|------|-------------|
| `/api/forum/kategorien` | GET | öffentlich | Alle Kategorien |
| `/api/forum/threads` | GET | öffentlich | Threads einer Kategorie |
| `/api/forum/threads/{id}` | GET | öffentlich | Thread mit Posts |
| `/api/forum/threads` | POST | JWT | Neuen Thread erstellen |
| `/api/forum/posts` | POST | JWT | Neuen Post erstellen |
| `/api/forum/threads/{id}` | DELETE | JWT | Thread löschen (eigener/Admin) |
| `/api/forum/posts/{id}` | DELETE | JWT | Post löschen (eigener/Admin) |
| `/api/forum/suche` | GET | öffentlich | Volltextsuche |

### 20.5 Frontend-Integration

- Forum-View im Portal (React/TypeScript)
- Hash-Routing: `ki-entwicklung.julyve.de/#forum` öffnet direkt die Forum-View
- Forum-Button im Dashboard-Header
- Inline-Formulare für neue Threads/Posts
- Suchleiste mit Snippets

### 20.6 Dateien

- `backend/forum.py` — Forum-Modul (CRUD + Suche)
- `backend/main.py` — 8 Forum-Endpoints
- `backend/auth_middleware.py` — GET/HEAD auf /api/forum/ öffentlich
- `frontend/src/Forum.tsx` — Forum-React-Komponente
- `frontend/src/api.ts` — Typen + API-Methoden
- `frontend/src/App.tsx` — view: 'forum', Hash-Routing, zumForum()

---

## 21. Offene Fragen & Geplante Features

### Implementiert (Stand 31.10.2026)

- ✅ §18.1-18.15 — Sidecar, Kanban, A2A, Chat, Modell-Routing, Reverse Engineering, Templates, Branching, Validation, Execution Layer
- ✅ §18.16 — Phasierter Datenbank-Import (mdbtools Schema-Extraktion + Theme-Kinder + sequenzielle Sidecar-Calls)
- ✅ §18.16 Sidecar-Fix — JSON-Response statt JWT-Callback (t_29af0cf9, Sync Test→Prod 15.10.2026): Sidecar schreibt NICHT mehr selbst in die App-API, sondern liefert striktes JSON `{beschreibung, datenmodell_kinder[], entscheidungstabellen[]}` im A2A-Response. Backend validiert via `_validiere_sidecar_json()` und legt Objekte deterministisch an. Fallback auf lokale Analyse (§18.10.2) bei A2A-Fehler.
- ✅ ET-Validator (Argon Tipp 2, t_69d23e92, Sync Test→Prod 15.10.2026) — Deterministische ET-Validierung in `et_validator.py` ohne LLM: Vollständigkeit, Widersprüche, fehlende Else-Regeln. Warnings landen in `data.validation_warnings`, werden im Frontend als Badge angezeigt (EntscheidungstabelleEditor) und bei `verfeinere_objekt` als Arbeitsauftrag in den LLM-Prompt injiziert.
- ✅ §18.17 — REA Integration (Websites, Binaries, .NET, Electron, Quellcode)
- ✅ §18.18 — win32com Access Forms/Reports/VBA Extraktion via COM
- ✅ §18.19 — Unified Multi-Input Import (1 Projekt, Input-Typ-Erkennung, Strategie-Ableitung)
- ✅ §18.20 — Benutzerkonten & Zugriffskontrolle (JWT, Rollen, Projekt-Mitglieder, Kollaboration)
- ✅ §19.7 — SSO mit julyve.de (julyve_user Cookie, Auto-Provisioning, /api/auth/sso) — 28.10.2026
- ✅ §19.8 — Stripe Integration (Webhook, Abo-Tiers, Token-Credits, Auto-Provisioning) — 28.10.2026
- ✅ §19.9 — LLM-Backend aktualisiert (ollama.com/v1, deepseek-v4.1-flash, OpenRouter Fallback aktiv) — 31.10.2026
- ✅ §20 — Forum (Kategorien, Threads, Posts, Volltextsuche, im Portal integriert, Hash-Routing #forum) — 31.10.2026

### Geplant / In Arbeit

- ⬜ **Sidecar-Call Antwort-Qualität** — A2A-Nachrichten-Formatierung verbessern, damit der Sidecar-Agent nicht "leere Antwort" liefert (§18.10.1 Fix ist in Prod, aber AVS-Test zeigt noch Fehler bei ersten Calls)
- ⬜ **REA MCP-Server Installation** — `npx rea-agents@latest mcp` im Sidecar-Container + config.yaml registrieren (Code ist implementiert, MCP-Server noch nicht installiert)
- ✅ **win32com Live-Test** — COM-Extraktion mit AVS.accdb erfolgreich auf dem Host durchgeführt (14.10.2026): 66 Forms, 56 Reports, 14 VBA-Module (~13K Zeilen Code) extrahiert. Alle 5 Windows API-Declarations (GetUserName, GetComputerName, GetCurrentDirectory, WritePrivateProfileString, GetPrivateProfileString) auf 64-bit portiert (PtrSafe). Gefixte DB unter `C:/Data/temp/AVS_64bit_fixed.accdb`, AVS.ini angepasst (vpnAvailableCheck=false, automaticQuit=false), `C:\Data\temp\` als Trusted Location eingetragen. App startet sauber auf 64-bit Access.
- ⬜ **Spec-Abgleich** — Wenn Spec + Implementation importiert werden, KI vergleicht und erstellt "Spec vs. Implementation" Kind-Objekt
- ⬜ **Ghidra Integration** — Optional für native Binary-RE (großer Download, nur bei Bedarf)
- ✅ **Pre-existing Test-Failures** — 141→0 failures behoben (19.10.2026): autouse-Fixture in conftest.py setzt auth.USERS_FILE auf nicht-existierenden Pfad (Dev-Modus, kein JWT-Enforcement), A2A_EXEC_ENABLED wird aus ENV gelöscht, storage.alle_objekte(user_id=) implementiert §19.3, ET-Validator validation_warnings in Tests berücksichtigt, import_traceability mdbtools gemockt + §18.16 Sidecar-Format. 667/667 passed.
- ⬜ **Prod/Test Sync-Konzept** — Prod und Test divergieren zunehmend; brauchen eine Strategie für systematische Syncs (aktuell: manueller selektiver Merge pro Feature)
- ✅ **OpenRouter Fallback** — Aktiv konfiguriert (glm-5.2 via OpenRouter als Fallback nach deepseek-v4.1-flash + glm-5.3-flash)
- ✅ **A2A zu Lyra (Jogel's Agent)** — Bidirektionale A2A-Kommunikation hergestellt (14.10.2026): Trusted Peers config korrigiert (`A2A_TRUSTED_PEERS=ip:192.168.178.68`), Lyra's Bearer-Token aktualisiert, `A2A_ALLOW_ALL_USERS=true` gesetzt. Beide Richtungen verifiziert.