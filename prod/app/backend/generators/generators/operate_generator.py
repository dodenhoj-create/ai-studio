# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Operate generator: tpl-layer3-operate -> src/operate/* (v009).

konzept v009 12.2.4 (Layer 3 - Agent-Operable runtime) + 12.3.1 #4
(tpl-layer3-operate template), Kanban task t_708be855.

``generate_operate(modul_node, design_node=None)`` renders the resolved
``tpl-layer3-operate`` Jinja2 bundle into the agent-operable runtime
modules of the generated software:

- ``src/operate/state_router.py``   GET /_agent/state (structured state)
- ``src/operate/backup_router.py``  POST /_agent/backup + gated restore
- ``src/operate/heal_router.py``    self-healing proposals (2-phase commit)
- ``src/operate/update_router.py``  zero-downtime updates (2-phase commit)
- ``src/operate/cve_monitor.py``    SBOM/CVE proactive signals
- ``src/operate/capacity.py``       capacity/FinOps signals

Autonomy matrix (konzept 12.4 layer 3): state, cve and capacity
telemetry plus backup creation are READ-ONLY / non-destructive and stay
fully autonomous; update, heal and restore are human-gated via the
2-phase commit (propose -> AWAITING_HUMAN_APPROVAL -> approve with a
human approval token). Gated endpoints without a valid human token are
rejected with the semantic error HUMAN_APPROVAL_REQUIRED and the
proposal state is left untouched.

Template resolution is override-aware (konzept 12.3.2): file templates
are extracted (AST literal extraction, no exec) from the
template_override-resolved content; an override that drops the floor
capabilities (get_structured_state, get_sbom_cve_status,
create_consistent_snapshot) is rejected by policy_linter before it can
enter generation. Overrides that keep the floor names but drop the
bundle fall back to the level 0 core default templates
(bundle_source = core_default_fallback) - the state and backup endpoints
survive every override.

Rendering reuses the infrastructure generator engine (real Jinja2 with
a documented subset fallback; no jinja2 import is required for the
bundled templates). Generated modules are standalone-importable
(stdlib only; fastapi stays optional inside mount_fastapi()).

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import hashlib
import json

try:  # package import (pytest from repo root, runtime)
    from .. import template_override, template_registry
    from .infrastructure_generator import (
        _ASCII_MAP,
        _extract_jinja2_templates,
        _render_template,
        node_data,
        node_id,
        node_title,
        slugify,
    )
except ImportError:  # pragma: no cover - flat execution inside backend/
    import template_override  # type: ignore
    import template_registry  # type: ignore
    from infrastructure_generator import (  # type: ignore
        _ASCII_MAP,
        _extract_jinja2_templates,
        _render_template,
        node_data,
        node_id,
        node_title,
        slugify,
    )

TEMPLATE_ID = "tpl-layer3-operate"

#: Layer 3 operate outputs (konzept 12.2.4 mechanisms 1-5).
GENERATED_PATHS = (
    "src/operate/state_router.py",
    "src/operate/backup_router.py",
    "src/operate/heal_router.py",
    "src/operate/update_router.py",
    "src/operate/cve_monitor.py",
    "src/operate/capacity.py",
)
BUNDLE_KEY = "JINJA2_TEMPLATES"

KONZENT_REF = "v009 12.2.4 (Layer 3 - Agent-Operable) + 12.3.1 #4"
KANBAN_ID = "t_708be855"

#: Fully autonomous surface (konzept 12.2.4: observation + backup).
READ_ONLY_ENDPOINTS = (
    "GET /_agent/state",
    "GET /_agent/cve",
    "GET /_agent/capacity",
    "POST /_agent/backup",
)

#: Human-gated mutations (konzept 12.2.4 mechanism 5, 2-phase commit).
HUMAN_GATED_ENDPOINTS = (
    "POST /_agent/update/propose",
    "POST /_agent/update/approve",
    "POST /_agent/heal/propose",
    "POST /_agent/heal/approve",
    "POST /_agent/restore",
)

DEFAULT_HEAL_ACTIONS = (
    "cache_flush",
    "connection_pool_reset",
    "replica_restart",
)
DEFAULT_UPDATE_STRATEGIES = ("BLUE_GREEN", "ROLLING")

DEFAULT_CAPACITY: dict = {
    "min_instances": 2,
    "max_instances": 10,
    "horizon_hours": 24,
    "memory_warning": 5.0,
    "saturation_warning": 80.0,
    "default_memory_growth": 3.0,
    "default_saturation": 55.0,
}

DEFAULT_APPROVAL: dict = {
    "header": "X-Human-Approval-Token",
    "prefix": "jv-human-",
    "agent_prefix": "jv-agent-",
    "min_length": 32,
}

#: The agent-operable layer stays standalone-importable: no host I/O or
#: driver imports in the generated modules (fastapi stays optional and
#: is therefore allowed).
OPERATE_FORBIDDEN_IMPORTS = frozenset({
    "os", "sys", "subprocess", "socket", "ssl", "shutil", "tempfile",
    "random", "requests", "httpx", "aiohttp", "urllib", "urllib3",
    "sqlite3", "asyncpg", "psycopg", "psycopg2", "sqlalchemy", "redis",
    "pymongo", "motor", "boto3", "pickle", "ctypes", "cffi", "threading",
})


class OperateGenerationError(ValueError):
    """Generated operate layer would not be valid Python (fail loud)."""


# --------------------------------------------------------------------------
# Bundle resolution (override-aware, konzept 12.3.2)
# --------------------------------------------------------------------------

def _resolve_bundle(template_id: str | None = None,
                    tenant_id=None, workspace_id=None,
                    project_id=None) -> dict:
    """Resolve the tpl-layer3-operate bundle through the cascade.

    Same semantics as infrastructure_generator._resolve_bundle: extracts
    JINJA2_TEMPLATES (AST literal extraction, no exec) from the
    template_override-resolved content. When the resolved content carries
    no (complete) bundle, the level 0 core default templates fill in.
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
    templates = _extract_jinja2_templates(resolved["content"])
    if set(templates) == set(GENERATED_PATHS):
        bundle_source = ("core_default"
                         if resolved["source_level"]
                         == template_override.LEVEL_CORE_DEFAULT
                         else "override")
    else:
        default_templates = _extract_jinja2_templates(core_default.content)
        missing = set(GENERATED_PATHS) - set(templates)
        if missing.difference(default_templates):
            raise OperateGenerationError(
                f"{TEMPLATE_ID} bundle misses file templates: "
                f"{sorted(missing.difference(default_templates))}"
            )
        for path, template in default_templates.items():
            templates.setdefault(path, template)
        bundle_source = "core_default_fallback"
    return {"resolved": resolved, "templates": templates,
            "bundle_source": bundle_source}


# --------------------------------------------------------------------------
# Render context from the modul node
# --------------------------------------------------------------------------

def _ascii_text(text: str) -> str:
    """ASCII-press a display title (umlaut transliteration)."""
    lowered = "".join(_ASCII_MAP.get(char, char) for char in str(text or ""))
    return lowered.encode("ascii", "replace").decode("ascii").strip()


def _canonical_json(payload) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _config_hash(config: dict) -> str:
    """sha256 fingerprint over the canonical config JSON (konzept 12.2.4)."""
    return "sha256:" + hashlib.sha256(
        _canonical_json(config).encode("utf-8")).hexdigest()


def _dependencies_kontext(data: dict, design_data: dict) -> list[dict]:
    """Upstream/downstream dependencies -> state API status rows."""
    raw = (data.get("dependencies") or data.get("dependenzen")
           or design_data.get("services")
           or design_data.get("externe_services")
           or data.get("services") or [])
    rows: list[dict] = []
    for entry in raw:
        if isinstance(entry, dict):
            name_raw = str(entry.get("name") or entry.get("service")
                           or entry.get("dienst") or "").strip()
            if not name_raw:
                continue
            base_url = str(entry.get("base_url") or entry.get("url") or "")
            criticality = ("critical" if str(entry.get("criticality")
                                             or "normal").lower() == "critical"
                           else "normal")
            status = str(entry.get("status") or "UP")
        else:
            name_raw = str(entry).strip()
            if not name_raw:
                continue
            base_url = ""
            criticality = "normal"
            status = "UP"
        rows.append({
            "name": slugify(name_raw, "dependency"),
            "base_url": base_url,
            "criticality": criticality,
            "status": status,
        })
    return rows


def _sbom_kontext(data: dict, module_name: str) -> list[dict]:
    """Embedded SBOM components (konzept 12.2.4 mechanism 2)."""
    raw = (data.get("sbom") or data.get("sbom_components")
           or data.get("komponenten")
           or [{"name": module_name, "version": "0.1.0"}])
    rows: list[dict] = []
    for entry in raw:
        if isinstance(entry, dict):
            name = str(entry.get("name") or entry.get("component") or "")
            version = str(entry.get("version") or "")
        else:
            name, version = str(entry), ""
        name = name.strip()
        if name:
            rows.append({"name": name, "version": version})
    return rows


def _cve_feed_kontext(data: dict) -> list[dict]:
    """Configured CVE advisories; dict-form groups or list-form entries."""
    raw = data.get("cve_feed") or data.get("cves") or []
    rows: list[dict] = []
    if isinstance(raw, dict):
        for component, advisories in raw.items():
            for advisory in (advisories or []):
                if isinstance(advisory, dict):
                    rows.append({
                        "component": str(component),
                        "cve_id": str(advisory.get("cve_id")
                                      or advisory.get("id") or ""),
                        "severity": str(advisory.get("severity")
                                        or "UNKNOWN"),
                        "fixed_in": str(advisory.get("fixed_in") or ""),
                    })
    else:
        for advisory in raw or []:
            if isinstance(advisory, dict):
                rows.append({
                    "component": str(advisory.get("component") or ""),
                    "cve_id": str(advisory.get("cve_id")
                                  or advisory.get("id") or ""),
                    "severity": str(advisory.get("severity") or "UNKNOWN"),
                    "fixed_in": str(advisory.get("fixed_in") or ""),
                })
    return rows


def build_render_context(modul_node, design_node=None,
                         template_version: str = "",
                         bundle_source: str = "") -> dict:
    """Derive the Jinja2 context from the Ebene-2 modul artifact.

    Naming/defaults (deterministic): module_name from
    ``data.module_name`` (slug fallback from the title), config defaults
    module/framework, dependencies from ``data.dependencies`` (design
    services fallback), SBOM + CVE feed from ``data``; update strategies,
    heal actions, capacity thresholds and the human approval gate come
    from ``data`` overrides over module defaults.
    """
    if not isinstance(modul_node, dict):
        raise OperateGenerationError(
            "modul_node must be a node dict, got "
            f"{type(modul_node).__name__}")
    data = node_data(modul_node)
    design_data = node_data(design_node) if isinstance(design_node, dict) \
        else {}

    module_name = str(data.get("module_name") or "").strip() or slugify(
        node_title(modul_node), "generated_module")
    module_title = _ascii_text(node_title(modul_node) or module_name)

    config: dict = {
        "module": module_name,
        "framework": "fastapi",
        "config_source": "tpl-layer3-operate",
    }
    if isinstance(data.get("config"), dict):
        config.update(dict(data["config"]))
    config_hash = _config_hash(config)

    dependencies = _dependencies_kontext(data, design_data)
    sbom = _sbom_kontext(data, module_name)
    cve_feed = _cve_feed_kontext(data)

    update_strategies = [str(s).upper() for s in
                         (data.get("update_strategies")
                          or DEFAULT_UPDATE_STRATEGIES)]
    heal_actions = [slugify(a, "heal_action") for a in
                    (data.get("heal_actions") or DEFAULT_HEAL_ACTIONS)]

    capacity = dict(DEFAULT_CAPACITY)
    if isinstance(data.get("capacity"), dict):
        capacity.update(data["capacity"])
    for key in ("min_instances", "max_instances", "horizon_hours"):
        capacity[key] = int(capacity[key])
    for key in ("memory_warning", "saturation_warning",
                "default_memory_growth", "default_saturation"):
        capacity[key] = float(capacity[key])

    approval = dict(DEFAULT_APPROVAL)
    if isinstance(data.get("approval"), dict):
        approval.update(data["approval"])
    approval["min_length"] = int(approval["min_length"])

    return {
        "module_name": module_name,
        "module_name_json": json.dumps(module_name),
        "module_title": module_title,
        "module_title_json": json.dumps(module_title),
        "template_version": template_version,
        "bundle_source": bundle_source,
        "kanban_id": KANBAN_ID,
        "config": dict(config),
        "config_json": json.dumps(config, sort_keys=True),
        "config_hash_json": json.dumps(config_hash),
        "dependencies": dependencies,
        "dependencies_json": json.dumps(dependencies),
        "sbom": sbom,
        "sbom_json": json.dumps(sbom),
        "cve_feed": cve_feed,
        "cve_feed_json": json.dumps(cve_feed),
        "update_strategies": update_strategies,
        "update_strategies_json": json.dumps(update_strategies),
        "heal_actions": heal_actions,
        "heal_actions_json": json.dumps(heal_actions),
        "capacity": capacity,
        "approval": approval,
    }


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def _validate_generated(path: str, code: str) -> None:
    """Generated operate module must be valid, lean Python (fail loud)."""
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        raise OperateGenerationError(
            f"generated {path} is not valid Python: {error.msg}"
        ) from error
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or ""]
        for module in modules:
            root = module.lstrip(".").split(".")[0].lower()
            if root in OPERATE_FORBIDDEN_IMPORTS:
                raise OperateGenerationError(
                    f"generated {path} imports forbidden module "
                    f"'{module}' - the agent-operable layer stays "
                    "standalone-importable without host I/O")


# --------------------------------------------------------------------------
# Public generator API
# --------------------------------------------------------------------------

def generate_operate(modul_node, design_node=None, *,
                     tenant_id=None, workspace_id=None, project_id=None,
                     template_id: str | None = None) -> dict:
    """Generate the agent-operable runtime for one generated module.

    konzept v009 12.2.4 + 12.3.1 #4: renders the resolved
    tpl-layer3-operate Jinja2 bundle into src/operate/{state_router,
    backup_router, heal_router, update_router, cve_monitor, capacity}.py.
    Read-only endpoints (state, cve, capacity, backup) stay fully
    autonomous; update, heal and restore are human-gated (2-phase
    commit with a human approval token).

    Returns {files, code, template, trace, komponenten}.
    """
    if modul_node is None:
        raise OperateGenerationError(
            "modul_node is required (the operate layer belongs to a "
            "generated module)")
    bundle = _resolve_bundle(template_id=template_id, tenant_id=tenant_id,
                             workspace_id=workspace_id,
                             project_id=project_id)
    resolved = bundle["resolved"]
    context = build_render_context(
        modul_node, design_node,
        resolved["template_version"], bundle["bundle_source"],
    )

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

    return {
        "files": files,
        "code": {entry["pfad"]: entry["code"] for entry in files},
        "template": {
            "id": resolved["template_id"],
            "version": resolved["template_version"],
            "source_level": resolved["source_level"],
            "source_level_name": resolved["source_level_name"],
            "compliance_floor": resolved["compliance_floor"],
            "bundle_source": bundle["bundle_source"],
        },
        "trace": {
            "design": node_id(design_node) if isinstance(design_node, dict)
            else "",
            "modul": node_id(modul_node),
            "konzept": KONZENT_REF,
            "kanban": KANBAN_ID,
            "autonomy": {
                "read_only": list(READ_ONLY_ENDPOINTS),
                "human_gated": list(HUMAN_GATED_ENDPOINTS),
            },
        },
        "komponenten": {
            "module_name": context["module_name"],
            "module_title": context["module_title"],
            "config": dict(context["config"]),
            "dependencies": [dep["name"] for dep in context["dependencies"]],
            "sbom_components": [c["name"] for c in context["sbom"]],
            "cve_feed_entries": len(context["cve_feed"]),
            "update_strategies": list(context["update_strategies"]),
            "heal_actions": list(context["heal_actions"]),
            "capacity": dict(context["capacity"]),
            "approval": dict(context["approval"]),
            "endpoints": list(READ_ONLY_ENDPOINTS + HUMAN_GATED_ENDPOINTS),
        },
    }
