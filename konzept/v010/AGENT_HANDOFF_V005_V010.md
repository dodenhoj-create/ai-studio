# AGENT HANDOFF BRIEF — Julyve Website V005 & AI Studio v010

**Datum:** 20.12.2026  
**Auftraggeber:** Julian Dodenhoff  
**Zweck:** Direkte, konsistente Arbeitsgrundlage für die Überarbeitung beider Repositories (`julyve.de` und `aistudio.julyve.de`). Beide Konzepte sind vollständig aufeinander abgestimmt (Single Source of Truth).

---

## 1. Übersicht der Dateien in diesem Paket

- **`website_v005/konzept_v005_julyve_website.md`**  
  Komplettes, überarbeitetes Website-Konzept V005 für `julyve.de` (Next.js 14).
- **`aistudio_v010/`**  
  Vollständige, konsolidierte AI Studio Master-Architekturspezifikation v010 (Kapitel `00_index.md` bis `20_managed_run_hub_und_inhouse_edition.md` inkl. `14a_re_upload_erweiterung.md`, bereinigte Validation-Logs unter `aistudio_v010/validations/`).

---

## 2. Was sich gegenüber V004 (Website) und v009 (AI Studio) geändert hat

### A. Website `julyve.de` (V004 → V005)
1. **Gestrichene Floskeln & Gatekeeper-CTAs:**
   - ❌ „Time-to-Market um bis zu 40 %“ → **komplett entfernt**.
   - ❌ „Demoversion anfordern“ → **ersetzt durch `Jetzt kostenlos bauen` / `AI Studio starten`** (`→ https://aistudio.julyve.de/register?plan=free`).
   - ❌ „Plattform-Architektur entdecken“ → **ersetzt durch `AI Softwarebau erleben`** (`→ /de/leistungen#live-workflow`).
2. **Neue Kernbotschaft (Unabhängigkeit, echte Kosteneinsparung & gelenkte KI):**
   - Sechsstellige Lizenzkosten (>100.000 €/Jahr) für passives EAM sofort streichen.
   - Alt-IT- & ERP-Konsolidierungen vom zweistelligen Millionenprojekt zu planbaren Kosten in Wochen schrumpfen.
   - Moderne KI entwickelt bereits auf höchstem Niveau – Julyve AI Studio lenkt sie in verbindliche Architektur, mathematische Regelprüfung und EU-Compliance.
   - **Compliance-Guardrail (WICHTIG):** Keine internen Firmen- oder Systemnamen (kein AHD, kein GEHE, kein GAIN, kein WAPHA) auf irgendeiner kundensichtbaren Seite!
3. **Neues 5-Stufen-Hybrid-Pricing (zurück auf der Startseite + volle Details auf `/de/preise`):**
   - `Free` (**0 € / Monat**): Begrenzte monatliche Tokens (20 €), 1 Editor, 25 EAM-Knoten, Public Vorlagen, Sandbox-Preview → sofort starten.
   - `Starter` (**49 € / Monat**): 200 € Tokens, 150 EAM-Knoten, **100 % App-Code-Export**, Top-Down KI-Bau & $2^n$-Logik → sofort buchbar.
   - `Team` (**490 € / Monat**): Bis 5 Editors, 25 Viewer, 500 € Tokens, 1.000 EAM-Knoten (1-Klick-LeanIX-Import), **inkl. produktivem Managed Run von bis zu 2 Apps**, 100 % App-Code-Export → sofort buchbar (`?plan=team`).
   - `Business Cloud` (**4.900 € / Monat** ⭐): 25 Editors, unbegrenzte Viewer, 5.000 EAM-Knoten (1-Klick-LeanIX-Import), **inkl. produktivem Managed Run von bis zu 10 Apps** im EU Run Hub, Legacy-RE-Sandbox, BYOK (0 % Aufschlag), 100 % App-Code-Export → sofort buchbar.
   - `Enterprise Sovereign` (**Auf Anfrage**): **100 % Inhouse / Air-Gapped Betrieb der gesamten Plattform**, unbegrenzte Apps & Knoten, Konzern-SSO, PQC-Vault, **offener Plattform-Quellcode (JASL) + Sovereign-Distribution + Betrieb/SLA** → Architektur-Anfrage (`/de/kontakt?plan=sovereign`).

### B. AI Studio `aistudio.julyve.de` (v009 → v010)
1. **Aktualisierte / neue Spezifikations-Dateien in `aistudio_v010/`:**
   - `00_index.md` — Aktualisiert auf v010 (alle 20 Kapitel inkl. `14a`, `19`, `20` erfasst).
   - `01_zielbild.md` — Aktualisiert auf v010 (Product-Led Enterprise + Dual-Track Cloud/Inhouse).
   - `05_multi_tenant.md` — Neues kanonisches `workspaces.tier`-Enum (`public`, `internal`, `free`, `starter`, `team`, `business_cloud`, `enterprise_sovereign`) & explizite Quota-Spalten (`max_managed_apps`, `addon_managed_apps`, `allow_code_export`, `allow_byok`, `deployment_mode`).
   - `06_bezahlmodell.md` — Komplett neu auf v010 (5-Tier-Matrix, Add-ons, Free-Tier Hard Cap, Stripe Subscription Lifecycle, klare Trennung App-Code vs. Plattform-Code).
   - `08_kanban_deployment.md` — Ergänzt um §7.4 `runtime_provider` (`JULYVE_MANAGED_RUN_HUB`, `CUSTOMER_BYO_CLOUD`, `ON_PREM_AIRGAPPED`) und das Pre-Promotion Quota-Gate für bis zu 10 Managed Run Apps.
   - `11_architekten_entscheide.md` — Ergänzt um `AD-v010-01` bis `AD-v010-04`.
   - `12_harmonisierungs_protokoll.md` — Aktualisiert auf `v007 → v010` inkl. Umsetzungs-Roadmap M1–M7.
   - `18_objekt_workspace_binding.md` — `AD-v009-17-08` Tier-Enum auf v010 synchronisiert.
   - `19_self_registration.md` — Ergänzt um `?plan=`-Einstieg von `julyve.de` sowie die ausformulierten technischen Spezifikationen für Fix #3 (`julyve_enterprise.users` als SSoT) und Fix #4 (`DELETE /api/auth/user` + DSGVO/IDW PS 330).
   - `20_managed_run_hub_und_inhouse_edition.md` — **NEU:** Vollständige Architektur für den Julyve Managed Run Hub (`*.apps.julyve.de`, ODDS-Treiber, Ressourcenprofile S/M/L, `managed_app_deployments`-Tabelle) sowie die Enterprise Sovereign Air-Gapped Inhouse Edition (Helm/Docker-Compose Bundle, Offline-Registry, lokales vLLM, 3-stufiges Code-Souveränitäts-Modell).

---

## 3. Empfohlene Umsetzungs-Reihenfolge für den Agenten

1. **Repo `aistudio.julyve.de` (Priorität 1 — Fundament für Self-Service-Start):**
   - Fixes #2 (OIDC-BFF-JWT), #3 (`julyve_enterprise.users` SSoT) und #4 (`DELETE /api/auth/user`) aus `19_self_registration.md` implementieren und auf `aistudio-test` verifizieren.
   - v010-Schema-Migration für `workspaces.tier`, Quota-Spalten, `workspace_subscriptions` und `managed_app_deployments` erstellen (`05_multi_tenant.md`, `06_bezahlmodell.md`, `20_managed_run_hub_und_inhouse_edition.md`).
   - `?plan=free|starter|team|business_cloud`-Passthrough in `LoginDialog.tsx` / `/register` + Stripe Checkout & Webhook implementieren.
   - Managed-Run-Hub-Quota-Gate in `PIPELINE_PROMOTE` (`08_kanban_deployment.md`) sowie 1-Klick App-Code-Export (`export-code`) aktivieren.
2. **Repo `julyve.de` (Priorität 2 — Website V005 Go-Live):**
   - `Navbar.tsx`, `index.tsx` (8 Sektionen), `preise.tsx` (5-Tier-Matrix + Add-ons + TCO-Chart), `leistungen.tsx` (`#live-workflow`), `use-cases.tsx` und `kontakt.tsx` gemäß `website_v005/konzept_v005_julyve_website.md` umsetzen.
   - Qualitäts-Check gegen Kapitel 6.4 (Copywriting Do's & Don'ts: keine verbotenen Floskeln, keine internen Versionskürzel, keine internen Firmen-/Systemnamen).

---

## 4. Ergänzungen Julian (20.12.2026)

- **Team-Stufe** (`team`, 490 €/Monat) zwischen Starter und Business Cloud ergänzt — in Website V005 und v010 (Kap. 00, 04, 05, 07, 10, 11, 17, 18, 19) durchgezogen.
- **Token-Kontingente** bleiben wie definiert (Starter 200 €, Team 500 €, Business 1.500 €). Angaben sind Julyve-Credits zu Kundenpreisen; die Umrechnung auf Provider-Kosten erfolgt über die eigene Kalkulation, kein Verlust je Tier.
- **Legacy-RE-Sandbox & Sovereign AI Gateway** bleiben auf der Website/im Konzept. **Umsetzung erst, wenn ein konkreter Kunde sie benötigt** (Backlog/Todo) — nicht Teil der aktuellen Implementierungs-Reihenfolge.
- **KI-Anbieter auf der Website neutral:** keine Nennung von Mistral; Formulierung „EU-Endpunkte DSGVO-konformer Anbieter, Zero Data Retention, kein Training“. (Sidecar: Mistral EU primär, OpenRouter EU-Region als Fallback.)
- **Compliance-Guardrail:** keine unbelegten Zertifikats-Claims (ISO 27001/SOC2), keine Rückschlüsse auf den Referenzkunden (Branche + exakte Kennzahlen).
- **Enterprise Sovereign = Variante A:** Plattform-Code offen einsehbar (JASL), kein Escrow/keine Source-Access-Lizenz; Leistung = JASL-Lizenz + signierte Air-Gapped-Distribution + Onboarding + Betrieb/Support/SLA (AD-v010-02).
