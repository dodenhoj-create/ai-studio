# Kapitel 19 — Managed Run Hub (Business Cloud) & Enterprise Sovereign Inhouse Edition (NEU in v010)

**Objekt-ID:** `konzept-runhub-inhouse-19` | **Typ:** konzept | **Status:** verbindlich (v010)  
**Referenzierte Kernkonzepte:** Kapitel 04 (`05_multi_tenant.md`), Kapitel 05 (`06_bezahlmodell.md`), Kapitel 07 (`08_kanban_deployment.md`), Kapitel 12 (`13_agent_native_software.md` — ODDS), Kapitel 14 (`15_quantensichere_verschluesselung.md` — PQC), Kapitel 16 (`17_zentraler_sso_broker.md`)

---

## 19.1 Zielsetzung & Produkt-Architektur

Mit v010 schließt Julyve AI Studio die letzte Lücke zwischen **Code-Generierung** und **echter IT-Unabhängigkeit**:
- **Für Mittelstand, Fachbereiche & EAM-Wechsler (`business_cloud` — 4.900 € / Monat):** Kunden müssen keinen eigenen Kubernetes-Cluster aufbauen, um generierte Anwendungen produktiv zu nutzen. Der **Julyve Managed Run Hub (EU)** betreibt bis zu **10 produktive Anwendungen** schlüsselfertig, isoliert, DSGVO-konform und mit automatischer EAM-Closed-Loop-Rückkopplung – bei gleichzeitigem **100-%-Code-Export-Recht** zu jedem Zeitpunkt.
- **Für Konzerne, KRITIS, Pharma, Banken & Behörden (`enterprise_sovereign` — Auf Anfrage):** Die gesamte Julyve AI Studio Plattform (inkl. EAM-Graph, A2A-Sidecar, RE-Sandbox, PQC-Vault und lokalem LLM-Routing) läuft **100 % Air-Gapped im eigenen Rechenzentrum** des Kunden – mit voller Souveränität über Infrastruktur, Daten und App-Code; der Plattform-Quellcode ist offen einsehbar und auditierbar (JASL).

---

## 19.2 Teil A: Der Julyve Managed Run Hub (EU-Produktivbetrieb für `team` & `business_cloud`)

### 19.2.1 Technische Laufzeit-Architektur (ODDS-getrieben)

Jede mit Julyve AI Studio erzeugte Anwendung generiert auf Ebene 2 eine **Orchestrator-neutrale Declarative Deployment Spec (`odds.yaml`)** gemäß Kapitel 12. Der **Julyve Managed Run Hub** ist der verwaltete Referenz-Treiber auf Ebene 0 (`runtime_provider = 'JULYVE_MANAGED_RUN_HUB'`):

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ JULYVE MANAGED RUN HUB (EU Rechenzentrum — ISO 27001 / DSGVO — z. B. Hetzner / IONOS EU) │
│                                                                                          │
│  Ingress (Traefik / Envoy + Auto-TLS Let's Encrypt + Cloudflare Zero-Trust/WAF)          │
│     ├── https://invoice-check.acme.apps.julyve.de  ──► Namespace: jve-run-{ws}-app01     │
│     ├── https://portal.kunde.de (Custom CNAME)     ──► Namespace: jve-run-{ws}-app02     │
│     └── ... (bis zu 10 aktive PROD-Apps inkl. in Business Cloud; skalierbar per Add-on)  │
│                                                                                          │
│  Pro Managed App (strikte Isolation):                                                    │
│   • Eigener Container/Pod (Read-Only RootFS, Non-Root UID, seccomp, keine Host-Mounts)   │
│   • Eigene NetworkPolicy (Deny-All Default; nur erlaubte Egress-Regeln aus ODDS)         │
│   • Dedizierte PostgreSQL-Datenbank/Schema (AES-256-GCM + Tenant-KMS Crypto-Shredding)   │
│   • Automatisches Scraping der Agent-Native Endpoints (/_agent/self & /_agent/state)     │
└────────────────────────────────────────────┬─────────────────────────────────────────────┘
                                             │ Live-Telemetrie & Drift-Check (Closed Loop)
                                             ▼
                    ┌────────────────────────────────────────────────┐
                    │  Julyve AI Studio — Ebene 0 & Ebene 1 (EAM)    │
                    │  DeploymentInstance = RUNNING | IN_SYNC        │
                    │  Application = ACTIVE | Quality Seal validiert │
                    └────────────────────────────────────────────────┘
```

### 19.2.2 Verbindliche Ressourcen-Quotas pro Managed App (Noisy-Neighbor-Schutz)

Um planbare Fixkosten im 4.900-€-Monatsabo zu garantieren, erhält jede der bis zu 10 inkludierten produktiven Anwendungen ein klares Standard-Ressourcenprofil:

| Parameter | Standard-Profil pro Managed App (`S`) | Add-on Profil `M` (+150 €/Monat) | Add-on Profil `L` (+450 €/Monat) |
|---|---|---|---|
| **Compute (Container)** | 1 vCPU, 2 GB RAM (Burst 2 vCPU) | 2 vCPU, 4 GB RAM | 4 vCPU, 8 GB RAM |
| **Persistente DB (PostgreSQL EU)** | 10 GB SSD inkl. tägl. verschl. Backup | 50 GB SSD | 200 GB SSD |
| **Object Storage (S3 EU)** | 20 GB | 100 GB | 500 GB |
| **Custom Domain + Auto-TLS** | Inklusive (1 CNAME + `*.apps.julyve.de`) | Inklusive | Inklusive |
| **Verfügbarkeit / Monitoring** | Health-Check alle 30s, Auto-Restart, 99,5 % Ziel | 99,5 % Ziel | 99,9 % (2 Replicas) |
| **EAM Closed-Loop & SBOM** | Inklusive (`/_agent/self`, `/_agent/state`) | Inklusive | Inklusive |

*Hinweis: `team` enthält 2, `business_cloud` 10 produktive Apps im Profil `S`. Zusätzliche produktive Apps über das Inklusivkontingent hinaus kosten in beiden Tarifen **+350 € / Monat je Einzel-App** oder **+1.500 € / Monat je 5er-Paket** (erhöht `workspaces.addon_managed_apps`).*

### 19.2.3 Datenbank-Tabelle `julyve_enterprise.managed_app_deployments`

```sql
CREATE TABLE IF NOT EXISTS julyve_enterprise.managed_app_deployments (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id            UUID NOT NULL REFERENCES julyve_enterprise.workspaces(id) ON DELETE CASCADE,
    application_node_id     UUID NOT NULL,          -- Ebene-1 Application-UUID im Tenant-Schema
    deployment_node_id      UUID NOT NULL,          -- Ebene-0 DeploymentInstance-UUID
    app_slug                VARCHAR(64) NOT NULL,
    hostname                VARCHAR(255) NOT NULL UNIQUE, -- z.B. app.ws.apps.julyve.de
    custom_domain           VARCHAR(255) UNIQUE,
    resource_profile        VARCHAR(16) NOT NULL DEFAULT 'S' CHECK (resource_profile IN ('S', 'M', 'L')),
    stage                   VARCHAR(16) NOT NULL DEFAULT 'PROD' CHECK (stage IN ('PREVIEW', 'STAGING', 'PROD')),
    runtime_status          VARCHAR(32) NOT NULL DEFAULT 'PROVISIONING'
                            CHECK (runtime_status IN ('PROVISIONING', 'RUNNING', 'SLEEPING', 'DEGRADED', 'STOPPED', 'TERMINATED')),
    image_digest            VARCHAR(128) NOT NULL,
    sbom_uri                TEXT,
    db_kms_key_id           VARCHAR(128),           -- Eigener Schlüssel für Crypto-Shredding
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, app_slug, stage)
);

CREATE INDEX idx_managed_apps_ws_active
    ON julyve_enterprise.managed_app_deployments (workspace_id, stage, runtime_status);
```

### 19.2.4 1-Klick-Portabilität & Exit-Garantie (App-Code-Export)
Kunden sind niemals im Managed Run Hub gefangen:
- Jederzeit kann ein `owner`, `admin` oder `lead_developer` (ab Tarif `starter`) via **`GET /api/v1/workspaces/{ws}/apps/{app_id}/export-code`** ein vollständiges Auslieferungspaket herunterladen oder per Git-Push in sein Firmen-Repository übertragen:
  1. Kompletter Clean-Architecture-Quellcode (Domain, Interface, Infrastructure, Layer 0–3).
  2. Vollständige deterministische Pytest-Suite (aus den $2^n$-Entscheidungstabellen generiert).
  3. `Dockerfile` (Multi-Stage, gehärtet) + `odds.yaml` + fertig gerenderte Ziel-Manifeste (`docker-compose.yml` und Kubernetes `Helm Chart`).
  4. Aktuelle `CycloneDX`-SBOM und Compliance-Deklaration.

---

## 19.3 Teil B: Enterprise Sovereign Inhouse Edition (Auf Anfrage — Intern betreiben nach JASL + Betrieb/SLA)

Die **Enterprise Sovereign Edition** adressiert Kunden, die sagen: *„Ich will die gesamte AI-Studio-Plattform in meiner eigenen Firma intern laufen lassen – ohne externe Cloud-Abhängigkeit und mit vertraglicher Code-Sicherheit.“*

### 19.3.1 Das 100 % Air-Gapped On-Premise Deployment Bundle

Die Auslieferung erfolgt als kryptografisch signiertes (Cosign / ML-DSA) Offline-Release-Paket (`julyve-aistudio-sovereign-v010.tar.gz`):

1. **Ziel-Orchestrierung:**
   - **Option 1 (Konzern-Standard):** Produktionsreifes **Helm Chart** für Kubernetes / OpenShift (inkl. PodSecurityStandards `restricted`, NetworkPolicies, HPA, PgBouncer, Redis A/B Split).
   - **Option 2 (Kompakt / Dedicated VM):** Gehärteter **Docker-Compose-Enterprise-Stack** für dedizierte Linux-Server im internen RZ.
2. **Offline-Artefakt-Spiegel (Air-Gap-Fähigkeit):**
   - Alle Container-Images (`aistudio-backend`, `aistudio-frontend`, `hermes-sidecar`, `julyve-re-sandbox`, `idm-sso-broker`, `postgres-17-ltree`, `pgbouncer`, `redis-7.4`) liegen als OCI-Tarballs für den Import in die interne Firmen-Registry (Harbor / Artifactory / Nexus) bei.
   - Null ausgehender Internet-Traffic erforderlich (`outbound_policy = DENY_ALL`).
3. **Souveräne KI-Anbindung (0 % Plattform-Aufschlag):**
   - **Lokal / Air-Gapped:** Direkte Anbindung an interne OpenAI-kompatible Inferenz-Server (**vLLM**, Ollama Enterprise, TGI) auf kundeneigenen GPU-Clustern (z. B. H100 / B200 / RTX-Workstations).
   - **Private Cloud Hybrid (BYOK):** Alternativ Anbindung bestehender Konzern-Endpunkte (Azure OpenAI Frankfurt, AWS Bedrock EU, Mistral Enterprise) ohne jeglichen Token-Aufschlag durch Julyve.
4. **Enterprise Identity, Governance & Post-Quantum-Sicherheit:**
   - Nahtlose Kopplung des zentralen **SSO-Brokers (Kapitel 16)** an Microsoft Entra ID, Okta, Keycloak oder PingFederate (OIDC / SAML 2.0 + SCIM/JML-Provisioning).
   - Aktivierung des **Post-Quantum-Vaults (Kapitel 14)** mit ML-KEM-768 / ML-DSA-65 und Anbindung an kundeneigene HSMs / HashiCorp Vault / Azure Key Vault.
   - Erzwingung von **IDW PS 330 Segregation of Duties** (2-stufiges `APPROVAL_GATE` durch `application_owner` + `chief_architect`) und vererbbaren **Konzern-Code-Templates** (mit unveränderlichem Compliance-Floor).

### 19.3.2 Das Code-Souveränitäts-Modell (offen statt Treuhand)

| Ebene | Gegenstand | Verfügbarkeit | Rechtlicher & technischer Umfang |
|---|---|---|---|
| **App-Quellcode-Eigentum** | Alle mit Julyve AI Studio generierten Fachanwendungen | **Standard ab `starter` (49 €)** | 100 % Eigentum & unbeschränktes Nutzungs-, Änderungs- und Betriebsrecht beim Kunden; jederzeitiger Git-/ZIP-Export inkl. ODDS. |
| **Offener Plattform-Quellcode** | Quellcode der Julyve AI Studio Plattform selbst | **Für alle einsehbar** (Repository unter JASL v1.0) | Lese-, Audit- und Build-Zugriff ohne Zusatzvertrag (KRITIS-/BSI-Audits, Security-Reviews). Ein Software-Escrow ist dadurch überflüssig (Business Continuity ist durch den offenen Code gegeben). |
| **Kommerzieller Eigenbetrieb** | Produktiver Betrieb der Plattform im eigenen Unternehmen | **`enterprise_sovereign`** bzw. jeder kommerzielle Self-Hoster | kommerzielle JASL-Lizenz (0,5 % des jährlichen IT-OpEx, min. 500 €, max. 50.000 € / Jahr); Bildung/NPO kostenfrei. Weiterverkauf bzw. SaaS-Konkurrenzbetrieb gemäß JASL ausgeschlossen. |
| **Sovereign-Distribution & Betrieb** | Signiertes Air-Gapped-Bundle, Onboarding, Support/SLA | **Exklusiv `enterprise_sovereign`** (Preis auf Anfrage) | Kostenpflichtige Leistungen von Julyve zusätzlich zur Lizenz: gehärtete, signierte Releases, Offline-Registry, Migration, Betriebsunterstützung, vereinbarte Reaktionszeiten. |

### 19.3.3 Lizenzierungs- & Betriebs-Checkliste für Enterprise Sovereign Projekte
1. **Lizenz:** Ermittlung der JASL-Lizenzgebühr (IT-OpEx-Basis, Kap. 5 der LICENSE). **Dimensionierung:** Anzahl verwalteter EAM-Knoten (10.000 bis ∞), Anzahl aktiver Architekten/Entwickler (Konzernlizenz) und Anzahl interner Deployments (unbegrenzt).
2. **Bereitstellungs-Audit:** Prüfung der Ziel-Infrastruktur (K8s/OpenShift vs. Docker-Host, GPU-Ausstattung für vLLM oder BYOK-Endpunkt, IDP/SSO-Protokoll).
3. **Onboarding & Transition:** 1-Klick-Migration bestehender EAM-Bestände (z. B. SAP LeanIX-Export), Einrichtung der Konzern-Code-Templates und Übergabe an das interne Betriebsteam inkl. 24/7-Enterprise-SLA.
