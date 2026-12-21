# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-E2E Phase 3: Workspace-Verwaltung im Test-Container (Task-Verifikation).

Deckt die Task-Body-Verifikation:
  - Owner sieht Mitgliederliste, kann einladen
  - Member sieht keine Mitgliederliste (403)
  - Eingeladener User kann Einladung annehmen (Fall B + Fall A)
  - Credits-Anzeige korrekt (Workspace-Info)
  - Workspace-Switcher-Grundlage: Multi-Workspace-Memberships via /me

Kein Stripe (Test-Setup ohne Keys) — 501-Meldungen werden als EXPECTED geprüft.
"""
import sys
import requests

BASE = "http://localhost:80"
Fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not cond:
        Fails.append(name)


def main():
    import time as _time
    stamp = str(int(_time.time()))

    # ---- 1) Owner-Login (admin@test.com) ----
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"email": "admin@test.com", "password": "test123"},
                      timeout=30)
    check("Owner-Login", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        print(r.text[:300])
        return 1
    owner_jwt = r.json()["token"]
    owner_h = {"Authorization": f"Bearer {owner_jwt}"}

    me = requests.get(f"{BASE}/api/auth/me", headers=owner_h, timeout=30).json()
    owner_ws = (me.get("user") or {}).get("workspaces") or []
    check("Owner hat Workspace-Membership", len(owner_ws) >= 1,
          f"n={len(owner_ws)}")
    if not owner_ws:
        return 1
    WS = owner_ws[0]["workspace_id"]

    # ---- 2) Workspace-Info (Credits-Anzeige korrekt) ----
    r = requests.get(f"{BASE}/api/auth/workspaces/{WS}", headers=owner_h,
                     timeout=30)
    check("GET workspace-info 200", r.status_code == 200, str(r.status_code))
    info = r.json().get("workspace") or {}
    check("Info-Felder", all(k in info for k in (
        "id", "name", "tier", "credits_total", "credits_remaining",
        "credits_reset_day")), str(list(info.keys()))[:120])
    check("ist_admin für Owner", r.json().get("ist_admin") is True)

    # ---- 3) Mitgliederliste (Owner sieht sie) ----
    r = requests.get(f"{BASE}/api/auth/workspaces/{WS}/members",
                     headers=owner_h, timeout=30)
    check("GET members 200 (Owner)", r.status_code == 200, str(r.status_code))
    members = r.json().get("members") or []
    check("Owner selbst in Liste", any(
        m.get("user_id") == me["user"]["id"] for m in members),
        f"n={len(members)}")

    # ---- 4) Einladen: Fall B (existierender User) ----
    # zweiter Test-User registrieren, damit Fall B deterministisch ist
    email_b = f"phase3b_{stamp}@test.local"
    r = requests.post(f"{BASE}/api/auth/register", json={
        "name": "Phase3B", "email": email_b, "password": "test123"},
        timeout=30)
    check("Registrierung User-B", r.status_code == 201, str(r.status_code))
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": email_b, "password": "test123"}, timeout=30)
    check("Login User-B", r.status_code == 200, str(r.status_code))
    b_jwt = r.json()["token"]
    b_h = {"Authorization": f"Bearer {b_jwt}"}

    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/invite", headers=owner_h,
                      json={"email": email_b, "role": "member",
                            "token_im_response": False}, timeout=30)
    check("POST invite (Fall B) 201", r.status_code == 201,
          f"{r.status_code}: {r.text[:200]}")
    invite_b = r.json() if r.status_code == 201 else {}
    check("Fall B status=eingeladen", invite_b.get("status") == "eingeladen",
          str(invite_b.get("status")))

    # ---- 5) Annahme durch User-B (Fall B: normales JWT) ----
    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/einladung/annehmen",
                      headers=b_h, timeout=30)
    check("Annahme (Fall B) 200", r.status_code == 200,
          f"{r.status_code}: {r.text[:200]}")
    check("Annahme status=aktiv", (r.json() or {}).get("status") == "aktiv")

    # Doppel-Annahme → 409
    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/einladung/annehmen",
                      headers=b_h, timeout=30)
    check("Doppel-Annahme 409", r.status_code == 409, str(r.status_code))

    # ---- 6) User-B (member) sieht KEINE Mitgliederliste ----
    r = requests.get(f"{BASE}/api/auth/workspaces/{WS}/members", headers=b_h,
                     timeout=30)
    check("Member: GET members 403", r.status_code == 403, str(r.status_code))
    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/invite", headers=b_h,
                      json={"email": "x@test.local", "role": "viewer"},
                      timeout=30)
    check("Member: POST invite 403", r.status_code == 403, str(r.status_code))

    # ---- 7) Fall A: Einladung an noch nicht registrierte E-Mail ----
    email_a = f"phase3a_{stamp}@test.local"
    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/invite", headers=owner_h,
                      json={"email": email_a, "role": "viewer",
                            "token_im_response": True}, timeout=30)
    check("POST invite (Fall A) 201", r.status_code == 201,
          f"{r.status_code}: {r.text[:200]}")
    invite_a = r.json() if r.status_code == 201 else {}
    token_a = invite_a.get("invite_token")
    check("Fall A liefert Invite-Token (token_im_response=True)",
          isinstance(token_a, str) and token_a.count(".") == 2,
          (token_a or "")[:20] + "…")

    # User-A registrieren und mit Invite-Token als Bearer annehmen
    r = requests.post(f"{BASE}/api/auth/register", json={
        "name": "Phase3A", "email": email_a, "password": "test123"},
        timeout=30)
    check("Registrierung User-A", r.status_code == 201, str(r.status_code))
    r = requests.post(f"{BASE}/api/auth/login", json={
        "email": email_a, "password": "test123"}, timeout=30)
    a_jwt = r.json()["token"]
    a_h = {"Authorization": f"Bearer {a_jwt}"}
    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/einladung/annehmen",
                      headers={"Authorization": f"Bearer {token_a}"},
                      timeout=30)
    check("Annahme (Fall A, Invite-Token) 200", r.status_code == 200,
          f"{r.status_code}: {r.text[:200]}")
    if r.status_code == 200:
        check("Fall A weg=invitation", r.json().get("weg") == "invitation")

    # Token einmalig: zweite Annahme mit gleichem Token → 410
    r = requests.post(f"{BASE}/api/auth/workspaces/{WS}/einladung/annehmen",
                      headers={"Authorization": f"Bearer {token_a}"},
                      timeout=30)
    check("Invite-Token einmalig (2. Versuch 410)", r.status_code in (409, 410),
          str(r.status_code))

    # ---- 8) User-A ist jetzt Viewer in Multi-Workspace-Kontext (Switcher-Daten) ----
    me_a = requests.get(f"{BASE}/api/auth/me", headers=a_h, timeout=30).json()
    ws_a = (me_a.get("user") or {}).get("workspaces") or []
    check("User-A hat Membership nach Fall A", any(
        w.get("workspace_id") == WS for w in ws_a), f"n={len(ws_a)}")

    # ---- 9) Rolle ändern ----
    mb = requests.get(f"{BASE}/api/auth/workspaces/{WS}/members",
                      headers=owner_h, timeout=30).json().get("members") or []
    check("Mitgliederliste enthält Fall-A-User", any(
        m.get("email") == email_a for m in mb))
    u_b = next((m for m in mb if m.get("email") == email_b), None)
    if u_b:
        r = requests.patch(
            f"{BASE}/api/auth/workspaces/{WS}/members/{u_b['user_id']}",
            headers=owner_h, json={"role": "admin"}, timeout=30)
        check("Rolle member→admin 200", r.status_code == 200, str(r.status_code))
        r = requests.patch(
            f"{BASE}/api/auth/workspaces/{WS}/members/{u_b['user_id']}",
            headers=owner_h, json={"role": "ungueltig"}, timeout=30)
        check("Ungültige Rolle 422", r.status_code == 422, str(r.status_code))

    # ---- 10) Workspace-Name ändern ----
    neuer_name = f"Phase3-WS-{stamp}"
    r = requests.patch(f"{BASE}/api/auth/workspaces/{WS}", headers=owner_h,
                       json={"name": neuer_name}, timeout=30)
    check("PATCH workspace-name 200", r.status_code == 200, str(r.status_code))
    r = requests.get(f"{BASE}/api/auth/workspaces/{WS}", headers=owner_h,
                     timeout=30)
    check("Name persisted", (r.json().get("workspace") or {}).get("name") == neuer_name)

    # ---- 11) Usage-Endpoint (geschlossene Serie) ----
    r = requests.get(f"{BASE}/api/auth/workspaces/{WS}/usage?tage=7",
                     headers=owner_h, timeout=30)
    check("GET usage 200", r.status_code == 200, str(r.status_code))
    serie = (r.json() or {}).get("tage_series") or []
    check("Usage-Serie 7 Tage", len(serie) == 7, str(len(serie)))

    # ---- 12) Stripe-Endpoints: ehrliche 501 (nicht konfiguriert) ----
    r = requests.post(f"{BASE}/api/stripe/portal-link", headers=owner_h,
                      json={"workspace_id": WS}, timeout=30)
    check("Portal-Link: 409 (kein customer) oder 501 (kein Stripe)",
          r.status_code in (409, 501), f"{r.status_code}: {r.text[:120]}")
    r = requests.post(f"{BASE}/api/stripe/checkout", headers=owner_h,
                      json={"workspace_id": WS, "tier": "professional"},
                      timeout=30)
    check("Checkout: 501/422/400 (kein Stripe/Preis)", r.status_code in (400, 422, 501),
          f"{r.status_code}: {r.text[:120]}")

    # ---- 13) Cleanup: User-B/A aus dem Workspace entfernen (revoked) ----
    for u in (u_b, next((m for m in mb if m.get("email") == email_a), None)):
        if u:
            requests.delete(
                f"{BASE}/api/auth/workspaces/{WS}/members/{u['user_id']}",
                headers=owner_h, timeout=30)

    # ---- 14) Cleanup: User-Bs Wegwerf-Workspace entfernen (t_39aa1479) ----
    # User-B wird pro Lauf mit neuem Zeitstempel registriert; jede
    # Registrierung legt einen "Mein Workspace" + eigenes PG-Schema an.
    # Best-effort — Fehler brechen das Testergebnis nicht.
    try:
        me_b = requests.get(f"{BASE}/api/auth/me", headers=b_h, timeout=30).json()
        for w in (me_b.get("user") or {}).get("workspaces") or []:
            if w.get("role") == "admin" and w.get("tier") != "public":
                rd = requests.delete(
                    f"{BASE}/api/workspaces/{w['workspace_id']}",
                    headers=b_h, timeout=30)
                print(f"Cleanup: Workspace {w['workspace_id']} von {email_b} "
                      f"gelöscht ({rd.status_code})")
    except Exception as e:  # noqa: BLE001
        print(f"Cleanup User-B fehlgeschlagen: {e}")

    print()
    print(f"==== {len(Fails)} FAILS ====" if Fails else "==== ALLE PASS ====")
    for f in Fails:
        print(" -", f)
    return 1 if Fails else 0


if __name__ == "__main__":
    sys.exit(main())
