# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EAM Cache-Layer (Sprint 3.3, v005 §4.2.5).

Zwei getrennte Redis-Instanzen (Generation-Counter-Trick, O(1)-Invalidierung):
- CACHE (Instanz A, `allkeys-lru`): Sub-5ms Graph-/Facet-/Dashboard-Cache.
- QUEUE (Instanz B, `noeviction` + AOF): arq-Jobs, Rate-Limiter, Pub/Sub —
  bestehende queue.py nutzt sie unverändert via REDIS_URL.

Invalidierung: `INCR ws:{workspace_id}:rev` (~0,1 ms, §4.2.5).
Cache-Keys: `cache:ws:{ws}:r{rev}:{name}:{hash}` — nach dem INCR greifen
alle Lesezugriffe sofort auf die neue Generation, alte Keys verdrängt
allkeys-lru automatisch (Feature, nicht Bug).

Schnittstelle:
- `cached_json(workspace_id, name, key_suffix, producer)` → JSON-Dict/Liste
- `invalidate_workspace(workspace_id)` → nach jedem EAM-Schreibzugriff
- `revision(workspace_id)` → aktuelle Generation (für Diagnostik)
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time

log = logging.getLogger(__name__)

# ENV: KI_CACHE_REDIS_URL (Instanz A). Ohne ENV: kein Cache (Direktpfad).
CACHE_URL = os.environ.get("KI_CACHE_REDIS_URL", os.environ.get("REDIS_URL", "")).strip()
TTL_STD = int(os.environ.get("KI_CACHE_TTL", "60"))          # Facetten/Dashboards
TTL_LANG = int(os.environ.get("KI_CACHE_TTL_LANG", "300"))   # Graph/Inventory
KEY_PREFIX = "cache:ws"


def _client():
    """redis-Client für Instanz A (lazy, None ohne URL)."""
    if not CACHE_URL:
        return None
    global _R
    if _R is None:
        try:
            import redis as redis_lib
            _R = redis_lib.Redis.from_url(
                CACHE_URL, decode_responses=True,
                socket_connect_timeout=2, socket_timeout=2)
            _R.ping()
        except Exception as e:  # noqa: BLE001 — Cache-Fail = Direktpfad
            log.warning("Cache-Redis nicht erreichbar (%s) — Direktpfad", e)
            _R = None
    return _R


_R = None


def revision(workspace_id: str) -> int:
    """Aktuelle Workspace-Generation (0 ohne Redis/cache)."""
    r = _client()
    if r is None or not workspace_id:
        return 0
    try:
        return int(r.get(f"ws:{workspace_id}:rev") or 0)
    except Exception:  # noqa: BLE001
        return 0


def invalidate_workspace(workspace_id: str) -> int:
    """Nach jedem EAM-Schreibzugriff: Generation erhöhen (O(1), §4.2.5)."""
    r = _client()
    if r is None or not workspace_id:
        return 0
    try:
        return int(r.incr(f"ws:{workspace_id}:rev"))
    except Exception as e:  # noqa: BLE001 — Invalidierung darf nie bremsen
        log.warning("Cache-INCR fehlgeschlagen (%s): %s", workspace_id, e)
        return 0


def _key(workspace_id: str, name: str, suffix: str) -> str:
    rev = revision(workspace_id)
    h = hashlib.sha1(suffix.encode("utf-8")).hexdigest()[:12]
    return f"{KEY_PREFIX}:{workspace_id}:r{rev}:{name}:{h}"


def cached_json(workspace_id: str, name: str, suffix: str, producer,
                ttl: int | None = None, hit_stat: dict | None = None) -> object:
    """Cache-Aside: producer() nur bei Miss. JSON-artige Werte (dict/liste).

    Kein Cache aktiv oder Redis-Fehler → transparenter Direktpfad.
    `hit_stat`: optionaler Dict, in den hit/miss gezählt wird (Diagnostik).
    """
    r = _client()
    if r is None or not workspace_id:
        if hit_stat is not None:
            hit_stat["disabled"] = hit_stat.get("disabled", 0) + 1
        return producer()
    key = _key(workspace_id, name, suffix)
    try:
        blob = r.get(key)
        if blob is not None:
            if hit_stat is not None:
                hit_stat["hit"] = hit_stat.get("hit", 0) + 1
            return json.loads(blob)
    except Exception as e:  # noqa: BLE001
        log.debug("Cache-Read-Fehler (%s): %s", key, e)
    if hit_stat is not None:
        hit_stat["miss"] = hit_stat.get("miss", 0) + 1
    wert = producer()
    try:
        r.setex(key, ttl or TTL_STD, json.dumps(wert, default=str))
    except Exception as e:  # noqa: BLE001
        log.debug("Cache-Write-Fehler (%s): %s", key, e)
    return wert


async def cached_json_async(workspace_id: str, name: str, suffix: str,
                            producer_async, ttl: int | None = None,
                            hit_stat: dict | None = None) -> object:
    """Cache-Aside für async-Producer (FastAPI-Endpoints): Redis-IO ist sync
    (redis-py), der Producer asynchron (asyncpg). Hit → kein Producer-Call.  """
    r = _client()
    if r is None or not workspace_id:
        if hit_stat is not None:
            hit_stat["disabled"] = hit_stat.get("disabled", 0) + 1
        return await producer_async()
    key = _key(workspace_id, name, suffix)
    try:
        blob = r.get(key)
        if blob is not None:
            if hit_stat is not None:
                hit_stat["hit"] = hit_stat.get("hit", 0) + 1
            return json.loads(blob)
    except Exception as e:  # noqa: BLE001
        log.debug("Cache-Read-Fehler (%s): %s", key, e)
    if hit_stat is not None:
        hit_stat["miss"] = hit_stat.get("miss", 0) + 1
    wert = await producer_async()
    try:
        r.setex(key, ttl or TTL_STD, json.dumps(wert, default=str))
    except Exception as e:  # noqa: BLE001
        log.debug("Cache-Write-Fehler (%s): %s", key, e)
    return wert


def cache_status() -> dict:
    """Diagnostik: URL gesetzt? Redis erreichbar? Policies beider Instanzen."""
    out: dict = {
        "cache_url_konfiguriert": bool(CACHE_URL),
        "hit_stats": dict(_STATS),
        "generation_trick": "INCR ws:{id}:rev → Key-Wechsel (O(1))",
    }
    r = _client()
    if r is not None:
        try:
            out["cache_redis"] = {
                "policy": r.config_get("maxmemory-policy").get(
                    "maxmemory-policy"),
                "maxmemory": r.config_get("maxmemory").get("maxmemory"),
                "keys_a": r.dbsize(),
            }
        except Exception as e:  # noqa: BLE001
            out["cache_redis"] = {"fehler": str(e)}
    return out


_STATS: dict[str, int] = {"hit": 0, "miss": 0, "disabled": 0}
