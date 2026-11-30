# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""User-PII-Vault (Phase 2C 'Secure by Design'-Nachtrag, Saeule 1).

Verschluesselung personenbezogener Daten (email, name) der Tabelle
``<PG_SCHEMA>.users``:

- AES-256-GCM (KEK aus dem Dateisystem-KMS kms.py, NIE aus dem Env)
- HMAC-SHA256-Blind-Index (email_bidx) fuer WHERE email_bidx = hash(input)
  ohne Klartext-Suche (Searchable-Encryption-Pattern, konzept Saeule 1)

Envelope-Format: 'v<kek_version>:<base64(nonce||ciphertext||gcm-tag)>' —
identisch zu kms.encrypt_with_kek(), sodass alte Werte nach einer KEK-
Rotation ueber die archivierten KEK-Dateien weiter lesbar bleiben
(kms.decrypt_with_kek liest die Version aus dem Prefix).

Performance-Optimierung: die nativen Krypto-Primitive (AES-256-GCM,
HMAC-SHA256) koennen durch die Rust-PyO3-Extension julyve_pii
(backend/extensions/julyve_pii.abi3.so) uebernommen werden. Envelope-
Format, Kanonisierung und KEK-Versionslogik bleiben hier; Python- und
Rust-Pfad sind bitkompatibel (transparenter Python-Fallback).

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import base64
import logging
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import kms

log = logging.getLogger(__name__)

NONCE_BYTES = 12  # identisch zu kms.NONCE_BYTES (GCM-Standard)

# ---------------------------------------------------------------------------
# Optionale Rust-Beschleunigung (julyve_pii, PyO3/maturin):
# Die native Extension (backend/extensions/julyve_pii.abi3.so) uebernimmt
# die AES-256-GCM- und HMAC-SHA256-Kernkryptographie nativ. Envelope-Format
# (v<n>:<base64(nonce||ct||tag)>), Kanonisierung (NFC + strip + lower) und
# KEK-Versionslogik bleiben in Python (Single Source of Truth) - dadurch
# sind Rust- und Python-Pfad bitkompatibel (gleiche Envelopes, gleiche
# Blind-Indizes, transparenter Fallback). JULYVE_PII_RUST=0 erzwingt den
# Python-Fallback (Debugging/Benchmark).
# ---------------------------------------------------------------------------

_EXTENSIONS_DIR = str(Path(__file__).resolve().parent / "extensions")
if _EXTENSIONS_DIR not in sys.path:
    sys.path.append(_EXTENSIONS_DIR)

_JULYVE_PII_RUST_UNTERDRUECKT = (
    os.environ.get("JULYVE_PII_RUST", "").strip() in ("0", "false", "off"))
_RUST_MODULE = None
_RUST_GEPRUEFT = False


def rust_active() -> bool:
    """True, wenn die native Rust-Extension julyve_pii geladen und aktiv ist."""
    return _rust_extension() is not None


def _rust_extension():
    """julyve_pii (Rust-Extension) lazy laden; None falls nicht verfuegbar.

    Suchreihenfolge: (1) regulierer Import (Extensions-Dir ist in sys.path
    sobald user_pii importiert wurde), (2) Datei-Import der
    julyve_pii.abi3.so aus backend/extensions/, (3) None -> Python-Fallback.

    Version 2026-11 (Phase 3 Verifikations-Fix): die Extension wird nur
    dann geladen, wenn sie ALLE benoetigten Krypto-Funktionen mitbringt
    (blind_index + encrypt_pii + decrypt_pii). Alte Wheels (z.B. julyve_pii
    1.1.0 mit nur scrub/rehydrate) brechen sonst ALLE authentifizierten
    Requests (get_user -> decrypt_pii -> AttributeError) — fuer sie gilt
    der transparente, bit-kompatible Python-Fallback.
    """
    global _RUST_MODULE, _RUST_GEPRUEFT
    if _RUST_GEPRUEFT or _JULYVE_PII_RUST_UNTERDRUECKT:
        return None if _JULYVE_PII_RUST_UNTERDRUECKT else _RUST_MODULE
    _RUST_GEPRUEFT = True
    modul = None
    try:
        import julyve_pii as modul  # bewusst lazy (Funktion statt Modul-Imp)
    except ImportError:
        modul = None
    if modul is not None and not _hat_pii_api(modul):
        # Pip-Installiertes Wheel, das dem user_pii-API hinterherhinkt
        # (julyve_pii 1.1.0: nur scrub/rehydrate) -> nicht benutzen;
        # stattdessen die aktuelle backend/extensions/julyve_pii.abi3.so
        # versuchen (darunter: Python-Fallback).
        log.warning("julyve_pii (pip) ohne PII-Krypto-API (alte Version?) "
                    "-> backend/extensions/.so versuchen")
        modul = None
    if modul is None:
        so_datei = os.path.join(_EXTENSIONS_DIR, "julyve_pii.abi3.so")
        if os.path.exists(so_datei):
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location(
                    "julyve_pii", so_datei)
                if spec is not None and spec.loader is not None:
                    modul = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(modul)
                    sys.modules["julyve_pii"] = modul
            except Exception:  # noqa: BLE001 - Fallback bleibt aktiv
                modul = None
                log.warning("julyve_pii (.so) konnte nicht geladen werden "
                            "-> Python-Fallback")
    if modul is not None and not _hat_pii_api(modul):
        log.warning("julyve_pii (.so) ohne PII-Krypto-API -> Python-Fallback")
        modul = None
    if modul is not None:
        log.info("PII-Vault: Rust-Extension julyve_pii aktiv "
                 "(AES-GCM/HMAC nativ)")
    else:
        log.info("PII-Vault: Rust-Extension nicht verfuegbar -> "
                 "Python-Fallback (cryptography)")
    _RUST_MODULE = modul
    return modul


def _hat_pii_api(modul) -> bool:
    """True, wenn die Extension das user_pii-Krypto-API vollstaendig bringt."""
    return all(callable(getattr(modul, name, None))
               for name in ("blind_index", "encrypt_pii", "decrypt_pii"))


def blind_index(value, salt=None) -> str:
    """HMAC-SHA256-Blind-Index (hexdigest) fuer einen Klartext-Wert.

    Kanonisierung (NFC + strip + lower) identisch zu
    kms.hmac_blind_index — beide Seiten denselben Index. Ohne explizites
    Salt wird das stabile KMS-Salt (bidx_salt.key) verwendet. Python- und
    Rust-Pfad liefern bitidentische hexdigests.
    """
    if salt is None:
        salt = kms.get_blind_index_salt()
    rust = _rust_extension()
    if rust is not None:
        if not salt:
            raise kms.KmsError("Blind-Index-Salt darf nicht leer sein")
        return rust.blind_index(kms._kanonischer_bidx_wert(value),
                                bytes(salt)).hex()
    return kms.hmac_blind_index(value, salt)


def encrypt_pii(value: str, kek: bytes,
                version: int | None = None) -> tuple[str, str]:
    """Wert AES-256-GCM verschluesseln + Blind-Index bauen.

    Returns:
        (encrypted_value, blind_index)
        encrypted_value = 'v<kek_version>:<base64(nonce||ct||tag)>'

    Args:
        value: Klartext (email, name, ...)
        kek: aktiver KEK aus kms.get_kek()[0] (32 Bytes)
        version: KEK-Version (None -> aktive Version aus dem KMS resolven,
                 damit der Envelope nach Rotation lesbar bleibt)
    """
    if not kek:
        raise kms.KmsError("KEK fehlt (encrypt_pii)")
    if len(kek) != kms.KEK_BYTES:
        raise kms.KmsError(
            f"KEK falsche Laenge: {len(kek)} != {kms.KEK_BYTES}")
    if version is None:
        _, version = kms.get_kek()
    rust = _rust_extension()
    if rust is not None:
        # Rust-Pfad: sealed-Blob = nonce(12)||ct||tag -> identisches
        # Envelope-Layout. Den (ueber den ROHWERT berechneten) Bidx der
        # Extension Rueckgabe ignorieren; der kanonische Index kommt aus
        # blind_index() (kanonisiert via kms._kanonischer_bidx_wert).
        sealed, _ = rust.encrypt_pii(str(value or ""), bytes(kek))
        envelope = f"v{version}:{base64.b64encode(sealed).decode('ascii')}"
        return envelope, blind_index(value)
    aesgcm = AESGCM(kek)
    nonce = os.urandom(NONCE_BYTES)
    sealed = aesgcm.encrypt(nonce, str(value or "").encode("utf-8"), None)
    envelope = f"v{version}:{base64.b64encode(nonce + sealed).decode('ascii')}"
    return envelope, blind_index(value)


def decrypt_pii(encrypted_value: str, kek: bytes | None = None) -> str:
    """Envelope oeffnen -> Klartext.

    Args:
        encrypted_value: 'v<version>:<base64>' Envelope (oder ohne Prefix
            -> aktive Version)
        kek: aktiver KEK (Shortcut); bei abweichender Prefix-Version wird
            transparent der archivierte KEK aus dem KMS verwendet.
    """
    envelope = str(encrypted_value or "")
    if not envelope:
        raise kms.KmsError("leerer PII-Envelope kann nicht geoeffnet werden")
    version = kms.get_kek()[1]
    payload = envelope
    if envelope.startswith("v") and ":" in envelope:
        prefix, payload = envelope.split(":", 1)
        try:
            version = int(prefix[1:])
        except ValueError as error:
            raise kms.KmsError(
                f"PII-Envelope-Prefix ungueltig: {prefix!r}") from error
    try:
        raw = base64.b64decode(payload.encode("ascii"))
    except (ValueError, TypeError) as error:
        raise kms.KmsError(f"PII-Envelope nicht parsebar: {error}") from error
    if len(raw) <= NONCE_BYTES:
        raise kms.KmsError("PII-Envelope zu kurz")
    nonce, sealed = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
    if kek is None or version != kms.get_kek()[1]:
        # Archivierter KEK fuer alte Versionen (Rotation-Vertraeglichkeit).
        kek = kms._provider()._load_kkek(version)
    rust = _rust_extension()
    if rust is not None:
        try:
            return rust.decrypt_pii(bytes(sealed), bytes(kek), bytes(nonce))
        except Exception as error:  # noqa: BLE001 — Fail loud (KmsError)
            raise kms.KmsError(
                f"PII-Entschluesselung fehlgeschlagen (KEK v{version}): {error}"
            ) from error
    try:
        return AESGCM(kek).decrypt(nonce, sealed, None).decode("utf-8")
    except Exception as error:  # noqa: BLE001 — Fail loud (KmsError)
        raise kms.KmsError(
            f"PII-Entschluesselung fehlgeschlagen (KEK v{version}): {error}"
        ) from error


# ---------------------------------------------------------------------------
# Convenience fuer Zeilen der Tabelle users
# ---------------------------------------------------------------------------

def encrypt_user_fields(email: str, name: str) -> dict:
    """email + name verschluesseln -> Spalten-Dict fuer INSERT/UPDATE.

    Returns: {email_encrypted, email_bidx, name_encrypted}
    """
    kek, version = kms.get_kek()
    email_enc, email_bidx = encrypt_pii(str(email or ""), kek, version)
    name_enc, _ = encrypt_pii(str(name or ""), kek, version)
    return {"email_encrypted": email_enc, "email_bidx": email_bidx,
            "name_encrypted": name_enc}


def encrypt_value(value: str) -> str:
    """Einzelwert verschluesseln (envelope) — z.B. fuer contact_submissions."""
    return kms.encrypt_with_kek(str(value or "").encode("utf-8"))


def decrypt_value(envelope: str) -> str:
    """Einzel-Envelope oeffnen -> Klartext."""
    return kms.decrypt_with_kek(envelope).decode("utf-8")


def display_fields(row) -> dict:
    """Decrypt email/name aus einer users-Zeile fuer die Anzeige.

    Erwartet Keys email_encrypted / name_encrypted (Legacy-Fallback:
    email_plain / name_plain, falls die Migration noch lief).
    """
    email_enc = row.get("email_encrypted") if hasattr(row, "get") else None
    name_enc = row.get("name_encrypted") if hasattr(row, "get") else None
    if not email_enc and not name_enc:
        return {}
    return {
        "email": (decrypt_pii(email_enc) if email_enc
                  else str(row.get("email_plain") or "")),
        "name": (decrypt_pii(name_enc) if name_enc
                 else str(row.get("name_plain") or "")),
    }
