# Universal dry-run simulation (tpl-layer1-interface, konzept v009
# 12.2.2 #4). Rendered by generators/agent_interface_generator.py -
# ASCII-only module.
#
# Every mutating operation (POST, PUT, PATCH, DELETE) accepts
# ?dry_run=true: the middleware flags the request, the handler
# simulates the state change (predicted state diff, permission checks,
# constraint validation) and NOTHING is committed.
from __future__ import annotations

from urllib.parse import parse_qsl

MUTATING_METHODS = ("POST", "PUT", "PATCH", "DELETE")
DRY_RUN_PARAM = "dry_run"


def is_dry_run(query_params) -> bool:
    # True only for an explicit ?dry_run=true on the request.
    raw = None
    if isinstance(query_params, (bytes, bytearray)):
        raw = dict(parse_qsl(query_params.decode("latin-1"))).get(
            DRY_RUN_PARAM)
    elif isinstance(query_params, str):
        raw = dict(parse_qsl(query_params)).get(DRY_RUN_PARAM)
    elif hasattr(query_params, "items"):
        raw = dict(query_params).get(DRY_RUN_PARAM)
    elif hasattr(query_params, "get"):
        raw = query_params.get(DRY_RUN_PARAM)
    return str(raw).strip().lower() == "true"


class DryRunMiddleware:
    # ASGI middleware (konzept 12.2.2 #4): flags every mutating request
    # carrying ?dry_run=true (request.state.dry_run) so downstream
    # handlers simulate instead of committing. Read-only requests pass
    # through untouched.
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            method = str(scope.get("method") or "GET").upper()
            query_string = scope.get("query_string") or b""
            if method in MUTATING_METHODS and is_dry_run(query_string):
                state = scope.setdefault("state", {})
                state["dry_run"] = True
        await self.app(scope, receive, send)


def dry_run_middleware(app):
    # Floor anchor (konzept 12.3.2): wrap an ASGI app with the dry-run
    # flag middleware - simulation never commits a transaction.
    return DryRunMiddleware(app)


def predict_state_diff(intent_info, payload, pii_fields=()):
    # Predicted state diff (konzept DryRunResponse.predicted_state_diff):
    # destructive intents delete one aggregate, entity-typed intents
    # create one (or modify one when the payload carries an id); plain
    # query intents change nothing. pii_fields_affected lists the
    # classified Layer 0 fields the payload would touch.
    info = intent_info if isinstance(intent_info, dict) else {}
    keys = set()
    if isinstance(payload, dict):
        keys = {str(key) for key in payload}
    diff = {
        "entities_created": 0,
        "entities_modified": 0,
        "entities_deleted": 0,
        "pii_fields_affected": [],
    }
    if info.get("destructive"):
        diff["entities_deleted"] = 1
    elif info.get("entity"):
        if "id" in keys:
            diff["entities_modified"] = 1
        else:
            diff["entities_created"] = 1
    diff["pii_fields_affected"] = sorted(
        set(str(field) for field in (pii_fields or ())) & keys)
    return diff


def dry_run_response(would_succeed, predicted_state_diff,
                     validation_errors=(), simulated_result=None):
    # DryRunResponse contract (konzept 12.2.2 #4): simulation outcome
    # with the predicted diff and structured validation errors - no
    # commit, no transaction side effects.
    body = {
        "dry_run": True,
        "would_succeed": bool(would_succeed),
        "validation_errors": list(validation_errors),
        "predicted_state_diff": predicted_state_diff,
    }
    if simulated_result is not None:
        body["simulated_result"] = simulated_result
    return body
