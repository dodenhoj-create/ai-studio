# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tenant-Envelope-Verschlüsselung (MT Phase 4, Argon B13 / 06_technologie_stack.md §4).

Ziel: DSGVO-Art.-17-Löschung trotz unvermeidbarer Backups. Sensible JSONB-Felder
(`architecture_nodes.properties`, `architecture_nodes.ownership_governance`,
`architecture_edges.properties`) werden pro Workspace Envelope-verschlüsselt
persistiert. Wird bei Purging der Tenant-Key vernichtet (`destroyed_at` —
Crypto-Shredding), bleiben die Ciphertexts in Live-System UND Backups dauerhaft
unlesbar — nicht-sensible Fakten (Typ/Name/Kanten) bleiben für Audits lesbar.

Backends (KI_TENANT_ENVELOPE_BACKEND):
- "config": Material = HMAC-SHA256(KI_TENANT_ENVELOPE_SECRET, workspace_id).
  Deterministisch aus dem Container-Env — MVP-KMS-Backend (Tests/dev). WICHTIG:
  Sobald das Secret aus dem Env entfernt wird, bleiben die Ciphertexts dieser
  Workspaces unlesbar — genau das ist die Schredder-Wirkung auf Backups, die
  NUR dieses Env konservier(t)en. Vernichtung = destroyed_at-Setzen + Secret-
  Entfernung im Env (betrieblich dokumentiert in lifecycle.py).
- "none": keine Verschlüsselung (Plaintext-Modus) — Bestand bis zur
  Altdaten-Migration.

Ciphertext-Format im JSONB-Feld (JSON-Envelope):
  {"__jve_envelope": 1, "v": 1, "key_id": "<uuid>", "alg": "AES-256-GCM",
   "ct": "<base64(nonce||ciphertext||tag)>"}
Erkennung im Read-Pfad über `__jve_envelope`. Plaintext-Workspaces haben kein
Envelope — Read/Write-Pfade müssen beides können.

Krypto-Bibliothek: `cryptography` (AES-GCM) — als Abhängigkeit neu in
requirements.txt. Fallback ohne `cryptography` (ImportError): Modul liefert
kein Verschlüsseln (Backend 'config' degriniert zu 'none' beim Key-Provisionieren).
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import uuid as uuid_mod

logger = logging.getLogger(__name__)

ENVELOPE_MARKER = "__jve_envelope"
_ALG = "AES-256-GCM"

try:  # noqa: SIM105 — bewusst try/except: Backend-Verfügbarkeit ist ENV-abhängig
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    _CRYPTO_OK = True
except Exception:  # noqa: BLE001 — ImportError oder defekte Installation
    AESGCM = None
    _CRYPTO_OK = False


def backend_aktiv() -> str:
    """Wirksames Backend: 'config' nur mit _CRYPTO_OK + Nicht-leerem Secret."""
    backend = os.environ.get("KI_TENANT_ENVELOPE_BACKEND", "none").strip().lower()
    if backend == "config":
        secret = os.environ.get("KI_TENANT_ENVELOPE_SECRET", "")
        if not secret:
            logger.warning(
                "KI_TENANT_ENVELOPE_BACKEND=config, aber KI_TENANT_ENVELOPE_SECRET "
                "fehlt — Envelope-Backend degradiert zu 'none' (Plaintext).")
            return "none"
        if not _CRYPTO_OK:
            logger.warning(
                "KI_TENANT_ENVELOPE_BACKEND=config, aber 'cryptography' fehlt "
                "— Envelope-Backend degradiert zu 'none' (Plaintext).")
            return "none"
        return "config"
    return backend if backend in ("none", "config") else "none"


def _material(workspace_id: str) -> bytes:
    """DEK-Material für Workspace (Backend 'config') — 32 Byte AES-Schlüssel.

    HMAC(KI_TENANT_ENVELOPE_SECRET, workspace_id): ohne Secret kein Material,
    ohne Workspace keine Ableitung. Das Material selbst wird NIE persistiert —
    nur der SHA-256-Fingerprint (Tenant-Registry, Audit-Zwecke).
    """
    secret = os.environ.get("KI_TENANT_ENVELOPE_SECRET", "")
    mac = hmac.new(
        secret.encode("utf-8"), str(workspace_id).encode("utf-8"),
        hashlib.sha256).digest()
    return mac  # 32 Byte → AES-256


def key_fingerprint(workspace_id: str) -> str:
    """SHA-256-Fingerprint des Materials (Audit — NIE das Material selbst)."""
    return hashlib.sha256(_material(workspace_id)).hexdigest()


def _dek(workspace_id: str, key_fpr: str) -> bytes | None:
    """AES-Schlüssel: Backend 'config' deterministisch; None → nicht entschlüsselbar."""
    if backend_aktiv() != "config":
        return None
    if key_fpr != key_fingerprint(workspace_id):
        # Fingerprint-Mismatch (Workspace-UUID mit anderem Secret erzeugt) →
        # bewusst KEIN Fallback: der Ciphertext bleibt unbeantwortet (shredded).
        logger.warning(
            "Envelope-Fingerprint-Mismatch (ws=%s…) — Feld bleibt verschlüsselt.",
            str(workspace_id)[:8])
        return None
    return _material(workspace_id)


def verpacke_dict(wert: dict, workspace_id: str, key_id: str) -> dict:
    """Plaintext-Dict → JSON-Envelope (Backend 'config'); sonst Plaintext-Durchlass."""
    if backend_aktiv() != "config" or not _CRYPTO_OK:
        return wert
    if not isinstance(wert, dict):
        wert = {"data": [wert] if isinstance(wert, list) else wert}
    key = _material(workspace_id)
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, json.dumps(wert, ensure_ascii=False).encode("utf-8"),
                             None)
    return {
        ENVELOPE_MARKER: 1,
        "v": 1,
        "key_id": str(key_id),
        "alg": _ALG,
        "ct": base64.b64encode(nonce + ct).decode("ascii"),
    }


def entpacke_wert(wert: object, workspace_id: str, resolver) -> object:
    """Read-Pfad: JSON-Envelope → Plaintext-Dict (resolver(key_id) → Material oder None).

    resolver(workspace_id, key_id) liefert den AES-Schlüssel (bytes | None aus
    destroyed-/mismatch-Checks). Ohne Envelope: Wert unverändert (Plaintext-Modus).
    Entschlüsselungsfehler → verschlüsselt zurückgeben (keine Daten-Zerstörung,
    Read-Pfad meldet den Zustand); das Feld bleibt ciphertext im Response.
    """
    if not isinstance(wert, dict) or ENVELOPE_MARKER not in wert:
        return wert
    try:
        key_id = str(wert.get("key_id") or "")
        key = resolver(workspace_id, key_id)
        if key is None:
            return wert  # geschreddert/missmatch → Feld bleibt ciphertext
        raw = base64.b64decode(str(wert.get("ct") or ""))
        nonce, ct = raw[:12], raw[12:]
        pt = AESGCM(key).decrypt(nonce, ct, None)
        return json.loads(pt.decode("utf-8"))
    except Exception as e:  # noqa: BLE001 — Envelope-Fehler nie brechen lassen
        logger.warning("Envelope-Entschlüsselung fehlgeschlagen (ws=%s): %s",
                       str(workspace_id)[:8], e)
        return wert
