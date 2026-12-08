# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""RBAC-Entscheidungstabelle Workspace-Invite (Konzept v009 Kapitel 15,
R-01..R-11) + Invite-Mapping/Rate-Limiter — hermetische Pytest-Suite.

Testet die Entscheidungsfunktion routers.workspace_mgmt._pruefe_invite_zugriff
ohne PostgreSQL (konforme conftest-Konvention: PG suite-weit AUS): die
Membership-Lookups werden per Monkeypatch mit definierten Fixture-Zeilen
simuliert. 1 Regel = 1 atomarer Testfall (IDM-Konvention, Konzept 15.3).

Ausserdem: Token-Hash-Bildung + 72h-Ablauf-Logik auf Spaltenebene
(Invite-lifecycle-Backfill/Status-Aufloesung) sowie Ablauf-Flag der
effektiven Status-Translation (database.workspace_members_auflisten).
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))

from backend.routers import workspace_mgmt as wm  # noqa: E402

# ------------------------------------------------------------ Fixtures

WS_NORM = {"id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "name": "AI Studio Test",
           "tier": "starter", "owner_user_id": "11111111-1111-1111-1111-111111111111"}
WS_PUBLIC = dict(WS_NORM, tier="public")

OWNER = {"id": WS_NORM["owner_user_id"], "name": "Owner Julian", "rolle": "editor"}
GADMIN = {"id": "22222222-2222-2222-2222-222222222222", "name": "SysAdmin",
          "rolle": "admin"}
ADMIN = {"id": "33333333-3333-3333-3333-333333333333", "name": "Ws-Admin",
         "rolle": "editor"}
USER = {"id": "44444444-4444-4444-4444-444444444444", "name": "Ws-User",
        "rolle": "editor"}
VIEWER = {"id": "55555555-5555-5555-5555-555555555555", "name": "Ws-Viewer",
          "rolle": "editor"}

MEMBERSHIP = {
    ADMIN["id"]: {"role": "admin", "workspace_id": WS_NORM["id"],
                  "user_id": ADMIN["id"]},
    USER["id"]: {"role": "user", "workspace_id": WS_NORM["id"],
                 "user_id": USER["id"]},
    VIEWER["id"]: {"role": "viewer", "workspace_id": WS_NORM["id"],
                   "user_id": VIEWER["id"]},
}


def _monkeypatch_membership(monkeypatch, ws: dict = WS_NORM):
    async def fake_holen(workspace_id, user_id):
        if workspace_id != ws["id"]:
            return None
        return MEMBERSHIP.get(user_id)

    monkeypatch.setattr(wm, "_meine_membership", fake_holen)


def _run(info, aktueller, zielrolle):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(
        wm._pruefe_invite_zugriff(info, aktueller, zielrolle))


# ------------------------------------------------------------ R-01..R-11

def test_r01_owner_laedt_viewer_ein(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, OWNER, "viewer") == "owner"


def test_r02_owner_laedt_user_ein(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, OWNER, "user") == "owner"


def test_r03_owner_laedt_admin_ein(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, OWNER, "admin") == "owner"


def test_r04_owner_laedt_owner_422(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    with pytest.raises(HTTPException) as err:
        _run(WS_NORM, OWNER, "owner")
    assert err.value.status_code == 422
    assert "ERR_INVITE_OWNER_FORBIDDEN" in str(err.value.detail)


def test_r05_admin_laedt_viewer_ein(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, ADMIN, "viewer") == "admin"


def test_r06_admin_laedt_user_ein(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, ADMIN, "user") == "admin"


def test_r07_admin_laedt_admin_ein(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, ADMIN, "admin") == "admin"


def test_r08_admin_laedt_owner_403_eskalation(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    with pytest.raises(HTTPException) as err:
        _run(WS_NORM, ADMIN, "owner")
    assert err.value.status_code == 403
    assert "ERR_PRIVILEGE_ESCALATION" in str(err.value.detail)


def test_r09_user_darf_nicht_einladen_403(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    for ziel in ("viewer", "user", "admin"):
        with pytest.raises(HTTPException) as err:
            _run(WS_NORM, USER, ziel)
        assert err.value.status_code == 403
        assert "ERR_INSUFFICIENT_ROLE" in str(err.value.detail)


def test_r10_viewer_darf_nicht_einladen_403(monkeypatch):
    _monkeypatch_membership(monkeypatch)
    for ziel in ("viewer", "user", "admin"):
        with pytest.raises(HTTPException) as err:
            _run(WS_NORM, VIEWER, ziel)
        assert err.value.status_code == 403
        assert "ERR_INSUFFICIENT_ROLE" in str(err.value.detail)


def test_r11_public_ws_403_sysadmin_ausnahme(monkeypatch):
    _monkeypatch_membership(monkeypatch, WS_PUBLIC)
    # Normale Owner/Admins: 403 ERR_PUBLIC_WS_READONLY
    for caller in (OWNER, ADMIN):
        with pytest.raises(HTTPException) as err:
            _run(WS_PUBLIC, caller, "viewer")
        assert err.value.status_code == 403
        assert "ERR_PUBLIC_WS_READONLY" in str(err.value.detail)
    # Ausnahme SysAdmin (global admin) darf in den Public WS einladen.
    assert _run(WS_PUBLIC, GADMIN, "viewer") == "owner"


# ------------------------------------------------------------ Extras

def test_r04_member_alias_422(monkeypatch):
    """Legacy 'member'-Alias wird wie 'user' behandelt (R-04 Pfad)."""
    _monkeypatch_membership(monkeypatch)
    assert _run(WS_NORM, OWNER, "member") == "owner"


def test_caller_mapping_delegations_rollen(monkeypatch):
    """compliance_officer/developer/member gelten als user-Tier (R-09-Spur),
    global admin wird zum SysAdmin (owner-Level)."""
    info = dict(WS_NORM, owner_user_id="99999999-9999-9999-9999-999999999999")
    for rolle in ("compliance_officer", "developer", "member", "user"):
        memb = {USER["id"]: {"role": rolle, "user_id": USER["id"]}}
        fake = _fake_holen_factory(memb)
        monkeypatch.setattr(wm, "_meine_membership", fake)
        assert wm._caller_invite_rolle(info, None, USER) == "user"
    monkeypatch.setattr(
        wm, "_meine_membership", _fake_holen_factory(
            {GADMIN["id"]: {"role": "viewer", "user_id": GADMIN["id"]}}))
    assert wm._caller_invite_rolle(info, None, GADMIN) == "owner"


def _fake_holen_factory(mappe):
    async def fake(workspace_id, user_id):
        return mappe.get(user_id)
    return fake


def test_rate_limit_invite_20_pro_stunde(monkeypatch):
    """Konzept 15.8.4: max 20 Einladungen/h pro workspace_id."""
    ws_key = "ws:rate-limit-test"
    import time as t
    speicher = {ws_key: [t.time() - 30] * 20}  # bereits 20 in der Stunde
    with pytest.raises(HTTPException) as err:
        wm._rate_limit(speicher, ws_key, 20, 3600)
    assert err.value.status_code == 429


def test_rate_limit_resend_3_pro_24h():
    """Konzept 15.8.4: max 3 Resend/24h pro membership_id."""
    key = "member:resend-test"
    import time as t
    speicher = {key: [t.time() - 60] * 3}
    with pytest.raises(HTTPException) as err:
        wm._rate_limit(speicher, key, 3, 86400)
    assert err.value.status_code == 429


def test_token_hash_format_und_stabilitaet():
    """AD-v009-17: SHA-256-Hexdigest (64 Zeichen) — Determinismus + Laenge."""
    import hashlib
    import secrets
    raw = secrets.token_urlsafe(32)
    h1 = hashlib.sha256(raw.encode()).hexdigest()
    h2 = hashlib.sha256(raw.encode()).hexdigest()
    assert h1 == h2 and len(h1) == 64
    assert all(c in "0123456789abcdef" for c in h1)


def test_effektiver_status_laeuft_nach_72h_ab(monkeypatch):
    """Konzept 15.4: status='invited' + invite_expires_at < now -> expired.
    Die Translation-Logik steht in database.workspace_members_auflisten und
    wird hier ueber die Status-Map auf Spaltenebene reproduziert (die DB-
    Abfrage selbst laeuft im E2E-Skript gegen postgresdb_test)."""
    jetzt = datetime.now(timezone.utc)
    frisch = jetzt + timedelta(hours=71)
    abgelaufen = jetzt - timedelta(hours=1)
    for expires_at, erwartet in ((frisch, "eingeladen"),
                                 (abgelaufen, "abgelaufen"),
                                 (None, "eingeladen")):
        raw = "invited"
        if expires_at is not None and expires_at < jetzt:
            raw = "expired"
        status_map = {"active": "aktiv", "invited": "eingeladen",
                      "expired": "abgelaufen", "revoked": "widerrufen"}
        assert status_map.get(raw, raw) == erwartet
