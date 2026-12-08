# Deployment: Docker Compose + Sidecar

**Objekt-ID:** `konzept-91d2b8` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Deployment-Modell

- **Compose-Baum:** je Stage ein Single-Container (`aistudio-test` 8081, `aistudio-prod` 8080) + eigene Redis-Paare (cache/queue im Test, analog Prod) + geteilter PostgreSQL (`postgres_db` in `shared-ai-net`, getrennte Datenbanken `postgresdb_test`/`postgresdb_prod`, Schemata `aistudio_test`/`aistudio_prod`).
- **Bind-Mounts:** Backend-Code `/app/backend` (rw), Konzept-Verzeichnis `/app/konzept`, llm_config.yaml + docker-compose.yml (ro), Templates (ro), Daten im Named Volume `aistudio-test-data`.
- **E2E-Testsystem:** Das Test-Containersystem ist gleichzeitig verbindliches Testsystem (v009/10): Live-Verifikations-Skripte (`live_verfeinern_*.py`) laufen gegen `http://127.0.0.1:8081` mit Wegwerf-Projekten und Raeumen auf.

## Sidecar-Integration

- Projekt-Chat und Verfeinerungstools laeuft nicht im App-Container: `A2A_SIDECAR_URL=http://sidecar-test:9903` (Test) bzw. sidecar-prod:9903, Token in ENV, Fallback auf direkten LLM-Call.
- Execution Layer (A2A_EXEC_*): Validierung/Deploy/Test generierter Projekte an den Hermes-Desktop (Host, 9900) delegated, Timeout 180 s.

## Gunicorn statt Hot-Reload

Start via `./start.sh` = `gunicorn backend.main:app -c backend/gunicorn.conf.py` (UvicornWorker, 3 Worker + 2 arq-Loops). Code-Aenderungen im Bind-Mount werden erst nach Worker-Neustart sichtbar (`docker restart aistudio-test` bei Backend-only, `--force-recreate` bei Compose-Aenderungen, Rebuild bei Frontend-Aenderungen).

## Betrieb

- Health: `/api/health` (Provider + Modell-Routing sichtbar).
- Deployment-Status: `docker ps --format ...` muss `(healthy)` zeigen.
- Image: `juliandodenhoff/aistudio-test:latest`, Rebuild mit `--no-cache` bei Frontend- oder Dependency-Aenderungen.
