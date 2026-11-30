## Kapitel 00: Zielbild, Vision & Strategieprinzipien

### 0.1 Die Vision v008: Vom Chat-Einstieg über die KI-Software-Factory bis zur EAM-Governance

**Julyve AI Studio** (`https://aistudio.julyve.de`) transformiert Enterprise Architecture Management (EAM) und Software-Engineering von einer passiven Dokumentationsdisziplin in eine aktive, KI-gestützte Ausführungsmaschine. 

Mit **Version v008** vollzieht die Plattform die entscheidende Evolution in der User-Journey: **Der Nutzer startet dort, wo der unmittelbare Wert entsteht — im interaktiven Gespräch mit dem Hermes-Sidecar (`💬 Chat`)** — und folgt dann organisch seinem natürlichen Entwicklungs- und Governance-Workflow:

```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│  1. 💬 CHAT      │ ──► │  2. ⚡ AI STUDIO │ ──► │  3. 📋 INVENTORY │ ──► │  4. 📈 REPORTS   │
│  Idee & Upload   │     │  TOGAF-Baum      │     │  Fact Sheets &   │     │     &            │
│  via A2A-Sidecar │     │  2^n-ET, Code &  │     │  4-Säulen-       │     │  5. 📉 DIAGRAMS  │
│  Brainstorming   │     │  Kanban-Deploy   │     │  Governance      │     │  IT-Landschaft   │
└──────────────────┘     └──────────────────┘     └──────────────────┘     └──────────────────┘
```

Unter der Haube vereint Julyve AI Studio als weltweit erste Plattform **drei Ebenen mit 24 kanonischen Knoten-Typen in einem einzigen, transaktionalen PostgreSQL-17-Graphen**:

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ EBENE 0: RUNTIME, INFRASTRUCTURE & FINOPS LAYER (2 Typen: RunEnvironment, DeploymentInst.) │
│  • Azure | AWS | GCP | On-Premises (OEDIV) | Local Docker  ──► FinOps, SBOM, Drift, A2A    │
│  • Physischer Drill-Down via ltree: RunEnvironment ──► DeploymentInstance (v1.2.0, PROD)   │
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ stellt Laufzeit, Netzwerk & Guardrails bereit        │ 4. Auto-Deploy
                     ▼                                                      │ (Kanban + A2A)
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 1: EAM INVENTORY & GOVERNANCE LAYER (12 kanonische EA-Standard-Typen)                 │
│  • Objective | ITArchitecture | BusinessCapability | Process | UserGroup | Project         │
│  • Application | Interface | DataObject | ITComponent | Provider | TechnicalStack          │
│  • Verbindliches 4-Säulen-Ownership (Business, Data, IT & AI Owner) + Quality Seal Gate    │
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ 1. Chat-Brainstorming / Board-Beschluss + Graph-RAG  │ 5. Closed-Loop
                     ▼    (Single Unified PostgreSQL Graph — ACID!)         │    & Drift-Check
┌───────────────────────────────────────────────────────────────────────────┴────────────────┐
│ EBENE 2: TOGAF KI-ENTWICKLUNGS- & TRANSFORMATIONS-LAYER (10 Typen)                         │
│  • idee ──► attribut / konzept / design ──► prozess / entscheidungstabelle /               │
│    datenmodell / modul ──► code & test (inkl. 9-Phasen Legacy Reverse Engineering)         │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Der **Closed Loop** arbeitet vollständig deterministisch:
1. **Chat-Brainstorming & Architektur-Board-Beschluss (`💬 Chat` & Ebene 1):** Ausarbeitung einer neuen Idee, Upload von Anforderungen/Binaries im Sidecar-Chat oder Identifikation einer Legacy-Ablösung im TIME-Report, inklusive Blast-Radius-Analyse und Board-Freigabe (`BOARD_APPROVED_WITH_CONDITIONS`).
2. **KI-Generierung & Mathematische Verifikation (`⚡ AI Studio` & Ebene 2):** Aufbau des TOGAF-Objektbaums unter strikten Ebene-1-Guardrails (Graph-RAG), deterministische $2^n$-Entscheidungstabellen-Prüfung (0 LLM-Tokens) und automatische Ableitung parametrisierter Pytest-Suites (1 Regel = 1 Testfall).
3. **Kanban-Orchestrierte Pipeline & Runtime-Rollout (Ebene 0):** Build einmalig (`ARTIFACT_BUILT` inkl. CycloneDX-SBOM), stufenweise Promotion (`DEV` → `TEST` → `STAGING` → `PROD`) als `DeploymentInstance` unter Durchsetzung des 4-Augen-Prinzips (Segregation of Duties nach IDW PS 330).
4. **Closed-Loop-Rückkopplung (Ebene 0 → Ebene 1 & 2):** Erreicht eine `DeploymentInstance` auf einer `PROD`-`RunEnvironment` den Status `ACTIVE` (`RUNNING`), setzt ein PostgreSQL-Trigger die Vorgänger-Instanz auf `END_OF_LIFE`, den `code`-Knoten auf `DEPLOYED_PRODUCTION`, die logische `Application` im `📋 Inventory` auf `ACTIVE` und das Board-Ticket auf `BOARD_VERIFIED`.

### 0.2 Markenkern & Namenskonvention (v007/v008 Standard)

Um Markenrechtskonflikte im deutschen Softwaremarkt (Nizza-Klasse 9) auszuschließen und die Dachmarke zu stärken, gilt verbindlich:
- **Unternehmens- & Dachmarke:** **Julyve — Architekturbüro für KI** (`https://julyve.de`)
- **Plattform- & Produktname:** **Julyve AI Studio** (kurz: **AI Studio**)
- **Produktiv-Instanz:** `https://aistudio.julyve.de` (interner Container: `aistudio-prod:8080`)
- **Test- & Staging-Instanz:** `https://aistudio-test.julyve.de` (interner Container: `aistudio-test:8081`)
- *(Hinweis: Der frühere Arbeitstitel „LeanAI“ sowie die Subdomain `ki-entwicklung.julyve.de` sind vollständig durch `AI Studio` bzw. `aistudio.julyve.de` abgelöst; bestehende Aufrufe auf `ki-entwicklung.julyve.de` leiten per HTTP 301 permanent auf `aistudio.julyve.de` weiter.)*

### 0.3 Zielgruppe & Referenz-Pilot (AHD / GEHE)

**Alliance Healthcare Deutschland (AHD)** und **GEHE** bilden den Referenz- und Pilot-Maßstab:
- **Bestands-Volumen (Test-/Referenz-Cluster):** Bis zu **14.463 reale Architektur-Knoten** (354 Applications, 13.203 IT-Components, 501 Interfaces, 107 Business Capabilities, 89 Data Objects, 57 Run Environments), 28+ Enterprise-Reports und 28+ Architektur-Diagramme.
- **Compliance-Rahmen:** DSGVO (Art. 30 VVT), KRITIS (§ 8a BSIG), Pharma-GDP, SOX, EU AI Act sowie IDW PS 330.
- **Drei Zielsegmente im Vertrieb:**
  1. **Konzerne mit bestehendem SAP LeanIX** (1-Klick-Migrationspfad, identische Inventory-/Report-UX, drastischer TCO-Vorteil + integrierter Sidecar-Chat & KI-Software-Factory).
  2. **Mittelstand & Entwicklerteams ohne EAM-System** (Sofort-Einstieg über `💬 Chat` und die Vorlagen-Gallery im `Public Workspace`, Self-Registration ohne Kreditkarten-Schranke, `LIGHT`-Governance-Profil).
  3. **Regulierte Branchen / Air-Gapped** (Sovereign AI Gateway mit Mistral EU als Default, BYOK für Azure/AWS EU oder 100 % In-House On-Prem vLLM).

### 0.4 Die drei verbindlichen Strategieprinzipien: Chat First, Kanban First & Rust First

#### Prinzip 1: Chat First via A2A-Sidecar (Neu in v008)
**Jede Interaktion mit der KI läuft über das Agent-to-Agent (A2A) Protokoll an den isolierten Hermes-Sidecar — niemals ungefiltert vom Browser direkt an ein externes LLM.**
- Der `💬 Chat` ist der zentrale Einstiegspunkt für Brainstorming, Onboarding, Plattform-Navigation, Datei-/Binary-Uploads und Projekt-Initialisierung.
- Ein mehrschichtiges **Hybrid-Wissensmodell (Kompakt-Prompt ~500 Tokens + gBrain-RAG + On-Demand File-Load)** verhindert Token-Overload und schützt die Plattform-Architektur vor Prompt-Injection.

#### Prinzip 2: Kanban First
**Jede schreibende Mutation am Architektur-Graphen — ob aus dem Sidecar-Chat angestoßen, als KI-Verfeinerung im AI Studio, als Zero-Trust-Änderungsvorschlag, Code-Review, Build, Stage-Promotion oder Rollback — wird zwingend als Kanban-Auftrag (`kanban_tasks`) kanalisiert.**
- **Der Graph ist Zustand, das Kanban ist Bewegung:** `architecture_nodes` und `architecture_edges` bleiben frei von flüchtigen Lock-, Workflow- oder Pipeline-Zuständen.
- **Pre-Flight Conflict Detection statt Merge-Hölle:** Konflikte werden bereits beim Anlegen eines Tasks über die `ltree`-Berührungsmatrix (`task_touched_nodes`) erkannt und verhindert.
- **Pipeline = Task-Kette:** Build, Promote, Approval-Gate und Rollback sind verkettete Kanban-Tasks (`task_dependencies`).

#### Prinzip 3: Rust First (wo es messbar zählt)
**Performance-kritische Algorithmen und sicherheitsrelevante Kernkomponenten werden als native Rust-Extensions (PyO3) implementiert**, während API-Routing, Orchestrierung und UI produktiv in Python (FastAPI) und TypeScript (React) verbleiben:
- `julyve_graph` — Blast-Radius-BFS über zehntausende Kanten ($42\text{--}93\times$ schneller als Python).
- `julyve_ltree` — Subtree-, Ancestor- und LCA-Traversierung für $>10.000$ Knoten.
- `julyve_mcp` — Stateless Streamable-HTTP MCP-Server inkl. Zero-Trust-Mutation-Gate.
- `julyve_pii` — Reversibler In-Memory PII-Scrubber & Secret-Redactor im Sovereign AI Gateway und A2A-Bus.
- `julyve_kanban_conflict` — Sub-5ms Pre-Flight-Overlap-Berechnung auf der Berührungsmatrix sowie SHA-256-Hash-Verkettung (`audit_signature`).

---
