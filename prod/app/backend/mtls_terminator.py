# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""mTLS-Terminator fuer /_agent/self (Phase 2B, Saeule 4 'Nie public').

Konzept: konzept/v009/secure_by_design_konzept.md, Saeule 4:
'Zwingend mTLS-authentifiziert: Nur der Julyve Control-Plane-Agent kann
zugreifen. Nie public erreichbar: Kein Zugriff ohne Client-Zertifikat.'

Der FastAPI-Container hoert auf Klartext-HTTP (Port 80) Gunicorn kann
nur EINEN Listener binden. Das TLS-Frontend des /_agent/self-Pfads ist
dieser Terminator:

    Client-Zertifikat --TLS--> Terminator (hier, Port 8443, Container intern)
        |  TLS-Handshake validiert das Client-Zertifikat gegen die CA
        |  (OpenSSL, cert_reqs=CERT_OPTIONAL: Verbindung ohne Zertifikat
        |   wird NICHT abgewiesen — die App antwortet 403, damit 'ohne
        |   mTLS -> 403' von aussen beobachtbar bleibt statt ein
        |   stummer Handshake-Fehler)
        |  Extraktion sha256(derserialisiertes Zertifikat) = Fingerabdruck
        |  Signierte Assertion: HMAC-SHA256(secret, fp|ts|nonce|path)
        v
    Backend (127.0.0.1:80)  X-Forwarded-Proto: https
                            X-Client-Cert-SHA256: <fp>
                            X-MTLS-Assertion: <base64>
    agent_self.pruefe_mtls() verifiziert: HTTPS-Transport + Signatur
        (mit dem selben Secret) + Fingerabdruck in der Allowlist.

Damit kann /_agent/self NICHT per Klartext-HTTP erreicht werden und
Kopfzeilen-Faelschung (X-Client-Cert-... von einem fremden Client)
scheitert an der HMAC-Signatur — nur der Terminator halte das Secret.

Dateien unter /app/data/mtls/ (Volume, beim Start durch zertifikate_
erzeugen() angelegt, wenn absent):
    ca.key / ca.crt              Test-CA (Signier-Stelle)
    server.key / server.crt      Listener-Zertifikat (CN=localhost)
    client.key / client.crt      Control-Plane-Client (Julyve Agent)
    assertion.key                hex(64) HMAC-Secret (Terminator <-> App)
    allowed_fingerprints.json    {"sha256": [<client-fp>, ...]}

Nur stdlib (http.server + ssl), kein extra Image-Upgrade noetig.

Phase 2B-Erweiterung (Lightweight Internal CA, backend/internal_ca.py +
backend/cert_manager.py): der Listener bedient sich seit der Internal CA
ueber cert_manager statt ueber die Self-Signed-Test-CA —

    Listener-Zertifikat:  /app/data/certs/aistudio-test/cert.pem
                          (Root-CA-signiert, CN=aistudio-test,
                          SAN localhost/127.0.0.1 -> curl-Hostname-Check)
    Trust-Store:          /app/data/ca/root_ca.crt
    Fehlende Zertifikate: on demand provisioniert (cert_manager.
                          terminator_zertifikat -> generate_service_cert)
    Legacy-Fallback:      die Self-Signed-Test-Dateien unter
                          /app/data/mtls/ (CLI --dir / ohne CA)

Die Client-Verifikation laeuft im TLS-Handshake gegen die Root-CA; die
Assertion-Kette (HMAC + Allowlist aus /app/data/mtls/) bleibt unveraendert
— cert_manager zieht die CA-signierten Fingerprints per sync_allowlist()
in allowed_fingerprints.json nach.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import http.server
import json
import logging
import os
import ssl
import subprocess
import threading
import secrets
import time
from urllib.parse import urlparse

log = logging.getLogger(__name__)

MTLS_DIR_ENV = "KI_MTLS_DIR"
MTLS_DIR_DEFAULT = "/app/data/mtls"
TERMINATOR_PORT_DEFAULT = 8443
UPSTREAM_DEFAULT = "127.0.0.1:80"

_AUSSCHLUSS_ANTWORT = ("Connection", "Keep-Alive", "Transfer-Encoding")
assertion_ts_fenster_s = 120

# ------------------------------------------------------------------
# Zertifikat-Erzeugung openssl + Assertion-Secret (idempotent)
# ------------------------------------------------------------------


def mtls_dir() -> str:
    return os.environ.get(MTLS_DIR_ENV, MTLS_DIR_DEFAULT)


def zertifikate_erzeugen(d: str | None = None, cn: str = "localhost",
                         client_cn: str = "julyve-control-plane-agent"
                         ) -> dict:
    """mTLS-Dateien erstellen (idempotent); Returns {'created': bool, dir}.
    Alle Dateien bleiben erhalten, sobald sie existieren (kein Rotieren).
    """
    d = d or mtls_dir()
    os.makedirs(d, exist_ok=True)
    braucht = ["ca.key", "ca.crt", "server.key", "server.crt",
               "client.key", "client.crt", "assertion.key",
               "allowed_fingerprints.json", "server.csr", "client.csr"]
    existing = {n: os.path.exists(os.path.join(d, n)) for n in braucht}
    if all(existing[n] for n in
           ("ca.crt", "server.crt", "client.crt", "assertion.key",
            "allowed_fingerprints.json")):
        return {"created": False, "dir": d}

    def openssl(*args: str, stdin: str | None = None) -> "subprocess.CompletedProcess[str]":
        return subprocess.run(["openssl", *args], input=stdin,
                              capture_output=True, text=True, timeout=60)

    p = os.path.join
    if not existing["ca.key"]:
        openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", p(d, "ca.key"), "-out", p(d, "ca.crt"),
                "-days", "3650", "-subj", "/CN=Julyve mTLS Test-CA")
    if not existing["server.key"]:
        openssl("req", "-newkey", "rsa:2048", "-nodes",
                "-keyout", p(d, "server.key"), "-out", p(d, "server.csr"),
                "-subj", f"/CN={cn}")
        exts = ("subjectAltName=DNS:localhost,IP:127.0.0.1\n"
                "extendedKeyUsage=serverAuth\n")
        openssl("x509", "-req", "-in", p(d, "server.csr"),
                "-CA", p(d, "ca.crt"), "-CAkey", p(d, "ca.key"),
                "-CAcreateserial", "-days", "3650", "-extfile", "-",
                "-out", p(d, "server.crt"), stdin=exts)
    if not existing["client.key"]:
        openssl("req", "-newkey", "rsa:2048", "-nodes",
                "-keyout", p(d, "client.key"), "-out", p(d, "client.csr"),
                "-subj", f"/CN={client_cn}")
        exts = "extendedKeyUsage=clientAuth\n"
        openssl("x509", "-req", "-in", p(d, "client.csr"),
                "-CA", p(d, "ca.crt"), "-CAkey", p(d, "ca.key"),
                "-CAcreateserial", "-days", "3650", "-extfile", "-",
                "-out", p(d, "client.crt"), stdin=exts)
    if not existing["assertion.key"]:
        with open(p(d, "assertion.key"), "w", encoding="ascii") as f:
            f.write(secrets.token_hex(32))
        os.chmod(p(d, "assertion.key"), 0o600)
    if not existing["allowed_fingerprints.json"]:
        fp = client_fingerprint(p(d, "client.crt"))
        with open(p(d, "allowed_fingerprints.json"), "w",
                  encoding="ascii") as f:
            json.dump({"sha256": [fp] if fp else []}, f, indent=1)
    # OpenSSL-Serial-Reste (.srl) entfernen — kein Unrat im Volume.
    for name in os.listdir(d):
        if name.endswith(".srl"):
            os.remove(p(d, name))
    return {"created": True, "dir": d}


def client_fingerprint(zertpfad: str) -> str | None:
    """sha256(DER-Bytes) eines PEM-Zertifikats (openssl x509 -fingerprint)."""
    try:
        proc = subprocess.run(
            ["openssl", "x509", "-in", zertpfad, "-outform", "DER"],
            capture_output=True, timeout=30)
        if proc.returncode != 0:
            return None
        return hashlib.sha256(proc.stdout).hexdigest()
    except (OSError, subprocess.TimeoutExpired):
        return None


# ------------------------------------------------------------------
# Assertion (HMAC) — der einzige Beweis, den agent_self akzeptiert
# ------------------------------------------------------------------


def assertion_secret() -> bytes:
    pfad = os.path.join(mtls_dir(), "assertion.key")
    with open(pfad, "r", encoding="ascii") as f:
        return f.read().strip().encode("ascii")


def signiere_assertion(fingerprint: str, pfad: str,
                       secret: bytes | None = None) -> str:
    """base64(fp|ts|nonce|sig) — sig = HMAC-SHA256(secret, fp|ts|nonce|pfad)."""
    secret = secret if secret is not None else assertion_secret()
    ts = str(int(time.time()))
    nonce = secrets.token_hex(8)
    msg = f"{fingerprint}|{ts}|{nonce}|{pfad}".encode("utf-8")
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    roh = f"{fingerprint}|{ts}|{nonce}|{sig}".encode("ascii")
    return base64.urlsafe_b64encode(roh).decode("ascii")


def verifiziere_assertion(assertion: str, pfad: str,
                          secret: bytes | None = None) -> tuple[bool, str]:
    """Assertion pruefen: Signatur + Frische + Pfad-Bindung.
    Returns (ok, fingerprint|grund)."""
    secret = secret if secret is not None else assertion_secret()
    try:
        roh = base64.urlsafe_b64decode(assertion.encode("ascii")).decode("ascii")
    except Exception:  # noqa: BLE001 - Base64-Korrumpierung ist 403, kein 500
        return False, "assertion_base64"
    teile = roh.split("|")
    if len(teile) != 4:
        return False, "assertion_format"
    fp, ts, nonce, sig = teile
    try:
        if abs(time.time() - int(ts)) > assertion_ts_fenster_s:
            return False, "assertion_frisch"
    except ValueError:
        return False, "assertion_ts"
    msg = f"{fp}|{ts}|{nonce}|{pfad}".encode("utf-8")
    erwartet = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(erwartet, sig):
        return False, "assertion_sig"
    return True, fp


# ------------------------------------------------------------------
# TLS-Terminator-Proxy (ThreadingHTTPServer + ssl)
# ------------------------------------------------------------------


def listener_zertifikate(certs_dir: str | None = None
                         ) -> tuple[str, str, str]:
    """(server_crt, server_key, ca_crt) fuer den HTTPS-Listener.

    Bevorzugt: CA-signiertes Service-Zertifikat aus cert_manager
    (/app/data/certs/aistudio-test/cert.pem, Trust-Store
    /app/data/ca/root_ca.crt aus internal_ca). Fehlen die Zertifikate,
    werden sie on demand provisioniert (cert_manager.terminator_
    zertifikat -> generate_service_cert). Ohne CA (CLI --dir, Test-
    Umgebungen) gilt der Legacy-Pfad: Self-Signed-Dateien aus
    /app/data/mtls/ bzw. dem uebergebenen Verzeichnis.
    """
    legacy = certs_dir or mtls_dir()
    if certs_dir:
        # CLI: --dir bewusst gesetzt -> explizit dieses Verzeichnis.
        return (os.path.join(legacy, "server.crt"),
                os.path.join(legacy, "server.key"),
                os.path.join(legacy, "ca.crt"))
    try:
        from . import cert_manager  # lazy (kein Zirkelimport)
        paare = cert_manager.terminator_zertifikat()
        if paare and paare.get("ca"):
            return paare["cert"], paare["key"], paare["ca"]
    except Exception as exc:  # noqa: BLE001 - CA-Ausfall -> Legacy-Fallback
        log.warning("[mtls] CA-signierte Listener-Zertifikate nicht "
                    "verfuegbar (%s) - Legacy-Test-CA-Fallback", exc)
    return (os.path.join(legacy, "server.crt"),
            os.path.join(legacy, "server.key"),
            os.path.join(legacy, "ca.crt"))


def ssl_kontext_pfad(server_crt: str, server_key: str,
                     ca_crt: str) -> ssl.SSLContext:
    """Server-Seite: Listener-Zert + CA-Verifizierung von Client-Zerts."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(server_crt, server_key)
    ctx.load_verify_locations(cafile=ca_crt)
    # CERT_OPTIONAL: Verbinde auch ohne Zertifikat -> 403 beobachtbar.
    # Mit Zertifikat: Kette wird gegen die Root-CA geprueft, sonst peer cert = None.
    ctx.verify_mode = ssl.CERT_OPTIONAL
    ctx.check_hostname = False
    return ctx


def ssl_kontext(certs_dir: str) -> ssl.SSLContext:
    """Legacy-Sicht: Verzeichnis mit server.crt/server.key/ca.crt."""
    return ssl_kontext_pfad(os.path.join(certs_dir, "server.crt"),
                            os.path.join(certs_dir, "server.key"),
                            os.path.join(certs_dir, "ca.crt"))


class _ProxyHandler(http.server.BaseHTTPRequestHandler):
    """TLS->HTTP-Proxy: Client cert fingerprint + signierte Assertion."""
    upstream_host = UPSTREAM_DEFAULT.rsplit(":", 1)[0]
    upstream_port = int(UPSTREAM_DEFAULT.rsplit(":", 1)[1])
    server_version = "julyve-mtls-terminator"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: A003
        log.info("[mtls-term] %s %s", self.command, fmt % args)

    # --- Zertifikat-Fingerabdruck aus dem TLS-Handshake ziehen.
    def _client_fingerprint(self) -> str | None:
        try:
            der = self.connection.getpeercert(binary_form=True)
        except (ssl.SSLError, ValueError):
            der = None
        return hashlib.sha256(der).hexdigest() if der else None

    def _proxy_auf(self, body: bytes | None) -> None:
        fp = self._client_fingerprint()
        extra = {
            "X-Forwarded-For": self.client_address[0],
            "X-Forwarded-Proto": "https",
        }
        # Assertion bindet NUR den Pfad (ohne Query) — agent_self verifiziert
        # gegen request.url.path, damit ?dry_run=true die Signatur nicht bricht.
        if fp:
            try:
                pfad_ohne_query = self.path.split("?", 1)[0]
                extra["X-Client-Cert-SHA256"] = fp
                extra["X-MTLS-Assertion"] = signiere_assertion(
                    fp, pfad_ohne_query,
                    secret=self.server.assertion_secret)
            except Exception as exc:  # noqa: BLE001 - Assertion-Fehler=kein Zertifikat
                log.warning("[mtls-term] Assertion-Fehler: %s", exc)
        verbindung = http.client.HTTPConnection(
            self.upstream_host, self.upstream_port, timeout=60)
        # Hop-by-hop-Kopfzeilen NIE durchreichen.
        skip = {"connection", "keep-alive", "proxy-authorization",
                "proxy-authenticate", "transfer-encoding", "upgrade",
                "x-forwarded-proto"}
        kopf = {}
        for k, v in self.headers.items():
            if k.lower() in skip:
                continue
            # Doppel-Keys (z.B. Cookie) mit Komma vereinigen.
            kopf[k] = f"{kopf[k]}, {v}" if k in kopf else v
        kopf.update(extra)
        kopf["Host"] = self.headers.get("Host") or f"{self.upstream_host}:{self.upstream_port}"
        if body is not None:
            kopf["Content-Length"] = str(len(body))
        try:
            verbindung.request(self.command, self.path, body=body or None,
                               headers=kopf)
            resp = verbindung.getresponse()
            daten = resp.read()
        except (http.client.HTTPException, OSError) as exc:
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            msg = json.dumps({"detail": f"upstream error: {exc}"}).encode()
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
            return
        finally:
            verbindung.close()
        self.send_response(resp.status, resp.reason)
        for k, v in resp.getheaders():
            if k.lower() in _AUSSCHLUSS_ANTWORT or k.lower() == "content-length":
                continue
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        if self.command != "HEAD" and daten:
            self.wfile.write(daten)

    # --- Methoden-Bridge (Nur Body bei Verben mit Textkörper lesen).
    def _lese_body(self) -> bytes | None:
        laenge = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(laenge) if laenge > 0 else None

    def do_GET(self):  # noqa: N802
        self._proxy_auf(None)

    def do_POST(self):  # noqa: N802
        self._proxy_auf(self._lese_body())

    def do_PUT(self):  # noqa: N802
        self._proxy_auf(self._lese_body())

    def do_PATCH(self):  # noqa: N802
        self._proxy_auf(self._lese_body())

    def do_DELETE(self):  # noqa: N802
        self._proxy_auf(None)

    def do_HEAD(self):  # noqa: N802
        self._proxy_auf(None)


class _Terminator(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], assertion_secret_bytes: bytes,
                 upstream: str):
        super().__init__(address, _ProxyHandler)
        self.assertion_secret = assertion_secret_bytes
        self.upstream = upstream


def starten(port: int = TERMINATOR_PORT_DEFAULT,
            certs_dir: str | None = None,
            upstream: str = UPSTREAM_DEFAULT) -> "tuple[_Terminator, ssl.SSLSocket]":
    """Terminator auf <port> starten; Returns (server, ssl_socket).

    certs_dir=None: CA-signierte Service-Zertifikate aus cert_manager
    (/app/data/certs + /app/data/ca/root_ca.crt als Trust-Store), fehlende
    werden on demand provisioniert; Legacy-Self-Signed bleibt Fallback.
    Ein explizites certs_dir (CLI) erzwingt dieses Verzeichnis.
    """
    server_crt, server_key, ca_crt = listener_zertifikate(certs_dir)
    log.info("[mtls] Listener-Zertifikat: %s (Trust-Store: %s)",
             server_crt, ca_crt)
    geheim = assertion_secret()
    server = _Terminator(("0.0.0.0", port), geheim, upstream)
    ssl_sock = ssl_kontext_pfad(server_crt, server_key, ca_crt).wrap_socket(
        server.socket, server_side=True)
    server.socket = ssl_sock
    thread = threading.Thread(target=server.serve_forever, daemon=True,
                              name=f"mtls-terminator:{port}")
    thread.start()
    return server, ssl_sock


def serve_cli() -> None:
    """CLI: python mtls_terminator.py [--port 8443] [--upstream 127.0.0.1:80]"""
    import argparse
    parser = argparse.ArgumentParser(description="mTLS-Terminator")
    parser.add_argument("--port", type=int, default=TERMINATOR_PORT_DEFAULT)
    parser.add_argument("--upstream", default=UPSTREAM_DEFAULT)
    parser.add_argument("--dir", default=None)
    args = parser.parse_args()
    certs_dir = args.dir or mtls_dir()
    info = zertifikate_erzeugen(certs_dir)
    if info["created"]:
        print(f"mTLS-Zertifikate erzeugt in {certs_dir}", flush=True)
    server, _ = starten(port=args.port, certs_dir=certs_dir,
                        upstream=args.upstream)
    host, port = server.server_address[:2]
    print(f"mTLS-Terminator: https://{host}:{port} -> {args.upstream}",
          flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":  # pragma: no cover
    serve_cli()
