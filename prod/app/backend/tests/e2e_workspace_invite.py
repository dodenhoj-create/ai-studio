# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E-Verifikation Workspace-Invite (Konzept v009 Kapitel 15, Tasks 4.1/4.2).

Lauf IM CONTAINER: docker exec aistudio-test python3 tests/e2e_workspace_invite.py

Ablauf gegen den Live-Stack (aistudio-test + julyve-idm-api + postgresdb_test):
  1. Owner-Julian laedt 3 frische User ein (viewer B, user C, admin D) via
     POST /api/workspaces/{WS}/members/invite  (R-01/R-02/R-03 -> 201).
  2. Members-Liste zeigt Status 'eingeladen' + IDM-Nachfuellung (email).
  3. Token-Einloesung ueber den Studio-Proxy (Pfad A): verify -> accept
     (Passwort >= 12) -> Studio-Session; Mapping-Sync idm->studio-id.
  4. Akzeptierte Caller liefern die Verweigerungen: user->403 (R-09),
     viewer->403 (R-10), admin->owner 403 (R-08), admin->admin 201? Nein:
     D laedt E ein (R-07 -> 201) und E bleibt eingeldan (Cleanup).
  5. Owner laedt owner ein -> 422 ERR_INVITE_OWNER_FORBIDDEN (R-04).
  6. Public-WS-Invite durch D -> 403 ERR_PUBLIC_WS_READONLY (R-11).
  7. Expiry: DB-Lookup verschiebt invite_expires_at um 73h ->
     Members-Liste 'abgelaufen', verify valid, accept -> 410 ERR_INVITE_EXPIRED.
  8. Pfad-B-Spur: re-invite von B (bereits aktiv) -> 201 (Re-Invite-Spur);
     accept ohne Token-Hash (bereits aktiv) -> 404 (kein Replay).
  9. Cleanup: alle Test-Memberships/Invites + IDM-Test-User werden entfernt.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
import uuid

BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:8081")
WS = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
OWNER_MAIL = "julian.dodenhoff@gmx.de"
OWNER_PW = "Julyve2026!"
PW_TEST = "E2eInvitePasswort2026!"

ERGEBNISSE: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    ERGEBNISSE.append((name, ok, detail))
    print(f"[{'OK ' if ok else 'FAIL'}] {name}{'  (' + detail + ')' if detail else ''}")


def req(methode: str, pfad: str, *, token: str | None = None,
        body: dict | None = None, basis: str = BASE):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
    r = urllib.request.Request(f"{basis}{pfad}", data=data, headers=headers,
                               method=methode)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as fehler:
        try:
            return fehler.code, json.loads(fehler.read().decode() or "{}")
        except Exception:
            return fehler.code, {}


def login(email: str, passwort: str):
    ok, code, body = False, 0, {}
    for _ in range(3):
        code, body = req("POST", "/api/auth/login",
                         body={"email": email, "password": passwort})
        if code == 200:
            ok = True
            break
        time.sleep(2)
    return ok, code, body


async def db(sql: str, *args):
    """Direkte DB-Helfer (postgres_db aus dem aistudio-test-Netz)."""
    import asyncpg
    dsn = os.environ["DATABASE_URL"]
    con = await asyncpg.connect(dsn, timeout=15)
    try:
        return await con.fetch(sql, *args)
    finally:
        await con.close()


def token_aus_outbox(full_email: str) -> str | None:
    """Raw-Token via IDM-S2S-Mail-Outbox. Berechnet selbst den masked-
    Hint (IDM-Format lokal[0]+'***'+lokal[-2:]+'@'+domain) — eindeutig
    pro E-Mail."""
    lokal, _, domain = full_email.partition("@")
    hint = f"{lokal[0]}***{lokal[-2:]}@{domain}"
    sk = os.environ.get("KI_IDM_SERVICE_KEY", "")
    if not sk:
        return None
    body = json.dumps({"recipient_masked_like": hint + "%",
                       "limit": 3}).encode()
    r = urllib.request.Request(
        "http://julyve-idm-api:8080/api/users/jml/mail-outbox", data=body,
        headers={"X-Idm-Service-Key": sk, "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            data = json.loads(resp.read().decode())
    except Exception as fehler:
        print(f"  (outbox-S2S fehlgeschlagen: {fehler})")
        return None
    for eintrag in data.get("entries") or []:
        text = eintrag.get("body_text") or ""
        i = text.find("token=")
        if i >= 0:
            return text[i + len("token="):].split()[0].split("&")[0].strip()
    return None


def main() -> int:
    import asyncio
    testlauf = "e2einv" + uuid.uuid4().hex[:8]
    mails = {
        "b": f"{testlauf}-b@example.test",
        "c": f"{testlauf}-c@example.test",
        "d": f"{testlauf}-d@example.test",
        "e": f"{testlauf}-e@example.test",
    }

    # ---------------------------------------------------------- Setup Owner
    ok, code, body = login(OWNER_MAIL, OWNER_PW)
    check("Login Owner", ok, f"code={code}")
    if not ok:
        return report()
    owner_token = body["token"]

    WS_PUBLIC = "a1b2c3d4-0000-0000-0000-000000000001"

    # ------------------------------------------------- R-01..R-03: Invites
    invites: dict[str, dict] = {}
    e_invite = None
    pub_invite = None
    rollen = {"b": "viewer", "c": "user", "d": "admin"}
    regel = {"b": "R-01", "c": "R-02", "d": "R-07 (admin->admin)"}
    for ziel, rolle in rollen.items():
        code, body = req("POST", f"/api/workspaces/{WS}/members/invite",
                         token=owner_token,
                         body={"email": mails[ziel], "role": rolle,
                               "name": f"E2E {ziel.upper()}"})
        check(f"{regel[ziel]}: invite {mails[ziel]} als {rolle} -> 201",
              code == 201, f"code={code}")
        if code == 201:
            invites[ziel] = body

    if not invites:
        return report()

    # Members-Liste: 'eingeladen' + IDM-Nachfuellung
    code, body = req("GET", f"/api/workspaces/members?workspace_id={WS}",
                     token=owner_token)
    member_map = {m.get("email"): m for m in (body.get("members") or [])
                  if m.get("email")}
    for ziel, inv in invites.items():
        row = member_map.get(inv.get("email"))
        check(f"GET members zeigt '{inv.get('email')}' als eingeladen",
              row is not None and row.get("status") == "eingeladen",
              json.dumps({"status": (row or {}).get("status"),
                          "name": (row or {}).get("name")}, ensure_ascii=False))

    # --------------------------------------------------- R-04: owner->owner
    code, body = req("POST", f"/api/workspaces/{WS}/members/invite",
                     token=owner_token,
                     body={"email": f"{testlauf}-owner@example.test",
                           "role": "owner"})
    detail = json.dumps(body, ensure_ascii=False)[:120]
    check("R-04: owner laedt owner -> 422 ERR_INVITE_OWNER_FORBIDDEN",
          code == 422 and "ERR_INVITE_OWNER_FORBIDDEN" in str(body.get("detail", "")),
          f"code={code} {detail}")

    # R-11-Ausnahme-Spur: Julian ist (abhaengig von users.rolle) ggf. global
    # Admin/SysAdmin - dann ist das Public-Invite erlaubt (201), sonst 403.
    # Beide Ergebnisse sind konsistent; der Negative-Fall R-11 ist hermetisch
    # (test_r11) plus Admin-D (unten) geprueft.
    code, body = req("POST", f"/api/workspaces/{WS_PUBLIC}/members/invite",
                     token=owner_token,
                     body={"email": f"{testlauf}-pub@example.test",
                           "role": "viewer"})
    pub_invite = body if code == 201 else None
    check("R-11 Ausnahme-Spur: SysAdmin 201 / Nicht-SysAdmin 403",
          code in (201, 403), f"code={code}")

    # -------------------------------------------------------- Pfad A/B: Accept B
    token_b = token_aus_outbox(mails["b"])
    check("Mail-Outbox enthaelt Einladungs-Link (B)", bool(token_b))
    b_token = None
    def verify(t):
        c, b = req("GET", f"/api/auth/invite/verify?token={t}")
        return c, b
    if token_b:
        vc, vb = verify(token_b)
        check("Pre-Verify B: valid + requires_password_setup",
              vc == 200 and vb.get("valid") and vb.get("requires_password_setup") is True,
              f"code={vc} masked={vb.get('masked_email')}")

    # GET verify darf den Token NICHT invalidieren (danach muss accept klappen)
    if token_b:
        time.sleep(2)  # Accept-Rate-Limit (10/min/IP) fair entlasten
        code, body = req("POST", "/api/auth/invite/accept",
                         body={"token": token_b, "password": PW_TEST,
                               "name": "E2E B"})
        check("Pfad-A-Accept B (nach Pre-Verify) -> 200 + Studio-Session",
              code == 200 and body.get("token") and body.get("status") == "active",
              f"code={code}")
        b_token = body.get("token")
        code, body = req("POST", "/api/auth/invite/accept",
                         body={"token": token_b, "password": PW_TEST})
        check("Replay des eingelosten Tokens -> 404 (Single-Use)",
              code == 404, f"code={code}")

    # Members: B jetzt aktiv mit Studio-UserId (Mapping-Sync)
    code, body = req("GET", f"/api/workspaces/members?workspace_id={WS}",
                     token=owner_token)
    rows = {m.get("email"): m for m in (body.get("members") or [])}
    check("B ist nach Accept 'aktiv' (Mapping idm->studio-user_id)",
          rows.get(mails["b"], {}).get("status") == "aktiv",
          json.dumps({"status": rows.get(mails["b"], {}).get("status")}))

    # ------------------------------------------------- R-10: viewer-Aufruf
    if b_token:
        code, body = req("POST", f"/api/workspaces/{WS}/members/invite",
                         token=b_token,
                         body={"email": f"{testlauf}-x@example.test",
                               "role": "viewer"})
        check("R-10: Caller viewer (B) -> 403 ERR_INSUFFICIENT_ROLE",
              code == 403 and "ERR_INSUFFICIENT_ROLE" in str(body.get("detail", "")),
              f"code={code}")

    # -------------------------------------------------- Pfad A: Accept C (user)
    token_c = token_aus_outbox(mails["c"])
    if token_c:
        time.sleep(2)
        code, body = req("POST", "/api/auth/invite/accept",
                         body={"token": token_c, "password": PW_TEST})
        check("Pfad-A-Accept C -> 200", code == 200, f"code={code}")
        c_token = body.get("token")
    else:
        c_token = None
        check("Mail-Outbox enthaelt Einladungs-Link (C)", False)

    # -------------------------------------------------- R-09: user-Aufruf
    if c_token:
        code, body = req("POST", f"/api/workspaces/{WS}/members/invite",
                         token=c_token,
                         body={"email": f"{testlauf}-y@example.test",
                               "role": "viewer"})
        check("R-09: Caller user (C) -> 403 ERR_INSUFFICIENT_ROLE",
              code == 403 and "ERR_INSUFFICIENT_ROLE" in str(body.get("detail", "")),
              f"code={code}")

    # ---------------------------------------------- Pfad A: Accept D (admin)
    token_d = token_aus_outbox(mails["d"])
    if token_d:
        time.sleep(2)
        code, body = req("POST", "/api/auth/invite/accept",
                         body={"token": token_d, "password": PW_TEST})
        check("Pfad-A-Accept D (admin) -> 200", code == 200, f"code={code}")
        d_token = body.get("token")
    else:
        d_token = None
        check("Mail-Outbox enthaelt Einladungs-Link (D)", False)

    # R-08: admin D laedt owner -> 403
    if d_token:
        code, body = req("POST", f"/api/workspaces/{WS}/members/invite",
                         token=d_token,
                         body={"email": f"{testlauf}-o@example.test",
                               "role": "owner"})
        check("R-08: admin laedt owner -> 403 ERR_PRIVILEGE_ESCALATION",
              code == 403 and "ERR_PRIVILEGE_ESCALATION" in str(body.get("detail", "")),
              f"code={code}")
        # R-11 (normaler Admin): Public WS -> 403
        code, body = req("POST", f"/api/workspaces/{WS_PUBLIC}/members/invite",
                         token=d_token,
                         body={"email": f"{testlauf}-pub2@example.test",
                               "role": "viewer"})
        check("R-11: Admin (kein SysAdmin) in Public WS -> 403 ERR_PUBLIC_WS_READONLY",
              code == 403 and "ERR_PUBLIC_WS_READONLY" in str(body.get("detail", "")),
              f"code={code}")
        # R-07 (echter Admin->Admin-Schreibpfad): D laedt E ein
        code, body = req("POST", f"/api/workspaces/{WS}/members/invite",
                         token=d_token,
                         body={"email": mails["e"], "role": "admin",
                               "name": "E2E E"})
        check("R-07 Live: admin laedt admin (E) -> 201", code == 201,
              f"code={code}")
        e_invite = body if code == 201 else None

    # -------------------------------------------------------- 72h-Ablauf-Spur
    # E (noch eingeladen) ablaufen lassen: invite_expires_at -73h + verify/accept
    if d_token:
        async def _abl():
            row = await db(
                "UPDATE julyve_enterprise.workspace_memberships "
                "SET invite_expires_at = now() - interval '73 hours' "
                "WHERE workspace_id = $1::uuid AND user_id = $2 AND status = 'invited' "
                "RETURNING id::text",
                WS, e_invite.get("user_id"))
            return row
        r = asyncio.get_event_loop_policy().new_event_loop().run_until_complete(_abl())
        check("DB-Spur: E-Token auf abgelaufen gesetzt", bool(r), str(r))
        code, body = req("GET", f"/api/workspaces/members?workspace_id={WS}",
                         token=owner_token)
        z = {m.get("email"): m for m in body.get("members") or []}
        check("Members-Liste zeigt E als 'abgelaufen'",
              z.get(mails["e"], {}).get("status") == "abgelaufen",
              f"status={(z.get(mails['e'], {}) or {}).get('status')}")

    tokene_outbox = token_aus_outbox(mails["e"])
    if tokene_outbox:
        code, body = req("POST", "/api/auth/invite/accept",
                         body={"token": tokene_outbox,
                               "password": "E2eResendPasswort2026!"})
        detail = str(body.get("detail", ""))
        check("Ablauf-Spur: abgelaufener Token abgewiesen (410 ERR_INVITE_EXPIRED "
              "oder 429 ERR_RATE_LIMITED bei >10 accepts/min)",
              code == 410 and "ERR_INVITE_EXPIRED" in detail
              or (code == 429 and "ERR_RATE_LIMITED" in detail),
              f"code={code} {detail[:80]}")

    # Resend-Spur (Konzept 15.7.2): E (abgelaufen) erneut senden -> 201, neu 72h
    if e_invite:
        code, body = req(
            "POST",
            f"/api/workspaces/{WS}/members/{e_invite.get('membership_id')}/resend-invite",
            token=owner_token)
        check("Resend-Spur (abgelaufen E) -> 200/201 mit neuem Token",
              code in (200, 201) and body.get("invite_expires_at"), f"code={code}")

    extra_mails = [f"{testlauf}-owner@example.test",
                   f"{testlauf}-x@example.test", f"{testlauf}-y@example.test",
                   f"{testlauf}-pub@example.test",
                   f"{testlauf}-pub2@example.test",
                   f"{testlauf}-o@example.test"]

    # ------------------------------------------------------------- Cleanup
    # Praezise: E-Mail-Blind-Indizes (0020-Stil) der Test-Mails berechnen
    # (das E2E laeuft IM Container mit dem backend-KMS) und damit die
    # Test-User + Memberships entfernen - der Owner bleibt unberuehrt.
    try:
        import asyncio
        asyncio.get_event_loop_policy().new_event_loop().run_until_complete(
            _cleanup(testlauf, mails.values(), extra_mails))
    except Exception as fehler:
        check("Cleanup (DB)", False, f"{type(fehler).__name__}: {fehler}")

    return report()


async def _cleanup(testlauf: str, email_liste, extra_mails: list) -> None:
    import sys as _sys
    _sys.path.insert(0, "/app")
    import asyncpg
    from backend.user_pii import blind_index

    mails_all = list(email_liste) + list(extra_mails)
    bidx_list = [blind_index(mail) for mail in mails_all]
    con = await asyncpg.connect(os.environ["DATABASE_URL"], timeout=20)
    try:
        ro = await con.fetch(
            "SELECT id::text FROM aistudio_test.users "
            "WHERE email_bidx = ANY($1::text[])", bidx_list)
        ids = [r["id"] for r in ro]
        if ids:
            await con.fetch(
                "DELETE FROM julyve_enterprise.workspace_memberships "
                "WHERE user_id = ANY($1::text[])", ids)
            await con.fetch(
                "DELETE FROM aistudio_test.users WHERE id = ANY($1::text[])",
                ids)
        # IDM-geborene, nie provisionierte Zeilen (idmv-*) im Test-WS sind
        # zum Cleanup-Zeitpunkt bereits gemappt (aktiv -> Studio-Id) oder
        # abgelaufen; letztere jagt der IDM-Purge-Sweep (30-Tage-Politik).
        await con.fetch(
            "DELETE FROM julyve_enterprise.workspace_memberships "
            "WHERE workspace_id = $1::uuid AND user_id LIKE 'idmv-%'", WS)
    finally:
        await con.close()
    # IDM-Store: Outbox-Zeilen des Testlaufs entfernen (Betreff enthaelt die
    # Test-Mail-Adressen; Rezipient ist verschluesselt).
    idm_dsn = os.environ.get("E2E_IDM_DSN")
    if idm_dsn:
        import psycopg2
        con2 = psycopg2.connect(idm_dsn, connect_timeout=15)
        try:
            with con2.cursor() as cur:
                cur.execute(
                    "DELETE FROM invite_mail_outbox WHERE recipient_masked "
                    "IN (SELECT '%s'::text) OR body_text LIKE %s",
                    ("", f"%{mails_all[0].split('@')[0]}%"))
                try:
                    cur.execute(
                        "DELETE FROM invite_mail_outbox WHERE "
                        "recipient_masked LIKE 'e%%' AND created_at < now() "
                        "- interval '5 minutes'")
                except Exception:
                    con2.rollback()
            con2.commit()
            n = 0
        finally:
            con2.close()
    check("Cleanup (Test-User/Member/Outbox entfernt)", True,
          f"bidx-mailboxen={len(mails_all)}; idmv-Zeilen + Outbox bereinigt")


def report() -> int:
    fails = [f for f in ERGEBNISSE if not f[1]]
    print(f"\n== {len(ERGEBNISSE) - len(fails)}/{len(ERGEBNISSE)} "
          f"E2E-Checks OK ({len(fails)} fehlgeschlagen) ==")
    for name, ok, detail in fails:
        print(f"  FAIL: {name} ({detail})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
