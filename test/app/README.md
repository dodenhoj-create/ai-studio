# KI-Entwicklung — Prototyp

Grafisches, KI-gestütztes Tool für Anwendungsentwicklung: **hierarchische
Objekte** (Idee → Design → Prozesse → Entscheidungstabellen → Code → Tests)
auf einer React-Flow-Canvas mit **AI-Chat pro Objekt**.

Konzept: siehe `../Konzept.md` (§8 Datenspeicherung, §9.2 React Flow,
§9.4 Backend-Komponenten, §10 KI-Transformationen).

## Architektur

```
app/
├── backend/                  Python/FastAPI
│   ├── config.py             Pfade, LLM-Zugang (Key aus ENV/app/.env/Hermes-.env)
│   ├── models.py             Objekt-Typen, Status, Pydantic-Schemas
│   ├── storage.py            Flat-Files (objekt.json, chat.jsonl, renderung.md)
│   │                         + SQLite-Index (abgeleitet, regenerierbar)
│   ├── llm.py                ollama-cloud-Client (OpenAI-kompatibel, JSON-Extraktion)
│   ├── generator.py          Kontext-Assembly, Verfeinern ↓, Code-/Test-Generierung
│   ├── main.py               FastAPI-App (REST)
│   ├── beispiel_kredit.py    Seed: Beispiel-Projekt 'Kreditvergabe-App' (12 Regeln)
│   ├── smoke_test.py         Live-Test der KI-Pfade (Chat, Verfeinern, Generierung)
│   └── tests/                Pytest-Suite (9 Tests, ohne LLM)
├── frontend/                 React + Vite + TypeScript
│   └── src/
│       ├── App.tsx           Canvas (React Flow + Dagre-Layout), Hybrid-Layout
│       ├── BaumBaum.tsx      Aufklappbarer Hierarchie-Baum links (§12.1)
│       ├── DetailPanel.tsx   Detail-Panel rechts: Beschreibung, AI-Chat, JSON-Daten
│       └── api.ts            Typen + REST-Client
└── data/                     Projekt-Daten (gitignored)
    ├── objekte/<id>/         objekt.json · chat.jsonl · renderung.md · historie.jsonl
    ├── generiert/<id>/       Generierter Code + Tests
    └── .ki-dev/index.db      SQLite-Index (abgeleitet)
```

## Starten

```bash
cd app
# Backend (Port 8765):
./.venv/Scripts/python.exe -m uvicorn backend.main:app --port 8765
# Frontend (Port 5173, zweites Terminal):
cd frontend && npm run dev
# → http://127.0.0.1:5173
```

Beispiel-Projekt anlegen (falls `data/` leer):

```bash
./.venv/Scripts/python.exe -m backend.beispiel_kredit
```

## API

| Endpoint | Zweck |
|---|---|
| `GET /api/health` | Status + Modell |
| `GET /api/baum` | Gesamter Objekt-Baum |
| `GET/POST /api/objekte` | Objekte auflisten / anlegen |
| `GET/PATCH/DELETE /api/objekte/{id}` | Objekt lesen/ändern/löschen (inkl. Kinder) |
| `GET/POST /api/objekte/{id}/chat` | Chat-Verlauf / Nachricht an KI (§4) |
| `POST /api/objekte/{id}/verfeinern?wunsch=…` | Verfeinern ↓: Kind-Objekte generieren (§10.1) |
| `POST /api/objekte/{id}/generieren` | Code generieren (§5.3) |
| `POST /api/objekte/{id}/tests` | 1 Regel = 1 Testfall (§16.1) |
| `GET /api/templates` | Wiederverwendbare Architektur-Pattern auflisten (§17) |
| `POST /api/templates/apply/{template_id}` | Template anwenden: Kind-Baum unter einem Objekt erzeugen (§17.5) |
| `GET /api/suche?q=…` | Volltextsuche über Objekte + Chats |
| `POST /api/index/rebuild` | SQLite-Index regenerieren (§8) |
| `POST /api/import` | Datei-Upload (`.accdb`, `.zip`, `.js`, `.exe`, …) |
| `POST /api/import/url` | URL-Import: Website mit REA analysieren (§18.11) |
| `POST /api/import/quellcode` | Quellcode-Verzeichnis mit REA analysieren (§18.11) |
| `GET /api/import/{id}/status` | Import-Status abfragen |
| `GET /api/import/{id}/datei` | Hochgeladene Datei herunterladen (für Sidecar) |
| `GET /api/import/{id}/schema` | Extrahiertes Datenbank-Schema (§18.10) |
| `GET /api/import/{id}/phasen` | Phasen-Kinder-Status (§18.10) |

## Verifiziert (dieser Build)

### Objekt-Chat: lokaler Subtree im Kontext (§4)

Der Objekt-Chat (`generator.objekt_chat()`) sah bisher nur das Fokus-Objekt und
seine Vorfahren-Kette nach oben. Fragen wie "gibt es Entscheidungstabellen?"
oder "was fehlt diesem Prozess noch?" endeten deshalb bei "ich sehe nur dieses
Objekt". `objekt_kontext()` liefert jetzt den lokalen Ausschnitt des Baums:

| Bereich | Inhalt | Marke |
|---|---|---|
| Fokus-Objekt | Typ, Titel, Status, Beschreibung, volle `data` | `[FOKUS]` |
| Vorfahren (max 6) | Typ, Titel, Status, gekuerzte Beschreibung | `[Parent]`, `[Grandparent]`, ... |
| Kinder + Enkel (2 Ebenen) | Typ, Titel, Status; ET mit Regel-Anzahl, Code mit Sprache | `[Kinder]`, `[Enkel]` |
| Geschwister (gleicher Parent) | Typ, Titel, Status, `recommended`/`nicht recommended` | `[Geschwister]` |
| Geerbte Attribute der Wurzel (§11.2) | Titel + Beschreibung | `[Geerbte Attribute der Idee]` |

Deckel: max 30 Kinder+Enkel, max 20 Geschwister, Rest als "… und N weitere".
Nur das Fokus-Objekt traegt seine vollen Daten — Verwandte stehen als Kurzzeile
(nie Code-Inhalt, nie die vollen ET-Regeln).

`objekt_kontext()` speist sich aus `storage.alle_objekte()` (ein Verzeichnis-
Durchlauf statt rekursiver `lade_objekt`-Kette) — Verwandten-Zeilen kosten
damit keinen zusaetzlichen Datei-Zugriff.

**Verifikation:** `npx tsc --noEmit` fehlerfrei - `npm run build` fehlerfrei -
`pytest backend/tests/` **236 passed** (12 davon neu in
`test_objekt_kontext.py`: Fokus/Vorfahren/Kinder+Enkel/Geschwister/geerbte
Attribute, ET-Regel-Anzahl in beiden Datenformaten, Code ohne Inhalt,
Deckelung mit Rest-Hinweis, leere Kette) - Docker-Rebuild + Container
**healthy** - Live gegen ollama-cloud (deepseek-v4.1-flash, :8080):
Idee `idee-ce43a2` -> "Gibt es Entscheidungstabellen?" nennt **alle 4 ETs**
mit ID, Titel, Regel-Anzahl (vorher "ich sehe nur 1 Objekt"); Konzept
`konzept-1a071e` -> "Was sind die Kinder?" listet **3 Kinder** (ETs mit
Regel-Anzahl); Prozess `prozess-1dfc37` -> Geschwister-Frage zaehlt 20 +
"3 weitere" auf; Blatt-Objekt `prozess-34a6ee` -> "Was fehlt?" liefert eine
auf Parent + Geschwister gestuetzte Verfeinerungs-Empfehlung.
Identisch gegen den Test-Container (:8081): Design `design-9dad7b` -> 5 Kinder
+ 5 Enkel (ET-Enkel mit "3 Regeln", `recommended`-Marker sichtbar) und eine
gezielte ET-Zaehlung ("Gefunden: 1").

### Code-Objekte: Quellcode auf Disk + Code-Viewer (§18.10)

Code-Objekte verweisen auf Dateien auf Disk (`data.pfad`) oder Snippets
(`data.code`). Der Daten-Tab zeigt bei `code`-Objekten einen Code-Viewer
(Monospace, Sprach-Label, Pfad-Info, "Code speichern") statt des JSON-Editors.

**Backend (`app/backend/main.py`, `generator.py`):**

| Endpoint | Verhalten |
|---|---|
| `GET /api/objekte/{id}/code` | liest `data.pfad` von Disk, Fallback `data.code`; fehlende Datei -> `warnung` |
| `PUT /api/objekte/{id}/code` | schreibt `data.pfad` auf Disk, sonst `data.code`; aktualisiert `modified` |

Pfad-Auflösung: zuerst relativ zu `APP_DIR` (Repo-Dateien), dann zu `DATA_DIR`
(`generiert/<oid>/x.py`). Windows-`\` im Altbestand wird auf `/` normalisiert.
`_setze_code_pfad` speichert Pfade mit `as_posix()` — ein Windows-`\` ware im
Linux-Container kein Pfad-Trenner.

**Docker-Anpassungen** (damit die Pfade im Container aufloesen):

- `app/Dockerfile`: `COPY frontend/src ./frontend/src` + `COPY Dockerfile ./Dockerfile`
  (Frontend-Quellen und das Build-File waren im Image nicht vorhanden)
- `docker-compose.yml` / `docker-compose.build.yml`: `./llm_config.yaml`
  (zentrales LLM-Routing, t_7665ef20), `./docker-compose.yml`,
  `./docker-compose.build.yml` als `:ro`-Mounts nach `/` bzw. `/app`
  (Pfade ausserhalb des Build-Contexts `./app`; Konzept-Mount entfallen —
  kein Code liest /konzept.md mehr)
- Der Hermes-Sidecar-Ordner bleibt bewusst ungemountet — seine `config.yaml`
  enthaelt Zugangs-Token. Die drei Sidecar-Objekte tragen erklaerende Snippets.

**Daten-Verankerung im Prod-Container** (39 Code-Objekte im KI-Entwicklungsprojekt):

| Quelle | Anzahl |
|---|---|
| `data.pfad` -> Datei aufloesbar | 29 |
| `data.code` (Snippet) | 10 |
| Warnungen | 0 |

Vorher waren es 14/32 aufloesbare Pfade (18 liefen ins Leere).

**Verifikation:** `npx tsc --noEmit` fehlerfrei - `npm run build` fehlerfrei -
`pytest backend/tests/` **88 passed** (14 in `test_code_endpoints.py`, u.a.
Pfad-Aufloesung, `..`-Pfade, Snippet-Fallback, Pfad-Setzung nach Generierung,
`as_posix`-Trenner) - Docker-Rebuild + Container **healthy** - E2E
(`e2e-code-viewer.cjs`, 13 Schritte): Viewer statt JSON-Editor, echter
Dateiinhalt, Sprach-/Pfad-Label, Snippet-Modus, Nicht-Code-Objekte unveraendert,
Speichern-Roundtrip ueber `PUT /code`, keine Konsolenfehler - Live am echten
Projekt: 39/39 Code-Objekte liefern Inhalt (0 Warnungen).

### Templates: wiederverwendbare Architektur-Pattern (§17)

Templates sind JSON-Dateien unter `templates/` (Repo-Root, per Compose-Mount
`./templates:/templates:ro` im Container). Ein Template bringt einen
Objekt-Baum mit (Modul, Datenmodell, ET, Code, Docker Artefakte). Beim
Anwenden erzeugt das Backend echte Objekte: neue IDs, `parent` = Ziel-Objekt,
Kind-Beziehungen rekursiv, Status `entwurf`, `data.herkunft = "template"`.
Kein LLM-Call — Templates sind statisch.

| Endpoint | Verhalten |
|---|---|
| `GET /api/templates` | Kurzfassung je Template (`id`, `name`, `version`, `beschreibung`, `typen`, `anzahl_objekte`) |
| `POST /api/templates/apply/{id}` | Body `{objekt_id, variablen?}` -> Kind-Baum; Antwort mit `erzeugt[]`, `anzahl_erzeugt`, `offene_variablen` |

Platzhalter (§17.6) werden in Titel, Beschreibung und `data` (rekursiv)
ersetzt: Built-ins `{{projekt}}`/`{{name}}` = Ziel-Titel, `{{slug}}` = Slug.
Prioritaet: Built-ins < Template-Defaults (`variablen`) < API-Overrides. Nicht
aufloesbare Platzhalter bleiben im Text (eine Compose-Datei mit
`{{db_passwort}}` bricht beim Deploy sichtbar, statt still ein falsches
Passwort zu setzen) und kommen als `offene_variablen` zurueck sowie als
`data.variablen_offen` an die Objekte.

Mitgeliefert: `rest-api-postgres` (9 Objekte), `static-website` (9),
`n8n-workflow` (4), `wiki-cms` (4) — alle nach Docker Build Standard
(§18.12.2, Healthcheck + benannte Volumes + Log-Rotation).

Frontend: `TemplateDialog.tsx` (Karten), Einstieg im DetailPanel als
"🧩 Template waehlen" neben "Verfeinern" — sichtbar nur, wenn mindestens ein
Template existiert.

**Verifikation (Test-Repo, :8081):** `npx tsc --noEmit` fehlerfrei -
`npm run build` fehlerfrei - `pytest backend/tests/` **433 passed** (37 davon
in `test_templates.py`) - Docker-Rebuild + Container **healthy** - Idee
anlegen -> Template "REST-API mit PostgreSQL" -> 6 direkte Kinder / 10
Objekte im Teilbaum, Compose-Slug ersetzt,
`offene_variablen=['db_passwort']`; Playwright-UI-Test
(`.verification-templates/ui_test.cjs`): Template-Button sichtbar, Dialog mit
4 Karten, Anwenden -> Toast + Canvas von 1 auf 9 Karten.

### REA Integration: Generisches Reverse Engineering (§18.11)

Der Import wurde um REA (Reverse Engineer Anything) erweitert. Neben Access-Datenbanken
(§18.10, mdbtools) können jetzt beliebige Ziele analysiert werden:

|| Typ | Endungen | REA-Tool | Beschreibung ||
|---|---|---|---|---|
|| Native Binary | `.exe`, `.dll` | `binary_session` | Ghidra/Hopper/IDA im Sidecar |
|| JavaScript/Electron | `.asar`, `.js` | `analyze_javascript_application` | ASAR, Module, Imports, IPC |
|| .NET Assembly | `.dll`, `.exe` | `inspect_managed_*` | CIL, Metadata, Dependencies |
|| Network Capture | `.har` | `inspect_web_network_capture` | HAR, mitmproxy |
|| Website | URL | `inspect_web_page` | Page-Structure, Scripts, Network |
|| Quellcode | Verzeichnis | `analyze_javascript_application` | Module, Copy-Books, Programme |

Der App-Container installiert REA **nicht** — das macht der Sidecar
(`sidecar-prod`). Der Import-Flow:

1. Datei/URL erfassen (wie §18.9.1)
2. Wurzel-Objekt anlegen + `import_typ` setzen (`rea` | `url` | `quellcode`)
3. Sidecar beauftragen mit REA-spezifischer A2A-Nachricht
4. Sidecar nutzt REA MCP-Tools und legt Kind-Objekte an

**Neue Endpoints:**

|| Endpoint | Zweck ||
|---|---|---|
|| `POST /api/import/url` | `{url: "https://..."}` → Website-Analyse ||
|| `POST /api/import/quellcode` | `{pfad: "/path/to/src"}` → Quellcode-Analyse ||

**Verifikation:** `pytest backend/tests/test_rea_import.py` **24 passed**
(Endungen, Routing, REA-Nachricht, URL-Import, Quellcode-Import, API-Endpoints).

### Vorherige Verifizierung

- 88/88 Backend-Unit-Tests (Storage-CRUD, Baum, JSONL, Fallback-Codegen,
  Code-Endpoints, Pfad-Aufloesung, Pfad-Setzung nach Generierung)
- Live-Smoke gegen ollama-cloud (glm-5.2): Objekt-Chat, Verfeinern ↓
  (4 neue Kinder am Prozess), Code-Generierung aus der 12-Regel-Tabelle —
  generierter Code entspricht den Regeln, 12 Testfälle generiert, **12/12
  bestanden**
- Frontend-Build (tsc + vite) fehlerfrei
- **UI end-to-end im echten Browser (Playwright) geprüft:** Baum lädt,
  Objekt-Klick öffnet Detail-Panel, AI-Chat sendet live und zeigt Antwort
  (~4 s), Button "↓ Verfeinern" erzeugt 4 neue Kind-Objekte und setzt den
  Status auf "verfeinert" — 0 Console-Errors

## Bekannte Grenzen des Prototyps (Konzept-Ausblick, nicht implementiert)

- Kein WebSocket/Streaming, keine Yjs-Kollaboration (§13)
- Keine bidirektionale Propagation/Verifikations-Loop (§10.2–10.4) — nur
  Verfeinern ↓ + Generierung
- Keine Varianten/Verzweigung (§15), kein Git-Commit-Hook (§14.2)
- Entscheidungstabellen-Editor ist JSON-basiert (dedizierter Tabellen-Editor
  nach §3.5 fehlt)
- FTS5-Volltextsuche ersetzt durch einfache SQL/Python-Suche