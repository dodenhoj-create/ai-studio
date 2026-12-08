# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""IDM-Invite-Proxy (Konzept v009 Kapitel 15): Public Accept/Verify-Fassade.

Das Frontend ruft NUR das Studio-Backend an (same-origin); dieses delegiert
per S2S (X-Idm-Service-Key) an das IDM:

  GET  /api/auth/invite/verify?token=...   -> IDM GET  /api/auth/invite/verify
  POST /api/auth/invite/accept             -> IDM POST /api/auth/invite/accept
       + resolve_idm_login() (Studio-Session via IDM RS256; idm_sso.py
         auto-provisioniert den Studio-User beim ersten Aufruf)
       + Membership-Mapping-Sync (IDM-UserId -> Studio-UserId)

KMS-Boundary (Gemini-Validierung): Das Studio-Backend liest NIE PII-Klartext
und schreibt NIE users — alle Schreibpfade laufen ueber den IDM-Endpoint
POST /api/users/jml/join-invite; der KMS-PII-Key liegt nur im IDM.

Rate-Limits:
  /accept: 10 Requests/Minute pro IP (Konzept 15.8.4)
  /verify: 30 Requests/Minute pro IP (Pre-Verify, invalidiert niemals)
"""
from __future__ import annotations

import logging
import os
import time

import httpx
from fastapi import APIRouter, Body, HTTPException, Request

from .. import database
from ..idm_sso import IdmFehler, login_via_idm, validate_idm_token
from .. import auth as _auth

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/invite", tags=["ws-invite-proxy"])

IDM_INTERNAL_URL = os.environ.get("KI_IDM_INTERNAL_URL",
                                  "http://host.docker.internal:8090").rstrip("/")
IDM_SERVICE_KEY = os.environ.get("KI_IDM_SERVICE_KEY", "").strip()
_TIMEOUT = float(os.environ.get("KI_IDM_TIMEOUT_SECONDS", "8"))

_RL: dict[str, list[float]] = {}


def _rate_limit(schluessel: str, anzahl: int, sekunden: int) -> None:
    jetzt = time.time()
    liste = [t for t in _RL.get(schluessel, []) if jetzt - t < sekunden]
    if len(liste) >= anzahl:
        _RL[schluessel] = liste
        retry = int(sekunden - (jetzt - liste[0])) or 1
        raise HTTPException(status_code=429,
                            detail=f"ERR_RATE_LIMITED (Retry-After {retry}s)",
                            headers={"Retry-After": str(retry)})
    liste.append(jetzt)
    _RL[schluessel] = liste
    if len(_RL) > 5000:
        _RL.clear()
        _RL[schluessel] = liste


def _ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0]
    return forwarded.strip() or (request.client.host if request.client else "unknown")


def _kann_idm() -> bool:
    return bool(IDM_SERVICE_KEY)


async def _idm_forward(methode: str, pfad: str, *,
                       payload: dict | None = None,
                       params: dict | None = None,
                       bearer_weiterleitung: str | None = None) -> dict:
    """S2S-Weiterleitung an das IDM (Service-Key) — Exceptions -> Studio-4xx."""
    if not _kann_idm():
        raise HTTPException(
            503, "Einladungs-Dienst nicht konfiguriert "
                 "(KI_IDM_SERVICE_KEY fehlt)")
    headers = {"X-Idm-Service-Key": IDM_SERVICE_KEY}
    if bearer_weiterleitung:
        headers["Authorization"] = bearer_weiterleitung
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            response = await client.request(
                methode, f"{IDM_INTERNAL_URL}{pfad}",
                json=payload, params=params, headers=headers)
    except Exception as fehler:  # erreichbarkeit
        logger.error("IDM-Invite-Call fehlgeschlagen (%s%s): %s",
                     methode, pfad, fehler)
        raise HTTPException(
            502, "Identity-Backend nicht erreichbar (IDM)") from fehler
    if response.status_code >= 400:
        detail = None
        try:
            body = response.json()
            detail = body.get("detail", body) if isinstance(body, dict) else body
        except Exception:
            detail = response.text[:200]
        # IDM-4xx 1:1 durchreichen (ERR_*-Codes bleiben am Client lesbar)
        raise HTTPException(response.status_code, detail)
    try:
        return response.json()
    except Exception as fehler:
        raise HTTPException(502, "IDM-Antwort unlesbar") from fehler


@router.get("/verify")
async def invite_verify(request: Request, token: str = ""):
    """Pre-Verify: masked_email + requires_password_setup (GET invalidiert
    den Token NIEMALS — Einloesung passiert nur beim POST /accept)."""
    _rate_limit("verify:" + _ip(request), 30, 60)
    if not token:
        raise HTTPException(422, "Token erforderlich")
    return await _idm_forward("GET", "/api/auth/invite/verify",
                              params={"token": token})


@router.post("/accept")
async def invite_accept(request: Request,
                        payload: dict = Body(default=None)):
    """Token einloesen + Passwort setzen (Pfad A) bzw. Pfad-B-Bestaetigung.

    Nach IDM-Aktivierung: resolve_idm_login() (RS256-Pruefung + Studio-
    Provisionierung via bestehendem idm_sso-Mechanismus) und Mapping-Sync
    der Membership (IDM-UserId -> Studio-UserId). Response enthaelt eine
    studio-eigene Session (token + user) mit der das Frontend direkt in
    den Ziel-Workspace navigieren kann.
    """
    _rate_limit("accept:" + _ip(request), 10, 60)
    body = payload or {}
    idm_ergebnis = await _idm_forward(
        "POST", "/api/auth/invite/accept", payload={
            "token": str(body.get("token") or ""),
            "password": str(body.get("password") or ""),
            "name": body.get("name") or None,
        })
    access_token = str(idm_ergebnis.get("access_token") or "")
    studio_session = None
    if access_token:
        # Studio-Session: RS256 verifizieren (JWKS + IDM-Revocation) und die
        # bestehende login_via_idm-Spur nutzen (Email-Mapping + Auto-Provision
        # inkl. Session-JWT). resolve_idm_login liefert bewusst KEIN Token
        # (Middleware-Spur) — hier ist die Token-Ausstellung Teil der
        # Accept-Antwort, damit das Frontend direkt in den Workspace kann.
        try:
            claims = await validate_idm_token(access_token)
            studio_session = await login_via_idm(claims)
        except (IdmFehler, _auth.AuthFehler) as fehler:
            logger.warning("Invite-Accept: Studio-Session fuer IDM-User %s "
                           "konnte nicht aufgebaut werden: %s",
                           str(idm_ergebnis.get("user_id"))[:10], fehler)
    # Membership-Mapping: IDM-UserId -> Studio-UserId (nach der Provisionierung).
    if studio_session and idm_ergebnis.get("member_id"):
        studio_user = dict(studio_session.get("user") or {})
        await database.workspace_membership_mapping_sync(
            str(idm_ergebnis.get("member_id")),
            str(idm_ergebnis.get("user_id") or ""),
            str(studio_user.get("id") or ""))
    return {
        "status": idm_ergebnis.get("status", "active"),
        "member_id": idm_ergebnis.get("member_id"),
        "workspace_id": idm_ergebnis.get("workspace_id"),
        "workspace_name": idm_ergebnis.get("workspace_name"),
        "role": idm_ergebnis.get("role"),
        "token": (studio_session or {}).get("token"),
        "user": (studio_session or {}).get("user"),
    }
