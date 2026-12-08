# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM Health-Status (GET /api/eam/health).

Prueft alle Applications eines Workspaces auf Erreichbarkeit:
- properties.health_check_url = 'http(s)://...'  → HTTP-Check (httpx, async):
  2xx/3xx → healthy, 4xx → degraded, 5xx/Timeout/Verbindungsfehler → down.
- properties.health_check_url = 'tcp://host:port' oder 'host:port' → TCP-Check
  (asyncio.open_connection): Erfolg → healthy, sonst down.
- Keine health_check_url in properties → status 'unknown'
  (Frontend: neutraler/grauer Rahmen, keine Markierung).

Parallele Checks: asyncio.gather (alle Apps gleichzeitig), 3 s Timeout je App.
Cache: 30 s in Redis (Key `eam:health:{workspace_id}`, Cache-Instanz A via
KI_CACHE_REDIS_URL — eam_cache._client()). Der 60s-Frontend-Poll und mehrere
gleichzeitige Nutzer treffen die Ziel-Services dadurch selten gleichzeitig.

Rueckgabe: {app_id: {status, latency_ms, last_check}} — app_id ist die UUID
des EAM-Nodes (architecture_nodes.id), status ∈ healthy|degraded|down|unknown.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time as _time
import uuid as uuid_mod
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database, eam_cache
from ..auth_middleware import get_current_user
from .eam import _eam_conn

router = APIRouter(prefix="/api/eam", tags=["eam"])
log = logging.getLogger(__name__)

# 3 s Timeout je App (Anforderung); per ENV ueberschreibbar für Langsam-Umgebungen.
CHECK_TIMEOUT_S = float(os.environ.get("KI_EAM_HEALTH_TIMEOUT", "3"))
HEALTH_TTL_S = int(os.environ.get("KI_EAM_HEALTH_TTL", "30"))
_KEY = "eam:health:{workspace_id}"

# verify=False bewusst: interne Dienste (IDM, generierte Projekte) nutzen
# Self-Signed-Certs — ein Health-Check soll nicht am TLS-Bundle scheitern.
_HTTP_CLIENT_KWARGS = dict(
    timeout=httpx.Timeout(CHECK_TIMEOUT_S),
    follow_redirects=True,
    verify=False,
    trust_env=False,
)


def _jetzt_iso() -> str:
    """ISO-Timestamp (UTC) fuer last_check."""
    return datetime.now(timezone.utc).isoformat()


def _eintrag(status: str, latency_ms: int) -> dict:
    """Ein Rueckgabe-Eintrag: {status, latency_ms, last_check}."""
    return {"status": status, "latency_ms": latency_ms, "last_check": _jetzt_iso()}


async def _pruefe_http(url: str) -> dict:
    """HTTP-Check: GET health_check_url.

    2xx/3xx (nach Redirects) → healthy, 4xx → degraded,
    5xx, Timeout oder Verbindungsfehler → down.
    """
    start = _time.monotonic()
    try:
        async with httpx.AsyncClient(**_HTTP_CLIENT_KWARGS) as client:
            antwort = await client.get(url)
        ms = round((_time.monotonic() - start) * 1000)
        if antwort.status_code < 400:
            return _eintrag("healthy", ms)
        if antwort.status_code < 500:
            return _eintrag("degraded", ms)
        return _eintrag("down", ms)
    except Exception as e:  # noqa: BLE001 — jede Check-Störung ist 'down'
        ms = round((_time.monotonic() - start) * 1000)
        log.debug("Health HTTP-Check fehlgeschlagen url=%s (%s): %s",
                  url, type(e).__name__, e)
        return _eintrag("down", ms)


async def _pruefe_tcp(host: str, port: int) -> dict:
    """TCP-Check: Connect host:port — Erfolg → healthy, sonst down."""
    start = _time.monotonic()
    writer = None
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=CHECK_TIMEOUT_S)
        ms = round((_time.monotonic() - start) * 1000)
        return _eintrag("healthy", ms)
    except Exception as e:  # noqa: BLE001 — Timeout/Refused/DNS = 'down'
        ms = round((_time.monotonic() - start) * 1000)
        log.debug("Health TCP-Check fehlgeschlagen %s:%s (%s): %s",
                  host, port, type(e).__name__, e)
        return _eintrag("down", ms)
    finally:
        if writer is not None:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass


def _zerlege_check_url(wert: str) -> tuple[str, Optional[str], Optional[int]]:
    """health_check_url → (art, host, port): 'http' | 'tcp' | 'unbekannt'.

    Erkennt 'http(s)://...' (HTTP-Check), 'tcp://host:port' und bare
    'host:port' ohne Scheme (TCP-Check). Alles andere → 'unbekannt'.
    """
    wert = wert.strip()
    if "://" not in wert:
        host, _, port = wert.partition(":")
        if host and port.isdigit() and 0 < int(port) < 65536:
            return ("tcp", host, int(port))
        return ("unbekannt", None, None)
    parsed = urlparse(wert)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return ("http", None, None)
    if parsed.scheme == "tcp" and parsed.hostname and parsed.port:
        return ("tcp", parsed.hostname, parsed.port)
    return ("unbekannt", None, None)


@router.get("/health")
async def get_eam_health(
    workspace_id: str = Query(..., description="Workspace-ID (UUID)"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Health-Status aller Applications des Workspaces.

    Properties je Application: `health_check_url` (http(s):// oder tcp://host:port).
    Apps ohne URL → status 'unknown'. Ergebnisse 30 s in Redis gecacht
    (Key `eam:health:{workspace_id}`).
    """
    try:
        uuid_mod.UUID(workspace_id)
    except ValueError as exc:
        raise HTTPException(400, f"Ungültige workspace_id: {workspace_id}") from exc

    # ---- 1) Cache-Hit (30 s): keine DB-/Netz-Zugriffe. -----------------------
    cache = eam_cache._client()
    key = _KEY.format(workspace_id=workspace_id)
    if cache is not None:
        try:
            blob = cache.get(key)
            if blob:
                return json.loads(blob)
        except Exception as e:  # noqa: BLE001 — Cache-Fail = frisch pruefen
            log.debug("Health-Cache-Read-Fehler (%s): %s", key, e)

    # ---- 2) Applications + health_check_url (RLS-Kontext, Workspace-Schema). -
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "PostgreSQL nicht konfiguriert")
    async with _eam_conn(workspace_id, user) as conn:
        rows = await conn.fetch(
            """
            SELECT id, properties->>'health_check_url' AS health_check_url
              FROM architecture_nodes
             WHERE workspace_id = $1 AND deleted_at IS NULL
               AND node_type = 'Application'
            """,
            workspace_id,
        )

    # ---- 3) Parallele Checks — gather haelt die Eingabereihenfolge. ---------
    async def _pruefe(app_id: str, ziel: Optional[str]) -> tuple[str, dict]:
        if not ziel or not str(ziel).strip():
            return app_id, _eintrag("unknown", 0)
        art, host, port = _zerlege_check_url(ziel)
        if art == "http":
            return app_id, await _pruefe_http(ziel)
        if art == "tcp" and host and port:
            return app_id, await _pruefe_tcp(host, port)
        log.warning("Ungültige health_check_url (ws=%s app=%s): %r",
                    workspace_id, app_id, ziel)
        return app_id, _eintrag("unknown", 0)

    paarungen = await asyncio.gather(
        *(_pruefe(str(row["id"]), row["health_check_url"]) for row in rows))
    ergebnis: dict[str, dict] = {app_id: eintrag for app_id, eintrag in paarungen}

    # ---- 4) 30 s cachen — Write-Fehler brechen den Endpoint nicht. ----------
    if cache is not None:
        try:
            cache.setex(key, HEALTH_TTL_S, json.dumps(ergebnis))
        except Exception as e:  # noqa: BLE001
            log.debug("Health-Cache-Write-Fehler (%s): %s", key, e)
    return ergebnis
