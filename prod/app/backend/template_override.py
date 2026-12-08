# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Cascading 4-level template override mechanism (konzept v009 12.3.2).

Hierarchy (highest resolution wins):

    Stufe 0: Julyve Core System Defaults   - immutable baseline (template_registry)
    Stufe 1: Tenant-Level Templates        - e.g. AHD-wide security rules
    Stufe 2: Workspace-Level Templates     - domain specifics, e.g. SaaS
    Stufe 3: Project/Artifact-Level        - local customization

Overrides may extend (base content kept, override appended) or replace
the resolved content of the level above. The compliance floor is NOT
overridable: every override of a compliance_floor template is checked by
policy_linter.lint_override() before it is committed. A rejected
override raises ComplianceFloorViolation and never enters the registry -
the Quality Seal Gate of konzept 12.3.2.

Templates are a start point (changeable per override), the invariant
floor is non-negotiable.

ASCII-only module per project convention.
"""
from __future__ import annotations

import datetime
import threading
from dataclasses import asdict, dataclass

from . import policy_linter
from . import template_registry

LEVEL_CORE_DEFAULT = 0
LEVEL_TENANT = 1
LEVEL_WORKSPACE = 2
LEVEL_PROJECT = 3

LEVEL_NAMES = {
    LEVEL_CORE_DEFAULT: "core-default",
    LEVEL_TENANT: "tenant",
    LEVEL_WORKSPACE: "workspace",
    LEVEL_PROJECT: "project",
}

MODE_REPLACE = "replace"
MODE_EXTEND = "extend"
VALID_MODES = (MODE_REPLACE, MODE_EXTEND)


class ComplianceFloorViolation(ValueError):
    """Raised when an override would disable the compliance floor."""

    def __init__(self, message: str, violations: list[str]) -> None:
        super().__init__(message)
        self.violations = list(violations)


@dataclass(frozen=True)
class OverrideRecord:
    """One committed override artifact (analog to a GitOps commit)."""

    template_id: str
    level: int
    content: str
    mode: str
    tenant_id: str | None = None
    workspace_id: str | None = None
    project_id: str | None = None
    registered_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


_OVERRIDES: list[OverrideRecord] = []
_LOCK = threading.RLock()


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds"
    )


def _extend_merge(base_content: str, override_content: str, level: int) -> str:
    """Append the override to the base content (extend mode).

    The banner is a plain '#' comment and is therefore valid in both
    Python and YAML template content. Because the full base content is
    preserved, extend overrides can never silently drop floor patterns
    (checked by the linter anyway before commit).
    """
    banner = (
        f"\n\n# ==== Level {level} ({LEVEL_NAMES[level]}) override "
        f"appended below - compliance floor preserved ====\n\n"
    )
    return base_content.rstrip() + banner + override_content.strip("\n")


def _effective_content(base_content: str, override_content: str, level: int,
                       mode: str) -> str:
    if mode == MODE_EXTEND:
        return _extend_merge(base_content, override_content, level)
    return override_content


def _determine_level(tenant_id: str | None, workspace_id: str | None,
                     project_id: str | None) -> int:
    if project_id is not None:
        return LEVEL_PROJECT
    if workspace_id is not None:
        return LEVEL_WORKSPACE
    if tenant_id is not None:
        return LEVEL_TENANT
    raise ValueError(
        "override must be bound to tenant-, workspace- or project-level - "
        "level 0 core defaults are immutable and cannot be overridden"
    )


def register_override(
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
    template_id: str = "",
    override_content: str = "",
    mode: str = MODE_REPLACE,
) -> OverrideRecord:
    """Register one override at the highest scope level that is given.

    The scope determines the level: project_id -> level 3, else
    workspace_id -> level 2, else tenant_id -> level 1. Level 0 belongs
    to the immutable core defaults and is handled by resolution only.

    For compliance_floor templates the Policy-Linter runs against the
    content that will be resolved (the override itself in replace mode,
    base+override merged in extend mode). Invalid content raises
    ComplianceFloorViolation and nothing is committed.
    """
    if not isinstance(template_id, str) or not template_id.strip():
        raise ValueError("template_id is required")
    if not isinstance(override_content, str) or not override_content.strip():
        raise ValueError("override_content must be a non-empty string")
    if mode not in VALID_MODES:
        raise ValueError(
            f"mode must be one of {VALID_MODES}, got {mode!r}"
        )

    template = template_registry.get_template(template_id)
    if template is None:
        raise KeyError(f"unknown template: {template_id}")

    level = _determine_level(tenant_id, workspace_id, project_id)

    if template.compliance_floor:
        effective = _effective_content(
            template.content, override_content, level, mode
        )
        lint_result = policy_linter.lint_override(template, effective)
        if not lint_result["valid"]:
            raise ComplianceFloorViolation(
                f"compliance floor cannot be disabled: override for "
                f"template '{template_id}' rejected by the policy linter "
                f"with {len(lint_result['violations'])} violation(s) "
                f"(quality seal gate)",
                lint_result["violations"],
            )

    record = OverrideRecord(
        template_id=template_id,
        level=level,
        content=override_content,
        mode=mode,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        project_id=project_id,
        registered_at=_utc_now_iso(),
    )
    with _LOCK:
        # Later registrations for the same scope+template supersede
        # earlier ones as the latest state ("last commit wins").
        _OVERRIDES.append(record)
    return record


def _matches_scope(record: OverrideRecord, tenant_id: str | None,
                   workspace_id: str | None, project_id: str | None) -> bool:
    """Exact-scope match: the record's scope must equal the resolution scope."""
    if record.tenant_id != tenant_id:
        return False
    if record.level >= LEVEL_WORKSPACE and record.workspace_id != workspace_id:
        return False
    if record.level >= LEVEL_PROJECT and record.project_id != project_id:
        return False
    return True


def latest_override(template_id: str, tenant_id: str | None = None,
                    workspace_id: str | None = None,
                    project_id: str | None = None) -> OverrideRecord | None:
    """Latest committed override matching the scope, at any level > 0."""
    with _LOCK:
        matches = [
            record
            for record in _OVERRIDES
            if record.template_id == template_id
            and _matches_scope(record, tenant_id, workspace_id, project_id)
        ]
    return matches[-1] if matches else None


def resolve_template(
    template_id: str,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
) -> dict:
    """Resolve a template through the 4-level cascade (konzept 12.3.2).

    Returns the highest (most specific) override content available for
    the given scope, falling back to the level 0 core default:
    ``{"template_id", "content", "source_level" (0-3),
    "source_level_name", "mode", "template_version", "compliance_floor"}``.
    """
    template = template_registry.get_template(template_id)
    if template is None:
        raise KeyError(f"unknown template: {template_id}")

    record = latest_override(template_id, tenant_id, workspace_id, project_id)
    if record is not None:
        content = _effective_content(
            template.content, record.content, record.level, record.mode
        )
        return {
            "template_id": template_id,
            "content": content,
            "source_level": record.level,
            "source_level_name": LEVEL_NAMES[record.level],
            "mode": record.mode,
            "template_version": template.version,
            "compliance_floor": template.compliance_floor,
        }

    return {
        "template_id": template_id,
        "content": template.content,
        "source_level": LEVEL_CORE_DEFAULT,
        "source_level_name": LEVEL_NAMES[LEVEL_CORE_DEFAULT],
        "mode": "default",
        "template_version": template.version,
        "compliance_floor": template.compliance_floor,
    }


def list_overrides(template_id: str | None = None,
                   level: int | None = None) -> list[dict]:
    """All committed overrides, oldest first (GitOps commit history)."""
    with _LOCK:
        records = list(_OVERRIDES)
    if template_id is not None:
        records = [r for r in records if r.template_id == template_id]
    if level is not None:
        records = [r for r in records if r.level == level]
    return [r.to_dict() for r in records]


def override_count() -> int:
    """Number of committed overrides (assertion helper for tests)."""
    with _LOCK:
        return len(_OVERRIDES)


def clear_overrides() -> None:
    """Drop all committed overrides (test isolation only)."""
    with _LOCK:
        _OVERRIDES.clear()


def reset_overrides_and_registry() -> None:
    """Full module-level reset (tests)."""
    clear_overrides()
    template_registry.reset_registry()
