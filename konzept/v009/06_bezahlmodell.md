## Kapitel 05: Bezahlmodell, Free-Viewer-Hebel, Micro-Cent-Credit-Ledger & BYOK

### 5.1 Verbindliche Pricing-Matrix (v007/v008 — Harmonisiert für Plattform & Website)

| Tier | Preis / Monat | Schreibende Nutzer (Editors\*) | Kostenlose Viewer (`stakeholder_viewer`\*\*) | EAM-Knoten-Limit (Ebene 1\*\*\*) | Run Envs (Ebene 0) | API-Keys (`personal_proxy`) | Inkl. KI-Credits / Monat | Schlüssel-Features & Governance |
|---|---|---|---|---|---|---|---|---|
| **Kostenlos** | **0 €** | 1 | 0 | 25 | 1 (Lokal) | 1 (max. 1 par. Req.) | **20,00 €** (`q_free`) | Sofort-Einstieg im **`💬 Chat`**, **Public Vorlagen-Gallery (1-Klick-Kopie)**, Basis-Inventory, 5 Core-Reports, AI Studio Basis |
| **Starter** | **49 €** | 1 (Solo) | 0 | 100 | bis 3 | 2 (max. 2 par. Req.) | **200,00 €** (`q_paid`) | 12 Reports, Free-Draw-Diagrams, Top-Down KI-Entwicklung, DockerHub-Export |
| **Professional** | **149 €** | bis 5 | **Unbegrenzt** | 500 | bis 10 | 5 (max. 4 par. Req.) | **600,00 €** (`q_paid`) | **Alle 28+ Reports & Diagrams**, 4-Säulen-Ownership, EU-AI-Act-Dashboard, **Isoliertes Binary-RE (Ghidra/radare2)**, MCP Read, **Free Viewer aktiv** |
| **Business** | **399 €** | bis 25 | **Unbegrenzt** | 2.500 | Unbegrenzt | 25 (max. 8 par. Req.) | **1.800,00 €** (`q_paid`) | **1-Klick-LeanIX-Importer**, Full MCP, **BYOK** (Azure/AWS EU ohne Credit-Abzug), Surveys, SBOM, GRC/DSGVO-Exporte |
| **Enterprise** | **ab 999 €** | Verhandelbar | **Unbegrenzt** | 10.000 bis ∞ | Unbegrenzt | Verhandelbar + Custom Service PATs | **5.000,00 €+** (`q_paid` / dedicated) | **SAML/OIDC-SSO (Entra ID)**, On-Prem vLLM (Air-Gapped), AG Grid Enterprise, `ENTERPRISE` Pipeline-SoD, Run Hub Hosting, SLA |

*(\*Editors = `owner`/`admin`/`member` mit Schreibrechten; `billing_only` belegt keinen Seat. \*\*Unbegrenzte kostenlose `stakeholder_viewer` ab Professional ermöglichen das Ausrollen von Sign-Offs und Portalen im gesamten Unternehmen ohne Lizenz-Reibung. \*\*\*`UserGroup`- und `Provider`-Knoten zählen analog LeanIX nicht gegen das Kontingent. Das Lesen im `public`-Workspace „Public Vorlagen“ ist in allen Tiers kostenlos enthalten.)*

### 5.2 Atomares Micro-Cent-Credit-Ledger (`NUMERIC(12,4)`) & BYOK-Freistellung

1. **Präzise Abrechnung:** `workspaces.credits_total` und `credits_remaining` sind als `NUMERIC(12,4)` (Euro-Credits mit 4 Nachkommastellen) definiert; jede Buchung (sowohl aus dem `💬 Chat` via A2A als auch aus `⚡ AI Studio`) wird unveränderlich in `julyve_enterprise.workspace_credit_ledger` protokolliert.
2. **Atomarer Abzug & Pre-Auth-Reservation:** Kein Read-then-Write-Race-Fenster — Credits werden atomar via `UPDATE ... SET credits_remaining = credits_remaining - $cost WHERE id = $ws AND credits_remaining >= $cost RETURNING credits_remaining` reserviert. Mehrstufige Ebene-2-Generierungs-Jobs reservieren ihr geschätztes Budget vorab (Pre-Auth) und laufen dank Soft-Overdraft-Puffer niemals mitten im Baum in einen `AI_GENERATING`-Zombie-Zustand.
3. **BYOK ohne Credit-Abzug:** Nutzt ein Business- oder Enterprise-Kunde eigene API-Keys (BYOK für Azure OpenAI, AWS Bedrock oder eigenes vLLM), wird der Token-Verbrauch zwar zu FinOps-Zwecken in `token_usage_stats` gezählt, das Plattform-Guthaben `credits_remaining` wird jedoch **nicht** belastet (`delta = 0`).

---
