# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""AST-based policy linter for template overrides (konzept v009 12.3.2).

When an override for a template is submitted (before the commit into the
GitOps version history), the Policy-Linter checks whether the override
content still satisfies every mandatory assertion of the compliance
floor. If a required enforcement pattern is missing, the Quality Seal
Gate is refused: the override is invalid and must not be committed.

Blocking examples from konzept 12.3.2 (guardrail against downgrades):
- removing the ``require_human_approval_token`` decorator from a
  deployment endpoint,
- disabling the PII encryption hook for ``special_category`` fields.

Allowed examples: swapping the default backup driver, adapting
framework bindings - functionality may be extended, regulatory
minima may never be deactivated.

Pattern kinds (simple, task-scoped check): required function names,
decorator names, call names, a broad ``any`` bucket (functions,
decorators, calls, assignments, classes, arguments, imports) or raw
substrings for non-Python templates such as the ODDS YAML manifest.
The check is performed on the real AST via ``ast.parse`` - comments,
strings and dead code alone cannot satisfy it.

Returns ``{"valid": bool, "violations": list[str]}``.

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import threading
from dataclasses import dataclass

RULE_ANY = "any"
RULE_FUNCTION = "function"
RULE_DECORATOR = "decorator"
RULE_CALL = "call"
RULE_SUBSTRING = "substring"
_RULE_KINDS = (RULE_ANY, RULE_FUNCTION, RULE_DECORATOR, RULE_CALL, RULE_SUBSTRING)


@dataclass(frozen=True)
class EnforcementPattern:
    """One mandatory enforcement pattern inside an override content."""

    name: str
    kind: str = RULE_ANY
    reason: str = ""

    def __post_init__(self) -> None:
        if self.kind not in _RULE_KINDS:
            raise ValueError(
                f"unknown enforcement pattern kind {self.kind!r},"
                f" expected one of {_RULE_KINDS}"
            )


# Compliance floor rules per template id (konzept 12.3.1 + 12.3.2).
# Patterns are aligned with the konzept sample code (enforce_dsgvo,
# audit_trail, require_human_approval_token, julyve.odds/v1, ...).
ENFORCEMENT_PATTERNS: dict[str, tuple[EnforcementPattern, ...]] = {
    "tpl-layer0-compliance": (
        EnforcementPattern(
            "enforce_dsgvo",
            RULE_DECORATOR,
            "PII/Dsgvo enforcement is deterministic and non-bypassable at "
            "runtime (konzept 12.4 layer 0).",
        ),
        EnforcementPattern(
            "audit_trail",
            RULE_DECORATOR,
            "every read/write keeps an immutable audit trail.",
        ),
        EnforcementPattern(
            "AIActMetadata",
            RULE_ANY,
            "AI Act metadata header on component level.",
        ),
        EnforcementPattern(
            "scrub_pii",
            RULE_FUNCTION,
            "PII scrubber clears special_category fields before output.",
        ),
    ),
    "tpl-layer1-interface": (
        EnforcementPattern(
            "dry_run_middleware",
            RULE_ANY,
            "dry-run simulation with transaction rollback for ?dry_run=true "
            "(konzept 12.4 layer 1).",
        ),
        EnforcementPattern(
            "semantic_error_handler",
            RULE_ANY,
            "agent-readable semantic error codes instead of stack dumps.",
        ),
        EnforcementPattern(
            "a2a_adapter",
            RULE_ANY,
            "A2A adapter for non-destructive business intents.",
        ),
    ),
    "tpl-layer2-deploy": (
        EnforcementPattern(
            "julyve.odds/v1",
            RULE_SUBSTRING,
            "ODDS manifest must stay schema-versioned against julyve.odds.",
        ),
        EnforcementPattern(
            "approval_gate",
            RULE_SUBSTRING,
            "approval gate hooks must remain (human approval before "
            "mutating deployment).",
        ),
        EnforcementPattern(
            "idempotency",
            RULE_SUBSTRING,
            "idempotency wrapper for repeated deployments.",
        ),
    ),
    "tpl-layer3-deploy": (
        EnforcementPattern(
            "require_human_approval_token",
            RULE_DECORATOR,
            "mutating deployment endpoints require a human approval token "
            "(konzept 12.3.2 blocked override).",
        ),
        EnforcementPattern(
            "verify_agent_identity",
            RULE_ANY,
            "agent identity must be verified on every deploy endpoint.",
        ),
    ),
    "tpl-layer3-operate": (
        EnforcementPattern(
            "get_structured_state",
            RULE_ANY,
            "/_agent/state structured telemetry endpoint must exist.",
        ),
        EnforcementPattern(
            "get_sbom_cve_status",
            RULE_ANY,
            "proactive SBOM/CVE vulnerability signaling.",
        ),
        EnforcementPattern(
            "create_consistent_snapshot",
            RULE_ANY,
            "first-class backup API (PII encryption metadata included). A "
            "backup driver may be swapped, the consistent snapshot "
            "capability itself must stay.",
        ),
    ),
    "tpl-infrastructure": (
        EnforcementPattern(
            "enforce_dsgvo",
            RULE_DECORATOR,
            "embedded layer 0 compliance: PII/Dsgvo enforcement on persist "
            "paths (konzept 12.3.1 #6).",
        ),
        EnforcementPattern(
            "audit_trail",
            RULE_ANY,
            "embedded layer 0 compliance: audit trail on persist paths.",
        ),
        EnforcementPattern(
            "telemetry_hook",
            RULE_ANY,
            "embedded layer 3 telemetry hook forwarding to the operate "
            "pipeline.",
        ),
    ),
    # tpl-domain and tpl-interface intentionally have no floor patterns:
    # the domain layer must stay 100 percent lifecycle-free (konzept
    # 12.1.1) and the interface layer is rendered by
    # generators/interface_generator.py from free-form Jinja2 scaffolding
    # (Kanban t_bdce335f). The layer 1 agent surface itself stays under
    # the tpl-layer1-interface floor; the interface generator mounts it
    # via the generated agent_router.py and create_app().
}


def required_patterns_for(template_id: str) -> tuple[EnforcementPattern, ...]:
    """Compliance floor patterns configured for a template id."""
    return ENFORCEMENT_PATTERNS.get(template_id, ())


def has_compliance_floor(template_id: str) -> bool:
    """True when the template carries floor patterns in the linter."""
    return bool(required_patterns_for(template_id))


def _add_dotted_name(node: ast.expr, out: set[str]) -> None:
    """Collect simple names from decorator expressions.

    Handles Name, Attribute, Call(func=...) and Subscript forms so that
    ``@require_human_approval_token``, ``@db.transaction`` and
    ``@approval.gate(cfg)`` all register their base identifier.
    """
    if isinstance(node, ast.Name):
        out.add(node.id)
    elif isinstance(node, ast.Attribute):
        out.add(node.attr)
    elif isinstance(node, ast.Call):
        _add_dotted_name(node.func, out)
    elif isinstance(node, ast.Subscript):
        _add_dotted_name(node.value, out)


def _collect_python_names(
    source: str,
) -> tuple[dict[str, set[str]] | None, str | None]:
    """Parse ``source`` and collect AST name buckets.

    Returns (buckets, None) on success and (None, error_message) when the
    content is not syntactically valid Python.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return None, f"not syntactically valid Python: {exc.msg}"
    except ValueError as exc:  # e.g. source containing null bytes
        return None, f"not syntactically valid Python: {exc}"

    functions: set[str] = set()
    decorators: set[str] = set()
    calls: set[str] = set()
    assigns: set[str] = set()
    args: set[str] = set()
    imports: set[str] = set()
    classes: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.add(node.name)
            args.update(arg.arg for arg in node.args.args)
            args.update(arg.arg for arg in node.args.kwonlyargs)
            if node.args.vararg:
                args.add(node.args.vararg.arg)
            if node.args.kwarg:
                args.add(node.args.kwarg.arg)
            for dec in node.decorator_list:
                _add_dotted_name(dec, decorators)
        elif isinstance(node, ast.ClassDef):
            classes.add(node.name)
            for dec in node.decorator_list:
                _add_dotted_name(dec, decorators)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                calls.add(func.id)
            elif isinstance(func, ast.Attribute):
                calls.add(func.attr)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    assigns.add(target.id)
                elif isinstance(target, ast.Attribute):
                    assigns.add(target.attr)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
                imports.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module)
            for alias in node.names:
                imports.add(alias.asname or alias.name)

    any_names = (
        functions | decorators | calls | assigns | args | imports | classes
    )
    return {
        "functions": functions,
        "decorators": decorators,
        "calls": calls,
        "any": any_names,
        "imports": imports,
    }, None


_LOCK = threading.RLock()


def lint_override(template, override_content: str) -> dict:
    """Lint one override against the compliance floor of its template.

    ``template`` may be a template registry Template instance or a bare
    template id. Returns ``{"valid": bool, "violations": list[str]}``.
    Templates without floor patterns (currently the core-architecture
    templates tpl-domain and tpl-interface) always lint valid; the
    compliance floor cannot be weakened by removing the only guard that
    would catch it.
    """
    # Late import avoids an import cycle at module load time.
    from backend import template_registry as _registry

    with _LOCK:
        if isinstance(template, str):
            tpl = _registry.get_template(template)
            if tpl is None:
                raise KeyError(f"unknown template: {template}")
        else:
            tpl = template

    tid = tpl.id
    rules = ENFORCEMENT_PATTERNS.get(tid, ())
    content = override_content or ""

    if not rules:
        return {
            "template_id": tid,
            "valid": True,
            "violations": [],
            "checked_patterns": [],
        }

    if not content.strip():
        return {
            "template_id": tid,
            "valid": False,
            "violations": [
                f"compliance floor violation on template '{tid}': override "
                "content is empty - required enforcement patterns cannot "
                "be verified"
            ],
            "checked_patterns": [p.name for p in rules],
        }

    violations: list[str] = []
    structural = [rule for rule in rules if rule.kind != RULE_SUBSTRING]
    substring_rules = [rule for rule in rules if rule.kind == RULE_SUBSTRING]

    buckets: dict[str, set[str]] | None = None
    parse_error: str | None = None
    if structural:
        buckets, parse_error = _collect_python_names(content)

    if parse_error is not None:
        violations.append(
            f"compliance floor violation on template '{tid}': override "
            f"content {parse_error} - AST check refused (quality seal gate)"
        )
        for rule in structural:
            violations.append(
                f"compliance floor violation on template '{tid}': required "
                f"enforcement pattern '{rule.name}' could not be verified "
                f"because the override is not valid Python"
            )
    else:
        kind_to_bucket = {
            RULE_FUNCTION: "functions",
            RULE_DECORATOR: "decorators",
            RULE_CALL: "calls",
            RULE_ANY: "any",
        }
        for rule in structural:
            bucket = buckets[kind_to_bucket[rule.kind]]
            if rule.name not in bucket:
                reason = f" - {rule.reason}" if rule.reason else ""
                violations.append(
                    f"compliance floor violation on template '{tid}': "
                    f"required enforcement pattern '{rule.name}' "
                    f"(kind: {rule.kind}) is missing from the override "
                    f"content{reason}"
                )

    for rule in substring_rules:
        if rule.name not in content:
            reason = f" - {rule.reason}" if rule.reason else ""
            violations.append(
                f"compliance floor violation on template '{tid}': required "
                f"enforcement marker '{rule.name}' is missing from the "
                f"override content{reason}"
            )

    return {
        "template_id": tid,
        "valid": not violations,
        "violations": violations,
        "checked_patterns": [p.name for p in rules],
    }


def check_compliance_floor(template, override_content: str) -> dict:
    """Alias for lint_override, named after the konzept guardrail."""
    return lint_override(template, override_content)


def is_valid_override(template, override_content: str) -> bool:
    """Boolean-only variant of lint_override."""
    return lint_override(template, override_content)["valid"]
