# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""LLM-Client für ollama-cloud (OpenAI-kompatible Chat-Completions-API).

Mit OpenRouter-Fallback für Modelle, die nicht auf ollama-cloud verfügbar sind.
Token-Tracking für kostenpflichtige OpenRouter-Calls.

Besonderheiten von glm-5.2:
- Reasoning-Modell: braucht ausreichend max_tokens (sonst leerer Content)
- content ist manchmal in ```json-Fences verpackt -> robuste Extraktion nötig
"""
import json
import logging
import re
import contextvars

import httpx

from .config import (LLM_BASE_URL, LLM_MAX_TOKENS_CHAT, LLM_MAX_TOKENS_GEN,
                     LLM_MODEL, LLM_TIMEOUT, OPENROUTER_API_KEY,
                     OPENROUTER_BASE_URL, lade_api_key,
                     FALLBACK_PROVIDER, FALLBACK_BASE_URL,
                     FALLBACK_MODEL, FALLBACK_API_KEY)

logger = logging.getLogger(__name__)


# v010 §06: Metering-Context für den aktuellen Request/Job.
# Wird am Entry-Point (API-Endpoint, Queue-Task) gesetzt; alle LLM-Calls
# innerhalb dieses Kontexts werden automatisch gemetered (user_id,
# workspace_id, quelle, referenz). Vermeidet, jede Generator-Funktion
# um user_id/workspace_id-Params erweitern zu müssen.
_metering_ctx: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "llm_metering", default=None)


def set_metering_context(user_id: str | None = None,
                         workspace_id: str | None = None,
                         quelle: str = "chat",
                         referenz: str | None = None) -> None:
    """Metering-Kontext für den aktuellen Request/Job setzen (v010 §06).

    Setzt user_id, workspace_id, quelle und referenz als ContextVar —
    alle nachfolgenden llm.chat()/chat_json()-Calls in diesem Kontext
    werden automatisch mit Metering versehen.
    """
    _metering_ctx.set({"user_id": user_id, "workspace_id": workspace_id,
                       "quelle": quelle, "referenz": referenz})


def clear_metering_context() -> None:
    """Metering-Kontext zurücksetzen (am Ende eines Request/Job)."""
    _metering_ctx.set(None)


def get_metering_context() -> dict | None:
    """Aktuellen Metering-Kontext lesen."""
    return _metering_ctx.get()


class LLMFehler(Exception):
    pass


class PaymentRequiredError(LLMFehler):
    """HTTP 402 — Workspace-Credit-Kontingent aufgebraucht (v010 §06 Hard Cap)."""
    pass


def _key() -> str:
    key = lade_api_key()
    if not key:
        raise LLMFehler(
            "Kein OLLAMA_API_KEY gefunden (ENV, app/.env oder Hermes-.env)")
    return key


def chat(nachrichten: list[dict], max_tokens: int | None = None,
         temperatur: float = 0.4, max_versuche: int = 3,
         model: str | None = None,
         user_id: str | None = None,
         workspace_id: str | None = None,
         quelle: str = "chat",
         referenz: str | None = None) -> str:
    """Chat-Completion ausführen und den Content-String zurückgeben.

    `model` überschreibt das Default-Modell (LLM_MODEL) — so bekommt jeder
    Aufrufer sein Modell (Modell-Routing je Aufgabe, siehe config.py).

    v010 §06 Metering: Wenn `workspace_id` gegeben, wird vor dem Call das
    Budget geprüft (402 bei erschöpftem Free-Tier-Kontingent) und nach dem
    erfolgreichen Call Token-Verbrauch + Credit-Abbuchung protokolliert.

    Retry bei leerem Content (Reasoning-Modelle verbrauchen manchmal alle Tokens
    für internes Denken). Prüft auch reasoning_content als Fallback.
    """
    # v010 §06: Metering-Context als Fallback (wird von API-Endpoints /
    # Queue-Tasks gesetzt). Explicit params haben Vorrang.
    ctx = get_metering_context() or {}
    eff_user_id = user_id or ctx.get("user_id")
    eff_workspace_id = workspace_id or ctx.get("workspace_id")
    eff_quelle = quelle if quelle != "chat" else ctx.get("quelle", "chat")
    eff_referenz = referenz or ctx.get("referenz")

    # v010 §06: Budget-Check vor LLM-Call (Hard Cap für Free-Tier)
    if eff_workspace_id:
        from . import token_tracker
        if not token_tracker.check_budget(eff_workspace_id, eff_user_id):
            raise PaymentRequiredError(
                "KI-Kontingent aufgebraucht — bitte auf Starter (49 €/Monat) "
                "upgraden oder den monatlichen Reset abwarten. Lesen bleibt "
                "kostenfrei möglich.")

    modell = model or LLM_MODEL
    body = {
        "model": modell,
        "messages": nachrichten,
        "temperature": temperatur,
        "max_tokens": max_tokens or LLM_MAX_TOKENS_CHAT,
    }
    logger.info("LLM-Call: model=%s max_tokens=%s ws=%s", modell, body["max_tokens"],
                eff_workspace_id[:8] if eff_workspace_id else "-")
    letzter_fehler = None
    for versuch in range(1, max_versuche + 1):
        try:
            r = httpx.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {_key()}",
                         "Content-Type": "application/json"},
                json=body, timeout=LLM_TIMEOUT)
        except httpx.HTTPError as e:
            letzter_fehler = LLMFehler(f"LLM-Netzwerkfehler: {e}")
            continue
        if r.status_code != 200:
            letzter_fehler = LLMFehler(f"LLM-HTTP {r.status_code}: {r.text[:300]}")
            continue
        data = r.json()
        # Was der Server tatsächlich genutzt hat (kann vom Request abweichen).
        logger.info("LLM-Antwort: request=%s response=%s",
                    modell, data.get("model"))
        try:
            msg = data["choices"][0]["message"]
            inhalt = msg.get("content") or ""
            # Mistral zai-glm-* liefert content als Liste von Content-Parts
            # (type=thinking / type=text) — finale Antwort = alle text-Parts.
            if isinstance(inhalt, list):
                inhalt = "".join(
                    str(p.get("text") or "") for p in inhalt
                    if isinstance(p, dict) and p.get("type", "text") == "text")
            # Fallback: reasoning_content falls content leer (manche Reasoning-Modelle)
            if not inhalt.strip() and msg.get("reasoning_content"):
                inhalt = msg["reasoning_content"]
        except (KeyError, IndexError, TypeError) as e:
            letzter_fehler = LLMFehler(f"Unerwartete LLM-Antwort: {e}")
            continue
        if inhalt.strip():
            # v010 §06: Token-Verbrauch tracken + Credits abbuchen
            usage = data.get("usage") or {}
            if usage and (eff_user_id or eff_workspace_id):
                try:
                    from . import token_tracker
                    token_tracker.track_usage(
                        eff_user_id or "unknown", usage,
                        data.get("model") or modell,
                        workspace_id=eff_workspace_id,
                        quelle=eff_quelle, referenz=eff_referenz)
                except Exception as e:  # noqa: BLE001 — Metering-Fehler blockiert nicht
                    logger.warning("Metering fehlgeschlagen (non-blocking): %s", e)
            return inhalt
        letzter_fehler = LLMFehler(
            f"LLM lieferte leeren Content (Versuch {versuch}/{max_versuche}, "
            f"model={modell}, max_tokens={body['max_tokens']}, finish_reason="
            f"{data.get('choices', [{}])[0].get('finish_reason', '?')})")
    raise letzter_fehler


def list_ollama_models() -> set[str]:
    """Verfügbare Modelle auf ollama-cloud abfragen.

    Returns: Set von Modell-IDs (z.B. {"deepseek-v4.1-flash", "glm-5.3-flash"}).
    Bei Fehler: leeres Set (wir nehmen dann an, dass kein Modell verfügbar ist).
    """
    try:
        r = httpx.get(f"{LLM_BASE_URL}/models", headers={
            "Authorization": f"Bearer {_key()}",
            "Content-Type": "application/json",
        }, timeout=30.0)
        if r.status_code == 200:
            data = r.json()
            return {m["id"] for m in data.get("data", [])}
    except Exception as e:
        logger.warning("Konnte ollama-cloud Modelle nicht abfragen: %s", e)
    return set()


def call_openrouter(nachrichten: list[dict], max_tokens: int | None = None,
                     model: str | None = None, temperatur: float = 0.4) -> tuple[str, dict]:
    """Chat-Completion über OpenRouter (kostenpflichtig).

    Returns: (content, usage_dict) — usage enthält prompt_tokens, completion_tokens, total_tokens.

    Raises: LLMFehler bei fehlendem API-Key oder HTTP-Fehler.
    """
    if not OPENROUTER_API_KEY:
        raise LLMFehler(
            "OPENROUTER_API_KEY nicht gesetzt — OpenRouter-Fallback nicht verfügbar")

    # OpenRouter benötigt Modell-Präfix "openrouter/" wenn nicht anders angegeben
    modell = model or LLM_MODEL
    body = {
        "model": modell,
        "messages": nachrichten,
        "temperature": temperatur,
        "max_tokens": max_tokens or LLM_MAX_TOKENS_CHAT,
    }

    logger.info("OpenRouter-Call: model=%s max_tokens=%s", modell, body["max_tokens"])
    r = httpx.post(
        f"{OPENROUTER_BASE_URL}/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://ki-entwicklung.julyve.de",
            "X-Title": "KI-Entwicklung",
        },
        json=body, timeout=LLM_TIMEOUT)

    if r.status_code != 200:
        raise LLMFehler(f"OpenRouter-HTTP {r.status_code}: {r.text[:300]}")

    data = r.json()
    try:
        msg = data["choices"][0]["message"]
        inhalt = msg.get("content") or ""
        usage = data.get("usage", {})
    except (KeyError, IndexError, TypeError) as e:
        raise LLMFehler(f"Unerwartete OpenRouter-Antwort: {e}")

    if not inhalt.strip():
        raise LLMFehler("OpenRouter lieferte leeren Content")

    logger.info("OpenRouter-Antwort: model=%s tokens=%d",
                data.get("model"), usage.get("total_tokens", 0))
    return inhalt, usage


def chat_with_fallback(nachrichten: list[dict], max_tokens: int | None = None,
                        model: str | None = None, user_id: str | None = None,
                        temperatur: float = 0.4) -> str:
    """Chat mit ollama-cloud → OpenRouter-Fallback + Token-Tracking.

    Strategie:
    1. Prüfe ob Modell auf ollama-cloud verfügbar ist
    2. Wenn ja: nutze bestehenden chat() (0 Kosten)
    3. Wenn nein oder Fehler: nutze OpenRouter (kostenpflichtig, Budget-Check)
    4. Token-Tracking nur für OpenRouter-Calls

    Args:
        nachrichten: Chat-Messages (OpenAI-Format)
        max_tokens: Max Tokens für Antwort
        model: Modell-Override (Default: LLM_MODEL)
        user_id: User-ID für Budget-Check und Token-Tracking
        temperatur: Temperatur (Default: 0.4)

    Returns: Content-String der Antwort

    Raises: LLMFehler wenn beide Provider fehlschlagen
    """
    modell = model or LLM_MODEL

    # Schritt 1: Prüfe ob Modell auf ollama-cloud verfügbar ist
    ollama_modelle = list_ollama_models()
    auf_ollama_verfuegbar = modell in ollama_modelle if ollama_modelle else True

    # Schritt 2: Versuche ollama-cloud zuerst (0 Kosten)
    if auf_ollama_verfuegbar:
        try:
            logger.info("Versuche ollama-cloud für Modell: %s", modell)
            return chat(nachrichten, max_tokens=max_tokens, model=model,
                        temperatur=temperatur)
        except LLMFehler as e:
            logger.warning("ollama-cloud fehlgeschlagen für %s: %s", modell, e)
            # Fallback zu konfiguriertem Provider
    else:
        logger.info("Modell %s nicht auf ollama-cloud verfügbar, nutze Fallback (%s)", modell, FALLBACK_PROVIDER)

    # Fallback zu konfiguriertem Fallback-Provider (Default: Mistral)
    if not FALLBACK_API_KEY:
        raise LLMFehler(
            f"Modell {modell} nicht auf ollama-cloud verfügbar und "
            f"kein Fallback-API-Key gesetzt — Fallback nicht möglich")

    # Budget-Check wenn user_id vorhanden
    if user_id:
        from . import token_tracker
        if not token_tracker.check_budget(user_id):
            raise LLMFehler(
                "Keine Credits mehr verfügbar — bitte Abo upgraden oder Credits aufladen")

    try:
        fb_model = FALLBACK_MODEL or modell
        body = {
            "model": fb_model,
            "messages": nachrichten,
            "temperature": temperatur,
            "max_tokens": max_tokens or LLM_MAX_TOKENS_CHAT,
        }
        logger.info("Fallback-Call: provider=%s model=%s", FALLBACK_PROVIDER, fb_model)
        r = httpx.post(
            f"{FALLBACK_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {FALLBACK_API_KEY}",
                     "Content-Type": "application/json"},
            json=body, timeout=LLM_TIMEOUT)
        if r.status_code != 200:
            raise LLMFehler(f"Fallback-HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        logger.info("Fallback-Antwort: request=%s response=%s",
                    fb_model, data.get("model"))
        try:
            msg = data["choices"][0]["message"]
            inhalt = msg.get("content") or ""
            if isinstance(inhalt, list):
                inhalt = "".join(
                    str(p.get("text") or "") for p in inhalt
                    if isinstance(p, dict) and p.get("type", "text") == "text")
            if not inhalt.strip() and msg.get("reasoning_content"):
                inhalt = msg["reasoning_content"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMFehler(f"Unerwartete Fallback-Antwort: {e}")
        if not inhalt.strip():
            raise LLMFehler(f"Fallback lieferte leeren Content für {fb_model}")
        return inhalt

    except LLMFehler as e:
        raise LLMFehler(
            f"Beide LLM-Provider fehlgeschlagen für {modell}: "
            f"ollama-cloud nicht verfügbar, Fallback ({FALLBACK_PROVIDER}): {e}")


def chat_json(nachrichten: list[dict], max_tokens: int | None = None,
              model: str | None = None,
              user_id: str | None = None,
              workspace_id: str | None = None,
              quelle: str = "chat",
              referenz: str | None = None) -> dict:
    """Chat-Completion mit erzwungenem JSON-Ergebnis.

    Entfernt ggf. Markdown-Fences und findet das erste gültige JSON-Objekt.
    v010 §06: Metering-Params werden an chat() durchgereicht.
    """
    roh = chat(nachrichten, max_tokens=max_tokens, model=model,
               user_id=user_id, workspace_id=workspace_id,
               quelle=quelle, referenz=referenz)
    return extrahiere_json(roh)


def chat_json_aus_text(text: str) -> dict:
    """JSON aus einer BEREITS VORHANDENEN Antwort ziehen (kein LLM-Call).

    Für Antworten, die nicht vom direkten LLM-Call kommen, sondern z.B. aus
    einem A2A-Sidecar — gleiche Extraktions-/Fence-Logik wie `chat_json`.
    """
    return extrahiere_json(text)


def extrahiere_json(text: str) -> dict:
    """JSON aus einer LLM-Antwort extrahieren (Fences, Präfixe, Trailing)."""
    text = text.strip()
    # Markdown-Fence entfernen: ```json ... ``` oder ``` ... ```
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    # Direkt parsen
    try:
        daten = json.loads(text)
        if isinstance(daten, dict):
            return daten
    except json.JSONDecodeError:
        pass
    # Erstes balanciertes {}-Objekt suchen
    start = text.find("{")
    while start != -1:
        tiefe = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                tiefe += 1
            elif text[i] == "}":
                tiefe -= 1
                if tiefe == 0:
                    try:
                        daten = json.loads(text[start:i + 1])
                        if isinstance(daten, dict):
                            return daten
                    except json.JSONDecodeError:
                        break
                    break
        start = text.find("{", start + 1)
    raise LLMFehler(f"Konnte kein JSON aus der Antwort extrahieren: "
                    f"{text[:200]!r}")