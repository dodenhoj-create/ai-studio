# Multi-Stage Build für KI-Entwicklung (Frontend + Backend in einem Image)
# Context: ./app  (docker-compose context)

# Stage 1: Frontend Build
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Backend + Serving
FROM python:3.11-slim
WORKDIR /app

# System-Dependencies
# mdbtools: §18.10 Schema-Extraktion aus .accdb/.mdb lokal im Container
# (mdb-tables/mdb-schema/mdb-export) — ohne LLM-Call.
# gcc + libc6-dev: pqc-py (Rust/maturin, konzept/v009/15 PQC) baut beim
# pip-Install ein Cdylib — ohne cc-Linker bricht der Requirements-Schritt.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    mdbtools \
    gcc \
    libc6-dev && \
    rm -rf /var/lib/apt/lists/*

# Dependencies — Sprint 3: gunicorn ergänzt (Process-Manager, §4.2.2).
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Backend-Code
COPY backend/ ./backend/

# Native Graph-Engine (Rust/PyO3 Wheel, task t_fb6bb9f2) — optional:
# fehlt das Wheel (dev-Build ohne rust-graph-engine/wheels), startet das
# Backend mit Python-BFS-Fallback weiter.
# Rust-Wheels (PyO3, abi3): Graph-Engine + MCP-Server-Core + PII-Tokenizer.
# Bauen: rust-graph-engine/build-wheel.sh bzw. rust-mcp-server/build-wheel.sh
# bzw. rust-pii-scrubber/build-wheel.sh. Fehlt ein Wheel (dev-Build ohne
# wheels-Verzeichnis), startet das Backend trotzdem — Dispatcher fällt auf
# die Python-Referenz-Engine zurück.
RUN pip install --no-cache-dir backend/wheels/julyve_graph-*.whl 2>/dev/null || true

# Native MCP-Server-Core (Rust/PyO3 Wheel, task t_1f7b0875, Argon-Fix #7) —
# optional: fehlt das Wheel, nutzt /mcp/v1/http den Python-Dispatcher-Fallback
# (identische Semantik, siehe routers/mcp_streamable.py).
RUN pip install --no-cache-dir backend/wheels/julyve_mcp-*.whl 2>/dev/null || true

# Reversibler PII-Pseudonymisierer (Rust/PyO3 Wheel, task t_b7e7542c,
# Argon-Fix #4) — optional: Fallback ist die Python-Engine pii_tokenizer.py.
RUN pip install --no-cache-dir backend/wheels/julyve_pii-*.whl 2>/dev/null || true

# Native ltree-Engine (Rust/PyO3 Wheel, task t_7327cf07) — Subtree/Ancestors/
# Depth-Sort/LCA. Optional: fehlt das Wheel, läuft der SQL-ltree-Pfad
# (hierarchy_path <@) wie bisher. (Kein || true: ein Fehlschlagen des
# pip-Steps soll den Build brechen, nicht still den SQL-Fallback backen —
# der Fallback greift trotzdem, wenn das Wheel fehlt UND dieser Layer
# entfällt, z.B. altes Image.)
RUN pip install --no-cache-dir backend/wheels/julyve_ltree-*.whl

# Frontend dist (vom Builder) — wird von FastAPI als static files served
COPY --from=frontend-builder /frontend/dist ./frontend/dist

# Frontend-Quellen mit ins Image: Code-Objekte verweisen per data.pfad auf
# 'frontend/src/<datei>' (§18.10) — ohne die Quellen zeigt der Code-Viewer
# im Container "Datei nicht gefunden".
COPY frontend/src ./frontend/src

# Templates (§17): wiederverwendbare Architektur-Pattern als JSON-Dateien.
# Ins Image gebacken — kein Host-Mount mehr nötig.
COPY templates ./templates

# Konzept-Dokument (§18.10): Code-Objekte verweisen per data.pfad darauf.
# Ins Image gebacken — kein Host-Mount mehr nötig.
COPY konzept_ki-entwicklung_001.md ./konzept_ki-entwicklung_001.md

# Templates (§17): wiederverwendbare Architektur-Pattern als JSON-Dateien.
# Ins Image gebacken — kein Host-Mount mehr nötig.
COPY templates ./templates

# Konzept-Dokument (§18.10): Code-Objekte verweisen per data.pfad darauf.
# Ins Image gebacken — kein Host-Mount mehr nötig.
COPY konzept_ki-entwicklung_001.md ./konzept_ki-entwicklung_001.md

# Eigenes Build-File: Code-Objekt 'Dockerfile - Multi-stage Build' (§18.10)
COPY Dockerfile ./Dockerfile

# Docker Start-Skript
COPY start_docker.sh ./start.sh
RUN chmod +x start.sh

# Data-Verzeichnis (wird per Volume gemountet)
RUN mkdir -p /app/data

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -sf http://localhost:80/api/health || exit 1

CMD ["./start.sh"]