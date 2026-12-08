# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""ODDS - Orchestrator-Neutral Declarative Deployment Spec.

Pydantic v2 models for the canonical, platform-independent deployment spec
from konzept v009 13_agent_native_software.md s12.2.3 (Layer 2 -
Agent-Deployable) and the DeploymentInstance bridge contract from
konzept v009 08_kanban_deployment.md s7.3.

ODDS is deliberately ORCHESTRATOR-NEUTRAL: no Kubernetes / Docker-Compose /
cloud-provider fields exist at this layer. Level-0 adapters (odds_bridge)
compile the spec into the concrete target system (here: the EAM
DeploymentInstance node contract of migration 0013).

Non-optional guardrails are enforced in odds_validator (see there):
- lifecycle_gates.human_approval_required must be explicitly True
  (s12.2.3: an agent can never execute a deployment directly),
- networking.default_egress_policy must be 'DENY_ALL'
  (ISO 27001 network segmentation default),
- compliance_assertions.required_jurisdiction may only contain
  EU/EEA regions (DSGVO geo-fencing).

The deterministic spec hash (odds_spec_hash) is the idempotency key of the
deployment trigger: f(x) = f(f(x)) - submitting the same spec ten times
resolves to the same plan (s12.2.3, Strikte Idempotenz).
"""
from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

ODDS_SCHEMA_VERSION = "julyve.odds/v1"

DEFAULT_AGENT_API_PATH_PREFIX = "/_agent"
DEFAULT_SCALING_METRIC = "cpu_utilization_75_pct"
DEFAULT_EGRESS_POLICY = "DENY_ALL"


class OddsSpecError(ValueError):
    """ODDS doc violates the pydantic schema (errors: list of flat strings)."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("ODDS schema violations: " + "; ".join(self.errors))


def flatten_validation_errors(exc: ValidationError) -> list[str]:
    """pydantic ValidationError -> flat 'loc: msg' strings (stable order)."""
    out: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ())) or "(root)"
        msg = str(err.get("msg", "invalid value"))
        out.append(f"{loc}: {msg}")
    return out


def _strict() -> dict:
    """ Strict canonical format: unknown keys are author typos, not data to
    ignore silently (e.g. 'human_aproval_required' must fail, not drop). """
    return {"extra": "forbid"}


class ExecutionModel(str, Enum):
    """Konzept s12.2.3 compute execution models (only these three)."""

    STATELESS_SERVICE = "stateless_service"
    BATCH_JOB = "batch_job"
    EVENT_WORKER = "event_worker"


class ComputeInstances(BaseModel):
    """min/max replica count plus the autoscaling metric."""

    model_config = ConfigDict(**_strict())

    min: int = Field(default=1, ge=0)
    max: int = Field(default=1, ge=1)
    scaling_metric: str = Field(default=DEFAULT_SCALING_METRIC, min_length=1)

    @model_validator(mode="after")
    def _max_ge_min(self) -> "ComputeInstances":
        if self.max < self.min:
            raise ValueError("compute.instances.max: must be >= compute.instances.min")
        return self


class ResourcesPerInstance(BaseModel):
    """Per-instance resource footprint (no orchestrator-specific units)."""

    model_config = ConfigDict(**_strict())

    cpu_cores: float = Field(default=1.0, gt=0)
    memory_mb: int = Field(default=2048, gt=0)
    ephemeral_storage_mb: int = Field(default=512, ge=0)


class ComputeSpec(BaseModel):
    """execution_model + instances + resources_per_instance."""

    model_config = ConfigDict(**_strict())

    execution_model: ExecutionModel
    instances: ComputeInstances = Field(default_factory=ComputeInstances)
    resources_per_instance: ResourcesPerInstance = Field(
        default_factory=ResourcesPerInstance
    )


class IngressSpec(BaseModel):
    """How the service exposes its (agent) API."""

    model_config = ConfigDict(**_strict())

    expose_internal: bool = True
    expose_public: bool = False
    protocol: str = "HTTPS_TLS13_STRICT"
    port: int = Field(default=8443, ge=1, le=65535)
    agent_api_path_prefix: str = Field(
        default=DEFAULT_AGENT_API_PATH_PREFIX,
        pattern=r"^/",
    )


class EgressRule(BaseModel):
    """One allow-listed egress target (URN reference + port + protocol)."""

    model_config = ConfigDict(**_strict())

    target: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    protocol: str = Field(min_length=1)


class NetworkingSpec(BaseModel):
    """ingress + egress_allowlist + default_egress_policy.

    default_egress_policy is a HARD guardrail: it must be 'DENY_ALL'
    (ISO 27001 network segmentation default, konzept s12.2.3). A value
    other than DENY_ALL passes the schema but is rejected by odds_validator.
    """

    model_config = ConfigDict(**_strict())

    ingress: IngressSpec = Field(default_factory=IngressSpec)
    egress_allowlist: list[EgressRule] = Field(default_factory=list)
    default_egress_policy: str = Field(default=DEFAULT_EGRESS_POLICY, min_length=1)


class ComplianceAssertions(BaseModel):
    """Compliance assertions the target runtime must satisfy.

    Defaults fail closed (maximum-compliance): KMS encryption required,
    FULL_AUDIT logging, CONFIDENTIAL_TIER_1 zone - a spec author who omits
    an assertion gets the stricter value, never the laxer one.
    """

    model_config = ConfigDict(**_strict())

    required_jurisdiction: list[str] = Field(default_factory=list)
    encryption_at_rest_kms_required: bool = True
    soc2_logging_level: str = Field(default="FULL_AUDIT", min_length=1)
    iso27001_network_zone: str = Field(default="CONFIDENTIAL_TIER_1", min_length=1)


class PostDeployHealthGate(BaseModel):
    """Konzept s12.2.3 Auto-Rollback & Post-Deploy Health Gate."""

    model_config = ConfigDict(**_strict())

    endpoint: str = Field(default="GET /_agent/state", min_length=1)
    expected_status: str = Field(default="HEALTHY", min_length=1)
    verify_compliance_flags: bool = True
    timeout_seconds: int = Field(default=30, ge=1, le=3600)
    on_failure: str = Field(default="IMMEDIATE_AUTO_ROLLBACK", min_length=1)


class LifecycleGates(BaseModel):
    """human_approval_required is the non-optional Human-Approval Gate.

    The field is REQUIRED: konzept 08 s7.3 / 13 s12.2.3 make the
    Human-in-the-Loop Gate an unchangeable barrier. Omitting the key
    already fails the schema; an explicit False fails the guardrail
    check in odds_validator.
    """

    model_config = ConfigDict(**_strict())

    human_approval_required: bool
    approver_pillar_role: str = Field(default="TECHNICAL_OWNER", min_length=1)
    post_deploy_health_gate: PostDeployHealthGate = Field(
        default_factory=PostDeployHealthGate
    )


class OddsSpec(BaseModel):
    """Root model of the orchestrator-neutral deployment spec."""

    model_config = ConfigDict(**_strict())

    schema_version: str = Field(default=ODDS_SCHEMA_VERSION, min_length=1)
    artifact_ref: str = Field(
        min_length=5,
        pattern=r"^urn:",
        description="URN reference to the EAM artifact, "
        "e.g. urn:julyve:eam:artifact:patient-intake-service:v1.4.2",
    )
    compute: ComputeSpec
    networking: NetworkingSpec
    compliance_assertions: ComplianceAssertions
    lifecycle_gates: LifecycleGates


def parse_odds(spec: OddsSpec | dict | Any) -> OddsSpec:
    """Coerce a raw ODDS doc (dict) into OddsSpec; OddsSpec passes through.

    Raises OddsSpecError with flat 'loc: msg' strings on schema violations.
    """
    if isinstance(spec, OddsSpec):
        return spec
    if not isinstance(spec, dict):
        raise OddsSpecError([
            f"(root): ODDS spec must be a dict or OddsSpec, "
            f"got {type(spec).__name__}"
        ])
    try:
        return OddsSpec.model_validate(spec)
    except ValidationError as exc:
        raise OddsSpecError(flatten_validation_errors(exc)) from exc


def odds_spec_hash(spec: OddsSpec) -> str:
    """Deterministic sha256 over the canonical JSON of the spec.

    Idempotency key of the deployment trigger (s12.2.3 Strikte Idempotenz):
    same spec -> same hash -> same plan, f(x) = f(f(x)).
    """
    payload = json.dumps(
        spec.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
