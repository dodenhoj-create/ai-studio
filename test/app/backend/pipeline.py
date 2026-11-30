# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Agent-native code generation pipeline (konzept v009 12.1.1 + 12.6).

Minimal composition entry point: ONE call runs all 7 generators over a
coherent Ebene-2 node set (datenmodell, prozess, entscheidungstabelle,
design, modul) and normalizes their outputs into one artifact file map.

    domain          -> generators/domain_generator.py          (tpl-domain)
    infrastructure  -> generators/infrastructure_generator.py  (tpl-infrastructure)
    interface       -> generators/interface_generator.py       (tpl-interface)
    compliance      -> generators/compliance_generator.py      (tpl-layer0-compliance)
    agent_interface -> generators/agent_interface_generator.py (tpl-layer1-interface)
    deploy          -> generators/deploy_generator.py          (tpl-layer2-deploy)
    operate         -> generators/operate_generator.py         (tpl-layer3-operate)

All stages resolve their template through the template_override cascade
(scope kwargs tenant_id / workspace_id / project_id). With ``out_dir``
the merged artifact file map is written below that root (relative paths
preserved). This mirrors konzept 12.6: the Ebene-2 ``code`` step
compiles the business logic together with the lifecycle templates.
ASCII-only module per project convention.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .generators import (
    agent_interface_generator,
    compliance_generator,
    deploy_generator,
    domain_generator,
    infrastructure_generator,
    interface_generator,
    operate_generator,
)

STAGE_NAMES = (
    "domain",
    "infrastructure",
    "interface",
    "compliance",
    "agent_interface",
    "deploy",
    "operate",
)

PIPELINE_TEMPLATE_IDS = {
    "domain": domain_generator.TEMPLATE_ID,
    "infrastructure": infrastructure_generator.TEMPLATE_ID,
    "interface": interface_generator.TEMPLATE_ID,
    "compliance": compliance_generator.TEMPLATE_ID,
    "agent_interface": agent_interface_generator.TEMPLATE_ID,
    "deploy": deploy_generator.TEMPLATE_ID,
    "operate": operate_generator.TEMPLATE_ID,
}


def _stage_files(result: Any) -> dict[str, str]:
    """Normalize one generator result into {rel_path: file_content}."""
    if not isinstance(result, dict):
        return {}
    files = result.get("files")
    if isinstance(files, list):
        return {
            str(entry.get("pfad") or ""): str(entry.get("code") or "")
            for entry in files if isinstance(entry, dict)
        }
    if isinstance(files, dict):
        return {str(key): str(value) for key, value in files.items()}
    # Generators returning a plain {rel_path: content} mapping (tpl-domain,
    # tpl-interface, tpl-layer1-interface): every key that carries a path.
    return {
        str(key): str(value)
        for key, value in result.items()
        if isinstance(value, str) and "/" in key
    }


def run_pipeline(
    datenmodell_node,
    prozess_node,
    entscheidungstabelle_node,
    design_node,
    modul_node,
    *,
    tenant_id=None,
    workspace_id=None,
    project_id=None,
    out_dir=None,
) -> dict:
    """Run all 7 agent-native generators over the Ebene-2 node set.

    Returns ``{"template_ids", "stages", "files", "odds"}``:

    - ``stages``:   stage name -> raw generator result (trace, templates,
                    ODDS, komponenten, ...),
    - ``files``:    merged ``{rel_path: file_content}`` artifact map,
    - ``odds``:     the validated ODDS result of the deploy stage,
    - ``template_ids``: the template id each stage resolves (12.3.1).

    Raises ValueError when the mandatory Ebene-2 nodes are missing.
    """
    missing = [
        name
        for name, node in (
            ("datenmodell_node", datenmodell_node),
            ("prozess_node", prozess_node),
            ("entscheidungstabelle_node", entscheidungstabelle_node),
            ("design_node", design_node),
            ("modul_node", modul_node),
        )
        if node is None
    ]
    if missing:
        raise ValueError(
            "run_pipeline requires a coherent Ebene-2 node set, missing: "
            + ", ".join(missing))
    scope = {
        "tenant_id": tenant_id,
        "workspace_id": workspace_id,
        "project_id": project_id,
    }
    stages: dict[str, Any] = {
        "domain": domain_generator.generate_domain(
            datenmodell_node, prozess_node, entscheidungstabelle_node,
            **scope),
        "infrastructure": infrastructure_generator.generate_infrastructure(
            datenmodell_node, design_node, modul_node, **scope),
        "interface": interface_generator.generate_interface(
            datenmodell_node, prozess_node, modul_node, **scope),
        "compliance": compliance_generator.generate_compliance(
            datenmodell_node, **scope),
        "agent_interface": agent_interface_generator.generate_agent_interface(
            datenmodell_node, prozess_node, **scope),
        "deploy": deploy_generator.generate_deploy(
            modul_node, design_node, **scope),
        "operate": operate_generator.generate_operate(
            modul_node, design_node, **scope),
    }
    files: dict[str, str] = {}
    for stage_name in STAGE_NAMES:
        for rel_path, content in _stage_files(stages[stage_name]).items():
            if rel_path:
                files[rel_path] = content
    if out_dir is not None:
        root = Path(out_dir)
        for rel_path, content in files.items():
            target = root.joinpath(*rel_path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    odds_result = stages["deploy"].get("odds")
    return {
        "template_ids": dict(PIPELINE_TEMPLATE_IDS),
        "stages": stages,
        "files": files,
        "odds": odds_result,
    }
