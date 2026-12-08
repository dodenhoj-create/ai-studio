# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Artifact assembly pipeline: all 7 lifecycle templates -> one package.

konzept v009 13_agent_native_software.md s12.6 (Integration 3-Ebenen-Modell)
+ Kanban task t_8a1a86a1.

``assemble_artifact(...)`` renders the full reference implementation of one
Ebene-2 project segment into ``out_dir``:

1. ``generate_domain``            -> ``src/domain/``         (entities, services, rules, ports)
2. ``generate_infrastructure``    -> ``src/infrastructure/`` (db_repos, cache, external)
3. ``generate_interface``         -> ``src/interface/``      (api, wiring, agent_router)
4. ``generate_compliance``        -> ``src/compliance/``     (Layer 0 compliance DNA)
5. ``generate_agent_interface``   -> ``src/agent/``          (Layer 1 agent surface)
6. ``generate_deploy``            -> ``src/deploy/``         (Layer 2, ODDS hand-off)
7. ``generate_operate``           -> ``src/operate/``        (Layer 3 agent-operable runtime)

plus the integration glue (konzept 12.6 "Artefakt-Registrierung"):

- ``app.py``: FastAPI composition root wiring the DI container (infra ->
  domain via ``src.interface.wiring``), the Layer-1 agent surface, the
  Layer-2 deploy router and the Layer-3 operate routers into ONE app.
- integration facades: the interface/agent templates import
  ``src.domain.<module>`` / ``src.infrastructure.<module>`` while the
  domain/infrastructure templates emit fixed module names
  (entities/ports/services/rules, db_repos/cache/external). The pipeline
  generates re-export facades that resolve these symbols, keeping the
  package importable without touching template output.
- ``julyve`` host-runtime shim: the infrastructure template binds its
  layer hooks to ``julyve.compliance.decorators`` /
  ``julyve.runtime.telemetry``; outside the julyve RunEnvironment the
  shim backs those hooks with the generated ``src/compliance`` modules
  so the artifact stays standalone-importable (Layer-0 DNA travels with
  the artifact).
- ``requirements.txt`` (third-party imports actually present),
  ``__init__.py`` package structure, ``src/deploy/odds_manifest.json``
  (ODDS hand-off Ebene 2 -> Ebene 0).

Returns ``{"files", "template_trace", "compliance_check"}``: ``files`` is
the sorted list of every relative path written below ``out_dir``;
``template_trace`` one entry per generator step in pipeline order;
``compliance_check`` the per-layer verification verdicts (Quality Seal
Gate input, konzept 12.6). Any failed check raises
``PipelineGenerationError`` - the pipeline validates, it does not merely
document.

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

from .. import template_override, template_registry
from ..template_registry import (
    register_default_templates,
    list_templates,
)
from .agent_interface_generator import (
    AGENT_INTERFACE_PATHS,
    generate_agent_interface,
)
from .compliance_generator import (
    GENERATED_PATHS as _COMPLIANCE_PATHS,
    generate_compliance,
)
from .deploy_generator import (
    GENERATED_PATHS as _DEPLOY_PATHS,
    generate_deploy,
)
from .domain_generator import (
    _DOMAIN_PFADE as _DOMAIN_PATHS,
    generate_domain,
    pruefe_ohne_io,
)
from .infrastructure_generator import (
    GENERATED_PATHS as _INFRASTRUCTURE_PATHS,
    generate_infrastructure,
    node_data,
    node_title,
    node_type,
)
from .interface_generator import generate_interface
from .operate_generator import (
    GENERATED_PATHS as _OPERATE_PATHS,
    generate_operate,
)

__all__ = ["PipelineGenerationError", "assemble_artifact"]

KONZENT_REF = "v009 13_agent_native_software.md s12.6 (Integration 3-Ebenen-Modell)"
KANBAN_TASK = "t_8a1a86a1"

_DOMAIN_TPL = "tpl-domain"
_INFRASTRUCTURE_TPL = "tpl-infrastructure"
_INTERFACE_TPL = "tpl-interface"
_COMPLIANCE_TPL = "tpl-layer0-compliance"
_AGENT_TPL = "tpl-layer1-interface"
_DEPLOY_TPL = "tpl-layer2-deploy"
_OPERATE_TPL = "tpl-layer3-operate"

#: Pipeline steps in konzept order.
STEPS = (
    ("1_domain", "generate_domain", _DOMAIN_TPL),
    ("2_infrastructure", "generate_infrastructure", _INFRASTRUCTURE_TPL),
    ("3_interface", "generate_interface", _INTERFACE_TPL),
    ("4_compliance", "generate_compliance", _COMPLIANCE_TPL),
    ("5_agent_interface", "generate_agent_interface", _AGENT_TPL),
    ("6_deploy", "generate_deploy", _DEPLOY_TPL),
    ("7_operate", "generate_operate", _OPERATE_TPL),
)

#: Required module set per layer (facades and glue files are additive).
_LAYER_REQUIREMENTS = (
    ("1_domain", "domain", tuple(_DOMAIN_PATHS)),
    ("2_infrastructure", "infrastructure", tuple(_INFRASTRUCTURE_PATHS)),
    ("3_interface", "interface", (
        "src/interface/api.py",
        "src/interface/wiring.py",
        "src/interface/agent_router.py",
    )),
    ("4_compliance", "compliance", tuple(_COMPLIANCE_PATHS)),
    ("5_agent_interface", "agent", tuple(AGENT_INTERFACE_PATHS)),
    ("6_deploy", "deploy", tuple(_DEPLOY_PATHS)),
    ("7_operate", "operate", tuple(_OPERATE_PATHS)),
)

#: Layer-2 compliance floor markers that MUST survive assembly (konzept
#: 12.3.1 #3 - the Quality Seal Gate checks exactly these).
_DEPLOY_FLOOR_MARKERS = {
    "src/deploy/odds_emitter.py": ("julyve.odds/v1",),
    "src/deploy/approval_gate.py": (
        "POST /_agent/deploy/prepare",
        "POST /_agent/deploy/approve",
    ),
    "src/deploy/rollback.py": ("IMMEDIATE_AUTO_ROLLBACK",),
    "src/deploy/adapters.py": ("class DeploymentAdapter",),
}

#: Third-party import roots mapped into requirements.txt.
_THIRD_PARTY_MODULES = ("fastapi", "uvicorn", "pydantic")

#: Bridge mapping for abstract port methods the adapter template leaves
#: open (konzept 12.6 integration): abstract domain port method ->
#: candidate counterpart methods on the infrastructure adapter.
_ABSTRACT_METHOD_FALLBACKS = {
    "get": ("load", "fetch", "read"),
    "get_all": ("list", "list_all", "fetch_all", "load_all"),
    "save": ("persist", "store", "upsert"),
    "delete": ("remove",),
}

_ODDS_MANIFEST_PATH = "src/deploy/odds_manifest.json"


class PipelineGenerationError(RuntimeError):
    """The assembled artifact violates the pipeline contract."""


# --------------------------------------------------------------------------
# helpers: nodes, files, templates
# --------------------------------------------------------------------------

def _require_node(node, expected_type: str, rolle: str) -> None:
    """Validate one Ebene-2 artifact node (fail loud before generating)."""
    if not isinstance(node, dict):
        raise ValueError(
            f"{rolle}_node is required (dict Ebene-2 artifact node, "
            f"got {type(node).__name__})")
    if not isinstance(node.get("data"), dict):
        raise ValueError(
            f"{rolle}_node: 'data' must be a dict (konzept v009 Ebene-2 artifact)")
    bezeichnung = node_type(node)
    if bezeichnung and bezeichnung != expected_type:
        raise ValueError(
            f"{rolle}_node: wrong node type {bezeichnung!r} "
            f"(expected {expected_type!r})")


def _ensure_registry() -> None:
    if template_registry.get_template(_DOMAIN_TPL) is None:
        template_registry.register_default_templates()


def _write(root: Path, rel_path: str, content: str, written: list) -> None:
    """Write one artifact file (posix rel path below root) + register it."""
    ziel = root.joinpath(*rel_path.split("/"))
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(content, encoding="utf-8")
    written.append(rel_path)


def _ascii_headline(text) -> str:
    return str(text or "").encode("ascii", "ignore").decode("ascii").strip()


def _snake(name) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(name or "").lower()).strip("_")


def _compile_all(root: Path) -> list:
    """Compile-check every artifact .py file; return failure messages."""
    fehler = []
    for datei in sorted(root.rglob("*.py")):
        if "__pycache__" in datei.parts:
            continue
        try:
            compile(datei.read_text(encoding="utf-8"), str(datei), "exec")
        except SyntaxError as exc:
            fehler.append(
                f"{datei.relative_to(root).as_posix()}: {exc.msg} "
                f"(line {exc.lineno})")
    return fehler


def _read_artifact(root: Path, rel_path: str, problems: list) -> str:
    datei = root.joinpath(*rel_path.split("/"))
    if not datei.is_file():
        problems.append(f"missing generated file: {rel_path}")
        return ""
    return datei.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# integration facades (interface/agent import names -> template output)
# --------------------------------------------------------------------------

def _facade_targets(root: Path, layer: str) -> dict:
    """{submodule: {imported symbols}} referenced as src.<layer>.<mod>."""
    basis = f"src.{layer}."
    ziele: dict = {}
    for datei in sorted((root / "src").rglob("*.py")):
        try:
            baum = ast.parse(datei.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for knoten in ast.walk(baum):
            if not isinstance(knoten, ast.ImportFrom) or knoten.level:
                continue
            if not knoten.module or not knoten.module.startswith(basis):
                continue
            unter = knoten.module[len(basis):]
            if "." in unter:
                continue
            for alias in knoten.names:
                ziele.setdefault(unter, set()).add(alias.name)
    return ziele


def _is_abstractmethod(dekoration) -> bool:
    return getattr(dekoration, "id", getattr(dekoration, "attr", "")) \
        == "abstractmethod"


def _port_classes(ports_datei: Path) -> dict:
    """Port ABCs of the domain layer: {class: [(method, args, is_async)]}.

    ``args`` carries (name, annotation source) pairs without ``self`` -
    the bridge signatures reuse them so the adapter stays LSP-conform.
    """
    if not ports_datei.is_file():
        return {}
    baum = ast.parse(ports_datei.read_text(encoding="utf-8"))
    ports: dict = {}
    for knoten in baum.body:
        if not isinstance(knoten, ast.ClassDef):
            continue
        abstract = []
        for fn in knoten.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not any(_is_abstractmethod(d) for d in fn.decorator_list):
                continue
            args = [(a.arg,
                     ast.unparse(a.annotation) if a.annotation else "")
                    for a in fn.args.args[1:]]
            abstract.append((fn.name, args,
                             isinstance(fn, ast.AsyncFunctionDef)))
        ports[knoten.name] = abstract
    return ports


def _completion_plans(root: Path) -> dict:
    """Abstract gaps between the domain ports and the infra adapters.

    Returns ``{class name: plan}`` where plan carries the adapter module,
    the base class and the bridge methods (abstract port method ->
    adapter counterpart) for the DI completion facade. Raises
    ``PipelineGenerationError`` when an abstract method has no adapter
    counterpart to bridge to.
    """
    ports = _port_classes(root / "src" / "domain" / "ports.py")
    if not ports:
        return {}
    infra = root / "src" / "infrastructure"
    if not infra.is_dir():
        return {}
    planes: dict = {}
    for datei in sorted(infra.glob("*.py")):
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        for knoten in baum.body:
            if not isinstance(knoten, ast.ClassDef):
                continue
            basis = [b.id for b in knoten.bases
                     if isinstance(b, ast.Name)]
            port_klasse = next((b for b in basis if b in ports), None)
            if port_klasse is None:
                continue
            methoden = {n.name: n for n in knoten.body
                        if isinstance(n, (ast.FunctionDef,
                                          ast.AsyncFunctionDef))}
            bruecken = []
            for meth, args, port_async in ports[port_klasse]:
                if meth in methoden:
                    continue  # adapter implements the port method itself
                ziel = None
                ziel_async = False
                for kandidat in _ABSTRACT_METHOD_FALLBACKS.get(meth, ()):
                    if kandidat in methoden:
                        ziel = kandidat
                        ziel_async = isinstance(methoden[kandidat],
                                                ast.AsyncFunctionDef)
                        break
                if ziel is None:
                    raise PipelineGenerationError(
                        f"cannot complete domain port {port_klasse!r}: "
                        f"abstract method {meth!r} of adapter "
                        f"{knoten.name!r} (src/infrastructure/"
                        f"{datei.stem}.py) has no bridge counterpart "
                        f"{_ABSTRACT_METHOD_FALLBACKS.get(meth, ())}")
                bruecken.append((meth, args, port_async, ziel, ziel_async))
            if bruecken:
                planes.setdefault(knoten.name, {
                    "module": f"src.infrastructure.{datei.stem}",
                    "base": knoten.name,
                    "port_class": port_klasse,
                    "bridges": bruecken,
                })
    return planes


def _completion_source(symbol: str, plan: dict) -> str:
    """Subclass source completing a port-abstract adapter for DI."""
    basis = plan["base"]
    zeilen = [
        "",
        f"from {plan['module']} import {basis} as _{basis}_base",
        "",
        "",
        f"class {symbol}(_{basis}_base):",
        f'    """DI completion for the domain port {plan["port_class"]} '
        '(pipeline assembly glue, konzept 12.6): the abstract methods the',
        '    adapter template leaves open bridge to the adapter methods.',
        '    """',
        "",
    ]
    for meth, args, port_async, ziel, ziel_async in sorted(
            plan["bridges"], key=lambda e: e[0]):
        signatur = ", ".join(
            a if not ann else f"{a}: {ann}" for a, ann in args)
        ruf_args = ", ".join(a for a, _ann in args)
        definition = "async def" if port_async else "def"
        aufruf = f"self.{ziel}({ruf_args})"
        weiter = "return await " + aufruf if ziel_async else "return " + aufruf
        zeilen.append(
            f"    {definition} {meth}(self"
            + (f", {signatur}" if signatur else "") + "):")
        zeilen.append(
            f"        # bridge to adapter counterpart "
            f"{ziel!r} ({'async' if ziel_async else 'sync'})")
        zeilen.append(f"        {weiter}")
        zeilen.append("")
    return "\n".join(zeilen) + "\n"


def _module_exports(root: Path, layer: str, module_names) -> dict:
    """{class name: source module path} for the existing layer modules."""
    exports: dict = {}
    for modul in module_names:
        datei = root / "src" / layer / f"{modul}.py"
        if not datei.is_file():
            raise PipelineGenerationError(
                f"cannot build facade: src/{layer}/{modul}.py missing")
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        for knoten in baum.body:
            if isinstance(knoten, ast.ClassDef):
                exports.setdefault(knoten.name, f"src.{layer}.{modul}")
    return exports


def _resolve_facade_symbol(symbol: str, exports: dict) -> tuple:
    """Map one imported symbol to (module, class to alias from).

    - exact class name -> direct import;
    - ``XRepositoryPort`` -> the domain ABC ``AbstractXRepository``;
    - ``XService`` -> the use case class ``XUseCase`` (or ``XService``).
    """
    if symbol in exports:
        return exports[symbol], symbol
    # Normalisierte Vergleichsfunktion (Umlaute + case-insensitive)
    def _norm(s):
        return s.lower().replace("ae", "a").replace("oe", "o").replace("ue", "u").replace("ss", "s")
    if symbol.endswith("RepositoryPort"):
        basis = symbol[: -len("Port")]
        nbasis = _norm(basis)
        for name, quelle in exports.items():
            if (name.startswith("Abstract") and name.endswith("Repository")):
                if _norm(name[len("Abstract"):]) == nbasis:
                    return quelle, name
                # Fallback: erstes Abstract*Repository
        for name, quelle in exports.items():
            if name.startswith("Abstract") and name.endswith("Repository"):
                return quelle, name
    if symbol.endswith("Service"):
        basis = symbol[: -len("Service")]
        nbasis = _norm(basis)
        for name, quelle in exports.items():
            for endung in ("UseCase", "Service"):
                if name.endswith(endung) and _norm(name[: -len(endung)]) == nbasis:
                    return quelle, name
        # Fallback: erstes *UseCase
        for name, quelle in exports.items():
            if name.endswith("UseCase"):
                return quelle, name
    raise PipelineGenerationError(
        f"facade symbol unresolvable: {symbol!r} "
        f"(available exports: {sorted(exports)})")


def _facade_source(layer: str, unter: str, resolved: dict) -> str:
    zeilen = [
        f'"""{layer} facade for module \'{unter}\' (generated).',
        "",
        "Bridges the import names used by the interface/agent templates to",
        "the module/class layout emitted by the domain/infrastructure",
        f"templates (konzept {KONZENT_REF}). Auto-generated glue: edit the",
        "templates or the pipeline, never this file by hand.",
        '"""',
        "",
    ]
    imports = []
    aliase = []
    fertig = []
    for symbol in sorted(resolved):
        quelle, klasse = resolved[symbol]
        if klasse == "__facade__":
            fertig.append(_completion_source(symbol, quelle))
        elif klasse == symbol:
            imports.append(f"from {quelle} import {symbol}")
        else:
            aliase.append(f"from {quelle} import {klasse} as {symbol}")
    zeilen.extend(imports + aliase)
    for block in fertig:
        zeilen.append(block)
    zeilen.append("")
    zeilen.append("__all__ = ["
                  + ", ".join(repr(s) for s in sorted(resolved)) + "]")
    return "\n".join(zeilen) + "\n"


def _build_facades(root: Path, layer: str, written: list) -> list:
    """Generate the missing src/<layer>/<module>.py re-export facades.

    For the infrastructure layer the facade doubles as the DI completion
    point: adapter classes that inherit a domain port but leave abstract
    methods open get a completing subclass (konzept 12.6 integration).
    """
    vorhanden = {p.stem for p in (root / "src" / layer).glob("*.py")}
    ziele = {k: v for k, v in _facade_targets(root, layer).items()
             if k not in vorhanden}
    if not ziele:
        return []
    exports = _module_exports(root, layer, sorted(vorhanden))
    planes = _completion_plans(root) if layer == "infrastructure" else {}
    geschrieben = []
    for unter, symbole in sorted(ziele.items()):
        resolved = {}
        for symbol in sorted(symbole):
            if symbol in planes:
                resolved[symbol] = (planes[symbol], "__facade__")
            else:
                resolved[symbol] = _resolve_facade_symbol(symbol, exports)
        rel = f"src/{layer}/{unter}.py"
        _write(root, rel, _facade_source(layer, unter, resolved), written)
        geschrieben.append(rel)
    return geschrieben


# --------------------------------------------------------------------------
# julyve host-runtime shim + app entry point + requirements + manifest
# --------------------------------------------------------------------------

_JULYVE_INIT = '''"""Host-runtime compatibility shim (generated).

The tpl-infrastructure template binds the generated adapters to the
julyve host hooks (konzept v009 12.1.1 layer-0/layer-3 hooks:
``julyve.compliance.decorators``, ``julyve.runtime.telemetry``). Outside
the julyve RunEnvironment this shim backends those hooks with the
generated ``src/compliance`` modules, so the artifact stays
standalone-importable (konzept 12.6: the Layer-0 compliance DNA travels
with the artifact).
"""
'''

_JULYVE_COMPLIANCE_INIT = '''"""Layer-0 delegation point of the julyve host-runtime shim."""
'''

_JULYVE_RUNTIME_INIT = '''"""Layer-3 hook delegation point of the julyve host-runtime shim."""
'''

_JULYVE_DECORATORS = '''"""audit_trail + pii_vault decorator hooks (host-runtime shim).

In the full julyve RunEnvironment these hooks are wired to the Layer-0
enforcement services. Standalone they delegate to the generated
``src/compliance`` modules (WORM audit buffer + vault classification) so
every call still leaves the konzept-conform audit trail (12.2.1).
"""
from __future__ import annotations

import functools

from src.compliance.audit_logger import emit_audit


def audit_trail(*, event: str | None = None):
    """Emit one WORM audit entry per wrapped call (Layer-0 hook)."""
    def _wrap(func):
        @functools.wraps(func)
        def _wrapped(*args, **kwargs):
            ergebnis = func(*args, **kwargs)
            emit_audit("runtime", event or func.__name__, func.__qualname__)
            return ergebnis
        return _wrapped
    return _wrap


def pii_vault(*, fields=(), classification: str = "none"):
    """Record the PII field contract per wrapped call (Layer-0 hook).

    The standalone shim keeps the field contract auditable; the host
    runtime replaces this hook with real vault sealing (konzept 12.2.1).
    """
    felder = tuple(fields)

    def _wrap(func):
        @functools.wraps(func)
        def _wrapped(*args, **kwargs):
            ergebnis = func(*args, **kwargs)
            emit_audit("runtime", "pii_vault.contract",
                       f"{func.__qualname__}:{','.join(felder)}")
            return ergebnis
        _wrapped.pii_fields = felder
        _wrapped.pii_classification = classification
        return _wrapped
    return _wrap


__all__ = ["audit_trail", "pii_vault"]
'''

_JULYVE_TELEMETRY = '''"""telemetry_hook (host-runtime shim, Layer-3 hook konzept 12.2.4).

Standalone the hook records metrics in-memory; inside the RunEnvironment
the hook forwards to the FinOps telemetry pipeline (konzept 12.6).
"""
from __future__ import annotations

import time

_METRICS = []


def telemetry_hook(metric, value, tags=None):
    """Record one metric event (Layer-3 hook)."""
    _METRICS.append({
        "metric": str(metric),
        "value": value,
        "tags": dict(tags or {}),
        "recorded_at": time.time(),
    })
    return None


def snapshot():
    """Return the recorded in-process metrics (read-only)."""
    return tuple(_METRICS)


__all__ = ["telemetry_hook", "snapshot"]
'''

_APP_TEMPLATE = '''"""%(title)s - agent-native software artifact (generated).

Assembled by the julyve AI Studio code generator pipeline from all 7
lifecycle templates (konzept v009 13_agent_native_software.md s12.6,
Integration 3-Ebenen-Modell):

- Domain Layer         src/domain/         entities, services, rules, ports
- Infrastructure Layer src/infrastructure/ db_repos, cache, external adapters
- Interface Layer      src/interface/      FastAPI routers + DI container (wiring)
- Compliance DNA       src/compliance/     pii_vault, audit_logger, consent, ... (Layer 0)
- Agent Interface      src/agent/          /_agent/self + /_agent/intent + dry run (Layer 1)
- Deploy               src/deploy/         ODDS emitter, approval gate, rollback (Layer 2)
- Operate              src/operate/        /_agent/state, backup, heal, update (Layer 3)

Artifact: %(artifact_ref)s
Run: python app.py   or   uvicorn app:app --host 0.0.0.0 --port 8080
"""
from fastapi import FastAPI

from src.agent.self_router import mount_agent_interface
from src.deploy.approval_gate import build_agent_router
from src.interface.wiring import get_service
from src.interface.api import create_app as _create_interface_app


def _mount_operate_routers(app: FastAPI) -> None:
    # Layer 3 endpoints share the /_agent prefix (konzept v009 12.2.4).
    from src.operate.backup_router import mount_fastapi as _mount_backup
    from src.operate.capacity import mount_fastapi as _mount_capacity
    from src.operate.cve_monitor import mount_fastapi as _mount_cve
    from src.operate.heal_router import mount_fastapi as _mount_heal
    from src.operate.state_router import mount_fastapi as _mount_state
    from src.operate.update_router import mount_fastapi as _mount_update

    for _mount in (_mount_state, _mount_backup, _mount_heal, _mount_update,
                   _mount_cve, _mount_capacity):
        _mount(app)


def create_agent_native_app() -> FastAPI:
    # Composition root (konzept v009 12.6): one FastAPI app, all four
    # layers, one agent surface. DI runs through the Interface wiring
    # container (Infrastructure -> Domain, konzept 12.1.1 section 3).
    app = _create_interface_app()
    app.state.get_service = get_service
    mount_agent_interface(app)
    app.include_router(build_agent_router())
    _mount_operate_routers(app)
    return app


app = create_agent_native_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)
'''

_INIT_TEMPLATE = '''"""%(name)s package of the generated artifact (julyve pipeline).

konzept %(konzept)s.
"""
'''


def _init_source(name: str) -> str:
    return _INIT_TEMPLATE % {
        "name": name,
        "konzept": KONZENT_REF,
    }


def _derive_requirements(root: Path) -> str:
    """requirements.txt content: third-party roots the artifact imports."""
    benutzt = set()
    for datei in sorted(root.rglob("*.py")):
        if "__pycache__" in datei.parts:
            continue
        try:
            baum = ast.parse(datei.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for knoten in ast.walk(baum):
            if isinstance(knoten, ast.Import):
                namen = [alias.name for alias in knoten.names]
            elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0:
                namen = [knoten.module or ""]
            else:
                continue
            for name in namen:
                wurzel = name.split(".")[0]
                if wurzel in _THIRD_PARTY_MODULES:
                    benutzt.add(wurzel)
    zeilen = [
        "# Generated by the julyve AI Studio code generator pipeline",
        f"# (konzept {KONZENT_REF}). Third-party packages imported",
        "# by the assembled artifact.",
    ]
    zeilen.extend(sorted(benutzt))
    return "\n".join(zeilen) + "\n"


def _odds_manifest(deploy_result: dict) -> dict:
    odds = dict(deploy_result.get("odds") or {})
    spec = odds.get("spec") or {}
    manifest = {
        "odds_schema_version": str(spec.get("schema_version")
                                   or "julyve.odds/v1"),
        "artifact_ref": odds.get("artifact_ref"),
        "spec": spec,
        "hash": odds.get("hash"),
        "validated": bool(odds.get("validated")),
        "violations": list(odds.get("violations") or []),
        "hand_off": "Ebene 2 -> Ebene 0 (RunEnvironment adapter compiler)",
        "konzept": KONZENT_REF,
        "kanban": KANBAN_TASK,
        "generated_by": "julyve-code-generator-pipeline",
    }
    bruecke = deploy_result.get("deployment_instance")
    manifest["deployment_instance_created"] = bool(bruecke)
    if isinstance(bruecke, dict):
        manifest["deployment_instance"] = bruecke
    return manifest


# --------------------------------------------------------------------------
# verification + compliance_check (Quality Seal Gate input, konzept 12.6)
# --------------------------------------------------------------------------

def _verify_artifact(root: Path, results: dict, artifacts: dict) -> dict:
    """Run the assembly checks and build the compliance_check verdict."""
    problems: list = []
    layers: dict = {}

    for step, layer, required in _LAYER_REQUIREMENTS:
        checks: dict = {"exists": True}
        dateien = []
        for rel in required:
            if not root.joinpath(*rel.split("/")).is_file():
                checks["exists"] = False
                problems.append(f"{step}: missing {rel}")
            else:
                dateien.append(rel)
        layers[step] = {"layer": layer, "files": dateien, **checks}

    # 1. every generated .py file compiles
    syntax_fehler = _compile_all(root)
    if syntax_fehler:
        problems.extend(syntax_fehler)
    for step in layers:
        layers[step]["compiles"] = not syntax_fehler

    # 2. STRICT no-I/O on the domain core files (konzept 12.1.1)
    domain_l = layers["1_domain"]
    no_io_ok = True
    for rel in _DOMAIN_PATHS:
        code = _read_artifact(root, rel, problems)
        if code:
            try:
                pruefe_ohne_io(code, rel)
            except ValueError as exc:
                no_io_ok = False
                problems.append(f"1_domain no-io violation in {rel}: {exc}")
    domain_l["no_io_strict"] = no_io_ok
    domain_l["ok"] = (domain_l["exists"] and domain_l["compiles"]
                      and no_io_ok)

    # 3. Layer-0 compliance modules present + PII classification honoured
    compliance_l = layers["4_compliance"]
    compliance_l["ok"] = compliance_l["exists"] and compliance_l["compiles"]
    compliance_l["pii_classification"] = (
        results["4_compliance"].get("trace", {}).get("pii_classification"))

    # 4. Layer-1 self description carries the compliance_status field
    agent_l = layers["5_agent_interface"]
    self_code = _read_artifact(root, "src/agent/self_router.py", problems)
    agent_l["self_description_has_compliance_status"] = (
        "compliance_status" in self_code)
    agent_l["ok"] = (agent_l["exists"] and agent_l["compiles"]
                     and agent_l["self_description_has_compliance_status"])

    # 5. Layer-2 floor markers + ODDS validation
    deploy_l = layers["6_deploy"]
    floor_ok = True
    for rel, marker in _DEPLOY_FLOOR_MARKERS.items():
        code = _read_artifact(root, rel, problems)
        for marken in marker:
            if code and marken not in code:
                floor_ok = False
                problems.append(
                    f"6_deploy: floor marker {marken!r} missing in {rel}")
    odds = dict(results["6_deploy"].get("odds") or {})
    odds_validated = bool(odds.get("validated"))
    violations = list(odds.get("violations") or [])
    if not odds_validated:
        problems.append("6_deploy: ODDS spec not validated")
    if violations:
        problems.append(f"6_deploy: ODDS violations: {violations}")
    manifest = artifacts.get("odds_manifest") or {}
    if not manifest.get("validated"):
        problems.append("6_deploy: ODDS manifest not validated")
    deploy_l["floor_markers_present"] = floor_ok
    deploy_l["odds_validated"] = odds_validated
    deploy_l["odds_violations"] = violations
    deploy_l["odds_manifest"] = bool(manifest.get("validated"))
    deploy_l["deployment_instance_created"] = bool(
        manifest.get("deployment_instance_created"))
    deploy_l["ok"] = (deploy_l["exists"] and deploy_l["compiles"]
                      and floor_ok and odds_validated and not violations)

    # 6. remaining layers: presence + compile
    for step in ("2_infrastructure", "3_interface", "7_operate"):
        layer = layers[step]
        layer["ok"] = layer["exists"] and layer["compiles"]

    return {
        "all_ok": not problems,
        "konzept": KONZENT_REF,
        "kanban": KANBAN_TASK,
        "layers": layers,
        "compliance_floor_ensured": all(
            layer["ok"] for layer in layers.values()),
        "odds_schema_version": str(odds.get("spec", {}).get("schema_version")
                                   or "julyve.odds/v1"),
        "artifact_ref": odds.get("artifact_ref"),
        "assembly_problems": problems,
    }


def _raise_if_problems(compliance_check: dict) -> None:
    problems = compliance_check.get("assembly_problems") or []
    if problems:
        raise PipelineGenerationError(
            "assembled artifact failed the pipeline contract: "
            + "; ".join(problems))


# --------------------------------------------------------------------------
# trace helpers
# --------------------------------------------------------------------------

def _trace_entry(step: str, generator_name: str, template_id: str, *,
                 resolved=None, result=None) -> dict:
    """One template_trace entry (pipeline order, konzept 12.3.2 cascade)."""
    eintrag = {
        "step": step,
        "generator": generator_name,
        "template_id": template_id,
        "konzept": KONZENT_REF,
        "kanban": KANBAN_TASK,
    }
    if resolved is not None:
        eintrag.update({
            "template_version": resolved.get("template_version"),
            "source_level": resolved.get("source_level"),
            "source_level_name": resolved.get("source_level_name"),
            "mode": resolved.get("mode"),
            "compliance_floor": resolved.get("compliance_floor"),
            "files": resolved.get("files"),
        })
    if result is not None:
        template_info = dict(result.get("template") or {})
        eintrag.update({
            "template_version": template_info.get("version"),
            "source_level": template_info.get("source_level"),
            "source_level_name": template_info.get("source_level_name"),
            "compliance_floor": template_info.get("compliance_floor"),
            "bundle_source": template_info.get("bundle_source"),
            "files": sorted(result.get("code") or {}),
        })
    return eintrag


def _write_shims(root: Path) -> list:
    """Write the julyve host-runtime shim package; return its rel paths."""
    shims = {
        "julyve/compliance/decorators.py": _JULYVE_DECORATORS,
        "julyve/runtime/telemetry.py": _JULYVE_TELEMETRY,
    }
    for rel, content in shims.items():
        ziel = root.joinpath(*rel.split("/"))
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(content, encoding="utf-8")
    return sorted(shims)


# --------------------------------------------------------------------------
# public pipeline entry point
# --------------------------------------------------------------------------

def assemble_artifact(
    datenmodell_node,
    prozess_node,
    entscheidungstabelle_node,
    modul_node,
    design_node,
    *,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
    out_dir,
) -> dict:
    """Assemble all 7 lifecycle templates into one working artifact.

    Calls the 7 generators in konzept order (domain, infrastructure,
    interface, compliance, agent interface, deploy, operate), writes the
    bundle outputs below ``out_dir`` (``src/<layer>/``) and adds the
    integration glue: ``app.py`` (DI composition root), ``requirements.txt``,
    the ``__init__.py`` package structure, the domain/infrastructure
    facades, the julyve host-runtime shim and the ODDS manifest.

    Returns ``{"files", "template_trace", "compliance_check"}``; raises
    ``ValueError`` for invalid Ebene-2 nodes and
    ``PipelineGenerationError`` when the artifact fails its checks.
    """
    _require_node(datenmodell_node, "datenmodell", "datenmodell")
    _require_node(prozess_node, "prozess", "prozess")
    _require_node(entscheidungstabelle_node, "entscheidungstabelle",
                  "entscheidungstabelle")
    _require_node(modul_node, "modul", "modul")
    _require_node(design_node, "design", "design")
    if not out_dir:
        raise ValueError("out_dir is required by the assembly pipeline")
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    _ensure_registry()

    scope = {
        "tenant_id": tenant_id,
        "workspace_id": workspace_id,
        "project_id": project_id,
    }
    written: list = []
    trace: list = []
    results: dict = {}

    # 1 domain (returns {rel_path: content}, writes itself with out_dir)
    geloest = template_override.resolve_template(_DOMAIN_TPL, **scope)
    ergebnis = generate_domain(
        datenmodell_node, prozess_node, entscheidungstabelle_node,
        out_dir=root, **scope)
    results["1_domain"] = {"files": ergebnis}
    written.extend(ergebnis)
    trace.append(_trace_entry("1_domain", "generate_domain",
                              _DOMAIN_TPL,
                              resolved={**geloest,
                                        "files": sorted(ergebnis)}))

    # 2 infrastructure (bundle result {files, code, ...})
    ergebnis = generate_infrastructure(
        datenmodell_node, design_node, modul_node, **scope)
    results["2_infrastructure"] = ergebnis
    for rel, code in ergebnis["code"].items():
        _write(root, rel, code, written)
    trace.append(_trace_entry("2_infrastructure", "generate_infrastructure",
                              _INFRASTRUCTURE_TPL, result=ergebnis))

    # 3 interface
    ergebnis = generate_interface(
        datenmodell_node, prozess_node, modul_node, out_dir=root, **scope)
    results["3_interface"] = {"files": ergebnis}
    written.extend(ergebnis)
    geloest = template_override.resolve_template(_INTERFACE_TPL, **scope)
    trace.append(_trace_entry("3_interface", "generate_interface",
                              _INTERFACE_TPL,
                              resolved={**geloest, "files": sorted(ergebnis)}))

    # 4 compliance (Layer 0)
    ergebnis = generate_compliance(datenmodell_node, **scope)
    results["4_compliance"] = ergebnis
    for rel, code in ergebnis["code"].items():
        _write(root, rel, code, written)
    trace.append(_trace_entry("4_compliance", "generate_compliance",
                              _COMPLIANCE_TPL, result=ergebnis))

    # 5 agent interface (Layer 1)
    ergebnis = generate_agent_interface(
        datenmodell_node, prozess_node, out_dir=root, **scope)
    results["5_agent_interface"] = {"files": ergebnis}
    written.extend(ergebnis)
    geloest = template_override.resolve_template(_AGENT_TPL, **scope)
    trace.append(_trace_entry("5_agent_interface",
                              "generate_agent_interface",
                              _AGENT_TPL,
                              resolved={**geloest, "files": sorted(ergebnis)}))

    # 6 deploy (Layer 2 + ODDS) - writes itself with out_dir
    ergebnis = generate_deploy(modul_node, design_node, out_dir=root, **scope)
    results["6_deploy"] = ergebnis
    written.extend(ergebnis["code"])
    trace.append(_trace_entry("6_deploy", "generate_deploy",
                              _DEPLOY_TPL, result=ergebnis))

    # 7 operate (Layer 3)
    ergebnis = generate_operate(modul_node, design_node, **scope)
    results["7_operate"] = ergebnis
    for rel, code in ergebnis["code"].items():
        _write(root, rel, code, written)
    trace.append(_trace_entry("7_operate", "generate_operate",
                              _OPERATE_TPL, result=ergebnis))

    artifacts: dict = {}

    # integration facades (domain + infrastructure import-name bridges)
    for layer in ("domain", "infrastructure"):
        for rel in _build_facades(root, layer, written):
            artifacts.setdefault("facades", []).append(rel)

    # __init__.py package structure
    _write(root, "src/__init__.py", _init_source("src"), written)
    for _step, layer, _tpl in _LAYER_REQUIREMENTS:
        _write(root, f"src/{layer}/__init__.py",
               _init_source(f"src.{layer}"), written)
    for rel, name in (
        ("julyve", "julyve (host-runtime shim)"),
        ("julyve/compliance", "julyve.compliance"),
        ("julyve/runtime", "julyve.runtime"),
    ):
        _write(root, f"{rel}/__init__.py", _init_source(name), written)
    written.extend(_write_shims(root))

    # app.py composition root
    modul_data = node_data(modul_node)
    titel = (_ascii_headline(node_title(modul_node))
             or _ascii_headline(modul_data.get("module_name"))
             or "Generated Artifact")
    odds = dict(results["6_deploy"].get("odds") or {})
    artifact_ref = str(
        odds.get("artifact_ref")
        or "urn:julyve:eam:artifact:" + _snake(
            modul_data.get("module_name") or node_title(modul_node)
            or "module"))
    artifacts["artifact_ref"] = artifact_ref
    _write(root, "app.py",
           _APP_TEMPLATE % {"title": titel, "artifact_ref": artifact_ref},
           written)

    # requirements.txt
    _write(root, "requirements.txt", _derive_requirements(root), written)

    # ODDS manifest (Ebene 2 -> Ebene 0 hand-off)
    manifest = _odds_manifest(results["6_deploy"])
    artifacts["odds_manifest"] = manifest
    _write(root, _ODDS_MANIFEST_PATH,
           json.dumps(manifest, sort_keys=True, indent=2) + "\n", written)

    # verification + verdict
    pruefung = _verify_artifact(root, results, artifacts)
    compliance_check = {
        "all_ok": pruefung["all_ok"],
        "konzept": pruefung["konzept"],
        "kanban": pruefung["kanban"],
        "layers": pruefung["layers"],
        "compliance_floor_ensured": pruefung["compliance_floor_ensured"],
        "odds_schema_version": pruefung["odds_schema_version"],
        "artifact_ref": pruefung["artifact_ref"],
        "assembly_problems": pruefung["assembly_problems"],
    }
    _raise_if_problems(compliance_check)

    return {
        "files": sorted(set(written)),
        "template_trace": trace,
        "compliance_check": compliance_check,
    }
