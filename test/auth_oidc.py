"""Julyve AI Studio — OIDC Authorization-Code-Flow Client (BFF-Pattern).

Konzept v009 Kapitel 16 (zentraler SSO-Session-Broker), Abschnitt 16.5.1:
Das Studio fuehrt KEIN eigenes Login-Formular mehr aus (AD-v009-01) —
/api/auth/login erzeugt state/nonce/PKCE und leitet zum zentralen IDM
authorize weiter. Der /api/auth/callback tauscht den Code SERVERSEITIG
gegen id_token/access_token/refresh_token, verifiziert das id_token gegen
das IDM-JWKS (RS256, inkl. nonce) und legt die lokale Studio-BFF-Session in
Redis ab (studio_sess:{id}, opaker Cookie aistudio_session — rohe Tokens
verlassen das Server-Netzwerk nie).

Sicherheitsmechanik (Konzept 16.5.1/16.8):
- Fix 3 (Login-CSRF): state zusaetzlich als HttpOnly-Cookie
  aistudio_oidc_state an den Browser gebunden; der Callback gleicht
  Cookie-Wert und Query-Parameter konstantzeit gleich ab.
- Fix 4 (DoS-/Socket-Schutz): EIN globaler httpx.AsyncClient (Lifespan),
  JWKS-Refresh mit globalem Cooldown (max. 1Versuch/min bei unbekanntem kid,
  Timer wird vor dem Call gesetzt).
- Back-Channel-Logout (RFC 8959): Index studio_sid_index:{sid} -> Session-IDs;
  der Endpunkt /api/auth/backchannel-logout terminiert alle Sessions einer
  IDM-Master-Session.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
import redis.asyncio as aioredis
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from jose import JWTError
from jose import jwk as jose_jwk
from jose import jwt as jose_jwt

from . import auth, database, idm_sso

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth-oidc"])

# --------------------------------------------------------------- Settings
IDM_PUBLIC_URL = os.environ["OIDC_IDM_PUBLIC_URL"]  # Fail-fast: KeyError wenn fehlt
# S2S-Ziele laufen ueber das interne Netz.
IDM_INTERNAL_URL = (os.environ.get("OIDC_IDM_INTERNAL_URL", "")
                    or os.environ.get("KI_IDM_INTERNAL_URL", ""))
if not IDM_INTERNAL_URL:
    raise RuntimeError("OIDC_IDM_INTERNAL_URL or KI_IDM_INTERNAL_URL is missing!")
IDM_ISSUER = os.environ["OIDC_ISSUER"]  # Fail-fast
CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "aistudio")
CLIENT_SECRET = os.environ["OIDC_CLIENT_SECRET"]  # Fail-fast
REDIRECT_URI = os.environ["OIDC_REDIRECT_URI"]  # Fail-fast
POST_LOGOUT_REDIRECT_URI = os.environ["OIDC_POST_LOGOUT_REDIRECT_URI"]  # Fail-fast
SCOPE = os.environ.get("OIDC_SCOPE", "openid profile email roles workspaces")
SESSION_COOKIE = os.environ.get("OIDC_SESSION_COOKIE", "aistudio_session")
STATE_COOKIE = os.environ.get("OIDC_STATE_COOKIE", "aistudio_oidc_state")
SESSION_TTL = int(os.environ.get("OIDC_SESSION_TTL_SECONDS", "86400"))  # 24h
STATE_TTL = int(os.environ.get("OIDC_STATE_TTL_SECONDS", "300"))        # 5 min
COOKIE_SECURE = os.environ.get("OIDC_COOKIE_SECURE", "true").strip().lower() \
    in ("1", "true", "yes", "on")
# DoS-Schutz JWKS (Fix 4): max. 1 Refetch pro Cooldown-Fenster unbek. kid.
JWKS_COOLDOWN = float(os.environ.get("OIDC_JWKS_COOLDOWN_SECONDS", "60"))
REDIS_URL = (os.environ.get("OIDC_REDIS_URL", "")
             or os.environ.get("REDIS_URL", "")
             or "redis://redis-queue-test:6379")

_HTTP_CLIENT: httpx.AsyncClient | None = None
_REDIS: aioredis.Redis | None = None

# JWKS In-Memory-Cache (kid -> JWK) + monotone Uhrzeit des letzten
# Refresh-VERSUCHS (Cooldown-Zeitgeber).
_jwks_cache: dict = {}
_jwks_last_refresh_attempt: float = 0.0


# ------------------------------------------------------------- Lifecycle
async def init_oidc_resources() -> None:
    """FastAPI-Startup: globaler httpx.AsyncClient + redis.asyncio-Client
    (Fix 4: KEINE Client-Instantiierung pro Request)."""
    global _HTTP_CLIENT, _REDIS
    if _HTTP_CLIENT is None:
        _HTTP_CLIENT = httpx.AsyncClient(timeout=5.0)
    if _REDIS is None:
        try:
            _REDIS = aioredis.from_url(
                REDIS_URL, decode_responses=True,
                socket_connect_timeout=3, socket_timeout=3)
            await _REDIS.ping()
            logger.info("OIDC-Session-Store bereit (%s)", REDIS_URL)
        except Exception as error:  # noqa: BLE001 — App startet auch ohne Redis
            logger.error("OIDC-Redis nicht erreichbar (%s): %s", REDIS_URL, error)
            _REDIS = None


async def close_oidc_resources() -> None:
    """FastAPI-Shutdown: Clients schliessen."""
    global _HTTP_CLIENT, _REDIS
    if _HTTP_CLIENT is not None:
        await _HTTP_CLIENT.aclose()
        _HTTP_CLIENT = None
    if _REDIS is not None:
        try:
            await _REDIS.aclose()
        except Exception:  # noqa: BLE001
            pass
        _REDIS = None


def _client_or_500() -> httpx.AsyncClient:
    if _HTTP_CLIENT is None:
        raise HTTPException(503, "OIDC-Client nicht initialisiert (Startup fehlt)")
    return _HTTP_CLIENT


def _redis_or_none() -> aioredis.Redis | None:
    return _REDIS


# ------------------------------------------------------------------ PKCE
def _generate_pkce_pair() -> tuple[str, str]:
    """PKCE code_verifier + S256 code_challenge (RFC 7636)."""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


# ------------------------------------------------------------------ JWKS
async def _refresh_jwks() -> bool:
    """Laedt das IDM-JWKS neu. Cooldown (Fix 4): GLOBAL max. 1Versuch pro
    Fenster — der Timer wird VOR dem HTTP-Call gesetzt, sodass auch
    fehlgeschlagene Versuche den Cooldown belegen. Rueckgabe False =
    Cooldown aktiv, KEIN Call ausgeloest."""
    global _jwks_cache, _jwks_last_refresh_attempt
    now = time.monotonic()
    if (now - _jwks_last_refresh_attempt) < JWKS_COOLDOWN:
        return False
    _jwks_last_refresh_attempt = now
    if _HTTP_CLIENT is None:
        return False
    resp = await _HTTP_CLIENT.get(f"{IDM_INTERNAL_URL}/api/auth/jwks")
    resp.raise_for_status()
    _jwks_cache = {k["kid"]: k for k in resp.json().get("keys", [])}
    return True


async def _jwks_key(kid: str) -> dict | None:
    """JWK zu einem kid — bei unbekanntem kid einmalig Refresh (Cooldown-
    geschuetzt), danach hart abweisen statt das IDM zu flooten."""
    if not _jwks_cache or kid not in _jwks_cache:
        try:
            await _refresh_jwks()
        except (httpx.HTTPError, Exception):  # noqa: BLE001 — IDM offline ok
            pass
    if kid not in _jwks_cache:
        return None
    return _jwks_cache[kid]


async def _verify_id_token(id_token: str, expected_nonce: str) -> dict:
    """RS256-Verifikation des id_tokens gegen das IDM-JWKS (iss, aud, exp,
    nonce) — Replay-Schutz via nonce (Konzept 16.8.1)."""
    try:
        header = jose_jwt.get_unverified_header(id_token)
    except JWTError as error:
        raise HTTPException(401, f"ungueltiges id_token-Format: {error}") from error
    kid = header.get("kid")
    jwk_dict = await _jwks_key(kid)
    if jwk_dict is None:
        raise HTTPException(401, "Unbekannter JWKS-Key (kid) — Cooldown/Unbekannt")
    key = jose_jwk.construct(jwk_dict)
    try:
        claims = jose_jwt.decode(
            id_token, key, algorithms=["RS256"],
            audience=CLIENT_ID, issuer=IDM_ISSUER)
    except JWTError as error:
        raise HTTPException(401, f"id_token ungueltig: {error}") from error
    if claims.get("nonce") != expected_nonce:
        raise HTTPException(401, "OIDC Nonce Mismatch (Replay-Verdacht)")
    return claims


async def _lokale_token_signatur(token: str) -> dict | None:
    """Nur Signatur+exp+iss gegen das JWKS pruefen (Fast-Path 0 ms Netzwerk,
    Konzept 16.6.3 Nr. 1) — fuer die BFF-Session pro Request. None bei
    ungueltig (Revocation wird NICHT pro Request nachgefragt: die BFF-Session
    ist die Autoritaet, Widerruf laeuft ueber Back-Channel-Logout)."""
    try:
        header = jose_jwt.get_unverified_header(token)
    except JWTError:
        return None
    if header.get("alg") != "RS256":
        return None
    jwk_dict = await _jwks_key(header.get("kid"))
    if jwk_dict is None:
        return None
    try:
        return jose_jwt.decode(
            token, jose_jwk.construct(jwk_dict), algorithms=["RS256"],
            options={"verify_aud": False, "verify_exp": True},
            issuer=IDM_ISSUER)
    except JWTError:
        return None


# --------------------------------------------------------------- Session
def _session_cookie_wert(value: str, max_age: int) -> dict:
    return {
        "key": SESSION_COOKIE, "value": value, "httponly": True,
        "secure": COOKIE_SECURE, "samesite": "lax", "max_age": max_age, "path": "/",
    }


def _state_cookie_wert(value: str) -> dict:
    return {
        "key": STATE_COOKIE, "value": value, "httponly": True,
        "secure": COOKIE_SECURE, "samesite": "lax", "max_age": STATE_TTL, "path": "/",
    }


async def _lade_session(session_id: str) -> dict | None:
    redis_client = _redis_or_none()
    if redis_client is None or not session_id:
        return None
    try:
        data = await redis_client.hgetall(f"studio_sess:{session_id}")
    except Exception as error:  # noqa: BLE001
        logger.warning("OIDC-Session-Lookup fehlgeschlagen: %s", error)
        return None
    return data or None


async def _loesche_session(session_id: str) -> None:
    redis_client = _redis_or_none()
    if redis_client is None or not session_id:
        return
    try:
        sess = await redis_client.hgetall(f"studio_sess:{session_id}")
        idm_sid = sess.get("idm_sid", "")
        if idm_sid:
            await redis_client.srem(f"studio_sid_index:{idm_sid}", session_id)
        await redis_client.delete(f"studio_sess:{session_id}")
    except Exception as error:  # noqa: BLE001
        logger.warning("OIDC-Session-Delete fehlgeschlagen: %s", error)


async def session_user(request: Request) -> dict | None:
    """BFF-Session -> Studio-User (fuer Middleware + get_current_user).

    Fast-Path (Konzept 16.6.3): Redis-Session vorhanden UND access_token
    signaturgueltig (lokal via JWKS) -> User-Dictionary aus der Session. Nur
    bei abgelaufenem access_token: Refresh gegen das IDM; scheitert der ->
    Session weg (Leaver/abgelaufen) und None (=> 401).
    """
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        return None
    sess = await _lade_session(session_id)
    if not sess:
        return None
    access_token = sess.get("access_token", "")
    if not access_token:
        return None

    claims = await _lokale_token_signatur(access_token)
    if claims is None:
        # Access-Token abgelaufen/ungueltig -> Refresh (Konzept 16.6.3 Nr. 2).
        if not await _refresh_session(session_id, sess):
            await _loesche_session(session_id)
            return None
        sess = await _lade_session(session_id) or {}
        access_token = sess.get("access_token", "")
        claims = await _lokale_token_signatur(access_token)
        if claims is None:
            await _loesche_session(session_id)
            return None

    if not sess.get("user_id"):
        return None
    return {
        "id": sess.get("user_id", ""),
        "name": sess.get("name", ""),
        "email": sess.get("email", ""),
        "rolle": sess.get("rolle", "viewer"),
        "auth_source": "oidc_bff",
        "idm_sid": sess.get("idm_sid", ""),
    }


async def _refresh_session(session_id: str, sess: dict) -> bool:
    """"refresh_token"-Grant gegen das IDM; invalid_grant (Leaver, abgelaufen)
    -> False (Session wird vom Aufrufer geloescht)."""
    refresh_token = sess.get("refresh_token", "")
    if not refresh_token or CLIENT_SECRET == "" or _HTTP_CLIENT is None:
        return False
    try:
        resp = await _HTTP_CLIENT.post(
            f"{IDM_INTERNAL_URL}/api/auth/token",
            data={
                "grant_type": "refresh_token",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": refresh_token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10.0)
    except httpx.HTTPError as error:
        logger.warning("OIDC-Refresh nicht erreichbar: %s", error)
        return False
    if resp.status_code != 200:
        logger.info("OIDC-Refresh abgelehnt (HTTP %s)", resp.status_code)
        return False
    payload = resp.json()
    redis_client = _redis_or_none()
    if redis_client is None:
        return False
    mapping = {"access_token": payload.get("access_token", "")}
    if payload.get("refresh_token"):
        mapping["refresh_token"] = payload["refresh_token"]
    await redis_client.hset(f"studio_sess:{session_id}", mapping=mapping)
    await redis_client.expire(f"studio_sess:{session_id}", SESSION_TTL)
    return bool(mapping["access_token"])


# --------------------------------------------------------------- Endpoints
@router.get("/login")
async def login_redirect(request: Request, return_to: str | None = None,
                         prompt: str | None = None):
    """Schritt 1: state/nonce/PKCE erzeugen, Temp-Handshake in Redis + state
    als HttpOnly-Cookie an den Browser binden, 302 zum IDM authorize."""
    if not CLIENT_SECRET:
        raise HTTPException(503, "OIDC nicht konfiguriert (OIDC_CLIENT_SECRET fehlt)")
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _generate_pkce_pair()

    # Open-Redirect-Schutz: nur relative Pfade (kein '//'-Protocol-Look).
    safe_return_to = return_to if (return_to and return_to.startswith("/")
                                    and not return_to.startswith("//")) else None

    # Localhost-Support: dynamische redirect_uri + unsecure Cookie (Fix für lokale Tests).
    request_host = str(request.base_url)
    is_localhost = "localhost" in request_host or "127.0.0.1" in request_host
    redirect_uri = (str(request.base_url).rstrip("/") + "/api/auth/callback"
                     if is_localhost else REDIRECT_URI)

    redis_client = _redis_or_none()
    if redis_client is not None:
        try:
            await redis_client.hset(f"oidc_state:{state}", mapping={
                "nonce": nonce,
                "code_verifier": code_verifier,
                "return_to": safe_return_to or "",
                "redirect_uri": redirect_uri,
            })
            await redis_client.expire(f"oidc_state:{state}", STATE_TTL)
        except Exception as error:  # noqa: BLE001
            logger.warning("OIDC-State-Store fehlgeschlagen: %s", error)

    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": redirect_uri,
        "scope": SCOPE,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    # Silent Authentication (Konzept v010 16.6.2a): prompt=none wird an den IDM
    # weitergereicht -> keine Master-Session => error=login_required statt
    # Login-Formular. Andere prompt-Werte werden NICHT durchgereicht.
    if prompt == "none":
        params["prompt"] = "none"
    response = RedirectResponse(  # Browser-Zug IMMER ueber den public URL
        f"{IDM_PUBLIC_URL}/api/auth/authorize?{urlencode(params)}",
        status_code=302)
    # Fix 3 (Login-CSRF): state zusaetzlich an den Browser binden.
    # Localhost: secure=False, damit der Cookie auch ueber HTTP gesendet wird.
    cookie_kwargs = _state_cookie_wert(state)
    if is_localhost:
        cookie_kwargs["secure"] = False
    response.set_cookie(**cookie_kwargs)
    return response


SILENT_AUTH_ERRORS = ("login_required", "interaction_required",
                      "consent_required")
SILENT_AUTH_MARKER = "sso=none"


def _mit_silent_marker(return_to: str) -> str:
    """return_to (relativer Pfad inkl. Query/Fragment) + Marker sso=none.
    Query-Parameter (z. B. plan=free) und Fragment bleiben erhalten."""
    from urllib.parse import parse_qsl, urlsplit
    safe = return_to if (return_to and return_to.startswith("/")
                         and not return_to.startswith("//")) else "/"
    parts = urlsplit(safe)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k != "sso"]
    query.append(("sso", "none"))
    target = parts.path or "/"
    target += "?" + urlencode(query)
    if parts.fragment:
        target += "#" + parts.fragment
    return target


async def _silent_auth_fehlgeschlagen(request: Request,
                                      state: str | None) -> RedirectResponse:
    """Callback bei prompt=none ohne IDM-Master-Session (error=login_required):
    State-Cookie/Handshake aufraeumen, KEINE Session setzen, 302 zurueck auf
    return_to + Marker sso=none (Frontend zeigt das lokale Formular und
    startet keine weitere Silent Auth - Loop-Schutz)."""
    return_to = ""
    cookie_state = request.cookies.get(STATE_COOKIE)
    if (state and cookie_state
            and secrets.compare_digest(cookie_state, state)):
        redis_client = _redis_or_none()
        if redis_client is not None:
            try:
                handshake = await redis_client.hgetall(f"oidc_state:{state}")
                return_to = (handshake or {}).get("return_to", "")
                await redis_client.delete(f"oidc_state:{state}")
            except Exception as error:  # noqa: BLE001
                logger.warning("OIDC-State-Cleanup fehlgeschlagen: %s", error)
    response = RedirectResponse(_mit_silent_marker(return_to), status_code=302)
    response.delete_cookie(STATE_COOKIE, path="/")
    return response


@router.get("/callback")
async def oidc_callback(request: Request, code: str | None = None,
                        state: str | None = None, error: str | None = None):
    """Schritt 2: Code gegen Tokens tauschen (S2S), id_token verifizieren,
    Studio-User mappen (bestehende JML-/Auto-Provisioning-Pfad von idm_sso),
    BFF-Session anlegen, Redirect /w/{workspace}/chat."""
    if error in SILENT_AUTH_ERRORS:
        return await _silent_auth_fehlgeschlagen(request, state)
    if error:
        raise HTTPException(400, f"IDM OIDC Fehler: {error}")
    if not code or not state:
        raise HTTPException(400, "OIDC Callback ohne code/state")

    # Fix 3: Cookie-Abgleich konstantzeit — ohne passenden Cookie-Besuch
    # wird der Callback mit 400 verworfen (Login-CSRF/Session-Fixation).
    cookie_state = request.cookies.get(STATE_COOKIE)
    if not cookie_state or not secrets.compare_digest(cookie_state, state):
        raise HTTPException(400, "OIDC State Mismatch (Cookie vs. Query) — "
                                 "Login-CSRF-Verdacht")

    redis_client = _redis_or_none()
    if redis_client is None:
        raise HTTPException(503, "OIDC-Session-Store nicht verfuegbar")
    handshake = await redis_client.hgetall(f"oidc_state:{state}")
    if not handshake:
        raise HTTPException(400, "Ungueltiger oder abgelaufener OIDC State")
    await redis_client.delete(f"oidc_state:{state}")  # One-Time-Use

    nonce = handshake.get("nonce", "")
    code_verifier = handshake.get("code_verifier", "")
    return_to = handshake.get("return_to", "")
    redirect_uri = handshake.get("redirect_uri") or REDIRECT_URI

    # Server-to-Server Token-Austausch (internes Netz, Fix 4: globaler Client)
    client = _client_or_500()
    token_resp = await client.post(
        f"{IDM_INTERNAL_URL}/api/auth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=10.0)
    if token_resp.status_code != 200:
        detail = token_resp.text[:200]
        raise HTTPException(401, f"Token-Austausch mit IDM fehlgeschlagen: {detail}")
    payload = token_resp.json()
    id_token = payload["id_token"]
    access_token = payload["access_token"]
    refresh_token = payload.get("refresh_token", "")

    # Kryptographische Verifikation des id_tokens (JWKS, nonce, aud, iss).
    claims = await _verify_id_token(id_token, expected_nonce=nonce)

    # Revocation-Check beim IDM (JML Leave wird auch OIDC-Sessions sofort
    # schlagen): idm_sso.validate_idm_token fragt /api/auth/verify nach.
    try:
        access_claims = await idm_sso.validate_idm_token(access_token)
    except idm_sso.IdmFehler as fehler:
        raise HTTPException(401, f"IDM-Access-Token abgewiesen: {fehler}") from fehler

    # Studio-User mappen (bestehender Pfad: email_bidx-Mapping +
    # Auto-Provisioning inkl. Workspace) — Konzept 16.7.3 Schritt 1.
    try:
        mapped = await idm_sso.login_via_idm(access_claims)
    except (idm_sso.IdmFehler, auth.AuthFehler) as fehler:
        raise HTTPException(401, f"Studio-User-Zuordnung fehlgeschlagen: {fehler}") from fehler
    user = dict(mapped.get("user") or {})

    studio_session_id = secrets.token_urlsafe(32)
    idm_sid = claims.get("sid", "")

    sess_mapping = {
        "sub": claims.get("sub", ""),
        "email": user.get("email") or claims.get("email", ""),
        "name": user.get("name") or claims.get("name", ""),
        "rolle": user.get("rolle", "viewer"),
        "user_id": str(user.get("id") or ""),
        "idm_sid": idm_sid,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "id_token": id_token,
        "studio_token": mapped.get("token", ""),
        "iat": str(int(time.time())),
    }
    await redis_client.hset(f"studio_sess:{studio_session_id}", mapping=sess_mapping)
    await redis_client.expire(f"studio_sess:{studio_session_id}", SESSION_TTL)

    # Back-Channel-Logout-Index: IDM-Master-Session -> Studio-Sessions.
    if idm_sid:
        await redis_client.sadd(f"studio_sid_index:{idm_sid}", studio_session_id)
        await redis_client.expire(f"studio_sid_index:{idm_sid}", SESSION_TTL)

    # Zielseite (Konzept Kapitel 02 v008): /w/{workspace_id}/chat.
    target = return_to if return_to else f"/w/{await _primares_workspace(user)}/chat"
    response = RedirectResponse(target, status_code=302)
    # Fix 3: Temp-State-Cookie verwerfen; BFF-Session-Cookie setzen.
    response.delete_cookie(STATE_COOKIE, path="/")
    response.set_cookie(**_session_cookie_wert(studio_session_id, SESSION_TTL))
    return response


async def _primares_workspace(user: dict) -> str:
    """Erster Workspace des Users (Memberships, PG-Spur) — Fallback 'ahd-prod'
    bzw. Root (dann waehlt das Frontend den Default)."""
    if auth._pg_aktiv():
        try:
            memberships = await database.workspace_memberships_eines_users(
                str(user.get("id") or ""))
            if memberships:
                ws = memberships[0].get("workspace_id") or memberships[0].get("slug")
                if ws:
                    return str(ws)
        except Exception as error:  # noqa: BLE001 — best-effort
            logger.debug("Primarer Workspace nicht ermittelbar: %s", error)
    return os.environ.get("OIDC_DEFAULT_WORKSPACE", "ahd-prod")


@router.get("/bff")
async def oidc_bff_me(request: Request):
    """Frontend-Boot: Session-Status aus dem BFF-Cookie ({user} oder 401).

    Bewusst /api/auth/bff (nicht /me): GET /api/auth/me ist bereits die
    bestehende HS256-Pruefung (auth.py) und darf nicht geschattet werden.

    v009: inkl. Workspaces (wie authMe) — der Workspace-Switcher im
    UserMenu braucht die Liste, um den WORKSPACE-Block zu rendern.
    """
    user = await session_user(request)
    if user is None:
        raise HTTPException(401, "keine gueltige OIDC-Session")
    # Workspaces laden (best-effort, wie auth_middleware.get_current_user).
    try:
        from . import auth as _auth, database as _db
        if _auth._pg_aktiv() and isinstance(user.get("id"), str) and len(user["id"]) >= 32:
            user["workspaces"] = await _db.workspace_memberships_eines_users(user["id"])
    except Exception:  # noqa: BLE001 — best-effort
        user["workspaces"] = []
    # Konzept v010 16.6.2a (Token-Regel OIDC-Modus): KEIN stateless Token
    # an das Frontend — die Session lebt ausschliesslich im httpOnly-Cookie.
    return {"user": user, "authentication": "oidc_bff"}


@router.api_route("/logout", methods=["GET", "POST"])
async def oidc_logout(request: Request):
    """Lokale BFF-Session terminieren + End-Session beim IDM (Single Logout,
    Konzept 16.6.3). Das IDM beendet die Master-Session und dispatched den
    Back-Channel-Logout an Website/Wiki/AI Studio."""
    session_id = request.cookies.get(SESSION_COOKIE)
    if session_id:
        await _loesche_session(session_id)
    response = RedirectResponse(
        f"{IDM_PUBLIC_URL}/api/auth/logout"
        f"?post_logout_redirect_uri={POST_LOGOUT_REDIRECT_URI}",
        status_code=302)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.post("/backchannel-logout")
async def backchannel_logout(request: Request):
    """RFC 8959: signierte logout_token (Feld logout_token, form-encoded)
    vom IDM -> alle Studio-Sessions dieser Master-Session (sid) loeschen.
    Bei invalidem Token trotzdem 200 mit error-Body (kein Retry-Loop)."""
    body = (await request.body()).decode("utf-8", "replace")
    from urllib.parse import parse_qs
    token_value = (parse_qs(body).get("logout_token") or [""])[0]
    if not token_value:
        return {"error": "logout_token missing"}

    try:
        header = jose_jwt.get_unverified_header(token_value)
        jwk_dict = await _jwks_key(header.get("kid"))
        if jwk_dict is None:
            raise JWTError("unbekannter kid")
        claims = jose_jwt.decode(
            token_value, jose_jwk.construct(jwk_dict), algorithms=["RS256"],
            audience=CLIENT_ID, issuer=IDM_ISSUER)
        events = claims.get("events") or {}
        if ("http://schemas.openid.net/event/backchannel-logout" not in events
                or claims.get("nonce") is not None):
            raise JWTError("kein Back-Channel-Logout-Token")
        sid = str(claims.get("sid") or "")
    except JWTError as error:
        logger.warning("Back-Channel-Logout-Token abgewiesen: %s", error)
        return {"error": "invalid_logout_token"}

    redis_client = _redis_or_none()
    if redis_client is None or not sid:
        return {"ok": True, "terminated": 0}
    try:
        session_ids = await redis_client.smembers(f"studio_sid_index:{sid}")
        terminated = 0
        pipeline = redis_client.pipeline()
        for session_id in session_ids:
            pipeline.delete(f"studio_sess:{session_id}")
            terminated += 1
        pipeline.delete(f"studio_sid_index:{sid}")
        await pipeline.execute()
        logger.info("Back-Channel-Logout: sid=%s -> %s Studio-Sessions geloescht",
                    sid, terminated)
        return {"ok": True, "terminated": terminated}
    except Exception as error:  # noqa: BLE001
        logger.warning("Back-Channel-Logout fehlgeschlagen: %s", error)
        return {"error": "store_unavailable"}
