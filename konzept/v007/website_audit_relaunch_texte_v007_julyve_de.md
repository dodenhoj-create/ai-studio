# Live-Audit & Neue Website-Texte für `https://julyve.de` (Stand v007 — 12.11.2026)

Dieses Dokument enthält im **Teil 1** die Ergebnisse der heutigen Live-Prüfung von `https://julyve.de` (inklusive drei dringender rechtlicher/inhaltlicher Sofort-Korrekturen) und im **Teil 2** die schlüsselfertigen Text-Vorlagen, um die neue Positionierung (**EA-Inventory mit Datenimport aus bestehenden EA-Tools + KI-Software-Factory im `Julyve AI Studio` unter `https://aistudio.julyve.de`**) konsistent auf deiner Website abzubilden.

---

## TEIL 1: Live-Audit von `https://julyve.de` (Dringende Befunde)

Bei der heutigen Prüfung deiner live geschalteten Unterseiten (`/preise`, `/methodik`, `/use-cases`, `/datenschutz`, `/impressum`, `/kontakt`) sind **vier kritische Punkte** aufgefallen, die du zeitnah korrigieren solltest:

### 1. 🚨 Widerspruch zu „DeepSeek“ & DSGVO zwischen `/preise` und `/datenschutz`
* **Was auf `/datenschutz` (Abschnitt 5) live steht:**  
  > *„5. Keine Nutzung chinesischer Modelle: In der Produktionsumgebung werden keine Modelle verwendet, die von Anbietern mit Serverstandort in der Volksrepublik China betrieben werden. **DeepSeek-Modelle werden nicht eingesetzt.** Diese Entscheidung dient dem Schutz Ihrer Daten gemäß DSGVO.“*
* **Was auf `/preise` gleichzeitig live steht:**  
  * Tarif **Kostenlos (€0/Mo):** `Budget-Models (DeepSeek, GLM)`  
  * Tarif **Starter (€49/Mo):** `Budget-Models (DeepSeek, Llama, Gemini Flash)`  
  * FAQ **„Welche KI-Models stehen zur Verfügung?“:** `Über 500 Models — darunter Claude, GPT-6, DeepSeek, Llama, Gemini...`  
  * Tarif **Business (€399/Mo):** Dort wird `EU-Routing (DSGVO)` erst ab 399 € als Feature gelistet, obwohl `/datenschutz` (Abschnitt 3) garantiert, dass **alle** Eingaben im Portal ausschließlich auf EU-Servern (Mistral AI Paris) verarbeitet werden!
* **Maßnahme:** Entferne `DeepSeek` sofort aus den Preis-Kacheln und den FAQs auf `/preise` und stelle klar, dass **EU-Hosting (Mistral AI Paris, Zero Data Retention)** bereits ab dem kostenlosen Tarif für alle Nutzer gilt (während Business/Enterprise zusätzlich Priority-Queues `q_paid` und **BYOK** für eigene Azure-/AWS-EU-Endpunkte bieten).

### 2. 🚨 Platzhalter-Telefonnummer im Live-Impressum & Datenschutz (`+49 (0) XXX XXXXXXX`)
* **Was aktuell live steht:** Sowohl auf `https://julyve.de/impressum` als auch auf `https://julyve.de/datenschutz` steht aktuell wörtlich:  
  `Telefon: +49 (0) XXX XXXXXXX`
* **Warum das kritisch ist:** Eine Platzhalter-Nummer im Impressum ist ein klassischer Abmahngrund nach § 5 DDG (Digitale-Dienste-Gesetz) und wirkt auch bei einer Prüfung durch das Finanzamt Schwäbisch Hall unfertig.
* **Maßnahme:** Trage dort deine echte geschäftliche Rufnummer (z. B. `+49 7151 5025641` oder deine dedizierte Geschäftsnummer) ein.

### 3. ⚠️ Veraltete Gesetzes-Zitate & abgeschaltete EU-Streitbeilegungsplattform auf `/impressum`
* **Was aktuell live steht:**  
  * `Angaben gemäß § 5 TMG / DDG` und `§ 7 Abs. 1 TMG` → Das TMG ist außer Kraft; es heißt heute ausschließlich **DDG (Digitale-Dienste-Gesetz)**.  
  * `Verantwortlich für den Inhalt nach § 55 Abs. 2 RStV` → Der RStV wurde bereits durch den Medienstaatsvertrag abgelöst; korrekt ist **§ 18 Abs. 2 MStV**.  
  * Link zur EU-OS-Plattform (`https://ec.europa.eu/consumers/odr/`) → Die EU hat die OS-Plattform zum **20. Juli 2025** per Verordnung (EU) 2024/3228 endgültig abgeschaltet. Ein aktiver Link darauf gilt seitdem als wettbewerbsrechtlich irreführend.
* **Maßnahme:** Ersetze den Impressums-Text durch die bereinigte Fassung unten in Abschnitt 2.6.

### 4. 🔄 Umstellung auf `https://aistudio.julyve.de` & Integration der EAM-Säule
* Im Footer aller Seiten steht unter „Kontakt“ aktuell noch `ki-entwicklung.julyve.de`. Ersetze diesen Link durch **`aistudio.julyve.de`**.
* Inhaltlich beschreiben `/preise`, `/methodik` und `/use-cases` bisher nur die reine Code-Generierung („1 Projekt / 5 Projekte“). Die enorme Aufwertung durch **v006/v007** (3-Ebenen-Plattform: **EA-Inventory mit 28+ Reports, EU-AI-Act-Compliance, 4-Säulen-Ownership** + **KI-Software-Factory im AI Studio**) sollte jetzt auf der Startseite, unter `/leistungen` und auf `/preise` sichtbar werden.

---

## TEIL 2: Schlüsselfertige Website-Texte (v007 — `julyve.de` & `aistudio.julyve.de`)

### 2.1 Startseite (`https://julyve.de/`)

#### Hero Section (Schwarz)
* **Badge (oberhalb der Headline):** `JULYVE AI STUDIO · EAM & KI-SOFTWARE-FACTORY`
* **Headline:** **Softwareentwicklung wird Architektur.**
* **Subline:** Die erste Plattform, die **Enterprise Architecture Management** und **deterministische KI-Softwareentwicklung** in einem einzigen Graphen vereint. Steuere IT-Landschaften, Geschäftsregeln und Legacy-Migrationen von der Strategie bis zum laufenden Container — 100 % DSGVO-souverän in der EU.
* **Primary CTA:** `AI Studio öffnen` → `https://aistudio.julyve.de`
* **Secondary CTA:** `Preise & Pläne ansehen >` → `/preise`

#### Sektion 2 (Hellgrau): „Von der passiven Dokumentation zur Ausführungsmaschine.“
* **Kachel 1 — EAM Inventory & Governance (Ebene 1):**  
  Verwalte deine gesamte IT-Landschaft über 12 standardisierte Fact-Sheet-Typen, 28+ Enterprise-Reports (TIME-Matrix, Capability Maps, Tech Radar), 4-Säulen-Ownership und integrierte **EU-AI-Act- & KRITIS-Compliance** — inklusive 1-Klick-Import aus SAP LeanIX.
* **Kachel 2 — TOGAF KI-Software-Factory (Ebene 2):**  
  Verfeinere Architekturentscheidungen im visuellen Objekt-Baum von der Idee über Datenmodelle und mathematisch geprüfte **$2^n$-Entscheidungstabellen (1 Regel = 1 Testfall)** bis zum getesteten Quellcode — oder modernisiere Legacy-Systeme (MS Access/VBA, Java, Cobol) per 9-Phasen Reverse Engineering.
* **Kachel 3 — Runtime, FinOps & Kanban-Pipeline (Ebene 0):**  
  Jede Änderung und jedes Deployment läuft revisionssicher über eine **Kanban-orchestrierte Pipeline mit 4-Augen-Prinzip (IDW PS 330)** bis zur laufenden `DeploymentInstance` inkl. CycloneDX-SBOM und Echtzeit-Drift-Detektor.

#### Sektion 3 (Schwarz): „Der Closed Loop — So greifen alle 3 Ebenen ineinander.“
1. **Erkennen & Entscheiden (Ebene 1 — EAM & Board):** Identifiziere im TIME-Report oder Blast-Radius-Diagramm veraltete Systeme, prüfe Abhängigkeiten in Millisekunden und gib das Zielbild im Architecture Board frei.
2. **Entwerfen & Verifizieren (Ebene 2 — AI Studio):** Die KI übernimmt alle freigegebenen Architektur-Guardrails automatisch, modelliert Prozesse sowie $2^n$-Entscheidungstabellen und generiert sauberen Code inklusive parametrisierter Pytest-Suites.
3. **Promoten & Betreiben (Ebene 0 — Runtime & Drift-Check):** Rolle das geprüfte Container-Artefakt über `DEV`, `TEST` und `STAGING` nach `PROD` aus. Der Closed-Loop-Trigger aktualisiert dein EAM-Inventory vollautomatisch in Echtzeit.

---

### 2.2 Leistungen (`https://julyve.de/leistungen`)

* **Headline:** **Unsere Leistungen.**
* **Subline:** Eine Plattform, drei verbundene Ebenen — vom Enterprise-Architektur-Portfolio bis zum produktiven Container.

1. **Säule 1: Enterprise Architecture Management & Compliance (Ebene 1)**
   * **Vollständiges EA-Inventory:** 12 kanonische EAM-Typen (`Objective`, `Application`, `Interface`, `DataObject`, `ITComponent`, `BusinessCapability`, `Process`, `TechnicalStack` u. a.), 28+ ECharts-Reports und 5 interaktive Diagramm-Modi. 1-Klick-Datenimport aus bestehenden EA-Tools (z. B. LeanIX) via offizieller API.
   * **4-Säulen-Ownership & Quality Seal Gate:** Eindeutige Verantwortlichkeit durch Business Owner, Data Owner, IT Owner und AI Owner mit integriertem Sign-Off-Workflow.
   * **EU AI Act, DSGVO (Art. 30 VVT) & KRITIS:** Integrierter 1-Klick-Triage-Wizard für KI-Systeme, FRIA-Readiness-Matrix, CycloneDX-SBOM-Explorer und prüfsichere GRC-Exporte.
2. **Säule 2: KI-gestützte Top-Down-Entwicklung & Reverse Engineering (Ebene 2)**
   * **Visuelle TOGAF-Hierarchie:** Entwickle Anwendungen im Split-Screen direkt gegen die Guardrails deiner Unternehmensarchitektur (`idee` → `konzept` → `design` → `prozess` / `entscheidungstabelle` / `datenmodell` → `modul` → `code` & `test`).
   * **Mathematische $2^n$-Entscheidungstabellen:** Deterministische Prüfung auf Vollständigkeit und Widerspruchsfreiheit (0 LLM-Tokens) mit automatischer Testgenerierung (1 Regel = 1 Testfall).
   * **9-Phasen Legacy Reverse Engineering:** Lade gewachsene MS-Access-Datenbanken (`.accdb` inkl. Forms, Reports & VBA), monolithische Quellcodes oder Binaries hoch und überführe sie automatisiert in moderne Web- und Cloud-Stacks (z. B. Python/FastAPI, React, PostgreSQL, Docker).
3. **Säule 3: Sovereign AI Gateway, Kanban-Pipeline & Enterprise-Beratung (Ebene 0)**
   * **100 % DSGVO-souveränes EU-Hosting:** Standardmäßige Verarbeitung über **Mistral AI (Paris, EU)** mit vertraglicher Zero Data Retention (ZDR) und Reversibler PII-Anonymisierung — ergänzt durch **BYOK** (eigene Azure-OpenAI-/AWS-Bedrock-EU-Endpunkte oder On-Prem vLLM).
   * **Kanban-First-Orchestrierung & Deployment-Governance:** Pre-Flight-Konflikterkennung, 4-Augen-Code-Review (Segregation of Duties), automatischer Build & Publish zu DockerHub sowie Echtzeit-Drift-Erkennung auf allen `RunEnvironments`.
   * **Begleitende Enterprise-Architekturberatung:** Individuelle Begleitung bei LeanIX-Migrationen, KI-Architektur-Reviews und Legacy-Ablöseprogrammen.

---

### 2.3 Preise (`https://julyve.de/preise`) — Bereinigt ohne „DeepSeek“ & harmonisiert auf v007

* **Headline:** **Preise.**
* **Subline:** Transparente Skalierung vom kostenlosen Sofort-Einstieg bis zum konzernweiten EAM- und KI-Entwicklungs-Workspace. Alle Tarife arbeiten 100 % DSGVO-konform auf europäischer KI-Infrastruktur (Mistral AI EU, Zero Data Retention).

| Tarif | Preis | Untertitel / Badge | Bullet-Points für die Preis-Kachel auf `/preise` |
|---|---|---|---|
| **Kostenlos** | **€0** `/Mo` | *Kostenloser Einstieg* | • **20 € KI-Credit-Budget/Monat** (`q_free`)<br>• **1 Editor-Seat** · **bis 25 EAM-Knoten**<br>• **1 Run Environment** (Lokal)<br>• **DSGVO-konformes EU-Hosting** (Mistral EU, ZDR)<br>• Basis-Inventory, 5 Core-Reports & AI Studio<br>• Community-Forum (`aistudio.julyve.de/#forum`) |
| **Starter** | **€49** `/Mo` | *Für Solo-Architekten & Devs* | • **200 € KI-Credit-Budget/Monat** (Priorisiert `q_paid`)<br>• **1 Editor-Seat** · **bis 100 EAM-Knoten**<br>• **Bis 3 Run Environments** · **2 API-Keys**<br>• 12 Enterprise-Reports & Free-Draw-Diagramme<br>• Top-Down KI-Entwicklung & $2^n$-Entscheidungstabellen<br>• DockerHub Build & Export |
| **Professional** | **€149** `/Mo` | *Beliebteste Wahl* | • **600 € KI-Credit-Budget/Monat** (Priorisiert `q_paid`)<br>• **Bis 5 Editor-Seats** + **Unbegrenzte Free Viewer**<br>• **Bis 500 EAM-Knoten** · **bis 10 Run Environments**<br>• **Alle 28+ Reports & Diagramme** + 4-Säulen-Ownership<br>• **EU-AI-Act-Compliance-Dashboard** & 9-Phasen Reverse Engineering<br>• 5 API-Keys inkl. MCP-Server (Read) & E-Mail-Support |
| **Business** | **€399** `/Mo` | *Für Teams & Mittelstand* | • **1.800 € KI-Credit-Budget/Monat** (Priorisiert `q_paid`)<br>• **Bis 25 Editor-Seats** + **Unbegrenzte Free Viewer**<br>• **Bis 2.500 EAM-Knoten** · **Unbegrenzte Run Envs**<br>• **1-Klick SAP-LeanIX-Importer** & Survey-Kampagnen<br>• **Full MCP-Server** (Cursor / VS Code / Claude Code) & **25 API-Keys**<br>• **BYOK** (Eigene Azure/AWS-EU-Keys ohne Credit-Abzug)<br>• CycloneDX-SBOM, GRC/VVT-Exporte & 24h SLA |
| **Enterprise** | **€999** `/Mo` | *Für Konzerne & KRITIS* | • **Ab 5.000 € KI-Credit-Budget/Monat** (Dedizierte Queue)<br>• **Individuelle Editor-Seats** + **Unbegrenzte Free Viewer**<br>• **10.000 bis unbegrenzte EAM-Knoten**<br>• **SAML / OIDC Single Sign-On** (Microsoft Entra ID) & SCIM<br>• **On-Premises vLLM Support** (100 % Air-Gapped In-House)<br>• `ENTERPRISE` Pipeline-Governance (4-Augen-SoD nach IDW PS 330)<br>• Run Hub Hosting, N8N-Workflows & Dedizierter Support |

#### Aktualisierte FAQ-Antwort auf `/preise` („Welche KI-Models stehen zur Verfügung?“)
> **Welche KI-Modelle stehen zur Verfügung und wo werden meine Daten verarbeitet?**  
> Im Standardbetrieb nutzt das Julyve AI Studio ausschließlich DSGVO-konforme, in der Europäischen Union gehostete Spitzenmodelle über **Mistral AI (Paris, Frankreich)** — darunter *Mistral Large / Small* für Architektur-Analysen und Konzeption sowie spezialisierte Code-Modelle (*Codestral* / EU-gehostetes *GLM Flash*) für die Quellcode-Generierung. Es werden **keine** Modelle mit Serverstandort in China (wie DeepSeek) eingesetzt, und durch vertragliches **Zero Data Retention (ZDR)** werden Ihre Eingaben niemals gespeichert oder zum Modell-Training verwendet. Ab dem *Business*-Tarif können Sie über **BYOK (Bring Your Own Key)** zudem eigene EU-Endpunkte bei Azure OpenAI (Frankfurt/Schweden), AWS Bedrock (Frankfurt) oder eigene On-Premises-vLLM-Server ohne Abzug von Plattform-Credits anbinden.

---

### 2.4 Rechtssicher bereinigtes Impressum (`https://julyve.de/impressum`)

```text
Impressum

Angaben gemäß § 5 Digitale-Dienste-Gesetz (DDG)
Architekturbüro für KI – Julyve
Julian Dodenhoff
Connenweiler Str. 20
74597 Stimpfach
Deutschland

Kontakt
Telefon: +49 7151 5025641
E-Mail: info@julyve.de
Web: https://julyve.de | Plattform: https://aistudio.julyve.de

Umsatzsteuer-ID
Umsatzsteuer-Identifikationsnummer gemäß § 27 a Umsatzsteuergesetz:
DE343458737

Verantwortlich für den Inhalt nach § 18 Abs. 2 Medienstaatsvertrag (MStV)
Julian Dodenhoff
Connenweiler Str. 20
74597 Stimpfach

Verbraucherstreitbeilegung / Universalschlichtungsstelle (§ 36 VSBG)
Wir sind nicht bereit oder verpflichtet, an Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle teilzunehmen.

Haftung für Inhalte
Als Diensteanbieter sind wir gemäß § 7 Abs. 1 DDG für eigene Inhalte auf diesen Seiten nach den allgemeinen Gesetzen verantwortlich. Nach §§ 8 bis 10 DDG sind wir als Diensteanbieter jedoch nicht verpflichtet, übermittelte oder gespeicherte fremde Informationen zu überwachen oder nach Umständen zu forschen, die auf eine rechtswidrige Tätigkeit hinweisen. Verpflichtungen zur Entfernung oder Sperrung der Nutzung von Informationen nach den allgemeinen Gesetzen bleiben hiervon unberührt. Eine diesbezügliche Haftung ist jedoch erst ab dem Zeitpunkt der Kenntnis einer konkreten Rechtsverletzung möglich. Bei Bekanntwerden von entsprechenden Rechtsverletzungen werden wir diese Inhalte umgehend entfernen.

Urheberrecht
Die durch die Seitenbetreiber erstellten Inhalte und Werke auf diesen Seiten unterliegen dem deutschen Urheberrecht. Die Vervielfältigung, Bearbeitung, Verbreitung und jede Art der Verwertung außerhalb der Grenzen des Urheberrechtes bedürfen der schriftlichen Zustimmung des jeweiligen Autors bzw. Erstellers.
```

*(Hinweis für `/datenschutz`: Ersetze auch dort oben im Kopf `Telefon: +49 (0) XXX XXXXXXX` durch `Telefon: +49 7151 5025641` und im Footer aller Seiten den Textlink `ki-entwicklung.julyve.de` durch `aistudio.julyve.de`.)*