"""E2E Silent Auth (Konzept v010 §16.6.2a) — Testfaelle A-F, echter Browser-Flow.

Jeder Testfall laeuft in einem NEUEN Playwright-Context (Cookies + localStorage
leer). Credentials ausschliesslich per Umgebungsvariablen (nie ins Repo):

  E2E_ENV=test|prod   E2E_EMAIL=...   E2E_PASSWORD=...
  (optional) E2E_WEB, E2E_STUDIO, E2E_CHROMIUM (Pfad zu chrome.exe)

Aufruf:  python e2e_silent_auth.py        (Exit-Code 0 = alles gruen)
"""
from __future__ import annotations

import glob
import json
import os
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ENVS = {
    "test": ("https://test.julyve.de", "https://aistudio-test.julyve.de", "idm-test.julyve.de"),
    "prod": ("https://julyve.de", "https://aistudio.julyve.de", "idm.julyve.de"),
}
E2E_ENV = os.environ.get("E2E_ENV", "test")
WEB, STUDIO, IDM_HOST = ENVS[E2E_ENV]
WEB = os.environ.get("E2E_WEB", WEB)
STUDIO = os.environ.get("E2E_STUDIO", STUDIO)
EMAIL = os.environ["E2E_EMAIL"]
PASSWORD = os.environ["E2E_PASSWORD"]
SESSION_COOKIES = ("idm_sso", "julyve_web_session", "aistudio_session",
                   "aistudio_session_prod", "aistudio_session_test")

results: list[tuple[str, bool, str]] = []
cookie_audit: list[dict] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    return bool(ok)


def audit_cookies(ctx, label: str) -> None:
    for c in ctx.cookies():
        if c["name"] in SESSION_COOKIES or c["name"] == "julyve_user":
            cookie_audit.append({"ctx": label, "name": c["name"], "domain": c["domain"],
                                 "sameSite": c.get("sameSite"), "secure": c.get("secure"),
                                 "httpOnly": c.get("httpOnly")})


def idm_form_login(page) -> None:
    page.wait_for_selector("input[type=password]", timeout=20000)
    page.fill("#email", EMAIL)
    page.fill("#password", PASSWORD)
    page.locator("form").first.evaluate("f => f.requestSubmit ? f.requestSubmit() : f.submit()")


def website_login(ctx):
    """User-Weg: Website -> Navbar 'Login' -> IDM-Formular -> zurueck auf Website."""
    page = ctx.new_page()
    page.goto(WEB + "/", wait_until="networkidle")
    page.locator("nav a[href='/api/auth/login']").first.click()
    idm_form_login(page)
    page.wait_for_url(lambda u: urlparse(u).hostname == urlparse(WEB).hostname, timeout=30000)
    page.wait_for_load_state("networkidle")
    me = page.evaluate("fetch('/api/me',{cache:'no-store'}).then(r=>r.json()).catch(()=>({}))")
    check("website eingeloggt", bool(me.get("authenticated") or me.get("user") or me.get("email")),
          json.dumps({k: me.get(k) for k in ("authenticated",)}))
    return page


def studio_state(page) -> dict:
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)
    return page.evaluate("""async () => {
        const bff = await fetch('/api/auth/bff', {cache: 'no-store'});
        return {
          url: location.href,
          bff: bff.status,
          pw: document.querySelectorAll('input[type=password]').length,
          loginBtn: [...document.querySelectorAll('button')].some(b => /^Anmelden$/.test(b.innerText.trim())),
          regTab: [...document.querySelectorAll('button')].some(b => /Registrieren/.test(b.innerText)),
          userMenu: !!document.querySelector('[data-testid=usermenu-btn]'),
          tokenInLS: !!localStorage.getItem('ki-dev-token'),
        }
    }""")


def studio_logged_in(st: dict) -> bool:
    return st["bff"] == 200 and st["pw"] == 0 and st["userMenu"] and IDM_HOST not in st["url"]


def test_a(browser, label="A"):
    ctx = browser.new_context()
    wp = website_login(ctx)
    ls0 = None
    cta = wp.locator("main a[href$='/register?plan=free'][target=_blank]", has_text="Jetzt kostenlos bauen").first
    if cta.count() == 0:
        cta = wp.locator("a[href$='/register?plan=free']", has_text="Jetzt kostenlos bauen").first
    with ctx.expect_page() as pi:
        cta.click()
    sp = pi.value
    urls: list[str] = []
    sp.on("request", lambda r: urls.append(r.url) if r.is_navigation_request() else None)
    st = studio_state(sp)
    check(f"{label}: AI Studio eingeloggt via CTA (kein Formular)", studio_logged_in(st), json.dumps(st))
    audit_cookies(ctx, label)
    return ctx, wp, sp


def test_b(browser):
    ctx = browser.new_context()
    website_login(ctx)
    sp = ctx.new_page()
    sp.goto(STUDIO + "/")
    st = studio_state(sp)
    check("B: direkt aistudio / -> eingeloggt", studio_logged_in(st), json.dumps(st))
    audit_cookies(ctx, "B")
    ctx.close()


def test_g_wildcard_cleanup(browser):
    """Logout am IDM loescht auch eine zuvor ausgelieferte Domain=.julyve.de-Variante."""
    for secure in (False, True):
        ctx = browser.new_context()
        ctx.add_cookies([{"name": "idm_sso", "value": "stale", "domain": ".julyve.de",
                          "path": "/", "secure": secure, "httpOnly": True, "sameSite": "Lax"}])
        before = [c for c in ctx.cookies() if c["name"] == "idm_sso" and c["domain"].startswith(".")]
        p = ctx.new_page()
        p.goto(f"https://{IDM_HOST}/api/auth/logout", wait_until="networkidle")
        after = [c for c in ctx.cookies() if c["name"] == "idm_sso" and c["domain"].startswith(".")]
        check(f"G: IDM-Logout raeumt Wildcard-Cookie idm_sso (.julyve.de, secure={secure}) weg",
              len(before) == 1 and len(after) == 0, f"vorher={len(before)} nachher={len(after)}")
        ctx.close()


def test_c(browser):
    ctx = browser.new_context()
    p = ctx.new_page()
    hops: list[str] = []
    p.on("request", lambda r: hops.append(urlparse(r.url).hostname + urlparse(r.url).path)
         if r.is_navigation_request() else None)
    p.goto(STUDIO + "/register?plan=free")
    st = studio_state(p)
    idm_hits = [h for h in hops if h.startswith(IDM_HOST) and "authorize" in h]
    ok = (IDM_HOST not in st["url"] and st["pw"] >= 1 and st["regTab"]
          and "plan=free" in st["url"] and "sso=none" not in st["url"] and len(idm_hits) == 1)
    check("C: anonym /register?plan=free -> Register-Formular, kein IDM-Login, kein Loop",
          ok, json.dumps({**st, "idm_authorize_hops": len(idm_hits)}))
    # Formular zeigt Registrieren-Tab (Name-Feld sichtbar)
    check("C: Registrieren-Tab aktiv (Namensfeld sichtbar)",
          p.locator("input[autocomplete=name], input[placeholder*='Name']").count() >= 1)
    # Reload bleibt stabil (Cooldown, kein Loop)
    p.reload()
    st2 = studio_state(p)
    check("C: Reload ohne Endlosschleife", IDM_HOST not in st2["url"] and st2["pw"] >= 1, json.dumps(st2))
    audit_cookies(ctx, "C")
    ctx.close()


def studio_logout(sp, ctx):
    sp.locator("[data-testid=usermenu-btn]").click()
    sp.locator("[data-testid=usermenu-logout]").click()
    sp.wait_for_url(lambda u: urlparse(u).hostname == urlparse(WEB).hostname, timeout=30000)
    sp.wait_for_load_state("networkidle")


def test_d(browser, ctx, wp, sp):
    studio_logout(sp, ctx)
    check("D: Abmelden im AI Studio -> Website erreicht", urlparse(sp.url).hostname == urlparse(WEB).hostname, sp.url)
    # Website zeigt ausgeloggt
    sp.goto(WEB + "/", wait_until="networkidle")
    me = sp.evaluate("fetch('/api/me',{cache:'no-store'}).then(async r=>({s:r.status,j:await r.json().catch(()=>({}))}))")
    nav_login = sp.locator("nav a[href='/api/auth/login']").count()
    check("D: Website ausgeloggt (Navbar 'Login' sichtbar)", nav_login >= 1 and not me["j"].get("authenticated"),
          json.dumps({"api_me_status": me["s"], "login_links": nav_login}))
    # alter Website-Tab ebenfalls ausgeloggt (Reload)
    wp.reload(wait_until="networkidle")
    check("D: bereits offener Website-Tab nach Reload ausgeloggt",
          wp.locator("nav a[href='/api/auth/login']").count() >= 1)
    # AI Studio erneut oeffnen -> Login noetig
    tab = ctx.new_page()
    tab.goto(STUDIO + "/")
    st = studio_state(tab)
    check("D: AI Studio erneut oeffnen -> Login noetig (kein Auto-Login)",
          st["bff"] == 401 and st["pw"] >= 1 and not st["userMenu"] and IDM_HOST not in st["url"], json.dumps(st))
    audit_cookies(ctx, "D")
    ctx.close()


def main() -> int:
    exe = os.environ.get("E2E_CHROMIUM") or (glob.glob(os.path.expanduser(
        "~/AppData/Local/ms-playwright/chromium-*/chrome-win64/chrome.exe")) or [None])[-1]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=exe) if exe else pw.chromium.launch(headless=True)
        ctx, wp, sp = test_a(browser, "A")
        test_d(browser, ctx, wp, sp)       # D auf dem Context aus A
        test_b(browser)
        test_c(browser)
        test_g_wildcard_cleanup(browser)
        ctx2, wp2, sp2 = test_a(browser, "E (A erneut nach Logout)")
        ctx2.close()
        browser.close()
    bad = [c for c in cookie_audit if c["domain"].startswith(".")]
    check("F: kein Session-Cookie (idm_sso/julyve_web_session/aistudio_session) mit Domain .x",
          not [c for c in bad if c["name"] != "julyve_user"], json.dumps(bad))
    print("\nCOOKIE-AUDIT:")
    seen = set()
    for c in cookie_audit:
        k = (c["name"], c["domain"], c["sameSite"])
        if k not in seen:
            seen.add(k)
            print("  ", json.dumps(c))
    failed = [r for r in results if not r[1]]
    print(f"\nERGEBNIS {E2E_ENV}: {len(results) - len(failed)}/{len(results)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
