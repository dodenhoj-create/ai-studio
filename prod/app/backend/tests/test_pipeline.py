# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: code generator pipeline assembling all 7 templates.

Konzept v009 13_agent_native_software.md s12.6 (Integration 3-Ebenen-Modell)
+ Kanban task t_8a1a86a1:

1. ``assemble_artifact`` calls all 7 generators in konzept order
   (domain, infrastructure, interface, compliance, agent interface,
   deploy, operate).
2. The output carries all seven layer directories:
   ``src/domain/``, ``src/infrastructure/``, ``src/interface/``,
   ``src/compliance/``, ``src/agent/``, ``src/deploy/``, ``src/operate/``
   plus the integration glue: ``app.py`` (FastAPI composition root with
   DI wiring), ``requirements.txt``, the ``__init__.py`` package
   structure, the domain/infrastructure facades, the julyve
   host-runtime shim and the ODDS manifest.
3. ``compliance_check`` reports all layers ok (Quality Seal Gate input,
   konzept 12.6) - strict no-I/O domain, floor markers, ODDS validated.
4. Every generated ``.py`` file compiles under ``py_compile``.
5. The assembled artifact imports at runtime: ``import app`` builds the
   agent-native FastAPI app and the DI container resolves the
   infrastructure adapter into the domain use case.

ASCII-only file per project convention.
"""
from __future__ import annotations

import json
import py_compile
import subprocess
import sys
from pathlib import Path

import pytest

from backend import template_override
from backend import template_registry
from backend.generators import pipeline

TENANT_ID = "tenant-pipeline-test"
WORKSPACE_ID = "ws-pipeline-test"
PROJECT_ID = "project-pipeline-test"

Odds_MANIFEST = "src/deploy/odds_manifest.json"

# ---------------------------------------------------------------- nodes

DATENMODELL_NODE = {
    "id": "n-dm-pipeline",
    "type": "datenmodell",
    "name": "Kundenverwaltung Datenmodell",
    "pii_classification": "personal",
    "data": {
        "module_name": "kundenverwaltung",
        "artifact_id": "urn:julyve:eam:artefakt:kundenverwaltung",
        # domain/infrastructure convention (entitaeten + attribute) ...
        "entitaeten": [
            {"name": "Kunden", "attribute": ["id", "name", "email"]},
        ],
        # ... and interface/agent convention (entities + felder)
        "entities": [
            {"name": "Kunden", "felder": ["id", "name", "email"]},
        ],
        "pii_fields": ["email"],
        "beziehungen": [{"von": "Kunden", "nach": "Kunden", "typ": "1:n"}],
        "retention_days": 730,
    },
}

PROZESS_NODE = {
    "id": "n-pr-pipeline",
    "type": "prozess",
    "name": "Kundenverwaltung",
    "data": {
        "service": "kundenverwaltung_service",
        "aktionen": [
            {"name": "pruefen"},
            {"name": "anlegen", "entity": True},
        ],
    },
}

ENTSCHEIDUNGSTABELLE_NODE = {
    "id": "n-et-pipeline",
    "type": "entscheidungstabelle",
    "name": "Kundenentscheidung",
    "parent": "n-pr-pipeline",
    "data": {
        "bedingungen": [{"name": "bonitaet"}],
        "aktionen": [{"name": "kredit_vergeben"}],
        "regeln": [
            {"id": "R1",
             "bedingungen": {"bonitaet": "j"},
             "aktionen": {"kredit_vergeben": "j"}},
        ],
    },
}

MODUL_NODE = {
    "id": "n-md-pipeline",
    "type": "modul",
    "name": "Kundenverwaltung",
    "data": {
        "module_name": "kundenverwaltung",
        "ui": False,
        "odds": {
            "execution_model": "stateless_service",
            "instances": {"min": 1, "max": 5},
        },
        "dependencies": [
            {"name": "Auth-Service",
             "base_url": "http://auth.internal:8080",
             "criticality": "critical", "status": "up"},
        ],
        "sbom": [{"name": "urllib3", "version": "2.0.7"}],
        "cve_feed": [],
    },
}

DESIGN_NODE = {
    "id": "n-ds-pipeline",
    "type": "design",
    "name": "Architektur (Docker-Compose)",
    "data": {
        "module_name": "kundenverwaltung",
        "cache_backend": "redis",
        "cache_ttl_seconds": 600,
        "external_timeout_seconds": 8,
        "external_max_retries": 2,
        "services": [
            {"name": "Dsgvo-Scanner",
             "base_url": "https://scanner.julyve.internal"},
        ],
        "odds": {"required_jurisdiction": ["EU-CENTRAL-1"]},
    },
}

EXPECTED_LAYER_DIRS = (
    "domain", "infrastructure", "interface",
    "compliance", "agent", "deploy", "operate",
)

EXPECTED_TRACE = (
    ("1_domain", "tpl-domain"),
    ("2_infrastructure", "tpl-infrastructure"),
    ("3_interface", "tpl-interface"),
    ("4_compliance", "tpl-layer0-compliance"),
    ("5_agent_interface", "tpl-layer1-interface"),
    ("6_deploy", "tpl-layer2-deploy"),
    ("7_operate", "tpl-layer3-operate"),
)


@pytest.fixture(autouse=True)
def _fresh_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    template_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    template_override.clear_overrides()


def _run(tmp_path: Path) -> tuple:
    out_dir = tmp_path / "artifact"
    result = pipeline.assemble_artifact(
        DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
        MODUL_NODE, DESIGN_NODE,
        tenant_id=TENANT_ID, workspace_id=WORKSPACE_ID,
        project_id=PROJECT_ID, out_dir=str(out_dir))
    return result, out_dir


# --------------------------------------------- 1: all 7 generators called

def test_pipeline_calls_all_seven_generators_in_order(tmp_path, monkeypatch):
    reihenfolge = []
    for name in ("generate_domain", "generate_infrastructure",
                 "generate_interface", "generate_compliance",
                 "generate_agent_interface", "generate_deploy",
                 "generate_operate"):
        original = getattr(pipeline, name)

        def spion(*args, _original=original, _name=name, **kwargs):
            reihenfolge.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(pipeline, name, spion)

    res, _out = _run(tmp_path)
    assert reihenfolge == [
        "generate_domain", "generate_infrastructure",
        "generate_interface", "generate_compliance",
        "generate_agent_interface", "generate_deploy",
        "generate_operate"]
    assert res["compliance_check"]["all_ok"] is True


# ------------------------------------------------- 2: artifact layout

def test_output_has_all_seven_layer_directories(tmp_path):
    res, out = _run(tmp_path)
    for layer in EXPECTED_LAYER_DIRS:
        verzeichnis = out / "src" / layer
        assert verzeichnis.is_dir(), f"missing src/{layer}/"
        assert any(verzeichnis.glob("*.py")), f"src/{layer}/ is empty"
    kerndateien = (
        "src/domain/entities.py", "src/domain/services.py",
        "src/domain/rules.py", "src/domain/ports.py",
        "src/infrastructure/db_repos.py", "src/infrastructure/cache.py",
        "src/infrastructure/external.py",
        "src/interface/api.py", "src/interface/wiring.py",
        "src/interface/agent_router.py",
        "src/compliance/pii_vault.py", "src/compliance/audit_logger.py",
        "src/compliance/consent_enforcer.py",
        "src/compliance/retention_worker.py",
        "src/compliance/ai_act_metadata.py", "src/compliance/iso_labels.py",
        "src/agent/self_router.py", "src/agent/intent_router.py",
        "src/agent/dry_run.py", "src/agent/errors.py", "src/agent/a2a.py",
        "src/deploy/odds_emitter.py", "src/deploy/idempotency.py",
        "src/deploy/approval_gate.py", "src/deploy/rollback.py",
        "src/deploy/adapters.py",
        "src/operate/state_router.py", "src/operate/backup_router.py",
        "src/operate/heal_router.py", "src/operate/update_router.py",
        "src/operate/cve_monitor.py", "src/operate/capacity.py",
    )
    for rel in kerndateien:
        assert rel in res["files"], f"{rel} not generated"
        assert (out / rel).is_file()
    # integration facades + glue + __init__ structure
    glue = (
        "app.py", "requirements.txt",
        "src/__init__.py", "src/domain/__init__.py",
        "src/infrastructure/__init__.py", "src/interface/__init__.py",
        "src/compliance/__init__.py", "src/agent/__init__.py",
        "src/deploy/__init__.py", "src/operate/__init__.py",
        "src/domain/kundenverwaltung.py",
        "src/infrastructure/kundenverwaltung.py",
        "julyve/__init__.py", "julyve/compliance/decorators.py",
        "julyve/runtime/telemetry.py", Odds_MANIFEST,
    )
    for rel in glue:
        assert rel in res["files"], f"{rel} not generated"
        assert (out / rel).is_file()
    assert res["files"] == sorted(res["files"])


# ------------------------------------------------- 3: app.py DI wiring

def test_app_py_wires_the_di_composition_root(tmp_path):
    res, out = _run(tmp_path)
    app_py = (out / "app.py").read_text(encoding="utf-8")
    # DI container wiring (Infrastructure -> Domain, konzept 12.1.1 #3)
    assert "from src.interface.wiring import get_service" in app_py
    assert "app.state.get_service = get_service" in app_py
    # all four layer surfaces mounted into ONE app (konzept 12.6)
    assert "_create_interface_app()" in app_py      # interface layer
    assert "mount_agent_interface(app)" in app_py   # layer 1 /_agent
    assert "build_agent_router()" in app_py         # layer 2 /_agent/deploy
    assert "_mount_operate_routers(app)" in app_py  # layer 3 /_agent/...
    assert "uvicorn.run(app" in app_py


def test_assembled_artifact_imports_and_di_resolves(tmp_path):
    res, out = _run(tmp_path)
    probe = (
        "import app as entry\n"
        "assert entry.app is not None and entry.app.title\n"
        "schema = entry.app.openapi()\n"
        "agent_paths = [p for p in schema['paths'] if '/_agent' in p]\n"
        "assert '/_agent/self' in agent_paths, agent_paths\n"
        "assert '/_agent/intent' in agent_paths, agent_paths\n"
        "assert '/_agent/deploy/prepare' in agent_paths, agent_paths\n"
        "assert '/_agent/state' in agent_paths, agent_paths\n"
        "from src.interface.wiring import get_service\n"
        "assert entry.app.state.get_service is get_service\n"
        "service = get_service()\n"
        "assert service is not None\n"
        "from src.domain.kundenverwaltung import (Kunden, "
        "KundenRepositoryPort, KundenverwaltungService)\n"
        "from src.infrastructure.kundenverwaltung import KundenRepository\n"
        "assert isinstance(KundenRepository(), KundenRepositoryPort)\n"
        "import asyncio\n"
        "entscheidung = asyncio.new_event_loop().run_until_complete("
        "service.ausfuehren({'bonitaet': 'j'}))\n"
        "assert entscheidung['entscheidung']['regel_id'] == 'R1'\n"
        "print('runtime-ok')\n"
    )
    ergebnis = subprocess.run(
        [sys.executable, "-c", probe], cwd=str(out),
        capture_output=True, text=True, timeout=180)
    assert ergebnis.returncode == 0, ergebnis.stderr
    assert "runtime-ok" in ergebnis.stdout


# ------------------------------------------------- 4: compliance_check

def test_compliance_check_all_ok(tmp_path):
    res, _out = _run(tmp_path)
    pruefung = res["compliance_check"]
    assert pruefung["all_ok"] is True
    assert set(pruefung["layers"]) == {step for step, _t in EXPECTED_TRACE}
    for schritt, eintrag in pruefung["layers"].items():
        assert eintrag["ok"] is True, f"{schritt} failed: {eintrag}"
        assert eintrag["compiles"] is True
    assert pruefung["layers"]["1_domain"]["no_io_strict"] is True
    assert pruefung["layers"]["4_compliance"]["pii_classification"] \
        == "personal"
    assert pruefung["layers"]["5_agent_interface"][
        "self_description_has_compliance_status"] is True
    deploy = pruefung["layers"]["6_deploy"]
    assert deploy["floor_markers_present"] is True
    assert deploy["odds_validated"] is True
    assert deploy["odds_violations"] == []
    assert deploy["odds_manifest"] is True
    assert pruefung["compliance_floor_ensured"] is True
    assert pruefung["odds_schema_version"] == "julyve.odds/v1"
    assert pruefung["artifact_ref"].startswith("urn:julyve:eam:artifact:")
    assert pruefung["assembly_problems"] == []


# ------------------------------------------------- 5: ODDS manifest

def test_odds_manifest_generated(tmp_path):
    res, out = _run(tmp_path)
    manifest_pfad = out / Odds_MANIFEST
    assert Odds_MANIFEST in res["files"]
    manifest = json.loads(manifest_pfad.read_text(encoding="utf-8"))
    assert manifest["odds_schema_version"] == "julyve.odds/v1"
    assert manifest["validated"] is True
    assert manifest["violations"] == []
    assert manifest["hash"]
    assert manifest["artifact_ref"].startswith("urn:julyve:eam:artifact:")
    # Ebene 2 -> Ebene 0 hand-off through the DeploymentInstance bridge
    assert manifest["deployment_instance_created"] is True
    assert manifest["konzept"].startswith("v009 13_agent_native_software")


# ------------------------------------------------- 6: py_compile all

def test_every_generated_py_file_compiles(tmp_path):
    res, out = _run(tmp_path)
    gezaehlt = 0
    for datei in sorted(out.rglob("*.py")):
        py_compile.compile(str(datei), doraise=True)
        gezaehlt += 1
    # 7 layers (27 core modules) + facades + glue + shim + inits
    assert gezaehlt >= 40, f"only {gezaehlt} python files generated"
    assert gezaehlt == sum(1 for rel in res["files"] if rel.endswith(".py"))


# ------------------------------------------------- 7: template trace

def test_template_trace_lists_all_seven_templates_in_order(tmp_path):
    res, _out = _run(tmp_path)
    spur = res["template_trace"]
    assert [(e["step"], e["template_id"]) for e in spur] == list(
        EXPECTED_TRACE)
    for eintrag in spur:
        assert eintrag["template_version"]
        assert eintrag["source_level"] in (0, 1, 2, 3)
        assert eintrag["source_level_name"]
        assert eintrag["compliance_floor"] in (True, False)
        assert eintrag["files"]
    # lifecycle floor templates are protected (konzept 12.3.2)
    for eintrag in spur:
        if eintrag["template_id"] in ("tpl-layer0-compliance",
                                      "tpl-layer2-deploy",
                                      "tpl-layer3-operate"):
            assert eintrag["compliance_floor"] is True


# ------------------------------------------------- 8: facade bridges

def test_facades_bridge_the_template_naming_gap(tmp_path):
    res, out = _run(tmp_path)
    domaene = (out / "src" / "domain" / "kundenverwaltung.py").read_text(
        encoding="utf-8")
    # interface/agent template imports name the port/service differently
    # than the domain template exports (konzept 12.6 integration glue)
    assert ("from src.domain.ports import AbstractKundenRepository "
            "as KundenRepositoryPort") in domaene
    assert ("from src.domain.services import KundenverwaltungUseCase "
            "as KundenverwaltungService") in domaene
    infra = (out / "src" / "infrastructure" / "kundenverwaltung.py").read_text(
        encoding="utf-8")
    assert "class KundenRepository(" in infra
    # DI completion: the abstract get/get_all bridge to load/list so the
    # adapter can be instantiated through the domain port
    assert "async def get(self, entity_id:" in infra
    assert "return self.load(entity_id)" in infra
    assert "async def get_all(self)" in infra
    assert "return self.list()" in infra


# ------------------------------------------------- 9: input validation

def test_invalid_ebene2_nodes_are_rejected(tmp_path):
    out_dir = str(tmp_path)
    with pytest.raises(ValueError):
        pipeline.assemble_artifact(
            None, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
            MODUL_NODE, DESIGN_NODE, out_dir=out_dir)
    with pytest.raises(ValueError):
        pipeline.assemble_artifact(
            DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
            MODUL_NODE, None, out_dir=out_dir)
    falsch = dict(DATENMODELL_NODE)
    falsch["type"] = "design"
    with pytest.raises(ValueError):
        pipeline.assemble_artifact(
            falsch, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
            MODUL_NODE, DESIGN_NODE, out_dir=out_dir)
    with pytest.raises(ValueError):
        pipeline.assemble_artifact(
            DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
            MODUL_NODE, DESIGN_NODE, out_dir=None)


# ------------------------------------------------- 10: requirements

def test_requirements_list_the_third_party_imports(tmp_path):
    res, out = _run(tmp_path)
    inhalt = (out / "requirements.txt").read_text(encoding="utf-8")
    zeilen = [z.strip() for z in inhalt.splitlines()
              if z.strip() and not z.startswith("#")]
    assert zeilen == ["fastapi", "pydantic", "uvicorn"]
    assert "requirements.txt" in res["files"]
