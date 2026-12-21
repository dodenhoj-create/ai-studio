# Konzept-Erweiterung v009: Projektbezogener RE-Upload (v3, Gemini-validiert)

**Status:** FREIGEGEBEN (Gemini-validiert, APPROVED)
**Datum:** 2026-12-19
**Basiert auf:** Kapitel 14 (RE-Prozess), §18.9 (Import-Handler), §18.13 (Unified Multi-Input)
**Bezug:** AD-v009-06 (Konsolidierung), AD-v009-07 (dieses Kapitel)
**Gemini-Validierung:** v1 → CHANGES_NEEDED (5 Punkte), v3 adressiert alle kritischen Punkte

---

## 1. Zusammenfassung der Änderungen gg. v2

1. **Storage: UUID/Hash-Keys** statt Hierarchie-Pfad-Ordner (Gemini-Punkt A)
2. **file_storage Tabelle erweitert**: sha256_hash, storage_key, analyse_error, ON DELETE CASCADE
3. **Security:** Path-Sanitisierung, Zip-Slip-Schutz, RLS, workspace_id aus JWT (Gemini-Punkt 4)
4. **UI: Batch-Summary** ab >20 Dateien statt Einzelliste (Gemini-Punkt 2)
5. **Kein editierbares Pfad-Feld** — System verwaltet den Pfad (Gemini-Punkt 2)
6. **Tab-Name: "Übersicht"** statt "Zusammenfassung" (Gemini-Empfehlung)
7. **Source-Code-Viewer** als Modal mit Zeilennummern (Gemini-Punkt 6)
8. **Große ZIPs als async Background-Job** (HTTP 202) (Gemini-Punkt 5)
9. **Job-Queue mit Concurrency-Limit** für "Alle analysieren" (Gemini-Punkt 5)
10. **JSON-Sniffing** für Signavio-Erkennung statt pauschaler Endung (Gemini-Punkt 3)
11. **Encoding-Detection** (chardet) für Natural-Source (Gemini-Punkt 5)
12. **Objekt-Link Umhängung** nach Analyse von Library auf Kind-Knoten (Gemini-Punkt 3)
13. **Cross-File-Dependencies:** Sidecar bekommt Lesezugriff auf alle Dateien des Projekts, nicht nur die analysierte Datei

### Anwendungsfall-spezifische Einordnung

Für das konkrete GAIN-Projekt: 3 Input-Dateien (1× fuser.zip, 2× Signavio ZIPs). Die Gemini-Bedenken zu Massendaten (25K Einzeldateien im UI) sind hier weniger kritisch, da die Dateien als ZIP-Pakete hochgeladen werden. ZIPs werden in Phase A (Upload) entpackt (async), sodass die UI die Dateitypen und Anzahlen für die Batch-Summary kennt, bevor teure KI-Analysen (Phase B) starten. Die Security-Maßnahmen (Path-Sanitisierung, Zip-Slip, RLS) sind dennoch verbindlich als Plattform-Standard.

---

## 2. DetailPanel-Struktur (überarbeitet)

### 2.1 Tab-Reihenfolge (neu)

| Position | Tab | Key | Sichtbarkeit |
|----------|-----|-----|--------------|
| 1 | **Beschreibung** | `inhalt` | immer |
| 2 | **Übersicht** | `uebersicht` | wenn renderung.md vorhanden (bedingte Sichtbarkeit) |
| 3 | **💬 Chat** | `chat` | immer |
| 4 | **🔗 Links** | `links` | immer |
| 5 | **JSON** | `daten` | immer |

**Änderungen gg. v2:**
- "Rendering" → "Übersicht" (Gemini-Empfehlung: EAM-Kontext, nicht KI-Abstract)
- "Daten (JSON)" → "JSON" (vereinfacht)

### 2.2 Links-Tab (erweitert mit Upload)

Der Links-Tab bekommt einen Upload-Bereich, der die bestehende Quelldateien-Funktion ersetzt und erweitert:

```
🔗 Links
├── 🔄 Traceability (Ersetzt / Ersetzt durch)       ← bestehend
├── Objekt-Verweise                                      ← bestehend
│   ├── [Ziel-Dropdown] [Typ] [Beschreibung] [Hinzufügen]
│   └── Liste der verlinkten Objekte
├── ───────────────────────────────────
├── 📎 Dateien (vereint: Quelldateien + Upload)        ← NEU
│   ├── [📤 Datei hochladen]  [📦 ZIP entpacken]
│   ├── ☑ Sofort analysieren                            ← Checkbox (Default: AUS)
│   ├── Hochgeladene Dateien (< 20: Einzelliste):
│   │   ├── 📄 AE0010N.NSP        [bereit]  [Analysieren] [⬇] [🗑]
│   │   └── 📄 AE0410M.NSM        [fertig]  [⬇] [🗑]
│   └── Hochgeladene Dateien (≥ 20: Batch-Summary):
│       ├── 📦 Natural Programme (.nsp): 412 bereit, 50 fertig, 2 Fehler
│       │   └── [Alle bereiten analysieren] [Alle durchsuchen...]
│       ├── 📦 Natural Maps (.nsm): 23 bereit
│       └── 📦 Signavio (.json): 281 bereit
└── ───────────────────────────────────
```

**UI-Regeln:**
- **< 20 Dateien:** Einzelliste mit Status-Badge, Analysieren/Download/Löschen-Buttons
- **≥ 20 Dateien:** Batch-Summary gruppiert nach Typ/Status, "Alle durchsuchen" öffnet Modal mit Paginierung/Filter
- **Kein editierbares Pfad-Feld** — Pfad wird vom System verwaltet (aus objekt_id + virtual_path)
- **Sofort analysieren** bei ZIP-Uploads >10 Dateien: Checkbox ausgrauen mit Warnung ("Kann mehrere Minuten dauern")

### 2.3 Source-Code-Viewer

Klick auf eine Datei öffnet einen Read-Only Code-Viewer als Modal:
- **Monaco Editor** (oder Shiki/Prism) mit Syntax-Highlighting
- **Zeilennummern** (KI-Chat kann auf "Zeile 142" verweisen)
- **Encoding-Detection** (chardet) — Natural-Exporte oft ISO-8859-1/Windows-1252/EBCDIC
- Read-Only, kein Edit-Modus

---

## 3. Zwei-Phasen-Modell (Entkopplung Upload ↔ Analyse)

### Phase A: Upload (ohne Analyse — Default)

- 📎 Upload via DetailPanel → Links-Tab → "Dateien"
- Datei wird gespeichert mit UUID/Hash-Key im Object Storage
- Objekt-Link wird gesetzt (link-art: source_document)
- analyse_status = 'bereit'
- Bei großen ZIPs (>50MB oder >500 Dateien): async Background-Job, HTTP 202 Accepted
- **Cross-File-Dependencies:** Alle Dateien des Projekts sind für den Sidecar lesbar (nicht nur die analysierte Datei)

### Phase B: Analyse (vom User getriggert)

- User klickt "Analysieren" (pro Datei oder "Alle analysieren" für Ordner)
- **Job-Queue** mit Concurrency-Limit pro Workspace (Fair-Use zwischen Tenants)
- Sidecar bekommt Lesezugriff auf alle Projekt-Dateien (für Cross-File-Dependencies)
- Bei Erfolg: Objekt-Link von source_document → source_code updaten
- **Link-Umhängung:** Bei Library-Knoten → erzeugte Kind-Knoten (Programme) bekommen eigene source_code-Links
- analyse_status: bereit → queued → verarbeitung → fertig/fehler
- Bei Fehler: analyse_error Feld speichert Fehlergrund (Encoding, Parser-Crash, etc.)
- **Analyse-Cancel:** User kann laufende Analyse/Batch abbrechen (Status → 'abgebrochen')

### "Sofort analysieren" Checkbox

- **Default: AUS** (Objekt-Upload), **AN** (Schnell-Upload via Chat)
- Bei ZIP-Uploads >10 Dateien: Checkbox ausgrauen mit Kosten-/Dauer-Warnung

---

## 4. File-Storage (UUID/Hash-basiert, Gemini-empfohlen)

### 4.1 Storage-Architektur

Dateien werden unter UUID/Hash-Keys gespeichert, NICHT unter Hierarchie-Pfaden:

```
storage/<workspace_id>/blobs/<sha256_hash>
```

- **Physischer Storage:** Datei liegt als Blob unter ihrem SHA-256-Hash
- **Virtueller Pfad:** `virtual_path` in PG-Tabelle (nur für UI-Anzeige)
- **Vorteil:** Bei Move/Rename im EAM-Baum muss keine Datei verschoben werden
- **Deduplizierung:** Gleiche Datei (gleicher Hash) belegt keinen doppelten Speicher
- **Change-Detection:** Bei Re-Upload: Hash unverändert → analyse_status behalten; Hash geändert → Status zurück auf 'bereit'

### 4.2 PG-Tabelle: file_storage (erweitert)

```sql
CREATE TABLE file_storage (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    objekt_id       UUID NOT NULL REFERENCES eam_objects(id) ON DELETE CASCADE,
    storage_key     TEXT NOT NULL,         -- "<ws_id>/blobs/<sha256>" (unabhaengig vom EAM-Baum)
    virtual_path    TEXT NOT NULL,         -- nur fuer UI/Anzeige
    filename        VARCHAR(255) NOT NULL,
    sha256_hash     CHAR(64) NOT NULL,     -- Deduplizierung & Change-Detection
    mime_type       VARCHAR(100),
    detected_type   VARCHAR(50),           -- 'natural_program', 'signavio_bpmn' (beim Upload ermittelt)
    size_bytes      BIGINT NOT NULL,
    analyse_status  VARCHAR(20) DEFAULT 'bereit',  -- bereit/queued/verarbeitung/fertig/fehler/abgebrochen
    analyse_error   TEXT,                  -- Fehlergrund fuer UI-Tooltip
    link_art        VARCHAR(30) DEFAULT 'source_document',
    uploaded_by     UUID NOT NULL,
    created_at       TIMESTAMPTZ DEFAULT now(),
    analysed_at       TIMESTAMPTZ,
    UNIQUE(workspace_id, objekt_id, virtual_path, filename)
);

-- RLS zwingend (Shared-Table, Multi-Tenant)
ALTER TABLE file_storage ENABLE ROW LEVEL SECURITY;
```

### 4.3 API-Endpoints

**Security-Regeln:**
- `workspace_id` aus JWT/Session, NICHT aus Query-Parameter (IDOR-Schutz)
- Path-Sanitisierung: `rel_path` wird serverseitig validiert (keine `../` Traversal)
- Zip-Slip-Schutz: ZIP-Inhalte werden auf sichere Pfade geprüft
- Zip-Bomb-Schutz: Streaming-Entpackung mit hartem Byte-Limit

```
# Upload (Phase A) — workspace_id aus JWT
POST   /api/files/upload
         Body: multipart/form-data
         Query: objekt_id, virtual_path (optional), sofort_analysieren=false
         → speichert Datei mit Hash-Key, setzt Objekt-Link

# Große ZIPs: async (HTTP 202)
POST   /api/files/upload-zip
         Body: multipart/form-data (ZIP-File)
         Query: objekt_id, sofort_analysieren=false
         → bei >50MB oder >500 Dateien: HTTP 202, Background-Job

# Dateien auflisten (für Links-Tab)
GET    /api/files/list?objekt_id=<id>

# Download
GET    /api/files/download/{file_id}

# Source-Code-Viewer (Read-Only)
GET    /api/files/view/{file_id}     → gibt Datei-Inhalt als Text zurück

# Löschen
DELETE /api/files/{file_id}

# Analyse triggern (Phase B) — Job-Queue mit Concurrency-Limit
POST   /api/files/{file_id}/analyse
POST   /api/files/analyse-batch
         Body: { objekt_id, file_types: [".nsp", ".nsm"] }

# Analyse abbrechen
POST   /api/files/{file_id}/cancel
POST   /api/files/cancel-batch
         Body: { objekt_id }
```

---

## 5. Neue Input-Typen

| Endung | Input-Typ | Analyse-Strategie | Tool |
|--------|-----------|-------------------|------|
| `.nsp` | natural_program | Natural Source-Code lesen, Typ/Name/Funktion/CALLNAT/ADABAS extrahieren | Sidecar |
| `.nsm` | natural_map | Natural Map (Bildschirm-Maske) | Sidecar |
| `.nsa` | natural_adapter | Natural Adapter (DDE/External) | Sidecar |
| `.nsd` | natural_ddm | Data Definition Module (ADABAS-View) | Sidecar |
| `.nsl` | natural_data_area | Data Area (GDA/LDA/PDA) | Sidecar |
| `.nsh` | natural_helproutine | Helproutine | Sidecar |
| `.nsn` | natural_subprogram | Natural-Subprogram (external subprogram, RE-relevant: wiederverwendete Standard-Module) | Sidecar |
| `.nsc` | natural_copycode | Natural Copycode (INCLUDE-Bausteine, RE-relevant) | Sidecar |
| `.nss` | natural_subprogram_7 | Natural-Subprogram (System-/String-Variante) | Sidecar |
| `.ns7` | natural_7 | Natural-Subprogram (NS7-Variante) | Sidecar |
| `.nsg` | natural_global | Global Data Area (GDA) | Sidecar |
| `.nst` | natural_text | Natural Text | Sidecar |
| `.sag` | natural_filedir | FILEDIR-Steuerfile (binär, `application/octet-stream`; kein Text-Parsing) | Sidecar |
| `.json` | signavio_bpmn | **JSON-Sniffing**: Content-Inspection auf Signavio-Keys (`resourceId`, `stencilset`) vor Klassifizierung | Sidecar |

**MIME-Behandlung (t_74dea73c):** Natural-Sourcen (`.nsn/.nsc/.nss/.ns7/.nsg/.nst` sowie `.nsp/.nsm/.nsa/.nsd/.nsl/.nsh`) werden als `text/plain` gespeichert (mimetypes.guess_type kennt die Endungen nicht); `.sag` als `application/octet-stream`.

**Encoding-Detection:** Alle Natural-Source-Dateien werden mit `chardet` auf Encoding geprüft (ISO-8859-1, Windows-1252, EBCDIC, UTF-8). Umlaute in Variablennamen (`WAEHRUNG`, `STUECK`) werden korrekt erkannt.

---

## 6. Objekt-Link als Bindung + Umhängung

### 6.1 Bindung beim Upload (Phase A)

| Input-Datei | EAM-Objekt | Link-Art |
|-------------|------------|----------|
| Signavio JSON | Prozessknoten L3 | source_document |
| Natural .NSP | Library-Knoten (initial) | source_document |
| Natural .NSL | Library-Knoten (initial) | source_document |

### 6.2 Umhängung nach Analyse (Phase B)

Wenn der Sidecar eine Library (z.B. AUFT) analysiert und Kind-Knoten (Programme) erzeugt:
1. Library-Knoten AUFT behält source_document-Link zur ZIP-Datei
2. Neuer Kind-Knoten AE0010N bekommt eigenen source_code-Link zur entpackten .NSP-Datei
3. Cross-File-Dependencies: Sidecar kann alle .nsl/.nsd-Dateien des Projekts lesen

---

## 7. Einordnung in den bestehenden RE-Prozess (Kapitel 14)

```
SCHRITT 1 (erweitert): RE-IMPORT — zwei Modi

Modus A: Schnell-Upload (bestehend, unverändert)
  Sofort-Analyse Default: AN

Modus B: Objekt-Upload (NEU)
  Sofort-Analyse Default: AUS
  Upload im DetailPanel → Links-Tab
  Job-Queue mit Concurrency-Limit
  Cross-File-Dependencies berücksichtigt

Beide Modi münden in Schritt 1.5 (Konsolidierung).
```

---

## 8. Abgrenzung: GAIN vs. Wapha

- **GAIN:** Eigenständiges IPD-Projekt. 35 Libraries (ohne WAPHA, ohne WAPHATES). Input: 1× fuser.zip + 2× Signavio ZIPs.
- **Wapha:** Separates IPD-Projekt. Libraries: WAPHA (1.433), WAPHATES (2.826). Eigenes fuser.zip.
- **Shared Copybooks/GDAs:** Falls GAIN und Wapha gemeinsame Data Areas nutzen, werden diese im GAIN-Projekt analysiert. Wapha-Projekt referenziert ggf. auf GAIN-Analysen (Read-Only-Cross-Project-Reference).
- **Keine Shared Nodes:** Wapha ist kein Kind-Knoten von GAIN.

---

## 9. Architektur-Entscheid (überarbeitet)

### AD-v009-07: Projektbezogener RE-Upload via DetailPanel-Links-Tab

```
+----------------------------------------------------------------------------------+
| AD-v009-07: Projektbezogener RE-Upload via DetailPanel-Links-Tab (v3)             |
|                                                                                  |
| Status:       ENTWURF (Gemini-validiert, Action Items adressiert)                |
| Datum:        2026-12-19                                                         |
| Entscheider:  Julian Dodenhoff (Lead Architect)                                  |
| Betrifft:     DetailPanel.tsx, import_handler.py, main.py, Kapitel 14 Schritt 1|
| Gemini:       v1 → CHANGES_NEEDED (5 Punkte), v3 → alle kritischen Punkte       |
|               adressiert. Anwendungsfall GAIN: 3 ZIP-Dateien, Massendaten-       |
|               Bedenken weniger kritisch, Security-Maßnahmen dennoch verbindlich.  |
+----------------------------------------------------------------------------------+
```

* **Entscheidung:**
  1. Upload im **Links-Tab** des DetailPanels (kein separater File-Manager)
  2. **UUID/Hash-Storage** statt Pfad-Ordner (Gemini-Empfehlung)
  3. **Sofort analysieren** Checkbox (Default: AUS bei Objekt-Upload, AN bei Schnell-Upload)
  4. **Objekt-Links** als Bindung, Umhängung nach Analyse auf Kind-Knoten
  5. **Job-Queue** mit Concurrency-Limit für Batch-Analyse
  6. **Security:** Path-Sanitisierung, Zip-Slip-Schutz, RLS, workspace_id aus JWT
  7. **UI:** Batch-Summary ab >20 Dateien, Source-Code-Viewer als Modal
  8. "Daten (JSON)" → "JSON", "Rendering" → "Übersicht" (Position 2)
  9. **Cross-File-Dependencies:** Sidecar bekommt Projekt-weiten Lesezugriff
  10. **JSON-Sniffing** statt pauschaler Endung


---

## 11. Implementation Notes (Gemini Re-Validierung)

1. **Blob Garbage Collection:** Beim DELETE einer Datei oder ON DELETE CASCADE: den physischen Blob nur loeschen, wenn kein anderer file_storage-Eintrag denselben storage_key (sha256) referenziert. Alternativ: naechtlicher Cleanup-Cronjob fuer verwaiste Blobs.

2. **RLS Policy im Migrations-Skript:** Zusaetzlich zu `ALTER TABLE file_storage ENABLE ROW LEVEL SECURITY;` die Policy direkt definieren:
   ```sql
   CREATE POLICY tenant_isolation ON file_storage
   USING (workspace_id = current_setting('app.current_workspace_id')::uuid);
   ```

3. **ZIP-Entpacken in Phase A:** ZIPs werden beim Upload (Phase A) entpackt (async bei grossen ZIPs), nicht erst bei der Analyse (Phase B). Nur so kennt die UI die Dateitypen, Hashes und Anzahlen fuer die Batch-Summary, bevor teure KI-Analysen starten.

---

## 10. Offene Fragen (Gemini beantwortet)

| # | Frage | Gemini-Empfehlung | Status |
|---|-------|-------------------|--------|
| 1 | Sofort-Analyse Default | AUS bei Objekt-Upload, AN bei Schnell-Upload; bei ZIP >10 Dateien ausgrauen | ✅ übernommen |
| 2 | Quota | Default 5GB pro Workspace, konfigurierbar, max 250MB pro Upload | ✅ übernommen |
| 3 | Datei-Versionierung | Ersetzen (Upsert), bei Hash-Unverändert Status behalten | ✅ übernommen |
| 4 | Analyse-Cancel | Ja, zwingend (auch Batch-Cancel) | ✅ übernommen |
| 5 | Multi-Objekt-Upload | 1:1 pro file_storage-Row, Deduplizierung im Backend-Blob | ✅ übernommen |
| 6 | Source-Code-Viewer | Ja, Monaco-Editor als Modal mit Zeilennummern | ✅ übernommen |
| 7 | Signavio-Viewer | Später, BPMN 2.0 XML via bpmn-js | ✅ übernommen |
| 8 | Tab-Name | "Übersicht" (EML-Kontext, nicht KI-Abstract) | ✅ übernommen |

---

## 12. Umfang-Erweiterung: File-Upload an KI-Objekt-Baum-IDs (String-IDs)

**Delta vom 21.12.2026** (t_7b194f1e, Auftrag Julian) — Erweiterung des
FREIGEGEBENEN Umfangs (Kap. §4.3 Security-Regeln konkretisieren die
Objekt-Anbindung); Inhalt gemäß Task-Vorgabe, ohne erneute Gemini-Vollvalidierung.

### 12.1 Problem

Die Kapitel oben setzen `objekt_id UUID REFERENCES eam_objects(id)` voraus —
Uploads waren auf EAM-Nodes beschränkt. Der RE-Upload soll aber auch am
KI-Objekt-Baum hängen (z.B. Idee `idee-cb75c4` "GAIN"), dessen Knoten kurze
String-IDs (`typ-hex6`) tragen. `_validate_objekt_id_uuid` lehnte diese mit
400 ab; in PG wäre außerdem `file_storage.objekt_id UUID` der Blocker.

### 12.2 ID-Zulassung (beide Welten)

`objekt_id` in den File-Endpoints akzeptiert:

| ID-Welt | Format | Beispiel | Existenzprüfung |
|---------|--------|----------|-----------------|
| EAM-UUID | UUID | `550e8400-…` | Zeile in `<schema>.architecture_nodes` (App-Level, Workspace-scoped) |
| KI-Objekt-ID | `[a-z][a-z0-9_]*-[0-9a-f]{6}` | `idee-cb75c4`, `prozess-b00525` | Objekt im KI-Store (storage), `finde_wurzel` → 404 bei fehlend |

Alles andere → 400 (graceful). IDs werden **nicht** normalisiert (raw
weitergereicht), damit Listen-Lookups gegen bestehende Zeilen exakt matchen.

### 12.3 DB: file_storage.objekt_id TEXT

- **Migration 0028** (`0028_file_storage_objekt_id_text.sql`): pro
  Workspace-Schema, idempotent — `DROP CONSTRAINT file_storage_objekt_fk
  CASCADE` + `ALTER COLUMN objekt_id TYPE TEXT USING objekt_id::text`.
  Abhängige Indizes baut PostgreSQL beim Typwechsel selbst um (kein Reindex).
- **FK entfällt endgültig**: die Objekt-Existenz prüft der App-Code (§12.2).
- **Schema-Template** (`workspace_schema_template.sql`): `objekt_id TEXT
  NOT NULL` ohne FK — neue Workspace-Schemata werden direkt korrekt erzeugt.
- **Migration 0025** (Startup-Hook): FK-Add nur noch, wenn `objekt_id`
  noch `uuid` ist; RLS-Policy-Block auf korrekte Syntax (DROP IF EXISTS +
  CREATE — `CREATE OR REPLACE POLICY` existiert in Postgres nicht und ließ
  die Migration bisher bei jedem Startup mittendrin abbrechen).
- **file_storage.py** behält `str()`-Casts (bereits vorhanden).

### 12.4 Zugriffsregeln (§19.3, analog t_04934ac7-Quelle-Dateienschutz)

Alle File-Endpoints prüfen **nach** der Workspace-Schema-Auflösung:

| Aktion | Endpoints | Mindest-Rolle (§19.3 an Projekt-Wurzel) |
|--------|-----------|------------------------------------------|
| Lesen | `/api/files/list`, `download`, `view` | `viewer` |
| Mutieren | `upload`, `upload-zip`, `delete`, `analyse`, `cancel`, `analyse-batch` | `editor` |

- KI-Objekt-ID: `_pruefe_zugriff(oid, user, min_rolle)` auf die
  **Projekt-Wurzel** des Objekts (Owner > admin > editor > viewer —
  storage.hat_zugriff). Objekt unbekannt → 404. Altbestand ohne
  `projekt.json` bleibt unbeschränkt (gleiche Altbestand-Regel wie bei den
  übrigen Objekt-Endpoints).
- EAM-UUID: Workspace-Existenz-Zeile (ersetzt den FK); der eigentliche
  Zugriff läuft über die Workspace-Membership wie im übrigen EAM.
- Für file_id-basierte Endpoints wird der Objekt-Bezug per
  `file_storage.get_file_meta()` geladen und geprüft — Dateien sind damit
  so geschützt wie das Objekt, an dem sie hängen.

### 12.5 Eingabespektrum-Erweiterung

- `.svg` → `diagramm` (266 der 549 Signavio-Dateien sind Diagramm-SVGs).
- `.html` → `dokument` (1 Export-Deckblatt im Shared-Baum).
- Frontend (DetailPanel): Upload-Routing — Archive (`.zip/.tar/.gz/.tgz`)
  gehen an `upload-zip` (Backend entpackt, Batch-Summary), andere Dateien an
  `upload`; `Sofort analysieren` bleibt Default **AUS** (§3).
- Anwendungsfall (GAIN): die 2 Signavio-Ordner sind je als ZIP am
  KI-Objekt hängend zu rekonstruieren — Upload ohne Sofort-Analyse,
  supervised Analyse später pro Datei/Batch (§3 Phase B).
