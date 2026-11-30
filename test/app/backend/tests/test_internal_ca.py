# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Unit-Tests: Lightweight Internal CA + cert_manager (Phase 2B, Saeule 4).

Hermetisch: alle CA-/Cert-Pfade werden per Fixture auf tmp_path verdrahtet
(internal_ca/cert_manager binden die Pfade beim Modul-Import — der Test
monkeypatcht die Modulkonstanten statt der Environment). Der KMS-KEK bleibt
wo er ist (nur Lese-Zugriff fuer encrypt_with_kek/decrypt_with_kek).
"""
import json
import os
import sys
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend import internal_ca as ca_mod  # noqa: E402
from backend import cert_manager as cm_mod  # noqa: E402
from backend import mtls_terminator  # noqa: E402

import pytest  # noqa: E402
from cryptography import x509  # noqa: E402

BEKANNT = {known["service_name"] for known in cm_mod.KNOWN_SERVICES}


@pytest.fixture()
def ca_dirs(tmp_path, monkeypatch):
    """CA-/Cert-/Allowlist-Pfade isoliert aufs tmp-Volume umbiegen."""
    ca_verz = tmp_path / "ca"
    certs_verz = tmp_path / "certs"
    mtls_verz = tmp_path / "mtls"
    monkeypatch.setattr(ca_mod, "CA_DIR", ca_verz)
    monkeypatch.setattr(ca_mod, "ROOT_CA_CERT_FILE", ca_verz / "root_ca.crt")
    monkeypatch.setattr(ca_mod, "ROOT_CA_KEY_FILE", ca_verz / "root_ca.key")
    monkeypatch.setattr(ca_mod, "CA_META_FILE", ca_verz / "ca.json")
    monkeypatch.setattr(ca_mod, "ARCHIVE_DIR", ca_verz / "archive")
    monkeypatch.setattr(cm_mod, "CERTS_DIR", certs_verz)
    from backend import audit_log
    monkeypatch.setattr(audit_log, "_AUDIT_DIR", str(tmp_path / "audit"))
    monkeypatch.setenv("KI_MTLS_DIR", str(mtls_verz))
    return ca_verz, certs_verz


# ---------------------------------------------------------------------------
# init_ca
# ---------------------------------------------------------------------------

def test_init_ca_erzeugt_files_und_ist_idempotent(ca_dirs):
    ca_verz, _ = ca_dirs
    erster = ca_mod.init_ca()
    assert erster["created"] is True
    assert erster["initialized"] is True
    assert (ca_verz / "root_ca.crt").is_file()
    assert (ca_verz / "root_ca.key").is_file()
    assert (ca_verz / "ca.json").is_file()
    # Key liegt als KEK-Envelope vor — KEIN Klartext-PEM im Volume.
    key_text = (ca_verz / "root_ca.key").read_text(encoding="ascii")
    assert "PRIVATE KEY" not in key_text
    assert key_text.startswith("v1:")
    pem = ca_mod.get_ca_cert()
    assert pem.startswith("-----BEGIN CERTIFICATE")
    cert = x509.load_pem_x509_certificate(pem.encode("ascii"))
    cn = [a.value for a in cert.subject if a.oid == _CN_OID()]
    assert cn == [ca_mod.CA_CN]
    assert cert.not_valid_after_utc - cert.not_valid_before_utc \
        >= timedelta(days=ca_mod.CA_DAYS // 2) - timedelta(minutes=10)
    # Idempotenz: zweiter Start erzeugt NICHTS neues.
    zweiter = ca_mod.init_ca()
    assert zweiter["created"] is False and zweiter["initialized"] is True
    assert zweiter["fingerprint"] == erster["fingerprint"]


def _CN_OID():
    from cryptography.x509.oid import NameOID
    return NameOID.COMMON_NAME


def test_ca_status_offenlegung(ca_dirs):
    ca_mod.init_ca()
    ca_mod.sign_service_cert("aistudio-test", "server")
    status = ca_mod.ca_status()
    assert status["ca_initialized"] is True
    assert len(status["ca_cert_fingerprint"]) == 64
    assert status["rotation_due"] is False


# ---------------------------------------------------------------------------
# sign_cert / sign_service_cert / verify_cert
# ---------------------------------------------------------------------------

def test_sign_service_cert_client_ca_signed_und_eku(ca_dirs):
    ca_mod.init_ca()
    cert_pem, key_pem = ca_mod.sign_service_cert("sidecar-test", "client")
    cert = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
    eku = [ext.value for ext in cert.extensions
           if isinstance(ext.value, x509.ExtendedKeyUsage)][0]
    from cryptography.x509.oid import ExtendedKeyUsageOID as EKU
    assert EKU.CLIENT_AUTH in eku
    assert EKU.SERVER_AUTH not in eku
    assert ca_mod.verify_cert(cert_pem) is True
    # Falsche Typen fail loud
    with pytest.raises(ca_mod.CaFehler):
        ca_mod.sign_service_cert("x", "wurst")


def test_sign_cert_server_hat_SAN(ca_dirs):
    ca_mod.init_ca()
    cert_pem, _ = ca_mod.sign_service_cert("aistudio-test", "server")
    cert = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
    san = [e.value for e in cert.extensions
           if isinstance(e.value, x509.SubjectAlternativeName)][0]
    dns = san.get_values_for_type(x509.DNSName)
    import ipaddress
    ips = san.get_values_for_type(x509.IPAddress)
    assert "aistudio-test" in dns and "localhost" in dns
    assert ipaddress.IPv4Address("127.0.0.1") in ips


def test_verify_cert_negativ(ca_dirs):
    ca_mod.init_ca()
    cert_pem, _ = ca_mod.sign_service_cert("svc", "client")
    assert ca_mod.verify_cert(cert_pem) is True
    # Kaputter PEM -> False, kein Raise
    assert ca_mod.verify_cert(cert_pem.replace("BEGIN", "BEGINX")) is False
    # Rotation -> neues Leaf an neuer CA gueltig, altes Leaf an Default-CA
    # (jetzt v2) ungueltig; gegen die ARCHIVIERTE alte CA bleibt es gueltig.
    ca_mod.rotate_ca()
    assert ca_mod.verify_cert(cert_pem) is False  # altes Leaf an neuer CA
    alt_cert = (ca_mod.ARCHIVE_DIR / "root_ca.v1.crt").read_text(encoding="ascii")
    assert ca_mod.verify_cert(cert_pem, alt_cert) is True


# ---------------------------------------------------------------------------
# cert_manager: register/load/list/provision
# ---------------------------------------------------------------------------

def test_register_service_erlaubt_nur_saubere_namen(ca_dirs):
    for schlecht in ("../etc", "a/b", "", "x" * 65, "with space"):
        with pytest.raises(ValueError):
            cm_mod.service_dir(schlecht)


def test_generate_get_list_service_cert(ca_dirs):
    ca_mod.init_ca()
    meta = cm_mod.generate_service_cert("beispiel-svc", "client", port=4711)
    assert meta["service_type"] == "client" and meta["port"] == 4711
    geladen = cm_mod.get_service_cert("beispiel-svc")
    assert geladen["cert_pem"].startswith("-----BEGIN CERTIFICATE")
    assert geladen["key_pem"].startswith("-----BEGIN PRIVATE KEY")
    # Status-Erfassung
    zeilen = {z["service_name"]: z for z in cm_mod.list_services()}
    assert zeilen["beispiel-svc"]["status"] == "gueltig"
    assert zeilen["beispiel-svc"]["not_after"] == meta["not_after"]
    assert cm_mod.get_service_cert("gib-es-nicht") is None


def test_auto_provision_provisioniert_alle_bekannten(ca_dirs):
    ergebnis = cm_mod.auto_provision()
    assert ergebnis["ensured"] == len(BEKANNT)
    assert set(ergebnis["services"]) == BEKANNT
    zeilen = {z["service_name"]: z for z in cm_mod.list_services()}
    assert zeilen["aistudio-test"]["service_type"] == "server"
    assert zeilen["hermes_yvonne"]["service_type"] == "client"
    # Service-Dirs tragen cert+key+meta.json
    for service in BEKANNT:
        ordner = cm_mod.service_dir(service)
        assert (ordner / "cert.pem").is_file()
        assert (ordner / "key.pem").is_file()
        assert (ordner / "meta.json").is_file()
    # Idempotent: zweiter Lauf regeneriert nichts.
    ergebnis_2 = cm_mod.auto_provision()
    assert ergebnis_2["regenerated"] == 0
    assert ergebnis_2["regenerated_services"] == []
    assert ergebnis_2["ensured"] == len(BEKANNT)


def test_sync_allowlist_merkt_fingerprints(ca_dirs):
    _, _ = ca_dirs
    cm_mod.auto_provision()
    from pathlib import Path
    datei = Path(mtls_terminator.mtls_dir()) / "allowed_fingerprints.json"
    roh = json.loads(datei.read_text(encoding="utf-8"))
    fps = roh["sha256"]
    zeilen = {z["service_name"]: z for z in cm_mod.list_services()}
    for service in ("hermes_yvonne", "sidecar-test", "hermes_harald"):
        assert zeilen[service]["fingerprint"] in fps
    # Sync ist idempotent (kein Doppel-Eintrag, kein Zerstoeren des Bestands).
    cm_mod.sync_allowlist()
    assert json.loads(datei.read_text(encoding="utf-8"))["sha256"] == fps


# ---------------------------------------------------------------------------
# Rotation + Terminator-Integration
# ---------------------------------------------------------------------------

def test_rotate_ca_neu_signiert_alle_leaves(ca_dirs):
    erster = ca_mod.init_ca()
    cm_mod.auto_provision()
    rotation = ca_mod.rotate_ca()
    assert rotation["version"] == erster["version"] + 1
    assert rotation["fingerprint"] != erster["fingerprint"]
    assert rotation["reissued_services"]["count"] >= len(BEKANNT)
    for zeile in cm_mod.list_services():
        assert zeile["ca_fingerprint"] == rotation["fingerprint"], zeile
        geladen = cm_mod.get_service_cert(zeile["service_name"])
        assert ca_mod.verify_cert(geladen["cert_pem"]) is True
    # Alte Version archiviert
    assert (ca_mod.ARCHIVE_DIR / f"root_ca.v{erster['version']}.crt").is_file()


def test_terminator_zertifikat_liefert_paths_und_legacy_fallback(ca_dirs):
    _, _ = ca_dirs
    paare = cm_mod.terminator_zertifikat()
    assert paare and os.path.exists(paare["cert"]) and os.path.exists(
        paare["key"]) and os.path.exists(paare["ca"])
    # mtls_terminator-Resolution: CA-signiert ohne explizites dir.
    zert, schl, ca_datei = mtls_terminator.listener_zertifikate()
    assert zert == paare["cert"] and ca_datei == paare["ca"]
    # Legacy-Pfad bei explizitem dir (CLI-Sicht); Legacy-Zert-Dateien via
    # zertifikate_erzeugen (echte openssl-Dateien, damit der Kontext laedt).
    legacy = mtls_terminator.mtls_dir()
    mtls_terminator.zertifikate_erzeugen(legacy)
    zert_l, _, ca_l = mtls_terminator.listener_zertifikate(legacy)
    assert zert_l.endswith("server.crt") and ca_l.endswith("ca.crt")
    # SSL-Kontext baut sich mit den Pfaden (legacy + CA-signiert).
    from backend import mtls_terminator as mt
    ctx_legacy = mt.ssl_kontext_pfad(
        *(mt.listener_zertifikate(legacy)))
    ctx_neu = mt.ssl_kontext_pfad(*(mt.listener_zertifikate()))
    assert ctx_legacy is not None and ctx_neu is not None


def test_ca_fehler_fail_loud_ohne_ca(ca_dirs, tmp_path, monkeypatch):
    # CA-Dateien kaputt (Cert ohne Key) -> init_ca regeneriert selbstheilend.
    ca_mod.init_ca()
    (ca_mod.ROOT_CA_CERT_FILE).unlink()
    zustand = ca_mod.init_ca()
    assert zustand["initialized"] is True
    assert ca_mod.verify_cert(ca_mod.sign_service_cert("x", "client")[0]) is True


def test_ca_kek_konsistenz_pruefung_selfheal(ca_dirs):
    ca_mod.init_ca()
    ca_mod.sign_service_cert("svc-z", "client")
    # Cert/Key-Paar verfremden (Konsistenz-Check muss neu erzeugen).
    ca_mod.init_ca()  # bleibt konsistent -> kein Reset
    # Key-Envelope verfaelschen -> beim naechsten init_ca Selbstheilung
    (ca_mod.ROOT_CA_KEY_FILE).write_text("v1:AAAA", encoding="ascii")
    zustand = ca_mod.init_ca()
    assert zustand["initialized"] is True
    # Neu ausgestelltes Zertifikat ist wieder gegen die (neue) CA gueltig.
    cert_pem, _ = ca_mod.sign_service_cert("svc-z2", "client")
    assert ca_mod.verify_cert(cert_pem) is True


def test_get_service_cert_mismatch_pair_gilt_als_fehlend(ca_dirs):
    """Multi-Worker-Race-Heilung: inkonsistentes cert/key-Paar -> None, und
    ensure_service regeneriert statt das Paar zu benutzen."""
    cm_mod.generate_service_cert("race-svc", "client")
    ordner = cm_mod.service_dir("race-svc")
    # Key aus einem ANDEREN Service einsetzen (Mischgeneration).
    cm_mod.generate_service_cert("race-alt", "client")
    (ordner / "key.pem").write_text(
        cm_mod.get_service_cert("race-alt")["key_pem"], encoding="ascii")
    assert cm_mod.get_service_cert("race-svc") is None
    # ensure_service heilt das Paar (Regeneration) und macht es verifizierbar.
    meta, neu = cm_mod.ensure_service("race-svc", "client")
    assert neu is True
    geladen = cm_mod.get_service_cert("race-svc")
    assert geladen is not None
    assert cm_mod._key_passt_zu_cert(geladen["cert_pem"],
                                     geladen["key_pem"]) is True
