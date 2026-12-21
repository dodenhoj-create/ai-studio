# Julyve & AI Studio — Konsolidierte Master-Architekturspezifikation (v010)

**Status:** Verbindliche Master-Spezifikation (Single Source of Truth)  
**Version:** v010 (Vollständige Konsolidierung von v008/v009 inkl. Agent-Native Software, RE-Upload, PQC, SSO-Broker, Workspace-Invite, Objekt-Workspace-Binding, Self-Registration + neues 4-Stufen-Hybrid-Bezahlmodell, Managed Run Hub & Enterprise Sovereign Inhouse Edition — 100 % synchronisiert mit Website-Konzept V005)  
**Datum:** 20.12.2026  
**Autoren:** Julian Dodenhoff + Architecture Review  
**Domains:**  
- **Dachmarke & Marketing-Portal:** `https://julyve.de` (Staging: `https://test.julyve.de`)  
- **Produktiv-Plattform (Julyve AI Studio):** `https://aistudio.julyve.de`  
- **Test- & QA-Plattform (Julyve AI Studio Test):** `https://aistudio-test.julyve.de`  
- **Managed Run Hub (Business Cloud Live-Apps):** `https://*.apps.julyve.de`

---

## Inhaltsverzeichnis (23 Kapitel + RE-Upload-Erweiterung)

1. **Kapitel 00 (`01_zielbild.md`)** — Zielbild, Vision & Strategieprinzipien (Chat First, Kanban First, Rust First & Product-Led Enterprise)
2. **Kapitel 01 (`02_eam_datenmodell.md`)** — Kanonisches 3-Ebenen-Datenmodell (24 Typen), Chat-Persistenz, RLS & 4-Säulen-Ownership
3. **Kapitel 02 (`03_ui_konzept.md`)** — UI-Konzept: 5 Haupt-Navigationen (Chat-Einstieg), EA-Inventory & Split-Screen-Bridge
4. **Kapitel 03 (`04_a2a_sidecar.md`)** — A2A-Sidecar-Architektur (Hermes), Hybrid-RAG (gBrain), KI-Software-Factory & Isolierte RE-Container
5. **Kapitel 04 (`05_multi_tenant.md`)** — Multi-Tenant-Architektur, Public Workspace (Vorlagen-Gallery), v010 Tier-Quotas, Zweistufiges RBAC & API-Keys
6. **Kapitel 05 (`06_bezahlmodell.md`)** — **v010 Hybrid-Bezahlmodell** (`Free 0 €`, `Starter 49 €`, `Team 490 € inkl. 2 Managed Run Apps`, `Business Cloud 4.900 € inkl. 10 Managed Run Apps`, `Enterprise Sovereign Inhouse`), Micro-Cent-Credit-Ledger, BYOK & Code-Hoheit
7. **Kapitel 06 (`07_technologie_stack.md`)** — High-Scale Technologie-Stack, PgBouncer (`SET LOCAL`), Redis-Split & DSGVO-Betrieb
8. **Kapitel 07 (`08_kanban_deployment.md`)** — Kanban-Orchestrierte Entwicklung, Pre-Flight Conflict Check, Deployment Pipeline (`DeploymentInstance`) & v010 Managed-Run-Quota-Gate
9. **Kapitel 08 (`09_dashboards.md`)** — Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5, Roadmap-Status) & EU-AI-Act-Triage
10. **Kapitel 09 (`10_e2e_testsystem.md`)** — Autonomes Zero-Token E2E-Testsystem (Ephemeral Schema Cloning & Sidecar-Auditor)
11. **Kapitel 10 (`11_architekten_entscheide.md`)** — Verbindliche Architekten-Entscheide (v008–v010 inkl. `AD-v010-01` bis `AD-v010-04`)
12. **Kapitel 11 (`12_harmonisierungs_protokoll.md`)** — Harmonisierungs-Protokoll (`v007 → v008 → v009 → v010`) & Konsolidierte Umsetzungs-Roadmap (M1–M7)
13. **Kapitel 12 (`13_agent_native_software.md`)** — Agent-native Software: Compliance by Design, AI-Ready, Agent-Deployable (ODDS) & Agent-Operable
14. **Kapitel 13 (`14_re_prozess.md`)** — Der RE-Prozess für Legacy-Systeme (RE-Import, Konsolidierung Schritt 1.5, DB-Sync, Variant-Entwicklung & Verifikation)
    - **Kapitel 13a (`14a_re_upload_erweiterung.md`)** — Projektbezogener RE-Upload (Zwei-Phasen-Modell, File-Storage, Source-Code-Viewer)
15. **Kapitel 14 (`15_quantensichere_verschluesselung.md`)** — Quantensichere Verschlüsselung (Post-Quantum Cryptography, NIST FIPS 203/204/205, Hybride Transition)
16. **Kapitel 15 (`16_workspace_invite.md`)** — Workspace-Invite & Rollen-Delegation (JML Join-basiert, OIDC-SSO, Status-Flow, E-Mail-Notification)
17. **Kapitel 16 (`17_zentraler_sso_broker.md`)** — Zentraler SSO-Session-Broker (IDM als Identity Provider für alle Julyve-Dienste)
18. **Kapitel 17 (`18_objekt_workspace_binding.md`)** — Durchgängiges Workspace- und User-Binding für AI-Studio-Objekte (Filesystem) & EAM-Inventory (PostgreSQL)
19. **Kapitel 18 (`19_self_registration.md`)** — Self-Registration, JML-Lebenszyklus, Website-Plan-Übergabe (`?plan=`) & vollständige Fix-Spezifikationen (#1–#4)
20. **Kapitel 19 (`20_managed_run_hub_und_inhouse_edition.md`)** — **NEU in v010:** Managed Run Hub (EU-Produktivbetrieb für bis zu 10 Apps im Business-Cloud-Abo) & Enterprise Sovereign Inhouse Edition (Air-Gapped On-Premise, JASL-Lizenz + Betrieb/SLA)
21. **Kapitel 20 (`21_secure_by_design.md`)** — Secure by Design: Sicherheits-Säulen (u. a. Approval-Gate, `/_agent/self`) — referenziert vom Backend-Code
22. **Kapitel 21 (`22_ipd_projektdemand_workflow.md`)** — IT-Projektdemand-Workflow: Von der Anforderung zur Anwendung
23. **Kapitel 22 (`23_software_reifegradmodell.md`)** — Software-Reifegradmodell: Von der Schatten-KI zur optimierten Unternehmensanwendung

---

## Datei-Struktur

| Datei | Kapitel | Status in v010 |
|---|---|---|
| `00_index.md` | Master-Index & Übersicht | Aktualisiert (v010) |
| `01_zielbild.md` | Kapitel 00 — Zielbild, Vision & Strategieprinzipien | Aktualisiert (v010) |
| `02_eam_datenmodell.md` | Kapitel 01 — Kanonisches 3-Ebenen-Datenmodell | Stabil (v009/v010) |
| `03_ui_konzept.md` | Kapitel 02 — UI-Konzept | Stabil (v009/v010) |
| `04_a2a_sidecar.md` | Kapitel 03 — A2A-Sidecar-Architektur | Stabil (v009/v010) |
| `05_multi_tenant.md` | Kapitel 04 — Multi-Tenant, Public Workspace & v010 Tier-Quotas | Aktualisiert (v010) |
| `06_bezahlmodell.md` | Kapitel 05 — v010 Hybrid-Bezahlmodell, Managed Run & Code-Hoheit | Komplett überarbeitet (v010) |
| `07_technologie_stack.md` | Kapitel 06 — Technologie-Stack | Stabil (v009/v010) |
| `08_kanban_deployment.md` | Kapitel 07 — Kanban, Deployment & Managed-Run-Quota-Gate | Aktualisiert (v010) |
| `09_dashboards.md` | Kapitel 08 — Dashboards & EU-AI-Act-Triage | Stabil (v009/v010) |
| `10_e2e_testsystem.md` | Kapitel 09 — E2E-Testsystem | Stabil (v009/v010) |
| `11_architekten_entscheide.md` | Kapitel 10 — Architekten-Entscheide (`AD-v008` bis `AD-v010`) | Aktualisiert (v010) |
| `12_harmonisierungs_protokoll.md` | Kapitel 11 — Harmonisierungs-Protokoll & Roadmap M1–M7 | Aktualisiert (v010) |
| `13_agent_native_software.md` | Kapitel 12 — Agent-native Software (Clean Architecture & ODDS) | Stabil (v009/v010) |
| `14_re_prozess.md` | Kapitel 13 — Der RE-Prozess (inkl. Konsolidierung Schritt 1.5) | Stabil (v009/v010) |
| `14a_re_upload_erweiterung.md` | Kapitel 13a — Projektbezogener RE-Upload | Eingegliedert (v010) |
| `15_quantensichere_verschluesselung.md` | Kapitel 14 — Quantensichere Verschlüsselung (PQC) | Stabil (v009/v010) |
| `16_workspace_invite.md` | Kapitel 15 — Workspace-Invite & Rollen-Delegation | Stabil (v009/v010) |
| `17_zentraler_sso_broker.md` | Kapitel 16 — Zentraler SSO-Session-Broker | Stabil (v009/v010) |
| `18_objekt_workspace_binding.md` | Kapitel 17 — Durchgängiges Workspace- und User-Binding | Tier-Enum harmonisiert (v010) |
| `19_self_registration.md` | Kapitel 18 — Self-Registration, JML & Fixes #1–#4 | Komplettiert (v010) |
| `20_managed_run_hub_und_inhouse_edition.md` | Kapitel 19 — Managed Run Hub & Enterprise Sovereign Inhouse | Neu erstellt (v010) |
| `21_secure_by_design.md` | Kapitel 20 — Secure by Design | Aus v009 übernommen |
| `22_ipd_projektdemand_workflow.md` | Kapitel 21 — IT-Projektdemand-Workflow | Aus v009 übernommen |
| `23_software_reifegradmodell.md` | Kapitel 22 — Software-Reifegradmodell | Aus v009 übernommen |
| `umsetzung/umsetzungsplan_kapitel17.md` | Umsetzungsplan zu Kapitel 17 | Aus v009 übernommen |
| `validations/*` | Historische Architektur-Validierungsberichte (Kap. 13a–17, Secure by Design) | Archiviert |
