# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""ODDS validator - schema check plus hard guardrails.

Validates an ODDS doc (Orchestrator-Neutral Declarative Deployment Spec,
konzept v009 13_agent_native_software.md s12.2.3) against the pydantic
model (odds_schema.OddsSpec) and enforces the non-optional security
guardrails:

1. default_egress_policy must be 'DENY_ALL'
   (ISO 27001 network segmentation default - explicit DENY is mandatory;
   there is no ALLOW_ALL mode in ODDS).
2. human_approval_required must be True
   (konzept s12.2.3: an agent can never execute a deployment directly;
   the two-stage Human-Approval Gate is an unchangeable barrier).
3. required_jurisdiction entries must be EU/EEA regions
   (DSGVO geo-fencing - no data residency outside the EU).

API:
    validate_odds(spec) -> {"valid": bool, "violations": [str, ...]}

`spec` may be a raw dict or an already parsed odds_schema.OddsSpec.
Schema-level problems (unknown keys, wrong types, missing sections - e.g.
a missing human_approval_required field) are reported as violations too.
"""
from __future__ import annotations

import re

from . import odds_schema
from .odds_schema import OddsSpec, OddsSpecError

# ISO 3166-1 alpha-2 codes of the 27 EU member states (+ 'EL', the EU's own
# code for Greece) - used as region prefix, e.g. 'DE-FRA', 'FR-PAR'.
EU_MEMBER_STATE_CODES = frozenset({
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE",
    "GR", "EL", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL",
    "PT", "RO", "SE", "SI", "SK", "ES",
})
# Aggregate EU regions on hyperscalers, e.g. EU-CENTRAL-1, EU-WEST-2.
EU_AGGREGATE_CODES = frozenset({"EU"})

_REGION_PREFIX_RE = re.compile(r"^([A-Z]{2})(?:[-_].+)?$")

VALIDATION_EGRESS = (
    "networking.default_egress_policy: must be 'DENY_ALL' "
    "(ISO 27001 network segmentation default; got '{got}')"
)
VALIDATION_APPROVAL = (
    "lifecycle_gates.human_approval_required: must be True "
    "(non-optional Human-Approval Gate, konzept s12.2.3; got {got})"
)
VALIDATION_REGION = (
    "compliance_assertions.required_jurisdiction: region '{region}' "
    "is not a valid EU/EEA region (DSGVO geo-fencing)"
)


def is_valid_eu_region(region: str) -> bool:
    """True if the region code denotes an EU/EEA jurisdiction.

    Accepted forms: '<ISO3166-EU-code>[-suffix]' (DE-FRA, FR-PAR, EL-...) and
    aggregate regions 'EU-...' (EU-CENTRAL-1). Rejected: US-EAST-1, CH-ZRH,
    UK-LON, ap-southeast-2, ... (non-EU residency).
    """
    if not region:
        return False
    match = _REGION_PREFIX_RE.match(str(region).strip().upper())
    if not match:
        return False
    return match.group(1) in (EU_MEMBER_STATE_CODES | EU_AGGREGATE_CODES)


def validate_odds(spec: OddsSpec | dict | object) -> dict:
    """Validate an ODDS spec: schema + hard guardrails.

    Returns exactly {"valid": bool, "violations": [str, ...]} - `violations`
    is empty iff `valid` is True.
    """
    try:
        parsed = odds_schema.parse_odds(spec)
    except OddsSpecError as exc:
        return {"valid": False, "violations": list(exc.errors)}

    violations: list[str] = []

    # Guardrail 1: DENY_ALL default egress policy (no ALLOW_ALL mode).
    if parsed.networking.default_egress_policy != "DENY_ALL":
        violations.append(
            VALIDATION_EGRESS.format(got=parsed.networking.default_egress_policy)
        )

    # Guardrail 2: Human-Approval Gate is non-optional.
    if parsed.lifecycle_gates.human_approval_required is not True:
        violations.append(
            VALIDATION_APPROVAL.format(
                got=parsed.lifecycle_gates.human_approval_required
            )
        )

    # Guardrail 3: DSGVO geo-fencing - EU/EEA regions only.
    for region in parsed.compliance_assertions.required_jurisdiction:
        if not is_valid_eu_region(region):
            violations.append(VALIDATION_REGION.format(region=region))

    return {"valid": not violations, "violations": violations}
