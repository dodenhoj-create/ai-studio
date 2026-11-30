# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Deployment-layer generator: tpl-layer2-deploy -> src/deploy/* (v009).

konzept v009 13_agent_native_software.md s12.2.3 (Layer 2 -
Agent-Deployable) + 12.3.1 #3 (tpl-layer2-deploy template), Kanban task
t_bffcde88.

``generate_deploy(modul_node, design_node)`` renders the resolved
``tpl-layer2-deploy`` Jinja2 bundle (konzept 12.3.2 cascade) into five
modules of the generated software package:

- ``src/deploy/odds_emitter.py``  - ODDS manifest emitter: canonical
  julyve.odds/v1 deployment spec built from the Ebene 2 artifacts plus a
  deterministic, dependency-free YAML emission (f(x) = f(f(x))).
- ``src/deploy/idempotency.py``   - idempotency wrapper: the deployment
  trigger keys results by canonical sha256 of the spec; repeated
  submissions replay the first result without side effects.
- ``src/deploy/approval_gate.py`` - two-stage Human-Approval Gate:
  POST /_agent/deploy/prepare creates an immutable, hashed plan in
  PENDING_HUMAN_APPROVAL; POST /_agent/deploy/approve requires an
  HMAC-signed human approval token (konzept 12.4 autonomy matrix).
- ``src/deploy/rollback.py``      - auto-rollback + post-deploy health
  gate: atomic pre-change snapshot, health probe, and
  IMMEDIATE_AUTO_ROLLBACK on gate failure or compliance violation.
- ``src/deploy/adapters.py``      - orchestrator-neutral adapter
  interfaces (DeploymentAdapter ABC + registry); ODDS carries no
  Kubernetes/compose/provider fields - level 0 adapters compile it.

The generator itself uses the Task 2 modules before a single file is
returned: the ODDS spec derived from the Ebene 2 nodes is validated via
odds_schema + odds_validator (fail loud on any guardrail violation -
compliance floor) and translated to the EAM DeploymentInstance contract
via odds_bridge (konzept 08_kanban_deployment.md s7.3) when a
workspace_id is supplied.

Template resolution is override-aware (konzept 12.3.2) via AST literal
extraction (no exec) of the JINJA2_TEMPLATES bundle from the
template_override-resolved content, mirroring
generators/infrastructure_generator.py.

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import json

try:  # package import (pytest from repo root, runtime)
    from .. import odds_bridge, odds_schema, odds_validator
    from .. import template_override, template_registry
    from .infrastructure_generator import (
        _extract_jinja2_templates,
        _render_template,
        node_data,
        node_id,
        slugify,
    )
except ImportError:  # pragma: no cover - flat execution inside backend/
    import odds_bridge  # type: ignore
    import odds_schema  # type: ignore
    import odds_validator  # type: ignore
    import template_override  # type: ignore
    import template_registry  # type: ignore
    from infrastructure_generator import (  # type: ignore
        _extract_jinja2_templates,
        _render_template,
        node_data,
        node_id,
        slugify,
    )

TEMPLATE_ID = "tpl-layer2-deploy"
BUNDLE_KEY = "JINJA2_TEMPLATES"
GENERATED_PATHS = (
    "src/deploy/odds_emitter.py",
    "src/deploy/idempotency.py",
    "src/deploy/approval_gate.py",
    "src/deploy/rollback.py",
    "src/deploy/adapters.py",
)
ARTIFACT_URN_PREFIX = "urn:julyve:eam:artifact:"
ODDS_SCHEMA_VERSION = odds_schema.ODDS_SCHEMA_VERSION
DEFAULT_AGENT_PREFIX = "/_agent"
DEFAULT_HEALTH_ENDPOINT = "GET /_agent/state"
DEFAULT_HEALTH_STATUS = "HEALTHY"
DEFAULT_ON_FAILURE = "IMMEDIATE_AUTO_ROLLBACK"
DEFAULT_APPROVER_ROLE = "TECHNICAL_OWNER"
DEFAULT_ARTIFACT_VERSION = "v1.0.0"

# konzept s12.2.3 execution models (odds_schema.ExecutionModel values).
VALID_EXECUTION_MODELS = tuple(
    model.value for model in odds_schema.ExecutionModel
)

# Tolerant defaults: every guardrail-critical value fails closed toward
# the strict konzept baseline (DENY_ALL, approval gate, EU/EEA regions).
_DEFAULT_CONTEXT = {
    "execution_model": "stateless_service",
    "instances_min": 1,
    "instances_max": 2,
    "scaling_metric": odds_schema.DEFAULT_SCALING_METRIC,
    "cpu_cores": 1.0,
    "memory_mb": 2048,
    "ephemeral_storage_mb": 512,
    "expose_internal": True,
    "expose_public": False,
    "ingress_protocol": "HTTPS_TLS13_STRICT",
    "ingress_port": 8443,
    "egress_rules": (
        {"target": "urn:julyve:eam:resource:central-audit-sink",
         "port": 443, "protocol": "HTTPS"},
    ),
    "regions": ("EU-CENTRAL-1", "DE-FRA"),
    "approver_role": DEFAULT_APPROVER_ROLE,
    "health_endpoint": DEFAULT_HEALTH_ENDPOINT,
    "health_expected_status": DEFAULT_HEALTH_STATUS,
    "verify_compliance_flags": True,
    "health_timeout_seconds": 30,
    "soc2_logging_level": "FULL_AUDIT",
    "iso27001_network_zone": "CONFIDENTIAL_TIER_1",
    "idempotency_key_strategy": "request_hash_sha256",
    "idempotency_ttl_seconds": 86400,
    "artifact_version": DEFAULT_ARTIFACT_VERSION,
}

KANBAN_TASK = "t_bffcde88"


class DeployGenerationError(ValueError):
    """Generated deploy layer would violate a guardrail or be invalid."""


def bundle_template_paths(content: str) -> dict:
    """Public wrapper: extract the JINJA2_TEMPLATES bundle AST-style.

    Only plain constant ``{path: "jinja2 template"}`` dicts qualify;
    anything else returns {} (caller falls back to the core default
    bundle, mirroring infrastructure_generator).
    """
    return _extract_jinja2_templates(content or "")


# --------------------------------------------------------------------------
# Bundle resolution through the override cascade (konzept 12.3.2)
# --------------------------------------------------------------------------

def _resolve_bundle(template_id: str | None = None,
                    tenant_id=None, workspace_id=None,
                    project_id=None) -> dict:
    """Resolve a tpl-layer2-deploy bundle through the cascade (12.3.2).

    Returns {resolved, templates, bundle_source}. When the resolved
    (possibly overridden) content carries no extractable bundle, the
    level 0 core default bundle is used (overrides must not break
    generation); a partial override is merged onto the core default.
    """
    template_id = template_id or TEMPLATE_ID
    if template_registry.get_template(template_id) is None:
        template_registry.register_default_templates()
        if template_registry.get_template(template_id) is None:
            raise KeyError(f"unknown template: {template_id}")
    resolved = template_override.resolve_template(
        template_id, tenant_id=tenant_id, workspace_id=workspace_id,
        project_id=project_id,
    )
    core_default = template_registry.get_template(template_id)
    templates = bundle_template_paths(resolved["content"])
    if set(templates) == set(GENERATED_PATHS):
        bundle_source = ("core_default"
                         if resolved["source_level"]
                         == template_override.LEVEL_CORE_DEFAULT
                         else "override")
    else:
        default_templates = bundle_template_paths(core_default.content)
        missing = set(GENERATED_PATHS) - set(templates)
        if missing.difference(default_templates):
            raise DeployGenerationError(
                f"{TEMPLATE_ID} bundle misses file templates: "
                f"{sorted(missing.difference(default_templates))}"
            )
        for path, template in default_templates.items():
            templates.setdefault(path, template)
        bundle_source = "core_default_fallback"
    return {"resolved": resolved, "templates": templates,
            "bundle_source": bundle_source}


# --------------------------------------------------------------------------
# Ebene 2 node normalization (modul / design nodes)
# --------------------------------------------------------------------------

def _merge_sections(design_data: dict, modul_data: dict) -> dict:
    """Deployment-relevant sections: design data wins only until the
    (closer-to-implementation) modul data overwrites it."""
    section: dict = {}
    for source in (design_data, modul_data):
        for key in ("odds", "deploy", "deployment"):
            candidate = (source or {}).get(key)
            if isinstance(candidate, dict):
                section.update(candidate)
    return section


def _pick(section: dict, design_data: dict, modul_data: dict,
          *keys, default=None):
    """First non-empty value: odds section, then flat node data keys."""
    for source in (section, modul_data, design_data):
        for key in keys:
            value = (source or {}).get(key)
            if value not in (None, ""):
                return value
    return default


def _as_int(value, label: str, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError) as error:
        raise DeployGenerationError(
            f"{label} must be an integer, got {value!r}") from error


def _as_float(value, label: str, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError) as error:
        raise DeployGenerationError(
            f"{label} must be a number, got {value!r}") from error


def _normalise_execution_model(value, section: dict, design_data: dict,
                               modul_data: dict) -> str:
    raw = _pick(section, design_data, modul_data, "execution_model",
                default=None) or value
    model = str(raw).strip().lower()
    if model not in VALID_EXECUTION_MODELS:
        raise DeployGenerationError(
            f"execution_model {model!r} not in {list(VALID_EXECUTION_MODELS)} "
            "(konzept s12.2.3 compute execution models)"
        )
    return model


def _normalise_regions(section: dict, design_data: dict,
                       modul_data: dict) -> list:
    raw = _pick(section, design_data, modul_data,
                "required_jurisdiction", "regions", "jurisdictions",
                default=None)
    if not raw:
        return list(_DEFAULT_CONTEXT["regions"])
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    if not isinstance(raw, (list, tuple)):
        raise DeployGenerationError(
            f"required_jurisdiction must be a list of region codes, "
            f"got {raw!r}")
    regions = [str(region).strip().upper() for region in raw if str(region).strip()]
    if not regions:
        raise DeployGenerationError(
            "required_jurisdiction must not be empty (DSGVO geo-fencing)")
    return regions


def _normalise_egress(section: dict, design_data: dict,
                      modul_data: dict, module_name: str) -> list:
    raw = _pick(section, design_data, modul_data,
                "egress_allowlist", "egress", default=None)
    rules: list = []
    for entry in raw or []:
        if isinstance(entry, dict):
            target = str(entry.get("target") or "").strip()
            if not target:
                raise DeployGenerationError(
                    "egress_allowlist entry without target (ODDS schema)")
            rules.append({
                "target": target,
                "port": _as_int(entry.get("port"), "egress port", 443),
                "protocol": str(entry.get("protocol") or "HTTPS"),
            })
        else:
            rules.append({"target": str(entry), "port": 443,
                          "protocol": "HTTPS"})
    if not rules:
        # DENY_ALL defaults: audit sink + module datasource only
        # (konzept s12.2.3: explicit allow-list, everything else denied).
        rules = [
            {"target": "urn:julyve:eam:resource:central-audit-sink",
             "port": 443, "protocol": "HTTPS"},
            {"target": f"urn:julyve:eam:resource:postgres-{module_name}",
             "port": 5432, "protocol": "TCP_TLS"},
        ]
    return rules


def _normalise_health(section: dict, design_data: dict,
                      modul_data: dict) -> dict:
    raw = _pick(section, design_data, modul_data,
                "post_deploy_health_gate", "health_gate", default=None)
    cfg = dict(raw) if isinstance(raw, dict) else {}
    endpoint = str(cfg.get("endpoint") or _pick(
        section, design_data, modul_data, "health_endpoint",
        default=DEFAULT_HEALTH_ENDPOINT))
    expected = str(cfg.get("expected_status") or _pick(
        section, design_data, modul_data, "health_expected_status",
        default=DEFAULT_HEALTH_STATUS))
    flags = cfg.get("verify_compliance_flags")
    if flags is None:
        flags = _pick(section, design_data, modul_data,
                      "verify_compliance_flags", default=True)
    timeout = _as_int(
        cfg.get("timeout_seconds") or _pick(
            section, design_data, modul_data, "health_timeout_seconds",
            default=None),
        "post_deploy_health_gate.timeout_seconds",
        _DEFAULT_CONTEXT["health_timeout_seconds"],
    )
    return {
        "endpoint": endpoint,
        "expected_status": expected,
        "verify_compliance_flags": bool(flags),
        "timeout_seconds": timeout,
    }


def _display_title(node) -> str:
    """Display name of a node: title, then name, then data-level names."""
    if isinstance(node, dict):
        for key in ("title", "name"):
            if str(node.get(key) or "").strip():
                return str(node[key]).strip()
        data = node.get("data")
        if isinstance(data, dict):
            for key in ("title", "name"):
                if str(data.get(key) or "").strip():
                    return str(data[key]).strip()
        return ""
    for key in ("title", "name"):
        value = str(getattr(node, key, "") or "").strip()
        if value:
            return value
    return ""


def _build_deploy_context(modul_node, design_node,
                          template_version: str, bundle_source: str) -> dict:
    """Assemble the render context from the Ebene 2 artifacts."""
    design_data = node_data(design_node)
    modul_data = node_data(modul_node)
    section = _merge_sections(design_data, modul_data)

    module_name = str(
        modul_data.get("module_name") or design_data.get("module_name") or ""
    ).strip() or slugify(_display_title(modul_node), "generated_module")
    module_title = (_display_title(modul_node) or _display_title(design_node)
                    or module_name)

    instances = section.get("instances")
    if not isinstance(instances, dict):
        instances = {}
    resources = section.get("resources_per_instance")
    if not isinstance(resources, dict):
        resources = {}

    version_raw = str(_pick(section, design_data, modul_data,
                            "artifact_version", "version",
                            default=DEFAULT_ARTIFACT_VERSION)).strip() \
        or DEFAULT_ARTIFACT_VERSION
    if not version_raw.startswith(("v", "V")):
        version_raw = "v" + version_raw
    artifact_version = version_raw

    health = _normalise_health(section, design_data, modul_data)
    context = {
        "module_name": module_name,
        "module_title_json": json.dumps(module_title, ensure_ascii=True),
        "template_version": template_version,
        "bundle_source": bundle_source,
        "artifact_name": module_name,
        "artifact_version": artifact_version,
        "artifact_ref": f"{ARTIFACT_URN_PREFIX}{module_name}:{artifact_version}",
        "execution_model": _normalise_execution_model(
            _DEFAULT_CONTEXT["execution_model"], section, design_data,
            modul_data),
        "instances_min": _as_int(
            instances.get("min") or _pick(section, design_data, modul_data,
                                          "instances_min"),
            "compute.instances.min", _DEFAULT_CONTEXT["instances_min"]),
        "instances_max": _as_int(
            instances.get("max") or _pick(section, design_data, modul_data,
                                          "instances_max"),
            "compute.instances.max", _DEFAULT_CONTEXT["instances_max"]),
        "scaling_metric": str(
            instances.get("scaling_metric")
            or _pick(section, design_data, modul_data, "scaling_metric",
                     default=_DEFAULT_CONTEXT["scaling_metric"])),
        "cpu_cores": _as_float(
            resources.get("cpu_cores"),
            "resources_per_instance.cpu_cores", _DEFAULT_CONTEXT["cpu_cores"]),
        "memory_mb": _as_int(
            resources.get("memory_mb"),
            "resources_per_instance.memory_mb", _DEFAULT_CONTEXT["memory_mb"]),
        "ephemeral_storage_mb": _as_int(
            resources.get("ephemeral_storage_mb"),
            "resources_per_instance.ephemeral_storage_mb",
            _DEFAULT_CONTEXT["ephemeral_storage_mb"]),
        "expose_internal_py": "True" if _pick(section, design_data, modul_data,
                                              "expose_internal",
                                              default=_DEFAULT_CONTEXT["expose_internal"]) else "False",
        "expose_public_py": "False" if not _pick(section, design_data, modul_data,
                                                 "expose_public",
                                                 default=_DEFAULT_CONTEXT["expose_public"]) else "True",
        "ingress_protocol": str(_pick(section, design_data, modul_data,
                                      "ingress_protocol", "protocol",
                                      default=_DEFAULT_CONTEXT["ingress_protocol"])),
        "ingress_port": _as_int(_pick(section, design_data, modul_data,
                                      "ingress_port", default=None),
                                "ingress.port", _DEFAULT_CONTEXT["ingress_port"]),
        "egress_rules": _normalise_egress(section, design_data, modul_data,
                                          module_name),
        "regions": _normalise_regions(section, design_data, modul_data),
        "approver_role": str(_pick(section, design_data, modul_data,
                                   "approver_pillar_role", "approver_role",
                                   default=DEFAULT_APPROVER_ROLE)),
        "health_endpoint": health["endpoint"],
        "health_expected_status": health["expected_status"],
        "verify_compliance_flags_py": "True" if health["verify_compliance_flags"] else "False",
        "health_timeout_seconds": health["timeout_seconds"],
        "soc2_logging_level": str(_pick(section, design_data, modul_data,
                                        "soc2_logging_level",
                                        default=_DEFAULT_CONTEXT["soc2_logging_level"])),
        "iso27001_network_zone": str(_pick(section, design_data, modul_data,
                                           "iso27001_network_zone",
                                           default=_DEFAULT_CONTEXT["iso27001_network_zone"])),
        "idempotency_key_strategy": str(_pick(
            section, design_data, modul_data, "idempotency_key_strategy",
            default=_DEFAULT_CONTEXT["idempotency_key_strategy"])),
        "idempotency_ttl_seconds": _as_int(
            _pick(section, design_data, modul_data, "idempotency_ttl_seconds",
                  "ttl_seconds", default=None),
            "idempotency.ttl_seconds", _DEFAULT_CONTEXT["idempotency_ttl_seconds"]),
    }
    return context


# --------------------------------------------------------------------------
# ODDS spec assembly + Task 2 validation
# --------------------------------------------------------------------------

def _build_odds_spec(context: dict) -> dict:
    """Canonical ODDS dict from the render context (konzept s12.2.3).

    Guardrail-critical values are hardcoded compliant by construction:
    DENY_ALL default egress, human_approval_required=True, EU/EEA-only
    jurisdictions (validated below via odds_validator anyway).
    """
    return {
        "schema_version": ODDS_SCHEMA_VERSION,
        "artifact_ref": context["artifact_ref"],
        "compute": {
            "execution_model": context["execution_model"],
            "instances": {
                "min": context["instances_min"],
                "max": context["instances_max"],
                "scaling_metric": context["scaling_metric"],
            },
            "resources_per_instance": {
                "cpu_cores": context["cpu_cores"],
                "memory_mb": context["memory_mb"],
                "ephemeral_storage_mb": context["ephemeral_storage_mb"],
            },
        },
        "networking": {
            "ingress": {
                "expose_internal": context["expose_internal_py"] == "True",
                "expose_public": context["expose_public_py"] == "True",
                "protocol": context["ingress_protocol"],
                "port": context["ingress_port"],
                "agent_api_path_prefix": DEFAULT_AGENT_PREFIX,
            },
            "egress_allowlist": [dict(rule) for rule in context["egress_rules"]],
            "default_egress_policy": "DENY_ALL",
        },
        "compliance_assertions": {
            "required_jurisdiction": list(context["regions"]),
            "encryption_at_rest_kms_required": True,
            "soc2_logging_level": context["soc2_logging_level"],
            "iso27001_network_zone": context["iso27001_network_zone"],
        },
        "lifecycle_gates": {
            "human_approval_required": True,
            "approver_pillar_role": context["approver_role"],
            "post_deploy_health_gate": {
                "endpoint": context["health_endpoint"],
                "expected_status": context["health_expected_status"],
                "verify_compliance_flags": context["verify_compliance_flags_py"] == "True",
                "timeout_seconds": context["health_timeout_seconds"],
                "on_failure": DEFAULT_ON_FAILURE,
            },
        },
    }


def _validate_odds(context: dict) -> tuple:
    """Validate the assembled spec via Task 2 modules (fail loud)."""
    spec = _build_odds_spec(context)
    check = odds_validator.validate_odds(spec)
    if not check["valid"]:
        raise DeployGenerationError(
            "generated ODDS spec violates the compliance floor (konzept "
            "s12.2.3): " + "; ".join(check["violations"]))
    parsed = odds_schema.parse_odds(spec)  # schema-strict round trip
    return spec, parsed


def _validate_generated(path: str, code: str) -> None:
    try:
        ast.parse(code)
    except SyntaxError as error:
        raise DeployGenerationError(
            f"generated {path} is not valid Python: {error.msg}"
        ) from error


# --------------------------------------------------------------------------
# Public generator API
# --------------------------------------------------------------------------

def generate_deploy(modul_node, design_node, *,
                    tenant_id=None, workspace_id=None, project_id=None,
                    template_id: str | None = None,
                    out_dir=None) -> dict:
    """Generate the Layer 2 deploy modules for one generated module.

    konzept v009 13 s12.2.3 + 12.3.1 #3: renders the resolved
    tpl-layer2-deploy Jinja2 bundle into src/deploy/ (odds_emitter,
    idempotency, approval_gate, rollback, adapters). The ODDS spec built
    from the Ebene 2 artifacts is validated through odds_schema +
    odds_validator BEFORE rendering, and translated into the EAM
    DeploymentInstance contract via odds_bridge when a workspace_id is
    supplied (Task 2 modules).

    Returns {files, code, odds, deployment_instance, template, trace,
    komponenten}.
    """
    if modul_node is None:
        raise DeployGenerationError(
            "modul_node is required (the deploy layer is generated per "
            "implementation module, konzept v009 12.3.1 #3)")
    bundle = _resolve_bundle(template_id=template_id, tenant_id=tenant_id,
                             workspace_id=workspace_id, project_id=project_id)
    resolved = bundle["resolved"]
    context = _build_deploy_context(
        modul_node, design_node,
        resolved["template_version"], bundle["bundle_source"],
    )
    spec, parsed = _validate_odds(context)
    spec_hash = odds_schema.odds_spec_hash(parsed)

    bridge_payload = None
    if workspace_id:
        bridge_payload = odds_bridge.odds_to_deployment_instance(
            spec, workspace_id=workspace_id)

    files: list[dict] = []
    for path in GENERATED_PATHS:
        code = _render_template(bundle["templates"][path], context)
        _validate_generated(path, code)
        files.append({
            "pfad": path,
            "code": code,
            "sprache": "python",
            "typ": "code",
            "modul": node_id(modul_node),
        })

    if out_dir is not None:
        from pathlib import Path

        root = Path(out_dir)
        for entry in files:
            target = root.joinpath(*entry["pfad"].split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(entry["code"], encoding="utf-8")

    return {
        "files": files,
        "code": {entry["pfad"]: entry["code"] for entry in files},
        "odds": {
            "spec": spec,
            "hash": spec_hash,
            "validated": True,
            "violations": [],
            "artifact_ref": spec["artifact_ref"],
        },
        "deployment_instance": bridge_payload,
        "template": {
            "id": resolved["template_id"],
            "version": resolved["template_version"],
            "source_level": resolved["source_level"],
            "source_level_name": resolved["source_level_name"],
            "compliance_floor": resolved["compliance_floor"],
            "bundle_source": bundle["bundle_source"],
        },
        "trace": {
            "design": node_id(design_node),
            "modul": node_id(modul_node),
            "konzept": "v009 13_agent_native_software.md s12.2.3 "
                       "(Layer 2 - Agent-Deployable) + 12.3.1 #3",
            "kanban": KANBAN_TASK,
            "uses": ["odds_schema", "odds_validator", "odds_bridge"],
            "floor_markers": ["julyve.odds/v1", "approval_gate",
                              "idempotency"],
        },
        "komponenten": {
            "module_name": context["module_name"],
            "artifact_ref": context["artifact_ref"],
            "execution_model": context["execution_model"],
            "instances": {"min": context["instances_min"],
                          "max": context["instances_max"]},
            "regions": list(context["regions"]),
            "approver_role": context["approver_role"],
            "health_gate": {
                "endpoint": context["health_endpoint"],
                "expected_status": context["health_expected_status"],
                "verify_compliance_flags":
                    context["verify_compliance_flags_py"] == "True",
                "timeout_seconds": context["health_timeout_seconds"],
                "on_failure": DEFAULT_ON_FAILURE,
            },
            "adapter_interfaces": ["DeploymentAdapter",
                                   "InProcessAdapter"],
            "floor_markers": ["julyve.odds/v1", "approval_gate",
                              "idempotency"],
        },
    }
