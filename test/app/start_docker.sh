#!/bin/sh
# Docker Start-Skript: FastAPI Backend serves frontend dist + API
# Port 80 (für Cloudflare Tunnel)
cd /app

# Beispiel-Projekt anlegen falls data/ leer
if [ ! -d "data/objekte" ] || [ -z "$(ls -A data/objekte 2>/dev/null)" ]; then
    echo "[i] Lege Beispiel-Projekt an..."
    python -m backend.beispiel_kredit 2>/dev/null || echo "[!] Beispiel-Anlage übersprungen"
fi

# Phase 3.1: arq-Worker laeuft IN-PROCESS im FastAPI-Lifespan
# (siehe _worker_loop in backend/main.py) - kein separater Prozess noetig.
#
# Sprint 3 (v005 §4.2.2): Produktion = Gunicorn + UvicornWorker (uvloop +
# httptools). Die Worker-Formel W = 2 × vCPU + 1 gilt pro Pod bei dedizierten
# Web-Pods; im Einzel-Container folgt die Worker-Zahl der CPU-Quota via
# KI_GUNICORN_WORKERS (docker-compose setzt sie). Hot-Reload (uvicorn
# --reload) bleibt Dev-Fallback ohne KI_GUNICORN_WORKERS.
if [ -n "$KI_GUNICORN_WORKERS" ]; then
    echo "[i] Starte KI-Entwicklung via Gunicorn ($KI_GUNICORN_WORKERS UvicornWorker, uvloop+httptools, arq in-process)..."
    exec gunicorn backend.main:app -c backend/gunicorn.conf.py
fi

echo "[i] Starte KI-Entwicklung auf Port 80 (hot-reload, arq in-process)..."
# Phase 3.3: reload-dir NUR auf backend — ohne Fix wacht WatchFiles auf ALLE
# Dateien unterm Arbeitsverzeichnis auf, inkl. /app/data (Import/CodeGen-Schreib-
# vorgaenge!): jeder Lauf triggerte einen Reload, der die arq-Worker-Loops
# killte (laufen per Lifespan im selben Prozess) -> stale laufend-Jobs.
exec uvicorn backend.main:app --host 0.0.0.0 --port 80 --reload-dir /app/backend
