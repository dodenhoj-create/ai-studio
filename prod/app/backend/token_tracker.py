# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Token-Metering & Workspace-Credit-Ledger (v010 §06).

Pro-Workspace Credits (NUMERIC(12,4) Euro-Credits):
- credits_monthly_remaining: monatliches Inklusiv-Kontingent (Reset am Billing-Stichtag)
- credits_topup_remaining: zugekauftes Top-Up-Guthaben (12 Monate gültig)

Verbrauchs-Reihenfolge: zuerst monthly, dann topup.
Free-Tier Hard Cap: Kontingent aufgebraucht → 402 Payment Required.

Jede Buchung wird unveränderlich in workspace_credit_ledger protokolliert.
Token→Credit-Kalkulation: Provider-Tokens → Euro-Credits via Julyve-Marge.
"""
import asyncio
import json
import logging
import os
import time
from typing import Any

logger = logging.getLogger(__name__)

# ----------------------------------------------------------- Kalkulation
# v010 §06 Hinweis: "Umrechnung in Provider-Tokens über Julyve-eigene Kalkulation
# (Routing, Caching, Marge), sodass kein Verlust je Tier entsteht."
#
# Blended provider cost (Mistral EU, ~€2/M input, ~€6/M output → ~€4/M blended).
# Julyve-Marge 1.5x → €6.00 pro 1M Tokens = €0.006 pro 1K Tokens.
# Override via ENV KI_PRICE_PER_1K_TOKENS_EUR.
PRICE_PER_1K_TOKENS_EUR = float(
    os.environ.get("KI_PRICE_PER_1K_TOKENS_EUR", "0.006"))

# v010 §5.1 monatliche Inklusiv-Kontingente (Euro-Credits)
TIER_MONTHLY_CREDITS = {
    "free": 20.0,
    "starter": 200.0,
    "team": 500.0,
    "business_cloud": 1500.0,
    "enterprise_sovereign": 0.0,  # BYOK, keine Plattform-Credits
    "public": 0.0,  # read-only
}


def tokens_to_credits(total_tokens: int, model: str | None = None) -> float:
    """Provider-Tokens → Euro-Credits (v010 §06 Kalkulation).

    round(…, 4) für NUMERIC(12,4)-Kompatibilität.
    """
    return round(total_tokens * PRICE_PER_1K_TOKENS_EUR / 1000.0, 4)


# ----------------------------------------------------------- In-Memory (Legacy)
# Wird nur noch für Backward-Compat get_usage/get_usage_daily verwendet.
# Die echte Abrechnung läuft über die PG-DB (workspace_credit_ledger).
_USAGE_FILE_CACHE: dict[str, dict[str, Any]] = {}


def _legacy_lade_usage() -> dict[str, dict[str, Any]]:
    """Legacy JSON-Datei laden (nur für alte get_usage/get_usage_daily)."""
    global _USAGE_FILE_CACHE
    if _USAGE_FILE_CACHE:
        return _USAGE_FILE_CACHE
    from .config import DATA_DIR
    usage_file = DATA_DIR / "usage.json"
    if usage_file.is_file():
        try:
            daten = json.loads(usage_file.read_text(encoding="utf-8"))
            _USAGE_FILE_CACHE = daten.get("usage", {})
        except (json.JSONDecodeError, KeyError):
            _USAGE_FILE_CACHE = {}
    return _USAGE_FILE_CACHE


# ----------------------------------------------------------- Budget-Check


async def _pg_workspace_credits(workspace_id: str) -> dict | None:
    """Aktuelle Workspace-Credits aus PG lesen (Single-Connection)."""
    from . import database
    import asyncpg
    con = await asyncpg.connect(database._dsn())
    try:
        row = await con.fetchrow(
            """
            SELECT credits_monthly_remaining, credits_topup_remaining,
                   monthly_credits_eur, tier, credits_reset_date,
                   (SELECT is_platform_admin FROM julyve_enterprise.users
                    WHERE id = w.owner_user_id) AS owner_is_admin
              FROM julyve_enterprise.workspaces w
             WHERE id = $1 AND deleted_at IS NULL
            """,
            __import__("uuid").UUID(workspace_id))
        if row is None:
            return None
        return {
            "monthly_remaining": float(row["credits_monthly_remaining"]),
            "topup_remaining": float(row["credits_topup_remaining"]),
            "monthly_eur": float(row["monthly_credits_eur"]),
            "tier": row["tier"],
            "reset_date": row["credits_reset_date"],
            "owner_is_admin": bool(row["owner_is_admin"]),
        }
    finally:
        await con.close()


def check_budget(workspace_id: str | None = None, user_id: str | None = None,
                 *, _skip_admin: bool = False) -> bool:
    """Prüft ob Workspace noch Credits hat (v010 §06).

    Returns: True wenn Credits > 0, Platform-Admin exempt, oder kein
    Workspace-Kontext (Dev-Modus / Legacy).
    """
    if not workspace_id:
        # Legacy/Dev: kein Workspace = kein Limit
        return True
    try:
        info = asyncio.run(_pg_workspace_credits(workspace_id))
    except Exception as e:
        logger.warning("Budget-Check fehlgeschlagen für ws=%s: %s", workspace_id[:8], e)
        return True  # Fail-open (verhindert Blockierung bei DB-Fehler)
    if info is None:
        return True  # Workspace nicht gefunden = Dev-Modus
    # Platform-Admin-Befreiung (v010 §06 Abgrenzung)
    if info.get("owner_is_admin") and not _skip_admin:
        return True
    total = info["monthly_remaining"] + info["topup_remaining"]
    # Free-Tier mit monthly_credits_eur=0 (ungefüllt): erlaubt Tokens bis first reset
    if info["tier"] == "free" and info["monthly_eur"] == 0 and total == 0:
        return True  # noch nicht provisioniert
    return total > 0


# ----------------------------------------------------------- Atomare Abbuchung


async def _pg_deduct_credits(
    workspace_id: str, amount_eur: float, quelle: str,
    user_id: str | None, model: str | None, total_tokens: int | None,
    referenz: str | None,
) -> dict | None:
    """Atomare Credits-Abbuchung + Ledger-Eintrag in einer Tx.

    Verbrauchs-Reihenfolge: monthly_remaining zuerst, dann topup_remaining.
    RETURNING: {monthly_rest, topup_rest} oder None (nicht genug Credits).
    """
    import asyncpg
    from . import database
    import uuid as _uuid

    con = await asyncpg.connect(database._dsn())
    try:
        async with con.transaction():
            # Workspace locken + Credits lesen
            row = await con.fetchrow(
                """
                SELECT credits_monthly_remaining, credits_topup_remaining, tier,
                       monthly_credits_eur,
                       (SELECT is_platform_admin FROM julyve_enterprise.users
                        WHERE id = w.owner_user_id) AS owner_is_admin
                  FROM julyve_enterprise.workspaces w
                 WHERE id = $1 AND deleted_at IS NULL
                 FOR UPDATE
                """,
                _uuid.UUID(workspace_id))
            if row is None:
                return None

            # Platform-Admin: keine Abbuchung, aber Ledger-Eintrag (delta=0)
            if row["owner_is_admin"]:
                await con.execute(
                    """
                    INSERT INTO julyve_enterprise.workspace_credit_ledger
                        (workspace_id, user_id, betrag_eur, quelle, modell,
                         total_tokens, referenz)
                    VALUES ($1, $2, 0, $3, $4, $5, $6)
                    """,
                    _uuid.UUID(workspace_id), user_id, quelle,
                    model, total_tokens, referenz)
                return {"monthly_rest": float(row["credits_monthly_remaining"]),
                        "topup_rest": float(row["credits_topup_remaining"]),
                        "admin_exempt": True}

            monthly = float(row["credits_monthly_remaining"])
            topup = float(row["credits_topup_remaining"])
            total = monthly + topup

            # Free-Tier mit unprovisioniertem Kontingent: fail-open
            if row["tier"] == "free" and float(row["monthly_credits_eur"]) == 0 and total == 0:
                await con.execute(
                    """
                    INSERT INTO julyve_enterprise.workspace_credit_ledger
                        (workspace_id, user_id, betrag_eur, quelle, modell,
                         total_tokens, referenz)
                    VALUES ($1, $2, 0, $3, $4, $5, $6)
                    """,
                    _uuid.UUID(workspace_id), user_id, quelle,
                    model, total_tokens, referenz)
                return {"monthly_rest": 0.0, "topup_rest": 0.0, "unprovisioned": True}

            if total < amount_eur:
                return None  # Hard Cap: nicht genug Credits

            # Verbrauchs-Reihenfolge: monthly zuerst, dann topup
            von_monthly = min(amount_eur, monthly)
            von_topup = amount_eur - von_monthly
            new_monthly = round(monthly - von_monthly, 4)
            new_topup = round(topup - von_topup, 4)

            await con.execute(
                """
                UPDATE julyve_enterprise.workspaces
                   SET credits_monthly_remaining = $2,
                       credits_topup_remaining = $3,
                       updated_at = now()
                 WHERE id = $1
                """,
                _uuid.UUID(workspace_id), new_monthly, new_topup)

            # Ledger-Eintrag (unveränderlich)
            await con.execute(
                """
                INSERT INTO julyve_enterprise.workspace_credit_ledger
                    (workspace_id, user_id, betrag_eur, quelle, modell,
                     total_tokens, referenz)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                _uuid.UUID(workspace_id), user_id, round(amount_eur, 4),
                quelle, model, total_tokens, referenz)

            return {"monthly_rest": new_monthly, "topup_rest": new_topup}
    finally:
        await con.close()


def deduct_credits(workspace_id: str, amount_eur: float, quelle: str,
                   user_id: str | None = None, model: str | None = None,
                   total_tokens: int | None = None,
                   referenz: str | None = None) -> bool:
    """Atomare Credits-Abbuchung vom Workspace (v010 §06).

    Returns: True wenn erfolgreich (oder admin-exempt), False wenn nicht
    genug Credits (Hard Cap).
    """
    if not workspace_id:
        return True  # Dev-Modus
    try:
        result = asyncio.run(_pg_deduct_credits(
            workspace_id, amount_eur, quelle, user_id, model,
            total_tokens, referenz))
    except Exception as e:
        logger.warning("Credits-Abbuchung fehlgeschlagen ws=%s: %s",
                       workspace_id[:8], e)
        return False
    if result is None:
        logger.warning("Hard Cap: ws=%s benötigt=%.4f", workspace_id[:8], amount_eur)
        return False
    if result.get("admin_exempt") or result.get("unprovisioned"):
        return True
    logger.info("Credits abgebucht: ws=%s amount=%.4f monthly_rest=%.4f topup_rest=%.4f",
                workspace_id[:8], amount_eur,
                result["monthly_rest"], result["topup_rest"])
    return True


# ----------------------------------------------------------- Track Usage


def track_usage(user_id: str, usage_data: dict, model: str,
                workspace_id: str | None = None,
                quelle: str = "chat",
                referenz: str | None = None) -> None:
    """Token-Verbrauch tracken + Credits abbuchen (v010 §06).

    Wenn workspace_id gegeben: atomare Abbuchung vom Workspace-Konto +
    Ledger-Eintrag. Zusätzlich In-Memory-Stats für schnelle UI-Queries.

    usage_data: {prompt_tokens, completion_tokens, total_tokens} aus
    der Provider-Antwort (OpenAI-compatible usage object).
    """
    prompt = usage_data.get("prompt_tokens", 0)
    completion = usage_data.get("completion_tokens", 0)
    total = usage_data.get("total_tokens", prompt + completion)

    if total <= 0:
        logger.debug("track_usage skip: total_tokens=0 (user=%s)", user_id)
        return

    # Token→Credit Kalkulation
    credits_eur = tokens_to_credits(total, model)

    # Credits abbuchen (wenn workspace context)
    if workspace_id:
        ok = deduct_credits(workspace_id, credits_eur, quelle,
                            user_id=user_id, model=model,
                            total_tokens=total, referenz=referenz)
        if not ok:
            logger.warning("Budget erschöpft: ws=%s user=%s — 402 Hard Cap",
                           workspace_id[:8], user_id)

    logger.info("Usage getrackt: user=%s ws=%s model=%s tokens=%d credits=%.4f quelle=%s",
                user_id, workspace_id[:8] if workspace_id else "-",
                model, total, credits_eur, quelle)


# ----------------------------------------------------------- Read-Back (UI)


async def _pg_workspace_ledger_daily(workspace_id: str, tage: int) -> list[dict]:
    """Tägliche Token-Summen aus dem Ledger für das Usage-Chart."""
    import asyncpg
    from . import database
    from datetime import datetime, timedelta, timezone

    con = await asyncpg.connect(database._dsn())
    try:
        rows = await con.fetch(
            """
            SELECT DATE(erstellt_am) AS tag,
                   COALESCE(SUM(total_tokens), 0) AS total_tokens,
                   COUNT(*) AS calls
              FROM julyve_enterprise.workspace_credit_ledger
             WHERE workspace_id = $1
               AND betrag_eur > 0
               AND erstellt_am >= NOW() - INTERVAL '%d days'
             GROUP BY DATE(erstellt_am)
            """ % tage,
            __import__("uuid").UUID(workspace_id))
        # In Dict umwandeln
        daily_map = {str(r["tag"]): {"total_tokens": int(r["total_tokens"]),
                                     "calls": int(r["calls"])}
                     for r in rows}
        # Geschlossene Serie
        window = max(1, min(90, int(tage)))
        serie = []
        start = datetime.now(timezone.utc).date() - timedelta(days=window - 1)
        for i in range(window):
            d = start + timedelta(days=i)
            key = d.strftime("%Y-%m-%d")
            eintrag = daily_map.get(key) or {"total_tokens": 0, "calls": 0}
            serie.append({"tag": key, **eintrag})
        return serie
    finally:
        await con.close()


async def _pg_workspace_credit_state(workspace_id: str) -> dict | None:
    """Voller Credit-Status für UI (Kontingent-Balken)."""
    import asyncpg
    from . import database

    con = await asyncpg.connect(database._dsn())
    try:
        row = await con.fetchrow(
            """
            SELECT w.credits_monthly_remaining, w.credits_topup_remaining,
                   w.monthly_credits_eur, w.tier, w.credits_reset_date,
                   COALESCE(SUM(l.betrag_eur), 0) AS verbraucht_eur,
                   COALESCE(SUM(l.total_tokens), 0) AS verbraucht_tokens,
                   COUNT(l.id) AS anzahl_buchungen
              FROM julyve_enterprise.workspaces w
         LEFT JOIN julyve_enterprise.workspace_credit_ledger l
                ON l.workspace_id = w.id AND l.betrag_eur > 0
             WHERE w.id = $1 AND w.deleted_at IS NULL
             GROUP BY w.id
            """,
            __import__("uuid").UUID(workspace_id))
        if row is None:
            return None
        monthly = float(row["credits_monthly_remaining"])
        topup = float(row["credits_topup_remaining"])
        monthly_total = float(row["monthly_credits_eur"])
        return {
            "tier": row["tier"],
            "monthly_remaining": round(monthly, 4),
            "topup_remaining": round(topup, 4),
            "monthly_total": round(monthly_total, 4),
            "verbraucht_eur": round(float(row["verbraucht_eur"]), 4),
            "verbraucht_tokens": int(row["verbraucht_tokens"]),
            "anzahl_buchungen": int(row["anzahl_buchungen"]),
            "reset_date": str(row["credits_reset_date"]) if row["credits_reset_date"] else None,
            "total_remaining": round(monthly + topup, 4),
        }
    finally:
        await con.close()


async def _pg_admin_usage_summary() -> list[dict]:
    """Kumulierter Verbrauch je Workspace (Admin-Sicht, v010 §06 Punkt 6)."""
    import asyncpg
    from . import database

    con = await asyncpg.connect(database._dsn())
    try:
        rows = await con.fetch(
            """
            SELECT w.id::text AS workspace_id, w.name AS workspace_name,
                   w.tier, w.owner_user_id,
                   w.credits_monthly_remaining, w.credits_topup_remaining,
                   w.monthly_credits_eur,
                   COALESCE(SUM(l.betrag_eur), 0) AS verbraucht_eur,
                   COALESCE(SUM(l.total_tokens), 0) AS verbraucht_tokens,
                   COUNT(l.id) AS anzahl_buchungen
              FROM julyve_enterprise.workspaces w
         LEFT JOIN julyve_enterprise.workspace_credit_ledger l
                ON l.workspace_id = w.id AND l.betrag_eur > 0
             WHERE w.deleted_at IS NULL
             GROUP BY w.id, w.name, w.tier, w.owner_user_id,
                      w.credits_monthly_remaining, w.credits_topup_remaining,
                      w.monthly_credits_eur
             ORDER BY verbraucht_eur DESC
            """)
        return [{"workspace_id": r["workspace_id"],
                 "workspace_name": r["workspace_name"],
                 "tier": r["tier"],
                 "owner_user_id": r["owner_user_id"],
                 "monthly_remaining": round(float(r["credits_monthly_remaining"]), 4),
                 "topup_remaining": round(float(r["credits_topup_remaining"]), 4),
                 "monthly_total": round(float(r["monthly_credits_eur"]), 4),
                 "verbraucht_eur": round(float(r["verbraucht_eur"]), 4),
                 "verbraucht_tokens": int(r["verbraucht_tokens"]),
                 "anzahl_buchungen": int(r["anzahl_buchungen"])}
                for r in rows]
    finally:
        await con.close()


# ----------------------------------------------------------- Monthly Reset


async def _pg_monthly_reset() -> int:
    """Monatlicher Credit-Reset für alle aktiven Workspaces (v010 §06).

    Setzt credits_monthly_remaining auf monthly_credits_eur zurück,
    schreibt Ledger-Gutschrift (negativer betrag_eur).
    Returns: Anzahl zurückgesetzter Workspaces.
    """
    import asyncpg
    from . import database

    con = await asyncpg.connect(database._dsn())
    try:
        async with con.transaction():
            rows = await con.fetch(
                """
                UPDATE julyve_enterprise.workspaces
                   SET credits_monthly_remaining = monthly_credits_eur,
                       credits_reset_date = DATE_TRUNC('month',
                                          NOW() + INTERVAL '1 month')::date,
                       updated_at = now()
                 WHERE deleted_at IS NULL
                   AND tier != 'public'
                   AND monthly_credits_eur > 0
                   AND (credits_reset_date IS NULL
                        OR credits_reset_date <= NOW()::date)
                RETURNING id::text, monthly_credits_eur
                """)
            for r in rows:
                await con.execute(
                    """
                    INSERT INTO julyve_enterprise.workspace_credit_ledger
                        (workspace_id, user_id, betrag_eur, quelle, referenz)
                    VALUES ($1, NULL, $2, 'reset', 'monthly_reset')
                    """,
                    __import__("uuid").UUID(r["id"]),
                    -float(r["monthly_credits_eur"]))
            return len(rows)
    finally:
        await con.close()


# ----------------------------------------------------------- Legacy Compat

def get_usage_daily(user_id: str, tage: int = 14) -> list[dict]:
    """Legacy: Token-Verbrauch pro Tag (aus JSON-Datei).

    Wird nur noch aufgerufen wenn keine workspace_id vorliegt.
    Neue UI-Endpoints nutzen _pg_workspace_ledger_daily.
    """
    _legacy_lade_usage()
    window = max(1, min(90, int(tage)))
    stats = _USAGE_FILE_CACHE.get(user_id, {})
    daily = stats.get("daily", {}) if isinstance(stats, dict) else {}
    from datetime import datetime, timedelta, timezone
    serie = []
    start = datetime.now(timezone.utc).date() - timedelta(days=window - 1)
    for i in range(window):
        d = start + timedelta(days=i)
        key = d.strftime("%Y-%m-%d")
        eintrag = daily.get(key) or {}
        serie.append({"tag": key,
                      "total_tokens": int(eintrag.get("total_tokens", 0)),
                      "calls": int(eintrag.get("calls", 0))})
    return serie


def get_usage(user_id: str) -> dict:
    """Legacy: Usage-Stats eines Users (aus JSON-Datei)."""
    _legacy_lade_usage()
    if user_id not in _USAGE_FILE_CACHE:
        return {"prompt_tokens": 0, "completion_tokens": 0,
                "total_tokens": 0, "cost_usd": 0.0, "calls": 0, "models": {}}
    return _USAGE_FILE_CACHE[user_id]
