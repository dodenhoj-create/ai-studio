# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Compliance generator: tpl-layer0-compliance -> src/compliance/* (v009).

konzept v009 12.2.1 (Layer 0 - Compliance DNA, Entwurfszeit) + 12.3.1 #1
(tpl-layer0-compliance template), Kanban task t_b9373d31.

``generate_compliance(datenmodell_node)`` renders the resolved
``tpl-layer0-compliance`` bundle into six stdlib-only enforcement modules:

- ``src/compliance/pii_vault.py``        - AES-256-GCM field vault + HMAC-SHA256
                                           blind index (ZWEI DB-Spalten pro
                                           pii=True Feld: _encrypted + _bidx)
- ``src/compliance/key_manager.py``     - per-user DEK manager (envelope
                                           encryption, crypto-shredding,
                                           DSGVO Art. 17)
- ``src/compliance/schema_migration.sql`` - DDL: _encrypted + _bidx Spalten
                                           + user_keys Tabelle
- ``src/compliance/audit_logger.py``     - structured WORM audit trail
- ``src/compliance/consent_enforcer.py`` - pre-query consent hook
- ``src/compliance/retention_worker.py`` - cron-based deletion worker
- ``src/compliance/ai_act_metadata.py``  - EU AI Act metadata (risk class,
                                           FRIA status)
- ``src/compliance/iso_labels.py``       - SOC2 / ISO 27001 trust labels

Enforcement derives from the node-level ``pii_classification`` of the
datenmodell (Task t_e90ffc76; values none | personal | special_category,
aligned with routers/eam.py PII_KLASSEN):

- none:            vault optional, consent off, retention inactive,
                   MINIMAL_RISK, FRIA NOT_REQUIRED
- personal:        vault required (AES-256-GCM), consent off, retention
                   active (cron deletion), LIMITED_RISK, FRIA NOT_REQUIRED
- special_category: vault required, consent enforced (pre-query hook),
                   retention as crypto-shredding, HIGH_RISK, FRIA APPROVED

The field inventory inside each entity follows the konzept 12.2.1 rule:
explicit "pii" flags on attribute dicts win (False -> none, True -> the
entity or node grade, at least personal); otherwise special-category
markers (iban, health, ...) classify special_category and normal PII
markers (email, name, ...) classify personal. Unclassified fields stay
'none' even on a classified datenmodell (konzept sample: record_id stays
NONE in a special-category model).

Template resolution is override-aware (konzept 12.3.2): the
``JINJA2_TEMPLATES`` constants are extracted (AST literal extraction, no
exec) from the template_override-resolved content; an override without
the bundle falls back to the level 0 core default bundle (floor
survives). Rendering uses real Jinja2 when importable; otherwise the
documented Jinja-subset fallback engine of the infrastructure generator
renders the same constructs. No jinja2 import is required for the
bundled templates.

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import json

try:  # package import (pytest from repo root, runtime)
    from .. import template_override, template_registry
    from .infrastructure_generator import (
        _extract_jinja2_templates,
        _is_pii_attribute,
        _is_special_attribute,
        _render_template,
        node_data,
        node_id,
        node_title,
        slugify,
    )
except ImportError:  # pragma: no cover - flat execution inside backend/
    import template_override  # type: ignore
    import template_registry  # type: ignore
    from generators.infrastructure_generator import (  # type: ignore
        _extract_jinja2_templates,
        _is_pii_attribute,
        _is_special_attribute,
        _render_template,
        node_data,
        node_id,
        node_title,
        slugify,
    )

TEMPLATE_ID = "tpl-layer0-compliance"
GENERATED_PATHS = (
    "src/compliance/pii_vault.py",
    "src/compliance/key_manager.py",
    "src/compliance/schema_migration.sql",
    "src/compliance/audit_logger.py",
    "src/compliance/consent_enforcer.py",
    "src/compliance/retention_worker.py",
    "src/compliance/ai_act_metadata.py",
    "src/compliance/iso_labels.py",
)
BUNDLE_KEY = "JINJA2_TEMPLATES"
CIPHER = "AES-256-GCM"

#: Node-level classification values, aligned with routers/eam.py.
PII_KLASSEN = ("none", "personal", "special_category")
_CLASS_RANK = {"none": 0, "personal": 1, "special_category": 2}
_RANK_NAME = {rank: name for name, rank in _CLASS_RANK.items()}

#: konzept 12.2.1: the module compiles its own risk classification.
RISK_CLASS_BY_CLASSIFICATION = {
    "none": "MINIMAL_RISK",
    "personal": "LIMITED_RISK",
    "special_category": "HIGH_RISK",
}
VALID_RISK_CLASSES = ("PROHIBITED", "MINIMAL_RISK", "LIMITED_RISK",
                      "HIGH_RISK")
#: FRIA (fundamental rights impact assessment): mandatory for high-risk
#: systems (EU AI Act Art. 27) - generated as APPROVED for
#: special_category models, NOT_REQUIRED otherwise.
FRIA_STATUS_SPECIAL = "APPROVED"
FRIA_STATUS_DEFAULT = "NOT_REQUIRED"
CONFORMITY_SPECIAL = "INTERNAL_CONTROL_ANNEX_VI"
CONFORMITY_DEFAULT = "NOT_REQUIRED"
DEFAULT_RETENTION_DAYS = 365
DEFAULT_RETENTION_CRON = "0 3 * * *"
DEFAULT_CONSENT_SCOPE = "pii_processing"
DEFAULT_LAST_ACTIVITY_FIELD = "last_activity"
DELETION_STRATEGY_SHREDDING = "crypto_shredding"
DELETION_STRATEGY_NONE = "none"
#: Phase 2A (Saeule 1): blind index + envelope-encryption key management.
BLIND_INDEX_ALGORITHM = "HMAC-SHA256"
DEK_USER_KEYS_TABLE = "user_keys"
DEK_MASTER_KEY_PATH = "data/kms/master.key"   # filesystem KMS, nicht im Env
DEK_ROTATION_DAYS = 90
#: konzept 12.2.1 sample: SOC2 trust service criteria + ISO 27001 controls.
SOC2_BY_CLASSIFICATION = {
    "none": ("CC6.1",),
    "personal": ("CC6.1", "CC6.7"),
    "special_category": ("CC6.1", "CC6.7", "CC7.2", "P4.2"),
}
ISO27001_BY_CLASSIFICATION = {
    "none": ("A.8.24",),
    "personal": ("A.8.24", "A.5.34"),
    "special_category": ("A.8.24", "A.8.15", "A.5.34"),
}


class ComplianceGenerationError(ValueError):
    """Generated compliance pack would be invalid - fail loud."""


# --------------------------------------------------------------------------
# Bundle resolution (override cascade, konzept 12.3.2)
# --------------------------------------------------------------------------

def _resolve_bundle(template_id: str | None = None,
                    tenant_id=None, workspace_id=None,
                    project_id=None) -> dict:
    """Resolve the tpl-layer0-compliance bundle through the cascade.

    Returns {resolved, templates, bundle_source}. When the resolved
    (possibly overridden) content carries no extractable bundle, the
    level 0 core default bundle is used (overrides must not break
    generation - the floor survives, konzept 12.3.2).
    """
    template_id = template_id or TEMPLATE_ID
    if template_registry.get_template(template_id) is None:
        template_registry.register_default_templates()
        if template_registry.get_template(template_id) is None:
            raise KeyError(f"unknown template: {template_id}")
    resolved = template_override.resolve_template(
        template_id, tenant_id=tenant_id, workspace_id=workspace_id,
        project_id=project_id,
    )
    core_default = template_registry.get_template(template_id)
    templates = _extract_jinja2_templates(resolved["content"])
    if set(templates) == set(GENERATED_PATHS):
        bundle_source = ("core_default"
                         if resolved["source_level"]
                         == template_override.LEVEL_CORE_DEFAULT
                         else "override")
    else:
        default_templates = _extract_jinja2_templates(core_default.content)
        missing = set(GENERATED_PATHS) - set(templates)
        if missing.difference(default_templates):
            raise ComplianceGenerationError(
                f"{TEMPLATE_ID} bundle misses file templates: "
                f"{sorted(missing.difference(default_templates))}"
            )
        for path, template in default_templates.items():
            templates.setdefault(path, template)
        bundle_source = "core_default_fallback"
    return {"resolved": resolved, "templates": templates,
            "bundle_source": bundle_source}


# --------------------------------------------------------------------------
# Classification enrichment from the datenmodell node
# --------------------------------------------------------------------------

def read_pii_classification(datenmodell_node) -> str:
    """Node-level pii_classification of the datenmodell (fail loud)."""
    if datenmodell_node is None or not isinstance(datenmodell_node, dict):
        raise ComplianceGenerationError(
            "datenmodell_node is required (dict node from the Ebene 2 "
            "artifact with the pii_classification field)"
        )
    data = node_data(datenmodell_node)
    raw = (datenmodell_node.get("pii_classification")
           or data.get("pii_classification") or "none")
    if raw not in PII_KLASSEN:
        raise ComplianceGenerationError(
            f"pii_classification invalid: {raw!r} - allowed: "
            f"{', '.join(PII_KLASSEN)} (routers/eam.py PII_KLASSEN)"
        )
    return str(raw)


def _field_class(column: str, explicit, entity_class: str,
                 node_class: str) -> str:
    """One attribute classification (konzept 12.2.1 schema-level tagging).

    - explicit "pii" flag on the attribute dict wins: False -> none,
      True -> the entity or node grade (at least 'personal').
    - special-category markers (iban, health, ...) -> special_category.
    - normal PII markers (email, name, ...) -> personal.
    - unclassified fields stay 'none' even on a classified datenmodell
      (konzept 12.2.1 sample: record_id stays NONE in a special-category
      model).
    """
    if explicit is not None:
        if not explicit:
            return "none"
        base = entity_class or node_class or "personal"
        return base if _CLASS_RANK.get(base, 0) >= 1 else "personal"
    if _is_special_attribute(column):
        return "special_category"
    if _is_pii_attribute(column, None):
        return "personal"
    return "none"


def _tuple_repr(columns: list) -> str:
    """Python tuple literal for the vault PROTECTED_FIELDS constant."""
    if not columns:
        return "()"
    items = [f'"{column}"' for column in columns]
    joined = ", ".join(items)
    return f"({joined},)" if len(items) == 1 else f"({joined})"


def _bidx_columns(protected: list) -> dict:
    """Die ZWEI DB-Spalten pro pii-Feld: <f>_encrypted + <f>_bidx (Saeule 1).

    Keying per Spaltenname (Konsistenz mit PROTECTED_FIELDS); bei
    Namenskollision ueber Entities gewinnt die erste Klassifikation.
    """
    spalten: dict[str, list] = {}
    for feld in protected:
        column = feld["column"]
        if column in spalten:
            continue
        spalten[column] = [f"{column}_encrypted", f"{column}_bidx"]
    return spalten


def _entity_summary_class(field_classes: list) -> str:
    """Strongest field classification of one entity (or 'none')."""
    rank = max((_CLASS_RANK.get(cls, 0) for cls in field_classes),
               default=0)
    return _RANK_NAME.get(rank, "none")


def collect_entities(datenmodell_node, node_class: str) -> tuple:
    """Entity render context + protected field inventory (tolerant).

    Unlike the infrastructure generator, a datenmodell without entities
    is not an error here: the node-level classification alone drives the
    module enforcement (konzept 12.2.1); entities only refine the vault
    field inventory.
    """
    data = node_data(datenmodell_node)
    raw_entities = data.get("entitaeten") or data.get("entities") or []
    entities: list[dict] = []
    protected: list[dict] = []
    for raw in raw_entities:
        raw_dict = raw if isinstance(raw, dict) else {"name": str(raw)}
        name_raw = str(raw_dict.get("name") or "").strip()
        if not name_raw:
            continue
        entity_class = raw_dict.get("pii_classification")
        if entity_class not in PII_KLASSEN:
            entity_class = ""
        rows = (raw_dict.get("attribute") or raw_dict.get("attributes")
                or raw_dict.get("columns") or [])
        fields: list[dict] = []
        for attribute in rows:
            if isinstance(attribute, dict):
                column = str(attribute.get("name")
                             or attribute.get("column") or "").strip()
                explicit = attribute.get("pii")
            else:
                column = str(attribute).strip()
                explicit = None
            if not column:
                continue
            field_class = _field_class(column, explicit, entity_class,
                                       node_class)
            fields.append({"column": column, "field_class": field_class})
            if field_class != "none":
                protected.append({
                    "entity": name_raw,
                    "column": column,
                    "field_class": field_class,
                })
        class_per_field = [field["field_class"] for field in fields]
        vault_columns = [field["column"] for field in fields
                         if field["field_class"] != "none"]
        pii_fields = [dict(field) for field in fields
                      if field["field_class"] != "none"]
        entities.append({
            "name": name_raw,
            "table": slugify(name_raw, "entity"),
            "event_prefix": slugify(name_raw, "entity"),
            "summary_class": _entity_summary_class(class_per_field),
            "has_pii": bool(vault_columns),
            "vault_tuple": _tuple_repr(vault_columns),
            "pii_fields": pii_fields,
            "fields": fields,
        })
    return entities, protected


def _first(data: dict, key: str, fallback):
    value = data.get(key)
    return fallback if value is None or value == "" else value


def _build_context(datenmodell_node, classification: str,
                   template_version: str, bundle_source: str) -> dict:
    """Assemble the render context from the Ebene 2 datenmodell."""
    data = node_data(datenmodell_node)
    module_name = str(data.get("module_name") or "").strip() or slugify(
        node_title(datenmodell_node), "generated_compliance")
    module_title = node_title(datenmodell_node) or module_name
    datenmodell_ref = node_id(datenmodell_node) or module_name

    entities, protected = collect_entities(datenmodell_node, classification)
    protected_columns = [field["column"] for field in protected]
    encryption_required = classification != "none" or bool(protected)

    consent_required = classification == "special_category"
    retention_active = classification != "none"
    retention_days = int(_first(data, "retention_days",
                                DEFAULT_RETENTION_DAYS))
    retention_cron = str(_first(data, "retention_cron",
                                DEFAULT_RETENTION_CRON))
    deletion_strategy = (DELETION_STRATEGY_SHREDDING if retention_active
                         else DELETION_STRATEGY_NONE)
    last_activity_field = str(_first(data, "retention_activity_field",
                                     DEFAULT_LAST_ACTIVITY_FIELD))

    risk_class = str(_first(data, "ai_act_risk_class",
                            RISK_CLASS_BY_CLASSIFICATION[classification]))
    risk_class = risk_class.strip().upper()
    if risk_class not in VALID_RISK_CLASSES:
        raise ComplianceGenerationError(
            f"ai_act_risk_class invalid: {risk_class!r} - allowed: "
            f"{', '.join(VALID_RISK_CLASSES)}"
        )
    fria_status = str(_first(
        data, "fria_status",
        FRIA_STATUS_SPECIAL if classification == "special_category"
        else FRIA_STATUS_DEFAULT))
    fria_reference_id = str(_first(
        data, "fria_reference_id",
        f"FRIA-{datenmodell_ref}"
        if classification == "special_category" else ""))
    conformity = str(_first(
        data, "conformity_assessment",
        CONFORMITY_SPECIAL if classification == "special_category"
        else CONFORMITY_DEFAULT))
    doc_ref = str(_first(
        data, "technical_documentation_ref",
        f"docs/compliance/{module_name}/technical-documentation.md"))

    soc2_criteria = list(_first(data, "soc2_criteria",
                                SOC2_BY_CLASSIFICATION[classification]))
    iso_controls = list(_first(data, "iso27001_controls",
                               ISO27001_BY_CLASSIFICATION[classification]))
    consent_scope = str(_first(data, "consent_scope",
                               DEFAULT_CONSENT_SCOPE))

    pii_entities = [dict(entity) for entity in entities if entity["has_pii"]]

    return {
        "module_name": module_name,
        "module_title": module_title,
        "template_version": template_version,
        "bundle_source": bundle_source,
        "datenmodell": {"id": datenmodell_ref, "title": module_title},
        "pii": {
            "classification": classification,
            "classification_json": json.dumps(classification),
            "encryption_required": encryption_required,
            "consent_required": consent_required,
            "consent_scope_json": json.dumps(consent_scope),
            "audit_special_reads": classification == "special_category",
            "protected_tuple": _tuple_repr(protected_columns),
            "protected_fields": protected,
            "protected_columns": protected_columns,
            "blind_index": {
                "algorithm": BLIND_INDEX_ALGORITHM,
                "columns": _bidx_columns(protected),
                "columns_json": json.dumps(_bidx_columns(protected)),
                "search_pattern": (
                    "WHERE <feld>_bidx = blind_index(input, salt)"),
            },
        },
        "keys": {
            "kek_source": "kms",
            "master_key_path": DEK_MASTER_KEY_PATH,
            "user_keys_table": DEK_USER_KEYS_TABLE,
            "rotation_days": DEK_ROTATION_DAYS,
            "shredding_strategy": deletion_strategy,
        },
        "retention": {
            "active": retention_active,
            "days": retention_days,
            "cron": retention_cron,
            "strategy": deletion_strategy,
            "last_activity_field": last_activity_field,
        },
        "ai_act": {
            "risk_class": risk_class,
            "fria_status": fria_status,
            "fria_reference_id": fria_reference_id,
            "conformity": conformity,
            "doc_ref": doc_ref,
        },
        "iso": {
            "soc2_json": json.dumps(soc2_criteria),
            "iso27001_json": json.dumps(iso_controls),
            "soc2_criteria": soc2_criteria,
            "iso27001_controls": iso_controls,
        },
        "entities": entities,
        "pii_entities": pii_entities,
    }


def _validate_generated(path: str, code: str) -> None:
    if not str(path).endswith(".py"):
        return  # SQL/Migrations-Skripte: kein Python-AST-Check
    try:
        ast.parse(code)
    except SyntaxError as error:
        raise ComplianceGenerationError(
            f"generated {path} is not valid Python: {error.msg}"
        ) from error


# --------------------------------------------------------------------------
# Public generator API
# --------------------------------------------------------------------------

def generate_compliance(datenmodell_node, *, tenant_id=None,
                        workspace_id=None, project_id=None,
                        template_id: str | None = None) -> dict:
    """Generate the Layer 0 compliance modules for one datenmodell.

    konzept v009 12.2.1 (Layer 0 - Compliance DNA) + 12.3.1 #1: renders
    the resolved tpl-layer0-compliance Jinja2 bundle into
    src/compliance/{pii_vault,audit_logger,consent_enforcer,
    retention_worker,ai_act_metadata,iso_labels}.py. The enforcement
    strength derives from the pii_classification of the datenmodell node.
    Generated modules stay stdlib-only so the deterministic enforcement
    is importable and verifiable without the julyve runtime.

    Returns {files, code, template, trace, komponenten}.
    """
    classification = read_pii_classification(datenmodell_node)
    bundle = _resolve_bundle(template_id=template_id, tenant_id=tenant_id,
                             workspace_id=workspace_id,
                             project_id=project_id)
    resolved = bundle["resolved"]
    context = _build_context(
        datenmodell_node, classification,
        resolved["template_version"], bundle["bundle_source"],
    )

    files: list[dict] = []
    for path in GENERATED_PATHS:
        code = _render_template(bundle["templates"][path], context)
        _validate_generated(path, code)
        files.append({
            "pfad": path,
            "code": code,
            "sprache": ("sql" if path.endswith(".sql") else "python"),
            "typ": "code",
            "modul": node_id(datenmodell_node),
        })

    return {
        "files": files,
        "code": {entry["pfad"]: entry["code"] for entry in files},
        "template": {
            "id": resolved["template_id"],
            "version": resolved["template_version"],
            "source_level": resolved["source_level"],
            "source_level_name": resolved["source_level_name"],
            "compliance_floor": resolved["compliance_floor"],
            "bundle_source": bundle["bundle_source"],
        },
        "trace": {
            "datenmodell": node_id(datenmodell_node),
            "pii_classification": classification,
            "konzept": ("v009 12.2.1 (Layer 0 Compliance DNA) + 12.3.1 #1 "
                        "+ Phase 2A (blind index, crypto-shredding)"),
            "kanban": "t_b9373d31",
            "layer0_modules": [
                "pii_vault", "key_manager", "schema_migration",
                "audit_logger", "consent_enforcer",
                "retention_worker", "ai_act_metadata", "iso_labels",
            ],
        },
        "komponenten": {
            "module_name": context["module_name"],
            "module_title": context["module_title"],
            "entities": [entity["name"] for entity in context["entities"]],
            "pii_classification": classification,
            "protected_fields": context["pii"]["protected_fields"],
            "encryption": {
                "required": context["pii"]["encryption_required"],
                "cipher": CIPHER,
                "algorithm_constant": "ALGORITHM = \"AES-256-GCM\"",
                "blind_index": {
                    "algorithm": BLIND_INDEX_ALGORITHM,
                    "columns": context["pii"]["blind_index"]["columns"],
                    "two_column_rule": True,
                    "search_pattern":
                        context["pii"]["blind_index"]["search_pattern"],
                },
            },
            "crypto_shredding": {
                "strategy": context["retention"]["strategy"],
                "envelope_encryption": True,
                "kek_source": context["keys"]["kek_source"],
                "master_key_path": context["keys"]["master_key_path"],
                "user_keys_table": context["keys"]["user_keys_table"],
                "rotation_days": context["keys"]["rotation_days"],
                "dsgvo_article": "Art. 17",
            },
            "consent_required": context["pii"]["consent_required"],
            "consent_scope": json.loads(
                context["pii"]["consent_scope_json"]),
            "retention": dict(context["retention"]),
            "ai_act": dict(context["ai_act"]),
            "iso": {
                "soc2_criteria": context["iso"]["soc2_criteria"],
                "iso27001_controls": context["iso"]["iso27001_controls"],
            },
        },
    }
