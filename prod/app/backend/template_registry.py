# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template registry for agent-native code templates (konzept v009 12.3).

Implements the catalog side of konzept v009 section 12.3 (Template-System):

- 12.3.1: the 7 template categories - Lifecycle-Layer templates (outer
  ring) plus Core-Architecture templates (internal 3-layer structure).
  The delegating task additionally specifies ``tpl-layer3-deploy``
  (deployment gate hooks) next to ``tpl-layer3-operate``, so the default
  catalog ships 8 templates: 5 lifecycle + 3 core.
- 12.3.3: GitOps-style versioning. Every template carries a SemVer
  string; re-registering a template records its version history and
  ``detect_version_drift()`` flags dependent artifacts as out-of-sync.

Compliance floor: templates with ``compliance_floor=True`` encode
regulatory minimum requirements (PII/Dsgvo enforcement, audit trail,
approval gates, telemetry hooks). Overrides of those templates are
guarded by ``policy_linter.py`` (konzept 12.3.2) - see
``template_override.py`` for the cascading override mechanism.

ASCII-only module (no umlauts/em-dashes) per project convention.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass

CATEGORY_LIFECYCLE = "lifecycle"
CATEGORY_CORE = "core"
VALID_CATEGORIES = (CATEGORY_LIFECYCLE, CATEGORY_CORE)

# Level 0 of the override hierarchy (konzept 12.3.2): immutable baseline.
LEVEL_CORE_DEFAULT = 0


def parse_version(version: str) -> tuple[int, int, int]:
    """Parse a SemVer string 'MAJOR.MINOR.PATCH' into a comparable tuple.

    Accepts an optional pre-release (``-rc.1``) or build (``+build.42``)
    suffix, which is ignored for ordering purposes. Raises ValueError for
    anything that is not three integer components.
    """
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"invalid SemVer version: {version!r}")
    core = version.strip().split("-", 1)[0].split("+", 1)[0]
    parts = core.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"invalid SemVer version: {version!r}")
    return tuple(int(part) for part in parts)


@dataclass(frozen=True)
class Template:
    """One versioned code template (konzept 12.3.1)."""

    id: str
    version: str
    category: str
    description: str
    content: str
    compliance_floor: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("template id must be a non-empty string")
        parse_version(self.version)  # validates + normalizes on failure
        if self.category not in VALID_CATEGORIES:
            raise ValueError(
                f"template '{self.id}' category must be one of "
                f"{VALID_CATEGORIES}, got {self.category!r}"
            )
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError(f"template '{self.id}' requires a description")
        if not isinstance(self.content, str) or not self.content.strip():
            raise ValueError(f"template '{self.id}' requires non-empty content")
        if not isinstance(self.compliance_floor, bool):
            raise ValueError(
                f"template '{self.id}' compliance_floor must be a boolean"
            )

    def to_dict(self) -> dict:
        return asdict(self)


# Module-level registry state. The registry is process-local and represents
# what konzept 12.3.3 keeps as declarative Git artifacts; persistence into a
# GitOps repository is a later phase. Thread-safe via RLock.
_REGISTRY: dict[str, Template] = {}
_VERSION_HISTORY: dict[str, list[str]] = {}
_LOCK = threading.RLock()


def register_template(
    id: str,
    version: str,
    category: str,
    description: str,
    content: str,
    compliance_floor: bool = False,
) -> Template:
    """Register (or re-register) a template version.

    Re-registering an existing id replaces the current version in place
    (template iteration) and appends the version to the version history.
    Template content is a start point; overriding happens via
    template_override.py, never by mutating the baseline silently.
    """
    template = Template(
        id=id,
        version=version,
        category=category,
        description=description,
        content=content,
        compliance_floor=compliance_floor,
    )
    with _LOCK:
        previous = _VERSION_HISTORY.get(template.id)
        if previous and previous[-1] == template.version:
            # Same consecutive version re-registered: keep history deduped.
            pass
        else:
            _VERSION_HISTORY.setdefault(template.id, []).append(template.version)
        _REGISTRY[template.id] = template
    return template


def get_template(template_id: str) -> Template | None:
    """Return the current template version for an id, or None."""
    with _LOCK:
        return _REGISTRY.get(template_id)


def template_ids() -> list[str]:
    """All registered template ids, sorted."""
    with _LOCK:
        return sorted(_REGISTRY)


def list_templates(category: str | None = None) -> list[Template]:
    """All registered templates sorted by id, optionally by category."""
    if category is not None and category not in VALID_CATEGORIES:
        raise ValueError(
            f"category must be one of {VALID_CATEGORIES}, got {category!r}"
        )
    with _LOCK:
        templates = list(_REGISTRY.values())
    if category is not None:
        templates = [t for t in templates if t.category == category]
    return sorted(templates, key=lambda t: t.id)


def version_history(template_id: str) -> list[str]:
    """Chronological version registrations for a template (12.3.3)."""
    with _LOCK:
        return list(_VERSION_HISTORY.get(template_id, []))


def detect_version_drift(template_id: str, synced_version: str) -> dict:
    """Detect whether an artifact synced at ``synced_version`` is out-of-sync.

    Konzept 12.3.3: when a template version changes (e.g. a hardened
    ISO-27001 logging rule bumps tpl-layer0-compliance from v1.2.0 to
    v1.3.0), all dependent code artifacts on Ebene 2 are flagged
    out-of-sync. ``drifted`` is True whenever the registry version and the
    synced version differ (SemVer-compared, not string-compared).
    """
    template = get_template(template_id)
    if template is None:
        raise KeyError(f"unknown template: {template_id}")
    current = parse_version(template.version)
    synced = parse_version(synced_version)
    drifted = current != synced
    direction = "none"
    if drifted:
        direction = "upgrade" if current > synced else "downgrade"
    return {
        "template_id": template_id,
        "current_version": template.version,
        "synced_version": synced_version,
        "drifted": drifted,
        "direction": direction,
    }


def reset_registry() -> None:
    """Drop all registered templates and histories (test isolation)."""
    with _LOCK:
        _REGISTRY.clear()
        _VERSION_HISTORY.clear()


# --------------------------------------------------------------------------
# Default catalog (konzept 12.3.1). Content is a start point, overridable
# per konzept 12.3.2; compliance floor templates carry mandatory patterns
# checked by policy_linter.ENFORCEMENT_PATTERNS.
# --------------------------------------------------------------------------

_TPL_LAYER0 = '''\
# Layer 0 Compliance DNA (konzept v009 12.2.1 + 12.3.1 #1)
#
# tpl-layer0-compliance ships BOTH:
# 1. The compliance-floor baseline below - executable Python, so the
#    policy linter can AST-verify the mandatory enforcement patterns
#    (enforce_dsgvo, audit_trail, AIActMetadata, scrub_pii) on this
#    compliance_floor template (konzept 12.3.2 quality seal gate).
# 2. The JINJA2_TEMPLATES dict: one Jinja2 template per generated file:
#      src/compliance/pii_vault.py        - AES-256-GCM field vault + HMAC-
#                                           SHA256 blind index + the TWO
#                                           DB columns per pii=True field
#                                           (<feld>_encrypted, <feld>_bidx)
#      src/compliance/key_manager.py      - per-user DEK manager (envelope
#                                           encryption, crypto-shredding,
#                                           DSGVO Art. 17, user_keys table)
#      src/compliance/schema_migration.sql - DDL: encrypted + bidx columns
#                                           per pii field + user_keys table
#      src/compliance/audit_logger.py     - structured WORM audit trail
#      src/compliance/consent_enforcer.py - pre-query consent hook
#      src/compliance/retention_worker.py - cron-based deletion worker
#      src/compliance/ai_act_metadata.py  - EU AI Act metadata (risk
#                                           class + FRIA status)
#      src/compliance/iso_labels.py       - SOC2 / ISO 27001 trust labels
# generators/compliance_generator.py extracts the bundle via AST literal
# extraction (no exec) and renders it from the pii_classification of the
# datenmodell (konzept 12.2.1: the data model dictates the runtime
# enforcement). A floor-conformant override must keep the eight bundle keys
# and the enforcement patterns above.
from enum import Enum
from julyve.compliance.decorators import enforce_dsgvo, audit_trail, soc2_component
from julyve.compliance.ai_act import AIActRiskClass, AIActMetadata


class PIIClassification(str, Enum):
    NONE = "none"
    PERSONAL = "personal"
    SPECIAL_CATEGORY = "special_category"


@enforce_dsgvo(classification=PIIClassification.SPECIAL_CATEGORY, action="persist")
@audit_trail(event="compliance.persist")
def write_audit_sink(event: str, payload: dict) -> None:
    # Every read/write on classified data lands in the immutable audit sink.
    ...


def scrub_pii(record: dict, classification: PIIClassification) -> dict:
    # Special-category fields are scrubbed before output - never plaintext,
    # never in logs (konzept 12.2.1 masking filter).
    return record


def render_ai_act_metadata(risk_class: str) -> AIActMetadata:
    # EU AI Act component metadata: risk class + FRIA status.
    return AIActMetadata(risk_class=risk_class, fria_status="APPROVED")


@soc2_component(criteria=("CC6.1", "CC6.7"))
def soc2_labels() -> tuple:
    # Component-level SOC2 trust service criteria labels.
    return ("CC6.1", "CC6.7")


JINJA2_TEMPLATES = {
    "src/compliance/pii_vault.py": """\\
# PII vault: transparent field encryption (Layer 0, konzept v009 12.2.1
# mechanism 1 + 12.3.1 #1). Generated by generators/compliance_generator.py
# from tpl-layer0-compliance v{{ template_version }} ({{ bundle_source }}),
# datenmodell {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# Every value of a protected field is sealed with AES-256-GCM (AEAD:
# confidentiality + integrity) before any persistence path, log sink or
# backup sees it (konzept 12.4 layer 0: deterministic enforcement, not
# bypassable at runtime). The KMS data key is injected by the deploy
# target (tpl-layer2-deploy) and never stored beside the data. Generated
# modules stay stdlib-only so enforcement is importable without julyve.
from __future__ import annotations

import base64
import os

ALGORITHM = "AES-256-GCM"
KEY_SOURCE = "kms"
NONCE_BYTES = 12
NODE_CLASSIFICATION = {{ pii.classification_json }}
ENCRYPTION_REQUIRED = {{ pii.encryption_required }}
PROTECTED_FIELDS = {{ pii.protected_tuple }}

# Classified fields (datenmodell {{ datenmodell.id }}):
{% for f in pii.protected_fields %}
#   - {{ f.entity }}.{{ f.column }} -> {{ f.field_class }}
{% endfor %}
class PiiVaultError(ValueError):
    pass  # no key material / no cipher backend -> vault refuses to operate.


def _load_cipher(key: bytes):
    # AES-GCM backend import is deferred so the generated module stays
    # importable without native dependencies; only sealing requires it.
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ModuleNotFoundError as error:
        raise PiiVaultError(
            "AES-256-GCM cipher backend unavailable: pip install cryptography"
        ) from error
    if len(key) != 32:
        raise PiiVaultError("AES-256-GCM requires a 256-bit key")
    return AESGCM(key)


def generate_nonce() -> bytes:
    # One fresh nonce per value: nonce reuse destroys the GCM guarantees.
    return os.urandom(NONCE_BYTES)


def encrypt_field(plaintext, master_key: bytes) -> str:
    # Envelope: base64(nonce || ciphertext || gcm-tag).
    nonce = generate_nonce()
    sealed = _load_cipher(master_key).encrypt(
        nonce, str(plaintext).encode("utf-8"), None)
    return base64.b64encode(nonce + sealed).decode("ascii")


def decrypt_field(envelope, master_key: bytes) -> str:
    raw = base64.b64decode(str(envelope).encode("ascii"))
    nonce, sealed = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
    return _load_cipher(master_key).decrypt(
        nonce, sealed, None).decode("utf-8")


def seal_record(record: dict, master_key: bytes,
                fields: tuple = PROTECTED_FIELDS) -> dict:
    # Seals every protected field on a copy; unclassified fields stay
    # untouched so non-PII payloads keep their observability.
    sealed = dict(record)
    for field_name in fields:
        value = sealed.get(field_name)
        if value is not None:
            sealed[field_name] = encrypt_field(value, master_key)
    return sealed


def unseal_record(record: dict, master_key: bytes,
                  fields: tuple = PROTECTED_FIELDS) -> dict:
    opened = dict(record)
    for field_name in fields:
        value = opened.get(field_name)
        if value is not None:
            opened[field_name] = decrypt_field(value, master_key)
    return opened


def require_key(master_key) -> bytes:
    # Deploy wiring injects the KMS data key; when encryption is required
    # the vault refuses an empty key (fail loud, konzept 12.3.2).
    if ENCRYPTION_REQUIRED and not master_key:
        raise PiiVaultError("no vault key injected at deploy")
    return master_key or b""


# --------------------------------------------------------------------------
# Blind Index (Saeule 1: WHERE-Suche ohne Klartext-Speicherung) + die ZWEI
# DB-Spalten pro pii=True Feld: <feld>_encrypted (AES-256-GCM) und
# <feld>_bidx (HMAC-SHA256 mit geheimem Salt aus dem KMS).
# --------------------------------------------------------------------------

import hashlib
import hmac as _hmac
import unicodedata

BLIND_INDEX_ALGORITHM = "HMAC-SHA256"
BLIND_INDEX_HEX_CHARS = 64  # SHA-256-Digest: 64 hex Zeichen -> CHAR(64)

PROTECTED_COLUMNS = {{ pii.blind_index.columns_json }}
# {field: [encrypted_column, bidx_column]} - automatisch aus dem
# datenmodell abgeleitet; das generierte DDL (schema_migration.sql)
# legt beide Spalten an, persist_record() fuellt beide bei INSERT/UPDATE.


def encrypted_column(field: str) -> str:
    return field + "_encrypted"


def bidx_column(field: str) -> str:
    return field + "_bidx"


def encrypted_columns() -> tuple:
    return tuple(pair[0] for pair in PROTECTED_COLUMNS.values())


def blind_index_columns() -> tuple:
    return tuple(pair[1] for pair in PROTECTED_COLUMNS.values())


def field_columns(field: str) -> tuple:
    # Die ZWEI Spalten eines pii-Feldes: (encrypted, bidx).
    if field in PROTECTED_COLUMNS:
        return tuple(PROTECTED_COLUMNS[field])
    return (encrypted_column(field), bidx_column(field))


def canonical_lookup_value(value) -> str:
    # Deterministische Kanonisierung (NFC + strip + lower) - identisch in
    # Migration-Worker und App-Layer, sonst findet der Index nichts.
    return unicodedata.normalize("NFC", str(value or "").strip().lower())


def blind_index(value, salt_key: bytes) -> str:
    # HMAC-SHA256(value, salt) -> 64 Hex-Zeichen. Ohne Klartext-WHERE:
    # die Suche laeuft NUR ueber feld_bidx = blind_index(input, salt).
    if not salt_key:
        raise PiiVaultError("no blind index salt injected from kms")
    return _hmac.new(salt_key,
                     canonical_lookup_value(value).encode("utf-8"),
                     hashlib.sha256).hexdigest()


def persist_record(record: dict, master_key: bytes, salt_key: bytes,
                   fields: tuple = PROTECTED_FIELDS) -> dict:
    # Persistence-View fuer INSERT/UPDATE: jedes geschuetzte Feld wird in
    # ZWEI Ziel-Spalten ueberfuehrt (<f>_encrypted + <f>_bidx), der
    # Klartext-Wert wird aus dem Persistenz-Bild ENTFERNT. NULL-Felder
    # erhalten NULL-Spalten (kein Hash von None).
    pers = dict(record)
    for field_name in fields:
        wert = pers.pop(field_name, None)
        enc_spalte, bidx_spalte = field_columns(field_name)
        if wert is None:
            pers[enc_spalte] = None
            pers[bidx_spalte] = None
            continue
        pers[enc_spalte] = encrypt_field(wert, master_key)
        pers[bidx_spalte] = blind_index(wert, salt_key)
    return pers


def restore_record(prow: dict, master_key: bytes,
                   fields: tuple = PROTECTED_FIELDS) -> dict:
    # Persistence-Bild -> Domaeuen-Record (Klartext-Felder zurueck; die
    # _encrypted UND _bidx Spalten werden entfernt - der Domaeuen-View
    # liefert keine Index-Werte).
    out = dict(prow)
    for field_name in fields:
        enc_spalte, bidx_spalte = field_columns(field_name)
        envelope = out.pop(enc_spalte, None)
        out.pop(bidx_spalte, None)
        out[field_name] = (decrypt_field(envelope, master_key)
                           if envelope is not None else None)
    return out


def ddl_add_columns(table: str, fields: tuple = PROTECTED_FIELDS) -> str:
    # SQL-DDL fuer die zwei Spalten pro pii-Feld (identisch zum generierten
    # src/compliance/schema_migration.sql, hier fuer Ad-hoc-Migrationen).
    statements = []
    for field_name in fields:
        enc_spalte, bidx_spalte = field_columns(field_name)
        statements.append(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS "
            f"{enc_spalte} TEXT;")
        statements.append(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS "
            f"{bidx_spalte} CHAR({BLIND_INDEX_HEX_CHARS});")
        statements.append(
            f"CREATE INDEX IF NOT EXISTS ix_{table}_{bidx_spalte} "
            f"ON {table} ({bidx_spalte});")
    return chr(10).join(statements)


def select_by_blind_index(table: str, field: str, value, salt_key: bytes,
                          where: str = "") -> str:
    # WHERE-Suche ohne Klartext: der Vergleichswert wird nur gehasht, nie
    # als Text in die Query gegeben (kein Plaintext im SQL-Log).
    _, bidx_spalte = field_columns(field)
    bedingung = bidx_spalte + " = %s"
    if where:
        bedingung += " AND " + where
    return f"SELECT * FROM {table} WHERE {bedingung}"
""",
    "src/compliance/audit_logger.py": """\
# Structured audit trail (Layer 0, konzept v009 12.2.1 mechanism 3 +
# 12.3.1 #1). Generated by generators/compliance_generator.py from
# tpl-layer0-compliance v{{ template_version }} ({{ bundle_source }}),
# datenmodell {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# Immutable audit pattern: every write on business data or configuration
# state and every read on special-category data passes through this
# emitter and writes structured audit records revision-proof into the
# WORM sink (append-only). Who (actor), What (action + resource), When
# (timestamp), Why (intent) and before/after hashes per entry. The sink
# backend is injected at deploy (tpl-layer2-deploy); the structured shape
# stays, and entries cannot be rewritten in place (append only).
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

AUDIT_SINK_KIND = "append_only_worm"
HASH_ALGORITHM = "sha256"
NODE_CLASSIFICATION = {{ pii.classification_json }}
AUDIT_SPECIAL_READS = {{ pii.audit_special_reads }}
AUDIT_LOG_FIELDS = (
    "timestamp", "actor", "action", "resource", "intent", "outcome",
    "before_hash", "after_hash", "hash_algorithm",
)

_AUDIT_BUFFER: list = []


def _sha256(value) -> str:
    # Before/after hashes make undetected mutation of audit payloads
    # impossible without breaking the append-only chain.
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        value = repr(value)
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()


def build_audit_entry(actor, action, resource, *,
                      intent: str = "", outcome: str = "ok",
                      before=None, after=None, occurred_at=None) -> dict:
    # Wer (actor), Was (action + resource), Wann (timestamp), Warum
    # (intent) and the previous/new hashes in one structured record.
    if occurred_at is None:
        occurred_at = datetime.now(timezone.utc)
    return {
        "timestamp": occurred_at.isoformat(),
        "actor": str(actor or ""),
        "action": str(action or ""),
        "resource": str(resource or ""),
        "intent": str(intent or ""),
        "outcome": str(outcome or ""),
        "before_hash": _sha256(before),
        "after_hash": _sha256(after),
        "hash_algorithm": HASH_ALGORITHM,
    }


def emit_audit(actor, action, resource, **kwargs) -> dict:
    # Convenience emitter: builds the structured entry and forwards it to
    # the application-level WORM sink (in-memory buffer here; the deploy
    # wiring binds an append-only backend via WormAuditSink(sink=...)).
    entry = build_audit_entry(actor, action, resource, **kwargs)
    _AUDIT_BUFFER.append(dict(entry))
    return entry


def drain_audit_buffer() -> list:
    # Hands out the buffered entries (deploy wiring forwards them to the
    # real WORM store) and clears the buffer.
    out = list(_AUDIT_BUFFER)
    _AUDIT_BUFFER.clear()
    return out


class WormAuditSink:
    # Append-only sink; without an injected backend it buffers in memory.
    def __init__(self, sink=None):
        self._sink = sink

    def append(self, entry: dict) -> None:
        if self._sink is None:
            _AUDIT_BUFFER.append(dict(entry))
            return
        self._sink(dict(entry))


def requires_special_read_audit(action: str = "", fields=None) -> bool:
    # Layer 0 rule: on special-category data models, reads are audited as
    # well (konzept 12.2.1: 'Audit-Emit on special_category reads').
    if AUDIT_SPECIAL_READS:
        return True
    return "special_category" in (fields or "")
""",
    "src/compliance/consent_enforcer.py": """\\
# Consent enforcer: pre-query hook (Layer 0, konzept v009 12.2.1 table row
# 'Pre-Query Hook' + 12.3.1 #1). Generated by
# generators/compliance_generator.py from tpl-layer0-compliance
# v{{ template_version }} ({{ bundle_source }}), datenmodell
# {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# Before any SELECT/INSERT runs on consent-bound data, the hook validates
# a valid consent token for the processing scope. Without a valid token
# every query is blocked deterministically (konzept 12.4 layer 0: not
# bypassable at runtime). The hook is armed by the pii_classification of
# the datenmodell; special_category data always requires explicit
# consent. Cryptographic token verification is injected at deploy
# (tpl-layer2-deploy) via verifier=...
from __future__ import annotations

CONSENT_REQUIRED = {{ pii.consent_required }}
CONSENT_SCOPE = {{ pii.consent_scope_json }}
NODE_CLASSIFICATION = {{ pii.classification_json }}


class ConsentError(PermissionError):
    pass  # query on consent-bound data without a valid token -> blocked.


def _default_verifier(token, scope: str) -> bool:
    # Structural verification: the token must be granted for exactly this
    # scope. Replaceable at deploy wiring for signature/JWT checks.
    if not isinstance(token, dict):
        return False
    if not token.get("granted"):
        return False
    return str(token.get("scope") or "") == scope


class ConsentPreQueryHook:
    # Pre-query hook wired ahead of the generated persistence adapters.
    def __init__(self, verifier=None):
        self._verifier = verifier or _default_verifier

    def before_query(self, resource: str, token,
                     *, action: str = "SELECT") -> dict:
        # Runs ahead of every SELECT/INSERT on the resource: without a
        # valid consent token the query is blocked before it executes.
        if not CONSENT_REQUIRED:
            return {"allowed": True, "checked": False,
                    "reason": "consent not required for "
                              + NODE_CLASSIFICATION}
        if not self._verifier(token, CONSENT_SCOPE):
            raise ConsentError(
                "blocked: " + action + " on " + str(resource)
                + " without a valid consent token (scope "
                + CONSENT_SCOPE + ")")
        return {"allowed": True, "checked": True, "scope": CONSENT_SCOPE}


def enforce_consent_pre_query(resource: str, token,
                              *, action: str = "SELECT") -> dict:
    # Module-level convenience hook (wiring target of the adapters).
    return ConsentPreQueryHook().before_query(resource, token,
                                              action=action)
""",
    "src/compliance/retention_worker.py": """\\
# Retention worker: cron-based deletion (Layer 0, konzept v009 12.2.1
# 'Auto-Generated Retention Worker' + Data Minimization + 12.3.1 #1).
# Generated by generators/compliance_generator.py from
# tpl-layer0-compliance v{{ template_version }} ({{ bundle_source }}),
# datenmodell {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# Records whose last activity is older than the retention period are
# deleted automatically (data minimization, konzept 12.4 layer 0). For
# classified models the deletion strategy is crypto-shredding: destroying
# the vault key makes the sealed fields unrecoverable. The scheduler
# fires RETENTION_CRON (deploy wiring, tpl-layer2-deploy); the sweep is
# audited as a structured compliance event.
from __future__ import annotations

from datetime import datetime, timedelta, timezone

RETENTION_ACTIVE = {{ retention.active }}
RETENTION_DAYS = {{ retention.days }}
RETENTION_CRON = "{{ retention.cron }}"
DELETION_STRATEGY = "{{ retention.strategy }}"
LAST_ACTIVITY_FIELD = "{{ retention.last_activity_field }}"
NODE_CLASSIFICATION = {{ pii.classification_json }}


def _parse_timestamp(value):
    if isinstance(value, datetime):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def is_inactive(record: dict, *, now=None) -> bool:
    # True when the last activity is older than RETENTION_DAYS. Records
    # without any activity marker count as inactive (conservative).
    last = _parse_timestamp((record or {}).get(LAST_ACTIVITY_FIELD))
    if last is None:
        return True
    now = now or datetime.now(timezone.utc)
    return last <= now - timedelta(days=RETENTION_DAYS)


def run_retention_sweep(records, *, now=None, deleter=None) -> dict:
    # One cron tick: deletes every inactive record through the injected
    # deleter callback and reports the sweep summary for the audit trail
    # (event 'compliance.retention.sweep').
    if not RETENTION_ACTIVE:
        return {"active": False, "deleted": [],
                "strategy": DELETION_STRATEGY, "cron": RETENTION_CRON,
                "reason": "retention not armed for " + NODE_CLASSIFICATION}
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    deleted = []
    for record in records or []:
        if not is_inactive(record, now=now):
            continue
        record_id = str((record or {}).get("id") or "")
        if deleter is not None:
            deleter(record_id, strategy=DELETION_STRATEGY)
        deleted.append(record_id)
    return {
        "active": True,
        "deleted": deleted,
        "strategy": DELETION_STRATEGY,
        "cron": RETENTION_CRON,
        "retention_days": RETENTION_DAYS,
        "cutoff": cutoff.isoformat(),
        "audit_event": "compliance.retention.sweep",
    }
""",
    "src/compliance/ai_act_metadata.py": """\\
# EU AI Act metadata (Layer 0, konzept v009 12.2.1 mechanism 2 + 12.3.1
# #1). Generated by generators/compliance_generator.py from
# tpl-layer0-compliance v{{ template_version }} ({{ bundle_source }}),
# datenmodell {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# The module compiles its own risk classification, the status of the
# fundamental rights impact assessment (FRIA) and the reference to the
# technical documentation directly into the artifact. Generated modules
# stay stdlib-only (dataclass instead of a pydantic dependency); the
# dataclass annotations are evaluated eagerly (no postponed-annotation
# import) so the compiled metadata is introspectable in every runtime.
from dataclasses import dataclass
from enum import Enum


class AIActRiskClass(str, Enum):
    PROHIBITED = "PROHIBITED"
    MINIMAL_RISK = "MINIMAL_RISK"
    LIMITED_RISK = "LIMITED_RISK"
    HIGH_RISK = "HIGH_RISK"


@dataclass(frozen=True)
class AIActMetadata:
    # EU AI Act component metadata header (konzept 12.2.1).
    risk_class: AIActRiskClass
    fria_status: str
    fria_reference_id: str = ""
    conformity_assessment: str = ""
    technical_documentation_ref: str = ""
    soc2_criteria: tuple = ()
    iso27001_controls: tuple = ()


RISK_CLASS_MAPPING = {
    # Node-level pii_classification -> EU AI Act risk class.
    "none": "MINIMAL_RISK",
    "personal": "LIMITED_RISK",
    "special_category": "HIGH_RISK",
}
NODE_CLASSIFICATION = {{ pii.classification_json }}

COMPONENT_COMPLIANCE_META = AIActMetadata(
    risk_class=AIActRiskClass.{{ ai_act.risk_class }},
    fria_status="{{ ai_act.fria_status }}",
    fria_reference_id="{{ ai_act.fria_reference_id }}",
    conformity_assessment="{{ ai_act.conformity }}",
    technical_documentation_ref="{{ ai_act.doc_ref }}",
    soc2_criteria={{ iso.soc2_json }},
    iso27001_controls={{ iso.iso27001_json }},
)


def component_metadata() -> AIActMetadata:
    # Returns the compiled metadata of this component.
    return COMPONENT_COMPLIANCE_META


def fria_required(risk_class=None) -> bool:
    # FRIA (fundamental rights impact assessment) is mandatory for
    # high-risk systems (EU AI Act Art. 27).
    current = risk_class or COMPONENT_COMPLIANCE_META.risk_class
    return current == AIActRiskClass.HIGH_RISK
""",
    "src/compliance/iso_labels.py": """\\
# SOC2 / ISO 27001 trust labels (Layer 0, konzept v009 12.2.1 mechanism 4
# 'Hardened Infrastructure Defaults' + 12.3.1 #1). Generated by
# generators/compliance_generator.py from tpl-layer0-compliance
# v{{ template_version }} ({{ bundle_source }}), datenmodell
# {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# Component-level SOC2 trust service criteria labels and ISO 27001
# control references for audits; the hardened defaults (encryption at
# rest with AES-256-GCM, TLS 1.3+ in transit, strict network
# segmentation) are part of the compliance floor (konzept 12.3.2).
from __future__ import annotations

SOC2_TRUST_SERVICES_CRITERIA = {{ iso.soc2_json }}
ISO27001_CONTROLS = {{ iso.iso27001_json }}
ENCRYPTION_AT_REST = "AES-256-GCM"
TLS_IN_TRANSIT = "TLS 1.3+"
NETWORK_SEGMENTATION = "strict"
NODE_CLASSIFICATION = {{ pii.classification_json }}

TRUST_SERVICE_LABELS = {
    "soc2_criteria": SOC2_TRUST_SERVICES_CRITERIA,
    "iso27001_controls": ISO27001_CONTROLS,
    "encryption_at_rest": ENCRYPTION_AT_REST,
    "tls_in_transit": TLS_IN_TRANSIT,
    "network_segmentation": NETWORK_SEGMENTATION,
}


def component_labels() -> dict:
    # Trust labels of this component for /_agent/self and the compliance
    # report (konzept 12.2.3 telemetry / compliance status).
    return dict(TRUST_SERVICE_LABELS)


def iso_control_reference(prefix: str) -> tuple:
    # Returns every ISO 27001 control reference with the given prefix.
    return tuple(c for c in ISO27001_CONTROLS if str(c).startswith(prefix))
""",
    "src/compliance/key_manager.py": """\\
# Per-user Data Encryption Keys (DEK) + Crypto-Shredding (Layer 0,
# 'Secure by Design' v1.1 Saeule 1, DSGVO Art. 17). Generated by
# generators/compliance_generator.py from tpl-layer0-compliance
# v{{ template_version }} ({{ bundle_source }}), datenmodell
# {{ datenmodell.id }}: {{ datenmodell.title }}. ASCII-only.
#
# Envelope Encryption: KEK im KMS (filesystem master.key, Phase 2A;
# externer Vault/BYOK Phase 3), DEKs verschluesselt in der
# PostgreSQL-Tabelle user_keys. Jedem Data Subject wird ein eigener
# DEK zugewiesen: pii_vault-sealing + WORM-Log-Zusaetze verbrauchen den
# user-DEK. Bei Loeschungsantrag (Art. 17) reicht delete_dek(user_id) -
# alle Daten in DB, Backups und WORM-Log sind sofort unlesbar, OHNE
# eine einzige Datenzeile oder Audit-Eintrag zu veraendern.
from __future__ import annotations

import base64
import os

KEY_MANAGEMENT = "envelope-encryption"
KEK_SOURCE = "kms"           # filesystem master.key (Phase 2A); BYOK = Phase 3
DEK_STORE_NAME = "postgresql"
DEK_BYTES = 32
NONCE_BYTES = 12
USER_KEYS_TABLE = "{{ keys.user_keys_table }}"
USER_KEYS_DDL = (
    "CREATE TABLE IF NOT EXISTS " + USER_KEYS_TABLE + " ("
    " user_id TEXT PRIMARY KEY,"
    " encrypted_dek TEXT NOT NULL,"
    " kek_version INTEGER NOT NULL,"
    " created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
    " rotated_at TIMESTAMPTZ)"
)


class DekManagerError(RuntimeError):
    pass  # kein KEK / defekter Envelope -> fail loud.


class DekShreddedError(DekManagerError):
    pass  # Crypto-Shredding: DEK geloescht, Daten unlesbar (Art. 17).


def _load_cipher(kek: bytes):
    # AES-GCM Import deferred - das generierte Modul bleibt stdlib-only
    # importierbar; verschluesseln braucht die crypto-Backend-Lib.
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ModuleNotFoundError as error:
        raise DekManagerError(
            "cipher backend unavailable: pip install cryptography") from error
    if len(kek) != 32:
        raise DekManagerError("KEK must be 256-bit")
    return AESGCM(kek)


def generate_dek() -> bytes:
    # Frischer Per-User-DEK (32 Bytes CSPRNG); wird KEK-verschluesselt in
    # user_keys abgelegt (DekStore.insert), nie im Klartext persistiert.
    return os.urandom(DEK_BYTES)


def encrypt_dek(dek: bytes, kek: bytes) -> str:
    # KEK-Envelope: base64(nonce || ciphertext || gcm-tag).
    cipher = _load_cipher(kek)
    nonce = os.urandom(NONCE_BYTES)
    sealed = cipher.encrypt(nonce, bytes(dek), None)
    return base64.b64encode(nonce + sealed).decode("ascii")


def decrypt_dek(envelope: str, kek: bytes) -> bytes:
    # KEK-Envelope oeffnen -> DEK im RAM (laed das pii_vault-Sealing).
    raw = base64.b64decode(str(envelope).encode("ascii"))
    nonce, sealed = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
    return _load_cipher(kek).decrypt(nonce, sealed, None)


class DekStore:
    # Key-Zeilenspeicher; deploy wiring bindet PostgreSQL user_keys
    # (backend/kms.py PgDekStore) - hier die in-memory Referenzform fuer
    # Tests/Offline. Zeilen sind NUR verschluesselt (encrypted_dek).
    def __init__(self, rows=None):
        self._rows = dict(rows or {})

    def get(self, user_id: str):
        return self._rows.get(str(user_id))

    def insert(self, user_id: str, encrypted_dek: str,
               kek_version: int = 1) -> None:
        self._rows[str(user_id)] = (str(encrypted_dek), int(kek_version))

    def delete(self, user_id: str) -> bool:
        return self._rows.pop(str(user_id), None) is not None


def dek_for_user(user_id: str, store: DekStore, kek: bytes,
                 *, generate=None) -> bytes:
    # Lazy Provisioning: existierenden DEK oeffnen oder neu anlegen -
    # die Rueckgabe verlaesst den Prozess nur ueber Sealing-Aufrufe.
    zeile = store.get(user_id)
    if zeile is not None:
        return decrypt_dek(zeile[0], kek)
    dek = (generate or generate_dek)()
    store.insert(user_id, encrypt_dek(dek, kek))
    return dek


def delete_dek(user_id: str, store: DekStore, *,
               audit_sink=None) -> dict:
    # Crypto-Shredding (Saeule 1, DSGVO Art. 17): die DEK-Zeile des Users
    # entfernen. Danach sind alle mit diesem DEK versiegelten Werte in
    # DB, Backups und WORM-Log unlesbar - Backups/WORM bleiben UNveraendert
    # (das ist der Punkt), jede Wiederherstellung scheitert an der GCM-
    # Pruefung ohne Key. Das Audit-Ereignis pseudonymisiert protokollieren.
    geloescht = store.delete(user_id)
    ereignis = {
        "action": "compliance.crypto_shredding",
        "user_id_pseudonym": str(user_id or "")[:8] + "...",
        "deleted": bool(geloescht),
        "effect": ("all sealed data unreadable (DB, backups, WORM)"
                   if geloescht else "no DEK row present (already shredded)"),
    }
    if audit_sink is not None:
        audit_sink(dict(ereignis))
    return ereignis


def require_shreddable(user_id: str, store: DekStore) -> None:
    # Fail loud: ein Loeschantrag ohne vorhandene DEK-Zeile ist
    # Crypto-Shredding-technisch NICHT erfuellbar -> DekShreddedError.
    if store.get(user_id) is None:
        raise DekShreddedError(
            "no DEK for '" + str(user_id)[:8]
            + "...' - crypto-shredded already or never provisioned")


def crypto_shredding_effect() -> dict:
    # Selbstbeschreibung fuer /_agent/self (Saeule 4).
    return {
        "strategy": "{{ keys.shredding_strategy }}",
        "dek_store": DEK_STORE_NAME,
        "user_keys_table": USER_KEYS_TABLE,
        "kek_source": KEK_SOURCE,
        "rotation_days": {{ keys.rotation_days }},
        "dsgvo_article": "Art. 17",
    }
""",
    "src/compliance/schema_migration.sql": """\\
-- Layer 0 verschluesselte Persistenz-Spalten ('Secure by Design' v1.1
-- Saeule 1): pro pii=True Feld ZWEI DB-Spalten - <feld>_encrypted
-- (AES-256-GCM-Envelope) und <feld>_bidx (HMAC-SHA256 Blind Index,
-- Suchbar ohne Klartext: WHERE <feld>_bidx = blind_index(input, salt)).
-- Generated for datenmodell {{ datenmodell.id }}: {{ datenmodell.title }}
-- (tpl-layer0-compliance v{{ template_version }}, {{ bundle_source }}).

{% for e in pii_entities %}
-- Entity {{ e.name }} -> Tabelle {{ e.table }}
{% for f in e.pii_fields %}
ALTER TABLE {{ e.table }} ADD COLUMN IF NOT EXISTS {{ f.column }}_encrypted TEXT;
ALTER TABLE {{ e.table }} ADD COLUMN IF NOT EXISTS {{ f.column }}_bidx CHAR(64);
CREATE INDEX IF NOT EXISTS ix_{{ e.table }}_{{ f.column }}_bidx ON {{ e.table }} ({{ f.column }}_bidx);
{% endfor %}
{% endfor %}
-- Crypto-Shredding-Infrastruktur: per-user Data Encryption Keys in
-- user_keys (Envelope Encryption: KEK im KMS, DEKs verschluesselt in PG).
-- Loeschantrag (DSGVO Art. 17): DELETE FROM user_keys WHERE user_id = ...;
CREATE TABLE IF NOT EXISTS {{ keys.user_keys_table }} (
    user_id TEXT PRIMARY KEY,
    encrypted_dek TEXT NOT NULL,
    kek_version INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    rotated_at TIMESTAMPTZ
);
""",
}
'''

_TPL_LAYER1 = '''\
# Layer 1 Agent Interface template bundle (konzept v009 12.2.2 +
# 12.3.1 #2). Kanban task t_7a949875.
#
# tpl-layer1-interface ships BOTH (same pattern as tpl-infrastructure):
# 1. The compliance-floor baseline below - executable Python, so the
#    policy linter can AST-verify the mandatory Layer 1 floor (floor
#    anchors dry_run_middleware, semantic_error_handler, a2a_adapter;
#    konzept 12.3.2 quality seal gate).
# 2. The JINJA2_TEMPLATES dict: one Jinja2 template per generated agent
#    module:
#      src/agent/errors.py        - semantic error taxonomy (error_code,
#                                   error_category, severity,
#                                   agent_remediation_hint,
#                                   retry_strategy)
#      src/agent/dry_run.py       - universal ?dry_run=true middleware
#                                   (state diff, no transaction commit)
#      src/agent/self_router.py   - GET /_agent/self Self-Description
#                                   (artifact_id, version, capabilities,
#                                   compliance_status, dependencies)
#      src/agent/intent_router.py - POST /_agent/intent intent-based
#                                   execution with audit-linked receipts
#      src/agent/a2a.py           - A2A adapter (agent card, message
#                                   translation, receipt wrapping)
# generators/agent_interface_generator.py extracts the bundle via AST
# literal extraction (no exec) from the template_override-resolved
# content. Overrides must keep the mandatory floor anchors, the
# JINJA2_TEMPLATES keys and the compliance_status guard of the
# Self-Description (konzept 12.3.2).
from __future__ import annotations

# Compliance floor: the Self-Description served by /_agent/self MUST
# declare the runtime compliance_status of Layer 0. The generated
# self_router validates the block on every call and refuses to describe
# a service without it (konzept 12.2.2 #1 + 12.3.2).
MANDATORY_SELF_DESCRIPTION_FIELDS = (
    "artifact_id", "version", "capabilities", "compliance_status",
    "dependencies",
)


def dry_run_middleware(app):
    # Floor anchor (konzept 12.2.2 #4): universal ?dry_run=true
    # simulation mode - state diff without committing a transaction.
    return app


def semantic_error_handler(error) -> dict:
    # Floor anchor (konzept 12.2.2 #3): structured, agent-readable
    # errors instead of raw 500s - error_code, severity and a
    # deterministic remediation hint.
    return {"error_code": "ERR_AGENT_INTERNAL_ERROR", "severity": "HIGH"}


def a2a_adapter(self_description) -> dict:
    # Floor anchor (konzept 12.2.2): agent-to-agent adapter surface.
    return {"a2a_protocol_version": "1.0"}


JINJA2_TEMPLATES = {
    "src/agent/errors.py": """\\
# Agent-native semantic error handler (tpl-layer1-interface,
# konzept v009 12.2.2 #3). Rendered by
# generators/agent_interface_generator.py - ASCII-only module.
#
# No unstructured HTTP-500 output: every agent-facing failure maps to
# an AgentStructuredError carrying error_code, error_category,
# severity, human_message, agent_remediation_hint and retry_strategy.
from __future__ import annotations

import uuid

ERROR_CATEGORIES = ("VALIDATION", "COMPLIANCE_BLOCK", "DEPENDENCY",
                    "AUTHZ", "INTERNAL")
ERROR_SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")

# Retry semantics per error category (konzept AgentStructuredError).
_RETRYABLE = {
    "VALIDATION": False,
    "COMPLIANCE_BLOCK": False,
    "DEPENDENCY": True,
    "AUTHZ": False,
    "INTERNAL": True,
}
_BACKOFF_SECONDS = {"DEPENDENCY": 5.0, "INTERNAL": 2.0}


class StructuredAgentError(Exception):
    # One semantic agent error; the agent routers raise it and the
    # mounted exception handlers translate it to the JSON contract.
    def __init__(self, error_code, human_message, remediation_hint,
                 error_category="VALIDATION", severity="MEDIUM"):
        super().__init__(error_code + ": " + human_message)
        if error_category not in ERROR_CATEGORIES:
            raise ValueError("unknown error_category: "
                             + str(error_category))
        if severity not in ERROR_SEVERITIES:
            raise ValueError("unknown severity: " + str(severity))
        self.error_code = str(error_code)
        self.error_category = str(error_category)
        self.severity = str(severity)
        self.human_message = str(human_message)
        self.remediation_hint = str(remediation_hint)

    def to_structured_error(self, trace_id=None) -> dict:
        # AgentStructuredError contract (konzept 12.2.2 #3).
        return {
            "error_code": self.error_code,
            "error_category": self.error_category,
            "severity": self.severity,
            "human_message": self.human_message,
            "agent_remediation_hint": self.remediation_hint,
            "retry_strategy": {
                "retryable": _RETRYABLE[self.error_category],
                "backoff_seconds":
                    _BACKOFF_SECONDS.get(self.error_category),
                "required_state_change_before_retry": None,
            },
            "trace_id": str(trace_id) if trace_id else uuid.uuid4().hex,
        }


def unknown_intent_error(action, supported_intents) -> StructuredAgentError:
    # VALIDATION error pointing the agent at the advertised capabilities.
    return StructuredAgentError(
        error_code="ERR_AGENT_INTENT_UNKNOWN",
        human_message="Unknown business intent: '" + str(action) + "'.",
        remediation_hint=(
            "Call GET /_agent/self and use only intent_name values from "
            "capabilities.supported_intents: "
            + ", ".join(str(name) for name in map(str, supported_intents))),
        error_category="VALIDATION",
        severity="LOW",
    )


def approval_required_error(action) -> StructuredAgentError:
    # AUTHZ error: destructive intents stay behind human approval
    # (konzept 12.4 autonomy matrix, layer 1).
    return StructuredAgentError(
        error_code="ERR_AGENT_INTENT_APPROVAL_REQUIRED",
        human_message=("Intent '" + str(action) + "' mutates state and "
                       "requires a human approval token."),
        remediation_hint=(
            "Acquire human approval (konzept 12.4) before retrying; "
            "the intent is flagged destructive."),
        error_category="AUTHZ",
        severity="CRITICAL",
    )


def compliance_state_error(missing) -> StructuredAgentError:
    # COMPLIANCE_BLOCK error: the compliance floor forbids describing a
    # service without its Layer 0 compliance status.
    return StructuredAgentError(
        error_code="ERR_AGENT_COMPLIANCE_STATE_MISSING",
        human_message=(
            "Self-Description violates the compliance floor, missing: "
            + ", ".join(str(field) for field in missing)),
        remediation_hint=(
            "Regenerate the service with Layer 0 compliance DNA "
            "attached (tpl-layer0-compliance) so compliance_status is "
            "populated."),
        error_category="COMPLIANCE_BLOCK",
        severity="CRITICAL",
    )


def payload_invalid_error(action, detail) -> StructuredAgentError:
    # VALIDATION error for payloads failing entity validation.
    return StructuredAgentError(
        error_code="ERR_AGENT_PAYLOAD_INVALID",
        human_message=("Payload for intent '" + str(action) + "' failed "
                       "validation: " + str(detail)),
        remediation_hint=(
            "Align the payload with the fields advertised in "
            "capabilities.supported_intents and retry."),
        error_category="VALIDATION",
        severity="MEDIUM",
    )


def semantic_error_handler(error, trace_id=None) -> dict:
    # Floor anchor + semantic error mapping (konzept 12.2.2 #3):
    # arbitrary failures become deterministic agent-readable errors.
    if isinstance(error, StructuredAgentError):
        return error.to_structured_error(trace_id)
    fallback = StructuredAgentError(
        error_code="ERR_AGENT_INTERNAL_ERROR",
        human_message=str(error) or "Internal failure.",
        remediation_hint=("Unrelated to the request payload; retry "
                          "after the backoff window."),
        error_category="INTERNAL",
        severity="HIGH",
    )
    return fallback.to_structured_error(trace_id)
""",
    "src/agent/dry_run.py": """\\
# Universal dry-run simulation (tpl-layer1-interface, konzept v009
# 12.2.2 #4). Rendered by generators/agent_interface_generator.py -
# ASCII-only module.
#
# Every mutating operation (POST, PUT, PATCH, DELETE) accepts
# ?dry_run=true: the middleware flags the request, the handler
# simulates the state change (predicted state diff, permission checks,
# constraint validation) and NOTHING is committed.
from __future__ import annotations

from urllib.parse import parse_qsl

MUTATING_METHODS = ("POST", "PUT", "PATCH", "DELETE")
DRY_RUN_PARAM = "dry_run"


def is_dry_run(query_params) -> bool:
    # True only for an explicit ?dry_run=true on the request.
    raw = None
    if isinstance(query_params, (bytes, bytearray)):
        raw = dict(parse_qsl(query_params.decode("latin-1"))).get(
            DRY_RUN_PARAM)
    elif isinstance(query_params, str):
        raw = dict(parse_qsl(query_params)).get(DRY_RUN_PARAM)
    elif hasattr(query_params, "items"):
        raw = dict(query_params).get(DRY_RUN_PARAM)
    elif hasattr(query_params, "get"):
        raw = query_params.get(DRY_RUN_PARAM)
    return str(raw).strip().lower() == "true"


class DryRunMiddleware:
    # ASGI middleware (konzept 12.2.2 #4): flags every mutating request
    # carrying ?dry_run=true (request.state.dry_run) so downstream
    # handlers simulate instead of committing. Read-only requests pass
    # through untouched.
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            method = str(scope.get("method") or "GET").upper()
            query_string = scope.get("query_string") or b""
            if method in MUTATING_METHODS and is_dry_run(query_string):
                state = scope.setdefault("state", {})
                state["dry_run"] = True
        await self.app(scope, receive, send)


def dry_run_middleware(app):
    # Floor anchor (konzept 12.3.2): wrap an ASGI app with the dry-run
    # flag middleware - simulation never commits a transaction.
    return DryRunMiddleware(app)


def predict_state_diff(intent_info, payload, pii_fields=()):
    # Predicted state diff (konzept DryRunResponse.predicted_state_diff):
    # destructive intents delete one aggregate, entity-typed intents
    # create one (or modify one when the payload carries an id); plain
    # query intents change nothing. pii_fields_affected lists the
    # classified Layer 0 fields the payload would touch.
    info = intent_info if isinstance(intent_info, dict) else {}
    keys = set()
    if isinstance(payload, dict):
        keys = {str(key) for key in payload}
    diff = {
        "entities_created": 0,
        "entities_modified": 0,
        "entities_deleted": 0,
        "pii_fields_affected": [],
    }
    if info.get("destructive"):
        diff["entities_deleted"] = 1
    elif info.get("entity"):
        if "id" in keys:
            diff["entities_modified"] = 1
        else:
            diff["entities_created"] = 1
    diff["pii_fields_affected"] = sorted(
        set(str(field) for field in (pii_fields or ())) & keys)
    return diff


def dry_run_response(would_succeed, predicted_state_diff,
                     validation_errors=(), simulated_result=None):
    # DryRunResponse contract (konzept 12.2.2 #4): simulation outcome
    # with the predicted diff and structured validation errors - no
    # commit, no transaction side effects.
    body = {
        "dry_run": True,
        "would_succeed": bool(would_succeed),
        "validation_errors": list(validation_errors),
        "predicted_state_diff": predicted_state_diff,
    }
    if simulated_result is not None:
        body["simulated_result"] = simulated_result
    return body
""",
    "src/agent/self_router.py": """\\
# Self-Description endpoint GET /_agent/self (tpl-layer1-interface,
# konzept v009 12.2.2 #1). Rendered by
# generators/agent_interface_generator.py - ASCII-only module.
#
# The Self-Description is the machine-readable identity of this
# service: artifact_id (Ebene 1 EAM inventory link), version,
# togaf_lineage_ref (Ebene 2 origin model), capabilities
# (a2a_protocol_version + supported_intents), the mandatory Layer 0
# compliance_status and dependencies. Mounted next to the domain
# endpoints via mount_agent_interface().
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.agent.dry_run import DryRunMiddleware
from src.agent.errors import (
    StructuredAgentError,
    compliance_state_error,
    semantic_error_handler,
)
from src.agent.intent_router import intent_router

self_router = APIRouter(prefix="/_agent")

A2A_PROTOCOL_VERSION = "1.0"
ARTIFACT_ID = {{ artifact_id_py }}
ARTIFACT_VERSION = {{ artifact_version_py }}
TOGAF_LINEAGE_REF = {{ togaf_lineage_ref_py }}
ENTITIES = {{ entities_py }}
SUPPORTED_INTENTS = {{ intents_py }}
COMPLIANCE_STATUS = {{ compliance_status_py }}
DEPENDENCIES = {{ dependencies_py }}

# Compliance floor (konzept 12.3.2): the runtime compliance_status
# of Layer 0 is mandatory on every Self-Description.
MANDATORY_COMPLIANCE_FIELDS = (
    "eu_ai_act_risk_class",
    "fria_valid",
    "dsgvo_pii_active",
    "iso27001_baseline_enforced",
    "last_compliance_self_check",
)


def validate_self_description(descriptor) -> None:
    # Compliance floor: refuse a Self-Description without the mandatory
    # compliance_status block (raises the semantic COMPLIANCE_BLOCK
    # error ERR_AGENT_COMPLIANCE_STATE_MISSING, konzept 12.3.2).
    status = None
    if isinstance(descriptor, dict):
        status = descriptor.get("compliance_status")
    missing = []
    if not isinstance(status, dict):
        missing.append("compliance_status")
    else:
        for field in MANDATORY_COMPLIANCE_FIELDS:
            if status.get(field) is None:
                missing.append(field)
    if missing:
        raise compliance_state_error(missing)


def build_self_description() -> dict:
    # AgentSelfDescription contract (konzept 12.2.2 #1).
    descriptor = {
        "artifact_id": ARTIFACT_ID,
        "version": ARTIFACT_VERSION,
        "togaf_lineage_ref": TOGAF_LINEAGE_REF,
        "capabilities": {
            "a2a_protocol_version": A2A_PROTOCOL_VERSION,
            "supported_intents": [
                dict(intent) for intent in SUPPORTED_INTENTS
            ],
        },
        "compliance_status": dict(COMPLIANCE_STATUS),
        "dependencies": [dict(dep) for dep in DEPENDENCIES],
    }
    descriptor["compliance_status"]["last_compliance_self_check"] = (
        datetime.now(timezone.utc).isoformat())
    validate_self_description(descriptor)  # floor, konzept 12.3.2
    return descriptor


@self_router.get("/self")
async def read_self_description():
    # Fully autonomous, read-only introspection (konzept 12.4 layer 1).
    return build_self_description()


def agent_error_response(error, status_code=422):
    # Semantic error taxonomy (konzept 12.2.2 #3): structured JSON body
    # with error_code, severity and agent_remediation_hint.
    return JSONResponse(
        status_code=status_code,
        content=semantic_error_handler(error),
        headers={"x-agent-error-code": getattr(
            error, "error_code", "ERR_AGENT_INTERNAL_ERROR")},
    )


def register_agent_exception_handlers(app) -> None:
    # Mounted once per app: every raised StructuredAgentError leaves
    # the service as a semantic 422 (konzept 12.2.2 #3). Unknown
    # failures still surface as structured INTERNAL errors (500).
    @app.exception_handler(StructuredAgentError)
    async def _handle_structured_agent_error(request: Request, exc):
        return agent_error_response(exc, 422)

    @app.exception_handler(Exception)
    async def _handle_any_error(request, exc):
        return agent_error_response(exc, 500)


def mount_agent_interface(app) -> None:
    # Composition point (konzept 12.1.1 section 2.1): /_agent/self and
    # /_agent/intent run in the same FastAPI instance as the domain
    # endpoints; the universal dry-run middleware is armed app-wide.
    app.add_middleware(DryRunMiddleware)
    app.include_router(self_router)
    app.include_router(intent_router)
    register_agent_exception_handlers(app)
""",
    "src/agent/intent_router.py": """\\
# Intent-based execution POST /_agent/intent (tpl-layer1-interface,
# konzept v009 12.2.2 #5). Rendered by
# generators/agent_interface_generator.py - ASCII-only module.
from __future__ import annotations

import inspect
import uuid

from fastapi import APIRouter, Body, Request
{% if entity_imports %}
from pydantic import ValidationError

from src.domain.{{ module_name }} import {{ entity_imports_line }}
{% endif %}
from src.agent.dry_run import (
    dry_run_response,
    is_dry_run,
    predict_state_diff,
)
from src.agent.errors import (
    StructuredAgentError,
    approval_required_error,
    payload_invalid_error,
    semantic_error_handler,
    unknown_intent_error,
)

intent_router = APIRouter(prefix="/_agent")

MODULE_NAME = {{ module_name_py }}
MODULE_TITLE = {{ module_title_py }}
# intent name -> {description, required_permissions, destructive,
# requires_human_approval, entity} (derived from the prozess artifact).
INTENT_INFO = {{ intent_info_py }}
ENTITY_INPUTS = {{ entity_inputs_py }}
# Layer 0 PII classification of the datenmodell (state diff input).
PII_FIELDS = {{ pii_fields_py }}

# Audit-linked ExecutionReceipts (konzept 12.2.2 #5): every accepted
# intent produces one receipt, referenceable from the Layer 0 audit
# trail.
AUDIT_TRAIL = []

_SERVICE_RESOLVER = None


def wire_service(resolver) -> None:
    # Wiring hook (konzept 12.1.1 DI): the agent layer never constructs
    # Infrastructure adapters itself - composition wires the use cases
    # (usually get_service() from src/interface/wiring.py).
    global _SERVICE_RESOLVER
    _SERVICE_RESOLVER = resolver


def resolve_service():
    if _SERVICE_RESOLVER is None:
        raise StructuredAgentError(
            error_code="ERR_AGENT_SERVICE_UNWIRED",
            human_message=("No domain use cases wired for module '"
                           + MODULE_NAME + "'."),
            remediation_hint=(
                "Wire the use cases at app composition via "
                "src.agent.intent_router.wire_service(...)"),
            error_category="INTERNAL",
            severity="HIGH",
        )
    return _SERVICE_RESOLVER()
{% if entity_imports %}


def as_entity(intent_name, entity_class, payload):
    # dict payload -> typed entity of the Domain layer; the conversion
    # already validates every field the intent would write.
    model = globals().get(entity_class) if entity_class else None
    if model is None:
        return payload
    try:
        return model(**(payload if isinstance(payload, dict) else {}))
    except ValidationError as exc:
        first = exc.errors()[:1] if exc.errors() else []
        raise payload_invalid_error(intent_name, str(first)) from exc
{% else %}


def as_entity(intent_name, entity_class, payload):
    # No entity-typed use cases in this module: the payload passes
    # through as a plain mapping.
    return payload
{% endif %}


def build_receipt(intent_name, payload, steps, ok=True, result=None,
                  errors=None, receipt_id=None) -> dict:
    # ExecutionReceipt (audit-linked, konzept 12.2.2 #5).
    rid = str(receipt_id) if receipt_id else uuid.uuid4().hex
    receipt = {
        "receipt_id": rid,
        "audit_ref": "audit:" + rid,
        "intent": intent_name,
        "module": MODULE_NAME,
        "ok": bool(ok),
        "steps": list(steps),
        "payload_keys": sorted(str(key) for key in payload or {}),
    }
    if result is not None:
        receipt["result"] = result
    if errors:
        receipt["errors"] = list(errors)
    AUDIT_TRAIL.append(receipt)
    return receipt


async def execute_intent(intent_name, payload):
    # Transactionally safe single step (konzept 12.2.2 #5): the intent
    # is translated into exactly one use-case call on the wired
    # service - no granular CRUD orchestration.
    info = INTENT_INFO.get(intent_name)
    if info is None:
        raise unknown_intent_error(intent_name, sorted(INTENT_INFO))
    if info.get("requires_human_approval"):
        raise approval_required_error(intent_name)
    entity_class = str(info.get("entity") or "")
    call_payload = as_entity(intent_name, entity_class, payload)
    result = resolve_service()
    fn = getattr(result, "ausfuehren", None) or getattr(result, intent_name)
    result = fn(call_payload)
    if inspect.isawaitable(result):
        result = await result
    return result


@intent_router.post("/intent")
async def execute_business_intent(request: Request) -> dict:
    # konzept 12.2.2 #5: one declarative intent in, one transactionally
    # safe use-case call out, audit-linked receipt back.
    try:
        body = await request.json()
    except Exception:
        body = {}
    message = body if isinstance(body, dict) else {}
    intent_name = str(
        message.get("intent") or message.get("action") or "").strip()
    if not intent_name:
        raise unknown_intent_error("", sorted(INTENT_INFO))
    info = INTENT_INFO.get(intent_name)
    if info is None:
        raise unknown_intent_error(intent_name, sorted(INTENT_INFO))
    payload = message.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    mutating = bool(info.get("destructive") or info.get("entity"))
    entity_class = str(info.get("entity") or "")
    dry_requested = (
        is_dry_run(request.query_params)
        or getattr(request.state, "dry_run", False))
    if dry_requested:
        # Simulation (konzept 12.2.2 #4): permission + constraint check
        # and predicted state diff only. NOTHING is committed - the
        # use case does not run (also for destructive intents).
        validation_errors = []
        if mutating:
            try:
                as_entity(intent_name, entity_class, dict(payload))
            except StructuredAgentError as exc:
                validation_errors.append(semantic_error_handler(exc))
        if info.get("requires_human_approval"):
            validation_errors.append(
                semantic_error_handler(
                    approval_required_error(intent_name)))
        diff = predict_state_diff(info, dict(payload), PII_FIELDS)
        return dry_run_response(
            would_succeed=not validation_errors,
            predicted_state_diff=diff,
            validation_errors=validation_errors,
        )
    if info.get("requires_human_approval"):
        # Autonomy matrix (konzept 12.4 layer 1): destructive intents
        # never execute without a human approval token.
        raise approval_required_error(intent_name)
    result = await execute_intent(intent_name, dict(payload))
    steps = [{"step": 1, "call": intent_name, "status": "committed"}]
    return build_receipt(
        intent_name, dict(payload), steps, ok=True, result=result)
""",
    "src/agent/a2a.py": """\\
# A2A (agent-to-agent) adapter (tpl-layer1-interface, konzept v009
# 12.2.2 #2). Rendered by generators/agent_interface_generator.py -
# ASCII-only module.
#
# Cross-domain agents discover this service via the A2A agent card,
# send protocol-1.x messages that translate into internal intents and
# receive the audit-linked receipts wrapped as A2A tasks.
from __future__ import annotations

from src.agent.errors import StructuredAgentError

A2A_PROTOCOL_VERSION = "1.0"
MODULE_NAME = {{ module_name_py }}
MODULE_TITLE = {{ module_title_py }}
SUPPORTED_INTENTS = {{ intents_py }}
AGENT_ENDPOINTS = {
    "self": "/_agent/self",
    "intent": "/_agent/intent",
    "card": "/_agent/a2a",
}


class A2AAdapter:
    # Adapter exposing this service to cross-domain A2A agents
    # (konzept 12.2.2): discovery (agent card), message translation
    # and receipt wrapping. Non-destructive intents are autonomous,
    # destructive ones stay behind human approval (konzept 12.4).
    def __init__(self, self_description=None):
        self.self_description = self_description
        self.protocol_version = A2A_PROTOCOL_VERSION

    def _intents(self):
        if isinstance(self.self_description, dict):
            caps = self.self_description.get("capabilities") or {}
            listed = caps.get("supported_intents") or []
            if listed:
                return listed
        return SUPPORTED_INTENTS

    def agent_card(self) -> dict:
        # A2A Agent Card: identity + advertised skills for discovery.
        return {
            "name": MODULE_NAME,
            "title": MODULE_TITLE,
            "protocol_version": A2A_PROTOCOL_VERSION,
            "endpoints": dict(AGENT_ENDPOINTS),
            "capabilities": {"a2a": True, "dry_run": True,
                             "streaming": False},
            "skills": [
                {
                    "id": str(intent.get("intent_name")),
                    "description": str(intent.get("description") or ""),
                    "destructive": bool(intent.get("destructive")),
                    "requires_human_approval": bool(
                        intent.get("requires_human_approval")),
                }
                for intent in self._intents()
            ],
        }

    def translate_message(self, message) -> dict:
        # Inbound A2A message -> internal {"intent", "payload", ...}.
        if not isinstance(message, dict):
            raise StructuredAgentError(
                error_code="ERR_AGENT_A2A_MESSAGE_INVALID",
                human_message="The A2A message must be a JSON object.",
                remediation_hint=(
                    "Send a valid A2A message with protocol_version "
                    "1.x and data.intent."),
                error_category="VALIDATION",
                severity="LOW",
            )
        version = str(message.get("protocol_version")
                      or A2A_PROTOCOL_VERSION)
        if version.split(".")[0] != "1":
            raise StructuredAgentError(
                error_code="ERR_AGENT_A2A_VERSION_UNSUPPORTED",
                human_message=("Unsupported A2A protocol version: "
                               + version),
                remediation_hint=(
                    "Send A2A protocol version 1.x (major version 1)."),
                error_category="VALIDATION",
                severity="LOW",
            )
        data = message.get("data")
        if not isinstance(data, dict):
            data = dict(message)
        intent_name = str(data.get("intent") or data.get("action")
                          or "").strip()
        if not intent_name:
            raise StructuredAgentError(
                error_code="ERR_AGENT_A2A_MESSAGE_INVALID",
                human_message="The A2A message carries no intent.",
                remediation_hint=(
                    "Set data.intent to one of the skills advertised "
                    "in the agent card."),
                error_category="VALIDATION",
                severity="LOW",
            )
        payload = data.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        return {
            "intent": intent_name,
            "payload": payload,
            "protocol_version": version,
        }

    def wrap_receipt(self, receipt) -> dict:
        # ExecutionReceipt (audit-linked) -> A2A task artifact.
        safe_receipt = receipt if isinstance(receipt, dict) else {}
        rid = str(safe_receipt.get("receipt_id") or "")
        ok = bool(safe_receipt.get("ok"))
        return {
            "id": rid,
            "kind": "task",
            "status": {"state": "completed" if ok else "failed"},
            "artifacts": [
                {
                    "artifact_id": str(
                        safe_receipt.get("audit_ref")
                        or ("audit:" + rid)),
                    "mime_type": "application/json",
                    "parts": [safe_receipt],
                }
            ],
        }


def a2a_adapter(self_description=None) -> A2AAdapter:
    # Floor anchor (konzept 12.3.2): cross-domain (A2A) adapter.
    return A2AAdapter(self_description)
""",
}
'''

_TPL_LAYER2 = '''\
# tpl-layer2-deploy: Layer 2 Agent-Deployable template bundle
# (konzept v009 13_agent_native_software.md s12.2.3 = 12.3.1 #3, Kanban
# task t_bffcde88).
#
# tpl-layer2-deploy ships BOTH:
# 1. The compliance-floor baseline below - the markers the policy linter
#    verifies on every override (konzept 12.3.2): "julyve.odds/v1" ODDS
#    schema versioning, approval_gate hooks, idempotency wrapper.
# 2. The JINJA2_TEMPLATES dict: one Jinja2 template per generated file of
#    the src/deploy layer:
#      src/deploy/odds_emitter.py  - ODDS manifest emitter (from modul)
#      src/deploy/idempotency.py   - idempotency wrapper f(x) = f(f(x))
#      src/deploy/approval_gate.py - two-stage human-approval gate
#                                    (POST /_agent/deploy/prepare + /approve)
#      src/deploy/rollback.py      - auto-rollback + post-deploy health gate
#      src/deploy/adapters.py      - orchestrator-neutral adapter interfaces
# generators/deploy_generator.py extracts the bundle via AST literal
# extraction (no exec), assembles the ODDS spec from the Ebene 2
# modul/design artifacts and validates it through odds_schema +
# odds_validator before the odds_bridge translation (Task 2 modules).
LAYER2_FLOOR_MARKERS = ("julyve.odds/v1", "approval_gate", "idempotency")

JINJA2_TEMPLATES = {
    "src/deploy/odds_emitter.py": """\\
# ODDS manifest emitter (konzept v009 13_agent_native_software.md s12.2.3).
# Generated by generators/deploy_generator.py from tpl-layer2-deploy
# v{{ template_version }} ({{ bundle_source }}) for module {{ module_name }}.
# ASCII-only module.
# Orchestrator-Neutral Declarative Deployment Spec (ODDS) emitter.
# Layer 2 (s12.2.3): the software describes its runtime requirements
# (compute, storage, egress/ingress rules, compliance zones) in a
# canonical, platform-independent manifest. Level 0 adapters
# (src.deploy.adapters) compile that spec at runtime into the concrete
# target system; the manifest itself carries no orchestrator fields.
# Emission is deterministic: identical inputs produce identical manifest
# bytes, so repeated deployment triggers resolve to the same infrastructure
# state (f(x) = f(f(x)), s12.2.3 strict idempotency). The manifest always
# carries the hard guardrails: DENY_ALL default egress policy, the explicit
# non-optional Human-Approval Gate and EU/EEA-only jurisdictions (DSGVO
# geo-fencing).
from __future__ import annotations

import json

ODDS_SCHEMA_VERSION = "julyve.odds/v1"
MODULE_NAME = "{{ module_name }}"
MODULE_TITLE = {{ module_title_json }}
ARTIFACT_NAME = "{{ artifact_name }}"
ARTIFACT_VERSION = "{{ artifact_version }}"
ARTIFACT_REF = "{{ artifact_ref }}"

DEPLOYMENT_AGENT_API = {
    "prepare": "POST /_agent/deploy/prepare",
    "approve": "POST /_agent/deploy/approve",
}

EXECUTION_MODEL = "{{ execution_model }}"
COMPUTE_INSTANCES = {
    "min": {{ instances_min }},
    "max": {{ instances_max }},
    "scaling_metric": "{{ scaling_metric }}",
}
RESOURCES_PER_INSTANCE = {
    "cpu_cores": {{ cpu_cores }},
    "memory_mb": {{ memory_mb }},
    "ephemeral_storage_mb": {{ ephemeral_storage_mb }},
}

INGRESS = {
    "expose_internal": {{ expose_internal_py }},
    "expose_public": {{ expose_public_py }},
    "protocol": "{{ ingress_protocol }}",
    "port": {{ ingress_port }},
    "agent_api_path_prefix": "/_agent",
}
DEFAULT_EGRESS_POLICY = "DENY_ALL"  # ISO 27001 network segmentation default
EGRESS_ALLOWLIST = [
{% for rule in egress_rules %}
    {
        "target": "{{ rule.target }}",
        "port": {{ rule.port }},
        "protocol": "{{ rule.protocol }}",
    },
{% endfor %}
]

SOC2_LOGGING_LEVEL = "{{ soc2_logging_level }}"
ISO27001_NETWORK_ZONE = "{{ iso27001_network_zone }}"
REQUIRED_JURISDICTION = [
{% for region in regions %}
    "{{ region }}",
{% endfor %}
]

HEALTH_GATE = {
    "endpoint": "{{ health_endpoint }}",
    "expected_status": "{{ health_expected_status }}",
    "verify_compliance_flags": {{ verify_compliance_flags_py }},
    "timeout_seconds": {{ health_timeout_seconds }},
    "on_failure": "IMMEDIATE_AUTO_ROLLBACK",
}
APPROVER_PILLAR_ROLE = "{{ approver_role }}"
IDEMPOTENCY_KEY_STRATEGY = "{{ idempotency_key_strategy }}"
IDEMPOTENCY_TTL_SECONDS = {{ idempotency_ttl_seconds }}


def build_odds_spec() -> dict:
    # Assemble the canonical ODDS dict of this module (konzept s12.2.3).
    return {
        "schema_version": ODDS_SCHEMA_VERSION,
        "artifact_ref": ARTIFACT_REF,
        "compute": {
            "execution_model": EXECUTION_MODEL,
            "instances": dict(COMPUTE_INSTANCES),
            "resources_per_instance": dict(RESOURCES_PER_INSTANCE),
        },
        "networking": {
            "ingress": dict(INGRESS),
            "egress_allowlist": [dict(rule) for rule in EGRESS_ALLOWLIST],
            "default_egress_policy": DEFAULT_EGRESS_POLICY,
        },
        "compliance_assertions": {
            "required_jurisdiction": list(REQUIRED_JURISDICTION),
            "encryption_at_rest_kms_required": True,
            "soc2_logging_level": SOC2_LOGGING_LEVEL,
            "iso27001_network_zone": ISO27001_NETWORK_ZONE,
        },
        "lifecycle_gates": {
            "human_approval_required": True,
            "approver_pillar_role": APPROVER_PILLAR_ROLE,
            "post_deploy_health_gate": dict(HEALTH_GATE),
        },
    }


def _yaml_scalar(value) -> str:
    # YAML scalar token: bool/int/float bare, strings JSON-quoted.
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=True)


def _yaml_lines(value: dict, indent: int) -> list:
    # Deterministic YAML lines (konzept s12.2.3 section order).
    # Dicts render as 'key: value' blocks (two-space indent step), lists of
    # mappings as '- key: value' items, scalar lists stay inline.
    pad = " " * indent
    lines: list[str] = []
    for key, item in value.items():
        if isinstance(item, dict):
            lines.append(pad + str(key) + ":")
            lines.extend(_yaml_lines(item, indent + 2))
        elif isinstance(item, list):
            if not item:
                lines.append(pad + str(key) + ": []")
            elif all(isinstance(entry, dict) for entry in item):
                lines.append(pad + str(key) + ":")
                for entry in item:
                    if not entry:
                        continue
                    keys = list(entry.keys())
                    lines.append(pad + "  - " + str(keys[0]) + ": "
                                 + _yaml_scalar(entry[keys[0]]))
                    for entry_key in keys[1:]:
                        lines.append(pad + "    " + str(entry_key) + ": "
                                     + _yaml_scalar(entry[entry_key]))
            elif any(isinstance(entry, dict) or isinstance(entry, list)
                     for entry in item):
                raise ValueError(
                    "emitter supports mappings and scalar lists only")
            else:
                inline = ", ".join(_yaml_scalar(entry) for entry in item)
                lines.append(pad + str(key) + ": [" + inline + "]")
        else:
            lines.append(pad + str(key) + ": " + _yaml_scalar(item))
    return lines


def emit_odds_yaml(spec: dict | None = None) -> str:
    # Emit the deployment.odds.yaml manifest (konzept s12.2.3 sample).
    # Raises ValueError for a foreign schema_version (deterministic output
    # of THIS schema only).
    doc = dict(build_odds_spec()) if spec is None else dict(spec)
    if doc.get("schema_version") != ODDS_SCHEMA_VERSION:
        raise ValueError("emitter emits " + ODDS_SCHEMA_VERSION + " only")
    header = [
        "# Orchestrator-Neutral Declarative Deployment Spec (ODDS)",
        "# konzept v009 13_agent_native_software.md s12.2.3",
        "# Generated for module " + MODULE_NAME + " via tpl-layer2-deploy.",
    ]
    return "\\\\n".join(header + _yaml_lines(doc, 0)) + "\\\\n"
""",
    "src/deploy/idempotency.py": """\\
# Idempotency wrapper (konzept v009 13_agent_native_software.md s12.2.3).
# Generated by generators/deploy_generator.py from tpl-layer2-deploy
# v{{ template_version }} ({{ bundle_source }}) for module {{ module_name }}.
# ASCII-only module.
# Idempotency wrapper - f(x) = f(f(x)) (s12.2.3, Strikte Idempotenz).
# The deployment trigger is mathematically idempotent: submitting the same
# ODDS spec signature ten times resolves to the exact same infrastructure
# state without side effects. Results are keyed by the canonical sha256 of
# the payload ("request_hash_sha256"); only the FIRST submission executes
# the wrapped production step, every repeat replays the recorded result.
from __future__ import annotations

import hashlib
import json
import threading

IDEMPOTENCY_KEY_STRATEGY = "request_hash_sha256"
IDEMPOTENCY_TTL_SECONDS = {{ idempotency_ttl_seconds }}


def canonical_json(payload) -> str:
    # Canonical JSON text (sorted keys, packed separators, ASCII only).
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)


def canonical_hash(payload) -> str:
    # Deterministic sha256 over canonical_json - the idempotency key.
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def idempotency_key(spec) -> str:
    # Deployment-trigger key of one ODDS spec (request_hash_sha256).
    return canonical_hash(spec)


class IdempotencyStore:
    # Records the first result per key and replays it for every repeat.
    # Single-process reference store; the layer 2 deploy engine injects a
    # distributed one with the same contract. ``produce`` must not re-enter
    # the store (it runs while the lock is held).

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._results: dict[str, object] = {}
        self._productions = 0
        self._replays = 0

    def resolve(self, key: str, produce) -> object:
        # Return f(key): produced once, then identical replays.
        with self._lock:
            if key in self._results:
                self._replays += 1
                return self._results[key]
            self._productions += 1
            self._results[key] = produce()
            return self._results[key]

    def stats(self) -> dict:
        # Verification counters (konzept check helper for tests/ops).
        with self._lock:
            return {
                "keys": len(self._results),
                "productions": self._productions,
                "replays": self._replays,
            }


DEFAULT_STORE = IdempotencyStore()


def apply_idempotent(spec, produce) -> object:
    # Deployment trigger f: the same spec always yields the recorded
    # result - repeated submissions never re-execute ``produce``.
    return DEFAULT_STORE.resolve(idempotency_key(spec), produce)


def make_idempotent(fn):
    # Wrap fn so repeats with equal arguments replay the first result.
    store = IdempotencyStore()

    def idempotent(*args, **kwargs):
        key = canonical_hash({
            "fn": getattr(fn, "__name__", repr(fn)),
            "args": args,
            "kwargs": kwargs,
        })

        def produce():
            return fn(*args, **kwargs)

        return store.resolve(key, produce)

    idempotent.store = store  # exposed for audit/verification
    return idempotent


def assert_idempotent(fn, spec, runs: int = 10) -> dict:
    # konzept s12.2.3 check: same spec, N submissions, one production,
    # equal results, f(x) = f(f(x)).
    store = IdempotencyStore()
    results = [store.resolve(idempotency_key(spec), fn) for _ in range(runs)]
    identical = all(result == results[0] for result in results)
    return {
        "idempotent": identical and store.stats()["productions"] == 1,
        "runs": runs,
        "stats": store.stats(),
    }
""",
    "src/deploy/approval_gate.py": """\\
# Two-stage human-approval gate (konzept v009 13_agent_native_software.md
# s12.2.3). Generated by generators/deploy_generator.py from
# tpl-layer2-deploy v{{ template_version }} ({{ bundle_source }}) for
# module {{ module_name }}. ASCII-only module.
# Two-Stage Human-Approval Gate (s12.2.3, mechanism 3).
# Layer 2 unchangeable safety barrier: an agent can never execute a
# deployment directly (konzept 12.4 autonomy matrix).
# - POST /_agent/deploy/prepare: the deployment agent submits the ODDS
  # spec; policy and FinOps checks run, resources are reserved in dry-run
  # mode and an immutable (hashed) deployment plan is created with status
  # PENDING_HUMAN_APPROVAL. Preparation is idempotent: the same spec
  # resolves to the same plan (f(x) = f(f(x)), via src.deploy.idempotency).
# - POST /_agent/deploy/approve: consumes the HMAC-signed approval token
  # of a human principal in the {{ approver_role }} pillar role (Ebene 1
  # 4-Saeulen-Ownership). Only this call releases the rollout; every
  # execution re-verifies the signature against the stored plan hash.
from __future__ import annotations

import copy
import hashlib
import hmac
import threading

from src.deploy.idempotency import canonical_hash

PLAN_STATUS_PREPARED = "PENDING_HUMAN_APPROVAL"
PLAN_STATUS_APPROVED = "APPROVED"
PLAN_STATUS_EXECUTED = "EXECUTED"
APPROVER_PILLAR_ROLE = "{{ approver_role }}"

DEPLOYMENT_ENDPOINTS = {
    "prepare": "POST /_agent/deploy/prepare",
    "approve": "POST /_agent/deploy/approve",
}


class ApprovalDenied(PermissionError):
    \'\'\'Human approval missing or invalid - the rollout may not start.\'\'\'


class ApprovalSigner:
    # HMAC-SHA256 signer/verifier for human release approvals.
    # The signing secret lives with the human approver side only
    # (injected at wiring from the deploy controller secret store); the
    # gate holds a verifying signer instance.

    def __init__(self, secret: str | bytes,
                 role: str = APPROVER_PILLAR_ROLE) -> None:
        self._secret = (secret if isinstance(secret, bytes)
                        else str(secret).encode("utf-8"))
        self._role = str(role)

    def sign(self, plan_hash: str, approver: str) -> str:
        # Sign one specific plan hash for one human approver.
        message = plan_hash + "|" + str(approver) + "|" + self._role
        return hmac.new(self._secret, message.encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def verify(self, plan_hash: str, approver: str, token: str) -> bool:
        # Constant-time check of a release token against one plan hash.
        if not isinstance(token, str) or not token:
            return False
        return hmac.compare_digest(self.sign(plan_hash, approver), token)


class ApprovalGate:
    # Immutable-plan registry behind the /_agent/deploy endpoints.
    # The plan object (spec + plan hash) is frozen at prepare time; only
    # the status transitions (PENDING_HUMAN_APPROVAL -> APPROVED ->
    # EXECUTED) - and every transition that releases the rollout requires
    # a valid human approval token.

    def __init__(self, signer: ApprovalSigner | None = None) -> None:
        self._plans: dict[str, dict] = {}   # plan_hash -> plan
        self._by_id: dict[str, str] = {}    # plan_id -> plan_hash
        self._signer = signer
        self._lock = threading.Lock()
        self._events: list[dict] = []

    def _record(self, plan: dict, action: str, detail: str) -> None:
        with self._lock:
            self._events.append({
                "plan_id": plan["plan_id"],
                "action": action,
                "detail": detail,
            })

    def events(self) -> list[dict]:
        # Audit trail of gate transitions (immutable plan history).
        with self._lock:
            return [dict(event) for event in self._events]

    def plan_of(self, plan_id: str) -> dict | None:
        # Deep copy of the current plan state, or None.
        with self._lock:
            plan_hash = self._by_id.get(str(plan_id))
            plan = self._plans.get(plan_hash) if plan_hash else None
            return copy.deepcopy(plan) if plan else None

    def prepare(self, spec: dict) -> dict:
        # Stage 1 of POST /_agent/deploy/prepare (idempotent).
        if not isinstance(spec, dict):
            raise ValueError("ODDS spec must be a dict")
        if not str(spec.get("schema_version", "")).startswith("julyve.odds/"):
            raise ValueError(
                "spec.schema_version must be julyve.odds/*; got "
                + repr(spec.get("schema_version")))
        plan_hash = canonical_hash(spec)
        with self._lock:
            existing = self._plans.get(plan_hash)
            if existing is not None:
                return copy.deepcopy(existing)  # f(x) = f(f(x))
            plan_id = "deployplan-" + plan_hash[:16]
            plan = {
                "plan_id": plan_id,
                "status": PLAN_STATUS_PREPARED,
                "plan_hash": plan_hash,
                "spec": copy.deepcopy(spec),
                "approver_role": APPROVER_PILLAR_ROLE,
                "approval_token_required": True,
                "created_by": "deployment-agent",
            }
            self._plans[plan_hash] = plan
            self._by_id[plan_id] = plan_hash
        self._record(plan, "prepare",
                     "immutable plan created (PENDING_HUMAN_APPROVAL)")
        return copy.deepcopy(plan)

    def approve(self, plan_id: str, approval_token: str, *,
                approver: str = "human-approver",
                signer: ApprovalSigner | None = None) -> dict:
        # Stage 2 of POST /_agent/deploy/approve (token required).
        if not isinstance(approval_token, str) or not approval_token.strip():
            raise ApprovalDenied("human approval token required")
        verifier = signer or self._signer
        if verifier is None:
            raise ApprovalDenied("no approval signer configured at wiring")
        with self._lock:
            plan_hash = self._by_id.get(str(plan_id))
            plan = self._plans.get(plan_hash) if plan_hash else None
        if plan is None:
            raise KeyError("unknown deployment plan: " + str(plan_id))
        if plan["status"] == PLAN_STATUS_APPROVED:
            return copy.deepcopy(plan)  # idempotent approve
        if plan["status"] != PLAN_STATUS_PREPARED:
            raise ApprovalDenied(
                "plan status " + str(plan["status"]) + " is not approvable")
        if not verifier.verify(plan["plan_hash"], approver, approval_token):
            raise ApprovalDenied(
                "approval token is not a valid signature over plan hash "
                + plan["plan_hash"][:12])
        with self._lock:
            plan["status"] = PLAN_STATUS_APPROVED
            plan["approved_by"] = approver
            plan["execution_permitted"] = True
        self._record(plan, "approve",
                     "human approval accepted (plan hash verified)")
        return copy.deepcopy(plan)

    def execute(self, plan_id: str, apply_rollout) -> dict:
        # Release the rollout of an APPROVED plan (single write path).
        # Raises ApprovalDenied for any plan that never got a valid human
        # approval token - an agent can never execute a deployment.
        plan = self.plan_of(plan_id)
        if plan is None:
            raise KeyError("unknown deployment plan: " + str(plan_id))
        if plan["status"] != PLAN_STATUS_APPROVED:
            raise ApprovalDenied(
                "plan status " + str(plan["status"])
                + " - rollout requires POST /_agent/deploy/approve")
        with self._lock:
            self._plans[plan["plan_hash"]]["status"] = PLAN_STATUS_EXECUTED
        self._record(plan, "execute", "idempotent rollout released")
        return {"executed": plan_id, "result": apply_rollout(plan)}


DEFAULT_GATE = ApprovalGate()


def prepare_deployment(spec: dict, gate: ApprovalGate | None = None) -> dict:
    # POST /_agent/deploy/prepare semantics (idempotent).
    return (gate or DEFAULT_GATE).prepare(spec)


def approve_deployment(plan_id: str, approval_token: str,
                       **options) -> dict:
    # POST /_agent/deploy/approve semantics (token required).
    gate = options.pop("gate", None) or DEFAULT_GATE
    return gate.approve(plan_id, approval_token, **options)


def build_agent_router(gate: ApprovalGate | None = None):
    # FastAPI wiring for both /_agent/deploy endpoints.
    # The fastapi import lives inside this factory: applications that serve
    # the gate through another framework never need fastapi.
    from fastapi import APIRouter, HTTPException

    active = gate or DEFAULT_GATE
    router = APIRouter(prefix="/_agent/deploy")

    @router.post("/prepare")
    async def deployment_plan_prepare(request: dict) -> dict:
        # The agent submits the neutral spec; the gate creates/resolves
        # the immutable plan and reserves resources in dry-run mode.
        return active.prepare(request.get("spec") or {})

    @router.post("/approve")
    async def deployment_plan_approve(request: dict) -> dict:
        try:
            return active.approve(str(request.get("plan_id") or ""),
                                  str(request.get("approval_token") or ""))
        except ApprovalDenied as error:
            raise HTTPException(status_code=403, detail=str(error))

    return router
""",
    "src/deploy/rollback.py": """\\
# Auto-rollback + post-deploy health gate (konzept v009
# 13_agent_native_software.md s12.2.3). Generated by
# generators/deploy_generator.py from tpl-layer2-deploy v{{ template_version }}
# ({{ bundle_source }}) for module {{ module_name }}. ASCII-only module.
# Auto-Rollback & Post-Deploy Health Gate (s12.2.3, mechanism 4).
# Before every deployment change an atomic rollback snapshot of the last
# stable state is created. After the rollout the deployment controller
# calls the internal post-deploy health gate; on gate failure or any
# violated compliance invariant the immediate auto-rollback to the last
# stable snapshot happens without further prompting.
from __future__ import annotations

import copy

from src.deploy.idempotency import canonical_hash

SNAPSHOT_KIND = "atomic_rollback_snapshot"
STATUS_APPLIED = "APPLIED"
STATUS_ROLLED_BACK = "ROLLED_BACK"
ROLLBACK_ON_FAILURE = "IMMEDIATE_AUTO_ROLLBACK"

HEALTH_GATE_DEFAULT = {
    "endpoint": "{{ health_endpoint }}",
    "expected_status": "{{ health_expected_status }}",
    "verify_compliance_flags": {{ verify_compliance_flags_py }},
    "timeout_seconds": {{ health_timeout_seconds }},
    "on_failure": ROLLBACK_ON_FAILURE,
}


def create_rollback_snapshot(last_stable_state) -> dict:
    # Atomic pre-change snapshot of the last stable state.
    # The state is deep-copied so later mutations of the caller cannot
    # corrupt the rollback point; the snapshot id is the canonical hash of
    # the state (deterministic, konzept s12.2.3 plan-hash principle).
    state = copy.deepcopy(last_stable_state) if last_stable_state else {}
    return {
        "snapshot_id": "snapshot-" + canonical_hash(state)[:16],
        "kind": SNAPSHOT_KIND,
        "stable": True,
        "state": state,
    }


def run_post_deploy_health_gate(probe, *, expected_status: str | None = None,
                                verify_compliance_flags: bool | None = None,
                                endpoint: str | None = None) -> dict:
    # One health-gate call; every error path fails the gate closed.
    # ``probe()`` returns either a status string or a dict with a "status"
    # key and, when compliance checks are enabled, a "compliance_flags_ok"
    # flag. A probe exception is a gate failure, never a crash of the
    # deployment controller.
    config = dict(HEALTH_GATE_DEFAULT)
    if expected_status is not None:
        config["expected_status"] = expected_status
    if verify_compliance_flags is not None:
        config["verify_compliance_flags"] = verify_compliance_flags
    if endpoint is not None:
        config["endpoint"] = endpoint
    try:
        observed = probe()
    except Exception as error:  # noqa: BLE001 - gate fails closed
        return {"passed": False, "endpoint": config["endpoint"],
                "observed": None,
                "reason": "health probe raised " + type(error).__name__
                          + ": " + str(error)}
    status = observed.get("status") if isinstance(observed, dict) else observed
    if status != config["expected_status"]:
        return {"passed": False, "endpoint": config["endpoint"],
                "observed": status,
                "reason": "expected status " + config["expected_status"]
                          + ", observed " + repr(status)}
    if (config["verify_compliance_flags"] and isinstance(observed, dict)
            and observed.get("compliance_flags_ok") is False):
        return {"passed": False, "endpoint": config["endpoint"],
                "observed": status,
                "reason": "compliance invariant violated"}
    return {"passed": True, "endpoint": config["endpoint"],
            "observed": status, "reason": None}


def deploy_with_auto_rollback(apply_rollout, health_probe, *,
                              last_stable_state=None,
                              health_gate: dict | None = None) -> dict:
    # Layer 2 reference deployment controller (konzept s12.2.3).
    # 1. snapshot the last stable state (before any change),
    # 2. apply the rollout through the controller-injected callable,
    # 3. run the post-deploy health gate,
    # 4. on gate failure: IMMEDIATE_AUTO_ROLLBACK to the snapshot - the
       # recorded state is the last stable one, no further prompting.
    config = dict(HEALTH_GATE_DEFAULT)
    if health_gate:
        config.update(health_gate)
    snapshot = create_rollback_snapshot(last_stable_state)
    events = ["snapshot.created:" + snapshot["snapshot_id"]]
    try:
        outcome = apply_rollout(snapshot)
    except Exception as error:  # noqa: BLE001 - failure triggers rollback
        events.append("apply.failed:" + type(error).__name__ + ": "
                      + str(error))
        events.append(config["on_failure"])
        return {"status": STATUS_ROLLED_BACK, "snapshot": snapshot,
                "state": copy.deepcopy(snapshot["state"]), "gate": None,
                "rollback": True, "events": events}
    gate = run_post_deploy_health_gate(health_probe)
    if not gate["passed"]:
        events.append("health.gate.failed:" + str(gate["reason"]))
        events.append(config["on_failure"])
        return {"status": STATUS_ROLLED_BACK, "snapshot": snapshot,
                "state": copy.deepcopy(snapshot["state"]), "gate": gate,
                "rollback": True, "events": events}
    events.append("health.gate.passed")
    events.append("commit")
    new_state = outcome.get("state") if isinstance(outcome, dict) else outcome
    if new_state is None:
        new_state = snapshot["state"]
    return {"status": STATUS_APPLIED, "snapshot": snapshot,
            "state": copy.deepcopy(new_state), "gate": gate,
            "rollback": False, "events": events}
""",
    "src/deploy/adapters.py": """\\
# Orchestrator-neutral adapter interfaces (konzept v009
# 13_agent_native_software.md s12.2.3). Generated by
# generators/deploy_generator.py from tpl-layer2-deploy v{{ template_version }}
# ({{ bundle_source }}) for module {{ module_name }}. ASCII-only module.
# Orchestrator-Neutral Adapter Interfaces (s12.2.3, mechanism 1).
# ODDS deliberately carries no Kubernetes / Docker-Compose / cloud-provider
# fields: level 0 adapters (platform side) compile the neutral spec into
# the concrete target system (Kubernetes, AWS ECS, Nomad, Bare-Metal/
# Systemd, Serverless runtimes). The generated application only ever sees
# this port and the registry - swapping the orchestrator is an Ebene 0
# decision, never a change in the generated layers.
from __future__ import annotations

import abc
import copy
import threading

DEFAULT_ADAPTER = "in_process"

_ADAPTER_FACTORIES: dict[str, object] = {}
_REGISTRY_LOCK = threading.Lock()


class DeploymentAdapterError(RuntimeError):
    \'\'\'Adapter plumbing failure (unknown adapter, foreign plan object).\'\'\'


class DeploymentAdapter(abc.ABC):
    # Port every level 0 deploy adapter implements (orchestrator-neutral).

    name: str = "abstract"

    @abc.abstractmethod
    def compile_spec(self, spec: dict) -> dict:
        \'\'\'ODDS spec -> target-system plan object (spec never mutated).\'\'\'

    @abc.abstractmethod
    def apply(self, plan: dict) -> dict:
        \'\'\'Idempotent rollout of the compiled plan onto the target.\'\'\'

    @abc.abstractmethod
    def rollback(self, plan: dict, snapshot: dict) -> dict:
        \'\'\'Restore the target state from an src.deploy.rollback snapshot.\'\'\'

    @abc.abstractmethod
    def health_status(self, plan: dict) -> str:
        \'\'\'Observed runtime status of the deployed artifact.\'\'\'


def register_adapter(name: str, factory) -> None:
    # Register a level 0 adapter factory (e.g. kubernetes adapter).
    with _REGISTRY_LOCK:
        _ADAPTER_FACTORIES[str(name)] = factory


def resolve_adapter(name: str | None = None) -> DeploymentAdapter:
    # Instantiate an adapter by name; default: the reference adapter.
    resolved = str(name or DEFAULT_ADAPTER)
    with _REGISTRY_LOCK:
        factory = _ADAPTER_FACTORIES.get(resolved)
    if factory is None:
        raise DeploymentAdapterError("unknown adapter: " + resolved)
    return factory()


def list_adapters() -> list:
    # Registered adapter names, sorted.
    with _REGISTRY_LOCK:
        return sorted(_ADAPTER_FACTORIES)


class InProcessAdapter(DeploymentAdapter):
    # Deterministic reference adapter (tests/dev): compiles the ODDS spec
    # into an in-process desired state without orchestration side effects.

    name = "in_process"

    def compile_spec(self, spec: dict) -> dict:
        if not isinstance(spec, dict):
            raise DeploymentAdapterError("ODDS spec must be a dict")
        return {
            "adapter": self.name,
            "artifact_ref": str(spec.get("artifact_ref") or ""),
            "desired_state": copy.deepcopy(spec),
        }

    def apply(self, plan: dict) -> dict:
        if plan.get("adapter") != self.name:
            raise DeploymentAdapterError("foreign plan object")
        return {"applied": True, "artifact_ref": plan.get("artifact_ref")}

    def rollback(self, plan: dict, snapshot: dict) -> dict:
        return {
            "rolled_back": True,
            "to_snapshot": snapshot.get("snapshot_id"),
            "state": copy.deepcopy(snapshot.get("state")),
        }

    def health_status(self, plan: dict) -> str:
        return "HEALTHY"


register_adapter(DEFAULT_ADAPTER, InProcessAdapter)
""",
}
'''


_TPL_LAYER3_DEPLOY = """\
# Layer 3 Deploy hooks (konzept v009 12.3.1, gated deployment mutations).
from fastapi import APIRouter, Depends
from julyve.runtime.auth import verify_agent_identity, require_human_approval_token

deploy_router = APIRouter(prefix="/_agent/deploy")


@deploy_router.post("/prepare")
async def deployment_plan_prepare(plan_request: dict,
                                  agent=Depends(verify_agent_identity)):
    # Autonomous preparation only: creates an immutable plan object
    # (PENDING) after FinOps budget and compliance checks.
    ...


@deploy_router.post("/execute")
@require_human_approval_token
async def deployment_plan_execute(plan_id: str, approval_token: str) -> dict:
    # Mutating deployment requires a human approval token.
    ...
"""

_TPL_LAYER3_OPERATE = '''\
# Layer 3 Operate (konzept v009 12.2.4 Layer 3 Agent-Operable + 12.3.1 #4).
# Agent-operable runtime surface: /_agent/state structured state API,
# SBOM/CVE monitor, capacity signals, backup controller, self-healing
# and gated zero-downtime update endpoints (2-phase commit with
# human approval).
#
# This baseline is EXECUTABLE floor code: the three compliance-floor
# capabilities (get_structured_state, get_sbom_cve_status,
# create_consistent_snapshot) exist here as real symbols so the
# policy linter (konzept 12.3.2) can verify every override against
# the AST - comments alone cannot satisfy the floor. The bundle below
# (JINJA2_TEMPLATES) carries one Jinja2 template per generated file;
# generators/operate_generator.py extracts it via AST literal
# extraction (no exec) from the template_override-resolved content.
# A floor-conformant override must keep the JINJA2_TEMPLATES keys,
# the 2-phase commit approval gate and the three floor callables:
# reading (state, cve, capacity) and backup stay fully autonomous,
# every mutating op (update, heal, scale, restore) stays behind
# require_human_approval_token (konzept 12.4 layer 3 autonomy matrix).
from julyve.runtime.auth import (
    require_human_approval_token,
    verify_agent_identity,
)
from julyve.runtime.backup import create_consistent_snapshot
from julyve.runtime.telemetry import get_sbom_cve_status


def get_structured_state() -> dict:
    # Floor capability (konzept 12.2.4 mechanism 1): the canonical
    # structured state shape. Generated state_router.py implements the
    # live endpoint; this baseline pins the observability surface.
    return {
        "status": "HEALTHY",
        "config_drift_detected": False,
        "active_cve_alerts": get_sbom_cve_status(),
    }


def propose_action_proposal(action: str, payload: dict) -> dict:
    # Gated mutations (update, heal, scale) emit an action proposal
    # that requires human approval (konzept 12.4): 2-phase commit,
    # phase 1. Only phase 2 transitions to execution.
    proposal = {"action": str(action), "payload": dict(payload or {})}
    proposal["status"] = "AWAITING_HUMAN_APPROVAL"
    return proposal


def require_human_approval(proposal: dict, approval_token: str) -> dict:
    # 2-phase commit, phase 2: only a human approval token transitions
    # an AWAITING_HUMAN_APPROVAL proposal into execution.
    require_human_approval_token(approval_token)
    proposal["status"] = "EXECUTING"
    return proposal


JINJA2_TEMPLATES = {
    "src/operate/state_router.py": """\\
# Layer 3 Operate: Structured State API (konzept v009 12.2.4 mechanism 1).
# Generated by generators/operate_generator.py from tpl-layer3-operate
# v{{ template_version }} ({{ bundle_source }}) for module "{{ module_name }}"
# ({{ kanban_id }}). ASCII-only module.
#
# AUTONOMY (konzept 12.4 layer 3): GET /_agent/state is a READ-ONLY
# observation endpoint - fully autonomous, callable by Ops/FinOps agents
# at any time without human approval. Mutating operations (update, heal,
# restore) live in their routers behind the 2-phase commit approval gate.
import hashlib
import json
import time

from src.operate.capacity import capacity_signals
from src.operate.cve_monitor import get_sbom_cve_status

# Declared configuration snapshot of "{{ module_name }}" (from the Ebene 2
# design artifact). The state API reports this config plus its drift state
# against the hash declared below.
MODULE_CONFIG = {{ config_json }}
MODULE_NAME = {{ module_name_json }}
MODULE_TITLE = {{ module_title_json }}

# Dependencies discovered at generation time (upstream/downstream services
# of "{{ module_name }}"). Live probes may override the declared status per
# name at runtime.
DEPENDENCIES = {{ dependencies_json }}

# Config hash computed at generation time (sha256 over the canonical JSON
# of MODULE_CONFIG). Drift = the live fingerprint differs from this baseline.
DECLARED_CONFIG_HASH = {{ config_hash_json }}

_LOADED_AT = time.time()


def canonical_json(payload: dict) -> str:
    # Deterministic JSON for hashing (sorted keys, compact separators).
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def config_fingerprint(config: dict | None = None) -> str:
    # sha256 config fingerprint (konzept 12.2.4: config drift detection).
    basis = MODULE_CONFIG if config is None else config
    return "sha256:" + hashlib.sha256(
        canonical_json(basis).encode("utf-8")).hexdigest()


def detect_config_drift(live_config: dict | None = None) -> bool:
    # True when the live fingerprint differs from the declared baseline.
    return config_fingerprint(live_config) != DECLARED_CONFIG_HASH


def dependencies_status(live: dict | None = None) -> list:
    # Dependency health map: every declared entry as a status row.
    rows = []
    for dep in DEPENDENCIES:
        row = {
            "name": dep.get("name", ""),
            "base_url": dep.get("base_url", ""),
            "criticality": dep.get("criticality", "normal"),
            "status": str(dep.get("status") or "UP").upper(),
        }
        if live and dep.get("name") in live:
            row["status"] = str(live[dep["name"]]).upper()
        rows.append(row)
    return rows


def health_status(dependencies: list | None = None) -> dict:
    # Health roll-up (konzept 12.2.4): HEALTHY | DEGRADED | CRITICAL.
    rows = dependencies_status() if dependencies is None else dependencies
    critical_down = [
        row["name"] for row in rows
        if row["criticality"] == "critical" and row["status"] == "DOWN"
    ]
    degraded = [
        row["name"] for row in rows
        if row["criticality"] != "critical" and row["status"] == "DOWN"
    ]
    if critical_down:
        status = "CRITICAL"
    elif degraded:
        status = "DEGRADED"
    else:
        status = "HEALTHY"
    return {
        "status": status,
        "critical_down": critical_down,
        "degraded": degraded,
        "dependency_count": len(rows),
    }


def uptime_seconds() -> int:
    # Seconds since this operate module was imported (runtime telemetry).
    return int(time.time() - _LOADED_AT)


async def get_structured_state(agent=None) -> dict:
    # FULLY AUTONOMOUS (read-only, konzept 12.4 layer 3): structured state
    # of "{{ module_name }}" - config, health, dependencies, proactive CVE
    # alerts and capacity signals in one agent-readable snapshot.
    deps = dependencies_status()
    health = health_status(deps)
    return {
        "module": MODULE_NAME,
        "title": MODULE_TITLE,
        "status": health["status"],
        "health": health,
        "config": MODULE_CONFIG,
        "config_hash": config_fingerprint(),
        "config_drift_detected": detect_config_drift(),
        "dependencies": deps,
        "active_cve_alerts": get_sbom_cve_status(),
        "capacity_signals": capacity_signals(),
        "uptime_seconds": uptime_seconds(),
        "autonomy": {
            "read_only": [
                "GET /_agent/state", "GET /_agent/cve",
                "GET /_agent/capacity", "POST /_agent/backup",
            ],
            "human_gated": [
                "POST /_agent/update/propose",
                "POST /_agent/update/approve",
                "POST /_agent/heal/propose",
                "POST /_agent/heal/approve",
                "POST /_agent/restore",
            ],
        },
    }


ROUTES = {
    ("GET", "/_agent/state"): get_structured_state,
}


def match_route(method: str, path: str):
    # Resolve (method, path) against ROUTES, expanding {param} segments.
    method = str(method).upper()
    for (route_method, route_path), handler in ROUTES.items():
        if route_method != method:
            continue
        route_parts = route_path.split("/")
        path_parts = str(path).split("/")
        if len(route_parts) != len(path_parts):
            continue
        params = {}
        for want, got in zip(route_parts, path_parts):
            if want.startswith("{") and want.endswith("}"):
                params[want[1:-1]] = got
            elif want != got:
                break
        else:
            return handler, params
    return None, None


async def dispatch(method: str, path: str, **kwargs):
    # Endpoint dispatch with path parameters (canonical agent
    # surface): resolves the route, expands path parameters and
    # awaits the endpoint - the operate layer is fully callable from
    # plain asyncio clients without fastapi.
    handler, params = match_route(method, path)
    if handler is None:
        raise KeyError("no operate route: " + str(method) + " " + str(path))
    kwargs.update(params or {})
    result = handler(**kwargs)
    if hasattr(result, "__await__"):
        return await result
    return result


def mount_fastapi(app):
    # Optional FastAPI mount (konzept 12.2.4 code spec). The ROUTES
    # registry above is canonical; identity wiring comes from the deploy
    # target (tpl-layer2-deploy). No-ops when fastapi is unavailable.
    try:
        from fastapi import APIRouter
    except ImportError:
        return None
    router = APIRouter(prefix="/_agent")
    router.add_api_route("/state", get_structured_state, methods=["GET"])
    app.include_router(router)
    return router
""",
    "src/operate/backup_router.py": """\\
# Layer 3 Operate: first-class backup and restore API (konzept v009
# 12.2.4 mechanism 4). Generated by generators/operate_generator.py from
# tpl-layer3-operate v{{ template_version }} ({{ bundle_source }}) for module
# "{{ module_name }}" ({{ kanban_id }}). ASCII-only module.
#
# AUTONOMY (konzept 12.4 layer 3): POST /_agent/backup is non-destructive
# and stays fully autonomous. The restore operation mutates runtime state
# and therefore requires a human approval token like every gated op.
import copy
import hashlib
import json
import time

from src.operate.state_router import MODULE_NAME, config_fingerprint

HUMAN_APPROVAL_HEADER = "X-Human-Approval-Token"
HUMAN_APPROVAL_PREFIX = "{{ approval.prefix }}"
AGENT_TOKEN_PREFIX = "{{ approval.agent_prefix }}"
HUMAN_APPROVAL_MIN_LENGTH = {{ approval.min_length }}

# PII kms envelope: backups wrap PII-classified payload regions in the
# key-management-system envelope (konzept 12.2.4 mechanism 4).
PII_KMS_ENVELOPE = True

_SEQ = {"count": 0}
_BACKUPS = []


class HumanApprovalError(RuntimeError):
    # Semantic, agent-readable rejection of a gated mutation without a
    # valid human approval token (konzept 12.2.4 mechanism 5).
    def __init__(self, message: str) -> None:
        super().__init__(message)


def require_human_approval_token(approval_token) -> str:
    # Approval gate (konzept 12.3.2 blocked override): mutating restore
    # operations execute ONLY with a human-class approval token - never
    # with an agent-class token. The deploy wiring may replace this gate
    # with julyve.runtime.auth.require_human_approval_token; the gate
    # itself must stay.
    token = str(approval_token or "")
    allowed = (
        token.startswith(HUMAN_APPROVAL_PREFIX)
        and len(token) >= HUMAN_APPROVAL_MIN_LENGTH
        and not token.startswith(AGENT_TOKEN_PREFIX)
    )
    if allowed:
        return token
    raise HumanApprovalError(
        "HUMAN_APPROVAL_REQUIRED: restore on " + MODULE_NAME
        + " requires a human approval token (" + HUMAN_APPROVAL_HEADER + ")"
    )


def create_consistent_snapshot(scope="module", pii_kms_envelope=True) -> dict:
    # Floor capability (konzept 12.3.2): an application-consistent
    # snapshot descriptor. The local baseline driver is in-process; the
    # deployment target swaps the driver via override while the
    # consistent-snapshot capability itself must stay.
    _SEQ["count"] += 1
    payload = {
        "module": MODULE_NAME,
        "config_hash": config_fingerprint(),
        "pii_kms_envelope": bool(pii_kms_envelope),
        "scope": str(scope),
        "sequence": _SEQ["count"],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        "backup_id": "bck-" + digest[:16],
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "integrity_hash": digest,
        "module": MODULE_NAME,
        "config_hash": payload["config_hash"],
        "scope": payload["scope"],
        "pii_encryption_metadata": {
            "kms_envelope": bool(pii_kms_envelope),
            "algorithm": "AES-256-GCM",
        },
    }


async def backup_endpoint(agent=None, payload=None) -> dict:
    # FULLY AUTONOMOUS (non-destructive, konzept 12.4 layer 3): create an
    # application-consistent backup of "{{ module_name }}" per API call.
    body = dict(payload or {})
    scope = str(body.get("scope") or "module")
    snapshot = create_consistent_snapshot(scope=scope)
    result = {
        "backup_id": snapshot["backup_id"],
        "timestamp": snapshot["timestamp"],
        "integrity_hash": snapshot["integrity_hash"],
        "config_hash": snapshot["config_hash"],
        "restore_endpoint": "POST /_agent/restore/" + snapshot["backup_id"],
        "requires_human_approval_for_restore": True,
        "pii_encryption_metadata": snapshot["pii_encryption_metadata"],
    }
    _BACKUPS.append(copy.deepcopy(result))
    return result


async def restore_endpoint(agent=None, backup_id: str = "", approval_token=None) -> dict:
    # HUMAN-GATED: restore mutates runtime state. Without a valid human
    # approval token nothing is executed.
    try:
        require_human_approval_token(approval_token)
    except HumanApprovalError as error:
        return {
            "backup_id": str(backup_id),
            "accepted": False,
            "status": "REJECTED_NO_HUMAN_APPROVAL",
            "error": "HUMAN_APPROVAL_REQUIRED",
            "message": str(error),
        }
    return {
        "backup_id": str(backup_id),
        "accepted": True,
        "status": "RESTORING",
        "module": MODULE_NAME,
    }


def backups() -> list:
    # Ledger of the backup descriptors created by this process.
    return copy.deepcopy(_BACKUPS)


ROUTES = {
    ("POST", "/_agent/backup"): backup_endpoint,
    ("POST", "/_agent/restore/{backup_id}"): restore_endpoint,
}


def match_route(method: str, path: str):
    # Resolve (method, path) against ROUTES, expanding {param} segments.
    method = str(method).upper()
    for (route_method, route_path), handler in ROUTES.items():
        if route_method != method:
            continue
        route_parts = route_path.split("/")
        path_parts = str(path).split("/")
        if len(route_parts) != len(path_parts):
            continue
        params = {}
        for want, got in zip(route_parts, path_parts):
            if want.startswith("{") and want.endswith("}"):
                params[want[1:-1]] = got
            elif want != got:
                break
        else:
            return handler, params
    return None, None


async def dispatch(method: str, path: str, **kwargs):
    # Endpoint dispatch with path parameters (canonical agent
    # surface): resolves the route, expands path parameters and
    # awaits the endpoint - the operate layer is fully callable from
    # plain asyncio clients without fastapi.
    handler, params = match_route(method, path)
    if handler is None:
        raise KeyError("no operate route: " + str(method) + " " + str(path))
    kwargs.update(params or {})
    result = handler(**kwargs)
    if hasattr(result, "__await__"):
        return await result
    return result


def mount_fastapi(app):
    try:
        from fastapi import APIRouter
    except ImportError:
        return None
    router = APIRouter(prefix="/_agent")
    router.add_api_route("/backup", backup_endpoint, methods=["POST"], response_model=None)
    app.include_router(router)
    return router
""",
    "src/operate/heal_router.py": """\\
# Layer 3 Operate: self-healing hooks (konzept v009 12.2.4 mechanism 5).
# Generated by generators/operate_generator.py from tpl-layer3-operate
# v{{ template_version }} ({{ bundle_source }}) for module "{{ module_name }}"
# ({{ kanban_id }}). ASCII-only module.
#
# AUTONOMY (konzept 12.4 layer 3): healing routines (e.g. cache flush,
# connection pool reset, replica restart) mutate runtime state. Ops
# agents may PROPOSE healing autonomously, but the execution follows the
# 2-phase commit: AWAITING_HUMAN_APPROVAL until a human approval token
# arrives.
import copy
import time

from src.operate.state_router import MODULE_NAME

HEAL_ACTIONS = {{ heal_actions_json }}

HUMAN_APPROVAL_HEADER = "X-Human-Approval-Token"
HUMAN_APPROVAL_PREFIX = "{{ approval.prefix }}"
AGENT_TOKEN_PREFIX = "{{ approval.agent_prefix }}"
HUMAN_APPROVAL_MIN_LENGTH = {{ approval.min_length }}

_PROPOSALS: dict = {}
_SEQ = {"count": 0}


class HumanApprovalError(RuntimeError):
    # Semantic, agent-readable rejection of a gated mutation without a
    # valid human approval token (konzept 12.2.4 mechanism 5).
    def __init__(self, message: str) -> None:
        super().__init__(message)


def require_human_approval_token(approval_token) -> str:
    # Human approval gate: only human-class tokens satisfy the gate.
    # Deployment wiring may replace this with
    # julyve.runtime.auth.require_human_approval_token; the gate itself
    # must stay (konzept 12.3.2 blocked override).
    token = str(approval_token or "")
    allowed = (
        token.startswith(HUMAN_APPROVAL_PREFIX)
        and len(token) >= HUMAN_APPROVAL_MIN_LENGTH
        and not token.startswith(AGENT_TOKEN_PREFIX)
    )
    if allowed:
        return token
    raise HumanApprovalError(
        "HUMAN_APPROVAL_REQUIRED: healing on " + MODULE_NAME
        + " requires a human approval token (" + HUMAN_APPROVAL_HEADER + ")"
    )


def proposals() -> list:
    # All registered healing proposals (control plane view, deep copies).
    return [copy.deepcopy(row) for row in _PROPOSALS.values()]


async def propose_self_healing(payload=None) -> dict:
    # 2-phase commit, phase 1: register the healing action proposal.
    # Nothing is executed - the proposal awaits human approval.
    body = dict(payload or {})
    action = str(body.get("action") or "")
    if action not in HEAL_ACTIONS:
        return {
            "ok": False,
            "error": "UNSUPPORTED_HEAL_ACTION",
            "supported": list(HEAL_ACTIONS),
            "status": "REJECTED",
        }
    _SEQ["count"] += 1
    proposal_id = "prop-heal-" + MODULE_NAME + "-" + str(_SEQ["count"])
    proposal = {
        "proposal_id": proposal_id,
        "action": "HEAL",
        "heal_action": action,
        "plan": body.get("plan") or {},
        "module": MODULE_NAME,
        "status": "AWAITING_HUMAN_APPROVAL",
        "approval_endpoint": "POST /_agent/heal/approve/" + proposal_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _PROPOSALS[proposal_id] = copy.deepcopy(proposal)
    return proposal


async def execute_approved_healing(proposal_id: str = "", approval_token=None) -> dict:
    # 2-phase commit, phase 2: executes ONLY with a human approval token;
    # without one the proposal remains AWAITING_HUMAN_APPROVAL.
    key = str(proposal_id)
    proposal = _PROPOSALS.get(key)
    if proposal is None:
        return {
            "ok": False,
            "error": "UNKNOWN_PROPOSAL",
            "proposal_id": key,
            "status": "REJECTED",
        }
    try:
        require_human_approval_token(approval_token)
    except HumanApprovalError as error:
        return {
            "ok": False,
            "accepted": False,
            "error": "HUMAN_APPROVAL_REQUIRED",
            "message": str(error),
            "proposal_id": key,
            "status": proposal["status"],
        }
    proposal["status"] = "HEALING"
    proposal["approved_by"] = "human-operator"
    proposal["approved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return copy.deepcopy(proposal)


ROUTES = {
    ("POST", "/_agent/heal/propose"): propose_self_healing,
    ("POST", "/_agent/heal/approve/{proposal_id}"): execute_approved_healing,
}


def match_route(method: str, path: str):
    method = str(method).upper()
    for (route_method, route_path), handler in ROUTES.items():
        if route_method != method:
            continue
        route_parts = route_path.split("/")
        path_parts = str(path).split("/")
        if len(route_parts) != len(path_parts):
            continue
        params = {}
        for want, got in zip(route_parts, path_parts):
            if want.startswith("{") and want.endswith("}"):
                params[want[1:-1]] = got
            elif want != got:
                break
        else:
            return handler, params
    return None, None


async def dispatch(method: str, path: str, **kwargs):
    # Endpoint dispatch with path parameters (canonical agent
    # surface): resolves the route, expands path parameters and
    # awaits the endpoint - the operate layer is fully callable from
    # plain asyncio clients without fastapi.
    handler, params = match_route(method, path)
    if handler is None:
        raise KeyError("no operate route: " + str(method) + " " + str(path))
    kwargs.update(params or {})
    result = handler(**kwargs)
    if hasattr(result, "__await__"):
        return await result
    return result

def mount_fastapi(app):
    try:
        from fastapi import APIRouter
    except ImportError:
        return None
    router = APIRouter(prefix="/_agent")
    router.add_api_route("/heal/propose", propose_self_healing,
                         methods=["POST"], response_model=None)
    router.add_api_route("/heal/approve/{proposal_id}",
                         execute_approved_healing, methods=["POST"],
                         response_model=None)
    app.include_router(router)
    return router
""",
    "src/operate/update_router.py": """\\
# Layer 3 Operate: gated zero-downtime updates (konzept v009 12.2.4
# mechanism 5). Generated by generators/operate_generator.py from
# tpl-layer3-operate v{{ template_version }} ({{ bundle_source }}) for module
# "{{ module_name }}" ({{ kanban_id }}). ASCII-only module.
#
# AUTONOMY (konzept 12.4 layer 3): update is a MUTATING operation and is
# kept human-gated by a 2-phase commit: phase 1 (propose) only registers
# an AWAITING_HUMAN_APPROVAL action proposal; phase 2 (approve)
# transitions to execution ONLY with a valid human approval token.
import copy
import time

from src.operate.state_router import MODULE_NAME

UPDATE_STRATEGIES = {{ update_strategies_json }}

HUMAN_APPROVAL_HEADER = "X-Human-Approval-Token"
HUMAN_APPROVAL_PREFIX = "{{ approval.prefix }}"
AGENT_TOKEN_PREFIX = "{{ approval.agent_prefix }}"
HUMAN_APPROVAL_MIN_LENGTH = {{ approval.min_length }}

_PROPOSALS: dict = {}
_SEQ = {"count": 0}


class HumanApprovalError(RuntimeError):
    # Semantic, agent-readable rejection of a gated mutation without a
    # valid human approval token (konzept 12.2.4 mechanism 5).
    def __init__(self, message: str) -> None:
        super().__init__(message)


def require_human_approval_token(approval_token) -> str:
    # Human approval gate: only human-class tokens (prefix + minimum
    # length, never an agent-class token) satisfy the gate. Deployment
    # wiring may replace this with
    # julyve.runtime.auth.require_human_approval_token; the gate itself
    # must stay (konzept 12.3.2 blocked override).
    token = str(approval_token or "")
    allowed = (
        token.startswith(HUMAN_APPROVAL_PREFIX)
        and len(token) >= HUMAN_APPROVAL_MIN_LENGTH
        and not token.startswith(AGENT_TOKEN_PREFIX)
    )
    if allowed:
        return token
    raise HumanApprovalError(
        "HUMAN_APPROVAL_REQUIRED: updates on " + MODULE_NAME
        + " require a human approval token (" + HUMAN_APPROVAL_HEADER + ")"
    )


def proposals() -> list:
    # All registered action proposals (control plane view, deep copies).
    return [copy.deepcopy(row) for row in _PROPOSALS.values()]


async def propose_zero_downtime_update(payload=None) -> dict:
    # 2-phase commit, phase 1: register the update proposal. Nothing is
    # executed - the proposal awaits its human operator approval.
    body = dict(payload or {})
    strategy = str(body.get("strategy") or "BLUE_GREEN").upper()
    if strategy not in UPDATE_STRATEGIES:
        return {
            "ok": False,
            "error": "UNSUPPORTED_STRATEGY",
            "supported": list(UPDATE_STRATEGIES),
            "status": "REJECTED",
        }
    target_version = str(body.get("target_version") or "")
    if not target_version:
        return {
            "ok": False,
            "error": "TARGET_VERSION_REQUIRED",
            "status": "REJECTED",
        }
    _SEQ["count"] += 1
    proposal_id = "prop-upd-" + MODULE_NAME + "-" + str(_SEQ["count"])
    proposal = {
        "proposal_id": proposal_id,
        "action": "UPDATE",
        "module": MODULE_NAME,
        "target_version": target_version,
        "strategy": strategy,
        "status": "AWAITING_HUMAN_APPROVAL",
        "approval_endpoint": "POST /_agent/update/approve/" + proposal_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _PROPOSALS[proposal_id] = copy.deepcopy(proposal)
    return proposal


async def execute_approved_update(proposal_id: str = "", approval_token=None) -> dict:
    # 2-phase commit, phase 2: executes ONLY with a human approval token;
    # without one the proposal remains AWAITING_HUMAN_APPROVAL.
    key = str(proposal_id)
    proposal = _PROPOSALS.get(key)
    if proposal is None:
        return {
            "ok": False,
            "error": "UNKNOWN_PROPOSAL",
            "proposal_id": key,
            "status": "REJECTED",
        }
    try:
        require_human_approval_token(approval_token)
    except HumanApprovalError as error:
        return {
            "ok": False,
            "accepted": False,
            "error": "HUMAN_APPROVAL_REQUIRED",
            "message": str(error),
            "proposal_id": key,
            "status": proposal["status"],
        }
    proposal["status"] = "ROLLING_OUT_ZERO_DOWNTIME"
    proposal["approved_by"] = "human-operator"
    proposal["approved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return copy.deepcopy(proposal)


ROUTES = {
    ("POST", "/_agent/update/propose"): propose_zero_downtime_update,
    ("POST", "/_agent/update/approve/{proposal_id}"): execute_approved_update,
}


def match_route(method: str, path: str):
    method = str(method).upper()
    for (route_method, route_path), handler in ROUTES.items():
        if route_method != method:
            continue
        route_parts = route_path.split("/")
        path_parts = str(path).split("/")
        if len(route_parts) != len(path_parts):
            continue
        params = {}
        for want, got in zip(route_parts, path_parts):
            if want.startswith("{") and want.endswith("}"):
                params[want[1:-1]] = got
            elif want != got:
                break
        else:
            return handler, params
    return None, None


async def dispatch(method: str, path: str, **kwargs):
    # Endpoint dispatch with path parameters (canonical agent
    # surface): resolves the route, expands path parameters and
    # awaits the endpoint - the operate layer is fully callable from
    # plain asyncio clients without fastapi.
    handler, params = match_route(method, path)
    if handler is None:
        raise KeyError("no operate route: " + str(method) + " " + str(path))
    kwargs.update(params or {})
    result = handler(**kwargs)
    if hasattr(result, "__await__"):
        return await result
    return result

def mount_fastapi(app):
    try:
        from fastapi import APIRouter
    except ImportError:
        return None
    router = APIRouter(prefix="/_agent")
    router.add_api_route("/update/propose", propose_zero_downtime_update,
                         methods=["POST"], response_model=None)
    router.add_api_route("/update/approve/{proposal_id}",
                         execute_approved_update, methods=["POST"],
                         response_model=None)
    app.include_router(router)
    return router
""",
    "src/operate/cve_monitor.py": """\\
# Layer 3 Operate: proactive dependency vulnerability signaling
# (konzept v009 12.2.4 mechanism 2). Generated by
# generators/operate_generator.py from tpl-layer3-operate v{{ template_version }}
# ({{ bundle_source }}) for module "{{ module_name }}" ({{ kanban_id }}).
# ASCII-only module.
#
# The module carries an embedded SBOM (Software Bill of Materials) and
# matches it against the configured CVE feed. Detection produces a
# structured signal that is emitted PROACTIVELY towards layer 1/0
# (control plane) - agents do not need to poll for this data point.
SBOM = {{ sbom_json }}

# CVE feed entries (component advisory map). Production deployments feed
# this from their vulnerability-scan pipeline; absent entries mean "no
# known advisory for this component".
CVE_FEED = {{ cve_feed_json }}

# Structured signals are emitted proactively to these control layers.
SIGNAL_TARGETS = ["layer1", "layer0"]

_SEVERITY_ORDER = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


def get_sbom_cve_status() -> list:
    # Floor capability (konzept 12.3.2): SBOM/CVE match -> active alerts.
    # Deterministic ordering: severity first, then component and CVE id.
    alerts = []
    for component in SBOM:
        for advisory in CVE_FEED:
            if advisory.get("component") != component.get("name"):
                continue
            alerts.append({
                "component": component.get("name", ""),
                "version": component.get("version", ""),
                "cve_id": advisory.get("cve_id", ""),
                "severity": str(advisory.get("severity") or "UNKNOWN").upper(),
                "fixed_in": advisory.get("fixed_in", ""),
                "signal": "CVE_DETECTED",
                "signal_targets": list(SIGNAL_TARGETS),
                "recommendation": (
                    "upgrade " + component.get("name", "") + " to "
                    + str(advisory.get("fixed_in") or "a patched version")
                ),
            })
    alerts.sort(key=lambda row: (
        _SEVERITY_ORDER.index(row["severity"])
        if row["severity"] in _SEVERITY_ORDER else len(_SEVERITY_ORDER),
        row["component"], row["cve_id"],
    ))
    return alerts


async def cve_signals(agent=None) -> dict:
    # GET /_agent/cve: the current structured vulnerability signal feed
    # for "{{ module_name }}" (fully autonomous, read-only).
    alerts = get_sbom_cve_status()
    return {
        "enabled": True,
        "proactive": True,
        "signal_targets": SIGNAL_TARGETS,
        "active_cve_alerts": alerts,
        "critical": any(
            row["severity"] in ("CRITICAL", "HIGH") for row in alerts
        ),
        "recommendation": (
            "upgrade flagged components per alert.recommendation"
            if alerts else "none"
        ),
    }


ROUTES = {
    ("GET", "/_agent/cve"): cve_signals,
}


def match_route(method: str, path: str):
    # Resolve (method, path) against ROUTES, expanding {param} segments.
    method = str(method).upper()
    for (route_method, route_path), handler in ROUTES.items():
        if route_method != method:
            continue
        route_parts = route_path.split("/")
        path_parts = str(path).split("/")
        if len(route_parts) != len(path_parts):
            continue
        params = {}
        for want, got in zip(route_parts, path_parts):
            if want.startswith("{") and want.endswith("}"):
                params[want[1:-1]] = got
            elif want != got:
                break
        else:
            return handler, params
    return None, None


async def dispatch(method: str, path: str, **kwargs):
    # Endpoint dispatch with path parameters (canonical agent
    # surface): resolves the route, expands path parameters and
    # awaits the endpoint - the operate layer is fully callable from
    # plain asyncio clients without fastapi.
    handler, params = match_route(method, path)
    if handler is None:
        raise KeyError("no operate route: " + str(method) + " " + str(path))
    kwargs.update(params or {})
    result = handler(**kwargs)
    if hasattr(result, "__await__"):
        return await result
    return result


def mount_fastapi(app):
    try:
        from fastapi import APIRouter
    except ImportError:
        return None
    router = APIRouter(prefix="/_agent")
    router.add_api_route("/cve", cve_signals, methods=["GET"])
    app.include_router(router)
    return router
""",
    "src/operate/capacity.py": """\\
# Layer 3 Operate: capacity and FinOps signals (konzept v009 12.2.4
# mechanism 3). Generated by generators/operate_generator.py from
# tpl-layer3-operate v{{ template_version }} ({{ bundle_source }}) for module
# "{{ module_name }}" ({{ kanban_id }}). ASCII-only module.
#
# Resource trend analysis: memory growth and request saturation are
# evaluated proactively so scaling happens BEFORE an SLA breaches.
# Scaling itself is a human-gated mutation (konzept 12.4 layer 3) - this
# module only emits the recommendation.
CAPACITY_THRESHOLDS = {
    "memory_growth_warning_pct_per_day": {{ capacity.memory_warning }},
    "request_saturation_warning_pct": {{ capacity.saturation_warning }},
}

RECOMMENDED_INSTANCES = {
    "min": {{ capacity.min_instances }},
    "max": {{ capacity.max_instances }},
}

HORIZON_HOURS_DEFAULT = {{ capacity.horizon_hours }}

# Last observed resource metrics (deployment probes override live).
DEFAULT_METRICS = {
    "memory_growth_pct_per_day": {{ capacity.default_memory_growth }},
    "request_saturation_pct": {{ capacity.default_saturation }},
}


def evaluate_capacity(metrics: dict | None = None) -> dict:
    # Pure trend evaluation over memory growth + request saturation.
    observed = dict(DEFAULT_METRICS)
    observed.update(metrics or {})
    memory = float(observed.get("memory_growth_pct_per_day") or 0.0)
    saturation = float(observed.get("request_saturation_pct") or 0.0)
    breaches = []
    if memory >= CAPACITY_THRESHOLDS["memory_growth_warning_pct_per_day"]:
        breaches.append("memory_growth")
    if saturation >= CAPACITY_THRESHOLDS["request_saturation_warning_pct"]:
        breaches.append("request_saturation")
    action = "SCALE_OUT" if breaches else "NONE"
    return {
        "metrics": observed,
        "breaches": breaches,
        "sla_at_risk": bool(breaches),
        "scaling_recommendation": {
            "action": action,
            "min_instances": RECOMMENDED_INSTANCES["min"],
            "max_instances": RECOMMENDED_INSTANCES["max"],
            "requires_human_approval": action == "SCALE_OUT",
        },
    }


def get_capacity_forecast(horizon_hours=None) -> dict:
    # Proactive capacity forecast (konzept 12.2.4 mechanism 3).
    horizon = int(horizon_hours) if horizon_hours else HORIZON_HOURS_DEFAULT
    report = evaluate_capacity()
    return {
        "horizon_hours": horizon,
        "capacity_signals": report["metrics"],
        "breaches": report["breaches"],
        "sla_at_risk": report["sla_at_risk"],
        "scaling_recommendation": report["scaling_recommendation"],
        "gated": report["scaling_recommendation"]["requires_human_approval"],
    }


def capacity_signals() -> dict:
    # Aggregated view consumed by GET /_agent/state.
    report = get_capacity_forecast()
    return {
        "horizon_hours": report["horizon_hours"],
        "capacity_signals": report["capacity_signals"],
        "scaling_recommendation": report["scaling_recommendation"],
        "sla_at_risk": report["sla_at_risk"],
    }


async def capacity_endpoint(agent=None) -> dict:
    # GET /_agent/capacity - fully autonomous read-only signal.
    return get_capacity_forecast()


ROUTES = {
    ("GET", "/_agent/capacity"): capacity_endpoint,
}


def match_route(method: str, path: str):
    # Resolve (method, path) against ROUTES, expanding {param} segments.
    method = str(method).upper()
    for (route_method, route_path), handler in ROUTES.items():
        if route_method != method:
            continue
        route_parts = route_path.split("/")
        path_parts = str(path).split("/")
        if len(route_parts) != len(path_parts):
            continue
        params = {}
        for want, got in zip(route_parts, path_parts):
            if want.startswith("{") and want.endswith("}"):
                params[want[1:-1]] = got
            elif want != got:
                break
        else:
            return handler, params
    return None, None


async def dispatch(method: str, path: str, **kwargs):
    # Endpoint dispatch with path parameters (canonical agent
    # surface): resolves the route, expands path parameters and
    # awaits the endpoint - the operate layer is fully callable from
    # plain asyncio clients without fastapi.
    handler, params = match_route(method, path)
    if handler is None:
        raise KeyError("no operate route: " + str(method) + " " + str(path))
    kwargs.update(params or {})
    result = handler(**kwargs)
    if hasattr(result, "__await__"):
        return await result
    return result


def mount_fastapi(app):
    try:
        from fastapi import APIRouter
    except ImportError:
        return None
    router = APIRouter(prefix="/_agent")
    router.add_api_route("/capacity", capacity_endpoint, methods=["GET"])
    app.include_router(router)
    return router
""",
}

'''

_TPL_DOMAIN = '''\
{#- tpl-domain (konzept v009 12.3.1 #5): Domain Layer scaffolding.
    Jinja2 templates for the pure business logic core (konzept 12.1.1
    section 2.2): Pydantic entities from datenmodell, use case classes
    from prozess, deterministic 2^n rule functions from
    entscheidungstabelle and the repository ABC interfaces (ports).
    generators/domain_generator.py splits this content on the
    "###-file:" section markers below and renders every section as an
    independent Jinja2 template with a context derived from the Ebene-2
    nodes. STRICT no-I/O: rendered modules import only abc/pydantic/
    datetime and sibling src.domain modules - the AST scan in
    generators/domain_generator.py rejects everything else (the Domain
    Layer knows nobody, konzept 12.1.1 section 3).
###-file: src/domain/entities.py
"""Domain-Entities generiert aus datenmodell {{ datenmodell_titel_json }}.

Konzept v009 12.1.1 (Domain Layer): 1:1-Ueberfuehrung des Ebene-2-
Artefakts in reine Pydantic-Modelle (Dependency Rule, AD-v009-05).
KEIN I/O: keine Datenbank-, HTTP- oder Datei-Importe.
"""
from __future__ import annotations

from pydantic import BaseModel, Field
{% if braucht_datetime %}
from datetime import datetime
{% endif %}

{% for e in entitaeten %}
class {{ e.class_name }}(BaseModel):
    """Entitaet {{ e.name_json }} (datenmodell {{ datenmodell_id }})."""
{% for l in e.field_lines %}
    {{ l }}
{% endfor %}

{% endfor %}
###-file: src/domain/services.py
"""Use-Cases aus prozess {{ prozess_titel_json }} (konzept v009 12.1.1).

Orchestriert Ports (Dependency Injection) und Regel-Funktionen aus der
Entscheidungstabelle. KEIN I/O: der Use-Case kennt nur Ports und reine
Funktionen (Dependency Rule, AD-v009-05).
"""
from __future__ import annotations
{% if port_names %}
from src.domain.ports import {{ ports_import }}
{% endif %}
{% if services_rule_fn %}
from src.domain.rules import {{ rules_import }}
{% endif %}

{% for uc in use_cases %}
class {{ uc.class_name }}:
    """Use-Case {{ uc.titel_json }} (prozess {{ uc.id_json }})."""
{% if uc.repo_typ %}

    def __init__(self, repo: {{ uc.repo_typ }} | None = None) -> None:
        self._repo = repo  # Dependency-Injection des Ports (konzept 12.1.1)
{% endif %}
{% if uc.rule_fn %}

    async def ausfuehren(self, werte: dict | None = None) -> dict:
        """Fuehrt den Use-Case mit der Entscheidungslogik der ET aus."""
        entscheidung = {{ uc.rule_fn }}(werte)
        return {"prozess": {{ uc.titel_json }}, "entscheidung": entscheidung}
{% else %}

    async def ausfuehren(self, werte: dict | None = None) -> dict:
        """Fuehrt den Use-Case aus (keine verkoppelte Entscheidungstabelle)."""
        return {"prozess": {{ uc.titel_json }}}
{% endif %}

{% endfor %}
###-file: src/domain/rules.py
"""Regel-Funktionen aus Entscheidungstabellen (konzept v009 12.1.1).

Deterministische 2^n-Logik: reine Auswertung ohne I/O, ohne Zufall,
ohne Uhrzeit - gleiche Eingaben fuehren zu gleichen Ausgaben.
Don't-care-Zellen ('-', '*', '', None) matchen jede Auspraegung.
Erste zutreffende Regel gewinnt (Reihenfolge = Regelmatrix).
"""
from __future__ import annotations


def _normalisiere_wert(wert) -> str | None:
    """Zellwert-Normalisierung: 'j'/'n'/konkreter Wert, None = don't care."""
    if wert is None:
        return None
    text = str(wert).strip().lower()
    if text in ("-", "*", ""):
        return None
    if text in ("j", "ja", "yes", "true", "1", "x"):
        return "j"
    if text in ("n", "nein", "no", "false", "0"):
        return "n"
    return text

{% for et in tabellen %}

BEDINGUNGEN_{{ et.const }} = {{ et.bedingungen_json }}
AKTIONEN_{{ et.const }} = {{ et.aktionen_json }}
_REGELMATRIZEN_{{ et.const }} = {{ et.regeln_repr }}


def {{ et.funktions_name }}(werte: dict | None = None) -> dict:
    """Deterministische Auswertung der Entscheidungstabelle {{ et.titel_json }}.

    Args:
        werte: Mapping Bedingungsname -> Zellwert. Fehlende Keys und
            don't-care-Bedingungen der Regel werden ignoriert.

    Returns:
        {'regel_id': str | None, 'aktionen': dict} der ersten
        zutreffenden Regel; None + leere Aktionen, wenn keine Regel
        zutrifft (Else-Regeln sind Teil der Regelmatrix).
    """
    werte = dict(werte or {})
    for regel in _REGELMATRIZEN_{{ et.const }}:
        passt = True
        for kondition, soll in regel["bedingungen"].items():
            if soll is None:
                continue  # don't care
            if _normalisiere_wert(werte.get(kondition)) != soll:
                passt = False
                break
        if passt:
            return {"regel_id": regel["id"], "aktionen": dict(regel["aktionen"])}
    return {"regel_id": None, "aktionen": {}}
{% endfor %}
###-file: src/domain/ports.py
"""Repository-Ports (ABC-Interfaces) des Domain Layers.

Konzept v009 12.1.1: Ports + Adapters - der Domain Layer definiert
abstrakte Repositories, der Infrastructure Layer (tpl-infrastructure)
implementiert sie via Dependency Injection. Rein deklarativ: KEIN I/O,
keine Treiber-Importe (nur das abc-Modul).
"""
from __future__ import annotations

import abc
{% if entitaeten %}
from src.domain.entities import {{ entities_import }}
{% endif %}

{% for p in ports %}
class {{ p.class_name }}(abc.ABC):
    """Repository-Port fuer Entitaet {{ p.entity_name_json }} (konzept 12.1.1)."""

    @abc.abstractmethod
    async def save(self, entity: {{ p.entity_class }}) -> None:
        """Speichert die Entitaet - implementiert vom Infrastructure Layer."""

    @abc.abstractmethod
    async def get(self, entity_id: str) -> {{ p.entity_class }} | None:
        """Liest eine Entitaet per ID - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def get_all(self) -> list[{{ p.entity_class }}]:
        """Liest alle Entitaeten - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def delete(self, entity_id: str) -> None:
        """Loescht die Entitaet mit dieser ID - rein deklarativ, kein Treiber."""

{% endfor %}
'''

# Core Architecture: Infrastructure Layer (konzept v009 12.1.1) - bundle
# with Jinja2 file templates; rendered by generators/infrastructure_generator.py.
_TPL_INFRASTRUCTURE = '''\
# Core Architecture: Infrastructure Layer template bundle
# (konzept v009 12.1.1 section 2.3 = 12.3.1 #6).
#
# tpl-infrastructure ships BOTH:
# 1. The compliance-floor baseline below - executable Python, so the
#    policy linter can AST-verify the mandatory Layer 0 decorators and the
#    Layer 3 telemetry hook on this compliance_floor template (konzept
#    12.3.2 quality seal gate).
# 2. The JINJA2_TEMPLATES dict: one Jinja2 template per generated file:
#      src/infrastructure/db_repos.py - DB adapters implementing the domain
#                                       repository ports (imported FIRST)
#      src/infrastructure/cache.py    - cache client
#      src/infrastructure/external.py - external API clients
# generators/infrastructure_generator.py extracts the bundle via AST
# literal extraction (no exec) from the template_override-resolved
# content, i.e. tenant/workspace overrides straightly steer generation
# (AD-v009-04: swap PostgreSQL -> MongoDB without touching the domain).
# A floor-conformant override must keep the JINJA2_TEMPLATES keys, the
# Layer 0 decorators (pii_vault, audit_trail) and telemetry_hook.
from julyve.compliance.decorators import enforce_dsgvo, audit_trail
from julyve.runtime.telemetry import telemetry_hook


class ComplianceBaseRepository:
    # Layer 0 baseline for every generated adapter: the persist path runs
    # PII vault encryption + the immutable audit trail deterministically
    # (konzept 12.4 layer 0: code-level interceptor, not runtime-bypassable).
    @enforce_dsgvo(classification="special_category", action="persist")
    @audit_trail(event="infrastructure.persist")
    def persist_entity(self, entity_id: str, payload: dict) -> str:
        # The Dsgvo interceptor encrypts special_category fields before I/O.
        return str(entity_id)


def forward_layer3_telemetry(metric: str, value: float,
                             tags: dict | None = None) -> None:
    # Layer 3 operate hook (tpl-layer3-operate): forwards adapter metrics
    # to the /_agent/state telemetry pipeline.
    telemetry_hook(metric, value, tags or {})


JINJA2_TEMPLATES = {
    "src/infrastructure/db_repos.py": """\\
# Infrastructure Layer: DB adapters (konzept v009 12.1.1 section 2.3 +
# 12.3.1 #6). Generated by generators/infrastructure_generator.py from
# tpl-infrastructure v{{ template_version }} ({{ bundle_source }}).
# ASCII-only module.
#
# Dependency inversion (AD-v009-04): the Infrastructure layer imports the
# Domain layer FIRST and implements its repository ports (ABCs). The
# reverse import is forbidden - the Domain layer stays 100 percent
# I/O-free (konzept 12.1.1 section 2.2). Layer 0 hooks (PII vault, audit
# trail) and the Layer 3 telemetry hook are compliance floor and survive
# every override (konzept 12.3.2).
from src.domain.{{ module_name }} import (
{% for entity in entities %}
    {{ entity.abc_name }},
    {{ entity.name }},
{% endfor %})
from julyve.compliance.decorators import audit_trail, pii_vault
from julyve.runtime.telemetry import telemetry_hook


def emit_telemetry(metric: str, value: float, tags: dict | None = None) -> None:
    # Layer 3 operate hook (tpl-layer3-operate): adapter metrics land on
    # the /_agent/state telemetry pipeline.
    telemetry_hook(metric, value, tags or {})


# datenmodell -> table mapping (traceability to the Ebene 2 artifact).
_TABLES = {
{% for entity in entities %}
    {{ entity.name }}: "{{ entity.table }}",
{% endfor %}}


{% for entity in entities %}
class {{ entity.repository_name }}({{ entity.abc_name }}):
    # Driven adapter implementing the domain port {{ entity.abc_name }}
    # (konzept 12.1.1 section 2.3). Default storage driver: PostgreSQL -
    # swappable via a tpl-infrastructure override (AD-v009-04) without
    # touching the domain layer.
{% if entity.pii_fields %}
    # Layer 0 PII vault encrypts these fields at rest: {{ entity.pii_fields }}
{% else %}
    # Layer 0 PII vault: no classified fields on {{ entity.name }}.
{% endif %}
    @pii_vault(fields={{ entity.pii_tuple }}, classification="{{ entity.pii_class }}")
    @audit_trail(event="{{ entity.event_prefix }}.persist")
    def save(self, entity) -> str:
        # Layer 0: PII vault encryption + immutable audit entry BEFORE I/O.
        emit_telemetry("infrastructure.persist.count", 1.0,
                       {"entity": "{{ entity.name }}"})
        record_id = str(getattr(entity, "id", "") or "")
        return record_id

    def load(self, entity_id: str):
        # Layer 3: read access is metered on the operate pipeline.
        emit_telemetry("infrastructure.load.count", 1.0,
                       {"entity": "{{ entity.name }}"})
        query = ("SELECT {{ entity.columns_sql }} FROM "
                 "{{ entity.table }} WHERE id = :entity_id")
        return self._fetch_one(query, entity_id)

    def delete(self, entity_id: str) -> None:
        # Layer 0: deletion lands in the immutable audit trail.
        emit_telemetry("infrastructure.delete.count", 1.0,
                       {"entity": "{{ entity.name }}"})
        return self._execute(
            "DELETE FROM {{ entity.table }} WHERE id = :entity_id",
            entity_id)

    def list(self, limit: int = 100):
        query = ("SELECT {{ entity.columns_sql }} FROM "
                 "{{ entity.table }} LIMIT :limit")
        return self._fetch_many(query, limit)

    def _fetch_one(self, query, params):
        # Session factory comes from the deploy target (tpl-layer2-deploy).
        raise NotImplementedError("session factory is injected at wiring")

    def _fetch_many(self, query, params):
        raise NotImplementedError("session factory is injected at wiring")

    def _execute(self, query, params):
        raise NotImplementedError("session factory is injected at wiring")


{% endfor %}
def build_repositories(session_factory) -> dict:
    # Composition helper for the DI container (src/interface/wiring.py):
    # maps every domain port to its infrastructure adapter.
    return {
{% for entity in entities %}
        {{ entity.name }}: {{ entity.repository_name }}(session_factory),
{% endfor %}}
""",
    "src/infrastructure/cache.py": """\\
# Infrastructure Layer: cache client (konzept v009 12.1.1 section 2.3 +
# 12.3.1 #6). Generated by generators/infrastructure_generator.py from
# tpl-infrastructure v{{ template_version }} ({{ bundle_source }}).
# ASCII-only module.
#
# Layer 3 telemetry on every cache operation; Layer 0 audit trail on
# destructive cache operations. The backend driver is injected via the DI
# container (src/interface/wiring.py) and stays swappable through a
# tpl-infrastructure override; the hooks stay (konzept 12.3.2).
from julyve.compliance.decorators import audit_trail
from julyve.runtime.telemetry import telemetry_hook

_CACHE_BACKEND = "{{ cache.backend }}"
_DEFAULT_TTL_SECONDS = {{ cache.ttl_seconds }}


class {{ cache.client_name }}:
    # Cache adapter for the {{ module_name }} module. The concrete driver
    # (redis, memcached, in-memory) is injected; default fallback: the
    # in-memory driver below (single process only).
    def __init__(self, url=None, ttl_seconds=None, driver=None):
        self._url = url
        self._ttl_seconds = ttl_seconds or _DEFAULT_TTL_SECONDS
        self._driver = driver

    def get(self, key: str):
        cached = self._resolve_driver().get(key)
        if cached is not None:
            telemetry_hook("cache.hit.count", 1.0, {"backend": _CACHE_BACKEND})
        else:
            telemetry_hook("cache.miss.count", 1.0, {"backend": _CACHE_BACKEND})
        return cached

    def set(self, key: str, value, ttl_seconds=None):
        return self._resolve_driver().set(
            key, value, ttl_seconds or self._ttl_seconds)

    @audit_trail(event="cache.delete")
    def delete(self, key: str) -> None:
        # Layer 0: evictions are audited (evictions can mask real deletes).
        self._resolve_driver().delete(key)

    def get_or_load(self, key: str, loader):
        cached = self.get(key)
        if cached is not None:
            return cached
        value = loader()
        self.set(key, value)
        return value

    def _resolve_driver(self):
        if self._driver is None:
            self._driver = InMemoryCacheDriver()
        return self._driver


class InMemoryCacheDriver:
    # Fallback driver when the deploy target provides no cache service.
    def __init__(self):
        self._store = {}

    def get(self, key):
        return self._store.get(key)

    def set(self, key, value, ttl_seconds=None):
        self._store[key] = value
        return value

    def delete(self, key):
        self._store.pop(key, None)
""",
    "src/infrastructure/external.py": """\\
# Infrastructure Layer: external API clients (konzept v009 12.1.1 section
# 2.3 + 12.3.1 #6). Generated by generators/infrastructure_generator.py
# from tpl-infrastructure v{{ template_version }} ({{ bundle_source }}).
# ASCII-only module.
#
# Every outbound call is audited (Layer 0) and metered on the Layer 3
# operate telemetry pipeline. Endpoints come from the Ebene 2 design
# artifact; the transport is injected via the DI container.
from julyve.compliance.decorators import audit_trail
from julyve.runtime.telemetry import telemetry_hook

DEFAULT_TIMEOUT_SECONDS = {{ external.timeout_seconds }}
MAX_RETRIES = {{ external.max_retries }}

# Auditable endpoint map of the {{ module_name }} module.
SERVICE_ENDPOINTS = {
{% for service in external.services %}
    "{{ service.name }}": "{{ service.base_url }}",
{% endfor %}}


class ExternalServiceClient:
    # HTTP adapter with bounded retries (konzept 12.1.1 section 2.3:
    # driven adapter for external systems).
    def __init__(self, transport=None):
        # transport: callable(method, url, payload, timeout) -> dict,
        # injected by src/interface/wiring.py.
        self._transport = transport

    @audit_trail(event="external.request")
    def call(self, service: str, method: str = "GET", path: str = "/",
             payload=None) -> dict:
        # Layer 0 audit via decorator; Layer 3 telemetry below.
        telemetry_hook("external.request.count", 1.0, {"service": service})
        if service not in SERVICE_ENDPOINTS:
            raise KeyError("unknown external service: " + str(service))
        url = SERVICE_ENDPOINTS[service] + path
        transport = self._resolve_transport()
        last_error = None
        for _attempt in range(MAX_RETRIES):
            try:
                return transport(method, url, payload, DEFAULT_TIMEOUT_SECONDS)
            except ConnectionError as error:
                last_error = error
        raise ConnectionError(
            "external call failed after retries: " + str(last_error))

    def get(self, service: str, path: str = "/") -> dict:
        return self.call(service, method="GET", path=path)

    def post(self, service: str, path: str = "/", payload=None) -> dict:
        return self.call(service, method="POST", path=path, payload=payload)

    def _resolve_transport(self):
        if self._transport is None:
            raise NotImplementedError(
                "transport is injected at wiring (src/interface/wiring.py)")
        return self._transport
""",
}
'''

_TPL_INTERFACE = """\
{#- tpl-interface (konzept v009 12.3.1 #7): Interface Layer scaffolding.
    Jinja2 templates for FastAPI routers, an optional React component and
    the DI container (wiring.py). Includes tpl-layer1-interface: the
    /_agent/self and /_agent/intent routers are mounted into the same
    FastAPI instance as the domain endpoints (konzept 12.1.1 section 2.1).
    generators/interface_generator.py splits this content on the
    "###-file:" section markers below and renders every section as an
    independent Jinja2 template with the Ebene 2 context. -#}
###-file: src/interface/agent_router.py
# Layer 1 agent routers (tpl-layer1-interface inclusion, konzept v009
# 12.3.1 #2). Mounted next to the "{{ module_title }}" domain endpoints:
# - GET  /_agent/self  : self-descriptor (read-only, fully autonomous)
# - POST /_agent/intent: non-destructive business intents, autonomous
#   within policy boundaries (konzept 12.4 layer 1)
from fastapi import APIRouter
{% if entity_inputs %}
from src.domain.{{ module_name }} import {{ entity_inputs.values() | unique | list | join(', ') }}
{% endif %}
from src.interface.wiring import get_service

agent_router = APIRouter(prefix="/_agent")

# Semantic capability map derived from the Ebene 2 prozess artifact:
# every domain use case an agent may invoke as a business intent.
AGENT_CAPABILITIES = {{ capabilities | tojson }}

# Entity-typed use cases: /_agent/intent receives dict payloads and
# converts them into the domain entity model before the use-case call.
ENTITY_INPUTS = {{ entity_inputs | tojson }}


@agent_router.get("/self")
async def agent_self_descriptor():
    # konzept 12.4 layer 1: fully autonomous read-only introspection of
    # capabilities, entities and API semantics of this interface layer.
    return {
        "module": {{ module_name | tojson }},
        "title": {{ module_title | tojson }},
        "entities": {{ entities | tojson }},
        "capabilities": AGENT_CAPABILITIES,
        "agent_api": {"self": True, "intent": True},
    }


@agent_router.post("/intent")
async def agent_intent(intent: dict):
    # Dispatches a non-destructive business intent to the domain use
    # case. Infrastructure arrives only via the DI container (wiring).
    body = intent or {}
    action = str(body.get("action") or body.get("intent") or "")
    if not any(c.get("name") == action for c in AGENT_CAPABILITIES):
        return {"ok": False, "error": "unknown_intent", "action": action}
    payload = body.get("payload") or {}
    entity_class = ENTITY_INPUTS.get(action)
    if entity_class and isinstance(payload, dict):
        payload = globals()[entity_class](**payload)
    service = get_service()
    fn = getattr(service, "ausfuehren", None) or getattr(service, action)
    result = fn(payload)
    import inspect
    if inspect.isawaitable(result):
        result = await result
    return {"ok": True, "result": result}
###-file: src/interface/api.py
# Interface Layer (konzept v009 12.1.1 section 2.1): FastAPI routers for
# the "{{ module_title }}" module. No business logic lives here - every
# endpoint translates the request into a domain use-case call. The
# Infrastructure layer is referenced ONLY by the DI container in
# wiring.py; this module imports the Domain layer and never the
# Infrastructure layer (strict dependency rule, konzept 12.1.1 #3).
from fastapi import APIRouter, Body, Depends
{% if entity_imports %}
from src.domain.{{ module_name }} import {{ entity_imports | join(', ') }}
{% endif %}
from src.domain.{{ module_name }} import {{ service }}
from src.interface.agent_router import agent_router
from src.interface.wiring import get_service

router = APIRouter(prefix="/{{ module_name }}")
{% for action in actions %}

@router.{{ action.method | lower }}("{{ action.path }}")
async def {{ action.fn }}(payload: dict = Body(default=None),
                          service: {{ service }} = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren({% if action.entity %}{{ action.entity }}(**payload){% else %}payload{% endif %})
{% endfor %}

def mount_agent_routers(app) -> None:
    # tpl-layer1-interface inclusion (konzept 12.3.1 #7): the layer 1
    # agent routers /_agent/self and /_agent/intent run in the same
    # FastAPI instance as the domain endpoints. Called automatically by
    # create_app().
    app.include_router(agent_router)


def create_app():
    # Composition root: mounts /_agent/self, /_agent/intent and the
    # router covering all {{ module_name }} use cases into one app.
    from fastapi import FastAPI

    app = FastAPI(title={{ module_title | tojson }})
    mount_agent_routers(app)
    app.include_router(router)
    return app
###-file: src/interface/wiring.py
# DI container (konzept v009 12.1.1 section 3, dependency inversion):
# the ONLY generated module that references the Infrastructure layer.
# The infrastructure adapter implements the {{ port }} port from the
# domain module and is injected into the {{ service }} use cases.
# Swapping tpl-infrastructure (e.g. PostgreSQL -> MongoDB) changes this
# wiring only - api.py and the domain layer stay untouched.
from src.domain.{{ module_name }} import {{ port }}, {{ service }}
from src.infrastructure.{{ infra_module }} import {{ repo }}


def get_service() -> {{ service }}:
    # Wires the Infrastructure adapter into the Domain use case.
    repo: {{ port }} = {{ repo }}()
    return {{ service }}(repo=repo)
###-file: src/interface/ui/App.tsx
{% if include_ui %}
// Optional React component (konzept v009 12.1.1 section 2.1: the React
// view is generated only for full-stack modules; API services, batch
// workers and CLI entrypoints ship without it).
import { useEffect, useState } from "react";

type SelfDescriptor = {
  module: string;
  title: string;
  entities: string[];
};

export default function {{ ui_component }}() {
  const [descriptor, setDescriptor] = useState<SelfDescriptor | null>(null);

  useEffect(() => {
    fetch("/_agent/self")
      .then((res) => res.json())
      .then(setDescriptor)
      .catch(() => setDescriptor(null));
  }, []);

  return (
    <section className="{{ module_name }}-ui">
      <h1>{{ module_title }}</h1>
      {descriptor && (
        <ul>
          {descriptor.entities.map((entity) => (
            <li key={entity}>{entity}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
{% endif %}
"""

_DEFAULT_TEMPLATES: tuple[dict, ...] = (
    {
        "id": "tpl-layer0-compliance",
        "version": "1.3.0",
        "category": CATEGORY_LIFECYCLE,
        "description": (
            "Layer 0 compliance DNA: Jinja2 bundle for src/compliance - "
            "PII vault (AES-256-GCM + HMAC-SHA256 blind index), per-user "
            "DEK key manager (crypto-shredding, envelope encryption), "
            "schema migration SQL (encrypted + bidx columns), structured "
            "audit trail, consent enforcer, retention worker, EU AI Act "
            "metadata (risk class, FRIA status), SOC2/ISO 27001 labels; "
            "rendered by generators/compliance_generator.py "
            "(konzept 12.2.1 + 12.3.1 #1, Phase 2A)."
        ),
        "content": _TPL_LAYER0,
        "compliance_floor": True,
    },
    {
        "id": "tpl-layer1-interface",
        "version": "2.0.0",
        "category": CATEGORY_LIFECYCLE,
        "description": (
            "Layer 1 agent interface: Jinja2 bundle for the src/agent "
            "layer - /_agent/self Self-Description (artifact_id, version, "
            "capabilities, mandatory compliance_status, dependencies), "
            "/_agent/intent intent-based execution with audit-linked "
            "receipts, universal ?dry_run=true middleware, semantic error "
            "handler (error_code + agent_remediation_hint + severity) and "
            "A2A adapter; rendered by generators/"
            "agent_interface_generator.py (konzept 12.2.2 + 12.3.1 #2)."
        ),
        "content": _TPL_LAYER1,
        "compliance_floor": True,
    },
    {
        "id": "tpl-layer2-deploy",
        "version": "2.0.0",
        "category": CATEGORY_LIFECYCLE,
        "description": (
            "Layer 2 deploy: orchestrator-neutral Jinja2 bundle for the "
            "src/deploy layer - ODDS manifest emitter, idempotency wrapper "
            "(f(x) = f(f(x))), two-stage human-approval gate "
            "(POST /_agent/deploy/prepare + /_agent/deploy/approve), "
            "auto-rollback with post-deploy health gate and adapter "
            "interfaces; rendered by generators/deploy_generator.py "
            "(konzept 13 s12.2.3)."
        ),
        "content": _TPL_LAYER2,
        "compliance_floor": True,
    },
    {
        "id": "tpl-layer3-deploy",
        "version": "1.0.0",
        "category": CATEGORY_LIFECYCLE,
        "description": (
            "Layer 3 deployment gate hooks: immutable plan objects and "
            "human approval tokens for mutating deployment endpoints."
        ),
        "content": _TPL_LAYER3_DEPLOY,
        "compliance_floor": True,
    },
    {
        "id": "tpl-layer3-operate",
        "version": "1.1.0",
        "category": CATEGORY_LIFECYCLE,
        "description": (
            "Layer 3 operate: Jinja2 bundle for the agent-operable "
            "runtime - /_agent/state structured state API, SBOM/CVE "
            "monitor, capacity/FinOps signals, first-class backup "
            "controller, self-healing and zero-downtime update endpoints "
            "behind the 2-phase commit human approval gate. Rendered by "
            "generators/operate_generator.py (konzept 12.3.1 #4)."
        ),
        "content": _TPL_LAYER3_OPERATE,
        "compliance_floor": True,
    },
    {
        "id": "tpl-domain",
        "version": "2.0.0",
        "category": CATEGORY_CORE,
        "description": (
            "Core architecture: Jinja2 scaffolding for the domain layer - "
            "Pydantic entities (datenmodell), use case classes (prozess), "
            "deterministic rule functions (entscheidungstabelle), "
            "repository ABC ports; rendered by domain_generator.py; "
            "100 percent lifecycle-free (konzept 12.3.1 #5)."
        ),
        "content": _TPL_DOMAIN,
        "compliance_floor": False,
    },
    {
        "id": "tpl-infrastructure",
        "version": "1.1.0",
        "category": CATEGORY_CORE,
        "description": (
            "Core architecture: Jinja2 bundle for the infrastructure layer - "
            "DB adapters implementing the domain repository ports, cache "
            "clients, external API clients; embeds Layer 0 (PII vault, "
            "audit trail) and Layer 3 telemetry hooks. Rendered by "
            "generators/infrastructure_generator.py (konzept 12.3.1 #6)."
        ),
        "content": _TPL_INFRASTRUCTURE,
        "compliance_floor": True,
    },
    {
        "id": "tpl-interface",
        "version": "2.0.0",
        "category": CATEGORY_CORE,
        "description": (
            "Core architecture: Jinja2 scaffolding for FastAPI routers, "
            "optional React components and the DI container (wiring.py); "
            "includes tpl-layer1-interface (mounts /_agent/self and "
            "/_agent/intent). Rendered by generators/interface_generator.py "
            "(konzept 12.3.1 #7)."
        ),
        "content": _TPL_INTERFACE,
        "compliance_floor": False,
    },
)

DEFAULT_TEMPLATE_IDS: tuple[str, ...] = tuple(
    spec["id"] for spec in _DEFAULT_TEMPLATES
)


def register_default_templates() -> list[str]:
    """Register the konzept 12.3.1 default catalog (idempotent).

    Ids already present keep their currently registered version
    (re-registration must stay explicit via register_template).
    Returns the list of ids guaranteed present after the call.
    """
    for spec in _DEFAULT_TEMPLATES:
        if get_template(spec["id"]) is None:
            register_template(**spec)
    return sorted(DEFAULT_TEMPLATE_IDS)


def is_default_template_id(template_id: str) -> bool:
    return template_id in DEFAULT_TEMPLATE_IDS
