# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: tpl-domain template + Domain-Layer generator.

Konzept v009 12.1.1 (Domain Layer) + 12.3.1 #5 + Kanban task t_0e8133c6:

1. tpl-domain is registered as a CORE template without a compliance
   floor; its content is a Jinja2 bundle with '###-file:' sections for
   entities.py, services.py, rules.py and ports.py.
2. generate_domain(datenmodell, prozess, entscheidungstabelle) renders
   that bundle: Pydantic entities from datenmodell, use case classes
   from prozess, deterministic 2^n rule functions from
   entscheidungstabelle and abstract repository ports (ABC interfaces).
3. STRICT no-I/O: the generated modules import only abc/pydantic/
   datetime and sibling src.domain modules - no os, no requests, no
   sqlalchemy etc. (konzept 12.1.1: the Domain Layer knows nobody).
   The ABC interfaces are inspectable-abstract, and rule functions are
   deterministic (same input -> same output, no state).

ASCII-only file per project convention.
"""
from __future__ import annotations

import ast
import asyncio
import importlib
import inspect
import sys
from pathlib import Path

import pytest

from backend import policy_linter
from backend import template_override
from backend import template_registry
from backend.generators import domain_generator as gen
from backend.generators.interface_generator import SECTION_MARKER

# ---------------------------------------------------------------- nodes

DATENMODELL_NODE = {
    "id": "n-datenmodell",
    "type": "datenmodell",
    "name": "Kunden-Datenmodell",
    "data": {
        "entitaeten": [
            {"name": "users",
             "attribute": ["id", "username", "email", "password_hash"]},
            {"name": "pages",
             "attribute": ["id", "title", "content", "created_at"]},
        ],
        "beziehungen": [{"von": "users", "nach": "pages", "typ": "1:n"}],
    },
}

PROZESS_NODE = {
    "id": "n-prozess",
    "type": "prozess",
    "name": "Kreditpruefung",
}

# ET-Node per 'parent' auf den prozess verlinkt -> Regel-Funktion wird in
# den Use-Case einkompiliert (konzept 12.1.1: Prozesse + Entscheidungen).
ENTSCHEIDUNGSTABELLE_NODE = {
    "id": "n-et",
    "type": "entscheidungstabelle",
    "name": "Kreditentscheidung",
    "parent": "n-prozess",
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

# Unverlinkte ET: gleiche Logik, aber ohne parent -> Use-Case ohne
# einkompilierte Regelfunktion (Else-Zweig des Service-Templates).
ET_UNVERLINKT_NODE = dict(ENTSCHEIDUNGSTABELLE_NODE, parent=None)


@pytest.fixture(autouse=True)
def _isolated_registry():
    """Hermetic registry + override state for every test."""
    template_registry.reset_registry()
    template_override.clear_overrides()
    template_registry.register_default_templates()
    yield
    template_registry.reset_registry()
    template_override.clear_overrides()


def _generiert() -> dict[str, str]:
    return gen.generate_domain(
        DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE)


def _generiertes_paket(root: Path, files: dict[str, str]) -> None:
    """Schreibt files als src-Paket (inkl. __init__.py) unter root."""
    (root / "src" / "domain").mkdir(parents=True, exist_ok=True)
    (root / "src" / "__init__.py").write_text("", encoding="utf-8")
    (root / "src" / "domain" / "__init__.py").write_text("", encoding="utf-8")
    for rel_path, content in files.items():
        target = root.joinpath(*rel_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _importiere_alle(root: Path):
    """Importiert alle vier generierten Module (mit sys/modules-Hygiene).

    sys.modules-Eintraege fuer 'src*' werden vor UND nach dem Import
    geloescht, damit parallele Dateien (z. B. test_tpl_interface) sich
    nicht gegenseitig das tmp_path-src-Paket cachen.
    """
    def _entsorgen():
        for name in [k for k in sys.modules
                     if k == "src" or k.startswith("src.")]:
            del sys.modules[name]

    _entsorgen()
    sys.path.insert(0, str(root))
    try:
        return (
            importlib.import_module("src.domain.entities"),
            importlib.import_module("src.domain.ports"),
            importlib.import_module("src.domain.rules"),
            importlib.import_module("src.domain.services"),
        )
    finally:
        try:
            sys.path.remove(str(root))
        except ValueError:
            pass
        _entsorgen()


# ------------------------------------------- 1: template registry tests


def test_tpl_domain_registered_as_non_floor_core_template():
    template = template_registry.get_template("tpl-domain")
    assert template is not None
    assert template.category == template_registry.CATEGORY_CORE
    assert template.compliance_floor is False
    template_registry.parse_version(template.version)  # SemVer well-formed


def test_tpl_domain_content_is_jinja2_bundle():
    content = template_registry.get_template("tpl-domain").content
    assert "{{ " in content and "{%" in content  # Jinja2, not Python source
    for marker in (
        SECTION_MARKER + "src/domain/entities.py",
        SECTION_MARKER + "src/domain/services.py",
        SECTION_MARKER + "src/domain/rules.py",
        SECTION_MARKER + "src/domain/ports.py",
    ):
        assert marker in content
    # Repository-ABC + 2^n-Regelmatrix sind Kerninhalt (konzept 12.3.1 #5).
    assert "abc.ABC" in content
    assert "{{ et.funktions_name }}" in content
    assert "_REGELMATRIZEN_" in content


def test_tpl_domain_has_no_compliance_floor_patterns():
    assert policy_linter.has_compliance_floor("tpl-domain") is False
    # Free-form start point (konzept 12.3.2): any content overrides it.
    result = policy_linter.lint_override("tpl-domain", "x = 1\n")
    assert result["valid"] is True
    assert result["checked_patterns"] == []


# ----------------------------------------------- 2: render context tests


def test_build_render_context_derives_ebene2_names():
    context = gen.build_render_context(
        DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE)
    assert context["braucht_datetime"] is True  # created_at
    assert [e["class_name"] for e in context["entitaeten"]] == \
        ["Users", "Pages"]
    users_felder = context["entitaeten"][0]["field_lines"]
    assert "id: str = \"\"" in users_felder
    assert "page_ids: list[str] = Field(default_factory=list)" \
        in users_felder  # 1:n beziehung users->pages
    assert [p["class_name"] for p in context["ports"]] == [
        "AbstractUsersRepository", "AbstractPagesRepository"]
    assert context["regel_funktionen"] == ["pruefe_kreditentscheidung"]
    use_case = context["use_cases"][0]
    assert use_case["class_name"] == "KreditpruefungUseCase"
    assert use_case["repo_typ"] == "AbstractUsersRepository"
    # ET per parent verlinkt -> Regel-Funktion im Use-Case verkoppelt.
    assert use_case["rule_fn"] == "pruefe_kreditentscheidung"


def test_build_render_context_unlinked_et_has_no_rule_fn():
    context = gen.build_render_context(
        DATENMODELL_NODE, PROZESS_NODE, ET_UNVERLINKT_NODE)
    assert context["use_cases"][0]["rule_fn"] is None


# --------------------------------------------- 3: generator output tests


def test_generate_domain_emits_expected_files():
    files = _generiert()
    assert set(files) == {
        "src/domain/entities.py",
        "src/domain/services.py",
        "src/domain/rules.py",
        "src/domain/ports.py",
    }
    # entities: datenmodell -> pydantic models, datetime import da
    # 'created_at' als Zeitfeld erkannt wird.
    assert "from pydantic import BaseModel" in files["src/domain/entities.py"]
    assert "from datetime import datetime" in files["src/domain/entities.py"]
    assert "class Users(BaseModel):" in files["src/domain/entities.py"]
    assert "class Pages(BaseModel):" in files["src/domain/entities.py"]
    # services: prozess -> use case class mit Regel-Funktion
    svcs = files["src/domain/services.py"]
    assert "class KreditpruefungUseCase:" in svcs
    assert "pruefe_kreditentscheidung(werte)" in svcs
    # rules: entscheidungstabelle -> deterministische Regelfunktion
    rules = files["src/domain/rules.py"]
    assert "def pruefe_kreditentscheidung(werte: dict | None = None)" \
        in rules
    assert "'id': 'R1'" in rules  # Regelmatrix via repr (None-safe)
    # ports: repository ABC interfaces
    ports = files["src/domain/ports.py"]
    assert "class AbstractUsersRepository(abc.ABC):" in ports
    assert "@abc.abstractmethod" in ports


def test_generate_domain_unlinked_et_skips_rule_import():
    files = gen.generate_domain(
        DATENMODELL_NODE, PROZESS_NODE, ET_UNVERLINKT_NODE)
    svcs = files["src/domain/services.py"]
    assert "from src.domain.rules import" not in svcs
    assert "entscheidung" not in svcs
    assert "def pruefe_" in files["src/domain/rules.py"]  # Funktion bleibt


def test_generate_domain_is_deterministic():
    files = _generiert()
    assert files == gen.generate_domain(
        DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE)


def test_generate_domain_writes_to_out_dir(tmp_path):
    files = gen.generate_domain(
        DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
        out_dir=tmp_path)
    for rel_path in files:
        assert tmp_path.joinpath(*rel_path.split("/")).is_file()


# ------------------------------------ 4: generated code behaviour tests


def test_generated_entities_are_pydantic_models(tmp_path):
    files = _generiert()
    _generiertes_paket(tmp_path, files)
    ents, _ports, _rules, _svcs = _importiere_alle(tmp_path)
    import pydantic

    benutzer = ents.Users(id="u1", username="bob", email="b@julyve.de")
    assert isinstance(benutzer, pydantic.BaseModel)
    assert benutzer.model_dump() == {
        "id": "u1", "username": "bob", "email": "b@julyve.de",
        "password_hash": "", "page_ids": [],
    }
    seite = ents.Pages(id="p1", title="Startseite", created_at=None)
    assert seite.created_at is None
    assert list(ents.Users.model_fields) == [
        "id", "username", "email", "password_hash", "page_ids"]
    assert list(ents.Pages.model_fields) == [
        "id", "title", "content", "created_at"]


def test_generated_ports_are_abstract_abc_interfaces(tmp_path):
    files = _generiert()
    _generiertes_paket(tmp_path, files)
    ents, ports, _rules, _svcs = _importiere_alle(tmp_path)

    for name, entity in (("AbstractUsersRepository", ents.Users),
                         ("AbstractPagesRepository", ents.Pages)):
        klasse = getattr(ports, name)
        assert inspect.isabstract(klasse)
        try:
            klasse()
            raise AssertionError(f"{name} should not be instantiable")
        except TypeError:
            pass
        abstrakt = {m for m in klasse.__abstractmethods__}
        assert abstrakt == {"save", "get", "get_all", "delete"}
        # Signatur-Verdrahtung: save nimmt die Entity aus dem datenmodell.
        assert "entity" in inspect.signature(klasse.save).parameters
    # Port-Methoden sind async (konzept 12.1.1 Beispiel: async def save).
    assert inspect.iscoroutinefunction(ports.AbstractUsersRepository.get)


def test_generated_rule_functions_are_deterministic(tmp_path):
    files = _generiert()
    _generiertes_paket(tmp_path, files)
    _ents, _ports, rules, _svcs = _importiere_alle(tmp_path)
    pruefe = rules.pruefe_kreditentscheidung

    # 1) Determinismus: gleiche Eingabe -> gleiche Ausgabe.
    assert pruefe({"bonitaet": "j"}) == pruefe({"bonitaet": "j"})
    # 2) Regel R1 zutrifft (don't-care 'umsatz_hoch' ignoriert).
    assert pruefe({"bonitaet": "j"}) == {
        "regel_id": "R1",
        "aktionen": {"kredit_vergeben": "j", "begruendung": "bonitaet_ok"},
    }
    # 3) Regel R2 zutrifft.
    assert pruefe({"bonitaet": "n", "umsatz_hoch": "niedrig"}) == {
        "regel_id": "R2",
        "aktionen": {"kredit_vergeben": "n", "begruendung": "abgelehnt"},
    }
    # 4) Keine Regel zutrifft -> None + leere Aktionen (Else-Fallback).
    assert pruefe({"umsatz_hoch": "hoch"}) == \
        {"regel_id": None, "aktionen": {}}
    # 5) Zellwert-Normalisierung: 'JA' -> 'j'.
    assert pruefe({"bonitaet": "JA"})["regel_id"] == "R1"
    # 6) Ergebnis ist eine Kopie: Mutation veraendert die Regelmatrix
    #    nicht (kein verdeckter Zustand -> deterministisch).
    erstes = pruefe({"bonitaet": "j"})
    erstes["aktionen"]["kredit_vergeben"] = "MUTIERT"
    assert pruefe({"bonitaet": "j"})["aktionen"]["kredit_vergeben"] == "j"


def test_generated_services_use_di_and_rules(tmp_path):
    files = _generiert()
    _generiertes_paket(tmp_path, files)
    ents, ports, rules, svcs = _importiere_alle(tmp_path)

    ergebnis_regel = rules.pruefe_kreditentscheidung({"bonitaet": "j"})

    class SpeicherRepository(ports.AbstractUsersRepository):
        """In-Memory-Port-Implementierung: beweist, dass der Use-Case
        ohne jede I/O-Abhaenkbarkeit laufen laesst (konzept 12.1.1)."""

        async def save(self, entity):
            self.gespeichert = entity

        async def get(self, entity_id):
            return None

        async def get_all(self):
            return []

        async def delete(self, entity_id):
            pass

    speicher = SpeicherRepository()
    use_case = svcs.KreditpruefungUseCase(repo=speicher)
    assert use_case._repo is speicher  # Dependency Injection des Ports

    ausgang = asyncio.run(use_case.ausfuehren({"bonitaet": "j"}))
    assert ausgang == {
        "prozess": "Kreditpruefung",
        "entscheidung": ergebnis_regel,
    }
    # Determinismus auch ueber den Use-Case (2^n-Logik, keine Uhr, kein
    # Zufall): zweimal gleiche Eingabe -> gleiche Ausgabe.
    assert asyncio.run(use_case.ausfuehren({"bonitaet": "j"})) == ausgang

    # Ohne Port-Einsetzung laeuft der Use-Case trotzdem (Default None).
    nackter_use_case = svcs.KreditpruefungUseCase()
    assert asyncio.run(nackter_use_case.ausfuehren({"bonitaet": "j"})) == \
        ausgang


# ------------------------------------------ 5: STRICT no-I/O tests


_ERLAUBTE_IMPORT_WURZELN = frozenset({
    "__future__", "abc", "pydantic", "datetime", "src",
})


def _import_wurzeln(code: str) -> set[str]:
    wurzeln: set[str] = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            wurzeln.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                wurzeln.add(node.module.split(".")[0])
    return wurzeln


def test_generated_code_imports_no_io_modules():
    """STRICT no-I/O (konzept 12.1.1 2.2): nur erlaubte Import-Wurzeln."""
    files = _generiert()
    for pfad, code in files.items():
        wurzeln = _import_wurzeln(code)
        assert wurzeln <= _ERLAUBTE_IMPORT_WURZELN, (pfad, wurzeln)
        ast.parse(code)  # jedes File ist gueltiges Python


def test_pruefe_ohne_io_rejects_io_and_layer_imports():
    gen.pruefe_ohne_io("import abc\nimport datetime\n", "ok.py")  # keine Ex.
    with pytest.raises(gen.DomainGenerationError) as io_exc:
        gen.pruefe_ohne_io("import os\nimport requests\n", "x.py")
    assert "os" in str(io_exc.value)
    with pytest.raises(gen.DomainGenerationError) as db_exc:
        gen.pruefe_ohne_io("from sqlalchemy import create_engine\n", "x.py")
    assert "sqlalchemy" in str(db_exc.value)
    # Dependency Rule: Domain Layer importiert keine Interface-Module.
    with pytest.raises(gen.DomainGenerationError) as layer_exc:
        gen.pruefe_ohne_io("from src.interface.api import router\n", "x.py")
    assert "interface" in str(layer_exc.value)
    with pytest.raises(gen.DomainGenerationError) as infra_exc:
        gen.pruefe_ohne_io(
            "from src.infrastructure.db import repo\n", "x.py")
    assert "infrastructure" in str(infra_exc.value)


def test_generate_domain_rejects_io_tainted_override():
    """Ein tpl-domain Override mit I/O-Importen fail-fast beim Rendern."""
    dateien = _generiert()
    verseucht = "".join(
        f"{SECTION_MARKER}{pfad}\n{kod}" for pfad, kod in dateien.items()
    ).replace(
        "from pydantic import BaseModel, Field",
        "import os\nimport requests\nfrom pydantic import BaseModel, Field",
        1,
    )
    template_override.register_override(
        tenant_id="tenant-ahd",
        template_id="tpl-domain",  # ohne Floor: jedes Content erlaubt
        override_content=verseucht,
    )
    with pytest.raises(gen.DomainGenerationError) as excinfo:
        gen.generate_domain(
            DATENMODELL_NODE, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE,
            tenant_id="tenant-ahd")
    meldung = str(excinfo.value)
    assert "I/O import forbidden" in meldung
    assert "os" in meldung and "requests" in meldung


# ------------------------------------------ 6: input validation tests


def test_generate_domain_validates_node_types():
    for falsch, argname in (
        (PROZESS_NODE, "datenmodell_node"),
        (DATENMODELL_NODE, "prozess_node"),
        (DATENMODELL_NODE, "entscheidungstabelle_node"),
    ):
        args = {
            "datenmodell_node": DATENMODELL_NODE,
            "prozess_node": PROZESS_NODE,
            "entscheidungstabelle_node": ENTSCHEIDUNGSTABELLE_NODE,
        }
        args[argname] = falsch
        with pytest.raises(ValueError) as excinfo:
            gen.generate_domain(**args)
        assert argname in str(excinfo.value)
    with pytest.raises(ValueError):
        gen.generate_domain(None, PROZESS_NODE, ENTSCHEIDUNGSTABELLE_NODE)


def test_generate_domain_requires_et_pflicht_listen():
    # Alle drei data-Listen sind Pflicht (konzept data_schema).
    mit_leerer_regeln = {
        "id": "x",
        "type": "entscheidungstabelle",
        "name": "Leere ET",
        "data": {"bedingungen": [{"name": "x"}],
                 "aktionen": [{"name": "y"}]},
    }
    with pytest.raises(ValueError) as excinfo:
        gen.generate_domain(
            DATENMODELL_NODE, PROZESS_NODE, mit_leerer_regeln)
    assert "regeln" in str(excinfo.value)
    assert "Pflicht" in str(excinfo.value)

    ohne_regeln_key = {
        "id": "x",
        "type": "entscheidungstabelle",
        "name": "Ohne Regeln",
        "data": {"bedingungen": [{"name": "x"}],
                 "aktionen": [{"name": "y"}], "regeln": []},
    }
    with pytest.raises(ValueError) as excinfo:
        gen.generate_domain(
            DATENMODELL_NODE, PROZESS_NODE, ohne_regeln_key)
    assert "regeln" in str(excinfo.value)
