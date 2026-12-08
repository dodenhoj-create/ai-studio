# Julyve & AI Studio — Konsolidierte Master-Architekturspezifikation (v009)

**Status:** Verbindliche Master-Spezifikation (Single Source of Truth)  
**Version:** v009 (vereint v008 mit dem neuen Paradigma "Agent-native Software: Compliance by Design, AI-Ready, Agent-Deployable & Agent-Operable")
**Datum:** 20.11.2026  
**Autoren:** Julian Dodenhoff + Hermes Agent + Gemini Argon Architecture Review  
**Domains:**  
- **Dachmarke & Marketing-Portal:** `https://julyve.de` (Staging: `https://test.julyve.de`)  
- **Produktiv-Plattform (Julyve AI Studio):** `https://aistudio.julyve.de`  
- **Test- & QA-Plattform (Julyve AI Studio Test):** `https://aistudio-test.julyve.de`

---

## Inhaltsverzeichnis

1. **Kapitel 00 — Zielbild, Vision & Strategieprinzipien (Chat First, Kanban First & Rust First)**
2. **Kapitel 01 — Kanonisches 3-Ebenen-Datenmodell (24 Typen), Chat-Persistenz, RLS & 4-Säulen-Ownership**
3. **Kapitel 02 — UI-Konzept: 5-Haupt-Navigationen (Chat-Einstieg), EA-Inventory & Split-Screen-Bridge**
4. **Kapitel 03 — A2A-Sidecar-Architektur (Hermes), Hybrid-RAG (gBrain), KI-Software-Factory & Isolierte RE-Container**
5. **Kapitel 04 — Multi-Tenant-Architektur, Public Workspace (Vorlagen-Gallery), Zweistufiges RBAC & API-Keys**
6. **Kapitel 05 — Bezahlmodell, Free-Viewer-Hebel, Micro-Cent-Credit-Ledger & BYOK**
7. **Kapitel 06 — High-Scale Technologie-Stack, PgBouncer (`SET LOCAL`), Redis-Split & DSGVO-Betrieb**
8. **Kapitel 07 — Kanban-Orchestrierte Entwicklung, Pre-Flight Conflict Check & Deployment Pipeline (`DeploymentInstance`)**
9. **Kapitel 08 — Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5, Roadmap-Status) & EU-AI-Act-Triage**
10. **Kapitel 09 — Autonomes Zero-Token E2E-Testsystem (Ephemeral Schema Cloning & Sidecar-Auditor)**
11. **Kapitel 10 — Architektonische Antworten auf die offenen Fragen aus v008 (Architekten-Entscheide)**
12. **Kapitel 11 — Harmonisierungs-Protokoll (v006 → v007 → v008) & Umsetzungs-Roadmap**
13. **Kapitel 12 — Agent-native Software: Compliance by Design, AI-Ready, Agent-Deployable & Agent-Operable**
14. **Kapitel 13 — Der RE-Prozess für Legacy-Systeme (RE-Import, Konsolidierung, DB-Sync, Variant-Entwicklung & Verifikation)**
15. **Kapitel 14 — Quantensichere Verschlüsselung (Post-Quantum Cryptography, NIST FIPS 203/204/205, Hybride Transition, PQC-Pipeline-Integration)**
16. **Kapitel 15 — Workspace-Invite & Rollen-Delegation (JML Join-basiertes Einladen, OIDC-SSO-Integration, Status-Flow, E-Mail-Notification)**
17. **Kapitel 16 — Zentraler SSO-Session-Broker (IDM als Identity Provider für alle Julyve-Dienste)**

---

---

## Datei-Struktur

Jedes Kapitel liegt als eigenständige Datei vor:

| Datei | Kapitel |
|---|---|
| `01_zielbild.md` | Kapitel 00 — Zielbild, Vision & Strategieprinzipien |
| `02_eam_datenmodell.md` | Kapitel 01 — Kanonisches 3-Ebenen-Datenmodell |
| `03_ui_konzept.md` | Kapitel 02 — UI-Konzept |
| `04_a2a_sidecar.md` | Kapitel 03 — A2A-Sidecar-Architektur |
| `05_multi_tenant.md` | Kapitel 04 — Multi-Tenant-Architektur |
| `06_bezahlmodell.md` | Kapitel 05 — Bezahlmodell |
| `07_technologie_stack.md` | Kapitel 06 — Technologie-Stack |
| `08_kanban_deployment.md` | Kapitel 07 — Kanban & Deployment Pipeline |
| `09_dashboards.md` | Kapitel 08 — Dashboards & EU-AI-Act-Triage |
| `10_e2e_testsystem.md` | Kapitel 09 — E2E-Testsystem |
| `11_architekten_entscheide.md` | Kapitel 10 — Architekten-Entscheide |
| `12_harmonisierungs_protokoll.md` | Kapitel 11 — Harmonisierungs-Protokoll |
| `13_agent_native_software.md` | Kapitel 12 — Agent-native Software |
| `14_re_prozess.md` | Kapitel 13 — Der RE-Prozess (inkl. Konsolidierungs-Schritt 1.5) |
| `15_quantensichere_verschluesselung.md` | Kapitel 14 — Quantensichere Verschlüsselung (PQC, NIST FIPS 203/204/205) |
| `16_workspace_invite.md` | Kapitel 15 — Workspace-Invite & Rollen-Delegation |
| `17_zentraler_sso_broker.md` | Kapitel 16 — Zentraler SSO-Session-Broker |

