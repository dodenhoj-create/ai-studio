## Kapitel 05: v010 Hybrid-Bezahlmodell (5 Stufen), Managed Run Hub, Micro-Cent-Credit-Ledger & Code-Hoheit

> **Single Source of Truth:** Dieses Kapitel ist **100 % synchronisiert mit Website-Konzept V005 (`/de/preise`)** und löst die frühere 5-Stufen-Matrix (`0 € / 49 € / 149 € / 399 € / ab 999 €`) aus v007/v008 ab.

### 5.1 Verbindliche v010 Pricing- & Quota-Matrix (Sofort buchbare Abos + Enterprise Inhouse)

Das v010-Preismodell kombiniert **vier sofort im Self-Service buchbare Cloud-Abos** (vom kostenlosen Sofort-Test bis zur schlüsselfertigen Firmen-Plattform inkl. produktivem App-Betrieb) mit einer **Großkunden-Inhouse-Edition** für maximalen Eigenbetrieb und Plattform-Code-Hoheit:

| Tier (`workspaces.tier`) | Preis / Monat *(Jahresabo)* | Buchungsweg | Schreibende Nutzer (Editors\*) | Kostenlose Viewer (`stakeholder_viewer`) | EAM-Knoten (Ebene 1\*\*) | Produktiver Run (Managed Run Hub EU) | Inkl. KI-Tokens / Monat (EU-Cloud) | Code-Hoheit & Schlüssel-Features |
|---|---|---|---|---|---|---|---|---|
| **`free`**<br>*(Free)* | **0 €** | Sofort starten (ohne Karte) | 1 | 0 | 25 | 0 *(1 zeitlich begrenzte Sandbox-Preview)* | **20,00 €** (`q_free`, Hard Cap) | Sofort-Einstieg im **`💬 Chat`**, **Public Vorlagen-Gallery (1-Klick-Kopie)**, Basis-Inventory, 5 Core-Reports, AI Studio Basis |
| **`starter`**<br>*(Starter)* | **49 €**<br>*(490 € / Jahr)* | Sofort buchbar (Karte / SEPA) | 1 *(+49 €/Add-on Seat)* | 0 | 150 | 0 *(1 Preview-App; Produktivbetrieb via Code-Export beim Kunden)* | **200,00 €** (`q_paid`) + Top-Ups | **100 % Eigentum & Export am App-Quellcode** (Git / Docker / ODDS), Top-Down KI-Entwicklung, $2^n$-Entscheidungstabellen, 12 Reports & Diagrams |
| **`team`**<br>*(Team)* | **490 €**<br>*(4.900 € / Jahr)* | Sofort buchbar (Karte / SEPA / Rechnung) | **Bis zu 5** *(+49 €/Add-on Seat)* | **25** | 1.000 | **Inkl. bis zu 2 produktiven Live-Apps** im Julyve EU Run Hub *(+Add-on Apps)* | **500,00 €** (`q_paid`) + Top-Ups | Alles aus `starter` + **1-Klick-LeanIX-Import** (bis 1.000 Knoten), 20 Reports & Diagrams, 4-Säulen-Ownership, Team-Kanban & 4-Augen-Freigabe, Full MCP & API, **100 % App-Code-Export** |
| **`business_cloud`** ⭐<br>*(Business Cloud)* | **4.900 €**<br>*(49.000 € / Jahr)* | Sofort buchbar (Karte / SEPA / Rechnung) | **Bis zu 25** *(+Add-on Seats)* | **Unbegrenzt** | **5.000** | **Inkl. bis zu 10 produktiven Live-Apps** im Julyve EU Run Hub *(+Add-on Apps)* | **1.500,00 €** (`q_paid`) + Top-Ups + **BYOK (0 % Aufschlag)** | **Volles Aktives EAM** (1-Klick-LeanIX-Import, alle 28+ Reports & Diagrams, 4-Säulen-Ownership, EU-AI-Act-Triage), **Isolierte Legacy-RE-Sandbox**, **100 % App-Code-Export**, Full MCP, SBOM, GRC/DSGVO-Exporte |
| **`enterprise_sovereign`**<br>*(Enterprise Sovereign)* | **Auf Anfrage**<br>*(Rahmenvertrag)* | Persönliches Architektur-Gespräch | **Unbegrenzt** | **Unbegrenzt** | **10.000 bis ∞** | **Unbegrenzt** auf eigener Konzern-Infrastruktur (K8s / Docker / Bare-Metal) | Eigene Cloud-Verträge (**BYOK 0 %**) oder **100 % lokale LLMs (vLLM)** | **100 % Air-Gapped Inhouse-Betrieb der gesamten AI Studio Plattform**, Konzern-SSO (SAML/OIDC/Entra ID), **Post-Quantum Cryptography (PQC Vault)**, IDW PS 330 SoD, vererbbare Konzern-Templates, **Plattform-Quellcode offen einsehbar (JASL)**, signierte Sovereign-Distribution, Betrieb/Support/SLA nach Vereinbarung |

*(\*Editors = `owner`/`admin`/`member` mit Schreibrechten; `billing_only` belegt keinen Seat. \*\*`UserGroup`- und `Provider`-Knoten zählen nicht gegen das Kontingent. Das Lesen in `Public Vorlagen` ist in allen Tiers kostenlos enthalten.)*

### 5.2 Parallelitäts- & Upload-Limits je Tier (API, A2A-Sidecar & RE-Sandbox)

| Tier | API-Keys (`personal_proxy`) | Gleichzeitige A2A-Chat-Streams / User | Max. parallele Jobs / Workspace | Upload-Limit / Datei | Priority Queue |
|---|---|---|---|---|---|
| **`free`** | 1 | 1 | 1 | 50 MB | `q_free` |
| **`starter`** | 2 | 2 | 2 | 100 MB | `q_paid` |
| **`team`** | 5 + 2 `service_account` | 2 | 4 | 150 MB | `q_paid` |
| **`business_cloud`** | 25 + 5 `service_account` | 2 *(bis 8 im Workspace)* | 8 | 250 MB | `q_paid` + `q_re_sandbox` |
| **`enterprise_sovereign`** | Unbegrenzt | Konfigurierbar | Dediziert / eigene Worker | Konfigurierbar (1 GB+) | Dediziert / On-Prem |

### 5.3 Transparente Add-on-Preise (Self-Service-Erweiterungen)

Um einen harten Bruch zwischen den 5 Hauptstufen zu vermeiden und organisches Wachstum ohne Tarif-Friktion zu ermöglichen, unterstützt die Billing-Engine folgende Add-ons:
1. **Token-Top-Up-Pakete (ab `starter`):** 50 €, 250 €, 1.000 € als Prepaid-Guthaben im `workspace_credit_ledger` (12 Monate gültig; wird erst nach Verbrauch des monatlichen Inklusiv-Kontingents angetastet).
2. **Zusätzliche Editor-Seats:**
   - In `starter` und `team`: **+49 € / Monat** pro weiterem Editor (erhöht `workspaces.addon_editors`).
   - In `business_cloud` (über 25 Editors hinaus): **+99 € / Monat** pro weiterem Editor.
3. **Zusätzliche Managed Run Apps (in `team` und `business_cloud`):**
   - Über die inkludierten produktiven Anwendungen (2 in `team`, 10 in `business_cloud`) hinaus direkt über das Billing-Portal zubuchbar: **+350 € / Monat pro weitere produktive App** oder **+1.500 € / Monat pro 5er-App-Paket** (erhöht `workspaces.addon_managed_apps`, siehe Kapitel 19).

> **Hinweis Token-Kontingente:** Die Inklusiv-Kontingente sind in Julyve-Credits zu Kundenpreisen angegeben. Die Umrechnung in Provider-Tokens erfolgt über die Julyve-eigene Kalkulation (Routing, Caching, Marge), sodass kein Verlust je Tier entsteht.

**Kalkulations-Tabelle (verbindlich, implementiert in `token_tracker.py`):**

| Parameter | Wert | Begründung |
|---|---|---|
| Blended Provider-Kosten | ~€4,00 / 1M Tokens | Mistral EU GLM: ~€2/M Input + ~€6/M Output → ~€4/M blended |
| Julyve-Marge | 1,5× | Routing, Caching, Overhead, Gewinn — kein Verlust je Tier |
| **Verrechnungs-Preis** | **€6,00 / 1M Tokens** (= €0,006 / 1K) | `PRICE_PER_1K_TOKENS_EUR`, ENV-override `KI_PRICE_PER_1K_TOKENS_EUR` |
| Free-Tier-Äquivalent | 20 € ≈ 3,3M Tokens ≈ 66–333 LLM-Calls | je nach Prompt-Größe (2K–50K Tokens/Call) |

Umrechnung: `credits_eur = total_tokens × 0,006 / 1000`, gerundet auf 4 Nachkommastellen (NUMERIC(12,4)).

### 5.4 Atomares Micro-Cent-Credit-Ledger (`NUMERIC(12,4)`) & BYOK-Freistellung

1. **Präzise Abrechnung:** `workspaces.credits_monthly_remaining` (monatliches Inklusiv-Kontingent, Reset am Billing-Stichtag) und `workspaces.credits_topup_remaining` (zugekauftes Top-Up-Guthaben) sind als `NUMERIC(12,4)` (Euro-Credits mit 4 Nachkommastellen) definiert. Jede Buchung (aus `💬 Chat` via A2A, `⚡ AI Studio` oder RE-Konsolidierung) wird unveränderlich in `julyve_enterprise.workspace_credit_ledger` protokolliert.
2. **Verbrauchs-Reihenfolge & Hard Cap im Free-Tier:**
   - Bei jedem LLM-Aufruf wird zuerst `credits_monthly_remaining`, danach `credits_topup_remaining` belastet.
   - Im **`free`-Tier** gilt ein striktes **Hard Cap**: Ist das monatliche 20-€-Freikontingent aufgebraucht, blockiert das Sovereign AI Gateway weitere LLM-Calls sauber mit HTTP `402 Payment Required` und einem direkten Upgrade-Prompt (`Starter 49 €` oder Warten auf den monatlichen Reset). Bestehende Projekte und das Inventar bleiben selbstverständlich lesbar!
3. **Atomarer Abzug & Pre-Auth-Reservation (Paid Tiers):**
   - Kein Read-then-Write-Race-Fenster — Credits werden atomar reserviert (`UPDATE ... WHERE ... RETURNING`).
   - Mehrstufige Ebene-2-Generierungs-Jobs in `starter`, `team` und `business_cloud` reservieren ihr geschätztes Budget vorab (Pre-Auth) und verfügen über einen 10-%-Soft-Overdraft-Puffer, damit kein laufender Baum im `AI_GENERATING`-Zombie-Zustand abbricht.
4. **BYOK ohne Credit-Abzug (0 % Aufschlag):**
   - Nutzt ein `business_cloud`- oder `enterprise_sovereign`-Kunde eigene API-Keys (BYOK für Azure OpenAI EU, AWS Bedrock EU oder lokales vLLM), wird der Token-Verbrauch zu FinOps-Zwecken in `token_usage_stats` protokolliert, das Plattform-Guthaben bleibt jedoch **unangetastet (`delta = 0`)**.

### 5.5 Self-Service Subscription Lifecycle (Stripe Billing & Rechnung)

```sql
CREATE TABLE IF NOT EXISTS julyve_enterprise.workspace_subscriptions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id            UUID NOT NULL UNIQUE REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    provider                VARCHAR(32) NOT NULL DEFAULT 'stripe'
                            CHECK (provider IN ('none', 'stripe', 'enterprise_invoice')),
    external_customer_id    VARCHAR(128),
    external_subscription_id VARCHAR(128),
    plan_tier               VARCHAR(32) NOT NULL,
    billing_interval        VARCHAR(16) NOT NULL DEFAULT 'monthly'
                            CHECK (billing_interval IN ('monthly', 'yearly', 'custom')),
    status                  VARCHAR(32) NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'past_due', 'grace_period', 'cancelled', 'paused')),
    current_period_start    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    current_period_end      TIMESTAMPTZ,
    grace_period_until      TIMESTAMPTZ,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

- **Webhook-Endpunkt (`POST /api/billing/webhook`):** Verifiziert Stripe-Signaturen (`Stripe-Signature`), aktualisiert atomar `workspace_subscriptions` und schreibt sämtliche Tier-Quotas (`max_editors`, `max_eam_nodes`, `max_managed_apps`, `monthly_credits_eur`, Feature-Flags) auf `julyve_enterprise.workspaces`.
- **Sofort-Einstieg von `julyve.de` V005:**
  - Klick auf `Jetzt kostenlos bauen` (`?plan=free`) → Self-Registration → direkter Start im `💬 Chat` (ohne Checkout).
  - Klick auf `Starter buchen` (`?plan=starter`), `Team buchen` (`?plan=team`) oder `Business Cloud buchen` (`?plan=business_cloud`) → Self-Registration / Login → direkte Weiterleitung zur Stripe Checkout Session (Kreditkarte, SEPA-Lastschrift oder bei `team`/`business_cloud` zusätzlich Kauf auf Rechnung / B2B-Invoice).
- **Downgrade- & Kündigungsschutz (Managed Run Hub):**
  - Kündigt ein `team`- oder `business_cloud`-Kunde oder stuft auf einen Tarif mit weniger Managed Run Apps herunter, während noch aktive Apps im Managed Run Hub laufen, greift eine **30-tägige Grace Period (`grace_period_until`)** inkl. automatischer E-Mail-Benachrichtigung und 1-Klick-Code-Export aller laufenden Anwendungen, bevor die Run-Hub-Container geordnet heruntergefahren werden.

### 5.6 Klare Abgrenzung der Code-Hoheit (App-Code vs. Plattform-Code)

1. **Generierter Anwendungs-Quellcode (App-Code — ab `starter` 49 € inklusive):**
   - Endpunkt `GET /api/v1/workspaces/{ws}/apps/{app_id}/export-code` (bzw. Git-Push in Kunden-Repository) erzeugt ein vollständiges, signiertes ZIP/Git-Archiv mit Clean-Architecture-Quellcode, Pytest-Suite, Layer-0–3-Modulen, CycloneDX-SBOM und ODDS-Deployment-Manifest.
   - Rechtlich liegt das **100 % Nutzungs- und Eigentumsrecht** am generierten App-Code vollständig beim Kunden.
2. **Plattform-Eigenbetrieb & Plattform-Code (Exklusiv `enterprise_sovereign`):**
   - Vollständig geregelt in **Kapitel 19 (`20_managed_run_hub_und_inhouse_edition.md`)**: Air-Gapped On-Premise-Bundle (Sovereign-Distribution), kommerzielle JASL-Lizenz (0,5 % des jährlichen IT-OpEx, min. 500 €, max. 50.000 € / Jahr) sowie Onboarding und Betrieb/Support/SLA als Dienstleistung. Der Plattform-Quellcode ist offen einsehbar; ein Source-Code-Escrow bzw. eine separate Source-Access-Lizenz entfällt (AD-v010-02).
