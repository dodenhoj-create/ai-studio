# Julyve AI Studio — EAM-Plattform mit KI-generierter Anwendungserstellung

**Projekt:** Julyve AI Studio — Enterprise Architecture Management + AI-Architektur
**Domain:** julyve.de (Architekturbüro für KI)
**Status:** v007 — Produktion

## Übersicht

Julyve AI Studio (abgeleitet von LeanIX + AI-Entwicklung) ist eine Plattform die Enterprise Architecture Management (EAM) mit KI-gestützter Anwendungsentwicklung verbindet. Drei Ebenen in einem PostgreSQL-Graphen:

- **Ebene 0 — Infrastructure:** RunEnvironment + DeploymentInstance (wo läuft es, was läuft konkret)
- **Ebene 1 — EAM Inventory:** 12 LeanIX-paritätische Typen (Application, Interface, DataObject, etc.)
- **Ebene 2 — AI-Architektur:** 10 TOGAF-Typen (idee → konzept → code → test)

## Ordnerstruktur

| Pfad | Inhalt |
|---|---|
| `prod/` | Produktions-Deployment (Mistral EU, aistudio-prod Container) |
| `test/` | Test-Deployment (ollama-cloud, aistudio-test Container) |
| `dev/` | Lokale Entwicklung (geplant) |
| `konzept/` | Alle Konzept-Dokumente (v006 archiviert + v007 aktuell) |
| `Archive/` | Alte, nicht mehr relevante Dateien |

## Konzept-Dokumente

Die v006-Konzept-Sammlung liegt archiviert unter `konzept/v006/`, das v007-Gesamtkonzept unter `konzept/v007/`:

| Dokument | Thema |
|---|---|
| `00_zielbild.md` | Vision, 3 Ebenen, User Journeys, Strategieprinzipien (Kanban First, Rust First) |
| `01_eam_datenmodell.md` | 23 Typen, RLS, 4-Säulen-Ownership |
| `02_ui_konzept.md` | LeanIX-Parität, UI, Search, Canvas |
| `03_ki_entwicklung.md` | AI-Factory, ET-Validator, Closed Loop |
| `04_multi_tenant.md` | Schema-pro-Tenant, RBAC |
| `05_bezahllmodell.md` | Tiers, Credits, Stripe |
| `06_technologie_stack.md` | Gunicorn, PgBouncer, Engines |
| `07_roadmap.md` | Status + Backlog |
| `10_kanban_deployment_overall.md` | Kanban-Orchestrierung + Deployment Pipeline + DeploymentInstance (24. Typ) |
| `99_argon_review.md` | Externe Prüfung (Argon-Fixes) |

Deprecated: `08_deployment_instance.md`, `09_multiuser_deployment.md` (in 10 integriert)

## Strategieprinzipien

1. **Kanban First** — Jede Mutation (Graph, Code, Deployment, Review) als Kanban-Auftrag
2. **Rust First** — Performance-kritische Pfade in PyO3, Business-Logik in Python (pragmatisch)

## Technologie-Stack

- **Backend:** Python, FastAPI, asyncpg, PostgreSQL 17, Redis
- **Rust Extensions:** julyve_graph, julyve_mcp, julyve_pii, julyve_ltree
- **Frontend:** React, TypeScript, React Flow, AntV G6, AG Grid, Apache ECharts
- **LLM:** Prod=Mistral EU (zai-glm-5-2/zai-glm-5-3-flash), Test=ollama-cloud (kostenlos)
- **Deployment:** Docker, Docker Compose

## Docker-Container

| Container | Umgebung | Port |
|---|---|---|
| `aistudio-prod` | Prod | :8080 |
| `aistudio-test` | Test | :8081 |
| `postgres_db` | Shared DB | :5432 |
| `redis-prod` | Prod Cache/Queue | :6379 |
| `sidecar-prod` | Prod Hermes Agent | :9903 |
| `sidecar-test` | Test Hermes Agent | :9904 |

## Sidecar

Der Hermes Agent Sidecar orchestriert die Entwicklung über Kanban-Aufträge:
- Prod-Sidecar: `Sidecar/prod/` (verbindet zu aistudio-prod)
- Test-Sidecar: `Sidecar/test/` (verbindet zu aistudio-test)
