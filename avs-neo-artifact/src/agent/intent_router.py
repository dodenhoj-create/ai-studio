# Intent-based execution POST /_agent/intent (tpl-layer1-interface,
# konzept v009 12.2.2 #5). Rendered by
# generators/agent_interface_generator.py - ASCII-only module.
from __future__ import annotations

import inspect
import uuid

from fastapi import APIRouter, Body, Request
from src.agent.dry_run import (
    dry_run_response,
    is_dry_run,
    predict_state_diff,
)
from src.agent.errors import (
    StructuredAgentError,
    approval_required_error,
    payload_invalid_error,
    semantic_error_handler,
    unknown_intent_error,
)

intent_router = APIRouter(prefix="/_agent")

MODULE_NAME = 'geschaeftsworkflow_joiner_mover_leaver_jml'
MODULE_TITLE = 'Gesch\xe4ftsworkflow: Joiner-Mover-Leaver (JML)'
# intent name -> {description, required_permissions, destructive,
# requires_human_approval, entity} (derived from the prozess artifact).
INTENT_INFO = {'geschaeftsworkflow_joiner_mover_leaver_jml': {'description': "Business intent 'geschaeftsworkflow_joiner_mover_leaver_jml' of the Gesch\xe4ftsworkflow: Joiner-Mover-Leaver (JML) prozess artifact.", 'required_permissions': ['agent:intent.execute'], 'destructive': False, 'requires_human_approval': False}}
ENTITY_INPUTS = {}
# Layer 0 PII classification of the datenmodell (state diff input).
PII_FIELDS = []

# Audit-linked ExecutionReceipts (konzept 12.2.2 #5): every accepted
# intent produces one receipt, referenceable from the Layer 0 audit
# trail.
AUDIT_TRAIL = []

_SERVICE_RESOLVER = None


def wire_service(resolver) -> None:
    # Wiring hook (konzept 12.1.1 DI): the agent layer never constructs
    # Infrastructure adapters itself - composition wires the use cases
    # (usually get_service() from src/interface/wiring.py).
    global _SERVICE_RESOLVER
    _SERVICE_RESOLVER = resolver


def resolve_service():
    if _SERVICE_RESOLVER is None:
        raise StructuredAgentError(
            error_code="ERR_AGENT_SERVICE_UNWIRED",
            human_message=("No domain use cases wired for module '"
                           + MODULE_NAME + "'."),
            remediation_hint=(
                "Wire the use cases at app composition via "
                "src.agent.intent_router.wire_service(...)"),
            error_category="INTERNAL",
            severity="HIGH",
        )
    return _SERVICE_RESOLVER()


def as_entity(intent_name, entity_class, payload):
    # No entity-typed use cases in this module: the payload passes
    # through as a plain mapping.
    return payload


def build_receipt(intent_name, payload, steps, ok=True, result=None,
                  errors=None, receipt_id=None) -> dict:
    # ExecutionReceipt (audit-linked, konzept 12.2.2 #5).
    rid = str(receipt_id) if receipt_id else uuid.uuid4().hex
    receipt = {
        "receipt_id": rid,
        "audit_ref": "audit:" + rid,
        "intent": intent_name,
        "module": MODULE_NAME,
        "ok": bool(ok),
        "steps": list(steps),
        "payload_keys": sorted(str(key) for key in payload or {}),
    }
    if result is not None:
        receipt["result"] = result
    if errors:
        receipt["errors"] = list(errors)
    AUDIT_TRAIL.append(receipt)
    return receipt


async def execute_intent(intent_name, payload):
    # Transactionally safe single step (konzept 12.2.2 #5): the intent
    # is translated into exactly one use-case call on the wired
    # service - no granular CRUD orchestration.
    info = INTENT_INFO.get(intent_name)
    if info is None:
        raise unknown_intent_error(intent_name, sorted(INTENT_INFO))
    if info.get("requires_human_approval"):
        raise approval_required_error(intent_name)
    entity_class = str(info.get("entity") or "")
    call_payload = as_entity(intent_name, entity_class, payload)
    result = resolve_service()
    fn = getattr(result, "ausfuehren", None)
    if fn is None:
        fn = getattr(result, intent_name)
    result = fn(call_payload)
    if inspect.isawaitable(result):
        result = await result
    return result


@intent_router.post("/intent")
async def execute_business_intent(request: Request) -> dict:
    # konzept 12.2.2 #5: one declarative intent in, one transactionally
    # safe use-case call out, audit-linked receipt back.
    try:
        raw = await request.body()
        import json as _json
        body = _json.loads(raw) if raw else {}
        print(f"DEBUG intent body: {body}", flush=True)
    except Exception as e:
        body = {}
        print(f"DEBUG intent body parse error: {e}", flush=True)
    message = body if isinstance(body, dict) else {}
    intent_name = str(
        message.get("intent") or message.get("action") or "").strip()
    if not intent_name:
        raise unknown_intent_error("", sorted(INTENT_INFO))
    info = INTENT_INFO.get(intent_name)
    if info is None:
        raise unknown_intent_error(intent_name, sorted(INTENT_INFO))
    payload = message.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    mutating = bool(info.get("destructive") or info.get("entity"))
    entity_class = str(info.get("entity") or "")
    dry_requested = (
        is_dry_run(request.query_params)
        or getattr(request.state, "dry_run", False))
    if dry_requested:
        # Simulation (konzept 12.2.2 #4): permission + constraint check
        # and predicted state diff only. NOTHING is committed - the
        # use case does not run (also for destructive intents).
        validation_errors = []
        if mutating:
            try:
                as_entity(intent_name, entity_class, dict(payload))
            except StructuredAgentError as exc:
                validation_errors.append(semantic_error_handler(exc))
        if info.get("requires_human_approval"):
            validation_errors.append(
                semantic_error_handler(
                    approval_required_error(intent_name)))
        diff = predict_state_diff(info, dict(payload), PII_FIELDS)
        return dry_run_response(
            would_succeed=not validation_errors,
            predicted_state_diff=diff,
            validation_errors=validation_errors,
        )
    if info.get("requires_human_approval"):
        # Autonomy matrix (konzept 12.4 layer 1): destructive intents
        # never execute without a human approval token.
        raise approval_required_error(intent_name)
    result = await execute_intent(intent_name, dict(payload))
    steps = [{"step": 1, "call": intent_name, "status": "committed"}]
    return build_receipt(
        intent_name, dict(payload), steps, ok=True, result=result)
