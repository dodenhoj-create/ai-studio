# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Service-Zertifikat-Verwaltung (Phase 2B: Lightweight Internal CA).

Verwaltung der CA-signierten Service-Zertifikate unter /app/data/certs/:

    <service_name>/
        cert.pem   von der Root-CA signiertes Zertifikat (0644)
        key.pem    Service-Private-Key (0600, Plaintext — der Root-CA-Key
                   ist KEK-verschluesselt; Leaf-Keys sind pro Service
                   isoliert und im Volume 0600 geschuetzt)
        meta.json  Service-, Verfall- und Fingerprint-Metadaten

Bekannte Services werden beim App-Start via auto_provision() automatisch
mit Zertifikaten versorgt (365 Tage) — der mTLS-Terminator bedient sich
dann aus diesem Verzeichnis statt aus der Self-Signed-Test-CA unter
/app/data/mtls/. Nach jeder Aus-/Neu-Ausstellung wird die mTLS-Fingerprint-
Allowlist (/app/data/mtls/allowed_fingerprints.json) mit den neuen
Client-Fingerprints nachgezogen.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import audit_log
from . import internal_ca
from .config import DATA_DIR

log = logging.getLogger(__name__)

CERTS_DIR = DATA_DIR / "certs"
SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
WARN_DAYS = 30                     # Status 'ablauf_bald'-Schwelle in Tagen

#: Hostet den mTLS-Terminator (8443) — dieses Zertifikat laedt der Listener.
TERMINATOR_SERVICE = "aistudio-test"

#: Beim Start automatisch zu versorgende interne Services (Konzept Saeule 4):
#: aistudio-test ist TLS-Server (Terminator), die Agenten/Sidecars sind
#: mTLS-Clients, die mit dem /_agent/self-Endpunkt sprechen.
KNOWN_SERVICES: tuple[dict, ...] = (
    {"service_name": "aistudio-test", "service_type": "server", "port": 8443},
    {"service_name": "sidecar-test", "service_type": "client", "port": None},
    {"service_name": "hermes_yvonne", "service_type": "client", "port": None},
    {"service_name": "hermes_harald", "service_type": "client", "port": None},
)

_LOCK = threading.RLock()          # Provisionierung gegen Konkurrenz sichern


def service_dir(service_name: str) -> Path:
    """Pfad eines Service-Zertifikat-Ordners (ohne Schreiben)."""
    if not SERVICE_NAME_RE.fullmatch(str(service_name or "")):
        raise ValueError(
            f"service_name muss [A-Za-z0-9_.-] sein (max. 64 Zeichen), "
            f"nicht {service_name!r}")
    return CERTS_DIR / str(service_name)


# ---------------------------------------------------------------------------
# Registrierung / Laden
# ---------------------------------------------------------------------------

def _cert_meta_aus_pem(cert_pem) -> dict:
    """>= Alias auf internal_ca.cert_meta_aus_pem (gemeinsame Logik)."""
    return internal_ca.cert_meta_aus_pem(cert_pem)


#: Prozessuebergreifende Regenerierungs-Sperre (Datei im Service-Ordner).
REGEN_LOCK_NAME = ".regen.lock"


def _schreibe_atomar(zielpfad: Path, inhalt: str, encoding: str = "ascii"
                     ) -> None:
    """Datei via Temp+os.replace schreiben (internal_ca-Hilfsfunktion)."""
    internal_ca.schreibe_atomar(zielpfad, inhalt, encoding=encoding,
                                modus=0o644)


def _key_passt_zu_cert(cert_pem: str, key_pem: str) -> bool:
    """Key <-> Zertifikat konsistent (Multi-Worker-Race beim Write-Schutz)."""
    try:
        from cryptography import x509 as _x509
        from cryptography.hazmat.primitives import serialization
        schluessel = serialization.load_pem_private_key(
            key_pem.encode("ascii"), password=None)
        zert = _x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
        return (schluessel.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo)
            == zert.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo))
    except Exception:  # noqa: BLE001 - unlesbar = unbrauchbar
        return False


def _regen_sperre(ordner: Path):
    """Prozessuebergreifende Sperre fuer Service-Regenerationen."""
    return internal_ca.prozess_sperre(ordner / REGEN_LOCK_NAME,
                                      warte_s=20.0)


def register_service(service_name: str, port, cert_pem: str, key_pem: str,
                     service_type: str | None = None) -> dict:
    """Service-Zertifikat unter /app/data/certs/<service_name>/ ablegen.

    Schreibt cert.pem (0644), key.pem (0600) und meta.json — cert/key
    ATOMAR (Temp+replace), sonst rauft bei parallelen Workers ein Lese-
    Prozess halbwertige Paares-Files auf (beobachtet: key_cert_match=False).
    Rueckgabe: die Meta-Map (service_name, service_type, port, fingerprint,
    not_after...).
    """
    ordner = service_dir(service_name)  # validiert den Namen gleichzeitig
    with _LOCK:
        ordner.mkdir(parents=True, exist_ok=True)
        basis_meta = internal_ca.cert_meta_aus_pem(cert_pem)
        meta = {
            "service_name": str(service_name),
            "service_type": service_type or "client",
            "port": int(port) if port else None,
            "registered_at": datetime.now(timezone.utc).isoformat(),
        }
        meta.update(basis_meta)
        _schreibe_atomar(ordner / "cert.pem", cert_pem)
        try:
            os.chmod(ordner / "cert.pem", 0o644)
        except OSError:  # pragma: no cover - Windows: chmod no-op
            pass
        _schreibe_atomar(ordner / "key.pem", key_pem)
        try:
            os.chmod(ordner / "key.pem", 0o600)
        except OSError:  # pragma: no cover
            pass
        _schreibe_atomar(ordner / "meta.json", json.dumps(meta, indent=2),
                         encoding="utf-8")
    log.info("cert_manager: Service '%s' registriert (%s, "
             "SHA256=%s...)", service_name, meta.get("service_type"),
             meta.get("fingerprint", "")[:16])
    return meta


def get_service_cert(service_name: str) -> dict | None:
    """Service-Zertifikat laden: {cert_pem, key_pem, meta} oder None.

    None auch bei INKONSiSTEM Paar (cert.pem/key.pem aus verschiedenen
    Generationen, Multi-Worker-Race) — ensure_service regeneriert dann.
    """
    ordner = service_dir(service_name)
    cert_pfad = ordner / "cert.pem"
    key_pfad = ordner / "key.pem"
    if not cert_pfad.is_file() or not key_pfad.is_file():
        return None
    cert_pem = cert_pfad.read_text(encoding="ascii")
    key_pem = key_pfad.read_text(encoding="ascii")
    if not _key_passt_zu_cert(cert_pem, key_pem):
        log.warning("cert_manager: '%s' cert.pem/key.pem inkonsistent "
                    "(Race?) - Zertifikat als fehlend behandelt",
                    service_name)
        return None
    meta_file = ordner / "meta.json"
    meta = {}
    if meta_file.is_file():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
    meta = {**meta, "service_name": str(service_name)}
    if not meta.get("fingerprint"):
        meta.update(_cert_meta_aus_pem(cert_pem))
    return {"cert_pem": cert_pem, "key_pem": key_pem, "meta": meta}


# ---------------------------------------------------------------------------
# Ausstellung / Provisionierung
# ---------------------------------------------------------------------------

def generate_service_cert(service_name: str, service_type: str,
                          port=None, days: int = internal_ca.LEAF_DAYS
                          ) -> dict:
    """Neues Service-Zertifikat ausstellen und registrieren (via internal_ca).

    Rueckgabe: die Meta-Map (mit fingerprint, not_after, ca_fingerprint).
    """
    if service_type not in ("server", "client"):
        raise ValueError(
            f"service_type muss 'server' oder 'client' sein, "
            f"nicht {service_type!r}")
    with _LOCK:
        internal_ca.init_ca()   # idempotent — CA bleibt gleich bei vorhandenem Zustand
        ca_status = internal_ca.ca_status()
        cert_pem, key_pem = internal_ca.sign_service_cert(
            service_name, service_type, days=days)
        meta = register_service(service_name, port, cert_pem, key_pem,
                                service_type=service_type)
        meta["ca_fingerprint"] = ca_status.get("ca_cert_fingerprint")
        meta_pfad = service_dir(service_name) / "meta.json"
        meta_pfad.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        sync_allowlist()
        audit_log.log_event(
            "default", "system:internal-ca", "compliance.ca_service_provisioned",
            {"service_name": str(service_name), "service_type": service_type,
             "fingerprint": meta.get("fingerprint"),
             "not_after": meta.get("not_after")},
            severity="info")
    log.info("cert_manager: Service-Zertifikat fuer '%s' ausgestellt "
             "(%s, %d Tage)", service_name, service_type, days)
    return meta


def ensure_service(service_name: str, service_type: str, port=None
                   ) -> tuple[dict, bool]:
    """Service-Zertifikat sicherstellen (regenerieren wenn fehlt/ungueltig).

    Regeneriert bei: fehlendem Cert, inkonsistentem Cert/Key-Paar (Multi-
    Worker-Race), abweichendem service_type, Ablauf in <= WARN_DAYS Tagen
    oder abweichender CA-Fingerprint (nach CA-Rotation). Die Regeneration
    ist prozessuebergreifend gesperrt (O_EXCL-Datei; wartende Prozesse
    laden die frisch bereitgestellten Dateien via double-check).
    Rueckgabe: (meta, neu_ausgestellt).
    """
    with _LOCK:
        ordner = service_dir(service_name)
        bedarf = {"reason": None}

        def _braucht_neu() -> bool:
            bestand = get_service_cert(service_name)
            if bestand is None:
                bedarf["reason"] = "fehlt_oder_inkonsistent"
                return True
            meta = bestand["meta"]
            ca_fp = internal_ca.ca_status().get("ca_cert_fingerprint")
            if meta.get("service_type") != service_type:
                bedarf["reason"] = "service_type"
                return True
            if (meta.get("ca_fingerprint") or "") != (ca_fp or ""):
                # CA-Rotation: altes Leaf haengt an einer anderen Root-CA.
                bedarf["reason"] = "ca_rotiert"
                return True
            ablauf = meta.get("not_after")
            try:
                ablauf_dt = datetime.fromisoformat(str(ablauf))
                if ablauf_dt.tzinfo is None:
                    ablauf_dt = ablauf_dt.replace(tzinfo=timezone.utc)
                rest = (ablauf_dt - datetime.now(timezone.utc)).days
                if rest <= WARN_DAYS:
                    bedarf["reason"] = f"ablauf_in_{rest}T"
                    return True
            except ValueError:
                bedarf["reason"] = "meta_kaputt"
                return True
            return False

        if not _braucht_neu():
            return get_service_cert(service_name)["meta"], False
        # Prozessuebergreifend gesperrt regenerieren; ein anderer Worker
        # koennte die Regeneration bereits gerichtet haben (double-check
        # NACH Sperre; Timeout der Sperre regeneriert notfalls selbst).
        try:
            sperre = _regen_sperre(ordner)
        except Exception:  # noqa: BLE001 - kein Lock-File? Ohne Sperre regen.
            log.warning("cert_manager: Regen-Sperre fuer '%s' nicht "
                        "moeglich - regeneriere ungesperrt", service_name)
            meta = generate_service_cert(service_name, service_type, port=port)
            return meta, True
        with sperre:
            if not _braucht_neu():
                return get_service_cert(service_name)["meta"], False
            log.info("cert_manager: Regeneration fuer '%s' (%s)",
                     service_name, bedarf["reason"])
            meta = generate_service_cert(service_name, service_type, port=port)
            return meta, True


def auto_provision() -> dict:
    """Alle bekannten Services automatisch provisionieren (App-Start).

    Idempotent: vorhandene, gueltige Zertifikate bleiben unangetastet;
    fehlende/ablaufende/CA-verwaeste werden neu ausgestellt. Rueckgabe:
    {'ensured': N, 'regenerated': M, 'services': [...], 'ca_fingerprint': ..}
    """
    with _LOCK:
        information = internal_ca.init_ca()
        ensured: list[str] = []
        regenerated: list[str] = []
        for known in KNOWN_SERVICES:
            try:
                meta, neu = ensure_service(
                    known["service_name"], known["service_type"],
                    port=known.get("port"))
            except (ValueError, internal_ca.CaFehler) as error:
                # Ein Service-Ausfall darf die anderen nicht stoppen.
                log.error("cert_manager: Provisionierung von '%s' "
                          "fehlgeschlagen: %s", 
                          known["service_name"], error)
                continue
            ensured.append(known["service_name"])
            if neu:
                regenerated.append(known["service_name"])
        sync_allowlist()
        ergebnis = {"ensured": len(ensured), "regenerated": len(regenerated),
                    "regenerated_services": regenerated,
                    "services": ensured, "ca_fingerprint":
                    information.get("fingerprint")}
        log.info("cert_manager: auto_provision — %d Services sichergestellt "
                 "(%d neu ausgestellt)%s", len(ensured), len(regenerated),
                 "" if ensured else " (keine)")
        return ergebnis


# ---------------------------------------------------------------------------
# Auflistung / Status
# ---------------------------------------------------------------------------

def list_services() -> list[dict]:
    """Alle registrierten Services mit Status (gueltig/ablauf_bald/abgelaufen)."""
    ergebnisse: list[dict] = []
    if not CERTS_DIR.is_dir():
        return ergebnisse
    jetzt = datetime.now(timezone.utc)
    for ordner in sorted(p for p in CERTS_DIR.iterdir() if p.is_dir()):
        meta_pfad = ordner / "meta.json"
        cert_pfad = ordner / "cert.pem"
        if not meta_pfad.is_file() or not cert_pfad.is_file():
            continue
        try:
            zeile = json.loads(meta_pfad.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        not_after = zeile.get("not_after") or ""
        rest_tage = None
        status = "unbekannt"
        try:
            ablauf = datetime.fromisoformat(not_after)
            if ablauf.tzinfo is None:
                ablauf = ablauf.replace(tzinfo=timezone.utc)
            rest_tage = (ablauf - jetzt).days
            status = ("gueltig" if rest_tage > WARN_DAYS
                      else "ablauf_bald" if rest_tage > 0 else "abgelaufen")
        except ValueError:
            pass
        ergebnisse.append({
            "service_name": ordner.name,
            "service_type": zeile.get("service_type"),
            "port": zeile.get("port"),
            "fingerprint": zeile.get("fingerprint"),
            "ca_fingerprint": zeile.get("ca_fingerprint"),
            "not_after": not_after,
            "days_remaining": rest_tage,
            "status": status,
        })
    return ergebnisse


# ---------------------------------------------------------------------------
# mTLS-Integration (Terminator-Zertifikat + Fingerprints-Allowlist)
# ---------------------------------------------------------------------------

def terminator_zertifikat() -> dict | None:
    """Listener-Zertifikat fuer den mTLS-Terminator sichstellen.

    Rueckgabe: {'cert': Pfad cert.pem, 'key': Pfad key.pem,
                'ca': Pfad root_ca.crt} — oder None, falls die CA
    nicht bereit ist (dann Legacy-Self-Signed-Fallback im Terminator).
    """
    with _LOCK:
        try:
            internal_ca.init_ca()
            bestand = get_service_cert(TERMINATOR_SERVICE)
            if bestand is None or bestand["meta"].get("service_type") != "server":
                generate_service_cert(TERMINATOR_SERVICE, "server",
                                      port=8443)
                bestand = get_service_cert(TERMINATOR_SERVICE)
            ca_pfad = internal_ca.get_ca_cert_path()
        except (ValueError, internal_ca.CaFehler) as error:
            log.warning("cert_manager: Terminator-Zertifikat nicht "
                        "verfuegbar: %s", error)
            return None
        if bestand is None:
            return None
        return {"cert": str(service_dir(TERMINATOR_SERVICE) / "cert.pem"),
                "key": str(service_dir(TERMINATOR_SERVICE) / "key.pem"),
                "ca": str(ca_pfad)}


def sync_allowlist() -> dict:
    """mTLS-Client-Fingerprints aller Services in die Allowlist mergen.

    Die /app/data/mtls/allowed_fingerprints.json bleibt die Quelle fuer
    agent_self (Saeule 4); hier werden die CA-signierten Service-Client-
    Fingerprints nachgezogen, ohne Legacy-Eintraege zu zerstoeren.
    """
    from . import mtls_terminator  # lazy gegen Zirkelimport
    with _LOCK:
        datei = Path(mtls_terminator.mtls_dir()) / "allowed_fingerprints.json"
        vorhanden: set[str] = set()
        if datei.is_file():
            try:
                roh = json.loads(datei.read_text(encoding="utf-8"))
                eintraege = roh.get("sha256") if isinstance(roh, dict) else roh
                vorhanden = {str(v).strip().lower()
                             for v in (eintraege or []) if str(v).strip()}
            except (OSError, json.JSONDecodeError):
                vorhanden = set()
        for mit_meta in list_services():
            if mit_meta.get("fingerprint"):
                vorhanden.add(str(mit_meta["fingerprint"]).lower())
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(json.dumps({"sha256": sorted(vorhanden)}, indent=1),
                         encoding="ascii")
        return {"allowed": sorted(vorhanden), "file": str(datei)}


# ---------------------------------------------------------------------------
# CA-Rotation Follow-up (von internal_ca.rotate_ca() aufgerufen)
# ---------------------------------------------------------------------------

def neu_ausstellen_nach_rotation() -> dict:
    """Alle registrierten Services nach einer CA-Rotation neu signieren."""
    with _LOCK:
        neu = []
        for zeile in list_services():
            service = zeile["service_name"]
            try:
                generate_service_cert(
                    service, zeile.get("service_type") or "client",
                    port=zeile.get("port"))
                neu.append(service)
            except (ValueError, internal_ca.CaFehler) as error:
                log.error("cert_manager: Neu-Ausstellung von '%s' nach "
                          "CA-Rotation fehlgeschlagen: %s", service, error)
        return {"count": len(neu), "services": neu}
