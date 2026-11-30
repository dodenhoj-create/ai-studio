# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""ODDS bridge - translate an ODDS spec into a DeploymentInstance.

Konzept v009 08_kanban_deployment.md s7.3: a DeploymentInstance
(24th Level-0 node type, layer='LAYER_0_INFRA', lifecycle class A) takes
the Orchestrator-Neutral Declarative Deployment Spec (ODDS, konzept
13_agent_native_software.md s12.2.3) and tracks the runtime state.

This module is the pure, DB-free translation step between the two:

    odds_to_deployment_instance(spec, workspace_id=..., ...) ->
        {"node": <payload for POST /api/eam/nodes (routers.eam.NodeCreate)>,
         "edges": <payloads for POST /api/eam/edges (routers.eam.EdgeCreate)>,
         "artifact_ref": ..., "spec_hash": ...}

Notes on the konzept vs. this implementation:
- Konzept s7.3 names the mandatory per-instance fields
  'architecture_nodes.custom_fields'. The live EAM schema has no
  custom_fields column - fact-sheet custom fields live in the
  `properties` JSONB column (migration 0013,
  chk_deployment_instance_props validates exactly these keys there,
  and routers/eam_kanban.py queries properties->>'environment_stage').
  The bridge therefore writes them into `properties`.
- The deployment node does not exist before it is POSTed to
  /api/eam/nodes, so edge payloads reference the deployment side via
  the NEW_NODE_ID placeholder ('@new'); replace it with the real node
  id returned by the API before creating the edges.
- image_digest / sbom_uri are mandatory per konzept s7.3 for a real
  deployment (the build pipeline supplies the values); the bridge
  accepts them as parameters and writes None until then, rather than
  inventing placeholder digests.

The spec is validated BEFORE translation - an ODDS spec that violates a
guardrail (non-DENY_ALL egress, human_approval_required != True,
non-EU jurisdiction, schema errors) is rejected with ValueError and
never reaches the EAM graph.
"""
from __future__ import annotations

from typing import Any

from . import odds_schema, odds_validator

# Placeholder for the id of the DeploymentInstance that is about to be
# created (POST /api/eam/nodes first, then substitute into edge payloads).
NEW_NODE_ID = "@new"

DEPLOYMENT_NODE_TYPE = "DeploymentInstance"

# Layer 0 (LAYER_0_INFRA), migration 0013 chk_layer_type_consistency.
DEPLOYMENT_LAYER = "LAYER_0_INFRA"

# Konzept s7.3 mandatory per-instance fields ('custom_fields' in the konzept,
# `properties` in the live schema) plus the ODDS traceability pair.
ODDS_CUSTOM_FIELDS = (
    "version_tag",
    "environment_stage",
    "operational_status",
    "drift_status",
    "is_implicit",
    "image_digest",
    "sbom_uri",
)

# The 5 canonical edges (konzept s7.3) - already whitelisted in
# routers/eam.py edge-type validation.
EDGE_APPLICATION_TO_DEPLOYMENT = "relApplicationToDeployment"   # Application [L1] -> DeploymentInstance [L0]
EDGE_RUNENV_TO_DEPLOYMENT = "relRunEnvToDeployment"             # RunEnvironment [L0] -> DeploymentInstance [L0]
EDGE_CODE_TO_DEPLOYMENT = "relCodeToDeployment"                 # code [L2] -> DeploymentInstance [L0]
EDGE_DEPLOYMENT_TO_ITCOMPONENT = "relDeploymentToITComponent"   # DeploymentInstance [L0] -> ITComponent [L1]
EDGE_DEPLOYMENT_PROMOTED_FROM = "relDeploymentPromotedFrom"     # DeploymentInstance [target stage] -> DeploymentInstance [source stage]

ENVIRONMENT_STAGES = ("DEV", "TEST", "STAGING", "PROD", "DR")
OPERATIONAL_STATUSES = (
    "RUNNING", "STARTING", "STOPPED", "DEGRADED", "CRASH_LOOP",
    "UNKNOWN", "ROLLED_BACK", "FAILED",
)
DRIFT_STATUSES = ("IN_SYNC", "VERSION_DRIFT", "CONFIG_DRIFT", "MISSING_IN_RUNTIME", "UNTRACKED")

UNTRACKED_VERSION_TAG = "untracked"


def artifact_name_version(artifact_ref: str) -> tuple[str, str | None]:
    """Split a julyve URN into (artifact_name, version).

    urn:julyve:eam:artifact:patient-intake-service:v1.4.2 ->
        ('patient-intake-service', 'v1.4.2')
    Falls back to the last non-empty segment for shorter URNs.
    """
    parts = [p for p in str(artifact_ref).split(":") if p]
    # julyve URN: urn:julyve:eam:<kind>:<name>[:<version>]
    if len(parts) >= 5:
        version = parts[5] if len(parts) >= 6 else None
        return parts[4], version
    if parts:
        return parts[-1], None
    return "odds-artifact", None


def _check_enum(value: str, allowed: tuple[str, ...], label: str) -> str:
    value = str(value).strip().upper()
    if value not in allowed:
        raise ValueError(
            f"odds_bridge: {label} '{value}' not in {list(allowed)} "
            f"(migration 0013 chk_deployment_instance_props)"
        )
    return value


def canonical_deployment_edges(
    workspace_id: str,
    *,
    deployment_ref: str = NEW_NODE_ID,
    application_id: str | None = None,
    run_environment_id: str | None = None,
    code_id: str | None = None,
    it_component_id: str | None = None,
    promoted_from_id: str | None = None,
) -> list[dict]:
    """Build the 5 canonical DeploymentInstance edges (konzept s7.3).

    Edge payloads are EdgeCreate-shaped; only edges whose counterpart id
    was supplied are emitted. 'relDeploymentPromotedFrom' points FROM the
    new target-stage instance TO the source-stage instance it was
    promoted from. The deployment side carries `deployment_ref`
    (NEW_NODE_ID until the node is created).
    """
    edges: list[dict] = []
    dep = {"workspace_id": workspace_id}
    if application_id:
        edges.append({**dep, "source_id": application_id,
                      "target_id": deployment_ref,
                      "edge_type": EDGE_APPLICATION_TO_DEPLOYMENT})
    if run_environment_id:
        edges.append({**dep, "source_id": run_environment_id,
                      "target_id": deployment_ref,
                      "edge_type": EDGE_RUNENV_TO_DEPLOYMENT})
    if code_id:
        edges.append({**dep, "source_id": code_id,
                      "target_id": deployment_ref,
                      "edge_type": EDGE_CODE_TO_DEPLOYMENT})
    if it_component_id:
        edges.append({**dep, "source_id": deployment_ref,
                      "target_id": it_component_id,
                      "edge_type": EDGE_DEPLOYMENT_TO_ITCOMPONENT})
    if promoted_from_id:
        edges.append({**dep, "source_id": deployment_ref,
                      "target_id": promoted_from_id,
                      "edge_type": EDGE_DEPLOYMENT_PROMOTED_FROM})
    return edges


def odds_to_deployment_instance(
    spec: Any,
    *,
    workspace_id: str,
    application_id: str | None = None,
    run_environment_id: str | None = None,
    code_id: str | None = None,
    it_component_id: str | None = None,
    promoted_from_id: str | None = None,
    environment_stage: str = "DEV",
    operational_status: str = "STARTING",
    drift_status: str = "IN_SYNC",
    version_tag: str | None = None,
    image_digest: str | None = None,
    sbom_uri: str | None = None,
    name: str | None = None,
    status: str = "ACTIVE",
    hierarchy_path: str | None = None,
    description: str | None = None,
) -> dict:
    """Translate a validated ODDS spec into a DeploymentInstance payload.

    Raises ValueError if the spec fails the schema or any guardrail, or if
    the enum-ish parameters violate the migration-0013 constraints.
    Returns {"node": ..., "edges": [...], "artifact_ref": ..., "spec_hash": ...}.
    """
    if not workspace_id:
        raise ValueError("odds_bridge: workspace_id is required")

    parsed = odds_schema.parse_odds(spec)
    check = odds_validator.validate_odds(parsed)
    if not check["valid"]:
        raise ValueError(
            "odds_bridge: ODDS spec rejected - "
            + "; ".join(check["violations"])
        )

    stage = _check_enum(environment_stage, ENVIRONMENT_STAGES, "environment_stage")
    op_status = _check_enum(operational_status, OPERATIONAL_STATUSES, "operational_status")
    drift = _check_enum(drift_status, DRIFT_STATUSES, "drift_status")

    spec_hash = odds_schema.odds_spec_hash(parsed)
    artifact_ref = parsed.artifact_ref
    artifact_name, extracted_version = artifact_name_version(artifact_ref)

    # Konzept s7.3 'custom_fields' (stored in `properties`, see module doc).
    props: dict[str, Any] = {
        "version_tag": version_tag or extracted_version or UNTRACKED_VERSION_TAG,
        "environment_stage": stage,
        "operational_status": op_status,
        "drift_status": drift,
        # ODDS-driven instance -> explicitly managed, never 'implicit'.
        "is_implicit": False,
        "image_digest": image_digest,
        "sbom_uri": sbom_uri,
        "odds_artifact_ref": artifact_ref,
        "odds_spec_hash": spec_hash,
    }

    node = {
        "workspace_id": workspace_id,
        "node_type": DEPLOYMENT_NODE_TYPE,
        "layer": DEPLOYMENT_LAYER,
        "name": name or f"{artifact_name} ({stage})",
        "description": description or (
            f"ODDS DeploymentInstance for {artifact_ref} "
            f"(spec {spec_hash[:12]})"
        ),
        "status": status,
        "hierarchy_path": hierarchy_path,
        "properties": props,
    }

    edges = canonical_deployment_edges(
        workspace_id,
        application_id=application_id,
        run_environment_id=run_environment_id,
        code_id=code_id,
        it_component_id=it_component_id,
        promoted_from_id=promoted_from_id,
    )

    return {
        "node": node,
        "edges": edges,
        "artifact_ref": artifact_ref,
        "spec_hash": spec_hash,
    }
