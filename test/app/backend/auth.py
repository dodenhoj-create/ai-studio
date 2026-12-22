# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Benutzerkonten + JWT-Authentifizierung (Konzept §19.1 + §19.9).

Phase 2.3 (Gradual Migration): User-Daten liegen in PostgreSQL (`users`
Tabelle, subscription als JSONB), SOLANGE DATABASE_URL/PG_ENABLED gesetzt
ist. Ohne DATABASE_URL (PG_ENABLED=False) faellt jede Funktion transparent
auf das alte `users.json`-Verhalten zurueck — die _json_*-Funktionen sind
der interne Fallback und USERS_FILE bleibt deren Speicher.

Oeffentliche API ist async (FastAPI-Endpoints awaiten direkt). Ausnahme:
`lade_users()` und `speichere_users()` bleiben synchrone Kompatibilitaets-
Helfer (Dev-Modus-Checks in Middleware/Collab nutzen sie; PG-Zugriff
liefert dort einen stale-freundlichen lokalen Cache-Snapshot).

Passwort-Hashing via passlib[bcrypt], JWT via python-jose (HS256, 24h).
Secret kommt aus ENV `KI_JWT_SECRET` (Default: dev-secret-change-me).
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jose import JWTError, jwt
from passlib.context import CryptContext

from . import config
from .config import APP_DIR, DATA_DIR

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------ Konfig

USERS_FILE = DATA_DIR / "users.json"

# JWT-Secret: Priorität 1) ENV KI_JWT_SECRET, 2) ~/.ki_jwt_secret Datei, 3) dev-default
_env_secret = os.environ.get("KI_JWT_SECRET", "").strip()
if _env_secret:
    JWT_SECRET = _env_secret
else:
    _secret_path = Path.home() / ".ki_jwt_secret"
    if _secret_path.is_file():
        JWT_SECRET = _secret_path.read_text(encoding="utf-8").strip()
    else:
        JWT_SECRET = "dev-secret-change-me"
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = 24

# ------------------------------------------------ PostgreSQL (Phase 2.3)

from . import database  # noqa: E402  (unterhalb der JWT-Konfig, bewusst spaet)

PG_ENABLED = bool(getattr(config, "PG_ENABLED", False))

# Tests/CLI ohne Postgres: mit KI_PG_FORCED_OFF=true wird die PG-Spur
# deaktiviert, selbst wenn DATABASE_URL gesetzt ist (Fallback auf users.json).
PG_FORCED_OFF = False  # conftest setzt True; ENV-Steuerung unten

if os.environ.get("KI_PG_FORCED_OFF", "").strip().lower() in ("1", "true", "yes", "on"):
    PG_FORCED_OFF = True


def _pg_aktiv() -> bool:
    """Laeuft diese Operation auf PostgreSQL? (Gradual-Migration-Schalter).

    Daten-getrieben statt Modul-Konstante: config.PG_ENABLED wird bei jedem
    Call frisch gelesen — Tests/Deploy koennen die DB-Spur damit auch fuer
    bereits importierte Module umschalten.
    """
    if PG_FORCED_OFF:
        return False
    return bool(getattr(config, "DATABASE_URL", "")) and \
        bool(getattr(config, "PG_ENABLED", False))


from . import user_pii  # noqa: E402  (PII-Vault: AES-256-GCM + Blind-Index)


def _row_zu_user(row) -> dict | None:
    """asyncpg-Record -> User-Dict (Shapes wie users.json).

    asyncpg liefert JSONB ohne registrierten Codec als str zurueck, Rows als
    Record (dict-aehnlich) — `dict(row)` fuer volle Dict-Kompatibilitaet.
    subscription: None bleibt None, sonst json.loads(row['subscription']).

    Migration 0020 (PII, Saeule 1): email/name werden aus den
    AES-256-GCM-Spalten entschlüsselt und die Klartext-Spalten
    (email_*_plain) sowie die Roh-Envelopes/Blind-Indices NICHT im
    User-Dict ausgestellt (nur Display-Plaintext via decrypt_pii).
    """
    if row is None:
        return None
    u = dict(row)
    sub = u.get("subscription")
    if sub is not None and not isinstance(sub, dict):
        try:
            sub = json.loads(sub)
        except (TypeError, ValueError):
            sub = None
    u["subscription"] = sub  # None bleibt None (kein fiktives Default-Objekt)
    # PII-Entschlüesselung: Envelope -> Klartext (fail loud bei Defekt).
    email_enc = u.pop("email_encrypted", None)
    name_enc = u.pop("name_encrypted", None)
    u.pop("email_bidx", None)
    email_plain = u.pop("email_plain", None)      # Legacy vor Migration 0020
    name_plain = u.pop("name_plain", None)        # Legacy vor Migration 0020
    if email_enc:
        u["email"] = user_pii.decrypt_pii(email_enc)
    elif email_plain:  # Legacy-Zeile (Migration noch offenen?)
        u["email"] = str(email_plain)
    if name_enc:
        u["name"] = user_pii.decrypt_pii(name_enc)
    elif name_plain:
        u["name"] = str(name_plain)
    u["email"] = u.get("email") or ""
    u["name"] = u.get("name") or ""
    return u


_T_USERS: str = (f'"{config.PG_SCHEMA}".users'
                if getattr(config, "PG_SCHEMA", "") else "users")


def _t_users() -> str:
    """Qualifizierter Tabellenname der users-Tabelle (Schema-Isolation).

    Bewusst QUALIFIZIERT statt search_path-abhängig: die Shared-DB
    (postgresdb_prod) enthaelt mehrere 'users'-Tabellen (z.B. julyve_wiki.users
    aus dem Wiki-Container). Qualifizierte Namen sind immun gegen
    search_path-Abweichungen einzelner Connections/Rollen-Defaults.
    """
    return _T_USERS


def _sub_fuer_db(sub) -> str | None:
    """Subscription-Dict -> JSON-String fuer JSONB-Spalte (None bleibt None)."""
    if sub is None:
        return None
    return json.dumps(sub)

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ------------------------------------------------------------------ Helpers

def _hash_passwort(passwort: str) -> str:
    return _pwd_context.hash(passwort)


def _pruefe_passwort(passwort: str, hash_: str) -> bool:
    try:
        return _pwd_context.verify(passwort, hash_)
    except Exception:
        return False


# ------------------------------------------------ JSON-Fallback (users.json)
# Die alte users.json-Logik bleibt als interner Fallback erhalten
# (Gradual Migration): Ohne DATABASE_URL/PG_ENABLED laufen ALLE Operationen
# ueber diese _json_*-Funktionen — identisch zum Verhalten vor Phase 2.


def _lade_users() -> list[dict]:
    """Users aus users.json lesen (leere Liste wenn nicht vorhanden)."""
    if not USERS_FILE.is_file():
        return []
    try:
        daten = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        return daten.get("users", [])
    except (json.JSONDecodeError, KeyError):
        return []


def _schreibe_users(users: list[dict]) -> None:
    USERS_FILE.write_text(
        json.dumps({"users": users}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")


def _finde_user(email: str) -> dict | None:
    for u in _lade_users():
        if u["email"] == email:
            return u
    return None


async def _pg_nutzer_zaehlen() -> int:
    """Anzahl User in PostgreSQL (0 wenn kein Pool)."""
    pool = await database.get_pool()
    if pool is None:
        return 0
    return int(await pool.fetchval(f"SELECT count(*) FROM {_T_USERS}"))


async def _pg_lade_users() -> list[dict]:
    """Alle User aus PostgreSQL lesen (volle Dicts inkl. Hash)."""
    pool = await database.get_pool()
    if pool is None:
        return []
    rows = await pool.fetch(f"SELECT * FROM {_T_USERS}")
    return [_row_zu_user(r) for r in rows]


async def _pg_lade_users_solo() -> list[dict]:
    """Alle User per Einmal-Connection lesen (eigener Loop, sync-Cache-Init).

    Nutzt bewusst NICHT database.get_pool(): der App-Pool ist an den
    FastAPI-Loop gebunden und darf aus asyncio.run()-Loops nicht genutzt
    werden. asyncpg.connect() mit DSN ist loop-neutral (pro Call).
    """
    if not _pg_aktiv():
        return []
    import asyncpg
    con = await asyncpg.connect(database._dsn())
    try:
        if config.PG_SCHEMA:
            await con.execute(
                f'SET search_path TO "{config.PG_SCHEMA}", public')
        rows = await con.fetch(f"SELECT * FROM {_T_USERS}")
        return [_row_zu_user(r) for r in rows]
    finally:
        await con.close()


async def _pg_finde_user_by_email(email: str) -> dict | None:
    """User per Email aus PostgreSQL (INKL. passwort_hash — intern!).

    Migration 0020 (Saeule 1): Lookup via HMAC-SHA256-Blind-Index
    (WHERE email_bidx = hash(email)) — kein Klartext-Vergleich mehr.
    Fallback (nur solange die Legacy-Spalten existieren): email_plain.
    """
    pool = await database.get_pool()
    if pool is None:
        return None
    bidx = user_pii.blind_index(email)
    row = await pool.fetchrow(
        f"SELECT * FROM {_T_USERS} WHERE email_bidx = $1", bidx)
    if row is None:
        # Legacy-Fallback (vo der Migration 0020 angelegte Zeilen ohne bidx).
        try:
            row = await pool.fetchrow(
                f"SELECT * FROM {_T_USERS} WHERE email_plain = $1", email)
        except Exception as fehler:  # noqa: BLE001 — Spalte gedroppt: normal
            logger.debug("email_plain-Fallback nicht moeglich (Spalte "
                         "verschluesselt/gedroppt): %r", type(fehler).__name__)
    return _row_zu_user(row)


async def _pg_finde_user_by_id(user_id: str) -> dict | None:
    """User per ID aus PostgreSQL (INKL. passwort_hash — intern!)."""
    pool = await database.get_pool()
    if pool is None:
        return None
    row = await pool.fetchrow(f"SELECT * FROM {_T_USERS} WHERE id = $1", user_id)
    return _row_zu_user(row)


async def _pg_neuen_user_anlegen(user: dict) -> dict:
    """User-Dict in PostgreSQL INSERTen (ON CONFLICT DO NOTHING).

    Das uebergebene Dict muss id/name/email/passwort_hash bereits enthalten
    (Erstellung via _neues_user_dict — Hashing bleibt bcrypt wie bei JSON).
    subscription (falls im Dict) wird als JSONB via json.dumps geschrieben.

    Migration 0020 (Saeule 1): name/email werden AES-256-GCM-verschluesselt
    gespeichert (email + email_bidx + name_encrypted) — kein Klartext.
    """
    pool = await database.get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfuegbar")
    if await database.pii_migration_fertig():
        pii = user_pii.encrypt_user_fields(
            str(user.get("email") or ""), str(user.get("name") or ""))
        await pool.execute(
            f"""
            INSERT INTO {_T_USERS} (id, name_encrypted, email_encrypted,
                email_bidx, passwort_hash, rolle, verified,
                verify_token, created_at, subscription)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
            ON CONFLICT (id) DO NOTHING
            """,
            user["id"], pii["name_encrypted"], pii["email_encrypted"],
            pii["email_bidx"], user["passwort_hash"],
            user.get("rolle", "editor"), bool(user.get("verified", False)),
            user.get("verify_token"), user.get("created_at"),
            _sub_fuer_db(user.get("subscription")))
    else:
        # Migration noch offen (Legacy-Zeitraum): Alte Spalten behalten,
        # damit der Backfill beim naechsten Startup die Daten erfasst.
        await pool.execute(
            f"INSERT INTO {_T_USERS} ({schluessel}) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) "
            "ON CONFLICT (id) DO NOTHING", *werte)
    row = await pool.fetchrow(f"SELECT * FROM {_T_USERS} WHERE id = $1", user["id"])
    ergebnis = _row_zu_user(row)
    try:
        aktueller = await _pg_lade_users()
        cache_aktualisieren(aktueller)
    except Exception:
        logging.getLogger(__name__).warning(
            "PG-Cache-Refresh nach INSERT fehlgeschlagen", exc_info=True)
    return ergebnis


async def _pg_user_aktualisieren(user_id: str, felder: dict) -> dict | None:
    """Whitelist-basiertes UPDATE in PostgreSQL ($1=id, $2..$n=Felder).

    Migration 0020 (Saeule 1): name/email werden VERSCHLUESSELT gespeichert
    (name_encrypted / email_encrypted + email_bidx). Klartext-Felder im
    Aufrufer-Dict werden vor dem UPDATE expandiert.
    """
    if not felder:
        return await _pg_finde_user_by_id(user_id)
    if await database.pii_migration_fertig():
        pg_felder = {}
        pii_einzel: dict = {}
        for schluessel, wert in felder.items():
            if schluessel == "name" and wert is not None:
                pii_einzel["name"] = wert  # -> name_encrypted (ohne bidx)
            elif schluessel == "email" and wert is not None:
                pii_einzel["email"] = wert  # -> email_encrypted + email_bidx
            else:
                pg_felder[schluessel] = wert
        if pii_einzel.get("email", None) is not None \
                or "name" in pii_einzel:
            pii = user_pii.encrypt_user_fields(
                str(pii_einzel.get("email", "")),
                str(pii_einzel.get("name", "")))
            if "email" in pii_einzel:
                pg_felder["email_encrypted"] = pii["email_encrypted"]
                pg_felder["email_bidx"] = pii["email_bidx"]
            if "name" in pii_einzel:
                pg_felder["name_encrypted"] = pii["name_encrypted"]
        felder = pg_felder if pg_felder else felder
    whitelist = ({"name_encrypted", "email_encrypted", "email_bidx"}
                 if await database.pii_migration_fertig() else
                 {"name", "email"})
    whitelist = whitelist | {"passwort_hash", "rolle", "verified",
                             "verify_token", "created_at", "subscription",
                             "phone", "firma"}
    spalten, werte = [], []
    for idx, schluessel in enumerate(felder.keys(), start=2):
        if schluessel not in whitelist:
            raise ValueError(f"Feld nicht update-bar: {schluessel}")
        spalten.append(f"{schluessel} = ${idx}")
        wert = felder[schluessel]
        if schluessel == "subscription":
            wert = _sub_fuer_db(wert)
        werte.append(wert)
    pool = await database.get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL-Pool nicht verfuegbar")
    row = await pool.fetchrow(
        f"UPDATE {_T_USERS} SET {', '.join(spalten)} WHERE id = $1 "
        f"RETURNING *", user_id, *werte)
    ergebnis = _row_zu_user(row)
    try:
        aktueller = await _pg_lade_users()
        cache_aktualisieren(aktueller)
    except Exception:
        logging.getLogger(__name__).warning(
            "PG-Cache-Refresh nach UPDATE fehlgeschlagen", exc_info=True)

    # Fix #3 (Konzept §19.8): PII-Felder in julyve_enterprise.users
    # synchronisieren, damit Profiländerung in beiden Tabellen steht.
    # bytea-Spalten brauchen .encode('utf-8') wie im register()-Fix.
    if pii_einzel and pool is not None:
        try:
            idm_spalten = []
            idm_werte = []
            idx = 2
            if "email_encrypted" in pg_felder:
                idm_spalten.append(f"email_encrypted = ${idx}")
                idm_werte.append(pg_felder["email_encrypted"].encode("utf-8"))
                idx += 1
            if "email_bidx" in pg_felder:
                idm_spalten.append(f"email_bidx = ${idx}")
                idm_werte.append(pg_felder["email_bidx"])
                idx += 1
            if "name_encrypted" in pg_felder:
                idm_spalten.append(f"name_encrypted = ${idx}")
                idm_werte.append(pg_felder["name_encrypted"].encode("utf-8"))
                idx += 1
            if idm_spalten:
                await pool.execute(
                    f"UPDATE julyve_enterprise.users SET {', '.join(idm_spalten)} WHERE id = $1",
                    user_id, *idm_werte)
                logger.info("IDM-User %s synchronisiert (Profil-Update)", user_id[:8])
        except Exception as idm_err:  # noqa: BLE001 — best-effort
            logging.getLogger(__name__).warning(
                "IDM-Sync nach Profil-Update fehlgeschlagen: %s", idm_err)

    # Missbrauchsschutz: Verifizierung (Mail-Link, SSO-/IDM-Aktivierung)
    # schaltet das Free-Kontingent der Workspaces frei.
    if felder.get("verified") is True:
        await _free_kontingent_freischalten(user_id)

    return ergebnis


# ---------------------------------------------------------------- Public API

class AuthFehler(Exception):
    pass


# Free-Kontingent (Credits) fuer neue Self-Registration-Workspaces (= 20 EUR).
FREE_CREDITS = 20  # v010 §06: Free-Tier = 20 € monatlich (war 200 in Alt-Version)


async def _free_kontingent_freischalten(user_id: str) -> None:
    """Nach Verifizierung: Free-Kontingent der Workspaces des Users gutschreiben.

    Best-effort (Fehler werden geloggt, blockieren die Verifizierung nicht).
    """
    try:
        anzahl = await database.workspace_free_credits_freischalten(user_id)
        if anzahl:
            logger.info("Free-Kontingent fuer User %s freigeschaltet "
                        "(%d Workspace(s))", str(user_id)[:8], anzahl)
    except Exception as e:  # noqa: BLE001
        logger.warning("Free-Kontingent-Freischaltung fuer %s fehlgeschlagen: %s",
                       str(user_id)[:8], e)


def _neues_user_dict(name: str, email: str, passwort_hash: str,
                    rolle: str, verified: bool = False) -> dict:
    """User-Dict bauen (id, verify_token, created_at, subscription=None).

    Nur noch Datenerzeugung — Persistenz uebernimmt der Aufrufer
    (_json_schreiben oder _pg_neuen_user_anlegen).
    """
    return {
        "id": str(uuid.uuid4()),
        "name": name,
        "email": email,
        "passwort_hash": passwort_hash,
        "rolle": rolle,
        "verified": verified,
        "verify_token": str(uuid.uuid4()),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
        "subscription": None,
    }


async def register(name: str, email: str, password: str,
                   rolle: str = "editor") -> dict:
    """Neuen User anlegen. Gibt {token, user} zurück.

    Fehler: AuthFehler bei doppelter Email oder zu kurzem Passwort.
    DB-Spur: Doppel-Email schlaegt unique-constrained fehl -> AuthFehler.

    Multi-Tenant Phase 1 (Task 1.3, Konzept §2.1/§9.1): Auf der PG-Spur wird
    zusätzlich ein Workspace ("Mein Workspace", tier=starter) + pro-Workspace-
    Data-Schema + Owner-Membership (role=admin → org_super_admin) angelegt.
    Fehler beim Workspace-Aufbau blockieren die Registrierung NICHT (best-
    effort, geloggt) — der User kann registriert bleiben, Workspace folgt.
    """
    if len(password) < 6:
        raise AuthFehler("Passwort zu kurz (min. 6 Zeichen)")
    if rolle not in ("admin", "editor", "viewer"):
        raise AuthFehler(f"Unbekannte Rolle: {rolle}")

    if _pg_aktiv():
        bestehend = await _pg_finde_user_by_email(email)
        if bestehend is not None:
            raise AuthFehler(f"Email bereits registriert: {email}")
        # Gap §4.11.7: Auto-Admin — allererste User wird admin bei
        # KI_FIRST_USER_ADMIN=true, wenn noch keine User existieren.
        if (os.environ.get("KI_FIRST_USER_ADMIN", "false").lower() == "true"
                and (await _pg_nutzer_zaehlen()) == 0):
            rolle = "admin"
        user = _neues_user_dict(name, email, _hash_passwort(password), rolle)
        mail_enabled = os.environ.get("KI_MAIL_ENABLED", "false").lower() == "true"
        dev_mode = os.environ.get("AVS_DEV_MODE", "false").lower() == "true" or \
                   os.environ.get("KI_DEV_MODE", "false").lower() == "true"
        is_internal = any(email.endswith(d) for d in
                          (".local", ".test", ".dev", ".internal", ".localhost"))
        if mail_enabled and not dev_mode and not is_internal:
            # Mail-User startet UNVERIFIED in der DB
            try:
                from . import mail
                mail.sende_verifizierungs_mail(email, name, user["verify_token"])
            except Exception:
                pass  # Mail-Fehler soll Registrierung nicht blockieren
        else:
            user["verified"] = True
            user.pop("verify_token", None)
        user = await _pg_neuen_user_anlegen(user)

        # Konzept v009 §19.4: User ebenfalls in julyve_enterprise.users
        # (IDM-Tabelle) anlegen, damit der Workspace-FK workspaces_owner_fk
        # den Owner referenzieren kann. Gleiche ID wie in aistudio_test.users.
        if _pg_aktiv():
            try:
                from . import database as _db
                from . import user_pii as _pii
                pool = await _db.get_pool()
                if pool is not None and await _db.pii_migration_fertig():
                    pii = _pii.encrypt_user_fields(
                        str(user.get("email") or ""),
                        str(user.get("name") or ""))
                    # julyve_enterprise.users verwendet bytea für die
                    # verschluesselten Felder (aistudio_test.users hat text).
                    await pool.execute(
                        """
                        INSERT INTO julyve_enterprise.users
                            (id, email_encrypted, email_bidx,
                             name_encrypted, role, status)
                        VALUES ($1, $2, $3, $4, 'admin', 'active')
                        ON CONFLICT (id) DO NOTHING
                        """,
                        user["id"],
                        pii["email_encrypted"].encode("utf-8"),
                        pii["email_bidx"],
                        pii["name_encrypted"].encode("utf-8"))
                logger.info("IDM-User %s in julyve_enterprise.users angelegt", email)
            except Exception as idm_err:  # noqa: BLE001 — best-effort
                logger.warning("IDM-User-Eintrag für %s fehlgeschlagen: %s", email, idm_err)

        # Task 1.3 (Multi-Tenant Phase 1): Workspace + Schema + Owner-Membership
        if _pg_aktiv():
            try:
                from . import database as _db
                # Missbrauchsschutz (v010 §18.11 C.3): KI-Guthaben erst nach
                # E-Mail-Verifizierung. Unverifizierte Accounts starten mit 0
                # Credits; verify_email/update_user_felder(verified=True)
                # schalten das Free-Kontingent frei (free_credits_pending).
                # v010 §06: Self-Registration startet als Free-Tier (20 € monatlich).
                # Vorher: tier="starter" mit 200 Credits — das Kontingent war
                # viel zu hoch und der Tier falsch.
                ws = await _db.workspace_erstellen(
                    name="Mein Workspace",
                    owner_user_id=user["id"],
                    tier="free",
                    tier_status="active",
                    credits_monthly_remaining=(FREE_CREDITS if user.get("verified")
                                               else 0),
                    settings=(None if user.get("verified")
                              else {"free_credits_pending": FREE_CREDITS}),
                )
                user["workspaces"] = [{
                    "workspace_id": ws["id"],
                    "workspace_name": ws["name"],
                    "role": "admin",
                    "tier": ws["tier"],
                }]
                logger.info("Workspace %s (%s) für User %s erstellt",
                            ws["id"], ws["schema_name"], email)
            except Exception as ws_err:  # noqa: BLE001 — best-effort
                logger.error("Workspace-Erstellung für %s fehlgeschlagen "
                             "(Registrierung bleibt gültig): %s",
                             email, ws_err)

        if user.get("verified", False):
            token = _erstelle_token(user)
            return {"token": token, "user": _user_ohne_hash(user)}
        return {"user": _user_ohne_hash(user)}

    # JSON-Spur (Fallback, identisches Verhalten wie vor Phase 2)
    users = _lade_users()
    if any(u["email"] == email for u in users):
        raise AuthFehler(f"Email bereits registriert: {email}")
    # Gap §4.11.7: Auto-Admin — der allererste User wird admin, wenn KI_FIRST_USER_ADMIN=true
    if os.environ.get("KI_FIRST_USER_ADMIN", "false").lower() == "true" and not users:
        rolle = "admin"
    user = {
        "id": str(uuid.uuid4()),
        "name": name,
        "email": email,
        "passwort_hash": _hash_passwort(password),
        "rolle": rolle,
        "verified": False,
        "verify_token": str(uuid.uuid4()),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
    }
    users.append(user)
    _schreibe_users(users)
    # Verifizierungs-Mail verschicken — nur unter strengen Bedingungen:
    # 1. KI_MAIL_ENABLED=true (Default: false — verhindert Mailflut bei Tests/Deploys)
    # 2. Email-Domain ist echt (nicht .local/.test/.dev/.internal/.localhost)
    # 3. Dev-Mode (AVS_DEV_MODE / KI_DEV_MODE) ist AUS
    mail_enabled = os.environ.get("KI_MAIL_ENABLED", "false").lower() == "true"
    dev_mode = os.environ.get("AVS_DEV_MODE", "false").lower() == "true" or \
               os.environ.get("KI_DEV_MODE", "false").lower() == "true"
    is_internal = any(email.endswith(d) for d in (".local", ".test", ".dev", ".internal", ".localhost"))
    # Zusätzliche Test-Domains die nie Mails bekommen sollen
    is_internal = is_internal or any(d in email for d in ("logistik-test.de", "euploading.com", "example.invalid", "example.com"))

    if mail_enabled and not dev_mode and not is_internal:
        try:
            from . import mail
            mail.sende_verifizierungs_mail(email, name, user["verify_token"])
        except Exception:
            pass  # Mail-Fehler soll Registrierung nicht blockieren
    else:
        # Test/Dev/Interne User werden direkt verifiziert (kein Email-Versand)
        user["verified"] = True
        user.pop("verify_token", None)
        _schreibe_users(users)  # aktualisieren
    # Token bei Registrierung (interne User sind bereits verifiziert)
    if user.get("verified", False):
        token = _erstelle_token(user)
        return {"token": token, "user": _user_ohne_hash(user)}
    return {"user": _user_ohne_hash(user)}


async def login(email: str, password: str) -> dict:
    """User einloggen. Gibt {token, user} zurück."""
    if _pg_aktiv():
        user = await _pg_finde_user_by_email(email)
    else:
        user = _finde_user(email)
    if user is None:
        raise AuthFehler("Ungültige Email oder Passwort")
    if not _pruefe_passwort(password, user["passwort_hash"]):
        raise AuthFehler("Ungültige Email oder Passwort")
    if not user.get("verified", False):
        raise AuthFehler("Email noch nicht bestätigt — bitte Verifizierungs-Link klicken")
    token = _erstelle_token(user)
    return {"token": token, "user": _user_ohne_hash(user)}


async def _pg_finde_user_email_mit_verify_token(verif_token: str) -> dict | None:
    """User per verify_token aus PostgreSQL (nur unverifizierte)."""
    pool = await database.get_pool()
    if pool is None:
        return None
    row = await pool.fetchrow(
        f"SELECT * FROM {_T_USERS} WHERE verify_token = $1 AND verified = FALSE",
        verif_token)
    return _row_zu_user(row)


async def verify_email(token: str) -> dict:
    """Verifizierungs-Token prüfen und User freischalten."""
    if _pg_aktiv():
        user = await _pg_finde_user_email_mit_verify_token(token)
        if user is None:
            raise AuthFehler("Ungültiger oder bereits verwendeter Verifizierungs-Token")
        user = await _pg_user_aktualisieren(
            user["id"], {"verified": True, "verify_token": None})
        jwt_token = _erstelle_token(user)
        return {"token": jwt_token, "user": _user_ohne_hash(user)}
    users = _lade_users()
    for u in users:
        if u.get("verify_token") == token and not u.get("verified", False):
            u["verified"] = True
            u.pop("verify_token", None)  # Token verwerfen
            _schreibe_users(users)
            # Jetzt einloggen → JWT ausstellen
            jwt_token = _erstelle_token(u)
            return {"token": jwt_token, "user": _user_ohne_hash(u)}
    raise AuthFehler("Ungültiger oder bereits verwendeter Verifizierungs-Token")


def verify_token(token: str) -> dict:
    """JWT prüfen. Gibt payload {sub, email, name, rolle, exp} zurück.

    Dual-Algorithmus (Phase 1 Hybrid, konzept 15/§6.3): Kommt ein Token
    mit alg "ES256+ML-DSA-65" herein, wird die Composite-Signatur
    verifiziert (BEIDE Signaturen zwingend); alles andere läuft über den
    Legacy-HS256-Pfad (python-jose). Alte Tokens bleiben bis zum Ablauf
    gültig (Gradual Transition).
    """
    try:
        header = json.loads(_b64url_segment_decode(
            str(token).split(".")[0]))
    except Exception:  # noqa: BLE001 - kein parsebarer Header -> Legacy-Pfad
        header = {}
    if header.get("alg") == _PQC_JWT_ALG:
        from .pqc import PqcFehler, get_pqc_jwt_manager
        manager = get_pqc_jwt_manager()
        if manager is None:
            raise AuthFehler("Token ungültig: Hybride PQC-Verifikation "
                             "nicht verfügbar")
        try:
            return manager.verify_token(token)
        except PqcFehler as e:
            raise AuthFehler(f"Token ungültig: {e}")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except JWTError as e:
        raise AuthFehler(f"Token ungültig: {e}")
    return payload


async def get_user(token: str) -> dict:
    """User aus Token extrahieren. Gibt user ohne Hash zurück."""
    payload = verify_token(token)
    # sub = User-ID (uuid)
    user = await get_user_by_id(payload["sub"])
    if user is None:
        raise AuthFehler("User nicht mehr vorhanden")
    return user


async def get_user_by_id(user_id: str) -> dict | None:
    """User per ID holen (ohne Token, ohne Hash).

    PG-Spur: SELECT ... WHERE id = $1 (dict(row)-Kompatibilität).
    JSON-Spur: users.json-Scan. Beide liefern None, wenn nicht gefunden.
    """
    if _pg_aktiv():
        u = await _pg_finde_user_by_id(user_id)
        return _user_ohne_hash(u) if u else None
    users = _lade_users()
    for u in users:
        if u["id"] == user_id:
            return _user_ohne_hash(u)
    return None


async def get_user_by_email(email: str) -> dict | None:
    """User per Email holen (ohne Token, MIT Hash).

    Wird vom Stripe-Webhook benötigt, um User zu finden und zu aktualisieren.
    Achtung: Gibt das volle User-Dict inkl. passwort_hash zurück — nur intern verwenden!
    """
    if _pg_aktiv():
        return await _pg_finde_user_by_email(email)
    users = _lade_users()
    for u in users:
        if u["email"] == email:
            return u
    return None


async def update_user_subscription(user_id: str, subscription_data: dict) -> dict:
    """Subscription-Daten eines Users aktualisieren (JSONB in der DB-Spur).

    Args:
        user_id: ID des Users
        subscription_data: Dict mit tier, credits_total, credits_remaining, status

    Returns:
        Aktualisierter User (ohne Hash)

    Raises:
        ValueError: User nicht gefunden
    """
    if _pg_aktiv():
        aktualisiert = await _pg_user_aktualisieren(
            user_id, {"subscription": subscription_data})
        if aktualisiert is None:
            raise ValueError(f"User nicht gefunden: {user_id}")
        return _user_ohne_hash(aktualisiert)
    users = _lade_users()
    for u in users:
        if u["id"] == user_id:
            u["subscription"] = subscription_data
            _schreibe_users(users)
            return _user_ohne_hash(u)
    raise ValueError(f"User nicht gefunden: {user_id}")


# ------------------------------------------------ PG-Cache (sync-Leser)
# Sync-Caller (AuthEnforcementMiddleware je Request, collab._user_aus_request,
# Dev-Modus-Checks) können nicht awaiten — sie lesen einen Snapshots-Cache,
# den async-Nutzer nach jedem PG-Schreibvorgang aufdatieren. Das hält den
# Dev-Modus-Check korrekt, auch wenn gerade kein PG-Call aktiv war.

_users_cache: list[dict] = []
_users_cache_geladen = False


def lade_users_cache() -> list[dict]:
    """Cache-Snapshot (laedt beim ersten sync-Zugriff, danach stale-freundlich).

    Sync-Threadpool-Kontext (kein laufender Loop): einmalig ein eigener
    Mini-Loop mit einem EINZELNEN PG-Call (asyncpg-Connection, kein Pool —
    der App-Pool gehoert dem FastAPI-Loop). Danach gilt der Cache als
    geladen; async-Write-Pfade aktualisieren ihn via cache_aktualisieren().

    Im Async-Loop-Kontext (sollte nicht passieren — sync-Helper): alter
    Stand, KEIN Blocken des Loops.
    """
    global _users_cache, _users_cache_geladen
    if _users_cache_geladen:
        return _users_cache
    try:
        asyncio.get_running_loop()
        # Im laufenden Loop: nicht blocken — alten (leeren) Stand liefern.
        return _users_cache
    except RuntimeError:
        pass
    # Sync-Kontext: einmalig laden (eigener Loop, EIN asyncpg-Solo-Call —
    # NICHT den App-Pool nutzen, der gehoert dem FastAPI-Event-Loop).
    try:
        snapshot = asyncio.run(_pg_lade_users_solo())
        _users_cache = snapshot
    except Exception:
        logging.getLogger(__name__).warning(
            "PG-Cache-Erstladung fehlgeschlagen — Dev-Modus-Check bleibt leer.",
            exc_info=True)
        _users_cache = []
    finally:
        _users_cache_geladen = True
    return _users_cache


def cache_aktualisieren(users: list[dict]) -> None:
    """Cache von async-Nutzern nach Schreibvorgängen aufdatieren."""
    global _users_cache, _users_cache_geladen
    _users_cache = list(users)
    _users_cache_geladen = True


async def update_user_felder(user_id: str, felder: dict) -> dict | None:
    """Beliebige Teilmenge von User-Feldern aktualisieren (Whitelist-gesichert).

    Von SSO (Namen/Hash-Sync), verify_email und zukünftigen Endpoints
    genutzt — PG-Spur: _pg_user_aktualisieren, JSON-Spur: Scan+Schreiben.
    Returns: aktualisierter User OHNE Hash (None: nicht gefunden).
    """
    if not felder:
        return await get_user_by_id(user_id)
    if _pg_aktiv():
        aktualisiert = await _pg_user_aktualisieren(user_id, felder)
        return _user_ohne_hash(aktualisiert) if aktualisiert else None
    users = _lade_users()
    for u in users:
        if u["id"] == user_id:
            for k, v in felder.items():
                if v is None:
                    u.pop(k, None)  # z.B. verify_token=None → entfernen
                else:
                    u[k] = v
            _schreibe_users(users)
            return _user_ohne_hash(u)
    return None


async def gdpr_user_anonymisieren(user_id: str) -> dict | None:
    """User pseudonymisieren (DSGVO Art. 17 / Art. 4 Nr. 5) statt physisch löschen.

    PG-Spur: Stored Function julyve_enterprise.gdpr_anonymize_user() via
    database.gdpr_user_anonymisieren_pg(). JSON-Spur: in-place-Pseudonymisierung
    mit identischem Ergebnis-Format. In beiden Spuren bleibt die ID erhalten —
    alle Referenzen (Revisions-Historie, Ownership, Subscriptions, Memberships)
    bleiben intakt (IDW PS 330 / SOX).

    Returns: dict mit den VOR der Pseudonymisierung stehenden Feldern
    ({id, name, email}) für den Audit-Log-Eintrag, None wenn nicht gefunden.
    """
    if _pg_aktiv():
        return await database.gdpr_user_anonymisieren_pg(user_id)
    users = _lade_users()
    for u in users:
        if u["id"] == user_id:
            vorher = {k: u.get(k) for k in ("id", "name", "email")}
            pid8 = user_id[:8]
            u["name"] = f"Ehemaliger Nutzer #{pid8}"
            u["email"] = f"deleted_{pid8}@anonymized.local"
            u["passwort_hash"] = None
            u["verified"] = False
            u.pop("verify_token", None)
            _schreibe_users(users)
            cache_aktualisieren(users)
            return vorher
    return None


async def pg_user_speichern(user: dict) -> dict:
    """User-Dict in PostgreSQL speichern (SSO-Auto-Provisioning).

    Muss id/name/email/passwort_hash enthalten — Hash wird ÜBERNOMMEN
    (kein erneutes bcrypt-Hashing!). JSON-Spur-Entsprechung: _schreibe_users.
    """
    if _pg_aktiv():
        return await _pg_neuen_user_anlegen(user)
    users = _lade_users()
    users.append(user)
    _schreibe_users(users)
    return user


# --------------------------------------------------- Kompatibilitaets-API

def lade_users() -> list[dict]:
    """User-Liste holen (SYNCHRON — Legacy-Kompatibilität).

    Dev-Modus-Checks (auth_middleware, collab._user_aus_request) sind sync
    und können nicht awaiten. PG-Spur: liest den Cache-Snapshot
    (lade_users_cache(), stale-freundlich); JSON-Spur: users.json direkt.
    """
    if _pg_aktiv():
        return lade_users_cache()
    return _lade_users()


def dev_modus_aktiv() -> bool:
    """Dev-Modus (anonymer Admin-Fallback) NUR bei explizitem KI_DEV_MODE=true.

    Sicherheitsfix 20.12.2026: Vorher reichte ein leerer User-Cache
    (lade_users() == []), z. B. weil der Cache im Async-Kontext nie geladen
    wurde — dann bekam jeder anonyme Request den Admin-User 'user'.
    Jetzt muss der Dev-Modus aktiv eingeschaltet werden (Tests: conftest.py).
    """
    import os as _os
    if _os.environ.get("KI_DEV_MODE", "").strip().lower() not in ("1", "true", "yes"):
        return False
    return not lade_users()


def speichere_users(users: list[dict]) -> None:
    """users.json schreiben (SYNCHRON, JSON-Spur).

    PG-Spur: bewusst ein NO-OP — PostgreSQL übernimmt die Persistenz.
    Individual-User-Updates laufen im PG-Modus über async-Callers.
    """
    if _pg_aktiv():
        logging.getLogger(__name__).info(
            "speichere_users im PG-Modus: No-Op (PostgreSQL übernimmt).")
        return
    _schreibe_users(users)


# ------------------------------------------------------------------ Intern

# Hybrid-PQC-JWT (konzept/v009/15 Abschnitt 6.3, Phase 1 Composite):
# Login-Tokens erhalten eine Composite-Signatur ES256 (P-256, 64 B) +
# ML-DSA-65 (FIPS 204, 3309 B). Verifikation akzeptiert beides: hybride
# Composite-Tokens und Legacy-HS256 (Gradual Transition, alte Tokens
# bleiben bis zum Ablauf gueltig). Abschaltbar via KI_PQC_JWT=0/false/off.
_PQC_JWT_ALG = "ES256+ML-DSA-65"


def _pqc_jwt_aktiv() -> bool:
    return os.environ.get("KI_PQC_JWT", "").strip().lower() not in \
        ("0", "false", "off", "no")


def _b64url_segment_decode(data: str) -> bytes:
    import base64
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _erstelle_token(user: dict) -> str:
    """JWT für User erstellen.

    Phase 1 Hybrid (konzept 15/§6.3): wenn das PQC-Modul verfuegbar ist,
    wird ein Composite-Signiertes Token (ES256+ML-DSA-65) ausgestellt;
    bei Initialisierungs-Fehler faellt dies transparent auf HS256 (Legacy)
    zurueck, damit Authentifizierung nie blockiert.
    """
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "name": user["name"],
        "rolle": user["rolle"],
        "exp": time.time() + JWT_EXPIRY_HOURS * 3600,
        "iat": time.time(),
    }
    if _pqc_jwt_aktiv():
        try:
            from .pqc import get_pqc_jwt_manager
            manager = get_pqc_jwt_manager()
            if manager is not None:
                claims = {k: payload[k]
                          for k in ("sub", "email", "name", "rolle")
                          if k in payload}
                return manager.create_token(
                    claims, ttl_sec=JWT_EXPIRY_HOURS * 3600)
        except Exception as fehler:  # noqa: BLE001 - Auth darf nie blockieren
            logger.warning("Hybrides PQC-JWT fehlgeschlagen -> "
                           "HS256-Fallback: %s", fehler)
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _user_ohne_hash(user: dict) -> dict:
    """User-Dict ohne Passwort-Hash zurückgeben."""
    return {k: v for k, v in user.items() if k not in ("passwort_hash", "verify_token")}


# ------------------------------------------------ API-Keys (Multi-Tenant Phase 2, Task 2.1)
# Konzept: konzept_enterprise_workspaces_v3.md §3 — API-Key = User-Proxy.
# Token-Format: 'jve_pat_' + 32 Bytes CSPRNG als Base64-URL (43 Zeichen) =
# 51 Zeichen Gesamtlaenge. Nur SHA-256-Hash bleibt in der DB (Show-once).

API_KEY_PREFIX = "jve_pat_"
_API_KEY_BYTES = 32
# Maximal-Ablaufdatum, wenn expires_at weggelassen wird (10 Jahre — Enterprise-
# Keys rotieren bewusst; ein 'nie' existiert nicht).
_API_KEY_MAX_TAGE = 3650


def generate_api_key() -> tuple[str, str, str]:
    """Neuen API-Key erzeugen (CSPRNG, Show-once).

    Returns: (klartext, key_prefix, key_hash)
      - klartext: 'jve_pat_<43 Base64-URL-Zeichen>' — NUR bei Erstellung
        dem User zeigen, niemals wieder abrufbar.
      - key_prefix: erste 12 Zeichen des Klartexts (UI-Anzeige).
      - key_hash: SHA-256-Hexdigest des vollen Klartexts (DB-Speicher).
    """
    raw = secrets.token_bytes(_API_KEY_BYTES)          # CSPRNG
    body = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    klartext = f"{API_KEY_PREFIX}{body}"
    return klartext, klartext[:12], hashlib.sha256(klartext.encode("utf-8")).hexdigest()


def hash_api_key(klartext: str) -> str:
    """SHA-256-Hexdigest eines Klartext-Key (Lookup-Standard)."""
    return hashlib.sha256((klartext or "").encode("utf-8")).hexdigest()


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


async def _pg_api_key_holen_aktiv(key_hash: str) -> dict | None:
    """Aktiven (non-revoked) Key per Hash holen + last_used_at touchen."""
    pool = await database.get_pool()
    if pool is None:
        return None
    row = await pool.fetchrow(
        """
        SELECT k.id::text AS id, k.user_id, k.workspace_id::text AS workspace_id,
               k.name, k.key_prefix, k.mcp_enabled, k.expires_at, k.last_used_at
          FROM julyve_enterprise.user_api_keys k
         WHERE k.key_hash = $1 AND k.revoked_at IS NULL
        """,
        key_hash)
    if row is None:
        return None
    key = dict(row)
    try:
        await pool.execute(
            "UPDATE julyve_enterprise.user_api_keys SET last_used_at = now() "
            "WHERE id::text = $1", key["id"])
    except Exception:  # noqa: BLE001 — Usage-Tracking darf 401 nicht verhindern
        logging.getLogger(__name__).debug(
            "last_used_at-Update fehlgeschlagen (Key %s)", key["key_prefix"])
    return key


async def verify_api_key(token: str) -> dict:
    """API-Key ('jve_pat_…') verifizieren — Task 2.1.

    Validierungs-Kette:
      1. Format: muss mit 'jve_pat_' beginnen.
      2. Hash-Lookup: SHA-256(token) in user_api_keys, revoked_at IS NULL.
      3. expires_at-Check: abgelaufene Keys sind ungueltig (abgelaufen ist
         NICHT revoked — der Key bleibt sichtbar bis zum Loeschen).

    Returns: {"user_id", "workspace_id", "mcp_enabled", "role",
              "name", "key_id", "key_prefix"}
      role = Membership-Rolle (admin/member/viewer); bei fehlender Membership
      'viewer' (sicherste Fallback-Annahme — RLS filtert dann hart).

    Raises: AuthFehler bei jedem Validierungsfehler.
    """
    if not token or not token.startswith(API_KEY_PREFIX):
        raise AuthFehler("Ungültiges API-Key-Format (Prefix 'jve_pat_' erwartet)")
    if not _pg_aktiv():
        raise AuthFehler("API-Key-Authentifizierung erfordert PostgreSQL "
                         "(Multi-Tenant Phase 2)")
    key = await _pg_api_key_holen_aktiv(hash_api_key(token))
    if key is None:
        raise AuthFehler("API-Key ungültig, abgelaufen oder widerrufen")
    exp = key.get("expires_at")
    if exp is not None:
        try:
            if getattr(exp, "tzinfo", None) is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= datetime.now(timezone.utc):
                raise AuthFehler("API-Key abgelaufen")
        except AuthFehler:
            raise
        except (TypeError, ValueError):
            pass  # nicht parsebares expires_at → Check überspringen (DB-DEFAULT NOT NULL)
    ws_id = str(key.get("workspace_id") or "")
    role = "viewer"
    try:
        membership = await database.workspace_membership_holen(ws_id,
                                                               key["user_id"])
        if membership and membership.get("role"):
            role = str(membership["role"])
    except Exception as e:  # noqa: BLE001 — Membership-Fehler = viewer-Fallback
        logger.warning("Membership-Lookup fehlgeschlagen (Key %s): %s",
                       key.get("key_prefix"), e)
    return {
        "user_id": key["user_id"],
        "workspace_id": ws_id,
        "mcp_enabled": bool(key.get("mcp_enabled", False)),
        "role": role,
        "name": key.get("name"),
        "key_id": key["id"],
        "key_prefix": key.get("key_prefix"),
        "auth_source": "api_key",
    }


async def api_keys_erstellen(
    user: dict,
    name: str,
    mcp_enabled: bool,
    expires_at: str | None,
) -> dict:
    """Neuen API-Key für einen User erzeugen (Task 2.3 POST-Endpoint-Fundament).

    expires_at: ISO-Datum/-Timestamp (YYYY-MM-DD reicht — wird 23:59:59 UTC
    interpretiert); None = maximales Ablaufdatum (10 Jahre, bewusst nicht
    'nie' — Enterprise-Keys rotieren).
    Returns: Key-Dict inkl. Klartext 'token' (show-once durch den Caller).
    """
    if not user.get("id"):
        raise AuthFehler("User-ID fehlt (Auth-Kontext unvollständig)")
    if not _pg_aktiv():
        raise AuthFehler("API-Key-Verwaltung erfordert PostgreSQL "
                         "(Multi-Tenant Phase 2)")
    name = (name or "").strip()
    if not name:
        raise AuthFehler("Key-Name erforderlich")
    if len(name) > 100:
        raise AuthFehler("Key-Name zu lang (max. 100 Zeichen)")

    ws_id, role = await _api_key_ziel_workspace(user)
    klartext, key_prefix, key_hash = generate_api_key()
    default_dt = datetime.now(timezone.utc) + \
        timedelta(days=_API_KEY_MAX_TAGE)
    fallback = default_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_wert = _normalisiere_expires(expires_at, fallback)
    # asyncpg verlangt datetime-Objekt für TIMESTAMPTZ (keine ISO-Strings)
    exp_dt = datetime.strptime(exp_wert, "%Y-%m-%dT%H:%M:%SZ") \
        .replace(tzinfo=timezone.utc)

    if not ws_id:
        raise AuthFehler("Kein Workspace vorhanden — bitte zuerst Workspace "
                         "anlegen (Registrierung erstellt eines)")

    from . import database as _db
    row = await _db.api_key_einfuegen(
        user_id=str(user["id"]), workspace_id=ws_id, name=name,
        key_prefix=key_prefix, key_hash=key_hash, mcp_enabled=bool(mcp_enabled),
        expires_at=exp_dt)
    return {
        "id": row["id"],
        "name": row["name"],
        "key_prefix": row["key_prefix"],
        "mcp_enabled": row.get("mcp_enabled", bool(mcp_enabled)),
        "expires_at": row.get("expires_at"),
        "created_at": row.get("created_at"),
        "workspace_id": ws_id,
        "role": role,
        # Show-once: Klartext NUR in dieser Response, nie wieder lesbar
        "token": klartext,
    }


async def _api_key_ziel_workspace(user: dict) -> tuple[str, str]:
    """Ziel-Workspace für einen neuen Key bestimmen (Membership des Users).

    Returns: (workspace_id, rolle) oder ("", "") wenn keine aktive Membership.
    """
    user_id = str(user.get("id") or "")
    try:
        memberships = await database.workspace_memberships_eines_users(user_id)
    except Exception:  # noqa: BLE001
        memberships = []
    for m in (user.get("workspaces") or []):
        wid = str(m.get("workspace_id") or "")
        if wid and not any(wid == str(x.get("workspace_id") or "")
                           for x in memberships):
            memberships.append(dict(m))
    if not memberships:
        return "", ""
    erste = memberships[0]
    return str(erste.get("workspace_id") or ""), \
        str(erste.get("role") or "viewer")


def _normalisiere_expires(raw: str | None, fallback: str) -> str:
    """expires_at-Eingabe normalisieren: 'YYYY-MM-DD' → 23:59:59 UTC desselben
    Tages; ISO-Timestamp (inkl. Z) bleibt unverändert; ungültiges Format →
    ValueError (Endpoint macht daraus 422). None/leer → fallback.
    """
    raw = (raw or "").strip()
    if not raw:
        return fallback
    if len(raw) == 10 and raw.count("-") == 2 and raw[4] == "-" and raw[7] == "-":
        try:
            datetime.strptime(raw, "%Y-%m-%d")  # echte Kalender-Validierung
        except ValueError as e:
            raise ValueError(f"Ungültiges Ablaufdatum: {raw!r} "
                             "(erwartet YYYY-MM-DD oder ISO-8601)") from e
        return f"{raw}T23:59:59Z"
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError as e:
        raise ValueError(f"Ungültiges Ablaufdatum: {raw!r} "
                         "(erwartet YYYY-MM-DD oder ISO-8601)") from e


async def api_keys_des_users(user_id: str) -> list[dict]:
    """Alle Keys eines Users listen (KEIN Klartext — nur Metadaten, Task 2.3)."""
    if not _pg_aktiv():
        return []
    pool = await database.get_pool()
    if pool is None:
        return []
    rows = await pool.fetch(
        """
        SELECT k.id::text AS id, k.name, k.key_prefix, k.mcp_enabled,
               k.expires_at, k.last_used_at, k.revoked_at, k.created_at,
               k.workspace_id::text AS workspace_id,
               w.name AS workspace_name
          FROM julyve_enterprise.user_api_keys k
          LEFT JOIN julyve_enterprise.workspaces w ON w.id = k.workspace_id
         WHERE k.user_id = $1
         ORDER BY k.created_at DESC
        """,
        str(user_id))
    keys: list[dict] = []
    for r in rows:
        d = dict(r)
        # asyncpg liefert TIMESTAMPTZ ohne Codec als datetime — für die API
        # konsistent ISO-Strings (JS Date kann RFC3339 direkt parsen).
        for feld in ("expires_at", "last_used_at", "revoked_at", "created_at"):
            v = d.get(feld)
            if hasattr(v, "isoformat"):
                d[feld] = v.isoformat().replace("+00:00", "Z")
        keys.append(d)
    return keys


async def api_key_revoken(user_id: str, key_id: str) -> bool:
    """Key widerrufen (revoked_at = now(), DELETE-Endpoint-Semantik).

    Own-ership-Check passiert im Caller (Endpoint: key.user_id == caller.user_id).
    Returns: True wenn genau eine Zeile revoked wurde.
    """
    pool = await database.get_pool()
    if pool is None:
        return False
    status = await pool.execute(
        """
        UPDATE julyve_enterprise.user_api_keys
           SET revoked_at = now()
         WHERE id::text = $1 AND user_id = $2 AND revoked_at IS NULL
        """,
        str(key_id), str(user_id))
    return status == "UPDATE 1"


# ------------------------------------------------ Multi-Tenant Phase 1 (Task 1.3)

async def _erstelle_workspace_fuer_user(user_id: str) -> dict | None:
    """Workspace + Schema + Owner-Membership für einen bestehenden User.

    Wird von Stripe-Webhooks (checkout.session.completed für bestehende User
    ohne Workspace) und der Self-Registration genutzt. Best-effort: None bei
    Fehler (geloggt) — der User existiert weiter.
    """
    try:
        from . import database as _db
        ws = await _db.workspace_erstellen(
            name="Mein Workspace",
            owner_user_id=user_id,
            tier="free",
            tier_status="active",
            credits_monthly_remaining=20,  # v010 §06: Free-Tier
        )
        return ws
    except Exception as e:  # noqa: BLE001 — best-effort
        logger.error("Workspace-Erstellung für User %s fehlgeschlagen: %s",
                     user_id, e)
        return None


# ------------------------------------------------ Multi-Tenant Phase 3 (t_8e6c6551)
# Konzept: konzept_v006/04_multi_tenant.md §5.4 — Invite-Token in der E-Mail-URL
# ist ein Einmal-Token mit kurzer TTL, NICHT mit langlebigen API-Key-PATs zu
# verwechseln. Realisiert als kurze JWTs (24h), sub='invite:{ws_id}:{email}',
# Einmal-Nutzung über SHA-256-Hash in julyve_enterprise.workspace_invitations.
INVITE_TOKEN_TTL_SEKUNDEN = 24 * 3600


def _invite_sub(workspace_id: str, email: str) -> str:
    """Deterministischer JWT-sub für eine Einladung."""
    return f"invite:{str(workspace_id).strip().lower()}:{str(email).strip().lower()}"


def erstelle_invite_token(workspace_id: str, email: str) -> str:
    """Kurzlebigen Einladungs-Token (JWT, 24h) ausstellen.

    Bewusst NICHT via _erstelle_token (erwartet users-Dict mit rolle) —
    eigener Payload mit Einladungs-Kontext.
    """
    import time as _time
    jetzt = int(_time.time())
    payload = {
        "sub": _invite_sub(workspace_id, email),
        "workspace_id": str(workspace_id),
        "email": str(email).strip().lower(),
        "iat": jetzt,
        "exp": jetzt + INVITE_TOKEN_TTL_SEKUNDEN,
        "typ": "workspace_invitation",
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def einladung_sub_verified(token: str) -> dict | None:
    """JWT prüfen und Einladungs-Kontext zurückliefern (ohne Einmal-Prüfung).

    Checks: Signatur, exp, typ='workspace_invitation', sub-Präfix.
    None für abgelaufene/ungültige/falsche Tokens.
    """
    try:
        payload = verify_token(token)
    except AuthFehler:
        return None
    if payload.get("typ") != "workspace_invitation":
        return None
    sub = str(payload.get("sub", ""))
    if not sub.startswith("invite:"):
        return None
    return payload


def hash_invite_token(token: str) -> str:
    """SHA-256-Hexdigest eines Invite-Tokens (Einmal-Nutzungs-Check)."""
    import hashlib as _hashlib
    return _hashlib.sha256(token.encode("utf-8")).hexdigest()
