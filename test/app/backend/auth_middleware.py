# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""FastAPI-Auth-Middleware: JWT-Validierung für /api/ Endpoints (§19.1).

Regeln:
- Alle /api/ Endpoints außer /api/auth/* und /api/health benötigen JWT —
  SOBALD mindestens ein User registriert ist.
- Ist users.json leer (Dev-Modus / frische Installation / Tests ohne
  Auth-Setup), läuft die App weiterhin ohne Auth wie bisher. So bleiben die
  bestehenden Tests ohne Auth-Fixture grün und das Frontend bricht nicht,
  bevor der erste Admin-Account existiert.
- /ws/collab/* bleibt wie bisher query-param-basiert (JWT im WS-Handshake
  würde ein separates Frontend-Protokoll erfordern, §19.1 ergänzt nur).
"""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import auth
from . import auth_oidc
from . import idm_sso

security = HTTPBearer(auto_error=False)

# Pfade, die NIE ein JWT benötigen (Registrierung, Login, Health, Meta).
# Forum-Lesen (GET) ist öffentlich — die Auth-Enforcement ist unten in dispatch()
# methoden-spezifisch auf GET/HEAD für /api/forum/ ausgeklammert.
_AUTH_FREI = (
    "/api/auth/",
    "/api/health",
    "/api/typen",
    "/api/stripe/webhook",
    # Kontaktformular (julyve.de /kontakt -> Website-API -> contact-submit):
    # oeffentliches Formular ohne Login; Eingabelasten werden AES-256-GCM
    # versiegelt + pseudonymisiert auditiert (action contact_form_submit).
    "/api/compliance/contact-submit",
    # Phase 2B Lightweight Internal CA: lesbares CA-Metadatum + Trust-Store-
    # Download (keine Geheimnisse im Root-Cert, public by design). Die
    # schreibende Provisionierung (/ca/provision) bleibt JWT-geschuetzt.
    "/api/compliance/ca-status",
    "/api/compliance/ca/services",
    "/api/compliance/ca/root-cert",
)

# Multi-Tenant Phase 2 (Task 2.2): Pfade, die NIE per API-Key erreichbar sind.
# Key-Verwaltung läuft ausschließlich per JWT (Session-Kontext) — nie per
# API-Key (self-referential: ein Key der Keys verwaltet = Eskalationspfad).
# MCP-Endpoints (/mcp/v1/*) pruefen mcp_enabled separat via
# pruefe_api_key_mcp() (unten, von den MCP-Routern aufgerufen).
_API_KEY_VERBOTEN = (
    "/api/auth/api-keys",
)


class AuthEnforcementMiddleware(BaseHTTPMiddleware):
    """Globale 401-Abwehr für /api/* sobald User existieren."""

    async def dispatch(self, request: Request, call_next):
        pfad = request.url.path
        if not pfad.startswith("/api/"):
            return await call_next(request)
        if any(pfad.startswith(f) for f in _AUTH_FREI):
            return await call_next(request)
        # Forum-Lesen (GET/HEAD) ist öffentlich, Schreiben erfordert JWT
        if pfad.startswith("/api/forum/") and request.method in ("GET", "HEAD"):
            return await call_next(request)
        # Dev-Modus: keine User registriert -> kein Auth erzwungen
        # (PG-Spur: lade_users() → lade_users_cache(); JSON-Spur: Live-Leser)
        if auth.dev_modus_aktiv():
            return await call_next(request)
        # Konzept v009 Kapitel 16 (BFF-Session): Ohne Bearer-Credential
        # fuehrt der aistudio_session-Cookie in die OIDC-BFF-Session — der
        # Callback haette nach dem IDM-Login sonst 401 an ALLEN API-Calls
        # (das Frontend speichert ja kein Rohtoken mehr).
        authz = request.headers.get("authorization") or ""
        schema, _, token = authz.partition(" ")
        if schema.lower() != "bearer" or not token:
            if await auth_oidc.session_user(request) is not None:
                return await call_next(request)
            return JSONResponse(
                {"detail": "Authorization: Bearer *** erforderlich"},
                status_code=401)
        try:
            # Phase 2 (Task 2.2): API-Keys ('jve_pat_…') und JWTs gehen
            # denselben Pfad — der Key verifiziert via SHA-256-Hash-Lookup
            # (expires_at + revoked_at geprüft in auth.verify_api_key()).
            if token.startswith(auth.API_KEY_PREFIX):
                if any(pfad.startswith(f) for f in _API_KEY_VERBOTEN):
                    return JSONResponse(
                        {"detail": "API-Key-Verwaltung erfordert JWT-Login "
                                   "(API-Keys dürfen keinen Key verwalten)"},
                        status_code=403)
                await auth.verify_api_key(token)
            else:
                try:
                    auth.verify_token(token)
                except auth.AuthFehler as hs_fehler:
                    # IDM-SSO (echtes SSO): RS256-JWT vom Julyve-IDM via JWKS
                    # validieren + User via email_bidx zuordnen. Kein
                    # IDM-Token bzw. IDM-Spalte abgewiesen ->originaler
                    # HS256-Fehler (bestehende Logik, Fallback-Regel).
                    if await idm_sso.resolve_idm_login(token) is None:
                        raise
        except auth.AuthFehler as e:
            return JSONResponse({"detail": str(e)}, status_code=401)
        return await call_next(request)


# -----------------------------------------------------------------------------
# Multi-Tenant Phase 1 (konzept_enterprise_workspaces_v3.md §2.2/§6.3, Task 1.7):
# Membership-Rolle → RLS-Rolle (app.current_user_role). Fällt auf users.rolle
# zurück, wenn keine Membership existiert (Legacy-User vor Migration).
# -----------------------------------------------------------------------------
_MEMBERSHIP_RLS_ROLLE = {
    "admin": "org_super_admin",
    "member": "domain_architect",
    "viewer": "viewer",
}


def rolle_aus_membership(membership_role: str | None, fallback: str) -> str:
    """Workspace-Membership-Rolle in die RLS-Rolle übersetzen (§6.3).

    admin → org_super_admin, member → domain_architect, viewer → viewer.
    Unbekannte/leere Rolle → fallback (users.rolle).
    """
    if membership_role:
        mapped = _MEMBERSHIP_RLS_ROLLE.get(str(membership_role).lower())
        if mapped:
            return mapped
    return fallback


async def _aktueller_user(credentials: HTTPAuthorizationCredentials | None,
                          request: Request | None = None,
                          verify_pflicht: bool = True) -> dict:
    """Dependency: aktueller User aus JWT ODER API-Key (Phase 2, Task 2.2).

    Konzept v009 Kapitel 16 (Task 2.3, Dual-Stack): Wird kein Bearer
    mitgeschickt, liest die Dependency die OIDC-BFF-Session aus dem
    aistudio_session-Cookie (auth_oidc.session_user) — der Callback legt
    sie nach dem IDM-Login an. Reihenfolge: Bearer (HS256/API-Key/IDM-RS256)
    vor Cookie-Session (Cookie gilt nur, wenn der Bearer fehlt bzw. ungueltig
    war). Im Dev-Modus (keine User registriert) gibt sie einen Fallback-User
    zurueck, damit bestehende Tests ohne Token weiterlaufen.

    Task 1.7: lädt zusätzlich die aktiven workspace_memberships und legt sie
    unter user["workspaces"] ab (Frontend wählt den Workspace, §6.1). Die
    wirksame Rolle pro Request bestimmt _set_rls_gucs aus der Membership des
    angefragten Workspace — nicht aus users.rolle.

    Task 2.2: Bearer-Token mit 'jve_pat_'-Prefix wird als API-Key behandelt
    (verify_api_key: Hash-Lookup, expires_at, revoked_at). Der Key-Proxy-User
    erbt die Membership-Rolle als users.rolle-Äquivalent, trägt den
    gebundenen Workspace unter user["workspaces"] und markiert sich als
    agentic (is_agent=True → Zero-Trust-Gate, Argon-Fix #5).
    """
    if credentials is None:
        # OIDC-BFF-Session zuerst prüfen (aistudio_session-Cookie -> Redis)
        # — bevor Dev-Modus-Fallback greift. Sonst ist bei fehlenden users.json
        # immer user_id="user" aktiv und BFF-User haben keinen Projekt-Zugriff.
        if request is not None:
            bff_user = await auth_oidc.session_user(request)
            if bff_user is not None:
                return bff_user
        if auth.dev_modus_aktiv():
            # Dev-Modus: anonymer User, kompatibel zu bisherigem "user"-Default
            return {"id": "user", "name": "user", "email": "",
                    "rolle": "admin"}
        raise HTTPException(401, "Authorization-Header fehlt")
    token = credentials.credentials
    try:
        if token.startswith(auth.API_KEY_PREFIX):
            info = await auth.verify_api_key(token)
            user = {
                "id": info["user_id"],
                "name": info.get("name") or info.get("key_prefix") or "API-Key",
                "email": "",
                "rolle": info["role"],
                "auth_source": "api_key",
                "api_key_id": info.get("key_id"),
                "api_key_prefix": info.get("key_prefix"),
                # Konzept §3.1: Key = User-Proxy mit identischen Rechten, aber
                # Agent-Kontext (Zero-Trust-Gate; _set_rls_gucs setzt
                # app.is_agentic_session=true → Mutationen an APPROVED-Knoten
                # landen als Draft statt direkt).
                "is_agent": True,
                "workspaces": [{
                    "workspace_id": info["workspace_id"],
                    "role": info["role"],
                    "mcp_enabled": info["mcp_enabled"],
                }],
            }
            return user
        try:
            user = await auth.get_user(token)
        except auth.AuthFehler as hs_fehler:
            # IDM-SSO: RS256-IDM-Access-Token via JWKS + email_bidx-Mapping.
            # Sonst: bestehende Logik (originaler AuthFehler als 401).
            idm_user = await idm_sso.resolve_idm_login(token)
            if idm_user is None:
                raise HTTPException(401, str(hs_fehler))
            user = idm_user
    except auth.AuthFehler as e:
        raise HTTPException(401, str(e))
    # Missbrauchsschutz (v010 §18.11 C.3): Unverifizierte Accounts duerfen
    # keine KI-/Fachfunktionen nutzen. NUR explizit verified=False blockt
    # (IDM-/BFF-/API-Key-User ohne Feld bleiben unberuehrt); /api/auth/* bleibt
    # erreichbar (Profil, Verifizierung).
    if verify_pflicht and user.get("verified") is False and not (
            request is not None
            and request.url.path.startswith("/api/auth/")):
        raise HTTPException(403, "Bitte E-Mail bestätigen")
    # Task 1.7: Memberships laden (best-effort — Fehler dürfen Requests
    # nicht killen; _set_rls_gucs fällt dann auf users.rolle zurück).
    if auth._pg_aktiv() and _ist_uuid(str(user.get("id", ""))):
        try:
            from . import database
            user["workspaces"] = await database.workspace_memberships_eines_users(
                user["id"])
        except Exception:  # noqa: BLE001 — best-effort
            user["workspaces"] = []
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    request: Request = None,
) -> dict:
    """FastAPI-Dependency (siehe _aktueller_user). Unverifizierte Accounts
    (verified=False) bekommen 403 \"Bitte E-Mail bestätigen\"."""
    return await _aktueller_user(credentials, request, True)


async def get_current_user_profil(
    credentials: HTTPAuthorizationCredentials | None,
) -> dict:
    """Wie get_current_user, aber OHNE Verifizierungs-Pflicht — nur fuer die
    /api/auth/me-Handler (Profil/Status eines noch unverifizierten Users)."""
    return await _aktueller_user(credentials, None, False)


# ---------------------------------------------------------------- MCP-Gate (Task 2.2)

async def pruefe_api_key_mcp(request: Request) -> dict | None:
    """API-Key-Kontext für /mcp/v1/*-Endpoints (mcp_enabled-Enforcement).

    Liefert {"user": …, "api_key_info": …} wenn ein jve_pat_-Bearer-Token
    vorhanden UND gültig war — sonst None (Caller fällt auf JWT/Anonym zurück).
    Wirft HTTPException 401 (ungültiger Key) bzw. 403 (mcp_enabled=false),
    WENN ein API-Key vorliegt — der Key-Staat entscheidet, nicht der JWT-Pfad.
    """
    authz = request.headers.get("authorization") or ""
    schema, _, token = authz.partition(" ")
    if schema.lower() != "bearer" or not token \
            or not token.startswith(auth.API_KEY_PREFIX):
        return None
    try:
        info = await auth.verify_api_key(token)
    except auth.AuthFehler as e:
        raise HTTPException(401, str(e))
    if not info.get("mcp_enabled"):
        raise HTTPException(
            403, "Dieser API-Key hat keinen MCP-Zugriff "
                 "(mcp_enabled=false — beim Erstellen aktivieren)")
    user = {
        "id": info["user_id"],
        "name": info.get("name") or info.get("key_prefix") or "API-Key",
        "email": "",
        "rolle": info["role"],
        "subscription": {},
        "auth_source": "api_key",
        "api_key_id": info.get("key_id"),
        "api_key_prefix": info.get("key_prefix"),
        "is_agent": True,
        "workspaces": [{
            "workspace_id": info["workspace_id"],
            "role": info["role"],
            "mcp_enabled": True,
        }],
    }
    return {"user": user, "api_key_info": info}


def _ist_uuid(wert) -> bool:
    """UUID-Check ohne Import-Zirkularität (auth.py kennt keine uuid-Bib)."""
    import uuid as _uuid
    if not isinstance(wert, str):
        return False
    try:
        _uuid.UUID(wert)
        return True
    except ValueError:
        return False


def user_id(user: dict = Depends(get_current_user)) -> str:
    """Hilfs-Dependency: nur die User-ID als String."""
    return user["id"]
