# Architektur: FastAPI + React + PostgreSQL

**Objekt-ID:** `konzept-1dc95a` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Zielbild

Julyve AI Studio ist eine visuelle Enterprise-AI-Software-Fabrik: eine Idee wird ueber eine grafische Objekt-Hierarchie (Idee -> Konzept/Design -> Modul/Datenmodell/Prozess -> Code) Schritt fuer Schritt zur lauffaehigen Anwendung verfeinert. Die KI begleitet jede Ebene (Verfeinern, Abstrahieren, Codegenerierung, Pruefung), der Mensch gibt die fachliche Richtung vor.

## Architektur

- **Backend:** FastAPI (Python) - Objekt-Storage auf Flat-Files (`objekt.json`, `renderung.md`, `historie.jsonl`, Snapshots) mit PostgreSQL-Index (Workspace-Schemas `julyve_ws_*`), Multi-Tenant mit RLS.
- **Frontend:** React + Vite + TypeScript, ReactFlow-Canvas, DetailPanel pro Objekt mit Tabs (Beschreibung, Chat, Daten, Links, Rendering).
- **Datenbank:** PostgreSQL mit Meta-Schema (julyve_enterprise) + pro-Workspace-Schemata; Objekte dual gefuehrt (Flat-File + Index).
- **Cache/Queues:** Redis-Split - Instanz A (Cache, allkeys-lru) + Instanz B (arq Job-Queues, Rate-Limit, PubSub, noeviction).
- **Pipeline:** Verfeinern/Abstrahieren direkt (interaktiv) oder als arq-Job; Codegen ueber llm_config.yaml-Routing.

## Kern-Features

- `idee -> konzept -> design -> modul/code`-Baum mit Pflicht-Objekttypen (Validierung `validiere_objekt_baum`).
- Verfeinerung in Varianten (`data.recommended` + Begruendung), Kartenstapel im Canvas.
- Templates (vollstaendige Objekt-Baeume) + Import (Access/Quellcode/URL).
- Objekt-Chat pro Knoten via A2A-Sidecar, Kanban-Orchestrierung, Historie + Undo-Snapshots.

## Deployment & Betrieb

- Zwei Container hinter Cloudflare Tunnel: `aistudio-prod` (8080, aistudio.julyve.de) und `aistudio-test` (8081, aistudio-test.julyve.de) - jeweils Single-Container mit Backend (UvicornWorker via Gunicorn, 3 Worker) + statischem Frontend-Dist.
- Bind-Mounts: Backend-Code (`/app/backend`), Konzept-Verzeichnis (`/app/konzept`), llm_config.yaml, Compose-Files, Templates; Objekt-Daten im Named Volume `/app/data`.
- LLM-Routing zentral in `llm_config.yaml` (Provider, Modelle, Limits); Test = ollama-cloud (glm-5.2/5.3-flash), Prod = Mistral EU (zai-glm, DSGVO).
- Health-Check `/api/health`, Container-Status `(healthy)` als Deploy-Kriterium.

## Quelldokumentation

Der Gesamtprozess ist dokuemntiert in der Konzept-Sammlung (v006 -> v010): Zielbild (v006/00), Gesamtkonzept (v007/v008) und der v009-Technologie-Stack (Polyglot: TypeScript-Frontend, Python-Backend, optional Rust via PyO3).
