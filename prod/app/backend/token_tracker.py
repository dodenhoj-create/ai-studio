# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Token-Tracking für LLM-Nutzung (OpenRouter = kostenpflichtig).

ollama-cloud: 0 Kosten (max. Marge)
OpenRouter: Kosten pro Token werden gegen User-Budget gerechnet.

Speicherung:
- In-Memory: schneller Zugriff während Laufzeit
- JSON-Datei (data/usage.json): Persistenz über Restarts
"""
import json
import asyncio
import logging
import time
from pathlib import Path
from typing import Any

from .config import DATA_DIR

logger = logging.getLogger(__name__)

USAGE_FILE = DATA_DIR / "usage.json"

# In-Memory-Store: user_id → Stats
_usage_store: dict[str, dict[str, Any]] = {}


def _lade_usage() -> dict[str, dict[str, Any]]:
    """Usage-Daten aus JSON-Datei laden (einmalig)."""
    global _usage_store
    if _usage_store:
        return _usage_store
    if USAGE_FILE.is_file():
        try:
            daten = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
            _usage_store = daten.get("usage", {})
        except (json.JSONDecodeError, KeyError):
            _usage_store = {}
    return _usage_store


def _speichere_usage() -> None:
    """Usage-Daten in JSON-Datei persistieren."""
    USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
    USAGE_FILE.write_text(
        json.dumps({"usage": _usage_store, "updated": time.strftime("%Y-%m-%dT%H:%M:%S")},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")


def track_usage(user_id: str, usage_data: dict, model: str) -> dict:
    """Token-Verbrauch eines LLM-Calls tracken.

    Args:
        user_id: ID des Users (aus JWT)
        usage_data: OpenRouter-Response-Usage (prompt_tokens, completion_tokens, total_tokens)
        model: Verwendetes Modell (für Logging)

    Returns:
        Aktualisierte User-Stats
    """
    if user_id not in _usage_store:
        _usage_store[user_id] = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
            "calls": 0,
            "models": {},
        }

    stats = _usage_store[user_id]
    prompt = usage_data.get("prompt_tokens", 0)
    completion = usage_data.get("completion_tokens", 0)
    total = usage_data.get("total_tokens", prompt + completion)

    stats["prompt_tokens"] += prompt
    stats["completion_tokens"] += completion
    stats["total_tokens"] += total
    stats["calls"] += 1

    # Multi-Tenant Phase 3 (Task 3.2): Usage-Chart-Grundlage — Token-Verbrauch
    # pro Tag (UTC-Datum als Key). Kein retroaktiver Trend möglich: Tages-
    # Buckets entstehen erst AB DEPLOY dieses Codes; bestehende Kumulativwerte
    # bleiben unverändert zurücklieferbar (get_usage_daily liefert leere
    # Verlaufs-Serie bis genügend Tage getrackt wurden).
    tag = time.strftime("%Y-%m-%d", time.gmtime())
    daily = stats.setdefault("daily", {})
    tageswert = daily.setdefault(tag, {"total_tokens": 0, "calls": 0})
    tageswert["total_tokens"] += total
    tageswert["calls"] += 1

    # Modell-Statistik
    if model not in stats["models"]:
        stats["models"][model] = {"calls": 0, "total_tokens": 0}
    stats["models"][model]["calls"] += 1
    stats["models"][model]["total_tokens"] += total

    # Kosten schätzen (OpenRouter-Preise variieren, grober Richtwert)
    # Für MVP: $0.50 pro 1M Tokens (durchschnittlich)
    cost = total * 0.0000005
    stats["cost_usd"] += cost

    _speichere_usage()
    logger.info("Usage getrackt: user=%s model=%s tokens=%d cost=$%.4f",
                user_id, model, total, cost)
    return stats


def get_usage_daily(user_id: str, tage: int = 14) -> list[dict]:
    """Token-Verbrauch pro Tag (UTC) für das Usage-Chart (Task 3.2).

    Liefert die letzten `tage` Tage als geschlossene Serie [{tag,
    total_tokens, calls}], inkl. Tagen ohne Verbrauch (0). Nur getrackte
    Zeiträume liefern Werte — vor dem Deploy dieses Codes gibt es keine
    Tagesdaten (ehrliche 0-Serie statt erfundener Historie).

    Args:
        user_id: User-ID
        tage: Zeitraster (Default 14, max. 90 — Chart-Windows)

    Returns:
        [{tag: 'YYYY-MM-DD', total_tokens: int, calls: int}] aufsteigend.
    """
    _lade_usage()
    window = max(1, min(90, int(tage)))
    stats = _usage_store.get(user_id, {})
    daily = stats.get("daily", {}) if isinstance(stats, dict) else {}
    serienliste = []
    from datetime import datetime, timedelta, timezone
    start = datetime.now(timezone.utc).date() - timedelta(days=window - 1)
    for i in range(window):
        d = start + timedelta(days=i)
        key = d.strftime("%Y-%m-%d")
        eintrag = daily.get(key) or {}
        serienliste.append({
            "tag": key,
            "total_tokens": int(eintrag.get("total_tokens", 0)),
            "calls": int(eintrag.get("calls", 0)),
        })
    return serienliste


def get_usage(user_id: str) -> dict:
    """Aktuelle Usage-Stats eines Users zurückgeben."""
    _lade_usage()
    if user_id not in _usage_store:
        return {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
            "calls": 0,
            "models": {},
        }
    return _usage_store[user_id]


def check_budget(user_id: str, users_file: Path | None = None) -> bool:
    """Prüft ob User noch Credits hat (PG subscription-JSONB / users.json).

    Phase 2.3: Nur noch Advisory-Check — der echte Schutz ist das ATOMARE
    UPDATE in deduct_credits (PG-Spur) bzw. der users.json-Write (JSON-Spur).
    Cache-Leser (auth.lade_users()), da dieser Pfad aus sync-Contexten
    (llm.chat — OpenRouter-Fallback) aufgerufen wird.

    Returns: True wenn Credits > 0 oder keine Subscription vorhanden (Dev-Modus).
    """
    from . import auth
    if auth._pg_aktiv():
        treffer = [u for u in auth.lade_users() if u.get("id") == user_id]
        user = treffer[0] if treffer else None
    else:
        user = next((u for u in auth._lade_users() if u.get("id") == user_id),
                    None)
    if not user:
        return True  # Dev-Modus: kein User = kein Limit

    sub = user.get("subscription")
    if not sub:
        return True  # Kein Abo = kein Limit (Bestands-User)

    return sub.get("credits_remaining", 0) > 0


def deduct_credits(user_id: str, amount: float = 1.0) -> bool:
    """Credits vom User-Konto abbuchen (PG JSONB-atomic / users.json).

    Args:
        user_id: ID des Users
        amount: Anzahl Credits (1 Credit ≈ 1 LLM-Call, kann später Token-basiert werden)

    Returns: True wenn erfolgreich abgebucht, False wenn nicht genug Credits.

    PG-Spur: atomisches jsonb-UPDATE (guard im WHERE: genug Credits da) über
    eine Einmal-Connection im Mini-Loop — dieser Pfad rennt aus sync-
    Kontexten (FastAPI sync-Endpoints → Threadpool) und darf den
    FastAPI-Loop-gebundenen Pool nicht berühren.
    """
    from . import auth
    if auth._pg_aktiv():
        try:
            rest = asyncio.run(_pg_credits_abbuchen(user_id, amount))
        except Exception as e:  # noqa: BLE001 — DB-Fail: nicht abbuchen
            logger.warning("Credits-Abbuchung (PG) fehlgeschlagen: %s", e)
            return False
        if rest is None:
            logger.warning("Nicht genug Credits (PG-atomar): user=%s benötigt=%.1f",
                           user_id, amount)
            return False
        logger.info("Credits abgebucht (PG): user=%s amount=%.1f remaining=%.1f",
                    user_id, amount, float(rest))
        return True
    users = auth._lade_users()
    for u in users:
        if u["id"] == user_id:
            sub = u.get("subscription")
            if not sub:
                return True  # Kein Abo = kein Limit
            if sub.get("credits_remaining", 0) >= amount:
                sub["credits_remaining"] -= amount
                auth._schreibe_users(users)
                logger.info("Credits abgebucht: user=%s amount=%.1f remaining=%.1f",
                            user_id, amount, sub["credits_remaining"])
                return True
            else:
                logger.warning("Nicht genug Credits: user=%s remaining=%.1f benötigt=%.1f",
                               user_id, sub.get("credits_remaining", 0), amount)
                return False
    return False


async def _pg_credits_abbuchen(user_id: str, amount: float) -> float | None:
    """Atomare Credits-Abbuchung (PG). Rest-Credits or None (nicht genug).

    Single-Connection (wie auth._pg_lade_users_solo): der App-Pool läuft im
    FastAPI-Loop, dieser Call kommt aus einem dedizierten Mini-Loop.
    """
    from . import auth, config, database

    _T_USERS = auth._T_USERS
    import asyncpg
    con = await asyncpg.connect(database._dsn())
    try:
        if config.PG_SCHEMA:
            await con.execute(f'SET search_path TO "{config.PG_SCHEMA}", public')
        row = await con.fetchrow(
            f"""
            UPDATE {_T_USERS}
            SET subscription = jsonb_set(
                subscription, '{credits_remaining}',
                to_jsonb((subscription->>'credits_remaining')::numeric
                         - $2::numeric))
            WHERE id = $1
              AND subscription IS NOT NULL
              AND COALESCE(subscription->>'credits_remaining','0')::numeric
                    >= $2::numeric
            RETURNING (subscription->>'credits_remaining')::numeric AS rest
            """, user_id, float(amount))
        return None if row is None else float(row["rest"])
    finally:
        await con.close()
