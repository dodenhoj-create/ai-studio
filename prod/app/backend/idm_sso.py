# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""IDM-SSO: Julyve-IDM als Identity Provider neben dem Studio-HS256-Login.

Phase "echtes SSO": Das AI Studio vertraut IDM-Access-Tokens (OIDC,
RS256) NEBEN seinen eigenen HS256-Session-JWTs (auth.verify_token).

Funktionsweise:
  1. validate_idm_token(): RS256-JWT gegen das IDM-JWKS
     (KI_IDM_JWKS_URL, z.B. http://host.docker.internal:8090/api/auth/jwks)
     pruefen - Signatur, exp, iss (KI_IDM_ISSUERS, z.B.
     "http://localhost:8090" fuer Test / "http://localhost:8091" fuer
     Prod) und typ=='access' (Refresh-/ID-Tokens sind kein Login).
  2. login_via_idm(): Claims -> Studio-User ueber die Email. Mapping-Regel:
     GLEICHE EMAIL (email_bidx-Blind-Index der users-Tabelle) =
     GLEICHER USER. Unbekannte Emails werden mit KI_IDM_AUTO_PROVISION
     (Default true) automatisch provisioniert (register()-Pfad, inkl.
     best-effort Workspace-Erstellung; IDM-Rolle admin/user/viewer ->
     admin/editor/viewer).
  3. Fallback-Regel: IDM nicht erreichbar oder Token ungueltig ->
     IdmFehler; die Caller (auth_middleware) fallen auf die bestehende
     auth.py-Logik zurueck (kein Betriebsbruch).

Ein geloester IDM-Login liefert ein studio-eigenes HS256-Session-JWT
(auth._erstelle_token) - das Frontend merkt nichts vom Token-Wechsel.
"""
from __future__ import annotations

import logging
import os
import secrets
import time

import httpx
from jose import jwk as jose_jwk
from jose import jwt as jose_jwt

from . import auth

logger = logging.getLogger(__name__)

IDM_JWKS_URL = os.environ.get("KI_IDM_JWKS_URL", "").strip()
IDM_VERIFY_URL = os.environ.get("KI_IDM_VERIFY_URL", "").strip()
IDM_ISSUERS = [s.strip() for s in (os.environ.get("KI_IDM_ISSUERS", "") or "")
               .split(",") if s.strip()]
_IDM_TIMEOUT = float(os.environ.get("KI_IDM_TIMEOUT_SECONDS", "3"))
_IDM_AUTO_PROVISION = os.environ.get("KI_IDM_AUTO_PROVISION", "true") \
    .strip().lower() in ("1", "true", "yes", "on")
# Revocation-Konsistenz (Fix 2 des IDM): nach der Rs256-Pruefung fragt das
# Studio das IDM (/api/auth/verify) ob der JTI noch gilt - ein Leaver
# verliert damit AUCH den Studio-Zugriff sofort. IDM-Verbindungsfehler
# sind hier fail-open (RS256-Ergebnis gilt), eine explizite 401-Antwort
# (= widerrufen) ist fail-closed.
_IDM_CHECK_VERIFY = (os.environ.get("KI_IDM_CHECK_VERIFY", "true")
                     .strip().lower() not in ("0", "false", "no", "off"))

# IDM-Rolle -> Studio-Rolle (users.rolle: admin/editor/viewer)
IDM_ROLLE_MAP = {"admin": "admin", "user": "editor", "viewer": "viewer"}

_JWKS_CACHE: dict | None = None
_JWKS_CACHE_ABGELAUFEN = 0.0
_JWKS_CACHE_TTL = 300.0
_VERIFY_CACHE: dict[str, tuple[float, bool]] = {}
_VERIFY_CACHE_TTL = 60.0


class IdmFehler(Exception):
    """IDM-SSO nicht anwendbar (Konfig / Erreichbarkeit / Token ungueltig)."""
    pass


def sind_idm_tokens_aktiv() -> bool:
    """Ist der IDM-Spalte konfiguriert (JWKS-URL + akzeptierte Issuer)?"""
    return bool(IDM_JWKS_URL and IDM_ISSUERS)


def ist_idm_token(token: str) -> bool:
    """Heuristik ueber den UNVERIFIZIERTEN iss-Claim (keine Signatur-Trust -
    nur Routing-Entscheidung zwischen HS256-Spur und IDM-Spalte)."""
    try:
        claims = jose_jwt.get_unverified_claims(token)
    except Exception:
        return False
    return str(claims.get("iss") or "") in IDM_ISSUERS


async def _jwks() -> dict:
    """JWKS holen (httpx, Cache TTL 300s). Raise IdmFehler bei Ausfall."""
    global _JWKS_CACHE, _JWKS_CACHE_ABGELAUFEN
    if _JWKS_CACHE is not None and time.time() < _JWKS_CACHE_ABGELAUFEN:
        return _JWKS_CACHE
    try:
        async with httpx.AsyncClient(timeout=_IDM_TIMEOUT) as client:
            response = await client.get(IDM_JWKS_URL)
            response.raise_for_status()
            data = response.json()
    except Exception as error:
        raise IdmFehler(
            f"IDM-JWKS nicht erreichbar ({IDM_JWKS_URL}): "
            f"{type(error).__name__}: {error}") from error
    if not isinstance(data, dict) or not data.get("keys"):
        raise IdmFehler("IDM-JWKS ungueltig-Format (keys fehlt)")
    _JWKS_CACHE = data
    _JWKS_CACHE_ABGELAUFEN = time.time() + _JWKS_CACHE_TTL
    return data


async def validate_idm_token(token: str) -> dict:
    """IDM-Access-Token (RS256) gegen das IDM-JWKS verifizieren -> Claims.

    Checks: JWKS-Kid-Match, RS256-Signatur, exp (jose), iss (whitelist),
    typ == 'access' (Refresh-/ID-Tokens authentifizieren nicht).
    Raises: IdmFehler.
    """
    if not sind_idm_tokens_aktiv():
        raise IdmFehler("IDM-SSO nicht konfiguriert "
                        "(KI_IDM_JWKS_URL / KI_IDM_ISSUERS fehlen)")
    try:
        kopf = jose_jwt.get_unverified_header(token)
    except Exception as error:
        raise IdmFehler(f"ungueltiges JWT-Format: {error}") from error
    keys = (await _jwks()).get("keys", [])
    kid = kopf.get("kid")
    jwk_dict = next((k for k in keys if k.get("kid") == kid), None)
    if jwk_dict is None and not kid and keys:
        jwk_dict = keys[0]  # Single-Key-JWKS ohne kid
    if jwk_dict is None:
        raise IdmFehler("kein passender JWKS-Key (kid unbekannt)")
    try:
        key = jose_jwk.construct(jwk_dict)
        claims = jose_jwt.decode(
            token, key, algorithms=["RS256"],
            options={"verify_aud": False, "verify_exp": True,
                     "verify_iss": False})
    except Exception as error:
        global _JWKS_CACHE_ABGELAUFEN
        _JWKS_CACHE_ABGELAUFEN = 0.0  # evtl. rotierter Key: Cache verwerfen
        raise IdmFehler(f"IDM-Token ungueltig: {error}") from error
    if claims.get("iss") not in IDM_ISSUERS:
        raise IdmFehler(f"fremder Issuer: {claims.get('iss')}")
    if str(claims.get("typ") or "") != "access":
        raise IdmFehler("falscher Token-Typ (IDM access-token erwartet)")
    if not await _token_bei_idm_gueltig(claims, token):
        raise IdmFehler("token widerrufen (JML Leave, idm.revoked)")
    return claims


async def _token_bei_idm_gueltig(claims: dict, token: str) -> bool:
    """IDM-Revocation nachfragen (KI_IDM_CHECK_VERIFY, Default true):
    GET /api/auth/verify mit dem Bearer — 401 = widerrufen. Cache 60s
    je JTI; Verbindungsfehler sind fail-open (RS256-Ergebnis gilt)."""
    global _VERIFY_CACHE
    if not _IDM_CHECK_VERIFY:
        return True
    if not IDM_VERIFY_URL:
        return True  # Verify-Endpoint nicht konfiguriert: nur JWKS-Spur
    jti = str(claims.get("jti") or "")
    jetzt = time.time()
    zwischengespeichert = _VERIFY_CACHE.get(jti)
    if jti and zwischengespeichert and zwischengespeichert[0] > jetzt:
        return zwischengespeichert[1]
    try:
        async with httpx.AsyncClient(timeout=_IDM_TIMEOUT) as client:
            response = await client.get(
                IDM_VERIFY_URL,
                headers={"Authorization": f"Bearer {token}"})
        gueltig = response.status_code == 200
        details = response.status_code
    except Exception as fehler:
        logger.warning("IDM-Verify nicht erreichbar (fail-open, RS256 gilt): %s",
                       fehler)
        gueltig, details = True, "unreachable"
    if jti:
        # Cache begrenzen (einfach): bei > 5000 Eintraegen alles raushauen.
        if len(_VERIFY_CACHE) > 5000:
            _VERIFY_CACHE.clear()
        _VERIFY_CACHE[jti] = (jetzt + _VERIFY_CACHE_TTL, gueltig)
    logger.info("IDM-Verify: jti=%s gueltig=%s (%s)",
                jti[:8] + "..." if jti else "-", gueltig, details)
    return gueltig


def _studio_rolle(idm_rolle) -> str:
    return IDM_ROLLE_MAP.get(str(idm_rolle or "").strip().lower(), "editor")


async def login_via_idm(claims: dict) -> dict:
    """IDM-Claims -> Studio-Session {token, user, auth_source}.

    Mapping via Email: get_user_by_email nutzt den email_bidx-Blind-Index
    (Migration 0020) - gleiche Email = gleicher Studio-User. Nicht
    bekannte Emails: Auto-Provisioning (register-Pfad; IDM-Rolle gemappt,
    verified best-effort auf true, Workspace kommt aus register()).
    """
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise IdmFehler("IDM-Token ohne Email-Claim")
    existing = await auth.get_user_by_email(email)
    if existing:
        idm_name = str(claims.get("name") or "").strip()
        if idm_name and idm_name != existing.get("name"):
            # IDM ist Master fuer den Anzeigename (best-effort).
            try:
                await auth.update_user_felder(existing["id"], {"name": idm_name})
                existing["name"] = idm_name
            except Exception:
                logger.debug("IDM-Name-Sync fehlgeschlagen", exc_info=True)
        return {"token": auth._erstelle_token(existing),
                "user": auth._user_ohne_hash(existing), "auth_source": "idm"}

    if not _IDM_AUTO_PROVISION:
        raise IdmFehler(f"kein Studio-User fuer {email} "
                        "(KI_IDM_AUTO_PROVISION=false)")
    name = str(claims.get("name") or "").strip() or email
    try:
        result = await auth.register(
            name=name, email=email, password=secrets.token_urlsafe(24),
            rolle=_studio_rolle(claims.get("role")))
    except auth.AuthFehler as error:
        # Race/Duplikat: nachladen falls inzwischen existiert.
        existing = await auth.get_user_by_email(email)
        if not existing:
            raise IdmFehler(
                f"IDM-Provisionierung fehlgeschlagen: {error}") from error
    else:
        if result.get("token"):
            # verified-Spur: Token + User kommen direkt aus register().
            return {"token": result["token"], "user": result["user"],
                    "auth_source": "idm"}
        # Mail-Spur: Provisionierung bleibt unverified - aktivieren.
        existing = await auth.get_user_by_email(email)
        if existing and not existing.get("verified", False):
            await auth.update_user_felder(
                existing["id"], {"verified": True, "verify_token": None})
    existing = await auth.get_user_by_email(email)
    if existing is None:
        raise IdmFehler("IDM-Provisionierung: User nach Anlegen unauffindbar")
    return {"token": auth._erstelle_token(existing),
            "user": auth._user_ohne_hash(existing), "auth_source": "idm"}


async def resolve_idm_login(token: str) -> dict | None:
    """Bequemer Einpunkt fuer Middleware/Endpoints: IDM-Bearer -> Studio-User
    (ohne Studio-Token). None, wenn kein IDM-Token / IDM-Spalte abgewiesen
    (Caller fallen auf die bestehende auth.py-Logik zurueck)."""
    if not (sind_idm_tokens_aktiv() and ist_idm_token(token)):
        return None
    try:
        claims = await validate_idm_token(token)
        ergebnis = await login_via_idm(claims)
    except IdmFehler as fehler:
        logger.warning("IDM-SSO abgewiesen: %s", fehler)
        return None
    except auth.AuthFehler as fehler:
        logger.warning("IDM-SSO-User-Zuordnung fehlgeschlagen: %s", fehler)
        return None
    user = dict(ergebnis.get("user") or {})
    user["auth_source"] = "idm"
    return user
