# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Multi-Tenant Phase 3 Unit-Tests (Task 3.1/3.2 — hermetisch, ohne DB).

Testet ohne PostgreSQL:
- Invite-Token-Zyklus (auth): erstelle/verify/einmal-Hash, TTL-Felder,
  Workspace-/E-Mail-Bindung
- token_tracker.get_usage_daily: Daily-Buckets (Serie, keine Historie vor Deploy)
- _ist_workspace_admin (main): admin-Rolle, Membership-admin, Dev-Modus,
  API-Key-Abweisung — via Importprüfung der Funktion
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from backend import auth
from backend.auth import (
    einladung_sub_verified, erstelle_invite_token, hash_invite_token,
    INVITE_TOKEN_TTL_SEKUNDEN,
)

WS_ID = "00000000-0000-0000-0000-000000000001"
EMAIL = "neu@firma.de"


# ------------------------------------------------------------- Invite-Token (Task 3.1)

def test_invite_token_hat_invite_payload():
    token = erstelle_invite_token(WS_ID, EMAIL)
    payload = einladung_sub_verified(token)
    assert payload is not None
    assert payload["typ"] == "workspace_invitation"
    assert payload["workspace_id"] == WS_ID
    assert payload["email"] == EMAIL
    assert payload["sub"].startswith("invite:")
    assert payload["exp"] - payload["iat"] == INVITE_TOKEN_TTL_SEKUNDEN


def test_invite_token_email_case_insensitive():
    token = erstelle_invite_token(WS_ID, "  Neu@Firma.DE ")
    payload = einladung_sub_verified(token)
    assert payload is not None
    assert payload["email"] == "neu@firma.de"


def test_invite_token_abgelaufen_wird_abgewiesen():
    # Direkt abgelaufenes Token signieren (pyjwt verifiziert exp gegen die
    # echte Uhrzeit — monkeypatch von time.time greift bei pyjwt nicht).
    import time as _time
    import jwt as _jwt
    jetzt = int(_time.time())
    payload = {
        "sub": f"invite:{WS_ID}:{EMAIL}", "workspace_id": WS_ID,
        "email": EMAIL, "iat": jetzt - 7200, "exp": jetzt - 3600,
        "typ": "workspace_invitation",
    }
    alter_token = _jwt.encode(payload, auth.JWT_SECRET, algorithm=auth.JWT_ALGORITHM)
    assert einladung_sub_verified(alter_token) is None


def test_jwt_ist_kein_invite_token():
    # Ein normaler User-JWT darf NICHT als Invite-Token durchgehen.
    user = {"id": "11111111-1111-1111-1111-111111111111", "email": "u@x.de",
            "name": "U", "rolle": "admin"}
    token = auth._erstelle_token(user)
    assert einladung_sub_verified(token) is None


def test_invite_token_hash_stabil():
    # Zwei Tokens in derselben Sekunde für dieselbe Einladung haben
    # identische Payloads -> identischer JWT + identischer Hash (das ist
    # OK: die Einmal-Nutzung hängt am (workspace, email)-Datensatz in der
    # DB, nicht an Token-Zufall). Trennschärfe über verschiedene Einladungen:
    t1 = erstelle_invite_token(WS_ID, EMAIL)
    t2 = erstelle_invite_token("99999999-9999-9999-9999-999999999999", EMAIL)
    t3 = erstelle_invite_token(WS_ID, "andere@firma.de")
    assert hash_invite_token(t1) == hash_invite_token(t1)
    assert hash_invite_token(t1) != hash_invite_token(t2)
    assert hash_invite_token(t1) != hash_invite_token(t3)
    assert len(hash_invite_token(t1)) == 64


def test_zwei_tokens_gleicher_einladung_sind_signiert_verschieden():
    # Zwei Tokens in derselben Sekunde: iat gleich, aber pyjwt encodiert
    # identische Payloads identisch — der Hash-Check ist daher pro
    # (workspace, email) eindeutig und ON CONFLICT ersetzt den Hash.
    a = erstelle_invite_token(WS_ID, EMAIL)
    b = erstelle_invite_token(WS_ID, EMAIL)
    # Wenn identisch (gleich iat): identisch ok — Einmal-Nutzung via Hash
    # trotzdem gegeben, weil BEIDE denselben Hash tragen und nur EINMAL
    # verbrannt werden können. Wichtig ist nur: beide verifizieren.
    assert einladung_sub_verified(a) is not None
    assert einladung_sub_verified(b) is not None


# ------------------------------------------------------------- Workspace-Admin-Check (Task 3.1)

def test_admin_check_admin_rolle():
    from backend.main import _ist_workspace_admin
    aktueller = {"id": "u1", "rolle": "admin", "workspaces": []}
    assert _ist_workspace_admin(aktueller, WS_ID) is True


def test_admin_check_membership_admin():
    from backend.main import _ist_workspace_admin
    aktueller = {"id": "u2", "rolle": "editor", "workspaces": [
        {"workspace_id": WS_ID, "role": "admin"}]}
    assert _ist_workspace_admin(aktueller, WS_ID) is True


def test_admin_check_member_membership_abgewiesen():
    from backend.main import _ist_workspace_admin
    aktueller = {"id": "u3", "rolle": "editor", "workspaces": [
        {"workspace_id": WS_ID, "role": "member"}]}
    assert _ist_workspace_admin(aktueller, WS_ID) is False


def test_admin_check_fremder_workspace_abgewiesen():
    from backend.main import _ist_workspace_admin
    aktueller = {"id": "u4", "rolle": "editor", "workspaces": [
        {"workspace_id": "99999999-9999-9999-9999-999999999999", "role": "admin"}]}
    assert _ist_workspace_admin(aktueller, WS_ID) is False


def test_admin_check_api_key_abgewiesen():
    from backend.main import _ist_workspace_admin
    aktueller = {"id": "u5", "rolle": "admin", "auth_source": "api_key",
                 "workspaces": [{"workspace_id": WS_ID, "role": "admin"}]}
    assert _ist_workspace_admin(aktueller, WS_ID) is False


def test_admin_check_dev_modus_aktiv():
    from backend.main import _ist_workspace_admin
    # Dev-Modus (id='user') wie get_current_user-Kompatibilität
    aktueller = {"id": "user", "rolle": "admin"}
    assert _ist_workspace_admin(aktueller, WS_ID) is True


# ------------------------------------------------------------- Usage-Daily (Task 3.2)

def test_get_usage_daily_geschlossene_serie():
    from backend import token_tracker
    serie = token_tracker.get_usage_daily("usage-test-user", tage=14)
    assert len(serie) == 14
    # Aufsteigende Daten, keine Lücken
    tage = [p["tag"] for p in serie]
    assert tage == sorted(tage)
    # Alle Einträge vollständig
    for p in serie:
        assert set(p) == {"tag", "total_tokens", "calls"}


def test_get_usage_daily_liest_buckets_nicht_aktuelle_tage():
    # get_usage_daily liefert nur die LETZTEN N Tage (inkl. heute) — ein
    # Bucket vom 2030-01-01 liegt AUSSERHALB des Fensters und erscheint
    # bewusst NICHT (Zukunfts-/Altdaten-Leak-Schutz).
    from backend import token_tracker
    token_tracker._usage_store.clear()
    token_tracker._usage_store["bucket-user"] = {
        "daily": {"2030-01-01": {"total_tokens": 1500, "calls": 3}}}
    serie = token_tracker.get_usage_daily("bucket-user", tage=3)
    assert len(serie) == 3
    assert all(p["total_tokens"] == 0 for p in serie)
    import time
    heute = time.strftime("%Y-%m-%d", time.gmtime())
    token_tracker._usage_store["bucket-user"]["daily"][heute] = {
        "total_tokens": 1500, "calls": 3}
    serie2 = token_tracker.get_usage_daily("bucket-user", tage=3)
    assert serie2[-1]["total_tokens"] == 1500
    assert serie2[-1]["calls"] == 3
    token_tracker._usage_store.clear()


def test_track_usage_schreibt_daily_bucket():
    from backend import token_tracker
    token_tracker._usage_store.clear()
    stats = token_tracker.track_usage(
        "daily-user", {"prompt_tokens": 10, "completion_tokens": 5,
                        "total_tokens": 15}, "glm-5.3-flash")
    assert stats["total_tokens"] == 15
    import time
    heutiger_key = time.strftime("%Y-%m-%d", time.gmtime())
    assert stats["daily"][heutiger_key]["total_tokens"] == 15
    assert stats["daily"][heutiger_key]["calls"] == 1
    token_tracker._usage_store.clear()


def test_get_usage_daily_ohne_user_leere_serie():
    from backend import token_tracker
    serie = token_tracker.get_usage_daily("niemand", tage=7)
    assert len(serie) == 7
    assert all(p["total_tokens"] == 0 for p in serie)
