Hier ist die strukturierte Validierung des Konzepts **AD-v009-07 (Projektbezogener RE-Upload)** aus Sicht von Enterprise-Architektur, Reverse Engineering (speziell Legacy-Systeme wie Natural/ADABAS) und Multi-Tenant-SaaS-Plattformen.

---

### Gesamturteil: **CHANGES_NEEDED** (Konzept ist zu 80% solide, weist aber kritische Lücken bei Massendaten, Sicherheit und RE-Abhängigkeiten auf)

Die strategische Entscheidung, **Upload und Analyse zu entkoppeln (Zwei-Phasen-Modell)** und den Upload direkt am **EAM-Objekt im Links-Tab** zu verankern, ist architektonisch goldrichtig. Es verhindert unkontrollierte LLM-/Compute-Kosten bei großen Legacy-Projekten und erhält den fachlichen Kontext im Objektbaum.

Dennoch gibt es bei einem Scale von **25.000+ Natural-Programmen** (GAIN/Wapha) und im Multi-Tenant-Kontext einige Fallstricke, die vor der Implementierung gelöst werden müssen.

---

### 1. Vollständigkeit
**Status:** `CHANGES_NEEDED`

*   **Fehlender Aspekt – Cross-File-Dependencies im RE (Kritisch für Natural):** Natural-Programme (`.nsp`) sind ohne ihre Data Areas (`.nsl` - LDA/GDA/PDA) und DDMs (`.nsd`) oft nicht vollständig semantisch analysierbar. Wenn der User eine einzelne `.nsp` Datei hochlädt und auf "Analysieren" klickt, muss der Sidecar Zugriff auf die zugehörigen `.nsl`/`.nsd`-Dateien haben, die vielleicht an einem *anderen* EAM-Knoten (z.B. unter `GAIN.DataModels`) hängen. *Das Konzept betrachtet Analysen aktuell zu stark isoliert pro Datei/Ordner.*
*   **Fehlender Aspekt – Duplikatserkennung / Content-Hashing:** In `file_storage` fehlt eine `sha256_hash` Spalte. Gerade bei Re-Uploads von ZIPs darf eine unveränderte Datei nicht erneut teuer durch die KI analysiert werden.
*   **Fehlender Aspekt – Fehler-Details:** Wenn `analyse_status = 'fehler'`, wo steht *warum* es fehlgeschlagen ist (z.B. Encoding-Fehler EBCDIC/UTF-8, Parser-Crash)? Es fehlt ein Feld `error_message` oder `last_run_log` in `file_storage`.
*   **Fehlender Aspekt – Lifecycle/Cascade:** Was passiert mit den physischen Dateien im Storage, wenn das EAM-Objekt im Baum gelöscht oder verschoben (Umbenennung von `hierarchy_path`) wird?

---

### 2. Praktikabilität & UI/UX
**Status:** `CHANGES_NEEDED`

*   **UI-Skalierung im Links-Tab (25.000 Dateien Problem):** Der Entwurf zeigt eine flache Liste oder einfache Ordner im schmalen DetailPanel rechts. Wenn jemand ein ZIP mit 2.800 WAPHATES-Dateien am Library-Knoten hochlädt, crasht das DOM im Frontend, wenn dort 2.800 Zeilen gerendert werden.
    *   *Lösung:* Paginierung, Suchfilter und eine zusammengefasste Ordner-/Typ-Ansicht ("1.400 .NSP Dateien, 23 .NSM Dateien") im Links-Tab sind zwingend erforderlich.
*   **Redundanz "Quelldateien" vs. "Dateien (NEU)":** Im Mockup (2.2) gibt es `📄 Quelldateien (bestehend)` und `📎 Dateien (NEU)`. Für den User ist der Unterschied zwischen einer "Quelldatei" und einer "hochgeladenen Datei mit Link-Art source_code" kognitiv kaum greifbar. Das sollte perspektivisch zu *einer* Sektion verschmolzen werden.
*   **Editierbarer Speicherort im UI:** Das Textfeld `Speicherort: [auto-vorschlag]` für den User editierbar zu machen, ist fehleranfällig (Tippfehler, inkonsistente Pfade, Sicherheitsrisiko). Der Pfad sollte strikt vom System verwaltet werden!
*   **Tab-Umbenennung & Positionierung:** `APPROVED`. "Zusammenfassung" auf Position 2 (direkt neben Beschreibung) und "JSON" ganz rechts ist ergonomisch sehr sinnvoll.

---

### 3. Architektonische Konsistenz (v009 RE-Prozess)
**Status:** `APPROVED` (mit einem Hinweis zu Schritt 1.5)

*   Das Zwei-Phasen-Modell fügt sich nahtlos als "Modus B" vor den bestehenden Prozess ein.
*   **Hinweis zu Schritt 1.5 (Konsolidierung) & Objekt-Link-Mutation:** Im Konzept steht: *"Bei Erfolg: Objekt-Link auf source_code updaten"*.
    *   *Denkfehler:* Wenn ich am **Library-Knoten** `AUFT` ein ZIP mit 500 `.nsp`-Dateien hochlade, hängen initial 500 `source_document`-Links am Knoten `AUFT`. Wenn Phase B (Analyse) läuft, erzeugt der Sidecar + DB-Sync (Schritt 2) ja wahrscheinlich *neue Kind-Knoten* (die einzelnen Programme `AE0010N`, etc.) unterhalb von `AUFT`. Der `source_code`-Link muss dann vom Eltern-Knoten `AUFT` auf den neu erzeugten Kind-Knoten `AE0010N` **umgehängt** (oder dort neu erstellt) werden! Das muss im Konzept präzisiert werden.
*   **JSON-Disambiguierung (§5):** `.json` pauschal als `signavio_bpmn` im `import_handler.py` zu registrieren, ist gefährlich. JSON ist ein generisches Format (OpenAPI, Package.json, Configs). Hier braucht es eine Content-Inspection (Sniffing auf Signavio-spezifische Keys wie `resourceId`, `stencilset`), bevor die Strategie `signavio_bpmn` gewählt wird.

---

### 4. Sicherheit (Multi-Tenant & File-Storage)
**Status:** `CHANGES_NEEDED` (Kritische SaaS-Risiken!)

1.  **Path Traversal & Zip-Slip:**
    *   User darf `rel_path` manuell ändern (`../../other_tenant/`).
    *   `POST /api/files/upload-zip` ist anfällig für **Zip-Slip** (Dateien im ZIP heißen `../../../etc/passwd`) und **Zip-Bombs** (42.zip – 10 MB Upload entpackt zu 10 TB).
    *   *Pflicht:* Strikte Pfad-Sanitisierung, Entpacken nur in Streaming-Chuncks mit hartem Byte-Limit (Uncompressed Size Check).
2.  **Schema-Isolation vs. RLS in `file_storage`:**
    *   In 4.1 heißt es `storage/<workspace_schema>/...` (deutet auf PG Schema-per-Tenant hin, z.B. `julyve_ws_08138db0`), aber in 4.2 hat `file_storage` eine Spalte `workspace_id UUID NOT NULL` (deutet auf Shared-Table mit RLS hin).
    *   *Klärung nötig:* Liegt `file_storage` im Public-Schema (dann **zwingend PostgreSQL Row-Level Security (RLS) Policy** auf `workspace_id` definieren!) oder im Tenant-Schema?
3.  **Physischer Storage (Local Disk vs. Object Storage):**
    *   Die Pfadstruktur `storage/<ws>/...` klingt nach lokalem Dateisystem / Posix-Mount. In einer modernen Enterprise-SaaS-Plattform (Multi-Container, K8s, Web-App + separate Sidecar-Container) führt lokaler Disk-Storage zu Skalierungsproblemen.
    *   *Empfehlung:* S3-kompatibler Object Storage (AWS S3, MinIO, Azure Blob) mit Bucket-Prefix pro Tenant. Zudem: Dateien im Storage sollten unter ihrer `UUID` gespeichert werden (`s3://bucket/<ws_id>/<file_uuid>`), **nicht** unter ihrem Klarnamen/Hierarchiepfad! Wenn sich der Objektbaum im EAM ändert (Move/Rename), müsstet ihr sonst tausende Dateien auf dem Storage verschieben. Der `rel_path` und `filename` gehören *nur* in die PG-Tabelle `file_storage`!
4.  **API-Design:** `workspace_id` als Query-Parameter (`Query: workspace_id=...`) ist ein Anti-Pattern (IDOR-Gefahr). Die `workspace_id` muss zwingend aus dem authentifizierten JWT/Session-Kontext oder einem validierten Tenant-Header im Backend abgeleitet werden.

---

### 5. Lücken & Risiken (Was könnte schiefgehen?)

*   **GAIN vs. Wapha Trennung ("Keine Shared Nodes") vs. Realität:** In Mainframe-/Natural-Umgebungen teilen sich Applikationen fast immer globale Copybooks, GDAs/LDAs (`SYSTEM`, `COMMON`) oder Steplibs. Wenn Wapha *komplett* ohne Shared Nodes von GAIN getrennt wird, fehlen bei der Wapha-Analyse evtl. Basis-DDMs aus GAIN. *Risiko:* Unvollständige AST/Code-Analyse im Sidecar. (Zumindest ein Read-Only-Cross-Project-Reference-Konzept oder Duplizierung der Basis-DDMs nach Wapha einplanen).
*   **HTTP-Timeouts bei `upload-zip`:** Ein ZIP mit 25.000 Dateien hochzuladen, zu entpacken und 25.000 `INSERT`s + Objekt-Links synchron im Request zu machen, läuft in jeden Reverse-Proxy-Timeout (Nginx/Cloudflare 60s). Das Entpacken großer ZIPs sollte ein asynchroner Background-Job sein (HTTP 202 Accepted).
*   **Queue-Flooding bei "Alle analysieren":** Klickt ein User bei 10.000 Dateien auf "Alle analysieren", darf das System nicht 10.000 parallele HTTP-Requests an den Sidecar feuern. Es braucht zwingend eine Job-Queue / Batching mit Concurrency-Limit pro Workspace (Fair-Use zwischen Tenants!).
*   **Mainframe-Encoding:** Natural-Exporte kommen oft in `ISO-8859-1` (Latin-1), `Windows-1252` oder konvertiertem `EBCDIC` mit kaputten Umlauten (ÄÖÜ in deutschen Variablennamen wie `WAEHRUNG` / `STUECK`). Der Upload/Sidecar braucht eine saubere Encoding-Detection (`chardet`), bevor Code gelesen oder im Viewer angezeigt wird.

---

### 6. Konkrete Verbesserungsvorschläge (inkl. Antworten auf §10)

#### A. Datenbank- & Storage-Architektur härten
Ändert das Storage-Konzept auf **Content-Addressable oder UUID-basierten Object-Storage** und erweitert die Tabelle:

```sql
CREATE TABLE file_storage (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    objekt_id       UUID NOT NULL REFERENCES eam_objects(id) ON DELETE CASCADE,
    storage_key     TEXT NOT NULL,         -- z.B. "<ws_id>/blobs/<sha256>" (unabhängig vom EAM-Baum!)
    virtual_path    TEXT NOT NULL,         -- nur für UI/Anzeige
    filename        VARCHAR(255) NOT NULL,
    sha256_hash     CHAR(64) NOT NULL,     -- Deduplizierung & Change-Detection!
    mime_type       VARCHAR(100),
    detected_type   VARCHAR(50),           -- z.B. 'natural_program', 'signavio_bpmn' (beim Upload ermittelt)
    size_bytes      BIGINT NOT NULL,
    analyse_status  VARCHAR(20) DEFAULT 'bereit', -- bereit, queued, verarbeitung, fertig, fehler, abgebrochen
    analyse_error   TEXT,                  -- Fehlergrund für UI-Tooltip
    link_art        VARCHAR(30) DEFAULT 'source_document',
    uploaded_by     UUID NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT now(),
    analysed_at     TIMESTAMPTZ,
    UNIQUE(workspace_id, objekt_id, virtual_path, filename)
);
-- Zwingend RLS aktivieren, falls im shared schema!
ALTER TABLE file_storage ENABLE ROW LEVEL SECURITY;
```
*Vorteil `storage_key` mit Hash:* Wenn jemand ein Objekt im EAM-Baum verschiebt, muss keine einzige Datei im Storage bewegt werden. Wenn dieselbe Datei zweimal hochgeladen wird, belegt sie keinen doppelten Speicherplatz.

#### B. UI-Vereinfachung im Links-Tab
1. **Entfernt das editierbare Textfeld "Speicherort"** beim Upload. Die Datei hängt logisch an `objekt_id`. Bei einem ZIP-Upload bleibt lediglich die interne Ordnerstruktur des ZIPs als `virtual_path` erhalten. Das spart UI-Platz und eliminiert Path-Traversal-Lücken komplett.
2. **Batch-Summary statt Einzelliste ab > 20 Dateien:** Gruppiert Dateien nach Typ/Status im Links-Tab (z.B. *"📁 Natural Programme (.nsp): 412 bereit, 50 fertig, 2 Fehler [Alle bereiten analysieren]"*) mit einem Button *"Alle durchsuchen..."* (öffnet Modal mit Paginierung/Filter).

#### C. Antworten & Empfehlungen zu den Offenen Fragen (§10)
1. **Sofort-Analyse Default:** **Zustimmung.** Im Links-Tab Default `AUS`, im Chat-Schnell-Upload Default `AN`. (Tipp: Bei ZIP-Uploads > 10 Dateien die Checkbox "Sofort analysieren" im UI ausgrauen/verbieten oder mit Kosten-/Dauer-Warnung versehen).
2. **Quota:** **1 GB Default ist gut für Standard-SaaS, aber zu klein für Enterprise RE** (sobald PDFs, Access-DBs `.accdb` oder Binaries dazukommen). Empfehlung: Default **5 GB** pro Workspace, konfigurierbar in der `workspaces`-Tabelle + Hard-Limit pro Einzel-Upload (z.B. max. 250 MB pro Request).
3. **Datei-Versionierung:** **Ersetzen (Upsert)** reicht für v009 völlig. Durch den `sha256_hash` könnt ihr beim Überschreiben sofort prüfen: *Hat sich der Hash geändert?* Wenn Ja → `analyse_status` zurück auf `'bereit'` setzen (Re-Analyse nötig). Wenn Nein → Status `'fertig'` behalten!
4. **Analyse-Cancel:** **Ja, zwingend.** Insbesondere auf Batch-Ebene ("Queue für diesen Ordner leeren / laufenden Batch abbrechen"), falls der User merkt, dass er den falschen Ordner mit 1.000 Dateien getriggert hat.
5. **Multi-Objekt-Upload (1:1 vs. N:M):** Wenn GAIN und Wapha strikt getrennt sind, aber evtl. gleiche Copybooks/DDMs nutzen (oder ein Signavio-Prozessdokument 3 Sub-Prozesse beschreibt), ist eine 1:1 Bindung auf `file_storage` okay, **sofern** das Objekt-Link-System N:M erlaubt oder durch `sha256_hash`-Deduplizierung im Storage die Datei einfach an beiden Objekten ohne Speicherverdopplung hochgeladen werden kann. Bleibt für die Einfachheit bei **1:1 pro `file_storage`-Row** (mit Deduplizierung im Backend-Blob).
6. **Source-Code-Viewer:** **Absolutes Muss für RE-Akzeptanz!** Klickt der User im Links-Tab auf `AE0010N.NSP`, sollte sich ein Read-Only Monaco-Editor (oder Shiki/Prism Viewer) als Modal/Drawer öffnen (mit Zeilennummern, damit der KI-Chat auf `Zeile 142` verweisen kann!).
7. **Signavio-Viewer:** **Zustimmung (Später).** Aber Tipp: Wenn ihr später rendern wollt, konvertiert der Sidecar das proprietäre Signavio-JSON am besten in Standard **BPMN 2.0 XML** – dafür gibt es `bpmn-js` (Open Source von Camunda) als fertigen React-Viewer.
8. **Tab-Name "Zusammenfassung":** "Zusammenfassung" klingt nach einem kurzen KI-Abstract (3 Sätze). Wenn die `renderung.md` eher eine strukturierte Architektur-/Funktionsdokumentation des Knotens ist, sind **"Übersicht"** oder **"Dokumentation"** (bzw. **"Steckbrief"**) im Enterprise-EAM-Kontext treffender als "Zusammenfassung" oder "Konzept" (Konzept impliziert To-Be/Zukunft, RE ist aber As-Is/Ist-Zustand!). **Empfehlung: "Übersicht" oder "Doku".**

### Zusammenfassung der To-Dos vor Freigabe (Action Items)
1. [ ] Storage von Hierarchie-Pfaden entkoppeln (UUID/Hash-Keys im Object Storage statt Pfad-Ordnern auf Disk).
2. [ ] Zip-Slip/Zip-Bomb-Schutz, RLS auf `file_storage` und JWT-basierte `workspace_id` im Konzept festschreiben.
3. [ ] UI-Konzept im Links-Tab für >100 Dateien pro Knoten ergänzen (Gruppierung/Pagination) & manuelles Pfad-Textfeld streichen.
4. [ ] Klären, wie Objekt-Links nach Phase B von einem Sammel-Knoten (Library) auf die neu generierten Kind-Knoten (Programme) umgehängt werden.
5. [ ] JSON-Sniffing für Signavio statt pauschaler `.json`-Endungs-Zuweisung definieren.