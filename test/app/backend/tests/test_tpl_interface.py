# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-interface template + Interface-Layer generator.

Konzept v009 12.1.1 (Interface Layer) + 12.3.1 #7 + Kanban task t_bdce335f:

1. tpl-interface is registered as a CORE template without a compliance
   floor; its content is Jinja2 scaffolding with sections for api.py
   (FastAPI), wiring.py (DI container) and agent_router.py (/_agent/self,
   /_agent/intent, tpl-layer1-interface inclusion), plus an optional React
   component (ui/App.tsx).
2. generate_interface(datenmodell, prozess, modul) renders that scaffolding:
   api.py imports the Domain layer and never the Infrastructure layer
   (strict dependency rule); wiring.py is the only module that wires the
   Infrastructure adapter into the Domain use case (DI container).
3. The generated code constructs a FastAPI app that serves the domain
   endpoints plus the mounted /_agent/self and /_agent/intent routers
   end-to-end (TestClient), with the Infrastructure repository injected
   into the domain use case.

ASCII-only file per project convention.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import policy_linter
from backend import template_override
from backend import template_registry
from backend.generators import interface_generator as gen

# ---------------------------------------------------------------- nodes

DATENMODELL_NODE = {
    "id": "n-datenmodell",
    "type": "datenmodell",
    "name": "Kunden-Datenmodell",
    "data": {
        "entities": [
            {"name": "Kunde", "felder": ["id", "name", "umsatz"]},
        ],
    },
}

PROZESS_NODE = {
    "id": "n-prozess",
    "type": "prozess",
    "name": "Kreditpruefung",
    "data": {
        "aktionen": [
            {"name": "pruefe_kredit"},
            {"name": "anlegen", "entity": True},
        ],
    },
}

MODUL_API_NODE = {
    "id": "n-modul",
    "type": "modul",
    "name": "Kundenverwaltung",
    "data": {"ui": False},
}

MODUL_FULLSTACK_NODE = {
    "id": "n-modul-ui",
    "type": "modul",
    "name": "Kundenverwaltung",
    "data": {"ui": True},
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
    at sys.path[0], so backend/queue.py shadows stdlib queue: already at
    pytest startup (sys.modules['queue'] is the app module) and on fresh
    imports via the path entries. anyio's asyncio backend - used by the
    TestClient portal - imports 'queue' lazily, which fails with
    "Backend 'asyncio' is not available". Evict the app queue module from
    sys.modules and the shadow path so the lazy import resolves the
    stdlib module. The stdlib module stays in sys.modules afterwards
    (harmless and correct for the rest of the suite).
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
    return gen.build_render_context(DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE)


# ------------------------------------------------- 1: template registry


def test_tpl_interface_registered_as_non_floor_core_template():
    template = template_registry.get_template("tpl-interface")
    assert template is not None
    assert template.category == template_registry.CATEGORY_CORE
    assert template.compliance_floor is False
    template_registry.parse_version(template.version)  # SemVer well-formed


def test_tpl_interface_content_is_jinja2_scaffolding():
    content = template_registry.get_template("tpl-interface").content
    assert "{{ " in content and "{%" in content  # Jinja2, not Python source
    for marker in (
        gen.SECTION_MARKER + "src/interface/api.py",
        gen.SECTION_MARKER + "src/interface/wiring.py",
        gen.SECTION_MARKER + "src/interface/agent_router.py",
        gen.SECTION_MARKER + "src/interface/ui/App.tsx",
    ):
        assert marker in content
    assert 'APIRouter(prefix="/_agent")' in content
    assert '@agent_router.get("/self")' in content
    assert '@agent_router.post("/intent")' in content
    assert "mount_agent_routers" in content
    assert "def get_service" in content


def test_tpl_interface_has_no_compliance_floor_patterns():
    assert policy_linter.has_compliance_floor("tpl-interface") is False
    # Free-form start point (konzept 12.3.2): any content overrides it.
    result = policy_linter.lint_override("tpl-interface", "x = 1\n")
    assert result["valid"] is True
    assert result["checked_patterns"] == []


# --------------------------------------------------- 2: generator output


def test_build_render_context_derives_ebene2_names():
    ctx = _ctx()
    assert ctx["module_name"] == "kundenverwaltung"
    assert ctx["module_title"] == "Kundenverwaltung"
    assert ctx["entities"] == ["Kunde"]
    assert ctx["entity"] == "Kunde"
    assert ctx["port"] == "KundeRepositoryPort"
    assert ctx["repo"] == "KundeRepository"
    assert ctx["service"] == "KreditpruefungService"
    assert [a["name"] for a in ctx["actions"]] == ["pruefe_kredit", "anlegen"]
    assert ctx["actions"][0]["entity"] is None
    assert ctx["actions"][1]["entity"] == "Kunde"
    assert ctx["entity_inputs"] == {"anlegen": "Kunde"}
    assert ctx["include_ui"] is False


def test_generate_interface_emits_expected_files():
    files = gen.generate_interface(DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE)
    assert set(files) == {
        "src/interface/api.py",
        "src/interface/wiring.py",
        "src/interface/agent_router.py",
    }


def test_generated_api_imports_domain_not_infrastructure():
    api_src = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE
    )["src/interface/api.py"]
    assert "from src.domain.kundenverwaltung import Kunde" in api_src
    assert "from src.domain.kundenverwaltung import KreditpruefungService" in api_src
    assert "src.infrastructure" not in api_src
    assert 'router = APIRouter(prefix="/kundenverwaltung")' in api_src
    assert '@router.post("/pruefe_kredit")' in api_src
    assert '@router.post("/anlegen")' in api_src
    # The agent routers are mounted automatically.
    assert "def mount_agent_routers" in api_src
    assert "app.include_router(agent_router)" in api_src
    assert "mount_agent_routers(app)" in api_src


def test_generated_wiring_wires_infrastructure_into_domain():
    wiring_src = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE
    )["src/interface/wiring.py"]
    assert (
        "from src.domain.kundenverwaltung import "
        "KundeRepositoryPort, KreditpruefungService"
    ) in wiring_src
    assert "from src.infrastructure.kundenverwaltung import KundeRepository" in wiring_src
    assert "def get_service() -> KreditpruefungService:" in wiring_src
    assert "KundeRepository()" in wiring_src
    assert "KreditpruefungService(repo=repo)" in wiring_src


def test_agent_router_mounts_self_and_intent():
    agent_src = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE
    )["src/interface/agent_router.py"]
    assert 'APIRouter(prefix="/_agent")' in agent_src
    assert '@agent_router.get("/self")' in agent_src
    assert '@agent_router.post("/intent")' in agent_src
    assert "from src.interface.wiring import get_service" in agent_src
    assert "src.infrastructure" not in agent_src


def test_optional_react_component_only_when_requested():
    api_files = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE
    )
    assert "src/interface/ui/App.tsx" not in api_files

    fullstack_files = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_FULLSTACK_NODE
    )
    ui_src = fullstack_files["src/interface/ui/App.tsx"]
    assert "export default function KundenverwaltungApp" in ui_src
    assert 'from "react"' in ui_src
    assert 'fetch("/_agent/self")' in ui_src


def test_generate_interface_writes_to_out_dir(tmp_path):
    files = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE, out_dir=tmp_path
    )
    for rel_path in files:
        assert tmp_path.joinpath(*rel_path.split("/")).is_file()


def test_generate_interface_uses_workspace_override():
    override = (
        "###-file: src/interface/api.py\n"
        "# workspace-level override for {{ module_name }}\n"
        "from fastapi import APIRouter\n"
        "\n"
        "from src.domain.{{ module_name }} import {{ service }}\n"
        "\n"
        "router = APIRouter(prefix=\"/{{ module_name }}\")\n"
    )
    template_override.register_override(
        tenant_id="tenant-x",
        workspace_id="ws-itf",
        template_id="tpl-interface",
        override_content=override,
    )
    files = gen.generate_interface(
        DATENMODELL_NODE,
        PROZESS_NODE,
        MODUL_API_NODE,
        tenant_id="tenant-x",
        workspace_id="ws-itf",
    )
    assert set(files) == {"src/interface/api.py"}
    assert "workspace-level override for kundenverwaltung" in files[
        "src/interface/api.py"
    ]

    # Without scope the generator still resolves the core default.
    default_files = gen.generate_interface(
        DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE
    )
    assert "src/interface/wiring.py" in default_files


# ------------------------------------------ 3: end-to-end generated code


def _domain_stub(ctx: dict) -> str:
    """Stand-in for the tpl-domain output (domain_generator task)."""
    lines = [
        "# Test stand-in for the generated Domain Layer.",
        "from pydantic import BaseModel",
        "",
        "",
        f'class {ctx["entity"]}(BaseModel):',
        "    id: str",
        "    name: str",
        "",
        "",
        f'class {ctx["port"]}:',
        '    """Domain port implemented by the infrastructure adapter."""',
        "",
        "",
        f'class {ctx["service"]}:',
        "    def __init__(self, repo):",
        "        self.repo = repo",
        "",
        "    async def ausfuehren(self, payload):",
        '        """Generic use-case dispatch (v009 template pattern)."""',
        "        if hasattr(payload, 'name'):",
        '            return {"ok": True, "name": payload.name}',
        '        return {"ok": True, "repo": type(self.repo).__name__}',
        "",
    ]
    for action in ctx["actions"]:
        if action["entity"]:
            lines.append(f"    async def {action['name']}(self, entity):")
            lines.append('        return {"ok": True, "name": entity.name}')
        else:
            lines.append(f"    async def {action['name']}(self, payload):")
            lines.append(
                '        return {"ok": True, "repo": type(self.repo).__name__}'
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def _infrastructure_stub(ctx: dict) -> str:
    """Stand-in for the tpl-infrastructure output."""
    return (
        "# Test stand-in for the generated Infrastructure Layer.\n"
        f'class {ctx["repo"]}:\n'
        "    def save(self, entity):\n"
        "        return None\n"
        "\n"
        "    def load(self, entity_id):\n"
        "        return None\n"
    )


def _build_generated_package(root, ctx, files) -> None:
    (root / "src" / "__init__.py").parent.mkdir(parents=True, exist_ok=True)
    (root / "src" / "__init__.py").write_text("", encoding="utf-8")
    for layer in ("domain", "infrastructure", "interface"):
        package = root / "src" / layer
        package.mkdir()
        (package / "__init__.py").write_text("", encoding="utf-8")
    (root / "src" / "domain" / f"{ctx['module_name']}.py").write_text(
        _domain_stub(ctx), encoding="utf-8"
    )
    (
        root / "src" / "infrastructure" / f"{ctx['infra_module']}.py"
    ).write_text(_infrastructure_stub(ctx), encoding="utf-8")
    for rel_path, content in files.items():
        target = root.joinpath(*rel_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def test_generated_code_builds_app_and_serves_agent_routers(
    tmp_path, _stdlib_queue_unshadowed
):
    ctx = _ctx()
    files = gen.generate_interface(DATENMODELL_NODE, PROZESS_NODE, MODUL_API_NODE)
    _build_generated_package(tmp_path, ctx, files)

    sys.path.insert(0, str(tmp_path))
    try:
        api_mod = importlib.import_module("src.interface.api")
        wiring_mod = importlib.import_module("src.interface.wiring")

        # FastAPI router present; agent routers mounted in the same app.
        # url_path_for asserts through the FastAPI router wrapper (the
        # container's fastapi >=0.165 hides included routes' .path).
        app = api_mod.create_app()
        assert app.url_path_for("agent_self_descriptor") == "/_agent/self"
        assert app.url_path_for("agent_intent") == "/_agent/intent"
        assert (
            app.url_path_for("pruefe_kredit")
            == "/kundenverwaltung/pruefe_kredit"
        )
        assert app.url_path_for("anlegen") == "/kundenverwaltung/anlegen"

        # DI container wires the Infrastructure adapter into the Domain
        # use case (dependency inversion, konzept 12.1.1 #3).
        service = wiring_mod.get_service()
        assert type(service).__name__ == ctx["service"]
        assert type(service.repo).__name__ == ctx["repo"]

        client = TestClient(app)

        # /_agent/self: fully autonomous read-only self-descriptor.
        descriptor = client.get("/_agent/self")
        assert descriptor.status_code == 200
        body = descriptor.json()
        assert body["module"] == "kundenverwaltung"
        assert body["entities"] == ["Kunde"]
        assert body["agent_api"] == {"self": True, "intent": True}
        assert [c["name"] for c in body["capabilities"]] == [
            "pruefe_kredit",
            "anlegen",
        ]

        # /_agent/intent dispatches the non-destructive business intent
        # to the domain use case - with the Infrastructure repo wired in.
        intent = client.post(
            "/_agent/intent",
            json={"action": "pruefe_kredit", "payload": {"umsatz": 60000}},
        )
        assert intent.status_code == 200
        assert intent.json() == {
            "ok": True,
            "result": {"ok": True, "repo": "KundeRepository"},
        }

        # Entity-typed use cases: dict payload converted via ENTITY_INPUTS.
        intent_entity = client.post(
            "/_agent/intent",
            json={
                "action": "anlegen",
                "payload": {"id": "k-2", "name": "Globex"},
            },
        )
        assert intent_entity.status_code == 200
        assert intent_entity.json() == {
            "ok": True,
            "result": {"ok": True, "name": "Globex"},
        }

        # Unknown intents are rejected with a semantic error.
        declined = client.post("/_agent/intent", json={"action": "wipe_all"})
        assert declined.status_code == 200
        assert declined.json()["ok"] is False
        assert declined.json()["error"] == "unknown_intent"

        # Domain endpoints call the use cases via Depends(get_service).
        pruefung = client.post(
            "/kundenverwaltung/pruefe_kredit", json={"umsatz": 1}
        )
        assert pruefung.status_code == 200
        assert pruefung.json() == {"ok": True, "repo": "KundeRepository"}

        anlegen = client.post(
            "/kundenverwaltung/anlegen", json={"id": "k-1", "name": "Acme"}
        )
        assert anlegen.status_code == 200
        assert anlegen.json() == {"ok": True, "name": "Acme"}
    finally:
        sys.path.remove(str(tmp_path))
        for name in [
            mod for mod in list(sys.modules)
            if mod == "src" or mod.startswith("src.")
        ]:
            sys.modules.pop(name, None)
