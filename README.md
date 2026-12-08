# Julyve AI Studio

**Enterprise AI Software Factory — KI-gestützte Software-Entwicklung vom Konzept bis zum Deployment.**

Julyve AI Studio (abgeleitet von LeanIX + AI-Entwicklung) verbindet
Enterprise Architecture Management (EAM) mit KI-generierter
Anwendungsentwicklung: Ideen, Architektur, Code-Generierung, Compliance und
Deployment laufen über eine Plattform — drei Ebenen in einem PostgreSQL-Graphen:

- **Ebene 0 — Infrastructure:** RunEnvironment + DeploymentInstance (wo läuft es, was läuft konkret)
- **Ebene 1 — EAM Inventory:** 12 LeanIX-paritätische Typen (Application, Interface, DataObject, etc.)
- **Ebene 2 — AI-Architektur:** 10 TOGAF-Typen (idee → konzept → code → test)

## Features

- **v009 Pipeline** — zentrale Codegen-Pipeline: agentenbasierte, reproduzierbarte Artefakte vom Konzept bis zum Deployment
- **EAM Inventory** — Application-, Interface- und Datenmodell mit Search, Canvas und Diagram View
- **Compliance Dashboard** — Standards, Kontrollen und Berichte an einem Ort
- **IPD-Projektdemand-Workflow** — Ideen, Projekte und Demand entlang eines Kanban-Workflows
- **A2A Agent Mesh** — Agent-to-Agent-Mesh (A2A-Protokoll, Hermes-Sidecar-Integration)
- **Secure by Design** — PII-Verschlüsselung, DSGVO-Pseudonymisierung, RLS, Audit-Log, Zero-Trust MCP-Gate
- **Julyve IDM** — Zentraler OIDC Provider mit SSO, JML (Joiner-Mover-Leaver), RBAC, Token-Revocation

## Quick Start (Self-Hosting)

### Voraussetzungen

- **Docker** + **Docker Compose** installiert
- **LLM-API-Key** (entweder OpenAI, Anthropic, oder lokales Ollama)
  - Kostenlos: [Ollama installieren](https://ollama.com) → `ollama pull llama3.1`
  - Kostenpflichtig: OpenAI/Anthropic API-Key

### Schritt-für-Schritt

```bash
# 1. Repo klonen
git clone https://github.com/dodenhoj-create/ai-studio.git
cd ai-studio

# 2. Konfiguration aus Beispielen erstellen
cp .env.example .env
cp llm_config.yaml.example llm_config.yaml

# 3. .env anpassen — mindestens LLM-API-Key eintragen
#    (DB-Passwort und JWT-Secret sind als Demo-Werte vorausgefüllt)
nano .env

# 4. llm_config.yaml anpassen — deinen LLM-Provider eintragen
nano llm_config.yaml

# 5. Container starten
docker compose -f docker-compose.yml.example up -d

# 6. App öffnen
#    http://localhost:8080
```

### Was passiert beim ersten Start?

| Service | Image | Was er macht |
|---|---|---|
| `aistudio` | Build from `test/app/` | Backend (FastAPI) + Frontend (React) auf Port 8080 |
| `sidecar` | `nousresearch/hermes-agent:latest` | A2A-Mesh + Chat-Tools (web_search, git, terminal) auf Port 9903 |
| `postgres` | `postgres:16-alpine` | Datenbank (EAM, Kanban, Compliance, Users) auf Port 5432 |
| `redis-cache` | `redis:7-alpine` | LRU Cache |
| `redis-queue` | `redis:7-alpine` | Job Queues |

Alle 5 Container starten automatisch. Die DB ist mit Demo-Werten
(`julyve` / `***REDACTED-db_password_1***`) vorkonfiguriert und startet sofort.
Der Sidecar nutzt standardmäßig lokales Ollama — für OpenAI/Anthropic
den Key in `.env` unter `SIDECAR_LLM_KEY` eintragen.

### Sidecar (Hermes Agent) — vorkonfiguriert dabei

Der Sidecar ist ein [Hermes Agent](https://hermes-agent.nousresearch.com/docs)
Container und ist bereits in `docker-compose.yml.example` aktiv konfiguriert.
Er gibt dem AI Studio:
- **A2A Agent Mesh** — Agent-to-Agent Kommunikation
- **Chat-Tool-Ausführung** — web_search, git, terminal, browser
- **LLM-Proxying** — zentrale LLM-Routings

Der Sidecar braucht seinen eigenen LLM-API-Key (`SIDECAR_LLM_KEY` in `.env`).
Standard: Ollama (lokal, kostenlos). Alternativ OpenAI/Anthropic.

### Optional: gBrain Knowledge Store

gBrain (Postgres + pgvector) gibt dem Chat ein "gbrain"-Tool für
Knowledge-Store-Suche. Teilt sich die PostgreSQL-Instanz.
Ohne gBrain: Chat funktioniert normal, nur ohne Knowledge-Suche.
Aktivierung: gbrain-Block in `docker-compose.yml.example` einkommentieren.

### Für Entwickler (Test-Container)

```bash
cd test
docker compose up -d
# App: http://localhost:8081
```

| Container | Umgebung | Port |
|---|---|---|
| `aistudio` | Self-Hosting | :8080 |
| `aistudio-test` | Entwicklung | :8081 |
| `aistudio-prod` | Produktion (Julyve) | :8080 |
| `postgres` | Datenbank | :5432 |
| `redis-cache` / `redis-queue` | Cache/Queue | :6379 |
| `sidecar` (optional) | Hermes Agent | :9903 |

## Ordnerstruktur

| Pfad | Inhalt |
|---|---|
| `test/` | Test-Deployment (aistudio-test Container, Port 8081) |
| `prod/` | Produktions-Deployment (aistudio-prod Container, Port 8080) |
| `konzept/` | Konzept-Dokumente (v006 archiviert, v007/v009 aktuell) |
| `dev/` | Lokale Entwicklung (geplant) |

Konzept-Dokumente: `konzept/v006/` und `konzept/v007/` (archiviert),
`konzept/v009/` (aktuell, inkl. SSO-Broker, Secure by Design, IPD-Projektdemand).

## Strategieprinzipien

1. **Kanban First** — Jede Mutation (Graph, Code, Deployment, Review) als Kanban-Auftrag
2. **Rust First** — Performance-kritische Pfade in PyO3 (julyve_graph, julyve_mcp, julyve_pii, julyve_ltree), Business-Logik in Python

## Deployment (Test → Prod)

Das Deploy folgt dem **Fail-Fast-Prinzip**: alle environment-spezifischen Werte
(URLs, Ports, Keys) sind Pflicht-Env-Vars ohne Default. Fehlt eine Var →
Container startet nicht (kein stiller Fehlbetrieb mit Test-URLs).

### .env-Dateien

```
AI-Studio/
  .env.test    ← Test-Env (ollama-cloud, idm-test.julyve.de, port 8090)
  .env.prod    ← Prod-Env (Mistral EU, idm.julyve.de, port 8091)
  deploy-prod.sh ← Automatisierter Deploy mit Rollback + Smoke Test
```

### Deploy-Script

```bash
bash deploy-prod.sh
```

Das Script: Pre-Flight Env-Check → Code-Sync test→prod → Build → Health Check →
OIDC Redirect Verify → Auto-Rollback bei Fail.

### SSO / OIDC

Julyve AI Studio nutzt **Julyve IDM** als zentralen OIDC-Provider.
SSO funktioniert über BFF-Pattern (Redis-Sessions, keine rohen JWT in Cookies):

- **Website** (julyve.de) → OIDC Login → BFF-Session → SSO zu AI Studio & Wiki
- **AI Studio** (aistudio.julyve.de) → Silent Auth via IDM Master-Session
- **Wiki** (wiki.julyve.de) → OIDC Client, Silent Auth

Detaillierte Konfiguration: siehe Skill `julyve-idm-sso`.

## Technologien

- **Backend:** Python, FastAPI, asyncpg, PostgreSQL, Redis
- **Frontend:** React, TypeScript, React Flow, AntV G6, AG Grid, Apache ECharts
- **LLM:** zentrales LLM-Routing über `llm_config.yaml` (Prod: Mistral EU, DSGVO-konform)
- **Deployment:** Docker / Docker Compose

## Lizenz / License

Julyve AI Studio ist unter der **Julyve AI Studio License (JASL) v1.0**
lizenziert — vollständiger Text: [LICENSE](LICENSE).

> Julyve AI Studio ist kostenlos fuer Privatpersonen, Bildung und gemeinnützige Organisationen.
> Fuer kommerzielle Nutzung betragen die Lizenzkosten 0,5% Ihres jaehrlichen IT-Budgets.
> Wir vertrauen auf Ehrlichkeit. Kontakt: info@julyve.de

| Nutzung | Preis |
|---|---|
| Privat, Bildung, gemeinnützig, Open-Source | 0 EUR |
| Kommerziell | 0,5 % des jährlichen IT OpEx (Min. 500 EUR, Max. 50.000 EUR pro Jahr) |

Es gibt keine technische Lizenzprüfung — kein Lizenzschlüssel, kein
Call-Home. Die Software ist quellenoffen; der Quellcode ist öffentlich auf
GitHub verfügbar. Beitragsregeln: [CONTRIBUTING.md](CONTRIBUTING.md).

## Kontakt

- E-Mail: **info@julyve.de**
- Web: **https://julyve.de**
- Bugs & Feature-Wünsche: GitHub Issues (Vorlagen in `.github/`)
