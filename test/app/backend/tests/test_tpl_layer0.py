# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-layer0-compliance template + compliance generator (v009).

konzept v009 12.2.1 (Layer 0 - Compliance DNA, Entwurfszeit) + 12.3.1 #1
(tpl-layer0-compliance template), Kanban task t_b9373d31.

Verified acceptance criteria:
1. tpl-layer0-compliance registered as lifecycle default template with
   compliance_floor=True and an eight-file Jinja2 bundle for src/compliance
   (Phase 2A: + key_manager.py + schema_migration.sql).
2. PII vault generates AES-256-GCM field encryption for the fields the
   datenmodell classifies (personal + special_category).
3. Audit logger writes a structured trail (actor/action/resource/intent/
   before-after hashes, WORM append-only sink).
4. Consent enforcer blocks every query without a valid consent token on
   special_category models (pre-query hook).
5. Retention worker performs cron-based deletion (crypto-shredding
   strategy for classified models).
6. EU AI Act metadata compiles risk class + FRIA status into the
   artifact.
7. SOC2 / ISO 27001 labels (hardened infrastructure defaults).
8. The compliance floor is enforced: floor-disabling overrides are
   rejected by the policy linter (quality seal gate).
9. Phase 2A: blind index (HMAC-SHA256) + per-user DEK key manager
   (crypto-shredding) + schema migration SQL (two DB columns per
   pii=True field: <f>_encrypted + <f>_bidx).

The generated compliance modules are stdlib-only, so the tests execute
the generated code behaviorally (exec), not only string-match it.

ASCII-only file per project convention.
"""
from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone

import pytest

from backend import policy_linter
from backend import template_override as tmpl_override
from backend import template_registry
from backend.generators import compliance_generator as comp_gen
from backend.generators import infrastructure_generator as infra_mod
from backend.template_override import ComplianceFloorViolation

VAULT = "src/compliance/pii_vault.py"
KEYMGR = "src/compliance/key_manager.py"
SCHEMA_SQL = "src/compliance/schema_migration.sql"
AUDIT = "src/compliance/audit_logger.py"
CONSENT = "src/compliance/consent_enforcer.py"
RETENTION = "src/compliance/retention_worker.py"
AIACT = "src/compliance/ai_act_metadata.py"
ISOLABELS = "src/compliance/iso_labels.py"
EXPECTED_PATHS = {VAULT, KEYMGR, SCHEMA_SQL, AUDIT, CONSENT, RETENTION,
                  AIACT, ISOLABELS}

# datenmodell with node-level pii_classification (Task t_e90ffc76):
# special_category drives consent + crypto-shredding + HIGH_RISK/FRIA.
DATENMODELL_NODE = {
    "id": "dm-4711",
    "type": "datenmodell",
    "title": "Datenmodell Patientenakte",
    "pii_classification": "special_category",
    "data": {
        "module_name": "patientenakte",
        "retention_days": 730,
        "consent_scope": "medical_ai_processing",
        "entitaeten": [
            {"name": "Patient",
             "attribute": ["id", "patient_email", "health_note"]},
            {"name": "Vertrag", "attribute": ["id", "betrag"]},
        ],
    },
}


@pytest.fixture(autouse=True)
def _fresh_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    tmpl_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    tmpl_override.clear_overrides()


_UNSET = object()


def generate(node=_UNSET, **kwargs) -> dict:
    return comp_gen.generate_compliance(
        DATENMODELL_NODE if node is _UNSET else node, **kwargs)


def _exec(path: str, result: dict | None = None) -> dict:
    """Compile + execute one generated module (stdlib-only by design)."""
    code = (result or generate())["code"][path]
    # dont_inherit: the generated module must compile exactly as a real
    # file import would - WITHOUT inheriting this test module's future
    # flags (from __future__ import annotations would stringify the
    # dataclass annotations of the generated AI Act metadata).
    namespace: dict = {"__name__": path.replace("/", "_").replace(".", "_")}
    exec(compile(code, path, "exec", dont_inherit=True), namespace)
    return namespace


# ---------------------------------------------------------------- registry


def test_tpl_layer0_registered_with_jinja_bundle_and_floor():
    template = template_registry.get_template("tpl-layer0-compliance")
    assert template is not None
    assert template.category == "lifecycle"
    assert template.compliance_floor is True
    assert template.version >= "1.2.0"

    assert "JINJA2_TEMPLATES" in template.content
    assert "{{" in template.content and "{%" in template.content
    for path in EXPECTED_PATHS:
        assert f'"{path}"' in template.content
    # Compliance floor patterns are encoded in the bundle baseline.
    assert "@enforce_dsgvo" in template.content
    assert "@audit_trail" in template.content
    assert "AIActMetadata" in template.content
    assert "scrub_pii" in template.content


def test_default_layer0_content_passes_own_floor():
    """The default content satisfies its own compliance floor (12.3.2)."""
    template = template_registry.get_template("tpl-layer0-compliance")
    result = policy_linter.lint_override("tpl-layer0-compliance",
                                         template.content)
    assert result["valid"] is True, result["violations"]
    assert result["checked_patterns"] == ["enforce_dsgvo", "audit_trail",
                                          "AIActMetadata", "scrub_pii"]


def test_generator_uses_default_bundle_at_level_0():
    bundle = comp_gen._resolve_bundle()
    assert bundle["bundle_source"] == "core_default"
    assert set(bundle["templates"]) == EXPECTED_PATHS
    assert bundle["resolved"]["source_level_name"] == "core-default"


# --------------------------------------------------------------- generator


def test_generate_returns_valid_artifacts_with_phase2a_modules():
    result = generate()
    assert {entry["pfad"] for entry in result["files"]} == EXPECTED_PATHS
    for entry in result["files"]:
        assert entry["typ"] == "code"
        if entry["pfad"].endswith(".py"):
            assert entry["sprache"] == "python"
            # fail loud before the quality seal gate
            ast.parse(entry["code"])
        else:
            # Phase 2A: schema_migration.sql ist eine SQL-Datei
            assert entry["pfad"] == SCHEMA_SQL
            assert entry["sprache"] == "sql"
    assert result["template"]["id"] == "tpl-layer0-compliance"
    assert result["template"]["source_level_name"] == "core-default"
    assert result["trace"]["datenmodell"] == "dm-4711"
    assert result["trace"]["pii_classification"] == "special_category"
    assert result["trace"]["kanban"] == "t_b9373d31"
    # Phase 2A: Layer-0-Module + blind index + crypto-shredding
    assert set(result["trace"]["layer0_modules"]) == {
        "pii_vault", "key_manager", "schema_migration", "audit_logger",
        "consent_enforcer", "retention_worker", "ai_act_metadata",
        "iso_labels"}


def test_komponenten_report_classification_driven_enforcement():
    komponenten = generate()["komponenten"]
    assert komponenten["pii_classification"] == "special_category"
    assert komponenten["encryption"]["cipher"] == "AES-256-GCM"
    assert komponenten["encryption"]["required"] is True
    assert komponenten["consent_required"] is True
    assert komponenten["consent_scope"] == "medical_ai_processing"
    assert komponenten["retention"] == {
        "active": True, "days": 730, "cron": "0 3 * * *",
        "strategy": "crypto_shredding",
        "last_activity_field": "last_activity"}
    assert komponenten["ai_act"]["risk_class"] == "HIGH_RISK"
    assert komponenten["ai_act"]["fria_status"] == "APPROVED"
    assert komponenten["ai_act"]["fria_reference_id"].startswith("FRIA-")
    assert komponenten["iso"]["soc2_criteria"] == [
        "CC6.1", "CC6.7", "CC7.2", "P4.2"]
    protected = {(f["entity"], f["column"])
                 for f in komponenten["protected_fields"]}
    assert ("Patient", "patient_email") in protected
    assert ("Patient", "health_note") in protected
    # Unclassified fields stay 'none' even on a classified model
    # (konzept 12.2.1 sample: record_id stays NONE).
    assert ("Vertrag", "betrag") not in protected


# ------------------------------------------------------------------ 2 vault


def test_pii_vault_generates_aes_256_gcm():
    code = generate()["code"][VAULT]
    assert 'ALGORITHM = "AES-256-GCM"' in code
    assert 'NODE_CLASSIFICATION = "special_category"' in code
    assert "ENCRYPTION_REQUIRED = True" in code
    assert 'PROTECTED_FIELDS = ("patient_email", "health_note")' in code
    tree = ast.parse(code)
    functions = {node.name for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef,
                                      ast.AsyncFunctionDef))}
    assert {"encrypt_field", "decrypt_field", "seal_record",
            "unseal_record", "generate_nonce"} <= functions
    # Field inventory derives from the datenmodell tagging (12.2.1).
    assert "#   - Patient.patient_email -> personal" in code
    assert "#   - Patient.health_note -> special_category" in code
    # AES-GCM backend binding: AEAD envelope, fresh nonce per value.
    assert "ciphers.aead import AESGCM" in code


def test_pii_vault_roundtrip_seals_protected_fields_only():
    pytest.importorskip("cryptography")
    ns = _exec(VAULT)
    key = bytes(range(32))
    record = {"id": "p1", "patient_email": "p@example.com",
              "health_note": "anamnesis", "betrag": 120}
    sealed = ns["seal_record"](record, key)
    assert sealed["patient_email"] != record["patient_email"]
    assert sealed["health_note"] != record["health_note"]
    assert sealed["betrag"] == 120  # unclassified fields stay plaintext
    assert sealed["id"] == "p1"
    assert ns["unseal_record"](sealed, key) == record


# ------------------------------------------------------------ 3 audit logger


def test_audit_logger_writes_structured_trail():
    ns = _exec(AUDIT)
    assert ns["AUDIT_SINK_KIND"] == "append_only_worm"
    assert ns["HASH_ALGORITHM"] == "sha256"
    assert ns["AUDIT_SPECIAL_READS"] is True  # special_category model
    entry = ns["emit_audit"](
        "nurse-1", "read", "patient.p1", intent="treatment",
        before={"health_note": "x"},
        occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    for field in ns["AUDIT_LOG_FIELDS"]:
        assert field in entry
    assert entry["actor"] == "nurse-1"
    assert entry["action"] == "read"
    assert entry["resource"] == "patient.p1"
    assert entry["intent"] == "treatment"
    assert entry["timestamp"].startswith("2026-01-01")
    assert len(entry["before_hash"]) == 64
    assert entry["after_hash"] == ""
    assert entry["hash_algorithm"] == "sha256"
    drained = ns["drain_audit_buffer"]()
    assert drained[0]["action"] == "read"  # WORM buffer holds the entry
    assert ns["drain_audit_buffer"]() == []  # drain is destructive


# -------------------------------------------------------- 4 consent enforcer


def test_consent_enforcer_blocks_query_without_token():
    ns = _exec(CONSENT)
    assert ns["CONSENT_REQUIRED"] is True
    assert ns["CONSENT_SCOPE"] == "medical_ai_processing"
    assert ns["NODE_CLASSIFICATION"] == "special_category"
    hook = ns["ConsentPreQueryHook"]()
    # No token: the pre-query hook blocks SELECT/INSERT (12.2.1).
    with pytest.raises(ns["ConsentError"]):
        hook.before_query("patient", None)
    # Wrong scope or revoked token: blocked as well.
    with pytest.raises(ns["ConsentError"]):
        hook.before_query("patient", {"scope": "other", "granted": True})
    with pytest.raises(ns["ConsentError"]):
        ns["enforce_consent_pre_query"]("patient", {"granted": False})
    # Valid token for the required scope: the query may run.
    allowed = hook.before_query(
        "patient", {"scope": ns["CONSENT_SCOPE"], "granted": True})
    assert allowed == {"allowed": True, "checked": True,
                       "scope": "medical_ai_processing"}


def test_consent_enforcer_passes_through_without_consent_bound_data():
    personal = dict(DATENMODELL_NODE, pii_classification="personal")
    ns = _exec(CONSENT, generate(personal))
    assert ns["CONSENT_REQUIRED"] is False
    hook = ns["ConsentPreQueryHook"]()
    assert hook.before_query("kontakt", None) == {
        "allowed": True, "checked": False,
        "reason": "consent not required for personal"}


# ------------------------------------------------------- 5 retention worker


def test_retention_worker_deletes_after_cron_tick():
    ns = _exec(RETENTION)
    assert ns["RETENTION_ACTIVE"] is True
    assert ns["RETENTION_DAYS"] == 730
    assert ns["RETENTION_CRON"] == "0 3 * * *"  # cron-based deletion
    assert ns["DELETION_STRATEGY"] == "crypto_shredding"
    now = datetime(2026, 8, 1, tzinfo=timezone.utc)
    stale = {"id": "rec-old",
             "last_activity": (now - timedelta(days=800)).isoformat()}
    fresh = {"id": "rec-new",
             "last_activity": (now - timedelta(days=5)).isoformat()}
    ghost = {"id": "rec-ghost"}  # no activity marker -> conservative stale
    deletions: list = []
    result = ns["run_retention_sweep"](
        [stale, fresh, ghost], now=now,
        deleter=lambda record_id, strategy="": deletions.append(
            (record_id, strategy)))
    assert deletions == [("rec-old", "crypto_shredding"),
                         ("rec-ghost", "crypto_shredding")]
    assert result["deleted"] == ["rec-old", "rec-ghost"]
    assert result["cutoff"] == "2024-08-01T00:00:00+00:00"
    assert result["audit_event"] == "compliance.retention.sweep"


def test_retention_worker_inactive_for_unclassified_models():
    no_pii = {
        "id": "dm-2", "type": "datenmodell", "title": "Datenmodell Vertrag",
        "data": {"module_name": "vertrag",
                 "entitaeten": [{"name": "Vertrag",
                                 "attribute": ["id", "betrag"]}]}}
    ns = _exec(RETENTION, generate(no_pii))
    assert ns["RETENTION_ACTIVE"] is False
    sweep = ns["run_retention_sweep"]([{"id": "r", "last_activity":
                                        "2000-01-01"}])
    assert sweep["deleted"] == []
    assert sweep["active"] is False


# ---------------------------------------------------- 6 EU AI Act metadata


def test_ai_act_metadata_carries_risk_class_and_fria():
    ns = _exec(AIACT)
    meta = ns["COMPONENT_COMPLIANCE_META"]
    assert meta.risk_class == ns["AIActRiskClass"].HIGH_RISK
    assert meta.risk_class.value == "HIGH_RISK"
    assert meta.fria_status == "APPROVED"
    assert meta.fria_reference_id == "FRIA-dm-4711"
    assert meta.conformity_assessment == "INTERNAL_CONTROL_ANNEX_VI"
    assert meta.technical_documentation_ref == (
        "docs/compliance/patientenakte/technical-documentation.md")
    assert ns["fria_required"]() is True


def test_ai_act_risk_class_follows_classification_level():
    personal = dict(DATENMODELL_NODE, pii_classification="personal")
    ns = _exec(AIACT, generate(personal))
    meta = ns["COMPONENT_COMPLIANCE_META"]
    assert meta.risk_class.value == "LIMITED_RISK"
    assert meta.fria_status == "NOT_REQUIRED"
    assert ns["fria_required"]() is False


def test_invalid_ai_act_risk_class_override_fails_loud():
    node = dict(DATENMODELL_NODE,
                data=dict(DATENMODELL_NODE["data"],
                          ai_act_risk_class="not_a_class"))
    with pytest.raises(comp_gen.ComplianceGenerationError):
        generate(node)


# ------------------------------------------------------------- 7 iso labels


def test_iso_labels_hardened_defaults():
    ns = _exec(ISOLABELS)
    assert ns["SOC2_TRUST_SERVICES_CRITERIA"] == [
        "CC6.1", "CC6.7", "CC7.2", "P4.2"]
    assert ns["ISO27001_CONTROLS"] == ["A.8.24", "A.8.15", "A.5.34"]
    labels = ns["component_labels"]()
    assert labels["encryption_at_rest"] == "AES-256-GCM"
    assert labels["tls_in_transit"] == "TLS 1.3+"
    assert labels["network_segmentation"] == "strict"
    assert ns["iso_control_reference"]("A.8") == ("A.8.24", "A.8.15")


# --------------------------------------------------- 8 classification map


def test_enforcement_scales_with_pii_classification():
    personal = dict(DATENMODELL_NODE, pii_classification="personal")
    result = generate(personal)
    assert "ENCRYPTION_REQUIRED = True" in result["code"][VAULT]
    assert "CONSENT_REQUIRED = False" in result["code"][CONSENT]
    assert "RETENTION_ACTIVE = True" in result["code"][RETENTION]
    assert result["template"]["id"] == "tpl-layer0-compliance"


def test_classification_none_disarms_consent_and_retention():
    no_pii = {
        "id": "dm-2", "type": "datenmodell", "title": "Datenmodell Vertrag",
        "data": {"module_name": "vertrag",
                 "entitaeten": [{"name": "Vertrag",
                                 "attribute": ["id", "betrag"]}]}}
    result = generate(no_pii)
    assert "ENCRYPTION_REQUIRED = False" in result["code"][VAULT]
    assert "PROTECTED_FIELDS = ()" in result["code"][VAULT]
    assert "CONSENT_REQUIRED = False" in result["code"][CONSENT]
    assert "RETENTION_ACTIVE = False" in result["code"][RETENTION]
    ns = _exec(AIACT, result)
    assert ns["COMPONENT_COMPLIANCE_META"].risk_class.value == "MINIMAL_RISK"
    assert ns["fria_required"]() is False


def test_pii_classification_read_from_data_payload():
    """The field can ride at node level or inside the data payload."""
    node = {"id": "dm-3", "type": "datenmodell", "title": "Datenmodell Kontakt",
            "data": {"pii_classification": "personal",
                     "entitaeten": [{"name": "Kontakt",
                                     "attribute": ["email"]}]}}
    result = generate(node)
    assert "trace" in result
    assert result["trace"]["pii_classification"] == "personal"
    assert '("email",)' in result["code"][VAULT]  # single-field tuple


def test_invalid_pii_classification_fails_loud():
    with pytest.raises(comp_gen.ComplianceGenerationError):
        generate(dict(DATENMODELL_NODE, pii_classification="top_secret"))
    with pytest.raises(comp_gen.ComplianceGenerationError):
        generate(None)


# ------------------------------------------------------- 9 compliance floor


def test_compliance_floor_blocks_enforcement_removing_override():
    """konzept 12.3.2: the quality seal gate refuses floor downgrades."""
    stripped = """\\
# Override attempt: audit logger without the Dsgvo enforcement.
import hashlib


def emit_audit(actor, action, resource):
    return {"actor": actor}
"""
    result = policy_linter.lint_override("tpl-layer0-compliance", stripped)
    assert result["valid"] is False
    joined = " | ".join(result["violations"])
    assert "enforce_dsgvo" in joined
    assert "scrub_pii" in joined
    with pytest.raises(ComplianceFloorViolation):
        tmpl_override.register_override(
            tenant_id="tenant-ahd",
            template_id="tpl-layer0-compliance",
            override_content=stripped)


def test_override_without_bundle_falls_back_and_keeps_floor():
    """An override dropping JINJA2_TEMPLATES must not break generation."""
    tmpl_override.register_override(
        tenant_id="tenant-ahd",
        template_id="tpl-layer0-compliance",
        override_content="""\\
# Tenant override: keeps every enforcement pattern, ships no bundle.
from enum import Enum
from julyve.compliance.decorators import enforce_dsgvo, audit_trail
from julyve.compliance.ai_act import AIActMetadata


class PIIClassification(str, Enum):
    NONE = "none"


@enforce_dsgvo(classification="special_category", action="persist")
@audit_trail(event="compliance.persist")
def write_audit_sink(event: str, payload: dict) -> None:
    ...


def scrub_pii(record: dict, classification) -> dict:
    return record


def render_ai_act_metadata(risk_class: str) -> AIActMetadata:
    return AIActMetadata(risk_class=risk_class, fria_status="APPROVED")
""")
    result = generate(DATENMODELL_NODE, tenant_id="tenant-ahd")
    assert result["template"]["source_level_name"] == "tenant"
    assert result["template"]["bundle_source"] == "core_default_fallback"
    assert 'ALGORITHM = "AES-256-GCM"' in result["code"][VAULT]
    assert {"pii_vault", "key_manager", "schema_migration", "audit_logger",
            "consent_enforcer", "retention_worker", "ai_act_metadata",
            "iso_labels"} == set(result["trace"]["layer0_modules"])


# ------------------------------------------------------------------ engines


def test_fallback_engine_matches_jinja2_output(monkeypatch):
    """The documented subset fallback renders identical output (no jinja2)."""
    baseline = generate()
    monkeypatch.setattr(infra_mod, "jinja2", None)
    fallback = generate()
    assert fallback["code"] == baseline["code"]


def test_unknown_template_id_raises_keyerror():
    with pytest.raises(KeyError):
        generate(template_id="tpl-nope")
