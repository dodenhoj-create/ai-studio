# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Missbrauchsschutz Self-Registration (backend/rate_limit.py).

Rate-Limit (Redis-Sliding-Window / In-Memory), Client-IP-Vertrauen
(Trusted Proxies, Spoofing-Schutz), Honeypot + Mindestausfuellzeit,
Login-Fehlversuche, Unverifiziert->403, Monitoring, ALTCHA-Captcha,
Redis-Ausfall (fail-open).

Der Starlette-TestClient meldet standardmaessig den Peer "testclient"
(keine IP) — das zaehlt als intern/ausgenommen. Echte Peers werden ueber
TestClient(app, client=(host, port)) simuliert.
"""
import base64
import hashlib
import json
import logging
import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth, mail, rate_limit  # noqa: E402
from backend.main import app  # noqa: E402

TUNNEL = "172.19.0.10"      # julyve-tunnel im Docker-Netz (Trusted Proxy)
PW = "geheim123"


@pytest.fixture(autouse=True)
def _rl_isoliert(tmp_path, monkeypatch):
    """Frischer Zustand je Test: users.json in tmp, In-Memory-Store."""
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(rate_limit, "_redis_url", lambda: "")
    for k in ("KI_RL_ENABLED", "KI_RL_REGISTER_PER_IP_HOUR",
              "KI_RL_LOGIN_FAIL_PER_15MIN", "KI_RL_EXEMPT_INTERNAL",
              "KI_TRUSTED_PROXIES", "KI_RL_ALERT_REGISTER_PER_HOUR",
              "KI_REGISTER_MIN_FILL_MS", "KI_CAPTCHA_ENABLED",
              "KI_CAPTCHA_HMAC_KEY", "KI_CAPTCHA_MAXNUMBER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("KI_MAIL_ENABLED", "false")
    rate_limit.reset_for_tests()
    yield
    rate_limit.reset_for_tests()


def _tunnel_client(peer: str = TUNNEL) -> TestClient:
    return TestClient(app, client=(peer, 40000))


def _reg(client, n: int, ip: str | None = None, **extra):
    headers = {"CF-Connecting-IP": ip} if ip else {}
    body = {"name": f"Test {n}", "email": f"rl{n}@firma-{n}.de",
            "password": PW, **extra}
    return client.post("/api/auth/register", json=body, headers=headers)


# --------------------------------------------------- Register-Rate-Limit

def test_sechste_registrierung_gleiche_ip_429_andere_ip_201():
    c = _tunnel_client()
    for n in range(5):
        assert _reg(c, n, "198.51.100.7").status_code == 201, n
    r = _reg(c, 5, "198.51.100.7")
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert "Zu viele Versuche" in r.json()["detail"]
    # andere (simulierte) Client-IP ist nicht betroffen
    assert _reg(c, 6, "198.51.100.8").status_code == 201


def test_limit_per_env_konfigurierbar(monkeypatch):
    monkeypatch.setenv("KI_RL_REGISTER_PER_IP_HOUR", "2")
    c = _tunnel_client()
    assert _reg(c, 0, "198.51.100.9").status_code == 201
    assert _reg(c, 1, "198.51.100.9").status_code == 201
    assert _reg(c, 2, "198.51.100.9").status_code == 429


def test_rate_limit_abschaltbar(monkeypatch):
    monkeypatch.setenv("KI_RL_ENABLED", "false")
    c = _tunnel_client()
    for n in range(8):
        assert _reg(c, n, "198.51.100.7").status_code == 201


def test_ohne_trusted_proxy_wird_cf_header_ignoriert():
    """Spoofing-Schutz: Peer 8.8.8.8 ist kein Trusted Proxy — wechselnde
    CF-Connecting-IP-Werte umgehen das Limit NICHT."""
    c = _tunnel_client("8.8.8.8")
    for n in range(5):
        assert _reg(c, n, f"203.0.113.{n + 1}").status_code == 201
    r = _reg(c, 5, "203.0.113.99")
    assert r.status_code == 429


def test_trusted_proxy_wechselnde_cf_ips_zaehlen_getrennt():
    c = _tunnel_client()
    for n in range(8):
        assert _reg(c, n, f"203.0.113.{n + 1}").status_code == 201


def test_client_ip_aufloesung():
    class Req:
        def __init__(self, host, headers):
            self.client = type("C", (), {"host": host})()
            self.headers = {k.lower(): v for k, v in headers.items()}

    # Trusted: CF-Header gewinnt, Fallback XFF (erstes Element)
    assert rate_limit.client_ip(
        Req(TUNNEL, {"CF-Connecting-IP": "1.2.3.4"})) == "1.2.3.4"
    assert rate_limit.client_ip(
        Req(TUNNEL, {"X-Forwarded-For": "5.6.7.8, 172.19.0.10"})) == "5.6.7.8"
    # Ungueltiger Header-Wert -> Peer
    assert rate_limit.client_ip(
        Req(TUNNEL, {"CF-Connecting-IP": "kein-ip"})) == TUNNEL
    # Nicht vertrauenswuerdiger Peer: Header ignoriert
    assert rate_limit.client_ip(
        Req("8.8.8.8", {"CF-Connecting-IP": "1.2.3.4",
                        "X-Forwarded-For": "9.9.9.9"})) == "8.8.8.8"


def test_ipv6_wird_auf_64er_praefix_normalisiert():
    c = _tunnel_client()
    # 5 verschiedene Adressen im selben /64 teilen sich ein Kontingent
    for n in range(5):
        assert _reg(c, n, f"2001:db8:aaaa:1::{n + 1}").status_code == 201
    assert _reg(c, 5, "2001:db8:aaaa:1:ffff::9").status_code == 429
    # anderes /64 ist unabhaengig
    assert _reg(c, 6, "2001:db8:aaaa:2::1").status_code == 201


def test_trusted_proxies_per_env(monkeypatch):
    class Req:
        client = type("C", (), {"host": "8.8.8.8"})()
        headers = {"cf-connecting-ip": "1.2.3.4"}
    assert rate_limit.client_ip(Req()) == "8.8.8.8"
    monkeypatch.setenv("KI_TRUSTED_PROXIES", "8.8.8.0/24")
    assert rate_limit.client_ip(Req()) == "1.2.3.4"


def test_interner_direktzugriff_ohne_cf_header_zaehlt_nicht():
    c = _tunnel_client("127.0.0.1")
    for n in range(8):
        assert _reg(c, n).status_code == 201
    # Docker-intern (Gateway) ebenfalls
    c2 = _tunnel_client("172.19.0.1")
    for n in range(10, 18):
        assert _reg(c2, n).status_code == 201


def test_interner_zugriff_zaehlt_bei_exempt_aus(monkeypatch):
    monkeypatch.setenv("KI_RL_EXEMPT_INTERNAL", "false")
    c = _tunnel_client("127.0.0.1")
    for n in range(5):
        assert _reg(c, n).status_code == 201
    assert _reg(c, 5).status_code == 429


def test_testclient_ohne_ip_ist_ausgenommen():
    c = TestClient(app)
    for n in range(7):
        assert _reg(c, n).status_code == 201


# --------------------------------------------------- Login-Fehlversuche

def _login(client, email, pw, ip="198.51.100.20"):
    return client.post("/api/auth/login", json={"email": email,
                                                "password": pw},
                       headers={"CF-Connecting-IP": ip})


def test_login_zehn_fehlversuche_dann_429():
    c = _tunnel_client()
    assert _reg(c, 0, "198.51.100.99").status_code == 201
    email = "rl0@firma-0.de"
    for i in range(10):
        assert _login(c, email, "falsch!").status_code == 401, i
    r = _login(c, email, "falsch!")
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    # auch das korrekte Passwort ist waehrenddessen gesperrt (kein Orakel)
    assert _login(c, email, PW).status_code == 429
    # andere IP ist nicht gesperrt
    assert _login(c, email, PW, ip="198.51.100.21").status_code == 200


def test_login_limit_je_ip_und_konto():
    """Pro IP+E-Mail UND pro IP: 10 Fehlversuche gegen verschiedene Konten
    sperren die IP; ein anderes Konto von anderer IP bleibt frei."""
    c = _tunnel_client()
    for i in range(10):
        assert _login(c, f"gibtsnicht{i}@x.de", "pw123456").status_code == 401
    assert _login(c, "weiteres@x.de", "pw123456").status_code == 429


def test_erfolgreicher_login_setzt_konto_zaehler_zurueck():
    c = _tunnel_client()
    assert _reg(c, 0, "198.51.100.99").status_code == 201
    email = "rl0@firma-0.de"
    ip = "198.51.100.20"
    for _ in range(4):
        assert _login(c, email, "falsch!", ip).status_code == 401
    acct = f"rl:login:acct:{ip}:{rate_limit._email_hash(email)}"
    assert len(rate_limit._mem_windows[acct]) == 4
    assert _login(c, email, PW, ip).status_code == 200
    assert acct not in rate_limit._mem_windows      # zurueckgesetzt
    assert len(rate_limit._mem_windows[f"rl:login:ip:{ip}"]) == 4


def test_login_zaehlt_nur_fehlversuche():
    c = _tunnel_client()
    assert _reg(c, 0, "198.51.100.99").status_code == 201
    for _ in range(15):
        assert _login(c, "rl0@firma-0.de", PW).status_code == 200


# --------------------------------------------------- Honeypot / Ausfuellzeit

def test_honeypot_befuellt_400_neutral(caplog):
    c = _tunnel_client()
    with caplog.at_level(logging.WARNING):
        r = _reg(c, 0, "198.51.100.30", website="http://spam.example")
    assert r.status_code == 400
    assert "honeypot" not in r.text.lower()
    assert "SECURITY_ALERT event=honeypot_hit" in caplog.text
    # es wurde kein User angelegt
    assert auth._lade_users() == []


def test_ausfuellzeit_unter_2s_400():
    c = _tunnel_client()
    jetzt = int(time.time() * 1000)
    r = _reg(c, 0, "198.51.100.31", form_started_at=jetzt - 300,
             website="")
    assert r.status_code == 400
    assert "ausfüll" not in r.text.lower() and "schnell" not in r.text.lower()
    assert auth._lade_users() == []


def test_ausfuellzeit_ok_und_ohne_felder_201():
    c = _tunnel_client()
    jetzt = int(time.time() * 1000)
    r = _reg(c, 0, "198.51.100.32", form_started_at=jetzt - 15000, website="")
    assert r.status_code == 201
    r = _reg(c, 1, "198.51.100.33")          # API-Client ohne Felder
    assert r.status_code == 201


def test_form_started_at_in_zukunft_blockt_nicht():
    """Client-Uhr geht vor -> nicht beurteilbar -> kein Fehlalarm."""
    c = _tunnel_client()
    jetzt = int(time.time() * 1000)
    assert _reg(c, 0, "198.51.100.34",
                form_started_at=jetzt + 3_600_000).status_code == 201


def test_honeypot_gilt_auch_intern():
    c = TestClient(app)
    assert _reg(c, 0, website="x").status_code == 400


# --------------------------------------------------- Unverifiziert -> 403

def test_unverifizierter_account_403_nach_verify_erlaubt(monkeypatch):
    monkeypatch.setenv("KI_MAIL_ENABLED", "true")
    monkeypatch.setenv("KI_DEV_MODE", "false")   # conftest setzt true -> Auto-Verify
    versendet = []
    monkeypatch.setattr(mail, "sende_verifizierungs_mail",
                        lambda to, name, token, *a, **k: versendet.append(token))
    c = TestClient(app)
    r = c.post("/api/auth/register", json={
        "name": "Mail User", "email": "mail.user@kunde-firma.de",
        "password": PW})
    assert r.status_code == 201
    assert "token" not in r.json()            # Mail-Flow: kein JWT
    assert len(versendet) == 1
    user = auth._finde_user("mail.user@kunde-firma.de")
    assert user["verified"] is False
    # Ein (z. B. per SSO/Alt-Token) vorhandenes JWT eines unverifizierten
    # Accounts darf nichts ausloesen:
    jwt = auth._erstelle_token(user)
    h = {"Authorization": f"Bearer {jwt}"}
    r = c.post("/api/projekte/irgendeins/chat", json={"nachricht": "hi"},
               headers=h)
    assert r.status_code == 403
    assert "E-Mail bestätigen" in r.json()["detail"]
    assert c.get("/api/baum", headers=h).status_code == 403
    # /api/auth/* (Profil) bleibt erreichbar
    assert c.get("/api/auth/me", headers=h).status_code == 200
    # Login ist ebenfalls gesperrt
    assert c.post("/api/auth/login", json={
        "email": "mail.user@kunde-firma.de", "password": PW}).status_code == 401
    # Verifizierung per Link
    r = c.get(f"/api/auth/verify?token={versendet[0]}")
    assert r.status_code == 200
    assert c.get("/api/baum", headers=h).status_code == 200
    r = c.post("/api/projekte/irgendeins/chat", json={"nachricht": "hi"},
               headers=h)
    assert "E-Mail bestätigen" not in json.dumps(r.json())


def test_auto_verify_ablauf_unveraendert():
    """KI_MAIL_ENABLED=false: sofort verifiziert + Token (bisheriger Ablauf)."""
    c = TestClient(app)
    r = c.post("/api/auth/register", json={
        "name": "Auto", "email": "auto@kunde-firma.de", "password": PW})
    assert r.status_code == 201 and "token" in r.json()
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert c.get("/api/baum", headers=h).status_code == 200


# --------------------------------------------------- Monitoring

def test_registrierungs_alarm_max_einmal_pro_stunde(monkeypatch, caplog):
    monkeypatch.setenv("KI_RL_ALERT_REGISTER_PER_HOUR", "2")
    c = _tunnel_client()
    with caplog.at_level(logging.WARNING):
        for n in range(6):
            assert _reg(c, n, f"198.51.100.{100 + n}").status_code == 201
    alarme = [r for r in caplog.records
              if "SECURITY_ALERT event=register_rate_high" in r.getMessage()]
    assert len(alarme) == 1
    assert "anzahl=3" in alarme[0].getMessage()


def test_429_wird_als_security_alert_geloggt(caplog):
    c = _tunnel_client()
    with caplog.at_level(logging.WARNING):
        for n in range(6):
            _reg(c, n, "198.51.100.40")
    assert "SECURITY_ALERT event=rate_limit_429" in caplog.text
    assert "ip=198.51.100.40" in caplog.text


# --------------------------------------------------- Captcha (ALTCHA)

def _loese(ch: dict) -> str:
    for n in range(ch["maxnumber"] + 1):
        if hashlib.sha256(f"{ch['salt']}{n}".encode()).hexdigest() \
                == ch["challenge"]:
            return base64.b64encode(json.dumps({
                "algorithm": ch["algorithm"], "challenge": ch["challenge"],
                "number": n, "salt": ch["salt"],
                "signature": ch["signature"]}).encode()).decode()
    raise AssertionError("keine Loesung")


@pytest.fixture()
def captcha_an(monkeypatch):
    monkeypatch.setenv("KI_CAPTCHA_ENABLED", "true")
    monkeypatch.setenv("KI_CAPTCHA_HMAC_KEY", "test-hmac-key-0123456789")
    monkeypatch.setenv("KI_CAPTCHA_MAXNUMBER", "400")


def test_captcha_aus_register_ohne_captcha_ok_und_challenge_404():
    c = TestClient(app)
    assert c.get("/api/auth/config").json() == {"captcha_enabled": False}
    assert c.get("/api/auth/captcha-challenge").status_code == 404
    assert _reg(c, 0).status_code == 201


def test_captcha_an_ohne_loesung_400(captcha_an):
    c = TestClient(app)
    assert c.get("/api/auth/config").json() == {"captcha_enabled": True}
    r = _reg(c, 0)
    assert r.status_code == 400
    assert auth._lade_users() == []


def test_captcha_an_mit_loesung_201_replay_400(captcha_an):
    c = TestClient(app)
    ch = c.get("/api/auth/captcha-challenge").json()
    assert ch["algorithm"] == "SHA-256" and ch["maxnumber"] == 400
    assert "?expires=" in ch["salt"]
    loesung = _loese(ch)
    assert _reg(c, 0, altcha=loesung).status_code == 201
    # Replay derselben Loesung (anderes Konto) -> abgelehnt
    assert _reg(c, 1, altcha=loesung).status_code == 400


def test_captcha_manipuliert_oder_abgelaufen_400(captcha_an):
    c = TestClient(app)
    ch = c.get("/api/auth/captcha-challenge").json()
    loesung = json.loads(base64.b64decode(_loese(ch)))
    # falsche Zahl
    schlecht = dict(loesung, number=loesung["number"] + 1)
    assert _reg(c, 0, altcha=base64.b64encode(
        json.dumps(schlecht).encode()).decode()).status_code == 400
    # gefaelschte Signatur
    schlecht = dict(loesung, signature="0" * 64)
    assert _reg(c, 1, altcha=base64.b64encode(
        json.dumps(schlecht).encode()).decode()).status_code == 400
    # Muell
    assert _reg(c, 2, altcha="%%%nicht-base64%%%").status_code == 400
    # abgelaufen (Salt mit expires in der Vergangenheit, korrekt signiert)
    salt = f"abcdef0123456789?expires={int(time.time()) - 10}"
    challenge = hashlib.sha256(f"{salt}7".encode()).hexdigest()
    abgelaufen = {"algorithm": "SHA-256", "challenge": challenge,
                  "number": 7, "salt": salt,
                  "signature": rate_limit._sign(challenge)}
    assert _reg(c, 3, altcha=base64.b64encode(
        json.dumps(abgelaufen).encode()).decode()).status_code == 400


def test_captcha_loesung_mit_fremdem_schluessel_abgelehnt(captcha_an,
                                                          monkeypatch):
    c = TestClient(app)
    ch = c.get("/api/auth/captcha-challenge").json()
    loesung = _loese(ch)
    monkeypatch.setenv("KI_CAPTCHA_HMAC_KEY", "anderer-schluessel")
    assert _reg(c, 0, altcha=loesung).status_code == 400


# --------------------------------------------------- Redis

def test_redis_nicht_erreichbar_fail_open_mit_warn_log(monkeypatch, caplog):
    monkeypatch.setattr(rate_limit, "_redis_url",
                        lambda: "redis://127.0.0.1:1/0")
    rate_limit.reset_for_tests()
    c = _tunnel_client()
    with caplog.at_level(logging.WARNING):
        r = _reg(c, 0, "198.51.100.50")
    assert r.status_code == 201                    # Request geht durch
    assert "Redis nicht erreichbar" in caplog.text
    # In-Memory-Fallback begrenzt trotzdem prozess-lokal
    for n in range(1, 5):
        assert _reg(c, n, "198.51.100.50").status_code == 201
    assert _reg(c, 5, "198.51.100.50").status_code == 429


def _echtes_redis():
    # conftest loescht REDIS_URL je Test -> Default wie auth_oidc (Test-Stack)
    url = (os.environ.get("KI_RL_REDIS_URL")
           or "redis://redis-queue-test:6379")
    import redis
    try:
        r = redis.Redis.from_url(url, socket_connect_timeout=1,
                                 decode_responses=True)
        r.ping()
    except Exception:
        pytest.skip("Redis nicht erreichbar")
    return url, r


def test_echtes_redis_sliding_window_geteilt(monkeypatch):
    url, r = _echtes_redis()
    monkeypatch.setattr(rate_limit, "_redis_url", lambda: url)
    rate_limit.reset_for_tests()
    key = f"rl:test:{os.getpid()}:{time.time_ns()}"
    try:
        for i in range(3):
            ok, anz, _ = rate_limit._window_sync(key, 3, 60, True)
            assert ok and anz == i + 1
        ok, anz, retry = rate_limit._window_sync(key, 3, 60, True)
        assert not ok and anz == 3 and 1 <= retry <= 60
        # Zustand liegt in Redis (nicht im Prozess) -> geteilt ueber Worker
        assert r.zcard(key) == 3
        # TTL = Fenster (60 s) — nicht Millisekunden-Verwechslung
        assert 50_000 < r.pttl(key) <= 60_000
        assert key not in rate_limit._mem_windows
        # Fenster gleitet: nach Ablauf wieder frei
        ok, _, _ = rate_limit._window_sync(key + ":kurz", 1, 1, True)
        assert ok
        time.sleep(1.2)
        ok, _, _ = rate_limit._window_sync(key + ":kurz", 1, 1, True)
        assert ok
    finally:
        r.delete(key, key + ":kurz")


def test_echtes_redis_captcha_replay(monkeypatch, captcha_an):
    url, r = _echtes_redis()
    monkeypatch.setattr(rate_limit, "_redis_url", lambda: url)
    rate_limit.reset_for_tests()
    c = TestClient(app)
    ch = c.get("/api/auth/captcha-challenge").json()
    loesung = _loese(ch)
    try:
        assert _reg(c, 0, altcha=loesung).status_code == 201
        assert _reg(c, 1, altcha=loesung).status_code == 400
    finally:
        r.delete(f"captcha:used:{ch['signature']}")
