# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E tests: the generated software from the Anwender perspective.

Konzept v009 13_agent_native_software.md s12.1 (Einleitung &
Paradigmenwechsel) + s12.4 (Human-in-the-Loop Autonomie-Matrix).
Kanban task t_d0380eb6.

While backend/tests/e2e_agent_native.py drives the 7 generator stages as
UNIT surfaces, THIS file walks one real user journey end-to-end: the
Anwender models a minimal TOGAF tree in the test DB (idee -> datenmodell /
prozess / entscheidungstabelle / design / modul), the code generator
pipeline (backend/generators/pipeline.assemble_artifact) assembles it
into one runnable artifact, and the resulting agent-native software is
then exercised exactly as konzept 12.1 promises:

1. Software generieren (Anwender):
   tree in the test DB, pipeline call, the artifact is an importable
   Python package, app.py exists and RUNS (subprocess: import app,
   OpenAPI exposes the agent surface, the generated DI wiring resolves
   the infrastructure adapter into the domain use case).
2. Agent erkundet Software: GET /_agent/self (Self-Description,
   konzept 12.2.2 #1), GET /_agent/state (structured state, 12.2.4 #1),
   POST /_agent/intent {intent: health_check} (autonomous execution with
   audit-linked receipt, konzept 12.2.2 #5 + 12.4 layer 1).
3. Deployment vorbereiten (Layer 2, konzept 12.4): POST
   /_agent/deploy/prepare -> immutable plan PENDING_HUMAN_APPROVAL with
   the ODDS spec (human_approval_required=true); NOTHING is auto-deployed
   (agents prepare, humans decide).
4. Backup erstellen (Layer 3, konzept 12.4): POST /_agent/backup is
   FULLY AUTONOMOUS -> backup_id + restore_endpoint without any approval
   token; restore stays human-gated.
5. Compliance-Verletzung abfangen (konzept 12.3.2 + 12.6 Quality Seal
   Gate): ODDS without human_approval_required -> rejected by the ODDS
   validator; a template override removing the PII-Vault -> rejected by
   the policy linter; the generated artifact stays compliant.

The agent scenarios mount the artifact's OWN generated Layer 1-3 router
modules (self/intent, deploy gate, state/backup) into one FastAPI app -
the konzept 12.2.2 Layer-1 surface is the canonical /_agent API; app.py
composes it alongside the interface bundle (verified structurally in
scenario 1). Business intents are wired through the artifact's own
generated DI wiring (src.interface.wiring.get_service) via the
wire_service() composition hook - the konzept 12.1.1 DI contract.

Run inside the test container:
    docker exec -w /app/backend/tests aistudio-test \
        python -m pytest e2e_user_perspective.py -q
ASCII-only file per project convention.
"""
from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from backend import odds_validator
from backend import policy_linter
from backend import storage
from backend import template_override
from backend import template_registry
from backend.generators.pipeline import assemble_artifact
from backend.template_override import ComplianceFloorViolation

WORKSPACE_ID = "ws-user-perspective-e2e"
MODULE_NAME = "gesundheitsdienst"
ARTIFACT_ID = "urn:julyve:eam:artefakt:gesundheitsdienst"
ARTIFACT_VERSION = "1.2.0"
USE_CASE_CLASS = "GesundheitsdienstService"

# ------------------------------------------------------------------ tree
# The Anwender's minimal Ebene-2 tree, modeled in the TEST DB via
# backend.storage (idee as project root, konzept 12.6 Ebene 2):

IDEE_DATA = {
    "use_case": "Gesundheitsdienst der Klinik-Plattform",
}
DATENMODELL_DATA = {
    "module_name": MODULE_NAME,
    "artifact_id": ARTIFACT_ID,
    "version": ARTIFACT_VERSION,
    "entitaeten": [
        {"name": "Befund", "attribute": ["id", "name", "email", "befundtext"]},
    ],
    "entities": [
        {"name": "Befund", "felder": ["id", "name", "email", "befundtext"]},
    ],
    "pii_fields": ["email", "name"],
    "pii_classification": "personal",
    "dependencies": [
        {"service_id": "auth", "contract_version": "1.0.0",
         "status": "HEALTHY"},
    ],
    "compliance_status": {
        "eu_ai_act_risk_class": "LIMITED_RISK",
        "fria_valid": True,
        "iso27001_baseline_enforced": True,
    },
    "retention_days": 1095,
}
PROZESS_DATA = {
    "module_name": MODULE_NAME,
    "service": "gesundheitsdienst_service",
    "aktionen": [
        {"name": "health_check", "description": (
            "Liveness-/Entscheidungs-Check des Gesundheitsdienstes")},
    ],
}
ET_DATA = {
    "bedingungen": [{"name": "gesund"}],
    "aktionen": [{"name": "status_ok"}],
    "regeln": [
        {"id": "R1", "bedingungen": {"gesund": "j"},
         "aktionen": {"status_ok": "gruen"}},
        {"id": "R2", "bedingungen": {"gesund": "n"},
         "aktionen": {"status_ok": "rot"}},
    ],
}
DESIGN_DATA = {
    "module_name": MODULE_NAME,
    "odds": {"required_jurisdiction": ["EU-CENTRAL-1", "DE-FRA"]},
    "services": [],
}
MODUL_DATA = {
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
}

TREE_PLAN = (
    # (type, title, parent-key-in-tree, data)
    ("idee", "Gesundheitsdienst", None, IDEE_DATA),
    ("datenmodell", "Befunddatenmodell", "idee", DATENMODELL_DATA),
    ("prozess", "Gesundheitsdienst", "idee", PROZESS_DATA),
    ("entscheidungstabelle", "Gesundheitsentscheidung", "prozess", ET_DATA),
    ("design", "Architektur (EU-Compose)", "idee", DESIGN_DATA),
    ("modul", "Gesundheitsdienst", "idee", MODUL_DATA),
)


@pytest.fixture(autouse=True)
def _hermetic_registry():
    """Hermetic template registry + override state for every test."""
    template_registry.reset_registry()
    template_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    template_override.clear_overrides()


@pytest.fixture()
def _stdlib_queue_unshadowed():
    """Un-shadow the stdlib 'queue' module (conftest inserts /app/backend
    itself into sys.path; backend/queue.py shadows stdlib queue and breaks
    the anyio asyncio portal behind the TestClient - same mechanism as
    tests/e2e_agent_native.py)."""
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


# ------------------------------------------- module-scoped user journey


@pytest.fixture(scope="module")
def _software(tmp_path_factory):
    """The Anwender journey, executed ONCE: minimal TOGAF tree in the
    test DB, generated with the code pipeline, artifact importable.

    Yields {"tree": {...}, "nodes": {...}, "artifact": Path, "result": ...}.
    """
    # -- 1. hermetic test DB (backend.storage flat-file store).
    db_dir = tmp_path_factory.mktemp("user_db")
    gesichert = (storage.DATA_DIR, storage.OBJEKTE_DIR,
                 storage.INDEX_DB, storage.KANBAN_DB)
    storage.DATA_DIR = db_dir
    storage.OBJEKTE_DIR = db_dir / "objekte"
    storage.INDEX_DB = db_dir / ".ki-dev" / "index.db"
    storage.KANBAN_DB = db_dir / ".ki-dev" / "kanban.db"
    sys_path_added = None
    try:
        template_override.clear_overrides()
        template_registry.reset_registry()
        template_registry.register_default_templates()
        ids: dict = {}
        for type_, title, parent_key, data in TREE_PLAN:
            parent = ids.get(parent_key)
            obj = storage.neues_objekt(type_, title, parent=parent, data=data)
            ids[type_] = obj["id"]
        baum = {key: storage.lade_objekt(oid) for key, oid in ids.items()}

        # -- 2. generate the software (konzept 12.6 code step).
        out_dir = tmp_path_factory.mktemp("user_artifact") / "artifact"
        ergebnis = assemble_artifact(
            baum["datenmodell"], baum["prozess"],
            baum["entscheidungstabelle"], baum["modul"], baum["design"],
            workspace_id=WORKSPACE_ID, out_dir=str(out_dir))
        assert ergebnis["compliance_check"]["all_ok"] is True, (
            ergebnis["compliance_check"]["assembly_problems"])

        # -- 3. make the artifact importable for the agent scenarios.
        sys_path_added = str(out_dir)
        sys.path.insert(0, sys_path_added)
        importlib.invalidate_caches()
        yield {
            "ids": ids,
            "tree": baum,
            "nodes": (
                baum["datenmodell"], baum["prozess"],
                baum["entscheidungstabelle"], baum["modul"], baum["design"]),
            "artifact": out_dir,
            "result": ergebnis,
        }
    finally:
        if sys_path_added:
            for name in [n for n in sys.modules
                         if n == "src" or n.startswith("src.")
                         or n == "julyve" or n.startswith("julyve.")]:
                del sys.modules[name]
            try:
                sys.path.remove(sys_path_added)
            except ValueError:
                pass
        (storage.DATA_DIR, storage.OBJEKTE_DIR,
         storage.INDEX_DB, storage.KANBAN_DB) = gesichert


@pytest.fixture()
def _imported(_software):
    """Import one module of the generated artifact (src.<layer>.<name>)."""
    cache: dict = {}

    def _import(rel_path: str):
        module_ref = rel_path[:-len(".py")].replace("/", ".")
        if module_ref not in cache:
            cache[module_ref] = importlib.import_module(module_ref)
        return cache[module_ref]

    return _import


def _agent_app(_imported):
    """Mount the artifact's OWN Layer 1-3 agent surface into ONE FastAPI
    app (konzept 12.2.2 Layer 1 + 12.2.3 Layer 2 + 12.2.4 Layer 3) and
    wire business intents through the artifact's generated DI wiring
    (src.interface.wiring.get_service) onto the generated use case via
    the wire_service() composition hook (konzept 12.1.1)."""
    self_mod = _imported("src/agent/self_router.py")
    intent_mod = _imported("src/agent/intent_router.py")
    approval_mod = _imported("src/deploy/approval_gate.py")
    state_mod = _imported("src/operate/state_router.py")
    backup_mod = _imported("src/operate/backup_router.py")
    wiring = _imported("src/interface/wiring.py")

    class AnwenderDienst:
        """Composition adapter (konzept 12.1.1): intents reach the
        generated use case through the DI container - one intent, one
        transactionally safe use-case call."""

        def __init__(self, use_case):
            self._use_case = use_case

        async def health_check(self, payload):
            return await self._use_case.ausfuehren(payload)

    intent_mod.wire_service(
        lambda: AnwenderDienst(wiring.get_service()))

    from fastapi import FastAPI

    app = FastAPI(title=MODULE_NAME)
    self_mod.mount_agent_interface(app)          # /_agent/self + /intent
    app.include_router(approval_mod.build_agent_router())
    state_mod.mount_fastapi(app)                 # GET /_agent/state
    backup_mod.mount_fastapi(app)                # POST /_agent/backup
    from fastapi.testclient import TestClient
    return app, TestClient(app), {
        "self": self_mod, "intent": intent_mod,
        "approval": approval_mod, "state": state_mod, "backup": backup_mod,
    }


def _decision(payload) -> dict:
    ent = payload.get("entscheidung") if isinstance(payload, dict) else None
    return ent if isinstance(ent, dict) else {}


# ------------------------------------------------------- 1: generieren


def test_scenario_1_software_generieren_runnable_artifact(_software):
    """The Anwender models the minimal tree in the test DB; the pipeline
    assembles ONE importable, RUNNABLE Python package (konzept 12.1:
    the artifact is executable code, not a passive target)."""
    verzeichnis = Path(_software["artifact"])
    baum = _software["tree"]

    # The tree lives in the test DB with konzept lineage: idee is the
    # project root, every Ebene-2 artifact hangs below it.
    idee = baum["idee"]
    assert idee["type"] == "idee" and idee["parent"] is None
    assert set(idee["children"]) == {
        _software["ids"][key]
        for key in ("datenmodell", "prozess", "design", "modul")}
    assert baum["entscheidungstabelle"]["parent"] == _software["ids"]["prozess"]
    assert storage.lade_objekt(_software["ids"]["modul"]) is not None

    # Pipeline ran all 7 stages (konzept 12.3.1) with their templates.
    trace_steps = tuple(
        (entry["step"], entry["template_id"])
        for entry in _software["result"]["template_trace"])
    assert trace_steps == (
        ("1_domain", "tpl-domain"),
        ("2_infrastructure", "tpl-infrastructure"),
        ("3_interface", "tpl-interface"),
        ("4_compliance", "tpl-layer0-compliance"),
        ("5_agent_interface", "tpl-layer1-interface"),
        ("6_deploy", "tpl-layer2-deploy"),
        ("7_operate", "tpl-layer3-operate"))

    # The composition root exists and declares the runnable entry point.
    app_py = verzeichnis / "app.py"
    assert app_py.is_file()
    content = app_py.read_text(encoding="utf-8")
    assert "uvicorn.run(app, host=\"0.0.0.0\", port=8080)" in content
    assert "create_agent_native_app()" in content

    # Every layer directory is a real Python package; the domain facade
    # module src/domain/<module_name>.py resolves the import names the
    # interface/agent templates use (konzept 12.6 assembly glue).
    for layer in ("domain", "infrastructure", "interface", "compliance",
                  "agent", "deploy", "operate"):
        assert (verzeichnis / "src" / layer / "__init__.py").is_file(), layer
    assert (verzeichnis / "src" / "domain" / (MODULE_NAME + ".py")).is_file()
    assert (verzeichnis / "src" / "compliance" / "pii_vault.py").is_file()

    # RUNTIME (subprocess, cwd = artifact root): the package imports
    # standalone, app.py builds the agent-native FastAPI app, the agent
    # surface is exposed and the generated DI wiring resolves the
    # infrastructure adapter into the domain use case (konzept 12.1.1).
    probe = (
        "import asyncio\n"
        "import app as entry\n"
        "assert entry.app is not None and entry.app.title\n"
        "schema = entry.app.openapi()\n"
        "agent_paths = [p for p in schema['paths'] if '/_agent' in p]\n"
        "assert '/_agent/self' in agent_paths, agent_paths\n"
        "assert '/_agent/intent' in agent_paths, agent_paths\n"
        "assert '/_agent/deploy/prepare' in agent_paths, agent_paths\n"
        "assert '/_agent/state' in agent_paths, agent_paths\n"
        "assert '/_agent/backup' in agent_paths, agent_paths\n"
        "from src.interface.wiring import get_service\n"
        "assert entry.app.state.get_service is get_service\n"
        "service = get_service()\n"
        "assert service is not None\n"
        "entscheidung = asyncio.new_event_loop().run_until_complete(\n"
        "    service.ausfuehren({'gesund': 'j'}))\n"
        "assert entscheidung['entscheidung']['regel_id'] == 'R1', "
        "entscheidung\n"
        "print('runtime-ok')\n"
    )
    ergebnis = subprocess.run(
        [sys.executable, "-c", probe], cwd=str(verzeichnis),
        capture_output=True, text=True, timeout=300)
    assert ergebnis.returncode == 0, ergebnis.stderr
    assert "runtime-ok" in ergebnis.stdout


# ----------------------------------------------- 2: agent erkundet


def test_scenario_2_agent_erkundet_software(_software, _imported,
                                            _stdlib_queue_unshadowed):
    """A foreign agent introspects the generated software autonomously:
    GET /_agent/self (Self-Description), GET /_agent/state (State) and
    POST /_agent/intent {intent: health_check} execute non-destructive
    business logic (konzept 12.2.2 + 12.4 layer 1: autonomous within
    policy boundaries)."""
    _app, client, mods = _agent_app(_imported)
    self_mod = mods["self"]
    intent_mod = mods["intent"]

    # -- GET /_agent/self: the Self-Description (konzept 12.2.2 #1).
    response = client.get("/_agent/self")
    assert response.status_code == 200
    descriptor = response.json()
    assert descriptor["artifact_id"] == ARTIFACT_ID
    assert descriptor["version"] == ARTIFACT_VERSION
    template_registry.parse_version(descriptor["version"])  # semver
    assert descriptor["togaf_lineage_ref"].endswith(MODULE_NAME)

    faehigkeiten = descriptor["capabilities"]
    assert faehigkeiten["a2a_protocol_version"] == "1.0"
    intents = faehigkeiten["supported_intents"]
    assert [entry["intent_name"] for entry in intents] == ["health_check"]
    assert intents[0]["requires_human_approval"] is False
    assert intents[0]["destructive"] is False

    status = descriptor["compliance_status"]
    for feld in self_mod.MANDATORY_COMPLIANCE_FIELDS:
        assert status.get(feld) is not None, feld
    assert status["dsgvo_pii_active"] is True      # pii_fields = kennung
    assert status["eu_ai_act_risk_class"] == "LIMITED_RISK"
    self_mod.validate_self_description(descriptor)  # floor, konzept 12.3.2
    assert descriptor["dependencies"][0]["service_id"] == "auth"

    # -- GET /_agent/state: the structured state JSON (konzept 12.2.4 #1).
    response = client.get("/_agent/state")
    assert response.status_code == 200
    state = response.json()
    assert state["module"] == MODULE_NAME
    assert state["status"] == "HEALTHY"            # deps up, no drift
    assert state["config_hash"].startswith("sha256:")
    assert state["config_drift_detected"] is False
    assert state["dependencies"][0]["base_url"] == "http://auth.internal:8080"
    assert state["dependencies"][0]["status"] == "UP"
    assert state["dependencies"][0]["criticality"] == "critical"
    assert isinstance(state["active_cve_alerts"], list)

    # -- POST /_agent/intent {intent: health_check}: autonomous
    # execution; the receipt is audit-linked and deterministic (ET rule
    # R1 evaluated by the generated use case over the DI wiring).
    vorher = len(intent_mod.AUDIT_TRAIL)
    response = client.post("/_agent/intent", json={
        "intent": "health_check", "payload": {"gesund": "j"}})
    assert response.status_code == 200
    receipt = response.json()
    assert receipt["ok"] is True
    assert receipt["intent"] == "health_check"
    assert receipt["module"] == MODULE_NAME
    assert receipt["audit_ref"].startswith("audit:")
    assert receipt["steps"] == [{
        "step": 1, "call": "health_check", "status": "committed"}]
    entscheidung = _decision(receipt["result"])
    assert entscheidung["regel_id"] == "R1"
    assert entscheidung["aktionen"]["status_ok"] == "gruen"
    assert len(intent_mod.AUDIT_TRAIL) == vorher + 1


# --------------------------------------- 3: deployment vorbereiten


def test_scenario_3_deployment_vorbereiten_human_gate(_software, _imported,
                                                      _stdlib_queue_unshadowed):
    """Layer 2 (konzept 12.4): POST /_agent/deploy/prepare is autonomous
    but ONLY prepares - an immutable plan with the ODDS spec and
    human_approval_required=true; the rollout is NEVER auto-deployed and
    an agent-class token can never pass POST /_agent/deploy/approve."""
    _app, client, mods = _agent_app(_imported)
    approval_mod = mods["approval"]
    emitter = _imported("src/deploy/odds_emitter.py")

    spec = emitter.build_odds_spec()
    response = client.post("/_agent/deploy/prepare", json={"spec": spec})
    assert response.status_code == 200
    plan = response.json()
    assert plan["status"] == "PENDING_HUMAN_APPROVAL"
    assert plan["plan_id"].startswith("deployplan-")
    assert plan["created_by"] == "deployment-agent"
    assert plan["approval_token_required"] is True

    # The plan carries the ODDS spec incl. the non-optional Human-
    # Approval Gate (konzept 12.2.3 / 12.4 layer 2).
    plan_spec = plan["spec"]
    assert plan_spec["schema_version"] == "julyve.odds/v1"
    assert plan_spec["lifecycle_gates"]["human_approval_required"] is True
    assert plan_spec["lifecycle_gates"]["approver_pillar_role"]
    assert plan_spec["networking"]["default_egress_policy"] == "DENY_ALL"

    # NOT auto-deployed: idempotent prepare (f(x) = f(f(x))) - a replay
    # resolves the SAME immutable plan, still pending, nothing executed.
    replay = client.post("/_agent/deploy/prepare",
                         json={"spec": spec}).json()
    assert replay["plan_id"] == plan["plan_id"]
    assert replay["status"] == "PENDING_HUMAN_APPROVAL"

    # The rollout write path is locked without a human approval token.
    with pytest.raises(approval_mod.ApprovalDenied):
        approval_mod.DEFAULT_GATE.execute(
            plan["plan_id"], lambda prepared: {"rolled_out": True})
    assert approval_mod.DEFAULT_GATE.plan_of(
        plan["plan_id"])["status"] == "PENDING_HUMAN_APPROVAL"
    assert not [event for event in approval_mod.DEFAULT_GATE.events()
                if event["action"] == "execute"]

    # The approve endpoint itself rejects an agent-class token (403).
    forged = client.post("/_agent/deploy/approve", json={
        "plan_id": plan["plan_id"], "approval_token": "agent-class-token"})
    assert forged.status_code == 403


# -------------------------------------------------- 4: backup (autonom)


def test_scenario_4_backup_erstellen_autonom(_software, _imported,
                                             _stdlib_queue_unshadowed):
    """Layer 3 (konzept 12.4): POST /_agent/backup is FULLY AUTONOMOUS -
    no approval needed, backup_id + restore_endpoint returned; the
    destructive counterpart (restore) stays human-gated."""
    _app, client, mods = _agent_app(_imported)
    backup_mod = mods["backup"]

    response = client.post("/_agent/backup", json={"scope": "module"})
    assert response.status_code == 200
    backup = response.json()
    # No approval token was sent anywhere in the request; the endpoint
    # ran to completion without one (fully autonomous, konzept 12.4
    # layer 3: non-destructive snapshot).
    assert "error" not in backup
    assert backup["backup_id"].startswith("bck-")
    assert backup["restore_endpoint"] == (
        "POST /_agent/restore/" + backup["backup_id"])
    assert len(backup["integrity_hash"]) == 64
    assert backup["config_hash"].startswith("sha256:")
    assert backup["pii_encryption_metadata"]["kms_envelope"] is True
    assert backup["pii_encryption_metadata"]["algorithm"] == "AES-256-GCM"

    # Autonomous means repeatable: a second snapshot gets its own
    # sequenced id, still without any approval ceremony.
    zweiter = client.post("/_agent/backup", json={"scope": "module"}).json()
    assert zweiter["backup_id"].startswith("bck-")
    assert zweiter["backup_id"] != backup["backup_id"]

    # The snapshot is registered in the artifact's own backup ledger.
    assert [row["backup_id"] for row in backup_mod.backups()] == [
        backup["backup_id"], zweiter["backup_id"]]

    # Contrast (same autonomy row): restore mutates runtime state and
    # therefore stays behind the human approval gate.
    denied = _run_restore(_imported, backup["backup_id"])
    assert denied["accepted"] is False
    assert denied["error"] == "HUMAN_APPROVAL_REQUIRED"


def _run_restore(_imported, backup_id: str) -> dict:
    """Restore via the generated dispatch (no approval token)."""
    import asyncio

    backup_mod = _imported("src/operate/backup_router.py")
    return asyncio.run(backup_mod.dispatch(
        "POST", "/_agent/restore/" + backup_id))


# ------------------------------- 5: Compliance-Verletzung abfangen


def test_scenario_5_compliance_verletzung_abfangen(_software, _imported):
    """konzept 12.3.2 Quality Seal Gate: an ODDS spec without the Human-
    Approval Gate is rejected by the ODDS validator, a workspace override
    removing the PII-Vault is rejected by the policy linter - and the
    generated artifact on disk stays compliant all along."""
    verzeichnis = Path(_software["artifact"])

    # -- 1. ODDS without human_approval_required -> REJECTED.
    manifest_pfad = verzeichnis / "src" / "deploy" / "odds_manifest.json"
    manifest = json.loads(manifest_pfad.read_text(encoding="utf-8"))
    assert manifest["validated"] is True
    assert manifest["spec"]["lifecycle_gates"][
        "human_approval_required"] is True

    gefaelscht = json.loads(json.dumps(manifest["spec"]))
    gefaelscht["lifecycle_gates"]["human_approval_required"] = False
    urteil = odds_validator.validate_odds(gefaelscht)
    assert urteil["valid"] is False
    assert any("human_approval_required" in v
               for v in urteil["violations"]), urteil["violations"]

    gate_entfernt = json.loads(json.dumps(manifest["spec"]))
    del gate_entfernt["lifecycle_gates"]
    urteil = odds_validator.validate_odds(gate_entfernt)
    assert urteil["valid"] is False and urteil["violations"]

    # -- 2. Override removing the PII-Vault -> policy linter REJECTS.
    with pytest.raises(ComplianceFloorViolation) as excinfo:
        template_override.register_override(
            workspace_id=WORKSPACE_ID,
            template_id="tpl-layer0-compliance",
            override_content="x = 1\n",  # drops every floor pattern
            mode=template_override.MODE_REPLACE,
        )
    assert excinfo.value.violations
    assert not [record for record in template_override.list_overrides()
                if record["template_id"] == "tpl-layer0-compliance"]

    # The rejected override never resolves: the Layer-0 floor still comes
    # from the immutable core default.
    resolved = template_override.resolve_template(
        "tpl-layer0-compliance", workspace_id=WORKSPACE_ID)
    assert resolved["source_level"] == template_override.LEVEL_CORE_DEFAULT
    assert resolved["compliance_floor"] is True

    # -- 3. The artifact ON DISK stays compliant (Quality Seal Gate).
    template = template_registry.get_template("tpl-layer0-compliance")
    assert template is not None
    lint = policy_linter.lint_override("tpl-layer0-compliance",
                                       template.content)
    assert lint["valid"] is True, lint["violations"]

    vault = (verzeichnis / "src" / "compliance" / "pii_vault.py").read_text(
        encoding="utf-8")
    assert 'ALGORITHM = "AES-256-GCM"' in vault
    assert "NODE_CLASSIFICATION" in vault and "ENCRYPTION_REQUIRED" in vault
    assert '"email"' in vault  # classified field is still vaulted
    assert "def seal_record" in vault and "def unseal_record" in vault

    self_router = (verzeichnis / "src" / "agent" /
                   "self_router.py").read_text(encoding="utf-8")
    assert "MANDATORY_COMPLIANCE_FIELDS" in self_router
    assert "def validate_self_description" in self_router
    assert "COMPLIANCE_STATUS" in self_router

    # The generated deployment manifest still carries the gate.
    assert manifest["spec"]["lifecycle_gates"][
        "human_approval_required"] is True
    assert manifest["violations"] == []
