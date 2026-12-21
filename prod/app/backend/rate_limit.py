# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Missbrauchsschutz fuer die oeffentliche Self-Registration.

Konzept v010 / 19_self_registration.md §18.11 C.3. Unsichtbar fuer normale
Nutzer, alle Schalter per ENV (werden bei JEDEM Aufruf frisch gelesen, damit
Tests und Betrieb ohne Neustart umstellen koennen — Gunicorn-Worker teilen
den Zustand ueber Redis, nicht ueber Prozess-Variablen):

  Rate-Limiting (Redis Sliding Window, Lua-atomar)
    KI_RL_ENABLED                  true   Hauptschalter
    KI_RL_REGISTER_PER_IP_HOUR     5      Registrierungen je Client-IP/Stunde
    KI_RL_LOGIN_FAIL_PER_15MIN     10     Fehlversuche je IP und je IP+E-Mail
    KI_RL_VERIFY_RESEND_PER_HOUR   3      Verifizierungs-Resend je IP+E-Mail
                                          (Funktion bereit; es gibt derzeit
                                          keinen Resend-Endpunkt)
    KI_RL_EXEMPT_INTERNAL          true   Direkte interne Requests (127.0.0.1 /
                                          Docker-Netz OHNE CF-Connecting-IP)
                                          zaehlen nicht (Health-Checks, Tests)
    KI_TRUSTED_PROXIES             private Netze + 127.0.0.1 — nur von dort
                                          werden CF-Connecting-IP /
                                          X-Forwarded-For geglaubt
    KI_RL_REDIS_URL                optional; sonst OIDC_REDIS_URL / REDIS_URL

  Monitoring
    KI_RL_ALERT_REGISTER_PER_HOUR  30     Registrierungen/Stunde -> SECURITY_ALERT
    KI_RL_ALERT_MAIL_TO            info@julyve.de (Mail nur wenn
                                          KI_MAIL_ENABLED=true)

  Honeypot / Mindestausfuellzeit
    KI_REGISTER_MIN_FILL_MS        2000

  Captcha (ALTCHA-kompatibles Proof-of-Work, self-hosted, Default AUS)
    KI_CAPTCHA_ENABLED             false
    KI_CAPTCHA_HMAC_KEY            HMAC-Schluessel (Pflicht bei Aktivierung;
                                          Fallback: abgeleitet aus KI_JWT_SECRET)
    KI_CAPTCHA_MAXNUMBER           100000 (PoW-Schwierigkeit)
    KI_CAPTCHA_TTL_SECONDS         300

Fehlerverhalten: Redis nicht erreichbar -> In-Memory-Fallback (nur prozess-
lokal) + Warn-Log; NIE wird ein Request wegen eines Redis-Ausfalls geblockt.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
import secrets
import threading
import time
from functools import lru_cache

from fastapi import HTTPException

logger = logging.getLogger(__name__)

_PRIVATE_DEFAULT = ("172.16.0.0/12,192.168.0.0/16,10.0.0.0/8,"
                    "127.0.0.1/32,::1/128")

MSG_NEUTRAL = ("Registrierung derzeit nicht möglich. "
               "Bitte versuche es später erneut.")
MSG_CAPTCHA = ("Sicherheitsprüfung fehlgeschlagen oder abgelaufen. "
               "Bitte lade die Seite neu und versuche es erneut.")


# ---------------------------------------------------------------- ENV-Helfer

def _env_bool(name: str, default: bool) -> bool:
    wert = os.environ.get(name)
    if wert is None or wert.strip() == "":
        return default
    return wert.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def enabled() -> bool:
    return _env_bool("KI_RL_ENABLED", True)


# ---------------------------------------------------------------- Client-IP

@lru_cache(maxsize=16)
def _netze(spec: str) -> tuple:
    netze = []
    for teil in spec.split(","):
        teil = teil.strip()
        if not teil:
            continue
        try:
            netze.append(ipaddress.ip_network(teil, strict=False))
        except ValueError:
            logger.warning("KI_TRUSTED_PROXIES: ungueltiger Eintrag %r", teil)
    return tuple(netze)


def _parse_ip(wert: str | None):
    if not wert:
        return None
    try:
        return ipaddress.ip_address(wert.strip())
    except ValueError:
        return None


def _ist_trusted(host: str | None) -> bool:
    ip = _parse_ip(host)
    if ip is None:
        return False
    spec = os.environ.get("KI_TRUSTED_PROXIES") or _PRIVATE_DEFAULT
    return any(ip in n for n in _netze(spec) if ip.version == n.version)


def _peer(request) -> str:
    c = getattr(request, "client", None)
    return (c.host if c and c.host else "") or ""


def client_ip(request) -> str:
    """Echte Client-IP. CF-Connecting-IP / X-Forwarded-For (erstes Element)
    werden NUR geglaubt, wenn der direkte Peer ein Trusted Proxy ist."""
    peer = _peer(request)
    if _ist_trusted(peer):
        cf = _parse_ip(request.headers.get("cf-connecting-ip"))
        if cf is not None:
            return str(cf)
        xff = (request.headers.get("x-forwarded-for") or "").split(",")[0]
        xip = _parse_ip(xff)
        if xip is not None:
            return str(xip)
    return peer or "unknown"


def limit_ip(request) -> str:
    """Schluessel-IP fuer Limits: IPv4 unveraendert, IPv6 auf das /64-Praefix
    normalisiert (Endkunden-Anschluesse bekommen ein ganzes /64 — pro Adresse
    zu zaehlen waere trivial zu umgehen)."""
    ip = client_ip(request)
    parsed = _parse_ip(ip)
    if parsed is not None and parsed.version == 6 and not parsed.ipv4_mapped:
        return f"{ipaddress.ip_network(f'{ip}/64', strict=False).network_address}/64"
    return ip


def ist_ausgenommen(request) -> bool:
    """Direkter interner Request ohne CF-Connecting-IP (Health-Check, interne
    Tests, Host-Port-Mapping) -> zaehlt nicht."""
    if not _env_bool("KI_RL_EXEMPT_INTERNAL", True):
        return False
    if request.headers.get("cf-connecting-ip"):
        return False
    peer = _peer(request)
    # Nicht-IP-Peers (z. B. Starlette-TestClient: "testclient") sind intern.
    return _parse_ip(peer) is None or _ist_trusted(peer)


# ---------------------------------------------------------------- Redis / Store

_redis_lock = threading.Lock()
_redis_state: dict = {"client": None, "url": None, "down_until": 0.0,
                      "warn_at": 0.0}
_mem_lock = threading.Lock()
_mem_windows: dict[str, list[float]] = {}
_mem_flags: dict[str, float] = {}      # key -> Ablaufzeit (monotonic-frei: epoch)
_mem_counters: dict[str, tuple[int, float]] = {}

_LUA_WINDOW = """
local key=KEYS[1]
local now=tonumber(ARGV[1]); local win=tonumber(ARGV[2])
local limit=tonumber(ARGV[3]); local member=ARGV[4]; local record=ARGV[5]
redis.call('ZREMRANGEBYSCORE',key,0,now-win)
local c=redis.call('ZCARD',key)
if c >= limit then
  local o=redis.call('ZRANGE',key,0,0,'WITHSCORES')
  return {0,c,o[2]}
end
if record=='1' then
  redis.call('ZADD',key,now,member)
  redis.call('PEXPIRE',key,win*1000)
  c=c+1
end
return {1,c,'0'}
"""


def _redis_url() -> str:
    return (os.environ.get("KI_RL_REDIS_URL", "").strip()
            or os.environ.get("OIDC_REDIS_URL", "").strip()
            or os.environ.get("REDIS_URL", "").strip())


def _redis_warn(msg: str, *args) -> None:
    """Warn-Log, hoechstens alle 60 s (kein Log-Flooding bei Dauerausfall)."""
    jetzt = time.time()
    if jetzt - _redis_state["warn_at"] >= 60:
        _redis_state["warn_at"] = jetzt
        logger.warning(msg, *args)


def _redis_client():
    """Sync-Redis-Client oder None (kein Redis konfiguriert / kurzzeitig down)."""
    url = _redis_url()
    if not url:
        return None
    if time.time() < _redis_state["down_until"]:
        return None
    with _redis_lock:
        if _redis_state["client"] is None or _redis_state["url"] != url:
            try:
                import redis
                _redis_state["client"] = redis.Redis.from_url(
                    url, decode_responses=True,
                    socket_connect_timeout=0.4, socket_timeout=0.6)
                _redis_state["url"] = url
                _redis_state["script"] = None
            except Exception as e:  # noqa: BLE001
                _redis_state["down_until"] = time.time() + 15
                _redis_warn("Rate-Limit: Redis-Client nicht erzeugbar (%s) — "
                            "In-Memory-Fallback", e)
                return None
        return _redis_state["client"]


def _redis_failed(err: Exception) -> None:
    _redis_state["down_until"] = time.time() + 15
    _redis_warn("Rate-Limit: Redis nicht erreichbar (%s) — fail-open mit "
                "prozess-lokalem In-Memory-Fallback", err)


def reset_for_tests() -> None:
    """Zustand komplett zuruecksetzen (nur Tests)."""
    with _mem_lock:
        _mem_windows.clear()
        _mem_flags.clear()
        _mem_counters.clear()
    _redis_state.update(client=None, url=None, down_until=0.0, warn_at=0.0)


def _window_sync(key: str, limit: int, window_s: int, record: bool):
    """Sliding Window. Rueckgabe (erlaubt, anzahl, retry_after_s)."""
    jetzt = time.time()
    r = _redis_client()
    if r is not None:
        try:
            script = _redis_state.get("script")
            if script is None:
                script = r.register_script(_LUA_WINDOW)
                _redis_state["script"] = script
            res = script(keys=[key], args=[
                f"{jetzt:.6f}", window_s, limit,
                f"{jetzt:.6f}:{secrets.token_hex(4)}", "1" if record else "0"])
            erlaubt, anzahl, aeltester = int(res[0]), int(res[1]), float(res[2])
            retry = 0 if erlaubt else max(
                1, math.ceil(aeltester + window_s - jetzt))
            return bool(erlaubt), anzahl, retry
        except Exception as e:  # noqa: BLE001 — fail-open
            _redis_failed(e)
    # In-Memory-Fallback (prozess-lokal)
    with _mem_lock:
        liste = [t for t in _mem_windows.get(key, []) if t > jetzt - window_s]
        if len(liste) >= limit:
            _mem_windows[key] = liste
            return False, len(liste), max(
                1, math.ceil(liste[0] + window_s - jetzt))
        if record:
            liste.append(jetzt)
        _mem_windows[key] = liste
        return True, len(liste), 0


def _delete_sync(key: str) -> None:
    with _mem_lock:
        _mem_windows.pop(key, None)
    r = _redis_client()
    if r is not None:
        try:
            r.delete(key)
        except Exception as e:  # noqa: BLE001
            _redis_failed(e)


def _incr_sync(key: str, ttl_s: int) -> int:
    """Einfacher Zaehler mit TTL (Registrierungen/Stunde)."""
    r = _redis_client()
    if r is not None:
        try:
            pipe = r.pipeline()
            pipe.incr(key)
            pipe.expire(key, ttl_s)
            return int(pipe.execute()[0])
        except Exception as e:  # noqa: BLE001
            _redis_failed(e)
    jetzt = time.time()
    with _mem_lock:
        wert, ablauf = _mem_counters.get(key, (0, 0.0))
        if ablauf < jetzt:
            wert = 0
        wert += 1
        _mem_counters[key] = (wert, jetzt + ttl_s)
        return wert


def _setnx_sync(key: str, ttl_s: int) -> bool:
    """True, wenn der Schluessel neu gesetzt wurde (Einmal-Flag mit TTL)."""
    r = _redis_client()
    if r is not None:
        try:
            return bool(r.set(key, "1", nx=True, ex=ttl_s))
        except Exception as e:  # noqa: BLE001
            _redis_failed(e)
    jetzt = time.time()
    with _mem_lock:
        if _mem_flags.get(key, 0) > jetzt:
            return False
        _mem_flags[key] = jetzt + ttl_s
        return True


# ---------------------------------------------------------------- Security-Log

def security_alert(ereignis: str, **felder) -> None:
    teile = " ".join(f"{k}={v}" for k, v in felder.items() if v is not None)
    logger.warning("SECURITY_ALERT event=%s %s", ereignis, teile)


def _429(regel: str, retry: int, ip: str, minuten_text: str) -> HTTPException:
    security_alert("rate_limit_429", regel=regel, ip=ip, retry_after=retry)
    return HTTPException(
        status_code=429,
        detail=(f"Zu viele Versuche. Bitte warte {minuten_text} und "
                f"versuche es erneut."),
        headers={"Retry-After": str(retry)})


def _dauer_text(sekunden: int) -> str:
    if sekunden >= 90:
        return f"ca. {math.ceil(sekunden / 60)} Minuten"
    return f"ca. {max(1, sekunden)} Sekunden"


def _email_hash(email: str) -> str:
    norm = (email or "").strip().lower().encode("utf-8")
    return hashlib.sha256(norm).hexdigest()[:32]


# ---------------------------------------------------------------- Register

async def pruefe_register(request) -> None:
    """429, wenn die Client-IP ihr Registrierungs-Kontingent ausgeschoepft hat.
    Jeder Versuch (auch spaeter abgelehnte) verbraucht Kontingent."""
    if not enabled() or ist_ausgenommen(request):
        return
    ip = limit_ip(request)
    limit = _env_int("KI_RL_REGISTER_PER_IP_HOUR", 5)
    erlaubt, _anz, retry = await asyncio.to_thread(
        _window_sync, f"rl:reg:ip:{ip}", limit, 3600, True)
    if not erlaubt:
        raise _429("register_per_ip_hour", retry, ip, _dauer_text(retry))


def pruefe_honeypot(request, website: str | None,
                    form_started_at: int | None) -> None:
    """Honeypot + Mindestausfuellzeit. Neutrale 400er-Meldung (kein Hinweis
    auf den Mechanismus). Fehlt form_started_at (API-Clients): kein Block."""
    ip = client_ip(request)
    if website is not None and str(website).strip() != "":
        security_alert("honeypot_hit", ip=ip)
        raise HTTPException(400, MSG_NEUTRAL)
    if form_started_at is not None:
        try:
            verstrichen = int(time.time() * 1000) - int(form_started_at)
        except (TypeError, ValueError):
            return
        # Negativ = Client-Uhr geht vor -> nicht beurteilbar -> kein Block.
        if 0 <= verstrichen < _env_int("KI_REGISTER_MIN_FILL_MS", 2000):
            security_alert("fill_time_too_short", ip=ip, ms=verstrichen)
            raise HTTPException(400, MSG_NEUTRAL)


async def zaehle_registrierung(request) -> None:
    """Monitoring: Registrierungen/Stunde; Schwelle -> SECURITY_ALERT
    (max. 1 Alarm je Stunde, + Mail an info@julyve.de falls Mail aktiv)."""
    try:
        stunde = time.strftime("%Y%m%d%H", time.gmtime())
        anzahl = await asyncio.to_thread(
            _incr_sync, f"rl:reg:hour:{stunde}", 2 * 3600)
        schwelle = _env_int("KI_RL_ALERT_REGISTER_PER_HOUR", 30)
        if anzahl > schwelle and await asyncio.to_thread(
                _setnx_sync, f"rl:alert:reg:{stunde}", 3600):
            security_alert("register_rate_high", anzahl=anzahl,
                           schwelle=schwelle, stunde_utc=stunde)
            await asyncio.to_thread(_alarm_mail, anzahl, schwelle)
    except Exception as e:  # noqa: BLE001 — Monitoring darf nie blockieren
        logger.warning("Registrierungs-Monitoring fehlgeschlagen: %s", e)


def _alarm_mail(anzahl: int, schwelle: int) -> None:
    if not _env_bool("KI_MAIL_ENABLED", False):
        return
    try:
        from . import mail
        mail.sende_mail(
            os.environ.get("KI_RL_ALERT_MAIL_TO", "info@julyve.de"),
            "SECURITY_ALERT: Julyve AI Studio — viele Registrierungen",
            f"In der laufenden Stunde (UTC) wurden {anzahl} Registrierungen "
            f"erfasst (Schwelle {schwelle}).\n"
            f"Bitte Logs auf SECURITY_ALERT pruefen; ggf. "
            f"KI_CAPTCHA_ENABLED=true setzen.\n")
    except Exception as e:  # noqa: BLE001
        logger.warning("SECURITY_ALERT-Mail nicht versendet: %s", e)


# ---------------------------------------------------------------- Login

def _login_keys(request, email: str) -> tuple[str, str]:
    ip = limit_ip(request)
    return f"rl:login:ip:{ip}", f"rl:login:acct:{ip}:{_email_hash(email)}"


async def pruefe_login(request, email: str) -> None:
    """Vor dem Login: 429, wenn IP oder IP+Konto zu viele Fehlversuche haben.
    Zaehlt selbst nicht (record=False)."""
    if not enabled() or ist_ausgenommen(request):
        return
    limit = _env_int("KI_RL_LOGIN_FAIL_PER_15MIN", 10)
    ip = limit_ip(request)
    for regel, key in zip(("login_fail_ip", "login_fail_ip_account"),
                          _login_keys(request, email)):
        erlaubt, _anz, retry = await asyncio.to_thread(
            _window_sync, key, limit, 900, False)
        if not erlaubt:
            raise _429(regel, retry, ip, _dauer_text(retry))


async def login_fehlversuch(request, email: str) -> None:
    if not enabled() or ist_ausgenommen(request):
        return
    limit = _env_int("KI_RL_LOGIN_FAIL_PER_15MIN", 10)
    for key in _login_keys(request, email):
        await asyncio.to_thread(_window_sync, key, limit, 900, True)


async def login_erfolg(request, email: str) -> None:
    """Erfolgreicher Login setzt den IP+Konto-Zaehler zurueck."""
    if not enabled() or ist_ausgenommen(request):
        return
    await asyncio.to_thread(_delete_sync, _login_keys(request, email)[1])


async def pruefe_verify_resend(request, email: str) -> None:
    """Fuer einen kuenftigen Resend-Endpunkt (derzeit nicht vorhanden)."""
    if not enabled() or ist_ausgenommen(request):
        return
    ip = limit_ip(request)
    limit = _env_int("KI_RL_VERIFY_RESEND_PER_HOUR", 3)
    erlaubt, _anz, retry = await asyncio.to_thread(
        _window_sync, f"rl:resend:{ip}:{_email_hash(email)}", limit, 3600, True)
    if not erlaubt:
        raise _429("verify_resend_per_hour", retry, ip, _dauer_text(retry))


# ---------------------------------------------------------------- Captcha

def captcha_enabled() -> bool:
    return _env_bool("KI_CAPTCHA_ENABLED", False)


def _captcha_key() -> bytes:
    key = os.environ.get("KI_CAPTCHA_HMAC_KEY", "").strip()
    if key:
        return key.encode("utf-8")
    # Fallback: stabil ueber alle Worker, aus dem JWT-Secret abgeleitet.
    from . import auth
    logger.warning("KI_CAPTCHA_HMAC_KEY nicht gesetzt — Schluessel wird aus "
                   "KI_JWT_SECRET abgeleitet (bitte eigenen Key setzen)")
    return hmac.new(auth.JWT_SECRET.encode("utf-8"), b"altcha-v1",
                    hashlib.sha256).digest()


def _sign(challenge: str) -> str:
    return hmac.new(_captcha_key(), challenge.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def captcha_challenge() -> dict:
    """ALTCHA-v1-kompatible Challenge (SHA-256, HMAC-signiert, mit Ablauf)."""
    maxnumber = _env_int("KI_CAPTCHA_MAXNUMBER", 100000)
    ttl = _env_int("KI_CAPTCHA_TTL_SECONDS", 300)
    salt = f"{secrets.token_hex(12)}?expires={int(time.time()) + ttl}"
    zahl = secrets.randbelow(maxnumber) + 1
    challenge = hashlib.sha256(f"{salt}{zahl}".encode("utf-8")).hexdigest()
    return {"algorithm": "SHA-256", "challenge": challenge,
            "maxnumber": maxnumber, "salt": salt,
            "signature": _sign(challenge)}


def _captcha_pruefen_sync(payload: str) -> str | None:
    """None = ok, sonst Ablehnungsgrund (nur fuers Log)."""
    try:
        data = json.loads(base64.b64decode(payload, validate=False))
        algo = str(data["algorithm"])
        challenge = str(data["challenge"])
        salt = str(data["salt"])
        signature = str(data["signature"])
        zahl = int(data["number"])
    except Exception:  # noqa: BLE001
        return "payload_ungueltig"
    if algo.upper() != "SHA-256" or zahl < 0:
        return "algorithmus"
    if not hmac.compare_digest(_sign(challenge), signature):
        return "signatur"
    teile = salt.split("?", 1)
    if len(teile) == 2:
        for par in teile[1].split("&"):
            k, _, v = par.partition("=")
            if k == "expires":
                try:
                    if int(v) < time.time():
                        return "abgelaufen"
                except ValueError:
                    return "expires_ungueltig"
    else:
        return "kein_ablauf"
    erwartet = hashlib.sha256(f"{salt}{zahl}".encode("utf-8")).hexdigest()
    if not hmac.compare_digest(erwartet, challenge):
        return "loesung_falsch"
    # Replay-Schutz: jede Challenge nur einmal einloesbar.
    ttl = _env_int("KI_CAPTCHA_TTL_SECONDS", 300) + 300
    if not _setnx_sync(f"captcha:used:{signature}", ttl):
        return "replay"
    return None


async def pruefe_captcha(request, payload: str | None) -> None:
    """Nur aktiv bei KI_CAPTCHA_ENABLED=true; sonst No-Op."""
    if not captcha_enabled():
        return
    grund = ("fehlt" if not payload
             else await asyncio.to_thread(_captcha_pruefen_sync, payload))
    if grund is not None:
        security_alert("captcha_rejected", ip=client_ip(request), grund=grund)
        raise HTTPException(400, MSG_CAPTCHA)
