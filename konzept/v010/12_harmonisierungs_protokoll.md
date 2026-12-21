## Kapitel 11: Harmonisierungs-Protokoll (`v007 → v008 → v009 → v010`) & Umsetzungs-Roadmap

### 11.1 Konsolidierte Evolutions-Matrix (`v007 → v010`)

| Architektur-Bereich | Stand v007 / v008 | Erweiterung v009 | Finalisierung & Harmonisierung v010 |
|---|---|---|---|
| **Einstieg & User-Journey** | Chat-First Einstieg (`/w/{slug}/chat`), 5 Haupt-Navigationen, `Public Vorlagen` | Design-Konsistenz-Prinzipien, projektbezogener RE-Upload (2-Phasen) | **Product-Led Direkt-Einstieg von `julyve.de` V005** (`?plan=free|starter|business_cloud`) ohne Demo-Gate; direkte Brücke in `💬 Chat` + Vorlagen |
| **Bezahl- & Lizenzmodell** | 5-Tier-Modell (`0 / 49 / 149 / 399 / ab 999 €`) | Website V004 schwenkte zeitweise auf reines Custom Pricing | **Verbindliches 4-Stufen-Hybridmodell:** `Free 0 €`, `Starter 49 €` (inkl. App-Code-Export), `Business Cloud 4.900 €` (**inkl. 10 Managed Run Apps** & Aktives EAM), `Enterprise Sovereign` (Auf Anfrage, Inhouse & Plattform-Code-Hoheit) |
| **Software-Architektur & Betrieb** | 3-Ebenen-Graph (24 Typen), Kanban First, `DeploymentInstance` | **Agent-Native Software** (Clean Architecture, Layer 0–3, ODDS) & **RE-Konsolidierung (Schritt 1.5)** | **Managed Run Hub (EU)** mit Quota-Gate, Subdomain-Routing & Closed-Loop-Telemetrie + **Air-Gapped Inhouse Bundle** (Kapitel 19) |
| **Sicherheit & Kryptografie** | RLS, `julyve_pii`, Crypto-Shredding, IDW PS 330 | **Post-Quantum Cryptography (NIST FIPS 203/204/205)**, hybride KMS-Envelope-Encryption | Durchgängige Integration in `enterprise_sovereign` PQC-Vault & Compliance-Matrix der Website V005 |
| **Identity, SSO & Mandanten-Isolation** | Lokales JWT + Schema-pro-Tenant | **Zentraler OIDC-SSO-Broker** (Kap. 16), **Workspace-Invite** (Kap. 15), **Objekt-Workspace-Binding** (Kap. 17), **Self-Registration** (Kap. 18) | Vollständige Spezifikation von **Fix #2 (OIDC-BFF-JWT)**, **Fix #3 (`julyve_enterprise.users` als SSoT)**, **Fix #4 (Self-Service `DELETE /api/auth/user`)** & harmonisiertes Tier-Enum |

### 11.2 Verbindliche Umsetzungs-Roadmap (Meilensteine M1 bis M7)

1. **M1 — Fundament, Domain-Sync & Public Workspace:** ✅ Abgeschlossen (Cloudflare-Tunnel `aistudio.julyve.de` / `aistudio-test.julyve.de`, Public Workspace `a1b2c3d4-...` inkl. RLS & Deep-Clone).
2. **M2 — `💬 Chat`-Einstieg, A2A-Sidecar & Hybrid-RAG:** ✅ / Abschluss (5 Haupt-Navigationen, `chat_sessions`/`chat_messages`, Hermes-A2A via SSE, gBrain-RAG, `julyve_pii`).
3. **M3 — `⚡ AI Studio`, Agent-Native Pipeline & Isolierte RE-Sandbox:** 🔄 Aktiv (Clean-Architecture-Templates Layer 0–3, ODDS-Manifest, RE-Upload 2-Phasen-Modell, Konsolidierung Schritt 1.5, Ephemeral `julyve-re-sandbox`).
4. **M4 — Identity, SSO-Broker, Workspace-Binding & Self-Registration Fixes (#1–#4):** 🎯 **Nächste Priorität**
   - Deploy Fix #2 (OIDC-BFF-Session reicht Studio-JWT an Frontend durch).
   - Deploy Fix #3 (`julyve_enterprise.users` als Single Source of Truth, Profil-Sync).
   - Deploy Fix #4 (`DELETE /api/auth/user` Self-Service inkl. DSGVO-Pseudonymisierung / Workspace-Drop) + Rate-Limiting/CAPTCHA.
   - Abschluss Migration Objekt-Workspace-Binding (`migrate_v009_workspace_binding.py` auf PROD).
5. **M5 — v010 Billing, Tier-Quotas & Managed Run Hub (Synchronisation mit Website V005):** 🎯 **Direkt im Anschluss an M4**
   - DB-Migration der v010-Tier-Enum- & Quota-Spalten (`free`, `starter`, `team`, `business_cloud`, `enterprise_sovereign`, `max_managed_apps`).
   - Stripe Billing Integration (`POST /api/billing/webhook`, Checkout für `starter`, `team` & `business_cloud`, Add-ons, monatlicher Credit-Reset + Free-Tier Hard Cap).
   - Aktivierung des **Julyve Managed Run Hub** (`*.apps.julyve.de`, ODDS-Deployer, Quota-Gate in `PIPELINE_PROMOTE`, 1-Klick App-Code-Export ab `starter`).
   - Go-Live der **Website V005 (`julyve.de`)** mit direkten `?plan=`-Einstiegslinks.
6. **M6 — Dashboard-Redesign & Nächtliches Zero-Token E2E-System (`aistudio-test`):**
   - Überarbeitung der Dashboards für den Chat-/Factory-/Run-Hub-Workflow inkl. EU-AI-Act-Triage.
   - Erweiterung der 11 Playwright-Journeys um Self-Registration, Plan-Quota-Checks und Managed-Run-Deployment.
7. **M7 — Enterprise Sovereign Inhouse Bundle & PQC-Transition:**
   - Verpackung des Air-Gapped On-Premise Helm/Docker-Compose Bundles (Offline-Registry, lokales vLLM, Konzern-SSO).
   - Produktiv-Aktivierung des hybriden PQC-Vaults (ML-KEM-768 / ML-DSA-65) und Aufbau der signierten Sovereign-Distribution (Air-Gapped-Bundle, Offline-Registry).
