# Julyve v006 — Dokument 03: KI-Entwicklung (Ebene 2)

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [03_ki_entwicklung.md ← Sie befinden sich hier] · 00_zielbild · 01_eam_datenmodell · 02_ui_konzept · 04_multi_tenant · 05_bezahllmodell · 06_technologie_stack · 07_roadmap · 99_argon_review
**Querverweise:** Datenmodell der 10 Ebene-2-Typen + Lifecycle-Klasse D siehe `01_eam_datenmodell.md § 1 und § 5` · Split-Screen-Bridge-UI siehe `02_ui_konzept.md § 10` · Agenten-Session-Flag/RLS siehe `04_multi_tenant.md § 7` · Credit-Abrechnung siehe `05_bezahllmodell.md § 4`

---

## 1. Die KI-Software-Factory

Aus getroffenen Architekturentscheidungen heraus entwirft Ebene 2 neue Anwendungen, verifiziert die Geschäftslogik **mathematisch** über $2^n$-Entscheidungstabellen, testet und deployt in die Ziel-`RunEnvironment`. Der 10-stufige TOGAF-Objektbaum:

```
idee ──► attribut / konzept / design ──► prozess / entscheidungstabelle /
         datenmodell / modul ──► code & test       (inkl. 9-Phasen Legacy Reverse Engineering)
```

Lifecycle (Klasse D): `PLAN` → `AI_GENERATING` → `AI_REFINED` → `ET_VALIDATED` → `TEST_PASSED` / `TEST_FAILED` → `DEPLOYED_PRODUCTION`. Springt `idee` auf `DEPLOYED_PRODUCTION`, setzt der Closed-Loop-Trigger automatisch die gekoppelte `Application` (Ebene 1) auf `ACTIVE` und das `ITArchitecture`-Objekt auf `BOARD_VERIFIED`.

## 2. AI Studio

Bedient über `/studio` (TopNav-Punkt *⚡ AI Studio & Board*, siehe `02_ui_konzept.md § 2`):

1. **TOGAF-KI-Entwicklungs-Canvas** — React-Flow-v12-Objektbaum (20–250 Knoten pro App; Engine-Begründung: `06_technologie_stack.md § 3`) mit Varianten-Stapel: Knoten-Verfeinerung erzeugt bis zu 3 Varianten, die aktive Variante (`is_active_variant = true`) fließt in die Code-Generierung ein.
2. **$2^n$-Entscheidungstabellen-Editor** — visuelle Bearbeitung der Eingangsbedingungen/Regeln; Validierung durch den deterministischen Validator (§ 3).
3. **9-Phasen Legacy Reverse-Engineering Wizard** — strukturierter Import bestehender Systeme (Code-, DB-, API-, Prozess-Extraktion) in einen Ebene-2-Baum; Ergebnisse landen per Bottom-Up-Auto-Sync als `DataObject`/`Interface` im Inventory (`02_ui_konzept.md § 10`).
4. **Run Environments (Ebene 0)** — Verwaltung der Deployment-Ziele (Azure, AWS, GCP, OEDIV On-Prem, Local Docker) inkl. Guardrail-Bereitstellung.
5. **Graph-RAG Kontext-Builder** — injiziert die Ebene-1-Guardrails strikt in jeden LLM-System-Prompt: erlaubter `TechnicalStack`-Ring (`Adopt`), verbotene Technologien (`Hold`), Schnittstellen-Verträge, geerbte KRITIS/GDPR/RTO-Auflagen. Dadurch schlägt die KI **garantiert keine verbotenen Bibliotheken** vor.

Das **Architecture Board** (`/board`, Klasse-C-Lifecycle mit 4-Owner-Board-Gate und Veto-Rechten) ist besprochen in `01_eam_datenmodell.md § 6.4`.

## 3. Deterministischer ET-Validator (`et_validator.py`)

Der Kern der deterministischen Verifikation — ein reiner DB/Laufzeit-Prozess, **0 LLM-Tokens**:

1. Der Editor/Baum definiert $n$ Eingangsbedingungen → die KI (oder der Architekt) stellt die $2^n$-Spalten der Entscheidungstabelle.
2. Der Validator prüft in Millisekunden (Beispiel $2^4 = 16$ Regeln: **4 ms**):
   - **Vollständig:** alle $2^n$ Kombinationen vorhanden (keine Lücken),
   - **Widerspruchsfrei:** keine zwei Spalten decken dieselbe Bedingungskombination ab,
   - **Redundanzfrei:** keine identischen Spalten.
3. Ergebnis `ET_VALIDATED` setzt den Lifecycle-Status des `entscheidungstabelle`-Knotens; erst danach darf die Code-Generierung starten.
4. Für jede ET-Spalte wird beim Code-Build **exakt 1 parametrisierter Pytest-Fall** erzeugt (1:1-Test-Coverage der Geschäftslogik, Audit-Beweis nach IDW PS 330 — siehe `00_zielbild.md § 4`, Journey 4).

Regulatorische Kopplung: Der **AI Owner** legt im Board fest, welche Geschäftsregeln zwingend durch deterministische ETs statt durch probabilistische LLM-Prompts abgesichert werden müssen (`01_eam_datenmodell.md § 6.4`).

## 4. Code-Generierung, Drift-Check & Deployment

1. **Generate Code & Run Pytest Suite (Hermes A2A):** Für die Wurzel-`idee` erzeugt das Gateway (§ 5) die komplette Anwendung (z. B. FastAPI inkl. REST-Client-Anbindung an den Ebene-1-`Interface`-Vertrag `IF-104`) plus die parametrisierten Test-Suiten.
2. **Architecture Drift Detector (Deployment-Gate):** scannt vor dem Build `requirements.txt`, `docker-compose.yml` und Ports/Protokolle gegen das EAM-Inventory (Adopt-Ring, Interface-Verträge). Ergebnis `PASSED` oder Block. Drei Drift-Klassen mit Owner-Eskalation (`01_eam_datenmodell.md § 6.5`): Tech-/Infra-Drift → IT Owner · Daten-/PII-Drift (deklarierte `datenmodell`-Spalten ohne VVT-Eintrag im `DataObject`) → Data Owner · KI-Modell-/Logik-Drift (unfreigegebenes Modell oder ET-lose Logik) → AI Owner + sofortiger Block.
3. **Hermes A2A Runner:** führt Tests in isolierter Sandbox aus (`24/24 PASSED` → `TEST_PASSED`) und deployt den Container auf die Staging-`RunEnvironment`. Der A2A-Execution-Bus ist zugleich die Ebene-0-Schnittstelle für Container-Builds und Cloud-Discovery (Azure/AWS/OEDIV, BMC-Helix-CMDB-Sync — die produktiven Integrationen laufen über **Service-Accounts**, nicht über User-Keys: `04_multi_tenant.md § 4`).
4. **Closed-Loop-Rückkopplung:** PostgreSQL-Trigger setzen `Application → ACTIVE`, legen das Quality-Seal-Sign-Off den 4 Ownern vor (`01_eam_datenmodell.md § 6.3`), Board-Ticket → `BOARD_VERIFIED`.

**Zero-Trust beim Drift-Fix:** Auch der **Drift Detector selbst** ist kein Schreib-Vertrauenspfad — schlägt er (KI-unterstützt) Konfigurationsänderungen auf genehmigten Objekten vor, geschieht das über denselben Proposed-Change-Draft-Mechanismus (§ 6).

## 5. Multi-LLM-Routing & Sovereign AI Gateway

**Mistral EU** (`mistral-large-latest` / `codestral-latest`, Paris, Zero Data Retention) bleibt der vorkonfigurierte, DSGVO-souveräne Default. Der **Julyve Sovereign Model Router** erlaubt pro Workspace oder pro Task-Typ konfigurierbares Routing inkl. **BYOK** (`05_bezahllmodell.md § 5`):

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ JULYVE SOVEREIGN AI GATEWAY (Unified Tool-Call, JSON-Schema & Token-Accounting Layer)               │
│  • PII-Scrubber & Secret-Redactor (vor jedem externen API-Call)                                     │
│  • Deterministisches Cost- & Token-Tracking in `architecture_nodes.token_usage_stats`               │
│  • Automatic Circuit Breaker & Fallback (Timeout/429 → Wechsel auf Fallback-Provider in < 200 ms)   │
│  • Region-Allowlist-Validierung (EU-Endpunkte per Default; Non-EU nur mit DPO-Sign-Off)             │
│  • Reversible PII-Tokenisierung (RamMap im Gateway, siehe § 6)                                       │
└──────────┬────────────────────────────┬────────────────────────────┬───────────────────────────────┘
           │ Default (EU Sovereign)     │ BYOK Option 1              │ BYOK Option 2 / Air-Gapped
           ▼                            ▼                            ▼
┌──────────────────────┐   ┌────────────────────────┐   ┌─────────────────────────────────────┐
│ MISTRAL AI (EU/Paris)│   │ AZURE OPENAI (EU-Tenant│   │ AWS BEDROCK (Frankfurt              │
│ • mistral-large-2512 │   │ Frankfurt/Sweden)      │   │ eu-central-1)                       │
│ • codestral-2508     │   │ • GPT-6 / GPT-5.4      │   │ • Claude 4.5 Sonnet / Opus          │
│ • ZDR Enforced       │   │ • Private Link / VNet  │   │ On-Prem vLLM/OEDIV · Qwen-3-72B,    │
└──────────────────────┘   └────────────────────────┘   │ Llama-4-70B · 100 %-In-House-GPU    │
                                                        └─────────────────────────────────────┘
```

Aufgaben-spezifisches Routing (Best-of-Breed, im Workspace-Setting `workspaces.settings.ai_routing`):

| Task-Klasse | Default-Routing |
|---|---|
| EAM-Assistent & Beschreibungs-Generierung | Mistral Large EU (schnell, günstig, EU-souverän) |
| Komplexe Board-Alternativen & Risiko-Analyse | Claude 4.5 Opus (Bedrock Frankfurt) oder GPT-6 (Azure EU) |
| Hochgeschwindigkeits-Code-Generierung (Ebene 2) | Codestral 2508 oder Claude 4.5 Sonnet |
| KRITIS-/VS-NfD-Projekte | On-Prem vLLM-Endpunkt im eigenen Rechenzentrum |

## 6. PII-Scrubber mit Re-Hydration (Argon-Befund 4.4)

Der PII-Scrubber vor jedem externen Call arbeitet **reversibel**, damit Reports nicht mit `[REDACTED_PERSON_1]`-Artefakten enden:

1. Vor dem LLM-Call ersetzt das Gateway personenbezogene Tokens pseudonym (`Max Müller` → `<PERSON_01>`), die Pseudonym-Map verbleibt ausschließlich im RAM des Worker-Prozesses (kein Persistieren).
2. In der LLM-Antwort werden `<PERSON_01>` & Co. vor der Auslieferung an den User zurückübersetzt (`<PERSON_01>` → `Max Müller`).
3. Secrets (API-Keys, Internal-URLs) werden irreversibel redacted und **nie** re-hydriert.

## 7. MCP-Server als Streamable HTTP (Argon-Fix 7)

Der native MCP-Server exponiert die 7 typisierten Enterprise-Tools an Cursor, VS Code und Claude Code:

| Tool | Zweck |
|---|---|
| `eam_search_graph` | Graph-Suche mit RLS/ACL-Kontext |
| `eam_calculate_blast_radius` | 2-Hop-Blast-Radius über `architecture_edges` |
| `eam_check_architecture_compliance` | Adopt/Hold-Ring-Compliance-Check |
| `board_propose_decision_draft` | ADR-Entwurf (landet als Draft, nie direkt `APPROVED`) |
| `togaf_validate_decision_table` | Serverseitiger Aufruf des ET-Validators |
| `togaf_initialize_from_board` | Ebene-2-Baum aus Board-Beschluss initialisieren |
| `infra_report_discovery_state` | Cloud-Discovery-Status (Ebene 0) |

**Transport (Fix begründet):** Der offizielle MCP-Standard hat das alte zustandsbehaftete Dual-Endpoint-SSE-Protokoll zugunsten von **Streamable HTTP (`/mcp/v1/http`, optional mit SSE-Upgrade für Streams) abgelöst**. v006 implementiert den MCP-Server zwingend als **stateless Streamable-HTTP-Endpoint** — nicht mehr als langlaufende `/mcp/v1/sse`-Verbindung: Klassische SSE-Sockets blockieren bei vielen gleichzeitigen Nutzern dauerhaft Uvicorn-Worker-Prozesse und erzeugen hinter Load-Balancern (Traefik/Cloudflare) alle 60–100 s Reconnect-Stürme. Authentifizierung ausschließlich via `Authorization: Bearer jve_pat_…` (nicht Query-Parameter — siehe `04_multi_tenant.md § 7.3`), MCP-Zugriff nur bei `mcp_enabled = true` des Keys, und jedes agentic-Request läuft mit `app.is_agentic_session = true` (§ 8).

## 8. Zero-Trust Agentic Mutation Gate (Argon-Fix 3)

**Fix begründet:** Der Versuch des Multi-Tenant-Dokuments v3, Agenten-Zugriff nur über einen `mcp_enabled`-Boolean plus 1:1-Rollen-Erbung zu regeln, hätte das zentrale Versprechen von v005 übertreten: Ein Chief Architect mit `mcp_enabled = true` hätte einem Agenten (Cursor/Claude Code) effektiv `org_super_admin`-Schreibrechte auf genehmigte Objekte gegeben.

v006 regelt:

1. **`app.is_agentic_session`** wird bei **jedem** PAT/API-Key-Zugriff durch die Middleware gesetzt (`04_multi_tenant.md § 7.2`, Fix 3+4).
2. **DB-Trigger `trg_agentic_mutation_gate`:** Wenn `current_setting('app.is_agentic_session', true) = 'true'` und ein Schreibzugriff ein Objekt mit Quality Seal `APPROVED` (oder Board-Status `BOARD_APPROVED`) treffen würde, wird das `UPDATE` abgefangen und anstatt es auszuführen ein Draft in `proposed_node_changes` erzeugt.
3. **Freigabe:** Der zuständige Owner (BO/DO/IO/AO, je nach betroffener Feld-Säule) genehmigt per 1-Klick im Side-by-Side-Diff-Approval (`02_ui_konzept.md § 9`).
4. **Erbeben bleibt:** Der Agent kann niemals mehr als der User (`04_multi_tenant.md § 4`) — aber selbst der User bekommt den Agenten-Kontext als separaten Genehmigungspfad. Ein Mensch klickt anders als ein LLM-Agent; das Gate trennt die beiden Pfade auf DB-Ebene.

Das Gate gilt **immer** — nicht nur für MCP über PAT, sondern für jeden agentic-Session-Pfad (auch Browser-KI-Flows mit `p_is_agent => true` in `init_request_context()`, `01_eam_datenmodell.md § 4.2`).

---

**Weiter:** `04_multi_tenant.md` — Schema-pro-Tenant, zweistufiges RBAC, Service-Accounts, Warm-Standby-Pool und der Auth-Middleware-Flow.
