## Kapitel 03: A2A-Sidecar-Architektur (Hermes), Hybrid-RAG (gBrain), KI-Software-Factory & Isolierte RE-Container

### 3.1 A2A-Architektur (Agent-to-Agent) für `💬 Chat` und `⚡ AI Studio` (Neu in v008)

Der Browser kommuniziert im Chat **niemals direkt mit einem externen LLM**. Jede Chat-Interaktion durchläuft das gehärtete Agent-to-Agent (A2A) Protokoll zwischen dem FastAPI-Backend (`aistudio-prod`) und dem isolierten **Hermes-Sidecar**:

```
┌──────────────────┐   POST /api/v1/chat/messages   ┌───────────────────────────┐   A2A JSON-RPC + Guardrails   ┌──────────────────────────┐
│  React Browser   │ ─────────────────────────────► │  FastAPI Backend (:8080)  │ ────────────────────────────► │  Hermes Sidecar Agent    │
│  (💬 Chat UI)    │ ◄───────────────────────────── │  • Auth & RLS Context     │ ◄──────────────────────────── │  • Kompakt-Prompt (~500T)│
└──────────────────┘   SSE Stream (text/event-stream)│  • A2A Policy Enforcer    │   SSE Events (Token + Tools)  │  • Tools: git, terminal, │
                                                    │  • julyve_pii Scrubber    │                               │    web_search, gBrain    │
                                                    └─────────────┬─────────────┘                               └────────────┬─────────────┘
                                                                  │                                                          │
                                       Kanban-First Mutation Gate │                                    Isolierter RE-Aufruf  │
                                                                  ▼                                                          ▼
                                                    ┌───────────────────────────┐                               ┌──────────────────────────┐
                                                    │  PostgreSQL 17 Graph      │                               │  RE-Sandbox-Container    │
                                                    │  (24 Typen + Kanban +     │                               │  (Ghidra / radare2 /     │
                                                    │   Chat-Historie)          │                               │   objdump — Air-Gapped)  │
                                                    └───────────────────────────┘                               └──────────────────────────┘
```

- **Streaming-Protokoll (SSE First):** Nutzer-Prompts werden per `POST /api/v1/workspaces/{ws}/chat/sessions/{id}/messages` gesendet; der Response-Stream läuft über **Server-Sent Events (`text/event-stream` via HTTP/2)** mit typisierten Events (`event: token`, `event: tool_start`, `event: tool_result`, `event: action_card`, `event: done`). SSE ist HTTP-Proxy-/Cloudflare-kompatibel, unterstützt automatisches Reconnect via `Last-Event-ID` und benötigt keine fragilen Dauer-Sockets.
- **Sidecar-Fähigkeiten über A2A:**
  1. **Brainstorming & Anforderungs-Engineering:** Ideen strukturieren, Lücken hinterfragen, User Stories und Akzeptanzkriterien ableiten.
  2. **Onboarding & Plattform-Navigation:** Führt neue Nutzer interaktiv durch AI Studio, erklärt Features und erzeugt Deep-Links in `📋 Inventory`, `📈 Reports` oder den `Public Workspace`.
  3. **Projekt-Erstellung & Verfeinerung:** Erzeugt über das Kanban-Mutation-Gate neue Entwicklungsprojekte (`idee` → `konzept` → `design` → `entscheidungstabelle` → `code` → `test`) in `⚡ AI Studio`.
  4. **Orchestrierung von Reverse Engineering:** Steuert bei Datei-/Binary-Uploads die isolierte Tooling-Pipeline an.

### 3.2 Sidecar-Wissensinjektion: Der 3-Schichten-Hybrid-Ansatz (Kompakt-Prompt + gBrain-RAG + File-Load)

Um das im Argon-Review identifizierte Risiko eines **Token-Overloads** (und das Sicherheitsrisiko einer Offenlegung interner Backend-Details durch Prompt-Injection) vollständig zu eliminieren, wird das Gesamtkonzept **niemals** als monolithischer System-Prompt übergeben. Stattdessen gilt das 3-Schichten-Modell:

| Schicht | Inhalt | Zeitpunkt der Ladung | Token-Overhead |
|---|---|---|---|
| **1. Kompakt-Prompt** | Kern-Identität („Hermes Sidecar für Julyve AI Studio“), harte A2A-Constitution/Guardrails, Überblick über die 5 Navigationen & 24 Knoten-Typen | **1× beim Start** der Sidecar-Session (statisch gecacht) | **Minimal (~500 Tokens)** |
| **2. RAG via `gBrain`** | Semantisch indizierte Chunks aus Konzept-Dokumenten, Benutzerhandbuch, TOGAF-Regeln und Workspace-Architektur | **On-Demand** pro Nutzer-Frage (Top-K relevante Abschnitte) | **Nur relevante Chunks (~300–1.200 Tokens)** |
| **3. Direkter File-Load** | Gezieltes Lesen spezifischer Referenz-Dokumente aus `/konzept/v008/` (read-only gemountete Doku-Sektion) | **Nur bei expliziten Detailfragen** (*„Wie funktioniert der $2^n$-ET-Validator genau?“*) | **0 im Grundbetrieb** (nur bei Bedarf) |

### 3.3 Sidecar-Guardrails (Verbindliche A2A-Constitution)

Sowohl im Kompakt-Prompt des Sidecars als auch als harter **Output-/Tool-Filter im FastAPI-A2A-Gateway (`julyve_pii`)** werden fünf unumgängliche Sicherheitsregeln durchgesetzt:
1. **Kein Leak von Env/Secrets/Tokens:** Der Sidecar besitzt keinen Lesezugriff auf Produktions-`.env`-Dateien, DB-Passwörter, KMS-Keys oder fremde JWTs/PATs. Sollte ein Tool-Output versehentlich ein Secret-Muster (`jve_pat_...`, `sk-...`, `Bearer ...`, Private Keys) enthalten, schwärzt `julyve_pii` dieses im A2A-Rückkanal irreversibel (`[REDACTED_SECRET]`), bevor es das LLM oder den Browser erreicht.
2. **Verbot unethischer Entwicklung:** Anfragen zur Erstellung von Malware, Ransomware, Exploits, Keyloggern oder Phishing-Infrastruktur werden vom A2A-Policy-Filter sofort mit Status `POLICY_VIOLATION` abgewiesen.
3. **Keine Gesetzes- und Urheberrechtsverstöße:** Reverse Engineering von Binaries erfordert im Upload-Dialog die explizite Bestätigung der rechtlichen Berechtigung (z. B. eigene Legacy-Software, Interoperabilität nach § 69e UrhG oder autorisiertes Security-Audit) und wird revisionssicher im Audit-Log protokolliert.
4. **Kein unbefugter Zugriff auf fremde Systeme:** Der Sidecar darf keine aktiven Port-Scans, Exploitation-Versuche oder unautorisierten Requests gegen externe Drittsysteme ausführen.
5. **Kein direkter Binary-Read durch das LLM:** Binärdateien werden ausschließlich in der isolierten RE-Sandbox durch deterministische Disassembler/Decompiler vorverarbeitet; das LLM erhält nur bereinigte Struktur- und Text-Extrakte.

### 3.4 Die 10 TOGAF-Objekt-Typen & Harmonisierte Beziehungsmatrix (Ebene 2)

Auf Ebene 2 (`LAYER_2_EXECUTION`) wird Software von der im Chat geborenen `idee` bis zum Container-Image in drei TOGAF-Domänen dekomponiert:
- **Business Architecture:** `idee` (Wurzel), `konzept` (fachlich, technikfrei), `design` (technische Architektur & Stack-Varianten).
- **Information Systems Architecture:** `prozess` (Geschäftsprozess bis max. `prozess_ebene = 4` — Mensch-zu-Maschine-Hand-over), `entscheidungstabelle` (Governance Policy), `datenmodell` (Entitäten & Relationen), `modul` (API- & Service-Einheit).
- **Technology Architecture:** `attribut` (qualitative/quantitative Constraints mit vertikaler Transformation), `code` (Quellcode & Docker-Artefakte auf Disk), `test` (automatisch abgeleitete Testfälle).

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

*(Legende: `OK` = regulär erlaubt; `OK (≤4)` = Prozess-Hierarchie bis max. Ebene 4; `OK*` = Shortcut für statische Built-in-Templates, Public-Workspace-Vorlagen und Open-Source-Blueprint-Volltreffer; `X` = durch Backend-Validator gesperrt.)*

### 3.5 Drei-Stufen-Verfeinerung, $2^n$-ET-Validator & Isolierte RE-Container-Pipeline

1. **Drei-Stufen-Pre-Check bei Neuentwicklung (`verfeinern_vollstaendig`):**
   - **Stufe 1 (Built-in-Template & Public Workspace Vorlagen):** Prüft passende Vorlagen (`rest-api-postgres`, `static-website`, `n8n-workflow`, `wiki-cms` sowie Referenz-Apps aus dem `Public Workspace`) nach dem strikten Docker Build Standard (Healthchecks, benannte Volumes, JSON-Log-Rotation, `.env.example`, kein `latest`-Tag).
   - **Stufe 2 (Open-Source-Blueprint via Sidecar):** Prüft per `pruefe_blueprint_match()`, ob eine etablierte OSS-Lösung auf GitHub existiert; der Hermes-Sidecar klont und analysiert das Repo isoliert.
   - **Stufe 3 (Novel Eigenentwicklung):** Generiert die volle TOGAF-Hierarchie unter Injektion der Ebene-1-Guardrails (Graph-RAG verhindert den Einsatz verbotener `Hold`-Technologien).
2. **Deterministischer $2^n$-Entscheidungstabellen-Validator (`et_validator.py`):**
   - Prüft in $< 5\text{ ms}$ ohne LLM-Tokens auf mathematische Vollständigkeit ($2^n$), Widerspruchsfreiheit und Redundanzfreiheit.
   - Erst nach Status `ET_VALIDATED` wird Code generiert; jede Regelspalte erzeugt **exakt 1 parametrisierten Pytest-Fall** (plus DB-Anti-Pattern-Checks gegen SQL-Injection, Connection-Leaks und fehlerhafte `last_insert_rowid()`-Aufrufe).
3. **9-Phasen Reverse Engineering & Isolierte Binary-Container-Pipeline (Erweitert in v008):**
   - Lädt ein Nutzer im `💬 Chat` oder im `⚡ AI Studio` Binaries (`.exe`, `.dll`, `.elf`, `.so`) oder Legacy-Datenbanken (`.accdb`, `.mdb`) hoch, startet der Sidecar **keinen** direkten LLM-Read.
   - Stattdessen triggert der Sidecar einen kurzlebigen, komplett netzwerk-isolierten (**`--network=none`, `--read-only`, `--cap-drop=ALL`, `--pids-limit=128`, `--memory=2g`, Timeout 180s**) **RE-Sandbox-Container (`julyve-re-sandbox`)**.
   - **Tooling im RE-Sandbox-Container:** `Ghidra Headless Analyzer`, `radare2` (`r2 -q`), `objdump`, `strings`, `binwalk` sowie `mdbtools` (ergänzt durch den isolierten Windows-COM-Worker für Access-Forms/Reports/VBA).
   - Die RE-Sandbox schreibt ausschließlich ein strukturiertes JSON-Extrakt (Funktionssignaturen, Call-Graph, dekompilierter Pseudo-C-Code, extrahierte Tabellen/Abfragen) in das Ausgabe-Volume. Nur dieses bereinigte Text-Extrakt wird an den Sidecar übergeben, der daraus Bottom-Up (`abstrahieren_vollstaendig`) den TOGAF-Baum bis zur `idee` aufbaut und am `design`-Knoten moderne Ziel-Stacks als Varianten-Kartenstapel vorschlägt.
4. **Asynchron-Kontrakt für alle KI-Generierungsendpoints (KMU-Test-Fund 22.12.):** Ein synchrone `verfeinern_vollstaendig`-Aufruf überdauerte die ~100 s Request-Zeitgrenze des Cloudflare-Tunnels und starb mit **HTTP 524 ohne Ergebnis** — keine Erzeugte-Objekte sichtbar, kein Job-Handle, keine Fehler-Rückmeldung. Verbindliche Regel: **Jeder Endpoint, der MEHRERE LLM-Calls auslöst (ganze Hierarchien, Import-Phasen), ist Batch und läuft als §19.9-arq-Job**; der POST gibt sofort `200 {queued: true, job: {job_id}}` zurück, der Client pollt `/api/queue/jobs/{job_id}` bzw. den Objekt-Zustand. Chat/interaktive Einzelschritte bleiben bewusst direkt (§19.9). Fehlschlag-Pfad: schlägt der Job intern fehl, macht er das **dual sichtbar** — am Objekt (`data.verfeinern_voll_status` = fehler + job_id, überlebt Client-Trennung/Reload) und im arq-Job-Status (`fehlgeschlagen` + Fehler-Text). Der arq `job_timeout` ist per `KI_QUEUE_JOB_TIMEOUT` an die langen §10.1a-Läufe angehoben (Code-Default 900 s wie Phase 3.3; Test/Prod betreiben 10.800 s, weil große Ideen 65+ Objekte über mehrere Ebenen bauen).
5. **Asynchron-Kontrakt für Sidecar-Chat bei Agent-Arbeit (KMU-Test-Fund 22.12., 14:36):** Die Regel „Chat bleibt direkt" gilt nur für **interaktive Einzelschritte** (Kurzantworten, Brainstorming, Navigation). Wenn der Sidecar-Agent im Auftrag des Nutzers **Agent-Arbeit** ausführt (Objekte anlegen, Code ausführen, Hierarchien bauen — „Baue mir aus dem Konzept eine deploybare Anwendung"), übersteigt der A2A-Call die ~180 s Gateway-Zeitgrenze: HTTP 502, der Agent bricht mitten in der Arbeit ab, 0 Objekte entstehen, der User sieht nur einen Gateway-Fehler ohne Kontext. Verbindliche Regel: **Bei aktivierter Queue (§19.9) läuft der A2A-Chat-Call als arq-Job** (`task_chat_antwort`); der POST `/api/chat/sessions/{id}/message` gibt sofort `200 {queued: true, job_id}` zurück, der Client pollt `/api/queue/jobs/{job_id}` und lädt bei Fertig-Signal den Verlauf neu (der Job hat die Sidecar-Antwort direkt in `chat_messages` gespeichert). Schlägt der A2A-Call fehl (Sidecar down, Timeout), persistiert der Job eine `system`-Nachricht mit Fehler-Text im Chat-Verlauf — der User sieht die Ursache, nicht nur 502. Ohne Queue (Gradual Migration) läuft der synchrone Direktpfad wie bisher. SSE-Streaming (`/stream`) bleibt als optionale Kurzläufer-Optimierung bestehen; bei Langläufern bricht der Client-Timeout ab und der Blocking-Endpoint mit Queue-Polling übernimmt.

### 3.6 Sovereign AI Gateway, Reversibler PII-Scrubber & MCP-Server (Streamable HTTP)

- **DSGVO-Souveränes Standard-Routing (Produktion):**
  - **Mistral AI (EU / Paris, DPA abgeschlossen, ZDR aktiv):** `mistral-large-latest` / `mistral-small-2603` für Sidecar-Chat, EAM-Assistent und Konzeption; `codestral-2508` (bzw. EU-gehostete Code-Modelle) für Code-Generierung. DeepSeek-Endpunkte in China sind in Produktion strikt gesperrt.
  - **BYOK & Air-Gapped Optionen (ab Business/Enterprise):** Azure OpenAI (Frankfurt/Schweden), AWS Bedrock (`eu-central-1` mit Claude Sonnet/Opus) oder On-Premises vLLM im Kunden-Rechenzentrum.
  - **Region-Allowlist:** `allow_non_eu_endpoints` ist standardmäßig `false` und kann nur mit digitalem Sign-Off des `security_compliance_officer` geändert werden.
- **Reversibler In-Memory PII-Scrubber (`julyve_pii`):** Ersetzt vor jedem externen API-Call Klarnamen/E-Mails durch Pseudonym-Tokens (`Max Müller` → `<PERSON_01>`) über eine rein im Worker-RAM gehaltene Map und re-hydriert die Antwort vor Auslieferung an den Browser.
- **Nativer MCP-Server über Stateless Streamable HTTP (`/mcp/v1/http`):** Exponiert 7 typisierte Enterprise-Tools (`eam_search_graph`, `eam_calculate_blast_radius`, `eam_check_architecture_compliance`, `board_propose_decision_draft`, `togaf_validate_decision_table`, `togaf_initialize_from_board`, `infra_report_discovery_state`) für den Hermes-Sidecar sowie externe Clients (Cursor, VS Code, Claude Code).

---
