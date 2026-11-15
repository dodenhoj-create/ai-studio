# AI Studio — Projekt-Index

## Datei-Referenzen

### Test (`test/`)
- `docker-compose.yml` — Test-Container-Definition (aistudio-test, Port :8081)
- `docker-compose.build.yml` — Build-Konfiguration
- `docker-compose.example.yml` — Example für neue Installationen
- `llm_config.yaml` — LLM-Routing (ollama-cloud Default)
- `app/` — Backend (FastAPI) + Frontend (React/TypeScript)
- `rust-graph-engine/` — PyO3 Blast-Radius BFS (julyve_graph)
- `rust-ltree-engine/` — PyO3 ltree-Traversierung (julyve_ltree)
- `rust-mcp-server/` — PyO3 MCP Server + Zero-Trust Gate (julyve_mcp)
- `rust-pii-scrubber/` — PyO3 PII-Scrubber (julyve_pii)
- `docs/` — API-Doku
- `templates/` — Report/Diagramm-Templates
- `setup-and-push.bat/.ps1` — Docker Build & Push Scripts
- `setup-from-image.bat/.ps1` — Setup from DockerHub Image

### Konzept (`konzept/`)
- `v006/` — v006-Konzept-Sammlung (11 Dokumente, archiviert)
- `v007/` — v007 Gesamtkonzept + Website-Audit (aktuell)
- `Archive/` — Historische Konzepte (v003 etc.)

### Prod (`prod/`)
- Produktions-Deployment (Mistral EU, aistudio-prod Container, Port :8080)

### Dev (`dev/`)
- Für zukünftige lokale Entwicklung

## Externe Abhängigkeiten

- **PostgreSQL:** Shared `postgres_db` Container, DB `postgresdb_prod`
- **Redis:** `redis-prod`, `redis-cache-test`, `redis-queue-test` Container
- **LeanIX API:** eu-4.leanix.net (QA: AHDSandbox, Prod: AHD) — API-Tokens in .env
- **Sidecar:** `Sidecar/test/` für Test, `Sidecar/prod/` für Prod

## Wichtige Config-Dateien (außerhalb dieses Ordners)
- `.env` — `C:\Users\dodenhoj\AppData\Local\hermes\.env` (Hermes-Host, API-Keys, Tokens)
- `llm_config.yaml` — siehe `test/llm_config.yaml` (wird als Docker Volume gemountet)
