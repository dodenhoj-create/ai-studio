# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Infrastructure generator: tpl-infrastructure -> src/infrastructure/* (v009).

konzept v009 12.1.1 section 2.3 (Infrastructure Layer = driven adapters) +
12.3.1 #6 (tpl-infrastructure template), Kanban task t_9626c91a.

``generate_infrastructure(datenmodell_node, design_node, modul_node)``
renders the resolved ``tpl-infrastructure`` bundle into three modules:

- ``src/infrastructure/db_repos.py`` - DB adapters implementing the
  repository ABCs (ports) the Domain layer defines (dependency inversion,
  AD-v009-04). Imports the Domain layer FIRST; the Domain layer never
  imports Infrastructure.
- ``src/infrastructure/cache.py``    - cache client (Redis default).
- ``src/infrastructure/external.py`` - external API clients.

Every generated file embeds the Layer 0 compliance hooks (PII vault
encryption + immutable audit trail decorators) and the Layer 3 operate
telemetry hook (konzept 12.4). Those are floor patterns: an
tpl-infrastructure override may swap the storage driver but the hooks and
the ``JINJA2_TEMPLATES`` bundle keys must stay
(policy_linter.ENFORCEMENT_PATTERNS).

Template resolution is override-aware (konzept 12.3.2): the bundle
``JINJA2_TEMPLATES`` constants are extracted (AST literal extraction, no
exec) from the template_override-resolved content. If an override ships
without the bundle, the level 0 core default bundle is used instead.

Rendering uses real Jinja2 when importable; otherwise a documented
Jinja-subset fallback engine renders the same constructs
(trim_blocks + lstrip_blocks semantics, dotted paths, for/if/else).
No jinja2 import is required for the bundled templates.

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import re

try:  # package import (pytest from repo root, runtime)
    from .. import template_override, template_registry
except ImportError:  # pragma: no cover - flat execution inside backend/
    import template_override  # type: ignore
    import template_registry  # type: ignore

try:
    import jinja2
except ModuleNotFoundError:  # pragma: no cover - fallback engine then
    jinja2 = None  # type: ignore[assignment]

TEMPLATE_ID = "tpl-infrastructure"
GENERATED_PATHS = (
    "src/infrastructure/db_repos.py",
    "src/infrastructure/cache.py",
    "src/infrastructure/external.py",
)
BUNDLE_KEY = "JINJA2_TEMPLATES"

# konzept 12.1.1 section 2.2: the Domain layer defines the port, e.g.
# AbstractKundenRepository; section 2.3: the Infrastructure layer
# implements it. The domain entities live in src/domain/<module_name>.py.
DOMAIN_ENTITY_FIELDS = ("id",)  # fallback id attribute in save()


class InfrastructureGenerationError(ValueError):
    """Generated infrastructure would not be valid Python (fail loud)."""


class _RenderError(InfrastructureGenerationError):
    """Template rendering failure (unknown context path, bad loop arg)."""


# --------------------------------------------------------------------------
# Jinja2 rendering (real engine) + documented subset fallback
# --------------------------------------------------------------------------

def _render_template(template: str, context: dict) -> str:
    """Render one Jinja2 file template with the generator context."""
    if jinja2 is not None:
        env = jinja2.Environment(
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
            undefined=jinja2.StrictUndefined,
        )
        return env.from_string(template).render(**context)
    return _render_jinja_subset(template, context)


_TAG_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
_VAR_RE = re.compile(r"\{\{\s*(.+?)\s*\}\}", re.DOTALL)
_BLOCK_RE = re.compile(r"\{%\s*(for|if|else|endfor|endif)([^%]*?)%\}", re.DOTALL)
_LSTRIP_RE = re.compile(r"(?s)(?:.*\n)?[ \t]*\Z")

_MISSING = object()


def _lstrip_line(text: str) -> str:
    """lstrip_blocks: drop whitespace from line start up to a block tag."""
    if text and _LSTRIP_RE.fullmatch(text):
        # Only whitespace after the last newline -> line-leading indent
        # before a block tag: lstrip_blocks drops it.
        newline_idx = text.rfind("\n")
        return text[: newline_idx + 1] if newline_idx >= 0 else ""
    return text


def _tokenize_subset(template: str) -> list:
    """Tokenize with Jinja trim_blocks + lstrip_blocks semantics.

    - lstrip_blocks: whitespace from line start to a BLOCK tag is dropped
      (only when nothing but whitespace precedes the tag on that line).
      Variable tags ({{ ... }}) keep their surrounding whitespace.
    - trim_blocks: the first newline directly after a block tag is dropped.
    """
    tokens: list = []
    pos = 0
    for match in _TAG_RE.finditer(template):
        raw = match.group(0)
        between = template[pos:match.start()]
        if raw.startswith("{{"):
            var_expr = _VAR_RE.match(raw)
            if var_expr is None:
                raise _RenderError(f"unsupported variable tag: {raw!r}")
            if between:
                tokens.append(("text", between))
            tokens.append(("var", var_expr.group(1)))
        else:
            block = _BLOCK_RE.match(raw)
            if block is None:
                raise _RenderError(f"unsupported jinja statement: {raw!r}")
            keyword, argument = block.group(1), block.group(2).strip()
            if keyword in ("for", "if") and not argument:
                raise _RenderError(f"jinja statement without argument: {raw!r}")
            between = _lstrip_line(between)
            if between:
                tokens.append(("text", between))
            tokens.append(("block", keyword, argument))
        pos = match.end()
    if template[pos:]:
        tokens.append(("text", template[pos:]))
    # trim_blocks: drop the one newline directly after each block tag.
    trimmed: list = []
    drop_next_newline = False
    for token in tokens:
        if token[0] == "block":
            trimmed.append(token)
            drop_next_newline = True
        elif token[0] == "var":
            trimmed.append(token)
            drop_next_newline = False
        else:
            body = token[1]
            if drop_next_newline and body.startswith("\n"):
                body = body[1:]
            drop_next_newline = False
            if body:
                trimmed.append(("text", body))
    return trimmed


def _parse_subset(tokens: list, pos: int, stops: tuple) -> tuple:
    """Build a nested node list; returns (nodes, next_index)."""
    nodes: list = []
    while pos < len(tokens):
        token = tokens[pos]
        if token[0] == "block" and token[1] in stops:
            return nodes, pos
        pos += 1
        if token[0] == "text":
            nodes.append(("text", token[1]))
        elif token[0] == "var":
            nodes.append(("var", token[1]))
        elif token[1] == "for":
            match = re.fullmatch(r"(\w+)\s+in\s+(.+)", token[2])
            if match is None:
                raise _RenderError(f"unsupported for statement: {token[2]!r}")
            body, after = _parse_subset(tokens, pos, ("endfor",))
            if after >= len(tokens) or tokens[after][1] != "endfor":
                raise _RenderError("for statement without endfor")
            nodes.append(("for", match.group(1), match.group(2), body))
            pos = after + 1
        elif token[1] == "if":
            body, after = _parse_subset(tokens, pos, ("else", "endif"))
            keyword = tokens[after][1] if after < len(tokens) else "endif"
            orelse: list = []
            if keyword == "else":
                orelse, after = _parse_subset(tokens, after + 1, ("endif",))
                keyword = tokens[after][1]
            if keyword != "endif":
                raise _RenderError("if statement without endif")
            nodes.append(("if", token[2], body, orelse))
            pos = after + 1
        else:
            raise _RenderError(f"unexpected jinja statement: {token!r}")
    if stops:
        raise _RenderError(f"missing block end: {', '.join(stops)}")
    return nodes, pos


def _resolve_path(path: str, scopes: list, missing_ok: bool = False):
    """Dotted-path lookup across the scope stack (dicts/attributes)."""
    parts = path.split(".")
    value = _MISSING
    for scope in reversed(scopes):
        if parts[0] in scope:
            value = scope[parts[0]]
            break
    for part in parts[1:]:
        if value is _MISSING:
            break
        if isinstance(value, dict):
            value = value.get(part, _MISSING)
        elif isinstance(value, (list, tuple)) and part.isdigit():
            index = int(part)
            value = value[index] if index < len(value) else _MISSING
        else:
            value = getattr(value, part, _MISSING)
    if value is _MISSING and not missing_ok:
        raise _RenderError(f"undefined context value: {path}")
    return value


def _format_value(value) -> str:
    if value is None:
        return ""
    return str(value)


def _emit_subset(nodes: list, scopes: list, out: list) -> None:
    for node in nodes:
        kind = node[0]
        if kind == "text":
            out.append(node[1])
        elif kind == "var":
            out.append(_format_value(_resolve_path(node[1], scopes)))
        elif kind == "if":
            condition = _resolve_path(node[1], scopes, missing_ok=True)
            branch = node[2] if condition is not _MISSING and condition \
                else node[3]
            _emit_subset(branch, scopes, out)
        else:  # for
            items = _resolve_path(node[2], scopes)
            if not isinstance(items, (list, tuple)):
                raise _RenderError(f"cannot iterate over {node[2]}")
            for index, item in enumerate(items):
                scopes.append({
                    node[1]: item,
                    "loop": {"index": index + 1, "index0": index},
                })
                _emit_subset(node[3], scopes, out)
                scopes.pop()


def _render_jinja_subset(template: str, context: dict) -> str:
    """Fallback engine: renders the bundled template subset deterministically."""
    tokens = _tokenize_subset(template)
    nodes, _ = _parse_subset(tokens, 0, ())
    out: list = []
    _emit_subset(nodes, [dict(context)], out)
    return "".join(out)


# --------------------------------------------------------------------------
# Bundle extraction (AST literal extraction - no exec)
# --------------------------------------------------------------------------

def _extract_jinja2_templates(content: str) -> dict[str, str]:
    """Extract the JINJA2_TEMPLATES string dict from template content.

    AST literal extraction keeps the generator from executing arbitrary
    template/override code. Only plain ``{path: "...jinja..."}`` constant
    dictionaries qualify; anything else yields {} (caller falls back to the
    level 0 core default bundle).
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


def _resolve_bundle(template_id: str | None = None,
                    tenant_id=None, workspace_id=None,
                    project_id=None) -> dict:
    """Resolve a tpl-infrastructure bundle through the cascade (12.3.2).

    Returns {content_info, templates}. When the resolved (possibly
    overridden) content carries no extractable bundle, the level 0 core
    default bundle is used (overrides must not break generation).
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
            raise InfrastructureGenerationError(
                f"{TEMPLATE_ID} bundle misses file templates: "
                f"{sorted(missing.difference(default_templates))}"
            )
        for path, template in default_templates.items():
            templates.setdefault(path, template)
        bundle_source = "core_default_fallback"
    return {"resolved": resolved, "templates": templates,
            "bundle_source": bundle_source}


# --------------------------------------------------------------------------
# Ebene 2 node normalization (datenmodell / design / modul nodes)
# --------------------------------------------------------------------------

_ASCII_MAP = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
              "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"}

# konzept 12.4 Layer 0: field classification happens at design time in the
# datenmodell. The generator marks PII-suspicious attribute names; explicit
# "pii": true/false flags on dict attributes win.
_PII_MARKERS = (
    "email", "mail", "username", "vorname", "nachname", "first_name",
    "last_name", "name", "telefon", "phone", "adresse", "address",
    "geburtsdatum", "birth", "foto", "avatar", "bio", "profil",
)
_SPECIAL_MARKERS = (
    "iban", "steuer", "sozial", "gesundheit", "health", "krank",
    "religion", "passport", "biometri", "genet", "straf",
)


def node_data(node) -> dict:
    """data payload of a storage node (objekt) dict, {}-tolerant."""
    return dict((node or {}).get("data") or {})


def node_id(node) -> str:
    return str((node or {}).get("id") or "")


def node_title(node) -> str:
    return str((node or {}).get("title") or "")


def node_type(node) -> str:
    return str((node or {}).get("type") or (node or {}).get("type_") or "")


def _ascii_lower(text: str) -> str:
    lowered = "".join(_ASCII_MAP.get(char, char) for char in text)
    return lowered.lower()


def slugify(text: str, fallback: str) -> str:
    """ASCII slug for module/service/identifier names (a-z0-9_ only)."""
    slug = _ascii_lower(str(text or ""))
    slug = re.sub(r"[^a-z0-9_]+", "_", slug).strip("_")
    slug = re.sub(r"_{2,}", "_", slug)
    if not slug:
        return fallback
    if slug[0].isdigit():
        slug = f"m{slug}"
    return slug


def _pascal(text: str) -> str:
    parts = re.split(r"[^a-zA-Z0-9]+", _ascii_lower(str(text or "")))
    return "".join(part[:1].upper() + part[1:] for part in parts if part)


def _snake(text: str) -> str:
    return slugify(text, "entity")


def _is_pii_attribute(column: str, explicit) -> bool:
    if explicit is not None:
        return bool(explicit)
    lowered = _ascii_lower(column)
    return any(marker in lowered for marker in _PII_MARKERS) or \
        _is_special_attribute(column)


def _is_special_attribute(column: str) -> bool:
    lowered = _ascii_lower(column)
    return any(marker in lowered for marker in _SPECIAL_MARKERS)


def _normalise_entities(datenmodell_node) -> tuple[list[dict], list[str]]:
    """Build the per-entity render context from the datenmodell node.

    Entity attribute entries may be plain strings (blueprint shape:
    {"name": ..., "attribute": [...]}) or dicts with an explicit
    "pii": true/false classification flag.
    """
    data = node_data(datenmodell_node)
    raw_entities = data.get("entitaeten") or data.get("entities") or []
    if not raw_entities:
        raise InfrastructureGenerationError(
            "datenmodell node carries no 'entitaeten' - cannot derive "
            "repository ports (konzept v009 12.1.1 section 2.2)"
        )
    entities: list[dict] = []
    for raw in raw_entities:
        raw_dict = raw if isinstance(raw, dict) else {"name": str(raw)}
        name_raw = str(raw_dict.get("name") or "").strip()
        if not name_raw:
            raise InfrastructureGenerationError("entity without a name")
        name = _pascal(name_raw)
        attribute_rows = (raw_dict.get("attribute") or raw_dict.get("attributes")
                          or raw_dict.get("columns") or [])
        columns: list[str] = []
        pii_fields: list[str] = []
        has_special = False
        for attribute in attribute_rows:
            if isinstance(attribute, dict):
                column = str(attribute.get("name")
                             or attribute.get("column") or "").strip()
                explicit = attribute.get("pii")
            else:
                column = str(attribute).strip()
                explicit = None
            if not column:
                continue
            columns.append(column)
            if _is_pii_attribute(column, explicit):
                pii_fields.append(column)
                if _is_special_attribute(column):
                    has_special = True
        if pii_fields:
            pii_class = "special_category" if has_special else "personal"
            pii_tuple = "(" + ", ".join(f'"{field}"' for field in pii_fields) + ")"
            pii_list = ", ".join(pii_fields)
        else:
            pii_class = "none"
            pii_tuple = "()"
            pii_list = ""
        entities.append({
            "name": name,
            "table": _snake(name_raw),
            "abc_name": f"Abstract{name}Repository",
            "repository_name": f"{name}Repository",
            "event_prefix": _snake(name_raw),
            "columns": columns,
            "columns_sql": ", ".join(columns),
            "pii_class": pii_class,
            "pii_tuple": pii_tuple,
            "pii_fields": pii_list,
            "has_pii": bool(pii_fields),
        })
    return entities, [entity["name"] for entity in entities]


def _normalise_services(sources: list) -> list[dict]:
    """External services (design/modul data) -> render context entries."""
    services: list[dict] = []
    for raw in sources:
        if isinstance(raw, dict):
            name_raw = str(raw.get("name") or raw.get("service")
                           or raw.get("dienst") or "").strip()
            url = str(raw.get("url") or raw.get("base_url") or "").strip()
        else:
            text = str(raw).strip()
            url = text if text.lower().startswith("http") else ""
            name_raw = text
        if not name_raw and not url:
            continue
        services.append({
            "name": slugify(name_raw, "external_service"),
            "base_url": url,
        })
    return services


def _build_context(datenmodell_node, design_node, modul_node,
                   template_version: str, bundle_source: str) -> dict:
    """Assemble the render context from the Ebene 2 artifacts."""
    entities, entity_names = _normalise_entities(datenmodell_node)
    design_data = node_data(design_node)
    modul_data = node_data(modul_node)
    module_name = str(
        modul_data.get("module_name") or design_data.get("module_name") or ""
    ).strip() or slugify(node_title(modul_node), "generated_module")

    raw_services = (design_data.get("services")
                    or design_data.get("externe_services")
                    or design_data.get("external_services")
                    or modul_data.get("services")
                    or modul_data.get("externe_services") or [])
    services = _normalise_services(raw_services)

    cache_backend = str(design_data.get("cache_backend")
                        or modul_data.get("cache_backend") or "redis")
    context = {
        "module_name": module_name,
        "module_title": node_title(modul_node) or node_title(design_node)
        or module_name,
        "template_version": template_version,
        "bundle_source": bundle_source,
        "entities": entities,
        "entity_names": entity_names,
        "cache": {
            "backend": cache_backend,
            "client_name": f"{cache_backend.capitalize()}CacheClient",
            "ttl_seconds": int(design_data.get("cache_ttl_seconds")
                               or modul_data.get("cache_ttl_seconds") or 300),
        },
        "external": {
            "services": services,
            "service_names": [service["name"] for service in services],
            "timeout_seconds": int(design_data.get("external_timeout_seconds")
                                   or 10),
            "max_retries": int(design_data.get("external_max_retries") or 3),
        },
    }
    return context


def _validate_generated(path: str, code: str) -> None:
    try:
        ast.parse(code)
    except SyntaxError as error:
        raise InfrastructureGenerationError(
            f"generated {path} is not valid Python: {error.msg}"
        ) from error


# --------------------------------------------------------------------------
# Public generator API
# --------------------------------------------------------------------------

def generate_infrastructure(datenmodell_node, design_node, modul_node,
                            *, tenant_id=None, workspace_id=None,
                            project_id=None,
                            template_id: str | None = None) -> dict:
    """Generate the Infrastructure Layer modules for one generated module.

    konzept v009 12.1.1 section 2.3 + 12.3.1 #6: renders the resolved
    tpl-infrastructure Jinja2 bundle into src/infrastructure/db_repos.py
    (DB adapters implementing the Domain repository ports, imported FIRST),
    src/infrastructure/cache.py and src/infrastructure/external.py. Layer 0
    (PII vault, audit trail) and Layer 3 (telemetry) hooks are embedded.

    Returns {files, code, template, trace, komponenten}.
    """
    if datenmodell_node is None:
        raise InfrastructureGenerationError(
            "datenmodell_node is required (repository ports derive from it)"
        )
    bundle = _resolve_bundle(template_id=template_id, tenant_id=tenant_id,
                             workspace_id=workspace_id, project_id=project_id)
    resolved = bundle["resolved"]
    context = _build_context(
        datenmodell_node, design_node, modul_node,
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

    repos = {
        entity["name"]: {
            "port": entity["abc_name"],
            "repo": entity["repository_name"],
            "infra_module": "db_repos",
        }
        for entity in context["entities"]
    }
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
            "datenmodell": node_id(datenmodell_node),
            "design": node_id(design_node),
            "modul": node_id(modul_node),
            "konzept": "v009 12.1.1 (Infrastructure Layer) + 12.3.1 #6",
            "kanban": "t_9626c91a",
            "layer0_hooks": ["pii_vault", "audit_trail"],
            "layer3_hooks": ["telemetry_hook"],
        },
        "komponenten": {
            "module_name": context["module_name"],
            "entities": context["entity_names"],
            "repos": repos,
            "pii_entities": [entity["name"] for entity in context["entities"]
                             if entity["has_pii"]],
            "pii_classifications": {entity["name"]: entity["pii_class"]
                                    for entity in context["entities"]},
            "cache": dict(context["cache"]),
            "external_services": context["external"]["service_names"],
        },
    }
