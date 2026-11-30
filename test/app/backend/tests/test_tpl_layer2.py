# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-layer2-deploy template + deploy_generator (konzept v009 13 s12.2.3).

Covers the Kanban task t_bffcde88 requirements:

1. tpl-layer2-deploy is registered as a LIFECYCLE template with the
   compliance floor; its content is a Jinja2 bundle for the five
   src/deploy modules (odds emitter, idempotency wrapper, approval gate,
   rollback, orchestrator-neutral adapter interfaces).
2. generate_deploy(modul, design) emits the ODDS manifest from the
   modul - validated by Task 2 modules (odds_schema + odds_validator)
   and translated via odds_bridge into the DeploymentInstance contract.
3. Generated idempotency module: 10x call with the same spec yields the
   same result with a single production (f(x) = f(f(x))).
4. Generated approval gate: prepare creates the immutable pending plan;
   approve requires a valid human approval token; execute without one is
   impossible (an agent can never run a deployment directly).
5. Generated rollback module: snapshot before change, post-deploy health
   gate, IMMEDIATE_AUTO_ROLLBACK on gate failure / compliance violation.
6. Compliance floor enforced: the policy linter accepts the default
   bundle and rejects overrides dropping the floor markers.

ASCII-only file per project convention.
"""
from __future__ import annotations

import copy
import importlib
import json
import sys
from pathlib import Path

import pytest

from backend import odds_bridge, odds_schema, odds_validator
from backend import policy_linter
from backend import template_override
from backend import template_registry
from backend.generators import deploy_generator as gen
from backend.template_override import ComplianceFloorViolation

WORKSPACE_ID = "ws-layer2-test"


@pytest.fixture(autouse=True)
def _isolated_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    template_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    template_override.clear_overrides()


# ------------------------------------------------------------------ nodes

MODUL_NODE = {
    "id": "n-modul-deploy",
    "type": "modul",
    "name": "Kundenverwaltung",
    "data": {
        "odds": {
            "execution_model": "stateless_service",
            "instances": {"min": 2, "max": 10},
        },
    },
}

DESIGN_NODE = {
    "id": "n-design-deploy",
    "type": "design",
    "name": "Architektur (Docker-Compose)",
    "data": {
        "odds": {
            "required_jurisdiction": ["EU-CENTRAL-1", "DE-FRA"],
        },
    },
}


def _modul_variant(**odds_overrides) -> dict:
    node = copy.deepcopy(MODUL_NODE)
    node["data"]["odds"].update(odds_overrides)
    return node


# ------------------------------------------------- 1: template registration


def test_tpl_layer2_registered_as_lifecycle_floor_template():
    template = template_registry.get_template("tpl-layer2-deploy")
    assert template is not None
    assert template.category == template_registry.CATEGORY_LIFECYCLE
    assert template.compliance_floor is True
    v = template_registry.parse_version(template.version)  # SemVer-ok
    assert v >= (2, 0, 0)  # bundle-based template supersedes YAML 1.1.0


def test_tpl_layer2_content_is_jinja2_bundle_for_src_deploy():
    template = template_registry.get_template("tpl-layer2-deploy")
    bundle = gen.bundle_template_paths(template.content)
    assert set(bundle) == set(gen.GENERATED_PATHS)
    assert set(bundle) == {
        "src/deploy/odds_emitter.py",
        "src/deploy/idempotency.py",
        "src/deploy/approval_gate.py",
        "src/deploy/rollback.py",
        "src/deploy/adapters.py",
    }
    # Jinja2 scaffolding, not baked output
    for body in bundle.values():
        assert "{{" in body or "{%" in body
    # konzept s12.2.3 contract markers per module
    assert "julyve.odds/v1" in bundle["src/deploy/odds_emitter.py"]
    assert "f(x) = f(f(x))" in bundle["src/deploy/idempotency.py"]
    assert "POST /_agent/deploy/prepare" in bundle["src/deploy/approval_gate.py"]
    assert "POST /_agent/deploy/approve" in bundle["src/deploy/approval_gate.py"]
    assert "IMMEDIATE_AUTO_ROLLBACK" in bundle["src/deploy/rollback.py"]
    assert "class DeploymentAdapter" in bundle["src/deploy/adapters.py"]


def test_default_layer2_bundle_lints_against_its_own_floor():
    template = template_registry.get_template("tpl-layer2-deploy")
    result = policy_linter.lint_override("tpl-layer2-deploy", template.content)
    assert result["valid"], result["violations"]
    assert result["violations"] == []


# ------------------------------------------- 2: ODDS manifest from the modul


def _generate() -> dict:
    return gen.generate_deploy(MODUL_NODE, DESIGN_NODE)


def test_generate_deploy_emits_five_src_deploy_files():
    result = _generate()
    assert set(result["code"]) == set(gen.GENERATED_PATHS)
    for code in result["code"].values():
        compile(code, "<generated>", "exec")  # every module compiles


def test_odds_manifest_generated_from_modul():
    result = _generate()
    spec = result["odds"]["spec"]
    assert spec["schema_version"] == "julyve.odds/v1"
    assert spec["artifact_ref"] == "urn:julyve:eam:artifact:kundenverwaltung:v1.0.0"
    # modul data steers compute: instances min 2 / max 10
    assert spec["compute"]["instances"]["min"] == 2
    assert spec["compute"]["instances"]["max"] == 10
    # design data steers jurisdictions
    assert spec["compliance_assertions"]["required_jurisdiction"] == [
        "EU-CENTRAL-1", "DE-FRA",
    ]
    # hard guardrails are baked, validator confirms (Task 2)
    assert spec["networking"]["default_egress_policy"] == "DENY_ALL"
    assert spec["lifecycle_gates"]["human_approval_required"] is True
    check = odds_validator.validate_odds(spec)
    assert check == {"valid": True, "violations": []}
    parsed = odds_schema.parse_odds(spec)
    assert result["odds"]["hash"] == odds_schema.odds_spec_hash(parsed)


def test_generator_uses_odds_bridge_task2_translation():
    result = gen.generate_deploy(MODUL_NODE, DESIGN_NODE,
                                 workspace_id=WORKSPACE_ID)
    payload = result["deployment_instance"]
    assert payload is not None
    node = payload["node"]
    assert node["node_type"] == odds_bridge.DEPLOYMENT_NODE_TYPE
    assert node["layer"] == odds_bridge.DEPLOYMENT_LAYER
    props = node["properties"]
    spec = result["odds"]["spec"]
    assert props["odds_artifact_ref"] == spec["artifact_ref"]
    assert props["odds_spec_hash"] == result["odds"]["hash"]
    stage = props["environment_stage"]
    assert stage in odds_bridge.ENVIRONMENT_STAGES
    # no orchestrator-lock-in fields anywhere in the payload
    assert "kubernetes" not in json.dumps(payload).lower()

    # without workspace the bridge step is skipped, generator still works
    default = _generate()
    assert default["deployment_instance"] is None


def test_generation_fails_loud_on_compliance_violation():
    violating = _modul_variant(required_jurisdiction=["US-EAST-1"])
    with pytest.raises(gen.DeployGenerationError) as excinfo:
        gen.generate_deploy(violating, DESIGN_NODE)
    assert "US-EAST-1" in str(excinfo.value)

    # the same spec rejected directly by the Task 2 validator
    raw = copy.deepcopy(_generate()["odds"]["spec"])
    raw["compliance_assertions"]["required_jurisdiction"] = ["US-EAST-1"]
    assert odds_validator.validate_odds(raw)["valid"] is False


def test_modul_overrides_design_data():
    variant = _modul_variant(execution_model="batch_job")
    result = gen.generate_deploy(variant, DESIGN_NODE)
    assert result["odds"]["spec"]["compute"]["execution_model"] == "batch_job"


def test_generate_deploy_writes_files_to_out_dir(tmp_path):
    gen.generate_deploy(MODUL_NODE, DESIGN_NODE, out_dir=tmp_path)
    for rel_path in gen.GENERATED_PATHS:
        assert tmp_path.joinpath(*rel_path.split("/")).is_file()


# ------------------------------------------------ 3: generated package e2e


def _build_generated_package(root, result) -> None:
    src = root / "src"
    src.mkdir(exist_ok=True)
    (src / "__init__.py").write_text("", encoding="utf-8")
    deploy = src / "deploy"
    deploy.mkdir(exist_ok=True)
    (deploy / "__init__.py").write_text("", encoding="utf-8")
    for rel_path, content in result["code"].items():
        target = root.joinpath(*rel_path.split("/"))
        target.write_text(content, encoding="utf-8")


@pytest.fixture()
def generated_package(tmp_path):
    """Import the five generated modules from a fresh package."""
    result = _generate()
    _build_generated_package(tmp_path, result)
    sys.path.insert(0, str(tmp_path))
    try:
        modules = {name: importlib.import_module(f"src.deploy.{name}")
                   for name in ("odds_emitter", "idempotency",
                                "approval_gate", "rollback", "adapters")}
        yield result, modules
    finally:
        sys.path.remove(str(tmp_path))
        for name in [m for m in list(sys.modules)
                     if m == "src" or m.startswith("src.")]:
            sys.modules.pop(name, None)


# ---------------------------------------------------------- 3a: YAML emitter


def test_odds_emitter_yaml_manifest_deterministic(generated_package):
    result, modules = generated_package
    emitter = modules["odds_emitter"]
    text1 = emitter.emit_odds_yaml()
    text2 = emitter.emit_odds_yaml()
    assert text1 == text2  # deterministic emission, f(x) = f(f(x))
    spec = result["odds"]["spec"]
    assert emitter.emit_odds_yaml(spec) == text1
    assert 'schema_version: "julyve.odds/v1"' in text1
    assert 'default_egress_policy: "DENY_ALL"' in text1
    assert "human_approval_required: true" in text1
    with pytest.raises(ValueError):
        emitter.emit_odds_yaml({"schema_version": "k8s/native/v1"})


def _yaml_subset_load(text: str) -> dict:
    """Tiny indentation parser for the emitter's fixed YAML shape."""
    def scalar(token: str):
        token = token.strip()
        if token.startswith("[") and token.endswith("]"):
            inner = token[1:-1].strip()
            return json.loads(f"[{inner}]") if inner else []
        if token in ("true", "false"):
            return token == "true"
        if token.startswith('"'):
            return json.loads(token)
        if token.lstrip("-").isdigit():
            return int(token)
        try:
            return float(token)
        except ValueError:
            return token

    root: dict = {}
    lines = [
        (len(raw) - len(raw.lstrip(" ")), raw.strip())
        for raw in text.splitlines()
        if raw.strip() and not raw.lstrip().startswith("#")
    ]
    pos = 0

    def parse_block(indent: int, target: dict) -> None:
        nonlocal pos
        while pos < len(lines):
            ind, line = lines[pos]
            if ind < indent or line.startswith("- "):
                return
            assert ind == indent, f"unexpected indent at {line!r}"
            key, _, value = line.partition(":")
            pos += 1
            value = value.strip()
            if value:
                target[key] = scalar(value)
                continue
            if pos >= len(lines):
                target[key] = {}
                continue
            nind, nline = lines[pos]
            if nline.startswith("- "):
                items = []
                while pos < len(lines):
                    i2, line2 = lines[pos]
                    if i2 < nind or not line2.startswith("- "):
                        break
                    entry = {}
                    k2, _, v2 = line2[2:].partition(":")
                    entry[k2.strip()] = scalar(v2)
                    pos += 1
                    while pos < len(lines):
                        i3, line3 = lines[pos]
                        if i3 <= nind:
                            break
                        k3, _, v3 = line3.partition(":")
                        entry[k3.strip()] = scalar(v3)
                        pos += 1
                    items.append(entry)
                target[key] = items
            elif nind > ind:
                child: dict = {}
                parse_block(nind, child)
                target[key] = child
            else:
                target[key] = {}

    parse_block(0, root)
    return root


def test_emitted_yaml_round_trips_to_the_odds_spec(generated_package):
    result, modules = generated_package
    emitter = modules["odds_emitter"]
    spec = result["odds"]["spec"]
    doc = _yaml_subset_load(emitter.emit_odds_yaml())
    assert doc == spec  # manifest is exactly the generated spec


# ------------------------------------------------------- 3b: idempotency


def test_idempotent_trigger_ten_calls_same_result(generated_package):
    result, modules = generated_package
    idem = modules["idempotency"]
    spec = result["odds"]["spec"]
    key = idem.idempotency_key(spec)

    # the generated hashing is exactly the Task 2 spec hash (canonical json)
    parsed = odds_schema.parse_odds(spec)
    assert key == odds_schema.odds_spec_hash(parsed)
    assert result["odds"]["hash"] == key

    calls = {"n": 0}

    def produce():
        calls["n"] += 1
        return {"plan_id": "deployplan-abc", "status": "PENDING"}

    store = idem.IdempotencyStore()
    results = [store.resolve(key, produce) for _ in range(10)]
    assert all(r == results[0] for r in results)
    assert calls["n"] == 1  # produced once, replayed nine times
    assert store.stats() == {"keys": 1, "productions": 1, "replays": 9}


def test_idempotency_wrapper_and_konzept_check(generated_package):
    _, modules = generated_package
    idem = modules["idempotency"]

    wrapped = idem.make_idempotent(lambda x: {"out": x, "executions": 1})
    first = wrapped({"a": 1})
    repeats = [wrapped({"a": 1}) for _ in range(9)]
    assert all(r == first for r in repeats)
    assert wrapped.store.stats()["productions"] == 1
    other = wrapped({"a": 2})  # different argument -> new key
    assert other != first
    assert wrapped.store.stats()["productions"] == 2

    report = idem.assert_idempotent(lambda: "infrastructure-state", {"k": 1})
    assert report["idempotent"] is True
    assert report["runs"] == 10
    assert report["stats"]["productions"] == 1


# ------------------------------------------------------ 3c: approval gate


def test_approval_gate_prepare_creates_pending_plan(generated_package):
    result, modules = generated_package
    approval = modules["approval_gate"]
    spec = result["odds"]["spec"]

    assert approval.DEPLOYMENT_ENDPOINTS == {
        "prepare": "POST /_agent/deploy/prepare",
        "approve": "POST /_agent/deploy/approve",
    }
    assert approval.APPROVER_PILLAR_ROLE == "TECHNICAL_OWNER"

    gate = approval.ApprovalGate(
        signer=approval.ApprovalSigner("release-secret-test"))
    plan = gate.prepare(spec)
    assert plan["status"] == "PENDING_HUMAN_APPROVAL"
    assert plan["approval_token_required"] is True
    assert plan["plan_id"].startswith("deployplan-")
    plan_hash = plan["plan_hash"]
    assert plan_hash == result["odds"]["hash"]

    # prepare is idempotent: same spec ten times -> the same plan
    for _ in range(10):
        again = gate.prepare(copy.deepcopy(spec))
        assert again == plan

    # the plan froze the spec (immutable plan object)
    assert plan["spec"] == spec
    assert any(e["action"] == "prepare" for e in gate.events())


def test_approval_gate_requires_human_token(generated_package):
    result, modules = generated_package
    approval = modules["approval_gate"]
    spec = result["odds"]["spec"]
    human = approval.ApprovalSigner("release-secret-human")

    # 1) no signer configured at wiring
    gate_no_signer = approval.ApprovalGate()
    plan = gate_no_signer.prepare(spec)
    with pytest.raises(approval.ApprovalDenied):
        gate_no_signer.approve(plan["plan_id"], "")
    with pytest.raises(approval.ApprovalDenied):
        gate_no_signer.approve(plan["plan_id"], "whatever")

    # 2) token signed with a foreign secret
    gate = approval.ApprovalGate(signer=human)
    plan = gate.prepare(spec)
    attacker = approval.ApprovalSigner("attacker-secret")
    with pytest.raises(approval.ApprovalDenied):
        gate.approve(plan["plan_id"], attacker.sign(plan["plan_hash"], "x"))

    # 3) token bound to a DIFFERENT plan hash
    with pytest.raises(approval.ApprovalDenied):
        gate.approve(plan["plan_id"], human.sign("0" * 64, "human-approver"))

    # 4) unknown plan id
    with pytest.raises(KeyError):
        gate.approve("deployplan-nonexistent", human.sign("0" * 64, "x"))

    # 5) execute without approval is impossible for agents
    with pytest.raises(approval.ApprovalDenied):
        gate.execute(plan["plan_id"], lambda p: {"deployed": True})


def test_approval_gate_accepts_valid_token_and_executes(generated_package):
    result, modules = generated_package
    approval = modules["approval_gate"]
    spec = result["odds"]["spec"]
    human = approval.ApprovalSigner("release-secret-human",
                                     role="TECHNICAL_OWNER")
    gate = approval.ApprovalGate(signer=human)
    plan = gate.prepare(spec)

    approved = gate.approve(plan["plan_id"],
                            human.sign(plan["plan_hash"], "human-approver"),
                            approver="human-approver")
    assert approved["status"] == "APPROVED"
    assert approved["execution_permitted"] is True
    assert approved["approved_by"] == "human-approver"

    # approve is idempotent once approved
    assert gate.approve(plan["plan_id"], "irrelevant") == approved

    executed = gate.execute(plan["plan_id"], lambda p: {"rollout": "done"})
    assert executed == {"executed": plan["plan_id"], "result": {"rollout": "done"}}
    assert gate.plan_of(plan["plan_id"])["status"] == "EXECUTED"
    assert [e["action"] for e in gate.events()] == [
        "prepare", "approve", "execute",
    ]


def test_module_level_endpoint_semantics(generated_package):
    result, modules = generated_package
    approval = modules["approval_gate"]
    spec = result["odds"]["spec"]
    gate = approval.ApprovalGate(signer=approval.ApprovalSigner("s3cret"))

    plan = approval.prepare_deployment(spec, gate=gate)
    assert plan["status"] == "PENDING_HUMAN_APPROVAL"
    with pytest.raises(approval.ApprovalDenied):
        approval.approve_deployment(plan["plan_id"], "", gate=gate)


def test_approval_router_wiring_fastapi(generated_package):
    _, modules = generated_package
    approval = modules["approval_gate"]
    router = approval.build_agent_router(
        gate=approval.ApprovalGate(signer=approval.ApprovalSigner("s3cret")))
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    assert app.url_path_for("deployment_plan_prepare") == "/_agent/deploy/prepare"
    assert app.url_path_for("deployment_plan_approve") == "/_agent/deploy/approve"


# ------------------------------------------------------- 3d: auto-rollback


def test_auto_rollback_on_health_gate_failure(generated_package):
    _, modules = generated_package
    rollback = modules["rollback"]
    stable = {"version": "v0.9.0", "replicas": 2}
    applied = {"version": "v1.0.0", "replicas": 2}

    def apply(snapshot):
        assert snapshot["state"] == stable  # snapshot taken BEFORE any change
        return {"state": applied}

    def probe():
        return {"status": "DEGRADED", "compliance_flags_ok": True}

    outcome = rollback.deploy_with_auto_rollback(
        apply, probe, last_stable_state=stable)
    assert outcome["status"] == "ROLLED_BACK"
    assert outcome["rollback"] is True
    assert outcome["state"] == stable  # rolled back to the last stable state
    assert outcome["snapshot"]["state"] == stable
    assert outcome["gate"]["passed"] is False
    assert any("health.gate.failed" in e for e in outcome["events"])
    assert "IMMEDIATE_AUTO_ROLLBACK" in outcome["events"]


def test_auto_rollback_on_compliance_invariant_violation(generated_package):
    _, modules = generated_package
    rollback = modules["rollback"]
    stable = {"version": "v0.9.0"}
    outcome = rollback.deploy_with_auto_rollback(
        lambda snapshot: {"state": {"version": "v1.0.0"}},
        lambda: {"status": "HEALTHY", "compliance_flags_ok": False},
        last_stable_state=stable,
    )
    assert outcome["status"] == "ROLLED_BACK"
    assert outcome["gate"]["reason"] == "compliance invariant violated"
    assert outcome["state"] == stable


def test_health_gate_probe_exception_fails_closed(generated_package):
    _, modules = generated_package
    rollback = modules["rollback"]
    stable = {"version": "v0.9.0"}

    def broken_probe():
        raise RuntimeError("health endpoint down")

    outcome = rollback.deploy_with_auto_rollback(
        lambda snapshot: {"state": {"version": "v1.0.0"}},
        broken_probe, last_stable_state=stable,
    )
    assert outcome["status"] == "ROLLED_BACK"
    assert outcome["gate"]["passed"] is False
    assert "health endpoint down" in outcome["gate"]["reason"]

    # apply itself failing also triggers the immediate rollback
    def broken_apply(snapshot):
        raise ValueError("rollout exploded")

    outcome2 = rollback.deploy_with_auto_rollback(
        broken_apply,
        lambda: {"status": "HEALTHY", "compliance_flags_ok": True},
        last_stable_state=stable,
    )
    assert outcome2["status"] == "ROLLED_BACK"
    assert outcome2["gate"] is None
    assert any("apply.failed" in e for e in outcome2["events"])


def test_healthy_rollout_commits(generated_package):
    _, modules = generated_package
    rollback = modules["rollback"]
    stable = {"version": "v0.9.0", "replicas": 2}
    applied = {"version": "v1.0.0", "replicas": 10}
    outcome = rollback.deploy_with_auto_rollback(
        lambda snapshot: {"state": applied},
        lambda: {"status": "HEALTHY", "compliance_flags_ok": True},
        last_stable_state=stable,
    )
    assert outcome["status"] == "APPLIED"
    assert outcome["rollback"] is False
    assert outcome["state"] == applied
    assert "commit" in outcome["events"]


def test_rollback_snapshot_is_atomic_and_deterministic(generated_package):
    _, modules = generated_package
    rollback = modules["rollback"]
    stable = {"version": "v0.9.0", "replicas": 2}
    snap1 = rollback.create_rollback_snapshot(stable)
    snap2 = rollback.create_rollback_snapshot({"replicas": 2, "version": "v0.9.0"})
    assert snap1["snapshot_id"] == snap2["snapshot_id"]  # hash of the state
    assert snap1["kind"] == "atomic_rollback_snapshot"
    assert snap1["stable"] is True
    snap1["state"]["replicas"] = 99  # mutating the caller copy...
    assert rollback.create_rollback_snapshot(stable)["state"]["replicas"] == 2
    # ...does not corrupt a fresh snapshot (deep copy isolation)
    assert rollback.create_rollback_snapshot(stable)["snapshot_id"] \
        == snap2["snapshot_id"]


# --------------------------------------------------- 3e: adapter interfaces


def test_orchestrator_neutral_adapter_interfaces(generated_package):
    result, modules = generated_package
    adapters = modules["adapters"]
    spec = result["odds"]["spec"]

    # ABC cannot be instantiated directly
    with pytest.raises(TypeError):
        adapters.DeploymentAdapter()

    adapter = adapters.resolve_adapter("in_process")
    assert adapters.resolve_adapter()  # default adapter exists
    assert adapters.list_adapters() == ["in_process"]
    # the generated app ships no vendor adapters: ODDS is orchestrator-neutral
    with pytest.raises(adapters.DeploymentAdapterError):
        adapters.resolve_adapter("kubernetes")

    spec_copy = copy.deepcopy(spec)
    plan = adapter.compile_spec(spec)
    assert spec == spec_copy  # compile never mutates the spec
    assert plan["adapter"] == "in_process"
    assert plan["artifact_ref"] == spec["artifact_ref"]
    assert plan["desired_state"] == spec
    assert adapter.health_status(plan) == "HEALTHY"


def test_in_process_adapter_apply_and_rollback(generated_package):
    _, modules = generated_package
    adapters = modules["adapters"]
    rollback = modules["rollback"]
    adapter = adapters.resolve_adapter("in_process")
    spec = _generate()["odds"]["spec"]

    plan = adapter.compile_spec(spec)
    assert adapter.apply(plan) == {"applied": True,
                                   "artifact_ref": spec["artifact_ref"]}
    snapshot = rollback.create_rollback_snapshot({"version": "v0.9.0"})
    result = adapter.rollback(plan, snapshot)
    assert result["rolled_back"] is True
    assert result["to_snapshot"] == snapshot["snapshot_id"]
    assert result["state"] == {"version": "v0.9.0"}
    with pytest.raises(adapters.DeploymentAdapterError):
        adapter.apply({"adapter": "kubernetes"})
    with pytest.raises(adapters.DeploymentAdapterError):
        adapter.compile_spec("not-a-dict")


# ------------------------------------------------ 4: compliance floor enforced


FLOOR_BREAKING_OVERRIDE = """\
# Override drops the required floor mechanisms of the Layer 2
# deployment template - must be rejected by the policy linter
# (konzept 12.3.2 quality seal gate).
import json

SCHEMA_VERSION = "julyve.odds/v1"
"""


def test_compliance_floor_blocks_gate_free_override():
    template = template_registry.get_template("tpl-layer2-deploy")
    result = policy_linter.lint_override("tpl-layer2-deploy",
                                         FLOOR_BREAKING_OVERRIDE)
    assert result["valid"] is False
    joined = " | ".join(result["violations"])
    assert "approval_gate" in joined
    assert "idempotency" in joined
    with pytest.raises(ComplianceFloorViolation):
        template_override.register_override(
            tenant_id="tenant-x",
            template_id="tpl-layer2-deploy",
            override_content=FLOOR_BREAKING_OVERRIDE,
        )
    assert template_override.override_count() == 0


def test_floor_conformant_override_is_accepted():
    # keeps every floor marker (julyve.odds/v1, approval_gate, idempotency)
    # while swapping the adapter registry behaviour - functionality may
    # be extended, regulatory minima may never be deactivated.
    conformant = """\
import json

SCHEMA_VERSION = "julyve.odds/v1"

def approval_gate_hooks() -> dict:
    return {"prepare": "POST /_agent/deploy/prepare",
            "approve": "POST /_agent/deploy/approve"}

def idempotency_key_strategy() -> str:
    return "request_hash_sha256"
"""
    result = policy_linter.lint_override("tpl-layer2-deploy", conformant)
    assert result["valid"] is True, result["violations"]
    template_override.register_override(
        tenant_id="tenant-x",
        template_id="tpl-layer2-deploy",
        override_content=conformant,
    )
    assert template_override.override_count() == 1


def test_generator_resolves_bundle_via_override_cascade(tmp_path):
    # a marker-conformant override without the JINJA2_TEMPLATES bundle
    # (missing file templates) falls back to the core default bundle for
    # the missing parts - generation must not break (konzept 12.3.2
    # cascade, mirroring infrastructure_generator).
    partial = (
        'ODDS_SCHEMA_VERSION = "julyve.odds/v1"\n'
        'def approval_gate_state() -> dict:\n'
        '    return {"prepare": "POST /_agent/deploy/prepare"}\n'
        'def idempotency_key_strategy() -> str:\n'
        '    return "request_hash_sha256"\n'
    )
    assert policy_linter.lint_override("tpl-layer2-deploy", partial)["valid"]
    template_override.register_override(
        tenant_id="tenant-x",
        workspace_id="ws-l2",
        template_id="tpl-layer2-deploy",
        override_content=partial,
    )
    result = gen.generate_deploy(
        MODUL_NODE, DESIGN_NODE,
        tenant_id="tenant-x", workspace_id="ws-l2",
    )
    assert result["template"]["bundle_source"] == "core_default_fallback"
    assert set(result["code"]) == set(gen.GENERATED_PATHS)

    # default resolution without override yields the core default bundle
    baseline = _generate()
    assert baseline["template"]["bundle_source"] == "core_default"
    assert baseline["template"]["source_level"] \
        == template_registry.LEVEL_CORE_DEFAULT
    assert baseline["template"]["compliance_floor"] is True
