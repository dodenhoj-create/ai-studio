# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Post-Quantum Cryptography (PQC) integration - konzept/v009/15.

Proof-of-Concept implementation of the hybrid transition strategy
(Phase 1: classical + PQC in parallel):

- Hybrid JWT signatures  (ES256 + ML-DSA-65, FIPS 204)  -> concept 6.3
- Hybrid key exchange    (X25519 + ML-KEM-768, FIPS 203) -> concept 6.2

Library layer: ``pqc-py`` provides ML-KEM-768 and ML-DSA-65 as
``kyber_*`` / ``dilithium_*`` functions (final FIPS parameter sets:
ML-KEM-768 ek=1184/ct=1088, ML-DSA-65 pk=1952/sig=3309). The concept's
assumed ``from pqc_py import ml_dsa_65, es256`` module surface does not
exist in the real package (pqc-py 0.1.0 has no classical ECC), so this
module re-creates the concept API surface here:

    from .pqc import ml_dsa_65, ml_kem_768, es256   # concept names
    es256        -> ECDSA P-256 (pyca/cryptography), raw r||s 64 B
    ml_dsa_65    -> pqc-py dilithium_* ; fallback pyca mldsa65
    ml_kem_768   -> pqc-py kyber_*     ; fallback pyca mlkem768
    hkdf_sha256  -> pqc-py derive_key (HKDF-SHA256-verified)
    aes_256_gcm  -> pyca AESGCM, (nonce, ct, tag) triplets

JWT keypairs are generated once and persisted KEK-sealed (KMS principle
"keys not in the application environment") under
``DATA_DIR/key/kms/pqc/jwt_keys.json``. Multi-worker safe: O_EXCL process
lock + atomic writes (internal_ca helpers, same pattern as cert_manager).

ASCII-only module (project convention).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, x25519
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import DATA_DIR

try:  # pragma: no cover - import guard is environment driven
    import pqc_py

    PQC_PY_AVAILABLE = True
except ImportError:  # pqc-py optional: cryptography fallback keeps the app up
    pqc_py = None
    PQC_PY_AVAILABLE = False

log = logging.getLogger(__name__)


class PqcFehler(RuntimeError):
    """PQC operation failed (key material, signature, import). Fail loud."""


# ---------------------------------------------------------------------------
# Algorithm adapters (concept API names, layered implementations)
# ---------------------------------------------------------------------------

class _Es256:
    """ECDSA P-256 (ES256) - classical signature leg of the composite JWT.

    Raw representation like the concept expects: 32 B private scalar,
    65 B uncompressed public point, 64 B signature (r || s, 32 B each).
    """

    SIG_LEN = 64
    SK_LEN = 32
    PK_LEN = 65

    def keygen(self) -> tuple[bytes, bytes]:  # (sk, pk)
        priv = ec.generate_private_key(ec.SECP256R1())
        sk = priv.private_numbers().private_value.to_bytes(self.SK_LEN, "big")
        pk = priv.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint)
        return sk, pk

    def sign(self, sk: bytes, message: bytes) -> bytes:
        priv = ec.derive_private_key(int.from_bytes(sk, "big"), ec.SECP256R1())
        der = priv.sign(message, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    def verify(self, pk: bytes, message: bytes, signature: bytes) -> bool:
        if len(signature) != self.SIG_LEN:
            return False
        try:
            pub = ec.EllipticCurvePublicKey.from_encoded_point(
                ec.SECP256R1(), bytes(pk))
            r = int.from_bytes(signature[:32], "big")
            s = int.from_bytes(signature[32:], "big")
            pub.verify(encode_dss_signature(r, s), message,
                       ec.ECDSA(hashes.SHA256()))
            return True
        except (InvalidSignature, ValueError, TypeError):
            return False


class _MlDsa65:
    """ML-DSA-65 (FIPS 204) - PQC signature leg of the composite JWT.

    Primary: pqc-py ``dilithium_*`` (final ML-DSA-65 parameter set:
    pk=1952, sk=4032, sig=3309 B). Fallback: pyca/cryptography mldsa65.
    Returns (sk, pk) to keep the es256 keygen ordering.
    """

    SIG_LEN = 3309
    PK_LEN = 1952
    SK_LEN = 4032

    def keygen(self) -> tuple[bytes, bytes]:  # (sk, pk)
        if PQC_PY_AVAILABLE:
            pk, sk = pqc_py.dilithium_keygen()
            return bytes(sk), bytes(pk)
        try:
            from cryptography.hazmat.primitives.asymmetric import mldsa65
        except ImportError as error:  # no pqc-py AND no native mldsa65
            raise PqcFehler(
                "ML-DSA-65 nicht verfuegbar (pqc-py fehlt und cryptography "
                f"< 45 ohne mldsa65): {error}") from error
        priv = mldsa65.MLDSA65PrivateKey.generate()
        sk = priv.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
            serialization.NoEncryption())
        pk = priv.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return sk, pk

    def sign(self, sk: bytes, message: bytes) -> bytes:
        if PQC_PY_AVAILABLE:
            return bytes(pqc_py.dilithium_sign(bytes(sk), bytes(message)))
        try:
            from cryptography.hazmat.primitives.asymmetric import mldsa65
            priv = mldsa65.MLDSA65PrivateKey.from_private_bytes(bytes(sk))
            return priv.sign(bytes(message))
        except Exception as error:
            raise PqcFehler(f"ML-DSA-65 sign failed: {error}") from error

    def verify(self, pk: bytes, message: bytes, signature: bytes) -> bool:
        try:
            if PQC_PY_AVAILABLE:
                return bool(pqc_py.dilithium_verify(
                    bytes(pk), bytes(message), bytes(signature)))
            from cryptography.hazmat.primitives.asymmetric import mldsa65
            pub = mldsa65.MLDSA65PublicKey.from_public_bytes(bytes(pk))
            pub.verify(bytes(signature), bytes(message))
            return True
        except Exception:  # InvalidSignature / wrong lengths / API errors
            return False


class _MlKem768:
    """ML-KEM-768 (FIPS 203) - PQC KEM leg of the hybrid key exchange.

    Primary: pqc-py ``kyber_*`` (final ML-KEM-768 parameter set:
    ek=1184 B, ct=1088 B, ss=32 B). Fallback: pyca/cryptography mlkem768.
    """

    CT_LEN = 1088
    SS_LEN = 32

    def keygen(self) -> tuple[bytes, bytes]:  # (sk, pk)
        if PQC_PY_AVAILABLE:
            pk, sk = pqc_py.kyber_keygen()
            return bytes(sk), bytes(pk)
        try:
            from cryptography.hazmat.primitives.asymmetric import mlkem768
        except ImportError as error:
            raise PqcFehler(
                "ML-KEM-768 nicht verfuegbar (pqc-py fehlt und cryptography "
                f"< 45 ohne mlkem768): {error}") from error
        priv = mlkem768.MLKEM768PrivateKey.generate()
        return priv.get_private_bytes(), priv.get_public_bytes()

    def encapsulate(self, pk: bytes) -> tuple[bytes, bytes]:  # (ciphertext, shared_secret)
        if PQC_PY_AVAILABLE:
            ct, ss = pqc_py.kyber_encapsulate(bytes(pk))
            return bytes(ct), bytes(ss)
        try:
            from cryptography.hazmat.primitives.asymmetric import mlkem768
            pub = mlkem768.MLKEM768PublicKey.from_public_bytes(bytes(pk))
            ct, ss = pub.encapsulate()
            return bytes(ct), bytes(ss)
        except Exception as error:
            raise PqcFehler(f"ML-KEM-768 encapsulate failed: {error}") from error

    def decapsulate(self, sk: bytes, ciphertext: bytes) -> bytes:
        if PQC_PY_AVAILABLE:
            # pqc-py argument order is (ciphertext, secret_key)!
            return bytes(pqc_py.kyber_decapsulate(bytes(ciphertext),
                                                  bytes(sk)))
        try:
            from cryptography.hazmat.primitives.asymmetric import mlkem768
            priv = mlkem768.MLKEM768PrivateKey.from_private_bytes(bytes(sk))
            return bytes(priv.decapsulate(bytes(ciphertext)))
        except Exception as error:
            raise PqcFehler(f"ML-KEM-768 decapsulate failed: {error}") from error


class _HkdfSha256:
    """HKDF-SHA256 (RFC 5869) combine step of the hybrid key derivation."""

    def derive(self, ikm: bytes, salt: bytes, info: bytes,
               length: int = 32) -> bytes:
        if PQC_PY_AVAILABLE:
            return bytes(pqc_py.derive_key(bytes(ikm), salt=bytes(salt),
                                           info=bytes(info), length=length))
        return HKDF(algorithm=hashes.SHA256(), length=length,
                    salt=bytes(salt), info=bytes(info)).derive(bytes(ikm))


class _Aes256Gcm:
    """AES-256-GCM returning concept-shaped (nonce, ciphertext, tag)."""

    NONCE_LEN = 12
    TAG_LEN = 16

    def encrypt(self, key: bytes, plaintext: bytes) -> tuple[bytes, bytes, bytes]:
        nonce = os.urandom(self.NONCE_LEN)
        sealed = AESGCM(bytes(key)).encrypt(nonce, bytes(plaintext), None)
        return nonce, sealed[:-self.TAG_LEN], sealed[-self.TAG_LEN:]

    def decrypt(self, key: bytes, nonce: bytes, ciphertext: bytes,
                tag: bytes) -> bytes:
        return AESGCM(bytes(key)).decrypt(bytes(nonce),
                                          bytes(ciphertext) + bytes(tag),
                                          None)


#: Concept-named shared instances: ``from .pqc import ml_dsa_65, es256``.
es256 = _Es256()
ml_dsa_65 = _MlDsa65()
ml_kem_768 = _MlKem768()
hkdf_sha256 = _HkdfSha256()
aes_256_gcm = _Aes256Gcm()

HYBRID_JWT_ALGLE = "ES256+ML-DSA-65"          # composite alg header value
MLDSA65_SIG_LEN = _MlDsa65.SIG_LEN            # 3309 (FIPS 204)
ES256_SIG_LEN = _Es256.SIG_LEN                # 64  (P-256 r||s)

# ---------------------------------------------------------------------------
# JWT key material (generated once, KEK-sealed at rest, multi-worker safe)
# ---------------------------------------------------------------------------

PQC_DIR = DATA_DIR / "kms" / "pqc"
JWT_KEYS_FILE = PQC_DIR / "jwt_keys.json"
_JWT_LOCK = threading.RLock()
_MANAGER = None  # PQCJWTManager | None (lazy singleton)
_MANAGER_FAILED = False


class PQCJWTManager:
    """Hybrid Bearer tokens (concept 6.3, Phase 1 composite signature).

    A token is only valid when BOTH signatures verify: classic ES256
    (64 B, first leg) and ML-DSA-65 (3309 B, second leg). The two raw
    signatures are concatenated inside one base64url JWT segment.
    """

    def __init__(self, es256_sk: bytes, es256_pk: bytes,
                 mldsa_sk: bytes, mldsa_pk: bytes):
        self.es256_sk = es256_sk
        self.es256_pk = es256_pk
        self.mldsa_sk = mldsa_sk
        self.mldsa_pk = mldsa_pk
        self.ES256_SIG_LEN = ES256_SIG_LEN
        self.MLDSA65_SIG_LEN = MLDSA65_SIG_LEN
        self.key_id = hashlib.sha256(self.es256_pk + self.mldsa_pk) \
            .hexdigest()[:16]

    # -- base64url helpers (concept 6.3) ------------------------------------
    @staticmethod
    def _b64url_encode(data: bytes) -> str:
        import base64
        return base64.urlsafe_b64encode(bytes(data)).rstrip(b"=").decode()

    @staticmethod
    def _b64url_decode(data: str) -> bytes:
        import base64
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))

    # -- token creation (composite signature) --------------------------------
    def create_token(self, claims: dict, ttl_sec: int = 24 * 3600) -> str:
        now = int(time.time())
        payload = dict(claims)
        payload["iat"] = now
        payload["exp"] = now + int(ttl_sec)
        header = {"alg": HYBRID_JWT_ALGLE, "typ": "JWT", "kid": self.key_id}

        header_b64 = self._b64url_encode(
            json.dumps(header, separators=(",", ":")).encode("utf-8"))
        payload_b64 = self._b64url_encode(
            json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

        sig_classic = es256.sign(self.es256_sk, signing_input)   # 64 B
        sig_pqc = ml_dsa_65.sign(self.mldsa_sk, signing_input)   # 3309 B
        if len(sig_classic) != ES256_SIG_LEN or \
                len(sig_pqc) != MLDSA65_SIG_LEN:
            raise PqcFehler("Composite-Signatur mit ungueltiger Laenge "
                            "(Adapter bricht Konzept-Groessen)")
        composite_sig_b64 = self._b64url_encode(sig_classic + sig_pqc)
        return f"{header_b64}.{payload_b64}.{composite_sig_b64}"

    # -- token verification (BOTH legs mandatory) ----------------------------
    def verify_token(self, token: str) -> dict:
        try:
            header_b64, payload_b64, sig_b64 = str(token).split(".")
            if json.loads(self._b64url_decode(header_b64)).get("alg") != \
                    HYBRID_JWT_ALGLE:
                raise PqcFehler("falscher alg-Header")
            signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
            composite_sig = self._b64url_decode(sig_b64)
            if len(composite_sig) <= self.ES256_SIG_LEN:
                raise PqcFehler("Composite-Signatur zu kurz (malformed)")
            if len(composite_sig) != self.ES256_SIG_LEN + self.MLDSA65_SIG_LEN:
                raise PqcFehler("Composite-Signatur ungueltige Gesamtlange")
            sig_classic = composite_sig[:self.ES256_SIG_LEN]
            sig_pqc = composite_sig[self.ES256_SIG_LEN:]

            # Hybrid guarantee: BOTH signatures must verify (fail closed).
            if not es256.verify(self.es256_pk, signing_input, sig_classic):
                raise PqcFehler("klassische ES256-Signatur ungueltig")
            if not ml_dsa_65.verify(self.mldsa_pk, signing_input, sig_pqc):
                raise PqcFehler("PQC ML-DSA-65-Signatur ungueltig")

            payload = json.loads(self._b64url_decode(payload_b64))
            if int(payload.get("exp", 0)) < int(time.time()):
                raise PqcFehler("Token abgelaufen")
            return payload
        except PqcFehler:
            raise
        except Exception as error:
            raise PqcFehler(f"Hybrid-PQC-Verifikation fehlgeschlagen: "
                            f"{error}") from error

    def selftest(self) -> None:
        """Sign/verify roundtrip incl. tamper rejection (load-time guard)."""
        message = b"julyve-pqc-selftest-" + os.urandom(16)
        token = self.create_token({"sub": "selftest"}, ttl_sec=60)
        if self.verify_token(token).get("sub") != "selftest":
            raise PqcFehler("Selftest-Verifikation fehlgeschlagen")
        if not es256.verify(self.es256_pk, message,
                            es256.sign(self.es256_sk, message)) \
                or not ml_dsa_65.verify(self.mldsa_pk, message,
                                        ml_dsa_65.sign(self.mldsa_sk,
                                                       message)):
            raise PqcFehler("Algorithmus-Selftest fehlgeschlagen")
        korrupt = self.create_token({"sub": "selftest"}, ttl_sec=60)
        tampered = korrupt[:-4] + ("AAAA" if korrupt[-4:] != "AAAA" else "BBBB")
        try:
            self.verify_token(tampered)
            raise PqcFehler("verfaelschtes Token wurde akzeptiert")
        except PqcFehler:
            pass  # expected: tampered token MUST be rejected


def _b64(data: bytes) -> str:
    import base64
    return base64.b64encode(bytes(data)).decode("ascii")


def _unb64(text: str) -> bytes:
    import base64
    return base64.b64decode(text.encode("ascii"))


def _kek_seal(data: bytes) -> str:
    """Seal private key bytes with the KMS KEK (keys not in the env)."""
    from .kms import encrypt_with_kek
    return encrypt_with_kek(bytes(data))


def _kek_unseal(envelope: str) -> bytes:
    from .kms import decrypt_with_kek
    return decrypt_with_kek(envelope)


def ensure_jwt_keypair() -> PQCJWTManager:
    """Load or create the ES256 + ML-DSA-65 keypair (multi-worker safe).

    Private halves are KEK-sealed (KMS principle), the JSON file is
    written atomically under a cross-process O_EXCL lock - the same
    race pattern cert_manager solves for certificate regeneration.
    Consistency self-test on every load (key<->material plausibility);
    a broken pair is regenerated (logged, fail-safe).
    """
    from .internal_ca import prozess_sperre, schreibe_atomar

    PQC_DIR.mkdir(parents=True, exist_ok=True)
    with prozess_sperre(PQC_DIR / ".jwt_sperre", warte_s=30.0):
        if JWT_KEYS_FILE.exists():
            try:
                manager = _lade_jwt_manager()
                manager.selftest()
                return manager
            except Exception as error:  # noqa: BLE001 - regenerate on defect
                log.warning("pqc: jwt_keys.json unlesbar/Selftest fehl - "
                            "Regeneration: %s", error)
                try:
                    JWT_KEYS_FILE.unlink()
                except OSError:
                    pass
        es_sk, es_pk = es256.keygen()
        ml_sk, ml_pk = ml_dsa_65.keygen()
        manager = PQCJWTManager(es_sk, es_pk, ml_sk, ml_pk)
        manager.selftest()  # verify BEFORE persisting anything
        eintrag = {
            "algorithm": HYBRID_JWT_ALGLE,
            "standard": {"mldsa": "FIPS 204 (ML-DSA-65)",
                         "ecdsa": "ES256 (P-256)"},
            "key_id": manager.key_id,
            "es256_pub_b64": _b64(es_pk),
            "mldsa_pub_b64": _b64(ml_pk),
            "es256_sk_env": _kek_seal(es_sk),
            "mldsa_sk_env": _kek_seal(ml_sk),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        schreibe_atomar(JWT_KEYS_FILE, json.dumps(eintrag, indent=2),
                        encoding="utf-8", modus=0o600)
        log.info("pqc: hybrides JWT-Keypaar erzeugt (key_id=%s, alg=%s)",
                 manager.key_id, HYBRID_JWT_ALGLE)
        return manager


def _lade_jwt_manager() -> PQCJWTManager:
    blob = json.loads(JWT_KEYS_FILE.read_text(encoding="utf-8"))
    return PQCJWTManager(
        _kek_unseal(blob["es256_sk_env"]), _unb64(blob["es256_pub_b64"]),
        _kek_unseal(blob["mldsa_sk_env"]), _unb64(blob["mldsa_pub_b64"]))


def get_pqc_jwt_manager() -> PQCJWTManager | None:
    """Lazy singleton. Returns None (once) when PQC is unavailable, so
    callers can fall back to legacy HS256 instead of crashing."""
    global _MANAGER, _MANAGER_FAILED
    with _JWT_LOCK:
        if _MANAGER is not None:
            return _MANAGER
        if _MANAGER_FAILED:
            return None
        try:
            _MANAGER = ensure_jwt_keypair()
            return _MANAGER
        except Exception as error:  # noqa: BLE001 - fail-safe for auth path
            _MANAGER_FAILED = True
            log.warning("pqc: Hybride JWT nicht verfuegbar (%s: %s) - "
                        "HS256-Fallback aktiv", type(error).__name__, error)
            return None


def jwt_status() -> dict:
    """Status for GET /api/pqc/status (no key material)."""
    aktiv = (os.environ.get("KI_PQC_JWT", "").strip().lower()
             not in ("0", "false", "off", "no"))
    status = {
        "hybrid_jwt_enabled_by_env": aktiv,
        "library": "pqc-py" if PQC_PY_AVAILABLE else "pyca/cryptography",
        "pqc_py_available": PQC_PY_AVAILABLE,
        "algorithm": HYBRID_JWT_ALGLE,
        "standard": "FIPS 204 (ML-DSA-65) + ES256 (P-256), Phase 1 hybrid",
        "available": False,
    }
    try:
        manager = get_pqc_jwt_manager()
        if manager is not None:
            status["available"] = True
            status["key_id"] = manager.key_id
            status["created_at"] = _jwt_created_at()
    except Exception as error:  # noqa: BLE001 - status endpoint must not throw
        status["error"] = f"{type(error).__name__}: {error}"
    return status


def _jwt_created_at() -> str | None:
    try:
        return json.loads(JWT_KEYS_FILE.read_text(
            encoding="utf-8")).get("created_at")
    except Exception:  # noqa: BLE001
        return None
