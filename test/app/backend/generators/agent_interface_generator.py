# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Agent Interface generator: tpl-layer1-interface -> src/agent/* (v009).

konzept v009 12.2.2 (Layer 1 Agent Interface) + 12.3.1 #2
(tpl-layer1-interface template), Kanban task t_7a949875.

``generate_agent_interface(datenmodell_node, prozess_node)`` renders the
resolved ``tpl-layer1-interface`` bundle into five agent modules:

- ``src/agent/self_router.py``   GET /_agent/self: the Self-Description
  (artifact_id, version, togaf_lineage_ref, capabilities with
  a2a_protocol_version + supported_intents, the mandatory Layer 0
  compliance_status and dependencies; konzept 12.2.2 #1).
- ``src/agent/intent_router.py`` POST /_agent/intent: intent-based
  execution - one declarative intent becomes one transactionally safe
  use-case call with an audit-linked ExecutionReceipt (konzept
  12.2.2 #5). The service arrives only via ``wire_service()`` (DI
  hook, konzept 12.1.1): the agent layer never constructs
  Infrastructure adapters itself.
- ``src/agent/dry_run.py``       Universal ``?dry_run=true`` middleware +
  DryRunResponse builders (predicted state diff, no commit; konzept
  12.2.2 #4).
- ``src/agent/errors.py``        Semantic error taxonomy + handler:
  error_code, error_category, severity, human_message,
  agent_remediation_hint, retry_strategy, trace_id (konzept
  12.2.2 #3).
- ``src/agent/a2a.py``           A2A adapter: agent card, message
  translation, receipt wrapping (konzept 12.2.2 #2).

Compliance floor (konzept 12.3.2): the Self-Description MUST declare the
runtime ``compliance_status`` - the generated self_router validates the
block on every call (ERR_AGENT_COMPLIANCE_STATE_MISSING when absent) and
the generator refuses to emit a self_router without that guard.

Template resolution is override-aware (konzept 12.3.2): the bundle
``JINJA2_TEMPLATES`` constant is extracted (AST literal extraction, no
exec) from the template_override-resolved content. An override without
the bundle falls back to the level 0 core default templates; a missing
section in both raises AgentInterfaceGenerationError.

JSON-safe constants are pre-serialized as ASCII Python literals (``*_py``
context keys, ``ascii(repr(...))``) so the templates embed them directly
without render-time escaping.
Every rendered ``.py`` file must compile, otherwise
AgentInterfaceGenerationError is raised.

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

try:  # package import (pytest from repo root, runtime)
    from .. import template_override, template_registry
except ImportError:  # pragma: no cover - flat execution inside backend/
    import template_override  # type: ignore
    import template_registry  # type: ignore

__all__ = [
    "AGENT_INTERFACE_PATHS",
    "AgentInterfaceGenerationError",
    "BUNDLE_KEY",
    "TEMPLATE_ID",
    "build_render_context",
    "generate_agent_interface",
]

TEMPLATE_ID = "tpl-layer1-interface"
AGENT_INTERFACE_PATHS = (
    "src/agent/self_router.py",
    "src/agent/intent_router.py",
    "src/agent/dry_run.py",
    "src/agent/errors.py",
    "src/agent/a2a.py",
)
BUNDLE_KEY = "JINJA2_TEMPLATES"

ARTIFACT_ID_PREFIX = "urn:julyve:eam:artefakt:"
LINEAGE_REF_PREFIX = "urn:julyve:eam:ebene2:"

_FALLBACK_VERSION = "2.0.0"

_DEFAULT_COMPLIANCE_STATUS = {
    "eu_ai_act_risk_class": "NONE",
    "fria_valid": True,
    "dsgvo_pii_active": False,
    "iso27001_baseline_enforced": True,
}


class AgentInterfaceGenerationError(ValueError):
    """Layer 1 agent interface could not be generated (fail loud)."""


# ---------------------------------------------------------------------------
# Ebene 2 node normalization (datenmodell / prozess nodes)
# ---------------------------------------------------------------------------

_ASCII_MAP = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
              "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"}


def node_data(node: Any) -> dict:
    """``data`` payload of a knowledge-graph node, {}-tolerant."""
    data = node.get("data") if isinstance(node, dict) else None
    return dict(data) if isinstance(data, dict) else {}


def node_name(node: Any) -> str:
    """Display name of a node ('title' then 'name', dict or attribute)."""
    sources = []
    if isinstance(node, dict):
        sources = [node]
        data = node.get("data")
        if isinstance(data, dict):
            sources.append(data)
    else:
        sources = [node, getattr(node, "data", None)]
    for source in sources:
        if not source:
            continue
        for key in ("title", "name"):
            value = getattr(source, key, None)
            if value is None and isinstance(source, dict):
                value = source.get(key)
            cleaned = str(value).strip() if value is not None else ""
            if cleaned:
                return cleaned
    return ""


def _ascii_lower(text: str) -> str:
    lowered = "".join(_ASCII_MAP.get(char, char) for char in str(text or ""))
    return lowered.lower()


def slugify(text: str, fallback: str) -> str:
    """ASCII slug for module/identifier names (a-z0-9_ only)."""
    slug = _ascii_lower(text)
    slug = re.sub(r"[^a-z0-9_]+", "_", slug).strip("_")
    slug = re.sub(r"_{2,}", "_", slug)
    if not slug:
        return fallback
    if slug[0].isdigit():
        slug = "m" + slug
    return slug


def _pascal(text: str) -> str:
    parts = re.split(r"[^a-zA-Z0-9]+", _ascii_lower(text))
    return "".join(part[:1].upper() + part[1:] for part in parts if part)


# ---------------------------------------------------------------------------
# render context from the Ebene-2 knowledge-graph artifacts
# ---------------------------------------------------------------------------


def _normalise_entities(daten_data: dict, module_name: str) -> list[str]:
    """Entity names of the datenmodell, PascalCased and deduped."""
    raw_entities = daten_data.get("entitaeten") or daten_data.get("entities")
    entities: list[str] = []
    if raw_entities is None:
        entities = ["Entity"]
    else:
        if isinstance(raw_entities, str):
            raw_entities = [raw_entities]
        for raw in raw_entities:
            raw_name = raw.get("name") if isinstance(raw, dict) else raw
            name = _pascal(str(raw_name or ""))
            if name and name not in entities:
                entities.append(name)
    if not entities:
        # Fall back to the module-derived entity name (deterministic).
        entities = [_pascal(module_name) or "Entity"]
    return entities


def _normalise_intents(prozess_data: dict, prozess_name: str,
                       first_entity: str) -> tuple[list[dict], dict, dict, list[str]]:
    """Capability map, INTENT_INFO and entity inputs from the prozess.

    Returns (intents, intent_info, entity_inputs, entity_imports). Every
    intent entry stays JSON-serializable and konzept-conform
    (intent_name, description, required_permissions, destructive,
    requires_human_approval); entity-typed steps carry the additional
    ``entity`` name inside INTENT_INFO only.
    """
    raw_intents = prozess_data.get("aktionen")
    if raw_intents is None:
        raw_intents = prozess_data.get("actions")
    if raw_intents is None:
        raw_intents = [{"name": prozess_name}] if prozess_name else []
    if isinstance(raw_intents, str):
        raw_intents = [raw_intents]

    intents: list[dict] = []
    intent_info: dict[str, dict] = {}
    entity_inputs: dict[str, str] = {}
    entity_imports: list[str] = []
    for raw in raw_intents:
        raw_entry = raw if isinstance(raw, dict) else {"name": str(raw)}
        name = slugify(
            str(raw_entry.get("name") or raw_entry.get("aktion") or ""),
            "intent")
        if not name or name in intent_info:
            continue
        destructive = bool(raw_entry.get("destructive")
                           or raw_entry.get("destruktiv"))
        entity_flag = raw_entry.get("entity")
        if isinstance(entity_flag, str) and entity_flag.strip():
            entity_name = _pascal(entity_flag)
        elif entity_flag:
            entity_name = first_entity
        else:
            entity_name = None
        description = str(
            raw_entry.get("description")
            or raw_entry.get("beschreibung")
            or ("Business intent '" + name + "' of the "
                + (prozess_name or "module") + " prozess artifact."))
        permissions = raw_entry.get("required_permissions")
        if permissions is None:
            permissions = ["agent:intent.execute"]
        if isinstance(permissions, str):
            permissions = [permissions]
        approval = raw_entry.get("requires_human_approval")
        if approval is None:
            approval = destructive
        entry = {
            "intent_name": name,
            "description": description,
            "required_permissions": [str(p) for p in permissions],
            "destructive": destructive,
            "requires_human_approval": bool(approval),
        }
        intents.append(entry)
        info_entry = {key: value for key, value in entry.items()
                      if key != "intent_name"}
        if entity_name:
            info_entry["entity"] = entity_name
            entity_inputs[name] = entity_name
            if entity_name not in entity_imports:
                entity_imports.append(entity_name)
        intent_info[name] = info_entry
    return intents, intent_info, entity_inputs, entity_imports


def _ascii_literal(value: Any) -> str:
    """Deterministic ASCII Python literal for embedded constants.

    The templates embed context values directly as module constants:
    ``ascii`` reprs the value with True/False/None and escapes every
    non-ASCII character, so the rendered modules stay valid ASCII
    Python (JSON shape happens at response time in the routers).
    """
    return ascii(value)


def build_render_context(datenmodell_node: Any, prozess_node: Any) -> dict:
    """Derive the Jinja2 context from datenmodell + prozess nodes.

    The datenmodell supplies artifact identity (artifact_id, version,
    togaf_lineage_ref, entities, pii_fields, compliance_status,
    dependencies); the prozess supplies the executable agent surface
    (intents = aktionen). Embedded constants are pre-serialized as
    ASCII Python literals (``*_py`` keys).
    """
    daten_data = node_data(datenmodell_node)
    prozess_data = node_data(prozess_node)

    prozess_name = node_name(prozess_node)
    title = prozess_name or node_name(datenmodell_node) or "Agentenmodul"
    module_name = slugify(title, "agentenmodul")

    artifact_id = str(daten_data.get("artifact_id")
                      or (ARTIFACT_ID_PREFIX + module_name))
    togaf_ref = str(daten_data.get("togaf_lineage_ref")
                    or (LINEAGE_REF_PREFIX + module_name))
    if template_registry.get_template(TEMPLATE_ID) is None:
        template_registry.register_default_templates()
    template = template_registry.get_template(TEMPLATE_ID)
    artifact_version = str(
        daten_data.get("version")
        or (template.version if template is not None
            else _FALLBACK_VERSION))

    entities = _normalise_entities(daten_data, module_name)
    pii_fields = [str(field).strip()
                  for field in daten_data.get("pii_fields") or []
                  if str(field).strip()]

    intents, intent_info, entity_inputs, entity_imports = _normalise_intents(
        prozess_data, prozess_name, entities[0])

    compliance_status = dict(_DEFAULT_COMPLIANCE_STATUS)
    compliance_status["dsgvo_pii_active"] = bool(pii_fields)
    override_status = daten_data.get("compliance_status")
    if isinstance(override_status, dict):
        for key, value in override_status.items():
            compliance_status[str(key)] = value

    dependencies = []
    for raw in daten_data.get("dependencies") or []:
        raw_entry = raw if isinstance(raw, dict) else {"service_id": str(raw)}
        dependencies.append({
            "service_id": str(raw_entry.get("service_id") or ""),
            "contract_version": str(
                raw_entry.get("contract_version") or "1.0.0"),
            "status": str(raw_entry.get("status") or "HEALTHY"),
        })

    return {
        "module_name": module_name,
        "module_title": title,
        "artifact_id": artifact_id,
        "artifact_version": artifact_version,
        "togaf_lineage_ref": togaf_ref,
        "entities": entities,
        "entity": entities[0],
        "intents": intents,
        "intent_info": intent_info,
        "entity_inputs": entity_inputs,
        "entity_imports": entity_imports,
        "entity_imports_line": ", ".join(entity_imports),
        "pii_fields": pii_fields,
        "compliance_status": compliance_status,
        "dependencies": dependencies,
        # Python-literal-embedded constants (templates stay filter-free).
        "module_name_py": _ascii_literal(module_name),
        "module_title_py": _ascii_literal(title),
        "artifact_id_py": _ascii_literal(artifact_id),
        "artifact_version_py": _ascii_literal(artifact_version),
        "togaf_lineage_ref_py": _ascii_literal(togaf_ref),
        "entities_py": _ascii_literal(entities),
        "entity_py": _ascii_literal(entities[0]),
        "intents_py": _ascii_literal(intents),
        "intent_info_py": _ascii_literal(intent_info),
        "entity_inputs_py": _ascii_literal(entity_inputs),
        "pii_fields_py": _ascii_literal(pii_fields),
        "compliance_status_py": _ascii_literal(compliance_status),
        "dependencies_py": _ascii_literal(dependencies),
    }


# ---------------------------------------------------------------------------
# template bundle resolution (AST literal extraction - no exec)
# ---------------------------------------------------------------------------


def _extract_jinja2_templates(content: str) -> dict[str, str]:
    """Extract the JINJA2_TEMPLATES string dict from template content.

    AST literal extraction keeps the generator from executing arbitrary
    template/override code. Only plain ``{path: "...jinja..."}`` constant
    dictionaries qualify; anything else yields {}.
    """
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not (isinstance(target, ast.Name) and target.id == BUNDLE_KEY):
            continue
        value = node.value
        if not isinstance(value, ast.Dict):
            return {}
        templates: dict[str, str] = {}
        for key_node, val_node in zip(value.keys, value.values):
            if not (isinstance(key_node, ast.Constant)
                    and isinstance(val_node, ast.Constant)
                    and isinstance(val_node.value, str)):
                return {}
            templates[str(key_node.value)] = val_node.value
        return templates
    return {}


def _render_template(template: str, context: dict) -> str:
    """Render one Jinja2 file template with the generator context."""
    try:
        import jinja2
    except ImportError as exc:  # pragma: no cover - guarded by requirements
        raise AgentInterfaceGenerationError(
            "jinja2 is required to render tpl-layer1-interface "
            "scaffolding; add 'jinja2>=3.1' to requirements.txt") from exc
    environment = jinja2.Environment(
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        undefined=jinja2.StrictUndefined,
    )
    try:
        return environment.from_string(template).render(**context)
    except jinja2.TemplateError as exc:
        raise AgentInterfaceGenerationError(
            "tpl-layer1-interface template failed to render: " + str(exc)
        ) from exc


# ---------------------------------------------------------------------------
# compliance floor guards (konzept 12.3.2)
# ---------------------------------------------------------------------------


def _enforce_self_description_floor(files: dict[str, str]) -> None:
    """The generated self_router MUST validate the compliance_status.

    konzept 12.2.2 #1 + 12.3.2: the Self-Description carries the runtime
    Layer 0 compliance status; the floor guard in the generated module
    refuses to describe a service without it. The generator fails loud
    when a (possibly overridden) bundle renders a self_router without
    that guard.
    """
    rendered = files.get("src/agent/self_router.py") or ""
    if ("compliance_status" not in rendered
            or "validate_self_description" not in rendered):
        raise AgentInterfaceGenerationError(
            "compliance floor violation: the tpl-layer1-interface "
            "self_router must validate the Self-Description "
            "compliance_status (konzept 12.2.2 #1 + 12.3.2; the "
            "Self-Description MUST contain compliance_status)")


# ---------------------------------------------------------------------------
# generation entry point
# ---------------------------------------------------------------------------


def generate_agent_interface(
    datenmodell_node: Any,
    prozess_node: Any,
    *,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
    out_dir: str | Path | None = None,
) -> dict[str, str]:
    """Generate the Layer 1 agent interface modules for one prozess.

    Resolves ``tpl-layer1-interface`` through the template_override
    cascade (tenant/workspace/project scope optional), renders the
    ``JINJA2_TEMPLATES`` bundle with the node-derived context and
    returns ``{relative_path: file_content}``:

    - ``src/agent/self_router.py``   GET /_agent/self (Self-Description)
    - ``src/agent/intent_router.py`` POST /_agent/intent (execution)
    - ``src/agent/dry_run.py``       ?dry_run=true middleware
    - ``src/agent/errors.py``        semantic error handler
    - ``src/agent/a2a.py``           A2A adapter

    With ``out_dir`` the files are additionally written below that root
    (``<out_dir>/src/agent/...``). Every rendered ``.py`` file must
    compile, otherwise AgentInterfaceGenerationError is raised.
    """
    context = build_render_context(datenmodell_node, prozess_node)
    if template_registry.get_template(TEMPLATE_ID) is None:
        template_registry.register_default_templates()
    resolved = template_override.resolve_template(
        TEMPLATE_ID,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        project_id=project_id,
    )

    templates = _extract_jinja2_templates(resolved["content"])
    if set(templates) != set(AGENT_INTERFACE_PATHS):
        # Override without a complete bundle: level 0 core default
        # templates keep generation working (konzept 12.3.2).
        core_default = template_registry.get_template(TEMPLATE_ID)
        default_templates = _extract_jinja2_templates(core_default.content)
        missing = set(AGENT_INTERFACE_PATHS) - set(templates)
        unresolved = missing - set(default_templates)
        if unresolved:
            raise AgentInterfaceGenerationError(
                TEMPLATE_ID + " bundle misses file templates: "
                + str(sorted(unresolved)))
        for path in AGENT_INTERFACE_PATHS:
            templates.setdefault(path, default_templates[path])

    files: dict[str, str] = {}
    for rel_path in AGENT_INTERFACE_PATHS:
        rendered = _render_template(templates[rel_path], context).strip("\n")
        if not rendered.strip():
            raise AgentInterfaceGenerationError(
                "tpl-layer1-interface rendered an empty agent module: "
                + rel_path)
        try:
            compile(rendered + "\n", rel_path, "exec")
        except SyntaxError as exc:
            raise AgentInterfaceGenerationError(
                "tpl-layer1-interface rendered invalid Python for "
                + rel_path + ": " + str(exc.msg)
                + " (line " + str(exc.lineno) + ")") from exc
        files[rel_path] = rendered + "\n"

    _enforce_self_description_floor(files)

    if out_dir is not None:
        root = Path(out_dir)
        for rel_path, content in files.items():
            target = root.joinpath(*rel_path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    return files
