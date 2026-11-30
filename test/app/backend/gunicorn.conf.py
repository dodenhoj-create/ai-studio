# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

# Sprint 3 (v005 §4.2.2): Backend-Härtung — Gunicorn Process Manager.
#
# "FastAPI niemals als einzelnen Uvicorn-Prozess" (konzept_julyve_005 Rev 2,
# §4.2.2): Gunicorn verwaltet W `UvicornWorker`-Prozesse (uvloop + httptools
# kommen aus uvicorn[standard]). Worker-Formel: W = 2 × vCPU + 1 — hier ENV-
# steuerbar, weil die Formel auf der *host* vCPU-Zahl basierend gilt (Windows-
# Host 8945HS: 8C/16T → 17). Im Container zählt die CPU-Quota, nicht der Host:
# docker-compose setzt KI_GUNICORN_WORKERS passend zur Container-Quota, damit
# die arq-Worker-Tasks (Lifespan, im Pod 1 in-process) nicht verhungern.
#
# Hot-Reload (uvicorn --reload) bleibt Dev-Pfad: start_docker.sh nutzt
# Gunicorn nur, wenn KI_GUNICORN_WORKERS gesetzt ist.
import os

bind = "0.0.0.0:80"

worker_class = "uvicorn.workers.UvicornWorker"

# Worker-Formel (§4.2.2): W = 2 × vCPU + 1 — via ENV steuerbar. Default im
# Test-Container: 2 (8 vCPU-Quota); bei vollen 4-8 Pods sind es 2×vCPU+1.
workers = int(os.environ.get("KI_GUNICORN_WORKERS", "2"))

# LLM-Calls laufen bis 300s (KI_LLM_TIMEOUT) — Worker-Kill deutlich danach.
timeout = int(os.environ.get("KI_GUNICORN_TIMEOUT", "310"))

# Graceful Shutdown: aktive Requests drainen, dann SIGKILL.
graceful_timeout = 30

# Keep-Alive: Cloudflare-Tunnel beendet Idle-Verbindungen selbst.
keepalive = 5

# Logs nach stdout (docker logs freundlich).
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("KI_LOG_LEVEL", "info").lower()

# Kein preload: Lifespan (PG-Pool, arq-Worker) startet pro Fork sauber.
preload_app = False

# Worker-Recycling (Memory-Leak-Schutz bei langlaufenden httpx-Clients).
max_requests = int(os.environ.get("KI_GUNICORN_MAX_REQUESTS", "10000"))
max_requests_jitter = 500
