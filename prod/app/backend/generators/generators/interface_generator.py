# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Interface Layer code generator (konzept v009 12.1.1 + 12.3.1 #7).

``generate_interface(datenmodell_node, prozess_node, modul_node)`` renders
the ``tpl-interface`` default template (Jinja2 scaffolding, overrideable
through the template_override cascade) into the generated software package:

- ``src/interface/api.py``          FastAPI routers calling domain use cases
- ``src/interface/wiring.py``       DI container: injects Infrastructure
                                    adapters into the Domain use cases
- ``src/interface/agent_router.py`` tpl-layer1-interface inclusion: the
                                    /_agent/self and /_agent/intent routers
- ``src/interface/ui/App.tsx``      optional React component (only for
                                    full-stack modules, konzept 12.1.1 2.1)

The template carries one ``###-file: <path>`` section per target file;
each section is rendered as an independent Jinja2 template with a context
derived from the Ebene-2 nodes (``build_render_context``).

The strict dependency rule of konzept 12.1.1 is enforced by construction:

- api.py and agent_router.py import the Domain layer (use cases, entities)
  and never the Infrastructure layer directly.
- wiring.py is the only generated module that references Infrastructure:
  it implements the domain port with the infrastructure adapter and
  injects it into the use cases (dependency inversion).
- create_app() mounts the agent routers (/_agent/self, /_agent/intent)
  next to the domain routers automatically.

Rendering fails fast: every rendered ``.py`` section must compile, and
Jinja2 undefined variables raise ``InterfaceGenerationError``.

ASCII-only module per project convention.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from backend import template_override

__all__ = [
    "InterfaceGenerationError",
    "SECTION_MARKER",
    "TEMPLATE_ID",
    "build_render_context",
    "generate_interface",
    "split_sections",
]

TEMPLATE_ID = "tpl-interface"
SECTION_MARKER = "###-file: "


class InterfaceGenerationError(RuntimeError):
    """Raised when a tpl-interface section fails to render or compile."""


# --------------------------------------------------------------------------
# node helpers: tolerated inputs are plain knowledge-graph dicts with
# name/title/data keys (attribute-style nodes fall back to getattr).
# --------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ("" if value is None else str(value).strip())


def _node_data(node: Any) -> dict:
    """The ``data`` payload of a knowledge-graph node, {} when absent."""
    if isinstance(node, dict):
        data = node.get("data")
        return data if isinstance(data, dict) else {}
    data = getattr(node, "data", None)
    return data if isinstance(data, dict) else {}


def _node_name(node: Any) -> str:
    """Display name of a node (name, title, then data.name/data.title)."""
    if isinstance(node, dict):
        for key in ("name", "title"):
            if _clean(node.get(key)):
                return _clean(node.get(key))
        data = node.get("data")
        if isinstance(data, dict):
            for key in ("name", "title"):
                if _clean(data.get(key)):
                    return _clean(data.get(key))
        return ""
    for key in ("name", "title"):
        value = _clean(getattr(node, key, ""))
        if value:
            return value
    return ""


def _snake(name: str) -> str:
    """kebab/Pascal/spaced name -> python-identifier snake_case."""
    cleaned = re.sub(r"[^0-9A-Za-z]+", "_", name).strip("_").lower()
    return re.sub(r"_+", "_", cleaned) or "modul"


def _pascal(name: str) -> str:
    """kebab/spaced name -> PascalCase class name."""
    parts = re.findall(r"[0-9A-Za-z]+", name)
    return "".join(part[:1].upper() + part[1:] for part in parts) or "App"


# --------------------------------------------------------------------------
# template sections
# --------------------------------------------------------------------------


def split_sections(content: str) -> dict[str, str]:
    """Split the multi-file template into ``{rel_path: jinja2_section}``.

    The tpl-interface content starts with a Jinja2 comment banner that
    belongs to no file (dropped here); every ``###-file: <path>`` line at
    column 0 opens the section of one target file.
    """
    sections: dict[str, str] = {}
    current_path: str | None = None
    lines: list[str] = []
    for line in content.splitlines(keepends=True):
        if line.startswith(SECTION_MARKER):
            if current_path is not None:
                sections[current_path] = "".join(lines)
            current_path = line[len(SECTION_MARKER):].strip()
            lines = []
        elif current_path is not None:
            lines.append(line)
    if current_path is not None:
        sections[current_path] = "".join(lines)
    return sections


def _render_section(section: str, context: dict) -> str:
    """Render one section as an independent Jinja2 template."""
    try:
        import jinja2
    except ImportError as exc:  # pragma: no cover - guarded by requirements
        raise InterfaceGenerationError(
            "jinja2 is required to render tpl-interface scaffolding; add "
            "'jinja2>=3.1' to requirements.txt"
        ) from exc
    environment = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,
    )
    try:
        rendered = environment.from_string(section).render(**context)
    except jinja2.TemplateError as exc:
        raise InterfaceGenerationError(
            f"tpl-interface section failed to render: {exc}"
        ) from exc
    return rendered.strip("\n") + "\n"


# --------------------------------------------------------------------------
# render context from the Ebene-2 knowledge-graph artifacts
# --------------------------------------------------------------------------


def build_render_context(
    datenmodell_node: Any, prozess_node: Any, modul_node: Any
) -> dict:
    """Derive the Jinja2 context from datenmodell/prozess/modul nodes.

    Naming conventions (overridable via the nodes' data payloads):

    - module_name: snake_case of the modul node name (router prefix)
    - entities:    datenmodell ``data.entities`` names, PascalCased
    - port/repo:   ``{Entity}RepositoryPort`` / ``{Entity}Repository``,
                   overridable via datenmodell data keys ``port_class``,
                   ``repository_class``/``repo_class`` and ``infra_module``
    - service:     prozess ``data.service``/``data.use_case`` or
                   ``{Prozess}Service``
    - aktionen:    prozess ``data.aktionen`` (``data.actions`` fallback);
                   entries are names or dicts with name/method/path and
                   an optional ``entity`` flag; defaults to one action
                   derived from the prozess name.
    """
    daten_data = _node_data(datenmodell_node)
    prozess_data = _node_data(prozess_node)
    modul_data = _node_data(modul_node)

    module_title = _clean(_node_name(modul_node))
    module_name = _snake(module_title)

    raw_entities = daten_data.get("entities")
    if raw_entities is None:
        raw_entities = daten_data.get("entitaeten")
    if raw_entities is None:
        raw_entities = _clean(_node_name(datenmodell_node)) or "Entity"
    if isinstance(raw_entities, str):
        raw_entities = [raw_entities]
    entities: list[str] = []
    for raw in raw_entities:
        name = _clean(raw.get("name")) if isinstance(raw, dict) else _clean(raw)
        if name:
            entities.append(_pascal(name))
    if not entities:
        entities = ["Entity"]

    entity = entities[0]
    port = _clean(daten_data.get("port_class")) or f"{entity}RepositoryPort"
    repo = (
        _clean(daten_data.get("repository_class"))
        or _clean(daten_data.get("repo_class"))
        or f"{entity}Repository"
    )
    infra_module = _snake(_clean(daten_data.get("infra_module")) or module_name)

    prozess_name = _clean(_node_name(prozess_node))
    service = _clean(prozess_data.get("service")) or _clean(
        prozess_data.get("use_case")
    )
    if not service:
        service = f"{prozess_name or module_title or module_name} Service"
    service = _pascal(service)

    raw_actions = prozess_data.get("aktionen")
    if raw_actions is None:
        raw_actions = prozess_data.get("actions")
    if raw_actions is None:
        raw_actions = [{"name": prozess_name or module_name}]
    if isinstance(raw_actions, str):
        raw_actions = [raw_actions]

    actions: list[dict] = []
    entity_inputs: dict[str, str] = {}
    seen: set[str] = set()
    for raw in raw_actions:
        if isinstance(raw, dict):
            name = _snake(_clean(raw.get("name")) or _clean(raw.get("aktion")))
            method = (_clean(raw.get("method")) or _clean(raw.get("http")) or "POST").upper()
            path = _clean(raw.get("path")) or _clean(raw.get("endpoint")) or _clean(
                raw.get("pfad")
            )
            path = "/" + path.strip("/") if path else f"/{name}"
            entity_flag = raw.get("entity")
            if isinstance(entity_flag, str) and entity_flag.strip():
                action_entity = _pascal(entity_flag)
            elif entity_flag:
                action_entity = entity
            else:
                action_entity = None
        else:
            name = _snake(_clean(raw))
            method = "POST"
            path = f"/{name}"
            action_entity = None
        if not name or name in seen:
            continue
        seen.add(name)
        actions.append(
            {
                "name": name,
                "fn": name,
                "path": path,
                "method": method,
                "entity": action_entity,
            }
        )
        if action_entity:
            entity_inputs[name] = action_entity

    entity_imports: list[str] = []
    for entry in actions:
        if entry["entity"] and entry["entity"] not in entity_imports:
            entity_imports.append(entry["entity"])

    # JSON-safe capability map for the agent self-descriptor: drop None
    # values (json null would break the compiled Python module).
    capabilities = [
        {key: value for key, value in action.items() if value}
        for action in actions
    ]

    include_ui = bool(
        modul_data.get("ui")
        or modul_data.get("frontend")
        or modul_data.get("include_ui")
    )
    ui_component = f"{_pascal(module_title)}App"

    return {
        "module_name": module_name,
        "module_title": module_title or module_name,
        "entities": entities,
        "entity": entity,
        "port": port,
        "repo": repo,
        "infra_module": infra_module,
        "service": service,
        "actions": actions,
        "capabilities": capabilities,
        "entity_inputs": entity_inputs,
        "entity_imports": entity_imports,
        "include_ui": include_ui,
        "ui_component": ui_component,
    }


# --------------------------------------------------------------------------
# generation entry point
# --------------------------------------------------------------------------


def generate_interface(
    datenmodell_node: Any,
    prozess_node: Any,
    modul_node: Any,
    *,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
    out_dir: str | Path | None = None,
) -> dict[str, str]:
    """Generate the Interface Layer files for one module.

    Resolves ``tpl-interface`` through the template_override cascade
    (tenant/workspace/project scope optional), renders the ``###-file``
    sections with the node-derived context and returns
    ``{relative_path: file_content}``:

    - ``src/interface/api.py``          FastAPI routers (imports Domain only)
    - ``src/interface/wiring.py``       DI container (Infrastructure -> Domain)
    - ``src/interface/agent_router.py`` /_agent/self + /_agent/intent routers
    - ``src/interface/ui/App.tsx``      optional React component

    With ``out_dir`` the files are additionally written below that root
    (``<out_dir>/src/interface/...``). Every rendered ``.py`` file must
    compile, otherwise ``InterfaceGenerationError`` is raised.
    """
    context = build_render_context(datenmodell_node, prozess_node, modul_node)
    resolved = template_override.resolve_template(
        TEMPLATE_ID,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        project_id=project_id,
    )

    files: dict[str, str] = {}
    for rel_path, section in split_sections(resolved["content"]).items():
        rendered = _render_section(section, context).strip("\n")
        if not rendered.strip():
            continue  # e.g. the optional App.tsx section without a UI module
        if rel_path.endswith(".py"):
            try:
                compile(rendered + "\n", rel_path, "exec")
            except SyntaxError as exc:
                raise InterfaceGenerationError(
                    f"tpl-interface rendered invalid Python for {rel_path}: "
                    f"{exc.msg} (line {exc.lineno})"
                ) from exc
        files[rel_path] = rendered + "\n"

    if not files:
        raise InterfaceGenerationError(
            "tpl-interface resolved to no renderable sections"
        )

    if out_dir is not None:
        root = Path(out_dir)
        for rel_path, content in files.items():
            target = root.joinpath(*rel_path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    return files
