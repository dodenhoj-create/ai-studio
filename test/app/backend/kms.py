# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Integriertes KMS (Key Management Service) - Phase 2A, 'Secure by Design'
v1.1 Saeule 1 (Key Management + Crypto-Shredding).

Konzept: konzept/v009/secure_by_design_konzept.md:
- Encryption Keys liegen NICHT im Application Environment, sondern in einem
  KMS. Da HashiCorp Vault nicht installiert ist, baut dieser Test-Container
  ein leichtgewichtiges Python-KMS: filesystem-based, nicht im Env.
- Envelope Encryption: KEK (Key Encryption Key) in der Datei
  ``/app/data/kms/master.key`` (0600), DEKs (per-user Data Encryption
  Keys) verschluesselt in der PostgreSQL-Tabelle ``user_keys``.
- Key Rotation alle 90 Tage (Background-Worker, Re-Encryption aller DEKs).
- Phase 3 Enterprise: BYOK-Interface vorbereitet (externer Vault), aber
  bewusst NICHT implementiert.

Crypto-Shredding (DSGVO Art. 17): delete_dek(user_id) loescht die DEK-Zeile
- alle mit diesem DEK versiegelten Daten (DB, Backups, WORM-Log) sind
sofort unlesbar, OHNE das WORM-Log veraendern zu muessen.

Thread-Modell (Pitfall aus Projekt-Skills): der KMS-Nutzungsthread teilt
sich NICHT den globalen database._pool (der ist an den Uvicorn-Loop
gebunden) - fuer PostgreSQL baut dieser Thread einen eigenen, dedizierten
asyncpg-Pool in seinem eigenen Event-Loop auf (Dedicated-Worker-Thread).

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import abc
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .audit_log import log_event
from .config import DATABASE_URL, DATA_DIR, PG_SCHEMA

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Konstanten (Saeule 1, "Key Management")
# ---------------------------------------------------------------------------
ALGORITHM = "AES-256-GCM"
NONCE_BYTES = 12
KEK_BYTES = 32
DEK_BYTES = 32
KEY_DIR = DATA_DIR / "kms"
MASTER_KEY_FILE = KEY_DIR / "master.key"          # aktiver KEK
KEK_META_FILE = KEY_DIR / "kms.json"              # Rotation-Metadaten
KEY_ARCHIVE_PREFIX = "master.v"                   # master.v1.key, master.v2.key, ...
USER_KEYS_TABLE = "user_keys"                     # PostgreSQL-DEK-Tabelle
DEFAULT_ROTATION_DAYS = 90                        # konzept: Rotation alle 90 Tage
ROTATION_INTERVAL_S = 3600                        # Worker-Pruefraster (1 Stunde)

#: Rotation-Periode via ENV ueberschreibbar (Tage, kein Override auf 0).
ROTATION_DAYS = max(1, int(os.environ.get("KMS_KEY_ROTATION_DAYS",
                                          str(DEFAULT_ROTATION_DAYS))))

#: ENV-Schalter fuer hermetische Tests / Umgebungen ohne DATABASE_URL:
#: "postgres" (Default, wenn DATABASE_URL da), "memory" erzwingt In-Memory.
DEK_STORE_MODE = os.environ.get("KMS_DEK_STORE", "").strip().lower()


class KmsError(RuntimeError):
    """KMS-Fehler (Key-Material fehlt, Envelope defekt...). fail loud."""


class DekShreddedError(KmsError):
    """DEK wurde per Crypto-Shredding geloescht - Daten unlesbar (Art. 17)."""


class KmsProvider(abc.ABC):
    """Provider-Interface - Phase 3 Enterprise: BYOK mit externem Vault.

    Fuer Phase 2A ist nur FilesystemKmsProvider implementiert; die
    Interfaces existieren, damit der Aufrufcode generisch bleibt.

    WICHTIG (konzept Saeule 1): "Encryption Keys liegen nicht im
    Application Environment" - der Default-Provider liest/schreibt das
    Key-Material ausschliesslich im Dateisystem unter /app/data/kms/.
    """

    @abc.abstractmethod
    def get_kek(self) -> tuple[bytes, int]:
        """Aktiver KEK + Version."""

    @abc.abstractmethod
    def rotate_kek(self) -> dict:
        """KEK rotieren und alle DEKs neu verschluesseln."""

    @abc.abstractmethod
    def encrypt_with_kek(self, data: bytes) -> str:
        """Bytes mit dem aktiven KEK versiegeln -> 'v<n>:<base64>' Envelope."""

    @abc.abstractmethod
    def decrypt_with_kek(self, envelope: str) -> bytes:
        """Envelope oeffnen (KEK-Version aus dem Prefix)."""


# ---------------------------------------------------------------------------
# KEK-Dateisystem-Verwaltung (FilesystemKmsProvider)
# ---------------------------------------------------------------------------

_KEK_LOCK = threading.RLock()
_KEK_CACHE: dict[int, bytes] = {}


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_private(path: Path, content: str) -> None:
    """Key-Datei schreiben; Rechte auf 0600 z tighten (POSIX; Windows no-op)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="ascii")
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover - Windows/FAT: chmod nicht supportet
        pass


class FilesystemKmsProvider(KmsProvider):
    """Default-Provider: KEK in /app/data/kms/master.key (nicht im Env)."""

    def _file_for_version(self, version: int) -> Path:
        if version <= 0:
            raise KmsError(f"KEK-Version ungueltig: {version}")
        if version == 1:
            return MASTER_KEY_FILE
        return KEY_DIR / f"{KEY_ARCHIVE_PREFIX}{version}.key"

    def _meta(self) -> dict:
        if not KEK_META_FILE.exists():
            return {"active_version": 1, "created_at": None,
                    "rotated_at": None, "algorithm": ALGORITHM,
                    "rotation_days": ROTATION_DAYS}
        try:
            return json.loads(KEK_META_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise KmsError(f"kms.json unlesbar: {error}") from error

    def active_version(self) -> int:
        return int(self._meta().get("active_version", 1))

    def _load_kkek(self, version: int) -> bytes:
        with _KEK_LOCK:
            if version in _KEK_CACHE:
                return _KEK_CACHE[version]
            datei = self._file_for_version(version)
            if not datei.exists():
                raise KmsError(f"KEK-Datei fehlt: {datei}")
            try:
                kek = bytes.fromhex(datei.read_text(encoding="ascii").strip())
            except ValueError as error:
                raise KmsError(f"KEK-Datei unlesbar: {datei}: {error}") from error
            if len(kek) != KEK_BYTES:
                raise KmsError(f"KEK-Datei falsche Laenge: {len(kek)} != 32")
            _KEK_CACHE[version] = kek
            return kek

    def get_kek(self) -> tuple[bytes, int]:
        """Aktiven KEK liefern; beim ersten Start ein 256-Bit-KEK erzeugen."""
        with _KEK_LOCK:
            meta = self._meta()
            version = int(meta.get("active_version", 1))
            if not MASTER_KEY_FILE.exists():
                # Erster Start: KEK generieren, Datei 0600, NICHT im Env.
                kek = os.urandom(KEK_BYTES)
                meta.update({"active_version": 1, "created_at": _now_iso(),
                             "rotated_at": None, "algorithm": ALGORITHM,
                             "rotation_days": ROTATION_DAYS})
                _write_private(MASTER_KEY_FILE, kek.hex())
                _write_private(KEK_META_FILE,
                               json.dumps(meta, indent=2))
                _KEK_CACHE.clear()
                log.info("KMS: neuer Master-Key (KEK v1) unter %s erzeugt",
                         MASTER_KEY_FILE)
                return kek, 1
            return self._load_kkek(version), version

    def _aesgcm_for(self, version: int) -> AESGCM:
        return AESGCM(self._load_kkek(version))

    def encrypt_with_kek(self, data: bytes) -> str:
        """Envelope 'v<version>:base64(nonce||ciphertext||gcm-tag)'."""
        _, version = self.get_kek()
        aesgcm = self._aesgcm_for(version)
        nonce = os.urandom(NONCE_BYTES)
        sealed = aesgcm.encrypt(nonce, bytes(data), None)
        return f"v{version}:{_b64(nonce + sealed)}"

    def decrypt_with_kek(self, envelope: str) -> bytes:
        """Envelope oeffnen; Version aus Prefix -> ggf. archivierter KEK."""
        envelope = str(envelope or "")
        if not envelope:
            raise KmsError("leerer Envelope kann nicht entschlusselt werden")
        version = self.active_version()
        payload = envelope
        if envelope.startswith("v") and ":" in envelope:
            prefix, payload = envelope.split(":", 1)
            try:
                version = int(prefix[1:])
            except ValueError as error:
                raise KmsError(f"Envelope-Prefix ungueltig: {prefix!r}") from error
        try:
            raw = _unb64(payload)
        except (ValueError, TypeError) as error:
            raise KmsError(f"Envelope nicht parsebar: {error}") from error
        if len(raw) <= NONCE_BYTES:
            raise KmsError("Envelope zu kurz (kein GCM-Niveau)")
        nonce, sealed = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
        try:
            return self._aesgcm_for(version).decrypt(nonce, sealed, None)
        except Exception as error:
            raise KmsError(
                f"Envelope oeffnen fehlgeschlagen (KEK v{version}): {error}"
            ) from error

    def rotate_kek(self, _reencrypter=None) -> dict:
        """KEK v<n> -> v<n+1>: neue Datei, alle DEKs werden neu versiegelt.

        Der Re-Encrypter (die DEK-Store-Implementierung) wird injectiert,
        damit Rotation und Envelope-Format hier entkoppelt bleiben.
        """
        with _KEK_LOCK:
            alt_kek, alt_version = self.get_kek()
            neue_version = alt_version + 1
            neuer_kek = os.urandom(KEK_BYTES)
            meta = self._meta()
            _write_private(self._file_for_version(neue_version),
                           neuer_kek.hex())
            meta.update({"active_version": neue_version,
                         "rotated_at": _now_iso(),
                         "previous_version": alt_version,
                         "algorithm": ALGORITHM,
                         "rotation_days": ROTATION_DAYS})
            _write_private(KEK_META_FILE, json.dumps(meta, indent=2))
            _KEK_CACHE.clear()
            # Alten KEK im Cache halten, bis alle Zeilen auf v<neu> sind.
            ausgeliefert = 0
            if _reencrypter is not None:
                ausgeliefert = int(_reencrypter(neuer_kek, neue_version))
        log.info("KMS: KEK rotiert v%d -> v%d (%d DEKs neu versiegelt)",
                 alt_version, neue_version, ausgeliefert)
        return {"old_version": alt_version, "new_version": neue_version,
                "reencrypted_deks": ausgeliefert,
                "rotated_at": meta.get("rotated_at")}

    def rotation_due(self) -> bool:
        meta = self._meta()
        geprueft = meta.get("rotated_at") or meta.get("created_at")
        if not geprueft:
            # Noch nie rotiert: Anker ist die KEK-Erzeugung (Datei mtime).
            try:
                mtime = MASTER_KEY_FILE.stat().st_mtime
                geprueft = datetime.fromtimestamp(mtime, timezone.utc).isoformat()
            except OSError:
                return True
        try:
            anker = datetime.fromisoformat(str(geprueft))
        except ValueError:
            return True
        if anker.tzinfo is None:
            anker = anker.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - anker >= timedelta(days=ROTATION_DAYS)


# ---------------------------------------------------------------------------
# DEK-Store: PostgreSQl-Tabelle user_keys (Envelope Encryption) oder In-Memory
# ---------------------------------------------------------------------------

class DekStore(abc.ABC):
    """Speicher fuer verschluesselte DEK-Zeilen (Tabelle user_keys)."""

    @abc.abstractmethod
    def insert(self, user_id: str, encrypted_dek: str, kek_version: int) -> None:
        ...

    @abc.abstractmethod
    def get(self, user_id: str) -> tuple[str, int] | None:
        """(encrypted_dek, kek_version) oder None wenn nicht vorhanden."""

    @abc.abstractmethod
    def delete(self, user_id: str) -> int:
        """Zeile loeschen (Crypto-Shredding); Rueckgabe: Anzahl geloeschter Zeilen."""

    @abc.abstractmethod
    def list_all(self) -> list[tuple[str, str, int]]:
        """Alle (user_id, encrypted_dek, kek_version) fuer KEK-Rotation."""

    @abc.abstractmethod
    def update(self, user_id: str, encrypted_dek: str, kek_version: int) -> None:
        ...


class MemoryDekStore(DekStore):
    """Dict-Store fuer hermetische Tests und Umgebungen ohne DB (nur Test)."""

    def __init__(self) -> None:
        self._rows: dict[str, tuple[str, int]] = {}
        self._lock = threading.RLock()

    def insert(self, user_id, encrypted_dek, kek_version) -> None:
        with self._lock:
            self._rows[user_id] = (encrypted_dek, kek_version)

    def get(self, user_id):
        with self._lock:
            return self._rows.get(user_id)

    def delete(self, user_id) -> int:
        with self._lock:
            return 1 if self._rows.pop(user_id, None) is not None else 0

    def list_all(self):
        with self._lock:
            return [(u, d, v) for u, (d, v) in self._rows.items()]

    def update(self, user_id, encrypted_dek, kek_version) -> None:
        with self._lock:
            if user_id not in self._rows:
                raise KeyError(user_id)
            self._rows[user_id] = (encrypted_dek, kek_version)


def _user_keys_table_ref() -> str:
    return f'"{PG_SCHEMA}".{USER_KEYS_TABLE}' if PG_SCHEMA else USER_KEYS_TABLE


#: DDL der DEK-Tabelle (Envelope Encryption: DEKs nur verschluesselt
#: abgelegt; der KEK bleibt ausschliesslich im KMS-Dateisystem).
_USER_KEYS_TABLE_REF = (f'"{PG_SCHEMA}".{USER_KEYS_TABLE}'
                        if PG_SCHEMA else USER_KEYS_TABLE)
USER_KEYS_DDL = f"""
CREATE TABLE IF NOT EXISTS {_USER_KEYS_TABLE_REF} (
    user_id TEXT PRIMARY KEY,
    encrypted_dek TEXT NOT NULL,
    kek_version INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    rotated_at TIMESTAMPTZ
)
""".replace("\n ", "\n")


class _PgWorker:
    """Dedizierter DB-Worker-Thread mit eigenem Event-Loop/Pool.

    Grund: der globale database._pool ist an den Uvicorn-Loop gebunden
    (Pitfall 'bound to a different event loop'). Der KMS-Worker laeuft
    isoliert und teilt keinen Zustand mit dem App-Loop.
    """

    def __init__(self, dsn: str, schema: str | None):
        self._dsn = dsn
        self._schema = schema
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pool = None
        self._error: Exception | None = None
        self._ready = threading.Event()
        self._started = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="kms-pg-worker")
        self._thread.start()
        if not self._ready.wait(timeout=20):
            raise KmsError("KMS-DB-Worker nicht bereit (Timeout)")

    def _run(self) -> None:  # pragma: no cover - Thread-Body
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._setup())
            self._ready.set()
            self._loop.run_forever()
        except Exception as error:  # noqa: BLE001 - Worker-Safe-Log
            self._error = error
            self._ready.set()
            log.error("KMS-DB-Worker gestorben: %s", error)

    async def _setup(self) -> None:
        import asyncpg
        server_settings = None
        if self._schema:
            try:
                server_settings = {"search_path": f'"{self._schema}", public'}
            except Exception:
                server_settings = None
        self._pool = await asyncpg.create_pool(
            dsn=self._dsn, min_size=1, max_size=2,
            server_settings=server_settings)
        async with self._pool.acquire() as con:
            await con.execute(
                f'CREATE TABLE IF NOT EXISTS {_user_keys_table_ref()} ('
                "user_id TEXT PRIMARY KEY, encrypted_dek TEXT NOT NULL, "
                "kek_version INTEGER NOT NULL, "
                "created_at TIMESTAMPTZ NOT NULL DEFAULT now(), "
                "rotated_at TIMESTAMPTZ)")

    def run(self, coro_func, *args, timeout: float = 30.0):
        if self._loop is None or self._pool is None:
            raise KmsError(f"KMS-DB-Worker nicht bereit: {self._error}")
        fut = asyncio.run_coroutine_threadsafe(
            coro_func(*args), self._loop)
        return fut.result(timeout=timeout)


class PgDekStore(DekStore):
    """DEK-Zeilen in PostgreSQL (Tabelle user_keys) - Envelope Encryption."""

    def __init__(self) -> None:
        self._worker: _PgWorker | None = None
        self._lock = threading.Lock()

    def _ensure_worker(self) -> _PgWorker:
        with self._lock:
            if self._worker is None:
                url = DATABASE_URL.replace("postgres://", "postgresql://", 1) \
                    if DATABASE_URL.startswith("postgres://") else DATABASE_URL
                self._worker = _PgWorker(url, PG_SCHEMA or None)
                self._worker.start()
            return self._worker

    async def _insert(self, user_id: str, encrypted_dek: str,
                      kek_version: int) -> None:
        async with self._worker._pool.acquire() as con:
            await con.execute(
                f"INSERT INTO {_user_keys_table_ref()} "
                "(user_id, encrypted_dek, kek_version) "
                "VALUES ($1, $2, $3) "
                "ON CONFLICT (user_id) DO NOTHING",
                user_id, encrypted_dek, kek_version)

    async def _get(self, user_id: str):
        async with self._worker._pool.acquire() as con:
            zeile = await con.fetchrow(
                f"SELECT encrypted_dek, kek_version FROM "
                f"{_user_keys_table_ref()} WHERE user_id = $1", user_id)
        if zeile is None:
            return None
        return zeile[0], int(zeile[1])

    async def _list_all(self):
        async with self._worker._pool.acquire() as con:
            zeilen = await con.fetch(
                f"SELECT user_id, encrypted_dek, kek_version FROM "
                f"{_user_keys_table_ref()} ORDER BY user_id")
        return [(z[0], z[1], int(z[2])) for z in zeilen]

    async def _update(self, user_id: str, encrypted_dek: str,
                      kek_version: int) -> None:
        async with self._worker._pool.acquire() as con:
            status = await con.execute(
                f"UPDATE {_user_keys_table_ref()} "
                "SET encrypted_dek = $2, kek_version = $3, "
                "rotated_at = now() WHERE user_id = $1",
                user_id, encrypted_dek, kek_version)
        if status.endswith("0"):
            raise KeyError(user_id)

    # sync-Fassade -----------------------------------------------------------
    def insert(self, user_id, encrypted_dek, kek_version) -> None:
        self._ensure_worker().run(self._insert, user_id, encrypted_dek,
                                  kek_version)

    def get(self, user_id):
        return self._ensure_worker().run(self._get, user_id)

    def delete(self, user_id) -> int:
        # DELETE + Rueckgabe der geloeschten Zeilen in EINEM Statement.
        async def _delete_async(uid: str) -> int:
            async with self._worker._pool.acquire() as con:
                status = await con.execute(
                    f"DELETE FROM {_user_keys_table_ref()} WHERE user_id = $1",
                    uid)
            return int(status.split()[-1])
        return self._ensure_worker().run(_delete_async, user_id)

    def list_all(self):
        return self._ensure_worker().run(self._list_all)

    def update(self, user_id, encrypted_dek, kek_version) -> None:
        self._ensure_worker().run(self._update, user_id, encrypted_dek,
                                  kek_version)


_DEK_STORE: DekStore | None = None
_DEK_STORE_LOCK = threading.Lock()


def _waehle_default_store() -> DekStore:
    """In-Memory nur ohne DATABASE_URL bzw. bei KMS_DEK_STORE=memory."""
    if DEK_STORE_MODE == "memory" or not DATABASE_URL:
        if DATABASE_URL and DEK_STORE_MODE == "memory":
            log.info("KMS: In-Memory-DEK-Store erzwungen (KMS_DEK_STORE=memory)")
        return MemoryDekStore()
    return PgDekStore()


def set_dek_store(store: DekStore) -> None:
    """Store austauschen (fuer Tests / BYOK-Vorbereitung)."""
    global _DEK_STORE
    with _DEK_STORE_LOCK:
        _DEK_STORE = store


def get_dek_store() -> DekStore:
    global _DEK_STORE
    with _DEK_STORE_LOCK:
        if _DEK_STORE is None:
            _DEK_STORE = _waehle_default_store()
        return _DEK_STORE


# ---------------------------------------------------------------------------
# Oeffentliche KMS-API (Saeule 1)
# ---------------------------------------------------------------------------

_PROVIDER: KmsProvider | None = None


def _provider() -> KmsProvider:
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = FilesystemKmsProvider()
    return _PROVIDER


def set_provider(provider: KmsProvider) -> None:
    """Provider austauschen - Phase 3 BYOK-Anbindung (externer Vault)."""
    global _PROVIDER
    _PROVIDER = provider


def get_kek() -> tuple[bytes, int]:
    """Aktiver KEK + Version (aus Datei, nie aus dem Environment)."""
    return _provider().get_kek()


def rotate_kek() -> dict:
    """KEK rotieren + alle DEKs im Store neu verschluesseln (Saeule 1)."""
    provider = _provider()
    neue_version = int(provider._meta().get("active_version", 1))
    store = get_dek_store()

    def _reencrypt(neuer_kek: bytes, ziel_version: int) -> int:
        # Envelope-Prefix enthaelt die alte KEK-Version - decrypt liest sie
        # selbst aus, wir muessen sie nicht raten.
        count = 0
        for user_id, encrypted_dek, kek_version in store.list_all():
            if kek_version == ziel_version:
                continue  # schon auf der Ziel-Version (idempotenter Retry)
            dek = provider.decrypt_with_kek(encrypted_dek)
            store.update(user_id, provider.encrypt_with_kek(dek),
                         ziel_version)
            count += 1
        return count

    return provider.rotate_kek(_reencrypter=_reencrypt)


def encrypt_with_kek(data: bytes) -> str:
    """Bytes mit dem aktiven KEK versiegeln -> 'v<n>:<base64>' Envelope."""
    return _provider().encrypt_with_kek(bytes(data))


def decrypt_with_kek(envelope: str) -> bytes:
    """Envelope oeffnen (KEK-Version wird aus dem Prefix gelesen)."""
    return _provider().decrypt_with_kek(envelope)


def generate_dek(user_id: str) -> bytes:
    """Per-User-DEK generieren und KEK-verschluesselt in user_keys legen.

    Envelope Encryption: KEK im KMS, DEK in PostgreSQL - die KLARTEXT-DEK
    verlaesst den Prozess nie (Rueckgabe an den Aufrufer fuer sofortige
    Nutzung im generierten pii_vault).
    """
    user_id = str(user_id or "").strip()
    if not user_id:
        raise KmsError("user_id erforderlich (pseudonymisiert, nie Klarnamen)")
    dek = os.urandom(DEK_BYTES)
    get_dek_store().insert(user_id, _provider().encrypt_with_kek(dek),
                           _provider().active_version())
    return dek


def get_dek(user_id: str) -> bytes | None:
    """Verschluesselten user-DEK laden und oeffnen (None wenn nicht da)."""
    user_id = str(user_id or "").strip()
    zeile = get_dek_store().get(user_id)
    if zeile is None:
        return None
    encrypted_dek, kek_version = zeile
    return _provider().decrypt_with_kek(encrypted_dek)


def require_dek(user_id: str) -> bytes:
    """DEK laden oder DekShreddedError (Crypto-Shredding-Nachweis)."""
    dek = get_dek(user_id)
    if dek is None:
        raise DekShreddedError(
            f"kein DEK fuer '{user_id}' (crypto-shredding aktiv: die "
            "versiegelten Daten sind unlesbar, DSGVO Art. 17)")
    return dek


def encrypt_with_dek(dek: bytes, plaintext: str | bytes) -> str:
    """Feldwert mit dem user-DEK versiegeln -> base64(nonce||ct) (kein Prefix).

    Unterschied zu encrypt_with_kek(): kein KEK-Version-Prefix - die
    Envelopes in Zeilen haben KEIN Versionstracking, das Tracking liegt
    in user_keys.kek_version.
    """
    if len(dek) != DEK_BYTES:
        raise KmsError(f"DEK muss {DEK_BYTES} Bytes sein, hat {len(dek)}")
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(dek).encrypt(nonce, str(plaintext).encode("utf-8"), None)
    return _b64(nonce + sealed)


def decrypt_with_dek(dek: bytes, envelope: str) -> str:
    """Feldwert-Envelope oeffnen (nur mit gueltigem user-DEK moeglich)."""
    raw = _unb64(str(envelope or ""))
    if len(raw) <= NONCE_BYTES:
        raise KmsError("Envelope zu kurz")
    return AESGCM(dek).decrypt(raw[:NONCE_BYTES],
                               raw[NONCE_BYTES:], None).decode("utf-8")


def delete_dek(user_id: str, *, workspace_id: str = "system-kms") -> dict:
    """Crypto-Shredding (Saeule 1, DSGVO Art. 17): DEK-Zeile loeschen.

    Nach dem Loeschen ist jeder mit dem DEK versiegelte Wert in DB,
    Backups und WORM-Log unlesbar - ohne eine einzige Datenzeile oder
    Audit-Eintraege anfassen zu muessen. Audit-Event pseudonymisiert.
    """
    user_id = str(user_id or "").strip()
    if not user_id:
        raise KmsError("user_id erforderlich")
    geloescht = get_dek_store().delete(user_id)
    eintrag = log_event(
        workspace_id, "system:kms", "compliance.crypto_shredding",
        {"user_id_pseudonym": user_id[:8] + "..." if len(user_id) > 8
         else user_id, "deleted": bool(geloescht),
         "effect": "all sealed data unreadable (DB, backups, WORM)"},
        severity="warn" if geloescht else "info")
    return {"user_id": user_id, "deleted_rows": geloescht,
            "shredded": bool(geloescht), "audit_event": eintrag.get("id")}


def list_dek_owners() -> list[str]:
    """Alle user_id mit vorhandenem DEK (Admin-/Audit-Auswertung)."""
    return [zeile[0] for zeile in get_dek_store().list_all()]


def reencrypt_all_deks() -> dict:
    """Alle DEK-Zeilen mit dem aktuellen KEK neu versiegeln (Rotation)."""
    store = get_dek_store()
    kek, version = _provider().get_kek()
    zaehler = 0
    for user_id, encrypted_dek, kek_version in store.list_all():
        if kek_version == version:
            continue
        dek = _provider().decrypt_with_kek(encrypted_dek)
        store.update(user_id, _provider().encrypt_with_kek(dek), version)
        zaehler += 1
    return {"reencrypted": zaehler, "kek_version": version}


# ---------------------------------------------------------------------------
# Blind-Index-Salt (HMAC-SHA256 fuer feld_bidx, pii_vault.blind_index)
# ---------------------------------------------------------------------------

_BIDX_SALT_FILE = KEY_DIR / "bidx_salt.key"
_BIDX_SALT_LOCK = threading.Lock()


def get_blind_index_salt() -> bytes:
    """Stabiles HMAC-Salt (Blind Index).

    WICHTIG: Das Salt rotiert NICHT mit dem KEK - sonst waeren alle
    bestehenden indexspalten nach einer Key-Rotation unbrauchbar (WHERE
    email_bidx = hash(input) wuerde nichts mehr finden). Ein Salt-Wechsel
    erfordert eine vollstaendige Re-Indexierung (Phase 3).
    """
    with _BIDX_SALT_LOCK:
        if not _BIDX_SALT_FILE.exists():
            salt = os.urandom(32)
            _write_private(_BIDX_SALT_FILE, salt.hex())
            log.info("KMS: Blind-Index-Salt erzeugt (%s)", _BIDX_SALT_FILE)
        try:
            return bytes.fromhex(
                _BIDX_SALT_FILE.read_text(encoding="ascii").strip())
        except (OSError, ValueError) as error:
            raise KmsError(f"Blind-Index-Salt unlesbar: {error}") from error


def blind_index_salt_for(workspace_id: str = "default") -> bytes:
    """Workspace-abgeleitetes Salt: HMAC(shard-salt, workspace)."""
    return hmac.new(get_blind_index_salt(),
                    f"bidx:{workspace_id}".encode("utf-8"),
                    hashlib.sha256).digest()


def _kanonischer_bidx_wert(value) -> str:
    """Kanonisierter Blind-Index-Klartext: NFC + strip + lower (Saeule 1).

    Single-Source-of-Truth auch fuer die Rust-Extension (user_pii.py reicht
    den kanonisierten Wert an julyve_pii.blind_index weiter), damit
    Python- und Rust-Pfad bitidentische Indizes liefern.
    """
    import unicodedata
    return unicodedata.normalize("NFC", str(value or "").strip().lower())


def hmac_blind_index(value, salt_key: bytes) -> str:
    """HMAC-SHA256 Blind Index - identisch zur Suche nach dem generierten

    pii_vault.blind_index(): WHERE email_bidx = hash(input) ohne
    Klartext-Speicherung (Saeule 1). Die Kanonisierung (NFC + strip +
    lower) ist identisch, damit beide Seiten denselben Index liefern.
    """
    if not salt_key:
        raise KmsError("Blind-Index-Salt darf nicht leer sein")
    kanonisch = _kanonischer_bidx_wert(value)
    return hmac.new(salt_key, kanonisch.encode("utf-8"),
                    hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# 90-Tage-Rotations-Background-Worker (Saeule 1: Rotation ohne Downtime)
# ---------------------------------------------------------------------------

_ROTATION_WORKER: threading.Thread | None = None
_ROTATION_LOCK = threading.Lock()


def _rotation_worker_loop(check_interval_s: int = ROTATION_INTERVAL_S) -> None:
    """Daemon-Loop: alle check_interval_s Rotation-Faelligkeit pruefen."""
    while True:
        try:
            if _provider().rotation_due():
                rotate_kek()
        except Exception as error:  # noqa: BLE001 - Worker darf nicht sterben
            log.error("KMS-Rotations-Worker Fehler: %s", error)
        time.sleep(check_interval_s)


def ensure_rotation_worker() -> dict:
    """Worker starten (idempotent, aus app on_event startup aufgerufen)."""
    global _ROTATION_WORKER
    with _ROTATION_LOCK:
        aktiv = _ROTATION_WORKER is not None and _ROTATION_WORKER.is_alive()
        if not aktiv:
            _ROTATION_WORKER = threading.Thread(
                target=_rotation_worker_loop, daemon=True,
                name="kms-rotation-worker")
            _ROTATION_WORKER.start()
            aktiv = True
    return {"worker": "kms-rotation-worker", "running": aktiv,
            "rotation_days": ROTATION_DAYS,
            "check_interval_s": ROTATION_INTERVAL_S}


def rotation_status() -> dict:
    """Status fuer Health-/Compliance-Endpoints.

    KEK-Konsistenz-Fix (Saeule 1): ``kek_initialized`` stammt aus DIERSSELBEN
    Quelle wie der Startup-Hook (``get_kek()`` -> Dateisystem master.key).
    Ursache des frueheren 'None': der Startup-Hook validierte/erzeugte den
    KEK ueber get_kek(), waehrend rotation_status() NUR die kms.json-Meta
    las — ohne ``kek_initialized``- Feld und mit available=None, falls die
    Meta-Datei fehlte/defekt war, obwohl master.key intakt war.
    """
    provider = _provider()
    try:
        meta = provider._meta()
        faellig = provider.rotation_due()
        # Gleiche Quelle wie _kms_startup in main.py: get_kek() liest und
        # validiert die master.key-Datei (32 Bytes) im Filesystem.
        kek, aktive_version = provider.get_kek()
        kek_bereit = (len(kek) == KEK_BYTES
                      and aktive_version == int(meta.get("active_version",
                                                       1))
                      and MASTER_KEY_FILE.exists())
    except KmsError as error:
        return {"available": False, "kek_initialized": False,
                "error": str(error)}
    return {"available": True, "kek_initialized": kek_bereit,
            "algorithm": meta.get("algorithm"),
            "active_version": aktive_version,
            "created_at": meta.get("created_at"),
            "rotated_at": meta.get("rotated_at"),
            "rotation_days": ROTATION_DAYS,
            "rotation_due": faellig,
            "key_dir": str(KEY_DIR),
            "worker_running": bool(_ROTATION_WORKER
                                   and _ROTATION_WORKER.is_alive())}


# ---------------------------------------------------------------------------
# PQC hybrider Key-Exchange (konzept/v009/15, Abschnitt 6.2)
# X25519 + ML-KEM-768 Envelope fuer User-DEKs - 'Harvest Now, Decrypt
# Later'-Schutz auf der KMS-Transportschicht. PoC (Phase 1 Hybrid):
# das User-DEK wird auf dem Hybrid-Kanal transportiert und landet
# klassisch KEK-versiegelt in user_keys.
# ---------------------------------------------------------------------------

PQC_KEY_EXCHANGE_FILE = KEY_DIR / "pqc_key_exchange.json"
PQC_HYBRID_CONTEXT_PREFIX = b"julyve-v009-hybrid-kek-v1"

_PQC_HYBRID_KEYS: dict | None = None
_PQC_HYBRID_LOCK = threading.RLock()


def _hybrid_keys_ladbar() -> bool:
    try:
        _pqc_hybrid_keys()
        return True
    except Exception:  # noqa: BLE001 - Status-Helper darf nicht werfen
        return False


def _pqc_hybrid_keys() -> dict:
    """Statische KMS-Keys fuer den hybriden Kanal (laden oder erzeugen).

    Persistiert in ``KEY_DIR/pqc_key_exchange.json``: Private Haelften
    (X25519-Skalar, ML-KEM-768-Decapsulation-Key) sind KEK-versiegelt,
    oeffentliche Haelften im Klartext (Pubkey-Material ist kein Secret).
    Cross-Process-Scripting-Kette: O_EXCL + atomar (Multi-Worker-Pitfall,
    cert_manager-Muster).
    """
    from .pqc import es256 as _unused_es256  # noqa: F401 - Import-Klarheit
    from .pqc import ml_kem_768
    from cryptography.hazmat.primitives.asymmetric import x25519

    global _PQC_HYBRID_KEYS
    with _PQC_HYBRID_LOCK:
        if _PQC_HYBRID_KEYS is not None:
            return _PQC_HYBRID_KEYS
        from .internal_ca import prozess_sperre, schreibe_atomar
        KEY_DIR.mkdir(parents=True, exist_ok=True)
        with prozess_sperre(KEY_DIR / ".pqc_hybrid_sperre", warte_s=30.0):
            if PQC_KEY_EXCHANGE_FILE.exists():
                try:
                    blob = json.loads(PQC_KEY_EXCHANGE_FILE.read_text(
                        encoding="utf-8"))
                    keys = {
                        "x25519_sk": decrypt_with_kek(blob["x25519_sk_env"]),
                        "x25519_pub": _unb64(blob["x25519_pub"]),
                        "mlkem_sk": decrypt_with_kek(blob["mlkem_sk_env"]),
                        "mlkem_pub": _unb64(blob["mlkem_pub"]),
                        "created_at": blob.get("created_at"),
                    }
                    # Plausibilitaet (Decapsulation-Key muss zum EK passen)
                    ct, ss = ml_kem_768.encapsulate(keys["mlkem_pub"])
                    if ml_kem_768.decapsulate(keys["mlkem_sk"], ct) != ss:
                        raise KmsError("ML-KEM-Paar inkonsistent")
                    _PQC_HYBRID_KEYS = keys
                    return keys
                except Exception as error:  # noqa: BLE001 - regenerieren
                    log.warning("KMS-PQC: Hybrid-Key-Datei defekt, "
                                "Regeneration: %s", error)
                    try:
                        PQC_KEY_EXCHANGE_FILE.unlink()
                    except OSError:
                        pass
            x_priv = x25519.X25519PrivateKey.generate()
            x_pub = x_priv.public_key().public_bytes_raw()
            mlkem_sk, mlkem_pub = ml_kem_768.keygen()
            eintrag = {
                "algorithm": "X25519 + ML-KEM-768 (FIPS 203, hybride "
                             "Phase 1)",
                "x25519_pub": _b64(x_pub),
                "x25519_sk_env": encrypt_with_kek(x_priv.private_bytes_raw()),
                "mlkem_pub": _b64(mlkem_pub),
                "mlkem_sk_env": encrypt_with_kek(mlkem_sk),
                "created_at": _now_iso(),
            }
            schreibe_atomar(PQC_KEY_EXCHANGE_FILE,
                            json.dumps(eintrag, indent=2),
                            encoding="utf-8", modus=0o600)
            log.info("KMS-PQC: hybride Key-Exchange-Keys erzeugt (%s)",
                     PQC_KEY_EXCHANGE_FILE)
            _PQC_HYBRID_KEYS = {
                "x25519_sk": x_priv.private_bytes_raw(),
                "x25519_pub": x_pub,
                "mlkem_sk": mlkem_sk,
                "mlkem_pub": mlkem_pub,
                "created_at": eintrag["created_at"],
            }
            return _PQC_HYBRID_KEYS


def _hybrid_hkdf_kek(ss_classic: bytes, ss_pqc: bytes, hkdf_salt: bytes,
                     ephemeral_pub: bytes, mlkem_ciphertext: bytes) -> bytes:
    """HKDF-SHA256 ueber beide Shared Secrets + Context-Binding (6.2)."""
    from .pqc import hkdf_sha256
    context_info = PQC_HYBRID_CONTEXT_PREFIX + ephemeral_pub \
        + mlkem_ciphertext
    return hkdf_sha256.derive(ikm=ss_classic + ss_pqc, salt=hkdf_salt,
                              info=context_info, length=KEK_BYTES)


class QuantumSafeKMSClient:
    """Hybrides Key-Wrapping (X25519 + ML-KEM-768) fuer User-DEKs
    (Crypto-Shredding) - Abschnitt 6.2.

    Wird von Clientseite genutzt, um ein frisch erzeugtes User-DEK
    quantensicher an das KMS zu transportieren. Wrap verhindert
    'Harvest Now, Decrypt Later' auf der KMS-Transportschicht: Wer den
    Tunnel heute abhoert, kann mit Quantencomputer nur die klassische
    X25519-Haelfte brechen - die ML-KEM-Haelfte (FIPS 203) bleibt.
    """

    def encapsulate_user_dek(self, kms_x25519_pub: bytes,
                             kms_mlkem_pub: bytes) -> dict:
        from .pqc import ml_kem_768
        from cryptography.hazmat.primitives.asymmetric import x25519

        # 1. Klassischer ECDH Key-Exchange (X25519)
        ephemeral_priv = x25519.X25519PrivateKey.generate()
        ephemeral_pub = ephemeral_priv.public_key().public_bytes_raw()
        peer_pub = x25519.X25519PublicKey.from_public_bytes(
            bytes(kms_x25519_pub))
        ss_classic = ephemeral_priv.exchange(peer_pub)

        # 2. Post-Quantum KEM (FIPS 203: ML-KEM-768)
        mlkem_ciphertext, ss_pqc = ml_kem_768.encapsulate(bytes(kms_mlkem_pub))

        # 3. Hybride Key-Derivation (HKDF-SHA256, Context-Binding gegen
        #    Cross-Protocol-Attacken)
        hkdf_salt = os.urandom(32)
        kek = _hybrid_hkdf_kek(ss_classic, ss_pqc, hkdf_salt, ephemeral_pub,
                               mlkem_ciphertext)

        # 4. User-DEK generieren und auf dem Hybrid-KEK wrappen
        user_dek = os.urandom(DEK_BYTES)
        from .pqc import aes_256_gcm
        nonce, wrapped_dek, tag = aes_256_gcm.encrypt(kek, user_dek)

        return {
            "wrapped_dek": wrapped_dek,
            "nonce": nonce,
            "tag": tag,
            # WICHTIG: hkdf_salt gehoert zur Encapsulation, nicht zum KEK -
            # muss mit dem Transport auf die KMS-Seite uebergeben werden.
            "hkdf_salt": hkdf_salt,
            "x25519_ephemeral_pub": ephemeral_pub,
            "mlkem_ciphertext": mlkem_ciphertext,
            "alg": "X25519+ML-KEM-768 | HKDF-SHA256 | AES-256-GCM",
        }


def pqc_kms_public_keys() -> dict:
    """Oeffentliche Encapsulation-Keys des KMS (fuer Clients, kein Secret)."""
    keys = _pqc_hybrid_keys()
    return {"x25519_pub": keys["x25519_pub"], "mlkem_pub": keys["mlkem_pub"],
            "created_at": keys.get("created_at")}


def pqc_kms_recover_user_dek(transport: dict) -> bytes:
    """KMS-Seite: Hybrid-Transport oeffnen und das User-DEK zurueckgeben.

    Decapsuiert BEIDE Shared Secrets mit den statischen KMS-Keys
    (X25519-Skalar + ML-KEM-768-Decapsulation-Key), leitet wie beim
    Encapsulation denselben Hybrid-KEK ab (Context-Binding aus den
    Transportfeldern) und oeffnet das AES-256-GCM-Envelope.
    """
    from .pqc import ml_kem_768
    from cryptography.hazmat.primitives.asymmetric import x25519
    try:
        required = ("wrapped_dek", "nonce", "tag", "hkdf_salt",
                    "x25519_ephemeral_pub", "mlkem_ciphertext")
        raw = {feld: transport.get(feld) for feld in required}
        if any(raw[feld] in (None, "") for feld in required):
            fehlend = [f for f, v in raw.items() if v in (None, "")]
            raise KmsError(f"Hybrid-Transport unvollständig: {fehlend}")
        keys = _pqc_hybrid_keys()
        x_priv = x25519.X25519PrivateKey.from_private_bytes(
            keys["x25519_sk"])
        peer_pub = x25519.X25519PublicKey.from_public_bytes(
            bytes(raw["x25519_ephemeral_pub"]))
        ss_classic = x_priv.exchange(peer_pub)
        ss_pqc = ml_kem_768.decapsulate(keys["mlkem_sk"],
                                        bytes(raw["mlkem_ciphertext"]))
        kek = _hybrid_hkdf_kek(ss_classic, ss_pqc, bytes(raw["hkdf_salt"]),
                               bytes(raw["x25519_ephemeral_pub"]),
                               bytes(raw["mlkem_ciphertext"]))
        from .pqc import aes_256_gcm
        return aes_256_gcm.decrypt(kek, bytes(raw["nonce"]),
                                   bytes(raw["wrapped_dek"]),
                                   bytes(raw["tag"]))
    except KmsError:
        raise
    except Exception as error:
        raise KmsError(f"Hybrid-Transport oeffnen fehlgeschlagen: {error}")


def pqc_kms_wrap_user_dek(dek: bytes | None = None) -> dict:
    """PoC-Durchlauf: hybrid kapseln -> KMS-seitig oeffnen -> klassisch
    mit dem KEK versiegeln (Envelope-Format von user_keys).

    Returns: {'transport': ..., 'classical_envelope': 'v<n>:...',
              'dek_sha256': ..., 'kek_version': n} - das User-DEK selbst
    wird NICHT zurueckgegeben (verlaesst den Pfad niemals).
    """
    keys = _pqc_hybrid_keys()
    transport = QuantumSafeKMSClient().encapsulate_user_dek(
        keys["x25519_pub"], keys["mlkem_pub"])
    user_dek = pqc_kms_recover_user_dek(transport)
    envelope = encrypt_with_kek(user_dek)
    eintrag = log_event(
        "system-kms", "system:kms",
        "compliance.pqc_hybrid_key_wrap",
        {"algorithm": "X25519+ML-KEM-768 (FIPS 203) hybrid Phase 1",
         "mlkem_ciphertext_len": len(transport["mlkem_ciphertext"]),
         "dek_wrapped_hybrid": True, "store_envelope_version":
             int(envelope.split(":", 1)[0][1:])},
        severity="info")
    return {
        "transport": {k: v for k, v in transport.items() if k != "alg"},
        "transport_alg": transport["alg"],
        "classical_envelope": envelope,
        "kek_version": active_kek_version(),
        "dek_sha256": hashlib.sha256(user_dek).hexdigest(),
        "audit_event": eintrag.get("id"),
    }


def active_kek_version() -> int:
    """Aktive KEK-Version (auch von PQC-Status-Nutzern gebraucht)."""
    return _provider().active_version()


def pqc_kms_status() -> dict:
    """Status fuer GET /api/pqc/status (kein Key-Material)."""
    status = {"algorithm": "X25519 + ML-KEM-768 (FIPS 203), hybrid Phase 1"}
    try:
        from .pqc import PQC_PY_AVAILABLE
        status["library"] = "pqc-py" if PQC_PY_AVAILABLE \
            else "pyca/cryptography"
        keys = _pqc_hybrid_keys()
        status["available"] = True
        status["keys_present"] = True
        status["created_at"] = keys.get("created_at")
        status["kek_version"] = active_kek_version()
    except Exception as error:  # noqa: BLE001 - Status darf nicht werfen
        status["available"] = False
        status["keys_present"] = False
        status["error"] = f"{type(error).__name__}: {error}"
    return status
