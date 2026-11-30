# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-layer1-interface template + agent interface generator.

konzept v009 12.2.2 (Layer 1 Agent Interface) + 12.3.1 #2 + Kanban task
t_7a949875:

1. tpl-layer1-interface is registered as a lifecycle template WITH the
   compliance floor; since v2.0.0 its content carries the JINJA2_TEMPLATES
   bundle for the five src/agent modules plus the floor anchors
   (dry_run_middleware, semantic_error_handler, a2a_adapter).
2. generate_agent_interface(datenmodell, prozess) renders those five
   modules: /_agent/self (Self-Description JSON with artifact_id,
   version, capabilities, compliance_status, dependencies), /_agent/intent
   (intent-based execution), universal dry-run middleware, semantic
   error handler and the A2A adapter.
3. The generated code serves the agent surface end-to-end (TestClient):
   the Self-Description endpoint, intent execution with audit-linked
   ExecutionReceipts, dry-run simulation WITHOUT commit, structured
   semantic errors with remediation hints, and the A2A adapter present.
4. Compliance floor enforced: the Self-Description MUST contain
   compliance_status - the generated self_router refuses to build a
   descriptor without it (ERR_AGENT_COMPLIANCE_STATE_MISSING) and the
   generator refuses to emit a self_router without the guard.

ASCII-only file per project convention.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import policy_linter
from backend import template_override
from backend import template_registry
from backend.generators import agent_interface_generator as gen

# ---------------------------------------------------------------- nodes

DATENMODELL_NODE = {
    "id": "n-datenmodell",
    "type": "datenmodell",
    "name": "Kunden Konto Datenmodell",
    "data": {
        "artifact_id": "urn:julyve:eam:artefakt:kundenkonto",
        "entities": [
            {"name": "Kunde", "felder": ["id", "name", "email"]},
        ],
        "pii_fields": ["email"],
        "dependencies": [
            {"service_id": "creditanalyzer",
             "contract_version": "1.1.0", "status": "HEALTHY"},
        ],
    },
}

PROZESS_NODE = {
    "id": "n-prozess",
    "type": "prozess",
    "name": "Kundenkonto",
    "data": {
        "aktionen": [
            {"name": "pruefe_kredit"},
            {"name": "anlegen", "entity": True},
            {"name": "loeschen", "destructive": True},
        ],
    },
}


@pytest.fixture(autouse=True)
def _isolated_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    template_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    template_override.clear_overrides()


@pytest.fixture()
def _stdlib_queue_unshadowed():
    """Un-shadow the stdlib 'queue' module for this test.

    backend/tests/conftest.py inserts /app/backend (the package dir itself)
    at sys.path[0], so backend/queue.py shadows stdlib queue: anyio's
    asyncio backend - used by the TestClient portal - imports 'queue'
    lazily and would fail with "Backend 'asyncio' is not available".
    Evict the app queue module so the lazy import resolves the stdlib
    module (same mechanism as tests/test_tpl_interface.py).
    """
    shadow = Path(__file__).resolve().parent.parent
    removed = [
        entry
        for entry in sys.path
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


def _ctx() -> dict:
    return gen.build_render_context(DATENMODELL_NODE, PROZESS_NODE)


# ------------------------------------------------- 1: template registry


def test_tpl_layer1_registered_as_lifecycle_floor_template():
    template = template_registry.get_template("tpl-layer1-interface")
    assert template is not None
    assert template.category == template_registry.CATEGORY_LIFECYCLE
    assert template.compliance_floor is True
    version = template_registry.parse_version(template.version)
    assert version >= (2, 0, 0)  # Jinja2 bundle replaced the v1 Python stub


def test_tpl_layer1_content_is_jinja2_bundle():
    content = template_registry.get_template("tpl-layer1-interface").content
    assert "{{ " in content and "{%" in content  # Jinja2, not plain code
    assert gen.BUNDLE_KEY in content
    for path in gen.AGENT_INTERFACE_PATHS:
        assert '"' + path + '"' in content
    # Floor anchors stay executable Python (policy linter AST-checks them).
    for anchor in (
        "def dry_run_middleware",
        "def semantic_error_handler",
        "def a2a_adapter",
    ):
        assert anchor in content
    # konzept 12.2.2 surface markers.
    for marker in (
        "/_agent/self",
        "/_agent/intent",
        "agent_remediation_hint",
        "a2a_protocol_version",
        "compliance_status",
        "predicted_state_diff",
        "would_succeed",
    ):
        assert marker in content


def test_tpl_layer1_default_content_satisfies_own_floor():
    template = template_registry.get_template("tpl-layer1-interface")
    result = policy_linter.lint_override("tpl-layer1-interface",
                                         template.content)
    assert result["valid"] is True
    assert result["checked_patterns"] == [
        "dry_run_middleware", "semantic_error_handler", "a2a_adapter"]

    # Anything that strips the floor anchors is invalid (konzept 12.3.2).
    broken = policy_linter.lint_override(
        "tpl-layer1-interface", "# downgrade without anchors\nx = 1\n")
    assert broken["valid"] is False
    assert len(broken["violations"]) == 3


def test_tpl_layer1_floor_override_registration_is_refused():
    with pytest.raises(template_override.ComplianceFloorViolation):
        template_override.register_override(
            tenant_id="tenant-x",
            template_id="tpl-layer1-interface",
            override_content="# downgrade without anchors\nx = 1\n",
        )


# --------------------------------------------------- 2: generator output


def test_build_render_context_derives_agent_surface():
    ctx = _ctx()
    assert ctx["module_name"] == "kundenkonto"
    assert ctx["module_title"] == "Kundenkonto"
    assert ctx["artifact_id"] == "urn:julyve:eam:artefakt:kundenkonto"
    assert ctx["togaf_lineage_ref"] == "urn:julyve:eam:ebene2:kundenkonto"
    assert ctx["entities"] == ["Kunde"]
    assert ctx["pii_fields"] == ["email"]
    assert [intent["intent_name"] for intent in ctx["intents"]] == [
        "pruefe_kredit", "anlegen", "loeschen"]
    for intent in ctx["intents"]:
        # konzept AgentSelfDescription capability entry shape.
        assert set(intent) == {
            "intent_name", "description", "required_permissions",
            "destructive", "requires_human_approval"}
        assert intent["required_permissions"]
    assert ctx["intent_info"]["loeschen"]["destructive"] is True
    assert ctx["intent_info"]["loeschen"]["requires_human_approval"] is True
    assert ctx["intent_info"]["anlegen"]["entity"] == "Kunde"
    assert ctx["entity_inputs"] == {"anlegen": "Kunde"}
    assert ctx["entity_imports"] == ["Kunde"]
    status = ctx["compliance_status"]
    assert status["dsgvo_pii_active"] is True
    assert status["eu_ai_act_risk_class"] == "NONE"
    assert status["iso27001_baseline_enforced"] is True
    assert ctx["dependencies"] == [{
        "service_id": "creditanalyzer",
        "contract_version": "1.1.0",
        "status": "HEALTHY",
    }]
    # Embedded constants are valid, deterministic ASCII Python literals
    # that literal_eval back to their context values.
    assert ast.literal_eval(ctx["intents_py"]) == ctx["intents"]
    assert ast.literal_eval(ctx["intent_info_py"]) == ctx["intent_info"]
    assert ast.literal_eval(ctx["compliance_status_py"]) == (
        ctx["compliance_status"])
    assert ast.literal_eval(ctx["dependencies_py"]) == ctx["dependencies"]
    assert ast.literal_eval(ctx["entities_py"]) == ctx["entities"]
    assert "True" in ctx["compliance_status_py"]


def test_generate_agent_interface_emits_agent_modules():
    files = gen.generate_agent_interface(DATENMODELL_NODE, PROZESS_NODE)
    assert set(files) == set(gen.AGENT_INTERFACE_PATHS)
    assert all(content.strip() for content in files.values())


def test_generated_modules_carry_konzept_surface():
    files = gen.generate_agent_interface(DATENMODELL_NODE, PROZESS_NODE)

    self_src = files["src/agent/self_router.py"]
    assert 'self_router = APIRouter(prefix="/_agent")' in self_src
    assert '@self_router.get("/self")' in self_src
    assert "MANDATORY_COMPLIANCE_FIELDS" in self_src
    assert "def validate_self_description" in self_src
    assert "def build_self_description" in self_src
    assert "def mount_agent_interface" in self_src
    assert "urn:julyve:eam:artefakt:kundenkonto" in self_src

    intent_src = files["src/agent/intent_router.py"]
    assert 'intent_router = APIRouter(prefix="/_agent")' in intent_src
    assert '@intent_router.post("/intent")' in intent_src
    assert "from src.domain.kundenkonto import Kunde" in intent_src
    assert "def wire_service" in intent_src
    assert "def build_receipt" in intent_src

    dry_src = files["src/agent/dry_run.py"]
    assert "class DryRunMiddleware" in dry_src
    assert "def dry_run_middleware" in dry_src
    assert "def predict_state_diff" in dry_src
    assert "def dry_run_response" in dry_src

    err_src = files["src/agent/errors.py"]
    assert "def semantic_error_handler" in err_src
    assert "agent_remediation_hint" in err_src
    assert "error_category" in err_src

    a2a_src = files["src/agent/a2a.py"]
    assert "def a2a_adapter" in a2a_src
    assert "def agent_card" in a2a_src
    assert "def translate_message" in a2a_src
    assert "def wrap_receipt" in a2a_src


def test_generate_agent_interface_writes_to_out_dir(tmp_path):
    files = gen.generate_agent_interface(
        DATENMODELL_NODE, PROZESS_NODE, out_dir=tmp_path)
    for rel_path in files:
        assert tmp_path.joinpath(*rel_path.split("/")).is_file()


def test_generate_agent_interface_uses_workspace_override():
    override = (
        "# floor-conform workspace override without a bundle\n"
        "from src.agent.floor import (\n"
        "    dry_run_middleware, semantic_error_handler, a2a_adapter)\n"
    )
    template_override.register_override(
        tenant_id="tenant-x",
        template_id="tpl-layer1-interface",
        override_content=override,
    )
    files = gen.generate_agent_interface(
        DATENMODELL_NODE, PROZESS_NODE, tenant_id="tenant-x")
    # The override ships no JINJA2_TEMPLATES bundle: the level 0 core
    # default templates keep generation working (konzept 12.3.2).
    assert set(files) == set(gen.AGENT_INTERFACE_PATHS)
    assert "urn:julyve:eam:artefakt:kundenkonto" in files[
        "src/agent/self_router.py"]
    assert "loeschen" in files["src/agent/intent_router.py"]


def test_generate_agent_interface_refuses_floorless_self_router():
    # An override that renders a self_router WITHOUT the compliance floor
    # guard is refused - the Self-Description MUST contain compliance_status.
    stub_templates = "\n".join(
        '"' + path + '": """# stub ' + path + '\\n""",'
        for path in gen.AGENT_INTERFACE_PATHS
    )
    override = (
        "# compliant anchors, but a floorless self_router template\n"
        "def dry_run_middleware(app):\n"
        "    return app\n"
        "\n"
        "\n"
        "def semantic_error_handler(error):\n"
        "    return {}\n"
        "\n"
        "\n"
        "def a2a_adapter(self_description):\n"
        "    return {}\n"
        "\n"
        "\n"
        "JINJA2_TEMPLATES = {\n"
        + stub_templates
        + "\n}\n"
    )
    template_override.register_override(
        tenant_id="tenant-x",
        template_id="tpl-layer1-interface",
        override_content=override,
    )
    with pytest.raises(gen.AgentInterfaceGenerationError) as floor_exc:
        gen.generate_agent_interface(
            DATENMODELL_NODE, PROZESS_NODE, tenant_id="tenant-x")
    assert "compliance floor" in str(floor_exc.value)


# ------------------------------------------ 3: end-to-end generated code


def _domain_stub() -> str:
    """Stand-in for the generated Domain Layer entity module."""
    return (
        "# Test stand-in for the generated Domain Layer.\n"
        "from pydantic import BaseModel\n"
        "\n"
        "\n"
        "class Kunde(BaseModel):\n"
        "    name: str\n"
        "    id: str = ''\n"
        "    email: str = ''\n"
    )


def _build_generated_package(root: Path, files: dict) -> None:
    src = root / "src"
    src.mkdir()
    (src / "__init__.py").write_text("", encoding="utf-8")
    for package in ("agent", "domain"):
        package_dir = src / package
        package_dir.mkdir()
        (package_dir / "__init__.py").write_text("", encoding="utf-8")
    (src / "domain" / "kundenkonto.py").write_text(
        _domain_stub(), encoding="utf-8")
    for rel_path, content in files.items():
        target = root.joinpath(*rel_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def test_generated_agent_surface_end_to_end(tmp_path, _stdlib_queue_unshadowed):
    ctx = _ctx()
    files = gen.generate_agent_interface(DATENMODELL_NODE, PROZESS_NODE)
    _build_generated_package(tmp_path, files)

    sys.path.insert(0, str(tmp_path))
    try:
        import src.agent.a2a as a2a_mod
        import src.agent.dry_run as dry_mod
        import src.agent.errors as errors_mod
        import src.agent.intent_router as intent_mod
        import src.agent.self_router as self_mod
        from src.domain.kundenkonto import Kunde

        saved = []

        class KundeRepository:
            def save(self, entity):
                saved.append(entity)
                return getattr(entity, "id", "")

        class KundenService:
            def __init__(self, repo):
                self.repo = repo

            async def pruefe_kredit(self, payload):
                return {"ok": True, "repo": type(self.repo).__name__}

            async def anlegen(self, entity):
                return {"ok": True,
                        "id": self.repo.save(entity),
                        "name": entity.name}

        intent_mod.wire_service(lambda: KundenService(KundeRepository()))

        from fastapi import FastAPI

        app = FastAPI()
        self_mod.mount_agent_interface(app)
        assert app.url_path_for("read_self_description") == "/_agent/self"
        assert (
            app.url_path_for("execute_business_intent")
            == "/_agent/intent")
        client = TestClient(app)

        # 1. GET /_agent/self returns the SelfDescription JSON
        #    (konzept 12.2.2 #1).
        descriptor = client.get("/_agent/self")
        assert descriptor.status_code == 200
        body = descriptor.json()
        assert body["artifact_id"] == "urn:julyve:eam:artefakt:kundenkonto"
        template_registry.parse_version(body["version"])
        assert body["togaf_lineage_ref"] == "urn:julyve:eam:ebene2:kundenkonto"
        assert body["capabilities"]["a2a_protocol_version"] == "1.0"
        assert [i["intent_name"] for i in
                body["capabilities"]["supported_intents"]] == [
            "pruefe_kredit", "anlegen", "loeschen"]
        for intent_entry in body["capabilities"]["supported_intents"]:
            assert intent_entry["required_permissions"]
            assert "destructive" in intent_entry
            assert "requires_human_approval" in intent_entry
        status = body["compliance_status"]
        for field in self_mod.MANDATORY_COMPLIANCE_FIELDS:
            assert status[field], field
        assert status["dsgvo_pii_active"] is True
        assert body["dependencies"] == [{
            "service_id": "creditanalyzer",
            "contract_version": "1.1.0",
            "status": "HEALTHY",
        }]

        # 2. POST /_agent/intent executes intents against the WIRED
        #    domain service and returns an audit-linked receipt
        #    (konzept 12.2.2 #5).
        receipt = client.post("/_agent/intent", json={
            "action": "pruefe_kredit", "payload": {"umsatz": 60000}})
        assert receipt.status_code == 200
        receipt_body = receipt.json()
        assert receipt_body["ok"] is True
        assert receipt_body["intent"] == "pruefe_kredit"
        assert receipt_body["audit_ref"].startswith("audit:")
        assert receipt_body["result"] == {
            "ok": True, "repo": "KundeRepository"}
        assert receipt_body["steps"] == [
            {"step": 1, "call": "pruefe_kredit", "status": "committed"}]
        assert intent_mod.AUDIT_TRAIL[-1]["receipt_id"] == (
            receipt_body["receipt_id"])

        anlegen = client.post("/_agent/intent", json={
            "action": "anlegen",
            "payload": {"id": "k-1", "name": "Acme",
                        "email": "a@acme.de"}})
        assert anlegen.status_code == 200
        assert anlegen.json()["result"] == {
            "ok": True, "id": "k-1", "name": "Acme"}
        assert [entry.name for entry in saved] == ["Acme"]
        assert isinstance(saved[0], Kunde)  # dict payload became an entity

        # 3. Dry-run (?dry_run=true) returns the state diff WITHOUT
        #    commit (konzept 12.2.2 #4).
        dry = client.post("/_agent/intent?dry_run=true", json={
            "action": "anlegen",
            "payload": {"name": "Dry", "email": "dry@example.org"}})
        assert dry.status_code == 200
        dry_body = dry.json()
        assert dry_body["dry_run"] is True
        assert dry_body["would_succeed"] is True
        assert dry_body["predicted_state_diff"] == {
            "entities_created": 1,
            "entities_modified": 0,
            "entities_deleted": 0,
            "pii_fields_affected": ["email"],
        }
        assert "simulated_result" not in dry_body  # nothing was executed
        assert [entry.name for entry in saved] == ["Acme"]  # NOT committed
        assert len(intent_mod.AUDIT_TRAIL) == 2  # no receipt for simulation

        # Dry-run of the destructive intent predicts the deletion but
        # flags the missing human approval (konzept 12.4 layer 1).
        dry_delete = client.post("/_agent/intent?dry_run=true", json={
            "action": "loeschen", "payload": {"id": "k-1"}})
        assert dry_delete.status_code == 200
        dry_delete_body = dry_delete.json()
        assert dry_delete_body["would_succeed"] is False
        assert dry_delete_body["predicted_state_diff"][
            "entities_deleted"] == 1
        assert dry_delete_body["validation_errors"][0]["error_code"] == (
            "ERR_AGENT_INTENT_APPROVAL_REQUIRED")
        assert dry_delete_body["validation_errors"][0][
            "error_category"] == "AUTHZ"

        # Invalid payload: dry-run reports a structured validation error,
        # execution is not even attempted.
        dry_bad = client.post("/_agent/intent?dry_run=true", json={
            "action": "anlegen", "payload": {"email": "x@y.de"}})
        assert dry_bad.status_code == 200
        bad_body = dry_bad.json()
        assert bad_body["would_succeed"] is False
        assert bad_body["validation_errors"][0]["error_code"] == (
            "ERR_AGENT_PAYLOAD_INVALID")
        assert bad_body["validation_errors"][0]["agent_remediation_hint"]

        # 4. Semantic errors: unknown intent -> structured 422 with a
        #    remediation hint (konzept 12.2.2 #3).
        unknown = client.post("/_agent/intent", json={"action": "wipe_all"})
        assert unknown.status_code == 422
        err = unknown.json()
        assert err["error_code"] == "ERR_AGENT_INTENT_UNKNOWN"
        assert err["error_category"] == "VALIDATION"
        assert err["severity"] in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
        assert "supported_intents" in err["agent_remediation_hint"]
        assert err["retry_strategy"]["retryable"] is False
        assert err["trace_id"].strip()
        assert "x-agent-error-code" in unknown.headers

        # Destructive intents never execute without human approval.
        blocked = client.post("/_agent/intent", json={
            "action": "loeschen", "payload": {"id": "k-1"}})
        assert blocked.status_code == 422
        blocked_err = blocked.json()
        assert blocked_err["error_code"] == (
            "ERR_AGENT_INTENT_APPROVAL_REQUIRED")
        assert blocked_err["error_category"] == "AUTHZ"
        assert blocked_err["severity"] == "CRITICAL"
        assert blocked_err["agent_remediation_hint"].strip()
        assert [entry.name for entry in saved] == ["Acme"]  # untouched

        # 5. A2A adapter present: agent card, message translation and
        #    receipt wrapping (konzept 12.2.2 #2).
        adapter = a2a_mod.a2a_adapter(body)
        card = adapter.agent_card()
        assert card["name"] == "kundenkonto"
        assert card["protocol_version"] == "1.0"
        assert [skill["id"] for skill in card["skills"]] == [
            "pruefe_kredit", "anlegen", "loeschen"]
        assert card["endpoints"]["self"] == "/_agent/self"
        assert card["endpoints"]["intent"] == "/_agent/intent"
        assert card["skills"][1]["destructive"] is False
        assert card["skills"][2]["requires_human_approval"] is True
        translated = adapter.translate_message({
            "protocol_version": "1.0",
            "data": {"intent": "anlegen", "payload": {"name": "Globex"}},
        })
        assert translated == {
            "intent": "anlegen",
            "payload": {"name": "Globex"},
            "protocol_version": "1.0",
        }
        with pytest.raises(errors_mod.StructuredAgentError) as version_exc:
            adapter.translate_message({
                "protocol_version": "2.0", "data": {"intent": "anlegen"}})
        assert version_exc.value.error_code == (
            "ERR_AGENT_A2A_VERSION_UNSUPPORTED")
        wrapped = adapter.wrap_receipt(intent_mod.AUDIT_TRAIL[0])
        assert wrapped["kind"] == "task"
        assert wrapped["status"]["state"] == "completed"
        assert wrapped["artifacts"][0]["artifact_id"].startswith("audit:")
        assert wrapped["artifacts"][0]["parts"][0]["intent"] == (
            "pruefe_kredit")

        # Dry-run middleware flags mutating requests app-wide; the pure
        # helpers behave deterministically.
        assert dry_mod.dry_run_middleware.__name__ == "dry_run_middleware"
        assert dry_mod.is_dry_run({"dry_run": "true"}) is True
        assert dry_mod.is_dry_run({"dry_run": "false"}) is False
    finally:
        sys.path.remove(str(tmp_path))
        for name in [
            mod for mod in list(sys.modules)
            if mod == "src" or mod.startswith("src.")
        ]:
            del sys.modules[name]


# ------------------------------------------------- 4: compliance floor


def test_compliance_floor_self_description_must_carry_compliance_status():
    """Self-Description MUST contain compliance_status (floor enforced).

    The generated module refuses to build/validate a descriptor without
    the mandatory compliance_status block - CRITICAL, COMPLIANCE_BLOCK,
    with a deterministic remediation hint (konzept 12.2.2 #1 + 12.3.2).
    """
    files = gen.generate_agent_interface(DATENMODELL_NODE, PROZESS_NODE)

    # The floor guard lives in the generated self_router; exercise it in
    # isolation through a minimal package (errors + self module only).
    with _TempAgentPackage(files) as package_path:
        sys.path.insert(0, str(package_path))
        try:
            import src.agent.errors as errors_mod
            import src.agent.self_router as self_mod

            descriptor = self_mod.build_self_description()
            assert "compliance_status" in descriptor
            assert set(self_mod.MANDATORY_COMPLIANCE_FIELDS) <= set(
                descriptor["compliance_status"])

            stripped = dict(descriptor)
            del stripped["compliance_status"]
            with pytest.raises(
                    errors_mod.StructuredAgentError) as missing_exc:
                self_mod.validate_self_description(stripped)
            assert missing_exc.value.error_code == (
                "ERR_AGENT_COMPLIANCE_STATE_MISSING")
            assert missing_exc.value.error_category == "COMPLIANCE_BLOCK"
            assert missing_exc.value.severity == "CRITICAL"
            structured = missing_exc.value.to_structured_error(
                trace_id="trace-1")
            assert structured["error_category"] == "COMPLIANCE_BLOCK"
            assert structured["agent_remediation_hint"].strip()
            assert structured["trace_id"] == "trace-1"

            partial = {**descriptor,
                       "compliance_status": {"eu_ai_act_risk_class": "NONE"}}
            with pytest.raises(errors_mod.StructuredAgentError):
                self_mod.validate_self_description(partial)
        finally:
            sys.path.remove(str(package_path))
            for name in [
                mod for mod in list(sys.modules)
                if mod == "src" or mod.startswith("src.")
            ]:
                del sys.modules[name]


class _TempAgentPackage:
    """Minimal importable src/agent package around the generated files."""

    def __init__(self, files: dict) -> None:
        import shutil
        import tempfile

        self._shutil = shutil
        self._tmp = Path(tempfile.mkdtemp(prefix="tpl_layer1_floor_"))
        package = self._tmp / "src" / "agent"
        package.mkdir(parents=True)
        domain = self._tmp / "src" / "domain"
        domain.mkdir(parents=True)
        (self._tmp / "src" / "__init__.py").write_text("")
        (package / "__init__.py").write_text("")
        (domain / "__init__.py").write_text("")
        (domain / "kundenkonto.py").write_text(
            _domain_stub(), encoding="utf-8")
        for rel_path, content in files.items():
            target = self._tmp.joinpath(*rel_path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        self._path = str(self._tmp)

    def __enter__(self) -> str:
        return self._path

    def __exit__(self, *exc_info) -> None:
        self._shutil.rmtree(self._tmp)
        return None


def test_compliance_floor_patterns_survive_in_default_templates():
    """The default catalog keeps the Layer 1 floor lint-clean."""
    template_registry.register_default_templates()  # idempotent
    template = template_registry.get_template("tpl-layer1-interface")
    assert template.compliance_floor is True
    assert policy_linter.has_compliance_floor("tpl-layer1-interface") is True
    result = policy_linter.lint_override(
        "tpl-layer1-interface", template.content)
    assert result["valid"] is True
