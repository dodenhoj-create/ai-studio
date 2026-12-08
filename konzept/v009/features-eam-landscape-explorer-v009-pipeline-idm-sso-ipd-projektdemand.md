# Features: EAM Landscape Explorer, v009 Pipeline, IDM-SSO, IPD-Projektdemand

**Objekt-ID:** `konzept-93e225` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Funktionsumfang

Dieses Konzept beschreibt die AI-Studio-Features der v009-Generation jenseits des Kern-Baums:

- **EAM Landscape Explorer:** Application-Landscape mit Health-Status, Facetten, Blast-Radius und Reports. Datenbasis: `architecture_nodes`/`edges` im Workspace-Schema (Write-Through aus den Objekt-Files).
- **v009-Entwicklungspipeline:** Kanban-orchestrierter Flow mit Pre-Flight-Check und `DeploymentInstance` (PIPELINE_BUILD, PROMOTE, APPROVAL_GATE, ROLLBACK). Test-first: alle Features entstehen auf Test (8081) und werden nach Verifikation auf Prod (8080) gesynced.
- **IDM-SSO (OIDC-freier RS256-Pfad):** Login via Julyve-IDM - JWKS-Validierung (`KI_IDM_JWKS_URL`), Issuer-Check, Auto-Provisioning des Studio-Users, Revocation-Verify gegen `KI_IDM_VERIFY_URL`.
- **IPD-Projektdemand-Workflow:** IT-Projektdemand von der Anforderung bis zur Priorisierung im AI-Studio (routers/projekttdemand.py), verdrahtet mit EAM-Baum und Kanban.
- **Compliance-Dashboard + globale Suche:** ISO/DORA-relevante Standards und Volltextsuche ueber Objekte, EAM-Knoten und Dokumente.

## Architektur-Kontext

Alle Features konsumieren das gemeinsame Datenmodell nach v009/02 (`eam_datenmodell`): Knoten, Kanten, Facetten, Health-Metriken und IPD-Demands im Workspace-Schema. Der EAM-Router (routers/eam.py) setzt RLSGUCs (`app.user_id`, `app.workspace_id`) per `SET LOCAL`, der Hybrid-RAG/Kontext kommt aus dem Sidecar.

## Verifikation

Features werden gegen den Test-Container verifiziert: Unit-Tests in `backend/tests/`, E2E-Skripte standalone, Frontend-Claims gegen das GEBAUTE Bundle (`frontend/dist/assets/*.js`).
