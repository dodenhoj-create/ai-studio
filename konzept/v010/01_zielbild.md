## Kapitel 00: Zielbild, Vision & Strategieprinzipien (v010)

### 0.1 Die Vision v010: Von der IT-Unabhängigkeit über die KI-Software-Fabrik bis zum produktiven Betrieb

**Julyve AI Studio** (`https://aistudio.julyve.de`) beendet die Ära teurer, unflexibler Alt-IT, passiver EAM-Lizenzblöcke und einseitiger Vendor-Abhängigkeiten. Moderne KI entwickelt heute bereits auf höchstem Niveau – **Julyve AI Studio lenkt diese Kraft in verbindliche Konzern-Architektur, mathematisch verifizierte Geschäftslogik, eingebaute EU-Compliance und sofortigen Produktivbetrieb.**

Mit **Version v010** schließen sich Produktarchitektur und Geschäftsmodell zu einer durchgängigen **Product-Led Enterprise Plattform** zusammen:
- **Sofortiger Einstieg ohne Vertriebshürde:** Jeder Nutzer startet direkt über die Website (`https://julyve.de` → „Jetzt kostenlos bauen“) in der Self-Registration (Kapitel 18), landet unmittelbar im produktiven **`💬 Chat`** mit Zugriff auf die **`Public Vorlagen`**-Gallery und erlebt den AI Softwarebau sofort selbst.
- **Vollständiger Closed-Loop (Chat → Build → Managed Run / Eigenbetrieb → Aktives EAM):** Vom ersten Gespräch über deterministische Regelprüfung ($2^n$-Entscheidungstabellen), Agent-Native Clean Architecture (Kapitel 12), isolierte Legacy-Konsolidierung (Kapitel 13/13a) und 4-Augen-Freigabe bis zum **produktiven Betrieb im Julyve EU Managed Run Hub** (Kapitel 19) oder im **Air-Gapped Konzern-Rechenzentrum**.

```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│  1. 💬 CHAT      │ ──► │  2. ⚡ AI STUDIO │ ──► │  3. 🚀 RUN HUB / │ ──► │  4. 📋 INVENTORY │
│  Idee, Vorlagen  │     │  TOGAF-Baum      │     │     EIGENBETRIEB │     │  & 📈 REPORTS /  │
│  & Legacy-Upload │     │  2^n-ET, Code &  │     │  ODDS-Deploy     │     │  📉 DIAGRAMS     │
│  via A2A-Sidecar │     │  Kanban-Gate     │     │  (Cloud/On-Prem) │     │  Closed-Loop EAM │
└──────────────────┘     └──────────────────┘     └──────────────────┘     └──────────────────┘
```

Unter der Haube vereint Julyve AI Studio **drei Ebenen mit 24 kanonischen Knoten-Typen in einem einzigen, transaktionalen PostgreSQL-17-Graphen**:

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ EBENE 0: RUNTIME, INFRASTRUCTURE & FINOPS LAYER (2 Typen: RunEnvironment, DeploymentInst.) │
│  • Julyve Managed Run Hub (EU) | Azure | AWS | On-Premises (Air-Gapped) | Local Docker     │
│  • Physischer Drill-Down via ltree: RunEnvironment ──► DeploymentInstance (v1.2.0, PROD)   │
└────────────────────┬──────────────────────────────────────────────────────▲────────────────┘
                     │ stellt Laufzeit, Netzwerk & Guardrails bereit        │ 4. ODDS-Deploy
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
│    datenmodell / modul ──► code & test (inkl. Agent-Native Layer 0–3 & Legacy RE-Prozess)  │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Der **Closed Loop** arbeitet vollständig deterministisch:
1. **Chat-Einstieg, Vorlagen & Legacy-Upload (`💬 Chat` & Ebene 1):** Ausarbeitung einer neuen Idee, 1-Klick-Kopie aus `Public Vorlagen` oder Upload bestehender Systeme (MS Access, Code, Binaries) in die isolierte RE-Sandbox inkl. Konsolidierung zum Master-Bauplan (Kapitel 13/13a).
2. **KI-Generierung & Mathematische Verifikation (`⚡ AI Studio` & Ebene 2):** Aufbau des TOGAF-Objektbaums unter strikten Ebene-1-Guardrails (Graph-RAG), deterministische $2^n$-Entscheidungstabellen-Prüfung (0 LLM-Tokens), Erzeugung von **Agent-Native Clean Architecture** inkl. Compliance-DNA & PQC (Kapitel 12 & 14) sowie parametrisierter Pytest-Suites.
3. **Kanban-Orchestrierte Pipeline & Runtime-Rollout (Ebene 0):** Build einmalig (`ARTIFACT_BUILT` inkl. CycloneDX-SBOM & ODDS-Manifest), Quota-Prüfung (Managed Run Hub vs. Export/Eigenbetrieb), stufenweise Promotion (`DEV` → `TEST` → `STAGING` → `PROD`) als `DeploymentInstance` unter Durchsetzung des 4-Augen-Prinzips (IDW PS 330).
4. **Closed-Loop-Rückkopplung (Ebene 0 → Ebene 1 & 2):** Erreicht eine `DeploymentInstance` auf einer `PROD`-`RunEnvironment` den Status `ACTIVE` (`RUNNING`), setzt ein PostgreSQL-Trigger die Vorgänger-Instanz auf `END_OF_LIFE`, den `code`-Knoten auf `DEPLOYED_PRODUCTION`, die logische `Application` im `📋 Inventory` auf `ACTIVE` und das Board-Ticket auf `BOARD_VERIFIED`.

### 0.2 Markenkern & Namenskonvention (v010 Standard)

- **Unternehmens- & Dachmarke:** **Julyve — Architekturbüro für KI** (`https://julyve.de`)
- **Plattform- & Produktname:** **Julyve AI Studio** (kurz: **AI Studio**)
- **Produktiv-Instanz:** `https://aistudio.julyve.de` (interner Container: `aistudio-prod:8080`)
- **Test- & Staging-Instanz:** `https://aistudio-test.julyve.de` (interner Container: `aistudio-test:8081`)
- **Managed Run Hub (Business Cloud):** `https://{app}.{ws}.apps.julyve.de` (plus kundeneigene CNAME-Domains)
- *(Alt-Redirects: `ki-entwicklung.julyve.de` → HTTP 301 auf `aistudio.julyve.de`; `www.julyve.de` → HTTP 301 auf `https://julyve.de`.)*

### 0.3 Zielsegmente, Praxis-Maßstab & Hybrid-Vertriebsmodell (Synchronisiert mit Website V005)

**Interner Referenz- & Härtungsmaßstab (nicht auf der öffentlichen Website namentlich nennen!):**
- **Bestands-Volumen (Referenz-Cluster):** Bis zu **14.463 reale Architektur-Knoten** (354 Applications, 13.203 IT-Components, 501 Interfaces, 107 Business Capabilities, 89 Data Objects, 57 Run Environments), 28+ Enterprise-Reports und 28+ Architektur-Diagramme.
- **Compliance-Rahmen:** DSGVO (Art. 17 Crypto-Shredding, Art. 30 VVT), KRITIS (§ 8a BSIG), Pharma-GDP, SOX, EU AI Act (Art. 14), NIST PQC (FIPS 203/204/205) sowie IDW PS 330.

**Die 5 Produkt- & Kundensegmente in v010 (100 % deckungsgleich mit Website V005 & Kapitel 05):**
1. **`Free` (0 € / Monat — Self-Service):** Unmittelbarer Einstieg für Architekten, Entwickler und IT-Entscheider mit begrenztem monatlichem Token-Kontingent (20 €), `💬 Chat` und `Public Vorlagen`.
2. **`Starter` (49 € / Monat — Self-Service):** Solo-Architekten, Berater und schnelle Prototypen-Bauer, die eigene AI-Software erstellen und den **generierten App-Code zu 100 % exportieren** wollen.
3. **`Team` (490 € / Monat — Sofort buchbar):** Kleine Teams, Fachbereiche und Berater-Teams (bis 5 Editors), die gemeinsam bauen, ein EAM-Inventar bis 1.000 Knoten pflegen und **bis zu 2 Anwendungen produktiv im Julyve EU Managed Run Hub** betreiben wollen.
4. **`Business Cloud` (4.900 € / Monat — Sofort buchbar):** Mittelstand, Fachbereiche und EAM-/LeanIX-Ablöser, die **sechsstellige passive EAM-Lizenzkosten sofort einsparen**, Altsysteme konsolidieren und **bis zu 10 produktive Anwendungen schlüsselfertig im Julyve EU Managed Run Hub** betreiben wollen (inkl. unbegrenzter kostenloser Viewer und BYOK ohne Aufschlag).
5. **`Enterprise Sovereign` (Auf Anfrage — Inhouse & Plattform-Hoheit):** Konzerne, KRITIS, Pharma, Banken und Behörden, die die **gesamte Julyve AI Studio Plattform 100 % Air-Gapped im eigenen Rechenzentrum** mit lokalen LLMs, Konzern-SSO, Post-Quantum-Vault, unbegrenztem Run und offen einsehbarem Plattform-Quellcode (JASL-Lizenz + Betrieb/SLA von Julyve) betreiben.

### 0.4 Die vier verbindlichen Architekturprinzipien in v010

#### Prinzip 1: Chat First via A2A-Sidecar
Jede KI-Interaktion läuft über das Agent-to-Agent (A2A) Protokoll (SSE) an den isolierten Hermes-Sidecar – niemals ungefiltert vom Browser direkt an ein externes LLM. Ein 3-Schichten-Hybrid-Wissensmodell (Kompakt-Prompt ~500 Tokens + gBrain-RAG + On-Demand File-Load) schützt vor Token-Overload und Prompt-Injection.

#### Prinzip 2: Kanban First
Jede schreibende Mutation am Architektur-Graphen (Chat, Studio, Code-Review, Build, Promotion, Rollback) wird zwingend als Kanban-Auftrag (`kanban_tasks`) kanalisiert. Konflikte werden vor dem ersten Token über `task_touched_nodes` (`ltree`-GiST) abgefangen.

#### Prinzip 3: Rust First (wo es messbar zählt)
Performance- und sicherheitskritische Kernkomponenten laufen als native Rust-Extensions (PyO3): `julyve_graph`, `julyve_ltree`, `julyve_mcp`, `julyve_pii` und `julyve_kanban_conflict`.

#### Prinzip 4: Sovereignty & Portability by Design (Neu hervorgehoben in v010)
- **Null Vendor-Lock-in für generierte Software:** Jede erzeugte Anwendung basiert auf Clean Architecture + ODDS (Kapitel 12) und lässt sich ab `Starter` zu 100 % exportieren.
- **Zentrales Identity-, Binding- & Sicherheits-Fundament:** Einheitlicher OIDC-SSO-Broker (Kapitel 16), zwingendes Workspace- und User-Binding über Filesystem & PostgreSQL (Kapitel 17), lückenlose JML-Self-Registration (Kapitel 18) sowie hybride Post-Quantum-Verschlüsselung (Kapitel 14).
