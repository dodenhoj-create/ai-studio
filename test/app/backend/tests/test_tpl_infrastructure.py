# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-infrastructure template + infrastructure generator (v009).

konzept v009 12.1.1 section 2.3 (Infrastructure Layer as driven adapters)
+ 12.3.1 #6 (tpl-infrastructure template), Kanban task t_9626c91a.

Verified acceptance criteria:
1. tpl-infrastructure registered as a core default template with
   compliance_floor=True and a Jinja2 bundle (DB adapters implementing the
   Domain-Ports, cache client, external API client).
2. generate_infrastructure(...) emits src/infrastructure/db_repos.py,
   cache.py and external.py - syntactically valid, importing the Domain
   layer FIRST (dependency inversion, AD-v009-04) and implementing the
   domain repository ABCs.
3. Layer 0 hooks (pii_vault encryption + audit_trail decorators) present
   on every persist/eviction path.
4. Layer 3 hook (telemetry_hook) present in all three generated files.
5. Override cascade steers generation: a workspace override may swap the
   storage driver while the floor hooks stay (konzept 12.3.2).

ASCII-only file per project convention.
"""
from __future__ import annotations

import ast

import pytest

from backend import policy_linter
from backend import template_override as tmpl_override
from backend import template_registry
from backend.generators import infrastructure_generator as infra_gen

DB_REPOS = "src/infrastructure/db_repos.py"
CACHE = "src/infrastructure/cache.py"
EXTERNAL = "src/infrastructure/external.py"
EXPECTED_PATHS = {DB_REPOS, CACHE, EXTERNAL}

DATENMODELL_NODE = {
    "id": "dm-4711",
    "type": "datenmodell",
    "title": "Datenmodell (Kundenverwaltung)",
    "data": {
        "entitaeten": [
            {"name": "Kunden", "attribute": ["id", "name", "email", "iban"]},
            {"name": "Auftrag", "attribute": ["id", "betrag", "erstellt_am"]},
        ],
        "beziehungen": [{"von": "Kunden", "nach": "Auftrag", "typ": "1:n"}],
    },
}
DESIGN_NODE = {
    "id": "d-4711",
    "type": "design",
    "title": "Architektur (Kundenverwaltung)",
    "data": {
        "cache_backend": "redis",
        "cache_ttl_seconds": 600,
        "external_timeout_seconds": 8,
        "external_max_retries": 2,
        "services": [
            {"name": "Dsgvo-Scanner",
             "base_url": "https://scanner.julyve.internal"},
        ],
    },
}
MODUL_NODE = {
    "id": "m-4711",
    "type": "modul",
    "title": "Kundenverwaltung Backend",
    "data": {"module_name": "kundenverwaltung"},
}


@pytest.fixture(autouse=True)
def _fresh_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    tmpl_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    tmpl_override.clear_overrides()


def generate() -> dict:
    return infra_gen.generate_infrastructure(
        DATENMODELL_NODE, DESIGN_NODE, MODUL_NODE)


def ast_decorators(code: str) -> set[str]:
    """Base names of every decorator in the Python source."""
    names: set[str] = set()
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            for decorator in node.decorator_list:
                names.add(_decorator_base_name(decorator))
    return names


def _decorator_base_name(node: ast.expr) -> str:
    """Base identifier of a decorator expression (Name/Attribute/Call)."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return _decorator_base_name(node.func)
    if isinstance(node, ast.Subscript):
        return _decorator_base_name(node.value)
    return ""


def ast_call_names(code: str) -> set[str]:
    """Called function names (Name + Attribute) in the Python source."""
    tree = ast.parse(code)
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            names.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            names.add(node.func.attr)
    return names


def ast_toplevel_imports(code: str) -> list[str]:
    """Modules of top-level import statements, in source order."""
    tree = ast.parse(code)
    modules = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name)
    return modules


# ---------------------------------------------------------------- registry


def test_tpl_infrastructure_registered_with_jinja_bundle_and_floor():
    template = template_registry.get_template("tpl-infrastructure")
    assert template is not None
    assert template.category == "core"
    assert template.compliance_floor is True
    assert template.version >= "1.1.0"

    assert "JINJA2_TEMPLATES" in template.content
    assert "{{" in template.content and "{%" in template.content
    for path in EXPECTED_PATHS:
        assert f'"{path}"' in template.content
    # Layer 0 + Layer 3 hooks are encoded in the bundle baseline.
    assert "@enforce_dsgvo" in template.content
    assert "@audit_trail" in template.content
    assert "telemetry_hook" in template.content


def test_default_infrastructure_content_passes_own_floor():
    template = template_registry.get_template("tpl-infrastructure")
    result = policy_linter.lint_override("tpl-infrastructure", template.content)
    assert result["valid"] is True, result["violations"]
    assert result["checked_patterns"] == ["enforce_dsgvo", "audit_trail",
                                          "telemetry_hook"]


def test_generator_uses_default_bundle_of_level_0_with_registered_template():
    bundle = infra_gen._resolve_bundle()
    assert bundle["bundle_source"] == "core_default"
    assert set(bundle["templates"]) == EXPECTED_PATHS
    assert bundle["resolved"]["source_level_name"] == "core-default"


# --------------------------------------------------------------- generator


def test_generate_returns_three_valid_python_files():
    result = generate()
    assert {entry["pfad"] for entry in result["files"]} == EXPECTED_PATHS
    for entry in result["files"]:
        assert entry["sprache"] == "python"
        ast.parse(entry["code"])  # fail loud before quality seal gate

    assert result["code"][DB_REPOS]
    assert result["template"]["id"] == "tpl-infrastructure"
    assert result["template"]["source_level_name"] == "core-default"
    assert result["trace"]["datenmodell"] == "dm-4711"
    assert result["trace"]["design"] == "d-4711"
    assert result["trace"]["modul"] == "m-4711"


def test_db_repos_imports_domain_first_not_infrastructure():
    """Dependency inversion (konzept 12.1.1): Domain import comes FIRST."""
    code = generate()["code"][DB_REPOS]
    modules = ast_toplevel_imports(code)
    assert modules, "db_repos must contain import statements"
    assert modules[0] == "src.domain.kundenverwaltung"

    # The layer 0 / layer 3 hook imports follow the domain import.
    assert modules.index("src.domain.kundenverwaltung") < min(
        index for index, module in enumerate(modules)
        if module.startswith("julyve."))
    # Cross-layer direction check: infrastructure never drags the
    # interface layer in, and the domain module itself imports nothing.
    for entry in generate()["files"]:
        assert not any("src.interface" in module
                       for module in ast_toplevel_imports(entry["code"]))
        assert not any("src.infrastructure" in module
                       for module in ast_toplevel_imports(entry["code"]))


def test_db_repos_implements_domain_abcs():
    """Generated adapters subclass the imported repository ABCs (ports)."""
    code = generate()["code"][DB_REPOS]
    tree = ast.parse(code)

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == \
                "src.domain.kundenverwaltung":
            imported.update(alias.name for alias in node.names)
    assert {"Kunden", "AbstractKundenRepository",
            "Auftrag", "AbstractAuftragRepository"} <= imported

    classes = {node.name: [ast.unparse(base) for base in node.bases]
               for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
    for entity in ("Kunden", "Auftrag"):
        repo = classes[f"{entity}Repository"]
        assert f"Abstract{entity}Repository" in repo, (entity, repo)
        # The ABC itself is not (re)defined in the infrastructure layer.
        assert f"Abstract{entity}Repository" not in classes


def test_layer0_pii_and_audit_decorators_on_persist_paths():
    """Layer 0 (konzept 12.4): PII vault encryption + audit trail."""
    code = generate()["code"][DB_REPOS]
    decorators = ast_decorators(code)
    assert "pii_vault" in decorators
    assert "audit_trail" in decorators
    assert "@pii_vault(fields=" in code
    for entity_key in ("kunden", "auftrag"):
        assert f'@audit_trail(event="{entity_key}.persist")' in code
    assert "Layer 0" in code and "PII vault" in code

    # Destructive cache operations keep the audit decorator as well.
    cache_code = generate()["code"][CACHE]
    assert "audit_trail" in ast_decorators(cache_code)


def test_layer0_dsgvo_classification_from_datenmodell():
    """PII vault fields/classification derive from the Ebene 2 data model."""
    code = generate()["code"][DB_REPOS]
    # iban is a special-category field -> special_category classification.
    assert ('@pii_vault(fields=("name", "email", "iban"), '
            'classification="special_category")') in code
    # Auftrag has no classified fields: the floor decorator stays active.
    assert '@pii_vault(fields=(), classification="none")' in code
    komponenten = generate()["komponenten"]
    assert komponenten["pii_entities"] == ["Kunden"]
    assert komponenten["pii_classifications"] == {
        "Kunden": "special_category", "Auftrag": "none"}


def test_layer3_telemetry_hook_in_all_generated_files():
    """Layer 3 (konzept 12.4): /_agent/state telemetry pipeline hook."""
    for entry in generate()["files"]:
        assert "telemetry_hook" in ast_call_names(entry["code"])
        assert "Layer 3" in entry["code"]
        assert "telemetry" in entry["code"].lower()


def test_cache_and_external_context_from_design_node():
    result = generate()
    cache_code = result["code"][CACHE]
    assert 'class RedisCacheClient' in cache_code
    assert '_CACHE_BACKEND = "redis"' in cache_code
    assert "_DEFAULT_TTL_SECONDS = 600" in cache_code

    external_code = result["code"][EXTERNAL]
    assert "class ExternalServiceClient" in external_code
    assert '"dsgvo_scanner": "https://scanner.julyve.internal"' in \
        external_code
    assert "DEFAULT_TIMEOUT_SECONDS = 8" in external_code
    assert "MAX_RETRIES = 2" in external_code

    assert result["komponenten"]["repos"]["Kunden"] == {
        "port": "AbstractKundenRepository",
        "repo": "KundenRepository",
        "infra_module": "db_repos",
    }


def test_module_name_falls_back_to_slug_of_modul_title():
    modul = dict(MODUL_NODE, data={})
    result = infra_gen.generate_infrastructure(
        DATENMODELL_NODE, DESIGN_NODE, modul)
    assert result["komponenten"]["module_name"] == "kundenverwaltung_backend"
    assert "from src.domain.kundenverwaltung_backend import (" in \
        result["code"][DB_REPOS]


# --------------------------------------------------------------- overrides


MONGO_OVERRIDE = '''\
# Workspace override (konzept 12.3.2): default PostgreSQL adapter swapped
# to MongoDB (AD-v009-04). Layer 0 hooks + Layer 3 telemetry stay (floor).
from julyve.compliance.decorators import enforce_dsgvo, audit_trail


class ComplianceBaseRepository:
    @enforce_dsgvo(classification="special_category", action="persist")
    @audit_trail(event="infrastructure.persist")
    def persist_entity(self, entity_id, payload):
        return str(entity_id)


def forward_layer3_telemetry(metric, value, tags=None):
    telemetry_hook(metric, value, tags or {})


JINJA2_TEMPLATES = {
    "src/infrastructure/db_repos.py": """\\
# MongoDB adapter override (AD-v009-04). Domain import first (konzept
# 12.1.1), Layer 0 + Layer 3 hooks stay.
from src.domain.{{ module_name }} import (
{% for entity in entities %}
    {{ entity.abc_name }},
    {{ entity.name }},
{% endfor %})
from julyve.compliance.decorators import audit_trail, pii_vault
from julyve.runtime.telemetry import telemetry_hook


def emit_telemetry(metric, value, tags=None):
    telemetry_hook(metric, value, tags or {})


{% for entity in entities %}
class {{ entity.repository_name }}({{ entity.abc_name }}):
    # MongoDB storage driver override.
    @pii_vault(fields={{ entity.pii_tuple }}, classification="{{ entity.pii_class }}")
    @audit_trail(event="{{ entity.event_prefix }}.persist")
    def save(self, entity) -> str:
        # Layer 0 decorators above; Layer 3 telemetry below.
        emit_telemetry("mongo.persist.count", 1.0)
        return str(getattr(entity, "id", ""))

    def load(self, entity_id):
        raise NotImplementedError("mongodb driver injected at wiring")
{% endfor %}
""",
    "src/infrastructure/cache.py": """\\
# Cache override (keep hooks, swap driver naming).
from julyve.compliance.decorators import audit_trail
from julyve.runtime.telemetry import telemetry_hook


class {{ cache.client_name }}:
    @audit_trail(event="cache.override.delete")
    def delete(self, key: str) -> None:
        telemetry_hook("cache.override.delete.count", 1.0)
""",
    "src/infrastructure/external.py": """\\
# External override (keep hooks, swap transport naming).
from julyve.compliance.decorators import audit_trail
from julyve.runtime.telemetry import telemetry_hook


class ExternalServiceOverrideClient:
    @audit_trail(event="external.override.request")
    def call(self, service: str) -> dict:
        telemetry_hook("external.override.count", 1.0, {"service": service})
        return {"ok": True}
""",
}
'''

FLOOR_OVERRIDE_WITHOUT_BUNDLE = """\
# Workspace override: swaps nothing, keeps the floor patterns only.
from julyve.compliance.decorators import enforce_dsgvo, audit_trail


@enforce_dsgvo(classification="special_category", action="persist")
@audit_trail(event="infrastructure.persist")
def persist_entity(entity_id, payload):
    return str(entity_id)


def forward_layer3_telemetry(metric, value, tags=None):
    telemetry_hook(metric, value, tags or {})
"""


def test_workspace_override_swaps_driver_and_keeps_floor():
    tmpl_override.register_override(
        tenant_id="tenant-ahd",
        workspace_id="ws-kv",
        template_id="tpl-infrastructure",
        override_content=MONGO_OVERRIDE,
    )
    result = infra_gen.generate_infrastructure(
        DATENMODELL_NODE, DESIGN_NODE, MODUL_NODE,
        tenant_id="tenant-ahd", workspace_id="ws-kv")
    assert result["template"]["source_level_name"] == "workspace"
    assert result["template"]["bundle_source"] == "override"

    code = result["code"][DB_REPOS]
    assert "MongoDB" in code  # driver swapped
    tree = ast.parse(code)
    classes = {node.name: [ast.unparse(base) for base in node.bases]
               for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
    assert "AbstractKundenRepository" in classes["KundenRepository"]
    decorators = ast_decorators(code)
    assert {"pii_vault", "audit_trail"} <= decorators
    assert "telemetry_hook" in ast_call_names(code)
    # Layer 0 import still follows the Domain import (dependency inversion).
    modules = ast_toplevel_imports(code)
    assert modules[0].startswith("src.domain.")


def test_override_without_bundle_falls_back_to_core_default_bundle():
    """An override that drops JINJA2_TEMPLATES must not break generation."""
    tmpl_override.register_override(
        tenant_id="tenant-ahd",
        template_id="tpl-infrastructure",
        override_content=FLOOR_OVERRIDE_WITHOUT_BUNDLE,
    )
    result = infra_gen.generate_infrastructure(
        DATENMODELL_NODE, DESIGN_NODE, MODUL_NODE, tenant_id="tenant-ahd")
    assert result["template"]["source_level_name"] == "tenant"
    assert result["template"]["bundle_source"] == "core_default_fallback"
    assert "class KundenRepository(AbstractKundenRepository):" in \
        result["code"][DB_REPOS]


# ---------------------------------------------------------------- engines


def test_fallback_engine_matches_jinja2_output(monkeypatch):
    """The documented subset fallback renders identical output (no jinja2)."""
    baseline = generate()
    monkeypatch.setattr(infra_gen, "jinja2", None)
    fallback = infra_gen.generate_infrastructure(
        DATENMODELL_NODE, DESIGN_NODE, MODUL_NODE)
    assert fallback["code"] == baseline["code"]


def test_unknown_template_id_raises_keyerror():
    with pytest.raises(KeyError):
        infra_gen.generate_infrastructure(
            DATENMODELL_NODE, DESIGN_NODE, MODUL_NODE, template_id="tpl-nope")


def test_datenmodell_without_entitaeten_raises():
    with pytest.raises(infra_gen.InfrastructureGenerationError):
        infra_gen.generate_infrastructure(
            {"id": "dm-x", "data": {}}, DESIGN_NODE, MODUL_NODE)
