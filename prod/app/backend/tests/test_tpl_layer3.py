# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-layer3-operate template + operate generator (v009).

konzept v009 12.2.4 (Layer 3 - Agent-Operable runtime) + 12.3.1 #4
(tpl-layer3-operate template), Kanban task t_708be855.

Verified acceptance criteria:
1. tpl-layer3-operate registered as a lifecycle default template with
   compliance_floor=True and a Jinja2 bundle (state_router, backup_router,
   heal_router, update_router, cve_monitor, capacity).
2. generate_operate(modul_node) emits six standalone-importable Python
   modules under src/operate/.
3. GET /_agent/state returns config + health + dependencies (read-only,
   fully autonomous) and aggregates CVE + capacity signals.
4. POST /_agent/backup returns backup_id + restore_endpoint (autonomous);
   restore requires a human approval token.
5. POST /_agent/update/propose creates a proposal with status
   AWAITING_HUMAN_APPROVAL; approve requires a valid human approval
   token (2-phase commit) - agent tokens are rejected.
6. Self-healing proposals likewise land behind the 2-phase commit gate.
7. The CVE monitor returns proactive structured signals (SBOM matched
   against the configured feed, emitted to layer 1/0).
8. Capacity signals evaluate resource trends and scale recommendations.
9. Compliance floor enforced: an override that removes the state and
   backup endpoints is rejected; an override without the bundle falls
   back to the level 0 core default templates in generation.

ASCII-only file per project convention.
"""
from __future__ import annotations

import asyncio
import ast
import sys
import types

import pytest

from backend import policy_linter
from backend import template_override as tmpl_override
from backend import template_registry
from backend.generators import operate_generator as op_gen

STATE = "src/operate/state_router.py"
BACKUP = "src/operate/backup_router.py"
HEAL = "src/operate/heal_router.py"
UPDATE = "src/operate/update_router.py"
CVE = "src/operate/cve_monitor.py"
CAPACITY = "src/operate/capacity.py"
EXPECTED_PATHS = {STATE, BACKUP, HEAL, UPDATE, CVE, CAPACITY}

MODUL_NODE = {
    "id": "m-4713",
    "type": "modul",
    "title": "Kundenportal Backend",
    "data": {
        "module_name": "kundenportal",
        "dependencies": [
            {"name": "Auth-Service", "base_url": "http://auth.internal:8080",
             "criticality": "critical", "status": "up"},
            {"name": "Mailer-Dienst", "base_url": "http://mailer.internal:8080",
             "criticality": "normal", "status": "up"},
        ],
        "sbom": [
            {"name": "urllib3", "version": "2.0.7"},
            {"name": "julyve-runtime", "version": "1.0.0"},
        ],
        "cve_feed": [
            {"component": "urllib3", "cve_id": "CVE-2023-43804",
             "severity": "high", "fixed_in": "2.0.8"},
        ],
    },
}

MODUL_NODE_CLEAN = {
    "id": "m-4714",
    "type": "modul",
    "title": "Kundenportal Backend",
    "data": {
        "module_name": "kundenportal",
        "sbom": [{"name": "urllib3", "version": "2.0.7"}],
        "cve_feed": [],
    },
}

HUMAN_TOKEN = "jv-human-" + "0" * 23  # 32 chars, human-class prefix


@pytest.fixture(autouse=True)
def _fresh_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    tmpl_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    tmpl_override.clear_overrides()


# --------------------------------------------------------------------------
# execute the generated modules standalone (fastapi-free import surface)
# --------------------------------------------------------------------------

_GENERATED_MODULE_NAMES = (
    "src", "src.operate",
    "src.operate.cve_monitor", "src.operate.capacity",
    "src.operate.state_router", "src.operate.backup_router",
    "src.operate.update_router", "src.operate.heal_router",
)

_LOAD_ORDER = (CVE, CAPACITY, STATE, BACKUP, UPDATE, HEAL)


@pytest.fixture(autouse=True)
def _unload_generated_modules():
    """Keep generated src.operate.* imports out of other test modules."""
    yield
    for name in _GENERATED_MODULE_NAMES:
        sys.modules.pop(name, None)


def _load_generated(files: dict) -> dict:
    """Exec the generated files as importable modules (no sys.path math)."""
    for name in _GENERATED_MODULE_NAMES:
        sys.modules.pop(name, None)
    src_pkg = types.ModuleType("src")
    src_pkg.__path__ = []
    op_pkg = types.ModuleType("src.operate")
    op_pkg.__path__ = []
    sys.modules["src"] = src_pkg
    sys.modules["src.operate"] = op_pkg
    modules: dict[str, types.ModuleType] = {}
    for path in _LOAD_ORDER:
        name = path[:-3].replace("/", ".")
        module = types.ModuleType(name)
        module.__file__ = "<generated>/" + path
        module.__package__ = "src.operate"
        exec(compile(files[path], path, "exec"), module.__dict__)
        sys.modules[name] = module
        modules[name] = module
    return modules


def generate(modul_node=MODUL_NODE) -> dict:
    return op_gen.generate_operate(modul_node)


# ---------------------------------------------------------------- registry


def test_tpl_layer3_operate_registered_with_jinja_bundle_and_floor():
    template = template_registry.get_template("tpl-layer3-operate")
    assert template is not None
    assert template.category == "lifecycle"
    assert template.compliance_floor is True

    assert "JINJA2_TEMPLATES" in template.content
    # the bundle uses variable tags only ({{ var }}) - no block tags needed
    assert "{{" in template.content
    assert "{{ template_version }}" in template.content
    assert "{{ module_name }}" in template.content
    for path in EXPECTED_PATHS:
        assert f'"{path}"' in template.content
    # The three floor capabilities are real symbols in the default content
    # (comments alone cannot satisfy the policy linter, konzept 12.3.2).
    assert "def get_structured_state" in template.content
    assert "get_sbom_cve_status" in template.content
    assert "create_consistent_snapshot" in template.content


def test_default_operate_content_passes_own_floor():
    template = template_registry.get_template("tpl-layer3-operate")
    result = policy_linter.lint_override("tpl-layer3-operate",
                                         template.content)
    assert result["valid"] is True, result["violations"]
    assert result["checked_patterns"] == [
        "get_structured_state", "get_sbom_cve_status",
        "create_consistent_snapshot",
    ]


def test_resolve_bundle_uses_core_default_with_registered_template():
    bundle = op_gen._resolve_bundle()
    assert bundle["bundle_source"] == "core_default"
    assert set(bundle["templates"]) == EXPECTED_PATHS
    assert bundle["resolved"]["source_level_name"] == "core-default"
    assert bundle["resolved"]["compliance_floor"] is True


# --------------------------------------------------------------- generator


def test_generate_returns_six_valid_python_files():
    result = generate()
    assert {entry["pfad"] for entry in result["files"]} == EXPECTED_PATHS
    for entry in result["files"]:
        assert entry["sprache"] == "python"
        ast.parse(entry["code"])  # fail loud before the quality seal gate

    assert result["code"][STATE]
    assert result["template"]["id"] == "tpl-layer3-operate"
    assert result["template"]["source_level_name"] == "core-default"
    assert result["template"]["compliance_floor"] is True
    assert result["trace"]["modul"] == "m-4713"
    assert result["trace"]["konzept"].startswith("v009 12.2.4")
    assert result["trace"]["kanban"] == "t_708be855"

    autonomy = result["trace"]["autonomy"]
    assert "GET /_agent/state" in autonomy["read_only"]
    assert "POST /_agent/backup" in autonomy["read_only"]
    assert "POST /_agent/update/approve" in autonomy["human_gated"]
    assert "POST /_agent/heal/approve" in autonomy["human_gated"]

    komp = result["komponenten"]
    assert komp["module_name"] == "kundenportal"
    assert komp["dependencies"] == ["auth_service", "mailer_dienst"]
    assert komp["sbom_components"] == ["urllib3", "julyve-runtime"]
    assert komp["cve_feed_entries"] == 1
    assert "cache_flush" in komp["heal_actions"]
    assert "BLUE_GREEN" in komp["update_strategies"]
    assert komp["capacity"]["min_instances"] == 2
    assert komp["approval"]["prefix"] == "jv-human-"


def test_generated_operate_modules_stay_import_light():
    """Agent-operable layer stays standalone-importable (no host I/O)."""
    for path, code in generate()["code"].items():
        tree = ast.parse(code)
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            for module in modules:
                root = module.lstrip(".").split(".")[0].lower()
                assert root not in op_gen.OPERATE_FORBIDDEN_IMPORTS, (
                    path, module)


# ----------------------------------------------------- state endpoint (1)


def test_get_agent_state_returns_config_health_dependencies():
    modules = _load_generated(generate()["code"])
    state = asyncio.run(
        modules["src.operate.state_router"].get_structured_state())

    assert state["module"] == "kundenportal"
    assert state["status"] == "HEALTHY"
    # config snapshot + hash, no drift at generation time
    assert state["config"]["module"] == "kundenportal"
    assert state["config_hash"].startswith("sha256:")
    assert len(state["config_hash"]) == len("sha256:") + 64
    assert state["config_drift_detected"] is False
    # health roll-up over the dependencies of the modul artifact
    assert state["health"]["status"] == "HEALTHY"
    assert state["health"]["critical_down"] == []
    # dependency rows: slugified names, declared statuses normalized
    assert state["dependencies"] == [
        {"name": "auth_service", "base_url": "http://auth.internal:8080",
         "criticality": "critical", "status": "UP"},
        {"name": "mailer_dienst",
         "base_url": "http://mailer.internal:8080",
         "criticality": "normal", "status": "UP"},
    ]
    # aggregated proactive signals (mechanisms 2 + 3)
    assert state["active_cve_alerts"] == [
        {
            "component": "urllib3", "version": "2.0.7",
            "cve_id": "CVE-2023-43804", "severity": "HIGH",
            "fixed_in": "2.0.8", "signal": "CVE_DETECTED",
            "signal_targets": ["layer1", "layer0"],
            "recommendation": "upgrade urllib3 to 2.0.8",
        },
    ]
    assert state["capacity_signals"]["horizon_hours"] == 24
    assert "scaling_recommendation" in state["capacity_signals"]
    # autonomy map marks the state endpoint itself as read-only
    assert "GET /_agent/state" in state["autonomy"]["read_only"]
    assert "POST /_agent/update/approve" in state["autonomy"]["human_gated"]


def test_state_detects_config_drift_when_module_fingerprint_changes():
    modules = _load_generated(generate()["code"])
    state_mod = modules["src.operate.state_router"]

    state_mod.MODULE_CONFIG = {"tampered": True}
    assert asyncio.run(state_mod.get_structured_state())[
        "config_drift_detected"] is True

    # read-only autonomy survives drift: state stays callable + observable
    assert state_mod.detect_config_drift() is True
    assert state_mod.config_fingerprint().startswith("sha256:")


def test_state_health_rolls_up_to_degraded_on_noncritical_down():
    modules = _load_generated(generate()["code"])
    state_mod = modules["src.operate.state_router"]

    rows = state_mod.dependencies_status(
        live={"mailer_dienst": "DOWN"})
    assert rows[1]["status"] == "DOWN"
    health = state_mod.health_status(rows)
    assert health["status"] == "DEGRADED"
    assert health["degraded"] == ["mailer_dienst"]
    assert health["critical_down"] == []


# ---------------------------------------------------- backup endpoint (4)


def test_post_backup_returns_backup_id_and_restore_endpoint():
    modules = _load_generated(generate()["code"])
    backup_mod = modules["src.operate.backup_router"]

    first = asyncio.run(backup_mod.backup_endpoint(
        payload={"scope": "module"}))
    assert first["backup_id"].startswith("bck-")
    assert len(first["integrity_hash"]) == 64
    assert first["restore_endpoint"] == (
        "POST /_agent/restore/" + first["backup_id"])
    assert first["requires_human_approval_for_restore"] is True
    assert first["pii_encryption_metadata"]["kms_envelope"] is True
    assert first["config_hash"].startswith("sha256:")

    second = asyncio.run(backup_mod.backup_endpoint())
    assert second["backup_id"] != first["backup_id"]  # sequenced, no reuse
    ledger = backup_mod.backups()
    assert [row["backup_id"] for row in ledger] == [
        first["backup_id"], second["backup_id"]]


def test_restore_is_human_gated():
    modules = _load_generated(generate()["code"])
    backup_mod = modules["src.operate.backup_router"]

    denied = asyncio.run(backup_mod.dispatch(
        "POST", "/_agent/restore/bck-abc123", approval_token=None))
    assert denied["accepted"] is False
    assert denied["error"] == "HUMAN_APPROVAL_REQUIRED"
    assert denied["status"] == "REJECTED_NO_HUMAN_APPROVAL"

    allowed = asyncio.run(backup_mod.dispatch(
        "POST", "/_agent/restore/bck-abc123", approval_token=HUMAN_TOKEN))
    assert allowed["accepted"] is True
    assert allowed["status"] == "RESTORING"


# -------------------------------------- gated update endpoint, phase 1/2 (5)


def test_post_update_propose_creates_awaiting_human_approval_proposal():
    modules = _load_generated(generate()["code"])
    update_mod = modules["src.operate.update_router"]

    proposal = asyncio.run(update_mod.propose_zero_downtime_update(
        payload={"target_version": "2.0.0"}))
    assert proposal["action"] == "UPDATE"
    assert proposal["module"] == "kundenportal"
    assert proposal["target_version"] == "2.0.0"
    assert proposal["strategy"] == "BLUE_GREEN"
    assert proposal["status"] == "AWAITING_HUMAN_APPROVAL"
    assert proposal["approval_endpoint"] == (
        "POST /_agent/update/approve/" + proposal["proposal_id"])

    # 2-phase commit: the proposal is registered, not executed.
    registered = update_mod.proposals()
    assert [row["proposal_id"] for row in registered] == [
        proposal["proposal_id"]]
    assert registered[0]["status"] == "AWAITING_HUMAN_APPROVAL"


def test_update_propose_validates_strategy_and_target_version():
    modules = _load_generated(generate()["code"])
    update_mod = modules["src.operate.update_router"]

    bad_strategy = asyncio.run(update_mod.propose_zero_downtime_update(
        payload={"target_version": "2.0.0", "strategy": "BIG_BANG"}))
    assert bad_strategy["ok"] is False
    assert bad_strategy["error"] == "UNSUPPORTED_STRATEGY"
    assert "ROLLING" in bad_strategy["supported"]

    no_target = asyncio.run(update_mod.propose_zero_downtime_update(
        payload={}))
    assert no_target["ok"] is False
    assert no_target["error"] == "TARGET_VERSION_REQUIRED"
    assert update_mod.proposals() == []  # nothing registered


def test_update_approve_requires_human_token_and_executes_with_it():
    modules = _load_generated(generate()["code"])
    update_mod = modules["src.operate.update_router"]

    proposal = asyncio.run(update_mod.propose_zero_downtime_update(
        payload={"target_version": "2.0.0", "strategy": "ROLLING"}))
    proposal_id = proposal["proposal_id"]

    # missing token -> rejected, proposal state untouched
    denied = asyncio.run(update_mod.execute_approved_update(proposal_id))
    assert denied["ok"] is False
    assert denied["accepted"] is False
    assert denied["error"] == "HUMAN_APPROVAL_REQUIRED"
    assert denied["status"] == "AWAITING_HUMAN_APPROVAL"

    # agent-class token is never a human approval
    agent_denied = asyncio.run(update_mod.execute_approved_update(
        proposal_id, approval_token="jv-agent-" + "0" * 24))
    assert agent_denied["error"] == "HUMAN_APPROVAL_REQUIRED"
    assert update_mod.proposals()[0]["status"] == "AWAITING_HUMAN_APPROVAL"

    # unknown proposal -> semantic 404 analog
    unknown = asyncio.run(update_mod.execute_approved_update(
        "prop-upd-nope", approval_token=HUMAN_TOKEN))
    assert unknown["error"] == "UNKNOWN_PROPOSAL"

    approved = asyncio.run(update_mod.execute_approved_update(
        proposal_id, approval_token=HUMAN_TOKEN))
    assert approved["status"] == "ROLLING_OUT_ZERO_DOWNTIME"
    assert approved["approved_by"] == "human-operator"
    assert update_mod.proposals()[0]["status"] == "ROLLING_OUT_ZERO_DOWNTIME"


# ---------------------------------------------------- self-healing hooks


def test_heal_propose_and_approve_follow_two_phase_commit():
    modules = _load_generated(generate()["code"])
    heal_mod = modules["src.operate.heal_router"]

    for action in ("cache_flush", "connection_pool_reset",
                   "replica_restart"):
        assert action in heal_mod.HEAL_ACTIONS

    proposal = asyncio.run(heal_mod.propose_self_healing(
        payload={"action": "cache_flush", "plan": {"scope": "redis"}}))
    assert proposal["action"] == "HEAL"
    assert proposal["heal_action"] == "cache_flush"
    assert proposal["status"] == "AWAITING_HUMAN_APPROVAL"
    assert proposal["approval_endpoint"] == (
        "POST /_agent/heal/approve/" + proposal["proposal_id"])

    denied = asyncio.run(heal_mod.execute_approved_healing(
        proposal["proposal_id"], approval_token=None))
    assert denied["error"] == "HUMAN_APPROVAL_REQUIRED"
    assert denied["status"] == "AWAITING_HUMAN_APPROVAL"

    unsupported = asyncio.run(heal_mod.propose_self_healing(
        payload={"action": "format_disk"}))
    assert unsupported["error"] == "UNSUPPORTED_HEAL_ACTION"

    executed = asyncio.run(heal_mod.execute_approved_healing(
        proposal["proposal_id"], approval_token=HUMAN_TOKEN))
    assert executed["status"] == "HEALING"
    assert executed["approved_by"] == "human-operator"
    assert heal_mod.proposals()[0]["status"] == "HEALING"


# ------------------------------------------------------- cve monitor (2, 7)


def test_cve_monitor_returns_proactive_signals():
    modules = _load_generated(generate()["code"])
    cve_mod = modules["src.operate.cve_monitor"]

    alerts = cve_mod.get_sbom_cve_status()
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["signal"] == "CVE_DETECTED"
    assert alert["cve_id"] == "CVE-2023-43804"
    assert alert["severity"] == "HIGH"  # normalized to uppercase
    assert alert["signal_targets"] == ["layer1", "layer0"]
    assert alert["recommendation"] == "upgrade urllib3 to 2.0.8"

    signal = asyncio.run(cve_mod.cve_signals())
    assert signal["enabled"] is True
    assert signal["proactive"] is True
    assert signal["critical"] is True
    assert signal["signal_targets"] == ["layer1", "layer0"]
    assert signal["active_cve_alerts"] == alerts


def test_cve_monitor_stays_quiet_on_clean_feed():
    modules = _load_generated(generate(MODUL_NODE_CLEAN)["code"])
    cve_mod = modules["src.operate.cve_monitor"]

    assert cve_mod.get_sbom_cve_status() == []
    signal = asyncio.run(cve_mod.cve_signals())
    assert signal["critical"] is False
    assert signal["recommendation"] == "none"


# ------------------------------------------------------ capacity signals (3)


def test_capacity_signals_recommend_scaling_only_on_breach():
    modules = _load_generated(generate()["code"])
    cap_mod = modules["src.operate.capacity"]

    forecast = asyncio.run(cap_mod.capacity_endpoint())
    assert forecast["horizon_hours"] == 24
    assert forecast["breaches"] == []
    assert forecast["sla_at_risk"] is False
    assert forecast["scaling_recommendation"]["action"] == "NONE"
    assert forecast["scaling_recommendation"]["min_instances"] == 2
    assert forecast["scaling_recommendation"]["max_instances"] == 10
    assert forecast["gated"] is False

    memory_breach = cap_mod.evaluate_capacity({
        "memory_growth_pct_per_day": 9.0})
    assert "memory_growth" in memory_breach["breaches"]
    assert memory_breach["sla_at_risk"] is True
    assert memory_breach["scaling_recommendation"]["action"] == "SCALE_OUT"
    assert memory_breach["scaling_recommendation"][
        "requires_human_approval"] is True

    saturation_breach = cap_mod.evaluate_capacity({
        "request_saturation_pct": 99.0})
    assert "request_saturation" in saturation_breach["breaches"]

    # aggregated view consumed by GET /_agent/state
    signals = cap_mod.capacity_signals()
    assert signals["capacity_signals"] == cap_mod.DEFAULT_METRICS
    assert signals["sla_at_risk"] in (False, True)


# ------------------------------------------------ compliance floor (12.3.2)


def test_state_and_backup_endpoints_cannot_be_removed_via_override():
    """Floor: overrides that drop state/backup capabilities are rejected."""
    stripping = """\
# Workspace-local override: try to drop the observation surface entirely
from julyve.runtime.telemetry import get_sbom_cve_status


async def unrelated_endpoint() -> dict:
    return {}
"""
    with pytest.raises(tmpl_override.ComplianceFloorViolation) as excinfo:
        tmpl_override.register_override(
            template_id="tpl-layer3-operate",
            workspace_id="ws-op-1",
            override_content=stripping,
            mode=tmpl_override.MODE_REPLACE,
        )
    violations = "\n".join(excinfo.value.violations)
    assert "get_structured_state" in violations
    assert "create_consistent_snapshot" in violations
    # the capability imported above still satisfies its own floor pattern
    assert "get_sbom_cve_status" not in violations


def test_override_without_bundle_falls_back_to_core_default_templates():
    """Floor holds in generation: state/backup endpoints survive overrides."""
    keeps_floor_names = """\
# Swap the backup driver only - the floor capabilities stay declared.
from julyve.runtime.backup import create_consistent_snapshot
from julyve.runtime.telemetry import get_sbom_cve_status


def get_structured_state() -> dict:
    return {"status": "HEALTHY", "config_drift_detected": False}
"""
    tmpl_override.register_override(
        template_id="tpl-layer3-operate",
        workspace_id="ws-op-2",
        override_content=keeps_floor_names,
        mode=tmpl_override.MODE_REPLACE,
    )
    result = op_gen.generate_operate(MODUL_NODE, workspace_id="ws-op-2")
    assert result["template"]["source_level_name"] == "workspace"
    assert result["template"]["bundle_source"] == "core_default_fallback"
    assert {entry["pfad"] for entry in result["files"]} == EXPECTED_PATHS

    modules = _load_generated(result["code"])
    state = asyncio.run(
        modules["src.operate.state_router"].get_structured_state())
    assert state["module"] == "kundenportal"
    assert "POST /_agent/backup" in state["autonomy"]["read_only"]
