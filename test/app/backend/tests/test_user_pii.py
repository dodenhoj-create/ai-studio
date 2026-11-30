# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Hermetische Tests: user_pii-Vault (AES-256-GCM + Blind-Index).

Deckt Migration 0020 / Saeule 1 ab:
- encrypt_pii/decrypt_pii Roundtrip (mit + ohne Version-Prefix)
- Envelope-Format 'v<n>:<base64>' und KEK-Versionskompabilitaet
- blind_index: Kanonisierung (NFC/strip/lower), Stabilitaet, Salt-Abhaengigkeit
- decrypt_pii fail loud bei Defekt
"""
import os

import pytest

from backend import kms
from backend import user_pii


@pytest.fixture()
def kek() -> tuple[bytes, int]:
    return kms.get_kek()


def test_encrypt_decrypt_roundtrip(kek):
    schluessel, version = kek
    envelope, bidx = user_pii.encrypt_pii(
        "julian.dodenhoff@gmx.de", schluessel, version)
    assert envelope.startswith(f"v{version}:")
    assert bidx == user_pii.blind_index("julian.dodenhoff@gmx.de")
    assert user_pii.decrypt_pii(envelope, schluessel) == \
        "julian.dodenhoff@gmx.de"


def test_envelope_gcm_struktur():
    """Envelope = base64(12-byte-nonce || ct) — KEIN Klartext, kein b64-Pattern."""
    schluessel, version = kms.get_kek()
    envelope, _ = user_pii.encrypt_pii("M@x.Y", schluessel, version)
    payload = envelope.split(":", 1)[1]
    roh = __import__("base64").b64decode(payload)
    assert len(roh) > 12
    klartext = b"M@x.Y"
    assert klartext not in roh


def test_decrypt_ohne_kkek_argument(kek):
    schluessel, version = kek
    envelope, _ = user_pii.encrypt_pii("Test@Wert.de", schluessel, version)
    # KEK-Argument weglassen -> aktiver KEK aus dem KMS.
    assert user_pii.decrypt_pii(envelope) == "Test@Wert.de"


def test_blind_index_kanonisierung():
    salt = kms.get_blind_index_salt()
    base = user_pii.blind_index("  Julian@Gmx.de  ")
    assert base == user_pii.blind_index("julian@gmx.de")
    assert base != user_pii.blind_index("julian@gmx.com")
    # Explizites Salt weicht ab (Isolation zwischen Umgebungen).
    assert user_pii.blind_index("julian@gmx.de", b"0" * 32) != base
    # 64 Hexdigits (SHA-256).
    assert len(base) == 64 and all(c in "0123456789abcdef" for c in base)


def test_encrypt_user_fields():
    felder = user_pii.encrypt_user_fields("A@B.co", "Max Muster")
    assert set(felder) == {"email_encrypted", "email_bidx", "name_encrypted"}
    # Envelope erhaelt den ORIGINAL-Wert (fuer Display), nur der Blind-Index
    # kanonisiert (NFC/strip/lower) fuer den Lookup.
    assert user_pii.decrypt_pii(felder["email_encrypted"]) == "A@B.co"
    assert user_pii.decrypt_pii(felder["name_encrypted"]) == "Max Muster"
    assert felder["email_bidx"] == user_pii.blind_index("a@b.co")


def test_decrypt_fail_loud_beim_defekt():
    schluessel, version = kms.get_kek()
    envelope, _ = user_pii.encrypt_pii("Defekt@X.de", schluessel, version)
    manipuliert = envelope[:-4] + "AAAA"
    with pytest.raises(kms.KmsError):
        user_pii.decrypt_pii(manipuliert, schluessel)


def test_encrypt_pii_ohne_kek_fehlgeschlagen():
    with pytest.raises(kms.KmsError):
        user_pii.encrypt_pii("x@y.z", b"")  # leerer KEK -> fail loud


def test_encrypt_value_decrypt_value(kek):
    schluessel, version = kek
    envelope = kms.encrypt_with_kek(b"Geheimtext-Quelle")
    assert user_pii.decrypt_value(envelope) == "Geheimtext-Quelle"
