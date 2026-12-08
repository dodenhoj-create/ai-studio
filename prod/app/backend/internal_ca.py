# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Lightweight Internal CA - Phase 2B, 'Secure by Design' (Saeule 4 mTLS).

KEINE Enterprise-PKI: eine schlanke Python-CA, die Zertifikate fuer die
internen Julyve-Services (aistudio-test, sidecar-test, Hermes-Agents)
signiert. Bewusst NICHT implementiert: CRL/OCSP, Intermediate-Kette,
RA-Workflows. Vertrauensanker ist die Root-CA im Container-Volume.

Konzept (v009 secure_by_design, Saeule 4 'Nie public'):
- Root-CA: RSA-2048, CN=Julyve Internal CA, 3650 Tage (10 Jahre),
  Dateien unter /app/data/ca/ (Volume):
      root_ca.crt   PEM (0644)           -> Trust-Store aller Clients
      root_ca.key   KEK-Envelope (0600)  -> Klartext-Key liegt NUR im
                       Prozessspeicher; Envelope nur mit dem KMS-Master-Key
                       oeffnbar (kms.encrypt_with_kek/decrypt_with_kek).
      ca.json       Meta (Version, Fingerprint, Rotation-Anker)
- Service-Zertifikate: 365 Tage, von der Root-CA signiert (cryptography
  x509), EKU serverAuth (Typ 'server') / clientAuth (Typ 'client').
  Keine CRL/OCSP Rotation der Leaf-Certs: abgelaufen (365 Tage) heisst
  einfach neu signiert (cert_manager.ensure_service).
- CA-Rotation alle 365 Tage (Background-Worker, Anker wie im KMS):
  neue Root-CA + ALLE Service-Zertifikate werden neu signiert. Kein
  CRL noetig — die alte Kette ist nach dem Trust-Store-Wechsel simpel
  nicht mehr gueltig.
- Die Self-Signed-Test-CA unter /app/data/mtls/ (Phase 2B-Dreckstart)
  wird abgeloest: der mTLS-Terminator bedient sich ab jetzt ueber
  cert_manager (/app/data/certs/), mit root_ca.crt als Trust-Store.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from . import audit_log
from . import kms as kms_mod
from .config import DATA_DIR

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Konstanten (Saeule 4, Lightweight Internal CA)
# ---------------------------------------------------------------------------
CA_DIR = DATA_DIR / "ca"
ROOT_CA_CERT_FILE = CA_DIR / "root_ca.crt"
ROOT_CA_KEY_FILE = CA_DIR / "root_ca.key"          # KEK-Envelope, 0600
CA_META_FILE = CA_DIR / "ca.json"                  # Rotation-/Version-Meta
ARCHIVE_DIR = CA_DIR / "archive"                   # rotierte CA-Versionen

CA_CN = "Julyve Internal CA"
CA_O = "Julyve AI Studio"
CA_DAYS = 3650                                     # Root-CA: 10 Jahre
LEAF_DAYS = 365                                    # Service-Zertifikate
ROTIERT_PERIODE = max(1, int(os.environ.get(
    "KI_CA_ROTATION_DAYS", "365")))                # CA-Rotation wie KMS (365)
ROTATION_INTERVAL_S = 3600                         # Worker-Pruefraster (1h)
RSA_KEY_BITS = 2048
SIGN_HASH = hashes.SHA256
ALGORITHM_LABEL = "RSA-2048-SHA256"
#: SAN-Zusatz fuer Server-Zertifikate (Terminator wird per localhost:8443
#: erreicht -> Hostname-Check von curl --cacert muss durchgehen).
SERVER_SAN_ZUSATZ = ("localhost", "127.0.0.1")


class CaFehler(RuntimeError):
    """CA-Fehler (Key-Datei fehlt, Envelope defekt, falscher service_type) - fail loud."""


_CA_LOCK = threading.RLock()   # RLock: init_ca() aus ensure_service() heraus


def _utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _schreibe_privat(pfad: Path, inhalt: str, modus: int = 0o600) -> None:
    """Key-/Cert-Datei schreiben; Rechte zutighten (POSIX, Windows no-op)."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt, encoding="ascii")
    try:
        os.chmod(pfad, modus)
    except OSError:  # pragma: no cover - Windows/FAT: chmod nicht supportet
        pass


def _lade_meta() -> dict:
    if not CA_META_FILE.is_file():
        return {"version": 1, "created_at": None, "rotated_at": None}
    try:
        meta = json.loads(CA_META_FILE.read_text(encoding="utf-8"))
        return meta if isinstance(meta, dict) else {"version": 1}
    except (OSError, json.JSONDecodeError):
        return {"version": 1}


def _zertifikat_fingerprint(zert: x509.Certificate) -> str:
    """SHA-256 ueber die DER-Bytes (Hex, ohne Doppelpunkt)."""
    import hashlib
    return hashlib.sha256(zert.public_bytes(
        serialization.Encoding.DER)).hexdigest()


def cert_meta_aus_pem(cert_pem) -> dict:
    """Zertifikat-Meta (CN, Issuer, Serial, Fingerprint, Gueltigkeit) aus PEM.

    Geteilt mit cert_manager (meta.json-Basis), damit Fingerprint- und
    Datums-Lesung fuer CA- und Leaf-Zertifikate identisch sind.
    """
    import hashlib
    roh = cert_pem.encode("ascii") if isinstance(cert_pem, str) else cert_pem
    cert = x509.load_pem_x509_certificate(roh)
    fingerprint = hashlib.sha256(
        cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    gueltig_bis = getattr(cert, "not_valid_after_utc", None)
    gueltig_ab = getattr(cert, "not_valid_before_utc", None)
    if gueltig_bis is None:
        gueltig_bis = cert.not_valid_after.replace(tzinfo=timezone.utc)
    if gueltig_ab is None:
        gueltig_ab = cert.not_valid_before.replace(tzinfo=timezone.utc)
    cn = ""
    for attribut in cert.subject:
        if attribut.oid == NameOID.COMMON_NAME:
            cn = attribut.value
    return {"subject_cn": cn,
            "subject": cert.subject.rfc4514_string(),
            "issuer": cert.issuer.rfc4514_string(),
            "serial": str(cert.serial_number),
            "fingerprint": fingerprint,
            "not_before": gueltig_ab.isoformat(),
            "not_after": gueltig_bis.isoformat()}


# ---------------------------------------------------------------------------
# CA-Erzeugung / Laden
# ---------------------------------------------------------------------------

def _erzeuge_ca(version: int) -> dict:
    """Neue Root-CA schreiben (Key KEK-verschluesselt, Cert PEM, Meta)."""
    jetzt = _utc()
    ca_key = rsa.generate_private_key(public_exponent=65537,
                                      key_size=RSA_KEY_BITS)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, CA_O),
        x509.NameAttribute(NameOID.COMMON_NAME, CA_CN),
    ])
    ca_cert = (x509.CertificateBuilder()
               .subject_name(subject)
               .issuer_name(issuer)
               .public_key(ca_key.public_key())
               .serial_number(x509.random_serial_number())
               .not_valid_before(jetzt - timedelta(minutes=5))
               .not_valid_after(jetzt + timedelta(days=CA_DAYS))
               .add_extension(
                   x509.BasicConstraints(ca=True, path_length=None),
                   critical=True)
               .add_extension(
                   x509.KeyUsage(digital_signature=True, content_commitment=False,
                                 key_encipherment=False, data_encipherment=False,
                                 key_agreement=False, key_cert_sign=True,
                                 crl_sign=True, encipher_only=False,
                                 decipher_only=False),
                   critical=True)
               .add_extension(
                   x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
                   critical=False)
               .sign(ca_key, SIGN_HASH()))

    pem_key = ca_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption())
    envelope = kms_mod.encrypt_with_kek(pem_key)
    cert_pem = ca_cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    fingerprint = _zertifikat_fingerprint(ca_cert)
    meta = {"version": version, "cn": CA_CN, "algorithm": ALGORITHM_LABEL,
            "created_at": _iso(jetzt), "rotated_at": None,
            "not_before": _iso(ca_cert.not_valid_before_utc),
            "not_after": _iso(ca_cert.not_valid_after_utc),
            "fingerprint": fingerprint}
    # Reihenfolge: Key (0600) + Cert ATOMAR (Temp+replace) — sonst rauft
    # ein paralleler Worker halbe Paares-Files (beobachtet im Multi-Worker-
    # Startup: root_ca.key <-> root_ca.crt passen nicht zusammen).
    schreibe_atomar(ROOT_CA_KEY_FILE, envelope, modus=0o600)
    schreibe_atomar(ROOT_CA_CERT_FILE, cert_pem, modus=0o644)
    CA_DIR.mkdir(parents=True, exist_ok=True)
    schreibe_atomar(CA_META_FILE, json.dumps(meta, indent=2),
                    encoding="utf-8")
    audit_log.log_event(
        "default", "system:internal-ca", "compliance.internal_ca_created",
        {"version": version, "cn": CA_CN, "fingerprint": fingerprint,
         "not_after": meta["not_after"], "algorithm": ALGORITHM_LABEL},
        severity="info")
    log.info("Internal CA: Root-CA v%d erzeugt (%s, SHA256=%s...)", version,
             ROOT_CA_CERT_FILE, fingerprint[:16])
    return {"created": True, "initialized": True, "version": version,
            "cn": CA_CN, "fingerprint": fingerprint,
            "not_after": meta["not_after"], "rotation_due": False}


def schreibe_atomar(zielpfad: Path, inhalt: str, encoding: str = "ascii",
                    modus: int = 0o644) -> None:
    """Datei via Temp+os.replace schreiben; Rechte danach zutighten."""
    zielpfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = zielpfad.with_name(f".{zielpfad.name}.tmp")
    tmp.write_text(inhalt, encoding=encoding)
    try:
        os.chmod(tmp, modus)
    except OSError:  # pragma: no cover - Windows/FAT: chmod nicht supportet
        pass
    os.replace(tmp, zielpfad)


def prozess_sperre(sperre_pfad: Path, warte_s: float = 30.0,
                   stale_s: float = 60.0):
    """Prozessuebergreifende Sperre (O_EXCL-Datei, stale wird gestohlen).

    Kontextmanager-Factory: Ruft man sie auf, erzeugt sie einen ready-
    to-`with`-Kontext, der die Sperre beim ersten Eintritt gewinnt und beim
    Verlassen freigibt. Bei Besetzt: poll-wait (max. warte_s), alte
    Sperren-Dateien (> stale_s) werden uebernommen.
    """
    import contextlib
    import time as time_mod

    @contextlib.contextmanager
    def sperre():
        deadline = time_mod.monotonic() + warte_s
        try:
            sperre_pfad.parent.mkdir(parents=True, exist_ok=True)
        except OSError:  # pragma: no cover - best-effort
            pass
        fd = None
        while time_mod.monotonic() < deadline:
            try:
                fd = os.open(str(sperre_pfad),
                             os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                try:
                    if time_mod.time() - os.path.getmtime(sperre_pfad) \
                            > stale_s:
                        os.remove(sperre_pfad)   # stale Sperre stehlen
                        continue
                except OSError:
                    continue
                time_mod.sleep(0.2)
        if fd is None:
            raise TimeoutError(f"Sperre nicht erhaeltlich: {sperre_pfad}")
        try:
            yield
        finally:
            try:
                os.close(fd)
                os.remove(sperre_pfad)
            except OSError:
                pass
    return sperre()


def _lade_ca_schluessel():
    """Root-CA-Key aus dem KEK-Envelope oeffnen (Klartext nur im Speicher)."""
    if not ROOT_CA_KEY_FILE.is_file():
        raise CaFehler(f"Root-CA-Key fehlt: {ROOT_CA_KEY_FILE}")
    envelope = ROOT_CA_KEY_FILE.read_text(encoding="ascii").strip()
    try:
        pem_bytes = kms_mod.decrypt_with_kek(envelope)
    except Exception as error:  # noqa: BLE001 - KMS-Fehler = CA unbrauchbar
        raise CaFehler(f"Root-CA-Key entschlusseln fehlgeschlagen: {error}"
                       ) from error
    try:
        return serialization.load_pem_private_key(pem_bytes, password=None)
    except Exception as error:  # noqa: BLE001
        raise CaFehler(f"Root-CA-Key-PEM unlesbar: {error}") from error


def _lade_ca_zertifikat() -> x509.Certificate:
    if not ROOT_CA_CERT_FILE.is_file():
        raise CaFehler(f"Root-CA-Cert fehlt: {ROOT_CA_CERT_FILE}")
    try:
        return x509.load_pem_x509_certificate(ROOT_CA_CERT_FILE.read_bytes())
    except Exception as error:  # noqa: BLE001
        raise CaFehler(f"Root-CA-Cert unlesbar: {error}") from error


def init_ca() -> dict:
    """Root-CA bereitstellen (idempotent); Volume-Zustand ist die Quelle.

    Erster Start: Key+Cert erzeugen und unter /app/data/ca/ ablegen (Key
    KEK-verschluesselt, 0600). Spaetere Starts: Zustand laden und auf
    Konsistenz pruefen (Key <-> Cert, Envelope oeffnbar) — bei Korruption
    Selbstheilung, aber prozessuebergreifend gesperrt + double-check,
    damit mehrere Workers nicht gegeneinander CAs wegrotieren.
    """
    with _CA_LOCK:
        try:
            zustand = _geladener_zustand()
            if zustand is not None:
                return zustand
        except CaFehler as error:
            log.warning("Internal CA: existierender Zustand unbrauchbar "
                        "(%s) - Root-CA neu erzeugen", error)
        # (Re-)Erzeugen gesperrt: parallel startende Workers laden nach der
        # Sperre den frischen Zustand des ersten Workers (double-check).
        with prozess_sperre(CA_DIR / ".init.lock", warte_s=60.0):
            try:
                zustand = _geladener_zustand()
                if zustand is not None:
                    return zustand
            except CaFehler as error:
                log.warning("Internal CA: Zustand nach Sperre weiterhin "
                            "unbrauchbar (%s) - erzeugen", error)
            version = int(_lade_meta().get("version", 1)) or 1
            return _erzeuge_ca(version)


def _geladener_zustand() -> dict | None:
    """Guelaetigen CA-Zustand laden; None wenn Dateien fehlen.

    Raises CaFehler bei vorhandenem, aber unbrauchbarem Zustand (Envelope
    defekt, Key <-> Cert divergiert) — init_ca heilt dann neu.
    """
    if not (ROOT_CA_CERT_FILE.is_file() and ROOT_CA_KEY_FILE.is_file()):
        return None
    meta = _lade_meta()
    ca_key = _lade_ca_schluessel()
    ca_cert = _lade_ca_zertifikat()
    if ca_key.public_key().public_numbers() != \
            ca_cert.public_key().public_numbers():
        raise CaFehler("root_ca.key <-> root_ca.crt passen nicht zusammen")
    version = int(meta.get("version", 1))
    return {"created": False, "initialized": True,
            "version": version,
            "cn": CA_CN,
            "fingerprint": _zertifikat_fingerprint(ca_cert),
            "not_after": _iso(ca_cert.not_valid_after_utc),
            "rotation_due": rotation_due()}


def get_ca_cert() -> str:
    """Root-CA-Zertifikat als PEM-Text (Trust-Store-Download, Public by Design)."""
    if not ROOT_CA_CERT_FILE.is_file():
        init_ca()
    return ROOT_CA_CERT_FILE.read_text(encoding="ascii")


def get_ca_cert_path() -> Path:
    """Dateipfad des Root-CA-Certs (fuer SSL-Trust-Store, ssl_kontext)."""
    if not ROOT_CA_CERT_FILE.is_file():
        init_ca()
    return ROOT_CA_CERT_FILE


# ---------------------------------------------------------------------------
# Signierung
# ---------------------------------------------------------------------------

def sign_cert(cn: str, ca_key, ca_cert, days: int = LEAF_DAYS,
              service_type: str = "client") -> tuple[str, str]:
    """Leaf-Zertifikat mit der Root-CA signieren; Returns (cert_pem, key_pem).

    Typ 'server': EKU serverAuth + SAN (DNS:<cn>, DNS:localhost, IP:127.0.0.1).
    Typ 'client': EKU clientAuth, ohne SAN.
    """
    cn = str(cn or "").strip()
    if not cn:
        raise CaFehler("CN erforderlich")
    if service_type not in ("server", "client"):
        raise CaFehler(f"service_type muss 'server' oder 'client' sein, "
                       f"nicht {service_type!r}")
    days = max(1, min(int(days), 3650))
    jetzt = _utc()
    leaf_key = rsa.generate_private_key(public_exponent=65537,
                                        key_size=RSA_KEY_BITS)
    subject = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, CA_O),
        x509.NameAttribute(NameOID.COMMON_NAME, cn),
    ])
    builder = (x509.CertificateBuilder()
               .subject_name(subject)
               .issuer_name(ca_cert.subject)
               .public_key(leaf_key.public_key())
               .serial_number(x509.random_serial_number())
               .not_valid_before(jetzt - timedelta(minutes=5))  # Clock-Skew
               .not_valid_after(jetzt + timedelta(days=days))
               .add_extension(x509.BasicConstraints(ca=False, path_length=None),
                              critical=True)
               .add_extension(
                   x509.KeyUsage(digital_signature=True,
                                 content_commitment=False,
                                 key_encipherment=(service_type == "server"),
                                 data_encipherment=False, key_agreement=False,
                                 key_cert_sign=False, crl_sign=False,
                                 encipher_only=False, decipher_only=False),
                   critical=True)
               .add_extension(
                   x509.ExtendedKeyUsage(
                       [ExtendedKeyUsageOID.SERVER_AUTH
                        if service_type == "server"
                        else ExtendedKeyUsageOID.CLIENT_AUTH]),
                   critical=False)
               .add_extension(
                   x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()),
                   critical=False)
               .add_extension(
                   x509.AuthorityKeyIdentifier.from_issuer_public_key(
                       ca_cert.public_key()),
                   critical=False))
    san_namen: list[x509.GeneralName] = [x509.DNSName(cn)]
    for zusatz in SERVER_SAN_ZUSATZ:
        try:
            san_namen.append(x509.IPAddress(ipaddress.ip_address(zusatz)))
        except ValueError:
            san_namen.append(x509.DNSName(zusatz))
    if service_type == "server":
        builder = builder.add_extension(
            x509.SubjectAlternativeName(san_namen), critical=False)
    cert = builder.sign(ca_key, SIGN_HASH())
    return (cert.public_bytes(serialization.Encoding.PEM).decode("ascii"),
            leaf_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()).decode("ascii"))


def _lade_ca() -> tuple:
    """CA-(key, cert) laden; bei fehlendem Zustand init_ca() nachziehen."""
    try:
        return _lade_ca_schluessel(), _lade_ca_zertifikat()
    except CaFehler:
        init_ca()
        return _lade_ca_schluessel(), _lade_ca_zertifikat()


def sign_service_cert(service_name: str, service_type: str,
                      days: int = LEAF_DAYS) -> tuple[str, str]:
    """Service-Zertifikat signieren (CN=<service_name>, O=Julyve AI Studio)."""
    ca_key, ca_cert = _lade_ca()
    return sign_cert(service_name, ca_key, ca_cert, days=days,
                     service_type=service_type)


def verify_cert(cert_pem, ca_cert=None) -> bool:
    """Zertifikat gegen die Root-CA verifizieren (Chainless-Check ohne CRL).

    Prueft: Issuer == CA-Subject, Gueltigkeitsfenster, RSA-Signatur.
    cert_pem/ca_cert: PEM-Text oder Bytes (ca_cert=None -> aktive Root-CA).
    """
    import hashlib
    try:
        roh = cert_pem.encode("ascii") if isinstance(cert_pem, str) else cert_pem
        cert = x509.load_pem_x509_certificate(roh)
        ca_roh = (ca_cert if ca_cert is not None else get_ca_cert())
        ca_roh = ca_roh.encode("ascii") if isinstance(ca_roh, str) else ca_roh
        ca = x509.load_pem_x509_certificate(ca_roh)
    except Exception as error:  # noqa: BLE001 - jede Korruption -> ungueltig
        log.warning("verify_cert: Ladefehler: %s", error)
        return False
    if cert.issuer != ca.subject:
        return False
    # Gueltigkeitsfenster (not_valid_after_utc seit cryptography 42; Fallback
    # fuer aeltere Versionen liest die naive Variante nach).
    gueltig_bis = getattr(cert, "not_valid_after_utc", None)
    gueltig_ab = getattr(cert, "not_valid_before_utc", None)
    if gueltig_bis is None:
        gueltig_bis = cert.not_valid_after.replace(tzinfo=timezone.utc)
    if gueltig_ab is None:
        gueltig_ab = cert.not_valid_before.replace(tzinfo=timezone.utc)
    jetzt = _utc()
    if not (gueltig_ab <= jetzt <= gueltig_bis):
        return False
    try:
        ca.public_key().verify(cert.signature, cert.tbs_certificate_bytes,
                               padding.PKCS1v15(), cert.signature_hash_algorithm)
    except Exception:  # noqa: BLE001 - InvalidSignature & Co -> ungueltig
        return False
    # Fingerprint nur fuer die Logzeile (kein PII, kein Secret).
    log.debug("verify_cert: OK (fingerprint=%s)", hashlib.sha256(
        cert.public_bytes(serialization.Encoding.DER)).hexdigest())
    return True


# ---------------------------------------------------------------------------
# Status + Rotation (365 Tage, Anker wie im KMS)
# ---------------------------------------------------------------------------

def _rotation_anker() -> datetime | None:
    """Anker der Rotation: rotated_at oder created_at aus ca.json."""
    meta = _lade_meta()
    roh = meta.get("rotated_at") or meta.get("created_at")
    if not roh:
        return None
    try:
        anker = datetime.fromisoformat(str(roh))
    except ValueError:
        return None
    if anker.tzinfo is None:
        anker = anker.replace(tzinfo=timezone.utc)
    return anker


def rotation_due() -> bool:
    """True wenn die Root-CA aelter als KI_CA_ROTATION_DAYS (Default 365)."""
    anker = _rotation_anker()
    if anker is None:
        return False  # noch nie erzeugt (init_ca-Neuland) -> Worker trifft es
    return (_utc() - anker) >= timedelta(days=ROTIERT_PERIODE)


def ca_status() -> dict:
    """Maschinenlesbarer CA-Status (fuer GET /api/compliance/ca-status)."""
    with _CA_LOCK:
        bereit = ROOT_CA_CERT_FILE.is_file() and ROOT_CA_KEY_FILE.is_file()
        if not bereit:
            return {"ca_initialized": False, "ca_cert_fingerprint": None,
                    "ca_dir": str(CA_DIR)}
        meta = _lade_meta()
        try:
            cert = _lade_ca_zertifikat()
            fingerprint = _zertifikat_fingerprint(cert)
            gueltig_bis = getattr(cert, "not_valid_after_utc", None) \
                or cert.not_valid_after.replace(tzinfo=timezone.utc)
            return {"ca_initialized": True,
                    "ca_cert_fingerprint": fingerprint,
                    "cn": CA_CN, "algorithm": ALGORITHM_LABEL,
                    "version": int(meta.get("version", 1)),
                    "not_before": _iso(getattr(cert, "not_valid_before_utc", None)
                                       or cert.not_valid_before.replace(
                                           tzinfo=timezone.utc)),
                    "not_after": _iso(gueltig_bis),
                    "rotation_days": ROTIERT_PERIODE,
                    "rotation_due": rotation_due(),
                    "ca_dir": str(CA_DIR),
                    "cert_file": str(ROOT_CA_CERT_FILE),
                    "note": ("Root-CA-Key ist KEK-verschluesselt im KMS "
                             "(0600); Rotation 365 Tage (Worker), kein "
                             "CRL/OCSP (Lightweight).")}
        except CaFehler as error:
            return {"ca_initialized": False, "ca_cert_fingerprint": None,
                    "ca_dir": str(CA_DIR), "error": str(error)}


def rotate_ca() -> dict:
    """Neue Root-CA erzeugen + alle Service-Zertifikate neu signieren.

    Ablauf: alte Version ins Archiv (archive/root_ca.v<N>.*), Key+Cert
    neu erzeugen (Version+1), anschliessend cert_manager jede registrierte
    Service-Verbindung neu austellen (gleiche service_type/port-Metadaten).
    Hinweis: der laufende mTLS-Terminator haelt seinen SSL-Kontext bis zum
    Prozess-Restart - die Rotation kommt beim naechsten Start voll an.
    """
    from . import cert_manager as cert_manager_mod  # lazy: kein Zirkelimport

    with _CA_LOCK:
        alt_version = int(_lade_meta().get("version", 1))
        alt_fingerprint = ca_status().get("ca_cert_fingerprint")
        # Alte CA-Version ins Archiv (kein Loeschen - Historie fuer Diagnose).
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        if ROOT_CA_CERT_FILE.is_file():
            shutil.copy2(ROOT_CA_CERT_FILE,
                         ARCHIVE_DIR / f"root_ca.v{alt_version}.crt")
        if ROOT_CA_KEY_FILE.is_file():
            shutil.copy2(ROOT_CA_KEY_FILE,
                         ARCHIVE_DIR / f"root_ca.v{alt_version}.key")
        information = _erzeuge_ca(alt_version + 1)
        # Meta: rotated_at nachtragen (Rotation-Anker, nicht created_at).
        meta = _lade_meta()
        meta["rotated_at"] = _iso(_utc())
        meta["previous_version"] = alt_version
        CA_META_FILE.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    re_issued = cert_manager_mod.neu_ausstellen_nach_rotation()
    audit_log.log_event(
        "default", "system:internal-ca", "compliance.internal_ca_rotated",
        {"old_version": alt_version,
         "old_fingerprint": alt_fingerprint,
         "new_version": information.get("version"),
         "new_fingerprint": information.get("fingerprint"),
         "reissued_services": re_issued.get("count", 0)},
        severity="info")
    log.info("Internal CA: Rotation v%d -> v%s (%d Service-Zerts neu "
             "signiert). Terminator-Neustart faellt erst beim Prozess-Restart.",
             alt_version, information.get("version"), re_issued.get("count", 0))
    return {**information, "old_version": alt_version,
            "previous_fingerprint": alt_fingerprint,
            "reissued_services": re_issued}


# ---------------------------------------------------------------------------
# 365-Tage-Rotations-Background-Worker (Analogie zum KMS-Rotations-Worker)
# ---------------------------------------------------------------------------

_ROTATION_WORKER: threading.Thread | None = None
_ROTATION_WORKER_LOCK = threading.Lock()


def _worker_loop(check_interval_s: int = ROTATION_INTERVAL_S) -> None:
    """Daemon-Loop: alle check_interval_s die CA-Rotation faellig pruefen."""
    while True:
        try:
            if ROOT_CA_CERT_FILE.is_file() and rotation_due():
                rotate_ca()
        except Exception as error:  # noqa: BLE001 - Worker darf nicht sterben
            log.error("Internal-CA-Rotations-Worker Fehler: %s", error)
        time.sleep(check_interval_s)


def ensure_rotation_worker() -> dict:
    """Worker starten (idempotent; aus dem app-startup aufgerufen)."""
    global _ROTATION_WORKER
    with _ROTATION_WORKER_LOCK:
        aktiv = _ROTATION_WORKER is not None and _ROTATION_WORKER.is_alive()
        if not aktiv:
            _ROTATION_WORKER = threading.Thread(
                target=_worker_loop, daemon=True,
                name="internal-ca-rotation-worker")
            _ROTATION_WORKER.start()
            aktiv = True
    return {"worker": "internal-ca-rotation-worker", "running": aktiv,
            "rotation_days": ROTIERT_PERIODE,
            "check_interval_s": ROTATION_INTERVAL_S}
