# Kapitel 16 — Zentraler SSO-Session-Broker (IDM als Identity Provider fuer alle Julyve-Dienste)

**Objekt-ID:** `konzept-sso-16` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v010  
**Bezug:** `konzept-c4e3e9` (IDM-System), Kapitel 02 (UI-Konzept v008), Kapitel 04 (Multi-Tenant & RLS)

---

## 16.1 Problem und Ziel

### 16.1.1 Problemstellung: Fragmentierte Authentifizierungs-Landschaft
Die Julyve Enterprise AI Software-Factory besteht aus drei primären Nutzer-Diensten, die aktuell über drei inkompatible Authentifizierungsmechanismen abgesichert sind:

1. **Website (`julyve.de`):** Nutzt den OAuth2 Resource Owner Password Credentials Grant (Password Grant). Das Frontend nimmt Klartext-Credentials entgegen und sendet diese direkt an den IDM-Endpunkt `/api/auth/token`. Dies verstößt gegen moderne OAuth2-Sicherheitsstandards (RFC 9700 / OAuth 2.0 Security Best Current Practice), da der Client direkten Zugriff auf das Passwort hat. Zudem wird auf der IDM-Domain keine Browser-Session etabliert.
2. **Wiki (`wiki.julyve.de`):** Nutzt bereits den standardkonformen OIDC Authorization Code Flow mit dem Client `wiki`.
3. **AI Studio (`aistudio-test.julyve.de` / `aistudio.julyve.de`):** Besitzt eine vollständig isolierte, lokale Authentifizierung (`/api/auth/login`) gegen eine eigene Nutzer-Tabelle und stellt symmetrisch signierte HS256-JWTs aus. Das IDM lehnt diese Tokens korrekterweise mit `HTTP 401` ab, da das IDM ausschließlich asymmetrische RS256-Tokens (validierbar über IDM JWKS) akzeptiert.

**Konsequenzen des Ist-Zustands:**
* **Kein Single Sign-On (SSO):** Ein Wechsel von der Website in das AI Studio oder das Wiki erfordert eine erneute Eingabe der Zugangsdaten.
* **Duplizierte Identitäten & Drift:** JML-Prozesse (Joiner, Mover, Leaver) aus `konzept-c4e3e9` greifen nicht automatisch im AI Studio, da dieses nicht an die zentrale IDM-Datenbank (inkl. AES-256-GCM PII-Verschlüsselung und `email_bidx` Blind-Index) angebunden ist.
* **Erhöhte Angriffsfläche:** Drei verschiedene Login-Formulare und Session-Implementierungen müssen separat gewartet, gehärtet und auditiert werden.
* **Kein Single Logout (SLO):** Ein Logout im AI Studio beendet nicht die Sitzung im Wiki oder auf der Website.

### 16.1.2 Zielbild: IDM als zentraler SSO-Session-Broker
Das Julyve IDM (`julyve-idm-api:8090`, extern erreichbar unter `idm.julyve.de`) wird als alleiniger Identity Provider (IdP) und zentraler Session-Broker etabliert. 

Alle drei Dienste implementieren zwingend den **OIDC Authorization Code Flow mit PKCE (Proof Key for Code Exchange, RFC 7636)** als Confidential Clients:
1. **Keine lokalen Login-Masken:** Kein Dienst außer dem IDM rendert ein Eingabeformular für E-Mail und Passwort.
2. **Zentrale IDM-Session:** Das IDM verwaltet die Master-Session über ein `HttpOnly`-Cookie (`julyve_idm_sso`) auf seiner eigenen Domain.
3. **Server-Side Token Exchange:** Die Dienste empfangen nach erfolgreichem Login lediglich einen kurzlebigen Authorization Code über den Browser und tauschen diesen serverseitig (Backend-to-Backend über das interne Docker/Kubernetes-Netzwerk an `http://julyve-idm-api:8090`) gegen `id_token`, `access_token` und `refresh_token`.
4. **Nahtloses Session-Sharing:** Ist ein Nutzer an einem Dienst angemeldet, erkennt das IDM beim Aufruf eines zweiten Dienstes das bestehende `julyve_idm_sso`-Cookie und stellt ohne erneute Passwortabfrage (Silent Authentication) einen Authorization Code für den zweiten Dienst aus.

---

## 16.2 Aktuelle Auth-Flows (3 Dienste, 3 verschiedene Mechanismen)

Die folgende Übersicht dokumentiert die technische Divergenz der drei Dienste vor der Migration.

### 16.2.1 Ist-Zustand im Vergleich

| Merkmal | 1. Website (`julyve.de`) | 2. Wiki (`wiki.julyve.de`) | 3. AI Studio (`aistudio-test.julyve.de`) |
| :--- | :--- | :--- | :--- |
| **Auth-Protokoll** | OAuth2 Password Grant (Deprecated) | OIDC Authorization Code Flow | Lokale proprietäre Auth |
| **Login-UI** | Eigenes Formular auf `julyve.de` | Redirect zu IDM Login-UI | Eigenes Formular auf `aistudio-test.julyve.de` |
| **Auth-Endpunkt** | `POST idm:8090/api/auth/token` | `GET idm.julyve.de/oauth/authorize` | `POST aistudio/api/auth/login` |
| **Token-Signatur** | RS256 (vom IDM ausgestellt) | RS256 (vom IDM ausgestellt) | HS256 (lokales `JWT_SECRET` des AI Studios) |
| **User-Store** | IDM DB (`email_bidx`, AES-256-GCM) | IDM DB (via OIDC UserInfo) | Lokale AI Studio DB (Klartext-E-Mail) |
| **IDM-Session-Cookie** | Nein (API-Call ohne Browser-Redirect) | Ja (`julyve_idm_sso`) | Nein (IDM nicht involviert) |
| **SSO-Fähigkeit** | Keine | Ja (aktuell isoliert, da einziger OIDC-Client) | Keine (Tokens sind für IDM ungültig) |

### 16.2.2 Architektur-Diagramm: Ist-Zustand

```
+---------------------------------------------------------------------------------------------------+
|                                   IST-ZUSTAND: FRAGMENTIERTE AUTH                                 |
+---------------------------------------------------------------------------------------------------+

  [1. Website: julyve.de]                [2. Wiki: wiki.julyve.de]          [3. AI Studio: aistudio-test]
            |                                        |                                    |
  (A) User gibt Passwort                 (B) Redirect zu IDM                    (C) User gibt Passwort
      in Website-UI ein                      /oauth/authorize                       in Studio-UI ein
            |                                        |                                    |
            v                                        v                                    v
  POST /api/auth/token                   IDM prueft Session-Cookie              POST /api/auth/login
  (grant_type=password)                  & zeigt zentrale Login-UI              (Lokale Validierung)
            |                                        |                                    |
            +-------------------+--------------------+                                    |
                                |                                                         |
                                v                                                         v
              +-----------------------------------+                     +-----------------------------------+
              |      IDM (julyve-idm-api:8090)    |                     |        AI Studio Backend          |
              |  - Validiert gegen email_bidx     |                     |  - Validiert gegen lokale DB      |
              |  - Stellt RS256 JWT aus           |                     |  - Stellt HS256 JWT aus           |
              |  - PROBLEM (A): Kein SSO-Cookie   |                     |  - PROBLEM (C): Kein IDM-Bezug,   |
              |    im Browser bei Password Grant! |                     |    Token bei IDM 401 Unauthorized |
              +-----------------------------------+                     +-----------------------------------+
```

### 16.2.3 Schwachstellen-Analyse des Ist-Zustands
1. **Website (Password Grant):** Da der Request `POST /api/auth/token` vom Website-Backend (oder via Fetch aus dem Browser) direkt ausgeführt wird, findet kein Top-Level-Navigation-Redirect zum IDM statt. Das IDM kann somit kein First-Party-Session-Cookie auf der Domain `idm.julyve.de` setzen. Wechselt der Nutzer anschließend zum Wiki, muss er sich erneut einloggen.
2. **AI Studio (Eigene Auth):** Das AI Studio umgeht die in `konzept-c4e3e9` definierten Sicherheitsmechanismen (Migration 0020: PII-Verschlüsselung, RBAC-Entscheidungstabelle, JML-Leaver-Deaktivierung). Ein im IDM deaktivierter Nutzer ("Leaver") behält Zugriff auf das AI Studio, bis sein lokaler Account manuell gesperrt wird.

---

## 16.3 Ziel-Architektur (OIDC Authorization Code Flow fuer alle)

In der Ziel-Architektur agieren alle drei Dienste als OAuth 2.0 / OIDC **Confidential Clients**. Die Authentifizierung erfolgt ausschließlich über das IDM mittels Authorization Code Flow inkl. PKCE (S256).

### 16.3.1 Komponenten und Endpunkte des IDM
Das IDM (`julyve-idm-api:8090` intern, `https://idm.julyve.de` extern) stellt folgende standardisierte OIDC-Endpunkte bereit:

* **Discovery:** `GET https://idm.julyve.de/.well-known/openid-configuration`
* **Authorization Endpoint (Browser-Redirect):** `GET https://idm.julyve.de/oauth/authorize`
* **Token Endpoint (Server-to-Server):** `POST http://julyve-idm-api:8090/oauth/token`
* **UserInfo Endpoint (Server-to-Server):** `GET http://julyve-idm-api:8090/oauth/userinfo`
* **JWKS Endpoint (Server-to-Server):** `GET http://julyve-idm-api:8090/.well-known/jwks.json`
* **End-Session Endpoint (Browser-Redirect):** `GET https://idm.julyve.de/oauth/logout`

*Hinweis zur Netzwerk-Topologie:* Browser-Redirects (`authorize`, `logout`) müssen zwingend über die öffentliche FQDN `https://idm.julyve.de` laufen, damit der Browser das Cookie `julyve_idm_sso` korrekt zuordnet. Backend-zu-Backend-Aufrufe (`token`, `userinfo`, `jwks`) laufen performant und ohne öffentlichen TLS-Overhead direkt über das interne Container-Netzwerk via `http://julyve-idm-api:8090` (der `iss`-Claim im JWT bleibt dabei konsistent auf `https://idm.julyve.de` konfiguriert).

### 16.3.2 Sequenzdiagramm: Ziel-Architektur (Authorization Code Flow + PKCE)

```
+----------+                  +-------------------+                  +------------------------+
| Browser  |                  | Dienst-Backend    |                  | IDM (Session-Broker)   |
| (User)   |                  | (Website/Studio)  |                  | idm.julyve.de / :8090  |
+----+-----+                  +---------+---------+                  +-----------+------------+
     |                                  |                                        |
     | 1. Klick auf "Login"             |                                        |
     |    GET /auth/login               |                                        |
     +--------------------------------->|                                        |
     |                                  | 2. Generiere:                          |
     |                                  |    - state (CSRF-Token, 32 Byte)       |
     |                                  |    - nonce (Replay-Schutz)             |
     |                                  |    - code_verifier & code_challenge    |
     |                                  |    Speichere in Redis/Temp-Cookie      |
     |                                  |                                        |
     | 3. HTTP 302 Redirect zu IDM      |                                        |
     |    https://idm.julyve.de/oauth/authorize?client_id=...&code_challenge=... |
     |<---------------------------------+                                        |
     |                                                                           |
     | 4. GET /oauth/authorize (...)                                             |
     |    Cookie: julyve_idm_sso (falls vorhanden)                               |
     +-------------------------------------------------------------------------->|
     |                                                                           | 5. Pruefe Cookie:
     |                                                                           |    Falls KEINE Session:
     | 6a. Render IDM Login-Seite (HTML)                                         |    -> Zeige Login-Maske
     |<--------------------------------------------------------------------------+
     | 6b. POST /oauth/login (Email + Passwort)                                  |
     +-------------------------------------------------------------------------->|
     |                                                                           | 7. Lookup via email_bidx,
     |                                                                           |    Verify Argon2id Hash,
     |                                                                           |    Erzeuge IDM-Session in Redis,
     |                                                                           |    Generiere auth_code (TTL 60s)
     | 8. HTTP 302 Redirect zu Dienst callback_uri                               |
     |    Set-Cookie: julyve_idm_sso=...; HttpOnly; Secure; SameSite=Lax         |
     |    Location: https://<dienst>/api/auth/callback?code=XYZ&state=ABC        |
     |<--------------------------------------------------------------------------+
     |                                  |                                        |
     | 9. GET /api/auth/callback        |                                        |
     |    ?code=XYZ&state=ABC           |                                        |
     +--------------------------------->|                                        |
     |                                  | 10. Validiere state gegen Temp-Store   |
     |                                  |                                        |
     |                                  | 11. POST http://julyve-idm-api:8090/oauth/token
     |                                  |     (grant_type=authorization_code,    |
     |                                  |      code=XYZ, code_verifier=...,      |
     |                                  |      client_id=..., client_secret=...) |
     |                                  +--------------------------------------->|
     |                                  |                                        | 12. Pruefe code & PKCE,
     |                                  |                                        |     Entschluessele PII (AES-GCM),
     |                                  |                                        |     Signiere Tokens (RS256)
     |                                  | 13. HTTP 200 OK                        |
     |                                  |     { id_token, access_token,          |
     |                                  |       refresh_token, expires_in }      |
     |                                  |<---------------------------------------+
     |                                  |                                        |
     |                                  | 14. Validiere id_token (JWKS, nonce),  |
     |                                  |     Erzeuge lokale Dienst-Session      |
     |                                  |                                        |
     | 15. HTTP 302 Redirect zu Ziel-UI |                                        |
     |     (z.B. /w/ahd-prod/chat)      |                                        |
     |     Set-Cookie: <dienst>_session |                                        |
     |<---------------------------------+                                        |
     |                                  |                                        |
```

### 16.3.3 ID-Token und Access-Token Payload-Struktur
Das IDM entschlüsselt während der Token-Ausstellung die PII-Daten (`email_encrypted`, `name_encrypted`) mittels des KEK aus dem KMS (siehe `konzept-c4e3e9`, Migration 0020) und bettet diese samt RBAC-Rollen in das `id_token` ein:

```json
{
  "iss": "https://idm.julyve.de",
  "sub": "usr_01HV8X9J2K3L4M5N6P7Q8R9S0T",
  "aud": "aistudio",
  "exp": 1743345000,
  "iat": 1743344100,
  "nonce": "n-0S6_WzA2Mj",
  "sid": "idm_sess_9f8e7d6c5b4a3f2e1d0c",
  "email": "julian@julyve.de",
  "name": "Julian",
  "role": "admin",
  "workspaces": [
    {
      "slug": "ahd-prod",
      "role": "admin"
    },
    {
      "slug": "julyve-internal",
      "role": "admin"
    }
  ]
}
```
*Wichtig:* Der Claim `sid` (Session ID) referenziert die Master-Session im IDM und ermöglicht später das gezielte Invalidieren von Dienst-Sessions bei einem zentralen Logout (Back-Channel Logout) oder einem JML-Leaver-Event.

---

## 16.4 OIDC Client-Registrierung

Im IDM werden alle drei Dienste in der Tabelle `julyve_enterprise.oauth_clients` registriert. Während der Client `wiki` bereits existiert, müssen die Clients `website` und `aistudio` neu angelegt werden.

### 16.4.1 Client-Spezifikationsmatrix

| Parameter | Dienst 1: Website | Dienst 2: Wiki (Bestand) | Dienst 3: AI Studio |
| :--- | :--- | :--- | :--- |
| **`client_id`** | `website` | `wiki` | `aistudio` |
| **`client_type`** | `confidential` | `confidential` | `confidential` |
| **`client_secret`** | `env:IDM_CLIENT_SECRET_WEBSITE` | `env:IDM_CLIENT_SECRET_WIKI` | `env:IDM_CLIENT_SECRET_AISTUDIO` |
| **`auth_method`** | `client_secret_post` / `basic` | `client_secret_basic` | `client_secret_post` |
| **`grant_types`** | `authorization_code`, `refresh_token` | `authorization_code`, `refresh_token` | `authorization_code`, `refresh_token` |
| **`response_types`** | `code` | `code` | `code` |
| **`require_pkce`** | `true` (`S256`) | `true` (`S256`) | `true` (`S256`) |
| **`scopes`** | `openid profile email roles` | `openid profile email` | `openid profile email roles workspaces` |
| **`redirect_uris` (Prod)** | `https://julyve.de/api/auth/callback` | `https://wiki.julyve.de/login/callback` | `https://aistudio.julyve.de/api/auth/callback` |
| **`redirect_uris` (Test)** | `https://test.julyve.de/api/auth/callback` | `https://wiki-test.julyve.de/login/callback` | `https://aistudio-test.julyve.de/api/auth/callback` |
| **`post_logout_redirect_uris`** | `https://julyve.de/` | `https://wiki.julyve.de/` | `https://aistudio.julyve.de/logged-out`, `https://aistudio-test.julyve.de/logged-out` |
| **`backchannel_logout_uri` (intern, RFC 8959)** | `http://website-web:3000/api/auth/backchannel-logout` | `http://wiki-app:8080/api/auth/backchannel-logout` | `http://aistudio-api:8000/api/auth/backchannel-logout` |
| **`backchannel_logout_session_required`** | `true` (logout_token mit `sid`) | `true` (logout_token mit `sid`) | `true` (logout_token mit `sid`) |
| **`access_token_ttl`** | 900s (15 Min) | 900s (15 Min) | 900s (15 Min) |
| **`refresh_token_ttl`** | 86400s (24 Std) | 86400s (24 Std) | 86400s (24 Std) |

### 16.4.2 Datenbank-Schema und Provisioning im IDM
Die Registrierung erfolgt über eine deterministische Alembic-Migration bzw. ein Seed-Skript im IDM-Backend (`julyve-idm-api`). `client_secret` wird niemals im Klartext gespeichert, sondern als Argon2id-Hash abgelegt.

```sql
-- Alembic Migration: 0024_register_sso_clients.sql
-- Ziel-DB: postgresdb_test / Schema: julyve_enterprise

-- Back-Channel-Logout-Routing (RFC 8959): je Client die interne Ziel-URL,
-- an die der IDM-Dispatcher das signierte logout_token per S2S-POST sendet.
ALTER TABLE julyve_enterprise.oauth_clients
    ADD COLUMN IF NOT EXISTS backchannel_logout_uri VARCHAR(512),
    ADD COLUMN IF NOT EXISTS backchannel_logout_session_required BOOLEAN NOT NULL DEFAULT FALSE;

INSERT INTO julyve_enterprise.oauth_clients (
    client_id,
    client_name,
    client_secret_hash,
    client_type,
    redirect_uris,
    post_logout_redirect_uris,
    backchannel_logout_uri,
    backchannel_logout_session_required,
    allowed_grant_types,
    allowed_scopes,
    require_pkce,
    access_token_ttl_seconds,
    refresh_token_ttl_seconds,
    is_active,
    created_at
) VALUES 
(
    'website',
    'Julyve Corporate Website',
    '$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQxMjM0NTY$hashed_secret_website_placeholder',
    'confidential',
    ARRAY[
        'https://julyve.de/api/auth/callback',
        'https://test.julyve.de/api/auth/callback'
    ],
    ARRAY[
        'https://julyve.de/',
        'https://test.julyve.de/'
    ],
    'http://website-web:3000/api/auth/backchannel-logout',   -- Logout-Dispatch-Ziel (intern)
    TRUE,                                                    -- backchannel_logout_session_required
    ARRAY['authorization_code', 'refresh_token'],
    ARRAY['openid', 'profile', 'email', 'roles'],
    TRUE,
    900,
    86400,
    TRUE,
    NOW()
),
(
    'aistudio',
    'Julyve AI Studio Enterprise',
    '$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ3ODkwMTI$hashed_secret_aistudio_placeholder',
    'confidential',
    ARRAY[
        'https://aistudio.julyve.de/api/auth/callback',
        'https://aistudio-test.julyve.de/api/auth/callback'
    ],
    ARRAY[
        'https://aistudio.julyve.de/logged-out',
        'https://aistudio-test.julyve.de/logged-out'
    ],
    'http://aistudio-api:8000/api/auth/backchannel-logout',  -- Logout-Dispatch-Ziel (intern)
    TRUE,                                                    -- backchannel_logout_session_required
    ARRAY['authorization_code', 'refresh_token'],
    ARRAY['openid', 'profile', 'email', 'roles', 'workspaces'],
    TRUE,
    900,
    86400,
    TRUE,
    NOW()
)
ON CONFLICT (client_id) DO UPDATE SET
    redirect_uris = EXCLUDED.redirect_uris,
    post_logout_redirect_uris = EXCLUDED.post_logout_redirect_uris,
    backchannel_logout_uri = EXCLUDED.backchannel_logout_uri,
    backchannel_logout_session_required = EXCLUDED.backchannel_logout_session_required,
    allowed_grant_types = EXCLUDED.allowed_grant_types,
    allowed_scopes = EXCLUDED.allowed_scopes,
    require_pkce = EXCLUDED.require_pkce,
    updated_at = NOW();
```

*Zweck der neuen Spalten (RFC 8959 Back-Channel Logout):* Die Spalte `backchannel_logout_uri` definiert pro Client die interne Container-URL, an die das IDM bei jeder Session-Terminierung (User-Logout oder JML-Leaver-Event) das signierte `logout_token` per Server-to-Server-POST sendet — bewusst ins interne Container-Netzwerk (kein öffentlicher FQDN, kein TLS-Overhead, vom Browsing-Gerät nicht erreichbar). Mit `backchannel_logout_session_required = TRUE` enthält jedes `logout_token` den `sid`-Claim der IDM-Master-Session, anhand dessen der Dienst über seinen Redis-Index alle betroffenen lokalen BFF-Sessions (AI Studio: `studio_sess:*`, Index `studio_sid_index:{sid}`; Website: `web_sess:*`, Index `idm_sid_index:{sid}`) findet und löscht. Ohne diese Konfiguration wäre der in Abschnitt 16.6.3 und AD-v009-04 als tragende Säule definierte Back-Channel-Logout nicht implementierbar, da der IDM-Dispatcher nicht wüsste, wohin er die Logout-Tokens senden müsste.

**Index-Namespace-Regel (Stand 2026-12-21, umgesetzt nach Beobachtung aus der Gemini-Revalidation):** Jeder Dienst prefixt seinen sid-Index-Key service-spezifisch (AI Studio `studio_sid_index:{sid}`, Website `idm_sid_index:{sid}`). Nutzen mehrere Dienste dieselbe Redis-Instanz und dieselbe DB (auf Prod teilen sich AI Studio und Website `redis-prod`/DB 0), würde ein gemeinsamer Key-Muster-Name eine Race auslösen: der zuerst verarbeitende Backchannel-Handler löscht mit `DEL index:{sid}` den Index für den zweiten Dienst, dessen Sessions dann überleben. Mit getrennten Namespaces verarbeitet jeder Handler ausschließlich seinen eigenen Index — unabhängig davon, welche Redis-Instanz im Deployment geteilt wird.

---

## 16.5 Callback-Handler und Token-Austausch

Die Sicherheit des Authorization Code Flows hängt maßgeblich von der korrekten Implementierung der Login-Initiierung und des Callback-Handlers in den jeweiligen Diensten ab.

### 16.5.1 Python / FastAPI Implementierung (AI Studio Backend)
Das AI Studio ersetzt seinen bisherigen `/api/auth/login`-Endpunkt durch die OIDC-Routen `/api/auth/login`, `/api/auth/callback` und `/api/auth/logout`.

Nach erfolgreichem Token-Austausch leitet der Callback-Handler gemäß **Kapitel 02 (UI-Konzept v008, Abschnitt 2.1)** direkt auf die produktive Standard-Startseite `/w/{workspace_slug}/chat` weiter.

```python
# Datei: aistudio/api/routers/auth_oidc.py
import base64
import hashlib
import secrets
import time
from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from jose import jwt, jwk
from pydantic_settings import BaseSettings, SettingsConfigDict
import redis.asyncio as redis

router = APIRouter(prefix="/api/auth", tags=["auth-oidc"])

# ---------------------------------------------------------------------------
# Globaler httpx.AsyncClient (DoS-/Socket-Schutz, Fix 4):
# Wird EINMALIG beim App-Start (FastAPI Lifespan) erstellt und beim Shutdown
# geschlossen - NIEMALS pro Request neu instanziieren (verhindert
# Socket-Exhaustion unter Last). Saemtliche IDM-Calls (JWKS-Load, Token-Exchange)
# laufen ueber diesen Client.
#
# Verdrahtung in main.py (Ausschnitt):
#
#   from contextlib import asynccontextmanager
#
#   @asynccontextmanager
#   async def lifespan(app: FastAPI):
#       await init_oidc_resources()
#       yield
#       await close_oidc_resources()
#
#   app = FastAPI(lifespan=lifespan)
# ---------------------------------------------------------------------------
_http_client: Optional[httpx.AsyncClient] = None


async def init_oidc_resources() -> None:
    """FastAPI Lifespan-Startup: erstellt den globalen httpx.AsyncClient."""
    global _http_client
    _http_client = httpx.AsyncClient(timeout=5.0)


async def close_oidc_resources() -> None:
    """FastAPI Lifespan-Shutdown: schliesst den globalen httpx.AsyncClient."""
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


class OIDCSettings(BaseSettings):
    idm_public_url: str = "https://idm.julyve.de"
    idm_internal_url: str = "http://julyve-idm-api:8090"
    idm_issuer: str = "https://idm.julyve.de"
    client_id: str = "aistudio"
    client_secret: str
    redirect_uri: str = "https://aistudio-test.julyve.de/api/auth/callback"
    post_logout_redirect_uri: str = "https://aistudio-test.julyve.de/logged-out"
    default_workspace: str = "ahd-prod"
    cookie_domain: str = "aistudio-test.julyve.de"
    cookie_secure: bool = True
    # DoS-Schutz JWKS (Fix 4): max. 1 Refetch pro Minute bei unbekanntem 'kid'
    jwks_refresh_cooldown_seconds: int = 60
    # HttpOnly-Cookie, an das der OIDC state beim Login gebunden wird (Fix 3, Login-CSRF)
    oidc_state_cookie_name: str = "aistudio_oidc_state"

    model_config = SettingsConfigDict(env_prefix="OIDC_")  # Pydantic v2 Syntax


settings = OIDCSettings()

# JWKS In-Memory Cache (wird periodisch oder bei unbekanntem 'kid' aktualisiert)
_jwks_cache: dict = {}
_jwks_last_refresh_attempt: float = 0.0  # monotone Uhrzeit des letzten Refresh-VERSUCHS (Cooldown)


async def _refresh_jwks() -> bool:
    """Laedt den IDM JWKS neu und befuellt den Cache.

    Rate-Limiting / Cooldown (DoS-Schutz, Fix 4): Der Refresh wird GLOBAL auf
    maximal einen Versuch pro `jwks_refresh_cooldown_seconds` (Standard: 60 s)
    begrenzt. Der Cooldown-Timer wird bereits VOR dem HTTP-Call gesetzt, sodass
    auch fehlgeschlagene Versuche (z. B. IDM offline) oder parallele Requests
    mit unbekanntem kid kein Refetch-Flooding ausloesen. Rueckgabe False =
    Cooldown noch aktiv, es wurde KEIN Call ausgeloest.
    """
    global _jwks_cache, _jwks_last_refresh_attempt
    now = time.monotonic()
    if (now - _jwks_last_refresh_attempt) < settings.jwks_refresh_cooldown_seconds:
        return False
    _jwks_last_refresh_attempt = now

    assert _http_client is not None, "httpx.AsyncClient nicht initialisiert (Lifespan-Startup fehlt)"
    resp = await _http_client.get(f"{settings.idm_internal_url}/.well-known/jwks.json")
    resp.raise_for_status()
    _jwks_cache = {k["kid"]: k for k in resp.json().get("keys", [])}
    return True


async def get_redis(request: Request) -> redis.Redis:
    return request.app.state.redis


def _generate_pkce_pair() -> tuple[str, str]:
    """Generiert PKCE code_verifier und S256 code_challenge (RFC 7636)."""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


async def _verify_id_token(id_token: str, expected_nonce: str) -> dict:
    """Validiert RS256 Signatur gegen IDM JWKS sowie iss, aud, exp und nonce."""
    unverified_header = jwt.get_unverified_header(id_token)
    kid = unverified_header.get("kid")

    if not _jwks_cache or kid not in _jwks_cache:
        try:
            # Keine Client-Instantiierung pro Request (Fix 4): Der Refresh laeuft
            # ueber den globalen httpx.AsyncClient aus der Lifespan und ist intern
            # per Cooldown auf max. 1 JWKS-Refresh pro Minute limitiert.
            await _refresh_jwks()
        except httpx.HTTPError:
            # IDM nicht erreichbar -> Refresh abgebrochen; der bereits gesetzte
            # Cooldown-Timer blockiert weitere sofortige Retry-Versuche.
            pass

    if kid not in _jwks_cache:
        # Cooldown aktiv (kein Refetch erlaubt) oder Key tatsaechlich unbekannt:
        # Request wird abgewiesen, statt das IDM mit Key-Miss-Flooding zu belasten.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unbekannter JWKS Key-ID (kid)")

    public_key = jwk.construct(_jwks_cache[kid])
    claims = jwt.decode(
        id_token,
        public_key.to_pem().decode("utf-8"),
        algorithms=["RS256"],
        audience=settings.client_id,
        issuer=settings.idm_issuer,
    )

    if claims.get("nonce") != expected_nonce:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OIDC Nonce Mismatch (Replay-Verdacht)")

    return claims


@router.get("/login")
async def login_redirect(
    request: Request,
    return_to: Optional[str] = None,
    redis_client: redis.Redis = Depends(get_redis),
):
    """
    Schritt 1: Erzeugt OIDC State, Nonce und PKCE-Challenge und leitet den Browser
    zum zentralen IDM Authorization Endpoint weiter.
    """
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _generate_pkce_pair()

    # Validiere return_to gegen Open-Redirect-Schwachstellen (nur relative Pfade erlaubt)
    safe_return_to = return_to if (return_to and return_to.startswith("/") and not return_to.startswith("//")) else None

    # Speichere Handshake-Parameter in Redis (TTL: 300 Sekunden)
    await redis_client.hset(
        f"oidc_state:{state}",
        mapping={
            "nonce": nonce,
            "code_verifier": code_verifier,
            "return_to": safe_return_to or "",
        },
    )
    await redis_client.expire(f"oidc_state:{state}", 300)

    authorize_params = {
        "response_type": "code",
        "client_id": settings.client_id,
        "redirect_uri": settings.redirect_uri,
        "scope": "openid profile email roles workspaces",
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    url = f"{settings.idm_public_url}/oauth/authorize?{urlencode(authorize_params)}"
    response = RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)

    # Fix 3 (Login-CSRF): Der state wird ZUSAETZLICH zum Redis-Hash als HttpOnly-Cookie
    # an DEN initiierenden Browser gebunden. Der /api/auth/callback gleicht den
    # Cookie-Wert gegen den Query-Parameter state ab; bei Mismatch -> 400 Bad Request.
    # Ohne diese Bindung koennte ein Angreifer den Callback mit SEINEM Code+State im
    # Browser des Opfers ausloesen (Login-CSRF / implicit session fixation).
    # Cookie-TTL identisch zum Redis-TTL (300 s), Host-Only, SameSite=Lax.
    response.set_cookie(
        key=settings.oidc_state_cookie_name,
        value=state,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=300,
        path="/",
    )
    return response


@router.get("/callback")
async def oidc_callback(
    request: Request,
    code: str,
    state: str,
    error: Optional[str] = None,
    redis_client: redis.Redis = Depends(get_redis),
):
    """
    Schritt 2: Empfaengt Authorization Code vom IDM, validiert State, tauscht Code
    serverseitig gegen Tokens und etabliert die lokale AI Studio Session.
    """
    if error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"IDM OIDC Fehler: {error}")

    # Fix 3 (Login-CSRF-Abwehr): Der beim /login gesetzte HttpOnly-Cookie
    # aistudio_oidc_state MUSS dem Query-Parameter state entsprechen
    # (Konstantzeit-Vergleich). Ein Callback mit Code+State eines Angreifers
    # ohne passenden Browser-Cookie wird mit 400 Bad Request verworfen.
    cookie_state = request.cookies.get(settings.oidc_state_cookie_name)
    if not cookie_state or not secrets.compare_digest(cookie_state, state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OIDC State Mismatch zwischen Cookie und Query-Parameter (Login-CSRF-Verdacht)",
        )

    state_key = f"oidc_state:{state}"
    handshake_data = await redis_client.hgetall(state_key)
    if not handshake_data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ungueltiger oder abgelaufener OIDC State")

    # One-Time-Use: State sofort aus Redis loeschen
    await redis_client.delete(state_key)

    nonce = handshake_data[b"nonce"].decode("utf-8")
    code_verifier = handshake_data[b"code_verifier"].decode("utf-8")
    return_to = handshake_data[b"return_to"].decode("utf-8")

    # Server-to-Server Token-Austausch ueber internes Netzwerk
    # (Fix 4: globaler httpx.AsyncClient aus der Lifespan statt Client pro Request)
    assert _http_client is not None, "httpx.AsyncClient nicht initialisiert (Lifespan-Startup fehlt)"
    token_resp = await _http_client.post(
        f"{settings.idm_internal_url}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": settings.client_id,
            "client_secret": settings.client_secret,
            "code": code,
            "redirect_uri": settings.redirect_uri,
            "code_verifier": code_verifier,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=10.0,
    )

    if token_resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token-Austausch mit IDM fehlgeschlagen: {token_resp.text}",
        )

    token_payload = token_resp.json()
    id_token = token_payload["id_token"]
    access_token = token_payload["access_token"]
    refresh_token = token_payload.get("refresh_token")
    expires_in = token_payload.get("expires_in", 900)

    # Kryptographische Verifikation des ID-Tokens
    claims = await _verify_id_token(id_token=id_token, expected_nonce=nonce)

    # Lokale AI-Studio BFF-Session in Redis anlegen
    studio_session_id = secrets.token_urlsafe(32)
    idm_sid = claims.get("sid", "")
    user_workspaces = claims.get("workspaces", [])
    primary_ws = user_workspaces[0]["slug"] if user_workspaces else settings.default_workspace

    session_key = f"studio_sess:{studio_session_id}"
    await redis_client.hset(
        session_key,
        mapping={
            "sub": claims["sub"],
            "email": claims.get("email", ""),
            "name": claims.get("name", ""),
            "role": claims.get("role", "viewer"),
            "idm_sid": idm_sid,
            "access_token": access_token,
            "refresh_token": refresh_token or "",
            "id_token": id_token,
        },
    )
    # TTL der BFF-Session an Refresh-Token-TTL koppeln (24h)
    await redis_client.expire(session_key, 86400)

    # Index fuer Back-Channel-Logout anlegen (IDM sid -> Studio Session ID)
    if idm_sid:
        await redis_client.sadd(f"idm_sid_index:{idm_sid}", studio_session_id)
        await redis_client.expire(f"idm_sid_index:{idm_sid}", 86400)

    # Ziel-URL bestimmen: Gem. Kapitel 02 UI-Konzept v008 ist Standard-Ziel /w/{workspace_slug}/chat
    target_url = return_to if return_to else f"/w/{primary_ws}/chat"

    response = RedirectResponse(url=target_url, status_code=status.HTTP_302_FOUND)
    # Fix 3: Temp-State-Cookie verwerfen (One-Time-Use, analog zum Redis-State)
    response.delete_cookie(settings.oidc_state_cookie_name, path="/")
    response.set_cookie(
        key="aistudio_session",
        value=studio_session_id,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=86400,
        path="/",
    )
    return response
```

**Zusammenfassung der im Code verankerten Sicherheitsmechanik:**

1. **Login-CSRF-Bindung des `state` an den Browser (Fix 3):** `/api/auth/login` setzt neben dem Redis-Handshake-Hash ein HttpOnly-Cookie `aistudio_oidc_state` (TTL 300 s, Host-Only, SameSite=Lax). `/api/auth/callback` akzeptiert einen Handshake nur, wenn Cookie-Wert und Query-Parameter `state` übereinstimmen (Konstantzeit-Vergleich via `secrets.compare_digest`), sonst `400 Bad Request`. Dadurch kann ein Angreifer seinen eigenen Authorization Code nicht in den Browser eines Opfers einschleusen (Login-CSRF / Session-Fixation).
2. **Globaler `httpx.AsyncClient` über FastAPI Lifespan (Fix 4):** Alle IDM-Aufrufe (JWKS-Laden, Token-Exchange) nutzen einen einzigen beim App-Start erstellten Client (`init_oidc_resources()` / `close_oidc_resources()`); keine Client-Instantiierung pro Request verhindert Socket-Exhaustion unter Last.
3. **JWKS-Refresh-Cooldown (Fix 4, DoS-Schutz):** Bei unbekanntem `kid` wird der JWKS-Refetch global auf max. 1 Versuch pro Minute begrenzt; der Timer wird bereits vor dem Call gesetzt, sodass auch fehlgeschlagene Versuche den Cooldown belegen. Innerhalb des Cooldowns antwortet der Endpunkt ohne Netzwerk-Call direkt mit `401` — Key-Miss-Flooding führt nicht zu IDM-Flooding.

### 16.5.2 TypeScript / Next.js Implementierung (Website `julyve.de`) — BFF-Pattern mit Redis-Sessions
Die Website ersetzt das bisherige Passwort-Formular und den Aufruf von `/api/auth/token` durch Next.js App-Router Route-Handler (`/api/auth/login`, `/api/auth/callback`, `/api/auth/refresh` und `/api/auth/backchannel-logout`) und folgt zwingend demselben **BFF-Pattern (Backend-for-Frontend) wie das AI Studio in 16.5.1**. Damit entfällt der bisherige Entwurf, der `access_token` und `refresh_token` direkt in Browser-Cookies ablegte:

* **Redis-Session-ID statt JWT-in-Cookie:** Nach dem serverseitigen Token-Austausch legt der Route-Handler eine Web-Session in Redis an (Hash `web_sess:{web_session_id}` inkl. `access_token`, `refresh_token`, `id_token` und IDM-Claims) und setzt im Browser ausschließlich eine opake, kryptographisch zufällige Session-ID (`julyve_web_session`, HttpOnly/Secure/SameSite=Lax/Host-Only). Rohe Tokens werden niemals in Cookies oder Web Storage abgelegt.
* **Back-Channel-Logout wird erst dadurch möglich:** Die Website pflegt serverseitig den Index `idm_sid_index:{sid}` (IDM-Master-Session → eigene Session-IDs). Nur so kann der Back-Channel-Logout-POST des IDM (Ziel-URL: `backchannel_logout_uri`, siehe 16.4.2) die lokale Session zuverlässig terminieren — mit rohen JWT-Cookies wäre ein serverseitiges Beenden der Session technisch unmöglich und ein Leaver bliebe bis zum Token-Ablauf (15 Min) aktiv.
* **Kein Cookie-Größenlimit:** Access- und ID-Tokens enthalten bei vielen Workspaces/Rollen (16.3.3) schnell mehr als das Browser-Limit von ~4096 Bytes pro Cookie; der Browser verwirft überzogene Cookies stillschweigend. Die opake Session-ID bleibt immer wenige Bytes klein.
* **PII- und Refresh-Token-Schutz:** Das `id_token` enthält Klartext-PII (`email`, `name`, siehe 16.3.3); im BFF-Pattern verlässt es das Server-Netzwerk nicht (DSGVO Art. 5, Privacy by Design). Der Token-Refresh läuft serverseitig über `/api/auth/refresh` gegen den Redis-Store — das frühere `julyve_web_refresh`-Cookie mit reduziertem Pfad entfällt ersatzlos.

```typescript
// Datei: website/src/app/api/auth/callback/route.ts
// BFF-PATTERN (Fix 1, Backend-for-Frontend analog zum AI Studio in 16.5.1):
// Der Browser erhaelt ausschliesslich die opake Session-ID julyve_web_session;
// access_token, refresh_token und id_token bleiben serverseitig in Redis
// (Hash web_sess:{web_session_id}) und erreichen niemals den Client.
import { NextRequest, NextResponse } from "next/server";
import { cookies } from "next/headers";
import { randomUUID } from "crypto";
import Redis from "ioredis";
import * as jose from "jose";

const IDM_INTERNAL_URL = process.env.IDM_INTERNAL_URL || "http://julyve-idm-api:8090";
const IDM_ISSUER = process.env.IDM_ISSUER || "https://idm.julyve.de";
const CLIENT_ID = "website";
const CLIENT_SECRET = process.env.IDM_CLIENT_SECRET_WEBSITE!;
const REDIRECT_URI = process.env.NEXT_PUBLIC_SITE_URL + "/api/auth/callback";
// TTL der Web-Session an die Refresh-Token-TTL gekoppelt (24 h, siehe 16.4.1)
const SESSION_TTL_SECONDS = 86400;

// JWKS via createRemoteJWKSet: eingebauter Key-Cache mit Refetch-Verzoegerung
// (kein Key-Refetch pro Request, vgl. Cooldown-Anforderung in 16.5.1).
const JWKS = jose.createRemoteJWKSet(new URL(`${IDM_INTERNAL_URL}/.well-known/jwks.json`));

// Redis-Client als Modul-Singleton (eine Verbindung pro Server-Prozess,
// Wiederverwendung ueber alle Requests; ioredis reconnectet automatisch).
const redis = new Redis(process.env.REDIS_URL || "redis://redis:6379");

export async function GET(request: NextRequest) {
  const searchParams = request.nextUrl.searchParams;
  const code = searchParams.get("code");
  const state = searchParams.get("state");
  const error = searchParams.get("error");

  if (error) {
    return NextResponse.redirect(new URL(`/auth-error?reason=${encodeURIComponent(error)}`, request.url));
  }

  const cookieStore = await cookies();
  const storedState = cookieStore.get("oidc_state")?.value;
  const storedNonce = cookieStore.get("oidc_nonce")?.value;
  const codeVerifier = cookieStore.get("oidc_verifier")?.value;
  const returnTo = cookieStore.get("oidc_return_to")?.value || "/dashboard";

  // Temp-Cookies sofort bereinigen
  cookieStore.delete("oidc_state");
  cookieStore.delete("oidc_nonce");
  cookieStore.delete("oidc_verifier");
  cookieStore.delete("oidc_return_to");

  if (!code || !state || !storedState || state !== storedState || !codeVerifier) {
    return NextResponse.json({ error: "Invalid OIDC state or missing PKCE verifier" }, { status: 400 });
  }

  // Server-Side Code Exchange gegen IDM
  const tokenResponse = await fetch(`${IDM_INTERNAL_URL}/oauth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: CLIENT_ID,
      client_secret: CLIENT_SECRET,
      code: code,
      redirect_uri: REDIRECT_URI,
      code_verifier: codeVerifier,
    }),
    cache: "no-store",
  });

  if (!tokenResponse.ok) {
    const errText = await tokenResponse.text();
    console.error("[OIDC Callback] Token exchange failed:", errText);
    return NextResponse.redirect(new URL("/auth-error?reason=token_exchange_failed", request.url));
  }

  const tokens = await tokenResponse.json();

  // Verifiziere ID-Token mittels IDM JWKS
  const { payload } = await jose.jwtVerify(tokens.id_token, JWKS, {
    issuer: IDM_ISSUER,
    audience: CLIENT_ID,
  });

  if (payload.nonce !== storedNonce) {
    return NextResponse.json({ error: "OIDC nonce mismatch" }, { status: 401 });
  }

  // Fix 1 (BFF): Web-Session in Redis anlegen — opake Session-ID, Tokens NUR
  // serverseitig (access_token/refresh_token/id_token verlassen das Backend nicht)
  const webSessionId = randomUUID();
  const idmSid = typeof payload.sid === "string" ? payload.sid : "";

  await redis.hset(`web_sess:${webSessionId}`, {
    sub: payload.sub ?? "",
    email: payload.email ?? "",
    name: payload.name ?? "",
    role: payload.role ?? "",
    idm_sid: idmSid,
    access_token: tokens.access_token,
    refresh_token: tokens.refresh_token ?? "",
    id_token: tokens.id_token,
  });
  await redis.expire(`web_sess:${webSessionId}`, SESSION_TTL_SECONDS);

  // Index fuer OIDC Back-Channel-Logout: IDM-Master-Session -> Website-Sessions
  // (Ohne serverseitigen Index waere der Logout-Dispatch nicht terminierbar.)
  if (idmSid) {
    await redis.sadd(`idm_sid_index:${idmSid}`, webSessionId);
    await redis.expire(`idm_sid_index:${idmSid}`, SESSION_TTL_SECONDS);
  }

  // Session-Cookie enthaelt NUR die opake Session-ID — NIEMALS rohe Tokens
  // (Gründe: Cookie-Groessenlimit ~4096 Bytes, PII im id_token, kein
  // serverseitiges Logout bei JWT-in-Cookie, siehe 16.5.2 Einleitung).
  const response = NextResponse.redirect(new URL(returnTo, request.url));
  response.cookies.set({
    name: "julyve_web_session",
    value: webSessionId,
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_TTL_SECONDS,
  });

  return response;
}
```

```typescript
// Datei: website/src/app/api/auth/refresh/route.ts
// Serverseitiger Token-Refresh im BFF-Pattern: Der Route-Handler liest das
// refresh_token aus der Redis-Session (web_sess:{web_session_id}) — es liegt
// NICHT mehr als Cookie (julyve_web_refresh) im Browser.
export async function POST(request: NextRequest) {
  const webSessionId = request.cookies.get("julyve_web_session")?.value;
  if (!webSessionId) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }

  const sess = await redis.hgetall(`web_sess:${webSessionId}`);
  if (!sess?.refresh_token) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }

  // Hinweis: Bei parallelen Frontend-Requests ist der Refresh mit einem
  // Distributed Lock (Redis-Mutex pro webSessionId) zu serialisieren, damit
  // Refresh Token Rotation (RFC 9700 Best Practice) keine Race Conditions erzeugt.
  const refreshResponse = await fetch(`${IDM_INTERNAL_URL}/oauth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "refresh_token",
      client_id: CLIENT_ID,
      client_secret: CLIENT_SECRET,
      refresh_token: sess.refresh_token,
    }),
    cache: "no-store",
  });

  if (!refreshResponse.ok) {
    // invalid_grant (z. B. Leaver-Deaktivierung oder abgelaufenes Refresh-Token):
    // Session serverseitig terminieren — der Browser-Cookie verliert dadurch
    // sofort seine Gueltigkeit, da keine Redis-Session mehr dahinter existiert.
    await redis.del(`web_sess:${webSessionId}`);
    return NextResponse.json({ error: "session_terminated" }, { status: 401 });
  }

  const refreshed = await refreshResponse.json();
  await redis.hset(`web_sess:${webSessionId}`, {
    access_token: refreshed.access_token,
    refresh_token: refreshed.refresh_token ?? sess.refresh_token,
  });
  await redis.expire(`web_sess:${webSessionId}`, SESSION_TTL_SECONDS);

  return NextResponse.json({ refreshed: true });
}
```

```typescript
// Datei: website/src/app/api/auth/backchannel-logout/route.ts
// Ziel-Endpunkt des IDM Back-Channel-Logout-Dispatchers
// (oauth_clients.backchannel_logout_uri, siehe 16.4.2).
export async function POST(request: NextRequest) {
  const body = await request.formData();
  const logoutToken = body.get("logout_token");
  if (typeof logoutToken !== "string") {
    return NextResponse.json({ error: "logout_token missing" }, { status: 400 });
  }

  let sid: string;
  try {
    const { payload } = await jose.jwtVerify(logoutToken, JWKS, {
      issuer: IDM_ISSUER,
      audience: CLIENT_ID,
    });
    const isBackchannelEvent =
      !!payload.events &&
      "http://schemas.openid.net/event/backchannel-logout" in (payload.events as object);
    if (!isBackchannelEvent || typeof payload.sid !== "string" || payload.nonce !== undefined) {
      throw new Error("invalid logout_token");
    }
    sid = payload.sid;
  } catch {
    // OIDC Back-Channel-Logout: Bei invalidem Token trotzdem HTTP 200 mit
    // error-Body antworten (kein Crash, keine Retry-Schleife beim IDM).
    return NextResponse.json({ error: "invalid_logout_token" }, { status: 200 });
  }

  // Alle lokalen Web-Sessions dieser IDM-Master-Session (sid) terminieren —
  // ein roher JWT-Cookie waere hierfuer unbrauchbar (kein serverseitiger Status).
  const sessionIds = await redis.smembers(`idm_sid_index:${sid}`);
  const pipeline = redis.pipeline();
  for (const sessionId of sessionIds) {
    pipeline.del(`web_sess:${sessionId}`);
  }
  pipeline.del(`idm_sid_index:${sid}`);
  await pipeline.exec();

  return new NextResponse(null, { status: 200 });
}
```

---

## 16.6 Session-Sharing

Das zentrale Versprechen eines SSO-Session-Brokers ist das nahtlose Teilen des Authentifizierungszustands über alle angeschlossenen Dienste hinweg, ohne die Sicherheitsgrenzen der einzelnen Applikationen aufzuweichen.

### 16.6.1 Zwei-Ebenen-Session-Modell
Die Architektur trennt strikt zwischen der **IDM-Master-Session** und den **Dienst-lokalen BFF-Sessions (Backend-for-Frontend)**:

| Eigenschaft | Ebene 1: IDM-Master-Session | Ebene 2: Dienst-lokale Sessions |
| :--- | :--- | :--- |
| **Verantwortlich** | IDM (`idm.julyve.de`) | Jeweiliger Dienst (`julyve.de`, `wiki.julyve.de`, `aistudio.julyve.de`) |
| **Cookie-Name** | `julyve_idm_sso` | `julyve_web_session`, `wiki_sid`, `aistudio_session` |
| **Cookie-Domain** | `idm.julyve.de` (Host-Only, **kein** `.julyve.de` Wildcard!) | Host-Only auf der jeweiligen Subdomain |
| **Speicherort (State)** | IDM Redis (`idm_sess:{sid}`) | Dienst-Redis / verschlüsseltes Cookie |
| **TTL / Lebensdauer** | 24 Stunden (Sliding Window bei Aktivität) | Gekoppelt an Access-Token (15 Min) + Refresh-Token (24 Std) |
| **Zweck** | Beweist gegenüber dem IDM, dass der Browser authentifiziert ist; ermöglicht Silent Auth für weitere Dienste. | Autorisiert API-Requests des Browsers direkt gegen das jeweilige Dienst-Backend. |

*Begründung gegen ein Wildcard-Domain-Cookie (`.julyve.de`):* Würde ein einziges Session-Cookie auf `.julyve.de` gesetzt, würde dieses Cookie bei jedem Request an jede beliebige Subdomain (inkl. statischer Assets oder Drittsystemen wie `wiki.julyve.de`) mitgesendet. Eine Kompromittierung eines Dienstes würde sofort die Session-Tokens aller anderen Dienste offenlegen. Durch Host-Only-Cookies sieht `wiki.julyve.de` niemals das `aistudio_session`-Cookie.

### 16.6.2 Architektur-Diagramm: Session-Sharing & Silent Authentication

```
+---------------------------------------------------------------------------------------------------+
|                        SESSION-SHARING: SILENT AUTH BEIM DIENST-WECHSEL                           |
+---------------------------------------------------------------------------------------------------+

  VORBEDINGUNG: User (Julian) hat sich bereits auf der Website (julyve.de) eingeloggt.
  Im Browser existieren daher zwei Cookies:
    1. [Host: julyve.de]     -> julyve_web_session = <aktiv>
    2. [Host: idm.julyve.de] -> julyve_idm_sso     = idm_sess_9f8e7d (Master-Session)

  NUN: User klickt auf julyve.de auf den Link "Zum AI Studio" (https://aistudio.julyve.de)

  +------------------+                 +-----------------------+                 +------------------+
  |     Browser      |                 |   AI Studio Backend   |                 |   IDM Broker     |
  |                  |                 |  aistudio.julyve.de   |                 |  idm.julyve.de   |
  +--------+---------+                 +-----------+-----------+                 +--------+---------+
           |                                       |                                      |
           | 1. GET https://aistudio.julyve.de/    |                                      |
           |    (Kein aistudio_session Cookie!)    |                                      |
           +-------------------------------------->|                                      |
           |                                       | 2. Keine lokale Session gefunden     |
           |                                       |    -> Initiiere OIDC Flow            |
           | 3. HTTP 302 Redirect                  |                                      |
           |    Location: https://idm.julyve.de/oauth/authorize?client_id=aistudio&...    |
           |<--------------------------------------+                                      |
           |                                                                              |
           | 4. GET https://idm.julyve.de/oauth/authorize?client_id=aistudio&...          |
           |    Cookie: julyve_idm_sso=idm_sess_9f8e7d  <-- BROWSER SENDET IDM-COOKIE MIT!|
           +----------------------------------------------------------------------------->|
           |                                                                              |
           |                                                  5. IDM prueft Redis:        |
           |                                                     idm_sess_9f8e7d ist      |
           |                                                     AKTIV & User = active!   |
           |                                                     -> KEIN Login-Formular!  |
           |                                                     -> Erzeuge auth_code     |
           |                                                                              |
           | 6. HTTP 302 Redirect (Sofort, < 20ms, fuer User unsichtbar)                  |
           |    Location: https://aistudio.julyve.de/api/auth/callback?code=NEW_CODE&...  |
           |<-----------------------------------------------------------------------------+
           |                                       |                                      |
           | 7. GET /api/auth/callback?code=...    |                                      |
           +-------------------------------------->|                                      |
           |                                       | 8. POST :8090/oauth/token            |
           |                                       +------------------------------------->|
           |                                       | 9. { id_token, access_token, ... }   |
           |                                       |<-------------------------------------+
           | 10. HTTP 302 Redirect                 |                                      |
           |     Location: /w/ahd-prod/chat        |                                      |
           |     Set-Cookie: aistudio_session=...  |                                      |
           |<--------------------------------------+                                      |
```

#### 16.6.2a Ergänzung: Anonymer Besucher und `prompt=none` (Stand 2026-12-21)

**Lücke im obigen Diagramm:** Es beschreibt nur den Fall *mit* aktiver IDM-Master-Session. Ein anonymer Besucher (keine IDM-Session, z. B. Self-Registration über `https://aistudio.julyve.de/register?plan=free`) würde bei einem unbedingten Auto-Redirect auf die IDM-Login-Seite geschickt und könnte sich nie registrieren. Außerdem zeigt die Beobachtung, dass das AI Studio ohne Zutun des Nutzers *nie* zum IDM weiterleitet, wenn die SPA zuerst das lokale Login-Formular rendert; der Nutzer muss dann trotz aktiver Master-Session „Anmelden“ klicken.

**Lösung nach OIDC Core 1.0 §3.1.2.1: `prompt=none`.** Die Silent Authentication wird als einmaliger, nicht-interaktiver Top-Level-Redirect ausgeführt:

1. **AI Studio Boot ohne lokale Session** (`GET /api/auth/bff` → 401, kein `aistudio_session`): Das Frontend löst *einmalig* einen Top-Level-Redirect auf `/api/auth/login?prompt=none&return_to=<aktueller Pfad inkl. Query>` aus (z. B. `/register?plan=free`). Das Backend reicht `prompt=none` an `authorize` des IDM durch (State-Cookie + PKCE wie beim interaktiven Login; `return_to` wird als relativer Pfad validiert, keine Open-Redirects).
2. **IDM `GET /api/auth/authorize` mit `prompt=none`:**
   * Master-Session vorhanden (`idm_sso`, Host-Only auf dem IDM-Host) → Code wie bisher (`302 redirect_uri?code=…&state=…`).
   * Keine Master-Session → `302 redirect_uri?error=login_required&state=…` (RFC-konform, **kein** Login-Formular, keine Seite des IDM sichtbar).
   * Die Parameterprüfung (Client, `redirect_uri`, PKCE) läuft vorher unverändert; bei ungültigem Client/`redirect_uri` gibt es weiterhin eine Fehlerseite (niemals Redirect an eine nicht freigegebene URI).
3. **AI-Studio-Callback**
   * mit `code` → Token-Exchange, `aistudio_session` setzen, `302` auf `return_to` (Nutzer landet eingeloggt in der App; bei `/register?plan=free` direkt in der App, kein Formular).
   * mit `error=login_required` (auch `interaction_required`, `consent_required`) → State-Cookie aufräumen, **keine** Session setzen, `302` auf `return_to` mit angehängtem Marker `sso=none` (z. B. `/register?plan=free&sso=none`). Andere Fehler (`error=access_denied` …) werden wie bisher als Fehler behandelt.
4. **Frontend** erkennt den Marker `sso=none` bzw. das gesetzte sessionStorage-Flag `aistudio_silent_auth_done` und führt **keinen** weiteren Silent-Auth-Redirect aus (Loop-Schutz); es entfernt den Marker per `history.replaceState` und zeigt das lokale Login-/Register-Formular. `plan=free` und weitere Query-Parameter bleiben erhalten.
5. **Legacy-Fallback:** Der alte `julyve_user`-Cookie-Pfad (`/api/auth/sso`) wird nur noch ausgewertet, wenn die Silent Auth nicht möglich ist (z. B. IDM nicht erreichbar); er ist kein Primärpfad mehr.

```
 Anonymer Besucher (keine IDM-Session):
   Browser ──GET /register?plan=free──────────────▶ AI Studio  (kein aistudio_session)
   Browser ◀─ SPA-Boot: /api/auth/bff = 401; Flag fehlt
   Browser ──GET /api/auth/login?prompt=none&return_to=/register%3Fplan%3Dfree─▶ AI Studio
   Browser ◀─ 302 idm/authorize?...&prompt=none   (State-Cookie + PKCE)
   Browser ──GET idm/authorize?...&prompt=none───▶ IDM        (kein idm_sso)
   Browser ◀─ 302 aistudio/api/auth/callback?error=login_required&state=...
   Browser ──GET /api/auth/callback?error=…──────▶ AI Studio  (State-Cookie löschen)
   Browser ◀─ 302 /register?plan=free&sso=none
   Browser: Marker gesehen → Register-Formular (plan=free bleibt erhalten, kein Loop)

 Besucher mit IDM-Session (Testfall A/B):
   … 302 idm/authorize?…&prompt=none ──▶ IDM (idm_sso vorhanden) ◀─ 302 …/callback?code=…
   AI Studio: Token-Exchange, Set-Cookie aistudio_session, 302 /register?plan=free → App (eingeloggt)
```

**Beide Richtungen (Stand 2026-12-21):** Silent Auth gilt symmetrisch für **beide** Dienste — nicht nur beim AI-Studio-Boot, sondern auch beim **Öffnen der Website** (`julyve.de`). Das Website-Frontend (`components/SilentAuthBoot.tsx`, gemountet in `_app.tsx`) verfährt beim Öffnen **ohne** `julyve_web_session` identisch zur Studio-Boot-Logik (oben, Schritt 1–4): einmaliger Top-Level-Redirect `/api/auth/login?prompt=none&return_to=<Pfad>` (nur ausgelöst, wenn `/api/me` keine Session meldet), Loop-Schutz über den Marker `sso=none` (wird per `history.replaceState` entfernt) plus sessionStorage-Cooldown (`julyve_silent_auth_ts`, 30 s), bei `error=login_required`/`interaction_required`/`consent_required` räumt der Callback die Temp-Cookies auf, setzt **keine** Session und leitet auf `return_to?sso=none` zurück — die Seite rendert anonym, ohne Header-Änderung. Hat der Browser eine IDM-Master-Session (z. B. nach dem Login im AI Studio), zeigt der Navbar nach dem bloßen Öffnen den Avatar. Der Klick auf „Login" bleibt als interaktiver Fallback unverändert.

**Token-Regel OIDC-Modus (Stand 2026-12-21):** Im OIDC-Modus gibt das AI-Studio-BFF **keine stateless Tokens an das Frontend aus** — `GET /api/auth/bff` liefert nur `{user, authentication}`, kein `token`-Feld mehr. Die lokale AI-Studio-Session hängt ausschließlich an der httpOnly-BFF-Session (`aistudio_session`), die vom IDM-Back-Channel-Logout terminiert wird; das Frontend speichert im OIDC-Pfad nichts im localStorage (`ki-dev-token`). Damit gilt der Grundsatz „lokale Session ≤ IDM-Session" (Session-Semantik, nicht Token-exp). Boot-Reihenfolge im Studio-Frontend: BFF-Session-Check **vor** dem localStorage-Pfad; der App-/UserMenu-Logout räumt `ki-dev-token` auch dann, wenn er nur einen Legacy-Bearer enthält. Der HS256-Dual-Stack (Bearer aus `/api/auth/login`, `fangeIdmSsoTokenAb`) bleibt für Legacy-Direktlogins (Registrierung/Passwort) unverändert — diese Tokens sind Login-Tokens, keine SSO-Session-Ersatzobjekte. Testfall H prüft seit 2026-12-21 strikt das sichtbare Logout (Login-Formular, kein User-Menü, kein Token im localStorage).

**Cookie-Regeln (Konsequenz aus AD-v009-02):** Weder `idm_sso` noch `julyve_web_session` noch `aistudio_session` tragen ein `Domain`-Attribut (Host-Only), alle `SameSite=Lax`. `SameSite=None` und `.julyve.de`-Wildcards sind **nicht** Teil der Lösung: Der Wechsel Website → AI Studio ist eine Top-Level-Navigation (Link-Klick, auch mit `target=_blank`); Lax-Cookies werden gesendet, und die Silent Auth benötigt kein zwischen den Hosts geteiltes Cookie. `set_cookie` und `delete_cookie` verwenden identische Attribute. Das IDM löscht beim Logout zusätzlich einmalig die Legacy-Variante `Domain=.julyve.de` des `idm_sso`-Cookies, damit versehentlich ausgelieferte Wildcard-Cookies verschwinden.

**Secure-Flag-Regel (Stand 2026-12-21):** Das `idm_sso`-Cookie trägt das `Secure`-Flag, sobald der `IDM_ISSUER` per `https://` erreichbar ist (Test/Prod hinter dem Cloudflare-Tunnel). Lokale Dev-Instanzen (`IDM_ISSUER=http://localhost:8090`, kein TLS) setzen das Flag **nicht** — ein Secure-Cookie über `http://` würde der Browser still verwerfen. Die ENV-Logik entscheidet (`secure=ISSUER.startswith("https")`), kein hartkodierter Soll-Zustand. Die BFF-Session-Cookies (`julyve_web_session`, `aistudio_session`) setzen `Secure` analog ihrer bestehenden `NODE_ENV`/localhost-Logik. Gilt entsprechend auch für `delete_cookie` (identische Attribute beim Löschen).

**Legacy-Cookie `julyve_user` (Website, Stand 2026-12-21):** Auch das Legacy-Session-Cookie `julyve_user` (Password-Grant, z. B. nach der Registrierung) ist Host-Only — **kein** `Domain=.julyve.de` mehr (widersprich AD-v009-02). Die Website löscht beim Logout zusätzlich einmalig die Wildcard-Variante `Domain=.julyve.de` des `julyve_user`, gespiegelt zum IDM-Vorgehen beim `idm_sso`-Cleanup, damit bereits ausgelieferte Wildcard-Cookies verschwinden.

**Testfälle (Playwright, jeweils neuer Browser-Context, Cookies + localStorage leer):** A) Website-Login → CTA „Jetzt kostenlos bauen“ → AI Studio eingeloggt ohne Formular. B) Website-Login → direkt AI Studio → eingeloggt. C) Anonym → `/register?plan=free` → Register-Formular sichtbar, kein IDM-Login-Screen, kein Loop. D) Abmelden im AI Studio → AI Studio erneut öffnen → Login nötig; Website ebenfalls ausgeloggt. E) Danach A) erneut. F) Kein Cookie `idm_sso`/`julyve_web_session`/`aistudio_session`/`julyve_user` mit Domain `.julyve.de`. G) IDM-Logout räumt eine ggf. noch vorhandene Wildcard-Variante des `idm_sso` weg. H) Login Website → AI Studio eingeloggt → Abmelden auf der **Website** → AI Studio neu laden → ausgeloggt. I) Login AI Studio → Website durch **bloßes Öffnen** eingeloggt (Silent Auth, kein Login-Klick) → Abmelden im **AI Studio** → Website neu laden → ausgeloggt (Back-Channel-Logout, `backchannel_logout_uri` für `website` + `aistudio` in `clients.json`/`clients.prod.json`). S) Cookie-Inspektion: `idm_sso` trägt das `Secure`-Flag.

### 16.6.3 Token-Validierung, UserInfo-Abgleich und JML-Leaver-Enforcement
Wie werden laufende Dienst-Sessions validiert und bei JML-Ereignissen (insb. *Mover* = Rollenentzug, *Leaver* = Deaktivierung gemäß `konzept-c4e3e9`) entzogen?

1. **Lokale Fast-Path-Validierung (0 ms Netzwerk-Overhead):**
   Bei regulären API-Requests validiert der Dienst das hinterlegte `access_token` lokal anhand der gecachten RS256-Public-Keys aus dem IDM JWKS-Endpunkt (`http://julyve-idm-api:8090/.well-known/jwks.json`).
2. **Periodischer UserInfo-Abgleich & Token-Refresh (alle 15 Minuten):**
   Da `access_token_ttl` auf 15 Minuten (900 Sekunden) begrenzt ist, muss das Dienst-Backend nach Ablauf über den Endpunkt `POST http://julyve-idm-api:8090/oauth/token` (`grant_type=refresh_token`) ein neues Token-Paar anfordern bzw. `GET http://julyve-idm-api:8090/oauth/userinfo` abrufen.
   * Ist der Nutzer im IDM zwischenzeitlich auf `status = deactivated` gesetzt worden (Leaver-Prozess), verweigert das IDM den Refresh mit `HTTP 401 invalid_grant`. Der Dienst löscht daraufhin sofort seine lokale Session.
3. **Echtzeit-Invalidierung via OIDC Back-Channel Logout (RFC 8959):**
   Klickt ein Nutzer in irgendeinem Dienst auf "Abmelden" oder löst ein Administrator im IDM den Leaver-Workflow aus:
   * Der Dienst leitet den Browser zu `https://idm.julyve.de/oauth/logout?id_token_hint=...&post_logout_redirect_uri=...` weiter.
   * Das IDM löscht die Master-Session `idm_sess:{sid}` in Redis und setzt das Cookie `julyve_idm_sso` zurück.
   * Parallel sendet das IDM asynchron einen signierten `logout_token` (JWT mit Claim `events: {"http://schemas.openid.net/event/backchannel-logout": {}}` und `sid`) per Server-to-Server `POST` an die je Client konfigurierten `backchannel_logout_uri` aller drei Dienste (siehe 16.4.2, z.B. `http://aistudio-api:8000/api/auth/backchannel-logout`).
   * Das AI Studio schlägt die `sid` im Redis-Set `studio_sid_index:{sid}` nach und löscht sämtliche verknüpften `studio_sess:*`-Einträge. Der Nutzer ist damit innerhalb von Millisekunden auf allen drei Plattformen ausgeloggt.

---

## 16.7 Migration-Plan (pro Dienst)

Die Umstellung erfolgt schrittweise pro Dienst, zuerst auf der Test-Umgebung (`avs-neo` / `aistudio-test.julyve.de`, Datenbank `postgresdb_test`), anschließend nach Verifikation auf Produktion.

### 16.7.1 Dienst 1: Website (`julyve.de`) — Von Password Grant zu OIDC
* **Ist-Zustand:** Login-Komponente sendet `POST` mit `username` & `password` an Website-API, welche `grant_type=password` am IDM aufruft.
* **Migrationsschritte:**
  1. Registrierung des OIDC-Clients `website` im IDM (Migration 0024).
  2. Bereitstellung der Route-Handler `/api/auth/login`, `/api/auth/callback`, `/api/auth/logout` und `/api/auth/backchannel-logout` im Website-Projekt (BFF-Pattern mit Redis-verwalteter Web-Session statt JWT-Cookies, siehe 16.5.2).
  3. Umbau des "Anmelden"-Buttons im Header von `julyve.de`: Statt ein Modal mit Eingabefeldern für E-Mail/Passwort zu öffnen, verlinkt der Button direkt auf `<a href="/api/auth/login">Anmelden</a>`.
  4. Entfernung der alten Login-Formular-Komponente und des Password-Grant-API-Proxys aus dem Website-Code.
  5. **Deaktivierung des Password Grants im IDM:** Sobald die Website migriert ist, wird `password` aus den erlaubten Grant-Types im IDM global entfernt.
* **Nutzer-Impact:** Keine Datenmigration nötig, da die Website bereits gegen die IDM-Nutzertabelle authentifiziert hat.

### 16.7.2 Dienst 2: Wiki (`wiki.julyve.de`) — Härtung und Harmonisierung
* **Ist-Zustand:** Nutzt bereits OIDC mit Client `wiki`.
* **Migrationsschritte:**
  1. Prüfung der bestehenden Client-Konfiguration in `julyve_enterprise.oauth_clients`: Aktivierung von `require_pkce = TRUE`, falls noch nicht erzwungen.
  2. Anpassung der Scopes auf `openid profile email roles`, damit RBAC-Rollen (`admin`, `user`, `viewer`) aus dem IDM automatisch auf Wiki-Berechtigungsgruppen gemappt werden.
  3. Konfiguration der `post_logout_redirect_uris` für konsistentes Single Logout.

### 16.7.3 Dienst 3: AI Studio (`aistudio-test.julyve.de`) — Von lokaler Auth zu IDM OIDC
Dies ist der kritischste Migrationspfad, da das AI Studio bisher eine eigene Nutzerverwaltung und HS256-Tokens verwendet hat.

* **Schritt 1: Identitäts-Abgleich & User-Mapping (Migration 0025 im AI Studio)**
  Die bestehenden Nutzer im AI Studio (Julian, Yvonne, Harald gemäß `konzept-c4e3e9`) müssen mit ihrer unveränderlichen IDM-Subject-ID (`sub`, z.B. `usr_01HV8...`) verknüpft werden, damit bestehende Workspaces, Chat-Verläufe und EA-Inventory-Objekte erhalten bleiben.
  * Die Tabelle `users` im AI Studio erhält die Spalte `idm_sub VARCHAR(64) UNIQUE`.
  * Da im IDM E-Mail-Adressen AES-256-GCM-verschlüsselt sind, erfolgt der einmalige Abgleich über den deterministischen Blind-Index (`email_bidx`) bzw. über den internen Admin-Export des IDM.
* **Schritt 2: Dual-Stack Auth-Middleware (Übergangsphase für Service-Accounts)**
  Die FastAPI-Dependency `get_current_user` im AI Studio wird umgebaut:
  * Sie prüft primär das `aistudio_session`-Cookie (BFF-Session aus OIDC) bzw. einen `Authorization: Bearer <RS256-IDM-Token>` Header (validiert gegen IDM JWKS).
  * *Ablehnung alter HS256-Tokens:* Nach Abschluss des Cutovers wird die lokale HS256-Signaturprüfung deaktiviert. Lokale Passwort-Hashes (`password_hash` in der AI Studio DB) werden genullt.
* **Schritt 3: UI-Umbau & Redirect auf Kapitel-02-Startseite**
  * Die Route `/login` im AI Studio Frontend rendert kein Formular mehr, sondern löst sofort einen Redirect auf `/api/auth/login` aus.
  * Nach erfolgreichem Callback leitet das Backend den Nutzer gemäß Kapitel 02 (UI-Konzept v008) auf `/w/{workspace_slug}/chat` weiter.
  * Das User-Menü oben rechts (`[JD]` in der globalen Top-Navigationsleiste v008) verlinkt bei Klick auf "Abmelden" auf `/api/auth/logout`.

---

## 16.8 Security

Die Implementierung des zentralen SSO-Session-Brokers unterliegt strikten Sicherheitsanforderungen, um Token-Leakage, CSRF, Session-Fixation und Replay-Attacken auszuschließen.

### 16.8.1 OIDC & OAuth 2.0 Härtungsmaßnahmen
1. **Zwingendes PKCE (`S256`):** Obwohl alle drei Dienste Confidential Clients sind (und sich am Token-Endpunkt mit `client_secret` authentifizieren), erzwingt das IDM für jeden Authorization-Request `code_challenge_method=S256`. Dies verhindert Authorization Code Injection Attacks.
2. **State & Nonce Enforcement:**
   * `state`: Kryptographisch zufälliger 256-Bit-Wert (`secrets.token_urlsafe(32)`), **doppelt gebunden**: (a) an den temporären Redis-Handshake-Hash (`oidc_state:{state}`, TTL 300 s) und (b) als HttpOnly-Cookie an den initiierenden Browser (`aistudio_oidc_state` beim FastAPI-Client; Temp-Cookies `oidc_state`/`oidc_nonce`/`oidc_verifier` beim Next.js-Client). Der `/api/auth/callback` gleicht Cookie-Wert und Query-Parameter ab (Konstantzeit-Vergleich) und antwortet bei Mismatch mit `400 Bad Request`. Diese Cookie-Bindung verhindert Login-CSRF bzw. Session-Fixation: Ein Angreifer kann seinen eigenen Authorization Code nicht in den Browser eines Opfers einschleusen und dort eine BFF-Session in seinem Account erzeugen.
   * `nonce`: Wird im Authorization-Request übergeben, vom IDM unverändert in das signierte `id_token` geschrieben und vom Dienst-Backend nach dem Token-Austausch geprüft. Verhindert Token-Replay-Angriffe.
3. **Striktes Redirect-URI-Matching:** Das IDM erlaubt keinerlei Wildcards (`*`) bei der Validierung von `redirect_uri`. Jede Callback-URL muss exakt (String-Equality) mit einem Eintrag im Array `oauth_clients.redirect_uris` übereinstimmen.
4. **Authorization Code One-Time-Use & Kurze TTL:** Ein vom IDM ausgestellter Authorization Code hat eine maximale Lebensdauer von **60 Sekunden** und wird beim ersten Einlösen am `/oauth/token`-Endpunkt atomar in Redis invalidiert. Wird ein bereits eingelöster Code ein zweites Mal präsentiert, widerruft das IDM sofort alle über diesen Code ausgestellten Tokens.

### 16.8.2 Cookie- und Transport-Sicherheit
Alle Session-Cookies (`julyve_idm_sso`, `aistudio_session`, `julyve_web_session`) müssen mit folgenden Attributen gesetzt werden:
* `HttpOnly`: Verhindert das Auslesen des Cookies über `document.cookie` bei Cross-Site-Scripting (XSS). Kein JWT (`access_token` oder `refresh_token`) darf jemals im `localStorage` oder `sessionStorage` des Browsers abgelegt werden.
* `Secure`: Übertragung ausschließlich über TLS-verschlüsselte Verbindungen (`https://`).
* `SameSite=Lax`: Erlaubt das Mitsenden des Cookies bei Top-Level-GET-Navigationen (notwendig für den Redirect vom Dienst zum IDM und zurück), blockiert jedoch das Mitsenden bei Cross-Origin-POST-Requests.
* **Host-Only Scope:** Es wird bewusst **kein** `Domain=.julyve.de` Attribut gesetzt. Jedes Cookie ist exklusiv an den exakten Hostnamen des jeweiligen Dienstes gebunden.

### 16.8.3 PII-Schutz und asymmetrische Kryptographie
* **Asymmetrische Signatur (RS256):** Das IDM signiert sämtliche Tokens mit seinem privaten RSA-2048/4096-Schlüssel. Die Dienste besitzen lediglich den öffentlichen Schlüssel (abgerufen via JWKS). Selbst bei einer vollständigen Kompromittierung des Website- oder Wiki-Containers kann ein Angreifer keine gültigen Tokens für das AI Studio fälschen.
* **PII-Verschlüsselung im Ruhezustand:** Gemäß `konzept-c4e3e9` (Migration 0020) bleiben `email_encrypted` und `name_encrypted` in der Datenbank AES-256-GCM-verschlüsselt. Die Entschlüsselung mittels KMS-KEK erfolgt ausschließlich im Arbeitsspeicher des IDM zum Zeitpunkt der Token-Ausstellung bzw. beim Abruf von `/oauth/userinfo`.

### 16.8.4 Secret-Rotation (OIDC-Client-Secrets) — etablierte Praxis (Stand 21.12.2026, erprobt am `website`-Client)

1. **Neues Secret:** `secrets.token_urlsafe(32)` (43 Zeichen base64url, >= 32 Byte Entropie). Referenz in Doku/Task nur als SHA-256-Präfix, nie im Klartext.
2. **Alle Touchpoints setzen** (9 Stellen beim `website`-Client): IDM-Test-Volume `/app/data/oidc/clients.json` (`docker exec julyve-idm-api python3 …`), IDM-Repo-Kopie `oidc/clients.test.json`, IDM-Prod Bind-Mount `oidc/clients.prod.json` (=live), `julyve-website/.env.test`, Root-`.env`, `.env.prod`. Deploy-Anker: Staging `--env-file .env.test -p julyve-web-staging`, Prod `--env-file .env.prod -p julyve-web` (jeweils `up -d --no-deps --force-recreate <service>`).
3. **Kein IDM-Restart nötig:** `_load_oidc_clients()` liest die Client-Registry pro Request; File-Edit greift sofort (empirisch verifiziert am 21.12.2026). Website-Container brauchen nach `.env`-Änderung nur Recreate; Env-Diff per `docker inspect` muss **ausschließlich** `IDM_CLIENT_SECRET_WEBSITE` zeigen.
4. **Empirische Alt/Neu-Verifikation statt Fake-Code-Probe:** Der Token-Endpoint prüft den Authorization-Code **vor** der Client-Auth — ein Fake-Code liefert immer `401 invalid_grant` und beweist NICHTS übers Secret. Korrekt ist der **Authorize-Dance**: `POST /api/auth/authorize` (`response_type=code`, PKCE S256, QA-User-Credentials) → Code aus `Location`-Header → `POST /api/auth/token` mit dem zu testenden Secret. Erwartet: altes Secret → `401 {"detail":{"error":"invalid_client"}}`, neues Secret → `200` (Token-Set). Baseline vor der Rotation: altes Secret → `200`.
5. **Browser-Flows je Stack + Full-Suite:** Website-Login (OIDC via „Login"-CTA → IDM-Formular → Callback → BFF-Session), Logout-Symmetrie, Registrierungs-Pfad (seit V005 über `aistudio[ -test].julyve.de/register?plan=free`, JML-Join; die Website-`/register`-Page ist 404 — nur `/api/register` existiert als API), dann `e2e_silent_auth.py` (A–I+S, `E2E_ENV=test|prod`, 24/24).
6. **QA-Reste aufräumen:** IDM-User per Service-Key-API löschen; Studio-Seite: `julyve_ws_*`-Schema `DROP CASCADE` + Memberships/Workspaces/Enterprise-User-Zeilen löschen (PII-Spalten sind verschlüsselt — Suche über `created_at`-Fenster statt Email).
7. **Git-Hygiene:** `git check-ignore -v` für `.env*` (Website-Catch-all) und `oidc/clients*.json` (IDM); Restwert-Sweep `rg --hidden --no-ignore -F <alter Wert>` = 0 Treffer außer bewusst verbleibenden Lokalstellen (Backup-Mirror), die nach der Rotation zu löschen sind.
8. **AI Studio hat ZWEI Env-Datei-Sets pro Environment** (21.12.2026, t_c245f3a4): Root-`.env.test`/`.env.prod` (für den `--env-file`-Deploy-Pfad) UND `test/.env`/`prod/.env` (Compose-Projekt-`.env`: Interpolation + `env_file` — der operative Recreate-Pfad aus dem Service-Verzeichnis). Der nächtliche Rotationsschreibvorgang vom 21.12. (01:06, beide Root-Dateien in einer Sekunde) schrieb den PROD-Wert des `aistudio`-Secrets auch in die Root-`.env.test` — unbemerkt, weil der Test-Stack faktisch aus `test/.env` recreatet wurde; ein künftiger `--env-file .env.test`-Recreate hätte `invalid_client` produziert. Nach jeder Rotation BEIDE Sets gegen die IDM-Client-Registry per SHA-256-Präfix abgleichen (Korrektur 21.12.: Root-`.env.test` auf Test-Registry-Wert + Angleich von `KI_IDM_SERVICE_KEY`/`IDM_SERVICE_KEY`/`REDIS_URL` an die Test-Wahrheit; kein Recreate nötig, da die Laufzeit bereits sauber war).

9. **Gleiche Drift-Klasse beim DB-Passwort** (21.12.2026, t_89f5c61e): Beide Projekt-`.env`s (`test/.env`, `prod/.env`, 17:21-Schreibvorgang) hielten in `POSTGRES_DB_PASSWORD` einen 20-Zeichen-Restwert der Vor-Rotation (SHA-256-Präfix `b3aeb2180358`), während `POSTGRES_PASSWORD` (Root- UND Projekt-.env) bereits den operativen Wert (`56cb563624f7`) trug — interpoliert wird aber nur `${POSTGRES_DB_PASSWORD:?}` in `DATABASE_URL` (test/docker-compose.yml:92, prod/docker-compose.yml:73; Prod-Pfad sourct `deploy-prod.sh` zusätzlich `prod/.env` in die Shell, Shell gewinnt). Der nächste Recreate/Prod-Deploy hätte also die DB-Verbindung beider Stacks gebrochen (nicht passiert, weil die 18:39/18:45-Creates mit Shell-Override des korrekten Werts liefen). Behebung per Byte-exakter Skriptübertragung des Root-Werts (parsen, nie Klartext drucken — Vorsicht: `docker compose config`-Ausgabe enthüllt Env-Werte in KV-Zeilen, die Terminal-Redaktion umgehen; output immer in-process parsen und nur SHA-256-Präfixe drucken). Verifikation: Interpolation beider Deploy-Pfade via `compose config` (DATABASE_URL-Pw = `56cb…`) UND der einzige aussagekräftige Auth-Test nach dem pg_hba-Trust-Fallstrick — asyncpg-TCP-Connect vom App-Netzwerk (`aistudio-test` → `postgres_db:5432/postgresdb_test`, `aistudio-prod` → `postgresdb_prod`: AUTH_OK mit `SELECT 1`); Socket/localhost-psql im `postgres_db`-Container akzeptiert beide Werte und beweist nichts. Container-Env war durch die 18:39/18:45-Creates bereits korrekt — kein Recreate nötig, nur die beiden Projekt-.env-Dateien korrigiert (beide Sets je einer Zeile, `b3ae…` → `56cb…`).

---

## 16.9 Cross-References

Dieses Kapitel verknüpft und erweitert folgende bestehende Architektur-Kapitel von Julyve AI Studio:

1. **IDM-System (`konzept-c4e3e9` — JML + RBAC + PII-Verschlüsselung):**
   * Kapitel 16 setzt auf dem in `konzept-c4e3e9` definierten IDM-Kern auf (`email_bidx` für Login-Lookups, AES-256-GCM für PII, RBAC-Rollen `admin` / `user` / `viewer`).
   * Es löst die in `konzept-c4e3e9` dokumentierte Inkompatibilität auf (*"Studio-HS256-Tokens sind bewusst NICHT IDM-gültig (401 korrekt)"*), indem das AI Studio seine eigene HS256-Token-Generierung aufgibt und vollständig auf RS256-Tokens des IDM wechselt.
   * JML-Leaver-Prozesse wirken durch den zentralen Session-Broker und Back-Channel-Logout nun unmittelbar auf alle drei Dienste.
2. **Kapitel 02 (UI-Konzept v008 — 5-Haupt-Navigationen & Chat-Einstieg):**
   * Abschnitt 2.1 definiert `/w/{workspace_slug}/chat` als obligatorische Standard-Startseite nach dem Login. Der in Abschnitt 16.5.1 spezifizierte OIDC-Callback-Handler des AI Studios wertet den `workspaces`-Claim des IDM-Tokens aus und leitet den Nutzer direkt in den produktiven Sidecar-Chat seines primären Workspaces (z.B. `/w/ahd-prod/chat`).
   * Das Profil-Badge (`[JD]`) in der globalen Top-Navigationsleiste bezieht Name, Initialen und Rolle direkt aus den OIDC-Claims der BFF-Session.
3. **Kapitel 04 (Multi-Tenant-Architektur & PostgreSQL Row-Level Security / RLS):**
   * Nach erfolgreicher OIDC-Authentifizierung injiziert die AI-Studio-Middleware die verifizierte `sub` (IDM User-ID) sowie den aktiven `workspace_slug` und die `role` in die PostgreSQL-Session-Variablen (`SET LOCAL app.current_user_id = ...; SET LOCAL app.current_workspace = ...;`), wodurch die RLS-Policies in den Workspace-Schemata (`postgresdb_test`) nahtlos greifen.

---

## 16.10 Implementation-Phasen

Die Umsetzung erfolgt in 4 sequentiellen Phasen. Gemäß Deployment-Direktive aus `konzept-c4e3e9` wird jede Phase zuerst auf dem Test-Stack (`avs-neo` / `aistudio-test.julyve.de`, DB `postgresdb_test`) ausgerollt und verifiziert, bevor der Rollout auf Produktion erfolgt.

### Phase 1: IDM Session-Broker & Client-Provisioning (Fundament)
* [ ] **Task 1.1:** Alembic-Migration `0024_register_sso_clients` im IDM ausführen (Anlegen der Confidential Clients `website` und `aistudio`, Erzwingen von PKCE `S256` für `wiki`).
* [ ] **Task 1.2:** Implementierung und Härtung des IDM-Master-Session-Cookies (`julyve_idm_sso`, Redis-backed, TTL 24h) am `/oauth/authorize`-Endpunkt für Silent Authentication.
* [ ] **Task 1.3:** Erweiterung des IDM Token-Generators um den `workspaces`-Claim und den `sid`-Claim (Session-ID) im `id_token`.
* [ ] **Task 1.4:** Implementierung des End-Session-Endpunkts (`GET /oauth/logout`) inkl. asynchronem OIDC Back-Channel-Logout-Dispatcher im IDM.

### Phase 2: Migration AI Studio (`aistudio-test.julyve.de`)
* [ ] **Task 2.1:** Alembic-Migration `0025_link_idm_sub` im AI Studio: Hinzufügen von `idm_sub` zur User-Tabelle und Zuordnung der Bestandsnutzer (Julian, Yvonne, Harald) über den IDM-Blind-Index.
* [ ] **Task 2.2:** Implementierung des OIDC-Routers (`/api/auth/login`, `/api/auth/callback`, `/api/auth/logout`, `/api/auth/backchannel-logout`) gemäß Abschnitt 16.5.1.
* [ ] **Task 2.3:** Umstellung der FastAPI Auth-Middleware von lokaler HS256-Prüfung auf BFF-Session + IDM JWKS (RS256) Verifikation.
* [ ] **Task 2.4:** Entfernung des lokalen Login-Formulars im AI Studio Frontend; Redirect auf `/api/auth/login` und Weiterleitung nach Callback auf `/w/{workspace_slug}/chat` (Kapitel 02).

### Phase 3: Migration Website (`julyve.de`) & Harmonisierung Wiki (`wiki.julyve.de`)
* [ ] **Task 3.1:** Implementierung der OIDC-Route-Handler (`/api/auth/login`, `/api/auth/callback`, `/api/auth/refresh`, `/api/auth/logout`, `/api/auth/backchannel-logout`) im Website-Projekt gemäß Abschnitt 16.5.2 (BFF-Pattern: Redis-Session statt JWT-in-Cookie).
* [ ] **Task 3.2:** Ersatz des Passwort-Eingabe-Modals auf `julyve.de` durch einen direkten Redirect-Link zum OIDC-Login.
* [ ] **Task 3.3:** Aktivierung von PKCE und Rollen-Scope-Mapping (`roles`) für den bestehenden Client `wiki` auf `wiki.julyve.de`.

### Phase 4: E2E-Verifikation, Legacy-Deaktivierung & Prod-Cutover
* [ ] **Task 4.1:** Automatisierte Playwright-E2E-Tests über alle 3 Dienste:
  * Testfall A: Login auf Website -> Wechsel zu AI Studio -> Silent Auth ohne Passworteingabe -> Landung auf `/w/ahd-prod/chat`.
  * Testfall B: Logout im AI Studio -> Prüfung, dass Session im Wiki und auf Website ebenfalls beendet ist.
  * Testfall C: JML-Leaver-Test (Deaktivierung eines Test-Nutzers im IDM -> sofortiger Entzug des Zugriffs im AI Studio).
* [ ] **Task 4.2:** Globale Abschaltung des `password` Grant-Types im IDM (`/api/auth/token` akzeptiert keine Klartext-Passwörter mehr) sowie Entfernung des alten HS256-Login-Endpunkts im AI Studio.
* [ ] **Task 4.3:** Rollout der verifizierten Stände auf die Produktionsumgebung (`julyve.de`, `wiki.julyve.de`, `aistudio.julyve.de`).

---

## ArchitekturEntscheide (ADs)

### AD-v009-01: OIDC Authorization Code Flow mit PKCE als einziger Authentifizierungs-Standard
* **Status:** Entschieden
* **Kontext:** Die drei Julyve-Dienste nutzen aktuell drei unterschiedliche Auth-Mechanismen (Password Grant auf Website, OIDC im Wiki, lokale HS256-Auth im AI Studio). Dies verhindert SSO, untergräbt die zentrale PII-Verschlüsselung aus `konzept-c4e3e9` und verletzt OAuth2 Security Best Practices.
* **Entscheidung:** Alle Nutzer-Dienste müssen als OIDC Confidential Clients über den Authorization Code Flow mit PKCE (`S256`) gegen das IDM authentifizieren. Der OAuth2 Password Grant und die lokale AI Studio Authentifizierung werden vollständig entfernt.
* **Konsequenzen:**(+) Zentrale Durchsetzung von JML, RBAC und PII-Schutz; (+) Echtes Single Sign-On über alle Dienste; (-) Erfordert serverseitige Callback-Handler in allen Diensten.

### AD-v009-02: Host-Only Session-Cookies mit zentraler IDM-Broker-Session statt Wildcard-Domain-Cookies
* **Status:** Entschieden
* **Kontext:** Um Session-Sharing zwischen `julyve.de`, `wiki.julyve.de` und `aistudio.julyve.de` zu ermöglichen, könnte entweder ein einzelnes Wildcard-Cookie (`Domain=.julyve.de`) genutzt werden oder eine zentrale Session auf `idm.julyve.de` in Kombination mit isolierten Host-Only-Cookies pro Dienst.
* **Entscheidung:** Es werden strikt **keine** `.julyve.de` Wildcard-Cookies verwendet. Das IDM hält die Master-Session über ein Host-Only-Cookie (`julyve_idm_sso`) auf `idm.julyve.de`. Jeder Dienst verwaltet nach dem Token-Austausch seine eigene Host-Only-BFF-Session (`aistudio_session`, `julyve_web_session`). Session-Sharing erfolgt über OIDC Silent Authentication (302 Redirect über das IDM).
* **Konsequenzen:** (+) Strikte Isolation der Sicherheitsdomänen (Blast-Radius-Minimierung bei Subdomain-Kompromittierung); (+) Volle Kompatibilität mit dem Standard-OIDC-Protokoll; (-) Einmaliger, für den Nutzer unsichtbarer HTTP-302-Redirect über `idm.julyve.de` beim ersten Aufruf eines weiteren Dienstes (~20 ms Latenz).

### AD-v009-03: Ablösung lokaler AI Studio HS256-Tokens durch asymmetrische IDM RS256-Tokens
* **Status:** Entschieden
* **Kontext:** Das AI Studio signierte bisher eigene JWTs symmetrisch mit HS256. Das IDM lehnte diese Tokens mit `HTTP 401` ab (`konzept-c4e3e9`). Zudem konnten Dienste die Authentizität von Tokens nicht prüfen, ohne das geheime Signatur-Secret zu teilen.
* **Entscheidung:** Die Token-Ausstellung erfolgt exklusiv im IDM mittels asymmetrischer RS256-Signatur. Dienste validieren Tokens lokal und zustandslos gegen den öffentlichen JWKS-Endpunkt des IDM (`http://julyve-idm-api:8090/.well-known/jwks.json`).
* **Konsequenzen:** (+) Kein geteiltes `JWT_SECRET` zwischen IDM und Diensten nötig; (+) AI Studio kann mit dem erhaltenen Access-Token direkt autorisierte Calls gegen IDM-APIs ausführen; (-) Einmalige Migration der AI Studio `users`-Tabelle auf `idm_sub` erforderlich.

### AD-v009-04: Synchroner Token-Refresh (15 Min TTL) kombiniert mit OIDC Back-Channel Logout für JML-Enforcement
* **Status:** Entschieden
* **Kontext:** Gemäß `konzept-c4e3e9` müssen Leaver-Prozesse (Deaktivierung eines Mitarbeiters) und Mover-Prozesse (Rollenänderung) zeitnah in allen Diensten wirksam werden, ohne bei jedem einzelnen API-Request einen synchronen Roundtrip zum IDM durchzuführen.
* **Entscheidung:** Access-Tokens erhalten eine kurze Lebensdauer von 15 Minuten (`900s`), wodurch Dienste alle 15 Minuten über das Refresh-Token den aktuellen Status im IDM abfragen. Für sofortige Sperrungen (Leaver-Trigger oder User-Logout) implementiert das IDM den OIDC Back-Channel Logout (RFC 8959) über das interne Container-Netzwerk anhand der Session-ID (`sid`).
* **Konsequenzen:** (+) 0 ms Netzwerk-Overhead bei regulären API-Calls durch lokale JWKS-Prüfung; (+) Sofortige Session-Terminierung über alle 3 Dienste bei Logout oder Account-Sperrung; (-) Dienste müssen einen Index (`idm_sid -> local_session_id`) in Redis pflegen.

---

## 16.7 Implementierungs-Status (Stand 2026-12-19)

### 16.7.1 Localhost-OIDC-Fix (Browser-Login auf localhost)

**Problem:** Der OIDC Authorization Code Flow scheiterte auf `localhost` aus zwei Gründen:
1. `redirect_uri` war hartcodiert auf `https://aistudio.julyve.de/api/auth/callback` — der IDM lehnte `http://localhost:8080/api/auth/callback` als ungültige Redirect-URI ab.
2. `COOKIE_SECURE=true` verhinderte, dass der State-Cookie über HTTP (ohne TLS) vom Browser gesendet wurde.

**Lösung (in `auth_oidc.py`):**
- **Dynamische `redirect_uri`:** Bei `localhost`/`127.0.0.1` wird `redirect_uri` aus `request.base_url` konstruiert (z.B. `http://localhost:8080/api/auth/callback` für Prod, `http://localhost:8081/api/auth/callback` für Test). Produktion verwendet weiterhin die kanonische `OIDC_REDIRECT_URI`.
- **`secure=False` Cookie:** Bei Localhost wird das State-Cookie ohne `Secure`-Flag gesetzt, damit es über HTTP gesendet wird.
- **Redis-Handshake:** Die `redirect_uri` wird im State-Store (`oidc_state:{state}`) gespeichert und im Callback für den S2S-Token-Austausch wiederverwendet — verhindert Mismatch zwischen Login-Initiierung und Token-Exchange.
- **IDM `clients.json`:** Zusätzliche `redirect_uri`-Einträge für `http://localhost:8080/api/auth/callback` (Prod) und `http://localhost:8081/api/auth/callback` (Test) in der OIDC-Client-Registry.

**Deployment:** `auth_oidc.py` wird als `:ro` Volume-Mount in beide Container (`aistudio-prod`, `aistudio-test`) gemountet — kein Image-Rebuild nötig.

**Dateien:**
- `AI-Studio/prod/auth_oidc.py` + `AI-Studio/test/auth_oidc.py` — modifizierte OIDC-Logik
- `AI-Studio/prod/docker-compose.yml` + `test/docker-compose.yml` — Volume-Mount für `auth_oidc.py`
- `IDM/oidc/clients.prod.json` — localhost redirect_uris

### 16.7.2 IDM Passwort-Hash-Format

**Erkenntnis:** Das IDM verwendet `pbkdf2_sha256` mit **Hex-encoding** für Salt und Hash:
```
pbkdf2_sha256$120000$<32-char-hex-salt>$<64-char-hex-hash>
```
Salt wird mit `secrets.token_hex(16)` erzeugt (32 Hex-Zeichen als ASCII-String), NICHT mit `os.urandom(16)` (16 rohe Bytes). Falsche Salt-Länge führt zu "Ungültige Email oder Passwort" ohne weitere Fehlermeldung.

### 16.7.3 POSTGRES_PASSWORD fehlend

**Problem:** In `.env.prod` und `.env.test` war `POSTGRES_PASSWORD` nicht gesetzt. Die `DATABASE_URL` enthielt ein leeres Passwort, der DB-Pool scheiterte. `PG_ENABLED = bool(DATABASE_URL)` war aber `True` (URL war nicht-leer), sodass der Login-Code den PG-Pfad wählte und immer scheiterte.

**Lösung:** `POSTGRES_PASSWORD` in beiden `.env`-Dateien gesetzt, Container neu gestartet.

### 16.7.4 User-Provisioning: IDM-first

**Korrektur:** Das AI Studio `/api/auth/register` erstellt User nur in der lokalen `aistudio_*.users`-Tabelle, NICHT im IDM. Der korrekte Flow ist:
1. User wird im IDM angelegt (via IDM-API oder Admin-UI)
2. OIDC-Login im AI Studio → `login_via_idm()` auto-provisioniert den Studio-User aus den IDM-Claims
3. Der Register-Endpunkt ist Legacy/Dev-only und sollte für Produktiv-User nicht verwendet werden

**Bereinigung:** Der via Register erstellte `gehe.de`-User (ID `e0525b40-...`) wurde aus `aistudio_prod.users` und `workspace_memberships` gelöscht.

### 16.7.5 Verifizierte Logins

| Umgebung | Port | User | Login | Browser-Login |
|----------|------|------|-------|---------------|
| Prod IDM | 8091 | `gmx.de` | ✅ API | ✅ Browser (localhost:8080) |
| Prod IDM | 8091 | `gehe.de` | ✅ API | ✅ Browser (localhost:8080) |
| Dev IDM | 8090 | `gmx.de` | ✅ API | — |
| AI Studio Prod | 8080 | `gehe.de` | ✅ API | ✅ Browser (localhost:8080) |
| AI Studio Test | 8081 | `gmx.de` | ✅ API | — (folgt) |