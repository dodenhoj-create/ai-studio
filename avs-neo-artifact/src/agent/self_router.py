# Self-Description endpoint GET /_agent/self (tpl-layer1-interface,
# konzept v009 12.2.2 #1). Rendered by
# generators/agent_interface_generator.py - ASCII-only module.
#
# The Self-Description is the machine-readable identity of this
# service: artifact_id (Ebene 1 EAM inventory link), version,
# togaf_lineage_ref (Ebene 2 origin model), capabilities
# (a2a_protocol_version + supported_intents), the mandatory Layer 0
# compliance_status and dependencies. Mounted next to the domain
# endpoints via mount_agent_interface().
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.agent.dry_run import DryRunMiddleware
from src.agent.errors import (
    StructuredAgentError,
    compliance_state_error,
    semantic_error_handler,
)
from src.agent.intent_router import intent_router

self_router = APIRouter(prefix="/_agent")

A2A_PROTOCOL_VERSION = "1.0"
ARTIFACT_ID = 'urn:julyve:eam:artefakt:geschaeftsworkflow_joiner_mover_leaver_jml'
ARTIFACT_VERSION = '2.0.0'
TOGAF_LINEAGE_REF = 'urn:julyve:eam:ebene2:geschaeftsworkflow_joiner_mover_leaver_jml'
ENTITIES = ['Identity', 'Request', 'Realisation']
SUPPORTED_INTENTS = [{'intent_name': 'geschaeftsworkflow_joiner_mover_leaver_jml', 'description': "Business intent 'geschaeftsworkflow_joiner_mover_leaver_jml' of the Gesch\xe4ftsworkflow: Joiner-Mover-Leaver (JML) prozess artifact.", 'required_permissions': ['agent:intent.execute'], 'destructive': False, 'requires_human_approval': False}]
COMPLIANCE_STATUS = {'eu_ai_act_risk_class': 'NONE', 'fria_valid': True, 'dsgvo_pii_active': False, 'iso27001_baseline_enforced': True}
DEPENDENCIES = []

# Compliance floor (konzept 12.3.2): the runtime compliance_status
# of Layer 0 is mandatory on every Self-Description.
MANDATORY_COMPLIANCE_FIELDS = (
    "eu_ai_act_risk_class",
    "fria_valid",
    "dsgvo_pii_active",
    "iso27001_baseline_enforced",
    "last_compliance_self_check",
)


def validate_self_description(descriptor) -> None:
    # Compliance floor: refuse a Self-Description without the mandatory
    # compliance_status block (raises the semantic COMPLIANCE_BLOCK
    # error ERR_AGENT_COMPLIANCE_STATE_MISSING, konzept 12.3.2).
    status = None
    if isinstance(descriptor, dict):
        status = descriptor.get("compliance_status")
    missing = []
    if not isinstance(status, dict):
        missing.append("compliance_status")
    else:
        for field in MANDATORY_COMPLIANCE_FIELDS:
            if status.get(field) is None:
                missing.append(field)
    if missing:
        raise compliance_state_error(missing)


def build_self_description() -> dict:
    # AgentSelfDescription contract (konzept 12.2.2 #1).
    descriptor = {
        "artifact_id": ARTIFACT_ID,
        "version": ARTIFACT_VERSION,
        "togaf_lineage_ref": TOGAF_LINEAGE_REF,
        "capabilities": {
            "a2a_protocol_version": A2A_PROTOCOL_VERSION,
            "supported_intents": [
                dict(intent) for intent in SUPPORTED_INTENTS
            ],
        },
        "compliance_status": dict(COMPLIANCE_STATUS),
        "dependencies": [dict(dep) for dep in DEPENDENCIES],
    }
    descriptor["compliance_status"]["last_compliance_self_check"] = (
        datetime.now(timezone.utc).isoformat())
    validate_self_description(descriptor)  # floor, konzept 12.3.2
    return descriptor


@self_router.get("/self")
async def read_self_description():
    # Fully autonomous, read-only introspection (konzept 12.4 layer 1).
    return build_self_description()


def agent_error_response(error, status_code=422):
    # Semantic error taxonomy (konzept 12.2.2 #3): structured JSON body
    # with error_code, severity and agent_remediation_hint.
    return JSONResponse(
        status_code=status_code,
        content=semantic_error_handler(error),
        headers={"x-agent-error-code": getattr(
            error, "error_code", "ERR_AGENT_INTERNAL_ERROR")},
    )


def register_agent_exception_handlers(app) -> None:
    # Mounted once per app: every raised StructuredAgentError leaves
    # the service as a semantic 422 (konzept 12.2.2 #3). Unknown
    # failures still surface as structured INTERNAL errors (500).
    @app.exception_handler(StructuredAgentError)
    async def _handle_structured_agent_error(request: Request, exc):
        return agent_error_response(exc, 422)

    @app.exception_handler(Exception)
    async def _handle_any_error(request, exc):
        return agent_error_response(exc, 500)


def mount_agent_interface(app) -> None:
    # Composition point (konzept 12.1.1 section 2.1): /_agent/self and
    # /_agent/intent run in the same FastAPI instance as the domain
    # endpoints; the universal dry-run middleware is armed app-wide.
    app.add_middleware(DryRunMiddleware)
    app.include_router(self_router)
    app.include_router(intent_router)
    register_agent_exception_handlers(app)
