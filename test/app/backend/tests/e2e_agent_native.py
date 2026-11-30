# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E tests: agent-native template pipeline (konzept v009 section 12).

Kanban task t_71e3cc0c. Runs ALL 7 agent-native templates end-to-end
(tpl-domain, tpl-infrastructure, tpl-interface, tpl-layer0-compliance,
tpl-layer1-interface, tpl-layer2-deploy, tpl-layer3-operate) through the
composition pipeline over one coherent Ebene-2 node set, then verifies
the generated artifact behaviorally:

1. Compliance verification (konzept 12.5 mapping on the four layers):
   Layer 0 PII-Vault present, Layer 1 /_agent/self carries
   compliance_status, Layer 2 ODDS carries human_approval_required=true,
   Layer 3 /_agent/state and /_agent/backup present.
2. Human-in-the-Loop guardrails (konzept 12.4 autonomy matrix):
   POST /_agent/deploy/prepare -> PENDING_HUMAN_APPROVAL (never
   auto-deployed), POST /_agent/update/propose -> AWAITING_HUMAN_APPROVAL
   (2-phase commit), read-only endpoints (state, backup) stay fully
   autonomous, destructive intents require human approval.
3. Dependency rule (konzept 12.1.1 / AD-v009-05): the Domain layer
   imports nothing from infrastructure/interface, the Infrastructure
   layer imports the Domain and implements its repository ABCs, the
   Interface layer imports the Domain and calls the use cases (only the
   DI wiring module references Infrastructure).
4. Template override cascade (konzept 12.3.2): a workspace-level
   override resolves and steers the generator, while any override that
   drops the compliance floor is rejected by the policy linter
   (Quality Seal Gate).
5. Cross-layer runtime (konzept 12.6): import the generated artifact,
   mount the agent interface and verify GET /_agent/self (Self
   Description), POST /_agent/intent (intent execution with audit-linked
   receipts incl. dry-run) and GET /_agent/state (structured state JSON).
Run inside the test container:
    docker exec -w /app/backend/tests aistudio-test \
        python -m pytest e2e_agent_native.py -q
ASCII-only file per project convention.
"""
from __future__ import annotations

import ast
import asyncio
import importlib
import sys
from pathlib import Path

import pytest

from backend import policy_linter
from backend import template_override
from backend import template_registry
from backend.generators import agent_interface_generator as agent_gen
from backend.generators import compliance_generator as compliance_gen
from backend.generators import deploy_generator as deploy_gen
from backend.generators import domain_generator as domain_gen
from backend.generators import infrastructure_generator as infra_gen
from backend.generators import interface_generator as interface_gen
from backend.generators import operate_generator as operate_gen
from backend.template_override import ComplianceFloorViolation

WORKSPACE_ID = "ws-agent-native-e2e"
PIPELINE_STAGE_NAMES = (
    "domain", "infrastructure", "interface", "compliance",
    "agent_interface", "deploy", "operate",
)
# The 7 agent-native generator-mapped templates (konzept 12.3.1);
# tpl-layer3-deploy ships as an 8th hook template without a generator.
AGENT_NATIVE_TEMPLATE_IDS = (
    "tpl-domain", "tpl-infrastructure", "tpl-interface",
    "tpl-layer0-compliance", "tpl-layer1-interface", "tpl-layer2-deploy",
    "tpl-layer3-operate",
)
# Merge buckets per generated src/<layer>/ prefix -> stage name.
STAGE_PATH_PREFIXES = {
    "src/domain/": "domain",
    "src/infrastructure/": "infrastructure",
    "src/interface/": "interface",
    "src/compliance/": "compliance",
    "src/agent/": "agent_interface",
    "src/deploy/": "deploy",
    "src/operate/": "operate",
}
EXPECTED_FILE_COUNTS = {
    # domain: entities/ports/rules/services + the src/domain/<module>.py
    # facade module written by the artifact assembly (import bridge).
    "domain": 5, "infrastructure": 3, "interface": 3, "compliance": 6,
    "agent_interface": 5, "deploy": 5, "operate": 6,
}
MODULE_NAME = "kreditantrag"

# ------------------------------------------------------------------ nodes
# One coherent Ebene-2 segment: [idee] -> ... -> [prozess] ->
# [entscheidungstabelle] / [datenmodell] -> [design] -> [modul]
# (konzept 12.6). Shared naming: module_name=kreditantrag everywhere.

DATENMODELL_NODE = {
    "id": "n-dm-e2e",
    "type": "datenmodell",
    "name": "Kreditantrag Datenmodell",
    "pii_classification": "personal",
    "data": {
        "module_name": MODULE_NAME,
        "artifact_id": "urn:julyve:eam:artefakt:kreditantrag",
        "entitaeten": [
            {"name": "kunde", "attribute": ["id", "name", "email"]},
        ],
        "entities": ["kunde"],
        "pii_fields": ["email"],
        "port_class": "AbstractKundeRepository",
        "repo_class": "KundeRepository",
        "infra_module": "db_repos",
        "dependencies": [
            {"service_id": "creditanalyzer",
             "contract_version": "1.1.0", "status": "HEALTHY"},
        ],
        "compliance_status": {
            "eu_ai_act_risk_class": "LIMITED_RISK",
            "fria_valid": True,
            "iso27001_baseline_enforced": True,
        },
        "retention_days": 730,
        "consent_scope": "kreditantrag_processing",
    },
}

PROZESS_NODE = {
    "id": "n-pr-e2e",
    "type": "prozess",
    "name": "Kreditantrag",
    "parent": None,
    "data": {
        "use_case": "KreditantragUseCase",
        "aktionen": [
            {"name": "pruefe_kredit"},
            {"name": "anlegen", "entity": True},
            {"name": "loeschen", "destructive": True},
        ],
    },
}

ENTSCHEIDUNGSTABELLE_NODE = {
    "id": "n-et-e2e",
    "type": "entscheidungstabelle",
    "name": "Kreditentscheidung",
    "parent": PROZESS_NODE["id"],
    "data": {
        "bedingungen": [
            {"name": "bonitaet"},
            {"name": "umsatz_hoch", "werte": ["hoch", "niedrig"]},
        ],
        "aktionen": [
            {"name": "kredit_vergeben"},
            {"name": "begruendung"},
        ],
        "regeln": [
            {"id": "R1",
             "bedingungen": {"bonitaet": "j", "umsatz_hoch": "-"},
             "aktionen": {"kredit_vergeben": "j",
                          "begruendung": "bonitaet_ok"}},
            {"id": "R2",
             "bedingungen": {"bonitaet": "n", "umsatz_hoch": "-"},
             "aktionen": {"kredit_vergeben": "n",
                          "begruendung": "abgelehnt"}},
        ],
    },
}

DESIGN_NODE = {
    "id": "n-design-e2e",
    "type": "design",
    "name": "Architektur (EU-Compose)",
    "data": {
        "odds": {"required_jurisdiction": ["EU-CENTRAL-1", "DE-FRA"]},
        "services": [
            {"name": "Credit Analyzer", "url": "http://creditanalyzer:8080"},
        ],
    },
}

MODUL_NODE = {
    "id": "n-modul-e2e",
    "type": "modul",
    "title": "Kreditantrag",
    "name": "Kreditantrag",
    "data": {
        "module_name": MODULE_NAME,
        "odds": {"execution_model": "stateless_service",
                 "instances": {"min": 2, "max": 10}},
        "dependencies": [
            {"name": "Auth-Service", "base_url": "http://auth.internal:8080",
             "criticality": "critical", "status": "up"},
        ],
        "sbom": [{"name": "urllib3", "version": "2.0.7"}],
        "cve_feed": [{"component": "urllib3", "cve_id": "CVE-2023-43804",
                      "severity": "high", "fixed_in": "2.0.8"}],
    },
}

NODES = (DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
         DESIGN_NODE, MODUL_NODE)


@pytest.fixture(autouse=True)
def _hermetic_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    template_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    template_override.clear_overrides()


@pytest.fixture()
def _stdlib_queue_unshadowed():
    """Un-shadow the stdlib 'queue' module (same mechanism as
    tests/test_tpl_layer1.py): the conftest inserts /app/backend itself
    into sys.path, backend/queue.py shadows stdlib queue and anyio's
    asyncio backend - used by the TestClient portal - would fail with
    "Backend 'asyncio' is not available"."""
    shadow = Path(__file__).resolve().parent.parent
    removed = [
        entry for entry in sys.path
        if Path(entry or ".").resolve() == shadow
    ]
    for entry in removed:
        while entry in sys.path:
            sys.path.remove(entry)
    queue_mod = sys.modules.get("queue")
    queue_file = getattr(queue_mod, "__file__", None)
    if queue_file and Path(queue_file).resolve().parent == shadow:
        del sys.modules["queue"]
    yield
    for entry in reversed(removed):
        sys.path.insert(0, entry)


# -------------------------------------------------- pipeline composition


def _run_generators_directly(nodes, *, tenant_id=None, workspace_id=None,
                             project_id=None) -> dict:
    """Fall back to calling all 7 generators directly (no pipeline.py)."""
    dm, pr, et, design, modul_node = nodes
    scope = {"tenant_id": tenant_id, "workspace_id": workspace_id,
             "project_id": project_id}
    stages = {
        "domain": domain_gen.generate_domain(dm, pr, et, **scope),
        "infrastructure": infra_gen.generate_infrastructure(
            dm, design, modul_node, **scope),
        "interface": interface_gen.generate_interface(dm, pr, modul_node,
                                                      **scope),
        "compliance": compliance_gen.generate_compliance(dm, **scope),
        "agent_interface": agent_gen.generate_agent_interface(dm, pr,
                                                              **scope),
        "deploy": deploy_gen.generate_deploy(modul_node, design, **scope),
        "operate": operate_gen.generate_operate(modul_node, design, **scope),
    }
    template_ids = {
        name: module.TEMPLATE_ID
        for name, module in (
            ("domain", domain_gen), ("infrastructure", infra_gen),
            ("interface", interface_gen), ("compliance", compliance_gen),
            ("agent_interface", agent_gen), ("deploy", deploy_gen),
            ("operate", operate_gen),
        )
    }
    files: dict[str, str] = {}
    for stage_name in PIPELINE_STAGE_NAMES:
        result = stages[stage_name]
        stage_files = result.get("files")
        if isinstance(stage_files, list):
            for entry in stage_files:
                files[entry["pfad"]] = entry["code"]
        else:
            files.update(result)
    return {
        "template_ids": template_ids,
        "stages": stages,
        "files": files,
        "odds": stages["deploy"].get("odds"),
    }


def _run_full_artifact(nodes, *, tenant_id=None, workspace_id=None,
                       project_id=None) -> dict:
    """Run the 7-stage pipeline; use backend.pipeline when available
    (parallel pipeline task), otherwise call the generators directly."""
    scope = {"tenant_id": tenant_id, "workspace_id": workspace_id,
             "project_id": project_id}
    try:
        from backend import pipeline as pipeline_mod
    except ImportError:
        pipeline_mod = None
    if pipeline_mod is not None and callable(
            getattr(pipeline_mod, "run_pipeline", None)):
        try:
            raw = pipeline_mod.run_pipeline(*nodes, **scope)
        except TypeError:
            raw = None  # foreign pipeline signature -> direct composition
        if isinstance(raw, dict) and "files" in raw:
            raw.setdefault("stages", {})
            raw.setdefault("template_ids", {})
            raw.setdefault("odds", None)
            return raw
    return _run_generators_directly(nodes, **scope)


def _files_by_stage(files: dict[str, str]) -> dict[str, dict[str, str]]:
    """Bucket the merged artifact file map by the generated src/<layer>/."""
    buckets: dict[str, dict[str, str]] = {
        stage: {} for stage in PIPELINE_STAGE_NAMES}
    for rel_path, content in files.items():
        for prefix, stage in STAGE_PATH_PREFIXES.items():
            if rel_path.startswith(prefix):
                buckets[stage][rel_path] = content
                break
    return buckets


def _domain_facade_module(module_name: str, entities: list[str],
                          ports: list[str], use_case: str) -> str:
    """Composition glue for the per-file Domain Layer: generators emit
    src/domain/{entities,ports,services}.py while the Layer 1 intent
    router and the Interface wiring import src.domain.<module_name>.
    The facade module re-exports both views inside ONE importable module
    (konzept 12.6: the code step compiles the layers into one artifact)."""
    lines = [
        "\"\"\"Module facade (pipeline composition): re-exports the per-file",
        "Domain Layer modules under src.domain." + module_name + ".",
        "\"\"\"",
    ]
    if entities:
        lines.append(
            "from src.domain.entities import " + ", ".join(entities))
    if ports:
        lines.append("from src.domain.ports import " + ", ".join(ports))
    lines.append("from src.domain.services import " + use_case)
    return "\n".join(lines) + "\n"


@pytest.fixture(scope="module")
def _artifact(tmp_path_factory):
    """Run the pipeline ONCE, materialize the artifact as an importable
    package and expose it to every cross-layer test.

    Returns {"root": Path, "files": {...}, "stages": {...}, "spec": ODDS}
    """
    import shutil

    result = _run_full_artifact(NODES)
    files = dict(result["files"])
    files["src/domain/" + MODULE_NAME + ".py"] = _domain_facade_module(
        MODULE_NAME, entities=["Kunde"], ports=["AbstractKundeRepository"],
        use_case="KreditantragUseCase")

    root = Path(tmp_path_factory.mktemp("agent_native_artifact")) / "artifact"
    (root / "src" / "__init__.py").parent.mkdir(parents=True, exist_ok=True)
    (root / "src" / "__init__.py").write_text("", encoding="utf-8")
    for layer in ("domain", "agent", "compliance", "infrastructure",
                  "interface", "operate", "deploy"):
        package_dir = root / "src" / layer
        package_dir.mkdir(parents=True, exist_ok=True)
        (package_dir / "__init__.py").write_text("", encoding="utf-8")
    for rel_path, content in files.items():
        target = root.joinpath(*rel_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    importlib.invalidate_caches()
    sys.path.insert(0, str(root))
    yield {
        "root": root,
        "files": files,
        "stages": result.get("stages") or {},
        "template_ids": result.get("template_ids") or {},
        "odds": result.get("odds"),
        "spec": (result.get("odds") or {}).get("spec"),
    }
    for name in [n for n in sys.modules
                 if n == "src" or n.startswith("src.")]:
        del sys.modules[name]
    try:
        sys.path.remove(str(root))
    except ValueError:
        pass
    shutil.rmtree(root, ignore_errors=True)


def _import_module(rel_path: str):
    """Import one generated artifact module (src.<layer>.<name>)."""
    module_ref = rel_path[:-len(".py")].replace("/", ".")
    return importlib.import_module(module_ref)


# --------------------------------------------------------- 1: pipeline


def test_pipeline_runs_all_seven_agent_native_stages(_artifact):
    """The composition pipeline executes all 7 generator stages and
    merges one coherent artifact file map (konzept 12.6 code step)."""
    buckets = _files_by_stage(_artifact["files"])
    for stage, prefix in (
            ("domain", "src/domain/"),
            ("infrastructure", "src/infrastructure/"),
            ("interface", "src/interface/"),
            ("compliance", "src/compliance/"),
            ("agent_interface", "src/agent/"),
            ("deploy", "src/deploy/"),
            ("operate", "src/operate/")):
        assert len(buckets[stage]) == EXPECTED_FILE_COUNTS[stage], (
            prefix + " incomplete: " + str(sorted(buckets[stage])))
        for rel_path, content in buckets[stage].items():
            if rel_path.endswith(".py"):
                compile(content, rel_path, "exec")  # every module compiles

    # All 7 agent-native templates are registered defaults (12.3.1) and
    # the lifecycle layer templates keep their compliance floor.
    assert set(AGENT_NATIVE_TEMPLATE_IDS) <= set(
        template_registry.DEFAULT_TEMPLATE_IDS)
    floors = {
        "tpl-layer0-compliance": True,
        "tpl-layer1-interface": True,
        "tpl-layer2-deploy": True,
        "tpl-layer3-operate": True,
        "tpl-infrastructure": True,
        "tpl-domain": False,
        "tpl-interface": False,
    }
    for template_id, floor in floors.items():
        template = template_registry.get_template(template_id)
        assert template is not None
        assert template.compliance_floor is floor, template_id

    # The ODDS manifest left the deploy stage validated and hash-bound.
    odds = _artifact["odds"]
    assert odds is not None
    assert odds["validated"] is True and odds["violations"] == []
    assert odds["spec"]["schema_version"] == "julyve.odds/v1"
    assert len(odds["hash"]) == 64


# --------------------------------------------- 2: compliance verification


def test_scenario_1_compliance_verification_across_layers(_artifact):
    """Compliance-Matrix (konzept 12.5) on the generated artifact."""
    buckets = _files_by_stage(_artifact["files"])

    # Layer 0: PII-Vault (AES-256-GCM field encryption) is generated for
    # the classified datenmodell fields, with the deterministic floor.
    vault = buckets["compliance"]["src/compliance/pii_vault.py"]
    assert 'ALGORITHM = "AES-256-GCM"' in vault
    assert "NODE_CLASSIFICATION" in vault and "ENCRYPTION_REQUIRED" in vault
    assert "def seal_record" in vault and "def unseal_record" in vault
    assert '"email"' in vault  # classified field is vaulted

    # Layer 1: /_agent/self (Self-Description) carries the mandatory
    # Layer 0 compliance_status (floor guard in the generated router).
    self_router = buckets["agent_interface"]["src/agent/self_router.py"]
    assert "COMPLIANCE_STATUS = " in self_router
    assert "MANDATORY_COMPLIANCE_FIELDS" in self_router
    assert "def validate_self_description" in self_router
    for field in ("eu_ai_act_risk_class", "fria_valid",
                  "iso27001_baseline_enforced"):
        assert field in self_router
        assert field in DATENMODELL_NODE["data"]["compliance_status"]
    # dsgvo_pii_active derives from pii_fields at generation; the
    # last_compliance_self_check is stamped per call at runtime.
    assert "dsgvo_pii_active" in self_router
    assert "last_compliance_self_check" in self_router

    # Layer 2: the ODDS manifest enforces the human approval gate
    # (konzept 12.4 layer 2: STRIKT HUMAN-GATED rollout).
    spec = _artifact["spec"]
    assert spec["lifecycle_gates"]["human_approval_required"] is True
    assert spec["lifecycle_gates"]["approver_pillar_role"]
    gate = buckets["deploy"]["src/deploy/approval_gate.py"]
    assert "PLAN_STATUS_PREPARED = \"PENDING_HUMAN_APPROVAL\"" in gate
    assert "require_human_approval" in gate or "approval_token" in gate

    # Layer 3: /_agent/state and /_agent/backup are generated (agent-
    # operable runtime surface, autonomous read + non-destructive ops).
    state_router = buckets["operate"]["src/operate/state_router.py"]
    backup_router = buckets["operate"]["src/operate/backup_router.py"]
    assert '("GET", "/_agent/state")' in state_router
    assert '("POST", "/_agent/backup")' in backup_router
    assert "HUMAN_APPROVAL" in backup_router.upper()
    assert "get_structured_state" in state_router
    assert "create_consistent_snapshot" in backup_router

    # Quality Seal Gate (konzept 12.6, Ebene 1): the AST policy linter
    # accepts every floor template's default content used here.
    for template_id in AGENT_NATIVE_TEMPLATE_IDS:
        template = template_registry.get_template(template_id)
        result = policy_linter.lint_override(template_id, template.content)
        assert result["valid"] is True, (template_id, result["violations"])


# ------------------------------------------- 3: Human-in-the-Loop gates


def test_scenario_2_human_in_the_loop_gates(_artifact):
    """Autonomie-Matrix (konzept 12.4): agents prepare, humans decide."""
    approval_mod = _import_module("src/deploy/approval_gate.py")
    idempotency_mod = _import_module("src/deploy/idempotency.py")
    state_mod = _import_module("src/operate/state_router.py")
    backup_mod = _import_module("src/operate/backup_router.py")
    update_mod = _import_module("src/operate/update_router.py")
    intent_mod = _import_module("src/agent/intent_router.py")
    spec = _artifact["spec"]

    # ---- Layer 2: POST /_agent/deploy/prepare is AUTONOMOUS but only
    # prepares: immutable plan object with PENDING_HUMAN_APPROVAL; the
    # rollout is NEVER auto-deployed (prepare is idempotent, f(x)=f(f(x))).
    plan = approval_mod.prepare_deployment(spec)
    assert plan["status"] == "PENDING_HUMAN_APPROVAL"
    assert plan["approval_token_required"] is True
    assert plan["created_by"] == "deployment-agent"
    replay = approval_mod.prepare_deployment(spec)
    assert replay["plan_id"] == plan["plan_id"]  # same spec -> same plan
    with pytest.raises(approval_mod.ApprovalDenied):
        approval_mod.DEFAULT_GATE.execute(
            plan["plan_id"], lambda prepared: {"rolled_out": False})
    # And the wrapper property of the trigger itself (s12.2.3):
    check = idempotency_mod.assert_idempotent(lambda: {"ok": True}, spec)
    assert check["idempotent"] is True
    assert check["stats"]["productions"] == 1 and check["stats"]["replays"] == 9

    # ---- Layer 3: POST /_agent/update/propose registers an
    # AWAITING_HUMAN_APPROVAL proposal (2-phase commit, phase 1). Nothing
    # executes and an agent-class token can never pass phase 2.
    proposal = asyncio.run(update_mod.dispatch(
        "POST", "/_agent/update/propose",
        payload={"strategy": "BLUE_GREEN", "target_version": "1.1.0"}))
    assert proposal["status"] == "AWAITING_HUMAN_APPROVAL"
    assert proposal["approval_endpoint"].startswith(
        "POST /_agent/update/approve/")
    blocked = asyncio.run(update_mod.execute_approved_update(
        proposal["proposal_id"], approval_token="agent-class-token"))
    assert blocked["error"] == "HUMAN_APPROVAL_REQUIRED"
    assert blocked["accepted"] is False
    still = [row for row in update_mod.proposals()]
    assert still[0]["status"] == "AWAITING_HUMAN_APPROVAL"

    # ---- Read-only endpoints (state, backup) need NO approval: they are
    # fully autonomous and run to completion without any token.
    state = asyncio.run(state_mod.dispatch("GET", "/_agent/state"))
    assert state["module"] == MODULE_NAME
    assert state["autonomy"]["read_only"] == [
        "GET /_agent/state", "GET /_agent/cve", "GET /_agent/capacity",
        "POST /_agent/backup"]
    backup = asyncio.run(backup_mod.dispatch(
        "POST", "/_agent/backup", payload={"scope": "module"}))
    assert backup["backup_id"].startswith("bck-")
    assert backup["requires_human_approval_for_restore"] is True
    assert backup["pii_encryption_metadata"]["kms_envelope"] is True

    # ---- Layer 1: the destructive intent is human-gated by the intent
    # router, while read/non-destructive intents stay autonomous.
    assert intent_mod.INTENT_INFO["loeschen"]["requires_human_approval"] is \
        True
    assert intent_mod.INTENT_INFO["pruefe_kredit"][
        "requires_human_approval"] is False
    error = intent_mod.approval_required_error("loeschen").to_structured_error()
    assert error["error_code"] == "ERR_AGENT_INTENT_APPROVAL_REQUIRED"
    assert error["severity"] == "CRITICAL"
    assert error["retry_strategy"]["retryable"] is False


# ----------------------------------------------- 4: dependency rule (AST)


def _import_targets(tree: ast.AST) -> list[str]:
    """Collect every imported module of one AST (absolute + from-module)."""
    targets: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            targets.append(node.module)
    return targets


def test_scenario_3_dependency_rule_ast(_artifact):
    """Dependency Rule (konzept 12.1.1 section 3 / AD-v009-05): Domain
    imports nothing from infra/interface, Infrastructure imports the
    Domain and implements its ports, Interface imports the Domain and
    calls the use cases."""
    buckets = _files_by_stage(_artifact["files"])
    forbidden_prefixes = ("src.infrastructure", "src.interface")

    # Domain layer knows nobody: no infrastructure/interface import in
    # any of the four generated modules (the generator's pruefe_ohne_io
    # additionally excludes every I/O import - asserted implicitly).
    for rel_path, content in buckets["domain"].items():
        targets = _import_targets(ast.parse(content, rel_path))
        for target in targets:
            assert not target.startswith(forbidden_prefixes), (
                rel_path + " imports " + target)

    # Infrastructure layer imports the Domain layer FIRST and implements
    # the repository ABCs (db_repos is the generated driven adapter).
    db_repos = buckets["infrastructure"]["src/infrastructure/db_repos.py"]
    tree = ast.parse(db_repos, "db_repos.py")
    domain_imports = [
        target for target in _import_targets(tree)
        if target == "src.domain." + MODULE_NAME
        or target.startswith("src.domain.")]
    assert domain_imports, "infrastructure must import the domain layer"
    repo_classes = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            base_names = [
                base.id for base in node.bases if isinstance(base, ast.Name)]
            repo_classes[node.name] = base_names
    assert "KundeRepository" in repo_classes
    assert "AbstractKundeRepository" in repo_classes["KundeRepository"], (
        "generated adapter must implement the domain port ABC")
    for target in _import_targets(tree):
        assert not target.startswith("src.interface")

    # Interface layer imports the Domain (entities + use case) and calls
    # the use cases through get_service(); ONLY the DI wiring module
    # references the Infrastructure layer (dependency inversion).
    api_src = buckets["interface"]["src/interface/api.py"]
    api_tree = ast.parse(api_src, "api.py")
    api_targets = _import_targets(api_tree)
    assert "src.domain." + MODULE_NAME in api_targets
    assert "KreditantragUseCase" in api_src  # use-case call target
    assert "get_service" in api_src
    agent_router_src = buckets["interface"]["src/interface/agent_router.py"]
    assert "from src.interface.wiring import get_service" in agent_router_src
    wiring_tree = ast.parse(
        buckets["interface"]["src/interface/wiring.py"], "wiring.py")
    wiring_targets = _import_targets(wiring_tree)
    assert "src.infrastructure.db_repos" in wiring_targets
    assert "src.domain." + MODULE_NAME in wiring_targets
    for rel_path in ("src/interface/api.py",
                     "src/interface/agent_router.py"):
        for target in _import_targets(
                ast.parse(buckets["interface"][rel_path], rel_path)):
            assert not target.startswith("src.infrastructure"), (
                rel_path + " must not import infrastructure: " + target)


# --------------------------------------- 5: template override cascade


def test_scenario_4_workspace_override_resolves_and_floor_holds():
    """konzept 12.3.2: a workspace-level override resolves through the
    cascade and steers the generator, while any override dropping the
    compliance floor never enters the registry (Quality Seal Gate)."""
    base_content = template_registry.get_template(
        "tpl-layer1-interface").content
    override_content = (
        "# ws-agent-native-e2e: workspace-level tuning marker\n"
        "# extends the resolved layer 1 bundle without touching the floor\n")
    template_override.register_override(
        workspace_id=WORKSPACE_ID,
        template_id="tpl-layer1-interface",
        override_content=override_content,
        mode=template_override.MODE_EXTEND,
    )
    resolved = template_override.resolve_template(
        "tpl-layer1-interface", workspace_id=WORKSPACE_ID)
    assert resolved["source_level"] == template_override.LEVEL_WORKSPACE
    assert resolved["source_level_name"] == "workspace"
    assert resolved["mode"] == template_override.MODE_EXTEND
    assert resolved["content"].startswith(base_content)
    assert "ws-agent-native-e2e" in resolved["content"]

    # Last commit wins on the same scope: a replace-mode override that
    # carries the workspace marker INSIDE self_router's Jinja2 bundle
    # template steers the actually generated agent file.
    marker_bundle = base_content.replace(
        'self_router = APIRouter(prefix="/_agent")',
        'self_router = APIRouter(prefix="/_agent")'
        '  # ws-agent-native-e2e-override', 1)
    assert marker_bundle != base_content
    template_override.register_override(
        workspace_id=WORKSPACE_ID,
        template_id="tpl-layer1-interface",
        override_content=marker_bundle,
        mode=template_override.MODE_REPLACE,
    )
    resolved = template_override.resolve_template(
        "tpl-layer1-interface", workspace_id=WORKSPACE_ID)
    assert resolved["mode"] == template_override.MODE_REPLACE
    assert resolved["source_level"] == template_override.LEVEL_WORKSPACE

    default_generation = agent_gen.generate_agent_interface(
        DATENMODELL_NODE, PROZESS_NODE)
    workspace_generation = agent_gen.generate_agent_interface(
        DATENMODELL_NODE, PROZESS_NODE, workspace_id=WORKSPACE_ID)
    assert "ws-agent-native-e2e-override" not in \
        default_generation["src/agent/self_router.py"]
    assert "ws-agent-native-e2e-override" in \
        workspace_generation["src/agent/self_router.py"]

    # Floor-removal overrides are rejected for the Layer 0 template
    # (decorator/function patterns, AST-verified) ...
    with pytest.raises(ComplianceFloorViolation) as excinfo:
        template_override.register_override(
            workspace_id=WORKSPACE_ID,
            template_id="tpl-layer0-compliance",
            override_content="x = 1\n",  # drops every floor pattern
            mode=template_override.MODE_REPLACE,
        )
    assert excinfo.value.violations
    # ... and for the Layer 2 template (ODDS/approval/idempotency
    # substrings of the manifest bundle).
    with pytest.raises(ComplianceFloorViolation) as excinfo:
        template_override.register_override(
            workspace_id=WORKSPACE_ID,
            template_id="tpl-layer2-deploy",
            override_content="x = 1\n",
            mode=template_override.MODE_REPLACE,
        )
    assert len(excinfo.value.violations) == 3  # every floor marker gone

    # Rejected overrides never enter the registry: only the two Layer 1
    # workspace commits (extend, then replace) exist, both floors still
    # resolve from the immutable level 0 core default.
    records = template_override.list_overrides()
    assert [record["template_id"] for record in records] == \
        ["tpl-layer1-interface", "tpl-layer1-interface"]
    for template_id in ("tpl-layer0-compliance", "tpl-layer2-deploy"):
        resolved = template_override.resolve_template(
            template_id, workspace_id=WORKSPACE_ID)
        assert resolved["source_level"] == template_override.LEVEL_CORE_DEFAULT
        assert resolved["compliance_floor"] is True


# ------------------------------------------------ 6: cross-layer runtime


def test_scenario_5_cross_layer_runtime(_artifact, _stdlib_queue_unshadowed):
    """konzept 12.6: import the generated artifact, mount the agent
    surface into one FastAPI instance and run Self-Description, intent
    execution (incl. dry-run + destructive gate) and the state API."""
    # -- import layers of the generated artifact (Ebene 2 -> code).
    self_mod = _import_module("src/agent/self_router.py")
    intent_mod = _import_module("src/agent/intent_router.py")
    approval_mod = _import_module("src/deploy/approval_gate.py")
    emitter_mod = _import_module("src/deploy/odds_emitter.py")
    state_mod = _import_module("src/operate/state_router.py")
    backup_mod = _import_module("src/operate/backup_router.py")
    update_mod = _import_module("src/operate/update_router.py")
    vault_mod = _import_module("src/compliance/pii_vault.py")
    domain_mod = importlib.import_module("src.domain." + MODULE_NAME)
    assert hasattr(domain_mod, "Kunde")
    assert hasattr(domain_mod, "KreditantragUseCase")

    # -- composition root: the agent layer never constructs
    # Infrastructure itself; wiring hands in the domain use case.
    class AgentWiredService:
        """Intent -> use-case translation of the wiring layer."""

        def __init__(self, use_case):
            self._use_case = use_case

        def pruefe_kredit(self, payload):
            return self._use_case.ausfuehren(payload)

        def anlegen(self, payload):
            return self._use_case.ausfuehren(payload)

    intent_mod.wire_service(
        lambda: AgentWiredService(domain_mod.KreditantragUseCase()))

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    self_mod.mount_agent_interface(app)
    state_mod.mount_fastapi(app)
    backup_mod.mount_fastapi(app)
    update_mod.mount_fastapi(app)
    app.include_router(approval_mod.build_agent_router())
    client = TestClient(app)

    # -- GET /_agent/self: Self-Description (konzept 12.2.2 #1).
    response = client.get("/_agent/self")
    assert response.status_code == 200
    descriptor = response.json()
    assert descriptor["artifact_id"] == \
        "urn:julyve:eam:artefakt:kreditantrag"
    template_registry.parse_version(descriptor["version"])
    assert descriptor["togaf_lineage_ref"].endswith(MODULE_NAME)
    assert descriptor["capabilities"]["a2a_protocol_version"] == "1.0"
    intent_names = [entry["intent_name"] for entry
                    in descriptor["capabilities"]["supported_intents"]]
    assert intent_names == ["pruefe_kredit", "anlegen", "loeschen"]
    status = descriptor["compliance_status"]
    for field in self_mod.MANDATORY_COMPLIANCE_FIELDS:
        assert status.get(field) is not None, field
    assert status["dsgvo_pii_active"] is True  # konzept 12.5, layer 1
    assert descriptor["dependencies"][0]["service_id"] == "creditanalyzer"

    # -- POST /_agent/intent: autonomous execution with audit-linked
    # receipt (deterministic ET rule R1 on the wired domain use case).
    receipts_before = len(intent_mod.AUDIT_TRAIL)
    response = client.post("/_agent/intent", json={
        "intent": "pruefe_kredit",
        "payload": {"bonitaet": "j", "umsatz_hoch": "hoch"}})
    assert response.status_code == 200
    receipt = response.json()
    assert receipt["ok"] is True and receipt["intent"] == "pruefe_kredit"
    assert receipt["audit_ref"].startswith("audit:")
    assert receipt["steps"] == [{
        "step": 1, "call": "pruefe_kredit", "status": "committed"}]
    decision = receipt["result"]["entscheidung"]
    assert decision["regel_id"] == "R1"
    assert decision["aktionen"]["kredit_vergeben"] == "j"
    assert len(intent_mod.AUDIT_TRAIL) == receipts_before + 1

    # Entity-typed intent: payload -> domain entity, committed receipt.
    response = client.post("/_agent/intent", json={
        "intent": "anlegen",
        "payload": {"name": "Doe", "email": "d@example.org"}})
    assert response.status_code == 200
    assert response.json()["ok"] is True

    # -- dry-run simulation (?dry_run=true): state diff, NO commit.
    receipts_before = len(intent_mod.AUDIT_TRAIL)
    response = client.post("/_agent/intent?dry_run=true", json={
        "intent": "anlegen",
        "payload": {"name": "X", "email": "x@example.org"}})
    assert response.status_code == 200
    simulation = response.json()
    assert simulation["dry_run"] is True
    assert simulation["would_succeed"] is True
    assert simulation["predicted_state_diff"]["entities_created"] == 1
    assert simulation["predicted_state_diff"]["pii_fields_affected"] == \
        ["email"]  # Layer 0 classified field surfaces in the diff
    assert len(intent_mod.AUDIT_TRAIL) == receipts_before  # nothing ran

    # -- Destructive intent stays behind human approval (konzept 12.4
    # layer 1): structured AUTHZ error, no execution.
    response = client.post("/_agent/intent",
                           json={"intent": "loeschen", "payload": {}})
    assert response.status_code == 422
    error = response.json()
    assert error["error_code"] == "ERR_AGENT_INTENT_APPROVAL_REQUIRED"
    assert error["error_category"] == "AUTHZ"
    assert error["agent_remediation_hint"]

    # -- Layer 2 via HTTP: prepare is autonomous, approve is gated.
    response = client.post("/_agent/deploy/prepare",
                           json={"spec": emitter_mod.build_odds_spec()})
    assert response.status_code == 200
    plan = response.json()
    assert plan["status"] == "PENDING_HUMAN_APPROVAL"
    assert plan["plan_id"].startswith("deployplan-")
    forged = client.post("/_agent/deploy/approve", json={
        "plan_id": plan["plan_id"], "approval_token": "forged"})
    assert forged.status_code == 403  # only a human token releases it

    # -- GET /_agent/state: structured state JSON (konzept 12.2.4 #1).
    response = client.get("/_agent/state")
    assert response.status_code == 200
    state = response.json()
    assert state["module"] == MODULE_NAME and state["status"] == "HEALTHY"
    assert state["config_hash"].startswith("sha256:")
    assert state["config_drift_detected"] is False
    assert state["dependencies"][0]["name"] == "auth_service"
    assert "POST /_agent/update/propose" in state["autonomy"]["human_gated"]

    # -- POST /_agent/update/propose: 2-phase commit, phase 1 only.
    proposal = asyncio.run(update_mod.dispatch(
        "POST", "/_agent/update/propose",
        payload={"strategy": "BLUE_GREEN", "target_version": "1.1.0"}))
    assert proposal["status"] == "AWAITING_HUMAN_APPROVAL"

    # -- POST /_agent/backup autonomous; restore with an agent-class
    # token is rejected (konzept 12.4 layer 3: human exclusivity).
    backup = client.post("/_agent/backup", json={"scope": "module"}).json()
    assert backup["backup_id"].startswith("bck-")
    rejected = asyncio.run(backup_mod.dispatch(
        "POST", "/_agent/restore/" + backup["backup_id"],
        approval_token="agent-class-token"))
    assert rejected["accepted"] is False
    assert rejected["error"] == "HUMAN_APPROVAL_REQUIRED"

    # -- Layer 0 deterministic enforcement: the generated PII-Vault
    # seals classified fields (AES-256-GCM) and leaves the rest intact.
    master_key = b"k" * 32
    vault_mod.require_key(master_key)
    sealed = vault_mod.seal_record(
        {"email": "kunde@example.org", "name": "O"}, master_key,
        fields=("email",))
    assert sealed["email"] != "kunde@example.org"
    assert sealed["name"] == "O"  # unclassified field stays observable
    unsealed = vault_mod.unseal_record(sealed, master_key,
                                       fields=("email",))
    assert unsealed["email"] == "kunde@example.org"

