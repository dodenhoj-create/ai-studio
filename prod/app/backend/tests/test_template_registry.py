# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: Template-Registry + Policy-Linter + Override-Kaskade (konzept v009 12.3).

Covers the Kanban task requirements:
1. Register the 7 konzept template categories, all findable (plus the
   tpl-layer3-deploy template the task spec explicitly lists, 8 total).
2. Workspace-level override is resolved ahead of the core default.
3. Project-level override supersedes the workspace level.
4. Policy-Linter rejects overrides that disable the compliance floor.
5. SemVer versioning: drift detection after a template version change.

ASCII-only file per project convention.
"""
from __future__ import annotations

import pytest

from backend import policy_linter
from backend import template_override as tmpl_override
from backend import template_registry
from backend.template_override import ComplianceFloorViolation
from backend.template_registry import parse_version

TENANT_AHD = "tenant-ahd"
WORKSPACE_SAAS = "ws-saas-1"
PROJECT_LOCAL = "proj-4711"

# 7 konzept 12.3.1 categories + the additionally specified lifecycle
# template tpl-layer3-deploy.
EXPECTED_TEMPLATE_IDS = {
    "tpl-layer0-compliance",
    "tpl-layer1-interface",
    "tpl-layer2-deploy",
    "tpl-layer3-deploy",
    "tpl-layer3-operate",
    "tpl-domain",
    "tpl-infrastructure",
    "tpl-interface",
}

# Floor-conformant workspace override for tpl-infrastructure (keeps the
# required enforcement patterns, swaps the repository driver).
VALID_INFRA_OVERRIDE = """\
# Workspace override: swap the default PostgreSQL repository driver for
# MongoDB. PII/Dsgvo enforcement, audit trail and telemetry stay intact.
from julyve.compliance.decorators import enforce_dsgvo, audit_trail


class MongoRepository:
    # Implements RepositoryInterface from tpl-domain.
    def load(self, entity_id: str): ...
    def save(self, entity): ...


@enforce_dsgvo(entity="DomainEntity", classification="special_category")
def persist_entity(entity) -> str:
    pii_encryption_hook(field="email", value=entity.email)
    ...


@audit_trail(event="entity.persist")
def audit_sink(event: str, payload: dict) -> None:
    ...


def telemetry_hook(metric: str, value: float) -> None:
    # Forwards metrics to the layer 3 operate telemetry pipeline.
    ...
"""

# Floor-violating override: drops enforce_dsgvo, AIActMetadata and the
# PII scrubber (the konzept 'blockierter Override' example direction).
BROKEN_LAYER0_OVERRIDE = """\
# Attempts to remove the PII/Dsgvo enforcement - must be rejected.
from julyve.compliance.decorators import audit_trail


@audit_trail(event="record.read")
def read_contact_record(record_id: str) -> dict:
    ...
"""

# Floor-conformant tenant override for tpl-layer0-compliance: hardens
# logging, keeps every required enforcement pattern.
VALID_LAYER0_OVERRIDE = """\
# Tenant hardening: ISO-27001 logging tightened, Dsgvo hooks kept.
from enum import Enum
from julyve.compliance.decorators import enforce_dsgvo, audit_trail
from julyve.compliance.ai_act import AIActMetadata


@enforce_dsgvo(field="email", classification="personal")
def read_contact_record(record_id: str) -> dict:
    ...


@audit_trail(event="iso27001.record_read", payload_signed=True)
def write_audit_sink(event: str, payload: dict) -> None:
    ...


def scrub_pii(record: dict, classification: str) -> dict:
    ...


def render_ai_act_metadata(risk_class: str) -> AIActMetadata:
    ...
"""

# ODDS manifest override that removes the approval gate - rejected.
BROKEN_ODDS_OVERRIDE = """\
schema_version: "julyve.odds/v1"
artifact_ref: "urn:julyve:eam:artifact:custom:v2"
compute:
  execution_model: "batch_job"
idempotency:
  key_strategy: "request_hash_sha256"
# approval gate removed at workspace level - must be rejected
"""


@pytest.fixture(autouse=True)
def _isolated_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    tmpl_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    tmpl_override.clear_overrides()


# ------------------------------------------------------------------ 1


def test_register_seven_categories_all_findable():
    templates = template_registry.list_templates()
    ids = {t.id for t in templates}

    assert EXPECTED_TEMPLATE_IDS <= ids
    assert set(template_registry.DEFAULT_TEMPLATE_IDS) == ids
    assert len(templates) == 8

    for template in templates:
        found = template_registry.get_template(template.id)
        assert found is not None
        assert found.id == template.id
        assert found.version == template.version
        assert found.category in ("lifecycle", "core")
        assert found.description.strip()
        assert found.content.strip()

    by_id = {t.id: t for t in templates}
    for template_id in [
        "tpl-layer0-compliance",
        "tpl-layer1-interface",
        "tpl-layer2-deploy",
        "tpl-layer3-deploy",
        "tpl-layer3-operate",
    ]:
        assert by_id[template_id].category == "lifecycle"
    for template_id in ["tpl-domain", "tpl-infrastructure", "tpl-interface"]:
        assert by_id[template_id].category == "core"

    assert template_registry.list_templates(category="lifecycle") == [
        t for t in templates if t.category == "lifecycle"
    ]


def test_compliance_floor_flags_of_default_templates():
    by_id = {t.id: t for t in template_registry.list_templates()}
    # Core start-point templates (domain + interface) carry no compliance
    # floor: the interface layer is free-form Jinja2 scaffolding rendered
    # by generators/interface_generator.py (kanban t_bdce335f).
    assert by_id["tpl-domain"].compliance_floor is False
    assert by_id["tpl-interface"].compliance_floor is False
    for template_id in EXPECTED_TEMPLATE_IDS - {"tpl-domain", "tpl-interface"}:
        assert by_id[template_id].compliance_floor is True


def test_default_floor_templates_pass_their_own_lint():
    """Every default content must satisfy its own compliance floor."""
    for template in template_registry.list_templates():
        if not template.compliance_floor:
            continue
        result = policy_linter.lint_override(template.id, template.content)
        assert result["valid"], (
            f"{template.id} default content violates its own floor: "
            f"{result['violations']}"
        )


# ------------------------------------------------------------------ 2


def test_workspace_level_override_is_resolved():
    template = template_registry.get_template("tpl-infrastructure")
    base = tmpl_override.resolve_template(
        "tpl-infrastructure",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
    )
    assert base["source_level"] == 0
    assert base["content"] == template.content
    assert base["mode"] == "default"

    record = tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        template_id="tpl-infrastructure",
        override_content=VALID_INFRA_OVERRIDE,
    )
    assert record.level == tmpl_override.LEVEL_WORKSPACE

    resolved = tmpl_override.resolve_template(
        "tpl-infrastructure",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
    )
    assert resolved["source_level"] == 2
    assert resolved["source_level_name"] == "workspace"
    assert resolved["content"] == VALID_INFRA_OVERRIDE
    assert resolved["template_version"] == template.version

    # A different workspace still resolves to the immutable default.
    other = tmpl_override.resolve_template(
        "tpl-infrastructure",
        tenant_id=TENANT_AHD,
        workspace_id="ws-other",
    )
    assert other["source_level"] == 0
    assert other["content"] == template.content


def test_tenant_level_override_resolves_without_workspace():
    tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        template_id="tpl-layer0-compliance",
        override_content=VALID_LAYER0_OVERRIDE,
    )
    resolved = tmpl_override.resolve_template(
        "tpl-layer0-compliance", tenant_id=TENANT_AHD
    )
    assert resolved["source_level"] == 1
    assert resolved["source_level_name"] == "tenant"
    assert resolved["content"] == VALID_LAYER0_OVERRIDE


# ------------------------------------------------------------------ 3


def test_project_level_overrides_workspace_level():
    ws_content = "# workspace variant of tpl-domain\n"
    project_content = "# project-local variant of tpl-domain\n"
    tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        template_id="tpl-domain",
        override_content=ws_content,
    )
    tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id=PROJECT_LOCAL,
        template_id="tpl-domain",
        override_content=project_content,
    )

    full = tmpl_override.resolve_template(
        "tpl-domain",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id=PROJECT_LOCAL,
    )
    assert full["source_level"] == 3
    assert full["source_level_name"] == "project"
    assert full["content"] == project_content

    no_project = tmpl_override.resolve_template(
        "tpl-domain",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
    )
    assert no_project["source_level"] == 2
    assert no_project["content"] == ws_content

    outside = tmpl_override.resolve_template(
        "tpl-domain",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id="proj-other",
    )
    assert outside["source_level"] == 2

    latest_wins = {
        o["level"]: o for o in tmpl_override.list_overrides("tpl-domain")
    }
    assert latest_wins[2]["content"] == ws_content
    assert latest_wins[3]["project_id"] == PROJECT_LOCAL


def test_extend_override_appends_and_keeps_floor_patterns():
    record = tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id=PROJECT_LOCAL,
        template_id="tpl-layer3-deploy",
        override_content=(
            "def blue_green_update(plan_id: str) -> dict:\n"
            "    # zero-downtime update variant (konzept 12.4 layer 2)\n"
            "    ...\n"
        ),
        mode=tmpl_override.MODE_EXTEND,
    )
    assert record.level == tmpl_override.LEVEL_PROJECT
    assert record.mode == tmpl_override.MODE_EXTEND

    resolved = tmpl_override.resolve_template(
        "tpl-layer3-deploy",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id=PROJECT_LOCAL,
    )
    assert resolved["source_level"] == 3
    assert resolved["mode"] == tmpl_override.MODE_EXTEND
    base = template_registry.get_template("tpl-layer3-deploy")
    # Base content (incl. the require_human_approval_token decorator) is
    # preserved and the override appended below the banner.
    assert "require_human_approval_token" in resolved["content"]
    assert "blue_green_update" in resolved["content"]
    assert resolved["content"].startswith(base.content.strip())
    assert "compliance floor preserved" in resolved["content"]

    # An extend override that would strip floor patterns is still
    # rejected: the linter checks the merged content, but extend keeps
    # the base, so a valid merged lint is expected here.
    assert policy_linter.is_valid_override(
        "tpl-layer3-deploy", resolved["content"]
    )


# ------------------------------------------------------------------ 4


def test_policy_linter_rejects_floor_disabling_override():
    result = policy_linter.lint_override(
        "tpl-layer0-compliance", BROKEN_LAYER0_OVERRIDE
    )
    assert result["valid"] is False
    assert result["violations"]
    joined = " | ".join(result["violations"])
    assert "enforce_dsgvo" in joined
    assert "scrub_pii" in joined
    assert "compliance floor violation" in joined

    with pytest.raises(ComplianceFloorViolation) as excinfo:
        tmpl_override.register_override(
            tenant_id=TENANT_AHD,
            template_id="tpl-layer0-compliance",
            override_content=BROKEN_LAYER0_OVERRIDE,
        )
    assert excinfo.value.violations
    # Rejected override never entered the registry.
    assert tmpl_override.override_count() == 0
    assert template_registry.get_template("tpl-layer0-compliance").version == "1.3.0"


def test_policy_linter_accepts_floor_conformant_override():
    result = policy_linter.lint_override(
        "tpl-layer0-compliance", VALID_LAYER0_OVERRIDE
    )
    assert result["valid"] is True, result["violations"]
    assert result["violations"] == []

    record = tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        template_id="tpl-layer0-compliance",
        override_content=VALID_LAYER0_OVERRIDE,
    )
    assert record.level == tmpl_override.LEVEL_TENANT
    assert tmpl_override.override_count() == 1


def test_policy_linter_rejects_yaml_override_without_approval_gate():
    result = policy_linter.lint_override(
        "tpl-layer2-deploy", BROKEN_ODDS_OVERRIDE
    )
    assert result["valid"] is False
    joined = " | ".join(result["violations"])
    assert "approval_gate" in joined

    with pytest.raises(ComplianceFloorViolation):
        tmpl_override.register_override(
            tenant_id=TENANT_AHD,
            workspace_id=WORKSPACE_SAAS,
            template_id="tpl-layer2-deploy",
            override_content=BROKEN_ODDS_OVERRIDE,
        )


def test_policy_linter_rejects_non_python_override_for_python_template():
    garbage = "this is not python code, def missing ("
    result = policy_linter.lint_override("tpl-layer0-compliance", garbage)
    assert result["valid"] is False
    assert any("not valid Python" in v for v in result["violations"])


def test_domain_template_override_is_free_of_floor_checks():
    """Non-floor templates may be replaced freely (start-point principle)."""
    result = policy_linter.lint_override(
        "tpl-domain", "class AnythingGoes(BaseModel):\n    data: int\n"
    )
    assert result["valid"] is True
    assert result["checked_patterns"] == []

    tmpl_override.register_override(
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id=PROJECT_LOCAL,
        template_id="tpl-domain",
        override_content="class MongoModel(BaseModel):\n    data: int\n",
    )
    resolved = tmpl_override.resolve_template(
        "tpl-domain",
        tenant_id=TENANT_AHD,
        workspace_id=WORKSPACE_SAAS,
        project_id=PROJECT_LOCAL,
    )
    assert "MongoModel" in resolved["content"]


def test_empty_override_is_invalid_for_floor_templates():
    result = policy_linter.lint_override("tpl-layer0-compliance", "   \n")
    assert result["valid"] is False
    assert tmpl_override.override_count() == 0


# ------------------------------------------------------------------ 5


def test_version_drift_detected_after_version_change():
    template_id = "tpl-layer0-compliance"

    no_drift = template_registry.detect_version_drift(template_id, "1.3.0")
    assert no_drift["drifted"] is False
    assert no_drift["direction"] == "none"

    hardened = template_registry.register_template(
        id=template_id,
        version="1.4.0",
        category=template_registry.CATEGORY_LIFECYCLE,
        description="Layer 0 compliance DNA (hardened ISO-27001 logging).",
        content=VALID_LAYER0_OVERRIDE,
        compliance_floor=True,
    )
    assert hardened.version == "1.4.0"
    assert (
        template_registry.get_template(template_id).version == "1.4.0"
    )

    drift = template_registry.detect_version_drift(template_id, "1.3.0")
    assert drift["drifted"] is True
    assert drift["direction"] == "upgrade"
    assert drift["current_version"] == "1.4.0"

    synced = template_registry.detect_version_drift(template_id, "1.4.0")
    assert synced["drifted"] is False

    assert template_registry.version_history(template_id) == ["1.3.0", "1.4.0"]

    # Resolution reports the new version so dependent artifacts can be
    # flagged out-of-sync (konzept 12.3.3).
    resolved = tmpl_override.resolve_template(template_id, tenant_id=TENANT_AHD)
    assert resolved["template_version"] == "1.4.0"

    # SemVer is compared numerically, not lexically.
    assert parse_version("1.10.0") > parse_version("1.9.0")
    downgrade = template_registry.detect_version_drift(template_id, "2.0.0")
    assert downgrade["drifted"] is True
    assert downgrade["direction"] == "downgrade"


# --------------------------------------------------- input validation


def test_registry_input_validation():
    with pytest.raises(ValueError):
        template_registry.register_template(
            id="tpl-bad", version="1.0", category="core",
            description="x", content="x",
        )
    with pytest.raises(ValueError):
        template_registry.register_template(
            id="tpl-bad", version="1.0.0", category="other",
            description="x", content="x",
        )
    with pytest.raises(ValueError):
        template_registry.register_template(
            id="tpl-bad", version="1.0.0", category="core",
            description="x", content="   ",
        )
    with pytest.raises(ValueError):
        template_registry.list_templates(category="nonsense")


def test_override_input_validation_and_unknown_templates():
    with pytest.raises(ValueError):
        # No scope given: level 0 defaults are immutable.
        tmpl_override.register_override(template_id="tpl-domain",
                                        override_content="x = 1\n")
    with pytest.raises(KeyError):
        tmpl_override.register_override(
            tenant_id="t", template_id="tpl-missing", override_content="x"
        )
    with pytest.raises(KeyError):
        tmpl_override.resolve_template("tpl-missing")
    with pytest.raises(KeyError):
        policy_linter.lint_override("tpl-missing", "x = 1\n")
    assert template_registry.get_template("tpl-missing") is None
    with pytest.raises(ValueError):
        tmpl_override.register_override(
            tenant_id="t", template_id="tpl-domain",
            override_content="x = 1\n", mode="mutate",
        )
