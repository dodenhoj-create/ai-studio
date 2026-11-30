# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests for the ODDS spec (Orchestrator-Neutral Declarative Deployment Spec).

Covers (Kanban task t_fc61ab81, konzept v009 13_agent_native_software.md
s12.2.3 + 08_kanban_deployment.md s7.3):

- odds_validator: valid konzept example spec passes,
  Human-Approval-Gate / DENY_ALL / EU-jurisdiction guardrails reject
- odds_schema: canonical strict parsing (missing fields, unknown keys)
- odds_bridge: ODDS -> DeploymentInstance (properties/custom_fields +
  the 5 canonical edges, orchestrator-neutral, no K8s fields)
"""
from __future__ import annotations

import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend import odds_bridge, odds_schema, odds_validator  # noqa: E402

# Konzept 13 s12.2.3 YAML example, verbatim as dict.
KONZEPT_SPEC = {
    "schema_version": "julyve.odds/v1",
    "artifact_ref": "urn:julyve:eam:artifact:patient-intake-service:v1.4.2",
    "compute": {
        "execution_model": "stateless_service",
        "instances": {
            "min": 2,
            "max": 10,
            "scaling_metric": "cpu_utilization_75_pct",
        },
        "resources_per_instance": {
            "cpu_cores": 1.0,
            "memory_mb": 2048,
            "ephemeral_storage_mb": 512,
        },
    },
    "networking": {
        "ingress": {
            "expose_internal": True,
            "expose_public": False,
            "protocol": "HTTPS_TLS13_STRICT",
            "port": 8443,
            "agent_api_path_prefix": "/_agent",
        },
        "egress_allowlist": [
            {"target": "urn:julyve:eam:resource:postgres-medical-prod",
             "port": 5432, "protocol": "TCP_TLS"},
            {"target": "urn:julyve:eam:resource:central-audit-sink",
             "port": 443, "protocol": "HTTPS"},
        ],
        "default_egress_policy": "DENY_ALL",
    },
    "compliance_assertions": {
        "required_jurisdiction": ["EU-CENTRAL-1", "DE-FRA"],
        "encryption_at_rest_kms_required": True,
        "soc2_logging_level": "FULL_AUDIT",
        "iso27001_network_zone": "CONFIDENTIAL_TIER_1",
    },
    "lifecycle_gates": {
        "human_approval_required": True,
        "approver_pillar_role": "TECHNICAL_OWNER",
        "post_deploy_health_gate": {
            "endpoint": "GET /_agent/state",
            "expected_status": "HEALTHY",
            "verify_compliance_flags": True,
            "timeout_seconds": 30,
            "on_failure": "IMMEDIATE_AUTO_ROLLBACK",
        },
    },
}

LINK_IDS = {
    "application_id": "11111111-1111-4111-8111-111111111111",
    "run_environment_id": "22222222-2222-4222-8222-222222222222",
    "code_id": "33333333-3333-4333-8333-333333333333",
    "it_component_id": "44444444-4444-4444-8444-444444444444",
}


# ------------------------------------------------------- validator positive

def test_valid_konzept_spec_validates_ok():
    spec = odds_schema.parse_odds(KONZEPT_SPEC)
    assert spec.schema_version == "julyve.odds/v1"
    assert spec.compute.execution_model == odds_schema.ExecutionModel.STATELESS_SERVICE
    res = odds_validator.validate_odds(KONZEPT_SPEC)
    assert res == {"valid": True, "violations": []}


def test_validate_is_idempotent_and_deterministic():
    """Same spec ten times -> same hash and same verdict (konzept s12.2.3)."""
    res1 = odds_validator.validate_odds(KONZEPT_SPEC)
    spec = odds_schema.parse_odds(KONZEPT_SPEC)
    h1 = odds_schema.odds_spec_hash(spec)
    for _ in range(10):
        assert odds_validator.validate_odds(spec) == res1
        assert odds_schema.odds_spec_hash(odds_schema.parse_odds(KONZEPT_SPEC)) == h1
    assert len(h1) == 64 and int(h1, 16) >= 0


def test_guardrails_directly_on_parsed_spec():
    res = odds_validator.validate_odds(odds_schema.parse_odds(KONZEPT_SPEC))
    assert res["valid"] is True


# ------------------------------------------------------- required guardrails

def test_missing_human_approval_gate_rejected():
    """The gate is non-optional: omit the key entirely -> schema rejection."""
    broken = copy.deepcopy(KONZEPT_SPEC)
    del broken["lifecycle_gates"]["human_approval_required"]
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False
    assert any("human_approval_required" in v for v in res["violations"])


def test_false_human_approval_rejected():
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["lifecycle_gates"]["human_approval_required"] = False
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False
    assert any("must be True" in v for v in res["violations"])


def test_allow_all_egress_rejected():
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["networking"]["default_egress_policy"] = "ALLOW_ALL"
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False
    assert any("DENY_ALL" in v for v in res["violations"])


def test_lowercase_deny_all_rejected():
    """Policy comparison is strict canonical casing."""
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["networking"]["default_egress_policy"] = "deny_all"
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False


def test_non_eu_jurisdiction_rejected():
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["compliance_assertions"]["required_jurisdiction"] = [
        "EU-CENTRAL-1", "US-EAST-1", "CH-ZRH"]
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False
    assert sum("not a valid EU/EEA region" in v for v in res["violations"]) == 2
    assert any("US-EAST-1" in v for v in res["violations"])


def test_eu_region_allowlist():
    ok = ["EU-CENTRAL-1", "EU-WEST-2", "DE-FRA", "FR-PAR", "EL-ATH", "NL-AMS", "DE"]
    bad = ["US-EAST-1", "UK-LON", "AP-SOUTHEAST-2", "EASTUS", "EUROPE", ""]
    for region in ok:
        assert odds_validator.is_valid_eu_region(region), region
    for region in bad:
        assert not odds_validator.is_valid_eu_region(region), region


# ------------------------------------------------------- schema strictness

def test_schema_violations_reported_as_violations():
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["compute"]["execution_model"] = "kubernetes_deployment"
    broken["artifact_ref"] = "not-an-urn"
    broken["totally_unknown_section"] = {}
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False
    joined = "; ".join(res["violations"])
    assert "compute.execution_model" in joined
    assert "artifact_ref" in joined
    assert "totally_unknown_section" in joined


def test_compute_instances_max_below_min_rejected():
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["compute"]["instances"] = {"min": 10, "max": 2,
                                      "scaling_metric": "cpu_utilization_75_pct"}
    res = odds_validator.validate_odds(broken)
    assert res["valid"] is False
    assert any("instances.max" in v for v in res["violations"])


# ------------------------------------------------------- bridge

def test_bridge_creates_correct_node_fields():
    digest = "sha256:" + "0" * 64
    sbom_uri = "urn:julyve:sbom:patient-intake-service:v1.4.2"
    out = odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001",
        environment_stage="DEV", image_digest=digest, sbom_uri=sbom_uri,
        **LINK_IDS)
    node = out["node"]

    # Level-0 node shape (migration 0013 chk_layer_type_consistency).
    assert node["node_type"] == "DeploymentInstance"
    assert node["layer"] == "LAYER_0_INFRA"
    assert node["workspace_id"] == "aaaaaaaa-0000-0000-0000-000000000001"
    assert node["status"] == "ACTIVE"
    assert node["hierarchy_path"] is None
    assert node["name"] == "patient-intake-service (DEV)"

    props = node["properties"]
    version_tag = props["version_tag"]
    environment_stage = props["environment_stage"]
    operational_status = props["operational_status"]
    drift_status = props["drift_status"]
    image_digest = props["image_digest"]
    sbom_uri = props["sbom_uri"]

    # version_tag resolved from the artifact URN
    assert version_tag == "v1.4.2"
    # environment_stage / operational_status / drift_status defaults
    assert environment_stage == "DEV"
    assert operational_status == "STARTING"
    assert drift_status == "IN_SYNC"
    # image_digest / sbom_uri pass-through (never invented)
    assert image_digest == digest
    assert sbom_uri == "urn:julyve:sbom:patient-intake-service:v1.4.2"
    # ODDS-provenance keys
    assert props["odds_artifact_ref"] == KONZEPT_SPEC["artifact_ref"]
    assert len(props["odds_spec_hash"]) == 64
    assert int(props["odds_spec_hash"], 16) >= 0


def test_bridge_custom_fields_is_implicit_false_by_default():
    """ODDS-driven instances are explicit (is_implicit False)."""
    out = odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001")
    assert out["node"]["properties"]["is_implicit"] is False


def test_bridge_creates_five_canonical_edges():
    out = odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001",
        environment_stage="PROD", promoted_from_id="55555555-5555-4555-8555-555555555555",
        **LINK_IDS)
    edges = out["edges"]
    by_type = {e["edge_type"]: e for e in edges}

    # All 5 canonical edge types, konzept 08 s7.3
    assert set(by_type) == {
        "relApplicationToDeployment",
        "relRunEnvToDeployment",
        "relCodeToDeployment",
        "relDeploymentToITComponent",
        "relDeploymentPromotedFrom",
    }
    dep = odds_bridge.NEW_NODE_ID
    # Directions per konzept 08 s7.3
    assert by_type["relApplicationToDeployment"]["source_id"] == LINK_IDS["application_id"]
    assert by_type["relApplicationToDeployment"]["target_id"] == dep
    assert by_type["relRunEnvToDeployment"]["source_id"] == LINK_IDS["run_environment_id"]
    assert by_type["relRunEnvToDeployment"]["target_id"] == dep
    assert by_type["relCodeToDeployment"]["source_id"] == LINK_IDS["code_id"]
    assert by_type["relCodeToDeployment"]["target_id"] == dep
    assert by_type["relDeploymentToITComponent"]["source_id"] == dep
    assert by_type["relDeploymentToITComponent"]["target_id"] == LINK_IDS["it_component_id"]
    # target stage instance -> source stage instance
    assert by_type["relDeploymentPromotedFrom"]["source_id"] == dep
    assert by_type["relDeploymentPromotedFrom"]["target_id"].startswith("55555555")
    # No orchestrator-specific fields leak into edge payloads
    for e in edges:
        assert set(e) <= {"workspace_id", "source_id", "target_id", "edge_type"}
        assert e["workspace_id"] == "aaaaaaaa-0000-0000-0000-000000000001"


def test_bridge_edgeless_when_no_counterparts():
    out = odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001")
    assert out["edges"] == []


def test_bridge_rejects_guardrail_violations():
    broken = copy.deepcopy(KONZEPT_SPEC)
    broken["networking"]["default_egress_policy"] = "ALLOW_ALL"
    try:
        odds_bridge.odds_to_deployment_instance(
            broken, workspace_id="aaaaaaaa-0000-0000-0000-000000000001")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "DENY_ALL" in str(exc)


def test_bridge_rejects_schema_violations():
    broken = copy.copy(KONZEPT_SPEC)
    broken["lifecycle_gates"] = {"human_approval_required": True}
    broken["compute"] = {"execution_model": "nomad_job"}  # unknown section content
    try:
        odds_bridge.odds_to_deployment_instance(
            broken, workspace_id="aaaaaaaa-0000-0000-0000-000000000001")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "ODDS schema violations" in str(exc)


def test_bridge_parameter_overrides():
    out = odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001",
        version_tag="v9.9.9", operational_status="RUNNING",
        drift_status="VERSION_DRIFT", name="custom-name",
        hierarchy_path="Kundenportal.DeploymentInstance.foo")
    props = out["node"]["properties"]
    assert props["version_tag"] == "v9.9.9"
    assert props["operational_status"] == "RUNNING"
    assert props["drift_status"] == "VERSION_DRIFT"
    assert out["node"]["name"] == "custom-name"
    assert out["node"]["hierarchy_path"] == "Kundenportal.DeploymentInstance.foo"


def test_bridge_rejects_invalid_stage_parameter():
    try:
        odds_bridge.odds_to_deployment_instance(
            KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001",
            environment_stage="QA")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "environment_stage" in str(exc)


def test_bridge_spec_hash_deterministic_and_matches_schema_helper():
    out1 = odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001")
    out2 = odds_bridge.odds_to_deployment_instance(
        copy.deepcopy(KONZEPT_SPEC), workspace_id="bbbbbbbb-0000-0000-0000-000000000002")
    assert out1["spec_hash"] == out2["spec_hash"]
    assert out1["spec_hash"] == odds_schema.odds_spec_hash(
        odds_schema.parse_odds(KONZEPT_SPEC))


def test_bridge_no_orchestrator_specific_fields():
    """ODDS is orchestrator-neutral: no K8s/ECS/Nomad fields anywhere."""
    blob = repr(odds_bridge.odds_to_deployment_instance(
        KONZEPT_SPEC, workspace_id="aaaaaaaa-0000-0000-0000-000000000001", **LINK_IDS))
    for forbidden in ("kubernetes", "Kubernetes", "k8s", "deployment.yaml",
                      "kubectl", "helm", "nomad_job",
                      "ecs_taskdefinition", "imagePullPolicy"):
        assert forbidden not in blob, forbidden
