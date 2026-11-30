## Kapitel 11: Harmonisierungs-Protokoll (v006 → v007 → v008) & Umsetzungs-Roadmap

### 11.1 Konsolidierte Evolutions-Matrix (v007 → v008)

| Architektur-Bereich | Stand in v007 | Erweiterung / Neuerung in v008 |
|---|---|---|
| **Primärer Einstieg & User-Journey** | Einstieg über `Dashboards`; 6 Top-Level-Navigationen (`Dashboards`, `Inventory`, `Reports`, `Diagrams`, `AI Studio & Board`, `More`) | **Chat-First Einstieg (`/w/{slug}/chat`)**; **5 fokussierte Haupt-Navigationen:** `💬 Chat` \| `⚡ AI Studio` \| `📋 Inventory` \| `📈 Reports` \| `📉 Diagrams` (plus `More ▾`). |
| **Dashboards (`📊 Dashboards`)** | Position #1 in der Top-Navigation | Bleiben technisch vollständig erhalten (12-Spalten-Bento, ECharts 5.5, AI-Act-Triage), wandern unter `More ▾`; **Redesign-Konzept auf M5 zurückgestellt**. |
| **KI-Kommunikation im Chat** | Assistent-Drawer; Fokus auf direkte Modell-Aufrufe über Sovereign AI Gateway | **A2A-Protokoll an den Hermes-Sidecar** (inkl. Tools `terminal`, `git`, `web_search`, `execute_code`), SSE-Streaming und harte A2A-Constitution/Guardrails. |
| **Sidecar-Wissens-Injektion** | Gefahr zu großer System-Prompts | **3-Schichten-Hybrid-Ansatz:** Statischer Kompakt-Prompt (~500 Tokens) + On-Demand RAG über **gBrain** + gezielter File-Load aus `/konzept/v008/`. |
| **Reverse Engineering von Binaries** | 9-Phasen-RE für Code, URLs und Access-DBs (`.accdb`/`.mdb`) | Erweitert um **isolierte Ephemeral-Container (`julyve-re-sandbox`)** mit `Ghidra Headless`, `radare2` und `objdump` (`--network=none`); LLM erhält ausschließlich Text-Extrakte. |
| **Vorlagen & Onboarding** | 4 statische Built-in-Templates im Backend | **Public Workspace „Public Vorlagen“** (`a1b2c3d4-0000-0000-0000-000000000001`, Tier `public`, RLS aktiv) mit **1-Klick „Kopieren in meinen Workspace“**. |
| **Datenbank-Schema (Tenant)** | 24 Knoten-Typen (`architecture_nodes`), `kanban_tasks`, `task_touched_nodes` | Nahtlos ergänzt um **`chat_sessions`**, **`chat_messages`** (inkl. GIN-Volltextindex) und **`chat_attachments`** unter identischem RLS- und Crypto-Shredding-Schutz. |

### 11.2 Verbindliche Umsetzungs-Roadmap (Meilensteine M1 bis M5)

1. **M1 — Fundament, Domain-Sync & Public Workspace (Abgeschlossen / Finalisierung):**
   - DNS/Cloudflare-Tunnel für `aistudio.julyve.de` und `aistudio-test.julyve.de` (inkl. 301-Redirect von `ki-entwicklung.julyve.de`).
   - Public Workspace `a1b2c3d4-0000-0000-0000-000000000001` („Public Vorlagen“) inkl. RLS-Policy und Deep-Clone-Endpunkt (`POST /api/v1/workspaces/{ws}/clone-from-public`) bereitstellen.
2. **M2 — `💬 Chat`-Einstieg, A2A-Sidecar-Integration & Hybrid-RAG (Fokus v008 Phase 1):**
   - Umstellung der Top-Navigation auf die 5 Haupt-Navigationen (`💬 Chat` als Default-Route).
   - Migration der Tenant-Schemata um `chat_sessions`, `chat_messages` und `chat_attachments`.
   - Anbindung des Hermes-Sidecars via A2A/SSE inkl. Kompakt-Prompt (~500 Tokens), gBrain-RAG-Connector, File-Load (`/konzept/v008/`) und `julyve_pii`-A2A-Guardrails.
3. **M3 — `⚡ AI Studio` Übergang, Kanban-First Core & Isolierte RE-Sandbox (Fokus v008 Phase 2):**
   - Implementierung der interaktiven Projekt-Action-Cards im Chat für den 1-Klick-Übergang `💬 Chat → ⚡ AI Studio`.
   - Rollout des Ephemeral-Containers `julyve-re-sandbox` (Ghidra/radare2/objdump mit `--network=none`) für Binary-Uploads aus Chat und AI Studio.
   - Vollständige Aktivierung von `kanban_tasks`, `task_touched_nodes` (Pre-Flight Check) und `DeploymentInstance` (24. Typ).
4. **M4 — `📋 Inventory` Closed-Loop & Nächtliches Zero-Token E2E-System (`aistudio-test`):**
   - Automatische Fact-Sheet-Dokumentation deployter Software aus `⚡ AI Studio` im `📋 Inventory`.
   - Aktivierung des Hermes-Cronjobs (`02:30 Uhr`) mit Ephemeral Schema Cloning (`julyve_ws_e2e_sandbox`), allen 11 Playwright-Journeys (inkl. `00_chat_a2a_and_public_templates.spec.ts`) und Single-Shot Sidecar-Auditor.
5. **M5 — Dashboard-Überarbeitung v008 (Nachgelagert):**
   - Konzeption und Rollout der neuen, auf den Chat-First- und Software-Factory-Workflow zugeschnittenen Dashboards (inkl. EU-AI-Act-Triage-Wizard).

---
